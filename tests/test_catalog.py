"""Offline synthetic cases for the public database contract and review CLI."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import catalog as db
import contributions as review
from build import NOTICES, build


def fixture():
    game = dict(game_id="example", name=dict(en="Example", zh="示例"), app_id="123",
                platforms=["steam"], executables=["Game.exe"], engine="Unity",
                engine_version=None, apis=["dx11"], routes=["native"],
                settings=[dict(id="taa", fields=["motion"], en="Check TAA",
                               zh="检查 TAA", evidence_ids=["capture"])], rule_ids=["velocity"])
    report = dict(report_id="capture", game_id="example", date="2026-12-29", game_build=None,
                  nexus_build="example", hardware=dict(gpu=None, driver=None),
                  api="dx11", route="native", settings={"taa": True},
                  resolution=dict(render=None, output=[1280, 720]), hdr=None,
                  results={k: dict(status="passed" if k == "nr" else "off",
                                   motion="game" if k == "nr" else None, depth=None)
                           for k in ("nr", "sr", "fg")},
                  metrics=dict(base_fps=60, p99_ms=17.2, p999_ms=None), evidence_ids=[],
                  source="nexus")
    confidence = dict(score=98, state="confirmed", source="nexus", evidence_ids=["capture"],
                      verified_sessions=1, layout="1234567890abcdef",
                      last_verified_at="2026-12-29", contradictions=0)
    reading = dict(field="motion", method="motion.decode", format=34, value="plain/uv/x-/y-",
                   words=[], confidence=confidence)
    rule = dict(rule_id="velocity", revision=1, game_id="example", engine="Unity",
                game_build=None, api="dx11", route="native", layout=confidence["layout"],
                match={}, fields=[reading], settings=["taa"], sources=[], history=[])
    return dict(schema_version=1, data_version=1, games=[game], reports=[report],
                rules=[rule], revocations=[])


def proposal(report_id="report-a"):
    data = fixture()
    report = data["reports"][0]
    report["report_id"] = report_id
    return dict(schema_version=1, report=report, rules=data["rules"])


class CatalogTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.data = fixture()
        for rel, row in review.files(self.data):
            db.write_atomic(self.root / "data" / rel, review.pretty(row))

    def cli(self, *args, fail=False):
        result = subprocess.run([sys.executable, "-B", str(TOOLS / "contributions.py"),
                                 "--root", str(self.root), *map(str, args)], capture_output=True)
        self.assertEqual(result.returncode != 0, fail, result.stderr)
        return result.stdout

    def test_deterministic_and_monotonic(self):
        build(self.root)
        out = self.root / "dist/scene-feed.json"
        self.assertEqual(out.read_bytes(), db.canonical(self.data))
        build(self.root, check=True)
        version = self.root / "data/version.json"
        version.write_bytes(b'{"schema_version":1,"data_version":2}')
        with self.assertRaises(db.Invalid):
            build(self.root, check=True)
        build(self.root)
        version.write_bytes(b'{"schema_version":1,"data_version":1}')
        with self.assertRaises(db.Invalid):
            build(self.root)

    def test_malformed_and_private(self):
        for raw in (b'{"foo":1,"foo":2}', b'NaN', b'1e999', b'\xef\xbb\xbf{}', b'\xff'):
            with self.subTest(raw=raw), self.assertRaises(db.Invalid):
                db.parse(raw)
        for obj in (
            {"notes": "C:\\Users\\example"}, {"notes": "/home/example/game"},
            {"notes": "user@example.invalid"}, {"notes": "github_pat_fake"},
            {"settings": {"device_id": "abcd"}}, {"settings": {"SteamID": "123"}},
            {"date": "2026-02-31"}, {"api": "unsupported"}, {"metrics": {"base_fps": True}},
            {"resolution": {"render": [20, 0], "output": None}},
            {"report_id": "con"}, {"report_id": "../foreign"}, {"extra": 1},
        ):
            raw = proposal()
            raw["report"].update(obj)
            with self.subTest(obj=obj), self.assertRaises(db.Invalid):
                review.normalize(raw)

    def test_preserve_distribution_terms(self):
        dest = self.root / "bundle/scene-feed.json"
        with self.assertRaises(db.Invalid):
            build(self.root, dest, with_notices=True)
        self.assertFalse(dest.exists())
        terms = b"Synthetic terms\nhttps://example.invalid/license\n"
        for name in NOTICES:
            db.write_atomic(self.root / name, terms)
        build(self.root, dest, with_notices=True)
        embedded = db.read_json(dest)
        self.assertEqual(embedded["notices"], {name: terms.decode() for name in NOTICES})
        db.validate_catalog(embedded)
        embedded["notices"]["../other"] = terms.decode()
        with self.assertRaises(db.Invalid):
            db.validate_catalog(embedded)
        build(self.root, dest, check=True, with_notices=True)
        (dest.parent / NOTICES[-1]).write_bytes(b"Changed")
        with self.assertRaises(db.Invalid):
            build(self.root, dest, check=True, with_notices=True)

    def test_pinned_equivalent_and_rejected_unpinned_source(self):
        rule = self.data["rules"][0]
        reading = rule["fields"][0]
        reading.update(value="unreal5/ndc/x-/y+/flip")
        reading["confidence"].update(source="upstream", verified_sessions=0,
                                     evidence_ids=["documented-binding"])
        with self.assertRaises(db.Invalid):
            db.validate_catalog(self.data)
        rule["sources"] = [dict(project="example/reader", commit="f" * 40, path="src/input.cpp",
                                license="MIT", extractor="example", version=1)]
        db.validate_catalog(self.data)
        rule["sources"][0]["path"] = "../private.cpp"
        with self.assertRaises(db.Invalid):
            db.validate_catalog(self.data)

    def test_descriptive_changes_do_not_authorize_or_duplicate_readings(self):
        raw = proposal()
        raw["rules"][0].update(match={"pass": "Different wording"}, settings=[])
        item = review.normalize(raw)
        self.assertEqual(review.classify(self.data, item)["fields"][0]["action"], "evidence")
        review.merge(self.data, item)
        self.assertEqual(len(self.data["rules"]), 1)
        self.assertEqual(self.data["rules"][0]["match"], {})
        self.assertEqual(self.data["rules"][0]["settings"], ["taa"])

    def test_bounds_and_confirmation(self):
        for update in ({"words": [0] * 17}, {"format": 2**32}, {"format": -1},
                       {"words": [True]}, {"value": "a" * 160}, {"value": "中文"},
                       {"method": "not.a.reader"}, {"method": "m" * 48}, {"method": "$cmd"}):
            data = fixture()
            data["rules"][0]["fields"][0].update(update)
            with self.subTest(update=update), self.assertRaises(db.Invalid):
                db.validate_catalog(data)
        for change in ({"score": 94}, {"source": "local"}, {"source": "community"},
                       {"verified_sessions": 0}, {"contradictions": 1}, {"evidence_ids": []},
                       {"last_verified_at": None}, {"layout": "1234567890abcdee"}):
            data = fixture()
            data["rules"][0]["fields"][0]["confidence"].update(change)
            with self.subTest(change=change), self.assertRaises(db.Invalid):
                db.validate_catalog(data)
        self.data["reports"][0]["source"] = "community"
        with self.assertRaises(db.Invalid):
            db.validate_catalog(self.data)

    def test_implemented_slot_and_format_contract(self):
        rule = self.data["rules"][0]
        reading = rule["fields"][0]
        reading.update(method="dx11.temporal", field="depth", format=21,
                       value="depth", words=[2])
        db.validate_catalog(self.data)
        reading.update(words=[128])
        with self.assertRaises(db.Invalid):
            db.validate_catalog(self.data)
        reading.update(words=[2], format=35)
        with self.assertRaises(db.Invalid):
            db.validate_catalog(self.data)

    def test_public_issue_form_and_manual_digest(self):
        raw = proposal()
        raw["report"]["evidence_ids"] = ["other-capture"]
        event = self.root / "event.json"
        out, summary = self.root / "proposal.json", self.root / "summary.json"
        body = "### Report JSON\r\n\r\n\x60\x60\x60json\r\n" + db.canonical(raw).decode() + "\x60\x60\x60"
        event.write_bytes(db.canonical({"issue": {"body": body}}))
        self.cli("inspect", event, "--event", "--output", out, "--summary", summary)
        reviewed = db.read_json(out)
        self.assertEqual(reviewed["report"]["source"], "community")
        self.assertFalse(reviewed["report"]["evidence_ids"])
        c = reviewed["rules"][0]["fields"][0]["confidence"]
        self.assertEqual((c["state"], c["score"], c["verified_sessions"]), ("learning", 0, 0))
        self.assertEqual(db.read_json(summary)["fields"][0]["action"], "evidence")
        sha = db.read_json(summary)["sha256"]
        self.assertEqual(sha, db.digest(reviewed))
        reviewed["report"]["notes"] = "changed"
        out.write_bytes(db.canonical(reviewed))
        self.cli("apply", out, "--reviewed", sha, fail=True)
        self.assertEqual(db.load_catalog(self.root), self.data)
        event.write_bytes(db.canonical({"issue": {"body": body + "\nother untrusted text"}}))
        self.cli("inspect", event, "--event", fail=True)

    def test_latest_record_merge_and_replay(self):
        first, second = self.root / "first.json", self.root / "second.json"
        first.write_bytes(db.canonical(review.normalize(proposal("report-a"))))
        other = proposal("report-b")
        other["rules"] = []
        second.write_bytes(db.canonical(review.normalize(other)))
        for file in (first, second, first):
            self.cli("apply", file, "--reviewed", db.digest(db.read_json(file)))
        data = build(self.root)
        self.assertEqual(data["data_version"], 3)
        self.assertEqual([r["report_id"] for r in data["reports"]], ["capture", "report-a", "report-b"])
        rule = data["rules"][0]
        self.assertEqual(rule["revision"], 2)
        self.assertEqual(rule["history"][0]["digest"], db.digest(self.data["rules"][0]))
        c = rule["fields"][0]["confidence"]
        self.assertEqual(c["evidence_ids"], ["capture", "report-a"])
        self.assertEqual((c["state"], c["score"], c["verified_sessions"]), ("confirmed", 98, 1))
        existing = proposal("report-a")
        existing["report"]["metrics"]["base_fps"] += 1
        with self.assertRaises(db.Invalid):
            review.merge(data, review.normalize(existing))

    def test_multi_field_conflict_build_and_layout(self):
        raw = proposal()
        other = deepcopy(raw["rules"][0]["fields"][0])
        other.update(field="depth", method="depth.probe", format=21, value="linear")
        raw["rules"][0]["fields"].append(other)
        raw = review.normalize(raw)
        review.merge(self.data, raw)
        self.assertEqual(len(self.data["rules"]), 2)
        self.assertEqual([x["field"] for x in self.data["rules"][1]["fields"]], ["depth"])
        for i, expected in enumerate(("conflict", "new", "new")):
            raw = proposal(f"example-{i}")
            rule = raw["rules"][0]
            if i == 0:
                rule["fields"][0]["value"] = "plain/uv/x+/y-"
            if i == 1:
                rule["game_build"] = raw["report"]["game_build"] = "2026.12"
            if i == 2:
                rule["layout"] = "ffffeeeeddddcccc"
            normalized = review.normalize(raw)
            status = review.classify(self.data, normalized)["fields"][0]["action"]
            self.assertEqual(status, expected)
            review.merge(self.data, normalized)
        self.assertEqual(len(self.data["rules"]), 5)
        self.assertTrue(all(r["fields"][0]["confidence"]["state"] == "learning"
                            for r in self.data["rules"][1:]))
        db.validate_catalog(self.data)

    def test_pending_unknown_game_and_report_only(self):
        p = proposal()
        p["report"].update(game_id="steam-12345", api=None, route=None)
        p["rules"] = []
        self.assertEqual(review.classify(self.data, review.normalize(p))["action"], "needs-game")
        with self.assertRaises(db.Invalid):
            review.merge(self.data, review.normalize(p))

    def test_carrier_observation_keeps_source_reading_on_bridge(self):
        for build_id in (None, "2026.12"):
            raw = proposal()
            raw["report"].update(route="carrier", game_build=build_id)
            rule = raw["rules"][0]
            rule.update(route="bridge", game_build=build_id)
            rule["fields"][0].update(field="layers", method="layer.picture",
                                     value="layer.picture", format=28, words=[3, 0])
            item = review.normalize(raw)
            data = fixture()
            self.assertTrue(review.merge(data, item))
            db.validate_catalog(data)
            self.assertEqual(data["reports"][-1]["route"], "carrier")
            learned = data["rules"][-1]
            self.assertEqual(learned["route"], "bridge")
            c = learned["fields"][0]["confidence"]
            self.assertEqual(c["evidence_ids"], ["report-a"])
            self.assertEqual((c["state"], c["verified_sessions"]), ("learning", 0))

    def test_carrier_cannot_confirm_bridge_without_source_proof(self):
        report = self.data["reports"][0]
        report.update(route="carrier")
        rule = self.data["rules"][0]
        rule.update(route="bridge")
        with self.assertRaisesRegex(db.Invalid, "confirmation lacks reviewed evidence"):
            db.validate_catalog(self.data)
        source = {**report, "report_id": "source", "route": "bridge"}
        self.data["reports"].append(source)
        rule["fields"][0]["confidence"]["evidence_ids"].append("source")
        db.validate_catalog(self.data)
        self.assertTrue(review.merge(self.data, review.normalize(
            dict(schema_version=1, report={**report, "report_id": "other"}, rules=[rule]))))
        db.validate_catalog(self.data)
        self.assertEqual(rule["fields"][0]["confidence"]["verified_sessions"], 1)

    def test_bridge_association_is_directional_and_requires_exact_context(self):
        for change_rule, change_report in (
            ({"route": "carrier"}, {"route": "bridge"}),
            ({"route": "native"}, {}), ({}, {"route": "native"}),
            ({"game_id": None}, {}), ({}, {"game_id": "different"}),
            ({}, {"api": None}), ({}, {"api": "dx12"}),
            ({"game_build": "1"}, {}), ({}, {"game_build": "1"}),
            ({"game_build": "1"}, {"game_build": "2"}),
        ):
            raw = proposal("capture")
            report = raw["report"]
            rule = raw["rules"][0]
            report["route"], rule["route"] = "carrier", "bridge"
            report.update(change_report)
            rule.update(change_rule)
            with self.subTest(rule=change_rule, report=change_report):
                with self.assertRaisesRegex(db.Invalid, "outside reported context"):
                    review.normalize(raw)
                with self.assertRaisesRegex(db.Invalid, "evidence context mismatch"):
                    db.check_rule(rule, {"capture": report})

    def test_revise_revoke_and_rollback(self):
        published = build(self.root)
        replacement = deepcopy(published["rules"][0])
        replacement["fields"][0]["confidence"]["score"] = 97
        path = self.root / "reviewed-rule.json"
        path.write_bytes(db.canonical(replacement))
        self.cli("revise", "velocity", "--revision", "1", "--reason", "Reviewed reading",
                 "--replacement", path)
        current = build(self.root)
        self.assertEqual(current["rules"][0]["revision"], 2)
        self.cli("revoke", "velocity", "--revision", "1", "--reason", "stale", fail=True)
        self.cli("revoke", "velocity", "--revision", "2", "--reason", "Changed binding")
        withdrawn = build(self.root)
        self.assertFalse(withdrawn["rules"])
        self.assertFalse(withdrawn["games"][0]["rule_ids"])
        self.assertEqual(withdrawn["reports"], published["reports"])
        self.assertEqual(withdrawn["revocations"][0]["revision"], 2)
        # A client may have missed any number of intermediate revisions.
        db.verify_transition(published, withdrawn)
        published["data_version"] = withdrawn["data_version"] + 1
        with self.assertRaises(db.Invalid):
            db.verify_transition(withdrawn, published)
        published["revocations"] = withdrawn["revocations"]
        with self.assertRaises(db.Invalid):
            db.validate_catalog(published)
        with self.assertRaises(db.Invalid):
            review.merge(withdrawn, review.normalize(proposal()))

    def test_only_revised_rules_and_append_only_reports(self):
        for mutate in (lambda data: data["rules"][0].update(match={"pass": "changed"}),
                       lambda data: data["reports"][0].update(notes="changed"),
                       lambda data: data["rules"].clear()):
            changed = fixture()
            changed["data_version"] += 1
            mutate(changed)
            with self.assertRaises(db.Invalid):
                db.verify_transition(self.data, changed)

    def test_reinstatement_requires_successor_above_permanent_cutoff(self):
        previous = fixture()
        review.revoke(previous, "velocity", 1, "Changed")
        self.data["revocations"] = deepcopy(previous["revocations"])
        self.data["data_version"] += 1
        old = deepcopy(self.data["rules"][0])
        review.revise(self.data["rules"][0], old, "Reviewed successor")
        db.validate_catalog(self.data)
        db.verify_transition(previous, self.data)
        review.merge(self.data, review.normalize(proposal()))
        self.assertEqual(self.data["rules"][0]["revision"], 3)
        self.assertEqual(self.data["revocations"], previous["revocations"])

    def test_conflicting_writer_and_recoverable_write_failure(self):
        with review.edit(self.root):
            with self.assertRaises(FileExistsError), review.edit(self.root):
                self.fail("entered locked catalog")
        original = db.write_atomic

        def fail_version(path, content):
            if path.name == "version.json":
                raise OSError("injected failure")
            original(path, content)

        with self.assertRaises(OSError), patch.object(db, "write_atomic", fail_version):
            with review.edit(self.root, generated={"sources/derived.json": b"{}"}) as data:
                review.merge(data, review.normalize(proposal()))
        self.assertFalse((self.root / "sources/derived.json").exists())
        self.assertEqual(db.load_catalog(self.root), self.data)


if __name__ == "__main__":
    unittest.main()
