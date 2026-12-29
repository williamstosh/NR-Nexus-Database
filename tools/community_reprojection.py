"""Source-backed temporal inputs of MHW, Skyrim and ReShade add-ons.

Only describes public interfaces, resource roles and coordinates. Never load a
plugin, evaluate upstream source, or translate an internal shader into a game
shader signature. License identifiers describe the sources of the facts.
"""
from __future__ import annotations

import re

VERSION = 1

MHW = {"game_id": "monster-hunter-world", "name": "Monster Hunter: World", "engine": "MT Framework"}
SKYRIM = {"game_id": "skyrim-special-edition", "name": "The Elder Scrolls V: Skyrim Special Edition"}


class Repo:
    """Resolve evidence to the live line and register only read source inputs."""

    def __init__(self, source, license_id):
        self.source = source
        self.license = license_id
        self.text = {}
        self.at("LICENSE", {
            "BSD-2-Clause": r"BSD 2-Clause License",
            "MIT": r"MIT License",
        }.get(license_id, r"GNU GENERAL PUBLIC LICENSE\s+Version 3"))

    def read(self, path):
        if path not in self.text:
            if path not in self.source.files:
                raise ValueError(f"{self.source.project}: missing source {path}")
            text = self.source.text(path)
            # Preserve line coordinates and quoted names. Commented-out
            # bindings and examples are not live declarations.
            if path.endswith((".rs", ".cpp", ".h", ".hpp", ".inc", ".fx", ".hlsl")):
                text = re.sub(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*[\s\S]*?\*/',
                              lambda m: m[0] if m[0].startswith('"') else "\n" * m[0].count("\n"), text)
            self.text[path] = text
        return self.text[path]

    def at(self, path, pattern, after=None, before=None):
        text = self.read(path)
        start = self.at(path, after)[1].end() if after else 0
        end = self.at(path, before, after)[1].start() if before else len(text)
        match = re.compile(pattern, re.M).search(text, start, end)
        if not match:
            raise ValueError(f"{self.source.project}:{path} missing {pattern!r} after {after!r}")
        return text.count("\n", 0, match.start()) + 1, match

    def number(self, path, name):
        _, m = self.at(path, rf"\b{re.escape(name)}\b[^=\n]*=\s*(0x[\da-fA-F]+|\d+)\b")
        return int(m[1], 0)

    def field(self, field, kind, score, value, path, pattern, *, after=None, before=None, **extra):
        line, _ = self.at(path, pattern, after, before)
        return dict(field=field, kind=kind, score=score, value=value, path=path, line=line, **extra)

    def record(self, key, game, api, reason, match, fields, *paths, route="native"):
        paths = list(dict.fromkeys([*paths, *(item["path"] for item in fields)]))
        for path in paths:
            self.read(path)
        return {"id": key, "game_id": None, "engine": None, **game, "api": api, "route": route,
                "license": self.license, "reason": reason, "match": match, "paths": paths, "fields": fields}


