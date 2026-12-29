"""Cross-batch event provenance. No player identity, game log or network required."""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_catalog
import test_research_sessions
import calibration
import catalog as db
import contributions as review
import project_research
import research
import research_sessions


def proposal(name, events, *, build=None):
    obj = test_catalog.proposal(name)
    rule = obj["rules"][0]
    rule["game_build"] = obj["report"]["game_build"] = build
    rule["match"]["calibrations"] = [
        calibration.stamp(rule, rule["fields"][0], key * 32, outcome) for key, outcome in events]
    return obj


def field(data):
    return data["rules"][0]["fields"][0]["confidence"]


class Evidence(unittest.TestCase):
    def setUp(self):
        self.t = test_research_sessions.Sessions()
        self.t.setUp()

    def capture(self, created, id_char, **kwargs):
        row = self.t.observation(created, **kwargs)
        item = row[2]["records"][0]
        item["calibrations"] = {item["confidence"]["evidence_ids"][0]: id_char * 32}
        return row

    def test_private_launch_proof_join_and_legacy_aliases(self):
        a = self.t.observation()
        b = deepcopy(a)
        b[0]["report_id"] = "another-name"
        self.t.data["reports"].append(b[0])
        first = self.t.pinned(a)
        self.assertNotIn(b'"event_id"', db.canonical(first))
        for digit in ("0", "1"):
            merged = research_sessions.extend(first, self.t.pinned(b, digit))
            result = field(self.t.project([merged])[0])
            self.assertEqual((result["verified_sessions"], result["score"]), (1, 88))
        second = self.t.observation(2)
        result = field(self.t.project(self.t.raw(a, second))[0])
        self.assertEqual((result["verified_sessions"], result["score"]), (2, 96))

    def test_review_of_one_measurement_does_not_vouch_for_others_in_the_same_job(self):
        trusted = self.t.pinned(self.capture(1, "1"))
        self.t.review = {}
        feedback = self.t.pinned(self.capture(2, "2", score=98))
        doubt = self.t.pinned(self.capture(3, "3", proof="conflict-"))
        unreviewed = research_sessions.extend(feedback, doubt)
        for before, after in ((trusted, unreviewed), (unreviewed, trusted)):
            combined = research_sessions.extend(before, after)
            c = field(self.t.project([combined])[0])
            self.assertEqual((c["verified_sessions"], c["contradictions"], c["score"]), (1, 0, 88))
            self.assertEqual(research_sessions.extend(combined, combined), combined)

    def test_same_observation_across_batches_different_names_and_cached_scores(self):
        a = self.capture(1, "a")
        renamed = self.capture(2, "a", score=96)
        carried = self.capture(3, "a", score=96, other=1, used=True)
        new = self.capture(4, "b")
        merged = self.t.pinned(a)
        for item in (renamed, carried):
            merged = research_sessions.extend(merged, self.t.pinned(item, "1"))
            c = field(self.t.project([merged])[0])
            self.assertEqual((c["score"], c["verified_sessions"]), (88, 1))
        merged = research_sessions.extend(merged, self.t.pinned(new, "2"))
        data = self.t.project([merged])[0]
        self.assertEqual((field(data)["score"], field(data)["verified_sessions"]), (96, 2))
        self.assertNotIn(b"proof-", db.canonical(merged))
        self.assertNotIn(b'"event_id"', db.canonical(data))

    def test_new_build_keeps_its_own_calibration(self):
        a = self.capture(1, "a")
        b = self.capture(2, "b")
        b[0]["game_build"] = b[1]["context"]["build"] = "456"
        result = self.t.project(self.t.raw(a, b))[0]
        self.assertEqual({r["game_build"] for r in result["rules"]}, {"123", "456"})
        for rule in result["rules"]:
            self.assertEqual(rule["fields"][0]["confidence"]["verified_sessions"], 1)

    def test_retired_build_cannot_take_another_builds_id(self):
        original = self.capture(1, "a")
        original[0]["game_build"] = original[1]["context"]["build"] = "456"
        self.t.data = self.t.project(self.t.raw(original))[0]
        other = self.capture(2, "b")
        other[0]["game_build"] = "123"
        raw = self.t.raw(other, original)
        self.t.data = self.t.project(raw)[0]
        prior = {r["game_build"]: r for r in self.t.data["rules"]}
        for obsolete in ("456", "123"):
            with self.subTest(build=obsolete):
                data = deepcopy(self.t.data)
                review.revoke(data, prior[obsolete]["rule_id"], prior[obsolete]["revision"], "Withdraw one build")
                result = project_research.project(data, raw)[0]
                self.assertEqual(result, data)
                db.validate_catalog(result)

    def test_manual_score_keeps_new_measurements_and_dates(self):
        a = self.capture(1, "a")
        self.t.data = self.t.project(self.t.raw(a))[0]
        rule = self.t.data["rules"][0]
        original = deepcopy(rule)
        field(self.t.data)["score"] = 72
        review.revise(rule, original, "Manual review")
        b = self.capture(2, "b")
        b[0]["date"] = "2026-12-30"
        raw = self.t.raw(a, b)
        result = self.t.project(raw)[0]
        c = field(result)
        self.assertEqual((c["score"], c["verified_sessions"], c["last_verified_at"]), (72, 2, "2026-12-30"))
        self.assertEqual(project_research.project(result, raw)[0], result)

    def test_one_capture_with_two_report_aliases_and_subsequent_community_review(self):
        first = self.capture(1, "a")
        second = deepcopy(first)
        second[0]["report_id"] = "second"
        ids = second[2]["records"][0]["calibrations"]
        ids[next(iter(ids))] = "b" * 32
        self.t.data["reports"].append(second[0])
        for raw in (self.t.raw(first, second), [research_sessions.extend(
                self.t.pinned(first), self.t.pinned(second, "1"))]):
            data = self.t.project(raw)[0]
            request = review.normalize(proposal("alias", [("b", "proof")], build="123"))
            review.merge(data, request)
            approvals = {}
            calibration.accept(request, [request["rules"][0]["match"]["calibrations"][0]["digest"]],
                               approvals, {})
            reports = db.index(data["reports"], "report_id")
            calibration.aggregate(data["rules"], reports, calibration.review_index(approvals, reports, {}))
            for current in [data, project_research.project(data, raw, approvals=approvals)[0]]:
                self.assertEqual((field(current)["verified_sessions"], field(current)["score"]), (1, 88))

    def test_historical_alias_does_not_add_weight_on_the_next_review(self):
        # Three legacy captures, one identified capture exported twice, then
        # a new independent observation. Keep both aliases for future joins.
        rows = [self.t.observation(i) for i in (1, 2, 3)]
        identified = self.capture(4, "a")
        alias = deepcopy(identified)
        alias[0]["report_id"] = "other-export"
        ids = alias[2]["records"][0]["calibrations"]
        ids[next(iter(ids))] = "b" * 32
        self.t.data["reports"].append(alias[0])
        raw = self.t.raw(*rows, identified, alias)
        data = self.t.project(raw)[0]
        self.assertEqual((field(data)["verified_sessions"], field(data)["score"]), (4, 97))
        item = review.normalize(proposal("next", [("b", "proof"), ("c", "proof")], build="123"))
        review.merge(data, item)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = research.target(root / research.DIRECTORY, research_sessions.PROJECT)
            db.write_atomic(path, review.pretty(raw[0]))
            generated = {}
            requested = [e["digest"] for e in item["rules"][0]["match"]["calibrations"]]
            review.review_calibrations(root, data, item, requested, generated)
            approvals = db.parse(generated[str(calibration.REVIEWS)])["reviews"]
        replayed = project_research.project(data, raw, approvals=approvals)[0]
        for result in (data, replayed):
            db.validate_catalog(result)
            c = field(result)
            self.assertEqual((c["verified_sessions"], c["score"]), (5, 98))
            self.assertEqual(sum(k.startswith(calibration.VERIFIED) for k in c["evidence_ids"]), 3)
        self.assertEqual(project_research.project(replayed, raw, approvals=approvals)[0], replayed)

    def test_independent_ids_despite_identical_metrics_and_digest_validation(self):
        a, b = self.capture(1, "a"), self.capture(2, "b")
        for report in (a[0], b[0]):
            report["evidence_ids"] = ["nexus-scene-feed-cost-" + "0" * 24]
        raw = self.t.raw(a, b)
        self.assertEqual(field(self.t.project(raw)[0])["verified_sessions"], 2)
        job = next(iter(raw[0]["jobs"].values()))
        job["facts"]["fields"][0]["detail"]["samples"][0]["digest"] = "0" * 64
        with self.assertRaisesRegex(db.Invalid, "differs"):
            self.t.project(raw)

    def test_legacy_backfill_only_with_a_real_join(self):
        a, b = self.t.observation(), self.t.observation(2)
        for report in (a[0], b[0]):
            report["evidence_ids"] = ["nexus-scene-feed-cost-" + "0" * 24]
        raw = self.t.raw(a, b)
        row = next(iter(raw[0]["jobs"].values()))["facts"]
        row["fields"][0]["detail"]["samples"][0].pop("capture_digest")
        self.assertEqual(field(self.t.project(raw)[0])["verified_sessions"], 1)

    def test_identity_recovery_keeps_prior_trust_and_removes_duplicate_weight(self):
        for outcome, expected in (("proof", (98, 1, 0)), ("conflict", (55, 0, 1))):
            with self.subTest(outcome=outcome):
                self.t.setUp()
                old = self.t.pinned(self.t.observation(score=98, proof=outcome + "-"))
                fresh = self.t.pinned(self.capture(1, "a", score=98, proof=outcome + "-"))
                if outcome == "proof":
                    self.assertEqual(field(self.t.project([fresh])[0])["score"], 88)
                data = self.t.project([old])[0]
                submission = review.normalize(proposal("same", [("a", outcome)], build="123"))
                review.merge(data, submission)
                approvals = {}
                calibration.accept(submission, [submission["rules"][0]["match"]["calibrations"][0]["digest"]],
                                   approvals, {})
                data = project_research.project(data, [old], approvals=approvals)[0]
                recovered = [research_sessions.extend(old, fresh)]
                result = project_research.project(data, recovered, approvals=approvals)[0]
                c = field(result)
                self.assertEqual((c["score"], c["verified_sessions"], c["contradictions"]), expected)
                self.assertEqual(result, project_research.project(result, recovered, approvals=approvals)[0])

    def test_provisional_score_is_not_an_independent_observation(self):
        row = self.capture(1, "a", score=98)
        first = self.t.pinned(row)
        data = self.t.project([first])[0]
        submission = review.normalize(proposal("second", [("b", "proof")], build="123"))
        review.merge(data, submission)
        approvals = {}
        calibration.accept(submission, [submission["rules"][0]["match"]["calibrations"][0]["digest"]],
                           approvals, {})
        confirmed = project_research.project(data, [first], approvals=approvals)[0]
        self.assertEqual(field(confirmed)["score"], 96)
        alias = deepcopy(row)
        alias[0]["report_id"] = "same-capture"
        events = alias[2]["records"][0]["calibrations"]
        events[next(iter(events))] = "b" * 32
        confirmed["reports"].append(alias[0])
        raw = [research_sessions.extend(first, self.t.pinned(alias, "1"))]
        result = project_research.project(confirmed, raw, approvals=approvals)[0]
        self.assertEqual((field(result)["score"], field(result)["verified_sessions"]), (88, 1))
        self.assertEqual(project_research.project(result, raw, approvals=approvals)[0], result)

    def test_store_build_and_exe_version_are_two_views_of_one_proof(self):
        for version in ("5.6.5.34324", None):
            for community_first in (False, True):
                with self.subTest(version=version, community_first=community_first):
                    self.t.setUp()
                    a = self.capture(1, "a")
                    a[2]["producer_build"] = version
                    raw = self.t.raw(a)
                    record = next(iter(raw[0]["jobs"].values()))["facts"]["fields"][0]["detail"]["samples"][0]
                    self.assertEqual(record["producer_build"], version)
                    self.assertEqual(a[0]["game_build"], "123")
                    submission = review.normalize(proposal("shared", [("a", "proof")], build=version))
                    wire = submission["rules"][0]["match"]["calibrations"][0]
                    self.assertEqual(record["digest"], wire["digest"])
                    data = self.t.data if community_first else self.t.project(raw)[0]
                    review.merge(data, submission)
                    reports = db.index(data["reports"], "report_id")
                    registry = calibration.recorded_events(raw, reports)
                    approvals = {}
                    calibration.accept(submission, [wire["digest"]], approvals, registry)
                    calibration.aggregate(data["rules"], reports, calibration.review_index(approvals, reports, {}))
                    result = project_research.project(data, raw, approvals=approvals)[0]
                    db.validate_catalog(result)
                    self.assertEqual(len(result["rules"]), 1)
                    self.assertEqual(result["rules"][0]["game_build"], "123")
                    self.assertEqual((field(result)["verified_sessions"], field(result)["score"]), (1, 88))
                    self.assertEqual(result, project_research.project(result, raw, approvals=approvals)[0])
                    self.assertEqual(len(result["reports"]), 2)

    def test_alternate_report_version_cannot_duplicate_a_raw_event(self):
        store = self.capture(1, "1")
        store[2]["producer_build"] = "1.2.3"
        file = deepcopy(store)
        file[0].update(report_id="different-report", game_build="1.2.3")
        file[1]["context"]["build"] = "1.2.3"
        self.t.data["reports"].append(file[0])
        for first, second in ((store, file), (file, store)):
            a, b = self.t.pinned(first), self.t.pinned(second, "1")
            prior = self.t.project([a])[0]
            data = project_research.project(prior, [research_sessions.extend(a, b)])[0]
            db.validate_catalog(data)
            self.assertEqual(len(data["rules"]), 1)
            self.assertEqual(data["rules"][0]["game_build"], first[0]["game_build"])
            self.assertEqual(field(data)["verified_sessions"], 1)

    def test_store_and_exe_alias_does_not_merge_unrelated_builds(self):
        for community_first in (False, True):
            with self.subTest(community_first=community_first):
                self.t.setUp()
                a = self.capture(1, "a")
                a[0]["settings"]["producer_build"] = "5.6.5.34324"
                raw = self.t.raw(a)
                submission = review.normalize(proposal("shared", [("a", "proof"), ("b", "proof")],
                                                       build="5.6.5.34324"))
                data = self.t.data if community_first else self.t.project(raw)[0]
                review.merge(data, submission)
                reports = db.index(data["reports"], "report_id")
                approvals = {}
                calibration.accept(submission, [e["digest"] for e in submission["rules"][0]["match"]["calibrations"]],
                                   approvals, calibration.recorded_events(raw, reports))
                calibration.aggregate(data["rules"], reports, calibration.review_index(approvals, reports, {}))
                result = project_research.project(data, raw, approvals=approvals)[0]
                db.validate_catalog(result)
                self.assertEqual({r["game_build"]: r["fields"][0]["confidence"]["verified_sessions"]
                                  for r in result["rules"]}, {"123": 1, "5.6.5.34324": 1})
                self.assertEqual(result, project_research.project(result, raw, approvals=approvals)[0])

    def test_report_and_maintainer_see_the_same_calibration(self):
        a = self.capture(1, "a")
        raw = self.t.raw(a)
        data = self.t.project(raw)[0]
        submission = review.normalize(proposal("shared", [("a", "proof"), ("b", "proof")], build="123"))
        review.merge(data, submission)
        registry = calibration.recorded_events(raw, db.index(data["reports"], "report_id"))
        approvals = {}
        calibration.accept(submission, [e["digest"] for e in submission["rules"][0]["match"]["calibrations"]],
                           approvals, registry)
        new = project_research.project(data, raw, approvals=approvals)[0]
        c = field(new)
        self.assertEqual((c["verified_sessions"], c["score"]), (2, 96))
        self.assertEqual(new, project_research.project(new, raw, approvals=approvals)[0])
        db.validate_catalog(new)


