"""Field calibration identities shared by offline research and explicit Issue review."""
from __future__ import annotations

from collections import defaultdict
import hashlib
from pathlib import Path
import re

import catalog as db

READING = ("field", "method", "format", "value", "words")
VERIFIED = "verified-calibration-"
CONFLICT = "conflicting-calibration-"
REVIEWS = Path("sources/field-reviews.json")


def payload(scope, reading):
    # Compact JSON, same order as the producer's optional proposal. A report
    # name, presentation settings, API consumer and player are not part of it.
    return [scope[k] for k in ("game_id", "game_build", "api", "route", "layout")] + [
        reading[k] for k in READING]


def stamp(scope, reading, event_id, outcome):
    db.require(isinstance(event_id, str) and re.fullmatch("[0-9a-f]{32}", event_id)
               and outcome in ("proof", "conflict"), "invalid calibration identity")
    raw = ["nr-calibration-v1", event_id, outcome, *payload(scope, reading)]
    # canonical() terminates catalog files with LF. The compact wire array does not.
    digest = hashlib.sha256(db.canonical(raw)[:-1]).hexdigest()
    return dict(event_id=event_id, outcome=outcome, field=reading["field"], digest=digest)


def proposal_events(rule):
    """Validate attribution, not trust. Issue authors cannot grant themselves proofs."""
    entries = rule["match"].get("calibrations", [])
    db.require(isinstance(entries, list), "expected a list of calibrations")
    fields = {f["field"]: f for f in rule["fields"]}
    seen = {}
    for entry in entries:
        db.require(isinstance(entry, dict) and isinstance(entry.get("field"), str)
                   and entry["field"] in fields, "unbound calibration")
        expected = stamp(rule, fields[entry["field"]], entry.get("event_id"), entry.get("outcome"))
        db.require(entry == expected, "calibration differs from its reading")
        db.require(seen.setdefault(entry["event_id"], entry) == entry, "conflicting calibration identity")
    return list(seen.values())


def capture(scope, reading, process):
    # An existing private launch proof can identify repeated imports of one
    # capture. Its anonymous digest stays offline, including for legacy files.
    # It is not an exported event ID or evidence of a new calibration.
    return db.digest(["nr-capture-v1", process, *payload(scope, reading)])


def reference(event):
    return (VERIFIED if event["outcome"] == "proof" else CONFLICT) + event["digest"]


def bind(index, event):
    key, digest = event["event_id"], event["digest"]
    db.require(index.setdefault(key, digest) == digest, "calibration identity reused for a different result")


def check_observation(index, report, layout, reading, sample):
    if not sample.get("event_id"):
        return
    outcome = "conflict" if sample["conflict"] else "proof"
    build = sample.get("producer_build", report["game_build"])
    db.require(build is None or isinstance(build, str), "invalid producer build")
    expected = stamp(report | {"layout": layout, "game_build": build}, reading, sample["event_id"], outcome)
    db.require((sample["proof"] or sample["conflict"]) and expected.items() <= sample.items(),
               "recorded calibration differs from its reading")
    bind(index, expected)


def recorded_events(raw, reports):
    """Validate identities across the entire archive, even in currently unmapped fields."""
    registry = {}
    for source in raw:
        if source.get("extractor") != "research_sessions":
            continue
        for job in source["jobs"].values():
            row = job["facts"]
            for reading in row["fields"]:
                if reading["kind"] != "observation":
                    continue
                for event in reading["detail"]["samples"]:
                    if event.get("event_id"):
                        db.require(event["report"] in reports, "calibration report missing")
                        check_observation(registry, reports[event["report"]], row["layout"], reading, event)
    return registry


def build(rule):
    # Existing reviewed cross-build rules retain their runtime scope. Only
    # the version actually measured contributes to the evidence group.
    return rule["game_build"] or rule["match"].get("tested_build")


def identity(rule, field):
    game = rule["game_id"]
    engine = None if game else [rule["engine"].casefold(), rule["match"].get("engine_version")]
    return db.digest([engine, *payload(rule | {"game_build": build(rule)}, field)])


def load(root):
    path = root / REVIEWS
    if not path.exists():
        return {}
    data = db.read_json(path)
    db.require(data.get("schema_version") == 1 and isinstance(data.get("reviews"), dict),
               "unknown calibration review schema")
    return data["reviews"]


def accept(proposal, requested, approvals, registry):
    """Select only attestations independently verified by the maintainer.

    Approval of report wording or of a proposed reader is not a calibration.
    The register is a review decision log, not a second set of reading recipes.
    """
    available = {}
    for rule in proposal["rules"]:
        fields = db.index(rule["fields"], "field")
        for event in proposal_events(rule):
            reading = fields[event["field"]]
            available[event["digest"]] = event | dict(
                reading=identity(rule, reading), report=proposal["report"]["report_id"],
                proposal=db.digest(proposal))
    db.require(set(requested) <= available.keys(), "reviewed calibration not in this proposal")
    for key in sorted(set(requested)):
        event = available[key]
        bind(registry, event)
        original = approvals.setdefault(event["event_id"], event)
        db.require(original["digest"] == key and original["reading"] == event["reading"],
                   "calibration reused with a different scope")


def review_index(approvals, reports, registry):
    indexed = defaultdict(list)
    for key, item in sorted(approvals.items()):
        db.require(key == item["event_id"] and item["report"] in reports and
                   reports[item["report"]]["source"] == "community", "calibration report missing")
        bind(registry, item)
        indexed[item["reading"]].append(item)
    return indexed


