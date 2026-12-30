"""Merge public tracking receipts into the durable queue and record real task outcomes."""
from __future__ import annotations
import argparse
from pathlib import Path
import json
import re
import catalog as db
from knowledge_loop import ACTIVE, QUEUE, now, save, key, merge_source_links


def read(path):
    return db.read_json(path) if path.is_file() else {}


def validate(queue):
    db.require(isinstance(queue,dict),"queue must be an object")
    for k,row in queue.items():
        db.require(re.fullmatch("[0-9a-f]{64}",k) and key(row)==k and row["job_key"]==k
                   and row["state"] in ACTIVE,"invalid job identity")


def merge(current, proposed):
    validate(current); validate(proposed)
    merged=current.copy()
    for k,row in proposed.items():
        # A scan can add work but never overwrite an extant task's authoritative state.
        prior=merged.get(k)
        if prior and prior["kind"]=="source-retry" and row["kind"]=="source-retry" and row["observed"]>prior["observed"] and not prior.get("task_id"):
            # Automated source health is not a research assignment.
            merged[k]=row
        elif prior:
            merged[k]=merge_source_links(prior,row)
        else:
            merged[k]=merge_source_links(row,row)
    return merged


TRANSITIONS={
    "queued":{"running","waiting-pc","waiting-authority","blocked","closed","rejected"},
    "running":{"ready-review","waiting-pc","waiting-authority","blocked","retry","closed","rejected"},
    "ready-review":{"running","accepted","rejected","waiting-authority","blocked","retry"},
    "waiting-pc":{"running","queued","blocked","closed"},
    "waiting-authority":{"running","accepted","closed","rejected"},
    "blocked":{"queued","running","closed","rejected"},
    "retry":{"queued","running","closed","rejected"},
    "accepted":{"closed"},
    "rejected":set(),
    "closed":set(),
}


def transition(queue, job, expected, state, evidence):
    validate(queue)
    row=queue[job]
    db.require(row["state"]==expected,"stale task state; reread owner")
    if state==expected:
        return False
    db.require(state in TRANSITIONS[expected],"illegal job transition")
    db.require(isinstance(evidence,dict) and isinstance(evidence.get("reason"),str)
               and evidence["reason"].strip(),"state transition requires actual reason")
    task=evidence.get("task_id",row.get("task_id"))
    # Prevent duplicate active assignments and don't allow a rescan to replace owner.
    if state=="running":
        db.require(isinstance(task,str) and task.strip(),"running requires actual task ID")
        db.require(not row.get("task_id") or row["task_id"]==task or evidence.get("previous_task_finished") is True,
                   "existing owner needs actual terminal receipt before replacement")
        db.require(not any(k!=job and v.get("task_id")==task and v["state"]=="running"
                           for k,v in queue.items()),"duplicate active task")
    if state=="accepted":
        db.require(evidence.get("proof_refs") and evidence.get("reviewer"),"accepted needs independent proof")
    queue[job]=row|{"state":state,"task_id":task,"last_transition":now(),"receipt":evidence}
    return True


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ledger",type=Path,default=db.ROOT/QUEUE)
    sub=cli.add_subparsers(dest="action",required=True)
    m=sub.add_parser("merge"); m.add_argument("proposal",type=Path)
    t=sub.add_parser("transition"); t.add_argument("job"); t.add_argument("expected"); t.add_argument("state")
    t.add_argument("evidence",type=Path)
    args=cli.parse_args()
    before=read(args.ledger)
    if args.action=="merge":
        after=merge(before,db.read_json(args.proposal))
    else:
        after=before.copy()
        transition(after,args.job,args.expected,args.state,db.read_json(args.evidence))
    if before!=after:
        db.require(read(args.ledger)==before,"queue changed concurrently; replay on latest ledger")
        save(args.ledger,after)
    print(json.dumps({"changed":before!=after,"jobs":len(after)},sort_keys=True))


if __name__=="__main__":
    main()
