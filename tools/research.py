"""Revision-aware rendering research, independent of Nexus reader support.

Source adapters read source text, never build or execute it. The resulting
sources/jobs/facts can be reprojected without the cache, network or adapters.
"""
from __future__ import annotations

import argparse
from collections import Counter
import importlib
import json
from pathlib import Path
import re

import catalog as db
from community_sources import Source, cache_path, PROJECTS, LOCK

SCHEMA = 1
DIRECTORY = "sources/research"
ADAPTERS = {
    "luma": {"Filoppi/Luma-Framework"},
    "prism3d": {"JRDevo/ETS2-ATS-DLAA-DLSS-Injection-Mod"},
    "reframework": {"praydog/REFramework"},
    "addons": {"Gabarsolon/dlss-addons"},
    "engines": {"MasterBerkay/styx2-upscaler", "masonpetrosky/EldenRingDLSS", "umairBinMohammad/grb-dlss",
                "eonflux7/catalyst-clarity", "eonflux7/kcd1-clarity", "PureDark/Skyrim-Upscaler"},
    "unity": {"cdozdil/UnityUpscalerBridge", "Malla-h/WotRUpscaler", "laurensanp/siris",
              "Unity-Technologies/PostProcessing"},
    "reprojection": {"jatelop8/DynamicShaderFrameGen", "Gargauth/mhworld-dlss", "kooten111/MHW-FSR",
                     "xPoiler/Reshade-Asynchronous-Reprojection", "BarbatosAWLS/AeonSR", "zmodelerlover/OpenNR-ReShade"},
    "mfg": {"dashdogy/MFG-Unlocker", "mavismmg/MFGAdaUnlock-RenoDx"},
    "re": {"GreatDanish1026/" + name for name in (
        "RE2DLSS", "RE2DLSS-DX11", "RE3DLSS", "RE3DLSS-DX11", "RE4DLSS", "RE6DLSS",
        "RE7DLSS", "RE7DLSS-DX11", "DMC5DLSS", "VillageDLSS", "RDR2FG", "MetroExodusRR")},
}


def adapter(project):
    for key, projects in ADAPTERS.items():
        if project in projects:
            return "community_" + key
    db.require(project.startswith("GreatDanish1026/"), f"{project}: assign an extractor")
    from research_rendering_extras import PROJECTS as rendering_projects
    if project in rendering_projects:
        return "research_rendering_extras"
    return "community_danish"


def target(directory: Path, project: str) -> Path:
    return cache_path(directory, project).with_suffix(".json")


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def save(path, value):
    payload = encode(value)
    if not path.exists() or db.read_bytes(path) != payload:
        db.write_atomic(path, payload)


def license_path(path):
    filename = path.split("/")[-1].lower()
    name = re.sub(r"[ _-]", "", filename)
    return name.startswith(("license", "licence", "notice", "copying", "authors", "copyright", "unlicense",
                            "thirdpartynotice", "thirdpartylicense", "exceptions.")) or bool(
        re.search(r"\beula\b", filename))


def safe_path(path):
    return (isinstance(path, str) and not set(path.split("/")).intersection({"", ".", ".."})
            and not re.search(r"[\\:\x00-\x1f\x7f]", path))


def text(value):
    return isinstance(value, str) and bool(value.strip())


