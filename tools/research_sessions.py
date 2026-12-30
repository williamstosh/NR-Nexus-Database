"""Retain measured producer recipes in the same Raw jobs as source observations.

Local recording paths and the process timestamp are used only to join a field
to its own launch. The retained links identify reviewed public reports.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
from itertools import chain
from pathlib import Path
import re
import subprocess

import calibration
import catalog as db
from contributions import READING
import import_nexus
import research
import research_learning

PROJECT = "williamstosh/DLSS5-NR-Nexus"
VERSION = 1


def launch_key(created):
    """Match IdentifyGame's FILETIME layout, including leading zero bytes."""
    value = 14695981039346656037
    for part in (created & 0xffffffff, created >> 32):
        for byte in part.to_bytes(8, "little"):
            value = (value ^ byte) * 1099511628211 & 0xffffffffffffffff
    return f"{value:016x}"


def observations(report, sample, learned, period="capture"):
    """Join only the current launch, not proof IDs inherited from the local cache."""
    db.check(report, "report")
    db.require(report["source"] == "nexus" and sample["schema"] == "scene-feed-cost/1",
               "expected a reviewed Nexus measurement")
    process = launch_key(sample["identity"]["created"])
    context = sample.get("context") or {}
    for key, other in (("game", "game_id"), ("build", "game_build")):
        if context.get(key) and report[other]:
            db.require(str(context[key]) == report[other], "report and recording differ")
    streams = sample["periods"][period].get("consumer_streams") or []
    if learned is None:
        return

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
                       if r.get("source") in (None, "local") and r.get("binding") != "object_input"
                       and key(r) == key(record) and occurrences[key(record)] == 1})
        if proof or conflict or used or "located" in c["evidence_ids"]:
            event = dict(report=report["report_id"], proof=proof and not conflict, conflict=conflict,
                         consumers=used, score=c["score"] if proof and not conflict else None)
            if proof or conflict:
                outcome = "conflict" if conflict else "proof"
                scope = report | {"layout": layout}
                event["capture_digest"] = calibration.capture(scope, reading, process)
                event_id = record.get("calibrations", {}).get(outcome + "-" + process)
                if event_id:
                    # The game runner identifies the store build. Proposals
                    # are hashed with the EXE version in the local cache key.
                    # Retain both even when the EXE has no version resource.
                    producer = learned.get("producer_build", report["settings"].get(
                        "producer_build", report["game_build"]))
                    if producer != report["game_build"]:
                        event["producer_build"] = scope["game_build"] = producer
                    event.update(calibration.stamp(scope, reading, event_id, outcome))
            yield layout, reading, event


def matches(rule, report, layout, receipt, engine, engine_version=None):
    """Mirror the source-side aliases in Catalog::Import and program::Compile."""
    api, route = report["api"], report["route"]
    if (not api or not route or rule["layout"] != layout
            or rule["game_id"] not in (None, report["game_id"])
            or rule["game_build"] not in (None, report["game_build"])):
        return
    match = rule["match"]
    scope = match.get("scope")
    apis, routes = match.get("apis"), match.get("routes")
    method, binding = receipt["method"], receipt["value"]
    if route != rule["route"]:
        # The standalone DX11 bridge runs these native readers unchanged.
        # A shared binding is a consumer receipt, not a native calibration.
        bridge = (api == rule["api"] == "dx11" and route == "bridge" and rule["route"] == "native"
                  and "scope" not in match and (
                      method == "dx11.temporal" and receipt["field"] in ("pass", "history", "motion", "depth")
                      or (method, receipt["field"]) in (("motion.decode", "motion"), ("camera.vs", "camera"))))
        if not bridge and scope not in ("motion-family", "shader"):
            return
        if (not bridge or "routes" in match) and (not isinstance(routes, list) or route not in routes):
            return
    if (binding == "decode") != (method == "motion.decode"):
        return
    if scope == "shader":
        if route == "carrier" or not method.startswith("shader."):
            return
        if api != rule["api"] and not (rule["api"] == "dx11" and api == "dx12"
                                       and isinstance(apis, list) and "dx11" in apis and "dx12" in apis):
            return
    elif scope == "motion-family":
        if binding != "decode" or api not in (apis if isinstance(apis, list) else [rule["api"]]):
            return
    elif api != rule["api"] or (rule["game_id"] is None and (engine or "").casefold() != rule["engine"].casefold()):
        return
    for reading in rule["fields"]:
        if (reading["field"] != receipt["field"] or reading["method"] != method
                or reading["format"] not in (0, receipt["format"])):
            continue
        if binding == "object_input" and (api != "dx11" or not receipt["direct"]
                                          or method != "shader.srv" or reading["value"] != "srv.xy.ue4"):
            continue
        if receipt["source"] == "shared" and receipt["direct"]:
            confidence = reading["confidence"]
            if (confidence["state"] != "confirmed"
                    or confidence["source"] == "nexus" and db.engine_scope(rule)
                    and match["engine_version"] != engine_version):
                continue
        if db.implemented_reader(rule | dict(api=api, route=route), reading):
            yield dict(rule_id=rule["rule_id"], revision=rule["revision"],
                       reading_digest=db.digest({k: reading[k] for k in READING}))


