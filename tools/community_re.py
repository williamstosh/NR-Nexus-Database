"""Extract observed game inputs from GreatDanish's RE, RDR2 and Metro adapters."""

from __future__ import annotations

import re

VERSION = 2

_GAMES = {
    **{f"RE{i}DLSS": (f"resident-evil-{i}", f"Resident Evil {i}", "RE Engine") for i in (2, 3, 7)},
    "RE4DLSS": ("resident-evil-4", "Resident Evil 4 (2023)", "RE Engine"),
    "RE6DLSS": ("resident-evil-6", "Resident Evil 6", "MT Framework"),
    "VillageDLSS": ("resident-evil-village", "Resident Evil Village", "RE Engine"),
    "DMC5DLSS": ("devil-may-cry-5", "Devil May Cry 5", "RE Engine"),
    "RDR2FG": ("red-dead-redemption-2", "Red Dead Redemption 2", "RAGE"),
    "MetroExodusRR": ("metro-exodus-enhanced-edition", "Metro Exodus Enhanced Edition", "4A Engine"),
}


class _File:
    """Preserve evidence line numbers while ignoring disabled examples in comments."""

    def __init__(self, src, path):
        self.path = path
        self.raw = src.text(path)
        self.code = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), self.raw, flags=re.S)
        self.constants = {}
        for declaration in re.finditer(r"\bconstexpr\s+(?:uint32_t|int|bool)\s+([^;]+);", self.code):
            for item in declaration[1].split(","):
                m = re.fullmatch(r"\s*(k\w+)\s*=\s*(0x[\da-fA-F]+|-?\d+|true|false)u?\s*", item)
                if m:
                    self.constants[m[1]] = int(m[2] == "true") if m[2] in ("true", "false") else int(m[2], 0)

    def at(self, pattern, *, raw=False, start=0, end=None):
        text = self.raw if raw else self.code
        hit = re.compile(pattern, re.M).search(text, start, end if end is not None else len(text))
        return (self.path, text.count("\n", 0, hit.start()) + 1) if hit else None

    def fnv(self):
        return self.at(r"\bFnv\([^{};]*\)\s*\{[^{}]*\b2166136261u?\s*;[^{}]*"
                       r"\(\s*h\s*\^\s*p\[i\]\s*\)\s*\*\s*16777619u?\s*;")

    def hashes(self, stage):
        kind = {"ps": "pixel", "cs": "compute"}[stage]
        return (self.fnv() and self.at(r"Fnv\((\w+)\.code,\s*\1\.code_size\)") and
                self.at(r"pipeline_subobject_type::" + kind + r"_shader\b"))


def _match(stage, name, *ids):
    hashes = [{"algorithm": "fnv1a32", "hash": f"{value:08x}"} for value in dict.fromkeys(ids)]
    match = {"pass": name, "stage": stage}
    if len(hashes) == 1:
        match["shader"] = hashes[0]
    elif hashes:
        match["shaders"] = hashes
    return match


def _record(game, api, key, reason, match, fields, *files, route="native"):
    game_id, name, engine = _GAMES[game]
    return {
        "id": key, "game_id": game_id, "name": name, "engine": engine, "api": api, "route": route,
        "license": "MIT", "authors": ["GreatDanish"],
        "paths": sorted({f.path for f in files} | {f["path"] for f in fields}),
        "reason": reason, "match": match, "fields": fields,
    }


def _field(role, evidence, value, *, kind="algorithm", score=88, detail=None, **reading):
    path, line = evidence
    field = dict(field=role, path=path, line=line, kind=kind, score=score, value=value, **reading)
    if detail:
        field["detail"] = detail
    return field


def _binding(role, evidence, method, value, *words, view_format=0, **detail):
    # Resource type observations do not constrain the original shader view's DXGI format.
    return _field(role, evidence, value, kind="binding", score=97, method="shader." + method,
                  words=list(words), format=view_format, detail=detail)


def _listing(src, stage, shader):
    suffix = (f"{stage}{shader:08x}.txt", f"{stage}{shader:08x}.asm")
    path = next((p for p in src.files if p.startswith("docs/shaders/") and p.endswith(suffix)), None)
    return _File(src, path) if path else None


def _texture(shader, name):
    if shader:
        m = re.search(rf"\b{name}\s+texture\s+[^\n]*?\bt(\d+)\s+1\b", shader.raw)
        if m:
            return int(m[1]), shader.at(re.escape(m[0]), raw=True)
    return None


def _reflection(shader, block="SceneInfo"):
    if not shader:
        return {}
    section = re.search(rf"\bcbuffer\s+{block}\b(.*?)(?:^[ \t]*(?://|;)?[ \t]*}}|\Z)", shader.raw, re.S | re.M)
    if not section:
        return {}
    members = re.finditer(r"\b(?:row_major\s+)?(?:float|int|uint)[\dx]*\s+(\w+)(?:\[\d+\])?;[^\n]*?Offset:\s*(\d+)",
                          section[1])
    return {m[1]: (int(m[2]), (shader.path, shader.raw.count("\n", 0, section.start(1) + m.start()) + 1))
            for m in members}