def revision(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{40}", value) is not None


def normalize(record):
    """Leave arbitrary semantics intact. A source score says nothing about runtime use."""
    db.require(isinstance(record, dict) and isinstance(record.get("fields"), list), "invalid research row")
    facts = dict(record)
    facts["fields"] = []
    for raw in record["fields"]:
        db.require(isinstance(raw, dict) and safe_path(raw.get("path")) and "score" in raw, "invalid field evidence")
        item = dict(raw)
        source_score = item.pop("score")
        basis = "source-document" if Path(item["path"]).suffix.lower() in {".md", ".rst"} else "source-artifact"
        item["research_confidence"] = {"score": source_score, "basis": basis}
        facts["fields"].append(item)
    return facts


def fact_paths(facts):
    """Validate the evidence envelope without narrowing the adapter's rendering vocabulary."""
    db.require(isinstance(facts, dict) and all(text(facts.get(k)) for k in ("id", "name", "reason", "license"))
               and re.fullmatch(r"[a-z0-9_.-]{1,80}", facts["id"]) and isinstance(facts.get("match"), dict)
               and isinstance(facts.get("fields"), list) and isinstance(facts.get("paths"), list)
               and facts["paths"] and all(map(safe_path, facts["paths"])), "incomplete research row")
    licenses = facts.get("licenses", {})
    db.require(isinstance(licenses, dict) and all(safe_path(p) and text(v) for p, v in licenses.items()),
               "invalid license attribution")
    paths = set(facts["paths"]) | licenses.keys()
    for item in facts["fields"]:
        db.require(isinstance(item, dict) and all(text(item.get(k)) for k in ("field", "kind", "value"))
                   and safe_path(item.get("path")) and type(item.get("line")) is int and item["line"] > 0
                   and ("license" not in item or text(item["license"])), "invalid field or evidence location")
        confidence = item.get("research_confidence")
        db.require(isinstance(confidence, dict) and text(confidence.get("basis"))
                   and type(confidence.get("score")) in (int, float) and 0 <= confidence["score"] <= 100,
                   "invalid source confidence")
        paths.add(item["path"])
    return paths


def check_fact(facts, paths):
    db.require(fact_paths(facts) <= paths, "untracked source")


def dependency_digest(version, files, paths, shared):
    return db.digest({"version": version, "paths": {key: files[key] for key in paths}, "shared": shared})


def group(path, *, legacy=False):
    # Discovery traverses many unrelated modules. Scope invalidation to the
    # actual module and the shared implementation, not all inspected shaders.
    parts = path.split("/")
    if path.startswith(("src/games/", "Source/Games/")) and len(parts) > 3:
        return "module/" + parts[2]
    if path.startswith("Shaders/") and len(parts) > 2:
        return "module/" + parts[1]
    if path.startswith(("Source/Core/", "Source/Utils/", "src/utils/", "src/shaders/")):
        return "framework"
    if legacy:
        # The initial lock treated even unrelated top-level source files as common inputs.
        return "repository" if "/" not in path or Path(path).name.lower().startswith(
            ("license", "licence", "notice", "copying", "authors", "copyright")) else ""
    return "repository" if "/" not in path and license_path(path) else ""


def group_digests(files, *, legacy=False):
    groups = {}
    for path, sha in files.items():
        if key := group(path, legacy=legacy):
            groups.setdefault(key, {})[path] = sha
    return {key: db.digest(data) for key, data in groups.items()}


def dependencies(paths, groups):
    return {k: groups[k] for k in {"repository", "framework", *(group(p) for p in paths)} if k in groups}


def fingerprint(job, files, groups):
    return dependency_digest(job["version"], files, job["paths"], dependencies(job["paths"], groups))


def check(item, project, commit):
    db.require(isinstance(item, dict) and type(item.get("schema_version")) is int and item["schema_version"] == SCHEMA
               and item.get("repository") == project and revision(commit) and item.get("commit") == commit
               and text(item.get("extractor")) and item["extractor"].isidentifier()
               and isinstance(item.get("files"), dict) and isinstance(item.get("jobs"), dict) and item["jobs"],
               f"{project}: stale or empty research")
    files = item["files"]
    db.require(all(safe_path(path) and isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha)
                   for path, sha in files.items()), f"{project}: invalid source path or hash")
    groups = group_digests(files)
    legacy = None
    for key, job in item["jobs"].items():
        db.require(isinstance(job, dict) and isinstance(job.get("facts"), dict)
                   and type(job.get("version")) is int and job["version"] > 0 and revision(job.get("source_commit"))
                   and isinstance(job.get("paths"), list) and all(map(safe_path, job["paths"]))
                   and job["paths"] == sorted(set(job["paths"])) and set(job["paths"]) <= files.keys(),
                   f"{project}: invalid research dependency")
        facts = job["facts"]
        check_fact(facts, set(job["paths"]))
        db.require(key == facts["id"] and job.get("fact_digest") == db.digest(facts),
                   f"{project}/{key}: research mismatch")
        if "recorded_files" in job:
            # Measurements can come from more than one producer build. A later
            # capture must not relabel the pinned files of an earlier run.
            recorded = job["recorded_files"]
            db.require(item["extractor"] == "research_sessions" and isinstance(recorded, dict)
                       and set(recorded) == set(job["paths"])
                       and all(isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha)
                               for sha in recorded.values())
                       and job.get("dependency_digest") == fingerprint(job, recorded, group_digests(recorded)),
                       f"{project}/{key}: invalid measurement sources")
        elif job.get("dependency_digest") != fingerprint(job, files, groups):
            if legacy is None:
                legacy = group_digests(files, legacy=True)
            db.require(job.get("dependency_digest") == fingerprint(job, files, legacy),
                       f"{project}/{key}: dependency mismatch")
    return item


