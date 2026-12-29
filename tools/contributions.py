"""Inspect inert Issue JSON and replay reviewed contributions onto the latest data."""

from __future__ import annotations

import argparse
import json
import re
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

import calibration
import catalog as db
from calibration import READING

SCOPE = ("game_id", "engine", "game_build", "api", "route", "layout")


def normalize(raw, *, private=False):
    """A reporter can propose observations, never a score, revision or provenance."""
    if private:
        # Private intake reassembles a logical object, not a legacy exchange file.
        db.require(isinstance(raw, dict) and set(raw) == {"schema_version", "report", "rules"}
                   and raw["schema_version"] == 1 and isinstance(raw["rules"], list),
                   "invalid logical proposal")
        db.check(raw["report"], "report")
        for rule in raw["rules"]:
            db.check(rule, "rule")
    else:
        db.check(raw, "proposal")
    proposal = deepcopy(raw)
    report = proposal["report"]
    db.safe_id(report["report_id"])
    db.safe_id(report["game_id"])
    report.update(source="community", evidence_ids=[])
    db.index(proposal["rules"], "rule_id")
    registry = {}
    for rule in proposal["rules"]:
        db.safe_id(rule["rule_id"])
        db.require(all(rule[key] == report[key] for key in ("game_id", "game_build", "api", "route"))
                   or db.carrier_observes_bridge(rule, report), "proposed rule outside reported context")
        rule.update(revision=1, history=[], sources=[])
        rule["match"].pop("reviewed_fields", None)
        rule["match"].pop("tested_build", None)
        if "calibrations" in rule["match"]:
            events = calibration.proposal_events(rule)
            for event in events:
                calibration.bind(registry, event)
            rule["match"]["calibrations"] = events
        for field in rule["fields"]:
            field["confidence"] = dict(score=0, state="learning", source="community",
                                       evidence_ids=[report["report_id"]], verified_sessions=0,
                                       layout=rule["layout"], last_verified_at=None,
                                       contradictions=0)
        db.check_rule(rule, {report["report_id"]: report})
    return proposal


def read_proposal(path, event=False):
    if event:
        obj = db.read_json(path)
        db.require(isinstance(obj, dict) and isinstance(obj.get("issue"), dict), "missing issue")
        body = obj["issue"].get("body")
        db.require(isinstance(body, str), "missing Issue body")
    else:
        try:
            body = db.read_bytes(path, 256 * 1024).decode("utf-8")
        except UnicodeError as exc:
            raise db.Invalid("invalid UTF-8") from exc
    body = body.strip().removeprefix("### Report JSON").strip()
    fence = re.fullmatch(r"\x60{3}json\s*\n(.*?)\n\x60{3}", body, re.DOTALL)
    if fence:
        body = fence[1]
    db.require(len(body) <= 256 * 1024, "proposal too large")
    try:
        return normalize(db.parse(body.encode()))
    except UnicodeError as exc:
        raise db.Invalid("invalid UTF-8") from exc


def compare(rules, rule, field):
    """Keep comparisons local to the same build/layout. Never rank by vote count."""
    for candidate in rules:
        if any(candidate[key] != rule[key] for key in SCOPE if key not in ("game_build", "engine")):
            continue
        if not rule["game_id"] and (candidate["engine"].casefold() != rule["engine"].casefold()
                                   or candidate["match"].get("engine_version") != rule["match"].get("engine_version")):
            continue
        # Unversioned feedback can describe a build-independent reader. It
        # cannot join a measured build's calibration or add verified weight.
        feedback = (not rule["match"].get("calibrations")
                    and candidate["game_build"] is None and rule["game_build"] is None)
        alternate = not feedback and calibration.build(candidate) != calibration.build(rule)
        for value in candidate["fields"]:
            if value["field"] != field["field"]:
                continue
            # Descriptive prose and settings advice do not authorize reads.
            # Runtime constraints belong in the layout and reading parameters.
            identical = all(value[key] == field[key] for key in READING)
            if alternate:
                # Only the very same calibration can bridge a store build
                # and an EXE version. Never generalize this to other events.
                receipts = {calibration.reference(e) for e in rule["match"].get("calibrations", [])
                            if e["field"] == field["field"]}
                if not identical or not receipts or not receipts <= set(value["confidence"]["evidence_ids"]):
                    continue
            yield candidate, value, identical


