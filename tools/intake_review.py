"""Private Scene Feed inbox review. No public intake reads or automatic approval."""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import urllib.error
import urllib.request

import calibration
import catalog as db
import contributions as review

DATASET = "scene-feed"
PAGE_SIZE = 100
ID = re.compile(r"[0-9a-f]{32}")
DIGEST = re.compile(r"[0-9a-f]{64}")
PART_KEYS = {"report_id", "object_digest", "part_index", "part_count", "kind", "value"}

def exact(value, keys):
    db.require(isinstance(value, dict) and set(value) == set(keys), "invalid intake structure")


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def checked_id(value, pattern):
    db.require(isinstance(value, str) and pattern.fullmatch(value), "invalid intake identity")
    return value


def number(value, minimum=0):
    db.require(type(value) is int and value >= minimum, "invalid fragment index")
    return value


def part(row):
    checked_id(row["record_id"], ID)
    checked_id(row["digest"], DIGEST)
    db.require(row["dataset"] == DATASET, "wrong dataset")
    raw = row["payload"].encode("utf-8")
    db.require(sha_bytes(raw) == row["digest"], "record content does not match receipt")
    value = db.parse(raw)
    db.require(db.canonical(value) == raw, "noncanonical fragment content")
    exact(value, PART_KEYS)
    db.public(value)
    db.safe_id(value["report_id"])
    checked_id(value["object_digest"], DIGEST)
    index, count = number(value["part_index"]), number(value["part_count"], 1)
    db.require(index < count, "fragment index outside logical object")
    db.require(value["kind"] in ("summary", "rule", "calibrations"), "unknown fragment type")
    v = value["value"]
    if value["kind"] == "summary":
        exact(v, ("report", "identity", "observations"))
        db.require(index == 0, "summary must be first")
        report = v["report"]
        db.require(isinstance(report, dict), "invalid report")
        db.check(report | {"game_id": "unmapped"} if report.get("game_id") is None else report, "report")
    elif value["kind"] == "rule":
        exact(v, ("index", "rule"))
        db.require(index > 0, "rule cannot be first")
        number(v["index"])
        db.check(v["rule"], "rule")
    else:
        exact(v, ("index", "offset", "events"))
        db.require(index > 0, "calibrations cannot be first")
        number(v["index"])
        number(v["offset"])
        db.require(isinstance(v["events"], list) and bool(v["events"]), "invalid events")
        for event in v["events"]:
            exact(event, ("event_id", "digest", "outcome", "field"))
            checked_id(event["event_id"], ID)
            checked_id(event["digest"], DIGEST)
            db.require(event["outcome"] in ("proof", "conflict"), "invalid event outcome")
            db.check(event["field"], "field")
    return value


def check_batches(records, batches):
    """Verify every exported record belongs to an actually committed batch."""
    received = {}
    batch_ids = {}
    for b in batches:
        batch_id = checked_id(b["batch_id"], ID)
        db.require(batch_id not in batch_ids, "duplicate batch")
        batch_ids[batch_id] = b
        db.require(b["dataset"] == DATASET, "wrong batch dataset")
        checked_id(b["receipt_id"], ID)
        db.require(bool(b["received_at"]), "missing receipt time")
        items = b["items"]
        db.require(len(items) == b["record_count"], "incomplete receipt")
        db.require([i["ordinal"] for i in items] == list(range(len(items))), "invalid receipt order")
        pairs = [[checked_id(i["record_id"], ID), checked_id(i["digest"], DIGEST)] for i in items]
        db.require(len({p[0] for p in pairs}) == len(pairs), "duplicate receipt item")
        db.require(db.digest(pairs) == checked_id(b["digest"], DIGEST), "batch digest mismatch")
        for record_id, digest in pairs:
            db.require(received.setdefault(record_id, digest) == digest, "conflicting receipt")
    db.require(all(received.get(r["record_id"]) == r["digest"] for r in records), "missing committed receipt")