def reusable(prior, job, old_files, old_groups):
    return (prior is not None and prior["fact_digest"] == job["fact_digest"]
            and (prior["dependency_digest"] == job["dependency_digest"]
                 or fingerprint(prior, old_files, old_groups) == job["dependency_digest"]))


def scan(src, extractor, old=None):
    """Re-extract only an updated source family. Keep unchanged jobs on their original citations."""
    available = set(src.files)
    db.require(len(available) == len(src.files) and all(map(safe_path, available)),
               f"{src.project}: ambiguous or unsafe source archive")
    records = [(facts, fact_paths(facts)) for facts in map(normalize, extractor.extract(src))]
    db.require(records, f"{src.project}: missing coverage record")
    evidence = {p for _, paths in records for p in paths}
    db.require(evidence <= available, f"{src.project}: cited file not in source snapshot")
    # Only attribution files applying to a cited subtree belong to it. Vendored
    # libraries elsewhere in the archive do not change that subtree's license.
    notices = {name: name.rpartition("/")[0] for name in available if license_path(name)}
    cited = evidence.copy()
    for _, paths in records:
        applicable = {name for name, folder in notices.items()
                      if not folder or any(p.startswith(folder + "/") for p in paths)}
        evidence.update(applicable)
        # Module hashes already include their own license files.
        paths.update(p for p in applicable if not group(p).startswith("module/") and
                     ("/" in p or p not in cited))
    lengths = {path: len(src.text(path).splitlines()) for path in sorted(evidence)}
    files = dict(sorted(src.hashes.items()))
    old_files = old["files"] if old else {}
    if old and old["commit"] == src.commit:
        # A new extractor may no longer visit the same files. Check the pinned
        # bytes anyway without introducing old reads into the new dependency set.
        db.require(old_files.keys() <= available, f"{src.project}: missing file at a pinned revision")
        for path in old_files.keys() - files.keys():
            src.text(path)
        db.require(all(src.hashes[p] == sha for p, sha in old_files.items()),
                   f"{src.project}: changed bytes at a pinned revision")
    groups = group_digests(files)
    old_groups = group_digests(old_files)
    # Module discovery reads many files that are not directly cited. Common
    # inputs without a module still affect the entire extractor.
    shared = {p for p in files.keys() - evidence if not group(p)}
    jobs = {}
    for facts, cited in records:
        key = facts["id"]
        db.require(key not in jobs, f"{src.project}/{key}: duplicate research identity")
        for item in facts["fields"]:
            db.require(item["line"] <= lengths[item["path"]], f"{src.project}/{key}: evidence outside file")
        job = {"version": extractor.VERSION, "paths": sorted(cited | shared), "source_commit": src.commit,
               "facts": facts, "fact_digest": db.digest(facts)}
        job["dependency_digest"] = fingerprint(job, files, groups)
        prior = old["jobs"].get(key) if old else None
        if reusable(prior, job, old_files, old_groups):
            job = prior | {"dependency_digest": job["dependency_digest"]}
        jobs[key] = job
    return check({"schema_version": SCHEMA, "repository": src.project, "commit": src.commit, "files": files,
                  "extractor": extractor.__name__, "jobs": jobs}, src.project, src.commit)