def withdrawn_ids(data):
    # A reviewed successor above the cutoff may collect fresh observations.
    return ({row["rule_id"] for row in data["revocations"]}
            - {row["rule_id"] for row in data["rules"]})


def classify(data, proposal):
    report = proposal["report"]
    rid = report["report_id"]
    known = db.index(data["reports"], "report_id").get(rid)
    if known:
        action = "already-recorded" if db.canonical(report) == db.canonical(known) else "id-conflict"
    elif report["game_id"] not in db.index(data["games"], "game_id"):
        action = "needs-game"
    else:
        action = "report"
    comparison = []
    withdrawn = withdrawn_ids(data)
    for rule in proposal["rules"]:
        for field in rule["fields"]:
            matches = []
            for other, prior, same in compare(data["rules"], rule, field):
                c = prior["confidence"]
                matches.append(dict(rule_id=other["rule_id"], same=same, state=c["state"],
                                    reading={k: prior[k] for k in READING},
                                    source=c["source"], score=c["score"],
                                    verified_sessions=c["verified_sessions"],
                                    contradictions=c["contradictions"],
                                    last_verified_at=c["last_verified_at"],
                                    evidence_ids=c["evidence_ids"]))
            state = ("withdrawn" if rule["rule_id"] in withdrawn and not any(m["same"] for m in matches) else
                     "conflict" if any(not m["same"] for m in matches) else
                     "evidence" if matches else "new")
            comparison.append(dict(rule_id=rule["rule_id"], field=field["field"],
                                   reading={k: field[k] for k in READING},
                                   action=state, candidates=matches))
            events = [e for e in calibration.proposal_events(rule) if e["field"] == field["field"]]
            if events:
                comparison[-1]["calibrations"] = events
    return dict(data_version=data["data_version"], sha256=db.digest(proposal),
                game_id=report["game_id"], report_id=rid, action=action, fields=comparison)


def revise(rule, old, reason, *, reviewed=True):
    rule["revision"] = old["revision"] + 1
    rule["history"] = old["history"] + [dict(revision=old["revision"], reason=reason,
                                               digest=db.digest(old))]
    if reviewed:
        # A review is not a report or a new observation. Keep its revision
        # outside evidence_ids and outside the signature used to derive layout.
        previous = db.index(old["fields"], "field")
        decisions = {}
        for field in rule["fields"]:
            role = field["field"]
            before = previous.get(role)
            if not before or any(field[k] != before[k] for k in READING):
                continue
            if any(v != before["confidence"][k] for k, v in field["confidence"].items() if k != "evidence_ids"):
                decisions[role] = rule["revision"]
            elif role in old["match"].get("reviewed_fields", {}):
                decisions[role] = old["match"]["reviewed_fields"][role]
        rule["match"] = dict(rule["match"])
        rule["match"].pop("reviewed_fields", None)
        if decisions:
            rule["match"]["reviewed_fields"] = decisions


