"""Adopt a reviewed public Scene Feed candidate and its source locks together."""
from __future__ import annotations
import argparse
import base64
from pathlib import Path
import json

import catalog as db
import research

JOURNAL = ".knowledge-source-transaction.json"


def data(path):
    return path.read_bytes() if path.is_file() else None


def pack(value):
    return base64.b64encode(value).decode("ascii") if value is not None else None


def unpack(value):
    return base64.b64decode(value, validate=True) if value is not None else None


def recover(root, journal):
    """A prepared transaction is rolled back unless all writes were committed.
    Do not destroy independently changed files or partial original evidence.
    """
    if not journal.exists():
        return False
    record = json.loads(journal.read_text("utf-8"))
    db.require(record["state"] in ("prepared","committed"),"invalid source transaction")
    entries=[]
    for row in record["files"]:
        path=root/row["path"]
        db.require(research.safe_path(row["path"]) and path.resolve().is_relative_to(root.resolve()),
                   "invalid transaction destination")
        before,after=unpack(row["before"]),unpack(row["after"])
        actual=data(path)
        db.require(actual in (before,after),"source transaction superseded by independent edit")
        if record["state"]=="committed":
            db.require(actual==after,"committed source transaction missing result")
        entries.append((path,before,after,actual))
    if record["state"]=="prepared":
        for path,before,after,actual in reversed(entries):
            if actual==before:
                continue
            if before is None:
                path.unlink()
            else:
                db.write_atomic(path,before)
    journal.unlink()
    return True


def transaction(root, journal, changes):
    db.require(not journal.exists(),"recover incomplete source transaction first")
    record={"state":"prepared","files":[dict(path=p.relative_to(root).as_posix(),
                                            before=pack(before),after=pack(after))
                                         for p,before,after in changes]}
    # This journal is temporary transaction evidence, not public Raw.
    payload=lambda: (json.dumps(record,sort_keys=True)+"\n").encode()
    db.write_atomic(journal,payload())
    try:
        for path,before,after in changes:
            db.require(data(path)==before,"source changed during adoption")
            db.write_atomic(path,after)
        record["state"]="committed"
        db.write_atomic(journal,payload())
    except BaseException:
        recover(root,journal)
        raise
    recover(root,journal)


def adopt(root, journal, candidate, review, branch=None):
    """Reviewed evidence must name the exact candidate and prior source state.
    The caller supplies an actual independent source review, never synthetic approval.
    """
    recover(root,journal)
    project=candidate["repository"]
    sha=candidate["commit"]
    research.check(candidate,project,sha)
    projects_path=root/"sources/community-projects.json"
    pins_path=root/"sources/community-revisions.json"
    raw_path=research.target(root/research.DIRECTORY,project)
    projects=db.read_json(projects_path)
    pins=db.read_json(pins_path)
    db.require(projects.keys()==pins.keys(),"existing source lock mismatch")
    list(research.sources(root))
    db.require((project in projects)==raw_path.is_file(),"unregistered source path collision")
    old=db.read_json(raw_path) if raw_path.is_file() else None
    if old:
        research.check(old,project,pins[project])
    if old==candidate:
        return False
    db.require(review.get("decision")=="accepted"
               and review.get("candidate_digest")==db.digest(candidate)
               and review.get("prior_digest")== (db.digest(old) if old else None)
               and review.get("source_revision")==sha
               and isinstance(review.get("reviewer"),str) and bool(review["reviewer"].strip())
               and isinstance(review.get("proof_refs"),list) and bool(review["proof_refs"]),
               "stale or incomplete source-review receipt")
    new_project=project not in projects
    old_pin=pins.get(project)
    if new_project:
        db.require(isinstance(branch,str) and branch.strip(),"new source needs its exact tracking branch")
        projects[project]=branch
    pins[project]=sha
    changes=[]
    targets=[(raw_path,research.encode(candidate))]
    if new_project:
        targets.append((projects_path,research.encode(projects)))
    if old_pin!=sha:
        targets.append((pins_path,research.encode(pins)))
    for path,payload in targets:
        before=data(path)
        if before!=payload:
            changes.append((path,before,payload))
    if changes:
        transaction(root,journal,changes)
    # Same source reader/lock check used by the existing projection.
    list(research.sources(root))
    return bool(changes)


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root",type=Path,default=db.ROOT)
    cli.add_argument("--journal",type=Path,required=True)
    cli.add_argument("--candidate",type=Path)
    cli.add_argument("--review",type=Path)
    cli.add_argument("--branch")
    cli.add_argument("--recover",action="store_true")
    args=cli.parse_args()
    root=args.root.resolve()
    journal=args.journal.resolve()
    db.require(not any(journal.is_relative_to(root/f) for f in ("sources","data","dist")),
               "journal must be outside public data")
    if args.recover:
        print(json.dumps({"recovered":recover(root,journal)}))
    else:
        db.require(args.candidate and args.review,"candidate and independent review required")
        print(json.dumps({"adopted":adopt(root,journal,db.read_json(args.candidate),
                                          db.read_json(args.review),args.branch)}))


if __name__=="__main__":
    main()