def attributions(facts):
    licenses = facts.get("licenses", {})
    grants = {p: {licenses.get(p, facts["license"])} for p in facts["paths"] + list(licenses)}
    for field in facts["fields"]:
        path = field["path"]
        grants.setdefault(path, set()).add(field.get("license") or licenses.get(path, facts["license"]))
    return grants


def diff(old, current):
    prior = old["jobs"] if old else {}
    jobs = current["jobs"]
    old_files = old["files"] if old else {}
    files = current["files"]
    changed = [p for p in sorted(files.keys() | old_files.keys()) if files.get(p) != old_files.get(p)]
    licenses = {p for p in changed if old and license_path(p)}
    common = jobs.keys() & prior.keys()
    revised = []
    groups = group_digests(old_files)
    for key in sorted(common):
        prev, new = prior[key], jobs[key]
        if reusable(prev, new, old_files, groups):
            continue
        revised.append(key)
        before, after = attributions(prev["facts"]), attributions(new["facts"])
        licenses.update(p for p in before.keys() & after.keys() if before[p] != after[p])
        if prev["facts"]["license"] != new["facts"]["license"]:
            licenses.update(new["facts"]["paths"])
    added = sorted(jobs.keys() - prior.keys())
    if old and (added or revised):
        # A path move or a newly assigned job ID must not bypass review of new terms.
        known = {grant for j in prior.values() for grants in attributions(j["facts"]).values() for grant in grants}
        for key in added + revised:
            licenses.update(p for p, grants in attributions(jobs[key]["facts"]).items() if grants - known)
    return {"added": added, "retired": sorted(prior.keys() - jobs.keys()),
            "changed": revised, "reused": len(common) - len(revised),
            "files": changed, "license_changes": sorted(licenses)}


def sources(root=db.ROOT):
    """This path never imports adapters, consults the network, or reads third-party code."""
    projects = db.read_json(root / PROJECTS.relative_to(db.ROOT))
    commits = db.read_json(root / LOCK.relative_to(db.ROOT))
    db.require(isinstance(projects, dict) and isinstance(commits, dict) and projects
               and projects.keys() == commits.keys(), "project/revision lock mismatch")
    for project in sorted(projects):
        raw = db.read_json(target(root / DIRECTORY, project))
        yield check(raw, project, commits[project])


def current_bytes(path):
    return db.read_bytes(path) if path.exists() or path.is_symlink() else None


def publish(output, pending):
    """Roll back this batch on an I/O failure, leaving independently edited files alone."""
    if not pending:
        return
    output.mkdir(parents=True, exist_ok=True)
    lock = output / ".research.lock"
    lock.touch(exist_ok=False)
    written = []
    try:
        for path, before, payload in pending:
            db.require(current_bytes(path) == before, f"{path.name}: research changed during extraction")
            db.write_atomic(path, payload)
            written.append((path, before, payload))
    except BaseException:
        for path, before, payload in reversed(written):
            if current_bytes(path) == payload:
                if before is None:
                    path.unlink()
                else:
                    db.write_atomic(path, before)
        raise
    finally:
        lock.unlink()