def merge(data, proposal, *, continue_report=False):
    """Apply a normalized report once, merging only identical per-field readings."""
    report = proposal["report"]
    report_id = report["report_id"]
    old = db.index(data["reports"], "report_id").get(report_id)
    if old is not None:
        db.require(db.canonical(old) == db.canonical(report), "report ID collision")
        if not continue_report:
            return False
    game = db.index(data["games"], "game_id").get(report["game_id"])
    db.require(game, "curate an unknown game before applying this report")
    if old is None:
        data["reports"].append(report)
    withdrawn = withdrawn_ids(data)
    rules = db.index(data["rules"], "rule_id")
    initial_rule_count = len(rules)
    before = {}
    for rule in proposal["rules"]:
        fresh = []
        for field in rule["fields"]:
            same = [(other, prior) for other, prior, equal in compare(rules.values(), rule, field)
                    if equal]
            if not same:
                fresh.append(field)
                continue
            for other, prior in same:
                if other["game_build"] not in (None, report["game_build"]):
                    # The matching event is already credited to the store
                    # build. This distinct report still belongs in reports.
                    continue
                ids = prior["confidence"]["evidence_ids"]
                if report_id not in ids:
                    before.setdefault(other["rule_id"], deepcopy(other))
                    ids.append(report_id)
        if fresh:
            # These are untrusted review inputs, not instructions for the
            # runtime. The author cannot transfer approval to a new reading.
            # Evidence for an identical active successor above does not
            # reinstate a retired proposal ID.
            db.require(rule["rule_id"] not in withdrawn, "withdrawn ID requires maintainer review")
            match = {k: v for k, v in rule["match"].items() if k not in ("calibrations", "reviewed_fields")}
            candidate = {**rule, "fields": fresh, "match": match}
            rid = candidate["rule_id"]
            if rid in rules:
                # The sender cannot overwrite an existing ID or mix a new field
                # into a trusted rule. Keep an independent learning candidate.
                rid = "community-" + db.digest(candidate)[:32]
                db.require(rid not in rules and rid not in withdrawn, "candidate ID collision")
                candidate["rule_id"] = rid
            rules[rid] = candidate
            data["rules"].append(candidate)
            game["rule_ids"].append(rid)
    for rid, prior in before.items():
        revise(rules[rid], prior, "Additional community evidence " + report_id, reviewed=False)
    return old is None or bool(before) or len(rules) != initial_rule_count


def review_calibrations(root, data, proposal, requested, generated):
    """Called under edit's lock after merging the independent report."""
    import research
    import research_sessions
    measured = research.target(root / research.DIRECTORY, research_sessions.PROJECT)
    raw = [db.read_json(measured)] if measured.is_file() else []
    reports = db.index(data["reports"], "report_id")
    approvals = calibration.load(root)
    recorded = {}
    registry = calibration.recorded_events(raw, reports, readings=recorded)
    calibration.review_index(approvals, reports, registry)
    calibration.accept(proposal, requested, approvals, registry)
    indexed = calibration.review_index(approvals, reports, registry)
    before = {r["rule_id"]: deepcopy(r) for r in data["rules"]
              if db.engine_scope(r) or any(calibration.identity(r, field) in indexed for field in r["fields"])}
    calibration.aggregate(data["rules"], reports, indexed, recorded)
    calibration.aggregate_engines(data["rules"], db.index(data["games"], "game_id"), reports, indexed, recorded)
    for rule in data["rules"]:
        old = before.get(rule["rule_id"])
        if old and old != rule:
            revise(rule, old, "Independently reviewed field calibration", reviewed=False)
    generated[str(calibration.REVIEWS)] = pretty(dict(schema_version=1, reviews=approvals))


def revoke(data, rid, revision, reason):
    rule = db.index(data["rules"], "rule_id").get(rid)
    db.require(rule and rule["revision"] == revision, "stale revocation target")
    data["rules"].remove(rule)
    for game in data["games"]:
        if rid in game["rule_ids"]:
            game["rule_ids"].remove(rid)
    data["revocations"].append(dict(rule_id=rid, revision=revision, reason=reason))


def files(data):
    yield Path("version.json"), {key: data[key] for key in ("schema_version", "data_version")}
    yield Path("revocations.json"), data["revocations"]
    for group, key in db.KINDS.items():
        for row in data[group]:
            yield Path(group, row[key] + ".json"), row