def assemble(records):
    """Reassemble sparse ordered fragments; retries can duplicate identical parts."""
    db.require(records, "empty object")
    unique = {}
    ids = {}
    first = part(records[0])
    for row in records:
        p = part(row)
        db.require(ids.setdefault(row["record_id"], row["digest"]) == row["digest"], "record ID collision")
        db.require(all(p[k] == first[k] for k in ("report_id", "object_digest", "part_count")),
                   "conflicting object identity")
        db.require(unique.setdefault(p["part_index"], p) == p, "conflicting fragments")
    if len(unique) != first["part_count"]:
        return None
    summary = None
    rules = {}
    events = defaultdict(dict)
    for index in range(first["part_count"]):
        p = unique[index]
        obj = p["value"]
        if p["kind"] == "summary":
            exact(obj, ("report", "identity", "observations"))
            db.require(summary is None and isinstance(obj["report"], dict)
                       and obj["report"].get("report_id") == first["report_id"], "invalid report fragment")
            summary = deepcopy(obj)
        elif p["kind"] == "rule":
            exact(obj, ("index", "rule"))
            ri = number(obj["index"])
            db.require(ri not in rules, "duplicate rule fragment")
            rules[ri] = deepcopy(obj["rule"])
        else:
            exact(obj, ("index", "offset", "events"))
            ri, offset = number(obj["index"]), number(obj["offset"])
            db.require(isinstance(obj["events"], list) and obj["events"], "invalid calibration fragment")
            for i, e in enumerate(obj["events"], offset):
                db.require(i not in events[ri], "overlapping calibration fragment")
                events[ri][i] = e
    db.require(summary is not None, "missing report summary")
    db.require(set(rules) == set(range(len(rules))) and set(events) <= rules.keys(), "invalid logical rule order")
    for ri, chunks in events.items():
        db.require(set(chunks) == set(range(len(chunks))), "missing calibration fragment")
        rule = rules[ri]
        db.require(isinstance(rule, dict) and isinstance(rule.get("match"), dict) and
                   rule["match"].get("calibrations", []) == [], "overlapping calibration data")
        rule["match"]["calibrations"] = [chunks[i] for i in range(len(chunks))]
    summary["rules"] = [rules[i] for i in range(len(rules))]
    db.require(db.digest(summary) == first["object_digest"], "logical object digest mismatch")
    return summary


def projection(logical, game_id=None):
    """Retain unmapped and conflicting observations without invalidating the rest."""
    original = logical["report"].get("game_id")
    if not original and not game_id:
        return None, [], []
    db.require(not original or game_id in (original, None), "mapped report identity differs")
    report = deepcopy(logical["report"])
    if not original:
        db.safe_id(game_id)
        report["game_id"] = game_id
    p = review.normalize(dict(schema_version=1, report=report, rules=[]), private=True)
    held, issues = [], []
    rule_groups = defaultdict(list)
    for rule in logical["rules"]:
        rule_groups[rule["rule_id"]].append(rule)
    for rid, group in rule_groups.items():
        if len(group) != 1:
            issues.append(dict(rule_id=rid, reason="duplicate rule identity"))
            continue
        r = deepcopy(group[0])
        event_list = r["match"].get("calibrations", [])
        if not original:
            if r["game_id"] not in (None, game_id):
                issues.append(dict(rule_id=rid, reason="rule identity differs from mapping"))
                continue
            if r["game_id"] != game_id:
                # Binding this game does not create a new proof. Keep original
                # anonymous event ID/digest, which describe the unmapped scope.
                held.extend(event_list)
                event_list = []
                r["game_id"] = game_id
        # Validate each event against its actual field. An invalid claimed
        # proof is not a reason to hide another usable reading in this rule.
        fields = defaultdict(list)
        for field in r["fields"]:
            fields[field["field"]].append(field)
        remaining = []
        for event in event_list:
            if event.get("field") not in fields:
                issues.append(dict(rule_id=rid, event_id=event.get("event_id"), reason="unbound calibration"))
        for role, readings in fields.items():
            if len(readings) != 1:
                issues.append(dict(rule_id=rid, field=role, reason="duplicate field identity"))
                continue
            subset = deepcopy(r)
            subset["fields"] = readings
            valid_events = []
            for e in event_list:
                if e.get("field") != role:
                    continue
                try:
                    expected = calibration.stamp(r, readings[0], e.get("event_id"), e.get("outcome"))
                    db.require(e == expected, "calibration differs from its reading")
                    valid_events.append(e)
                except db.Invalid:
                    issues.append(dict(rule_id=rid, field=role, event_id=e.get("event_id"),
                                       reason="calibration differs from its reading"))
            event_digests = defaultdict(set)
            for e in valid_events:
                event_digests[e["event_id"]].add(e["digest"])
            conflicts = {key for key, digests in event_digests.items() if len(digests) > 1}
            issues.extend(dict(rule_id=rid, field=role, event_id=key, reason="conflicting calibration identity")
                          for key in sorted(conflicts))
            if "calibrations" in subset["match"]:
                subset["match"]["calibrations"] = [e for e in valid_events if e["event_id"] not in conflicts]
            try:
                normalized = review.normalize(dict(schema_version=1, report=report, rules=[subset]),
                                              private=True)["rules"][0]
                remaining.append(normalized)
            except db.Invalid as exc:
                issues.append(dict(rule_id=rid, field=role, reason=str(exc)))
        if not remaining:
            continue
        merged = remaining[0]
        merged["fields"] = [n["fields"][0] for n in remaining]
        if "calibrations" in merged["match"]:
            merged["match"]["calibrations"] = [
                e for n in remaining for e in n["match"].get("calibrations", [])]
        p["rules"].append(merged)
    digests = defaultdict(set)
    for rule in p["rules"]:
        for e in rule["match"].get("calibrations", []):
            digests[e["event_id"]].add(e["digest"])
    conflicting = {key for key, values in digests.items() if len(values) > 1}
    for rule in p["rules"]:
        if "calibrations" in rule["match"]:
            rule["match"]["calibrations"] = [e for e in rule["match"]["calibrations"]
                                                if e["event_id"] not in conflicting]
    issues.extend(dict(event_id=key, reason="conflicting calibration identity") for key in sorted(conflicting))
    return p, held, issues

