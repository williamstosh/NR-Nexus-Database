"""Explicit Node+Python integration test of receipt -> private review.
Run with the repository's D1-capable Node runtime and Python environment.
"""
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_intake_review as fixtures
import catalog as db
import contributions as review
import intake_review as intake


def main():
    node = sys.argv[1] if len(sys.argv) > 1 else "node"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        path = root / "inbox.sqlite"
        source = root / "packets.json"
        out = root / "export"
        logical = fixtures.packet(count=70, event_count=1900)
        report = logical["report"]
        report["hardware"]["gpu"] = "合成 GPU"
        report["settings"] = {"nr_requested": True, "scene_feed": False}
        # Preserve the Python canonical spelling rather than normalize JSON
        # numbers twice in different language runtimes.
        report["metrics"] = {"p99_ms": 8.33, "base_fps": 60.0,
                             "display_fps": 120.0, "latency_ms": 0.00003}
        logical["observations"] = [dict(consumer="sr", field="motion", requested=True,
                                        actual=True, source="native", status="consumed")]
        records = []
        for r in fixtures.fragments(logical):
            records.append({k: r[k] for k in ("record_id", "digest", "payload")})
        assert len(db.canonical(logical)) > 256 * 1024
        packets = []
        buffer = []

        def wrap(items):
            return dict(intake_schema=1, dataset="scene-feed",
                        batch_id=f"{len(packets)+20000:032x}",
                        digest=db.digest([[r["record_id"], r["digest"]] for r in items]),
                        records=items)

        for rec in reversed(records):
            trial = [*buffer, rec]
            if buffer and (len(trial) > 16 or len(db.canonical(wrap(trial))) > 250 * 1024):
                packets.append(wrap(buffer))
                buffer = []
            buffer.append(rec)
        if buffer:
            packets.append(wrap(buffer))

        # Write pure synthetic packets in the configured project temp location.
        db.write_atomic(source, db.canonical(packets))
        run = subprocess.run([node, str(Path(__file__).with_suffix(".mjs")), str(path), str(source)],
                             capture_output=True)
        assert run.returncode == 0, run.stderr.decode(errors="replace")
        response = db.parse(run.stdout)
        receipts = response["receipts"]
        print("Local Node/SQLite (not Cloudflare billing):", response["local_measurements"])
        assert len(receipts) == len(packets)
        inbox = intake.Local(path)
        try:
            counts = intake.pull(inbox, out)
        finally:
            inbox.conn.close()
        assert counts == dict(complete=1, incomplete=0, conflicts=0, invalid=0), counts
        bundle_path = out / (db.digest(logical) + ".json")
        joined, complete = intake.read_bundle(bundle_path)
        assert complete == logical
        assert len(joined["records"]) == len(records)
        assert {b["receipt_id"] for b in joined["batches"]} == {r["receipt_id"] for r in receipts}
        for rel, row in review.files(fixtures.test_catalog.fixture()):
            db.write_atomic(root / "data" / rel, review.pretty(row))
        comparison, proposal = intake.inspect(bundle_path, root)
        assert len(proposal["rules"]) == 70
        event = logical["rules"][0]["match"]["calibrations"][0]
        inbox = intake.Local(path)
        try:
            intake.apply(bundle_path, root, root/"private-review", comparison["reviewed"],
                         "synthetic-reviewer", "Independent fixture checked",
                         accept=True, fields=["private-0:motion"], event_digests=[event["digest"]],
                         complete=True, inbox=inbox)
            data = db.load_catalog(root)
            assert len(data["reports"]) == 2 and len(data["rules"]) == 2
            state = inbox.query("SELECT DISTINCT review_state FROM inbox_records")
            assert state == [{"review_state": "partially_accepted"}], state
        finally:
            inbox.conn.close()
        print(f"Worker→SQLite→review: {len(records)} records in {len(packets)} committed batches, "
              f"logical object {len(db.canonical(logical))} bytes, 70 rules / 1900 original events "
              "on first rule; one independent verified field, other fields not promoted.")


if __name__ == "__main__":
    main()