def consumptions(report, sample, catalog, period):
    """Keep actual shared bindings apart from learned recipes and calibration."""
    used = defaultdict(set)
    for stream in sample["periods"][period].get("consumer_streams") or []:
        for rule in stream.get("rules") or []:
            if rule.get("source") not in ("shared", "combined"):
                continue
            # Reuse the public importer's test for the delivered source. In
            # particular, object_input is not the reconstructed output field.
            counts = import_nexus.consumption({"consumer_streams": [stream | {"rules": [rule]}]})
            binding, fmt = rule.get("binding"), rule.get("format")
            if (not counts.get(f"{stream['consumer']}_{binding}_binding_frames")
                    or type(fmt) is not int or not 0 <= fmt <= 0xffffffff
                    or not re.fullmatch(db.DEFS["reading"]["properties"]["method"]["pattern"], rule["method"])):
                continue
            key = (rule["layout"], rule["field"], rule["method"], fmt, binding, rule["source"], rule["direct"])
            used[key].add(stream["consumer"])
    if not used:
        return
    context = sample.get("context") or {}
    version = context.get("version")
    declared = report["settings"].get("catalog_version")
    if version is None:
        version = declared
    if type(version) is not int or version <= 0 or (declared is not None and declared != version):
        version = None
    if (not catalog or version != catalog["data_version"]
            or any(context.get(k) and context[k] != report[k] for k in ("api", "route"))):
        catalog = None
    profile = next((game for game in catalog["games"] if game["game_id"] == report["game_id"]),
                   {}) if catalog else {}
    measurement = import_nexus.extract("scene-feed-cost", sample, period)["evidence_ids"][0]
    db.require(measurement in report["evidence_ids"], "measurement differs from the report")
    for (layout, field, method, fmt, binding, source, direct), consumers in sorted(used.items()):
        receipt = dict(kind="consumption", field=field, method=method, format=fmt,
                       value=binding, source=source, direct=direct)
        event = dict(report=report["report_id"], measurement=measurement, consumers=sorted(consumers),
                     catalog_version=version)
        if catalog:
            candidates = [candidate for rule in catalog["rules"]
                          for candidate in matches(rule, report, layout, receipt, profile.get("engine"),
                                                   profile.get("engine_version"))]
            # The DEV receipt contains neither a slot nor a rule ID. Never
            # disambiguate by score, ordering or the current catalog version.
            if len(candidates) == 1:
                event.update(candidates[0])
        yield layout, receipt, event


