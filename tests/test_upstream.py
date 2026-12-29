"""Offline replay and adversarial cases. No checkout of an upstream project is needed."""

from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import catalog as db
import upstream as u
import upstream_luma as luma


class Bindings(unittest.TestCase):
    def setUp(self):
        self.sources = {key: db.read_json(ROOT / "sources" / (key + ".json")) for key in u.REPOS}
        self.probes = db.read_json(ROOT / "sources/ue4-observations.json")
        self.rules = db.index(list(u.recipes(self.sources, self.probes)), "rule_id")

    def test_reviewed_catalog_and_reproducible_layout(self):
        self.assertEqual(u.run(ROOT, {}, {})["proposals"], [])
        native = self.rules["upstream-stray-dx11-taa-crc32"]
        self.assertEqual(native["layout"], "5ba06cad7955b004")
        self.assertNotEqual(native["layout"], u.layout("fnv1a32", "3de48fae", [2, 26, 21, 11, 22, 10], [10]))
        self.assertNotEqual(native["layout"], u.layout("crc32", "3de48fae", [2, 10, 21, 11, 22, 10], [10]))
        self.assertEqual(self.rules["upstream-visage-dx11-taa"]["match"]["shader"]["hash"], "c01cd60e")
        self.assertEqual(len({r["layout"] for r in self.rules.values()}), len(self.rules))
        for rid, rule in self.rules.items():
            with self.subTest(rid=rid):
                self.assertTrue(all(f["confidence"]["state"] == "learning" for f in rule["fields"]))
                self.assertTrue(all(db.implemented_reader(rule, f) for f in rule["fields"]))

    def test_non_binding_knowledge_does_not_promote(self):
        for name, units in (("dash", "Height"), ("mavis", "Ndc")):
            jobs = self.sources[name]["jobs"]
            self.assertEqual(jobs["motion"]["facts"]["classification"], "hint")
            self.assertEqual(jobs["motion"]["facts"]["table"]["FromSoftware"]["units"], units)
            self.assertEqual(jobs["compose"]["facts"]["binding_scope"], "private-composer")
        self.assertEqual(self.sources["dash"]["jobs"]["dunia"]["facts"]["classification"], "algorithm")
        self.assertNotIn("Dunia", {r["engine"] for r in self.rules.values()})

    def test_signoff_is_specific_and_independent_reports_survive(self):
        rule = self.rules["upstream-stray-dx11-taa"]
        reviews = db.read_json(ROOT / "sources/reviews.json")
        changed = deepcopy(rule)
        changed["fields"][0]["words"] = [5, 0]
        u.review(changed, reviews)
        self.assertEqual(changed["fields"][0]["confidence"]["state"], "learning")
        self.assertFalse(u.agrees(rule, changed))
        amended = deepcopy(rule)
        amended["revision"] += 1
        amended["fields"][0]["confidence"]["evidence_ids"].append("community-review")
        self.assertTrue(u.agrees(rule, amended))
        amended["fields"][0]["confidence"]["evidence_ids"] = ["community-review"]
        self.assertFalse(u.agrees(rule, amended))

    def test_wrong_digest_or_incompatible_view_fails(self):
        self.sources["dash"]["jobs"]["motion"]["facts"]["classification"] = "direct"
        with self.assertRaises(db.Invalid):
            u.check_lock("dash", self.sources["dash"])
        self.sources["nexus"]["jobs"]["identity"]["facts"]["view_offsets"][0] += 16
        with self.assertRaises(db.Invalid):
            list(u.recipes(self.sources, self.probes))

    def test_luma_roles_require_a_real_grid_and_keep_missing_motion_unconfirmed(self):
        policy = self.sources["luma"]["jobs"]["roles"]["facts"]
        views = [dict(storage_format=fmt, extent=[1920, 1080], dimension="2d")
                 for fmt in (2, 10, 19, 11, 19, 10)]
        for stage in ("cs", "ps"):
            self.assertEqual(luma.roles(policy, stage, [1920, 1080], views), {"color": 1, "depth": 2, "velocity": 3})
        for change in ({"extent": [1, 1]}, {"extent": [1920, 1200]}, {"dimension": "array"}, {"storage_format": 34}):
            invalid = deepcopy(views)
            invalid[3].update(change)
            with self.assertRaises(db.Invalid):
                luma.roles(policy, "cs", [1920, 1080], invalid)
        rule = self.rules["upstream-the-bridge-curse-dx11-taa"]
        self.assertEqual(rule["layout"], "53ecb5a8a65b5e31")
        self.assertEqual({f["field"] for f in rule["fields"]}, {"pass", "history", "depth"})
        self.assertEqual(rule["match"]["motion"]["classification"], "blocked")
        self.assertEqual(rule["sources"][0]["license"], "LicenseRef-Luma-NonCommercial")
        failed = deepcopy(self.probes[0])
        failed["holdouts"][0]["history_pairs"] -= 1
        with self.assertRaises(db.Invalid):
            luma.reading(policy, failed)