def _taa_constants(up, dx11):
    k = up.constants
    if dx11:
        scene = up.at(r"ReadCb\(g\.psCb\[0\]\.buffer,\s*g\.psCb\[0\]\.offset,\s*scene,")
    else:
        scene = (up.at(r"push_descriptors\.dx_register_index\s*==\s*0\s*&&\s*"
                       r"p\.push_descriptors\.dx_register_space\s*==\s*0") and
                 up.at(r"ReadSceneInfo\(dev,\s*s(?:\.graphics)?,\s*scene\)"))
    if not scene:
        return
    axes = []
    for axis, size in (("X", "w"), ("Y", "h")):
        match = re.search(r"float Jitter" + axis + r"\([^)]*\)\s*\{\s*return\s+(-?)scene\["
                          r"(k\w+)(?:\s*\+\s*(\d+))?\]\s*\*\s*" + size + r"\s*\*\s*0\.5f\b", up.code)
        if match and match[2] in k:
            axes.append((match[1] or "+", (k[match[2]] + int(match[3] or 0)) * 4))
    if len(axes) == 2:
        (sx, x), (sy, y) = axes
        offsets = [x] if y == x + 4 else [x, y]
        yield _binding("jitter", up.at(r"float JitterX\("), "cbv", "ndc" + sx + sy, 0, *offsets,
                       units="half-render-extent", overrides="independent axis flips")
    size = up.at(r"scene\[kScreenSize\],\s*sh\s*=\s*scene\[kScreenSize\s*\+\s*1\]")
    if size and "kScreenSize" in k:
        yield _binding("dimensions", size, "cbv", "float2", 0, 4 * k["kScreenSize"], extent="render")
    vp = up.at(r"scene\[kViewProj\s*\+[^]]+\]\s*-\s*scene\[kPrevViewProj\s*\+[^]]+\]")
    if vp and {"kViewProj", "kPrevViewProj"} <= k.keys():
        extra = {}
        if "kNearPlane" in k and up.at(r"scene\[kNearPlane\]"):
            extra["near_offset"] = 4 * k["kNearPlane"]
        if "kViewProjInv" in k and up.at(r"scene\s*\+\s*kViewProjInv\b"):
            extra["inverse_vp_offset"] = 4 * k["kViewProjInv"]
        yield _binding("camera", vp, "cbv", "vp-prev", 0, 4 * k["kViewProj"], 4 * k["kPrevViewProj"],
                       layout="two row-major float4x4 matrices", **extra)
        cut = up.at(r"return diff\s*>\s*1\.0f\s*\|\|\s*!std::isfinite\(diff\)")
        if cut and up.at(r"CameraCut\(scene\)"):
            yield _field("reset", cut, "Compare the upper 3x3 of the current and previous camera transforms",
                         detail={"maximum_absolute_change": 1, "reset_on_nonfinite": True})


def _motion_load(shader, slot):
    """The game read takes priority over the adapter's generic XY conversion."""
    if not shader.at(rf"\bVelocity\s+texture\b.*\bt{slot}\b", raw=True):
        return None
    dxbc = re.search(rf"ld_indexable\(texture2d\).*? (r\d+)\.xy, .*?, t{slot}\.(xy|yz)[xyzw]{{2}}\b", shader.raw)
    if dxbc:
        if re.search(rf"\bmad r\d+\.xy, {dxbc[1]}\.xy\w*, l\(0\.50*, -0\.50*,", shader.raw[dxbc.end():]):
            return dxbc[2], shader.at(re.escape(dxbc[0]), raw=True)
        return None
    handle = re.search(r"(%\d+) = .*?@dx\.op\.createHandle\(i32 57, i8 0, i32 \d+, i32 " + str(slot) + ",", shader.raw)
    if not handle:
        return None
    load = re.search(r"(%\d+) = .*?@dx\.op\.textureLoad\.f32\(i32 66, %dx\.types\.Handle " + handle[1] + ",", shader.raw)
    if not load:
        return None
    lanes = re.findall(r"(%\d+) = extractvalue %dx\.types\.ResRet\.f32 " + load[1] + r", ([0123])\b", shader.raw)
    if len(lanes) != 2 or [index for _, index in lanes] != ["0", "1"]:
        return None
    for (value, _), op in zip(lanes, ("fadd", "fsub")):
        half = re.search(r"(%\d+) = fmul fast float " + value + r", 5\.0+e-01", shader.raw)
        if not half or not shader.at(rf"= {op} fast float %\d+, {half[1]}\b", raw=True):
            return None
    return "xy", shader.at(re.escape(load[0]), raw=True)


def _taa_motion(src, api, up, fix, findings, access, listing):
    k = up.constants
    shader, slot = k["kTaaPs"], k["kTaaMotion"]
    loading = _motion_load(listing, slot) if listing else None
    detail = {}
    snorm = findings.at(r"(?i:\bvelocity\b[^\n,;|]*\brgba16snorm\b|\brgba16snorm\b\s+velocity\b)", raw=True)
    # RE3 reports the identical RE2 shader and slot map in each API but does not ship a second disassembly.
    if not listing and src.project.split("/")[1].startswith("RE3DLSS"):
        same = {("dx11", 0xddfad309): "yz", ("dx12", 0x89b84994): "xy"}.get((api, shader))
        if (same and (k.get("kTaaDepth"), k.get("kTaaColor"), slot) == (1, 2, 4) and
                findings.at(rf"(?i:ps{shader:08x}.*t1 depth.*t2 colour.*t3 history.*t4 velocity)", raw=True)):
            loading = same, access
            detail["shared_layout"] = "Resident Evil 2 on the same API"
    if not loading:
        return _binding("motion", access, "srv", "srv", slot, decoding="requires channel and scale discovery")
    channels, evidence = loading
    detail.update(channels=channels, units="NDC", pixel_scale=["half render width", "negative half render height"])
    value = f"srv.{channels}.ndc+-"
    if (fix.at(r"\*\s*Scale\s*\+\s*Offset") and up.at(r"FixMotion\([^;]*renderW,\s*renderH,\s*rawJx,\s*rawJy\)") and
            up.at(r"rawJx\s*=\s*(?:g_set\.mvFix\s*\?\s*)?-scene\[") and
            up.at(r"rawJy\s*=\s*(?:g_set\.mvFix\s*\?\s*)?scene\[") and
            up.at(r"0\.5f\s*\*\s*w,\s*-0\.5f\s*\*\s*h\}?,\s*\{?jitter(?:Px)?X,\s*jitter(?:Px)?Y")):
        value += ".current"
        detail["conversion"] = "Add the current pixel jitter after scaling"
    if channels == "yz" and fix.at(r"Velocity\[id\]\.xy\s*\*\s*Scale"):
        detail["channel_evidence"] = "Original game load differs from the adapter's generic XY conversion"
    return _binding("motion", evidence, "srv", value, slot,
                    view_format=13 if snorm or "shared_layout" in detail else 0, **detail)