class Local:
    """Development SQLite mirror of the deployed D1 schema."""
    def __init__(self, path):
        db.require(path.is_file(), "SQLite inbox does not exist")
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row

    def query(self, sql, params=(), *, write=False):
        with self.conn:
            result = self.conn.execute(sql, params)
            return [dict(row) for row in result.fetchall()]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Remote:
    """Maintainer-only official D1 query API. Never passes a token to a client."""
    def __init__(self):
        account = checked_id(os.environ.get("CLOUDFLARE_ACCOUNT_ID"), ID)
        database = os.environ.get("CLOUDFLARE_DATABASE_ID", "")
        db.require(bool(re.fullmatch(r"[0-9a-f-]{36}", database)), "invalid D1 database identity")
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{account}/d1/database/{database}/query"
        self.token = os.environ.get("CLOUDFLARE_API_TOKEN")
        db.require(bool(self.token), "D1 maintenance token unavailable")
        self.opener = urllib.request.build_opener(NoRedirect())

    def query(self, sql, params=(), *, write=False):
        data = json.dumps(dict(sql=sql, params=params)).encode()
        request = urllib.request.Request(self.url, data=data, method="POST",
                    headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token})
        try:
            with self.opener.open(request, timeout=30) as r:
                payload = json.load(r)
        except (OSError, ValueError) as e:
            raise db.Invalid("private D1 query failed") from e
        db.require(payload.get("success") and isinstance(payload.get("result"), list)
                   and len(payload["result"]) == 1 and payload["result"][0].get("success"), "D1 query failed")
        return payload["result"][0].get("results", [])


def paged(inbox, sql, params, key):
    cursor = ""
    while True:
        rows = inbox.query(sql, (*params, cursor, PAGE_SIZE))
        if not rows:
            return
        yield from rows
        cursor = rows[-1][key]


