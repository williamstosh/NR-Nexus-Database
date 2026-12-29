"""Deterministic coverage for raw-only, shared, learned and measured evidence."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from project_research import REASONS
from research_coverage import render


def fixture():
    records = []
    items = []

    def add(repo, game, role=None, state=None, rid=None, reason="source"):
        fields = [{"field": role}] if role else []
        facts = {"game_id": game, "name": game or "Generic", "engine": "Sample engine", "fields": fields,
                 "reason": "Image controls only | no temporal input"}
        records.append({"repository": repo, "commit": "a" * 40, "jobs": {"case": {"facts": facts}}})
        if fields:
            items.append((repo, facts, fields[0], {"state": state, "reason": REASONS[reason],
                                                   "rules": [rid] if rid else []}))

    add("example/empty", "raw-only")
    add("example/source", "first-title", "depth", "direct", "shared")
    add("example/new", "first-title", "new-field", "unmapped", reason="unsupported")
    add("example/runtime", None, "motion", "learning", "family", reason="partial")
    add("example/estimate", "third-title", "camera", "algorithm", reason="algorithm")
    games = [{"game_id": key, "name": {"en": key, "zh": key}, "rule_ids": links} for key, links in
             [("first-title", ["shared"]), ("second-title", ["shared", "owned"]), ("third-title", [])]]

    def rule(rid, scope, state="confirmed", owner=None):
        return {"rule_id": rid, "game_id": owner, "engine": "Sample engine", "api": "dx11", "route": "bridge",
                "match": {"scope": scope, "family": 3},
                "fields": [{"field": "motion" if rid == "family" else "depth", "format": 35,
                            "confidence": {"state": state, "evidence_ids": ["run"], "verified_sessions": 0}}]}

    rules = [rule("shared", "shader"), rule("family", "motion-family", "learning"),
             rule("owned", None, owner="second-title")]
    rules[-1]["fields"][0]["confidence"]["verified_sessions"] = 1
    reports = [{"report_id": "run", "game_id": "second-title", "api": "dx11", "route": "carrier", "source": "nexus"}]
    return records, items, {"games": games, "rules": rules, "reports": reports}


class CoverageTests(unittest.TestCase):
    def test_retains_zeros_and_arbitrary_fields(self):
        data = fixture()
        before = deepcopy(data)
        md = render(*data)
        self.assertEqual(data, before)
        self.assertEqual(md, render(data[0][::-1], data[1][::-1], data[2]))
        self.assertIn("[example/empty](../sources/research/example--empty.json)", md)
        self.assertIn("https://github.com/example/empty/tree/" + "a" * 40, md)
        self.assertIn("Image controls only &#124; no temporal input", md)
        self.assertIn("raw-only (Raw)", md)
        self.assertNotIn("games/raw-only.json", md)
        self.assertIn("No field 无适用字段", md)
        self.assertIn("**No reader** new-field", md)
        self.assertIn("Pending 待转换", md)
        self.assertIn("Algorithm 算法依赖", md)
        self.assertIn("Partial 部分", md)
        self.assertIn("Full 完整", md)
        self.assertIn("Catalog only 仅目录", md)

    def test_shared_and_engine_rules_preserve_scope(self):
        md = render(*fixture())
        self.assertIn("[shared](../data/rules/shared.json) | Shader 着色器 | first-title, second-title", md)
        self.assertIn("Sample engine · 3 / 35", md)
        self.assertIn("Generic 通用 | Learning 学习", md)
        self.assertIn("| motion | 1 | 0 | 1 | 0 |", md)
        self.assertIn("| depth | 1 | 2 | 0 | 0 |", md)

    def test_general_report_does_not_confirm_field_read(self):
        raw, items, catalog = fixture()
        carrier = render(raw, items, catalog)
        self.assertIn("../data/reports/run.json", carrier)
        self.assertNotIn("depth [1]", carrier)
        report = catalog["reports"][0]
        report["route"] = "bridge"
        md = render(raw, items, catalog)
        self.assertIn("depth [1](../data/reports/run.json)", md)
        self.assertIn("| depth | 1 | 2 | 0 | 1 |", md)
        report["api"] = "dx12"
        self.assertNotIn("depth [1]", render(raw, items, catalog))

    def test_inactive_rule_cannot_count_as_complete(self):
        raw, items, catalog = fixture()
        items[0][3]["rules"] = ["removed"]
        md = render(raw, items, catalog)
        self.assertNotIn("Full 完整", md)
        self.assertIn("Inactive rule", md)


if __name__ == "__main__":
    unittest.main()