def _taa(src, game, api, main, up):
    dx11 = api == "dx11"
    k = up.constants
    if not (main.hashes("ps") and "kTaaPs" in k and up.at(r"id\s*==\s*kTaaPs\b|case kTaaPs\s*:")):
        return
    fix = _File(src, "src/mvfix.hlsl")
    dlss = _File(src, "src/dlss.cpp")
    findings = _File(src, "docs/FINDINGS.md")
    shader = k["kTaaPs"]
    listing = _listing(src, "ps", shader)
    # Pass-specific captures also name the history texture, which the replacement does not bind.
    capture = re.search(rf"(?im)^.*\bps{shader:08x}\b.*?\bt(\d+)\s+(?:history|PrevHDRImage)\b.*$", findings.raw)
    fields = []
    for role in ("depth", "color", "motion"):
        var = "kTaa" + role.title()
        fetch = (rf"ViewResource\(g\.psSrv\[{var}\]\)" if dx11 else
                 rf"PixelSrv\(dev,\s*s\.graphics,\s*{var}\)")
        access = up.at(rf"resource\s+{role}\s*=\s*{fetch}")
        if not dx11 and not up.at(r"range\.dx_register_space\s*!=\s*0"):
            continue
        if not access or var not in k:
            continue
        value, detail = "srv", {}
        if role == "motion":
            fields.append(_taa_motion(src, api, up, fix, findings, access, listing))
            continue
        if role == "depth" and dlss.at(r"\bNVSDK_NGX_DLSS_Feature_Flags_DepthInverted\b"):
            detail["reversed"] = True
        if capture:
            part = re.search(rf"\bt{k[var]}\b([^,;|]*)", capture[0], re.I)
            fmt = re.search(r"\b(rgba16snorm|rgba16f|r11g11b10f|r32g8x24|r32_typeless|r32)\b", part[1], re.I) if part else None
            if fmt:
                detail["observed_resource"] = fmt[1].lower()
        fields.append(_binding(role, access, "srv", value, k[var], **detail))
    history = _texture(listing, "PrevHDRImage")
    if not history and capture:
        history = int(capture[1]), findings.at(re.escape(capture[0]), raw=True)
    if history and history[0] not in {k.get("kTaa" + r) for r in ("Depth", "Color", "Motion")}:
        fields.append(_binding("history", history[1], "srv", "srv", history[0]))
    previous = up.at(r"resource depth\s*=\s*ViewResource\(g\.lastDsv\)")
    if dx11 and previous and main.at(r"if\s*\(dsv\.handle\)\s*c\.lastDsv\s*=\s*dsv"):
        fields.append(_field("depth", previous, "Resolve the last non-null depth attachment before TAA",
                             detail={"source": "previous-dsv", "same_draw_srv": False}))
    target = up.at(r"resource target\s*=\s*ViewResource\((?:g\.rtv|s\.rtvs)\[0\]\)")
    if target:
        fields.append(_binding("pass", target, "output", "rtv", 0))
    layout = _reflection(listing)
    for field in _taa_constants(up, dx11):
        if field["field"] == "camera":
            for member, label in (("viewProjInvMat", "inverse_vp_offset"), ("cameraNearPlane", "near_offset")):
                if member in layout:
                    field["detail"][label] = layout[member][0]
        fields.append(field)
    yield _record(game, api, "taa", "Game temporal resolve at the scene draw before replacement or upscaling.",
                  _match("ps", "taa", shader), fields, main, up, fix, dlss, findings)


def _fsr_constants(up):
    k = up.constants
    if not (up.at(r"ReadFsrConstants\(dev,\s*s\.compute,\s*cb,") and
            up.at(r"ReadCb0\(dev,\s*st,\s*kCbWords\s*\*\s*4,") and
            up.at(r"push_descriptors\.dx_register_index\s*!=\s*0\s*\|\|\s*p\.push_descriptors\.dx_register_space\s*!=\s*0")):
        return
    render = up.at(r"renderW\s*=\s*cb\[kRenderSize\],\s*renderH\s*=\s*cb\[kRenderSize\s*\+\s*1\]")
    display = up.at(r"outW\s*=\s*cb\[kDisplaySize\],\s*outH\s*=\s*cb\[kDisplaySize\s*\+\s*1\]")
    if render and "kRenderSize" in k:
        detail = {"extent": "render"}
        if display and "kDisplaySize" in k:
            detail["display_offset"] = 4 * k["kDisplaySize"]
        yield _binding("dimensions", render, "cbv", "uint2", 0, 4 * k["kRenderSize"], **detail)
    jitter = up.at(r"jitterX\s*=\s*f\[kJitter\]")
    if jitter and "kJitter" in k and up.at(r"jitterY\s*=\s*f\[kJitter\s*\+\s*1\]"):
        yield _binding("jitter", jitter, "cbv", "pixels++", 0, 4 * k["kJitter"], units="render pixels")
    reset = up.at(r"cb\[kFrameIndex\]\s*==\s*0\s*\|\|\s*cb\[kFrameIndex\]\s*<\s*lastFrameIndex")
    if reset and "kFrameIndex" in k:
        yield _binding("reset", reset, "cbv", "counter", 0, 4 * k["kFrameIndex"], reset_on="zero or decrease")
    near = up.at(r"dv0\s*=\s*f\[kDeviceToViewDepth\]")
    if near and up.at(r"tanHalf\s*=\s*f\[kTanHalfFov\]") and {"kDeviceToViewDepth", "kTanHalfFov"} <= k.keys():
        yield _field("camera", near, "Recover clip distances and vertical FOV from FSR depth and projection constants",
                     detail={"cbv": 0, "device_to_view_offset": 4 * k["kDeviceToViewDepth"],
                             "tan_half_fov_offset": 4 * k["kTanHalfFov"], "reversed": True})
    exposure = up.at(r"preExposure\s*=\s*f\[kPreExposure\]")
    if exposure and "kPreExposure" in k:
        yield _field("color", exposure, "Use positive FSR pre-exposure for the replacement",
                     detail={"cbv": 0, "pre_exposure_offset": 4 * k["kPreExposure"]})


