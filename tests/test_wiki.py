"""Offline publication checks for Wiki regeneration and private evidence reduction."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from catalog import ROOT, Invalid, canonical, load_catalog, read_json
from import_nexus import extract, verify
from wiki import render


class WikiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = (ROOT / "docs/nexus-history.md").read_text("utf-8")
        cls.data = load_catalog(ROOT)

    def test_preserve_tables_and_feedback_routes(self):
        draft = render(self.data, self.base)
        self.assertEqual(render(self.data, draft), draft)
        for heading in ("## English", "## 简体中文", "### Submit your compatibility results", "### 提交兼容性反馈"):
            self.assertEqual(draft.splitlines().count(heading), 1)
        for lang in ("en", "zh"):
            before, rest = draft.split(f"\n<!-- nexus:{lang}:start -->")
            _, after = rest.split(f"<!-- nexus:{lang}:end -->\n")
            draft = before + after
        self.assertEqual(self.base, draft)

    def test_custom_base_and_incomplete_markers(self):
        edited = self.base.replace("## 简体中文", "Preserve this update.\n\n## 简体中文")
        draft = render(self.data, edited)
        self.assertIn("Preserve this update.", render(self.data, draft))
        with self.assertRaises(Invalid):
            render(self.data, draft.replace("<!-- nexus:zh:end -->", ""))
        with self.assertRaises(Invalid):
            render(self.data, self.base + "\n## English\n")

    def test_report_language_and_untrusted_markdown(self):
        data = deepcopy(self.data)
        report = data["reports"][0]
        data["reports"] = [report]
        report["source"] = "community"
        report["notes"] = {"en": "Danger | ![example](relative) <i> @ping", "zh": "仅中文"}
        report["metrics"] = {"base_fps": 0, "display_fps": None, "content_fps": 91.5, "p999_ms": 17}
        report["results"]["sr"] = {"status": "failed", "motion": None, "depth": None}
        en, zh = render(data, self.base).split("## 简体中文")
        self.assertIn("Community", en)
        self.assertIn("SR · Failed", en)
        self.assertIn("SR · 失败", zh)
        self.assertIn("仅中文", zh)
        self.assertNotIn("仅中文", en)
        self.assertNotIn("Danger", zh)
        self.assertIn("0 base FPS", en)
        self.assertIn("91.5 content FPS", en)
        self.assertIn("17 P99.9 ms", en)
        self.assertNotIn("91.5 display FPS", en)
        for dangerous in ("![example]", "<i>", "@ping", "Danger |"):
            self.assertNotIn(dangerous, en)
        self.assertEqual(next(line for line in en.splitlines() if "Danger" in line).count("|"), 6)

    def test_tips_and_confirmed_session_references(self):
        reports = {r["report_id"]: r for r in self.data["reports"]}
        for game in self.data["games"]:
            for tip in game["settings"]:
                for key in tip["evidence_ids"]:
                    if key in reports:
                        self.assertEqual(reports[key]["game_id"], game["game_id"])
        rule = read_json(ROOT / "data/rules/nexus-the-forest-dx11-motion.json")
        field = rule["fields"][0]
        confidence = field["confidence"]
        sessions = [reports[key] for key in confidence["evidence_ids"]]
        self.assertEqual({r["settings"]["startup"] for r in sessions}, {"cold", "warm"})
        for report in sessions:
            self.assertEqual(report["settings"]["layout"], rule["layout"])
            self.assertEqual(report["metrics"]["motion_format"], field["format"])
            self.assertEqual(report["settings"]["reading"], field["value"])
            self.assertGreater(report["metrics"]["motion_pairs"], 0)
            self.assertEqual(report["results"]["sr"]["motion"], "discovered")


class ImportTest(unittest.TestCase):
    def test_numeric_projection_only(self):
        raw = {"writer_display": {"complete_2x": 5, "complete_H": 3, "private": "do-not-copy"},
               "private": "do-not-copy", "confidence": {"score": 100}}
        clean = extract("display", raw)
        self.assertEqual(clean["metrics"], {"display_pairs": 5, "hardware_pairs": 3})
        self.assertNotIn(b"do-not-copy", canonical(clean))
        self.assertNotIn(b"confidence", canonical(clean))
        self.assertEqual(clean, extract("display", {"writer_display": {"complete_H": 3, "complete_2x": 5}}))
        for invalid in (False, -1, "private", {"untrusted": 1}, None, float("inf")):
            raw["writer_display"]["complete_H"] = invalid
            with self.assertRaises(Invalid):
                extract("display", raw)

    def test_verified_restart_and_mismatches(self):
        layout = "3d9e8eea2a948e84"
        saved = f"34:plain/uv/x-/y-@screen2/{layout}"
        raw = {}
        for pid, arm in enumerate(("cold", "warm"), 1):
            start = {"Event": "start", "StartQpc": "100", "Layout": str(int(layout, 16)),
                     "Format": "34", "Hint": "config" if pid == 2 else "engine"}
            proof = dict(start, Event="proven", ByMovers="false", FlipKnown="true", Turned="false",
                         Expected="1", Best="1", Pairs="4", Skipped="0")
            raw[arm] = {"process": {"pid": pid}, "build": {"sha256": "same", "pid": pid},
                        "source_sha": "same", "saved": saved, "seed": saved if pid == 2 else None,
                        "proof": [start, proof],
                        "last": {"dx11": {"audit": {"motion_deliveries": 3}, "attempts": 10, "commits": 10}},
                        "windows": {"sweep": {"sr": 2, "sr_real": 2,
                                              "physical": {"n": 2, "fps": 100, "median": 10, "p95": 10, "p99": 10}}}}
        output = extract("motion-warm", raw)
        self.assertEqual(output["metrics"]["motion_pairs"], 4)
        report = read_json(ROOT / "data/reports/the-forest-20261229-22.json")
        report.update(output)
        verify("motion-warm", raw, report)
        report["settings"]["reading"] = "plain/uv/x+/y+"
        with self.assertRaises(Invalid):
            verify("motion-warm", raw, report)
        for key, invalid in (("Best", "2"), ("FlipKnown", "false"), ("ByMovers", "true"), ("Pairs", "0")):
            altered = deepcopy(raw)
            altered["warm"]["proof"][1][key] = invalid
            with self.assertRaises(Invalid):
                extract("motion-warm", altered)
        raw["warm"]["process"]["pid"] = raw["warm"]["build"]["pid"] = 1
        with self.assertRaises(Invalid):
            extract("motion-warm", raw)


if __name__ == "__main__":
    unittest.main()
