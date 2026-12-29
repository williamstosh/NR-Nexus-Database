"""Fetch and read public GitHub text snapshots. No checkouts or source execution."""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tempfile
from urllib import request
from zipfile import ZipFile, ZIP_DEFLATED

import catalog as db

PROJECTS = db.ROOT / "sources/community-projects.json"
LOCK = db.ROOT / "sources/community-revisions.json"
SUFFIXES = set((
    ".c .cc .cpp .cxx .cppm .h .inc .hh .hpp .hxx .inl .cs .csproj .vcxproj .sln .cmake .json "
    ".toml .md .rst .txt .fx .fxh .hlsl .hlsli .hlslh .glsl .vert .frag .comp .compute .cg .cginc "
    ".shader .usf .ush .asm .def .props .lua .py .rs .ps1 .xml .ini .cfg .config .yml .yaml .targets "
    ".patch .diff .natvis .bat .sh .vsh .psh .slang .ts .js .ixx .cu .mat .asmdef .cuh .wgsl .rc "
    ".java .kt .kts .fsh .gsh .gradle .properties .csx .csh .cso.txt .tese .tesc .rules .pyi .jsonc"
).split())


def wanted(filename):
    name = PurePosixPath(filename)
    return (name.suffix.lower() in SUFFIXES or name.name.lower().startswith(
        ("license", "copying", "licence", "notice", "copyright", "readme", "authors", "unlicense"))
        or name.name.lower() in (".gitmodules", "cmakelists.txt", "makefile", "premake5.lua"))


def cache_path(cache, project):
    db.require(re.fullmatch(r'[\w.-]+/[\w.-]+', project, re.ASCII) and
               not any(p in (".", "..") for p in project.split("/")), "invalid repository")
    return cache / (project.replace("/", "--") + ".zip")


def head(project, branch):
    """Read public branch identities only. Never use a checkout or change refs."""
    cache_path(Path("."), project)
    db.require(re.fullmatch(r'[\w./-]+', branch) and ".." not in branch, "invalid branch")
    ref = "refs/heads/" + branch
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(["git", "-c", "credential.helper=", "ls-remote", "--refs", "--exit-code",
                             f"https://github.com/{project}.git", ref],
                            check=True, text=True, stdout=subprocess.PIPE, timeout=45, env=env)
    sha, sep, actual = result.stdout.strip().partition("\t")
    db.require(sep and actual == ref and re.fullmatch(r"[0-9a-f]{40}", sha), "invalid remote revision")
    return sha


def fetch(cache, project, revision, force=False):
    path = cache_path(cache, project)
    pinned = bool(re.fullmatch("[0-9a-f]{40}", revision))
    if path.exists() and not force:
        with ZipFile(path) as old:
            if pinned and old.comment.decode("ascii") == revision:
                return project, revision
    db.require(re.fullmatch(r'[\w./-]+', revision) and ".." not in revision, "invalid source revision")
    ref = revision if pinned else "refs/heads/" + revision
    link = f"https://codeload.github.com/{project}/zip/{ref}"
    cache.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryFile(dir=cache) as z:
        with request.urlopen(link, timeout=120) as response:
            shutil.copyfileobj(response, z, length=1024 * 512)
        with ZipFile(z) as full:
            commit = full.comment.decode("ascii")
            db.require(re.fullmatch("[0-9a-f]{40}", commit) and (not pinned or commit == revision),
                       "archive does not identify the requested Git revision")
            target = io.BytesIO()
            with ZipFile(target, "w", compression=ZIP_DEFLATED, compresslevel=1) as selected:
                selected.comment = full.comment
                for entry in full.infolist():
                    name = entry.filename.partition("/")[2]
                    if entry.is_dir() or not wanted(name) or not name or (entry.external_attr >> 28) == 10:
                        continue
                    db.require(entry.file_size <= 64 * 1024**2 and not name.startswith(("/", "\\"))
                               and ".." not in name.split("/"), "unexpected source member")
                    selected.writestr(name, full.read(entry))
            db.write_atomic(path, target.getvalue())
            return project, commit


class Source:
    """A single input repository. Read text through this interface to track exact dependencies."""
    def __init__(self, cache: Path, project: str):
        self.project = project
        self.archive = ZipFile(cache_path(Path(cache), project))
        self.commit = self.archive.comment.decode("ascii")
        db.require(re.fullmatch("[0-9a-f]{40}", self.commit), "invalid local revision")
        self.files = tuple(sorted(self.archive.namelist()))
        self.hashes = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.archive.close()

    def text(self, path):
        data = self.archive.read(path)
        self.hashes[path] = hashlib.sha256(data).hexdigest()
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16")
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return data.decode("cp1252", errors="replace")

    def manifest(self):
        return {info.filename: (info.CRC, info.file_size) for info in self.archive.infolist()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--project", action="append")
    parser.add_argument("--latest", action="store_true", help="Fetch branch tips instead of using the lock.")
    parser.add_argument("--revisions", type=Path, default=LOCK)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    projects = db.read_json(PROJECTS)
    if args.out:
        db.require(args.out.resolve() not in {PROJECTS.resolve(), LOCK.resolve()},
                   "use a proposed lock, then research.py --adopt-revisions")
    locked = db.read_json(args.revisions) if args.revisions.exists() else {}
    todo = args.project or list(projects)
    def update(name):
        commit = locked.get(name)
        if args.latest:
            revision = head(name, projects[name])
            raw = db.ROOT / "sources/research" / cache_path(Path("."), name).with_suffix(".json")
            if revision == commit and raw.is_file() and db.read_json(raw)["commit"] == revision:
                return name, revision
            commit = revision
        return fetch(args.cache, name, commit)

    missing = []
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        tasks = {pool.submit(update, name): name for name in todo}
        for task in concurrent.futures.as_completed(tasks):
            try:
                project, revision = task.result()
                locked[project] = revision
                print(project, revision, flush=True)
            except Exception as exc:
                missing.append(tasks[task])
                print("ERROR", tasks[task], str(exc), flush=True)
    if args.out:
        db.write_atomic(args.out, (json.dumps(locked, sort_keys=True, indent=2) + "\n").encode())
    if missing:
        raise SystemExit("Incomplete source set, review successful changes separately: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