def _fsr_block(listing):
    if not listing or not listing.at(r"\bcbFSR2\s+cbuffer\b.*\bcb0\b", raw=True):
        return
    layout = _reflection(listing, "cbFSR2")
    if "iRenderSize" in layout:
        detail = {"extent": "render"}
        if "iDisplaySize" in layout:
            detail["display_offset"] = layout["iDisplaySize"][0]
        yield _binding("dimensions", layout["iRenderSize"][1], "cbv", "uint2", 0, layout["iRenderSize"][0], **detail)
    if "fJitter" in layout:
        yield _binding("jitter", layout["fJitter"][1], "cbv", "pixels++", 0, layout["fJitter"][0],
                       units="render pixels")
    if "uFrameIndex" in layout:
        yield _binding("reset", layout["uFrameIndex"][1], "cbv", "counter", 0, layout["uFrameIndex"][0],
                       reset_on="zero or decrease")


def _fsr_inputs(src, game, main, findings):
    # Original FSR declarations provide a second point to read translated inputs, before dilation.
    for stage, name in (("reconstruct and dilate", "reconstruct"), ("prepare input", "prepare"), ("RCAS", "rcas")):
        row = re.search(rf"\|\s*\**{stage}\**\s*\|\s*\**cs([a-f0-9]{{8}})", findings.raw, re.I)
        if not row:
            continue
        shader = int(row[1], 16)
        listing = _listing(src, "cs", shader)
        if not listing:
            continue
        fields = list(_fsr_block(listing))
        if name == "reconstruct":
            if motion := _texture(listing, "r_motion_vectors"):
                fields.append(_binding("motion", motion[1], "srv", "srv.xy.uv++", motion[0], channels="xy",
                                       units="UV", direction="current to previous", y="down", jitter_removed=True))
            if depth := _texture(listing, "r_depth"):
                fields.append(_binding("depth", depth[1], "srv", "srv", depth[0], reversed=True,
                                       observed_resource="r32f"))
        elif name == "prepare":
            if color := _texture(listing, "r_input_color_jittered"):
                fields.append(_binding("color", color[1], "srv", "srv", color[0], extent="render"))
        else:
            if color := _texture(listing, "r_rcas_input"):
                fields.append(_binding("color", color[1], "srv", "srv", color[0], extent="display"))
            output = re.search(r"\brw_upscaled_output\s+UAV.*?\bu(\d+)\s+1\b", listing.raw)
            if output:
                fields.append(_binding("pass", listing.at(re.escape(output[0]), raw=True), "output", "uav", int(output[1])))
        if fields:
            match = _match("cs", "fsr2", shader)
            match["phase"] = name
            yield _record(game, "dx12", "fsr2-" + name, "Original FSR resource declarations at the " + stage + " pass.",
                          match, fields, main, findings, listing)


def _fsr(src, game, main, up):
    k = up.constants
    if not (main.hashes("cs") and up.at(r"range\.dx_register_space\s*!=\s*0")):
        return
    findings = _File(src, "docs/FINDINGS.md")
    yield from _fsr_inputs(src, game, main, findings)
    # The translated textures are UAV *outputs*. None is a t-slot at accumulation.
    phases = re.finditer(r"case (k\w+Cs):\s*(?:s->chain\s*=\s*Chain\(\);\s*)?s->chain\.(\w+)\s*="
                         r"\s*ComputeView\(cl->get_device\(\),\s*s->compute,\s*(\d+),\s*(true|false)\)", up.code)
    for phase in phases:
        key, role, index, writer = phase.groups()
        if key not in k or role not in ("color", "depth", "motion", "reactive"):
            continue
        location = (up.path, up.code.count("\n", 0, phase.end()) + 1)
        method = "uav" if writer == "true" else "srv"
        fields = []
        if method == "uav":
            fields.append(_binding("pass", location, "output", "uav", int(index)))
        if role == "reactive":
            fields.append(_field("layers", location, "Reactive mask starts a new same-list FSR input chain",
                                 detail={"view": method, "slot": int(index), "role": "reactivity"}))
        else:
            detail = {"timing": "after dispatch" if method == "uav" else "at dispatch"}
            listing = _listing(src, "cs", k[key])
            fields.extend(_fsr_block(listing))
            if role in ("motion", "depth"):
                source = _texture(listing, "inputVelocity" if role == "motion" else "ReadonlyDepth")
                if source:
                    detail["source_srv"] = source[0]
            if role == "motion" and findings.at(rf"cs{k[key]:08x}.*?velocity\.xy.*?fProjSpaceJitter", raw=True):
                detail.update(channels="xy", units="UV", direction="current to previous", y="down",
                              jitter_removed=True, pixel_scale=["render width", "render height"])
            if role == "depth" and findings.at(rf"cs{k[key]:08x}.*?r32f", raw=True):
                detail.update(reversed=True, observed_resource="r32f")
            fields.append(_binding(role, location, method, method, int(index), **detail))
        match = _match("cs", "fsr2", k[key])
        match["phase"] = role
        yield _record(game, "dx12", "fsr2-" + role, "Collect this stage on the same list before the main view accumulates.",
                      match, fields, main, up, findings)
    if "kAccumulateCs" in k and up.at(r"case kAccumulateCs:") and up.at(r"OnAccumulate\(cl,\s*\*s\)"):
        fields = list(_fsr_constants(up))
        listing = _listing(src, "cs", k["kAccumulateCs"])
        if history := _texture(listing, "r_internal_upscaled_color"):
            fields.append(_binding("history", history[1], "srv", "srv", history[0]))
        target = re.search(r"resource output\s*=\s*ComputeView\(dev,\s*s\.compute,\s*(\d+),\s*true\)", up.code)
        if target:
            fields.append(_binding("pass", up.at(re.escape(target[0])), "output", "uav", int(target[1])))
        if secondary := up.at(r"if\s*\(SecondaryView\(cl,\s*\*s\)\)"):
            fields.append(_field("sr", secondary, "Discard the collected chain for a secondary view before replacement"))
        match = _match("cs", "fsr2", k["kAccumulateCs"])
        match["phase"] = "accumulate"
        yield _record(game, "dx12", "fsr2-accumulate", "Use the original FSR constants for the primary view before RCAS.",
                      match, fields, main, up)


