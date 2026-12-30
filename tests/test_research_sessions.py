"""Session facts, proof identity and independent offline projection."""
from pathlib import Path
import sys
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_catalog import fixture
from test_import_cost import fixture as cost_fixture, stream
from test_project_research import compile_raw, read, source
import catalog as db
import import_nexus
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

    def test_measured_shader_binding_joins_source_without_borrowing_calibration(self):
        upstream = source(dict(kind="algorithm", field="jitter", value="texture-correction",
                               path="shader.hlsl", line=5, score=85), game="example", api=None, stage="ps")
        facts = upstream["jobs"]["layout"]["facts"]
        ref = projection.evidence_id(upstream["repository"], facts, facts["fields"][0])
        review = next(iter(self.review.values()))
        review["match"] = {"stage": "ps", "shader": dict(algorithm="crc32", hash="87654321"), "pass": "taa"}
        review["sources"]["shader.cbv"] = dict(path="capture.hpp", line=7, reviewed_fields=["jitter"])
        review["bindings"] = [dict(field="jitter", method="shader.cbv", format=0, value="uv--", words=[3, 48],
                                   detail=dict(semantic_evidence=ref, measurement={"frames": 8}))]
        measured = self.pinned(self.observation())
        self.assertEqual(sessions.extend(measured, measured), measured)
        result, _, _ = self.project([measured, upstream])
        self.assertEqual(result, self.project([upstream, measured])[0])
        by_field = {r["fields"][0]["field"]: r for r in result["rules"]}
        shader, motion = by_field["jitter"], by_field["motion"]
        self.assertEqual(motion["fields"][0]["confidence"]["verified_sessions"], 1)
        self.assertEqual((shader["game_id"], shader["match"]["scope"]), (None, "shader"))
        self.assertNotEqual(shader["layout"], self.layout)
        field, = shader["fields"]
        self.assertEqual((field["value"], field["words"]), ("uv--", [3, 48]))
        c = field["confidence"]
        self.assertEqual((c["state"], c["verified_sessions"]), ("confirmed", 0))
        self.assertEqual({s["project"] for s in shader["sources"]}, {sessions.PROJECT, upstream["repository"]})
        self.assertIn(ref, c["evidence_ids"])
        self.assertNotIn("capture", c["evidence_ids"])
        facts["fields"][0]["value"] = "other-units"
        with self.assertRaisesRegex(db.Invalid, "source evidence"):
            self.project([measured, upstream])
        summary = review["bindings"][0]["detail"]["measurement"]
        summary["frames"] = 0
        with self.assertRaisesRegex(db.Invalid, "reviewed capture"):
            self.raw()
        summary["frames"] = 8
        review["sources"]["shader.cbv"]["reviewed_fields"] = []
        with self.assertRaisesRegex(db.Invalid, "reviewed capture"):
            self.raw()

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