def measured_receipts(rules, reports):
    """Stamps credited by a measured reader, regardless of the report's version namespace."""
    return {key for rule in rules if rule["sources"] for field in rule["fields"]
            for key in field["confidence"]["evidence_ids"]
            if key not in reports and key.startswith((VERIFIED, CONFLICT))}


def aggregate(rules, reports, indexed):
    """Replay audited community receipts on identical fields (including recompiled Raw)."""
    if not indexed:
        return
    measured = measured_receipts(rules, reports)
    for rule in rules:
        for field in rule["fields"]:
            events = indexed.get(identity(rule, field))
            if not events or not db.implemented_reader(rule, field):
                continue
            confidence = field["confidence"]
            ids = set(confidence["evidence_ids"])
            proofs, conflicts = 0, 0
            date = confidence["last_verified_at"]
            for entry in events:
                ref = reference(entry)
                report = reports[entry["report"]]
                # A source-side proof may travel via Carrier. The final SDK
                # outcome does not participate in this decision.
                scope = rule | {"game_build": build(rule)}
                expected = stamp(scope, field, entry["event_id"], entry["outcome"])
                db.require(expected.items() <= entry.items() and
                           (all(report[k] == scope[k] for k in ("game_id", "game_build", "api", "route"))
                            or db.carrier_observes_bridge(scope, report)), "unrelated calibration review")
                if ref in ids or ref in measured:
                    continue
                ids.update((ref, entry["report"]))
                if entry["outcome"] == "proof":
                    proofs += 1
                    date = max(report["date"], date or "")
                else:
                    conflicts += 1
            if not proofs and not conflicts:
                continue
            count = confidence["verified_sessions"] + proofs
            contradictions = confidence["contradictions"] + conflicts
            points = confidence["score"]
            if proofs and field["field"] not in rule["match"].get("reviewed_fields", {}):
                prior = (confidence["source"] in ("mod", "upstream", "engine")
                         and not confidence["verified_sessions"] and points >= 80)
                points = score(max(points, 95 if prior else 88), count,
                               sum(k.startswith(VERIFIED) for k in ids if k not in reports))
            if contradictions:
                points = min(points, 90)
            confidence.update(source="nexus", score=points, verified_sessions=count,
                              contradictions=contradictions, last_verified_at=date,
                              state="confirmed" if points >= 95 and count else "learning",
                              evidence_ids=sorted(ids))


def score(points, count, identified):
    """Reuse the producer's 88/96 weights, then one point per further verified event."""
    if count < 2:
        return points
    return max(points, min(100, 96 + min(count - 2, identified)))


def historical_score(confidence, reports):
    """Do not turn a previous sum into a trusted prior for its own inputs."""
    if confidence["source"] != "nexus" or confidence["state"] != "confirmed":
        return False
    stamps = sum(key.startswith(VERIFIED) for key in confidence["evidence_ids"] if key not in reports)
    count = confidence["verified_sessions"]
    return count > stamps or confidence["score"] > score(88, count, stamps)


def independent(samples, reports):
    """Choose one representative per calibration, across pins, uploads and legacy captures.

    The public metric hash alone is not an identity. Use it to associate old
    observations only if a stable capture identity was not recorded.
    """
    groups, owners, historical = {}, {}, defaultdict(set)
    for sample in samples:
        if not (sample["proof"] or sample["conflict"]):
            continue
        keys = set()
        if sample.get("capture_digest"):
            keys.add(("capture", sample["capture_digest"]))
        if sample.get("event_id"):
            keys.add(("event", sample["event_id"]))
        if not keys:
            keys.add(("report", sample["report"]))
        known = {owners[k] for k in keys if k in owners}
        group = min(known, default=len(owners))
        rows = groups.setdefault(group, [])
        for other in known - {group}:
            rows.extend(groups.pop(other))
            for key in owners:
                if owners[key] == other:
                    owners[key] = group
        rows.append(sample)
        for key in keys:
            owners[key] = group
    # Old Raw observations may point only at a reviewed measurement. A
    # reimport with a new ID can enrich that association without minting a
    # second proof. Distinct identified launches with identical metrics stand.
    for group, rows in groups.items():
        for row in rows:
            historical[("report", row["report"])].add(group)
            for key in reports[row["report"]].get("evidence_ids", []):
                if key.startswith("nexus-scene-feed-cost-"):
                    historical[("measurement", key)].add(group)
    for aliases in historical.values():
        active = sorted(k for k in aliases if k in groups)
        if len(active) <= 1:
            continue
        old = [k for k in active if all(not (r.get("event_id") or r.get("capture_digest"))
                                       for r in groups[k])]
        target = next((k for k in active if k not in old), active[0])
        for key in old:
            if key != target:
                groups[target].extend(groups.pop(key))
    # A disagreement in one launch cannot also support the very same reading.
    # Keep every corresponding stamp for cross-channel deduplication, even if
    # two historical exports of a single capture carried different stamps.
    for rows in groups.values():
        primary = min(rows, key=lambda row: (not row["conflict"], not row.get("event_id"),
                                             reports[row["report"]]["date"], row["report"]))
        yield primary | {"aliases": {reference(row) for row in rows if row.get("event_id")}}