def _scene_fields(listing):
    if depth := _texture(listing, "ReadonlyDepth"):
        yield _binding("depth", depth[1], "srv", "srv", depth[0])
    if not listing or not listing.at(r"\bSceneInfo\s+cbuffer\b.*\bcb0\b", raw=True):
        return
    layout = _reflection(listing)
    if {"viewProjMat", "prevViewProjMat"} <= layout.keys():
        detail = {"layout": "two row-major float4x4 matrices"}
        for key, label in (("viewProjInvMat", "inverse_vp_offset"), ("cameraNearPlane", "near_offset")):
            if key in layout:
                detail[label] = layout[key][0]
        yield _binding("camera", layout["viewProjMat"][1], "cbv", "vp-prev", 0,
                       layout["viewProjMat"][0], layout["prevViewProjMat"][0], **detail)
    if "screenSize" in layout:
        yield _binding("dimensions", layout["screenSize"][1], "cbv", "float2", 0,
                       layout["screenSize"][0], extent="render")
    # SceneInfo shares the TAA projection convention across pixel and compute passes.
    if "projElement" in layout:
        yield _binding("jitter", layout["projElement"][1], "cbv", "ndc-+", 0,
                       layout["projElement"][0] + 8, units="half-render-extent")


def _scene_passes(src, game, api, main, records):
    # Additional game draws can expose depth even when the TAA draw only sees a previous DSV.
    seen = {(r["match"].get("stage"), h["hash"]) for r in records for h in
            r["match"].get("shaders", [r["match"].get("shader")]) if h}
    if not main.at(r"SaveBytecode\([^;]*\bid,\s*d\.code,\s*d\.code_size\)"):
        return
    stages = {stage for stage in ("ps", "cs") if main.hashes(stage)}
    for path in src.files:
        match = re.search(r"^docs/shaders/.*?(ps|cs)([a-f0-9]{8})\.(?:txt|asm)$", path)
        if not match or match[1] not in stages or match.groups() in seen:
            continue
        listing = _File(src, path)
        if not _texture(listing, "ReadonlyDepth"):
            continue
        fields = list(_scene_fields(listing))
        if len(fields) < 2:
            continue
        stage, shader = match.groups()
        seen.add((stage, shader))
        yield _record(game, api, f"scene-{stage}{shader}",
                      "Original scene pass with a named depth texture and its own camera constants.",
                      _match(stage, "scene", int(shader, 16)), fields, main, listing)


def _rt_guides(src, game, main, up):
    k = up.constants
    if not (main.hashes("cs") and k.get("kRayTracing", True) and {"kUpNormal", "kUpBase"} <= k.keys()):
        return
    guide = up.at(r"g_rt\.base\s*=\s*ComputeView\(dev,\s*s\.compute,\s*kUpBase,\s*false\)")
    normal = up.at(r"g_rt\.normal\s*=\s*ComputeView\(dev,\s*s\.compute,\s*kUpNormal,\s*false\)")
    if not (guide and normal):
        return
    for key in ("kRtUpscale", "kRtUpscaleGi"):
        if key not in k or not up.at(rf"\bid\s*==\s*{key}\b"):
            continue
        fields = [_field("layers", guide, "Decode material and normal inputs for ray reconstruction",
                         detail={"base_metallic_srv": k["kUpBase"], "normal_roughness_srv": k["kUpNormal"]})]
        listing = _listing(src, "cs", k[key])
        fields.extend(_scene_fields(listing))
        # Only the native RT upscale dispatch has a predictable b0 here. Path tracing searches for it.
        branch = re.search(r"if\s*\(id == kRtUpscale(?: \|\| id == kRtUpscaleGi)?\)\s*\{", up.code)
        if not listing and branch and "kScreenSizeFloat" in k and "kViewProj" in k:
            start = branch.end()
            end = up.code.find("return false;", start)
            camera = up.at(r"ReadCb0\(dev,\s*s\.compute,\s*kSceneInfoBytes,\s*g_rt\.scene,", start=start, end=end)
            size = up.at(r"g_rt\.scene\[kScreenSizeFloat\]", start=start, end=end)
            if camera and up.at(r"vp\s*=\s*scene\s*\+\s*kViewProj\b"):
                fields.append(_binding("camera", camera, "cbv", "vp", 0, 4 * k["kViewProj"], layout="row-major float4x4"))
            if size:
                fields.append(_binding("dimensions", size, "cbv", "float2", 0, 4 * k["kScreenSizeFloat"], extent="render"))
        yield _record(game, "dx12", "rt-upscale-gi" if key.endswith("Gi") else "rt-upscale",
                      "Original ray-tracing resolve supplies material guides when active.",
                      _match("cs", "rt-upscale", k[key]), fields, main, up)
    search = up.at(r"if\s*\(!LooksLikeSceneInfo\(f,\s*w,\s*h\)\)")
    if search and up.at(r"CheckSceneInfo\(cl,") and "kScreenSizeFloat" in k:
        yield _record(game, "dx12", "camera-search", "Fallback when a fixed camera block is unavailable.",
                      {"pass": "scene-info-search"},
                      [_field("camera", search, "Validate candidate buffers against render dimensions and camera geometry",
                              detail={"size_offset": 4 * k["kScreenSizeFloat"], "reject_mirrored_views": True})], up)


