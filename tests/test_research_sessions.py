"""Session facts, proof identity and independent offline projection."""
from pathlib import Path
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_catalog import fixture
import catalog as db
import research_sessions as sessions
import research
import project_research as projection


class Sessions(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        previous = self.data["rules"].pop()
        self.data["games"][0]["rule_ids"] = []
        self.layout = previous["layout"]
        self.reading = previous["fields"][0]
        self.reading.update(api="dx11", route="native", layout=self.layout)
        self.report = self.data["reports"][0]
        self.report["game_build"] = "123"
        self.review = {"example/dx11/native/" + self.layout: {
            "engine": "Unity", "name": "Example", "settings": ["taa"],
            "sources": {"motion.decode": {"reviewed_fields": ["motion"]}}}}

    def observation(self, created=1, score=88, proof="proof-", other=0, used=False):
        item = deepcopy(self.reading)
        item["confidence"].update(source="local", score=score, evidence_ids=[
            proof + sessions.launch_key(other or created)])
        stream = dict(consumer="sr", frames=15, rules=[{
            k: item[k] for k in ("layout", "method", "field", "format")}])
        report = self.report
        if created != 1:
            report = self.report | dict(report_id=f"measurement-{created}")
            self.data["reports"].append(report)
        cost = dict(schema="scene-feed-cost/1", context={"game": "example", "build": "123"},
                    identity={"created": created, "pid": 23456},
                    periods={"capture": dict(consumer_streams=[stream] if used else [])})
        return report, cost, dict(records=[item])

    def raw(self, *rows):
        jobs = {}
        for row in sessions.collect(rows, self.review):
            jobs[row["id"]] = dict(facts=row, source_commit="0" * 40, version=1)
        return [dict(repository=sessions.PROJECT, extractor="research_sessions", jobs=jobs)]

    def project(self, raw):
        data, items, removed = projection.project(self.data, raw, "2026-12-29")
        db.validate_catalog(data)
        return data, [status["state"] for *_, status in items], removed

    def pinned(self, record, digit="0"):
        raw = self.raw(record)[0]
        files = {"LICENSE": "c" * 64}
        raw.update(commit=digit * 40, files=files, schema_version=research.SCHEMA)
        for job in raw["jobs"].values():
            job.update(source_commit=raw["commit"], paths=sorted(set(job["facts"]["paths"]) | {"LICENSE"}),
                       fact_digest=db.digest(job["facts"]))
            for path in job["facts"]["paths"]:
                files[path] = digit * 64
        for job in raw["jobs"].values():
            job["dependency_digest"] = research.fingerprint(job, files, research.group_digests(files))
        return research.check(raw, sessions.PROJECT, raw["commit"])

    def test_targeted_merge_retains_source_pins_and_independent_launches(self):
        first = self.pinned(self.observation())
        self.assertEqual(sessions.extend(first, first), first)
        second = self.pinned(self.observation(2, score=96))
        joined = sessions.extend(first, second)
        self.assertEqual(sessions.extend(joined, second), joined)
        self.assertEqual(len(joined["jobs"]), 1)
        self.assertEqual(self.project([joined])[0]["rules"][0]["fields"][0]["confidence"]["verified_sessions"], 2)
        third = self.pinned(self.observation(3, score=97), "1")
        merged = sessions.extend(joined, third)
        self.assertEqual(sessions.extend(merged, third), merged)
        self.assertEqual(sessions.extend(merged, merged), merged)
        projected = self.project([merged])[0]
        self.assertEqual(len(projected["rules"]), 1)
        rule = projected["rules"][0]
        self.assertEqual(rule["fields"][0]["confidence"]["verified_sessions"], 3)
        self.assertEqual({src["commit"] for src in rule["sources"]}, {"0" * 40, "1" * 40})
        old = next(j for j in merged["jobs"].values() if j.get("recorded_files"))
        old["recorded_files"]["LICENSE"] = "a" * 64
        with self.assertRaisesRegex(db.Invalid, "measurement sources"):
            research.check(merged, sessions.PROJECT, merged["commit"])

    def test_proofs_are_not_replayed_from_copied_caches(self):
        a = self.observation()
        b = self.observation(2, score=96, other=1, used=True)
        raw = self.raw(a, b)
        payload = db.canonical(raw)
        for sensitive in (b"proof-", b"created", b'"pid"', b"machine_id"):
            self.assertNotIn(sensitive, payload)
        result, states, _ = self.project(raw)
        c = result["rules"][0]["fields"][0]["confidence"]
        self.assertEqual((states, c["score"], c["verified_sessions"]), (["learning"], 88, 1))
        self.assertNotIn("measurement-2", c["evidence_ids"])
        with self.assertRaisesRegex(db.Invalid, "duplicate"):
            self.raw(a, a)

    def test_measured_correction_and_withdrawal(self):
        a = self.observation()
        self.data, _, _ = self.project(self.raw(a))
        b = self.observation(2, score=96.0)
        result, states, _ = self.project(self.raw(a, b))
        rule = result["rules"][0]
        self.assertEqual((states, rule["revision"]), (["direct"], 2))
        self.assertEqual(rule["fields"][0]["confidence"]["verified_sessions"], 2)
        self.data = result
        self.assertEqual(self.project(self.raw(a, b))[0], result)
        c = self.observation(3, proof="conflict-")
        result, states, _ = self.project(self.raw(a, b, c))
        self.assertEqual(states, ["learning"])
        self.assertEqual(result["rules"][0]["fields"][0]["confidence"]["contradictions"], 1)
        self.data["rules"] = []
        self.data["games"][0]["rule_ids"] = []
        self.data["revocations"] = [dict(rule_id=rule["rule_id"], revision=2, reason="Superseded")]
        result, states, _ = self.project(self.raw(a, b))
        self.assertEqual((result["rules"], states), ([], ["blocked"]))

    def test_unreviewed_scope_and_missing_reader_remain_raw(self):
        self.review = {}
        current = self.observation(score=96)
        data, states, _ = self.project(self.raw(current))
        self.assertEqual(states, ["learning"])
        self.assertEqual(data["rules"][0]["fields"][0]["confidence"]["score"], 90)
        current[2]["records"][0]["method"] = "novel.vector"
        raw = self.raw(current)
        data, states, _ = self.project(raw)
        self.assertEqual((data["rules"], states), ([], ["unmapped"]))
        self.assertIn(b"novel.vector", db.canonical(raw))

    def test_recorded_geometry_without_proof_is_only_a_hint(self):
        current = self.observation()
        current[2]["records"][0]["confidence"]["evidence_ids"] = ["located"]
        result, states, _ = self.project(self.raw(current))
        self.assertEqual((result["rules"], states), ([], ["hint"]))

    def test_fractional_local_score_survives_offline_without_rounding_up(self):
        raw = self.raw(self.observation(score=94.9))
        result, states, _ = self.project(raw)
        self.assertEqual(states, ["learning"])
        self.assertIn(b"94.9", db.canonical(raw))
        self.assertEqual(result["rules"][0]["fields"][0]["confidence"]["score"], 94)

    def test_source_and_report_must_refer_to_the_same_measurement(self):
        current = self.observation()
        current[1]["context"]["build"] = "456"
        with self.assertRaisesRegex(db.Invalid, "recording differ"):
            self.raw(current)
        current[1]["context"]["build"] = "123"
        raw = self.raw(current)
        self.report["source"] = "community"
        with self.assertRaisesRegex(db.Invalid, "unrelated report"):
            self.project(raw)


if __name__ == "__main__":
    unittest.main()