def pull(inbox, out):
    # Include settled siblings when new fragments/retries arrive. Keyset avoids
    # skipping rows when other submissions arrive or reviews change concurrently.
    groups = defaultdict(list)
    invalid = 0
    columns = "SELECT dataset,record_id,digest,payload,received_at,review_state,first_batch "
    for row in paged(inbox, columns + "FROM inbox_records WHERE dataset=? AND review_state='pending_review' "
                     "AND record_id>? ORDER BY record_id LIMIT ?", (DATASET,), "record_id"):
        try:
            p = part(row)
            groups[(p["report_id"], p["object_digest"])].append(row)
        except (KeyError, ValueError, UnicodeError):
            invalid += 1
    pending_reports = {report_id for report_id, _ in groups}
    if pending_reports:
        for row in paged(inbox, columns + "FROM inbox_records WHERE dataset=? "
                         "AND review_state<>'pending_review' AND record_id>? ORDER BY record_id LIMIT ?",
                         (DATASET,), "record_id"):
            try:
                p = part(row)
                if p["report_id"] in pending_reports:
                    groups[(p["report_id"], p["object_digest"])].append(row)
            except (KeyError, ValueError, UnicodeError):
                invalid += 1
    objects = defaultdict(set)
    for (report_id, digest), rows in groups.items():
        if any(row["review_state"] != "rejected" for row in rows):
            objects[report_id].add(digest)
    event_sets = defaultdict(set)
    for rows in groups.values():
        for row in rows:
            fragment = part(row)
            if fragment["kind"] != "calibrations":
                continue
            for event in fragment["value"]["events"]:
                event_sets[event["event_id"]].add(event["digest"])
    conflicting_events = {key for key, digests in event_sets.items() if len(digests) > 1}
    counts = dict(complete=0, incomplete=0, conflicts=0, invalid=invalid)
    for (report_id, digest), records in groups.items():
        if all(r["review_state"] != "pending_review" for r in records):
            continue
        try:
            logical = assemble(records)
            batch_ids = {r["first_batch"] for r in records}
            batches = []
            for batch_id in sorted(batch_ids):
                rows = inbox.query("SELECT * FROM inbox_batches WHERE dataset=? AND batch_id=?", (DATASET, batch_id))
                db.require(len(rows) == 1, "missing batch receipt")
                b = rows[0]
                b["items"] = inbox.query("SELECT record_id,digest,ordinal FROM batch_items WHERE dataset=? AND batch_id=? "
                                         "ORDER BY ordinal", (DATASET, batch_id))
                batches.append(b)
            check_batches(records, batches)
            conflict = len(objects[report_id]) > 1
            bundle = dict(dataset=DATASET, records=records, batches=batches,
                          object_digest=digest, identity_conflict=conflict,
                          event_conflicts=sorted(conflicting_events.intersection(
                              {event["event_id"] for row in records for event in (
                                  part(row)["value"]["events"] if part(row)["kind"] == "calibrations" else [])})))
            db.write_atomic(out / (digest + ".json"), db.canonical(bundle))
            counts["conflicts" if conflict else "complete" if logical is not None else "incomplete"] += 1
        except (KeyError, ValueError, UnicodeError):
            counts["invalid"] += 1
    return counts


def read_bundle(path, *, allow_conflict=False):
    # The public snapshot limit is not a private transport/object limit.
    # Read only local exports; individual records still use the bounded parser.
    try:
        bundle = json.loads(path.read_text("utf-8"), object_pairs_hook=db._object, parse_constant=db._finite,
                            parse_float=db._finite)
    except (ValueError, OSError) as e:
        raise db.Invalid("invalid private export") from e
    exact(bundle, ("dataset", "records", "batches", "object_digest", "identity_conflict", "event_conflicts"))
    db.require(bundle["dataset"] == DATASET, "wrong dataset")
    check_batches(bundle["records"], bundle["batches"])
    db.require(allow_conflict or not bundle["identity_conflict"], "report ID has competing logical digests")
    logical = assemble(bundle["records"])
    db.require(logical is not None, "object still incomplete")
    db.require(db.digest(logical) == bundle["object_digest"], "object digest mismatch")
    return bundle, logical


def reviewed_events(root, data):
    import research
    import research_sessions
    measured = research.target(root / research.DIRECTORY, research_sessions.PROJECT)
    raw = [db.read_json(measured)] if measured.is_file() else []
    reports = db.index(data["reports"], "report_id")
    registry = calibration.recorded_events(raw, reports)
    calibration.review_index(calibration.load(root), reports, registry)
    return registry