class Community(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        data = test_catalog.fixture()
        data["games"][0]["rule_ids"] = []
        data["rules"] = []
        for rel, item in review.files(data):
            db.write_atomic(self.root / "data" / rel, review.pretty(item))

    def submit(self, item, verify=()):
        data = review.normalize(item)
        self.assertEqual(review.normalize(data), data)
        claims = data["rules"][0]["match"].get("calibrations", [])
        generated = {}
        with review.edit(self.root, generated=generated) as current:
            review.merge(current, data)
            if verify:
                review.review_calibrations(self.root, current, data,
                                           [claims[i]["digest"] for i in verify], generated)
        return db.load_catalog(self.root)

    def test_engine_review_survives_a_recompile_and_keeps_the_input_immutable(self):
        data = db.load_catalog(self.root)
        game = data["games"][0]
        game["engine_version"] = "2022.3"
        data["games"].append(dict(game, game_id="second", app_id="456", executables=["Other.exe"], rule_ids=[]))
        engine = test_catalog.fixture()["rules"][0]
        engine.update(rule_id="generic", game_id=None, settings=[],
                      match=dict(scope="engine", engine_version="2022.3"))
        engine["fields"][0]["confidence"].update(source="hint", state="learning", score=72, verified_sessions=0,
                                                  last_verified_at=None, evidence_ids=["initial-layout"])
        data["rules"].append(engine)
        for rel, item in review.files(data):
            db.write_atomic(self.root / "data" / rel, review.pretty(item))
        self.submit(proposal("first", [("1", "proof")], build="123"), [0])
        second = proposal("second-game", [("2", "proof")], build="456")
        second["report"]["game_id"] = "second"
        rule = second["rules"][0]
        rule.update(rule_id="other", game_id="second")
        rule["match"]["calibrations"] = [calibration.stamp(rule, rule["fields"][0], "2" * 32, "proof")]
        data = self.submit(second, [0])
        generic = db.index(data["rules"], "rule_id")["generic"]
        c = generic["fields"][0]["confidence"]
        self.assertEqual((c["score"], c["verified_sessions"], generic["revision"]), (96, 2, 3))
        approvals = calibration.load(self.root)
        before = deepcopy(data)
        fresh = project_research.project(data, [], approvals=approvals)[0]
        self.assertEqual(data, before)
        self.assertEqual(db.index(fresh["rules"], "rule_id")["generic"], generic)
        self.assertEqual(fresh, project_research.project(fresh, [], approvals=approvals)[0])

    def test_producer_wire_example(self):
        rule = proposal("issued", [])["rules"][0]
        rule.update(game_id="the-forest", layout="3d9e8eea2a948e84")
        item = calibration.stamp(rule, rule["fields"][0], "0123456789abcdef" * 2, "proof")
        self.assertEqual(item["digest"], "1b19e4ff1b98063561489a22be92324fb49ba0337f23f4ed6ee3474468d46177")

    def test_cli_approves_only_the_named_measurements(self):
        def cli(*args):
            subprocess.run([sys.executable, "-B", str(Path(review.__file__)), "--root", str(self.root), *args],
                           capture_output=True, check=True)

        src, normalized, summary = (self.root / path for path in ("input.json", "review.json", "summary.json"))
        item = proposal("one", [("a", "proof"), ("b", "proof"), ("c", "conflict")])
        item["rules"][0]["match"]["reviewed_fields"] = {"motion": 2}
        db.write_atomic(src, db.canonical(item))
        cli("inspect", src, "--output", normalized, "--summary", summary)
        self.assertNotIn("reviewed_fields", db.read_json(normalized)["rules"][0]["match"])
        comparison = db.read_json(summary)
        command = ["apply", normalized, "--reviewed", comparison["sha256"]]
        cli(*command)
        self.assertFalse(calibration.load(self.root))
        self.assertEqual(field(db.load_catalog(self.root))["verified_sessions"], 0)
        events = comparison["fields"][0]["calibrations"]
        for entry in events[:2]:
            command.extend(("--verify-calibration", entry["digest"]))
        cli(*command)
        stored = db.load_catalog(self.root)
        self.assertEqual((field(stored)["verified_sessions"], field(stored)["contradictions"]), (2, 0))
        cli(*command)
        self.assertEqual(db.load_catalog(self.root), stored)

    def test_community_first_observations_join_the_same_measured_read(self):
        data = self.submit(proposal("first", [("a", "proof"), ("b", "proof")], build="123"), [0, 1])
        self.assertEqual(field(data)["state"], "confirmed")
        incoming = Evidence()
        incoming.setUp()
        raw = incoming.t.raw(incoming.capture(1, "c", proof="conflict-"))
        data["reports"] = incoming.t.data["reports"] + [r for r in data["reports"] if r["report_id"] != "capture"]
        approvals = calibration.load(self.root)
        result = project_research.project(data, raw, approvals=approvals)[0]
        self.assertEqual(len(result["rules"]), 1)
        c = field(result)
        self.assertEqual((c["state"], c["verified_sessions"], c["contradictions"]), ("learning", 2, 1))
        self.assertEqual(result, project_research.project(result, raw, approvals=approvals)[0])
        db.validate_catalog(result)
        db.verify_transition(data, result | {"data_version": data["data_version"] + 1})
        repeat = review.normalize(proposal("repost", [("a", "proof")], build="123"))
        self.assertEqual(review.classify(result, repeat)["fields"][0]["action"], "evidence")
        review.merge(result, repeat)
        self.assertEqual(len(result["rules"]), 1)
        self.assertEqual(field(result)["verified_sessions"], 2)
        db.validate_catalog(result)

    def test_report_review_only_and_independent_calibrations(self):
        item = proposal("one", [("1", "proof"), ("2", "proof")])
        c = field(self.submit(item))
        self.assertEqual((c["verified_sessions"], c["score"]), (0, 0))
        first = self.submit(item, [0])
        self.assertEqual((field(first)["verified_sessions"], field(first)["score"]), (1, 88))
        self.assertEqual(first, self.submit(item, [0]))
        renamed = deepcopy(item)
        renamed["report"]["report_id"] = "two"
        self.assertEqual(field(self.submit(renamed, [0]))["verified_sessions"], 1)
        data = self.submit(renamed, [1])
        self.assertEqual((field(data)["verified_sessions"], field(data)["score"]), (2, 96))
        self.assertEqual(field(data)["state"], "confirmed")
        self.assertTrue(all(r["source"] == "community" for r in data["reports"] if r["report_id"] != "capture"))
        self.assertEqual(len(calibration.load(self.root)), 2)
        self.assertNotIn(b'"calibrations"', db.canonical(data))
        self.assertNotIn(b'"event_id"', db.canonical(data))
        self.assertEqual(data, self.submit(item, [0, 1]))
        third = self.submit(proposal("three", [("3", "proof")]), [0])
        self.assertGreater(field(third)["score"], field(data)["score"])

    def test_mismatched_reading_and_duplicate_identity(self):
        first = proposal("one", [("1", "proof")])
        data = self.submit(first, [0])
        changed = proposal("two", [("1", "conflict")])
        with self.assertRaisesRegex(db.Invalid, "identity"):
            self.submit(changed, [0])
        self.assertEqual(db.load_catalog(self.root), data)
        first["rules"][0]["fields"][0]["value"] = "plain/uv/x+/y-"
        with self.assertRaisesRegex(db.Invalid, "differs from its reading"):
            review.normalize(first)

    def test_verified_conflict_is_field_local(self):
        item = proposal("one", [("1", "proof"), ("2", "proof")])
        self.submit(item, [0, 1])
        other = proposal("other", [("3", "proof"), ("4", "proof")], build="other")
        self.submit(other, [0, 1])
        disputed = proposal("conflict", [("5", "conflict")])
        self.assertEqual(field(self.submit(disputed))["contradictions"], 0)
        result = self.submit(disputed, [0])
        by_build = {r["game_build"]: r["fields"][0]["confidence"] for r in result["rules"]}
        self.assertEqual(by_build[None]["contradictions"], 1)
        self.assertEqual(by_build[None]["state"], "learning")
        self.assertEqual(by_build["other"]["state"], "confirmed")
        self.assertEqual(self.submit(disputed, [0]), result)