def collect(rows, layouts):
    """Extract recipes, not texture data, addresses, diagnostics or machine identifiers."""
    reports, groups = set(), defaultdict(dict)
    checked = {}
    for report, sample, learned, *options in rows:
        catalog = options[0] if options else None
        period = options[1] if len(options) > 1 else "capture"
        learning = options[2] if len(options) > 2 else None
        if catalog is not None and id(catalog) not in checked:
            checked[id(catalog)] = db.validate_catalog(catalog)
        # Two reports may cover different fields or intervals of one launch.
        # Calibration identity, not the number of reports, determines weight.
        db.require(report["report_id"] not in reports, "duplicate report in the research selection")
        reports.add(report["report_id"])
        for layout, recipe, event in chain(observations(report, sample, learned, period),
                                           consumptions(report, sample, catalog, period),
                                           research_learning.observations(report, sample, period, learning)):
            scope = report["game_id"], report["api"], report["route"], layout
            item = groups[scope].setdefault(db.canonical(recipe), (recipe, []))
            item[1].append(event)
    # A reviewed capture can establish a compiled location before there is a
    # reader. Do not mint a launch calibration or a consumer receipt for it.
    for key, review in layouts.items():
        for binding in review.get("bindings", []):
            scope = tuple(key.split("/"))
            db.require(len(scope) == 4 and re.fullmatch("[0-9a-f]{16}", scope[-1]), "invalid capture layout")
            detail = binding["detail"]
            # Keep the reviewed shader identity in match, separate from a
            # measurement summary. Field overrides are for source adapters.
            recipe = {k: binding[k] for k in READING} | dict(kind="binding", detail={
                k: detail.get(k) for k in ("measurement", "semantic_evidence")})
            groups[scope][db.canonical(recipe)] = recipe, []
    for (game, api, route, layout), group in sorted(groups.items()):
        review = {}
        if any(recipe.get("kind") not in ("consumption", "algorithm") for recipe, _ in group.values()):
            review = layouts.get(f"{game}/{api}/{route}/{layout}", {})
        fields = []
        for recipe, events in sorted(group.values(), key=lambda pair: db.canonical(pair[0])):
            if recipe.get("kind") == "algorithm":
                fields.append(research_learning.field(recipe, events))
                continue
            if recipe.get("kind") == "consumption":
                fields.append(recipe | dict(path="scene_feed.hpp", line=304,
                    research_confidence={"basis": "consumer-receipt", "score": 100},
                    detail=dict(samples=sorted(events, key=lambda e: e["report"]))))
                continue
            method = recipe["method"]
            source = review.get("sources", {}).get(method, {})
            if recipe.get("kind") == "binding":
                measurement = recipe["detail"]["measurement"]
                db.require(recipe["field"] in source.get("reviewed_fields", [])
                           and isinstance(measurement, dict) and type(measurement.get("frames")) is int
                           and measurement["frames"] > 0 and recipe["detail"]["semantic_evidence"],
                           "expected a reviewed capture and its source semantics")
                fields.append(recipe | dict(path=source["path"], line=source["line"],
                    research_confidence={"basis": "measured-binding", "score": 96}))
                continue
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


def link_consumptions(row, item, status, reports, active, games):
    """Preserve the historical association without turning it into proof for a newer reader."""
    status["consumptions"] = []
    engine = games.get(row["game_id"], {}).get("engine")
    metric = item["value"] + ("_direct" if item["direct"] else "_binding_frames")
    for event in item["detail"]["samples"]:
        report = reports.get(event["report"])
        db.require(report and report["source"] == "nexus"
                   and all(report[k] == row[k] for k in ("game_id", "api", "route"))
                   and event["measurement"] in report["evidence_ids"] and event["consumers"]
                   and all(name in ("nr", "sr", "fg") and report["metrics"].get(f"{name}_{metric}")
                           for name in event["consumers"]),
                   "consumer receipt references an unrelated report")
        status["consumptions"].append(event | dict(binding=item["value"], source=item["source"],
                                                   field=item["field"], method=item["method"],
                                                   format=item["format"], direct=item["direct"]))
        rule = active.get(event.get("rule_id"))
        if rule and rule["revision"] == event["revision"]:
            db.require(event["catalog_version"] is not None
                       and report["settings"].get("catalog_version", event["catalog_version"]) == event["catalog_version"]
                       and any(link.items() <= event.items()
                               for link in matches(rule, report, row["layout"], item, engine)),
                       "consumer receipt differs from the referenced reading")
            status["rules"].append(rule["rule_id"])
    status["rules"] = sorted(set(status["rules"]))
    if status["rules"]:
        status.update(state="existing", reason="Object input to reconstruction" if item["value"] == "object_input"
                      else "Shared reading observed at the consumer")
    else:
        status.update(state="hint", reason="No unique active revision for this consumer receipt")


