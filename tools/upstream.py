"""Replay pinned upstream facts, or stage an offline review against new source snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote
import urllib.request

import catalog as db
from contributions import revise
import upstream_extractors as readers
import upstream_luma as luma

VERSION = 1
PORT = "src/addons/mfgunlock/scene_feed/"
FEED = {"dash": "source/native/scene_feed/", "mavis": PORT + "vendor/scene_feed/"}
REPOS = {"stray": "GreatDanish1026/StrayDLSS", "visage": "GreatDanish1026/VisageDLSS",
         "nexus": "williamstosh/DLSS5-NR-Nexus", "dash": "dashdogy/MFG-Unlocker",
         "mavis": "mavismmg/MFGAdaUnlock-RenoDx", "luma": "Filoppi/Luma-Framework"}
UPSTREAM = "scene-feed-upstream"


def dependencies(key):
    """Reviewed source paths only. A new include or dispatch requires reviewing the reader."""
    if key == "luma":
        return {"roles": ["LICENSE.md", luma.MAIN, luma.DETECT]}
    if key == "nexus":
        return {"identity": ["LICENSE", "temporal/scene_ue4_dx11.hpp", "temporal/scene_ue4_layout_dx11.hpp"]}
    if key not in FEED:
        return {"temporal": ["LICENSE", "build.ps1", "docs/FINDINGS.md", "src/common.hpp", "src/dxbc.hpp",
                             "src/main.cpp", "src/upscaler11.cpp", "src/upscaler11.hpp", "src/motion11.hlsl"]}
    common = ["LICENSE"]
    if key == "mavis":
        common += [PORT + p for p in ("vendor/LICENSE.dashdogy.txt", "PROVENANCE.md", "CMakeLists.txt", "feed_host.cpp")]
    groups = {"motion": ["engine_motion.h", "engine_fingerprint.h", "discovery.cpp", "live.cpp", "live_policy.h"],
              "compose": ["live_compose.cpp", "live_compose.h", "live.cpp", "live_policy.h",
                          "shaders/compose.hlsl", "shaders/compose_layout.hlsli"]}
    if key == "dash":
        groups["dunia"] = ["engine_motion.h", "live_d3d11.cpp", "live_policy.h"]
    return {name: common + [FEED[key] + p for p in paths] for name, paths in groups.items()}


def analyze(key, job, files):
    if key == "luma":
        readers.expect(files["LICENSE.md"], "non-commercial", "Commercial usage is not permitted")
        return luma.extract(files)
    readers.expect(files["LICENSE"], "MIT License", "Permission is hereby granted", "WITHOUT WARRANTY")
    if key == "nexus":
        return readers.nexus(files)
    if job == "temporal":
        readers.expect(files["build.ps1"], "src\\upscaler11.cpp", "cs_5_0", "src\\motion11.hlsl")
        return readers.temporal(files, key)
    if key == "mavis":
        readers.expect(files[PORT + "PROVENANCE.md"], "18bd782", "dashdogy")
        readers.expect(files[PORT + "CMakeLists.txt"], "vendor/scene_feed/live.cpp",
                       "vendor/scene_feed/live_compose.cpp", "feed_host.cpp")
        readers.expect(readers.compact(files[PORT + "feed_host.cpp"]), "live::BeforePresent(")
        readers.expect(files[PORT + "vendor/LICENSE.dashdogy.txt"], "MIT License", "Michael Robles")
    sources = {p.removeprefix(FEED[key]): text for p, text in files.items()}
    if job == "motion":
        return readers.motion_hints(sources)
    if job == "dunia":
        return readers.dunia(sources)
    readers.expect(readers.compact(sources["live.cpp"]), "out.composed=compose::Record(recording,composing,out.frame);")
    return readers.composer(sources, key == "mavis")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(root, commits, out):
    """Fetch only reviewed source paths. No branch names, archives or binaries."""
    db.require(commits and not out.exists(), "fetch needs commit pins and a new output directory")
    opener = urllib.request.build_opener(NoRedirect)
    for key, commit in commits.items():
        db.require(key in REPOS and key != "nexus"
                   and re.fullmatch("[0-9a-f]{40}", commit), "expected a supported public commit")
        source = db.read_json(root / "sources" / (key + ".json"))
        check_lock(key, source)
        for name in sorted(source["files"], key=lambda p: ("LICENSE" not in p, p)):
            url = f"https://raw.githubusercontent.com/{REPOS[key]}/{commit}/{quote(name)}"
            with opener.open(url, timeout=30) as response:
                data = response.read(db.LIMIT + 1)
                db.require(response.status == 200 and 0 < len(data) <= db.LIMIT, "invalid source response")
            if "LICENSE" in name or commit == source["commit"]:
                db.require(hashlib.sha256(data).hexdigest() == source["files"][name],
                           f"{key}: review changed pinned file {name}")
            db.write_atomic(out / key / name, data)
    return {"fetched": commits}


def snapshot(key, directory, commit, old=None, replay=False):
    """Diff the reviewed dependency sets. No local source is executed or added to the catalog."""
    db.require(re.fullmatch("[0-9a-f]{40}", commit), "expected a full commit")
    root = directory.resolve(strict=True)
    tasks = dependencies(key)
    files, hashes = {}, {}
    for name in sorted(set().union(*tasks.values())):
        path = root / name
        db.require(path.resolve().is_relative_to(root) and path.is_file(), f"{key}: missing source {name}")
        raw = db.read_bytes(path)
        if key == "nexus":
            # These files are LF blobs even when a Windows checkout uses autocrlf.
            raw = raw.replace(b"\r\n", b"\n")
        hashes[name] = hashlib.sha256(raw).hexdigest()
        files[name] = raw.decode("utf-8-sig")
    previous = old["files"] if old else {}
    changed = sorted(path for path in hashes.keys() | previous.keys() if hashes.get(path) != previous.get(path))
    if old:
        db.require(commit != old["commit"] or not any(p in previous and p in hashes for p in changed),
                   f"{key}: changed bytes at pinned commit")
        db.require(not any("LICENSE" in p for p in changed), f"{key}: license change requires manual review")
    result = {"repository": REPOS[key], "commit": commit, "files": hashes, "jobs": {},
              "license": "LicenseRef-Luma-NonCommercial" if key == "luma" else "MIT"}
    if key == "mavis":
        result["derived_from"] = "dashdogy/MFG-Unlocker@18bd782e0155c2b9382e2cd41a5799ed718916d2"
    rerun = []
    for job, paths in tasks.items():
        fingerprint = db.digest({"version": VERSION, "paths": {p: hashes[p] for p in paths}})
        prior = old["jobs"].get(job) if old else None
        unchanged = prior and fingerprint == prior["dependency_digest"]
        if not replay and unchanged:
            result["jobs"][job] = prior
            continue
        facts = analyze(key, job, {p: files[p] for p in paths if p in files})
        result["jobs"][job] = {"version": VERSION, "dependency_digest": fingerprint,
                               "source_commit": prior["source_commit"] if unchanged else commit,
                               "facts": facts, "fact_digest": db.digest(facts)}
        rerun.append(job)
    return result, {"changed_paths": changed, "replayed": rerun,
                    "semantic_changes": [job for job in rerun if not old or job not in old["jobs"]
                                         or result["jobs"][job]["facts"] != old["jobs"][job]["facts"]]}


def layout(algorithm, shader, inputs, outputs):
    """Nexus DX11 graph::Mix. Each slot is one integer, not a little-endian byte sequence."""
    db.require(algorithm in ("crc32", "fnv1a32") and re.fullmatch("[0-9a-f]{8}", shader), "invalid shader")
    values = [1 if algorithm == "crc32" else 2, int(shader, 16), 1, len(inputs), len(outputs)]
    for formats in (inputs, outputs):
        values.extend((slot << 32) | fmt for slot, fmt in enumerate(formats))
    fingerprint = 1469598103934665603
    for value in values:
        fingerprint = ((fingerprint ^ value) * 1099511628211) & 0xffffffffffffffff
    return f"{fingerprint:016x}"


def binding_fields(readings, evidence, key):
    return [dict(field=f, method="dx11.temporal", format=fmt, value=value, words=words,
                 confidence=dict(score=0, state="learning", source="upstream", evidence_ids=evidence,
                                 verified_sessions=0, layout=key, last_verified_at=None, contradictions=0))
            for f, fmt, value, words in readings]


def recipes(sources, observations):
    """Only the game-specific dispatch readers have matching, bounded Nexus bindings."""
    nexus = sources["nexus"]["jobs"]["identity"]["facts"]
    for game in ("stray", "visage"):
        facts = sources[game]["jobs"]["temporal"]["facts"]
        inputs, outputs = facts["inputs"], facts["outputs"]
        db.require(facts["classification"] == nexus["classification"] == "direct"
                   and facts["view_offsets"] == nexus["view_offsets"], "incompatible camera contract")
        for algorithm in (("fnv1a32", "crc32") if game == "stray" else ("fnv1a32",)):
            crc = algorithm == "crc32"
            signatures = (nexus if crc else facts)[algorithm]
            for index, phase in enumerate(("taa", "taau")):
                rid = f"upstream-{game}-dx11-{phase}" + ("-crc32" if crc else "")
                identity = {"algorithm": algorithm, "hash": signatures[index]}
                if crc:
                    identity["bytes"] = nexus["byte_lengths"][index]
                key = layout(algorithm, signatures[index], inputs, outputs)
                paths = [(game, "docs/FINDINGS.md"), (game, "src/upscaler11.cpp"), (game, "src/motion11.hlsl")]
                if crc:
                    paths.append(("nexus", "temporal/scene_ue4_dx11.hpp"))
                origins = {k: sources[k]["jobs"]["identity" if k == "nexus" else "temporal"]["source_commit"]
                           for k, _ in paths}
                refs = [{"project": sources[k]["repository"], "commit": origins[k],
                         "path": path, "license": sources[k]["license"], "extractor": UPSTREAM,
                         "version": VERSION} for k, path in paths]
                evidence = [f"{k}-{origins[k][:12]}-dx11" for k in sorted(origins)]
                match = {k: facts[k] for k in ("classification", "stage", "timing", "algorithm", "coordinates")}
                match.update({"pass": phase, "shader": identity, "observed_build": facts["build"],
                              "bindings": {"srv_formats": inputs, "uav_formats": outputs,
                                           "view_cb": 1, "view_byte_offsets": facts["view_offsets"]},
                              "requirements": ["declared-slots", "matching-active-view", "same-guide-grid",
                                               "non-placeholder-motion", "previous-output-as-history"]})
                readings = [("pass", outputs[0], "picture", [1, 0]), ("history", inputs[-1], "feedback", [facts["history"]]),
                            ("motion", inputs[3], "velocity", [3]), ("depth", inputs[2], "depth", [2])]
                fields = binding_fields(readings, evidence, key)
                rule = dict(rule_id=rid, revision=1, game_id=game, engine="Unreal Engine", game_build=None,
                            api="dx11", route="native", layout=key, match=match, fields=fields,
                            settings=[], sources=refs, history=[])
                db.check(rule, "rule")
                yield rule
    origin = sources["luma"]
    job = origin["jobs"]["roles"]
    for obs in observations:
        selected = luma.reading(job["facts"], obs)
        game = obs["game_id"]
        db.safe_id(game)
        rid = f"upstream-{game}-dx11-taa"
        srv, uav = obs["srv_formats"], obs["uav_formats"]
        key = layout("crc32", obs["crc32"], srv, uav)
        # This frozen Nexus profile establishes feedback by resource identity, outside Luma's role test.
        readings = [("pass", uav[0], "picture", [selected["color"], 0]),
                    ("history", srv[obs["history"]], "feedback", [obs["history"]]),
                    ("depth", srv[selected["depth"]], "depth", [selected["depth"]])]
        match = dict(classification="direct", stage=obs["stage"], timing="before-dispatch",
                     shader=dict(algorithm="crc32", hash=obs["crc32"], bytes=obs["byte_length"]),
                     observed_build=obs["build"], bindings=dict(srv_formats=srv, uav_formats=uav),
                     algorithm="luma-ue4-roles", coordinates={"depth": "reverse-device-z",
                         "phase": "b0.c10..14.x-gaussian5-checked-against-b1.c126"},
                     requirements=["taa-candidate", "same-guide-grid", "previous-output-as-history"],
                     motion={"classification": "blocked", "reason": "no-validated-object-velocity"})
        match["pass"] = "taa"
        refs = [dict(project=origin["repository"], commit=job["source_commit"], path=luma.MAIN,
                     license=origin["license"], extractor="upstream-luma", version=VERSION)]
        evidence = ["luma-" + job["source_commit"][:12] + "-dx11", *obs["evidence_ids"]]
        rule = dict(rule_id=rid, revision=1, game_id=game, engine="Unreal Engine", game_build=None,
                    api="dx11", route="native", layout=key, match=match, settings=[], sources=refs,
                    fields=binding_fields(readings, evidence, key), history=[])
        db.check(rule, "rule")
        yield rule


def agrees(expected, actual):
    """Keep independent reviews and evidence. The extracted bindings and provenance must still agree."""
    if any(expected[k] != actual[k] for k in ("game_id", "engine", "game_build", "api", "route", "layout", "match")):
        return False
    if any(source not in actual["sources"] for source in expected["sources"]):
        return False
    fields = db.index(actual["fields"], "field")
    for field in expected["fields"]:
        value = fields.get(field["field"])
        if not value or any(value[k] != field[k] for k in ("method", "format", "value", "words")):
            return False
        if not set(field["confidence"]["evidence_ids"]) <= set(value["confidence"]["evidence_ids"]):
            return False
    return True


def check_lock(key, source):
    tasks = dependencies(key)
    db.require(source["repository"] == REPOS[key] and re.fullmatch("[0-9a-f]{40}", source["commit"])
               and source["license"] == ("LicenseRef-Luma-NonCommercial" if key == "luma" else "MIT"),
               f"{key}: invalid provenance")
    files = source["files"]
    db.require(set(files) == set().union(*tasks.values()) and set(source["jobs"]) == set(tasks)
               and all(re.fullmatch("[0-9a-f]{64}", value) for value in files.values()),
               f"{key}: incorrect tracked paths or hashes")
    for name, paths in tasks.items():
        item = source["jobs"][name]
        expected = db.digest({"version": VERSION, "paths": {p: files[p] for p in paths}})
        db.require(item["version"] == VERSION and re.fullmatch("[0-9a-f]{40}", item["source_commit"])
                   and item["dependency_digest"] == expected
                   and item["fact_digest"] == db.digest(item["facts"]), f"{key}/{name}: stale source or facts")


def dump(path, value):
    db.write_atomic(path, (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())


def review(rule, reviews):
    """Apply only the separately reviewed bindings, never infer confidence from a new snapshot."""
    signoff = reviews["rules"].get(rule["rule_id"])
    if not signoff or signoff["recipe_digest"] != db.digest(rule):
        return
    db.require(all(reviews["evidence"].get(key) for key in rule["fields"][0]["confidence"]["evidence_ids"]
                   if key.endswith("-dx11")), "missing upstream source references")
    for field in rule["fields"]:
        if field["field"] in signoff["fields"]:
            db.require(db.implemented_reader(rule, field), "binding not implemented by Nexus")
            field["confidence"].update(state="confirmed", score=signoff["score"],
                                       verified_sessions=signoff.get("verified_sessions", 0),
                                       last_verified_at=signoff["date"])


def run(root, snapshots, commits, out=None):
    verify = out is None
    if not verify:
        db.require(snapshots and not out.exists(), "extract needs snapshots and a new output directory")
    report = {"projects": {}, "proposals": [], "withdrawn": [], "recheck": [], "recipe_digests": {}}
    sources = {}
    for key in REPOS:
        path = root / "sources" / (key + ".json")
        old = db.read_json(path)
        if verify or key not in snapshots:
            check_lock(key, old)
        sources[key] = old
        if key in snapshots:
            commit = commits.get(key, old["commit"])
            updated, diff = snapshot(key, snapshots[key], commit, old, replay=verify)
            report["projects"][key] = {"from": old["commit"], "to": commit, **diff}
            if verify:
                db.require(updated == old, f"{key}: replay differs from locked facts")
            else:
                check_lock(key, updated)
                sources[key] = updated
    revoked = {item["rule_id"] for item in db.read_json(root / "data/revocations.json")}
    reviews = db.read_json(root / "sources/reviews.json")
    proposals = {}
    db.require(hashlib.sha256(db.read_bytes(root / "sources/luma-license.md")).hexdigest()
               == sources["luma"]["files"]["LICENSE.md"], "missing or changed Luma terms")
    observations = db.read_json(root / "sources/ue4-observations.json")
    for obs in observations:
        ids = obs["evidence_ids"]
        db.require(len(set(ids)) == len(ids) == len(obs["holdouts"]), "missing or duplicate replay evidence")
        for rid, sample in zip(ids, obs["holdouts"]):
            db.safe_id(rid)
            receipt = db.read_json(root / "data/reports" / (rid + ".json"))
            metrics = receipt["metrics"]
            db.require(receipt["report_id"] == rid and receipt["game_id"] == obs["game_id"]
                       and receipt["game_build"] == obs["build"] and receipt["source"] == "nexus"
                       and receipt["api"] == "dx11" and receipt["route"] == "native"
                       and receipt["resolution"]["render"] == obs["render"]
                       and metrics["capture_frames"] == sample["frames"]
                       and metrics["history_matches"] == sample["history_pairs"]
                       and metrics["camera_pairs"] == sample["camera_pairs"]
                       and metrics["camera_wins"] == sample["camera_wins"], "replay evidence mismatch")
    expected_ids = set()
    for rule in recipes(sources, observations):
        rid = rule["rule_id"]
        db.require(rid not in expected_ids, "ambiguous upstream rule ID")
        expected_ids.add(rid)
        candidate_digest = db.digest(rule)
        review(rule, reviews)
        path = root / "data/rules" / (rid + ".json")
        if rid in revoked and not path.exists():
            report["withdrawn"].append(rid)
            continue
        if path.exists():
            prior = db.read_json(path)
            db.check(prior, "rule")
            if agrees(rule, prior):
                if verify:
                    expected = db.index(rule["fields"], "field")
                    for field in prior["fields"]:
                        c = field["confidence"]
                        if c["state"] == "confirmed" and c["source"] == "upstream":
                            db.require(expected[field["field"]]["confidence"]["state"] == "confirmed",
                                       f"{rid}: upstream confirmation needs a matching review")
                continue
            db.require(not verify, f"{rid}: stale recipe, provenance or evidence")
            revise(rule, prior, "Upstream provenance or binding changed. Recheck against a matching dispatch.")
            report["recheck"].append(rid)
        db.require(not verify, f"{rid}: missing non-revoked recipe")
        proposals[rid] = rule
        report["proposals"].append(rid)
        report["recipe_digests"][rid] = candidate_digest
    if verify:
        for path in (root / "data/rules").glob("*.json"):
            if path.stem not in expected_ids:
                db.require(not any(s["extractor"] in {UPSTREAM, "upstream-luma"}
                                   for s in db.read_json(path)["sources"]), "untracked upstream recipe")
    else:
        for key in snapshots:
            dump(out / "sources" / (key + ".json"), sources[key])
        for rid, rule in proposals.items():
            dump(out / "data/rules" / (rid + ".json"), rule)
        dump(out / "review.json", report)
    return report


def keyed(pairs):
    result = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        db.require(key in REPOS and value and key not in result, "expected unique project=value arguments")
        result[key] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("verify", "extract", "fetch"))
    parser.add_argument("--root", type=Path, default=db.ROOT)
    parser.add_argument("--snapshot", action="append", default=[], metavar="PROJECT=DIR")
    parser.add_argument("--commit", action="append", default=[], metavar="PROJECT=SHA")
    parser.add_argument("--out", type=Path, help="new staging directory, required for extract or fetch")
    args = parser.parse_args()
    try:
        dirs = {key: Path(value) for key, value in keyed(args.snapshot).items()}
        commits = keyed(args.commit)
        if args.operation == "fetch":
            db.require(not dirs and args.out, "fetch accepts --commit and --out")
            result = fetch(args.root, commits, args.out)
        else:
            db.require((args.operation == "extract") == bool(args.out) and (args.out or not commits)
                       and commits.keys() <= dirs.keys(), "invalid commit or output arguments")
            result = run(args.root, dirs, commits, args.out)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