def pretty(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode()


@contextmanager
def edit(root, *, generated=None):
    # Read after acquiring the writer lock. Never replace other maintainers'
    # files from an older generated snapshot.
    lock = root / ".catalog.lock"
    lock.touch(exist_ok=False)
    try:
        old = db.load_catalog(root)
        updated = deepcopy(old)
        yield updated
        if db.canonical(old) != db.canonical(updated):
            updated["data_version"] += 1
        elif not generated:
            return
        for group, key in db.KINDS.items():
            updated[group].sort(key=lambda row: row[key])
        db.validate_catalog(updated)
        db.verify_transition(old, updated)
        published = root / "dist/scene-feed.json"
        if published.exists():
            db.verify_transition(db.read_json(published), updated)
        prior, next_rows = dict(files(old)), dict(files(updated))
        changed = [path for path in prior.keys() | next_rows.keys()
                   if db.canonical(prior.get(path)) != db.canonical(next_rows.get(path))]
        changed.sort(key=lambda path: (path.name == "version.json", path))
        backup = {}
        for rel in changed:
            dst = root / "data" / rel
            backup[dst] = db.read_bytes(dst) if rel in prior else None
            db.require((not dst.exists() and not dst.is_symlink()) if rel not in prior else
                       db.canonical(db.parse(backup[dst])) == db.canonical(prior[rel]),
                       "concurrent edit; retry against current data")
        # Only the offline compiler adds these files. Keep the research
        # source and its reverse index in the same edit as the rule rows.
        outputs = {}
        for rel, payload in (generated or {}).items():
            dst = root / rel
            db.require(Path(rel).parts[0] in ("sources", "docs") and ".." not in Path(rel).parts
                       and dst.resolve().is_relative_to(root.resolve()) and not dst.is_symlink(),
                       "invalid compilation output")
            backup[dst] = db.read_bytes(dst) if dst.exists() else None
            if backup[dst] is None or backup[dst].replace(b"\r\n", b"\n") != payload:
                outputs[dst] = payload
        done = []
        try:
            for dst, payload in outputs.items():
                db.write_atomic(dst, payload)
                done.append(dst)
            for rel in changed:
                dst = root / "data" / rel
                if rel in next_rows:
                    db.write_atomic(dst, pretty(next_rows[rel]))
                else:
                    dst.unlink()
                done.append(dst)
        except BaseException:
            for dst in reversed(done):
                if backup[dst] is None:
                    dst.unlink(missing_ok=True)
                else:
                    db.write_atomic(dst, backup[dst])
            raise
    finally:
        lock.unlink()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=db.ROOT)
    commands = cli.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="classify, normalize and fingerprint an Issue")
    inspect.add_argument("file", type=Path)
    inspect.add_argument("--event", action="store_true", help="read issue.body from a GitHub event")
    inspect.add_argument("--output", type=Path, help="write the normalized proposal for review")
    inspect.add_argument("--summary", type=Path, help="write a per-field comparison")
    apply = commands.add_parser("apply", help="replay an explicitly reviewed normalized proposal")
    apply.add_argument("file", type=Path)
    apply.add_argument("--reviewed", required=True, help="SHA-256 printed by inspect")
    apply.add_argument("--verify-calibration", action="append", metavar="DIGEST",
                       help="approve one independently checked field event from the summary (repeatable)")
    for name in ("revoke", "revise"):
        command = commands.add_parser(name)
        command.add_argument("rule_id")
        command.add_argument("--revision", required=True, type=int, help="expected current revision")
        command.add_argument("--reason", required=True)
        if name == "revise":
            command.add_argument("--replacement", required=True, type=Path, help="reviewed rule file")
    args = cli.parse_args()
    try:
        if args.command == "inspect":
            proposal = read_proposal(args.file, args.event)
            summary = classify(db.load_catalog(args.root), proposal)
            if args.output:
                db.write_atomic(args.output, db.canonical(proposal))
            if args.summary:
                db.write_atomic(args.summary, pretty(summary))
            print("Review:", summary["action"], [field["action"] for field in summary["fields"]])
            print("Normalized proposal sha256", summary["sha256"])
            return
        generated = {}
        with edit(args.root, generated=generated) as data:
            if args.command == "apply":
                proposal = read_proposal(args.file)
                db.require(db.digest(proposal) == args.reviewed, "review digest mismatch")
                merge(data, proposal)
                if args.verify_calibration:
                    review_calibrations(args.root, data, proposal, args.verify_calibration, generated)
            elif args.command == "revoke":
                revoke(data, args.rule_id, args.revision, args.reason)
            else:
                rule = db.index(data["rules"], "rule_id").get(args.rule_id)
                db.require(rule and rule["revision"] == args.revision, "stale revision target")
                replacement = db.read_json(args.replacement)
                db.check(replacement, "rule")
                db.require(replacement["rule_id"] == args.rule_id
                           and replacement["game_id"] == rule["game_id"], "rule identity change")
                revise(replacement, rule, args.reason)
                data["rules"][data["rules"].index(rule)] = replacement
        print("Data version", data["data_version"])
    except (OSError, db.Invalid) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