def observed_rules(row, links, games, reports, prior, withdrawn, assign, prefix):
    """Join matching producer observations before ranking competing readings."""
    game, layout = row["game_id"], row["layout"]
    stem = prefix + layout_id(game, row["api"], row["route"], layout)
    engine = row["engine"] or games.get(game, {}).get("engine") or "Unknown"
    base = dict(game_id=game, api=row["api"], route=row["route"], engine=engine,
                game_build=row.get("game_build"), layout=layout, match=row["match"], fields=[],
                revision=1, history=[], settings=row["settings"], sources=[])
    builds = defaultdict(dict)
    # A re-export may label the same event by the EXE version instead of
    # the store build. Keep its reviewed association across recompilations.
    owners = {key: calibration.build(rule) for rid, rule in prior.items()
              if rid == stem or rid.startswith(stem + "-") for f in rule["fields"]
              for key in f["confidence"]["evidence_ids"] if key.startswith((calibration.VERIFIED, calibration.CONFLICT))}
    candidates = []
    preferred = {}
    for item, (source, status) in zip(row["fields"], links, strict=True):
        reading = {key: item[key] for key in READING}
        if game not in games or not db.implemented_reader(base, reading):
            status.update(state="unmapped", reason="No matching reader for this recorded location")
            continue
        status.update(state="hint", reason="Observed only. No new calibration or contradiction")
        for event in item["detail"]["samples"]:
            report = reports.get(event["report"])
            db.require(report and report["source"] == "nexus"
                       and all(report[k] == base[k] for k in ("game_id", "api", "route")),
                       "recorded field references an unrelated report")
            if not (event["proof"] or event["conflict"]):
                continue
            build = report["game_build"]
            reviewed = event.get("reviewed", item["detail"]["reviewed"])
            ref = calibration.reference(event) if event.get("event_id") else None
            if ref:
                rank = (not reviewed, owners.get(ref, build) != build, "producer_build" not in event,
                        build is None, build or "")
                if ref not in preferred or rank < preferred[ref][0]:
                    preferred[ref] = rank, build
            candidates.append((ref, build, reading, (event, reviewed, source, status)))

    for ref, build, reading, contribution in candidates:
        if ref and preferred[ref][1] != build:
            continue
        # A shader format wildcard serves lookup only. Evidence is about
        # the exact typed view that produced this calibration.
        _, evidence = builds[build].setdefault(db.canonical(reading), (reading, []))
        evidence.append(contribution)

    variants = {}
    if not builds:
        return variants
    # Existing and withdrawn variants must keep their IDs even when the
    # original build has been retired or a lexically earlier one arrives.
    variants_by_build = {key: stem + "-build-" + db.digest(key)[:12] for key in builds}
    unassigned = [key for key, rid in variants_by_build.items()
                  if rid not in prior and rid not in withdrawn]
    if stem in prior:
        primary = calibration.build(prior[stem])
    elif "tested_build" in row["match"]:
        primary = row["match"]["tested_build"]
    else:
        primary = min(unassigned, key=lambda key: key or "", default=None)
    for build, group in sorted(builds.items(), key=lambda pair: pair[0] or ""):
        name = variants_by_build[build]
        if build in unassigned and (build == primary or stem in withdrawn):
            name = stem
        rule = deepcopy(base)
        # Preserve an already reviewed cross-build layout. Fresh evidence
        # from other builds gets its own confidence and history.
        rule["game_build"] = prior[name]["game_build"] if name in prior else build
        if "tested_build" in rule["match"]:
            rule["match"]["tested_build"] = build
        accepted = {db.canonical({key: f[key] for key in READING}): f["confidence"]
                    for rid, previous in prior.items() if (rid == name or rid.startswith(name + "-alt-"))
                    and calibration.build(previous) == build for f in previous["fields"]
                    if calibration.historical_score(f["confidence"], reports)}
        grouped = defaultdict(list)
        for key, (reading, evidence) in group.items():
            samples = list(calibration.independent((event for event, reviewed, *_ in evidence if reviewed), reports))
            proofs = [e for e in samples if e["proof"]]
            conflicts = [e for e in samples if e["conflict"]]
            # A current local score may already include inherited proofs.
            # Anonymous calibrations contribute one observation each.
            points = max((88 if e.get("event_id") else int(e["score"]) for e in proofs), default=55)
            if previous := accepted.get(key):
                # An identity backfill can replace a legacy row in-place.
                # Retain only trust already earned by that reviewed capture.
                # Never adopt a high cached score from a new submission.
                known = set(previous["evidence_ids"])
                legacy = max((int(e["score"]) for e, reviewed, *_ in evidence
                              if reviewed and e["proof"] and e["report"] in known), default=0)
                points = max(points, min(legacy, previous["score"]))
            score = calibration.score(points, len(proofs), sum("event_id" in e for e in proofs))
            if not samples:
                # Retain a research lead, including the legacy estimate,
                # without minting a verified event or vetoing another sample.
                score = max((min(90, int(e["score"])) for e, *_ in evidence
                             if e["proof"] and not e.get("event_id")), default=55)
            if conflicts:
                score = min(90, score)
            grouped[reading["field"]].append((reading, score, [(evidence, proofs, conflicts)]))
        for field, candidates in sorted(grouped.items()):
            for rid, (recipe, score, contributions, disputed) in assign(name, field, candidates, prior, withdrawn,
                                                                         exact=True):
                if rid in withdrawn:
                    for evidence, *_ in contributions:
                        for _, _, _, status in evidence:
                            status.update(state="blocked", reason="Withdrawn observation")
                    continue
                target = variants.setdefault(rid, deepcopy(rule) | {"rule_id": rid})
                (evidence, proofs, conflicts), = contributions
                ids = {e["report"] for e in proofs + conflicts}
                ids.update(ref for e in proofs + conflicts for ref in e["aliases"])
                direct = score >= 95 and bool(proofs) and not conflicts
                for _, _, origin, status in evidence:
                    ids.add(status["id"])
                    if origin not in target["sources"]:
                        target["sources"].append(origin)
                    if rid not in status["rules"]:
                        status["rules"].append(rid)
                    status.update(state="direct" if direct else "learning",
                                  reason="Conflicting readings" if disputed else "Observed producer binding")
                confidence = dict(score=score, state="confirmed" if direct else "learning", source="nexus",
                                  evidence_ids=sorted(ids), verified_sessions=len(proofs), layout=layout,
                                  last_verified_at=max((reports[e["report"]]["date"] for e in proofs), default=None),
                                  contradictions=len(conflicts))
                target["fields"].append(recipe | {"confidence": confidence})
    for rid, target in variants.items():
        db.check_rule(target, reports)
        if rid not in games[game]["rule_ids"]:
            games[game]["rule_ids"].append(rid)
    return variants


