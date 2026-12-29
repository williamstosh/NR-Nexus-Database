"""Project engine motion hints to the initial image audit, independently of pass rules."""
from __future__ import annotations

import catalog as db
from community_mfg import DASH

# These are the existing motion_family wire IDs. A pass signature always
# carries a nonzero route nibble and cannot alias a family suggestion.
FAMILY_LAYOUT = 0x004D464753454500
FAMILIES = {
    ("unreal", "unspecified", None): 1,
    ("unreal", "ue4", None): 2,
    ("unreal", "ue5", None): 3,
    ("fromsoftware", None, None): 4,
    ("unity", None, "built-in"): 5,
    ("frostbite", None, None): 6,
    ("creation", None, None): 7,
    ("dunia", None, None): 8,
    ("source", "respawn", None): 9,
}


def motion_rules(project, row, links, withdrawn, prefix):
    """Keep one editable prior per observed engine family and actual view format."""
    if project != DASH or not row["id"].startswith("motion-"):
        return {}
    observed = row["match"]
    engine = observed.get("engine")
    family = FAMILIES.get((engine, observed.get("flavour"), observed.get("pipeline")))
    if (not family or row.get("game_id") or observed.get("coordinates") != "presented-image"
            or observed.get("timing") != "learning-without-prior-hint"):
        return {}
    layout = f"{FAMILY_LAYOUT | family:016x}"
    match = {"scope": "motion-family", "family": family,
             "apis": ["dx11", "dx12", "vulkan", "dx9", "dx10", "opengl"],
             "routes": ["native", "bridge", "carrier"]}
    for key in ("flavour", "pipeline", "coordinates", "timing"):
        if key in observed:
            match[key] = observed[key]
    rules = {}
    for item, (origin, status) in zip(row["fields"], links, strict=True):
        if (item["field"], item["kind"], item["value"]) != ("motion", "hint", "audit-seed"):
            continue
        detail = item["detail"]
        x, y = detail["sign"]
        db.require(x in (-1, 1) and y in (-1, 1) and isinstance(detail["flip_rows"], bool),
                   f"invalid motion convention in {row['id']}")
        bias = "plain" if detail["bias"] == "None" else detail["bias"].lower()
        value = f"{bias}/{detail['units'].lower()}/x{'-' if x < 0 else '+'}/y{'-' if y < 0 else '+'}"
        if detail["flip_rows"]:
            value += "/flip"
        for fmt in sorted(set(detail["formats"])):
            rid = f"{prefix}motion-family-{family}-{fmt}"
            if rid in withdrawn:
                continue
            db.require(rid not in rules, f"ambiguous family reading in {row['id']}")
            field = {"field": "motion", "method": "motion.decode", "format": fmt, "words": [], "value": value,
                     "confidence": {"score": min(item["research_confidence"]["score"], 94), "state": "learning",
                                    "source": "hint", "layout": layout, "evidence_ids": [status["id"]],
                                    "verified_sessions": 0, "last_verified_at": None, "contradictions": 0}}
            rule = {"rule_id": rid, "revision": 1, "game_id": None, "game_build": None, "api": match["apis"][0],
                    "route": match["routes"][0], "engine": "Unreal Engine" if engine == "unreal" else engine,
                    "layout": layout, "match": match, "fields": [field], "history": [], "settings": [],
                    "sources": [origin]}
            db.require(db.implemented_reader(rule, field), f"unsupported motion reading in {row['id']}")
            db.check_rule(rule, {})
            rules[rid] = rule
            status["rules"].append(rid)
        if status["rules"]:
            status.update(state="learning", reason="Engine and format seed the initial motion audit")
        else:
            status.update(state="blocked", reason="No active family reading for this format")
    return rules