class Updates(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.snapshot = self.root / "snapshot"
        self.old = "1" * 40
        self.new = "2" * 40

    def write(self, name, text):
        path = self.snapshot / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def test_replay_only_affected_dependencies_and_check_license(self):
        deps = u.dependencies("dash")
        for path in set().union(*deps.values()):
            self.write(path, "fixture")
        with patch.object(u, "analyze", return_value={"classification": "hint"}) as analyze:
            lock, _ = u.snapshot("dash", self.snapshot, self.old)
            analyze.reset_mock()
            advanced, report = u.snapshot("dash", self.snapshot, self.new, lock)
            self.assertEqual(report["replayed"], [])
            self.assertEqual(advanced["jobs"], lock["jobs"])
            analyze.assert_not_called()
            name = u.FEED["dash"] + "shaders/compose_layout.hlsli"
            self.write(name, "new dependency contents")
            with self.assertRaisesRegex(db.Invalid, "pinned commit"):
                u.snapshot("dash", self.snapshot, self.old, lock)
            changed, report = u.snapshot("dash", self.snapshot, self.new, lock)
            self.assertEqual(report["replayed"], ["compose"])
            self.assertEqual(report["changed_paths"], [name])
            self.assertEqual(changed["jobs"]["motion"]["source_commit"], self.old)
            self.assertEqual(changed["jobs"]["compose"]["source_commit"], self.new)
            self.write("LICENSE", "license changed")
            with self.assertRaisesRegex(db.Invalid, "license change"):
                u.snapshot("dash", self.snapshot, self.new, lock)

    def test_review_only_diff_preserves_history_and_does_not_revive_a_withdrawal(self):
        # Project metadata and rules contain only JSON. No model, runtime or upstream sources are copied.
        for path in [*ROOT.glob("sources/*.json"), *ROOT.glob("data/rules/upstream-*.json"),
                     *ROOT.glob("data/reports/the-bridge-curse-*.json")]:
            u.dump(self.root / path.relative_to(ROOT), db.read_json(path))
        (self.root / "sources/luma-license.md").write_bytes((ROOT / "sources/luma-license.md").read_bytes())
        rid = "upstream-stray-dx11-taau-crc32"
        (self.root / "data/rules" / (rid + ".json")).unlink()
        u.dump(self.root / "data/revocations.json", [dict(rule_id=rid, revision=1, reason="withdrawn")])
        src = db.read_json(ROOT / "sources/nexus.json")
        changed = deepcopy(src)
        changed["commit"] = self.new
        changed["jobs"]["identity"]["source_commit"] = self.new
        out = self.root / "stage"
        with patch.object(u, "snapshot", return_value=(changed, {"changed_paths": ["temporal/scene_ue4_dx11.hpp"]})):
            report = u.run(self.root, {"nexus": self.snapshot}, {"nexus": self.new}, out)
        self.assertIn(rid, report["withdrawn"])
        self.assertFalse((out / "data/rules" / (rid + ".json")).exists())
        name = "upstream-stray-dx11-taa-crc32.json"
        before = db.read_json(self.root / "data/rules" / name)
        staged = db.read_json(out / "data/rules" / name)
        self.assertEqual(staged["revision"], before["revision"] + 1)
        self.assertEqual(staged["history"][-1]["digest"], db.digest(before))
        self.assertTrue(all(f["confidence"]["state"] == "learning" for f in staged["fields"]))
        with self.assertRaises(db.Invalid):
            u.run(self.root, {"nexus": self.snapshot}, {}, out)

    def test_reject_unverified_source_and_bad_arguments(self):
        with self.assertRaises(db.Invalid):
            u.keyed(["dash=a", "dash=b"])
        with self.assertRaises(db.Invalid):
            u.fetch(ROOT, {"dash": "latest"}, self.root / "new")
        self.snapshot.mkdir()
        with self.assertRaises(db.Invalid):
            u.snapshot("nexus", self.snapshot, self.old)
        self.assertNotIn("PSGetShaderResources", u.readers.compact(
            '/* PSGetShaderResources() */ const char *s="PSGetShaderResources()";'))


if __name__ == "__main__":
    unittest.main()
