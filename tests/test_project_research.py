"""Projection must be reproducible with the source archive absent."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import catalog as db
from contributions import revoke, revise
import project_research as project
from research import normalize

DAY = "2026-12-29"


def read(role, slot, value="srv", **options):
    return {"kind": "binding", "field": role, "path": "module/read.cpp", "line": slot + 1, "score": 98,
            "method": "shader." + value.split(".")[0], "value": value, "words": [slot], **options}


def source(*fields, key="layout", game="title", api="dx12", stage="cs", engine="Engine", **match):
    job = normalize({"id": key, "name": game, "game_id": game, "engine": engine, "license": "MIT", "api": api,
                     "route": "native", "paths": ["module/read.cpp"], "fields": list(fields),
                     "reason": "Declared in source", "match": {"pass": "taa", "stage": stage,
                           "shader": {"algorithm": "fnv1a32", "hash": "12345678"}, **match}})
    return {"repository": "example/adapter", "extractor": "example", "jobs": {
        key: {"source_commit": "f" * 40, "version": 2, "facts": job, "fact_digest": db.digest(job)}}}


def empty():
    return dict(schema_version=1, data_version=1, games=[], reports=[], rules=[], revocations=[])


def compile_raw(*raw, data=None, day=DAY):
    result, items, _ = project.project(data or empty(), raw, day)
    db.validate_catalog(result)
    return result, [s for *_, s in items]


class TestProjection(unittest.TestCase):
    def test_same_layout_across_titles_and_without_a_game_profile(self):
        rows = [source(read("motion", 4), key="a", game="game-a"),
                source(read("depth", 7), key="b", game="game-b", engine=None),
                source(read("jitter", 1, "ndc+-", method="shader.cbv", words=[1, 32]), key="c", game=None)]
        data, statuses = compile_raw(*rows)
        self.assertEqual(data, compile_raw(*reversed(rows))[0])
        self.assertEqual(len(data["rules"]), 1)
        rule = data["rules"][0]
        self.assertIsNone(rule["game_id"])
        self.assertTrue(all(g["rule_ids"] == [rule["rule_id"]] for g in data["games"] if g["game_id"] in ("game-a", "game-b")))
        self.assertEqual({f["field"] for f in rule["fields"]}, {"jitter", "depth", "motion"})
        self.assertTrue(all(f["confidence"]["verified_sessions"] == 0 for f in rule["fields"]))
        self.assertTrue(all(s["state"] == "direct" for s in statuses))
        self.assertEqual(rule["sources"][0]["extractor"], "research/example/2")

    def test_source_research_and_renderer_capability_are_independent(self):
        item = read("exposure-history", 3, detail={"source_space": "pre-tone-map", "lifetime": "until composite"})
        record = source(item, read("depth", 4, detail={"encoding": "linear"}), read("motion", 2))
        before = deepcopy(record)
        result, links = compile_raw(record)
        self.assertEqual([s["state"] for s in links], ["unmapped", "unmapped", "direct"])
        self.assertEqual([f["field"] for f in result["rules"][0]["fields"]], ["motion"])
        self.assertEqual(record, before)
        self.assertNotIn("source_space", str(result))
        # Evolving support for a method must not require reopening its community repository.
        exact = source(read("depth", 0, "srv.x.linear", format=41), api="dx11", stage="ps")
        with patch.object(project, "supported", return_value=False):
            old, _ = compile_raw(exact)
        new, _ = compile_raw(exact, data=old)
        self.assertFalse(old["rules"])
        self.assertEqual(new["rules"][0]["fields"][0]["value"], "srv.x.linear")

    def test_multiple_writes_and_reads_have_independent_semantics(self):
        result, statuses = compile_raw(source(read("history", 5), read("history", 0, "uav"),
                                              read("pass", 3, "uav", method="shader.output")))
        self.assertEqual(len(result["rules"]), 2)
        self.assertEqual(len({r["layout"] for r in result["rules"]}), 1)
        self.assertTrue(all(s["state"] == "direct" for s in statuses))
        self.assertNotEqual(statuses[0]["rules"], statuses[1]["rules"])

    def test_conflict_is_local_and_does_not_become_a_vote(self):
        rows = [source(read("depth", 3), read("color", 1)),
                source(read("depth", 2), key="alternative"),
                source(read("depth", 3), key="other-sighting")]
        result, statuses = compile_raw(*rows)
        self.assertEqual([s["state"] for s in statuses], ["learning", "direct", "learning", "learning"])
        self.assertEqual(len(result["rules"]), 2)
        self.assertEqual(result, compile_raw(*reversed(rows))[0])

    def test_revisions_reports_and_withdrawals_are_not_reversed_by_regeneration(self):
        record = source(read("depth", 1))
        first, _ = compile_raw(record)
        rule = first["rules"][0]
        prior = deepcopy(rule)
        c = rule["fields"][0]["confidence"]
        c.update(contradictions=1, state="learning", score=88, last_verified_at=DAY, verified_sessions=1)
        c["evidence_ids"].append("independent-report")
        revise(rule, prior, "Local contradiction under review")
        same, current = compile_raw(record, data=first, day="2027-01-01")
        self.assertEqual(same, first)
        self.assertEqual(current[0]["state"], "learning")
        changed, _ = compile_raw(source(read("depth", 4)), data=first)
        revised = changed["rules"][0]
        self.assertEqual(revised["revision"], rule["revision"] + 1)
        self.assertEqual(revised["history"][-1]["digest"], db.digest(rule))
        self.assertNotIn("independent-report", revised["fields"][0]["confidence"]["evidence_ids"])
        revoke(first, rule["rule_id"], rule["revision"], "Withdraw position")
        retired, links = compile_raw(record, data=first)
        self.assertFalse(retired["rules"])
        self.assertEqual(links[0]["state"], "blocked")
        retired["rules"] = [revised]
        refreshed, _ = compile_raw(source(read("depth", 4)), data=retired)
        self.assertEqual(refreshed["rules"], [revised])

    def test_source_type_and_score_are_not_sessions(self):
        raw = source(read("depth", 2, score=84), read("motion", 1, score=99))
        catalog, links = compile_raw(raw)
        confidence = {f["field"]: f["confidence"] for f in catalog["rules"][0]["fields"]}
        self.assertEqual(confidence["depth"]["state"], "learning")
        self.assertEqual(confidence["motion"]["score"], 95)
        self.assertEqual(confidence["motion"]["verified_sessions"], 0)
        raw["jobs"]["layout"]["facts"]["fields"][0]["research_confidence"]["score"] = 96
        updated, new_links = compile_raw(raw, data=catalog)
        self.assertEqual(links[0]["id"], new_links[0]["id"])
        self.assertEqual(updated["rules"][0]["revision"], 2)
        self.assertEqual(new_links[0]["state"], "direct")

    def test_unsupported_api_does_not_hide_available_reader(self):
        raw = source(read("depth", 1, "srv.w.linear"), api=None, shader_model="5.0")
        result, links = compile_raw(raw)
        self.assertEqual(result["rules"][0]["match"]["apis"], ["dx11"])
        self.assertEqual(links[0]["state"], "direct")

    def test_origin_uses_specific_file_license(self):
        record = source(read("motion", 2, license="LicenseRef-Other"))
        result, _ = compile_raw(record)
        self.assertEqual(result["rules"][0]["sources"][0]["license"], "LicenseRef-Other")


if __name__ == "__main__":
    unittest.main()
