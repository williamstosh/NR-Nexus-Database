"""Compile the offline scene rules from retained research. No source checkout or network."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
import calibration
import catalog as db
from contributions import READING, edit, revise, withdrawn_ids
from research import DIRECTORY, check, encode, sources, save, target
from research_algorithms import binding_gap, equivalent, native_sr_path
from research_engines import motion_rules
from research_opportunities import render as opportunities
import research_profiles
import research_learning
import research_sessions
from research_profiles import normalized_game, profiles
from research_readers import signature_valid, supported, motion_recipe, previous_camera_recipe

VERSION = 1
PREFIX = "program-"
ROUTES = {"dx9": ["bridge"], "dx9ex": ["bridge"], "dx10": ["bridge"], "opengl": ["bridge"],
          "dx11": ["native", "bridge"], "dx12": ["native", "bridge"]}
# These descriptions refer to the offline projection only, not successful runtime use.
REASONS = {
    "source": "Equivalent source binding and reader",
    "partial": "Source binding can guide discovery but still needs live disambiguation",
    "unsupported": "No equivalent reader for these units, role or acquisition stage",
    "algorithm": "Dynamic computation or pass association",
    "unknown": "No executable binding specified",
    "native": "SDK parameter or tag, handled independently of shader lookup",
    "linear": "No matching conversion from the source depth to device Z",
    "extent": "Standalone pixel sampling dimensions have no output or guide association in the DX12 reader",
    "reciprocal": "Reciprocal view depth requires the source projection coefficients and the matching producer",
    "unlocated": "No equivalent source-program identity",
    "profile": "Engine or source API not established for this operation",
    "hint": "Identification clue or upstream compatibility note",
    "blocked": "Source explicitly identifies an unresolved dependency",
    "disputed": "Independent readings disagree on the same field",
    "withdrawn": "Withdrawn reading retained for research",
    "decode": "Encoding recipe joined to the source view",
    "layout": "A current shader hash is needed to locate the pass",
    "abi": "Unsupported API or program type",
}


def programs(row, item):
    match = dict(row.get("match", {}))
    detail = item.get("detail", {})
    if isinstance(detail, dict):
        if detail.get("stage"):
            match["stage"] = detail["stage"]
        if detail.get("shader") or detail.get("shaders"):
            for key in ("shader", "shaders", "shader_markers"):
                match.pop(key, None)
                if key in detail:
                    match[key] = detail[key]
    stage, code = match.get("stage"), match.get("shader")
    signatures = match.get("shaders", [code] if code else [])
    api = row.get("api")
    apis = [api] if api in ROUTES else []
    # Shader Model 5 bytecode and the CRC of its original container are
    # directly comparable on both APIs. This does not infer the game's API.
    if api is None and str(match.get("shader_model", "")) in {"4.0", "4.1", "5.0"}:
        apis = ["dx11", "dx12"]
    if not apis:
        return
    common = {"stage": stage, "scope": "shader", "apis": apis, "routes": ROUTES[apis[0]]}
    if stage == "vs" and match.get("ctab"):
        yield common | {"ctab": match["ctab"]}
    elif match.get("shader_markers"):
        yield common | {"shader_markers": sorted(set(match["shader_markers"]))}
    else:
        for signature in signatures:
            if isinstance(signature, dict):
                yield common | {"shader": {"algorithm": signature.get("algorithm"), "hash": signature.get("hash")}}


def origin(source, job, item):
    facts = job["facts"]
    return {"project": source["repository"], "path": item["path"], "commit": job["source_commit"],
            "license": item.get("license") or facts.get("licenses", {}).get(item["path"], facts["license"]),
            "extractor": f"research/{source['extractor']}/{job['version']}", "version": VERSION}


def evidence_id(project, row, item):
    # Appending a new field does not change the identity of existing evidence.
    fact = {k: v for k, v in item.items() if k != "research_confidence"}
    if project == research_sessions.PROJECT and item["kind"] == "observation":
        # A private launch join can be recovered for an old report without
        # changing its original field claim or the shipped rule revision.
        fact["detail"] = item["detail"] | {"samples": [
            {k: v for k, v in sample.items() if k != "capture_digest"}
            for sample in item["detail"]["samples"]]}
    return "raw-" + db.digest([project, row["id"], fact])[:24]


def fallback(item, row):
    if item["kind"] in {"blocked", "hint", "algorithm"}:
        return item["kind"], item["kind"]
    detail = item.get("detail", {})
    if (row["match"].get("protocol") in {"ngx", "ffx", "streamline"} and item["kind"] == "binding"
            or "parameters" in detail and "NGX" in item["value"] or item["value"].startswith("NVSDK_NGX_")):
        return "native", "native"
    return "unmapped", "unknown"


def binding(item, row):
    method = item.get("method")
    if item["kind"] != "binding" or not method:
        return None, None
    reading = {"method": method, "value": item["value"], "words": item.get("words", []),
               "field": item["field"], "format": item.get("format", 0)}
    # Explicit space zero denotes the same DX12 binding as an unqualified
    # register. Coalesce the evidence before looking for competing recipes.
    if (method == "shader.srv.space" and row.get("api") == "dx12"
            and len(reading["words"]) == 2 and reading["words"][1] == 0):
        method = "shader.srv"
        reading.update(method=method, words=reading["words"][:1])
    recipe = None
    if item["field"] == "motion" and method == "shader.srv":
        reading["value"], recipe = motion_recipe(row["fields"], item["value"])
    elif item["field"] == "camera" and method == "shader.cbv" and row.get("api") == "dx11":
        targets = list(programs(row, item))
        if targets:
            compatible = [f for f in row["fields"] if f["kind"] == "binding" and f["field"] == "camera"
                          and f.get("method") == method and list(programs(row, f)) == targets]
            if pair := previous_camera_recipe(compatible, item):
                previous, value, words = pair
                # A weaker optional component must not replace an independently valid pose.
                if value == item["value"] or grade(row, previous, targets[0], reading) >= grade(row, item, targets[0], reading):
                    reading.update(value=value, words=words)
                    recipe = row["fields"].index(previous)
    return reading, recipe


def grade(row, item, match, reading):
    """Rate a *particular* implemented equivalence, independently from the research grade."""
    score = item["research_confidence"]["score"]
    if row["match"].get("previous_shader") or item["kind"] != "binding":
        return 84
    if score < 95:
        return min(int(score), 90)
    # For exact, resolved locations only. A known tN says nothing about
    # unwritten pixels, object coverage or the need for a later reconstruction.
    if match.get("shader_markers"):
        return 95
    if reading["method"] in {"shader.constants", "shader.ctab", "shader.sampler"}:
        return 95
    if reading["field"] == "motion" and reading["value"] == "srv":
        return 95
    return 96


def choose_pass(names):
    # Pass names describe context. Only an actual temporal role should reach
    # the temporal consumers. Different naming conventions share one identity.
    for name in ("fsr2", "taau", "taa", "tsr"):
        if name in names:
            return name
    return min(names) if names else "scene"


def reading_choices(candidates, *, exact=False, established=None):
    """Equal reads share evidence. Conflicting alternatives stay accessible."""
    variants = defaultdict(list)
    for reading, grade_value, links in candidates:
        variants[db.canonical(reading)].append((reading, grade_value, links))
    # A wildcard and an observed format describing the same exact slot are
    # compatible. Do not silently broaden two incompatible typed views.
    for key in list(variants) if not exact else ():
        if key not in variants:
            continue
        first = variants[key][0][0]
        wildcard = db.canonical(first | {"format": 0})
        if first["format"] and wildcard in variants:
            variants[wildcard].extend(variants.pop(key))
    ordered = []
    for key, group in variants.items():
        grade_value = max(x[1] for x in group)
        links = [link for _, _, batch in group for link in batch]
        ordered.append((grade_value, key, json.loads(key), links))
    ordered.sort(key=lambda choice: (-choice[0], choice[1]))
    for score, _, reading, links in ordered:
        disputed = len(ordered) > 1 and ordered[0][0] == ordered[1][0] and score == ordered[0][0]
        if disputed and not (established and established(reading, score)):
            score = min(90, score)
        yield reading, score, links, disputed


def assign_readings(stem, field, candidates, prior, withdrawn, *, exact=False, scope=None):
    """Rank the evidence without moving an established read to a different ID."""
    previous = next((f for f in prior.get(stem, {}).get("fields", []) if f["field"] == field), None)
    primary = {k: previous[k] for k in READING} if previous else None

    def established(reading, score):
        if scope is None or score < 95:
            return False
        # A dispute alone is not counterevidence against a previously
        # confirmed source-equivalent read that still exists in this scope.
        alt = stem + "-alt-" + db.digest(reading)[:12]
        for rid in (stem, alt):
            old = prior.get(rid)
            if not old or rid in withdrawn:
                continue
            for old_field in old["fields"]:
                confidence = old_field["confidence"]
                if (old_field["field"] == field and confidence["source"] == "mod"
                        and confidence["state"] == "confirmed" and confidence["score"] >= 95
                        and not confidence["contradictions"]
                        and {k: v for k, v in old["match"].items() if k != "reviewed_fields"} == scope["match"]
                        and calibration.identity(old, old_field) == calibration.identity(scope, reading)):
                    return True
        return False

    choices = [(stem + "-alt-" + db.digest(choice[0])[:12], choice)
               for choice in reading_choices(candidates, exact=exact, established=established)]
    # The unsuffixed ID predates explicit alternatives. It can take a new
    # recipe when the old one disappears, never an existing alternative.
    available = [choice[0] for alt, choice in choices if alt not in prior and alt not in withdrawn]
    if primary not in available:
        primary = available[0] if available else None
    for alt, choice in choices:
        if alt in prior or alt in withdrawn:
            yield alt, choice
        elif stem in withdrawn or choice[0] == primary:
            # A withdrawn stem carries no readable old recipe. Keep its
            # unassigned choices blocked, including after a ranking change.
            yield stem, choice
        else:
            yield alt, choice


def compile_rules(raw, games, withdrawn, reviewed_at, prior=None, reports=None):
    groups, rules, items = {}, {}, []
    measured, semantics = {}, {}
    # Source descriptions supply units and direction. A capture may join an
    # exact reviewed description to its own binary location, in either input order.
    for source in sorted(raw, key=lambda s: s.get("extractor") == "research_sessions"):
        project = source["repository"]
        session = project == research_sessions.PROJECT and source["extractor"] == "research_sessions"
        for job_id, job in sorted(source["jobs"].items()):
            row = job["facts"]
            gid = normalized_game(project, row)
            links = []
            for field in row["fields"]:
                state, reason = fallback(field, row)
                status = {"id": evidence_id(project, row, field), "state": state, "reason": REASONS[reason],
                          "commit": job["source_commit"], "rules": [], "job": job_id}
                items.append((project, row, field, status))
                links.append((origin(source, job, field), status))
                if not session and field["kind"] == "algorithm":
                    semantics[status["id"], field["field"]] = links[-1]
            if session and any(field["kind"] == "observation" for field in row["fields"]):
                producers = [(field, link) for field, link in zip(row["fields"], links, strict=True)
                             if field["kind"] == "observation"]
                key = tuple(row[k] for k in ("game_id", "api", "route", "layout"))
                rows, refs = measured.setdefault(key, (row | {"fields": []}, []))
                if not rows["match"] and row["match"]:
                    rows.update(match=row["match"], engine=row["engine"], settings=row["settings"])
                for field, link in producers:
                    rows["fields"].append(field)
                    refs.append(link)
            if not session:
                rules.update(motion_rules(project, row, links, withdrawn, PREFIX))
            for i, field in enumerate(row["fields"]):
                reader, decode = binding(field, row)
                if not reader:
                    continue
                outcome = links[i][1]
                outcome["state"] = "unmapped"
                outcome["reason"] = REASONS["unlocated"]
                if reader["field"] == "depth" and reader["value"] == "srv.x.reciprocal-view-z":
                    outcome["reason"] = REASONS["reciprocal"]
                    continue
                if reader["field"] == "depth" and reader["value"] in {"srv", "srv.x", "srv.linear", "rtv.linear"}:
                    encoding = str(field.get("detail", {}).get("encoding", "")).lower()
                    if "linear" in encoding or reader["value"].endswith(".linear"):
                        outcome["reason"] = REASONS["linear"]
                        continue
                evidence = [links[i]] + ([] if decode is None else [links[decode]])
                if session:
                    detail = field.get("detail", {})
                    ref = semantics.get((detail.get("semantic_evidence"), field["field"]))
                    db.require(ref and detail.get("measurement"), "capture lacks its matching source evidence")
                    evidence.append(ref)
                for match in programs(row, field):
                    if not signature_valid(match):
                        continue
                    match["apis"] = [api for api in match["apis"] if supported(api, match, reader)]
                    if not match["apis"]:
                        outcome["reason"] = REASONS["unsupported"]
                        continue
                    score = grade(row, field, match, reader)
                    identity = db.digest(match)[:16]
                    group = groups.setdefault(identity, {"match": match, "games": set(), "names": set(),
                        "engines": set(), "readings": defaultdict(list)})
                    db.require(group["match"] == match, "two incompatible layouts share a fingerprint")
                    if gid in games:
                        group["games"].add(gid)
                    if row.get("engine"):
                        group["engines"].add(row["engine"])
                    name = row["match"].get("pass", "scene")
                    if name == "fsr2" and row["match"].get("phase"):
                        name += "-" + row["match"]["phase"]
                    group["names"].add(name)
                    output = reader["method"] in {"shader.rtv", "shader.uav"} and reader["value"] in {"rtv", "uav"}
                    group["readings"][(reader["field"], output)].append((reader, score, evidence))
    for row, links in measured.values():
        observed = research_sessions.observed_rules(row, links, games, reports or {}, prior or {},
                                                     withdrawn, assign_readings, PREFIX)
        db.require(not rules.keys() & observed.keys(), "duplicate observed rule")
        rules.update(observed)
    for layout, group in sorted(groups.items()):
        match = group["match"] | {"pass": choose_pass(group["names"])}
        api = match["apis"][0]
        route = match["routes"][0]
        # GuideShader / SourceInputs use a sample extent on the associated
        # pass. An isolated lighting UV divisor has no scene of its own.
        # Group first: another source may describe that very same shader.
        if (match["apis"] == ["dx12"] and match["stage"] == "ps"
                and match["pass"] not in ("taa", "taau", "tsr")
                and group["readings"].keys() == {("dimensions", False)}):
            for _, _, evidence in group["readings"]["dimensions", False]:
                for _, status in evidence:
                    if not status["rules"]:
                        status.update(state="unmapped", reason=REASONS["extent"])
            continue
        stem = f"{PREFIX}{api}-{match['stage']}-{layout}"
        engines = group["engines"]
        scope = {"game_id": None, "game_build": None, "api": api, "route": route,
                 "engine": next(iter(engines)) if len(engines) == 1 else "Shader layout",
                 "match": match, "layout": layout}
        variants = defaultdict(list)
        for (field, output), candidates in sorted(group["readings"].items()):
            base = stem + ("-write" if output else "")
            for rid, choice in assign_readings(base, field, candidates, prior or {}, withdrawn, scope=scope):
                variants[rid].append(choice)
        for rid, choices in variants.items():
            if rid in withdrawn:
                for _, _, links, _ in choices:
                    for _, status in links:
                        if not status["rules"]:
                            status.update(state="blocked", reason=REASONS["withdrawn"])
                continue
            origins, fields = {}, []
            for reading, score, links, conflict in choices:
                direct = score >= 95
                evidence = set()
                for site, status in links:
                    evidence.add(status["id"])
                    origins[db.canonical(site)] = site
                    if rid not in status["rules"]:
                        status["rules"].append(rid)
                    if status["state"] == "algorithm":
                        status.update(state="existing", reason=REASONS["decode"])
                    elif status["state"] not in {"existing", "direct"}:
                        status.update(state="direct" if direct else "learning",
                                      reason=REASONS["disputed" if conflict else ("source" if direct else "partial")])
                fields.append(reading | {"confidence": {"score": score, "state": "confirmed" if direct else "learning",
                    "source": "mod", "layout": layout, "evidence_ids": sorted(evidence), "verified_sessions": 0,
                    "last_verified_at": reviewed_at if direct else None, "contradictions": 0}})
            rule = scope | {"rule_id": rid, "revision": 1, "fields": fields, "history": [], "settings": [],
                    "sources": [origins[k] for k in sorted(origins)]}
            db.check_rule(rule, {})
            rules[rid] = rule
            for gid in group["games"]:
                ids = games[gid]["rule_ids"]
                if rid not in ids:
                    ids.append(rid)
    for project, row, field, status in items:
        if (status["rules"] or status["state"] == "blocked"
                or project == research_sessions.PROJECT and field["kind"] in ("consumption", "algorithm")):
            continue
        if status["state"] == "native":
            status["reason"] = native_sr_path(project, row, field) or status["reason"]
        elif reader := equivalent(project, row, field):
            status.update(state="existing", reason=reader)
        elif status["state"] == "unmapped":
            status["reason"] = binding_gap(project, row, field) or status["reason"]
    return rules, items


def reconcile(rules, prior, reviewed_at, reports=()):
    """Preserve reviewed dates and revisions of unchanged reads across incremental projections."""
    for rid, rule in rules.items():
        if rid not in prior:
            continue
        old = prior[rid]
        rule["revision"], rule["history"] = old["revision"], deepcopy(old["history"])
        rule["settings"] = deepcopy(old["settings"])
        old_fields = {f["field"]: f for f in old["fields"]}
        decisions = {}
        for reading in rule["fields"]:
            previous = old_fields.get(reading["field"])
            if not previous or calibration.identity(rule, reading) != calibration.identity(old, previous):
                continue
            # Independent reports survive a source refresh, but are attached
            # only to an unchanged recipe. Never turn a submission count into
            # a higher score or erase a recorded contradiction on recompilation.
            before, current = previous["confidence"], reading["confidence"]
            prior_facts = {k for k in before["evidence_ids"] if k.startswith("raw-") and k not in reports}
            facts = current["evidence_ids"]
            current_facts = {k for k in facts if k.startswith("raw-") and k not in reports}
            if prior_facts == current_facts and set(facts) <= set(before["evidence_ids"]):
                current["evidence_ids"] = list(before["evidence_ids"])
                if current["state"] == before["state"] and current["source"] != "nexus":
                    current["last_verified_at"] = before["last_verified_at"]
            else:
                current["evidence_ids"] = sorted(set(facts) | (set(before["evidence_ids"]) - prior_facts))
            role = reading["field"]
            if role in old["match"].get("reviewed_fields", {}):
                decisions[role] = old["match"]["reviewed_fields"][role]
            measurement = current["source"] == "nexus"
            unresolved = before["contradictions"] and not current["contradictions"]
            if role in decisions or (before["verified_sessions"] and not measurement) or unresolved:
                # An explicit assessment controls the score, never the count
                # or dates of newly verified facts. Keep prior corrections.
                # A complete measurement replay can also *remove* an alias
                # once a legacy and an anonymous proof are linked.
                if measurement:
                    current["last_verified_at"] = max(current["last_verified_at"] or "",
                                                       before["last_verified_at"] or "") or None
                else:
                    current["verified_sessions"] = before["verified_sessions"]
                    current["last_verified_at"] = before["last_verified_at"]
                if unresolved:
                    current["contradictions"] = before["contradictions"]
                current.update(score=before["score"], state=before["state"], source=before["source"])
                if current["contradictions"]:
                    current.update(state="learning", score=min(90, current["score"]))
        if decisions:
            rule["match"] = rule["match"] | {"reviewed_fields": decisions}
        if rule != old:
            revise(rule, old, "Rendering evidence or its Nexus reader changed on " + reviewed_at + ".", reviewed=False)


def join_proposals(authored, rules, reports, reviews):
    """Give a provisional community read its compiled home when Raw arrives later.

    The forward order already does this in contributions.merge. Only absorb
    fields whose entire provenance is present in the reports and the replayed
    review ledger. Authored recipes and other fields keep their own revisions.
    """
    compiled = {calibration.identity(rule, f): f["confidence"] for rule in rules.values()
                if rule["game_id"] for f in rule["fields"] if f["confidence"]["source"] == "nexus"}
    measured = calibration.measured_receipts(rules.values(), reports)
    retained, retired = [], {}
    for rule in authored:
        if not compiled or not rule["game_id"] or rule["sources"]:
            retained.append(rule)
            continue
        remaining = []
        for field in rule["fields"]:
            target = compiled.get(calibration.identity(rule, field))
            prior = field["confidence"]
            ids = set(prior["evidence_ids"])
            claims = {key for key in ids if key in reports and reports[key]["source"] == "community"}
            # A separate review decision or any unaccounted evidence is not
            # a provisional proposal and must not be overwritten.
            receipts = ids - claims
            if not target and claims and receipts & measured and field["field"] not in rule["match"].get("reviewed_fields", {}):
                # EXE version in the proposal, store build in the recording.
                # Retire only the exact stamps that moved. A separate proof
                # from the same EXE is not attributable to that store build.
                key = calibration.identity(rule, field)
                events = reviews.get(key, [])
                if receipts <= {calibration.reference(e) for e in events}:
                    pending = [e for e in events if calibration.reference(e) not in measured]
                    if pending:
                        updated = deepcopy(field)
                        updated["confidence"].update(source="community", score=0, state="learning",
                                                     verified_sessions=0, evidence_ids=sorted(claims),
                                                     last_verified_at=None, contradictions=0)
                        calibration.aggregate([rule | {"fields": [updated]}], reports, {key: pending})
                        remaining.append(updated)
                    continue
            if (not target or not claims or not receipts <= set(target["evidence_ids"])
                    or any(not ref.startswith((calibration.VERIFIED, calibration.CONFLICT)) for ref in receipts)
                    or (prior["source"] != "community" and not receipts)
                    or field["field"] in rule["match"].get("reviewed_fields", {})):
                remaining.append(field)
                continue
            target["evidence_ids"] = sorted(set(target["evidence_ids"]) | claims)
        if not remaining:
            retired[rule["rule_id"]] = rule["revision"]
        elif remaining != rule["fields"]:
            updated = deepcopy(rule) | {"fields": remaining}
            revise(updated, rule, "Merged identical field evidence into the measured recipe.", reviewed=False)
            retained.append(updated)
        else:
            retained.append(rule)
    return retained, retired


def project(data, raw, reviewed_at=None, *, approvals=None):
    reviewed_at = reviewed_at or date.today().isoformat()
    date.fromisoformat(reviewed_at)
    games = profiles([(s["repository"], j["facts"]) for s in raw for j in s["jobs"].values()
                      if s.get("extractor") != "research_sessions"
                      or any(f["kind"] == "observation" for f in j["facts"]["fields"])],
                     db.index(data["games"], "game_id"))
    old = {r["rule_id"]: r for r in data["rules"] if r["rule_id"].startswith(PREFIX)
           and any(s["extractor"].startswith("research/") for s in r["sources"])}
    withdrawn = withdrawn_ids(data)
    for game in games.values():
        game["rule_ids"] = [rid for rid in game["rule_ids"] if rid not in old]
    reports = db.index(data["reports"], "report_id")
    recorded = {}
    registry = calibration.recorded_events(raw, reports, readings=recorded)
    reviews = calibration.review_index(approvals or {}, reports, registry)
    rules, items = compile_rules(raw, games, withdrawn, reviewed_at, old, reports)
    calibration.aggregate(rules.values(), reports, reviews, recorded)
    prior, retired = join_proposals([r for r in data["rules"] if r["rule_id"] not in old], rules, reports, reviews)
    # Projecting a preview must not mutate its input catalog. Compiled
    # recipes are already independent and get their revision in reconcile.
    engines = {r["rule_id"]: r for r in prior if db.engine_scope(r)}
    if engines:
        prior = [deepcopy(r) if r["rule_id"] in engines else r for r in prior]
    calibration.aggregate_engines(prior + list(rules.values()), games, reports, reviews, recorded)
    for rule in prior:
        previous = engines.get(rule["rule_id"])
        if previous and rule != previous:
            revise(rule, previous, "Updated matching field calibrations for this engine version.", reviewed=False)
    if retired:
        for game in games.values():
            game["rule_ids"] = [rid for rid in game["rule_ids"] if rid not in retired]
    reconcile(rules, old, reviewed_at, set(reports))
    for _, _, _, status in items:
        if status["state"] not in {"direct", "learning"}:
            continue
        confirmed = any(f["confidence"]["state"] == "confirmed" and status["id"] in f["confidence"]["evidence_ids"]
                        for rid in status["rules"] for f in rules[rid]["fields"])
        if confirmed and status["state"] != "direct":
            status.update(state="direct", reason="Confirmed by independent field evidence")
        elif not confirmed and status["state"] == "direct":
            status.update(state="learning", reason="Existing field evidence requires a new reading")
    db.require(not set(rules).intersection(r["rule_id"] for r in prior), "authored rule ID collision")
    result = data | {"games": [games[k] for k in sorted(games)],
                     "rules": sorted(prior + list(rules.values()), key=lambda r: r["rule_id"])}
    removed = sorted(old.keys() - rules.keys())
    if removed:
        result["revocations"] = data["revocations"] + [
            {"rule_id": key, "revision": old[key]["revision"], "reason": "Source layout or reader no longer applies."}
            for key in removed]
    if retired:
        result["revocations"] = result["revocations"] + [
            {"rule_id": key, "revision": retired[key], "reason": "Merged into the identical measured reading."}
            for key in sorted(retired)]
        removed = sorted(removed + list(retired))
    active = db.index(result["rules"], "rule_id")
    for project_id, row, field, status in items:
        if project_id == research_sessions.PROJECT and field["kind"] == "consumption":
            research_sessions.link_consumptions(row, field, status, reports, active, games)
        if project_id == research_sessions.PROJECT and field["kind"] == "algorithm":
            research_learning.link(row, field, status, reports)
    return result, items, removed


def research_outputs(raw, items, result):
    """Reverse links and technical reports stay in the research tree only."""
    from research_coverage import render as coverage
    links = defaultdict(dict)
    for source in raw:
        for key, job in source["jobs"].items():
            links[source["repository"]][key] = {
                "fact_digest": job["fact_digest"], "fields": []}
    for project_id, row, _, status in items:
        links[project_id][row["id"]]["fields"].append({
            k: status[k] for k in ("id", "state", "reason", "rules", "consumptions", "observations") if k in status})
    mapping = dict(schema_version=1, projection_version=VERSION, sources=links)
    yield "sources/research-index.json", (json.dumps(mapping, ensure_ascii=False, sort_keys=True,
                                                      indent=2, allow_nan=False) + "\n").encode()
    yield "docs/Research-Opportunities.md", (opportunities(items).rstrip() + "\n").encode()
    yield "docs/Research-Coverage.md", (coverage(raw, items, result).rstrip() + "\n").encode()


def emit(root, outputs, check):
    for rel, payload in outputs:
        path = root / rel
        if path.is_file() and db.read_bytes(path).replace(b"\r\n", b"\n") == payload:
            continue
        db.require(not check, f"stale research output {rel}")
        db.write_atomic(path, payload)


def gather(root, data, candidate=None, reports=()):
    """Read each input once. Reconcile reviewed increments with the latest local study."""
    raw = list(sources(root))
    project = research_sessions.PROJECT
    measured = target(root / DIRECTORY, project)
    current = None
    if measured.is_file():
        item = db.read_json(measured)
        db.require(item.get("extractor") == "research_sessions", "unexpected measurement source")
        current = check(item, project, item["commit"])
    pending = {}
    if candidate:
        item = db.read_json(candidate)
        db.require(item.get("extractor") == "research_sessions", "unexpected candidate source")
        check(item, project, item["commit"])
        for job in item["jobs"].values():
            db.public(job["facts"])
        current = research_sessions.extend(current, item) if current else item
        pending[measured.relative_to(root)] = encode(current)
    if current:
        raw.append(current)
    if reports:
        indexed = db.index(data["reports"], "report_id")
        for path in reports:
            report = db.read_json(path)
            db.check(report, "report")
            db.require(report["source"] == "nexus" and indexed.setdefault(report["report_id"], report) == report,
                       "expected an independent reviewed Nexus report")
        data["reports"] = [indexed[k] for k in sorted(indexed)]
    return raw, pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=db.ROOT)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--measurements", type=Path, help="Reviewed Raw observations from research_sessions.py")
    parser.add_argument("--report", type=Path, action="append", help="Reviewed Nexus report (repeatable)")
    parser.add_argument("--reviewed-at", default=date.today().isoformat())
    args = parser.parse_args()
    db.require(not args.apply or args.root == db.ROOT and not args.check, "apply requires the local catalog")
    db.require(not args.check or not (args.measurements or args.report), "check verifies the adopted sources only")
    research_profiles.load_names(args.root)
    if args.apply:
        outputs = {}
        with edit(args.root, generated=outputs) as data:
            raw, pending = gather(args.root, data, args.measurements, args.report)
            result, items, removed = project(data, raw, args.reviewed_at, approvals=calibration.load(args.root))
            data.update(result)
            outputs.update(pending)
            outputs.update(research_outputs(raw, items, result))
        result = data
    else:
        data = db.load_catalog(args.root)
        preview = deepcopy(data)
        raw, _ = gather(args.root, preview, args.measurements, args.report)
        result, items, removed = project(preview, raw, args.reviewed_at, approvals=calibration.load(args.root))
        if result != data:
            result["data_version"] += 1
        db.validate_catalog(result)
        if args.check:
            db.require(result == data, "stale rendering projection")
            emit(args.root, research_outputs(raw, items, result), True)
    if args.out:
        save(args.out / "projected.json", result)
        save(args.out / "projection.json", [s for *_, s in items])
    print(json.dumps({"version": result["data_version"], "profiles": len(result["games"]), "rules": len(result["rules"]),
                      "fields": dict(Counter(s["state"] for *_, s in items)), "retired": removed}, sort_keys=True))


if __name__ == "__main__":
    main()
