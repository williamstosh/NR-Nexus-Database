"""Adopt a staged Haptics refresh and independently reviewed affected profiles."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
import re
from pathlib import Path

import catalog as db
import haptics as hp
import haptics_research as raw
import haptics_review as review
import haptics_upstream as upstream
from haptics_extractors import READERS
from haptics_lock import catalog_lock
import knowledge_adopt as transaction
import research


def staged_inputs(directory):
    return {key: db.read_json(directory / (key + ".json")) for key in ("report", "candidate", "pin")}


def verify_pin(root, lock, old, staged):
    candidate, pin, report = (staged[k] for k in ("candidate", "pin", "report"))
    raw.validate_source(candidate)
    sid = candidate["source_id"]
    previous = lock["sources"][sid]
    db.require(report["status"] in ("review", "unchanged") and not report["conflicts"]
               and not report["license_changes"] and report["source_id"] == sid
               and report["pinned"] == previous["commit"] and report["commit"] == pin["commit"]
               and research.revision(pin["commit"]) and candidate["project"] == old["project"]
               and candidate["url"] == old["url"] and candidate["terms"] == old["terms"] == "mit"
               and candidate["license_file"] == old["license_file"]
               and candidate["revision"] in (old["revision"], pin["commit"])
               and pin["reader"] == previous["reader"], "stale or unrelated Haptics source stage")
    version, paths, _ = READERS[pin["reader"]]
    license_hash = lock["licenses"][candidate["license_file"]]
    db.require(hashlib.sha256(raw.license_bytes(root, candidate)).hexdigest() == license_hash
               and pin["reader_version"] == version and pin["files"].keys() == pin["jobs"].keys() == paths.keys(),
               "Haptics reader or reviewed license changed")
    for path, cats in paths.items():
        job = pin["jobs"][path]
        db.require(isinstance(pin["files"][path], str)
                   and re.fullmatch(r"[0-9a-f]{64}", pin["files"][path])
                   and job["fact_digest"] == db.digest(upstream.job_facts(candidate, path, cats))
                   and job["dependency_digest"] == research.dependency_digest(version, pin["files"], [path],
                                                               {"LICENSE": license_hash}),
                   "staged Haptics job differs from its exact pin or facts")


def verify_research_only(root, lock, sources, source):
    """Adopt public findings without registering an invented executable reader."""
    raw.validate_source(source)
    # Raw has public citation URLs unlike runtime and private preference
    # fields. Validate these with the existing Haptics URL contract, then
    # use the shared private-marker checker for all other text/JSON keys.
    def public_fields(value):
        if isinstance(value, dict):
            return {key: public_fields(child) for key, child in value.items()}
        if isinstance(value, list):
            return [public_fields(child) for child in value]
        if isinstance(value, str) and value.startswith("https://"):
            raw.public_url(value)
            return value.removeprefix("https://")
        return value

    db.public(public_fields(source))
    sid = source["source_id"]
    db.require(sid not in lock["sources"] and source["kind"] not in
               {"community", "community-preference", "measurement"}
               and source.get("terms") in {"facts", "research", "original", "mit"}
               and not raw.license_changes(root, {sid: source}),
               "expected independently reviewed public research without a pinned reader")
    old = sources.get(sid)
    if old:
        base = f"https://github.com/{source['project']}"
        same_repo = all(url == base or url.startswith(base + "/") for url in (old["url"], source["url"]))
        db.require(old["kind"] not in {"community", "community-preference", "measurement"}
                   and old["project"] == source["project"]
                   and (old["url"] == source["url"] or same_repo),
                   "an unrelated public source cannot replace existing Raw")

def plan(root, staged, proposals=(), withdrawals=(), previous=None):
    """Run the actual review and projection before any catalog mutation."""
    baseline = hp.build(root, verify=True)
    library = db.read_json(root / hp.SOURCE)
    sources = raw.read_sources(root)
    lock = db.read_json(root / raw.UPSTREAM)
    source = staged["candidate"]
    sid = source["source_id"]
    research_only = staged.get("kind") == "research-only"
    if research_only:
        db.require(set(staged) == {"kind", "candidate"} and not proposals and not withdrawals,
                   "research-only adoption cannot edit runtime profiles")
        verify_research_only(root, lock, sources, source)
    else:
        verify_pin(root, lock, sources[sid], staged)
    candidate_sources = sources | {sid: source}
    rows = {e["profile"]["profile_id"]: e for e in library["profiles"]}
    prior_profiles = db.index(baseline["profiles"], "profile_id")
    entries, approved = review.prepare(list(proposals), candidate_sources) if proposals else ([], None)
    retained = deepcopy(library["revocations"])
    selected = set()
    for entry in entries:
        pid = entry["profile"]["profile_id"]
        selected.add(pid)
        if pid in rows and rows[pid] != entry:
            row = entry["profile"]
            db.require(row["revision"] > prior_profiles[pid]["revision"] and
                       row["history"][:prior_profiles[pid]["revision"]] == hp.revision_history(prior_profiles[pid]),
                       "affected profile must preserve its published parent revision")
        rows[pid] = entry
    for withdrawal in withdrawals:
        db.require(set(withdrawal) == {"profile_id", "revision", "reason"},
                   "invalid scoped Haptics withdrawal")
        pid = withdrawal["profile_id"]
        db.require(pid not in selected and pid in rows and pid in prior_profiles
                   and withdrawal["revision"] == prior_profiles[pid]["revision"]
                   and isinstance(withdrawal["reason"], str) and withdrawal["reason"].strip(),
                   "stale or overlapping Haptics withdrawal")
        selected.add(pid)
        rows.pop(pid)
        retained.append(withdrawal | {"history": hp.revision_history(prior_profiles[pid])})
    profiles = [rows[k] for k in sorted(rows)] if selected else library["profiles"]
    prospective = library | {"profiles": profiles, "revocations": retained}
    # This verifies *all* unchanged approvals too, so a changed source cannot
    # leave an old consumer silently bound to obsolete facts.
    projected, index = hp.project(root, prospective, candidate_sources)
    if research_only:
        db.require(projected == baseline, "research-only adoption cannot alter active profiles or provenance")
    if projected != baseline:
        prospective["data_version"] += 1
        projected, index = hp.project(root, prospective, candidate_sources)
    hp.verify_transition(baseline, projected, withdrawals=retained)
    if previous is not None:
        hp.verify_transition(previous, projected, withdrawals=retained)

    new_lock = deepcopy(lock)
    if not research_only:
        new_lock["sources"][sid] = staged["pin"]
    targets = {raw.RAW/(sid+".json"): source, raw.UPSTREAM: new_lock, hp.SOURCE: prospective,
               raw.INDEX: index, hp.SNAPSHOT: projected}
    expected = {"stage_digest": db.digest(staged), "source_revision": source["revision"] if research_only else staged["pin"]["commit"],
                "prior": {p.as_posix(): db.digest(db.read_json(root/p)) if (root/p).is_file() else None for p in targets},
                "target": {p.as_posix(): db.digest(value) for p, value in targets.items()},
                "profile_review_digest": approved, "proposals_digest": db.digest(list(proposals)),
                "withdrawals_digest": db.digest(list(withdrawals)),
                "previous_snapshot_digest": db.digest(previous) if previous is not None else None,
                "data_version": projected["data_version"]}
    return expected, targets


def adopt(root, journal, staged, proposals, withdrawals, receipt, previous=None):
    """Consume an independent review bound to the preview. Never create approval."""
    root, journal = root.resolve(), journal.resolve()
    db.require(not any(journal.is_relative_to(root/p) for p in ("data", "dist", "sources")),
               "transaction journal must not be public data")
    with catalog_lock(root / hp.SOURCE):
        transaction.recover(root, journal)
        db.require(receipt.get("decision") == "accepted" and isinstance(receipt.get("reviewer"), str)
                   and receipt["reviewer"].strip() and isinstance(receipt.get("proof_refs"), list)
                   and receipt["proof_refs"], "independent Haptics review required")
        expected = receipt["expected"]
        db.require(expected["stage_digest"] == db.digest(staged)
                   and expected["proposals_digest"] == db.digest(list(proposals))
                   and expected["withdrawals_digest"] == db.digest(list(withdrawals))
                   and expected["previous_snapshot_digest"] == (db.digest(previous) if previous is not None else None),
                   "review does not bind this staged source or withdrawal")
        # Only exact target state is idempotent; an intervening change must
        # be re-reviewed, not overwritten by an older journal or approval.
        sid = staged["candidate"]["source_id"]
        db.safe_id(sid)
        allowed = {p.as_posix() for p in (raw.RAW/(sid+".json"), raw.UPSTREAM, hp.SOURCE, raw.INDEX, hp.SNAPSHOT)}
        db.require(set(expected["target"]) == allowed, "invalid reviewed Haptics target paths")
        if all((root/p).is_file() and db.digest(db.read_json(root/p)) == digest
               for p, digest in expected["target"].items()):
            return False
        actual, targets = plan(root, staged, proposals, withdrawals, previous)
        db.require(actual == expected, "stale Haptics review; inspect latest data")
        changes = []
        for path, value in targets.items():
            destination = root / path
            before = transaction.data(destination)
            after = db.canonical(value) if path == hp.SNAPSHOT else research.encode(value)
            if staged.get("kind") == "research-only" and before is not None and db.digest(db.read_json(destination)) == db.digest(value):
                continue
            if before != after:
                changes.append((destination, before, after))
        if changes:
            transaction.transaction(root, journal, changes)
        hp.build(root, verify=True)
        return bool(changes)


def recover(root, journal):
    """Recover before reading any stage, even if its temporary artifact expired."""
    root, journal = root.resolve(), journal.resolve()
    db.require(not any(journal.is_relative_to(root/p) for p in ("data", "dist", "sources")),
               "transaction journal must not be public data")
    with catalog_lock(root / hp.SOURCE):
        recovered = transaction.recover(root, journal)
        if recovered:
            hp.build(root, verify=True)
        return recovered

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=db.ROOT)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stage", type=Path)
    mode.add_argument("--research-source", type=Path, help="reviewed public Raw without an executable reader")
    mode.add_argument("--recover-only", action="store_true")
    cli.add_argument("--profiles", type=Path)
    cli.add_argument("--withdrawals", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--journal", type=Path)
    cli.add_argument("--review", type=Path)
    args = cli.parse_args()
    if args.recover_only:
        db.require(args.journal is not None, "recovery requires the existing transaction journal")
        print(json.dumps({"recovered": recover(args.root, args.journal)}))
        return
    staged = (dict(kind="research-only", candidate=db.read_json(args.research_source))
              if args.research_source else staged_inputs(args.stage))
    proposals = db.read_json(args.profiles) if args.profiles else []
    withdrawals = db.read_json(args.withdrawals) if args.withdrawals else []
    previous = db.read_json(args.previous) if args.previous else None
    if args.review:
        db.require(args.journal is not None, "adoption requires a private transaction journal")
        print(json.dumps({"adopted": adopt(args.root, args.journal, staged, proposals, withdrawals,
                                            db.read_json(args.review), previous)}))
    else:
        expected, _ = plan(args.root, staged, proposals, withdrawals, previous)
        print(json.dumps(expected, sort_keys=True))


if __name__ == "__main__":
    main()
