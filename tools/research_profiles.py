"""Merge game identities without rewriting source observations or certifying a route."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
import re

import catalog as db

def load_names(root):
    """The proposal supplies inert alias data, never executable code."""
    global NAMES, SHARED
    NAMES = db.read_json(root / "sources/profile-aliases.json")
    SHARED = {p.casefold(): set(ids) for p, ids in NAMES["shared_modules"].items()}


load_names(db.ROOT)
EXECUTABLE = db.DEFS["game"]["properties"]["executables"]["items"]
GENERIC = {"game.exe", "launcher.exe", "win64-shipping.exe", "unity.exe",
           "unityplayer.exe", "ue4game.exe", "unrealgame.exe"}


def normalized_game(project: str, facts: dict) -> str | None:
    """Only the source's game identity and reviewed aliases may join two games."""
    raw = facts.get("game_id")
    if not isinstance(raw, str):
        return None
    key = raw.strip().casefold()
    name = (facts.get("name") or "").strip().casefold()
    if key in SHARED.get(project.casefold(), ()) or any(s.endswith((".exe", ".dll")) for s in (key, name)):
        return None
    gid = NAMES["aliases"].get(key, key)
    try:
        db.safe_id(gid)
    except db.Invalid:
        return None
    return gid


def _one(values):
    values = {v for v in values if v}
    return next(iter(values)) if len(values) == 1 else None


def _extend(current, values):
    """Preserve published order and spelling, also on a second import."""
    seen = {v.casefold() for v in current}
    for value in values:
        if value.casefold() not in seen:
            current.append(value)
            seen.add(value.casefold())


def _executables(facts):
    # The public schema cannot express a parent-directory discriminator.
    for exe in facts.get("executables", []):
        if (isinstance(exe, str) and exe.casefold() not in GENERIC
                and len(exe) <= EXECUTABLE["maxLength"] and re.fullmatch(EXECUTABLE["pattern"], exe)):
            yield exe


def _supplement(game, extra):
    for key in ("engine", "app_id"):
        if not game[key] and extra.get(key):
            game[key] = extra[key]
    if not game["engine_version"] and game["engine"] == extra.get("engine"):
        game["engine_version"] = extra.get("engine_version")
    for key in ("platforms", "executables", "apis", "routes"):
        _extend(game[key], extra.get(key, []))


def _new(gid, rows, executables):
    fields = [f for f in rows if f.get("fields")]
    # Plain repository labels and unrelated tweaks provide no game profile.
    identified = any(f.get("app_id") or (f.get("engine") and (f.get("api") or f.get("engine_version")))
                     for f in rows)
    supplement = NAMES["supplements"].get(gid, {})
    if not (fields or executables or identified or supplement.get("app_id") or any(_executables(supplement))):
        return None
    names = {f["name"] for f in rows if f.get("name")}
    en = NAMES["en"].get(gid) or min(names, default=None)
    if not en:
        return None
    zh = _one(f.get("zh") for f in rows) or NAMES["zh"].get(gid) or en
    # A translated wrapper's DX11 output is not the game's native API.
    paths = {(f.get("api"), f.get("route")) for f in fields
             if f.get("api") in db.DEFS["api"]["enum"] and f.get("route") in db.DEFS["route"]["enum"]}
    return dict(game_id=gid, name={"en": en, "zh": zh}, app_id=None, platforms=[],
                executables=[], engine=None, engine_version=None,
                apis=sorted({api for api, _ in paths}), routes=sorted({route for _, route in paths}),
                settings=[], rule_ids=[])


def profiles(records: list[tuple[str, dict]], existing: dict[str, dict]) -> dict[str, dict]:
    """Return schema-valid profiles. Callers own rule links and compatibility reports."""
    games = deepcopy(existing)
    groups = defaultdict(list)
    owners = defaultdict(set)
    for source in (existing, NAMES["supplements"]):
        for gid, game in source.items():
            for exe in game.get("executables", []):
                owners[exe.casefold()].add(gid)
    for project, facts in records:
        gid = normalized_game(project, facts)
        if gid is not None:
            groups[gid].append(facts)
            for exe in _executables(facts):
                owners[exe.casefold()].add(gid)

    for gid in games.keys() | groups.keys():
        rows = groups.get(gid, [])
        executables = sorted({exe for f in rows for exe in _executables(f)
                              if len(owners[exe.casefold()]) == 1})
        game = games.get(gid) or _new(gid, rows, executables)
        if game is None:
            continue
        if gid in NAMES["supplements"]:
            _supplement(game, NAMES["supplements"][gid])
        # Conflicting build versions remain available in the original records.
        engine = game["engine"] or _one(f.get("engine") for f in rows)
        version = _one(f.get("engine_version") for f in rows if engine and f.get("engine") == engine)
        app = _one(f.get("app_id") for f in rows)
        _supplement(game, dict(engine=engine, engine_version=version, app_id=app,
                               platforms=["steam"] if app and game["app_id"] in (None, app) else [],
                               executables=executables))
        games[gid] = game

    for gid, game in games.items():
        db.require(gid == game["game_id"], "profile identity mismatch")
        db.check(game, "game")
    return dict(sorted(games.items()))