def inspect(path, root, game_id=None):
    b, logical = read_bundle(path, allow_conflict=True)
    proposal, held, issues = projection(logical, game_id)
    summary = dict(dataset=DATASET, object_digest=b["object_digest"], identity=logical["identity"],
                   observations=logical["observations"], mapping=game_id, unmapped_calibrations=held,
                   normalization_issues=issues)
    summary["pending_event_conflicts"] = b["event_conflicts"]
    if proposal is None:
        summary.update(action="needs-game", report_id=logical["report"]["report_id"])
    else:
        catalog = db.load_catalog(root)
        registry = reviewed_events(root, catalog)
        for rule in proposal["rules"]:
            for event in calibration.proposal_events(rule):
                known = registry.get(event["event_id"])
                if known and known != event["digest"]:
                    issues.append(dict(rule_id=rule["rule_id"], event_id=event["event_id"],
                                       reason="calibration identity conflicts with recorded evidence"))
        summary["comparison"] = review.classify(catalog, proposal)
    summary["identity_conflict"] = b["identity_conflict"]
    # Stable across refreshes of the inbox and catalog. Replaying always reads
    # the latest catalog, while the digest binds the exact object and mapping.
    summary["reviewed"] = db.digest([DATASET, b["object_digest"], game_id, proposal])
    return summary, proposal


def select(proposal, fields, event_digests):
    selected = set(fields)
    result = []
    available = set()
    for rule in proposal["rules"]:
        subset = deepcopy(rule)
        subset["fields"] = []
        for f in rule["fields"]:
            key = rule["rule_id"] + ":" + f["field"]
            available.add(key)
            if key in selected:
                subset["fields"].append(f)
        if subset["fields"]:
            roles = {f["field"] for f in subset["fields"]}
            if "calibrations" in subset["match"]:
                subset["match"]["calibrations"] = [
                    e for e in subset["match"]["calibrations"] if e["field"] in roles]
            result.append(subset)
    db.require(selected <= available, "selected field missing from proposal")
    events = {e["digest"] for rule in result for e in calibration.proposal_events(rule)}
    db.require(set(event_digests) <= events, "calibration missing from selected fields")
    return dict(schema_version=1, report=proposal["report"], rules=result)


def mark_review(inbox, bundle, proposal, ledger, reject, unresolved):
    decisions = [db.read_json(path) for path in ledger.glob("*.decision.json")]
    decisions = [d for d in decisions if d["object_digest"] == bundle["object_digest"]]
    accepted_report = any(d["report_accepted"] for d in decisions)
    accepted_fields = {field for d in decisions for field in d["fields"]}
    all_fields = ({r["rule_id"] + ":" + f["field"] for r in proposal["rules"] for f in r["fields"]}
                  if proposal else set())
    status = ("rejected" if reject and not (accepted_report or accepted_fields)
              else "accepted" if not reject and all_fields <= accepted_fields and not unresolved
              else "partially_accepted")
    rows = bundle["records"]
    # D1 allows a bounded parameter count. Retry already marked rows after an
    # interrupted multi-statement status update without relabeling other reviews.
    for start in range(0, len(rows), 40):
        block = rows[start:start+40]
        pairs = [(r["record_id"], r["digest"]) for r in block]
        placeholders = ",".join("(?,?)" for _ in pairs)
        result = inbox.query("UPDATE inbox_records SET review_state=? WHERE dataset=? "
                             "AND review_state IN ('pending_review',?) AND (record_id,digest) IN (" +
                             placeholders + ") RETURNING record_id,digest",
                             (status, DATASET, status, *(x for pair in pairs for x in pair)), write=True)
        db.require({(r["record_id"], r["digest"]) for r in result} == set(pairs),
                   "not all inbox review states were updated; private decision retained")


