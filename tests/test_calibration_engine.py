"""Engine inheritance uses reviewed measurements of the same exact reader."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_calibration
from test_catalog import fixture
import calibration
import catalog as db
import contributions as review
import project_research
import research_sessions


def target():
    rule = fixture()["rules"][0]
    rule.update(rule_id="engine-velocity", game_id=None, settings=[],
                match={"scope": "engine", "engine_version": "2022.3"})
    rule["fields"][0]["confidence"].update(score=70, state="learning", source="hint",
                                         evidence_ids=["prior"], verified_sessions=0, last_verified_at=None)
    return rule


def confidence(data):
    return db.index(data["rules"], "rule_id")["engine-velocity"]["fields"][0]["confidence"]


def submit(data, approvals, name, game, build, events, *, approve=True):
    proposal = test_calibration.proposal(name, [], build=build)
    proposal["report"]["game_id"] = game
    rule = proposal["rules"][0]
    rule.update(game_id=game, rule_id="proposed-" + name)
    rule["match"]["calibrations"] = [calibration.stamp(rule, rule["fields"][0], key * 32, outcome)
                                      for key, outcome in events]
    request = review.normalize(proposal)
    review.merge(data, request)
    if approve:
        calibration.accept(request, [e["digest"] for e in rule["match"]["calibrations"]], approvals, {})


def apply(data, approvals, raw=()):
    reports = db.index(data["reports"], "report_id")
    games = db.index(data["games"], "game_id")
    recorded = {}
    registry = calibration.recorded_events(raw, reports, readings=recorded)
    indexed = calibration.review_index(approvals, reports, registry)
    calibration.aggregate(data["rules"], reports, indexed, recorded)
    calibration.aggregate_engines(data["rules"], games, reports, indexed, recorded)
    db.validate_catalog(data)
    return confidence(data)


class EngineEvidence(unittest.TestCase):
    def setUp(self):
        self.fixture = test_calibration.Evidence()
        self.fixture.setUp()
        self.t = self.fixture.t
        self.data = self.t.data
        self.game = self.data["games"][0]
        self.game["engine_version"] = "2022.3"
        self.engine = target()
        self.data["rules"].append(self.engine)
        self.approvals = {}

    def test_approved_games_share_only_the_matching_engine_field(self):
        second = dict(self.game, game_id="second", app_id="456", executables=["Other.exe"], rule_ids=[])
        self.data["games"].append(second)
        submit(self.data, self.approvals, "first", "example", "123", [("a", "proof")])
        submit(self.data, self.approvals, "other", "second", "456", [("b", "proof")])
        submit(self.data, self.approvals, "unverified", "second", "456", [("c", "proof")], approve=False)
        games, reports = deepcopy(self.data["games"]), deepcopy(self.data["reports"])
        c = apply(self.data, self.approvals)
        self.assertEqual((c["score"], c["verified_sessions"], c["state"]), (96, 2, "confirmed"))
        self.assertEqual({"prior", "first", "other", *map(calibration.reference, self.approvals.values())},
                         set(c["evidence_ids"]))
        self.assertEqual([(r["game_id"], r["game_build"], r["fields"][0]["confidence"]["verified_sessions"])
                          for r in self.data["rules"][1:]], [("example", "123", 1), ("second", "456", 1)])
        self.assertEqual((games, reports), (self.data["games"], self.data["reports"]))
        old = deepcopy(self.data)
        apply(self.data, self.approvals)
        self.assertEqual(old, self.data)
        self.assertEqual(old["rules"][0], project_research.project(old, [], approvals=self.approvals)[0]["rules"][0])

    def test_version_layout_route_and_reader_are_exact(self):
        submit(self.data, self.approvals, "two", "example", "123", [("a", "proof"), ("b", "proof")])
        for change in (dict(engine="Other"), dict(api="dx12"), dict(route="bridge"),
                       dict(layout="1111111111111111"), dict(game_build="123"),
                       *(dict(match=self.engine["match"] | patch) for patch in (
                           {"scope": "shader"}, {"scope": "motion-family"}, {"tested_build": "123"},
                           {"engine_version": None}, {"engine_version": "2022.4"}))):
            data = deepcopy(self.data)
            rule = data["rules"][0]
            rule.update(change)
            rule["fields"][0]["confidence"]["layout"] = rule["layout"]
            before = deepcopy(rule)
            apply(data, self.approvals)
            self.assertEqual(before, rule, change)
        for change in (dict(value="plain/uv/x-/y+"), dict(format=35)):
            data = deepcopy(self.data)
            data["rules"][0]["fields"][0].update(change)
            self.assertEqual(apply(data, self.approvals)["verified_sessions"], 0)
        self.game["engine_version"] = None
        self.assertEqual(apply(self.data, self.approvals)["verified_sessions"], 0)
        self.assertEqual(self.data["rules"][1]["fields"][0]["confidence"]["verified_sessions"], 2)
        self.game["engine_version"] = "2022.3"
        self.assertEqual(apply(self.data, self.approvals)["verified_sessions"], 2)

    def test_only_reviewed_bridge_stamp_inherits_from_a_carrier_report(self):
        self.game["routes"].extend(["bridge", "carrier"])
        self.engine["route"] = "bridge"
        for route in ("native", "carrier"):
            self.data["rules"].append(target() | dict(route=route, rule_id=route))
        proposal = test_calibration.proposal("carrier-use", [], build="123")
        proposal["report"]["route"] = "carrier"
        rule = proposal["rules"][0]
        rule["route"] = "bridge"
        events = [calibration.stamp(rule, rule["fields"][0], key * 32, "proof") for key in ("a", "b")]
        rule["match"]["calibrations"] = events
        request = review.normalize(proposal)
        review.merge(self.data, request)
        self.assertEqual(apply(self.data, self.approvals)["verified_sessions"], 0)
        calibration.accept(request, [e["digest"] for e in events], self.approvals, {})
        for _ in range(2):
            c = apply(self.data, self.approvals)
            self.assertEqual((c["verified_sessions"], c["state"]), (2, "confirmed"))
            self.assertIn("carrier-use", c["evidence_ids"])
            for other in self.data["rules"][1:3]:
                self.assertEqual(other["fields"][0]["confidence"]["verified_sessions"], 0)

    def test_legacy_report_and_manual_review_preserve_their_own_weight(self):
        legacy = fixture()["rules"][0]
        legacy["game_build"] = "123"
        self.game["rule_ids"].append(legacy["rule_id"])
        self.data["rules"].append(legacy)
        previous = deepcopy(legacy)
        c = apply(self.data, self.approvals)
        self.assertEqual((c["score"], c["verified_sessions"]), (88, 1))
        self.assertEqual(legacy, previous)
        old = deepcopy(self.engine)
        c["score"] = 72
        review.revise(self.engine, old, "Manual engine review")
        submit(self.data, self.approvals, "verified", "example", "123", [("a", "proof")])
        for _ in range(2):
            c = apply(self.data, self.approvals)
            self.assertEqual((c["score"], c["verified_sessions"], c["state"]), (72, 2, "learning"))

    def test_raw_and_reviewed_conflict_do_not_veto_other_readings(self):
        first = self.fixture.capture(1, "a")
        second = self.fixture.capture(2, "b")
        third = self.fixture.capture(3, "c", proof="conflict-")
        raw = self.t.raw(first, second, third)
        other = deepcopy(self.engine)
        other["rule_id"] = "engine-y-plus"
        other["fields"][0]["value"] = "plain/uv/x-/y+"
        self.data["rules"].append(other)
        original = deepcopy(self.data)
        data = self.t.project(raw)[0]
        self.assertEqual(original, self.data)
        submit(data, self.approvals, "same-conflict", "example", "123", [("c", "conflict")])
        for _ in range(2):
            c = apply(data, self.approvals, raw)
            self.assertEqual((c["verified_sessions"], c["contradictions"], c["state"]), (2, 1, "learning"))
            self.assertLessEqual(c["score"], 90)
            self.assertEqual(db.index(data["rules"], "rule_id")["engine-y-plus"], other)
            self.assertEqual(data, project_research.project(data, raw, approvals=self.approvals)[0])

    def test_exe_and_store_aliases_across_pins_and_review(self):
        source = self.fixture.capture(1, "a")
        source[2]["producer_build"] = "1.2.3"
        alias = deepcopy(source)
        alias[0].update(report_id="exe", game_build="1.2.3")
        alias[1]["context"]["build"] = "1.2.3"
        self.data["reports"].append(alias[0])
        first, second = self.t.pinned(source), self.t.pinned(alias, "1")
        for left, right in ((first, second), (second, first)):
            raw = [research_sessions.extend(left, right)]
            data = self.t.project([left])[0]
            approvals = {}
            submit(data, approvals, "shared", "example", "1.2.3", [("a", "proof")])
            apply(data, approvals, raw)
            data = project_research.project(data, raw, approvals=approvals)[0]
            self.assertEqual((confidence(data)["score"], confidence(data)["verified_sessions"]), (88, 1))
            self.assertEqual(data, project_research.project(data, raw, approvals=approvals)[0])

    def test_inherited_and_unreviewed_measurements_cannot_promote_an_engine(self):
        accepted = self.t.pinned(self.fixture.capture(1, "a"))
        cached = self.t.pinned(self.fixture.capture(2, "b", score=98, other=1, used=True))
        self.t.review = {}
        unreviewed = self.t.pinned(self.fixture.capture(3, "c", score=99))
        raw = [research_sessions.extend(research_sessions.extend(accepted, cached), unreviewed)]
        data = self.t.project(raw)[0]
        c = confidence(data)
        self.assertEqual((c["score"], c["verified_sessions"]), (88, 1))
        self.assertNotIn("measurement-2", c["evidence_ids"])
        self.assertNotIn("measurement-3", c["evidence_ids"])

    def test_legacy_capture_renamed_on_identity_backfill_counts_once(self):
        first = self.t.pinned(self.t.observation(score=98))
        newer = deepcopy(self.fixture.capture(1, "a", score=98))
        newer[0]["report_id"] = "second"
        self.data["reports"].append(newer[0])
        raw = [research_sessions.extend(first, self.t.pinned(newer, "1"))]
        prior = self.t.project([first])[0]
        current = project_research.project(prior, raw)[0]
        c = confidence(current)
        self.assertEqual((c["verified_sessions"], c["score"]), (1, 88))
        self.assertTrue({"capture", "second"} <= set(c["evidence_ids"]))
        self.assertEqual(current, project_research.project(current, raw)[0])

    def test_late_alias_recomputes_earned_score_without_double_credit(self):
        first = self.t.pinned(self.t.observation())
        data = self.t.project([first])[0]
        submit(data, self.approvals, "reviewed", "example", "123", [("a", "proof")])
        self.assertEqual(apply(data, self.approvals, [first])["verified_sessions"], 2)
        raw = [research_sessions.extend(first, self.t.pinned(self.fixture.capture(1, "a"), "1"))]
        for _ in range(2):
            data = project_research.project(data, raw, approvals=self.approvals)[0]
            c = confidence(data)
            self.assertEqual((c["verified_sessions"], c["score"], c["state"]), (1, 88, "learning"))


if __name__ == "__main__":
    unittest.main()
