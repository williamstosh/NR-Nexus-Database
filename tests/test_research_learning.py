"""Replay public motion audit facts independently of Learned and runtime evidence."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_catalog import fixture
from test_import_cost import fixture as cost_fixture
import catalog as db
import import_nexus
import project_research as projection
import research_learning as learning
import research_sessions as sessions


class MotionObservations(unittest.TestCase):
    def setUp(self):
        self.sample = cost_fixture()
        self.sample["identity"].update(qpc_frequency=1000, created=456)
        self.report = fixture()["reports"][0]
        self.proof = dict(layout="3100000000000001", format=34, event="proven", hint="engine",
                          turned=False, previous="start", phase=None, independently_proven=True,
                          start=5, end=8, elapsed_ms=3, pairs=12, skipped=58, expected=19, best=1, mismatch=True,
                          first_use={"sr": dict(sequence=234, qpc=9, depth="discovered", from_start_ms=4,
                                                from_decision_ms=1, private="not exported")})
        self.other = dict(self.proof, turned=True, pairs=4, expected=1, mismatch=False, start=4, end=7)
        del self.other["first_use"]
        self.direct = dict(self.proof, event="direct", hint="database", previous=None, phase="direct_database",
                           layout="3900000000000001", independently_proven=False, expected=1, mismatch=None,
                           pairs=0, skipped=0)
        self.sample["learning"] = dict(outcomes=[self.proof, self.other, self.direct])
        self.report.update(import_nexus.extract("scene-feed-cost", self.sample, "exterior"))
        self.row = {k: self.report[k] for k in ("game_id", "api", "route")}

    def readings(self, window="capture"):
        return list(learning.observations(self.report, self.sample, "exterior", window))

    def test_opt_in_preserves_distinct_overlapping_audits_and_the_direct_lookup(self):
        self.assertFalse(self.readings(None))
        self.assertFalse(self.readings("exterior"))
        first, second, direct = self.readings()
        self.assertEqual((first[0], first[1]["layout_scope"], direct[1]["layout_scope"]),
                         (second[0], "screen", "producer"))
        self.assertNotEqual(learning.field_key(first[1]), learning.field_key(second[1]))
        self.assertEqual((first[2]["expected"], first[2]["best"], first[2]["elapsed_ms"]), (19, 1, 3))
        self.assertTrue(first[2]["mismatch"])
        self.assertEqual(first[2]["start_ms"], 4)
        self.assertFalse(first[2]["in_report_period"])
        self.assertEqual(list(first[2]["first_use"]), ["sr"])
        self.assertTrue(second[1]["turned"])
        self.assertNotIn("first_use", second[2])
        self.assertTrue(second[2]["independently_proven"])
        self.assertFalse(direct[2]["independently_proven"])
        self.assertIsNone(direct[2]["mismatch"])
        for layout, recipe, event in (first, second, direct):
            item = learning.field(recipe, [event])
            db.public(item)
            for sensitive in (b"pid", b"created", b"sequence", b"qpc", b"private", b"proof-", b"calibration_id"):
                self.assertNotIn(sensitive, db.canonical(item))
            status = {}
            learning.link(self.row | {"layout": layout}, item, status, {"capture": self.report})
            self.assertEqual((status["state"], status["rules"]), ("algorithm", []))
            self.assertEqual(status["observations"][0]["consumers"], sorted(event.get("first_use", {})))
        del self.proof["independently_proven"]
        unscored = self.readings()[0][2]
        self.assertIsNone(unscored["independently_proven"])
        self.assertIsNone(unscored["mismatch"])
        self.sample.pop("learning")
        self.assertFalse(self.readings())

    def test_report_aliases_and_overlapping_windows_do_not_duplicate_a_decision(self):
        _, recipe, event = self.readings()[0]
        base = learning.field(recipe, [event])
        self.report["report_id"] = "second"
        self.sample["periods"]["short"] = dict(window=dict(name="short", start=5, end=10))
        _, _, alias = self.readings("short")[0]
        extra = learning.field(recipe, [alias])
        combined = learning.merge(base, extra)
        self.assertEqual(combined, learning.merge(extra, base))
        self.assertEqual(combined, learning.merge(combined, extra))
        self.assertEqual(combined, learning.field(recipe, [alias, event]))
        only, = combined["detail"]["samples"]
        self.assertEqual((only["report"], only["other_reports"], only["windows"]),
                         ("capture", ["second"], ["capture", "short"]))
        conflict = deepcopy(extra)
        conflict["detail"]["samples"][0]["pairs"] += 1
        with self.assertRaisesRegex(db.Invalid, "conflicting observations"):
            learning.merge(combined, conflict)
        with self.assertRaisesRegex(db.Invalid, "unrelated report"):
            learning.link(self.row, combined, {}, {"second": self.report})

    def test_offline_reprojection_only_adds_reverse_links(self):
        data = fixture()
        data["reports"] = [self.report]
        before = db.canonical(data)
        trial = self.report, self.sample, None, None, "exterior", "capture"
        jobs = {row["id"]: dict(version=1, facts=row, source_commit="a" * 40, fact_digest=db.digest(row))
                for row in sessions.collect([trial], {})}
        self.assertEqual(len(jobs), 2)
        raw = [dict(repository=sessions.PROJECT, extractor="research_sessions", jobs=jobs)]
        result, items, removed = projection.project(data, raw)
        db.validate_catalog(result)
        self.assertEqual((db.canonical(result), removed), (before, []))
        index = db.parse(next(projection.research_outputs(raw, items, result))[1])
        links = [item for row in index["sources"][sessions.PROJECT].values() for item in row["fields"]]
        self.assertEqual(len(links), 3)
        self.assertTrue(all(not link["rules"] and link["state"] == "algorithm" for link in links))
        self.assertEqual(sum(e["independently_proven"] for link in links for e in link["observations"]), 2)

    def test_invalid_associations_do_not_establish_independent_calibration(self):
        self.direct["independently_proven"] = True
        with self.assertRaisesRegex(db.Invalid, "invalid motion audit decision"):
            self.readings()
        self.direct["independently_proven"] = False
        self.proof["first_use"]["sr"]["qpc"] = 6
        with self.assertRaisesRegex(db.Invalid, "consumer"):
            self.readings()
        self.report["evidence_ids"].clear()
        with self.assertRaisesRegex(db.Invalid, "report mismatch"):
            self.readings()


if __name__ == "__main__":
    unittest.main()