def _mhw_dlss(src):
    r = Repo(src, "GPL-3.0-only")
    r.at("Cargo.toml", r'license\s*=\s*"GPL-3.0-only"')
    base = "crates/render/src/"
    taa, ps, classify = (base + f for f in ("taa.rs", "sys/pass.rs", "recognise.rs"))
    hooks, names, mv, depth = (base + f for f in ("sys/list_hooks.rs", "names.rs", "mvpack.rs", "depth.rs"))
    game = dict(MHW, executables=[r.at("crates/engine/README.md", r"MonsterHunterWorld\.exe")[1][0]])
    r.at(ps, r"ID3D12GraphicsCommandList")
    r.at(hooks, r"PassKind::TemporalAa, reflection")
    r.at(ps, r"packed_motion\.format != names::R32_UINT && packed_motion\.format != names::R32_TYPELESS")
    group = r.number(taa, "GROUP")
    fields = []
    # Registers and descriptor-table offsets are distinct fallbacks. Name
    # reflection and the root layout win when present. No stable shader hash.
    for label, role, kind in (("COLOUR", "color", "Srv"), ("MOTION", "motion", "Srv"), ("OUTPUT", "pass", "Uav")):
        pattern = (rf'pub const {label}:\s*Input\s*=\s*Input\s*\{{\s*kind:\s*InputKind::(\w+),\s*'
                   r'name:\s*"(\w+)",\s*register:\s*(\d+),\s*offset:\s*(\d+)')
        _, entry = r.at(taa, pattern)
        r.at(ps, rf"taa::{label},\s*ViewKind::{kind}\)")
        detail = dict(resource_class=entry[1], register_fallback=int(entry[3]), table_offset_fallback=int(entry[4]))
        if role == "motion":
            detail["resource_formats"] = [r.number(names, key) for key in ("R32_UINT", "R32_TYPELESS")]
        fields.append(r.field(role, "binding", 97, entry[2], taa, pattern, detail=detail))
    r.at(mv, r"Vec2::new\(-\(render\.w as f32\) / 2\.0, render\.h as f32 / 2\.0\)")
    r.at(mv, r"YMask::Full => 0xFFFF")
    r.at(mv, r"y_mask:\s*YMask::Full")
    r.at(mv, r"YMask::DropFlagBit => 0xFFFE")
    r.at(mv, r"f16tof32\(packed >> 16\), f16tof32\(packed & YMask\)")
    r.at(depth, r"of_size\(render\)")
    r.at(depth, r"of_size\(output\)")
    r.at(ps, r"\.pick\(frame, render, output\.size, alive::is_alive\)")
    r.at(taa, r"groups\[1\]\.saturating_mul\(GROUP\)\.min\(output\.h\)")
    r.at(ps, r"taa::camera_register\(reflection\)")
    camera = r.at(taa, r'CAMERA_BUFFER:\s*&str\s*=\s*"(\w+)"')[1][1]
    fields += [
        r.field("motion", "algorithm", 90, "R32 packed binary16 to render pixels", mv, r"float2 ndc = float2",
                detail={"x_bits": [16, 31], "y_bits": [0, 15], "y_mask_default": 65535,
                        "y_mask_optional": 65534, "ndc_to_pixels": ["-width/2", "+height/2"],
                        "output_format": "R16G16_FLOAT"}),
        r.field("dimensions", "algorithm", 91, "Dispatch coverage clamped to output", taa,
                r"groups\[0\]\.saturating_mul\(GROUP\)\.min\(output\.w\)", detail={"group": [group, group]}),
        r.field("depth", "algorithm", 86, "Most recently bound live DSV at render then output size", depth,
                r"found\.sort_by", detail={"exclude": "tDepthMap is a dummy", "order": ["render", "output"]}),
        r.field("camera", "binding", 96, camera, taa, r"const CAMERA_BUFFER:",
                detail={"register_fallback": r.number(taa, "CAMERA_REGISTER"), "class": "cbv"}),
    ]
    for role, value in (("history", "tBlendMap"), ("pass", "rwOutput")):
        r.at(classify, rf'\([TU], "{value}"\)', r"Stage::Compute =>")
        if role == "history":
            fields.append(r.field(role, "binding", 96, value, classify, rf'\(T, "{value}"\)', after=r"Stage::Compute =>"))
    yield r.record("taa", game, "dx12", "DXBC reflection identifies the native temporal resolve. Packed velocity needs a decoder.",
                   {"pass": "taa", "stage": "cs", "technique": "CSTemporalAA2",
                    "bindings": {"srv_names": ["tBaseMap", "tBlendMap", "tDepthMap"], "uav_names": ["rwOutput"]}},
                   fields, classify, hooks, ps, names, "crates/engine/README.md")
    r.at(hooks, r"PassKind::TemporalUpsample")
    # The misspelling is the actual reflected name, independent of TAA.
    upsample = r.at(classify, r'binds_all\(&\[\(T, "(\w+)"\), \(T, "(\w+)"\), \(U, "(\w+)"\)\]\)')[1]
    yield r.record("temporal-upsample", game, "dx12",
                   "Recognized alternate dispatch. The TAA input handler is not called for temporal upsampling.",
                   {"pass": "taau", "stage": "cs", "technique": "CSTemporalUpsample"},
                   [r.field(role, "hint", 80, value, classify, re.escape(value), after=r"Stage::Compute =>")
                    for role, value in zip(("color", "history", "pass"), upsample.groups())], hooks)

    detect, consumer = base + "hudless/detect.rs", base + "sys/hudless.rs"
    r.at(consumer, r"detector\.encode\(")
    r.at(consumer, r"detector\.draw\(")
    formats = r.at(detect, r"SCENE_FORMATS:[^=]*=\s*\[([\d,\s]+)\]")[1]
    for mode, technique in (("sdr", "CopyToBackBuffer"), ("pq", "CopyToBackBufferPq")):
        name = r.at(classify, rf'PassKind::{technique}\s*=>\s*"(\w+)"')[1][1]
        yield r.record("hudless-" + mode, game, "dx12", "A learned GUI draw boundary precedes the backbuffer encode.",
                       {"pass": "output-encode", "stage": "ps", "technique": name,
                        "rtv0_equals" if mode == "pq" else "rtv0_excludes": r.number(classify, "HDR_BACKBUFFER")},
                       [r.field("hudless", "algorithm", 87, "Before first draw of learned GUI target binding",
                                detect, r"pub fn draw\(", detail={"stable_frames": r.number(detect, "STABLE_FRAMES"),
                                "scene_formats": [int(x) for x in re.findall(r"\d+", formats[1])]}),
                        r.field("color", "binding", 95, "tBaseMap", classify, r'binding\(T, "tBaseMap"\)', after="Stage::Pixel =>")],
                       consumer)
    ngx = "crates/ngx/src/dlss.rs"
    params = "crates/ngx/src/param/names.rs"
    roles = {"color": ["COLOR"], "sr": ["OUTPUT"], "depth": ["DEPTH"], "motion": ["MOTION_VECTORS", "MV_SCALE_X", "MV_SCALE_Y"],
             "jitter": ["JITTER_OFFSET_X", "JITTER_OFFSET_Y"], "reset": ["RESET"],
             "dimensions": ["RENDER_SUBRECT_WIDTH", "RENDER_SUBRECT_HEIGHT"]}
    output = []
    for role, symbols in roles.items():
        keys = []
        for symbol in symbols:
            r.at(ngx, rf"Write::new\(names::{symbol},")
            keys.append(r.at(params, rf'const {symbol}:\s*&CStr\s*=\s*c"([^"]+)"')[1][1])
        output.append(r.field(role, "binding", 97, keys[0], ngx, rf"Write::new\(names::{symbols[0]},",
                              detail={"parameters": keys}))
    yield from _mhw_routes(r, game, output, params)