def _hud(game, main, up):
    evidence = up.at(r"FrameGenHudlessDrawn\(cl\)")
    if not (main.hashes("ps") and evidence and up.at(r"DrawHudless\(cl,") and up.at(r"FrameGenHudlessTarget\(")):
        return
    ids = [value for key, value in up.constants.items()
           if key in ("kOutputPs", "kOutputPsSdr", "kOutputPsHdr", "kFinalPs")
           and up.at(rf"(?:id\s*==|PipelinePs\(s->pipe\)\s*!=)\s*{key}\b")]
    if ids:
        yield _record(game, "dx12", "output-replay", "The final game shader sees the composited picture.",
                      _match("ps", "output", *ids),
                      [_field("hudless", evidence, "Replay the final draw using the scene saved before the HUD",
                              detail={"requires": ["pre-HUD copy", "game draw state", "separate target"]})], main, up)


def _ngx_fields(file, start, end, replacement):
    # Restrict evidence to one evaluation callback, excluding creation parameters and debug resource dumps.
    def read(name):
        fn = r"(?:Res|F|U)\(gp" if replacement else r"Get\(p"
        return file.at(fn + r",\s*NVSDK_NGX_Parameter_" + name + r"\b", start=start, end=end)

    for role, keys in (
        ("depth", ["Depth"]), ("motion", ["MotionVectors"]), ("reset", ["Reset"]),
        ("jitter", ["Jitter_Offset_X", "Jitter_Offset_Y"]),
        ("dimensions", ["DLSS_Render_Subrect_Dimensions_Width", "DLSS_Render_Subrect_Dimensions_Height"]),
        ("color", ["Color"]), ("sr", ["Output"]),
    ):
        locations = [read(key) for key in keys]
        if not all(locations):
            continue
        detail = {"parameters": keys}
        if role == "dimensions" and read("Width") and read("Height"):
            detail["fallback"] = ["Width", "Height"]
        if role == "reset" and replacement and file.at(r"InReset\s*=\s*\(g_reset\s*\|\|"):
            detail["also_reset_on"] = "replacement history invalidation"
        yield _field(role, locations[0], "NGX " + " and ".join(keys), kind="binding", score=96, detail=detail)
    scales = read("MV_Scale_X")
    if scales and read("MV_Scale_Y"):
        if replacement:
            yield _field("motion", scales, "Forward the native motion scale to ray reconstruction",
                         detail={"parameters": ["MV_Scale_X", "MV_Scale_Y"]})
        else:
            yield _field("motion", scales, "Motion scale is observed separately from the frame generation callback",
                         kind="hint", score=80, detail={"parameters": ["MV_Scale_X", "MV_Scale_Y"]})
    if replacement and (exposure := read("DLSS_Pre_Exposure")) and read("DLSS_Exposure_Scale"):
        yield _field("color", exposure, "Preserve pre-exposure and exposure scale for replacement",
                     detail={"parameters": ["DLSS_Pre_Exposure", "DLSS_Exposure_Scale"]})
    if not replacement:
        probe = file.at(r"(?:ResShape|VkRes)\(p,\s*NVSDK_NGX_Parameter_Color\)", start=start, end=end)
        if probe:
            yield _field("color", probe, "The diagnostic probe describes the color resource without passing it to FG",
                         kind="hint", score=75)


def _metro(src, game, main):
    ngx = _File(src, "src/ngx.cpp")
    rr = _File(src, "src/rr.cpp")
    rt = _File(src, "src/rt.cpp")
    if ngx.at(r"id\s*==\s*NVSDK_NGX_Feature_SuperSampling") and ngx.at(r"rr::Evaluate\(cl,\s*p\)"):
        yield _record(game, "dx12", "ngx-rr", "Use the game's original evaluation inputs for optional ray reconstruction.",
                      {"pass": "dlss-sr", "protocol": "ngx", "fallback": "native SR"},
                      list(_ngx_fields(rr, 0, len(rr.code), True)), ngx, rr)
    if not (main.hashes("cs") and rt.at(r"range\.dx_register_space\s*!=\s*0")):
        return
    for name, origin in (("gi-prep", "kFromPrep"), ("rt-composite", "kFromComposite")):
        ids = re.search(r'\{\{([^{}]+)\},\s*"' + name + r'",', rt.code)
        guide = re.search(r"GuideSource\s+" + origin + r'\s*=\s*\{\s*' + r'"t(\d+)",\s*' * 4 + r"(\d+)\s*\}", rt.code)
        if not (ids and guide and rt.at(r"RunGuides\(cl,\s*st,\s*m,\s*" + origin + r"\)")):
            continue
        hashes = [int(v, 16) for v in re.findall(r"\b0x[\da-fA-F]{1,8}\b", ids[1])]
        if not hashes:
            continue
        albedo, normal, gloss, depth, reg = map(int, guide.groups())
        path = rt.at(re.escape(guide[0]))
        fields = [_binding("depth", path, "srv", "srv", depth),
                  _field("layers", path, "Build material and normal guides from the game G-buffer",
                         detail={"albedo_srv": albedo, "normal_srv": normal, "gloss_f0_srv": gloss})]
        camera = re.search(r"ReadCb\(dev,\s*st,\s*(\d+),\s*src\.cameraReg\s*\*\s*16,\s*c,\s*40\)", rt.code)
        if camera and rt.at(r"P\s*=\s*c\s*\+\s*24\b"):
            # ReadCb indexes the bound root parameters, not the shader's b-registers.
            fields.append(_field("camera", rt.at(re.escape(camera[0])), "Validate projection and transpose camera rows",
                                 detail={"root_parameter": int(camera[1]), "world_to_view_offset": reg * 16,
                                         "inverse_rotation_offset": (reg + 3) * 16, "projection_offset": (reg + 6) * 16,
                                         "jitter_offsets": [(reg + 6) * 16 + 8, (reg + 7) * 16 + 8]}))
        reason = ("Read GI preparation when the composite permutation has not been observed recently."
                  if name == "gi-prep" else "Use the recognized RT composite before the replacement evaluates.")
        yield _record(game, "dx12", name, reason, _match("cs", name, *hashes), fields, main, rt)


