"""Retain measured producer recipes in the same Raw jobs as source observations.

Local recording paths and the process timestamp are used only to join a field
to its own launch. The retained links identify reviewed public reports.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess

import catalog as db
from contributions import READING
import research

PROJECT = "williamstosh/DLSS5-NR-Nexus"
VERSION = 1


def launch_key(created):
    """Match IdentifyGame's FILETIME layout, including leading zero bytes."""
    value = 14695981039346656037
    for part in (created & 0xffffffff, created >> 32):
        for byte in part.to_bytes(8, "little"):
            value = (value ^ byte) * 1099511628211 & 0xffffffffffffffff
    return f"{value:016x}"


def observations(report, sample, learned):
    """Join only the current launch, not proof IDs inherited from the local cache."""
    db.check(report, "report")
    db.require(report["source"] == "nexus" and sample["schema"] == "scene-feed-cost/1",
               "expected a reviewed Nexus measurement")
    process = launch_key(sample["identity"]["created"])
    context = sample.get("context") or {}
    for key, other in (("game", "game_id"), ("build", "game_build")):
        if context.get(key) and report[other]:
            db.require(str(context[key]) == report[other], "report and recording differ")
    streams = sample["periods"]["capture"].get("consumer_streams") or []
    def key(record):
        return tuple(record[k] for k in ("field", "method", "format", "layout"))

    candidates = [r for r in learned["records"] if (r["api"], r["route"]) == (report["api"], report["route"])]
    occurrences = Counter(map(key, candidates))
    for record in candidates:
        c = record["confidence"]
        layout = record["layout"]
        if c["source"] != "local" or c["layout"] != layout:
            continue
        proof = "proof-" + process in c["evidence_ids"]
        conflict = "conflict-" + process in c["evidence_ids"]
        reading = {key: record[key] for key in READING}
        # A read can be valid for a graph even if no active consumer uses it.
        # The DEV receipt describes the location, not the value of an SDK call.
        used = sorted({stream["consumer"] for stream in streams if stream["frames"] > 0
                       for r in stream["rules"] or []
                       if key(r) == key(record) and occurrences[key(record)] == 1})
        if proof or conflict or used or "located" in c["evidence_ids"]:
            yield layout, reading, dict(report=report["report_id"], proof=proof, conflict=conflict,
                                        consumers=used, score=c["score"] if proof else None)


def collect(rows, layouts):
    """Extract recipes, not texture data, addresses, diagnostics or machine identifiers."""
    seen, reports, groups = set(), set(), defaultdict(dict)
    for report, sample, learned in rows:
        session = sample["identity"]["created"]
        db.require(session not in seen and report["report_id"] not in reports,
                   "duplicate launch or report in the research selection")
        seen.add(session)
        reports.add(report["report_id"])
        for layout, recipe, event in observations(report, sample, learned):
            scope = report["game_id"], report["api"], report["route"], layout
            item = groups[scope].setdefault(db.canonical(recipe), (recipe, []))
            item[1].append(event)
    for (game, api, route, layout), group in sorted(groups.items()):
        review = layouts.get(f"{game}/{api}/{route}/{layout}", {})
        fields = []
        for recipe, events in sorted(group.values(), key=lambda pair: db.canonical(pair[0])):
            method = recipe["method"]
            source = review.get("sources", {}).get(method, {})
            # Keep observations without a corresponding reader or source review, too.
            path = source.get("path", "scene_database_store.hpp")
            line = source.get("line", 20)
            fields.append(recipe | dict(path=path, line=line, kind="observation",
                research_confidence={"basis": "recorded-field", "score": 100},
                detail=dict(samples=sorted(events, key=lambda e: e["report"]),
                            semantics=source.get("semantics", "Recorded location and encoding"),
                            reviewed=recipe["field"] in source.get("reviewed_fields", []))))
        facts = dict(id=layout_id(game, api, route, layout),
                     game_id=game, name=review.get("name", game), api=api, route=route, layout=layout,
                     engine=review.get("engine"), settings=review.get("settings", []),
                     match=review.get("match", {}), license="MIT", fields=fields,
                     reason=review.get("reason", "Recorded location. No consumer equivalence claimed."),
                     paths=sorted({f["path"] for f in fields} | {"scene_database_catalog.hpp"}))
        db.public(facts)
        yield facts


def layout_id(game, api, route, layout):
    return "session-" + db.digest([game, api, route, layout])[:24]


