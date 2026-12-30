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
    def test_dense_motion_is_explicit_and_preserves_the_source_view(self):
        dense = "srv.xy.uv++.dense.unjittered"
        for api, stage, fmt in (("dx11", "ps", 10), ("dx12", "cs", 34)):
            plain = source(read("motion", 2, "srv.xy.uv++"), api=api, stage=stage)
            before, _ = compile_raw(plain)
            old, = before["rules"]
            self.assertEqual(old["fields"][0]["value"], "srv.xy.uv++")
            typed = source(read("motion", 2, dense, format=fmt), api=api, stage=stage)
            updated, links = compile_raw(typed, data=before)
            rule, = updated["rules"]
            self.assertEqual((rule["layout"], rule["revision"]), (old["layout"], 2))
            self.assertEqual(rule["history"][0]["digest"], db.digest(old))
            field, = rule["fields"]
            self.assertEqual((field["value"], field["format"], field["words"]), (dense, fmt, [2]))
            self.assertEqual((links[0]["state"], field["confidence"]["verified_sessions"]), ("direct", 0))
            self.assertEqual(compile_raw(typed, data=updated)[0], updated)
        for value in ("srv.xy.uv++.dense", "srv.xy.ue4.dense.unjittered", dense + ".unknown"):
            result, links = compile_raw(source(read("motion", 2, value)))
            self.assertFalse(result["rules"])
            self.assertEqual(links[0]["reason"], project.REASONS["unsupported"])

    def test_mapped_depth_keeps_its_register_space_and_evidence_grade(self):
        z = read("depth", 39, words=[39, 36], method="shader.srv.space", score=91)
        for stage in ("ps", "cs"):
            record = source(z, read("motion", 5), stage=stage, **{"pass": "scene-read"})
            data, items = compile_raw(record)
            rule, = data["rules"]
            self.assertEqual(rule["match"]["routes"], ["native", "bridge"])
            depth = next(f for f in rule["fields"] if f["field"] == "depth")
            self.assertEqual((depth["method"], depth["words"]), ("shader.srv.space", [39, 36]))
            self.assertEqual(depth["confidence"]["score"], 90)
            self.assertEqual([item["state"] for item in items], ["learning", "direct"])
        for api, modified in (("dx11", z), ("dx12", dict(z, method="shader.srv")),
                              ("dx12", dict(z, words=[39])), ("dx12", dict(z, field="motion"))):
            data, items = compile_raw(source(modified, api=api))
            self.assertFalse(data["rules"])
            self.assertEqual(items[0]["reason"], project.REASONS["unsupported"])
        defaults, _ = compile_raw(source(dict(z, words=[39, 0])), source(read("depth", 39), key="plain"))
        rule, = defaults["rules"]
        depth, = rule["fields"]
        self.assertEqual((depth["method"], depth["words"]), ("shader.srv", [39]))
        self.assertEqual(len(depth["confidence"]["evidence_ids"]), 2)

    def test_sampling_extent_joins_the_same_draw_across_sources(self):
        size = dict(read("dimensions", 0, "float2"), method="shader.cbv", words=[0, 424])
        light = source(size, key="lighting", stage="ps", **{"pass": "spotlight"})
        only, items = compile_raw(light)
        self.assertFalse(only["rules"])
        self.assertEqual(items[0]["reason"], project.REASONS["extent"])
        z = source(read("depth", 0), key="geometry", stage="ps", **{"pass": "scene-read"})
        data, _ = compile_raw(light, z)
        self.assertEqual({f["field"] for f in data["rules"][0]["fields"]}, {"depth", "dimensions"})
        self.assertEqual(data, compile_raw(z, light)[0])
        temporal, _ = compile_raw(source(size, stage="ps"))
        self.assertEqual(temporal["rules"][0]["fields"][0]["words"], [0, 424])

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

    def test_equal_unproven_conflict_preserves_established_source_reading(self):
        primary = source(read("motion", 2, "srv.xy.uv++"), read("color", 1))
        conflicting = source(read("motion", 3, "srv.xy.uv++"), key="conflicting")
        conflicting["repository"] = "example/independent-adapter"
        baseline, _ = compile_raw(primary)
        old, = baseline["rules"]
        original = db.index(old["fields"], "field")["motion"]
        self.assertEqual(original["confidence"]["verified_sessions"], 0)
        self.assertEqual(old["match"].get("reviewed_fields"), None)
        self.assertEqual(original["confidence"]["state"], "confirmed")
        result, links = compile_raw(primary, conflicting, data=baseline)
        rules = db.index(result["rules"], "rule_id")
        self.assertEqual(rules[old["rule_id"]], old)
        alternate, = [r for r in result["rules"] if r["rule_id"] != old["rule_id"]]
        self.assertEqual(alternate["fields"][0]["words"], [3])
        self.assertEqual(alternate["fields"][0]["confidence"]["state"], "learning")
        self.assertEqual([s["state"] for s in links], ["direct", "direct", "learning"])
        self.assertEqual(links[-1]["reason"], project.REASONS["disputed"])
        self.assertEqual(compile_raw(conflicting, primary, data=result)[0], result)
        # A fact that is no longer source-equivalent must not inherit a
        # previously confirmed grade merely because its slot still matches.
        weak = source(read("motion", 2, "srv.xy.uv++", score=84), read("color", 1))
        downgraded, _ = compile_raw(weak, conflicting, data=baseline)
        current = db.index(db.index(downgraded["rules"], "rule_id")[old["rule_id"]]["fields"], "field")
        self.assertEqual(current["motion"]["confidence"]["state"], "learning")
        # A real source revision replaces the formerly equivalent binding.
        # Project that changed Raw input rather than patching the result.
        changed = source(read("motion", 3, "srv.xy.uv++"), read("color", 1))
        changed["jobs"]["layout"]["source_commit"] = "e" * 40
        updated, _ = compile_raw(changed, conflicting, data=result)
        updated_rules = db.index(updated["rules"], "rule_id")
        self.assertNotIn("motion", db.index(updated_rules[old["rule_id"]]["fields"], "field"))
        self.assertEqual(updated_rules[alternate["rule_id"]]["fields"][0]["confidence"]["state"], "confirmed")

        # A real correction/revocation of the established read is not vetoed
        # by the preservation rule, nor is a different scope inherited.
        revised = deepcopy(result)
        rule = db.index(revised["rules"], "rule_id")[old["rule_id"]]
        prior = deepcopy(rule)
        confidence = db.index(rule["fields"], "field")["motion"]["confidence"]
        confidence.update(source="nexus", state="learning", score=88,
                          contradictions=1, verified_sessions=1, last_verified_at=DAY)
        confidence["evidence_ids"].append("independent-report")
        revise(rule, prior, "Recorded contradiction for the original binding")
        corrected, _ = compile_raw(primary, conflicting, data=revised)
        self.assertEqual(db.index(corrected["rules"], "rule_id")[old["rule_id"]], rule)

        revoke(revised, old["rule_id"], rule["revision"], "Withdraw contradicted reading")
        withdrawn, _ = compile_raw(primary, conflicting, data=revised)
        self.assertNotIn(old["rule_id"], db.index(withdrawn["rules"], "rule_id"))

        different, _ = compile_raw(source(read("motion", 2, "srv.xy.uv++"), game="title", engine="Different engine"),
                                   source(read("motion", 3, "srv.xy.uv++"), key="conflicting", engine="Different engine"),
                                   data=baseline)
        self.assertTrue(all(f["confidence"]["state"] == "learning"
                            for r in different["rules"] for f in r["fields"]))
    def test_explicit_review_follows_only_the_reviewed_reading(self):
        initial = source(read("depth", 0), read("color", 1, score=84))
        data, _ = compile_raw(initial)
        rule = data["rules"][0]
        before = deepcopy(rule)
        depth = db.index(rule["fields"], "field")["depth"]["confidence"]
        depth.update(state="learning", score=84, last_verified_at=None)
        revise(rule, before, "Hold direct use pending a binding review")
        self.assertEqual(rule["layout"], before["layout"])
        self.assertEqual(rule["match"]["reviewed_fields"], {"depth": 2})
        self.assertEqual(compile_raw(initial, data=data, day="2027-01-01")[0], data)
        # A second source corroborates the held field. The unrelated color
        # binding can independently graduate, with no review flag of its own.
        stronger = source(read("depth", 0), read("color", 1))
        extra = source(read("depth", 0), key="additional")
        refreshed, statuses = compile_raw(stronger, extra, data=data)
        rule = refreshed["rules"][0]
        fields = db.index(rule["fields"], "field")
        self.assertEqual([s["state"] for s in statuses], ["learning", "direct", "learning"])
        self.assertEqual(fields["depth"]["confidence"]["score"], 84)
        self.assertEqual(len(fields["depth"]["confidence"]["evidence_ids"]), 2)
        self.assertEqual(fields["color"]["confidence"]["state"], "confirmed")
        self.assertEqual(rule["match"]["reviewed_fields"], {"depth": 2})
        self.assertEqual(compile_raw(stronger, extra, data=refreshed)[0], refreshed)
        replaced, _ = compile_raw(source(read("depth", 3), read("color", 1)), data=refreshed)
        self.assertNotIn("reviewed_fields", replaced["rules"][0]["match"])
        self.assertEqual(db.index(replaced["rules"][0]["fields"], "field")["depth"]["confidence"]["score"], 96)

    def test_ranking_does_not_reassign_ids_or_move_a_review(self):
        first = source(read("depth", 0), read("depth", 2, score=90))
        data, _ = compile_raw(first)
        primary, alternate = data["rules"]
        prior = deepcopy(primary)
        primary["fields"][0]["confidence"].update(state="learning", score=80, last_verified_at=None)
        revise(primary, prior, "Verify resource type")
        self.assertNotIn("reviewed_fields", alternate["match"])
        flipped = source(read("depth", 2), read("depth", 0, score=84))
        refreshed, links = compile_raw(flipped, data=data)
        self.assertEqual(refreshed["rules"][0], primary)
        new_alt = refreshed["rules"][1]
        self.assertEqual(new_alt["rule_id"], alternate["rule_id"])
        self.assertEqual(new_alt["fields"][0]["words"], [2])
        self.assertEqual(new_alt["fields"][0]["confidence"]["state"], "confirmed")
        self.assertEqual([s["rules"] for s in links], [[alternate["rule_id"]], [primary["rule_id"]]])
        self.assertEqual(compile_raw(flipped, data=refreshed)[0], refreshed)

    def test_report_name_does_not_turn_it_into_a_retired_source_fact(self):
        data, _ = compile_raw(source(read("depth", 0)))
        rule = data["rules"][0]
        prior = deepcopy(rule)
        rule["fields"][0]["confidence"]["evidence_ids"].append("raw-observation")
        revise(rule, prior, "Attach an observation", reviewed=False)
        updated, _ = compile_raw(source(read("depth", 0), key="new-location"))
        new = updated["rules"][0]
        facts = list(new["fields"][0]["confidence"]["evidence_ids"])
        project.reconcile({new["rule_id"]: new}, {rule["rule_id"]: rule}, DAY, {"raw-observation"})
        self.assertEqual(new["fields"][0]["confidence"]["evidence_ids"], facts + ["raw-observation"])
        self.assertNotIn("reviewed_fields", new["match"])

    def test_withdrawn_alternative_never_fills_the_primary_slot(self):
        original = source(read("depth", 0), read("depth", 2, score=90), read("color", 1))
        data, _ = compile_raw(original)
        primary, alternate = data["rules"]
        revoke(data, alternate["rule_id"], 1, "Withdraw the secondary reading")
        only_alt = source(read("depth", 2), read("color", 1))
        refreshed, links = compile_raw(only_alt, data=data)
        self.assertEqual([s["state"] for s in links], ["blocked", "direct"])
        self.assertEqual([r["rule_id"] for r in refreshed["rules"]], [primary["rule_id"]])
        self.assertEqual([f["field"] for f in refreshed["rules"][0]["fields"]], ["color"])
        self.assertEqual(refreshed["revocations"], data["revocations"])
        restored, links = compile_raw(original, data=refreshed)
        self.assertEqual([s["state"] for s in links], ["direct", "blocked", "direct"])
        self.assertEqual(restored["rules"][0]["fields"], primary["fields"])

    def test_withdrawn_primary_cannot_escape_under_an_alternative_id(self):
        data, _ = compile_raw(source(read("depth", 0), read("depth", 2, score=90)))
        primary, alternate = data["rules"]
        revoke(data, primary["rule_id"], 1, "Withdraw the original reading")
        flipped = source(read("depth", 2), read("depth", 0, score=84))
        refreshed, links = compile_raw(flipped, data=data)
        self.assertEqual([s["state"] for s in links], ["direct", "blocked"])
        self.assertEqual([r["rule_id"] for r in refreshed["rules"]], [alternate["rule_id"]])
        self.assertEqual(refreshed["revocations"], data["revocations"])
        self.assertEqual(compile_raw(flipped, data=refreshed)[0], refreshed)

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
