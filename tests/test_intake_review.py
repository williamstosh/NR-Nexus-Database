"""Private review against the actual inbox schema; synthetic records only."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import test_catalog

import calibration
import catalog as db
import contributions as review
import intake_review as intake


def packet(report_id="example-private", count=2, event_count=2, known=True):
    proposal = test_catalog.proposal(report_id)
    r = proposal["report"]
    if not known:
        r["game_id"] = None
    logical = dict(report=r, identity={"platform": "steam", "app_id": "123",
                   "executable": "Game.exe"}, observations=[], rules=[])
    for i in range(count):
        rule = deepcopy(proposal["rules"][0])
        rule.update(rule_id=f"private-{i}", layout=f"{i+256:016x}", game_id=r["game_id"])
        reading = rule["fields"][0]
        reading["confidence"]["layout"] = rule["layout"]
        rule["match"]["calibrations"] = [
            calibration.stamp(rule, reading, f"{(i+1)*100000+j:032x}", "proof")
            for j in range(event_count if i == 0 else 1)]
        logical["rules"].append(rule)
    return logical


def fragments(logical):
    summary = {k: v for k, v in logical.items() if k != "rules"}
    ps = [dict(kind="summary", value=summary)]
    for i, rule in enumerate(logical["rules"]):
        copy = deepcopy(rule)
        events = copy["match"].get("calibrations", [])
        if events:
            copy["match"]["calibrations"] = []
        ps.append(dict(kind="rule", value=dict(index=i, rule=copy)))
        for start in range(0, len(events), 100):
            ps.append(dict(kind="calibrations", value=dict(index=i, offset=start, events=events[start:start+100])))
    digest = db.digest(logical)
    rows = []
    for i, fragment in enumerate(ps):
        value = fragment | dict(report_id=logical["report"]["report_id"], object_digest=digest,
                                part_count=len(ps), part_index=i)
        payload = db.canonical(value)
        rows.append(dict(dataset=intake.DATASET, record_id=f"{i+1:032x}",
                         digest=intake.sha_bytes(payload), payload=payload.decode()))
    return rows


class PrivateReview(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "inbox.sqlite"
        with closing(sqlite3.connect(self.db)) as con, con:
            con.executescript((Path(__file__).parents[1] / "intake/migrations/0001_inbox.sql").read_text())
        self.out = self.root / "exports"
        self.ledger = self.root / "ledger"
        self.summary = self.root / "summary.json"
        for rel, row in review.files(test_catalog.fixture()):
            db.write_atomic(self.root / "data" / rel, review.pretty(row))

    def send(self, rows, batch_seed):
        batch_id = f"{batch_seed:032x}"
        pairs = [[r["record_id"], r["digest"]] for r in rows]
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("INSERT INTO inbox_batches VALUES (?,?,?,?,?,?,?)",
                        (intake.DATASET, batch_id, db.digest(pairs), batch_id,
                         "2026-12-30T00:00:00.000Z", len(rows), sum(len(r["payload"].encode()) for r in rows)))
            for i, row in enumerate(rows):
                con.execute("INSERT OR IGNORE INTO inbox_records"
                            "(dataset,record_id,digest,payload,received_at,first_batch) VALUES (?,?,?,?,?,?)",
                            (row["dataset"], row["record_id"], row["digest"], row["payload"],
                             "2026-12-30T00:00:00.000Z", batch_id))
                con.execute("INSERT INTO batch_items VALUES (?,?,?,?,?)",
                            (intake.DATASET, batch_id, row["record_id"], row["digest"], i))

    def cli(self, *args, fail=False):
        result = subprocess.run([sys.executable, "-B", str(test_catalog.TOOLS / "intake_review.py"),
                                 "--root", str(self.root), "--sqlite", str(self.db), *map(str, args)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode != 0, fail, result.stderr)
        return result.stdout

    def test_large_object_incremental_review_and_original_event_dedup(self):
        logical = packet(count=70, event_count=1900)
        self.assertGreater(len(db.canonical(logical)), 256*1024)
        rows = fragments(logical)
        self.assertGreater(len(rows), intake.PAGE_SIZE)
        # Out-of-order arrival; restart and missing part are visible, not an
        # excuse to normalize a truncated proposal.
        omitted = rows.pop(5)
        for start in range(0, len(rows), 12):
            self.send(rows[start:start+12][::-1], start+10000)
        path = self.out / (db.digest(logical) + ".json")
        counts = json.loads(self.cli("pull", self.out))
        self.assertEqual(counts["incomplete"], 1)
        self.cli("inspect", path, "--output", self.summary, fail=True)
        self.send([omitted], 20000)
        self.assertEqual(json.loads(self.cli("pull", self.out))["complete"], 1)
        bundle, restored = intake.read_bundle(path)
        self.assertEqual(logical, restored)
        self.assertEqual(len(bundle["records"]), len(rows)+1)
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        approval = s["reviewed"]
        self.cli("apply", path, "--ledger", self.ledger, "--reviewed", approval,
                 "--reviewer", "test", "--reason", "Compatibility summary accepted", "--accept-report")
        data = db.load_catalog(self.root)
        self.assertEqual(len(data["reports"]), 2)
        self.assertEqual(len(data["rules"]), 1)
        event = logical["rules"][0]["match"]["calibrations"][0]
        self.cli("apply", path, "--ledger", self.ledger, "--reviewed", approval,
                 "--reviewer", "test", "--reason", "Independent measurement reviewed",
                 "--field", "private-0:motion", "--verify-calibration", event["digest"])
        data = db.load_catalog(self.root)
        self.assertEqual(len(data["reports"]), 2)
        first = db.index(data["rules"], "rule_id")["private-0"]["fields"][0]["confidence"]
        self.assertEqual(first["verified_sessions"], 1)
        self.assertTrue((self.root / calibration.REVIEWS).is_file())
        # Later review of remaining fields retains the same report identity.
        args = ["apply", path, "--ledger", self.ledger, "--reviewed", approval,
                "--reviewer", "test", "--reason", "Other candidates", "--complete"]
        for i in range(1,70):
            args.extend(["--field", f"private-{i}:motion"])
        self.cli(*args)
        self.cli(*args)
        data = db.load_catalog(self.root)
        self.assertEqual((len(data["reports"]), len(data["rules"])), (2,71))
        self.assertEqual(json.loads(self.cli("pull", self.out))["complete"], 0)
        self.assertEqual(db.index(data["rules"], "rule_id")["private-69"]["fields"][0]["confidence"]["score"], 0)
        self.assertEqual(len(calibration.load(self.root)), 1)
        # Legacy report cannot count the same original calibration twice.
        legacy = dict(schema_version=1, report=deepcopy(logical["report"]), rules=[deepcopy(logical["rules"][0])])
        legacy["report"]["report_id"] = "legacy-report"
        legacy["rules"][0]["match"]["calibrations"] = [event]
        normalized = review.normalize(legacy)
        generated = {}
        with review.edit(self.root, generated=generated) as d:
            review.merge(d, normalized)
            review.review_calibrations(self.root, d, normalized, [event["digest"]], generated)
        data = db.load_catalog(self.root)
        first = db.index(data["rules"], "rule_id")["private-0"]["fields"][0]["confidence"]
        self.assertEqual(first["verified_sessions"], 1)
        public = dict(schema_version=1, report=logical["report"], rules=logical["rules"])
        with self.assertRaises(db.Invalid):
            review.normalize(public)
        db.validate_catalog(data)

    def test_unmapped_preserves_original_stamp_and_requires_explicit_binding(self):
        logical = packet(known=False)
        self.send(fragments(logical), 9000)
        self.cli("pull", self.out)
        path = self.out / (db.digest(logical) + ".json")
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        self.assertEqual(s["action"], "needs-game")
        self.cli("apply", path, "--ledger", self.ledger, "--reviewed", s["reviewed"], "--reviewer", "test",
                 "--reason", "not mapped", "--accept-report", fail=True)
        self.cli("inspect", path, "--output", self.summary, "--game-id", "example")
        s = db.read_json(self.summary)
        held = s["unmapped_calibrations"]
        self.assertEqual(len(held), 3)
        self.cli("apply", path, "--ledger", self.ledger, "--reviewed", s["reviewed"],
                 "--reviewer", "test", "--reason", "mapped using store ID",
                 "--game-id", "example", "--accept-report", "--field", "private-0:motion")
        self.assertEqual(calibration.load(self.root), {})
        self.assertEqual(intake.read_bundle(self.ledger / path.name)[1], logical)

    def test_bad_receipt_rejection_does_not_change_catalog(self):
        logical = packet()
        rows = fragments(logical)
        self.send(rows, 8000)
        with closing(sqlite3.connect(self.db)) as con, con:
            con.execute("UPDATE inbox_batches SET digest=?", ("0"*64,))
        self.assertEqual(json.loads(self.cli("pull", self.out))["invalid"], 1)
        self.assertEqual(db.load_catalog(self.root), test_catalog.fixture())

    def test_explicit_rejection_and_conflicting_fragment(self):
        logical = packet()
        rows = fragments(logical)
        self.send(rows, 8000)
        self.cli("pull", self.out)
        path = self.out / (db.digest(logical) + ".json")
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        self.cli("apply", path, "--ledger", self.ledger, "--reviewed", s["reviewed"],
                 "--reviewer", "test", "--reason", "invalid measurement", "--reject")
        self.assertEqual(db.load_catalog(self.root), test_catalog.fixture())
        self.assertEqual(json.loads(self.cli("pull", self.out))["complete"], 0)
        bad = deepcopy(rows[0])
        bad["record_id"] = "f"*32
        p = json.loads(bad["payload"])
        p["value"]["identity"]["executable"] = "Other.exe"
        bad["payload"] = db.canonical(p).decode()
        bad["digest"] = intake.sha_bytes(bad["payload"].encode())
        with self.assertRaises(db.Invalid):
            intake.assemble([*rows, bad])

    def test_invalid_proof_keeps_other_candidates_and_partial_state(self):
        logical = packet()
        logical["rules"][0]["match"]["calibrations"][0]["digest"] = "0"*64
        self.send(fragments(logical), 7000)
        self.cli("pull", self.out)
        path = self.out / (db.digest(logical) + ".json")
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        self.assertEqual(s["normalization_issues"][0]["reason"], "calibration differs from its reading")
        self.assertEqual(len(s["comparison"]["fields"]), 2)
        common = ["apply", path, "--ledger", self.ledger, "--reviewed", s["reviewed"],
                  "--reviewer", "test", "--reason", "review available fields", "--accept-report",
                  "--field", "private-0:motion", "--field", "private-1:motion"]
        self.cli(*common, "--verify-calibration", "0"*64, fail=True)
        self.cli(*common, "--complete")
        data = db.load_catalog(self.root)
        self.assertEqual(len(data["reports"]), 2)
        self.assertEqual(len(data["rules"]), 3)
        self.assertEqual(calibration.load(self.root), {})
        with closing(sqlite3.connect(self.db)) as con, con:
            states = con.execute("SELECT DISTINCT review_state FROM inbox_records").fetchall()
        self.assertEqual(states, [("partially_accepted",)])

    def test_competing_logical_digest_requires_explicit_rejection(self):
        a, b = packet(), packet()
        b["report"]["hdr"] = "sdr"
        arows, brows = fragments(a), fragments(b)
        for i, row in enumerate(brows):
            row["record_id"] = f"{i+200:032x}"
        self.send(arows, 6000)
        self.send(brows, 6001)
        counts = json.loads(self.cli("pull", self.out))
        self.assertEqual(counts["conflicts"], 2)
        path = self.out / (db.digest(b) + ".json")
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        self.assertTrue(s["identity_conflict"])
        common = ["apply", path, "--ledger", self.ledger, "--reviewed", s["reviewed"],
                  "--reviewer", "test", "--reason", "conflicting object"]
        self.cli(*common, "--accept-report", fail=True)
        self.cli(*common, "--reject")
        counts = json.loads(self.cli("pull", self.out))
        self.assertEqual(counts["complete"], 1)
        path = self.out / (db.digest(a) + ".json")
        self.cli("inspect", path, "--output", self.summary)
        s = db.read_json(self.summary)
        self.assertFalse(s["identity_conflict"])


if __name__ == "__main__":
    unittest.main()
