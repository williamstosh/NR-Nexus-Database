"""Shared v1 schema, publication invariants and deterministic JSON I/O."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 16 * 1024 * 1024
NOTICE_LIMIT = 256 * 1024
NOTICES = ("LICENSE", "THIRD_PARTY_NOTICES.md", "sources/luma-license.md")
KINDS = {"games": "game_id", "reports": "report_id", "rules": "rule_id"}
DEFS = json.loads((ROOT / "schema/catalog.schema.json").read_text("utf-8"))["$defs"]
TYPES = {dict: "object", list: "array", int: "integer", float: "number",
         str: "string", bool: "boolean", type(None): "null"}

# Catch common accidental disclosures. Human review is still required for free text.
PRIVATE = re.compile(
    r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]|"
    r"\\|\b[A-Z]:/|(?:^|[\s:=])/(?:[^/ ]+/)|://|"
    r"%[A-Z_]+%|[^\s@]+@[^\s@]+\.[^\s@]+|"
    r"\b(?:gh[pousr]_|github_pat_|Bearer\s+|AKIA[A-Z0-9]{16}|"
    r"7656119\d{10}|S-1-5-\d+-|GPU-[\da-f]{8}-)|"
    r"\b(?:[A-F0-9]{2}:){5}[A-F0-9]{2}\b|"
    r"\b[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\b|"
    r"\b(?:token|secret|password|authorization|user_?name|machine_?id|serial_?number|"
    r"(?:steam|account|device|user)_?id)\s*[:=]", re.I)
PRIVATE_KEY = re.compile(
    r"(?:token|secret|password|authorization|username|computername|hostname|"
    r"serialnumber|machineid|steamid|accountid|deviceid|userid|email|filepath|"
    r"ipaddress|macaddress|luid|uuid|apikey|sessionid)$", re.I)


class Invalid(ValueError):
    """A safe, non-payload validation error that can also be printed by CI."""


def require(condition, message):
    if not condition:
        raise Invalid(message)


def canonical(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode()


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _object(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate JSON property")
    return obj


def _finite(value):
    number = float(value)
    require(math.isfinite(number), "non-finite number")
    return number


def parse(data: bytes):
    require(len(data) <= LIMIT, "JSON exceeds publication limit")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_object,
                          parse_float=_finite, parse_constant=_finite)
    except Invalid:
        raise
    except (ValueError, RecursionError) as exc:
        raise Invalid("invalid UTF-8 JSON") from exc


def read_bytes(path: Path, limit=LIMIT) -> bytes:
    require(path.is_file() and not path.is_symlink(), "expected a regular JSON file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "file too large")
    return data


def read_json(path: Path):
    return parse(read_bytes(path))


def write_atomic(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    staged = Path(stream.name)
    try:
        with stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def public(value, depth=0):
    require(depth <= 20, "JSON nesting too deep")
    if isinstance(value, dict):
        for key, child in value.items():
            require(re.fullmatch(r"[A-Za-z0-9._-]{1,96}", key)
                    and not PRIVATE_KEY.search(re.sub(r"[_.-]", "", key)), "unsafe JSON key")
            public(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            public(child, depth + 1)
    elif isinstance(value, str):
        require(len(value) <= 2048 and not PRIVATE.search(value), "unsafe or oversized text")
    elif type(value) in (int, float):
        require(math.isfinite(value) if type(value) is float else value.bit_length() <= 64,
                "invalid numeric value")


def _check(value, spec, at):
    """Evaluate the small keyword set used by the checked-in, trusted schema."""
    if "$ref" in spec:
        return _check(value, DEFS[spec["$ref"].split("/")[-1]], at)
    if "anyOf" in spec:
        for option in spec["anyOf"]:
            try:
                return _check(value, option, at)
            except Invalid:
                pass
        raise Invalid(f"{at}: invalid value")
    if "const" in spec:
        require(type(value) is type(spec["const"]) and value == spec["const"],
                f"{at}: unexpected constant")
    if "enum" in spec:
        require(value in spec["enum"], f"{at}: unknown option")
    if "type" in spec:
        types = spec["type"]
        if isinstance(types, str):
            types = [types]
        require(TYPES.get(type(value)) in types or type(value) is int and "number" in types,
                f"{at}: wrong type")
    if isinstance(value, dict):
        require(value.keys() >= set(spec.get("required", [])), f"{at}: missing field")
        props = spec.get("properties", {})
        for key, item in value.items():
            sub = props.get(key, spec.get("additionalProperties", True))
            require(sub is not False, f"{at}: unknown field")
            if sub is not True:
                _check(item, sub, at + ("." + key if key in props else ".*"))
    elif isinstance(value, list):
        require(spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", LIMIT),
                f"{at}: invalid item count")
        if spec.get("uniqueItems"):
            require(len({canonical(item) for item in value}) == len(value), f"{at}: repeated item")
        for index, item in enumerate(value):
            _check(item, spec["items"], f"{at}[{index}]")
    elif isinstance(value, str):
        require(spec.get("minLength", 0) <= len(value) <= spec.get("maxLength", LIMIT),
                f"{at}: invalid length")
        if "pattern" in spec:
            require(re.fullmatch(spec["pattern"], value), f"{at}: invalid format")
        if spec.get("format") == "date":
            try:
                date.fromisoformat(value)
            except ValueError as exc:
                raise Invalid(f"{at}: invalid date") from exc
    elif type(value) in (int, float):
        require(spec.get("minimum", -math.inf) <= value <= spec.get("maximum", math.inf),
                f"{at}: number out of bounds")


def check(value, kind):
    # Only a catalog may contain the fixed distribution terms. Their original
    # line breaks and attribution links must survive offline updates.
    if kind == "catalog" and isinstance(value, dict) and "notices" in value:
        public({k: v for k, v in value.items() if k != "notices"})
        _check(value["notices"], DEFS["notices"], "notices")
        for name in NOTICES:
            text = value["notices"][name]
            require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", text)
                    and len(text.encode()) <= NOTICE_LIMIT, "invalid distribution terms")
    else:
        public(value)
    _check(value, DEFS[kind], kind)


def index(items, key):
    result = {item[key]: item for item in items}
    require(len(result) == len(items), f"duplicate {key}")
    return result


def safe_id(value):
    _check(value, DEFS["id"], "id")
    require(not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", value)
            and not value.endswith("."), "reserved file name")


def implemented_reader(rule, reading):
    """Only promote contracts implemented by the bounded readers in Nexus."""
    field, method = reading["field"], reading["method"]
    fmt, value, words = reading["format"], reading["value"], reading["words"]
    if method.startswith("shader."):
        from research_readers import supported
        return supported(rule["api"], rule["match"], reading)
    api, route = rule["api"], rule.get("route")
    scope = rule.get("match", {}).get("scope")
    if scope == "shader" or (scope == "motion-family" and method != "motion.decode"):
        return False
    if method.startswith("camera."):
        if field != "camera" or fmt != 0:
            return False
        if method == "camera.unreal":
            # UE4 b1 uses float4 rows. Two projections and the previous clip
            # transform precede the jitter row in the 145-row view mirror.
            return (api == "dx11" and value == method and len(words) == 2
                    and words[0] + 12 <= words[1] < 145)
        if method in ("camera.vs", "camera.pass"):
            if value != method or len(words) != 4:
                return False
            slot, offset, form, columns = words
            if offset % 4 or form > 2 or columns > 1:
                return False
            end = offset + (16 if form == 0 else 32)
            if method == "camera.pass":
                return api == "dx11" and slot < 2 and end <= (29, 145)[slot] * 4
            # VS offsets count floats from the binding, including any prefix
            # before a partial upload. The live reader checks the actual range.
            return (api in ("dx9", "dx10", "dx11", "opengl") and slot < 14
                    and end * 4 <= 0xffffffff)
        if api != "dx12" or value != "matrix":
            return False
        if method == "camera.vs.root" and len(words) == 4:
            ordinal, offset, columns, form = words
            capacity = 64
        elif method == "camera.vs.upload" and len(words) == 5:
            # The descriptor index is relative to a table, not a VS slot.
            ordinal, descriptor, offset, columns, form = words
            if descriptor == 0xffffffff:
                return False
            capacity = 1024
        else:
            return False
        return (ordinal < 24 and columns <= 1 and form <= 2
                and offset + (16 if form == 0 else 32) <= capacity)
    if method == "motion.decode":
        return (field == "motion" and fmt > 0 and not words
                and re.fullmatch(r"(?:(?:plain|half|unreal|unreal5|dunia|respawn)/"
                                 r"(?:uv|ndc|pixels|height)|game)/x[+-]/y[+-](?:/flip)?", value))
    legacy = route == "bridge" and api in ("dx9", "dx9ex", "dx10", "opengl")
    if method.startswith("layer."):
        # The Carrier checks the source's layout under the Bridge key. VS
        # and layer keys use the device API (both D3D9 variants map to dx9).
        modern = api in ("dx11", "dx12") and route in ("native", "bridge")
        if value != method or len(words) != 2 or not fmt or not (modern or (legacy and api != "dx9ex")):
            return False
        kind, index = words
        # scene_layer_rule.hpp: DIRECT, COPY, SAME, REDRAW, APART, PROXY,
        # SCENE. PROGRAM already identifies its own image and is never learned.
        if method == "layer.capture":
            kinds = {"dx11": (1, 2, 4, 5, 6, 7), "dx12": (1, 2, 3, 4, 5)}.get(api, (1, 2, 4))
            return field == "hudless" and kind in kinds and index == 0
        # Input ordinals refer to deduplicated images, not SRV registers.
        # DX11 may also have small images ahead of the two or three panels.
        if method == "layer.picture":
            return field == "layers" and kind in (3, 4) and index < 16
        return (method == "layer.panel" and field == "ui" and modern
                and kind == 5 and index < (3 if api == "dx12" else 16))
    if method in ("motion.legacy-attachment", "depth.legacy-attachment"):
        # The displayed surface and the attachment carry separate ReShade
        # formats, including legacy FourCCs. The live writer owns the signature.
        return (legacy and field == method.split(".", 1)[0] and value == "attachment" and len(words) == 4)
    if method == "depth.attachment":
        return (api == "dx12" and route == "native" and field == "depth" and not fmt
                and value == "dsv" and len(words) == 1 and words[0] < 96)
    if method == "sr.fsr2.constants":
        # The Bridge enumerates root arguments and table CBVs together.
        return (api == "dx12" and route in ("native", "bridge") and field == "sr" and not fmt
                and value == "cbv" and len(words) in (1, 3) and words[0] < (4 if route == "native" else 0xffffffff)
                and (len(words) == 1 or words[1] + 2 <= words[2] <= 124))
    if method in ("jitter.temporal", "dimensions.temporal"):
        if not (legacy or (api == "dx12" and route == "native")) or not words or words[0] >= 4:
            return False
        # The four 1024-float blocks use float4 rows for UE data and
        # individual floats for the periodic jitter pair.
        if method == "dimensions.temporal":
            return field == "dimensions" and value == "unreal.rect" and len(words) == 2 and words[1] + 3 <= 256
        return field == "jitter" and (
            (value == "unreal" and len(words) == 2 and words[1] + 8 <= 256)
            or (value in ("pixels", "clip", "uv") and len(words) == 3
                and words[1] + 2 <= 1024 and 4 <= words[2] <= 80))
    if api != "dx11":
        return False
    if method == "jitter.unreal":
        return field == "jitter" and not fmt and value == method and len(words) == 1 and words[0] + 8 <= 145
    if method == "jitter.pass":
        if field != "jitter" or fmt or value != method or len(words) != 6:
            return False
        slot, offset, period, unit, invert_x, invert_y = words
        return (slot < 2 and offset % 4 != 3 and offset + 2 <= (29, 145)[slot] * 4
                and 4 <= period <= 80 and unit <= 2 and invert_x <= 1 and invert_y <= 1)
    picture = fmt in {1, 2, 5, 6, 9, 10, 11, 13, 23, 24, 26, 27, 28, 29, 31,
                      67, 87, 88, 90, 91, 92, 93}
    velocity = fmt in {11, 13, 16, 34, 35, 37, 49, 51}
    if method == "dx11.unity.camera":
        return (field == "motion" and velocity and value == "velocity"
                and len(words) == 1 and words[0] < 8)
    if method == "dx11.unity.scale":
        return (field == "pass" and picture and value == "picture"
                and len(words) == 2 and words[0] < 128 and words[1] == 0)
    if method == "dx11.temporal":
        if field == "pass":
            return (picture and value == "picture" and len(words) == 2
                    and words[0] < 128 and words[1] < 8)
        return len(words) == 1 and words[0] < 128 and (
            (field == "history" and picture and value == "feedback")
            or (field == "motion" and velocity and value == "velocity")
            or (field == "depth" and fmt in {21, 41, 46, 54, 56} and value == "depth"))
    return False


def engine_scope(rule):
    """Only a named, versioned engine can inherit measurements across games."""
    match = rule["match"]
    version = match.get("engine_version")
    return (rule["game_id"] is None and rule["game_build"] is None and match.get("tested_build") is None
            and match.get("scope") in (None, "engine")
            and rule["engine"].strip().casefold() not in ("", "unknown", "shader layout")
            and isinstance(version, str) and version.strip().casefold() not in ("", "unknown", "*"))


def carrier_observes_bridge(rule, report, profile=None):
    """The final Carrier result may describe a source-side Bridge reading."""
    if (rule["route"] != "bridge" or report["route"] != "carrier"
            or rule["api"] is None or rule["api"] != report["api"]):
        return False
    if rule["game_id"] is not None:
        return all(rule[key] == report[key] for key in ("game_id", "game_build"))
    # Only a compiled catalog knows the originating game's engine release.
    # Incoming proposals still have to identify the actual game and build.
    return bool(profile and report["source"] == "community" and engine_scope(rule)
                and rule["engine"].casefold() == (profile["engine"] or "").casefold()
                and rule["match"]["engine_version"] == profile["engine_version"])


def check_rule(rule, reports, games=None):
    require(rule["layout"] != "0" * 16, "missing layout fingerprint")
    require(len(rule["history"]) == rule["revision"] - 1
            and all(change["revision"] == i for i, change in enumerate(rule["history"], 1)),
            "incomplete revision history")
    for source in rule["sources"]:
        path = source["path"]
        require(":" not in path and not {"", ".", ".."}.intersection(path.split("/")),
                "source must be repository-relative")
    index(rule["fields"], "field")
    for reading in rule["fields"]:
        c = reading["confidence"]
        require(c["layout"] == rule["layout"], "confidence layout mismatch")
        known = [reports[key] for key in c["evidence_ids"] if key in reports]
        for report in known:
            # Carrier success alone cannot prove the source-side read. Keep
            # measured evidence below scoped to the exact producer route.
            if carrier_observes_bridge(rule, report, (games or {}).get(report["game_id"])):
                continue
            for key in ("game_id", "game_build", "api", "route"):
                require(rule[key] is None or report[key] in (None, rule[key]),
                        "evidence context mismatch")
        if c["source"] == "community":
            require(c["state"] == "learning" and c["score"] < 95
                    and c["verified_sessions"] == 0, "community trust escalation")
        if c["state"] == "confirmed":
            require(implemented_reader(rule, reading), "unimplemented confirmed reader")
            summaries = {key for key in c["evidence_ids"] if key not in reports
                         and re.fullmatch(r"verified-calibration-[0-9a-f]{64}", key)}
            reviewed = c["source"] == "nexus" and bool(summaries)
            measured = c["verified_sessions"] > 0 and any(
                (r["source"] == "nexus" or reviewed and r["source"] == "community")
                and r["api"] == rule["api"] and rule["game_build"] in (None, r["game_build"])
                and (r["route"] == rule["route"] or reviewed and r["source"] == "community"
                     and carrier_observes_bridge(rule, r, (games or {}).get(r["game_id"]))) for r in known)
            # Exact source equivalence is a maintainer decision. Only pinned
            # sources with independent evidence can take that review path.
            equivalent = (c["source"] in ("mod", "upstream", "engine") and rule["sources"]
                          and any(key not in summaries and (key not in reports or reports[key]["source"] != "community")
                                  for key in c["evidence_ids"]))
            require(c["source"] not in ("hint", "local", "community") and c["score"] >= 95
                    and c["last_verified_at"] and c["contradictions"] == 0
                    and (measured or equivalent), "confirmation lacks reviewed evidence")


def validate_catalog(data):
    check(data, "catalog")
    games, reports, rules = [index(data[kind], key) for kind, key in KINDS.items()]
    for group in (games, reports, rules):
        for key in group:
            safe_id(key)
    withdrawn = {}
    for row in data["revocations"]:
        rid = row["rule_id"]
        safe_id(rid)
        require(row["revision"] > withdrawn.get(rid, 0), "revocations out of order")
        withdrawn[rid] = row["revision"]
    for report in reports.values():
        require(report["game_id"] in games, "unknown report game")
    for gid, game in games.items():
        index(game["settings"], "id")
        for rid in game["rule_ids"]:
            require(rid in rules and (rules[rid]["game_id"] == gid or
                    rules[rid]["game_id"] is None and (rules[rid]["engine"] == game["engine"]
                                                       or rules[rid]["match"].get("scope") == "shader")),
                    "dangling or unrelated game rule")
    for rid, rule in rules.items():
        require(rule["revision"] > withdrawn.get(rid, 0), "revoked rule revision")
        gid = rule["game_id"]
        if gid is not None:
            require(gid in games and rid in games[gid]["rule_ids"], "missing game rule link")
            game = games[gid]
            require(game["engine"] in (None, rule["engine"]), "rule engine mismatch")
            require(set(rule["settings"]) <= {s["id"] for s in game["settings"]},
                    "unknown rule setting")
        check_rule(rule, reports, games)
    require(len(canonical(data)) <= LIMIT, "catalog too large")
    return data


def load_catalog(root: Path = ROOT):
    root = Path(root)
    src = root / "data"
    require(not src.is_symlink(), "unexpected data link")
    require(not (root / "sources").is_symlink(), "unexpected source link")
    data = read_json(src / "version.json")
    require(type(data) is dict and set(data) == {"schema_version", "data_version"},
            "invalid version.json")
    data["revocations"] = read_json(src / "revocations.json")
    if all((root / name).is_file() for name in NOTICES):
        try:
            data["notices"] = {name: read_bytes(root / name, NOTICE_LIMIT).decode("utf-8")
                               for name in NOTICES}
        except UnicodeError as exc:
            raise Invalid("distribution terms must be UTF-8") from exc
    for kind, key in KINDS.items():
        directory = src / kind
        require(not directory.is_symlink(), "unexpected directory link")
        data[kind] = []
        for path in sorted(directory.glob("*.json"), key=lambda p: p.stem):
            item = read_json(path)
            require(type(item) is dict and item.get(key) == path.stem and path.suffix == ".json",
                    f"mismatched {kind} filename")
            data[kind].append(item)
    return validate_catalog(data)


def verify_transition(previous, current):
    """Check against the published snapshot, independent of the proposed source tree."""
    validate_catalog(previous)
    if canonical(previous) == canonical(current):
        return
    require(current["data_version"] > previous["data_version"], "data version must advance")
    require("notices" not in previous or "notices" in current, "missing distribution terms")
    ledger = {(row["rule_id"], row["revision"]): row for row in current["revocations"]}
    cutoffs = {row["rule_id"]: row["revision"] for row in current["revocations"]}
    for old in previous["revocations"]:
        require(ledger.get((old["rule_id"], old["revision"])) == old,
                "revocation removed or altered")
    reports = index(current["reports"], "report_id")
    for old in previous["reports"]:
        require(canonical(reports.get(old["report_id"])) == canonical(old),
                "reports are append-only")
    rules = index(current["rules"], "rule_id")
    for old in previous["rules"]:
        rid, rev = old["rule_id"], old["revision"]
        new = rules.get(rid)
        if new is None:
            require(cutoffs.get(rid, 0) >= rev, "missing revocation for removed rule")
        elif canonical(new) != canonical(old):
            require(new["revision"] > rev and new["history"][:rev-1] == old["history"],
                    "rule change requires a new revision and preserved history")
            entry = new["history"][rev-1]
            if "digest" in entry:
                require(entry["digest"] == digest(old), "wrong prior revision digest")
