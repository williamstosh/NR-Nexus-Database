"""Offline publication checks for Wiki regeneration and private evidence reduction."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from catalog import ROOT, Invalid, canonical, load_catalog, read_json, write_atomic
from contributions import merge, normalize
from import_nexus import extract, verify
from wiki import PAGE, measurements, render, sync


class WikiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = (ROOT / "docs/nexus-history.md").read_text("utf-8")
        cls.data = load_catalog(ROOT)

    def test_partial_display_clock_does_not_replace_the_full_period(self):
        metrics = dict(base_p99_ms=11, base_p999_ms=21.2, stutter_threshold_ms=33.333,
                       hardware_run_p99_ms=8.39, hardware_run_p999_ms=8.61,
                       hardware_run_stutters=1, hardware_run_stutter_ms=54,
                       p99_ms=None, display_fps=None)
        en, zh = (measurements(metrics, i) for i in (0, 1))
        self.assertIn("Display runs P99/P99.9", en)
        self.assertIn("连续硬件送显段", zh)
        self.assertIn("基础帧 P99/P99.9", zh)
        self.assertNotIn("display FPS", en)
        self.assertNotIn("Display runs P99", measurements(metrics | {"p99_ms": 8.39}, 0))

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
        for lang, feedback in (("en", "### Submit your compatibility results"), ("zh", "### 提交兼容性反馈")):
            end = f"<!-- nexus:{lang}:end -->"
            misplaced = draft.replace(end, "").replace(feedback, feedback + "\n" + end)
            with self.assertRaises(Invalid):
                render(self.data, misplaced)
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
        self.assert_forest_sessions(rule, reports)

    def assert_forest_sessions(self, rule, reports):
        field = rule["fields"][0]
        confidence = field["confidence"]
        # The same reading can accumulate community observations without
        # adding a verified cold or warm Nexus session.
        evidence = [reports[key] for key in confidence["evidence_ids"]]
        sessions = [report for report in evidence if report["source"] == "nexus"]
        self.assertEqual(len(sessions), confidence["verified_sessions"])
        self.assertEqual({r["settings"]["startup"] for r in sessions}, {"cold", "warm"})
        for report in sessions:
            self.assertEqual(report["settings"]["layout"], rule["layout"])
            self.assertEqual(report["metrics"]["motion_format"], field["format"])
            self.assertEqual(report["settings"]["reading"], field["value"])
            self.assertGreater(report["metrics"]["motion_pairs"], 0)
            self.assertEqual(report["results"]["sr"]["motion"], "discovered")

    def test_matching_community_report_keeps_verified_forest_sessions(self):
        data = deepcopy(self.data)
        rule = next(r for r in data["rules"] if r["rule_id"] == "nexus-the-forest-dx11-motion")
        before = deepcopy(rule["fields"][0]["confidence"])
        report = dict(report_id="synthetic-wiki-observation", source="community", date="2026-12-29",
                      game_id=rule["game_id"], game_build=rule["game_build"], nexus_build=None,
                      api=rule["api"], route=rule["route"], hardware={"gpu": None, "driver": None},
                      resolution={"render": None, "output": None}, hdr=None, settings={}, metrics={},
                      results={k: dict(status="unknown", motion=None, depth=None) for k in ("nr", "sr", "fg")},
                      evidence_ids=[])
        proposal = normalize(dict(schema_version=data["schema_version"], report=report, rules=[rule]))
        self.assertTrue(merge(data, proposal))
        self.assertEqual(rule["fields"][0]["confidence"],
                         before | {"evidence_ids": before["evidence_ids"] + [report["report_id"]]})
        self.assert_forest_sessions(rule, {r["report_id"]: r for r in data["reports"]})
        self.assertEqual(render(data, self.base).count(report["report_id"]), 2)


class LocalWikiTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.checkout = self.root / "local wiki"
        self.checkout.mkdir()
        self.page = self.checkout / PAGE
        (self.checkout / "Home.md").write_bytes(b"Keep this page untouched.\n")
        (self.root / "data").mkdir()
        (self.root / "data/version.json").write_bytes(canonical({"schema_version": 1, "data_version": 1}))
        (self.root / "data/revocations.json").write_bytes(canonical([]))
        self.original = ("\ufeff## English\r\nLocal history\r\n### Submit your compatibility results\r\n"
                         "Feedback\r\n## 简体中文\r\n中文手写记录\r\n### 提交兼容性反馈\r\n反馈").encode()
        self.page.write_bytes(self.original)

    def run_cli(self, *options, success=True):
        run = subprocess.run([sys.executable, "-B", str(ROOT / "tools/wiki.py"), "--root", str(self.root), *options],
                             capture_output=True)
        self.assertEqual(run.returncode == 0, success, run.stderr)

    def test_cli_roundtrip_preserves_edits_bom_and_newlines(self):
        self.run_cli("--sync-wiki", self.checkout, "--check", success=False)
        self.assertFalse((self.root / "review").exists())
        self.run_cli("--sync-wiki", self.checkout)
        updated = self.page.read_bytes()
        self.assertTrue(updated.startswith(b"\xef\xbb\xbf## English\r\n"))
        self.assertTrue(updated.endswith("### 提交兼容性反馈\r\n反馈".encode()))
        self.assertNotIn(b"\n", updated.replace(b"\r\n", b""))
        self.assertIn(b"Local history\r\n### Submit your compatibility results", updated)
        stamp = self.page.stat().st_mtime_ns
        self.run_cli("--sync-wiki", self.checkout, "--check")
        self.run_cli("--sync-wiki", self.checkout)
        self.run_cli("--rollback-wiki", self.checkout, "--check")
        self.assertEqual(self.page.stat().st_mtime_ns, stamp)
        self.assertEqual(self.page.read_bytes(), updated)
        self.run_cli("--rollback-wiki", self.checkout)
        self.assertEqual(self.page.read_bytes(), self.original)
        self.assertEqual({p.name for p in self.checkout.iterdir()}, {PAGE, "Home.md"})
        self.assertEqual((self.checkout / "Home.md").read_bytes(), b"Keep this page untouched.\n")

    def test_public_page_copy_and_updated_catalog(self):
        original = (ROOT / "docs/nexus-history.md").read_bytes()
        self.page.write_bytes(original)
        data = load_catalog(ROOT)
        with patch("wiki.load_catalog", return_value=data):
            sync(self.root, self.checkout)
            self.assertEqual(self.page.read_bytes(), render(data, original.decode()).encode())
            edited = self.page.read_bytes() + b"\nManual feedback below the generated tables.\n"
            self.page.write_bytes(edited)
            data["reports"][0]["notes"] = "New observation"
            sync(self.root, self.checkout)
            self.assertIn(b"New observation", self.page.read_bytes())
            self.assertTrue(self.page.read_bytes().endswith(b"Manual feedback below the generated tables.\n"))
        sync(self.root, self.checkout, rollback=True)
        self.assertEqual(self.page.read_bytes(), edited)

    def test_concurrent_change_and_stale_rollback(self):
        edited = self.original + b"\r\nConcurrent change"

        def concurrent_write(path, payload):
            write_atomic(path, payload)
            if path.suffix == ".json":
                self.page.write_bytes(edited)

        with patch("wiki.write_atomic", side_effect=concurrent_write), self.assertRaises(Invalid):
            sync(self.root, self.checkout)
        self.assertEqual(self.page.read_bytes(), edited)
        sync(self.root, self.checkout)
        self.page.write_bytes(self.page.read_bytes() + b"\r\nLater edit")
        with self.assertRaises(Invalid):
            sync(self.root, self.checkout, rollback=True)
        self.assertTrue(self.page.read_bytes().endswith(b"Later edit"))

    def test_corrupt_backup_never_replaces_the_page(self):
        sync(self.root, self.checkout)
        updated = self.page.read_bytes()
        backup, = (self.root / "review/wiki").glob("*/*.json")
        record = read_json(backup)
        record["original"] += "oops"
        backup.write_bytes(canonical(record))
        with self.assertRaises(Invalid):
            sync(self.root, self.checkout, rollback=True)
        self.assertEqual(updated, self.page.read_bytes())

    def test_busy_writer_leaves_other_recovery_and_page_alone(self):
        sync(self.root, self.checkout)
        updated = self.page.read_bytes()
        recovery, = (self.root / "review/wiki").iterdir()
        lock = recovery / "writer.lock"
        lock.write_text("other writer", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            sync(self.root, self.checkout, rollback=True)
        self.assertEqual(lock.read_text("utf-8"), "other writer")
        self.assertEqual(self.page.read_bytes(), updated)

    def test_ambiguous_targets_and_missing_page(self):
        self.run_cli("--sync-wiki", self.checkout, "--base", self.page, success=False)
        self.run_cli("--sync-wiki", self.checkout, "--out", self.page, success=False)
        self.assertEqual(self.page.read_bytes(), self.original)
        self.page.unlink()
        self.run_cli("--sync-wiki", self.checkout, success=False)
        self.assertFalse(self.page.exists())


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