def _mhw_routes(r, game, output, params):
    layout, hooks = "crates/engine/src/layout.rs", "crates/engine/src/hooks/hijack.rs"
    slot, policy = "crates/mod/src/sys/slot.rs", "crates/mod/src/policy.rs"
    camera, jitter = "crates/engine/src/hooks/camera.rs", "crates/core/src/math/jitter.rs"
    desc = r.at(layout, r"pub mod descriptor\s*\{([^}]+)\}")[1][1]
    offsets = {key: int(value, 0) for key, value in re.findall(r"pub const (\w+): usize = (0x[0-9a-f]+|\d+);", desc)}
    ss = []
    for role, symbol in (("color", "COLOUR"), ("motion", "MOTION"), ("depth", "DEPTH"), ("sr", "OUTPUT")):
        ss.append(r.field(role, "binding", 96, "Supersampling descriptor " + symbol.lower(), hooks,
                          rf"resource_of\(d\.pointer\(descriptor::{symbol}\)\)", after="let call = SupersamplingCall",
                          detail={"offset_bytes": offsets[symbol], "relative_to": "EvalSS descriptor"}))
    ss.append(r.field("reset", "binding", 96, "Nonpositive blend", hooks, r"d.float\(descriptor::BLEND\).*blend <= 0.0",
                      detail={"offset_bytes": offsets["BLEND"], "relative_to": "EvalSS descriptor"}))
    yield r.record("supersampling", game, "dx12", "The engine supersampling descriptor carries its own motion and depth.",
                   {"pass": "supersampling", "descriptor_bytes": offsets["SIZE"]}, ss, layout)
    r.at(slot, r"let jitter = dlss_jitter\(px\)")
    r.at(camera, r"px: engine_jitter_px\(units, main.render, main.display\)")
    yield r.record("camera", game, "dx12", "Use the matching engine frame for camera and jitter.",
                   {"pass": "camera-update"},
                   [r.field("camera", "algorithm", 89, "Main viewport camera snapshot", camera,
                            r"snapshot.camera_frame\(main.frame\)"),
                    r.field("jitter", "algorithm", 90, "Scale engine units by half the render to display ratio, then invert Y",
                            jitter, r"units\.x \* render.w", detail={"axes": ["+x", "-y"]})], slot)
    for label, source, scale in (("pass", "Pass", "DECODED_MV_SCALE"), ("ss", "Supersampling", "SS_MV_SCALE")):
        r.at(slot, rf"InputPath::{source} => (?:ss|pass)_sources\(")
        match = r.at(policy, rf"{scale}: Vec2 = Vec2::new\(([-.\d]+), ([-.\d]+)\)")[1]
        for stage, mode in (("BeforeTonemap", "dlaa"), ("AfterTonemap", "sr")):
            anchor = r"fn supersampling\(call:" if source == "Supersampling" and mode == "dlaa" else None
            r.at(slot, "ColourStage::" + stage, anchor)
            yield r.record(f"ngx-{mode}-{label}", game, "dx12",
                           "The NGX evaluation uses the selected guide path and both motion scale parameters.",
                           {"pass": mode, "protocol": "ngx", "source": source, "color_stage": stage,
                            "default_motion_scale": [float(match[1]), float(match[2])]}, list(output), params, slot, policy)

    abi, tags, frame, constants = ("crates/fg/src/" + name + ".rs" for name in ("abi", "tags", "frame/mod", "constants"))
    glue = "crates/mod/src/sys/fg_glue.rs"
    r.at(frame, r"TagKind::MotionVectors, Some\(motion\)")
    r.at(frame, r"TagKind::Depth, Some\(depth\)")
    r.at(glue, r"tag_late\(LateKind::HudLess, Some\(resource\), frame\)")
    tagged = []
    for field, name in (("depth", "DEPTH"), ("motion", "MOTION_VECTORS"), ("hudless", "HUDLESS_COLOR")):
        symbol = "BUFFER_" + name
        tagged.append(r.field(field, "binding", 97, name, tags, "abi::" + symbol,
                              detail={"buffer_type": r.number(abi, symbol), "late": field == "hudless"}))
    tagged += [r.field("jitter", "binding", 96, "Render pixel jitter with positive Y downward", constants,
                       r"let offset = streamline_jitter\(jitter.px\)"),
               r.field("camera", "algorithm", 89, "Depth-flipped projection and clip to previous clip", constants,
                       r"clip_to_prev_clip\(camera\)"),
               r.field("reset", "algorithm", 90, "Frame reset or pending reset", frame, r"let reset = inputs.reset \|\| s.reset_pending")]
    yield r.record("streamline-fg", game, "dx12", "Depth and motion are submitted early. HUD-less color is a separate late tag.",
                   {"pass": "frame-generation", "protocol": "streamline"}, tagged, abi, glue)


def _mhw_fsr(src):
    r = Repo(src, "BSD-2-Clause")
    shim, tune, game, fsr = "src/ngx_shim.cpp", "src/tuning.h", "src/game.cpp", "src/fsr_context.cpp"
    r.at(shim, r"f\.api != Api::D3D12", "EvaluateAtTaa\\(")
    rect = r.at(shim, r"Rect r\{([^\n]+)\};")[1][1]
    rect_keys = re.findall(r'GetUI\(p,\s*"([^"]+)"\)', rect)
    if len(rect_keys) != 4:
        raise ValueError(f"{src.project}:{shim}: unrecognized viewport parameters")
    scales = {key: [float(r.at(tune, rf"k{key}Scale{axis}\s*=\s*(-?[\d.]+)f")[1][1]) for axis in "XY"]
              for key in ("Motion", "Jitter")}
    inverted = r.at(tune, r"kDepthInverted\s*=\s*(true|false)")[1][1] == "true"
    for section, name in (("EvaluateAtTaa", "taa"), ("EvaluateAtSceneResolve", "scene-resolve")):
        start = rf"NVSDK_NGX_Result {section}\("
        end = r"^}"
        block = r.at(shim, r"(?s:.+)", start, end)[1][0]
        fields = []
        for role, label in (("color", "Color"), ("sr", "Output"), ("depth", "Depth"), ("motion", "MotionVectors")):
            pattern = rf"GetResource12\(p,\s*NVSDK_NGX_Parameter_{label}\)"
            if not re.search(pattern, block) and name == "scene-resolve":
                continue
            detail = {}
            if role == "motion":
                detail["fsr_scale"] = scales["Motion"]
            if role == "depth":
                detail["inverted"] = inverted
            fields.append(r.field(role, "binding", 98, label, shim, pattern, after=start, before=end, detail=detail))
        fields.append(r.field("dimensions", "binding", 96, "NGX input rectangle", shim, r"RectFrom\(p,\s*colorInfo\)",
                              after=start, before=end, detail={"parameters": rect_keys, "fallback": "input texture size"}))
        if name == "taa":
            r.at(fsr, r"d\.motionVectors\s*=\s*ffxApiGetResourceDX12\(params\.motion")
            r.at(fsr, r"d\.depth\s*=\s*ffxApiGetResourceDX12\(params\.depth")
            r.at(shim, r"jitter->cut", start, end)
            fields += [
                r.field("jitter", "algorithm", 89, "Camera jitter paired by output texture", shim,
                        r"game::JitterForOutput\(output\)", after=start, before=end, detail={"scale_before_render_scale": scales["Jitter"]}),
                r.field("history", "algorithm", 86, "Renderer frame plus sharpen shift modulo history count",
                        game, r"slot\s*=\s*\(\*sharpen \? \*frame \+ 1 : \*frame\) % 3", detail={"count": 3}),
                r.field("reset", "algorithm", 88, "Initial evaluation, settings reload or camera teleport", shim,
                        r"else if \(jitter && jitter->cut\)", after=start, before=end),
                r.field("camera", "algorithm", 85, "Lens from active viewport when available", game, r"ReadShot\(uint8_t\* camera\)"),
            ]
        reason = ("FSR receives the game NGX inputs at temporal AA." if name == "taa"
                  else "Later scene resolve handles color and dimensions after the temporal pass.")
        yield r.record(name, MHW, "dx12", reason, {"pass": name, "protocol": "ngx", "consumer": "fsr"},
                       fields, *([tune, fsr] if name == "taa" else []))
    yield r.record("dx11-unsupported", MHW, "dx11", "The temporal entry explicitly rejects D3D11.", {"pass": "taa"},
                   [r.field("sr", "blocked", 0, "D3D12 required", shim, r"DirectX 11 is not supported")])