def field_key(item):
    if item["kind"] == "binding":
        return db.canonical({key: item[key] for key in ("kind", *READING)})
    if item["kind"] == "algorithm":
        return research_learning.field_key(item)
    keys = (("kind", "field", "method", "format", "value", "source", "direct")
            if item["kind"] == "consumption" else READING)
    return db.canonical({k: item[k] for k in keys})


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
        fields = {field_key(f): f for f in old["fields"]}
        for item in fresh["fields"]:
            reading = field_key(item)
            if reading not in fields:
                fields[reading] = deepcopy(item)
                continue
            known = fields[reading]
            if item["kind"] == "binding":
                db.require(known == item, "conflicting measurement for the same shader reading")
                continue
            if item["kind"] == "algorithm":
                fields[reading] = research_learning.merge(known, item)
                continue
            samples = {s["report"]: s for s in known["detail"]["samples"]}
            reviewed = known["detail"].get("reviewed", False)
            incoming_review = item["detail"].get("reviewed", False)
            if reviewed != incoming_review:
                samples = {k: dict(s, reviewed=s.get("reviewed", reviewed)) for k, s in samples.items()}
            for event in item["detail"]["samples"]:
                sample = dict(event)
                if reviewed != incoming_review or "reviewed" in samples.get(sample["report"], {}):
                    sample.setdefault("reviewed", incoming_review)
                previous = samples.setdefault(sample["report"], sample)
                if "reviewed" in previous or "reviewed" in sample:
                    previous["reviewed"] = sample["reviewed"] = (
                        previous.get("reviewed", reviewed) or sample.get("reviewed", incoming_review))
                # A replay may identify a previously anonymous launch from
                # its original proof. Never manufacture an ID for old data.
                if previous.items() <= sample.items():
                    samples[sample["report"]] = sample
                    continue
                db.require(sample.items() <= previous.items(),
                           "conflicting record for the same measurement")
            # A later observation need not carry a new semantic review.
            use_new = item["detail"].get("reviewed") or not known["detail"].get("reviewed")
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
    commit = plan["commit"]
    db.require(research.revision(commit), "expected the complete Nexus source revision")
    rows, catalogs = [], {}
    for trial in plan["sessions"]:
        report, sample = (db.read_json(Path(trial[k])) for k in ("report", "cost"))
        learned = db.read_json(Path(trial["learned"])) if trial.get("learned") else None
        catalog = trial.get("catalog")
        if catalog and catalog not in catalogs:
            catalogs[catalog] = db.read_json(Path(catalog))
        import_nexus.verify("scene-feed-cost", sample, report, period=trial["period"])
        db.require(commit[:8] in report["nexus_build"], "report refers to a different Nexus build")
        rows.append((report, sample, learned, catalogs.get(catalog), trial["period"], trial.get("learning")))
    facts = list(collect(rows, plan.get("layouts", {})))
    db.require(facts, "no recorded readings, use project_research.py --report for a report alone")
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
