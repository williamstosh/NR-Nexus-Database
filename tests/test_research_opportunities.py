"""Synthetic Raw fields keep the opportunities report tests independent of source archives."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from research_opportunities import render


def row(role="depth", value="draw-weighted-depth", state="algorithm", **field):
    return (
        "example/sample",
        {"id": "demo", "name": "Test game", "api": "dx11", "license": "MIT", "match": {"pass": "main"}},
        {"field": role, "kind": "algorithm", "value": value, "line": 6, "path": "src/A (B)#1.cpp",
         "research_confidence": {"basis": "source-artifact", "score": 96}, **field},
        {"state": state, "rules": [], "commit": "d" * 40, "reason": "source only"},
    )


class ResearchOpportunitiesTests(unittest.TestCase):
    def test_counts_independent_of_order_and_score(self):
        items = [row(state=s) for s in ("direct", "learning", "algorithm", "unmapped", "hint",
                                        "blocked", "native", "existing")]
        items[0][3].update(rules=["rule-25", "rule-31"], reason="supported")
        items[1][2]["research_confidence"]["score"] = 0
        original = deepcopy(items)
        report = render(items)
        self.assertEqual(items, original)
        self.assertEqual(report, render(items[::-1]))
        self.assertIn("| <code>depth</code> | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |", report)
        self.assertIn("rule-25", report)
        self.assertIn("src/A%20%28B%29%231.cpp#L6", report)
        self.assertIn("/blob/" + "d" * 40, report)
        self.assertEqual(1, report.count("Count shadow-map picks"))
        self.assertIn("误选阴影图", report)

    def test_unsupported_new_fields_remain_visible(self):
        items = [row("material-mask", "new <kind> | optional\n[1]", "unmapped", kind="binding",
                     method="new.reader", words=[0, 16]),
                 row("dispatch", "dynamic-resolution", "algorithm", detail={"enabled": False})]
        report = render(items)
        self.assertIn("material-mask", report)
        self.assertIn("new.reader", report)
        self.assertIn("&lt;kind&gt; &#124; optional", report)
        self.assertIn("[0,16]", report)
        self.assertIn('"enabled":false', report)
        self.assertIn("per-frame render extents", report)
        self.assertNotIn("draw-weighted", report)

    def test_implemented_or_unverified_items_do_not_trigger_proposals(self):
        items = [row(state=s) for s in ("direct", "native", "existing", "hint", "blocked")]
        items += [row(kind="hint"), row(kind="blocked"), row(
            research_confidence={"basis": "source-document", "score": 100})]
        self.assertNotIn("Same-input comparisons", render(items))
        self.assertNotIn("Same-input comparisons", render([]))
        self.assertIn("**0** fields", render([]))

    def test_reader_probe_needs_matching_field(self):
        camera = row("camera", "clip-to-prev", "learning", method="shader.root-cbv",
                     kind="binding", words=[3, 320], detail={"offset_bytes": 320})
        other = row("jitter", "projection", "unmapped", method="shader.root-cbv")
        self.assertNotIn("root signature", render([other]))
        report = render([camera, other])
        self.assertIn("root signature", report)
        self.assertIn("projection", report)
        self.assertIn("clip-to-prev", report)

    def test_link_must_be_pinned_and_relative(self):
        for item in (row(path="../outside"), row(path="X:/outside"), row(line=0)):
            with self.assertRaises(ValueError):
                render([item])
        item = row()
        item[3]["commit"] = "master"
        with self.assertRaises(ValueError):
            render([item])


if __name__ == "__main__":
    unittest.main()