def _rdr(src, game):
    ngx = _File(src, "src/ngx.cpp")
    fg = _File(src, "src/framegen.cpp")
    vk = _File(src, "src/vkprobe.cpp")
    for api, callback, submit, condition in (
        ("dx12", "D_Evaluate", "FrameGenOnDlss", r"feature\s*==\s*NVSDK_NGX_Feature_SuperSampling"),
        ("vulkan", "D_VkEvaluate", "VkFgOnDlss", r"FromGame\(_ReturnAddress\(\)\)"),
    ):
        begin = ngx.code.find(" " + callback + "(")
        end = ngx.code.find("rd::" + submit + "(", begin)
        if begin < 0 or end < 0 or not ngx.at(condition, start=begin, end=end):
            continue
        if not ngx.at(r"NVSDK_NGX_SUCCEED\(r\)", start=begin, end=end):
            continue
        match = {"pass": "dlss-sr", "protocol": "ngx", "timing": "after successful evaluation",
                 "scope": "tracked super sampling feature" if api == "dx12" else "game caller"}
        yield _record(game, api, api + "-ngx", "Use native evaluation parameters on the game's command list or buffer.",
                      match, list(_ngx_fields(ngx, begin, end, False)), ngx)
    k = fg.constants
    if {"kRot", "kProj", "kPos"} <= k.keys() and fg.at(r"d\[kProj\s*\+\s*8\]\s*-\s*cx") and fg.at(r"FindCamera\(jx,"):
        detail = {"rotation_offset": 4 * k["kRot"], "projection_offset": 4 * k["kProj"],
                  "position_offset": 4 * k["kPos"], "projection_jitter_offset": 4 * (k["kProj"] + 8)}
        camera = fg.at(r"CameraLayout\(cam\.d\)")
        if camera and fg.hashes("cs") and "kCameraPass" in k and fg.at(r"Fnv\(s\.code,\s*s\.code_size\)\s*==\s*kCameraPass"):
            yield _record(game, "dx12", "dx12-camera", "The compute pass narrows the search to bound camera candidates.",
                          _match("cs", "camera", k["kCameraPass"]),
                          [_field("camera", camera, "Match a readable CBV to native evaluation jitter", detail=detail)], fg)
        if block := vk.at(r"rd::IsCameraBlock\("):
            yield _record(game, "vulkan", "vulkan-camera", "Mapped camera candidates are matched against native jitter.",
                          {"pass": "camera"}, [_field("camera", block, "Check the camera layout in accessible buffers",
                                                     detail=detail)], fg, vk)
    copy = fg.at(r"HudCopyTarget\(cl,\s*target\)")
    if fg.hashes("ps") and copy and "kHudCopyPs" in k and fg.at(r"h\s*==\s*kHudCopyPs"):
        fields = [_field("hudless", copy, "Copy the draw result before UI and match it to the submitted frame",
                         detail={"sdr": "direct copy", "hdr": "requires final encode"})]
        if slot := fg.at(r"if\s*\(count\s*&&\s*rtvs\[0\]\.handle\)\s*rt\s*="):
            fields.append(_binding("pass", slot, "output", "rtv", 0))
        yield _record(game, "dx12", "dx12-hud-copy", "Capture the scene before UI draws into this target.",
                      _match("ps", "hud-copy", k["kHudCopyPs"]), fields, fg)
    encode = re.search(r"range\.dx_register_index\s*>\s*(\d+)\s*\|\|\s*range\.dx_register_index\s*\+\s*range\.count\s*<=\s*\1", fg.code)
    if encode and fg.hashes("ps") and "kEncodePs" in k and fg.at(r"h\s*==\s*kEncodePs"):
        yield _record(game, "dx12", "dx12-encode", "HDR HUD separation also depends on the final encode state.",
                      _match("ps", "encode", k["kEncodePs"]),
                      [_field("hudless", fg.at(re.escape(encode[0])), "Re-encode the saved scene when no game LUT is active",
                              detail={"cbv": int(encode[1]), "space": 0, "lut_flag_offset": 64})], fg)
    ended = vk.at(r"rd::VkFgOnHudless\(cl->get_native\(\),\s*view\)")
    if vk.hashes("ps") and "kScenePs" in vk.constants and vk.at(r"h\s*==\s*kScenePs") and ended:
        yield _record(game, "vulkan", "vulkan-hud-copy", "The scene attachment becomes accessible outside the render pass.",
                      _match("ps", "hud-copy", vk.constants["kScenePs"]),
                      [_field("hudless", ended, "Associate attachment zero with the scene draw and wait for pass end",
                              detail={"attachment": 0, "scope": "same command buffer"})], vk)