def _skyrim(src):
    r = Repo(src, "GPL-3.0-or-later")
    dx, fg, frame, ffx, sl = ("src/" + file for file in
                            ("DX12SwapChain.cpp", "FrameGen.cpp", "FrameGen.h", "FidelityFX.cpp", "Streamline.cpp"))
    r.at("README.md", r"GPL-3.0-or-later WITH Modding Exception AND GPL-3.0 Linking Exception")
    r.at("EXCEPTIONS.md", "Modding Exception")
    r.at("EXCEPTIONS.md", "GPL-3.0 Linking Exception")
    r.at("README.md", r"Skyrim\s+Special Edition")
    r.at(dx, r"CopyMvecToShared\(mvecTex\.SRV")
    r.at(dx, r"CopyDepthToShared\(depthTex\.depthSRV")
    r.at(dx, r"dDesc.Format = DXGI_FORMAT_R32_FLOAT")
    r.at(fg, r"perFrame && \*perFrame == pResource")
    r.at(fg, r"AcceptCameraSnapshot\(\*tlsMappedFB\)")
    camera = r.at(frame, r"struct FrameBuffer\s*\{([^}]*)\}")[1][1]
    members = re.findall(r"\bMatrix\s+(\w+)\s*;", camera)
    if not {"CameraViewProjUnjittered", "CameraPreviousViewProjUnjittered", "CameraViewInverse"} <= set(members):
        raise ValueError(f"{src.project}:{frame}: per-frame view layout changed")
    # The c-register comments do not follow the C++ stride of Matrix.
    # Only record actual struct members, with no shader CBV or byte offsets.
    shaders = []
    fields = []
    for role, name, source in (("depth", "Depth", "kMAIN"), ("motion", "Mvec", "kMOTION_VECTOR")):
        shader = f"Shaders/Upscaling/Copy{name}ToSharedBufferPS.hlsl"
        shaders.append(shader)
        slot = r.at(shader, r"InputTexture\s*:\s*register\(t(\d+)\)")[1][1]
        r.at(shader, r"InputTexture\.SampleLevel")
        fields.append(r.field(role, "binding", 96, source, dx,
                              rf"auto& {name.lower()}Tex = .+::{source}\]",
                              detail={"owner": "depthStencils" if role == "depth" else "renderTargets",
                                      "copy_ps_srv": int(slot), "copy_extent": "output"}))
    fields += [r.field("camera", "algorithm", 87, "Engine per-frame snapshot before unmap", fg,
                       r"AcceptCameraSnapshot\(\*tlsMappedFB\)", detail={"matrices": members}),
               r.field("color", "binding", 96, "Present backbuffer after post-processing", dx,
                       r"CopyResource\(colorOutWrapped->resource11, swapChainBufferWrapped->resource11")]
    yield r.record("present-guides", SKYRIM, "dx11",
                   "SKSE reads engine targets before sharing guides. The copy shader slots are internal to this add-on.",
                   {"pass": "present", "transport": "d3d11-to-d3d12", "adapter": "SKSE"},
                   fields, frame, *shaders, "EXCEPTIONS.md", "README.md")
    nr = "src/NeuralRendering/Renderer.cpp"
    r.at(dx, r"nrColor, depthWrapped->resource11, depthWrapped->srv, mvecWrapped->resource11, nrColor")
    yield r.record("neural-guides", SKYRIM, "dx11", "NR consumes the shared guides at the color extent before interop.",
                   {"pass": "nr", "transport": "d3d11-to-d3d12"},
                   [r.field("dimensions", "binding", 96, "NR color extent", dx, r"nrCd.Width, nrCd.Height, nrCd.Width"),
                    r.field("depth", "algorithm", 88, "Convert shared depth for NR", nr, r"CopyDepthGuide\(context, depthSRV"),
                    r.field("motion", "algorithm", 88, "Copy shared velocity subregion", nr,
                            r"CopySubresourceRegion\(eye\.motionVectors\.resource11")])
    r.at(ffx, r"projectionPosScaleY")
    yield r.record("fsr-fg", SKYRIM, "dx12", "The proxy submits prepared resources to FSR frame generation.",
                   {"pass": "frame-generation", "protocol": "ffx", "input_api": "dx11"},
                   [r.field(role, "binding", 97, desc, ffx, rf"dispatchParameters\.{expr}") for role, desc, expr in (
                       ("depth", "Shared depth", "depth = ffxApiGetResourceDX12"),
                       ("motion", "Shared velocity scaled by swapchain dimensions", "motionVectors = ffxApiGetResourceDX12"),
                       ("dimensions", "Swapchain dimensions", "renderSize.width = sc.swapChainDesc.Width"),
                       ("jitter", "Projection offsets times half swapchain dimensions", "jitterOffset.x = gameViewport"))],
                   route="carrier")
    r.at(sl, r"mvsX = .*1\.0f / sc.renderScaleX")
    r.at(sl, r"mvsY = .*1\.0f / sc.renderScaleY")
    yield r.record("dlss-g", SKYRIM, "dx12", "The proxy supplies Streamline tags and camera constants for DLSS-G.",
                   {"pass": "frame-generation", "protocol": "streamline", "input_api": "dx11"},
                   [r.field("depth", "binding", 97, "Depth", sl, r"&depthRes, sl::kBufferTypeDepth"),
                    r.field("motion", "binding", 97, "MotionVectors", sl, r"&mvecRes, sl::kBufferTypeMotionVectors",
                            detail={"default_scale": "inverse render scale", "override": True}),
                    r.field("color", "binding", 96, "HUDLessColor tag on post-processed input", sl,
                            r"&colorInRes, sl::kBufferTypeHUDLessColor"),
                    r.field("jitter", "binding", 96, "Negated jitter XY", sl, r"c\.jitterOffset = \{ -Get\(\)\.jitterX"),
                    r.field("reset", "algorithm", 89, "Menu entry or camera loss", sl, r"c\.reset = \(menuEdgeUp \|\| camEdgeDown\)")],
                   route="carrier")


