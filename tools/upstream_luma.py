# SPDX-License-Identifier: LicenseRef-Luma-NonCommercial
# Adapted from Luma Framework, Copyright (c) 2024+ Filippo Tarpini.
# Source, changes and conditions: THIRD_PARTY_NOTICES.md, sources/luma-license.md.
"""Port the UE4 TAA resource-role check to offline Nexus observations."""

import argparse
import re
from pathlib import Path
from struct import pack, unpack

import catalog as db
from upstream_extractors import compact, expect, one

MAIN = "Source/Games/Unreal Engine/main.cpp"
DETECT = "Source/Games/Unreal Engine/includes/shader_detect.hpp"
PROBE = "ue4-sm5-native-gaussian5/1"
FORMATS = {"R11G11B10_FLOAT": 26, "R16G16B16A16_FLOAT": 10, "R32_FLOAT_X8X24_TYPELESS": 21,
           "D32_FLOAT_S8X24_UINT": 20, "R24G8_TYPELESS": 44, "R32G8X24_TYPELESS": 19,
           "D24_UNORM_S8_UINT": 45, "D16_UNORM": 55, "R16G16_UNORM": 35, "R16G16B16A16_UNORM": 11}


def extract(files):
    text = compact(files[MAIN])
    expect(text, "IsUE4TAACandidate(code,size,shader_hash,taa_shader_info)&&FindShaderInfo(code,size,taa_shader_info)")
    detect = compact(files[DETECT])
    expect(detect, "boolIsUE4TAACandidate(", "boolFindShaderInfo(")
    section = one(r"if\(is_taa_candidate&&!taa_shader_info\.found_all\)\{(.*?)is_taa=true;", text, "UE4 SRVs")[1]
    expect(section, "CSGetShaderResources(0,ARRAYSIZE(shader_resources),&shader_resources[0])",
           "PSGetShaderResources(0,ARRAYSIZE(shader_resources),&shader_resources[0])",
           "if(res_type!=D3D11_RESOURCE_DIMENSION_TEXTURE2D)continue;",
           "if(std::fabs(output_aspect_ratio-swapchain_aspect_ratio)>FLT_EPSILON)continue;",
           "if(desc.Width<device_data.render_resolution.x||desc.Height<device_data.render_resolution.y)continue;")
    count = int(one(r"shader_resources\[(\d+)\];if\(is_compute_shader\)", section, "SRV count")[1])
    groups = {}
    for cases, role, register in re.findall(
            r"((?:caseDXGI_FORMAT_\w+:)+)(\w+)_texture_count\+\+;if\(taa_shader_info\.(\w+)_texture_register"
            r"==-1\)taa_shader_info\.\3_texture_register=\(uint32_t\)i;break;", section):
        names = re.findall(r"caseDXGI_FORMAT_(\w+):", cases)
        db.require(names and all(name in FORMATS for name in names)
                   and register == ("source" if role == "color" else role), "review changed Luma resource classification")
        groups[role] = [FORMATS[name] for name in names]
    thresholds = one(r"if\(color_texture_count>=(\d+)&&depth_texture_count>=(\d+)"
                     r"&&velocity_texture_count>=(\d+)\)\{", section, "role requirements")
    db.require(set(groups) == {"color", "depth", "velocity"} and 0 < count <= 128, "incomplete Luma roles")
    return {"classification": "algorithm", "scope": "ue4-dx11-taa-candidate", "stages": ["cs", "ps"],
            "slots": count, "storage_formats": groups, "minimum": dict(zip(("color", "depth", "velocity"),
                                                                         map(int, thresholds.groups())))}


def roles(policy, stage, render, views):
    """Use full 2D allocations, not crop dimensions. The caller must already have identified a TAA candidate."""
    db.require(stage in policy["stages"] and len(render) == 2 and all(0 < n <= 16384 for n in render),
               "unknown stage or render extent")
    found = {key: [] for key in policy["minimum"]}
    ratio = lambda x, y: unpack("f", pack("f", x / y))[0]
    for slot, view in enumerate(views[:policy["slots"]]):
        if not view or view["dimension"] != "2d":
            continue
        w, h = view["extent"]
        if w < render[0] or h < render[1] or abs(ratio(w, h) - ratio(*render)) > 2 ** -23:
            continue
        for key, formats in policy["storage_formats"].items():
            if view["storage_format"] in formats:
                found[key].append(slot)
    db.require(all(len(found[key]) >= n for key, n in policy["minimum"].items()), "insufficient UE4 TAA resources")
    return {key: slots[0] for key, slots in found.items()}