def observed_rules(row, links, games, reports, prior, withdrawn, assign, prefix):
    """Use the producer's calibration result. The Raw score only rates the recording."""
    game, layout = row["game_id"], row["layout"]
    base = prefix + layout_id(game, row["api"], row["route"], layout)
    engine = row["engine"] or games.get(game, {}).get("engine") or "Unknown"
    rule = dict(game_id=game, api=row["api"], route=row["route"], engine=engine,
                game_build=row.get("game_build"), layout=layout, match=row["match"], fields=[],
                revision=1, history=[], settings=row["settings"], sources=[])
    grouped = defaultdict(list)
    for item, (source, status) in zip(row["fields"], links, strict=True):
        reading = {key: item[key] for key in READING}
        if game not in games or not db.implemented_reader(rule, reading):
            status.update(state="unmapped", reason="No matching reader for this recorded location")
            continue
        samples = item["detail"]["samples"]
        for event in samples:
            report = reports.get(event["report"])
            db.require(report and report["source"] == "nexus"
                       and all(report[k] == rule[k] for k in ("game_id", "api", "route")),
                       "recorded field references an unrelated report")
        proofs = {event["report"] for event in samples if event["proof"]}
        contradictions = {event["report"] for event in samples if event["conflict"]}
        if not proofs and not contradictions:
            status.update(state="hint", reason="Observed only. No new calibration or contradiction")
            continue
        scores = [e["score"] for e in samples if e["proof"]]
        # Local telemetry uses double. Catalog v1 stores integer points.
        # Keep the original value in Raw and never round up across 95.
        score = int(max(scores, default=55))
        if not item["detail"]["reviewed"] or contradictions:
            score = min(90, score)
        grouped[reading["field"]].append((reading, score, [(source, status, proofs, contradictions)]))
    variants = {}
    for field, candidates in sorted(grouped.items()):
        for rid, (recipe, score, evidence, disputed) in assign(base, field, candidates, prior, withdrawn):
            if rid in withdrawn:
                for _, status, *_ in evidence:
                    status.update(state="blocked", reason="Withdrawn observation")
                continue
            target = variants.setdefault(rid, deepcopy(rule) | {"rule_id": rid})
            proofs, conflicts, ids = set(), set(), set()
            for origin, status, verified, rejected in evidence:
                ids.add(status["id"])
                proofs.update(verified)
                conflicts.update(rejected)
                if origin not in target["sources"]:
                    target["sources"].append(origin)
            if conflicts:
                score = min(score, 90)
            direct = score >= 95 and bool(proofs)
            for _, status, *_ in evidence:
                status["rules"].append(rid)
                status.update(state="direct" if direct else "learning",
                              reason="Conflicting readings" if disputed else "Observed producer binding")
            confidence = dict(score=score, state="confirmed" if direct else "learning", source="nexus",
                              evidence_ids=sorted(ids | proofs | conflicts), verified_sessions=len(proofs),
                              layout=layout, last_verified_at=max((reports[r]["date"] for r in proofs), default=None),
                              contradictions=len(conflicts))
            target["fields"].append(recipe | {"confidence": confidence})
    for rid, target in variants.items():
        db.check_rule(target, reports)
        if rid not in games[game]["rule_ids"]:
            games[game]["rule_ids"].append(rid)
    return variants