def _apis(r, path):
    mapping = {"d3d9": "dx9", "d3d10": "dx10", "d3d11": "dx11", "d3d12": "dx12",
               "opengl": "opengl", "vulkan": "vulkan"}
    return sorted({mapping[x] for x in re.findall(r"\bdevice_api::(\w+)", r.read(path)) if x in mapping})


def _framewarp(src):
    r = Repo(src, "GPL-3.0-only")
    root = "src/addon/"
    addon, ngx, sl, constants, ffx, feed, mv, hud = (root + file for file in (
        "addon.cpp", "ngx_hooks.cpp", "streamline_hooks.cpp", "sl_read.hpp", "ffx_hooks.cpp",
        "reshade_feed.cpp", "mv_probe.cpp", "hud_learn.cpp"))
    estimator = "src/presenter/camera_estimator.hpp"
    presenter = "src/presenter/renderer.cpp"
    game = {"name": "FrameWarp"}
    attached = r.at(addon, r"void attach_swapchain\([^}]+(?s:.*?)g_attached_chain = sc;")[1][0]
    vk_search = r.at(mv, r"kVulkanSearch\s*=\s*(true|false)")[1][1] == "true"
    for api in _apis(r, feed):
        kind = api.replace("dx", "d3d")
        if not re.search(rf"\bdevice_api::{kind}\b", attached):
            continue
        tag = {"dx12": "on_tag", "dx11": "on_tag_d3d11", "vulkan": "on_tag_vk"}[api]
        r.at(ngx, rf"g_producer->{tag}\(")
        vk = api == "vulkan"
        start = "hk_vk_evaluate\\(" if vk else r"describe<Res>\(params,"
        end = r"return result;" if vk else r"NVSDK_NGX_Result NVSDK_CONV hk_evaluate\("
        fields = []
        for role, keys in (("depth", ["Depth"]), ("motion", ["MotionVectors", "MV_Scale_X", "MV_Scale_Y"]),
                           ("dimensions", ["DLSS_Render_Subrect_Dimensions_Width", "DLSS_Render_Subrect_Dimensions_Height"]),
                           ("color", ["Color"]), ("sr", ["Output"]), ("jitter", ["Jitter_Offset_X", "Jitter_Offset_Y"]),
                           ("reset", ["Reset"])):
            for name in keys:
                r.at(ngx, rf"NVSDK_NGX_Parameter_{name}\b", start, end)
            fields.append(r.field(role, "binding", 97, keys[0], ngx, rf"NVSDK_NGX_Parameter_{keys[0]}\b",
                                  after=start, before=end, detail={"parameters": keys, "protocol": "ngx"}))
        fields.append(r.field("dimensions", "algorithm", 90, "Motion extent follows MVLowRes and actual motion dimensions",
                              ngx, r"full_resolution = .*NVSDK_NGX_DLSS_Feature_Flags_MVLowRes"))
        yield r.record("ngx-" + api, game, api, "NGX evaluation parameters. Input resources precede any successful scene output.",
                       {"pass": "dlss", "protocol": "ngx", "resource": "image" if vk else "texture"}, fields, addon)
        if not vk:
            yield _streamline(r, game, api, sl, constants, tag)
        r.at(feed, rf"p->{tag}\(frame, kDepth,")
        fields = [r.field("depth", "algorithm", 85, "ReShade depth after candidate and orientation checks", feed,
                          rf"p->{tag}\(frame, kDepth,", detail={"fallback": "far plane"})]
        if vk and not vk_search:
            fields.append(r.field("motion", "blocked", 0, "Vulkan candidate search disabled", mv, "kVulkanSearch = false"))
        else:
            fields.append(r.field("motion", "algorithm", 78, "Candidate search with probe and selected stages", feed,
                                  {"dx11": "p->on_motion_d3d11", "dx12": "p->want_motion_d3d12",
                                   "vulkan": "search.vulkan.handle"}[api]))
        if re.search(rf"device_api::{kind}\b", r.at(hud, r"bool api_ok[^\n]+")[1][0]):
            fields.append(r.field("hudless", "algorithm", 83, "Learned pre-HUD draw boundary", hud, r"g_active && fp == g_active"))
        if vk:
            fields.append(r.field("hudless", "algorithm", 84, "Before HUD draw following compute finish",
                                  root + "ui_layer.cpp", r"g_take_hudless_vk\(vk_hudless"))
        if api in ("dx12", "vulkan"):
            ui = root + "ui_layer.cpp"
            fields.append(r.field("ui", "algorithm", 83, "Transparent full-frame layer at composition", ui,
                                  r"g_take_vk\(layer," if vk else r"g_take\(layer, state,"))
        yield r.record("reshade-" + api, game, api, "Fallback feed when an upscaler has not provided game depth.",
                       {"pass": "reshade-feed"}, fields, addon, mv, root + "depth_choice.cpp")
    yield from _ffx(r, game, ffx)
    for label, condition in (("partial", "&game"), ("estimated", "nullptr")):
        yield r.record("presenter-" + label, game, "dx12",
                       "The D3D12 presenter estimates motion from color and fits camera motion from sample correspondences.",
                       {"pass": "reprojection", "motion": label},
                       [r.field("motion", "algorithm", 84, "Fill partial motion" if label == "partial" else "Estimate full motion",
                                presenter, rf"estimate_motion\(clean [^\n]+true, {condition},"),
                        r.field("camera", "algorithm", 82, "Fit rotation and translation from motion and depth",
                                estimator, r"static double fit_rotation\(")], route="carrier")