def observe(rule_file, reports, game, build):
    """Reduce the Nexus analyzer's sealed replay output to public, non-identifying fields."""
    db.safe_id(game)
    db.require(re.fullmatch("[0-9]+", build), "invalid game build")
    frozen = db.read_json(rule_file)
    db.require(frozen["schema"] == "scene-feed-rules/1" and len(frozen["rules"]) == 1, "need one frozen profile")
    match = frozen["rules"][0]["match"]
    db.require(match["profile"] == PROBE and match["api"] == "d3d11" and match["output_binding"] == "cs.uav.0",
               "unsupported Nexus capture profile")
    shader = match["color"]["shader"].lower()
    db.require(re.fullmatch("0x[0-9a-f]{8}", shader), "invalid CRC32")
    # The Nexus Gaussian profile checks t0, t4 and u0 too, even though it does not retain their pixels.
    formats = [2, 10, 21, 11, 22, 10]
    storage = [2, 10, 19, 11, 19, 10]
    for role, slot in (("color", 1), ("depth", 2), ("motion", 3), ("history", 5)):
        bound = match[role]
        db.require(bound["binding"] == f"cs.srv.{slot}" and bound["format"] == formats[slot]
                   and bound["storage_format"] == storage[slot] and bound["shader"].lower() == shader
                   and bound["shader_bytes"] == match["color"]["shader_bytes"] and bound["mip"] == 0
                   and bound["extent"] == match["render_size"], "incompatible frozen binding")
    samples, sessions = [], set()
    for path in reports:
        report = db.read_json(path)
        db.require(report["schema"] == "scene-feed-analysis/1" and report["mode"] == "replay"
                   and report["status"] == "pass" and not report["issues"] and len(report["motion"]) == 1,
                   "not an accepted replay")
        motion = report["motion"][0]
        db.require(motion["match"] == match and motion["independent"] and motion["status"] == "pass",
                   "different frozen profile or non-independent sample")
        rows = report["temporal_passes"]
        frames = report["frames"]
        session = frames[0]["session"]
        db.require(session not in sessions and session != "unknown" and len(rows) == len(frames) > 1,
                   "duplicate or incomplete replay")
        sessions.add(session)
        for i, (row, frame) in enumerate(zip(rows, frames)):
            db.require(row["frame"] == frame["frame"] and frame["session"] == session
                       and row["profile"] == PROBE and row["shader"] == shader
                       and row["rendered_size"] == row["output_size"] == match["render_size"]
                       and row["motion_sources"]["reversed"] is True,
                       "mismatched frame evidence")
            if i:
                db.require(row["status"] == "read_only_match" and row["history_from_frame"] == rows[i-1]["frame"]
                           and row["frame"] == rows[i-1]["frame"] + 1, "broken history chain")
        samples.append(dict(frames=len(rows), history_pairs=len(rows)-1, camera_pairs=motion["pairs_measured"],
                            camera_wins=motion["wins"], game_pixels=sum(r["motion_sources"]["game_pixels"] for r in rows)))
    db.require(samples, "missing replay")
    return dict(game_id=game, build=build, profile=PROBE, stage="cs", crc32=shader[2:],
                byte_length=match["color"]["shader_bytes"], render=match["render_size"], srv_formats=formats,
                storage_formats=storage, uav_formats=[10], history=5, holdouts=samples)


def reading(policy, observation):
    """Qualified slots only. The exposure and stencil formats come from the audited Nexus profile."""
    obs = observation
    db.require(obs["profile"] == PROBE and obs["holdouts"] and all(
        row["history_pairs"] == row["frames"] - 1 > 0 for row in obs["holdouts"]), "missing profile or history")
    views = [dict(dimension="2d", extent=[1, 1] if i == 0 else obs["render"], storage_format=fmt)
             for i, fmt in enumerate(obs["storage_formats"])]
    selected = roles(policy, obs["stage"], obs["render"], views)
    db.require(selected == {"color": 1, "depth": 2, "velocity": 3} and obs["history"] == 5,
               "Luma and Nexus roles disagree")
    return selected


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rules", type=Path, required=True)
    parser.add_argument("--report", type=Path, action="append", required=True)
    parser.add_argument("--game", required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = observe(args.rules, args.report, args.game, args.build)
    db.require(not args.out.exists(), "use a new output file")
    db.write_atomic(args.out, db.canonical(data))