class SharedSessions(unittest.TestCase):
    def setUp(self):
        self.upstream = source(read("motion", 3, "srv.xy.ue4", format=11), read("depth", 2, format=0),
                               api="dx11", game="example", engine="Unity")
        data = fixture()
        data["rules"].clear()
        data["games"][0]["rule_ids"].clear()
        self.data, _ = compile_raw(self.upstream, data=data)
        self.rule, = self.data["rules"]
        self.report, = self.data["reports"]
        self.report.update(nexus_build="Nexus " + "c" * 8, game_build="123", settings={"catalog_version": 1})
        self.cost = cost_fixture()
        self.cost["identity"]["created"] = 1
        self.cost["context"].update(game="example", build="123")
        self.motion = dict(field="motion", binding="object_input", source="shared", direct=True,
                           layout=self.rule["layout"], method="shader.srv", format=11)
        self.depth = self.motion | dict(field="depth", binding="depth", format=21)
        self.streams = [stream(name, 8, self.motion, self.depth, motion="reconstructed")
                        for name in ("nr", "sr", "fg")]
        self.cost["periods"]["exterior"]["consumer_streams"] = self.streams
        self.report.update(import_nexus.extract("scene-feed-cost", self.cost, "exterior"))
        self.catalog = deepcopy(self.data)

    def receipts(self):
        self.report.update(import_nexus.extract("scene-feed-cost", self.cost, "exterior"))
        rows = [(self.report, self.cost, None, self.catalog, "exterior")]
        return {field["value"]: field["detail"]["samples"][0] for row in sessions.collect(rows, {})
                for field in row["fields"]}

    def study(self, directory, with_catalog=True):
        trial = {"period": "exterior"}
        for name, data in (("report", self.report), ("cost", self.cost), ("catalog", self.catalog)):
            if name == "catalog" and not with_catalog:
                continue
            path = Path(directory) / (name + ".json")
            path.write_bytes(db.canonical(data))
            trial[name] = str(path)
        with patch.object(sessions.subprocess, "check_output", return_value=b"source\n" * 350):
            return sessions.study({"commit": "c" * 40, "sessions": [trial]}, Path(directory))

    def test_study_without_learned_keeps_evidence_out_of_the_runtime_projection(self):
        with tempfile.TemporaryDirectory() as directory:
            unbound = self.study(directory, False)
            measured = self.study(directory)
        self.assertEqual(sessions.extend(unbound, measured), measured)
        self.assertEqual(sessions.extend(measured, unbound), measured)
        self.assertEqual(sessions.extend(measured, measured), measured)
        for key in (b'"words"', b"srv.xy.ue4", b"private", b'"pid"', b'"frames"', b'"created"'):
            self.assertNotIn(key, db.canonical(measured))
        raw = [self.upstream, measured]
        result, items, removed = projection.project(self.data, raw, "2026-12-29")
        self.assertEqual((result, removed), (self.data, []))
        index = db.parse(next(projection.research_outputs(raw, items, result))[1])
        job, = index["sources"][sessions.PROJECT].values()
        self.assertEqual(len(job["fields"]), 2)
        for link in job["fields"]:
            self.assertEqual((link["state"], link["rules"]), ("existing", [self.rule["rule_id"]]))
            event, = link["consumptions"]
            self.assertEqual((event["consumers"], event["report"], event["catalog_version"], event["revision"]),
                             (["fg", "nr", "sr"], "capture", 1, 1))
        self.assertEqual({f["consumptions"][0]["binding"] for f in job["fields"]}, {"object_input", "depth"})
        self.report["evidence_ids"].clear()
        with self.assertRaisesRegex(db.Invalid, "unrelated report"):
            projection.project(self.data, raw, "2026-12-29")

    def test_withdrawal_and_revision_keep_only_historical_links(self):
        with tempfile.TemporaryDirectory() as directory:
            measured = self.study(directory)
        changed = source(read("motion", 3, "srv.xy.ue4", format=11), read("depth", 1, format=0),
                         api="dx11", game="example", engine="Unity")
        updated, items = compile_raw(changed, measured, data=self.data)
        self.assertEqual(updated["rules"][0]["revision"], 2)
        for status in items[-2:]:
            self.assertEqual((status["state"], status["rules"], status["consumptions"][0]["revision"]),
                             ("hint", [], 1))
        retired, items = compile_raw(measured, data=updated)
        self.assertFalse(retired["rules"])
        self.assertTrue(all(s["consumptions"][0]["rule_id"] == self.rule["rule_id"] and not s["rules"] for s in items))

    def test_only_matching_catalog_game_build_scope_and_unique_readings_link(self):
        self.report["settings"].clear()
        self.assertTrue(all("rule_id" not in e for e in self.receipts().values()))
        self.cost["context"]["version"] = 1
        self.assertTrue(all(e["rule_id"] == self.rule["rule_id"] for e in self.receipts().values()))
        self.report["settings"]["catalog_version"] = 2
        self.assertTrue(all("rule_id" not in e for e in self.receipts().values()))
        self.report["settings"]["catalog_version"] = 1
        rule = self.catalog["rules"][0]
        rule["game_build"] = "456"
        self.assertTrue(all("rule_id" not in e for e in self.receipts().values()))
        rule["game_build"] = "123"
        alternate = deepcopy(rule)
        alternate["rule_id"] += "-other"
        alternate["fields"] = [dict(f, words=[7], format=21) for f in rule["fields"] if f["field"] == "depth"]
        self.catalog["rules"].append(alternate)
        receipts = self.receipts()
        self.assertNotIn("rule_id", receipts["depth"])
        self.assertEqual(receipts["object_input"]["rule_id"], rule["rule_id"])
        self.motion["format"] = 34
        self.assertNotIn("rule_id", self.receipts()["object_input"])
        self.catalog = None
        self.assertTrue(all("rule_id" not in e for e in self.receipts().values()))

    def test_shader_alias_requires_explicit_dxbc_pair_and_source_route(self):
        self.report.update(api="dx12", route="bridge")
        match = self.catalog["rules"][0]["match"]
        for apis in (["dx11"], ["dx12"]):
            match["apis"] = apis
            self.assertNotIn("rule_id", self.receipts()["depth"])
        match["apis"] = ["dx11", "dx12"]
        self.assertEqual(self.receipts()["depth"]["rule_id"], self.rule["rule_id"])
        match["routes"] = ["native"]
        self.assertNotIn("rule_id", self.receipts()["depth"])
        self.report.update(api="dx11", route="native")
        self.catalog["rules"][0]["api"] = "dx12"
        self.assertNotIn("rule_id", self.receipts()["depth"])

    def test_object_binding_does_not_establish_motion_or_decode(self):
        self.motion["binding"] = "motion"
        self.assertEqual(list(self.receipts()), ["depth"])
        self.motion["binding"] = "decode"
        for receipt in self.streams:
            receipt["motion"] = "discovered"
        self.assertNotIn("rule_id", self.receipts()["decode"])
        self.motion.update(binding="motion", source="local")
        self.assertEqual(list(self.receipts()), ["depth"])

    def test_engine_measurement_applies_to_its_release_and_keeps_hints(self):
        rule = fixture()["rules"][0]
        rule.update(game_id=None, match={"scope": "engine", "engine_version": "2022.3"})
        receipt = dict(field="motion", value="decode", method="motion.decode", format=34,
                       source="shared", direct=True)
        def hits(version):
            return list(sessions.matches(rule, self.report, rule["layout"], receipt, "Unity", version))
        self.assertTrue(hits("2022.3"))
        self.assertFalse(hits("2023.1"))
        self.assertFalse(hits(None))
        receipt.update(direct=False)
        self.assertTrue(hits(None))
        receipt.update(source="combined", direct=True)
        self.assertTrue(hits("2023.1"))

    def test_shared_native_dx11_recipe_is_also_read_on_the_bridge(self):
        self.catalog = fixture()
        rule = self.catalog["rules"][0]
        self.report.update(api="dx11", route="bridge")
        self.motion.update(layout=rule["layout"], method="motion.decode", binding="decode",
                           format=rule["fields"][0]["format"], source="shared")
        for s in self.streams:
            s.update(motion="discovered", rules=[self.motion])
        self.assertEqual(self.receipts()["decode"]["rule_id"], rule["rule_id"])
        rule["match"]["routes"] = ["native"]
        self.assertNotIn("rule_id", self.receipts()["decode"])
        rule["match"]["routes"].append("bridge")
        self.assertEqual(self.receipts()["decode"]["rule_id"], rule["rule_id"])
        self.report.update(route="carrier")
        self.assertNotIn("rule_id", self.receipts()["decode"])
        self.report.update(api="dx12", route="bridge")
        self.assertNotIn("rule_id", self.receipts()["decode"])

    def test_combined_family_use_does_not_create_new_proof(self):
        self.report.update(api="dx12", route="bridge")
        self.catalog = fixture()
        rule = self.catalog["rules"][0]
        rule.update(game_id=None, match=dict(scope="motion-family", apis=["dx12"], routes=["bridge"]))
        field = rule["fields"][0]
        field["confidence"].update(source="hint", state="learning", score=85, verified_sessions=0,
                                   evidence_ids=["family"], last_verified_at=None)
        self.motion.update(layout=rule["layout"], method="motion.decode", binding="decode",
                           format=field["format"], source="combined")
        for s in self.streams:
            s.update(motion="discovered", rules=[self.motion])
        self.assertEqual(self.receipts()["decode"]["rule_id"], rule["rule_id"])
        local = deepcopy(field)
        local.update(api="dx12", route="bridge", layout=rule["layout"])
        local["confidence"].update(source="local", evidence_ids=["proof-" + sessions.launch_key(99)])
        row, = sessions.collect([(self.report, self.cost, {"records": [local]}, self.catalog, "exterior")], {})
        self.assertEqual([f["kind"] for f in row["fields"]], ["consumption"])
        self.motion.update(source="shared")
        self.assertNotIn("rule_id", self.receipts()["decode"])
        self.motion.update(source="combined")
        rule["match"]["apis"] = ["dx11"]
        self.assertNotIn("rule_id", self.receipts()["decode"])


if __name__ == "__main__":
    unittest.main()