def _streamline(r, game, api, sl, constants, tag):
    r.at(sl, rf"g_producer->{tag}\(frame, e.kind")
    r.at(sl, r"sl::read_constants\(raw, cam\)")
    fields = []
    for role, name in (("depth", "Depth"), ("motion", "MotionVectors"), ("hudless", "Hudless"), ("ui", "UiColorAlpha")):
        number = r.number(sl, "kSl" + name)
        fields.append(r.field(role, "binding", 97, name, sl, rf"type == kSl{name}\b", detail={"buffer_type": number}))
    for role, member in (("camera", "clip_to_prev_clip"), ("jitter", "jitter"), ("motion", "mvec_scale"), ("reset", "reset")):
        pattern = rf"cam\.{member}, raw \+ (\d+)," if member != "reset" else r"cam\.reset = raw\[(\d+)\]"
        offset = int(r.at(constants, pattern)[1][1])
        fields.append(r.field(role, "binding", 96, member, constants, pattern,
                              detail={"relative_to": "validated sl::Constants data", "offset_bytes": offset}))
    return r.record("streamline-" + api, game, api, "Tagged resource areas and camera constants use validated SDK layouts.",
                    {"pass": "streamline-tags", "protocol": "streamline", "immediate_context": api == "dx11"}, fields)


def _ffx(r, game, path):
    for key, anchor, var in (("api", "hk_dispatch", "up"), ("sdk", "hk_sdk_dispatch", "d"),
                             ("fsr2-20", "fsr2_upscale", "d"), ("fsr2-21", "fsr2_upscale", "d")):
        start = rf"\b{anchor}\("
        if key.startswith("fsr2"):
            version = key[-2:]
            r.at(path, rf"layout == {version}.*Fsr2Resource{version}>")
        fields = []
        for role, member in (("depth", "depth.resource"), ("motion", "motionVectors.resource"), ("jitter", "jitterOffset"),
                             ("camera", "cameraFovAngleVertical"), ("reset", "reset"), ("color", "output.resource"),
                             ("dimensions", "renderSize")):
            detail = {}
            if role == "dimensions":
                detail["output"] = "upscaleSize" if key == "api" else "output.description"
            if role == "motion":
                detail["scale"] = "motionVectorScale"
            if role == "color":
                detail["timing"] = "after successful dispatch"
            fields.append(r.field(role, "binding", 97, member, path, rf"{var}->{re.escape(member)}\b",
                                  after=start, before=r"^}", detail=detail))
        yield r.record("ffx-" + key, game, "dx12", "D3D12 FFX dispatch layout with separate pre-dispatch guides and output.",
                       {"pass": "fsr", "protocol": "ffx", "layout": key}, fields)
    yield r.record("ffx-framegen", game, "dx12", "Frame generation configuration exposes optional HUD-less and UI resource identities.",
                   {"pass": "frame-generation", "protocol": "ffx"},
                   [r.field("hudless", "binding", 96, "HUDLessColor", path, r"fg->HUDLessColor\.resource"),
                    r.field("ui", "hint", 81, "UI resource observed at registration", path, r"ui->uiResource\.resource")])