def extend(base, incoming):
    """Update just the selected layouts, without re-reading earlier captures."""
    research.check(base, PROJECT, base["commit"])
    db.require(base["extractor"] == incoming["extractor"] == "research_sessions", "wrong study")
    combined = deepcopy(base)
    jobs, files = combined["jobs"], combined["files"]
    for job in jobs.values():
        if "recorded_files" not in job:
            job["recorded_files"] = {path: files[path] for path in job["paths"]}
    files.update(incoming["files"])
    combined["commit"] = incoming["commit"]
    for new in incoming["jobs"].values():
        # Keep citations, code hashes and reviews pinned to each producer
        # build. The projection joins identical recipes across these jobs.
        fresh = new["facts"]
        key = layout_id(fresh["game_id"], fresh["api"], fresh["route"], fresh["layout"])
        commit = new["source_commit"]
        if key in jobs and jobs[key]["source_commit"] != commit:
            key += "-" + commit
        recorded = new.get("recorded_files", incoming["files"])
        pinned = {p: recorded[p] for p in new["paths"]}
        if key not in jobs:
            jobs[key] = deepcopy(new)
            jobs[key]["recorded_files"] = pinned
            jobs[key]["facts"]["id"] = key
            jobs[key]["fact_digest"] = db.digest(jobs[key]["facts"])
            continue
        job = jobs[key]
        for path, sha in job["recorded_files"].items():
            db.require(pinned.setdefault(path, sha) == sha, "conflicting file at the same revision")
        old = job["facts"]
        fields = {db.canonical({k: f[k] for k in READING}): f for f in old["fields"]}
        for item in fresh["fields"]:
            reading = db.canonical({k: item[k] for k in READING})
            if reading not in fields:
                fields[reading] = deepcopy(item)
                continue
            known = fields[reading]
            samples = {s["report"]: s for s in known["detail"]["samples"]}
            for sample in item["detail"]["samples"]:
                db.require(samples.setdefault(sample["report"], sample) == sample,
                           "conflicting record for the same measurement")
            # A later observation need not carry a new semantic review.
            use_new = item["detail"]["reviewed"] or not known["detail"]["reviewed"]
            retained = deepcopy(item) if use_new else known
            retained["detail"]["samples"] = [samples[k] for k in sorted(samples)]
            fields[reading] = retained
        row = deepcopy(fresh) if fresh["match"] else old
        row["id"] = key
        row["fields"] = [fields[k] for k in sorted(fields)]
        row["paths"] = sorted({f["path"] for f in fields.values()} | {"scene_database_catalog.hpp"})
        paths = sorted(set(row["paths"]) | {"LICENSE"})
        jobs[key] = dict(version=VERSION, source_commit=commit, facts=row, paths=paths, fact_digest=db.digest(row),
                         recorded_files={p: pinned[p] for p in paths})
    for job in jobs.values():
        pinned = job["recorded_files"]
        job["dependency_digest"] = research.fingerprint(job, pinned, research.group_digests(pinned))
        if all(files[p] == sha for p, sha in pinned.items()):
            del job["recorded_files"]
    return research.check(combined, PROJECT, combined["commit"])


def study(plan, nexus, base=None):
    """Build a review candidate from one pinned input, without exporting private captures."""
    from import_nexus import verify
    commit = plan["commit"]
    db.require(research.revision(commit), "expected the complete Nexus source revision")
    rows = []
    for trial in plan["sessions"]:
        report, sample, learned = (db.read_json(Path(trial[k])) for k in ("report", "cost", "learned"))
        verify("scene-feed-cost", sample, report, period=trial["period"])
        db.require(commit[:8] in report["nexus_build"], "report refers to a different Nexus build")
        rows.append((report, sample, learned))
    facts = list(collect(rows, plan["layouts"]))
    paths = {"LICENSE"}
    for row in facts:
        paths.update(research.fact_paths(row))
    files = {}
    lengths = {}
    for path in sorted(paths):
        content = subprocess.check_output(["git", "-C", str(nexus), "cat-file", "blob", commit + ":" + path])
        files[path] = hashlib.sha256(content).hexdigest()
        lengths[path] = len(content.splitlines())
    groups = research.group_digests(files)
    jobs = {}
    for row in facts:
        db.require(all(f["line"] <= lengths[f["path"]] for f in row["fields"]), "invalid evidence line")
        job = dict(version=VERSION, source_commit=commit, paths=sorted(set(row["paths"]) | {"LICENSE"}),
                   facts=row, fact_digest=db.digest(row))
        job["dependency_digest"] = research.fingerprint(job, files, groups)
        jobs[row["id"]] = job
    incoming = research.check(dict(schema_version=research.SCHEMA, repository=PROJECT,
                                   extractor="research_sessions", commit=commit, files=files, jobs=jobs),
                              PROJECT, commit)
    return extend(base, incoming) if base else incoming


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plan", required=True, type=Path, help="Local selection of sessions and reviewed semantics")
    cli.add_argument("--nexus", required=True, type=Path, help="Nexus repository containing the source revision")
    cli.add_argument("--base", type=Path, help="Earlier measured Raw data whose observations should be retained")
    cli.add_argument("--out", required=True, type=Path, help="New file to review before adopting the observations")
    args = cli.parse_args()
    candidate = study(db.read_json(args.plan), args.nexus, db.read_json(args.base) if args.base else None)
    with args.out.open("xb") as stream:
        stream.write(research.encode(candidate))


if __name__ == "__main__":
    main()