def run(cache, commits, projects, output, *, base=None, replay=False, review_licenses=False, report=None,
        adopt=None):
    summary, changes = Counter(), {}
    pending = []
    projects = sorted(projects)
    targets = {target(output, project).name.casefold() for project in projects}
    db.require(len(targets) == len(projects), "duplicate or colliding repository names")
    db.require(isinstance(commits, dict) and all(revision(commits.get(p)) for p in projects),
               "missing or invalid pinned revision")
    if adopt is not None:
        original = db.read_bytes(adopt)
        pins = db.parse(original)
        db.require(isinstance(pins, dict) and adopt != report, "invalid revision lock")
    if report:
        db.require(all(report.resolve().parent != directory.resolve() for directory in (output, base) if directory)
                   or not re.fullmatch(r".+--.+\.json|\.research\.lock", report.name, re.I),
                   "diff would overwrite research")
        previous_report = current_bytes(report)
    for project in projects:
        path = target(output, project)
        before = current_bytes(path)
        baseline = current_bytes(target(base, project)) if before is None and base else before
        old = None
        if baseline is not None:
            old = db.parse(baseline)
            db.require(isinstance(old, dict), f"{project}: invalid prior research")
            check(old, project, old.get("commit"))
        if adopt is not None:
            db.require(not old or pins.get(project) == old["commit"], f"{project}: stale baseline revision")
            pins[project] = commits[project]
        if not replay and old and old["commit"] == commits[project]:
            current = old
        else:
            db.require(cache, f"{project}: source update needs a local text snapshot")
            with Source(cache, project) as src:
                db.require(commits[project] == src.commit, f"{project}: local revision not pinned")
                current = scan(src, importlib.import_module(adapter(project)), old)
            summary["repositories_read"] += 1
        delta = diff(old, current)
        if delta["license_changes"] and not review_licenses:
            raise db.Invalid(f"{project}: review changed license files or attributions before accepting research: "
                             + ", ".join(delta["license_changes"]))
        if old != current:
            changes[project] = delta
        summary["reused_jobs"] += delta["reused"]
        summary["sources"] += 1
        summary["jobs"] += len(current["jobs"])
        summary["fields"] += sum(len(j["facts"]["fields"]) for j in current["jobs"].values())
        if old != current or before is None:
            payload = encode(current) if current != old else baseline
            db.require(len(payload) <= db.LIMIT, f"{project}: research exceeds JSON size limit")
            pending.append((path, before, payload))
    result = {"summary": dict(summary), "changes": changes}
    if report and (payload := encode(result)) != previous_report:
        pending.append((report, previous_report, payload))
    # Change only the reviewed projects. A failed publication must roll back
    # both the selected evidence files and their pinned source revisions.
    if adopt is not None and pins != db.parse(original):
        pending.append((adopt, original, encode(pins)))
    publish(output, pending)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--revisions", type=Path, default=LOCK)
    parser.add_argument("--project", action="append")
    parser.add_argument("--out", type=Path, default=db.ROOT / DIRECTORY)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--diff", type=Path)
    parser.add_argument("--replay", action="store_true", help="Revisit prior evidence when semantics or coverage change.")
    parser.add_argument("--reviewed-license-changes", action="store_true")
    parser.add_argument("--adopt-revisions", action="store_true",
                        help="Update the selected source revisions and their reviewed research together.")
    args = parser.parse_args()
    commits = db.read_json(args.revisions)
    projects = args.project or list(db.read_json(PROJECTS))
    if args.adopt_revisions:
        db.require(args.revisions.resolve() != LOCK.resolve() and args.out.resolve() == (db.ROOT / DIRECTORY).resolve()
                   and not args.base and set(projects) <= db.read_json(PROJECTS).keys(),
                   "select registered projects and supply a proposed revision file")
    if args.diff:
        db.require(args.diff.resolve() not in (args.revisions.resolve(), PROJECTS.resolve(), LOCK.resolve()),
                   "diff would overwrite source locks")
    result = run(args.cache, commits, projects, args.out, base=args.base, replay=args.replay,
                 review_licenses=args.reviewed_license_changes, report=args.diff,
                 adopt=LOCK if args.adopt_revisions else None)
    print(json.dumps(result["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