def _aeon(src):
    r = Repo(src, "MIT")
    game = {"name": "Aeon SR"}
    factory, staging = "src/interop/interop_bridge_factory.cpp", "src/interop/bridge_staging.cpp"
    inputs, app, plan = ("src/core/" + f + ".cpp" for f in ("frame_inputs", "app", "frame_plan"))
    flow = "src/motion/optical_flow.cpp"
    r.at(inputs, r"depth_data->selected_depth_stencil.handle == 0")
    r.at(inputs, r"out\.depth_view_withheld = true")
    r.at(inputs, r"else if \(api != reshade::api::device_api::d3d12\)")
    r.at(factory, r"bridge = make_bridge_staging\(\)")
    r.at(staging, r"out\.depth = want_depth")
    implementations = {}
    for m in re.finditer(r"case reshade::api::device_api::(\w+):\s*bridge = make_bridge_(\w+)\(\)", r.read(factory)):
        source, impl = m.groups()
        api = source.replace("d3d", "dx")
        # The two Windows adapters share this file in the current source.
        files = [p for p in src.files if p.startswith("src/interop/bridge_") and p.endswith(".cpp")]
        path = next((p for p in files if re.search(rf"FrameBridge\s*\*make_bridge_{impl}\(", r.read(p))), None)
        if not path:
            raise ValueError(f"{src.project}: no bridge implementation for {impl}")
        implementations[api] = (impl, path)
    if not implementations:
        raise ValueError(f"{src.project}:{factory}: empty API switch")
    for api, (impl, path) in implementations.items():
        modes = [("staging", staging)]
        if api == "dx9":
            # The shared path requires an Ex interface. A classic device can
            # still use system memory when the Ex upgrade did not take.
            r.at(path, r"QueryInterface\(IID_PPV_ARGS\(&device9ex_\)\)")
            modes.append(("shared", path))
        else:
            modes.append(("direct" if api == "dx12" else "shared", path))
        for mode, transport in modes:
            key = "dx9ex" if api == "dx9" and mode == "shared" else api
            anchor = None
            if mode != "staging" and api in ("dx11", "dx12"):
                anchor = rf"class Bridge{impl.upper()}\b"
            r.at(transport, r"out\.color\s*=", anchor)
            r.at(transport, r"out\.depth\s*=", anchor)
            detail = {"source": "selected_shader_resource", "dsv_fallback": api != "dx12",
                      "stale_selection": "withhold", "transport": mode}
            if mode == "staging":
                r.at(staging, r"if \(engine.borrowed\(\)\)")
                detail["requires_separate_engine_device"] = True
            fields = [r.field("color", "binding", 96, "Finished RTV or current backbuffer", inputs, "out.color = backbuffer"),
                      r.field("dimensions", "binding", 96, "Transport color extent", transport, r"out\.width\s*=", after=anchor),
                      r.field("depth", "algorithm", 89, "ReShade selected depth while bound", inputs,
                              r"get_resource_from_view\(depth_data->selected_shader_resource\)", detail=detail)]
            yield r.record(f"{key}-{mode}", game, key, "ReShade supplies color and optional depth. Transport support alone does not identify game motion.",
                           {"pass": "frame-inputs", "transport": mode}, fields, factory, transport,
                           route="native" if mode == "direct" else "bridge")

    r.at(app, r"inputs\.motion_provider = MotionProvider::Internal")
    r.at(app, r"DXGI_FORMAT_R16G16_FLOAT", "inputs.engine.motion = flow_.motion")
    r.at(app, r"flow_\.record\(cmd12")
    yield r.record("optical-flow", game, "dx12", "Aeon estimates dense motion on its engine device with optional camera fitting and depth inference.",
                   {"pass": "optical-flow", "provider": "internal"},
                   [r.field("motion", "algorithm", 89, "Dense optical flow with confidence", app, r"inputs\.engine\.motion = flow_\.motion",
                            detail={"output_format": "R16G16_FLOAT"}),
                    r.field("depth", "algorithm", 86, "Normalize available game depth", app, "inputs.depth_provider = DepthProvider::Normalized"),
                    r.field("depth", "algorithm", 77, "Optional depth from motion when the model is valid", flow, r"record_depth_from_motion\(cmd, c,"),
                    r.field("camera", "algorithm", 79, "Camera model fitted from flow", flow, r"record_camera_model\(cmd, c\)")],
                   route="carrier")
    for phase, anchor, desc in (("drawn", r"p\.jitter_x = -sig\.jitter_drawn_x", "Negate applied scene offset"),
                                ("split", r"p\.jitter_x = -q\.x", "Negate paired sample offset after split shift"),
                                ("resampled", r"p\.jitter_x = j\.x", "Resample using the next Halton point")):
        yield r.record("jitter-" + phase, game, None, "The frame plan distinguishes drawn jitter from subsequent resampling.",
                       {"pass": "frame-plan", "jitter": phase},
                       [r.field("jitter", "algorithm", 84, desc, plan, anchor),
                        r.field("reset", "algorithm", 86, "Invalidate temporal history on cut or pending reset",
                                plan, r"plan.invalidate_temporal_history = cut \|\|")])

    registry = "src/games/game_registry.cpp"
    r.at(registry, r"_wcsicmp\(.*\.exe,")
    for path in src.files:
        if not (path.startswith("src/games/") and path.endswith(".cpp")):
            continue
        text = r.read(path)
        for entry in re.finditer(r"static const CompatEntry \w+\s*\{([^}]+)\}", text):
            key, name, exe, engine, graphics, *_ = re.findall(r'"([^"]+)"', entry[1])
            api = {"Direct3D 11": "dx11", "Direct3D 12": "dx12"}.get(graphics)
            meta = {"name": name, "game_id": key.replace("_", "-"), "executables": [exe], "engine": engine}
            r.at(path, r"reads_before_game_aa\(\) const noexcept override \{ return true;")
            yield r.record(key.replace("_", "-"), meta, api, "A per-game scale adapter reads the applied scale and replaces a pre-UI stretch.",
                           {"pass": "pre-game-aa", "source": "game-scale-adapter"},
                           [r.field("dimensions", "algorithm", 89, "Read the actual engine scale after the image quality request",
                                    path, r"read_applied\(reinterpret_cast"),
                            r.field("pass", "hint", 81, "Before game AA and interface", path, r"reads_before_game_aa\(")],
                           registry)


def _guide_fields(r):
    choice, guides = "core/shared/guide_choice.h", "core/shared/d3d11_guides.h"
    block = r.at(choice, r"inline bool LooksLikeMotion\([^}]+\}")[1][0]
    formats = re.findall(r"d\.Format != DXGI_FORMAT_(\w+)", block)
    if not formats:
        raise ValueError(f"{r.source.project}: motion candidate formats missing")
    r.at(guides, r"guides::LooksLikeMotion\(d, screenW, screenH\)")
    return [r.field("depth", "algorithm", 84, "D3D11 depth-stencil draw and binding tally", guides,
                    r"record\(depthTally, native, d\)"),
            r.field("motion", "algorithm", 83, "D3D11 velocity render target candidates", guides,
                    r"record\(motionTally, native, d\)",
                    detail={"formats": formats, "minimum_extent": r.number(choice, "kGuideFloor"),
                            "selected_by": "binding tally", "validation": "guide probe"})]


def _feed(r, game):
    route = "core/transport/d3d11/D3D11Transport.inc"
    shader, effect, provider = "effects/AMD_Neural_Feed.fx", "core/addon/neural.cpp", "core/addon/feed_provider.inc"
    r.at(route, r"AdoptFeedEffect\(\)")
    r.at(effect, r"if \(provider && !haveGameMotion && !g.feedMotionZero\)")
    r.at(effect, r"if \(ticked && !haveGameDepth\)")
    r.at(effect, r'FeedTexture\("AMDNR_MV", g\.guideMotion\)')
    r.at(effect, r'FeedTexture\("AMDNR_Depth", g\.guideDepth\)')
    r.at(shader, r"puv\s*=\s*uv \+ mv")
    r.at(shader, r"tex2Dlod\(sAMDNR_Provider[^\n]+\* MV_SIGN")
    r.at(shader, r"texture AMDNR_MV\s*\{[^\n]+Format = RG16F;")
    r.at(shader, r"texture AMDNR_Depth\s*\{[^\n]+Format = R32F;")
    yield r.record("feed-depth", game, "dx11", "The effect can supply depth independently of the selected motion provider.",
                   {"pass": "reshade-effect", "effect": "AMD_Neural_Feed.fx"},
                   [r.field("depth", "binding", 96, "AMDNR_Depth", shader, r"depth = ReShade::GetLinearizedDepth\(uv\)",
                            detail={"format": "R32F", "source": "ReShade linearized depth"})], route, effect)
    # Correlate the add-on's technique table with the sampler from each
    # conditional branch. Several providers intentionally share one layout.
    samplers = {}
    for branch in re.finditer(r"^#(?:(?:if|elif)\s+AMDNR_MV_PROVIDER\s*==\s*(\d+)|else)\s*$"
                              r"(?P<body>[\s\S]*?)(?=^#(?:elif|else|endif)\b)", r.read(shader), re.M):
        sampler = re.search(r"sampler\s+sAMDNR_Provider\s*\{\s*Texture\s*=\s*([\w:]+);", branch["body"])
        if sampler:
            samplers[int(branch[1] or 0)] = sampler[1]
    table = r.at(provider, r"kMvProviders\[\]\s*=\s*\{([\s\S]+?)\};")[1][1]
    providers = re.findall(r'\{\s*"([^"]+\.fx)",\s*"([^"]+)",\s*(\d+)\s*\}', table)
    if not providers:
        raise ValueError(f"{r.source.project}:{provider}: missing effect providers")
    for filename, technique, define in providers:
        slot = int(define)
        if slot not in samplers:
            raise ValueError(f"{r.source.project}:{shader}: no sampler for {filename} ({slot})")
        key = re.sub(r"[^a-z0-9._-]", "-", filename.lower().removesuffix(".fx"))
        yield r.record("feed-" + key, game, "dx11", "Optional ReShade effect motion, subject to provider activity, ordering and guide validation.",
                       {"pass": "reshade-effect", "effect": "AMD_Neural_Feed.fx", "provider": filename,
                        "technique": technique, "define": {"AMDNR_MV_PROVIDER": slot}},
                       [r.field("motion", "binding", 96, "AMDNR_MV", provider, re.escape(f'"{filename}"'),
                                detail={"sampler_source": samplers[slot], "format": "RG16F",
                                        "convention": "previous UV minus current UV", "sign_override": "MV_SIGN"})],
                       shader, route, effect)