def _re6(src, game, main):
    obj = _File(src, "src/objects.inl")
    step = _File(src, "src/roundtrip.inl")
    helper = _File(src, "src/helper.cpp")
    jitter = _File(src, "src/jitter.inl")
    if not main.at(r"device_api::d3d9\b"):
        return
    # D3D9 shaders provide the same coordinates before and after device upgrade.
    ctab = obj.at(r'c\.set\s*==\s*2\s*&&\s*c\.cnt\s*>=\s*4\s*&&\s*c\.name\s*==\s*"fViewProj"')
    slot = re.search(r"dev->GetTexture\((\d+),\s*&bt\)", obj.code)
    tonemap = (main.fnv() and obj.at(r"Fnv\(code\.data\(\),\s*size\)\s*==\s*kTonemapPs") and
               obj.at(r"if\s*\(g_psTonemap\s*&&\s*!g_pastTonemap\)") and obj.at(r"NativeRoundTrip\(dev\)"))
    for api in ("dx9", "dx9ex"):
        if api == "dx9ex" and not main.at(r"version\s*=\s*0x9100"):
            continue
        if tonemap and slot and "kTonemapPs" in step.constants:
            match = _match("ps", "tonemap", step.constants["kTonemapPs"])
            color = _binding("color", obj.at(re.escape(slot[0])), "srv", "srv", int(slot[1]), timing="before tonemap")
            yield _record(game, api, api + "-tonemap", "The first tone mapping draw identifies the scene input.",
                          match, [color], main, obj, step)
        if ctab and obj.at(r"ParseCtab\(code,\s*cs\)") and obj.at(r"LooksLikeViewProj\(vp\)"):
            camera = _field("camera", ctab, "fViewProj", kind="binding", score=97, method="shader.ctab",
                            detail={"register_set": "float4", "minimum_registers": 4, "layout": "row-major",
                                    "selection": "first valid scene transform"})
            yield _record(game, api, api + "-camera", "Find the named vertex constant in each shader's own table.",
                          {"pass": "scene", "stage": "vs", "ctab": "fViewProj"}, [camera], main, obj)
    if not (step.at(r"IDirect3DDevice9Ex\*") and helper.at(r"D3D11CreateDevice\(")):
        return
    fields = []
    prepass = obj.at(r"g_depthTexFrame\s*=\s*g_rt0Info->tex")
    if prepass and helper.at(r"1\.0\s*/\s*65025\.0") and obj.at(r"g_rt0Info->w\s*==\s*g_bbWidth"):
        fields.append(_field("depth", prepass, "Decode the first full-size color target before tone mapping",
                             detail={"encoding": "packed RGB", "divisors": [1, 255, 65025], "reversed": False}))
    if (vp := helper.at(r"prevNdc\s*-\s*curNdc")) and helper.at(r"\binvJitteredVp\b"):
        fields.append(_field("motion", vp, "Reproject decoded depth with unjittered current and previous transforms",
                             detail={"units": "render pixels", "source": "camera reconstruction"}))
    if active := obj.at(r"!g_objMotionOn\s*\|\|\s*!zwrite"):
        fields.append(_field("motion", active, "Optional object replay needs world or skinning history and depth writes"))
    if "kJitterPhases" in jitter.constants and jitter.at(r"Halton\(i,\s*2\)") and jitter.at(r"Halton\(i,\s*3\)"):
        fields.append(_field("jitter", jitter.at(r"Halton\(i,\s*2\)"), "Generate and apply projection offsets",
                             detail={"bases": [2, 3], "phases": jitter.constants["kJitterPhases"]}))
    if (reset := step.at(r"p\.reset\s*=.*g_lastSentMode\s*\|\|\s*cut")) and helper.at(r"!ctl->havePrev"):
        fields.append(_field("reset", reset, "Invalidate history on a mode change, a camera cut or missing prior transform"))
    yield _record(game, "dx9ex", "shared-helper", "The optional shared-texture path sends the scene to a D3D11 helper.",
                  {"pass": "pre-tonemap", "destination": "dx11"}, fields, main, obj, step, helper, jitter, route="bridge")


def extract(src) -> list[dict]:
    owner, _, repo = src.project.partition("/")
    game = repo.removesuffix("-DX11")
    if owner != "GreatDanish1026" or game not in _GAMES or (game != repo and game not in ("RE2DLSS", "RE3DLSS", "RE7DLSS")):
        raise ValueError(f"Unsupported community project {src.project}")
    license_text = src.text("LICENSE")
    if not re.search(r"^MIT License\b", license_text) or not re.search(r"Copyright \(c\) \d{4} GreatDanish\b", license_text):
        raise ValueError(f"{src.project}: review license and author attribution")
    if game == "RDR2FG":
        return list(_rdr(src, game))
    main = _File(src, "src/main.cpp")
    if game == "RE6DLSS":
        return list(_re6(src, game, main))
    if game == "MetroExodusRR":
        return list(_metro(src, game, main))
    up = _File(src, "src/upscaler.cpp")
    api = "dx11" if game != repo else "dx12"
    records = list(_fsr(src, game, main, up) if game == "RE4DLSS" else _taa(src, game, api, main, up))
    if api == "dx12":
        records.extend(_rt_guides(src, game, main, up))
        records.extend(_hud(game, main, up))
    records.extend(_scene_passes(src, game, api, main, records))
    if not records:
        records.append(_record(game, api, "unresolved", "The adapter has no recognized active game shader in this revision.",
                               {}, [], main, up))
    return records
