"""Only the observed engine family may suggest a screen-relative motion decoder."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog as db
from community_mfg import DASH, PORT
from research_engines import motion_rules


def project(engine="unity", *, source=DASH, withdrawn=(), formats=(34,), **details):
    match = {"coordinates": "presented-image", "timing": "learning-without-prior-hint",
             "engine": engine, **details}
    origin = {"project": source, "path": "sample/policy.h", "commit": "4" * 40,
              "license": "MIT", "extractor": "sample", "version": 1}
    status = {"id": "example", "rules": []}
    item = {"field": "motion", "kind": "hint", "value": "audit-seed", "research_confidence": {"score": 99},
            "detail": {"bias": "None", "units": "Uv", "sign": [-1, 1], "flip_rows": True, "formats": formats}}
    row = {"id": "motion-example", "match": match, "fields": [item]}
    return motion_rules(source, row, [(origin, status)], withdrawn, "program-"), status


class MotionFamilies(unittest.TestCase):
    def test_engine_and_pipeline_guide_the_first_audit_without_proof(self):
        rules, status = project(pipeline="built-in")
        rule = rules["program-motion-family-5-34"]
        db.check(rule, "rule")
        self.assertEqual(status["state"], "learning")
        self.assertEqual(status["rules"], [rule["rule_id"]])
        self.assertIsNone(rule["game_id"])
        self.assertEqual(rule["layout"], "004d464753454505")
        self.assertEqual(rule["match"]["scope"], "motion-family")
        self.assertIn("vulkan", rule["match"]["apis"])
        self.assertIn("carrier", rule["match"]["routes"])
        field, = rule["fields"]
        self.assertEqual((field["method"], field["value"]), ("motion.decode", "plain/uv/x-/y+/flip"))
        self.assertEqual(field["confidence"]["state"], "learning")
        self.assertLess(field["confidence"]["score"], 95)
        self.assertEqual(field["confidence"]["source"], "hint")

    def test_family_identity_separates_flavours_and_preserves_format_withdrawals(self):
        older, _ = project("unreal", flavour="ue4", formats=[11, 35])
        newer, _ = project("unreal", flavour="ue5", formats=[11, 35])
        self.assertTrue(set(older).isdisjoint(newer))
        self.assertEqual(len({rule["layout"] for rule in older.values()}), 1)
        rules, status = project("unreal", flavour="ue4", formats=[11, 35], withdrawn={next(iter(older))})
        self.assertEqual(list(rules), ["program-motion-family-2-35"])
        self.assertEqual(status["rules"], list(rules))
        rules, status = project("unreal", flavour="ue4", formats=[11, 35], withdrawn=set(older))
        self.assertFalse(rules)
        self.assertEqual(status["state"], "blocked")

    def test_no_pipeline_guess_or_duplicate_port_hints(self):
        for engine, details in [("unity", {}), ("unity", {"pipeline": "urp"}), ("source", {}),
                                ("unity", {"pipeline": "built-in", "source": PORT}),
                                ("unreal", {"flavour": "ue5", "coordinates": "texture"})]:
            self.assertFalse(project(engine, **details)[0])


if __name__ == "__main__":
    unittest.main()