def _opennr(src):
    r = Repo(src, "MIT")
    game = {"name": "OpenNR for ReShade"}
    motion = "core/temporal/motion_sources.inc"
    choice = "core/shared/guide_choice.h"
    depth = "core/transport/d3d12/D3D12Guides.inc"
    for transport in src.files:
        adapter = re.fullmatch(r"core/transport/(d3d\d+|opengl|vulkan)/\w+Transport\.inc", transport)
        if not adapter:
            continue
        api = adapter[1].replace("d3d", "dx")
        caps = re.findall(r"\bk\w+", r.at(transport, r"Caps\(\) const override \{ return ([^;]+);")[1][1])
        output, marker = transport, r"sc->get_current_back_buffer\("
        if api == "opengl":
            output, marker = "core/transport/opengl/gl_frame.inc", r"api\.blitFramebuffer\("
        if api == "vulkan":
            output, marker = "core/transport/vulkan/vk_route.inc", r"api\.cmdCopyImage\(cmd, backImage"
        fields = [r.field("color", "binding", 96, "Presented image", output, marker)]
        extra = []
        if "kGameGuides" in caps:
            r.at(transport, r"SettleGuide\(g\.guideMotion")
            fields.extend(_guide_fields(r))
            extra.append(choice)
        elif "kDepth" in caps:
            fields.append(r.field("depth", "algorithm", 85, "D3D12 screen-shaped depth candidate ranked by binds", depth,
                                  r"entry.second.binds > best->binds"))
        yield r.record("x64-" + api, game, api, "Transport capabilities distinguish actual game guides from later reconstruction.",
                       {"pass": "present", "architecture": "x64", "capabilities": caps}, fields,
                       transport, *extra, route="bridge" if "kBridge" in caps else "native")
        if "kFeed" in caps:
            yield from _feed(r, game)
    front, route, d9, host = ("core/x86bridge/" + f for f in ("frontend32.cpp", "routes32.inc", "d3d9_32.inc", "host64.cpp"))
    r.at(front, r"Export\(g\.guideMotion.bridge,b\.motion\)")
    r.at(host, r"Import\(b\.motion,g\.guideMotion\.bridge\.on12\)")
    for api, path, anchor, mode in (
        ("dx9", d9, r"g\.game9->GetRenderTargetData\(", "cpu-staging"),
        ("dx9ex", d9, r"g\.d3d9Shared = true", "shared-handle"),
        ("dx10", route, r"g\.nativeD3D10\s*=\s*true", "shared-handle"),
        ("opengl", route, r"g\.nativeGL\s*=\s*true", "imported-texture"),
        ("dx11", front, r"Export\(g\.colour,b\.colour\)", "shared-handle"),
    ):
        fields = [r.field("color", "binding", 96, "x86 frontend color", path, anchor)]
        if api == "dx11":
            r.at(front, r"d3d11guides::ObserveD3D11\(")
            fields.extend(_guide_fields(r))
        yield r.record("x86-" + api, game, api, "The x86 frontend exports guides only for the D3D11 game route.",
                       {"pass": "present", "architecture": "x86", "transport": mode}, fields, front, host,
                       *([choice] if api == "dx11" else []), route="bridge")
    optical = "core/temporal/optical_flow.inc"
    r.at(motion, r"flow != 2 && .*g\.gameMotionActive")
    r.at(motion, r"flow != 0 && OpticalFlowReady\(w, h\)")
    r.at(optical, r"#if AMDNR_WITH_FFX")
    r.at(optical, r"CreateTexture\(w, h, DXGI_FORMAT_R16G16_FLOAT, g_flow")
    for key, anchor, title, file in (
        ("fidelityfx", r"FlowMotion\(cmd, colourSrc", "FidelityFX optical flow to dense RG16F", optical),
        ("block-match", r"dispatch\(g\.flowPipeline.Get\(\), 16,", "Coarse and fine block match", "core/shaders/motion.h"),
    ):
        yield r.record("motion-" + key, game, "dx12", "Estimated motion used by the processing device, separate from source API resources.",
                       {"pass": "motion-estimation", "provider": key, "requires_ffx_build": key == "fidelityfx"},
                       [r.field("motion", "algorithm", 85, title, motion, anchor)], file, route="carrier")


def extract(src):
    adapters = {
        "jatelop8/DynamicShaderFrameGen": _skyrim,
        "Gargauth/mhworld-dlss": _mhw_dlss,
        "kooten111/MHW-FSR": _mhw_fsr,
        "xPoiler/Reshade-Asynchronous-Reprojection": _framewarp,
        "BarbatosAWLS/AeonSR": _aeon,
        "zmodelerlover/OpenNR-ReShade": _opennr,
    }
    if src.project not in adapters:
        raise ValueError(f"Unsupported source {src.project}")
    return list(adapters[src.project](src))
