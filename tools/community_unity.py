"""Extract source facts from Unity render integrations and SIRIS (Minecraft Vulkan).

No upstream program or shader is run. A named engine field is not a GPU slot.
Binding scores describe that particular pass, not availability in another game.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from catalog import require

VERSION = 1
UNITY = "cdozdil/UnityUpscalerBridge"
PPS = "Unity-Technologies/PostProcessing"
WOTR = "Malla-h/WotRUpscaler"
SIRIS = "laurensanp/siris"
JAVA = "mod/src/main/java/com/siris/"
GPL = "GPL-3.0-only"


class File:
    def __init__(self, src, path):
        self.path = path
        require(path in src.files, f"{src.project}: missing {path}")
        if path.endswith(".md"):
            self.code = src.text(path)
            return
        # Preserve string literals (property names) and physical line numbers.
        self.code = re.sub(r'"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/',
                           lambda m: m[0] if m[0][0] == '"' else "\n" * m[0].count("\n"),
                           src.text(path), flags=re.S)

    def find(self, pattern, start=0):
        match = re.compile(pattern, re.M).search(self.code, start)
        require(match, f"{self.path}: review changed evidence for {pattern[:75]}")
        return match

    def sequence(self, *patterns):
        pos = 0
        for pattern in patterns:
            pos = self.find(pattern, pos).end()

    def field(self, field, kind, anchor, value, *, fmt=None, words=None, **detail):
        hit = self.find(anchor) if isinstance(anchor, str) else anchor
        score = {"binding": 96, "algorithm": 85, "hint": 70}[kind]
        row = dict(field=field, kind=kind, score=score, value=value, path=self.path,
                   line=self.code.count("\n", 0, hit.start()) + 1)
        if fmt is not None:
            row["format"] = fmt
        if words is not None:
            row["words"] = words
        if detail:
            row["detail"] = detail
        return row

    def property(self, member):
        return self.find(r"\b" + re.escape(member) +
                         r'\s*=\s*(?:FieldOffset|OptionalOffset)\(\s*[\w.]+(?:\([^()]*\))?\s*,\s*"([^"]+)"')

    def register(self, symbol, bank, start=0, end=None):
        hit = self.find(r"\b" + re.escape(symbol) + r"\s*:\s*register\s*\(\s*" + bank + r"(\d+)\s*\)", start)
        require(end is None or hit.end() <= end, f"{self.path}: missing {symbol} in this pass")
        return hit, int(hit[1])


def _entry(key, name, engine, api, license_id, files, reason, match, fields, **extra):
    paths = list(dict.fromkeys([f.path for f in files] + [row["path"] for row in fields]))
    return dict(id=key, game_id=extra.pop("game_id", None), name=name, engine=engine, api=api,
                route="native", license=license_id, paths=paths, reason=reason,
                match=deepcopy(match), fields=deepcopy(fields), **extra)


def _cs_bindings(shader, program, inputs, outputs, cb, thread_index=0):
    """Match register declarations to a dispatch instead of assuming engine slots."""
    hits = list(re.finditer(r"\bnumthreads\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", shader.code))
    require(len(hits) > thread_index, f"{shader.path}: missing compute workgroup")
    threads = [int(x) for x in hits[thread_index].groups()]
    require(all(threads) and threads[2] == 1, f"{shader.path}: unexpected dispatch rank")
    layout = {}
    start = hits[thread_index - 1].end() if thread_index else 0
    end = hits[thread_index].start()
    for bank, names in (("t", inputs), ("u", outputs), ("b", [cb] if cb else [])):
        if not names:
            continue
        slots = [shader.register(name, bank, start, end)[1] for name in names]
        require(len(set(slots)) == len(slots), f"{shader.path}: overlapping descriptors")
        layout[bank] = dict(zip(names, slots))
    program.find(r"\bDispatch\s*\(")
    return dict(stage="cs", workgroup=threads, bindings=layout)


def _managed_properties(code):
    return {m[1]: m for m in re.finditer(
        r'\b(\w+)\s*=\s*Shader\.PropertyToID\(\s*"([^"]+)"\s*\)', code.code)}


def _wotr(src):
    core = File(src, "native/WotRUpscaler.cpp")
    main, up, jitter, scaling, dlss, taa, objects, preview = (
        File(src, f"managed/{name}.cs") for name in
        ("Main", "Upscale", "Jitter", "Scaler", "Dlss", "Taa", "ObjectMv", "Preview"))
    resolve, motion, depth = (File(src, f"unity/Assets/Shaders/WotR{name}.shader")
                              for name in ("Taa", "ObjectMV", "DepthUpscale"))
    pbd, grass, highlight, decals, pixels = (File(src, f"managed/{name}.cs") for name in
                                           ("PbdMotion", "GrassMv", "Highlight", "DecalMatrices", "PixelSize"))
    readme = src.text("README.md")
    version = re.search(r"Unity\s+(\d+\.\d+\.\d+f\d+)", readme)
    require("Pathfinder: Wrath of the Righteous" in readme and version
            and "Playdead" in src.text("THIRD-PARTY-NOTICES.md"), "WotR: recheck game or provenance")
    scaling.find(r"\bOwlcatRenderPipeline\.Asset")
    up.find(r"\bOwlcat\.Runtime\.Visual\.RenderPipeline\b")
    core.find(r"\bNGX_D3D11_EVALUATE_DLSS_EXT\s*\(")

    def row(key, reason, match, fields, *files):
        return _entry("wotr-" + key, "Pathfinder: Wrath of the Righteous", "Unity", "dx11",
                      "MIT", files, reason, dict(pipeline="Owlcat Render Pipeline", **match), fields,
                      game_id="pathfinder-wrath-of-the-righteous", engine_version=version[1])

    # Both temporal consumers and the preview use this same camera reconstruction.
    up.sequence(r"CopyTexture\([^;]*DepthId[^;]*depthCopy", r"Dlss\.QueueCameraMv\(",
                r"ObjectMv\.Draw\(", r"Dlss\.QueueComposite\(", r"Taa\.Resolve\(", r"Dlss\.QueueEval\(")
    mv = _cs_bindings(core, core, ["depthTex"], ["mvOut"], "C")
    matrices = re.findall(r"\brow_major\s+float4x4\s+(\w+)\s*;", core.code)
    require(matrices == ["invVPj", "vpCur", "vpPrev"], "WotR: changed reprojection block")
    core.sequence(r"row_major float4x4 invVPj;\s*row_major float4x4 vpCur;\s*row_major float4x4 vpPrev;\s*uint2 size;",
                  r"mul\(\s*invVPj\s*,", r"mul\(\s*vpCur\s*,", r"mul\(\s*vpPrev\s*,",
                  r"\bnp\s*-\s*nc\b", r"mvOut\s*\[", r"CSSetConstantBuffers\(0,\s*1,",
                  r"CSSetShaderResources\(0,\s*1,", r"CSSetUnorderedAccessViews\(0,\s*1,")
    require(mv["bindings"] == {"b": {"C": 0}, "t": {"depthTex": 0}, "u": {"mvOut": 0}},
            "WotR: review compute bindings")
    up.find(r"m\.colorFormat\s*=\s*RenderTextureFormat\.RGHalf\b")
    jitter.sequence(r"st\.VPCurrent\s*=.*baseProj", r"st\.VPJittered\s*=",
                    r"st\.InvVPJittered\s*=", r"st\.VPPrevious\s*=.*!gap.*!st\.Reset")
    dlss.find(r"invVPj\s*=\s*Flat\(Jitter\.InvVPJittered\)")
    formats = re.findall(r"return\s+DXGI_FORMAT_(\w+);",
                         core.find(r"DepthSrvFormat\s*\([^)]*\)\s*\{[^}]+")[0])
    require(formats, "WotR: missing depth SRV mapping")
    yield row("camera", "Depth reprojection precedes the optional object overlay and temporal resolve.",
              {"pass": "camera-motion", **mv}, [
        core.field("depth", "binding", r"\bdepthTex\s*:\s*register", "render-depth", words=[0],
                   bank="srv", view_formats=formats),
        core.field("motion", "binding", r"\bmvOut\s*:\s*register", "render-pixel-motion",
                   words=[0], bank="uav", fmt=34, direction="previous-minus-current", y_axis="down"),
        core.field("camera", "binding", r"row_major\s+float4x4\s+invVPj", "row-major-view-projections",
                   words=[0, 0, 64, 128], bank="constant-buffer", matrix_order=matrices,
                   byte_offsets=[0, 64, 128], size_byte_offset=192),
        jitter.field("history", "algorithm", r"st\.VPPrevious\s*=", "reuse-current-on-reset-or-frame-gap"),
        core.field("motion", "algorithm", r"mul\(\s*invVPj\s*,", "jittered-depth-to-unjittered-camera-delta")
    ], up, dlss)

    # The second embedded shader reuses the same register numbers in a different pass.
    overlay = _cs_bindings(core, core, ["objMv"], ["mvOut"], "C", 1)
    core.sequence(r"CSSetConstantBuffers\(0,\s*1,\s*&g_compCB\)", r"CSSetShaderResources\(0,\s*1,\s*&srv\)",
                  r"CSSetUnorderedAccessViews\(0,\s*1,\s*&uav,", r"\bDispatch\(")
    require(overlay["bindings"] == {"b": {"C": 0}, "t": {"objMv": 0}, "u": {"mvOut": 0}},
            "WotR: review overlay bindings")
    core.find(r"cbuffer\s+C\s*:\s*register\(b0\)\s*\{\s*float2\s+scale\s*;\s*uint2\s+size")
    gate = core.find(r"o\.a\s*>\s*([\d.]+).*?isfinite\(o\.xy\).*?abs\(o\.xy\)\s*<\s*([\d.]+).*?mvOut\[")
    objects.find(r"RenderTextureFormat\.ARGBHalf")
    motion.find(r"return\s+float4\(mv,")
    dlss.find(r"scaleX\s*=\s*Main\.S\.objSignX.*scaleY\s*=\s*Main\.S\.objSignY")
    yield row("objects", "Valid object samples replace the camera vectors in place before SR.",
              {"pass": "object-motion", **overlay}, [
        core.field("motion", "binding", r"\bobjMv\s*:\s*register", "object-motion-and-coverage",
                   words=[overlay["bindings"]["t"]["objMv"]], bank="srv", fmt=10),
        core.field("motion", "algorithm", gate, "replace-only-covered-finite-object-vectors",
                   min_alpha_exclusive=float(gate[1]), max_abs_exclusive=float(gate[2]),
                   signs="per-axis-configurable", fallback="preserve-camera-motion"),
        motion.field("motion", "algorithm", r"return\s+float4\(mv,", "object-raster-motion-with-coverage")
    ], up, dlss, objects)

    properties = _managed_properties(objects)
    objects.sequence(r"SetGlobalMatrix\(JitteredVP,", r"SetGlobalMatrix\(NonJitteredVP,",
                     r"SetGlobalMatrix\(PreviousVP,", r"SetGlobalTexture\(SceneDepth,", r"PbdMotion.Prepare\(",
                     r"overrideMaterialPassIndex = 0", r"PerObjectData.MotionVectors", r"GrassMv.Draw\(")
    motion.sequence(r'Name "ObjectMV"', r"PrevMatrixSane\(\) \? unity_MatrixPreviousM : unity_ObjectToWorld",
                    r"sceneZ = _WotRDepth.Load", r"\(p - c\) \* 0.5 \* float2\(_WotRSize.x, -_WotRSize.y\)")
    tolerance = motion.find(r"abs\(i.pos.z - sceneZ\) > max\(sceneZ \* ([\d.]+), ([\de.-]+)\)")
    material = []
    for key, role in (("JitteredVP", "camera"), ("NonJitteredVP", "camera"), ("PreviousVP", "camera"),
                      ("Size", "dimensions"), ("SceneDepth", "depth")):
        prop = properties[key]
        motion.find(re.escape(prop[2]))
        material.append(objects.field(role, "binding", prop, prop[2], binding="unity-property"))
    yield row("object-raster", "The character pass checks the jittered raster depth before emitting pixel motion.",
              {"pass": "object-raster", "stage": "ps"}, material + [
        motion.field("depth", "algorithm", tolerance, "relative-or-absolute-depth-test",
                     relative=float(tolerance[1]), absolute=float(tolerance[2])),
        motion.field("motion", "algorithm", r"PrevMatrixSane\(\) \?", "skinned-or-simulated-previous-position",
                     fallback="current-object-transform")
    ], motion, objects)
    up.sequence(r"ObjectMv.Draw\(", r"Dlss.QueueComposite\(", r"PbdMotion.Snapshot\(")
    pbd_ids = _managed_properties(pbd)
    previous = []
    for name, flag, frame in (("PrevId", "ValidId", "snapFrame"), ("PrevParticlesId", "PrevParticlesValidId",
                              "particlesFrame"), ("PrevMatricesId", "PrevMatricesValidId", "matricesFrame")):
        pbd.sequence(r"\.count == \w+.count && Time.frameCount - " + frame + r" == 1",
                     r"SetGlobalFloat\(" + flag + ",", r"SetGlobalBuffer\(" + name + ",",
                     r"QueueCopyBuffer\(", frame + " = Time.frameCount")
        motion.find(re.escape(pbd_ids[name][2]))
        previous.append(pbd.field("history", "binding", pbd_ids[name], pbd_ids[name][2],
                                  validity=pbd_ids[flag][2], require_same_count=True, frame_gap=1))
    yield row("physics", "Matching bind pose, particle and body buffers are carried across consecutive frames.",
              {"pass": "physics-motion"}, previous, pbd, up, motion)
    grass.sequence(r'FindPass\("GrassMV"\)', r'IsKeywordEnabled\("PBD_GRASS"\)', r"SetInt\(ArgsOffset,",
                   r"DrawMeshInstancedIndirect\(")
    motion.sequence(r'Name "GrassMV"', r"_IsVisibleBuffer\[_ArgsBuffer\[_ArgsOffset\] \+ v.iid\]",
                    r"_WotRPbdPrevParticlesValid > 0.5 \? GrassPosition\(", r"o.prev = mul\(_WotRPreviousVP")
    yield row("grass", "Grass instances use particle history outside the preview context.",
              {"pass": "grass-motion", "stage": "ps"}, [
        grass.field("pass", "binding", r'FindPass\("GrassMV"\)', "GrassMV"),
        motion.field("motion", "algorithm", r"_IsVisibleBuffer\[_ArgsBuffer\[_ArgsOffset\]",
                     "visible-instance-to-previous-particle-position", fallback="current-position")
    ], grass, motion, objects)

    props = _managed_properties(up)
    scale = scaling.find(r"Mathf\.Clamp\(Main\.S\.renderScale,\s*([\d.]+)f,\s*([\d.]+)f\)")
    up.find(r"int\s+rw\s*=\s*cd\.width,\s*rh\s*=\s*cd\.height")
    up.find(r"int\s+w\s*=\s*cam\.pixelWidth,\s*h\s*=\s*cam\.pixelHeight")
    jitter.sequence(r"void SetPhases\(int rw, int outW\)", r"float r = outW / \(float\)rw;",
                    r"st\.index = \(st\.index \+ 1\) % st\.phases",
                    r"st\.JitterPx\s*=.*Halton\(st\.index \+ 1, 2\) - 0\.5f.*Halton\(st\.index \+ 1, 3\) - 0\.5f")
    phases = jitter.find(r"world\.phases\s*=\s*Mathf\.Clamp\(Mathf\.CeilToInt\((\d+)f\s*\*\s*r\s*\*\s*r\),\s*(\d+),\s*(\d+)")
    snap = pixels.find(r"Mathf.Abs\(1f - s\) < ([\d.]+)f \? 1f : s")
    pixels.sequence(r"IsScaledTarget\(c\) && !Scaler.PostDlss", r"c.pixelWidth \* Snapped\(\)",
                    r"c.pixelHeight \* Snapped\(\)")
    for pass_id, source, label in (("pre-post", "ColorRt", "before post-processing"),
                                   ("after-post", "AfterPP", "after post-processing")):
        up.find(r"RunDlss\(ctx,\s*ref\s+rd,\s*" + source + r"\)")
        yield row(pass_id, f"World camera inputs {label}. The UI camera stays unscaled.",
                  {"pass": pass_id, "target": "game-camera-screen"}, [
            up.field("color", "binding", props[source], props[source][2], binding="unity-property"),
            up.field("depth", "binding", props["DepthId"], props["DepthId"][2], binding="unity-property"),
            up.field("dimensions", "algorithm", r"int\s+rw\s*=\s*cd\.width", "descriptor-to-camera-pixel-size",
                     scale_range=[float(scale[1]), float(scale[2])]),
            pixels.field("dimensions", "algorithm", snap, "snap-near-native-size-before-upscale",
                         distance_from_native=float(snap[1])),
            jitter.field("jitter", "algorithm", phases, "centered-halton-2-3",
                         phase_factor=int(phases[1]), phase_range=[int(phases[2]), int(phases[3])],
                         phase_driver="squared-output-to-render-width-ratio", rounding="ceil",
                         bases=[2, 3], center=0.5, index="advance-modulo-then-one-based"),
            up.field("reset", "algorithm", r"bool\s+reset\s*=\s*Jitter\.ResetPending", "camera-reset-or-skipped-frame"),
            scaling.field("ui", "algorithm", r"!\s*IsUiCamera\(c\)", "exclude-ui-and-offscreen-cameras")
        ], up, scaling, jitter)


    signs = {m[1]: float(m[2]) for m in re.finditer(
        r"\b(jitS[xy]|mvSign[XY])\s*=\s*(-?\d+(?:\.\d+)?)f", main.code)}
    require(len(signs) == 4, "WotR: missing configurable signs")
    dlss.sequence(r"flags\s*=\s*FlagMVLowRes\s*\|\s*FlagDepthInverted",
                  r"jitterX\s*=\s*Main\.S\.jitSx", r"mvScaleX\s*=\s*Main\.S\.mvSignX")
    core.sequence(r"ep\.Feature\.pInColor = Res\(e->color\)", r"ep\.Feature\.pInOutput = Res\(e->output\)",
                  r"ep\.pInDepth\s*=", r"ep\.pInMotionVectors\s*=", r"ep\.InJitterOffsetX\s*=", r"ep\.InJitterOffsetY\s*=",
                  r"ep\.InRenderSubrectDimensions\.Width\s*=", r"ep\.InRenderSubrectDimensions\.Height\s*=",
                  r"ep\.InReset\s*=", r"ep\.InMVScaleX\s*=", r"ep\.InMVScaleY\s*=",
                  r"NGX_D3D11_EVALUATE_DLSS_EXT")
    yield row("dlss", "D3D11 render-thread evaluation uses low-resolution vectors and reverse Z.",
              {"pass": "dlss", "protocol": "ngx", "transport": "Unity plugin event"}, [
        core.field("color", "binding", r"ep\.Feature\.pInColor\s*=", "input-color"),
        core.field("sr", "binding", r"ep\.Feature\.pInOutput\s*=", "evaluation-output"),
        core.field("dimensions", "binding", r"ep\.InRenderSubrectDimensions\.Width", "render-subrect"),
        core.field("jitter", "binding", r"ep\.InJitterOffsetX", "evaluation-pixel-jitter"),
        core.field("sr", "binding", r"NGX_D3D11_EVALUATE_DLSS_EXT", "NGX-D3D11-evaluation"),
        core.field("depth", "binding", r"ep\.pInDepth\s*=", "depth-copy", inverted=True),
        core.field("motion", "binding", r"ep\.pInMotionVectors\s*=", "render-pixel-motion", fmt=34,
                   default_scale=[signs["mvSignX"], signs["mvSignY"]], configurable=True),
        dlss.field("jitter", "algorithm", r"jitterX\s*=\s*Main\.S\.jitSx", "signed-render-pixel-jitter",
                   default_scale=[signs["jitSx"], signs["jitSy"]], configurable=True),
        core.field("reset", "binding", r"ep\.InReset\s*=", "per-camera-reset")
    ], main, up)

    ids = _managed_properties(taa)
    taa.sequence(r"var\s+read\s*=\s*hist\[cur\]", r"var\s+write\s*=\s*hist\[cur\s*\^\s*1\]",
                 r"bool\s+valid\s*=\s*!reset\s*&&\s*!fresh", r"SetRenderTarget\(write\)",
                 r"SetRenderTarget\(output\)", r"curs\[ctx\]")
    resolve.sequence(r"dz\s*>\s*nearest", r"_WotRTaaMotion\.Load\(\s*int3\(nearestPx",
                     r"prevUv\s*=\s*\(\s*lrPos\s*\+\s*mv", r"hw\s*=\s*ClipAabb\(")
    temporal = []
    for member in ("Color", "Depth", "Motion", "History", "Jitter"):
        prop = ids[member + "Id"]
        resolve.find(re.escape(prop[2]))
        temporal.append(taa.field(member.lower(), "binding", prop, prop[2], binding="unity-property"))
    temporal.extend([
        resolve.field("motion", "algorithm", r"_WotRTaaMotion\.Load", "closest-reversed-depth-neighbor"),
        resolve.field("history", "algorithm", r"hw\s*=\s*ClipAabb", "neighborhood-clipping-before-feedback",
                      feedback=[float(taa.find("Feedback" + bound + r"\s*=\s*([\d.]+)f")[1])
                                for bound in ("Min", "Max")]),
        taa.field("reset", "algorithm", r"bool\s+valid\s*=", "reject-reset-or-new-history"),
        taa.field("history", "algorithm", r"var\s+write\s*=\s*hist", "two-target-output-sized-ping-pong")
    ])
    yield row("taa", "The independent temporal shader uses the same input vectors as DLSS.",
              {"pass": "taa", "stage": "ps"}, temporal, taa, resolve)
    depth.find(r"\bStillNeighbourhood\(")
    up.sequence(r"histFrame\s*==\s*Time\.frameCount\s*-\s*1", r"SetGlobalTexture\(DepthHistId",
                r"SetGlobalTexture\(CameraDepthTextureId,")
    yield row("markers", "After the upscale a separate full-size depth surface serves the world markers.",
              {"pass": "markers", "stage": "ps"}, [
        up.field("depth", "binding", props["CameraDepthTextureId"], props["CameraDepthTextureId"][2]),
        depth.field("depth", "algorithm", r"\bSampleDepth\(", "full-size-depth-reconstruction"),
        up.field("history", "algorithm", r"bool\s+temporal\s*=\s*guided", "guided-contiguous-depth-history",
                 requires=["motion", "applied-jitter", "no-reset", "previous-frame"]),
        up.field("ui", "algorithm", r"MarkerAreas\(cam,", "screen-space-decal-regions")
    ], up, depth)
    decals.sequence(r"!Scaler.PostDlss \|\| !Jitter.Applied", r"SetViewProjectionMatrices\(cam.worldToCameraMatrix, Jitter.BaseProjection")
    objects.sequence(r"RenderQueueRange.opaque, layers", r"stencilReference = 0",
                     r"StencilState\(true, 0xFF, 1, CompareFunction.Always, StencilOp.Replace", r"markerEdgeGapPx",
                     r"SetRenderTarget\(new RenderTargetIdentifier\(depthId\)", r"ctx.DrawRenderers\(")
    yield row("character-mask", "The full-size character stencil guards world-space GUI decals.",
              {"pass": "character-mask"}, [
        objects.field("layers", "binding", r"stencilReference = 0", "opaque-character-stencil", write_mask=1, value_bit=0),
        objects.field("ui", "algorithm", r"markerEdgeGapPx", "expand-mask-by-output-pixel-offsets"),
        decals.field("camera", "algorithm", r"SetViewProjectionMatrices\(", "restore-unjittered-camera-after-upscale")
    ], up, objects, decals)
    highlight.sequence(r"EnableScissorRect\(rect\)", r"smaa.Invoke\(", r"SetGlobalTexture\(SrcId,",
                       r"DrawProcedural\(", r"DisableScissorRect\(")
    yield row("outlines", "The highlight pass temporarily uses output dimensions within a scissor rectangle.",
              {"pass": "outline"}, [
        highlight.field("color", "binding", r'HighlighterPass\), "m_ColorAttachment"', "m_ColorAttachment"),
        highlight.field("ui", "algorithm", r"EnableScissorRect\(rect\)", "bounded-outline-smoothing")
    ], highlight)
    preview.sequence(r"Dlss\.QueueCameraMv\(", r"Taa\.Resolve\([^;]*reset,\s*1\)",
                     r"Dlss\.QueueEval\([^;]*reset,\s*1\)", r"CopyTexture\(full,\s*src\)")
    yield row("preview", "Preview rendering keeps its own temporal context separate from the world camera.",
              {"pass": "preview", "context": 1}, [
        preview.field("depth", "binding", _managed_properties(preview)["DepthId"],
                      _managed_properties(preview)["DepthId"][2]),
        preview.field("motion", "algorithm", r"Dlss\.QueueCameraMv\(", "preview-camera-motion"),
        preview.field("reset", "algorithm", r"bool\s+reset\s*=", "preview-frame-gap-or-camera-reset"),
        preview.field("history", "binding", r"\bTaa\.Resolve\(", "preview-context", words=[1])
    ], taa, dlss)
    up.find(r"if\s*\(!Taa\.Stretch\(")
    yield row("spatial", "Simple scaling and a failed temporal path fall back to spatial resizing.",
              {"pass": "after-post", "temporal": False}, [
        up.field("color", "binding", props["AfterPP"], props["AfterPP"][2]),
        up.field("sr", "algorithm", r"!Taa\.Stretch\(", "stretch-or-blit")
    ], up)


def _std140(code, block):
    """Locate numeric uniforms in the scalar/vector/matrix prefix before variable arrays."""
    body = code.find(r"layout\(\s*std140\s*\)\s*uniform\s+" + block + r"\s*\{([^}]*)\}")[1]
    shapes = {"int": (4, 4), "float": (4, 4), "vec2": (8, 8), "vec3": (16, 12),
              "vec4": (16, 16), "mat4": (16, 64)}
    position, offsets = 0, {}
    for declaration in body.split(";"):
        if "[" in declaration:
            break
        parts = declaration.split()
        if not parts:
            continue
        require(len(parts) == 2 and parts[0] in shapes, f"{code.path}: unsupported uniform layout")
        alignment, size = shapes[parts[0]]
        position = (position + alignment - 1) // alignment * alignment
        offsets[parts[1]] = position
        position += size
    return offsets


def _siris(src):
    game = json.loads(src.text("mod/src/main/resources/fabric.mod.json"))
    require(game["id"] == "siris" and "MIT" in game["license"] and "minecraft" in game["depends"],
            "SIRIS: review Fabric metadata")
    java, config, entity, convention, render, camera, present = (
        File(src, JAVA + name + ".java") for name in
        ("DlssUpscaler", "DlssConfig", "EntityMotion", "DepthConvention",
         "mixin/GameRendererMixin", "mixin/CameraMixin", "VulkanPresenter"))
    bridge, jni, header = (File(src, "dlss-bridge/src/" + name)
                           for name in ("bridge.cpp", "jni.cpp", "bridge.h"))
    access, hud, level, model, surface, overlay, other_scale = (
        File(src, JAVA + name + ".java") for name in
        ("VulkanAccess", "WorldAnchoredHud", "mixin/LevelExtractorMixin", "mixin/ModelFeatureRendererMixin",
         "mixin/VulkanGpuSurfaceMixin", "mixin/WWaypointsOverlayMixin", "mixin/VitrailRenderScaleMixin"))
    render.find(r"com/mojang/renderpearl/")
    bridge.find(r"\bNGX_VULKAN_EVALUATE_DLSS_EXT\(")

    def row(key, reason, match, fields, *files):
        return _entry("siris-" + key, "Minecraft: Java Edition", "RenderPearl", "vulkan", "MIT",
                      files, reason, {"integration": "Fabric", "minecraft": game["depends"]["minecraft"],
                                      **match}, fields, game_id="minecraft-java-edition")

    render.sequence(r"DlssUpscaler\.prepare\(", r"DlssUpscaler\.requestReset\(",
                    r"DlssUpscaler\.saveWorldDepth\(", r"DlssUpscaler\.captureProjection\(",
                    r"DlssUpscaler\.process\(", r"mainRenderTarget\s*=\s*this\.siris\$full")
    camera.find(r"DlssUpscaler\.applyJitter\(")
    convention.find(r"boolean\s+depthInverted\(\)\s*\{\s*return\s+true;")
    convention.find(r"\.isZZeroToOne\(\)")
    config.find(r"renderScale\s*=\s*Math\.max\(")
    scale = config.find(r"renderScale\s*=\s*Math\.max\((\d+),\s*Math\.min\((\d+),")
    signs = [float(config.find(r"float\s+jitterSign" + axis + r"\s*=\s*([+-]?[\d.]+)F")[1])
             for axis in "XY"]
    java.sequence(r"jitterX\s*=\s*halton\(.*,\s*2\)", r"jitterY\s*=\s*halton\(.*,\s*3\)",
                  r"if\s*\(resetFrames\s*>\s*0\)", r"jitterX\s*=\s*0\.0F",
                  r"\.translation\(\s*2\.0F\s*\*\s*jitterX", r"\.translation\(-2\.0F\s*\*\s*jitterX")
    reset = java.find(r"level\s*!=\s*lastLevel[^}]*resetFrames\s*=\s*(\d+)")
    jump = java.find(r"distanceToSqr\(previousPosition\)\s*>\s*([\d.]+)\s*\*\s*([\d.]+)")
    java.sequence(r"cameraType\s*!=\s*lastCameraType", r"!hasPrevious\s*\|\|\s*resetHistory",
                  r"previousViewProjection\.set\(currentViewProjection\)")
    other_scale.sequence(r"asked >= 100 \|\| !DlssUpscaler.isActive\(\) \|\| !DlssUpscaler.hasResources\(\)",
                         r"return asked;", r"return 100;")
    yield row("world", "A low-resolution world target is replaced with the full-resolution target before GUI drawing.",
              {"pass": "world", "boundary": "FogRenderer.endFrame"}, [
        render.field("pass", "binding", r"DlssUpscaler\.process\(", "world-before-gui"),
        java.field("dimensions", "algorithm", r"return\s+DlssNative\.optimalSettings\(",
                   "NGX-optimal-or-custom-rounded-extent", custom_percent=[int(scale[1]), int(scale[2])]),
        other_scale.field("dimensions", "algorithm", r"asked >= 100", "skip-secondary-vitrail-downscale-when-active"),
        java.field("jitter", "algorithm", r"jitterX\s*=\s*halton", "centered-halton-2-3",
                   default_signs=signs, zero_during_world_reset=True),
        render.field("camera", "binding", r"DlssUpscaler\.captureProjection", "render-level-projection"),
        java.field("camera", "algorithm", r"\.mul\(jitteredProjection\)", "remove-jitter-retain-view-bobbing"),
        java.field("reset", "algorithm", reset, "level-load-camera-cut-or-position-jump",
                   load_frames=int(reset[1]), distance_squared=float(jump[1]) * float(jump[2])),
        java.field("history", "algorithm", r"!hasPrevious\s*\|\|\s*resetHistory",
                   "seed-previous-view-and-position-from-current")
    ], camera, config, convention)

    formats = {}
    for tex in ("motion", "worldDepth", "combinedDepth", "output", "uiAlpha"):
        hit = java.find(tex + r"Texture\s*=[^;]*?GpuFormat\.(\w+)\s*,\s*(\w+)Width,\s*(\w+)Height")
        require(hit[2] == hit[3], "SIRIS: inconsistent attachment size class")
        formats[tex] = dict(format=hit[1], extent=hit[2])
    outputs = {m[2]: int(m[1]) for m in re.finditer(
        r"layout\(\s*location\s*=\s*(\d+)\s*\)\s*out\s+\w+\s+(outMotion|outDepth)\s*;", java.code)}
    attachments = re.findall(r"\.withColorAttachment\((\w+)View,",
                             java.find(r"RenderPassDescriptor\s+motionPass\s*=[^;]+;")[0])
    require(outputs == {"outMotion": 0, "outDepth": 1} and attachments == ["motion", "combinedDepth"],
            "SIRIS: motion attachment order changed")
    offsets = _std140(java, "MotionInfo")
    java.sequence(r"putMat4f\([^;]*currentViewProjection", r"putMat4f\(previousViewProjection\)",
                  r"putVec3\([^;]*delta\.x", r"putFloat\(DlssConfig\.handDistance\)",
                  r"putVec2\(renderWidth,\s*renderHeight\)", r"putInt\(DepthConvention\.zeroToOne\(",
                  r"putInt\(depthInverted", r"putInt\(handInDepth", r"EntityMotion\.write\(",
                  r'pass\.setUniform\("DepthSampler",\s*worldDepthView',
                  r'pass\.setUniform\("HandSampler",\s*lowDepth', r'pass\.setUniform\("MotionInfo",')
    java.sequence(r"outDepth\s*=\s*hand\s*\?", r"if\s*\(hand\)", r"outMotion\s*=\s*vec2\(0",
                  r"int\s+i\s*=\s*0;[^;]*EntityCount", r"offset\s*=\s*far\s*\?",
                  r"motion\s*=\s*\(previousUv\s*-\s*uv\)\s*\*\s*RenderSize",
                  r"outMotion\s*=\s*clamp\(")
    limits = {m[1].lower(): int(m[2]) for m in re.finditer(
        r"final\s+int\s+(MAX|MAX_CUBES|MAX_CUBES_PER_ENTITY|CUBE_VEC4S|VEC4S)\s*=\s*(\d+)", entity.code)}
    require(len(limits) == 5, "SIRIS: review entity uniform packing")
    java.sequence(r"int EntityCount;\s*vec4 Entities\[%d\];\s*vec4 Cubes\[%d\];",
                  r"EntityMotion.MAX \* EntityMotion.VEC4S, EntityMotion.MAX_CUBES \* EntityMotion.CUBE_VEC4S")
    offsets["Entities"] = (offsets["EntityCount"] + 4 + 15) // 16 * 16
    offsets["Cubes"] = offsets["Entities"] + 16 * limits["vec4s"] * limits["max"]
    level.sequence(r"extractVisibleEntities", r"EntityMotion.extracted\(entity, state\)")
    model.sequence(r"prepareModel", r"EntityMotion.recordModel\(submit.state\(\), model, poseStack\)")
    entity.sequence(r"Arrays.sort\(candidates, 0, count, NEAREST\)", r"data.putInt\(count\)",
                    r"pose.prevCubeFrame == frame - 1 && pose.model == pose.prevModel",
                    r"pose.cubeCount == pose.prevCubeCount && cubes \+ pose.cubeCount <= MAX_CUBES")
    yield row("motion", "World and hand depths are sampled separately in the reprojection pass.",
              {"pass": "motion", "stage": "ps", "bindings": formats, "uniform": "MotionInfo"}, [
        render.field("depth", "binding", r"DlssUpscaler\.saveWorldDepth", "world-before-hand"),
        java.field("depth", "binding", r"out\s+float\s+outDepth", "combined-reversed-depth",
                   attachment=outputs["outDepth"], **formats["combinedDepth"]),
        java.field("depth", "algorithm", r"outDepth\s*=\s*hand", "select-hand-only-if-depth-valid"),
        java.field("camera", "binding", r"uniform\s+MotionInfo", "std140-reprojection",
                   byte_offsets=offsets, matrix_order=["inverse-current", "previous"]),
        java.field("motion", "binding", r"out\s+vec2\s+outMotion", "previous-minus-current-render-pixels",
                   attachment=outputs["outMotion"], **formats["motion"]),
        java.field("motion", "algorithm", r"offset\s*=\s*far", "sky-rotation-only-and-hand-zero"),
        entity.field("history", "algorithm", r"pose.prevCubeFrame == frame - 1",
                     "nearest-entities-with-stable-model-and-cube-count"),
        java.field("motion", "algorithm", r"if\s*\(onCube\)", "previous-cube-or-entity-yaw-and-translation",
                   limits=limits)
    ], entity, convention, level, model)

    access.sequence(r"texture.vkImage\(\)", r"vkImageView\(\)", r"VulkanConst.toVk\(texture.getFormat\(\)\)",
                    r"view.getWidth\(0\)", r"view.getHeight\(0\)")
    jni.sequence(r"kImageLongs = 5", r"values \+ i \* kImageLongs",
                 r"out\[i\] = [^;]*v\[0\][^;]*v\[1\][^;]*v\[2\][^;]*v\[3\][^;]*v\[4\]")
    image = dict(stride_bytes=40, lanes=["image", "image-view", "format", "width", "height"])
    jni.find(r"siris_evaluate\([^;]*&list\[0\],\s*&list\[1\],\s*&list\[2\],\s*&list\[3\]")
    java.sequence(r"int\s+status\s*=\s*DlssNative\.evaluate\(", r"describe\(lowColor\)",
                  r"describe\(combinedDepthView\)", r"describe\(motionView\)", r"describe\(outputView\)",
                  r"reportedJitterX\(\),\s*reportedJitterY\(\),\s*1\.0F,\s*1\.0F,\s*resetHistory")
    bridge.find(r"\bNVSDK_NGX_DLSS_Feature_Flags_MVLowRes\b")
    bridge.sequence(r"NVSDK_NGX_VK_DLSS_Eval_Params eval", r"eval\.InJitterOffsetX = jitterX",
                    r"eval\.InJitterOffsetY = jitterY", r"eval\.InRenderSubrectDimensions = \{color->width, color->height\}",
                    r"eval\.InReset = reset", r"eval\.InMVScaleX = mvScaleX", r"eval\.InMVScaleY = mvScaleY",
                    r"NGX_VULKAN_EVALUATE_DLSS_EXT\(cmd, g_dlss\.handle, g_dlss\.params, &eval\)")
    yield row("sr", "The render-thread JNI image array is converted to NGX Vulkan resources in order.",
              {"pass": "dlss", "protocol": "ngx", "bindings": formats, "image_descriptor": image}, [
        bridge.field("color", "binding", r"pInColor\s*=\s*&colorResource", "low-color", image_index=0),
        bridge.field("depth", "binding", r"pInDepth\s*=\s*&depthResource", "combined-depth", image_index=1),
        bridge.field("motion", "binding", r"pInMotionVectors\s*=\s*&motionResource", "render-pixels",
                     image_index=2, scale=[1, 1]),
        bridge.field("sr", "binding", r"pInOutput\s*=\s*&outputResource", "full-output", image_index=3),
        bridge.field("dimensions", "binding", r"InRenderSubrectDimensions\s*=", "color-extent"),
        bridge.field("reset", "binding", r"InReset\s*=\s*reset", "world-history-reset"),
        bridge.field("jitter", "binding", r"InJitterOffsetX\s*=\s*jitterX", "signed-render-pixel-jitter")
    ], java, jni, access)

    slot = {m[1]: m for m in re.finditer(r"\bSIRIS_FG_(\w+)\s*=\s*(\d+)", header.code)}
    count = int(slot["PARAM_COUNT"][2])
    require(int(slot["DEPTH_INVERTED"][2]) + 1 == count, "SIRIS: review FG float array")
    constants = []
    for key in ("VIEW_TO_CLIP", "CLIP_TO_VIEW", "CLIP_TO_PREV_CLIP", "PREV_CLIP_TO_CLIP",
                "JITTER", "MVEC_SCALE", "CAMERA_POS", "CAMERA_UP", "CAMERA_RIGHT", "CAMERA_FWD",
                "NEAR", "FAR", "FOV", "ASPECT", "RESET", "DEPTH_INVERTED"):
        hit = slot[key]
        offset = int(hit[2])
        bridge.find(r"\bSIRIS_FG_" + key + r"\b")
        java.find(r"(?:\.get\(p,\s*" + str(offset) + r"\)|p\[" + str(offset) + r"\]\s*=)")
        field = {"JITTER": "jitter", "MVEC_SCALE": "motion", "RESET": "reset",
                 "DEPTH_INVERTED": "depth"}.get(key, "camera")
        constants.append(header.field(field, "binding", hit, key.lower().replace("_", "-"),
                                      float_index=offset, byte_offset=4 * offset))
    java.sequence(r"long\[\]\s+images\s*=\s*VulkanAccess\.concat", r"describe\(combinedDepthView\)",
                  r"describe\(motionView\)", r"describe\(outputView\)", r"describe\(uiAlphaView\)")
    present.sequence(r"DlssUpscaler\.takeFrameGenParams", r"DlssUpscaler\.frameGenImages",
                     r"DlssNative\.present")
    surface.sequence(r"VulkanPresenter.foreignSwapchain\(", r"VulkanPresenter.stop\(",
                     r"VulkanPresenter.ownSwapchain\(", r"VulkanPresenter.present\(", r"this.acquireNextTexture\(")
    java.sequence(r"boolean ready = frameGenParamsReady", r"frameGenParamsReady = false",
                  r"!ready \|\| Minecraft.getInstance\(\).gui.screen\(\) != null", r"resetFrameGen = true",
                  r"frameGenParams\[" + slot["RESET"][2] + r"\] = 1.0F")
    jni.sequence(r"SIRIS_FG_PARAM_COUNT", r"siris_present\(", r"&fgImages\[0\]", r"&fgImages\[1\]",
                 r"&fgImages\[2\]", r"&fgImages\[3\]")
    bridge.sequence(r"eval\.pDepth\s*=", r"eval\.pMVecs\s*=", r"eval\.pHudless\s*=",
                    r"eval\.pUIAlpha\s*=", r"NGX_VK_EVALUATE_DLSSG\(")
    yield row("frame-generation", "Vulkan presentation pairs image views with the current frame camera constants.",
              {"pass": "dlss-g", "parameter_float_count": count, "image_descriptor": image}, constants + [
        bridge.field("depth", "binding", r"eval\.pDepth\s*=", "combined-depth", image_index=0),
        bridge.field("motion", "binding", r"eval\.pMVecs\s*=", "render-pixels", image_index=1),
        bridge.field("hudless", "binding", r"eval\.pHudless\s*=", "upscaled-world", image_index=2),
        bridge.field("ui", "binding", r"eval\.pUIAlpha\s*=", "optional-recomposition", image_index=3),
        java.field("camera", "algorithm", r"Matrix4d\s+fix\s*=", "flip-clip-y-and-normalize-depth"),
        java.field("history", "algorithm", r"frameGenParamsReady\s*=\s*false", "consume-parameters-once"),
        java.field("reset", "algorithm", r"!ready \|\| Minecraft.getInstance\(\).gui.screen", "reset-after-menu-or-missing-frame"),
        surface.field("pass", "algorithm", r"VulkanPresenter.foreignSwapchain", "own-swapchain-only-or-return-to-engine")
    ], jni, present, access)
    icons = int(java.find(r"ICON_RECTS\s*=\s*(\d+)")[1])
    java.sequence(r"count\s*=\s*Math\.min\(rects\.size\(\),", r"cost\s*<\s*bestCost",
                  r"setPipeline\(iconMotionPipeline\)")
    overlay.sequence(r"WorldAnchoredHud.addAnchor\(", r"!WorldAnchoredHud.active\(", r"WorldAnchoredHud.extractor\(")
    hud.sequence(r"DlssConfig.frameGeneration", r"VulkanPresenter.isRunning\(", r"getGuiScale\(",
                 r"renderer.endFrame\(", r"DlssUpscaler.refreshHudless\(", r"DlssUpscaler.patchIconMotion\(")
    yield row("gui", "World-space icons and ordinary GUI pixels use different presentation inputs.",
              {"pass": "ui", "stage": "ps"}, [
        render.field("layers", "binding", r"WorldAnchoredHud\.renderBeforeGui", "world-anchored-overlay"),
        hud.field("hudless", "algorithm", r"DlssUpscaler.refreshHudless", "refresh-after-world-anchored-elements"),
        java.field("motion", "algorithm", r"cost\s*<\s*bestCost", "projected-waypoint-motion-in-icon-rectangles",
                   max_rectangles=icons),
        java.field("ui", "algorithm", r"fragColor\s*=\s*frame\.a", "recover-premultiplied-ui-from-frame-and-world"),
        java.field("ui", "binding", r"uiAlphaTexture\s*=", "gui-alpha-output", **formats["uiAlpha"])
    ], java, overlay)


def _unity(src):
    bridge, ngx, pure, main = (File(src, p) for p in ("bridge.h", "ngx.cpp", "pure.h", "main.cpp"))
    hdrp, urp, early, pp1, pp2, builtin, waaagh, scs, kuro, hud = (
        File(src, f"{name}.cpp") for name in
        ("hdrp", "urp", "urp10", "ppv1", "ppv2", "builtin_taa", "waaagh", "scs", "kuro", "hudless"))
    main.sequence(r"InstallHdrpHooks\(", r"InstallUrpHooks\(", r"InstallPpv2Hooks\(", r"InstallPpv1Hooks\(",
                  r"InstallWaaaghHooks\(", r"InstallScsHooks\(", r"InstallHudless\(", r"InstallBuiltinTaa\(")
    ngx.sequence(r'SetResource\(p, "Color", f\.color\)', r'SetResource\(p, "Output", output\)',
                 r'SetResource\(p, "Depth", f\.depth\)', r'SetResource\(p, "MotionVectors", f\.mv\)',
                 r'p->Set\("Jitter\.Offset\.X", jitterX', r'p->Set\("Jitter\.Offset\.Y", jitterY',
                 r'p->Set\("MV\.Scale\.X", f\.exec\.mvScaleX', r'p->Set\("MV\.Scale\.Y", f\.exec\.mvScaleY',
                 r'p->Set\("Reset", reset', r'"DLSS\.Render\.Subrect\.Dimensions\.Width", f\.exec\.subW',
                 r'"DLSS\.Render\.Subrect\.Dimensions\.Height", f\.exec\.subH', r"g_ngx\.evaluate\(")
    common = ("dx11", "dx12", "vulkan")
    dispatch = {"dx11": r"Evaluate\(f,\s*\*feature,\s*g_ngx\.context",
                "dx12": r"Evaluate\(f,\s*\*feature,\s*list",
                "vulkan": r"Evaluate\(vk,\s*\*feature,\s*cmd"}
    dispatch = {api: ngx.find(pattern) for api, pattern in dispatch.items()}
    gap = float(ngx.find(r"gapMs\s*>\s*([\d.]+)f")[1])
    clamp = ngx.find(r"clamp\(f\.exec\.jitterX,\s*(-?[\d.]+)f,\s*([\d.]+)f")
    pure.find(r"return\s+clipTranslation\s*\*\s*static_cast<float>\(size\)\s*\*\s*0\.5f")
    bridge.find(r"kFlagMvLowRes\s*\|\s*kFlagDepthInverted")

    def rows(key, pipeline, apis, reason, fields, *files, title=None, **match):
        # The backend is a dispatch capability. It is not a claim that every
        # title on that engine has run the associated pass.
        for api in apis:
            yield _entry(key + "-" + api, title[1] if title else "Unity " + pipeline,
                         "Unity", api, GPL, files, reason,
                         {"pipeline": pipeline, "pass": key, **match}, fields,
                         game_id=title[0] if title else None)

    runtime = File(src, "runtime.cpp")
    runtime.sequence(r"il2cpp\.fieldFromName\(klass, name\)", r"il2cpp\.fieldOffset\(field\)",
                     r'"il2cpp_class_get_field_from_name"', r'"il2cpp_field_get_offset"',
                     r'"mono_class_get_field_from_name"', r'"mono_field_get_offset"',
                     r"size_t OptionalOffset\(", r"return ok \? offset : kNoField")
    yield _entry("managed-field-resolution", "Unity managed metadata", "Unity", None, GPL, [runtime],
                 "Member names are resolved against the active managed layout. A missing optional member stays absent.",
                 {"runtimes": ["IL2CPP", "Mono"]}, [
        runtime.field("managed_layout", "algorithm", r"il2cpp\.fieldOffset\(field\) - \(valueType \? kObjectHeader : 0\)",
                      "member-offset-relative-to-object-or-unboxed-value"),
        runtime.field("managed_layout", "algorithm", r"return ok \? offset : kNoField", "optional-member-absence")
    ])

    def reflected(file, prefix, mapping):
        result = []
        for name, field in mapping.items():
            hit = file.property(prefix + "." + name)
            result.append(file.field(field, "binding", hit, hit[1], binding="managed-field",
                                     optional="OptionalOffset" in hit[0]))
        return result

    def scale(file, variable):
        anchor = file.find(r"-static_cast<float>\(" + variable + r"W?\)")
        return file.field("motion", "algorithm", anchor, "negative-render-extent-on-both-axes",
                          input_units="uv", scale_signs=[-1, -1])

    for api, call in dispatch.items():
        yield from rows("ngx", "NGX", [api], "The selected command context receives one complete input set.", [
            ngx.field("sr", "binding", call, "native-evaluation"),
            ngx.field("sr", "binding", r'SetResource\(p, "Output"', "Output"),
            ngx.field("motion", "binding", r'p->Set\("MV\.Scale\.X"', "MV.Scale.XY"),
            ngx.field("jitter", "binding", r'p->Set\("Jitter\.Offset\.X"', "Jitter.Offset.XY"),
            ngx.field("reset", "binding", r'p->Set\("Reset"', "Reset"),
            ngx.field("color", "binding", r'SetResource\(p,\s*"Color"', "Color"),
            ngx.field("motion", "binding", r'SetResource\(p,\s*"MotionVectors"', "MotionVectors"),
            ngx.field("depth", "binding", r'SetResource\(p,\s*"Depth"', "Depth"),
            ngx.field("jitter", "algorithm", clamp, "clamped-pixel-offset",
                      bounds=[float(clamp[1]), float(clamp[2])]),
            ngx.field("reset", "algorithm", r"gapMs\s*>", "pass-reset-or-feature-gap", gap_ms=gap),
            ngx.field("dimensions", "binding", r'"DLSS\.Render\.Subrect\.Dimensions\.Width"', "input-subrect")
        ], main, bridge, ngx, protocol="ngx")
    vk = File(src, "ngx_vk.cpp")
    ngx.sequence(r"queued.mask = g_vulkan \? nullptr", r"VulkanResources\(cmd, f, vk\)",
                 r"VulkanFinish\(cmd, feature && Evaluate\(vk,")
    vk.sequence(r"image.aspect & kAspectDepth", r"kLayoutDepthReadOnly : kLayoutShaderReadOnly",
                r"kAccessPipelineBarrier, &image", r"ViewFor\(image.image, image.format, aspect\)",
                r"image.usage & kUsageStorage", r"image.usage & kUsageTransferDst.*image.samples > 1",
                r"WithoutSrgb\(target.format\) != target.format", r"out.exposure = nullptr",
                r"!pending.twin \|\| !evaluated", r"copy\(cmd, pending.twin->image")
    resources = []
    for member, role in (("color", "color"), ("depth", "depth"), ("mv", "motion"), ("output", "sr")):
        hit = vk.find(r"out\." + member + r" = [^\n]*g_vk.resources\[(\d+)\]")
        resources.append(vk.field(role, "binding", hit, "NGX-Vulkan-view", resource_index=int(hit[1])))
    yield from rows("vulkan-access", "Unity Vulkan", ["vulkan"],
                    "View creation tracks the image format and aspect. Vulkan omits exposure and reactive inputs.",
                    resources + [
        vk.field("color", "algorithm", r"WithoutSrgb\(target.format\)", "encoded-copy-for-srgb-target"),
        vk.field("sr", "algorithm", r"!pending.twin \|\| !evaluated",
                 "storage-image-or-copy-after-success", copy_requires=["transfer-destination", "single-sample"])],
                    vk, ngx)
    hdrp.sequence(r"native\(g_game\.color\)", r"native\(g_game\.depth\)", r"native\(g_game\.mv\)",
                  r"memcpy\(&f\.exec", r"IssueNgxEvent\(cmd,\s*&f\)")
    tnd = reflected(hdrp, "g_game", {"color": "color", "depth": "depth", "mv": "motion", "output": "sr",
                                     "initData": "dimensions", "execData": "jitter"})
    bridge.sequence(r"uint32_t inW, inH, outW, outH, quality, presets\[5\], flags, slot;",
                    r"int32_t reset;\s*float sharpness, mvScaleX, mvScaleY, jitterX, jitterY, preExposure;",
                    r"uint32_t subX, subY, subW, subH, invertX, invertY, slot;",
                    r"sizeof\(DLSSInit\) == 0x30 && sizeof\(DLSSExec\) == 0x38")
    for role, anchor, offsets in (
        ("reset", "int32_t reset;", [0]), ("motion", "mvScaleX, mvScaleY", [8, 12]),
        ("jitter", "jitterX, jitterY, preExposure", [16, 20]), ("dimensions", "subX, subY, subW, subH", [28, 32, 36, 40])):
        tnd.append(bridge.field(role, "binding", anchor, "context-execution-data",
                                member=hdrp.property("g_game.execData")[1], byte_offsets=offsets))
    yield from rows("hdrp-tnd", "HDRP TND", common, "The context supplies its own dispatch settings and texture references.",
                    tnd, hdrp, ngx, context="UpscalerDispatchParams")
    camera = reflected(hdrp, "g_cam", {"width": "dimensions", "height": "dimensions",
                                       "camera": "camera"})
    hdrp.sequence(r"cam\s*\+\s*g_cam\.jitter", r"cam\s*\+\s*g_cam\.width",
                  r"-static_cast<float>\(inW\)", r"-static_cast<float>\(inH\)", r"-jitter\[0\]", r"-jitter\[1\]")
    camera += [scale(hdrp, "in"), hdrp.field("jitter", "algorithm", hdrp.property("g_cam.jitter"),
                                           "negated-pixel-jitter", member=hdrp.property("g_cam.jitter")[1])]
    view = reflected(hdrp, "g_up", {"source": "color", "depth": "depth", "mv": "motion", "output": "sr"})
    hdrp.sequence(r"g_opt.reactiveMask && g_up.biasMask != kNoField", r"native\(g_up.biasMask\)")
    ngx.sequence(r'"DLSS.Input.Bias.Current.Color.Mask", f.mask', r'"FSR.reactive", f.mask')
    yield from rows("hdrp-reactive", "HDRP", ("dx11", "dx12"),
                    "Only an enabled and available color bias mask is forwarded to the temporal consumer.",
                    reflected(hdrp, "g_up", {"biasMask": "layers"}), hdrp, ngx)
    hdrp.sequence(r"camQuality >= 0.*g_up.drsQuality", r"settings\[g_up.drsForce\] = 1",
                  r"g_up.drsPercent\) = 100.0f \* RenderFraction", r"width \* fraction \+ 0.5f",
                  r"put\(g_up.optW, renderW\)", r"put\(g_up.optMaxW, width\)", r"put\(g_up.optMinW, renderW\)")
    yield from rows("hdrp-sizing", "HDRP", common,
                    "The settings query returns a rounded render target and a separate native maximum.",
                    reflected(hdrp, "g_up", {"drsQuality": "sr", "drsForce": "dimensions", "drsPercent": "dimensions",
                                               "optW": "dimensions", "optH": "dimensions", "optMaxW": "dimensions",
                                               "optMaxH": "dimensions", "optMinW": "dimensions", "optMinH": "dimensions"}) + [
        hdrp.field("sr", "algorithm", r"camQuality >= 0", "per-camera-override-otherwise-pipeline-quality"),
        hdrp.field("dimensions", "algorithm", r"put\(g_up.optMinW, renderW\)", "minimum-is-requested-render-size")], hdrp)
    hdrp.sequence(r"native\(g_up\.source\)", r"native\(g_up\.depth\)", r"native\(g_up\.mv\)",
                  r"native\(g_up\.output\)", r"cam\s*\+\s*g_cam\.viewport")
    for kind, hook in (("dlss", r"\bBridgeDlss\("), ("fsr2", r"\bHookedFsr2Render\("),
                       ("stp", r"return\s+doDlssPass\(")):
        fields = camera + view + reflected(hdrp, "g_cam", {"viewport": "dimensions", "reset": "reset"})
        if kind != "fsr2":
            fields += reflected(hdrp, "g_up", {"dlssReset": "reset", "dlssExposure": "color"})
        fields.append(hdrp.field("pass", "binding", hook, kind))
        yield from rows("hdrp-" + kind, "HDRP", common,
                        "Camera render dimensions and the final viewport are tracked separately.",
                        fields, hdrp, ngx, output_extent="finalViewport", via_dlss_pass=kind == "stp")
    handles = reflected(hdrp, "g_taa", {"source": "color", "destination": "sr", "depth": "depth", "mv": "motion",
                                         "reset": "reset"})
    handles.append(hdrp.field("reset", "binding", r'FieldClass\(dataClass, "parameters"\), "resetPostProcessingHistory"',
                              "parameters.resetPostProcessingHistory", binding="managed-field", fallback=True))
    hdrp.sequence(r"g_taa\.runsTaau\s*!=\s*kNoField", r"native\(g_taa\.source\)", r"native\(g_taa\.depth\)",
                  r"native\(g_taa\.mv\)", r"taau\s*\?.*g_taa\.viewport.*renderRect")
    hdrp.sequence(r"float renderRect.*g_cam\.width", r"g_cam\.height", r"data\[g_taa\.runsTaau\]",
                  r"data \+ g_taa\.viewport\) : renderRect")
    for mode, extent in (("taa", "render-size"), ("taau", "finalViewport")):
        # The TAA data owns the upscale viewport. Plain TAA still writes at the render extent.
        selection = [hdrp.field("pass", "binding", hdrp.property("g_taa.runsTaau"), "runsTAAU",
                                binding="managed-field", optional=True, expected=mode == "taau", when_missing=False)]
        if mode == "taau":
            selection.append(hdrp.field("dimensions", "binding", r'g_taa\.viewport = .*FieldOffset\(dataClass, "finalViewport"',
                                        "finalViewport", binding="managed-field", owner="TemporalAntiAliasingData"))
        yield from rows("hdrp-" + mode, "HDRP", common,
                        "The temporal render graph selects its output from the TAAU flag.",
                        handles + camera + selection,
                        hdrp, ngx, output_extent=extent)

    urp.sequence(r"jm\s*=.*g_urp\.jitter", r"g_urp\.taaSettings\s*\+\s*g_urp\.resetFrames",
                 r"UrpJitterPixels\(jm\[12\],\s*w\)", r"UrpJitterPixels\(jm\[13\],\s*h\)")
    urp.sequence(r"desc \+ g_urp\.descW", r"desc \+ g_urp\.descH", r"ow = upscale \?.*g_urp\.pixelW.*: w",
                 r"oh = upscale \?.*g_urp\.pixelH.*: h", r"ResolveCameraData\(cameraData, true\)",
                 r'FindClass\(ns, "UniversalCameraData"\)', r'FindClass\(ns, "CameraData"\)',
                 r"InstallUrp14Taa\(oldCameraData\)", r"ResolveCameraData\(cameraData, false\)",
                 r"InstallUrp17Compat\(cameraData\)")
    yield _entry("urp-camera-layout", "Unity URP camera data", "Unity", None, GPL, [urp],
                 "URP camera records have different owners. Pixel dimensions are output dimensions only during upscaling.",
                 {"pipeline": "URP", "input_extent": "cameraTargetDescriptor", "native_output": "render-size",
                  "upscale_output": ["pixelWidth", "pixelHeight"]},
                 reflected(urp, "g_urp", {"descW": "dimensions", "descH": "dimensions"}) + [
        urp.field("managed_layout", "algorithm", r"ResolveCameraData\(cameraData, true\)",
                  "camera-data-value-type", versions="URP 14-16", owner="CameraData"),
        urp.field("managed_layout", "algorithm", r"ResolveCameraData\(cameraData, false\)",
                  "universal-camera-data-object", versions="URP 17", owner="UniversalCameraData",
                  modes=["render-graph", "compatibility"]),
        urp.field("dimensions", "algorithm", r"ow = upscale \?", "use-camera-pixels-only-when-upscaling")
    ])
    frame = reflected(urp, "g_urp", {"camera": "camera", "desc": "dimensions", "pixelW": "dimensions",
                                      "pixelH": "dimensions", "resetFrames": "reset"})
    frame += [scale(urp, "w"), urp.field("jitter", "algorithm", urp.property("g_urp.jitter"),
                                         "clip-translation-to-render-pixels", indices=[12, 13], factor=0.5)]
    urp.sequence(r"g_stp\.inColor\)", r"g_stp\.inDepth\)", r"g_stp\.inMotion\)",
                 r"g_stp\.pending\s*=\s*nullptr", r"g_stp\.output\)")
    yield from rows("urp-stp", "URP", common,
                    "The setup pass provides inputs and the final temporal pass provides the output.",
                    frame + reflected(urp, "g_stp", {"inColor": "color", "inDepth": "depth",
                                                      "inMotion": "motion", "output": "sr"}),
                    urp, pure, ngx)
    graph = reflected(urp, "g_urpTaa", {"src": "color", "dst": "sr", "depth": "depth", "mv": "motion"})
    urp.sequence(r"g_urpTaa\.src\)", r"g_urpTaa\.depth\)", r"g_urpTaa\.mv\)", r"g_urpTaa\.dst\)",
                 r"g_up17\.pending\s*=\s*f", r"g_up17\.lastSource\s*\?", r"FsrAttachment\(ctx\)")
    yield from rows("urp-graph-taa", "URP RenderGraph", common,
                    "TAA binds color, depth and velocity through resolved graph handles.", frame + graph, urp, pure, ngx)
    for api in common:
        yield from rows("urp-graph-upscale", "URP RenderGraph", [api],
                        "The later spatial pass uses the temporal inputs saved for that camera.",
                        frame + graph + reflected(urp, "g_up17", {"fsrSrc": "color"}), urp, pure, ngx,
                        destination="bound-rtv" if api == "dx11" else "graph-attachment")
    urp.sequence(r"\bTaa14Renderer\(\)", r"g_urp14\.depthCopy\s*!=\s*kNoField",
                 r"g_urp14\.depthAttachment\)", r"RtHandleNative\(source\)", r"TextureRef\(mv\)",
                 r"RtHandleNative\(destination\)")
    urp.sequence(r'OptionalOffset\(universalRenderer, "m_CameraDepthAttachment"',
                 r'FieldOffset\(universalRenderer, "m_ActiveCameraDepthAttachment"')
    legacy = frame + [
        urp.field("color", "binding", r"RtHandleNative\(source\)", "source-RTHandle"),
        urp.field("motion", "binding", r"f->mv\s*=\s*TextureRef\(mv\)", "motion-argument"),
        urp.field("depth", "algorithm", r"g_urp14\.depthCopy\s*!=\s*kNoField", "copy-before-camera-attachment",
                  choices=[urp.property("g_urp14.depthCopy")[1], "m_CameraDepthAttachment",
                           "m_ActiveCameraDepthAttachment"])]
    for key, anchor in (("14-16", "URP 14-16 TAA"), ("17-compat", "URP 17 Compatibility Mode TAA")):
        yield from rows("urp-" + key, "URP Compatibility", common,
                        "The renderer chooses a readable depth copy before its camera attachment.",
                        legacy + [urp.field("pass", "binding", re.escape(anchor), "temporal-pass")],
                        urp, pure, ngx)
    urp.sequence(r"g_urpUp.armed = g_urpUp.pending != nullptr", r"g_urpUp.pending = nullptr",
                 r"g_urpUp.lastSource \? g_urpUp.lastSource : source", r"f->output = RtHandleNative\(destination\)",
                 r"g_urpUp.cdFilter\) == kCameraFilterFsr", r"g_urpUp.cdScale\) < 0.99f",
                 r"g_urpUp.pending = f", r"IssueCopyEvent\(cmd, f->output, f->color\)")
    yield from rows("urp-compat-upscale", "URP Compatibility", common,
                    "A camera filtered for FSR defers temporal output to the next armed EASU blit.",
                    legacy + reflected(urp, "g_urpUp", {"cdScale": "dimensions", "cdScaling": "dimensions",
                                                        "cdFilter": "sr"}) + [
        urp.field("color", "algorithm", r"g_urpUp.lastSource \?", "last-intermediate-or-blit-source"),
        urp.field("sr", "binding", r"f->output = RtHandleNative\(destination\)", "EASU-blit-destination")],
                    urp, pure, ngx, scale_below=0.99)
    urp.sequence(r"type == kRenderTypeBase", r"RememberOverlay\(camera\)", r"LendPost\(cd\)",
                 r"g_stack.msaa\) > 1", r"g_stack.filter\) == kCameraFilterStp", r"g_stack.history == kNoField",
                 r'FieldOffset\(cameraData, "taaPersistentData"', r"!IsStackOverlay\(camera\)",
                 r"!ortho \|\| fabsf\(size - half\) > 0.02f \* half")
    yield from rows("urp-stack", "URP Camera Stack", common,
                    "The base camera owns temporal history. Only pixel-aligned orthographic UI can move to an overlay.",
                    reflected(urp, "g_stack", {"history": "history", "renderType": "camera", "resolveFinal": "layers"}) + [
        urp.field("history", "binding", r'FieldOffset\(cameraData, "taaPersistentData"', "taaPersistentData", fallback=True),
        urp.field("ui", "algorithm", r"!ortho \|\| fabsf\(size - half\)", "camera-canvas-to-overlay",
                  half_height_tolerance=0.02)], urp)
    urp.sequence(r"IssueSliceCaptureEvent\(", r"f->slices\s*=\s*true", r"data\[g_postless\.finalSrgb\]",
                 r"f->flipOutput\s*=\s*true")
    postless = reflected(urp, "g_postless", {"mvCamera": "camera", "mvDepth": "depth", "bloomColor": "color"})
    yield from rows("urp-postless", "URP", ["dx11"], "The motion pass captures slices before the final blit.",
                    frame + postless + [urp.field("sr", "algorithm", r"f->flipOutput\s*=\s*true",
                                                  "flip-final-target-unless-srgb-conversion")], urp, pure, ngx)

    early.sequence(r"U10Run\([^;]*g_u10\.depthId", r"g_u10\.jx\s*\*", r"Blit\(cmd,\s*depthSrc",
                   r"IssueNgxEvent\(cmd,\s*&f\)")
    yield from rows("urp-10-13", "URP 10-13", ("dx11", "dx12"),
                    "The forced temporal filter copies the post-process input and rebuilds velocity.", [
        early.field("color", "binding", early.property("g_u10.source"), early.property("g_u10.source")[1]),
        early.field("depth", "binding", r'"_CameraDepthTexture"', "_CameraDepthTexture"),
        early.field("motion", "algorithm", r"g_u10\.mv\s*=\s*NewTexture", "rebuild-with-optional-object-motion"),
        early.field("jitter", "algorithm", r"g_u10\.jx\s*\*", "rescale-negative-jitter-to-active-grid"),
        scale(early, "w")], early, ngx)
    early.sequence(r'PpFillRebuild\([^\n]*"COCOON"', r"g_cocoon\.motionCamera\s*==\s*camera",
                   r"g_cocoon\.motionFrame\s*==", r"f\.mv\s*=\s*TextureRef\(g_cocoon\.motion\)")
    yield from rows("cocoon", "URP", ["dx11"], "Only matching camera and frame motion can augment camera reprojection.",
                    reflected(early, "g_cocoon", {"colorBackRt": "color", "depthBackRt": "depth"}) + [
                        early.field("motion", "algorithm", r"g_cocoon\.motionFrame\s*==", "camera-and-frame-match")],
                    early, title=("cocoon", "COCOON"))


    properties = File(src, "unity.cpp")
    properties.sequence(r"g_gt.mvId = ShaderPropertyId\(g_opt.ppMotionVectors\)",
                        r"g_gt.depthId = ShaderPropertyId\(g_opt.ppDepth\)")
    defaults = []
    for member, field in (("ppMotionVectors", "motion"), ("ppDepth", "depth")):
        hit = bridge.find(r'\b' + member + r'\[\d+\]\s*=\s*"([^"]+)"')
        defaults.append(bridge.field(field, "binding", hit, hit[1], binding="global-texture", configurable=True))
    pp1.sequence(r"kRendererD3D11.*kRendererD3D12.*kRendererVulkan", r"TextureInput\(source,",
                 r"TextureInput\(destination,", r"GlobalTexture\(g_gt\.mvId", r"GlobalTexture\(g_gt\.depthId",
                 r"ow == w && oh == h", r"mw >= w && mh >= h", r"dw >= w && dh >= h",
                 r"if \(mvOk && depthOk\)", r"-jitter\[0\] \* static_cast<float>\(w\)",
                 r"-jitter\[1\] \* static_cast<float>\(h\)", r"self\[g_pp1\.reset\] = 0")
    yield from rows("ppv1", "Built-in PPv1", common,
                    "Equal color extents and covering motion and depth are required at the TAA call.",
                    defaults + reflected(pp1, "g_pp1", {"reset": "reset"}) + [
        pp1.field("color", "binding", r"TextureInput\(source,", "source-argument"),
        pp1.field("sr", "binding", r"TextureInput\(destination,", "destination-argument"),
        pp1.field("jitter", "algorithm", pp1.property("g_pp1.jitter"), "negative-uv-jitter-to-render-pixels",
                  member=pp1.property("g_pp1.jitter")[1]),
        pp1.field("dimensions", "algorithm", r"ow == w && oh == h", "same-size-active-rect"),
        scale(pp1, "w")], pp1, ngx, properties)

    pp2.sequence(r"if \(VulkanRenderer\(\)\)", r"if \(Renderer\(\) == kRendererD3D12\)",
                 r"-jitter\[0\],", r"-jitter\[1\],", r"QueuePpCopy\(cmd,", r"g_gt.mvNamed", r"g_gt.depthNamed")
    camera = reflected(pp2, "g_pp", {"reset": "reset", "source": "color", "destination": "sr"}) + [
        scale(pp2, "w"), pp2.field("jitter", "algorithm", pp2.property("g_pp.jitter"), "negative-pixel-jitter",
                                   member=pp2.property("g_pp.jitter")[1])]
    ps = pp2.find(r"PSGetShaderResources\((\d+),\s*(\d+),\s*srv\)")
    pp2.sequence(r"f\.color = color", r"f\.output = color", r"PSGetShaderResources",
                 r"d.Width < f.init.inW \|\| d.Height < f.init.inH", r"R16G16_TYPELESS.*R16G16_SINT",
                 r"R32G32_TYPELESS.*R32G32_SINT", r"D3D11_BIND_DEPTH_STENCIL", r"!f.mv && twoChannel",
                 r"f.depth = f.depthGlobal", r"!f.depth && f.orthographic && f.mv && .*FlatDepth")
    yield from rows("ppv2", "Built-in PPv2", ["dx11"],
                    "Capture brackets the original TAA draw. Named overrides take priority over its bound resources.",
                    camera + defaults + [
        pp2.field("color", "binding", r"f\.color = color", "pre-temporal-output-target"),
        pp2.field("sr", "binding", r"f\.output = color", "post-temporal-output-target"),
        pp2.field("motion", "algorithm", ps, "first-covering-two-channel-srv", families=["R16G16", "R32G32"]),
        pp2.field("depth", "algorithm", r"D3D11_BIND_DEPTH_STENCIL", "first-covering-depth-view-then-global",
                  flat_fallback="orthographic-with-motion-only")],
                    pp2, ngx, properties, stage="ps", srv_start=int(ps[1]), srv_count=int(ps[2]))
    pp2.sequence(r"Copy\(cmd, source,", r"Blit\(cmd, RtiOf\(kMotionVectors", r"Blit\(cmd, RtiOf\(kDepth",
                 r"Copy\(cmd, destination, out\)", r"IssueNgxEvent\(cmd,", r"Copy\(cmd, out, destination\)")
    copies = []
    for member, field in (("color", "color"), ("mv", "motion"), ("depth", "depth"), ("output", "sr")):
        ref = pp2.find(r"f\." + member + r"\s*=\s*TextureRef\(t->tex\[(\d+)\]\)")
        copies.append(pp2.field(field, "binding", ref, "plugin-copy", texture_index=int(ref[1])))
    yield from rows("ppv2", "Built-in PPv2", ["dx12"],
                    "The command buffer copies plugin textures and returns the result to the original destination.",
                    camera + copies, pp2, ngx)

    builtin.sequence(r"PreFireOnPreCull\(", r"Halton\(i, 2\) - 0.5f.*Halton\(i, 3\) - 0.5f",
                     r"PreFireOnPostRender\(", r"TextureInput\(g_bt.in,", r"TextureInput\(g_bt.out,",
                     r"GlobalTexture\(g_gt.mvId", r"GlobalTexture\(g_gt.depthId",
                     r"!mv && depth && g_bt.getView.*kRendererD3D11.*kRendererD3D12",
                     r"-g_bt.jitterX, -g_bt.jitterY", r"g_bt.prevCamera != camera \|\| g_bt.prevBody != g_bt.body",
                     r"rebuild && FillRebuild\(")
    for api in common:
        fields = defaults + [scale(builtin, "w"),
            builtin.field("color", "binding", r"TextureInput\(g_bt.in,", "post-render-camera-input"),
            builtin.field("sr", "binding", r"TextureInput\(g_bt.out,", "post-render-camera-output"),
            builtin.field("jitter", "algorithm", r"Halton\(i, 2\)", "centered-halton-before-culling",
                          bases=[2, 3], evaluation_signs=[-1, -1]),
            builtin.field("history", "algorithm", r"g_bt.prevCamera != camera", "reseed-on-camera-or-body-change")]
        if api != "vulkan":
            fields.append(builtin.field("motion", "algorithm", r"rebuild && FillRebuild\(",
                                        "missing-motion-from-depth-and-view", align_previous_jitter=True))
        yield from rows("builtin-forced", "Built-in", [api],
                        "The forced temporal path brackets camera culling and post-render.", fields, builtin, ngx, properties)

    waaagh.sequence(r"StopNaNInput\(", r"ref\(g_wa\.depth\)", r"ref\(g_wa\.mv\)",
                    r"UrpJitterPixels\(jm\[12\]", r"UrpJitterPixels\(jm\[13\]", r"IssueNgxEvent\(",
                    r'"Owlcat.Runtime.Visual.Waaagh"')
    graph = reflected(waaagh, "g_wa", {"source": "color", "destination": "sr", "mv": "motion",
                                         "depth": "depth", "history": "history", "jitterMatrix": "jitter",
                                         "camera": "camera", "renderSize": "dimensions"})
    yield from rows("waaagh", "Owlcat Waaagh", ["dx11"],
                    "The game camera buffer and its temporal graph provide inputs for both native and scaled output.",
                    graph + [scale(waaagh, "w"),
        waaagh.field("jitter", "algorithm", r"UrpJitterPixels\(jm\[12\]", "clip-translation-to-render-pixels",
                     indices=[12, 13], factor=0.5),
        waaagh.field("color", "algorithm", r"up.on \? StopNaNInput", "use-sanitized-input-when-upscaling")],
                    waaagh, pure, ngx, title=("warhammer-40000-rogue-trader", "Warhammer 40,000: Rogue Trader"))
    scs.sequence(r"plain\[15\] != 0.0f", r"ref\(color\), ref\(depth\), nullptr, nullptr, ref\(output\)",
                 r"GpuJitterPixels\(", r"FillRebuild\(", r"ScsObjectMotion\(", r"IssueRebuildEvent\(",
                 r"IssueNgxEvent\(", r'"SadCatStudios.Rendering"')
    scene = reflected(scs, "g_scs", {"camera": "camera", "size": "dimensions", "view": "camera",
                                       "proj": "camera", "nonJittered": "camera"})
    yield from rows("scs", "Sad Cat Studios", ["dx11"],
                    "Perspective cameras reconstruct motion from depth and optionally apply mover IDs.",
                    scene + [scs.field(field, "binding", r"ref\(" + arg + r"\)", arg + "-argument",
                                       member=scs.property("g_scs.texture")[1])
                             for arg, field in (("color", "color"), ("depth", "depth"), ("output", "sr"))] + [
        scs.field("motion", "algorithm", r"FillRebuild\(", "camera-motion-then-optional-object-motion"),
        scs.field("jitter", "algorithm", r"GpuJitterPixels\(", "difference-of-gpu-projections")],
                    scs, ngx, title=("replaced", "REPLACED"))

    kuro.sequence(r"return r == kRendererD3D11 \|\| r == kRendererD3D12", r"from = \"_CameraDepthTexture\"",
                  r"Alive\(t\)", r"s.handle\[2\]", r"k.motionFrame == FrameNow\(\)", r"MotionOf\(s, a,",
                  r"mv = k.ownMv", r'f.source = "Kuro URP TAA"', r"UrpJitterPixels\(jitter\[12\]",
                  r"Renderer\(\) != kRendererD3D11", r"TextureRef\(k.ownMv\)", r'-UrpJitterPixels\(k.shiftX',
                  r"TextureRef\(k.defMv\)", r'FillMotion\(f, cmd, camera, "Kuro URP deferred"')
    choices = kuro.find(r"names\[\]\s*=\s*\{([^}]+)\}")
    common_kuro = reflected(kuro, "k", {"reset": "reset"}) + [scale(kuro, "w"),
        kuro.field("history", "binding", r'k.history = need\(cameraData, "taaPersistentData"', "taaPersistentData"),
        kuro.field("jitter", "algorithm", r"UrpJitterPixels\(jitter\[12\]", "clip-translation-to-render-pixels",
                   indices=[12, 13], factor=0.5)]
    yield from rows("kuro-taa", "Kuro URP", ("dx11", "dx12"),
                    "The temporal pass uses a live texture, third target or motion handle from the current frame.",
                    common_kuro + [
        kuro.field("color", "binding", r"color = TextureOf\(s.handle\[0\]", "input-handle", argument_index=0),
        kuro.field("sr", "binding", r"output = TextureOf\(s.handle\[1\]", "output-handle", argument_index=1),
        kuro.field("motion", "algorithm", r"MotionOf\(s, a,", "texture-then-target-then-current-motion-pass",
                   fallback="reconstruction"),
        kuro.field("depth", "algorithm", choices, "resolve-first-live-handle",
                   choices=re.findall(r'"([^"]+)"', choices[1]) + ["_CameraDepthTexture"])], kuro, pure, ngx)
    yield from rows("kuro-force", "Kuro URP", ["dx11"],
                    "Forced anti-aliasing uses temporary color and reconstructed motion targets.", [
        kuro.field("color", "binding", r"TextureRef\(k.in\)", "temporary-input"),
        kuro.field("depth", "algorithm", r"TextureRef\(depthRt,", "selected-depth-attachment-or-copy"),
        kuro.field("motion", "algorithm", r"TextureRef\(k.ownMv\)", "forced-reconstruction"),
        kuro.field("jitter", "algorithm", r"-UrpJitterPixels\(k.shiftX", "negated-camera-shift")], kuro, pure, ngx)
    yield from rows("kuro-deferred", "Kuro URP", ("dx11", "dx12"),
                    "The deferred pass reconstructs velocity into its own texture before scaling.",
                    common_kuro + [
        kuro.field("color", "binding", r"TextureRef\(k.defIn\)", "deferred-copy"),
        kuro.field("sr", "binding", r"TextureRef\(k.defOut\)", "deferred-output"),
        kuro.field("depth", "binding", r"TextureRef\(depth, !di.depthLike\), TextureRef\(k.defMv", "depth-argument"),
        kuro.field("motion", "algorithm", r'FillMotion\(f, cmd, camera, "Kuro URP deferred"',
                   "deferred-reconstruction")], kuro, pure, ngx)


    hud.sequence(r"CaptureD3D12\(slot\)", r"CaptureD3D11\(slot\)",
                 r"current.texture && previous.texture && previous.frame \+ 1 == frame")
    ngx.sequence(r"if \(!g_vulkan\)", r'"Opti.Hudless".*HudlessForEvaluate', r'"Opti.Hudless.Flip"')
    yield from rows("hudless", "HUD-less capture", ("dx11", "dx12"),
                    "Two consecutive frames must supply textures before evaluation receives the current one.", [
        hud.field("hudless", "algorithm", r"previous.frame \+ 1 == frame", "consecutive-pre-ui-captures"),
        ngx.field("hudless", "binding", r'"Opti.Hudless".*HudlessForEvaluate', "Opti.Hudless"),
        ngx.field("layers", "binding", r'"Opti.Hudless.Flip"', "Opti.Hudless.Flip")], hud, ngx)
    instances = File(src, "instancemv.cpp")
    instances.sequence(r"HookedRenderInstanced\(", r"t.frame == frame - 1", r"t.previous.clear\(",
                       r"CameraShift\(camera, frame,", r"Match\(t, m,", r"j >= 0 \? t.previous\[j\] : in\[i\]",
                       r"g_im.orig\(rparams, mesh, submesh, handed, pairLayout")
    pair = instances.find(r"pairLayout\[\d+\]\s*=\s*\{\s*(\d+),\s*(\d+),\s*(\d+),\s*-1\s*\}")
    yield from rows("instance-motion", "RenderMeshInstanced", common,
                    "The managed draw replaces the matrix layout before backend submission.",
                    reflected(instances, "g_im", {"camera": "camera", "motionMode": "motion"}) + [
        instances.field("history", "binding", pair, "current-and-previous-instance-matrices",
                        stride_bytes=int(pair[1]), matrix_offsets=[int(pair[2]), int(pair[3])]),
        instances.field("motion", "algorithm", r"Match\(t, m,", "match-transforms-with-camera-shift",
                        require_previous_frame=True, unmatched="reuse-current")], instances)
    yield from _unity_compute(src, rows, ngx, bridge)
    yield from _unity_hints(src)


def _unity_compute(src, rows, ngx, bridge):
    mv, boxes, obj, rectify, alpha = (File(src, name + ".hlsl") for name in
                                     ("mvrebuild", "boxmotion", "objmotion", "rectify", "restorealpha"))
    fix, movers, restore = (File(src, name + ".cpp") for name in ("mvfix", "objmotion", "alpha"))
    build = File(src, "build.bat")
    build.sequence(r"kMvRebuildCs .*mvrebuild.hlsl", r"LATE_DEPTH=1 .*kMvRebuildLateCs .*mvrebuild.hlsl")
    fix.sequence(r"CreateComputeShader\(kMvRebuildLateCs", r"DXGI_FORMAT_R16G16_FLOAT", r"DXGI_FORMAT_R32_FLOAT",
                 r"depthSrv, mvSrv, lateSrv", r"o->mvUav11, o->depthUav11",
                 r"CSSetConstantBuffers\(0, 1,", r"CSSetShaderResources\(0, 3,", r"CSSetUnorderedAccessViews\(0, 2,",
                 r"Dispatch\(", r"D3D12_DESCRIPTOR_RANGE_TYPE_SRV, 2, 0", r"D3D12_DESCRIPTOR_RANGE_TYPE_UAV, 2, 0",
                 r"pd.CS = \{ kMvRebuildCs", r"u.Format = DXGI_FORMAT_R16G16_FLOAT",
                 r"u.Format = DXGI_FORMAT_R32_FLOAT", r"SetComputeRoot32BitConstants\(0,",
                 r"SetComputeRootDescriptorTable\(1, gpu\)", r"Dispatch\(")
    mv.find(r"float4 P0;\s*float4 P1;\s*float4 M0, M1, M2;\s*float4 Q0, Q1, Q3;\s*"
            r"uint width, height, keepObjects, useLate;\s*float4 Fix;\s*float4 P2;")
    mv.sequence(r"#ifdef LATE_DEPTH", r"\bLate\s*:\s*register", r"covered = late >", r"mv = raw - Fix.xy",
                r"ndc - clip.xy / clip.z", r"float2\(0.5 \* d.x, -0.5 \* d.y\)", r"Fix.w > 0.0 && all\(raw == 0.0\)",
                r"!keepObjects \|\| covered \|\| missing", r"OutMotion\[id.xy\] = mv", r"OutDepth\[id.xy\] = z")
    gates = mv.find(r"off <= ([\d.]+) \+ Fix.z \* length\(camera \* size\) \|\| off >= ([\d.]+)")
    for api in ("dx11", "dx12"):
        inputs = ["Depth", "Motion"] + (["Late"] if api == "dx11" else [])
        layout = _cs_bindings(mv, fix, inputs, ["OutMotion", "OutDepth"], "Constants")
        for bank, slots in layout["bindings"].items():
            require(list(slots.values()) == list(range(len(slots))), f"{api}: changed rebuild {bank} layout")
        fields = [
            mv.field("depth", "binding", mv.register("Depth", "t")[0], "render-depth", bank="srv", words=[0]),
            mv.field("motion", "binding", mv.register("Motion", "t")[0], "optional-motion", bank="srv",
                     words=[1], view_formats=[34, 16]),
            mv.field("camera", "binding", mv.register("Constants", "b")[0], "reprojection-coefficients",
                     bank="constant-buffer", words=[0, 0, 32, 80, 160],
                     byte_offsets=dict(projection=0, view_delta=32, previous_projection=80, extra_projection=160)),
            mv.field("dimensions", "binding", r"uint width, height", "render-grid", bank="constant-buffer",
                     words=[0, 128, 132]),
            mv.field("motion", "algorithm", gates, "keep-distinct-object-motion-otherwise-use-camera",
                     correction_offset=144, minimum_pixels=float(gates[1]), relative_factor_offset=152,
                     maximum_pixels=float(gates[2]), zero_is_missing_flag_offset=156),
            mv.field("motion", "binding", mv.register("OutMotion", "u")[0], "reconstructed-motion",
                     bank="uav", words=[0], fmt=34, units="uv", direction="current-minus-previous", y_axis="down"),
            mv.field("depth", "binding", mv.register("OutDepth", "u")[0], "resolved-depth",
                     bank="uav", words=[1], fmt=41)]
        if api == "dx11":
            fields.extend([
                mv.field("depth", "binding", mv.register("Late", "t")[0], "optional-late-depth", bank="srv", words=[2]),
                mv.field("depth", "algorithm", r"covered = late >", "select-nearer-late-surface-and-rebuild-motion",
                         coverage_ratio=float(mv.find(r"covered = late > z \* ([\d.]+)")[1]))])
        yield from rows("rebuild", "Motion reconstruction", [api],
                        "Projection coefficients and depth reconstruct camera velocity on the active grid.",
                        fields, mv, fix, build, **layout)

    fix.sequence(r"depthSrv, gBox11.objectsSrv, idsSrv", r"CSSetShaderResources\(0, 3, srv\)",
                 r"CSSetShader\(gBox11.cs", r"CSSetConstantBuffers\(0, 1,", r"Dispatch\(")
    boxes.sequence(r"Ids\[id.xy\].a", r"seen > 0 && seen <= count", r"InBox\(seen - 1, view\)",
                   r"Objects\[i \* 8 \+ 6\].w", r"InBox\(i, view\)")
    maximum = int(bridge.find(r"kMaxBoxes\s*=\s*(\d+)")[1])
    layout = _cs_bindings(boxes, fix, ["Depth", "Objects", "Ids"], ["Motion"], "Constants")
    yield from rows("box-motion", "Mover boxes", ["dx11"],
                    "An optional object ID narrows the bounds search in the reconstructed camera view.", [
        boxes.field("depth", "binding", boxes.register("Depth", "t")[0], "render-depth", bank="srv"),
        boxes.field("motion", "binding", boxes.register("Objects", "t")[0], "view-to-object-and-previous-transform",
                    rows_per_object=8, row_bytes=16, max_objects=maximum),
        boxes.field("layers", "binding", boxes.register("Ids", "t")[0], "optional-one-based-object-id",
                    channel="alpha", fmt=10),
        boxes.field("motion", "algorithm", r"InBox\(seen - 1, view\)", "project-matching-bounds-to-previous-clip"),
        boxes.field("motion", "binding", boxes.register("Motion", "u")[0], "patched-motion", bank="uav", fmt=34)],
                    boxes, bridge, fix, **layout)

    movers.sequence(r"uv.Format = sv.Format = DXGI_FORMAT_R8G8_UNORM",
                    r"depthSrv, mvSrv, g_omGpu.objectsSrv, beforeSrv", r"CSSetShaderResources\(0, 4,",
                    r"CSSetUnorderedAccessViews\(0, 2,", r"CSSetConstantBuffers\(0, 1,", r"Dispatch\(")
    obj.sequence(r"uint b = i \* 8", r"mv = kNoHistory", r"reflected = Reflected\(view\)",
                 r"FastBefore\(", r"OutMotion\[id.xy\]", r"OutMoving\[id.xy\]")
    decay = obj.find(r"Before\[id.xy\].y - ([\d.]+) / ([\d.]+)")
    layout = _cs_bindings(obj, movers, ["Depth", "Motion", "Objects", "Before"],
                          ["OutMotion", "OutMoving"], "Constants")
    yield from rows("vr-motion", "VR object motion", ["dx11"],
                    "Per-eye transforms update motion and track fast or reflected objects for the following frame.", [
        obj.field("depth", "binding", obj.register("Depth", "t")[0], "eye-depth"),
        obj.field("motion", "binding", obj.register("Motion", "t")[0], "eye-motion", view_formats=[34, 16]),
        obj.field("history", "binding", obj.register("Before", "t")[0], "previous-motion-mask", fmt=49),
        obj.field("motion", "algorithm", r"mv = kNoHistory", "invalidate-untracked-or-fast-previous-pixels",
                  sentinel=float(obj.find(r"kNoHistory\s*=\s*([\d.]+)")[1]), rows_per_object=8),
        obj.field("motion", "binding", obj.register("OutMotion", "u")[0], "eye-object-motion", format_from="Motion"),
        obj.field("layers", "binding", obj.register("OutMoving", "u")[0], "movement-and-persistence", fmt=49),
        obj.field("history", "algorithm", decay, "decay-previous-persistence", decrement=float(decay[1])/float(decay[2]))],
                    obj, movers, title=("beat-saber", "Beat Saber"), **layout)

    ngx.sequence(r"if \(g_d3d12 \|\| g_vulkan\)", r"CopySlice\(g_ngx.context, in,", r"e.depth = g_slices.depth\[s\]",
                 r"e.mv = g_slices.mvUse\[s\]", r"e.key = .*f.key.* \+ s", r"Evaluate\(e, \*feature,",
                 r"g_rectify, \{ result, &g_slices.color\[s\], &g_slices.speed\[s\]",
                 r"g_keepAlpha, \{ &g_slices.color\[s\], result", r"CopySlice\(g_ngx.context, target,")
    yield from rows("slices", "Texture arrays", ["dx11"],
                    "Color, depth and velocity are indexed by the same texture slice and use separate histories.",
                    [ngx.field(field, "binding", r"g_slices\." + member + r"\[s\]", "per-slice-" + field)
                     for field, member in (("color", "color"), ("motion", "mvUse"), ("depth", "depth"))] + [
        ngx.field("history", "algorithm", r"e.key = .*f.key.* \+ s", "feature-key-per-slice"),
        ngx.field("sr", "binding", r"Evaluate\(e, \*feature,", "per-eye-evaluation")], ngx)
    layout = _cs_bindings(rectify, ngx, ["Upscaled", "Color", "Moving"], ["Dst"], "Constants")
    rectify.sequence(r"uint2 outSize, inSize;", r"float2 jitter;", r"Moving.Load\(",
                     r"if \(gNear > 0\)", r"scale \+ jitter", r"clamp\(color.rgb, low, high\)")
    yield from rows("rectify", "Texture arrays", ["dx11"],
                    "After evaluation the movement mask limits clamping to neighborhoods with recent motion.", [
        rectify.field("dimensions", "binding", r"uint2 outSize, inSize", "output-then-render-size",
                      bank="constant-buffer", byte_offsets=[0, 8]),
        rectify.field("jitter", "binding", r"float2 jitter;", "render-pixel-offset",
                      bank="constant-buffer", byte_offset=16),
        rectify.field("layers", "binding", rectify.register("Moving", "t")[0], "persisting-motion", channel="green"),
        rectify.field("color", "algorithm", r"clamp\(color.rgb, low, high\)", "motion-weighted-neighborhood-clamp")],
                    rectify, ngx, **layout)
    restore.sequence(r"DXGI_FORMAT_R16G16B16A16_FLOAT", r"CSSetShaderResources\(0, 2, srv\)", r"Dispatch\(")
    layout = _cs_bindings(alpha, restore, ["Scene", "Upscaled"], ["Dst"], None)
    yield from rows("alpha", "Alpha restoration", ["dx11"],
                    "An in-place copy restores the original scene alpha on targets that carry alpha.", [
        alpha.field("color", "binding", alpha.register("Upscaled", "t")[0], "resolved-rgb"),
        alpha.field("layers", "binding", alpha.register("Scene", "t")[0], "original-scene-alpha"),
        alpha.field("color", "algorithm", r"Scene\[id.xy\].a", "nonnegative-rgb-with-input-alpha")],
                    alpha, restore, ngx, **layout)


def _tables(doc):
    """Read published table cells without importing comments, hyperlinks or images."""
    header = None
    for hit in re.finditer(r"(?m)^\|([^\n]+)", doc.code):
        cells = [part.strip() for part in hit[1].strip().rstrip("|").split("|")]
        if cells[0] in ("Game", "Pipeline"):
            header = cells
        elif header and not cells[0].startswith("---"):
            yield hit, dict(zip(header, cells))


def _apis(value):
    normalized = value.lower().replace("d3d", "dx")
    return list(dict.fromkeys(re.findall(r"\b(?:dx11|dx12|vulkan|opengl)\b", normalized)))


def _game_key(name):
    slug = re.sub(r"[^a-z0-9]+", "-", re.sub(r"[.,']", "", name.lower())).strip("-")
    require(slug and len(slug) <= 64, f"Unity: review game title {name!r}")
    return slug


def _modes(value):
    return list(dict.fromkeys(x.lower().replace(" ", "") for x in re.findall(
        r"\b(?:force\s*taa|taa|stp|dlss|fsr(?:\s*[23])?|automatic|dlaa)\b", value, re.I)))


def _obstacles(why):
    # A missing integration in this mod can coexist with a working custom pass
    # provided by another mod on the same platform.
    categories = {
        "camera-2d": r"2D camera", "legacy-runtime": r"old Mono|Legacy Mono", "32-bit": r"32-bit",
        "no-temporal-pass": r"no TAA|lacks.*TAA|FXAA only", "separate-layers": r"separate layers|\d+ layers",
        "custom-renderer": r"custom renderer", "missing-api": r"plugin-event",
        "missing-motion": r"no motion|lacks the motion|no TAA, jitter or motion",
        "execution-failure": r"crash|black screen", "backend": r"OpenGL (?:Core )?only",
        "renderer-version": r"ForceTaa.*by default.*exe"}
    return [key for key, pattern in categories.items() if re.search(pattern, why, re.I)]


def _unity_hints(src):
    # Merge overlapping observations from the two upstream indexes. Neither is
    # an independent Nexus session, even when it lists several tested APIs.
    compat, tech = (File(src, p) for p in ("COMPATIBILITY.md", "docs/GAMES_TECHNICAL.md"))
    ledger = {}
    for doc in (compat, tech):
        for hit, cells in _tables(doc):
            if "Game" not in cells:
                continue
            negative = "Why" in cells
            name = cells["Game"]
            version = re.fullmatch(r"Beat Saber \(?([\d.]+)\)?(?: \(.+\))?", name)
            if version:
                name = "Beat Saber"
            title = _game_key(name)
            row = ledger.setdefault((title, negative), dict(name=name, facts=[], apis=[], metadata={}))
            if version:
                row["metadata"]["game_version"] = version[1]
            tested = cells.get("Tested with", cells.get("Tested on", ""))
            for api in _apis(tested):
                if api not in row["apis"]:
                    row["apis"].append(api)
            if negative:
                why = cells["Why"]
                categories = _obstacles(why)
                row["facts"].append(doc.field("pass", "hint", hit, "upstream-reported-obstacle",
                                              categories=categories))
                # An explanation can also list APIs missing from this build.
                if "backend" in categories:
                    row["apis"] = ["opengl"]
            if doc is tech:
                row["metadata"]["pipeline"] = cells["Pipeline"].replace("\x60", "")
                if cells["Unity"] and cells["Unity"] != "?":
                    row["engine_version"] = cells["Unity"].split(" ")[0]
                if negative:
                    continue
                if cells["Runtime"] in ("Mono", "IL2CPP"):
                    row["metadata"]["runtime"] = cells["Runtime"]
                built = _apis(cells.get("Built with", ""))
                if built:
                    row["metadata"]["build_apis"] = built
                takeover = cells["What the bridge takes over"]
                # A per-pass table cell can be narrower than the API column.
                for mode, names in re.findall(r"(\w+):\s*([^;]+)", tested):
                    for api in _apis(names):
                        row.setdefault("restrictions", {}).setdefault(api, []).extend(_modes(mode))
                row["facts"].append(doc.field("pass", "hint", hit, "documented-render-path",
                                              modes=_modes(takeover), settings=re.findall(r"\x60(\w+)\x60", takeover)))
            elif not negative:
                mode = cells["In game, choose"]
                upscale = cells["Upscales"]
                kind = ("upscaling" if upscale.startswith("Yes") else "native-aa-only"
                        if upscale.startswith("No (DLAA") else "native-aa-upscaling-untried"
                        if upscale.startswith("Not tried") else "not-reported")
                row["facts"].append(doc.field("sr", "hint", hit, kind, choices=_modes(mode)))
                if "VR" in tested:
                    row["metadata"]["vr"] = True
    require(ledger, "Unity: missing game tables")
    for (game_id, negative), row in ledger.items():
        status = "obstacle" if negative else "reported"
        for api in row["apis"] or [None]:
            fields = deepcopy(row["facts"])
            if api in row.get("restrictions", {}):
                modes = row["restrictions"][api]
                for fact in fields:
                    detail = fact["detail"]
                    for key in ("modes", "choices"):
                        if key in detail:
                            detail[key] = modes
                    if "taa" not in modes:
                        detail.pop("settings", None)
            metadata = dict(row["metadata"], upstream_status=status)
            reason = ("The upstream mod reports a limitation for this renderer or game version." if negative else
                      "The upstream compatibility notes describe a reported game path. No live bindings are supplied.")
            extra = {"engine_version": row["engine_version"]} if "engine_version" in row else {}
            yield _entry(f"{status}-{game_id}-{api or 'unknown'}", row["name"], "Unity", api, GPL, [],
                         reason, metadata, fields, game_id=game_id, **extra)


def _pps(src):
    # The C# offset describes the projection sample. Only the shader tells
    # us how it is applied, and neither source specifies the compiled slot.
    component = File(src, "PostProcessing/Runtime/Components/TaaComponent.cs")
    shader = File(src, "PostProcessing/Resources/Shaders/TAA.cginc")
    component.sequence(r'_Jitter\s*=\s*Shader\.PropertyToID\("_Jitter"\);',
                       r"const int k_SampleCount = 8;", r"var jitter = GenerateRandomOffset\(\);",
                       r"jitter \*= settings\.jitterSpread;", r"jitter\.x /= context\.width;",
                       r"jitter\.y /= context\.height;", r"material\.SetVector\(Uniforms\._Jitter, jitter\);",
                       r"GetHaltonValue\(m_SampleIndex & 1023, 2\)",
                       r"GetHaltonValue\(m_SampleIndex & 1023, 3\)", r"\+\+m_SampleIndex >= k_SampleCount")
    sample = r"uv -= _MainTex_TexelSize\.y < 0 \? _Jitter \* float2\(1\.0, -1\.0\) : _Jitter;"
    shader.sequence(r"float2 _Jitter;", r"float2 uv = input\.uv\.xy;", r"#if UNITY_UV_STARTS_AT_TOP",
                    sample, r"#else\s+uv -= _Jitter;", r"tex2D\(_MainTex, uv\)")
    field = shader.field("jitter", "algorithm", sample, "current-uv-minus-jitter",
                         period=8, bases=[2, 3], units="uv", flip_y="top-origin-negative-texel-height")
    yield _entry("pps-v1-taa", "Post-processing Stack v1", "Unity", None, "MIT", [component, shader],
                 "The main texture sample subtracts the normalized projection offset. "
                 "A top-origin texture with negative texel height reverses the Y correction.",
                 dict(pass_kind="taa", stage="ps"), [field])
    # Retain the independently observed lifecycle fact as research, separate
    # from the existing equivalent jitter reading/citation. Older PPS revisions
    # without the restoration still describe their original jitter algorithm.
    disable = re.search(r"#if UNITY_5_5_OR_NEWER\s+context\.camera\.useJitteredProjectionMatrixForTransparentRendering\s*=\s*false;", component.code)
    restore = re.search(r"public override void OnDisable\(\)\s*\{[^}]*?#if UNITY_5_5_OR_NEWER\s+context\.camera\.useJitteredProjectionMatrixForTransparentRendering\s*=\s*true;", component.code)
    if disable and restore:
        field = component.field("transparent_projection_lifecycle", "algorithm", restore,
                                "restore-transparent-jittered-projection-on-disable",
                                unity_define="UNITY_5_5_OR_NEWER", during_projection=False,
                                on_disable=True, source_only=True)
        yield _entry("pps-v1-taa-transparent-projection-lifecycle", "Post-processing Stack v1", "Unity",
                     None, "MIT", [component],
                     "The source disables jittered projection for transparency while setting TAA projection and restores it on disable.",
                     dict(pass_kind="taa", stage="ps"), [field])


def extract(src):
    readers = {UNITY: _unity, WOTR: _wotr, SIRIS: _siris, PPS: _pps}
    require(src.project in readers, f"Unexpected community project: {src.project}")
    license_text = src.text("LICENSE")
    if src.project == UNITY:
        require("GNU GENERAL PUBLIC LICENSE" in license_text and "Version 3," in license_text
                and "GPL-3.0" in src.text("README.md"), "Unity: review license")
    else:
        require("MIT License" in license_text and "Permission is hereby granted" in license_text,
                f"{src.project}: review license")
        if src.project == SIRIS:
            require("NVIDIA DLSS" in src.text("THIRD_PARTY_NOTICES.md"), "SIRIS: review bundled runtime notice")
    return list(readers[src.project](src))