def apply(path, root, ledger, reviewed, reviewer, reason, *, game_id=None, accept=False,
          fields=(), event_digests=(), complete=False, reject=False, inbox=None):
    bundle, logical = read_bundle(path, allow_conflict=reject)
    summary, proposal = inspect(path, root, game_id)
    db.require(summary["reviewed"] == reviewed, "review digest mismatch")
    db.require(bool(reviewer and reason), "review responsibility and reason required")
    db.require(not reject or not (accept or fields or event_digests), "conflicting review decisions")
    db.require(accept or fields or reject, "select report, fields or rejection")
    if reject:
        complete = True
    if not reject:
        db.require(proposal is not None, "curate and bind unknown game first")
        subset = select(proposal, fields, event_digests)
        generated = {}
        with review.edit(root, generated=generated) as data:
            if not accept:
                known = db.index(data["reports"], "report_id").get(proposal["report"]["report_id"])
                db.require(known == proposal["report"], "accept the report independently before its fields")
            review.merge(data, subset, continue_report=True)
            if event_digests:
                review.review_calibrations(root, data, subset, event_digests, generated)

    # Review ledger and input archive are private. Persist the decision before
    # marking records; retrying an interrupted mark replays the same digest.
    ledger.mkdir(parents=True, exist_ok=True)
    object_digest = bundle["object_digest"]
    archive = ledger / (object_digest + ".json")
    db.write_atomic(archive, db.canonical(bundle))
    decision = dict(object_digest=object_digest, reviewed=reviewed, reviewer=reviewer, reason=reason,
                    report_accepted=accept, fields=sorted(set(fields)),
                    calibrations=sorted(set(event_digests)), rejected=reject,
                    completed=complete, mapping=game_id)
    decision_id = db.digest(decision)
    decision_path = ledger / (decision_id + ".decision.json")
    if not decision_path.exists():
        db.write_atomic(decision_path, review.pretty(decision | dict(reviewed_at=datetime.now(timezone.utc).isoformat())))
    if complete and inbox:
        mark_review(inbox, bundle, proposal, ledger, reject,
                    summary["normalization_issues"] or summary["unmapped_calibrations"])
    return decision_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=db.ROOT)
    parser.add_argument("--sqlite", type=Path, help="local development mirror; otherwise D1 environment credentials")
    sub = parser.add_subparsers(dest="action", required=True)
    pull_cmd = sub.add_parser("pull")
    pull_cmd.add_argument("output", type=Path)
    inspect_cmd = sub.add_parser("inspect")
    inspect_cmd.add_argument("file", type=Path)
    inspect_cmd.add_argument("--game-id")
    inspect_cmd.add_argument("--output", type=Path, required=True)
    apply_cmd = sub.add_parser("apply")
    apply_cmd.add_argument("file", type=Path)
    apply_cmd.add_argument("--game-id")
    apply_cmd.add_argument("--ledger", type=Path, required=True)
    apply_cmd.add_argument("--reviewed", required=True)
    apply_cmd.add_argument("--reviewer", required=True)
    apply_cmd.add_argument("--reason", required=True)
    apply_cmd.add_argument("--accept-report", action="store_true")
    apply_cmd.add_argument("--field", action="append", default=[], metavar="RULE:FIELD")
    apply_cmd.add_argument("--verify-calibration", action="append", default=[])
    apply_cmd.add_argument("--complete", action="store_true", help="finish remaining review (unselected items unused)")
    apply_cmd.add_argument("--reject", action="store_true")
    args = parser.parse_args()
    try:
        connect = lambda: Local(args.sqlite) if args.sqlite else Remote()
        if args.action == "pull":
            print(json.dumps(pull(connect(), args.output)))
        elif args.action == "inspect":
            summary, _ = inspect(args.file, args.root, args.game_id)
            db.write_atomic(args.output, review.pretty(summary))
            print("Review digest", summary["reviewed"])
        else:
            inbox = connect() if args.complete or args.reject else None
            print("Review decision", apply(args.file, args.root, args.ledger, args.reviewed,
                   args.reviewer, args.reason, game_id=args.game_id, accept=args.accept_report,
                   fields=args.field, event_digests=args.verify_calibration, complete=args.complete,
                   reject=args.reject, inbox=inbox))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as e:
        # Do not echo private payloads, request headers, or filesystem paths.
        parser.error(str(e) if isinstance(e, db.Invalid) else "private intake review failed")


if __name__ == "__main__":
    main()
