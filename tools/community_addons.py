"""Read the production pass bindings in Gabarsolon's per-game ReShade add-ons.

The game's resources are distinct from an add-on's private conversion targets.
Only emit a shader reader when the stage, selector and use agree. A change of
layout must be applied to the consuming expression as well as the declaration.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from catalog import require

VERSION = 1


@dataclass(frozen=True)
class Site:
    path: str
    line: int
    args: tuple[str, ...] = ()


class Unit:
    """Keep evidence lines while excluding comments and diagnostics from code searches."""

    def __init__(self, src, path):
        self.path = path
        self.raw = src.text(path)
        text = self.raw
        if path.endswith((".cpp", ".h")):
            # Preserve HLSL bodies and sampler identifiers for the separate
            # decoder/uniform checks, not diagnostic strings that quote code.
            text = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"',
                          lambda m: m[0] if re.fullmatch(r'"samp_\w+"', m[0]) else "\n" * m[0].count("\n"),
                          re.sub(r'R"(\w*)\((.*?)\)\1"', r'\2', text, flags=re.S), flags=re.S)
        self.lines = [re.sub(r"\s+", "", line) for line in text.splitlines()]
        self.text = "\n".join(self.lines)

    def find(self, pattern, *, after=None, label=None):
        start = after.line - 1 if after else 0
        for i in range(start, len(self.lines)):
            match = re.search(pattern, self.lines[i])
            if match:
                return Site(self.path, i + 1, match.groups())
        raise ValueError(f"{self.path}:{start + 1}: review {label or pattern[:64]}")

    def need(self, *patterns):
        for pattern in patterns:
            self.find(pattern)

    def hashes(self, name):
        match = self.find(rf"{name}(?:\[\])?=(\{{[^}}]*\}}|0x[\da-fA-F]+)[uU]?[,;]", label=name)
        hashes = re.findall(r"0x([\da-fA-F]{1,8})\b", match.args[0])
        require(bool(hashes), f"{self.path}:{match.line}: missing shader IDs")
        return hashes

    def slots(self, name, stage, kind, *, after=None):
        """Return the start and count of an actual bound resource array."""
        return self.find(rf"{stage}Get{kind}\((\d+),(\d+),&?{name}\)", after=after)


def at(array, index):
    first, count = map(int, array.args)
    require(0 <= int(index) < count, f"{array.path}:{array.line}: binding outside the queried range")
    return first + int(index)


def shader(value):
    return {"algorithm": "fnv1a32", "hash": f"{int(value, 16):08x}"}


def field(role, site, value, *, kind="binding", score=96, method=None, words=None, **detail):
    item = dict(field=role, kind=kind, score=score, value=value, path=site.path, line=site.line)
    if method:
        item.update(method=method, format=0)
        if words is not None:
            item["words"] = words
    if detail:
        item["detail"] = detail
    return item


def srv(role, site, slot, *, value="srv", **detail):
    return field(role, site, value, method="shader.srv", words=[int(slot)], **detail)


def cbv(role, site, value, slot, *offsets, **detail):
    return field(role, site, value, method="shader.cbv", words=[slot, *offsets], **detail)


def target(site, index=0, kind="rtv"):
    return field("pass", site, kind, method="shader.output", words=[index])


def algorithm(role, site, operation, **detail):
    return field(role, site, operation, kind="algorithm", score=87, **detail)


class Game:
    def __init__(self, src, folder, title, game_id, doc, engine=None):
        self.folder = folder
        self.src = src
        self.doc = Unit(src, f"docs/{doc}.md")
        self.readme = Unit(src, folder + "/README.md")
        self.game_id = game_id
        self.title = title
        self.engine = engine
        self.executables = list(dict.fromkeys(re.findall(r"(?<![\w.-])([A-Za-z0-9_-]+\.exe)\b",
                                                         self.readme.raw, re.I)))
        self.records = []

    def unit(self, name):
        return Unit(self.src, f"{self.folder}/src/{name}")

    def api(self, api, loader):
        self.backend = api
        self.loader = loader
        # Verify the raw byte stream and the order of XOR and multiplication.
        loader.need(r"(?:hash|shader\.hash)=2166136261u;", r"<desc->code_size;",
                    r"((?:shader\.)?hash)=\(\1\^bytes\[\w+\]\)\*16777619u;")
        if api == "dx12":
            self.api_file = self.unit("loader_d3d12.h")
            self.api_file.need("device_api::d3d12", r"pixel_hash=stage==2\?hash:0")
            loader.need(r"track::is\(owner\)")
        else:
            self.api_file = loader
            loader.need(f"device_api::{api}" if api in {"opengl", "vulkan"} else r"device_api::d3d11|ID3D11DeviceContext")

    def add(self, name, stage, phase, hashes, reason, fields, *units, **match):
        matches = list(dict.fromkeys(h.lower() for h in hashes))
        require(bool(matches), f"{self.folder}: no shader for {name}")
        if len(matches) == 1:
            match["shader"] = shader(matches[0])
        else:
            match["shaders"] = [shader(h) for h in matches]
        paths = {self.loader.path, self.api_file.path, self.doc.path, self.readme.path}
        paths.update(u.path for u in units)
        paths.update(f["path"] for f in fields)
        item = dict(id=f"{self.folder}-{self.backend}-{name}", game_id=self.game_id,
                    name=self.title, engine=self.engine, api=self.backend, route="native",
                    license="MIT", authors=["Gabarsolon"], paths=sorted(paths),
                    reason=reason, match={"stage": stage, "pass": phase, **match}, fields=fields)
        if self.executables:
            item["executables"] = self.executables
        self.records.append(item)


def nfs(game):
    core = game.unit("dlss.cpp")
    game.api("dx11", core)
    core.need(r"pipeline_subobject_type::compute_shader", r"CSGetShader\(&shader,",
              r"!pixel&&\(hash==kTaaShaderHash\|\|hash==kTaaDofShaderHash\)",
              "Feature_Flags_DepthInverted", r"pInMotionVectors=velocity;",
              r"InMVScaleX=-0\.5f\*g_width", r"InMVScaleY=0\.5f\*g_height")
    reads = core.slots("srvs", "CS", "ShaderResources")
    writes = core.slots("uavs", "CS", "UnorderedAccessViews")
    fields = []
    for role, name, array, views, detail in (
        ("depth", "depth", reads, "srvs", {"reversed": True}),
        ("motion", "velocity", reads, "srvs", {"value": "srv.xy.ndc-+", "channels": "xy", "encoding": "ndc",
                                               "direction": "current-minus-previous", "uv_scale": [-0.5, 0.5]}),
        ("color", "color", reads, "srvs", {"hdr": True}),
        ("pass", "output", writes, "uavs", {}),
    ):
        resource = core.find(rf"{views}\[(\d+)\]->GetResource\(&{name}\)", after=array)
        slot = at(array, resource.args[0])
        fields.append(target(resource, slot, "uav") if role == "pass" else srv(role, resource, slot, **detail))
    cb = core.find(r"CSGetConstantBuffers1\((\d+),1,&buffer,&first,&count\)")
    matrices = core.find(r"jitter_from_matrices\(constants\+(\d+),constants\+(\d+),")
    core.need(r"mapped\+first\*16", r"inv_jittered\[r\*4\+c\]", r"inv_unjittered\[r\*4\+c\]",
              r"g_current\.x\*g_width\*0\.5f", r"-g_current\.y\*g_height\*0\.5f")
    shifted, stable = (int(x) * 4 for x in matrices.args)
    fields += [
        cbv("camera", matrices, "inverse-vp", int(cb.args[0]), stable, order="row-major",
            jittered_offset=shifted, relative_to="bound range"),
        cbv("jitter", matrices, "inverse-vp+-", int(cb.args[0]), shifted, stable,
            order="row-major", relative_to="bound range", ndc_to_pixels=[0.5, -0.5]),
    ]
    for name, symbol in (("taa", "kTaaShaderHash"), ("taa-dof", "kTaaDofShaderHash")):
        game.add(name, "cs", "taa", core.hashes(symbol),
                 "The compute resolve reads device depth, NDC velocity and HDR scene color. The UAV is the native TAA result.",
                 fields.copy(), core, variant=name)

    first = core.find("hash==kUpscaleXShaderHash")
    source = core.slots("input", "PS", "ShaderResources", after=first)
    last = core.find("hash==kUpscaleYShaderHash", after=source)
    screen = core.find(r"OMGetRenderTargets\(1,&target,nullptr\)", after=last)
    core.need(r"PSGetShader\(&shader,", r"g_final_source=current_clone\(source\)",
              r"source=resource_of\(input\)", r"composite=current_clone\(g_final_source\)",
              r"CopyResource\(destination,composite->texture\)")
    game.add("upscale-x", "ps", "upscale", core.hashes("kUpscaleXShaderHash"),
             "The horizontal filter reads the composite, separate from the earlier temporal dispatch.",
             [srv("color", source, at(source, 0), content="composite")], core, axis="x")
    game.add("upscale-y", "ps", "upscale", core.hashes("kUpscaleYShaderHash"),
             "The vertical filter writes the display target. The original composite belongs to the horizontal pass.",
             [target(screen)], core, axis="y")


def packed_views(core, decode, after):
    pack = core.find(r"g_dlss\.pack\(ctx,([^;]+)\);", after=after)
    reads = core.slots("views", "PS", "ShaderResources", after=after)
    decode.need(r"inputs\[\]\{source,velocity,device_depth\}", r"Velocity\.Load", r"DepthOut\[p\.xy\]=Depth\.Load")
    inputs = re.findall(r"views\[(\d+)\]", pack.args[0])
    require(len(inputs) == 3 and len(set(inputs)) == 3, f"{core.path}:{pack.line}: check temporal inputs")
    return pack, tuple(at(reads, index) for index in inputs)


def resident_upscale(game, source, decoder):
    if game.backend == "dx12":
        source.need("casekUpscaleShader12:", r"returnupscale\(cmd,\*list\)", r"g_engine\.take_color\(native,source,desc\.Format\)")
        read = source.find(r"source=pixel_texture\(owner,list,(\d+)\)", after=source.find(r"boolupscale\("))
        write = source.find(r"get_resource_from_view\(list\.targets\[(\d+)\]\)", after=read)
        game.add("upscale", "ps", "upscale", source.hashes("kUpscaleShader12"),
                 "The RT renderer scales a finished image with motion and depth retained from TAA.",
                 [srv("color", read, read.args[0]), target(write, int(write.args[0]))], source, build="rt")
        return
    select = source.find(r"upscale_hash==kUpscaleShader\|\|upscale_hash==kUpscaleShaderFinal")
    read = source.find(r"PSGetShaderResources\(upscale_hash==kUpscaleShaderFinal\?(\d+):(\d+),1,&source\)", after=select)
    write = source.find(r"OMGetRenderTargets\(1,&target,nullptr\)", after=read)
    source.find(r"source->GetResource\(&input\)", after=write)
    source.find(r"g_dlss\.evaluate\(ctx,input,g_jitter,", after=write)
    final_slot, scene_slot = map(int, read.args)
    fields = [srv("color", read, scene_slot), target(write)]
    if "depth.capture(ctx)" in source.text:
        source.need(r"upscale_hash==kUpscaleShader&&depth\.capture\(ctx\)", r"combined\?&depth:nullptr")
        capture = decoder.find("structUpscaleDepth")
        depth = decoder.slots("source", "PS", "ShaderResources", after=capture)
        decoder.need(r"PSSetShaderResources\(1,1,&upscale->source\)", r"SceneDepth:register\(t1\)",
                     r"z=SceneDepth\.SampleLevel\(")
        fields.append(srv("depth", depth, at(depth, 0), content="unwarped scene depth"))
    game.add("upscale", "ps", "upscale", source.hashes("kUpscaleShader"),
             "The pre-HUD upscale reads the scene before output encoding.", fields, source, decoder, build="non-rt")
    hashes = source.hashes("kUpscaleShaderFinal")
    if game.folder == "re2":
        site = game.doc.find(rf"notcheckedinRE2.*{hashes[0]}")
        reason = "The game-option upscale was ported from RE3 and not checked separately on RE2."
        fields = [field("color", site, "unconfirmed post-HUD input", kind="hint", score=70, srv=final_slot)]
    else:
        game.doc.need(rf"{hashes[0]}.*in.*t{final_slot}.*aftertonemappingandHUD")
        reason = "The game-option upscale reads an encoded picture including the HUD."
        fields = [srv("color", read, final_slot, includes_hud=True), target(write)]
    game.add("upscale-final", "ps", "upscale", hashes, reason, fields, source, build="non-rt")


def resident_channels(decoder):
    decoder.need("Feature_Flags_DepthInverted", r"float2\(0\.5,-0\.5\)")
    channels = decoder.find(r"Velocity\.Load\(.*?\)\.([rgbaxyzw]{2})-ProjectionJitter")
    return channels.args[0].translate(str.maketrans("rgba", "xyzw"))


def resident(game):
    core, loader = game.unit("core.cpp"), game.unit("loader.cpp")
    for api in ("dx11", "dx12"):
        if api == "dx12" and f"{game.folder}/src/core_d3d12.h" not in game.src.files:
            continue
        game.api(api, loader)
        dx12 = api == "dx12"
        source = game.unit("core_d3d12.h") if dx12 else core
        decoder = game.unit("dlss_d3d12.h" if dx12 else "dlss.h")
        symbol = "kTaaShader12" if dx12 else "kTaaShader"
        hashes = source.hashes(symbol)
        core.need(r"g_remove_jitter=true;", r"g_flip_jitter=false;")
        swizzle = resident_channels(decoder)
        if dx12:
            source.need(r"list->pixel_hash!=kTaaShader12", r"range\.dx_register_space==0",
                        r"registers\[k\]-range\.dx_register_index", r"g_engine\.prepare\(native,inputs\.textures,inputs\.formats",
                        r"out\.formats\[1\]!=DXGI_FORMAT_R16G16B16A16_SNORM",
                        r"out\.formats\[2\]!=DXGI_FORMAT_R32G8X24_TYPELESS",
                        r"out\.formats\[2\]!=DXGI_FORMAT_D32_FLOAT_S8X24_UINT")
            pack = source.find(r"registers\[3\]=\{(\d+),(\d+),(\d+)\}")
            color, motion, depth = map(int, pack.args)
            cb = source.find(r"pixel_range\(range,descriptor_type::constant_buffer,(\d+)\)")
            offset = source.find(r"memcpy\(out\.projection,.*param\.buffer\.offset-.*\)\+(\d+),16\)")
            output = source.find(r"D3D12_CPU_DESCRIPTOR_HANDLEtarget\{.*list->targets\[(\d+)\]")
            depth_info = {"resource_formats": ["R32G8X24_TYPELESS", "D32_FLOAT_S8X24_UINT"]}
        else:
            selector = source.find(r"hash_of\(ps\)==kTaaShader;")
            pack, (color, motion, depth) = packed_views(source, decoder, selector)
            cb = source.find(r"PSGetConstantBuffers\((\d+),1,&buffer\)", after=source.find(r"boolread_projection\("))
            offset = source.find(r"memcpy\(projection,.*bytes\.data\(\)\+(\d+),16\)", after=cb)
            output = source.find(r"OMGetRenderTargets\(1,&target,nullptr\)", after=selector)
            depth_info = {}
            source.need(r"texture_desc\(velocity,desc\).*DXGI_FORMAT_R16G16B16A16_SNORM|desc\.Format==DXGI_FORMAT_R16G16B16A16_SNORM")
        source.need(r"g_jitter\[0\]=(?:inputs\.)?projection\[2\]\*[^;]+-0\.5f\*sign",
                    r"g_jitter\[1\]=(?:inputs\.)?projection\[3\]\*[^;]+0\.5f\*sign",
                    r"g_remove_jitter\?(?:inputs\.)?projection\+2:")
        projection = int(offset.args[0]) + 8
        constants = int(cb.args[0])
        fields = [
            srv("color", pack, color),
            srv("depth", pack, depth, reversed=True, **depth_info),
            srv("motion", pack, motion, value=f"srv.{swizzle}.ndc+-.current",
                channels=swizzle, resource_format="R16G16B16A16_SNORM", encoding="ndc",
                direction="previous-minus-current", uv_scale=[0.5, -0.5], subtract_projection=[constants, projection]),
            cbv("jitter", offset, "ndc-+", constants, projection, components="xy", source="SceneInfo"),
            target(output, int(output.args[0]) if dx12 else 0),
        ]
        game.add("taa", "ps", "taa", hashes,
                 "Use the matched game TAA input before replacement. Remove the signed projection offset before motion scaling.",
                 fields, source, decoder, build="rt" if dx12 else "non-rt")
        resident_upscale(game, source, decoder)


def hunter(game):
    core, decoder = game.unit("core.cpp"), game.unit("dlss.h")
    game.api("dx11", game.unit("loader.cpp"))
    # The capture logger also labels a second shader as temporal. Only the
    # predicate feeding replace_temporal qualifies it for the production path.
    selector = core.find(r"constbooltemporal=hash==0x([a-fA-F0-9]+);")
    core.find(r"if\(temporal\)returnreplace_temporal\(ctx\);", after=selector)
    start = core.find(r"boolreplace_temporal\(")
    pack, (color, motion, depth) = packed_views(core, decoder, start)
    decoder.need(r"MotionOut\[p\.xy\]=-Velocity\.Load\(.*\)\*float2\(width,height\)")
    core.need(r"g_inverted=\*depth<\.5f", r"g_dlss\.ensure\(.*g_inverted,")
    cb = core.find(r"PSGetConstantBuffers\((\d+),1,&buffer\)", after=core.find("boolread_temporal_constants"))
    slot = int(cb.args[0])
    jitter = core.find(r"jitter\[0\]=constants\[(\d+)\]\*\.5f")
    next_index = core.find(r"jitter\[1\]=constants\[(\d+)\]\*-\.5f")
    width = core.find(r"fabs\(constants\[(\d+)\]-g_render_width\)")
    height = core.find(r"fabs\(constants\[(\d+)\]-g_render_height\)")
    reset = core.find(r"g_dlss\.evaluate\(ctx,g_force_reset\|\|constants\[(\d+)\]!=0\)")
    output = core.find(r"OMGetRenderTargets\(1,&target,nullptr\)", after=start)
    require(int(next_index.args[0]) == int(jitter.args[0]) + 1 and int(height.args[0]) == int(width.args[0]) + 1,
            f"{core.path}: non-contiguous temporal parameters")
    roles = game.doc.find(r"historyatt(\d+),velocityatt(\d+)")
    history = int(roles.args[0])
    require(int(roles.args[1]) == motion and history not in (color, motion, depth), "review temporal history binding")
    game.doc.need("R11G11B10_FLOAT", "R16G16_FLOAT", "R32G8X24_TYPELESS", "Depthisreversed")
    game.add("taa", "ps", "taa", selector.args,
             "The FXAA plus TAA resolve supplies native motion and actual render size, including a later FSR upscale.",
             [
                 srv("color", pack, color, resource_format="R11G11B10_FLOAT"),
                 srv("history", roles, history),
                 srv("motion", pack, motion, value="srv.xy.uv--", resource_format="R16G16_FLOAT", channels="xy",
                     encoding="uv", direction="current-minus-previous", uv_scale=[-1, -1]),
                 srv("depth", pack, depth, resource_format="R32G8X24_TYPELESS", reversed=True,
                     orientation_source="depth clear"),
                 cbv("jitter", jitter, "half-pixels+-", slot, 4 * int(jitter.args[0]), scale=0.5),
                 cbv("dimensions", width, "float2", slot, 4 * int(width.args[0])),
                 cbv("reset", reset, "flag", slot, 4 * int(reset.args[0]), encoding="nonzero float"),
                 target(output),
             ], core, decoder)

    scale = core.find(r"boolreplace_fsr\(")
    read = core.slots("source", "PS", "ShaderResources", after=scale)
    write = core.find(r"OMGetRenderTargets\(1,&target,nullptr\)", after=read)
    easu = core.find(r"if\(hash==0x([a-fA-F0-9]+)\)", after=write)
    core.need(rf"constboolfsr=.*hash==0x{easu.args[0]}", r"!compute&&fsr\)returnreplace_fsr\(ctx,hash\)",
              r"g_dlss\.convert\(ctx,source,g_late_hdr\)", r"g_dlss\.evaluate\(ctx,g_force_reset\)")
    game.doc.need("FSREASU")
    game.add("easu", "ps", "upscale", easu.args,
             "FSR EASU consumes the post-processed color, with motion and depth retained from the earlier temporal pass.",
             [srv("color", read, at(read, 0)), target(write)], core, filter="easu")


def evil_within(game):
    core, decoder, fallback = game.unit("core.cpp"), game.unit("dlss.h"), game.unit("camera_fallback.h")
    game.api("dx11", game.unit("loader.cpp"))
    core.need("hash==kMotionShaderHash", "hash==kLightingCameraHash", "hash==kFogCameraHash",
              r"g_engine\.prepare\(ctx,fallback\?g_fallback_camera\.packed:camera,depth,shift\)",
              r"g_fallback_camera\.record\(ctx,camera,depth,g_frame\)", r"prepare_motion\(ctx,true\)")
    decoder.need(r"CopyResource\(camera,game_camera\)", r"world\.xyz\+=C\[5\]\.xyz",
                 r"dot\(world,C\[6\]\)", r"dot\(world,C\[7\]\)", r"dot\(world,C\[8\]\)")
    inverse = decoder.find(r"world=float4\(dot\(clip,C\[(\d+)\]\),dot\(clip,C\[2\]\),dot\(clip,C\[3\]\),dot\(clip,C\[4\]\)")
    origin = decoder.find(r"world\.xyz\+=C\[(\d+)\]\.xyz")
    previous = decoder.find(r"previous=float3\(dot\(world,C\[(\d+)\]\)")
    shift = core.find(r"shift\[2\]=\{g_shift_x,g_shift_y\}")
    core.need(r"viewport\[0\]\.TopLeftX=x;", r"viewport\[0\]\.TopLeftY=y;", r"RSSetViewports\(1,viewport\)")
    fallback.need(r"Packed\[1\]=C\[1\]", r"C\[5\]\.xyz-P\[5\]\.xyz", r"Packed\[8\]=valid")
    game.doc.need("R24G8", "notreversed")
    for auxiliary in (False, True):
        if auxiliary:
            marker = core.find("hash==kLightingCameraHash")
            hashes = core.hashes("kLightingCameraHash") + core.hashes("kFogCameraHash")
        else:
            marker = core.find(r"voidprepare_motion\(")
            hashes = core.hashes("kMotionShaderHash")
        cb = core.slots("camera", "PS", "ConstantBuffers", after=marker)
        depth = core.slots("depth", "PS", "ShaderResources", after=cb)
        fields = [
            srv("depth", depth, at(depth, 0), reversed=False, resource_format="R24G8"),
            cbv("camera", cb, "inverse-vp-origin", at(cb, 0), int(inverse.args[0]) * 16, int(origin.args[0]) * 16,
                order="row-major", space="camera-relative", origin_offset=int(origin.args[0]) * 16),
            algorithm("jitter", shift, "optional scene viewport shift", source="add-on", units="pixels"),
        ]
        if not auxiliary:
            fields += [
                cbv("camera", cb, "vp-prev-xyw", at(cb, 0), int(previous.args[0]) * 16, order="row-major", rows="xyw"),
                algorithm("motion", inverse, "camera reprojection from depth", source="native camera constants"),
            ]
        else:
            fields.append(algorithm("motion", fallback.find(r"Packed\[5\]="), "camera history reprojection",
                                    requires="previous camera and origin delta"))
        name = "lighting-fog" if auxiliary else "motion"
        game.add(name, "ps", name, hashes,
                 "Use lighting or fog history when the camera motion pass is absent." if auxiliary else
                 "The motion blur pass supplies depth and camera rows. Reprojection does not yield object velocity.",
                 fields, core, decoder, *([fallback] if auxiliary else []))
    for name, symbol, fn in [("composite", "kCompositeShaderHash", "evaluate"), ("final", "kFinalShaderHash", "evaluate_final")]:
        core.need(f"hash=={symbol}", rf"{fn}\(ctx\)")
        view = core.slots("view", "PS", "ShaderResources", after=core.find(rf"void{fn}\("))
        game.add(name, "ps", name, core.hashes(symbol),
                 "Current LDR color is read here. Depth and the camera come from an earlier draw.",
                 [srv("color", view, at(view, 0), hdr=False)], core)


def wolfenstein(game):
    core, decoder = game.unit("core.cpp"), game.unit("dlss.h")
    game.api("opengl", game.unit("loader.cpp"))
    core.need(r"glGetUniformLocation\(program,name\)", r"glGetUniformiv\(program,location,&unit\)",
              r"glActiveTexture\(interop::GL_TEXTURE0_\+unit\)", r"glGetIntegerv\(GL_TEXTURE_BINDING_2D,&texture\)",
              r"first==0&&count>=48&&classify\(t_pipe\)\.ssr", r"memcpy\(g_vp_prev,g_vp_cur,",
              r"g_engine\.run\(color,depth,.*reprojection\(\)")
    decoder.need(r"texelFetch\(uDepth,p,0\)\.r", r"oDepth=d;", r"oMotion=motion;", r"-uv\)\*uSize")
    ssr = core.find(r"c\.ssr=it->second\.hash\[5\]==0x([\da-fA-F]+)")
    wp = core.find(r"memcpy\(g_vp_cur,static_cast<constfloat\*>\(values\)\+(\d+),")
    inv = core.find(r"memcpy\(g_inv_cur,static_cast<constfloat\*>\(values\)\+(\d+),")
    location = game.doc.find(r"48wordsatlocation(\d+):")
    game.add("ssr", "ps", "ssr", ssr.args,
             "The SSR fragment program exposes a uniform upload. The add-on keeps the current world-to-clip rows for the next frame.",
             [field("camera", wp, "vp", method="shader.constants", words=[int(location.args[0]), int(wp.args[0]) * 4],
                    location_source="push_constants", byte_offset=int(wp.args[0]) * 4,
                    order="row-major", coordinates="OpenGL"),
              field("camera", inv, "uv-depth-to-world", location_source="push_constants", byte_offset=int(inv.args[0]) * 4,
                    order="row-major")], core, shader_source="OpenGL fragment program", first_word=0, minimum_words=48)
    grade = core.find(r"c\.grade=it->second\.hash\[5\]==0x([\da-fA-F]+)")
    bindings = r'color=bound_texture\(t_pipe,"(samp_\w+)"\),depth=bound_texture\(t_pipe,"(samp_\w+)"\)'
    first = core.find(bindings, after=core.find(r"!classify\(t_pipe\)\.grade"))
    second = core.find(bindings, after=core.find(r"if\(c\.grade&&"))
    require(first.args == second.args, "review OpenGL scaling and native-resolution samplers separately")
    game.doc.need("forwardz", "RGBA8")
    fields = [
        field("color", first, first.args[0], method="shader.sampler", resource_format="RGBA8", hdr=False),
        field("depth", first, first.args[1], method="shader.sampler", reversed=False, coordinates="window depth"),
        algorithm("motion", decoder.find("oMotion=motion"), "camera reprojection", camera_shader=shader(ssr.args[0]),
                  origin="lower-left", coordinates="previous-minus-current in source pixels"),
        algorithm("jitter", core.find(r"v\.x\+=g_jx.*v\.y\+=g_jy"), "viewport offset", source="add-on"),
    ]
    files = [core, decoder]
    if "objmotion::replay(" in core.text:
        obj = game.unit("objmotion.h")
        obj.need(r"voidreplay\(", r"glDrawElements")
        fields.append(algorithm("motion", core.find(r"objmotion::replay\("), "optional object draw replay",
                                requires="previous mesh transforms and matching depth"))
        files.append(obj)
    game.add("grade", "ps", "grading", grade.args,
             "Resolve sampler uniforms on the active GL program before grading. The private D3D11 interop device is not a game API.",
             fields, *files, shader_source="OpenGL fragment program", binding="named sampler2D", origin="lower-left")


def evil_within_2(game):
    core, decoder, sampling = game.unit("core.cpp"), game.unit("dlss.h"), game.unit("sampling.h")
    game.api("dx11", game.unit("loader.cpp"))
    core.need(r"finish_motion\(ctx\)", r"g_engine\.resolve\(ctx,g_pending_color,g_pending_motion,g_pending_depth,",
              r"g_pending_transparent,visible_target", r"sampling::current\(sample\)")
    selector = core.find(r"if\(hash!=0x([\da-fA-F]+)\)return;", after=core.find(r"finish_motion\(ctx\)"))
    depth, opaque, transparent = (core.slots("g_pending_" + name, "PS", "ShaderResources", after=selector)
                                  for name in ("depth", "color", "transparent"))
    cb = core.slots("constants", "PS", "ConstantBuffers", after=selector)
    targets = core.find(r"OMGetRenderTargets\((\d+),targets,nullptr\)", after=selector)
    motion = core.find(r"targets\[(\d+)\]->GetResource\(&resource\)", after=targets)
    core.find(r"resource->QueryInterface\(&g_pending_motion\)", after=motion)
    visible = core.find(r"g_pending_target=targets\[(\d+)\]", after=motion)
    m, v = int(motion.args[0]), int(visible.args[0])
    require(m != v and max(m, v) < int(targets.args[0]), f"{core.path}: incomplete temporal MRT set")
    motion_format = decoder.find(r"desc.Format!=DXGI_FORMAT_(\w+)", after=decoder.find(r"motion_source->GetDesc\(&desc\)"))
    formats = {name: decoder.find(rf"!compatible\({name},DXGI_FORMAT_(\w+)").args[0]
               for name in ("source", "source_depth", "transparent", "target")}
    decoder.need(r"native_velocity=Motion\.Load\(.*\)\.xy", r"motion=-native_velocity\*float2\(width,height\)",
                 r"c=c\*layer\.a\+layer\.rgb", r"DepthOut\[p\.xy\]=saturate\(Depth\.Load")
    size = core.find(r"memcpy\(tail,.*\(data\)\+(\d+),sizeof\(tail\)\)")
    params = core.find(r"Jittercandidate\{g_frame\.load\(\),tail\[(\d+)\],tail\[(\d+)\],tail\[(\d+)\]\}")
    base = int(size.args[0])
    x, y, phase = (base + 4 * int(i) for i in params.args)
    previous = core.find(r"memcpy\(candidate\.camera,.*\(data\)\+(\d+),sizeof\(candidate\.camera\)\)")
    core.need(r"g_jitter_candidates\.find\(reinterpret_cast<uint64_t>\(constants\)\)",
              r"head\[2\]\*tail\[0\]", r"head\[3\]\*tail\[1\]")
    actual = sampling.find(r"adjusted.TopLeftX\+=sample\[0\]")
    game.doc.need(r"TAAt0\|Standarddepth", rf"TAAMRT{m}\|Combinedcamera/objectUVmotioninxy",
                  rf"TAAMRT{v}\|VisibleHDR")
    history = game.doc.find(r"TAAMRT(\d+)\|Nativeopaquetemporalhistory")
    objects = game.doc.find(r"TAAt(\d+)\|Objectmotion,RG16F")
    fields = [
        srv("depth", depth, at(depth, 0), resource_format=formats["source_depth"], reversed=False),
        srv("color", opaque, at(opaque, 0), resource_format=formats["source"], content="opaque HDR"),
        srv("layers", transparent, at(transparent, 0), resource_format=formats["transparent"], content="transparent scene"),
        field("motion", motion, "rtv", method="shader.rtv", words=[m], timing="after draw",
              channels="xy", resource_format=motion_format.args[0],
              encoding="uv", direction="current-minus-previous", uv_scale=[-1, -1]),
        field("motion", objects, "object motion only", kind="hint", score=75, srv=int(objects.args[0]),
              resource_format="R16G16_FLOAT", timing="before draw"),
        field("history", history, "rtv", rtv=int(history.args[0]), timing="after draw", content="opaque history"),
        cbv("dimensions", size, "float2", at(cb, 0), base),
        field("camera", previous, "previous projection history check", kind="hint", score=80,
              cbv=at(cb, 0), byte_offset=int(previous.args[0]), order="row-major"),
        field("jitter", params, "native temporal parameters", kind="hint", score=82,
              cbv=at(cb, 0), offsets=[x, y], phase_offset=phase),
        algorithm("jitter", actual, "optional rendered sample offset", source="add-on"),
        target(visible, v),
    ]
    game.add("taa", "ps", "taa", selector.args,
             "The combined vector field is an output of TAA. Read it after the draw and ignore blur and depth in ZW.",
             fields, core, decoder, sampling, output_format=formats["target"])


def syndicate(game):
    core = game.unit("core.cpp")
    game.api("dx11", game.unit("loader.cpp"))
    motion_hashes = core.hashes("kMotionHashes")
    motion = core.find(r"for\(uint32_tmotion:kMotionHashes\)")
    core.find(r"if\(hash==motion\)", after=motion)
    depth = core.slots("g_depth_srv", "PS", "ShaderResources", after=motion)
    camera = core.slots("constants", "PS", "ConstantBuffers", after=depth)
    inverse = core.find(r"dot\(screen,V\[(\d+)\]\).*dot\(screen,V\[30\]\)")
    core.need(r"CopyResource\(g_pass_copy,constants\)", r"matrices\[2\]=\{g_pass_copy,temporal\}",
              r"CSSetConstantBuffers\(1,2,matrices\)", r"g_inverted=it->second", "g_inverted=true;")
    game.doc.need(r"Depthis\*\*reversed\*\*")
    uploads = game.unit("camera_uploads.h")
    core.need(r"camera_upload\(reinterpret_cast<uint64_t>\(constants\),upload\)")
    projection_x = uploads.find(r"current\.x=v\[(\d+)\]\*width")
    projection_y = uploads.find(r"current\.y=v\[(\d+)\]\*height")
    uploads.need(r"current\.native_x=0\.25f-current\.x\*0\.5f", r"current\.native_y=current\.y\*0\.5f-0\.25f",
                 r"g_native_camera_parity\.exchange\(parity\)")
    game.add("depth", "ps", "motion", motion_hashes,
             "The earlier motion pass supplies the depth SRV and current inverse camera, including on deferred contexts.",
             [srv("depth", depth, at(depth, 0), reversed=True, orientation_source="depth clear"),
              cbv("camera", camera, "inverse-vp", at(camera, 0), 16 * int(inverse.args[0]), order="row-major"),
              algorithm("jitter", projection_x, "projection parity with a fixed center bias", cbv=at(camera, 0),
                        offsets=[4 * int(x.args[0]) for x in (projection_x, projection_y)],
                        ndc_to_pixels=[-0.5, 0.5], bias_pixels=[0.25, -0.25])], core, uploads)
    temporal = core.find(r"boolrun\(ID3D11DeviceContext")
    color = core.slots("color_srv", "PS", "ShaderResources", after=temporal)
    previous = core.slots("temporal", "PS", "ConstantBuffers", after=color)
    marks = core.slots("marks", "PS", "ShaderResources", after=color)
    before = core.find(r"dot\(world,T\[(\d+)\]\).*dot\(world,T\[11\]\)")
    core.need(r"for\(uint32_ttaa:kTaaHashes\)", r"if\(hash==taa\)", r"returnrun\(context\);",
              r"Marks\.Load\(.*\)\.a>0\.5", r"Motion\[id\.xy\]=\(before-uv\)\*size", r"PSGetConstantBuffers\(7,1,&buffer\)")
    dx = core.find(r"sign\*v\[(\d+)\]\*width\*0.5f")
    dy = core.find(r"sign\*v\[(\d+)\]\*height\*0.5f")
    game.add("taa", "ps", "taa", core.hashes("kTaaHashes"),
             "The temporal draw pairs previous camera rows with a separate depth pass. Motion alpha is a mask, not a vector field.",
             [srv("color", color, at(color, 0)),
              cbv("camera", previous, "vp-prev", at(previous, 0), 16 * int(before.args[0]), order="row-major"),
              field("motion", marks, "moving object mask", kind="hint", score=81, srv=at(marks, 0),
                    channels="w", threshold=0.5, scope="non-cinematic"),
              algorithm("motion", before, "cross-pass camera reprojection", depth_pass=[shader(h) for h in motion_hashes]),
              algorithm("jitter", dx, "alternate by readback age", cbv=at(previous, 0),
                        offsets=[int(dx.args[0]) * 4, int(dy.args[0]) * 4])], core)
    fxaa = core.find(r"if\(hash==kFxaaHash\)")
    scene = core.slots("scene", "PS", "ShaderResources", after=fxaa)
    core.need(r"g_fxaa_width=desc\.Width>>view\.Texture2D\.MostDetailedMip",
              r"g_fxaa_height=desc\.Height>>view\.Texture2D\.MostDetailedMip", r"cinematic_resolve\(context\)")
    cinema = game.unit("cinematic.h")
    linear = cinema.slots("linear", "PS", "ShaderResources")
    current = cinema.slots("camera", "PS", "ConstantBuffers")
    prior = cinema.slots("temporal", "PS", "ConstantBuffers")
    factors = cinema.find(r"parameters\[4\]=\{v\[(\d+)\],v\[(\d+)\],0,0\}")
    cinema.need("resource_view.Format!=DXGI_FORMAT_R32_FLOAT", r"saturate\(B/z-A\)",
                r"CopyResource\(g_pass_copy,camera\)", r"run\(context,true\)", r"g_temporal_seen\+1>=g_frame")
    game.add("fxaa", "ps", "fxaa", core.hashes("kFxaaHash"),
             "The FXAA source sets the render size. The cinematic branch needs fresh camera constants and linear depth when TAA is absent.",
             [srv("color", scene, at(scene, 0), dimension="Texture2D"),
              algorithm("dimensions", scene, "source extent at the most detailed mip", srv=at(scene, 0)),
              algorithm("depth", linear, "cinematic linear view depth to device depth", srv=at(linear, 0),
                        view_format=41, cbv=at(current, 0), offsets=[4 * int(x) for x in factors.args],
                        formula="saturate(B / z - A)", scope="cinematic"),
              algorithm("camera", current, "cinematic camera pair", inverse_vp=[at(current, 0), 16 * int(inverse.args[0])],
                        previous_vp=[at(prior, 0), 16 * int(before.args[0])], order="row-major")], core, cinema)
    core.need(r"hash==kHudHash", r"before_hud\(context\);", "hud_desc.ViewDimension==D3D11_SRV_DIMENSION_TEXTURE2DMS")
    hud = core.slots("hud", "PS", "ShaderResources", after=core.find(r"voidbefore_hud\("))
    scene = core.find(r"OMGetRenderTargets\(1,&target_view,nullptr\)", after=hud)
    samples = core.find(r"Texture2DMS<float4,(\d+)>Hud:")
    core.need(r"hud\.rgb\+scene\*\(1\.0-hud\.a\)")
    game.add("hud", "ps", "hud", core.hashes("kHudHash"),
             "The multisampled overlay is distinct from the current render target just before HUD composition.",
             [srv("ui", hud, at(hud, 0), dimension="Texture2DMS", samples=int(samples.args[0]),
                  alpha="premultiplied"),
              field("hudless", scene, "rtv-before", method="shader.rtv", words=[0], timing="before draw")], core)
    stretch = core.find(r"boolat_stretch\(")
    source = core.slots("input", "PS", "ShaderResources", after=stretch)
    screen = core.find(r"OMGetRenderTargets\(1,&view,nullptr\)", after=source)
    core.need(r"hash==kStretchHash", r"returnat_stretch\(context\)",
              r"a.Width==g_width_render&&b.Width>a.Width", r"upscale\(context,from,g_temporal_copy,")
    game.add("stretch", "ps", "upscale", core.hashes("kStretchHash"),
             "The copy is an upscale only when the render source is smaller than the matched display target.",
             [srv("color", source, at(source, 0)), target(screen)], core, operation="stretch or copy")


def view_ray_camera(core, buffers):
    view = core.find(r"cbufferViewport:register\(b(\d+)\)")
    aa = core.find(r"cbufferAntialias:register\(b(\d+)\)\{float4Params0;float4Params1;")
    core.need(r"Params1\.y/\(depth-Params1\.x\)", r"\(uv\*Params0\.xy\+Params0\.zw\)\*distance,-distance,1\.0")
    current = core.find(r"dot\(view,V\[(\d+)\]\),dot\(view,V\[(\d+)\]\),dot\(view,V\[(\d+)\]\)")
    prev = core.find(r"dot\(world,V\[(\d+)\]\),dot\(world,V\[(\d+)\]\),dot\(world,V\[(\d+)\]\)")
    first, before = int(current.args[0]), int(prev.args[0])
    require(list(map(int, current.args)) == [first, first + 1, first + 2]
            and list(map(int, prev.args)) == [before, before + 1, before + 3],
            "review view-to-world and previous XYW rows")
    return cbv("camera", prev, "view-ray-prev-xyw", at(buffers, view.args[0]), first * 16, before * 16,
               at(buffers, aa.args[0]), 0, order="row-major", rows="xyw"), current, prev


def watch_dogs(game):
    core = game.unit("wddlss.cpp")
    game.api("dx11", core)
    core.need(r"shader_hash\(ps\)", r"hash==kResolveHash\|\|hash==kResolveNoHistoryHash",
              r"at_resolve\(context1\)", r"if\(changed\)g_reset=true", r"mapped=game_hash\(hash\)",
              r"mapped==kResolveTransitionHash\?kResolveNoHistoryHash:mapped", r"entry\.mod==hash",
              r"CSSetConstantBuffers\(0,2,constants\)", r"CSSetShaderResources\(0,3,srvs\)",
              r"velocity\.x>1\.0", r"velocity\.x-=2\.0", r"velocity\.y==-1\.0",
              r"Motion\[id\.xy\]=-velocity\*float2\(size\)")
    resolve = core.find(r"boolat_resolve\(")
    slots = core.slots("srvs", "PS", "ShaderResources", after=resolve)
    buffers = core.slots("constants", "PS", "ConstantBuffers", after=resolve)
    depth = core.find(r"srvs\[(\d+)\]->GetResource\(&depth\)", after=slots)
    color = core.find(r"srvs\[(\d+)\]->GetResource\(&color\)", after=slots)
    motion = core.find(r"Texture2D<float2>Velocity:register\(t(\d+)\)")
    core.find(rf"srvs\[{motion.args[0]}\]!=nullptr", after=slots)
    camera, current, prev = view_ray_camera(core, buffers)
    offset = core.find(r"g_jitter_x=halton\(g_phase,2\)")
    core.need(r"g_jitter_y=halton\(g_phase,3\)", r"RSSetViewports\(1,viewports\)")
    game.doc.need("depthR24G8", "velocityR16G16F")
    b, view_to_world, previous, ray_slot, _ = camera["words"]
    fields = [
        srv("depth", depth, at(slots, depth.args[0]), resource_format="R24G8"),
        srv("color", color, at(slots, color.args[0]), hdr=True),
        srv("motion", motion, at(slots, motion.args[0]), channels="xy", resource_format="R16G16_FLOAT",
            direction="current-minus-previous", encoding="uv", uv_scale=[-1, -1],
            subtract_x_if_above_one=2, absent_y=-1),
        cbv("camera", prev, "vp-prev", b, previous, order="row-major", rows="xyw"),
        camera,
        algorithm("motion", current, "camera fallback for unwritten vectors", sentinel_y=-1,
                  view_to_world=[b, view_to_world], ray_and_depth_cbv=ray_slot),
        algorithm("jitter", offset, "Halton viewport offset", source="add-on"),
    ]
    for label, symbol, history in (("resolve", "kResolveHash", True), ("upscale", "kResolveNoHistoryHash", False)):
        hashes = core.hashes(symbol)
        if not history:
            hashes.extend(core.hashes("kResolveTransitionHash"))
        reason = "Temporal SMAA uses a velocity flag and an unwritten sentinel. Missing object vectors need camera reprojection."
        game.add(label, "ps", "taa", hashes, reason, fields.copy(), core, game_history=history)
        # The alternative no-history shader has only a structural match in
        # the mod's own source. Do not sign the unobserved variant as a reader.
        mod = core.find(rf"\{{0x([\da-fA-F]+),{symbol}\}}")
        if history:
            variant = fields.copy()
            evidence = "The add-on remaps a Windy City II shader to the original temporal resolve."
        else:
            variant = [field("pass", mod, "unobserved no-history equivalent", kind="hint", score=70)]
            evidence = "The Windy City II no-history alias is a candidate, with no reported observation of the draw."
        game.add("windy-" + label, "ps", "taa", mod.args, evidence, variant, core, mod="Windy City II",
                 game_history=history)



def doom_2016(game):
    loader = game.unit("loader.cpp")
    core, decoder = game.unit("core.cpp"), game.unit("dlss.h")
    game.api("opengl", loader)
    core.need(r"classify\(\)\.fs!=kResolveHash", r"glGetUniformLocation_\(program,name\)",
              r"glGetUniformiv_\(program,location,&unit\)", r"glGetIntegerv\(GL_TEXTURE_BINDING_2D,&texture\)")
    before = core.find(r"voidnote_resolve\(")
    inputs = core.find(r'in\.color=bound_texture\(GLuint\(program\),"(samp_\w+)"\);in\.velocity=bound_texture\(GLuint\(program\),"(samp_\w+)"\);in\.depth=bound_texture\(GLuint\(program\),"(samp_\w+)"\)', after=before)
    fraction = core.find(r"std::abs\(in\.low\[3\]\[0\]\*g_scene_w-g_render_w\)")
    jitter = core.find(r"constdoublepx=jx\*t_vp\.width\*0\.5,py=jy\*t_vp\.height\*0\.5;")
    object_mv = decoder.find(r"if\(object\.x<1\.0\)motion=-object\*uFull;")
    camera_mv = decoder.find(r"motion=w>0\.0001\?vec2\(dot\(world,uHigh\[2\]\),dot\(world,uHigh\[3\]\)\)/w\*uSize-uv\*uSize")
    finish = core.find(r"if\(scaled\)\{if\(!own_texture\(g_full,")
    core.need(r"g_resolve\.dest=g_full\.tex", r"g_resolve\.dest=game_dest;")
    fields = [
        field("color", inputs, inputs.args[0], method="shader.sampler", hdr=True),
        field("depth", inputs, inputs.args[2], method="shader.sampler"),
        field("motion", inputs, inputs.args[1], encoding="object UV current-minus-previous",
              coverage="object only", absent_x_at_least=1.0),
        algorithm("motion", object_mv, "object motion scaled to output pixels", sign=[-1, -1]),
        algorithm("motion", camera_mv, "camera reprojection for missing object motion",
                  units="render pixels", origin="lower-left"),
        algorithm("jitter", jitter, "perspective row projection to render pixels"),
        algorithm("dimensions", fraction, "render fraction checked against actual viewport",
                  uniform="_fa_freqLow[3].xy"),
        algorithm("sr", finish, "preserve scaled TAA history and deliver a separate full-size image"),
    ]
    game.add("resolve", "ps", "taa", core.hashes("kResolveHash"),
             "The OpenGL TSSAA resolve has named source samplers; object-only velocity requires its own reconstruction.",
             fields, core, decoder, shader_source="OpenGL fragment program", origin="lower-left")

    game.api("vulkan", loader)
    core, decoder = game.unit("vk_core.cpp"), game.unit("shaders/vk_inputs.comp")
    core.need(r"if\(l\.fs==kResolveHash\)\{note_resolve\(cmd,l\)",
              r"constBound&bound=l\.bound\[0\]", r"t->second\.find\(i<<8\)",
              r"memcpy\(h,high\+d\[0\]\.offset\+bound\.offsets\[0\],sizeof\(h\)\)",
              r"memcpy\(in\.low,low\+d\[1\]\.offset\+bound\.offsets\[1\]")
    inputs = core.find(r"in\.depth=native\(d\[(\d+)\]\.view\);in\.velocity=native\(d\[(\d+)\]\.view\);in\.color=native\(d\[(\d+)\]\.view\)")
    jitter = core.find(r"in\.jitter\[0\]=plain\?0:std::log\(right/left\)\*\(9\.0f/32\.0f\);in\.jitter\[1\]=plain\?0:-std::log\(bottom/top\)\*\(9\.0f/32\.0f\);")
    object_mv = decoder.find(r"if\(object\.x<1\.0\)motion=-object\*pc\.full;")
    camera_mv = decoder.find(r"motion=w>0\.0001\?\(vec2\(dot\(world,pc\.prev\[1\]\),dot\(world,pc\.prev\[2\]\)\)/w-uv\)\*pc\.size")
    flush = core.find(r"if\(g_dlss\.run\(native\(cmd\),l\.in,g_frame,g_sharpness\)&&scaled\)")
    # The Vulkan descriptor bindings are not D3D register numbers. Record
    # their actual layout without claiming an equivalent Nexus reader.
    fields = [field(role, inputs, "descriptor image", descriptor_set=0, binding=int(slot))
              for role, slot in zip(("depth", "motion", "color"), inputs.args)]
    fields[1]["detail"].update(encoding="object UV current-minus-previous", coverage="object only", absent_x_at_least=1.0)
    fields += [
        algorithm("motion", object_mv, "object motion scaled to output pixels", sign=[-1, -1]),
        algorithm("motion", camera_mv, "camera reprojection for missing object motion",
                  units="render pixels", origin="upper-left"),
        algorithm("jitter", jitter, "filter-weight ratio yields jitter with inverted vertical sign",
                  units="pixels"),
        algorithm("sr", flush, "evaluate on the game's command buffer after ending the render pass"),
    ]
    game.add("resolve", "ps", "taa", core.hashes("kResolveHash"),
             "The Vulkan TSSAA resolve uses its own descriptor-set layout and top-row-first input conversion.",
             fields, core, decoder, shader_source="SPIR-V", origin="upper-left")


def wolf_old_blood(game):
    core, decoder = game.unit("core.cpp"), game.unit("dlss.h")
    game.api("opengl", game.unit("loader.cpp"))
    known = core.find(r"c\.grade=it->second\.hash\[5\]==0x([\da-fA-F]+)")
    structural = core.find(r'c\.grade=depth&&uses\(text,"samp_viewcolormap"\)&&uses\(text,"samp_glaremap"\)')
    observed = game.doc.find(r"Thegradeis"+chr(96)+r"([\da-fA-F]+)"+chr(96)+r"here")
    core.need(r"glGetUniformLocation\(program,name\)", r"glGetUniformiv\(program,location,&unit\)",
              r"glGetIntegerv\(GL_TEXTURE_BINDING_2D,&texture\)")
    first = core.find(r'color=bound_texture\(t_pipe,"(samp_\w+)"\),depth=bound_texture\(t_pipe,"(samp_\w+)"\)', after=core.find(r"voidmaybe_dlaa\("))
    second = core.find(r'color=bound_texture\(t_pipe,"(samp_\w+)"\),depth=bound_texture\(t_pipe,"(samp_\w+)"\)', after=core.find(r"if\(c\.grade&&g_sr_frame!=g_frame\)"))
    require(first.args == second.args, "review Wolfenstein TOB DLAA and SR inputs independently")
    camera = core.find(r"memcpy\(g_inv_cur,static_cast<constfloat\*>\(values\)\+4,sizeofg_inv_cur\)")
    motion = decoder.find(r"if\(clip\.w>0\.0001&&d>=uNearDepth\)motion=")
    jitter = core.find(r"g_jx=\(halton\(phase,2\)-0\.5f\)\*g_jitter_strength;")
    replay = core.find(r"objmotion::replay\(")
    fields = [
        field("color", first, first.args[0], method="shader.sampler", hdr=False),
        field("depth", first, first.args[1], method="shader.sampler"),
        field("pass", observed, "grade observed in the upstream capture", kind="hint", score=85,
              shared_known_hash=shader(known.args[0])),
        algorithm("pass", structural, "recognize grade by its sampler signature"),
        algorithm("camera", camera, "capture inverse projection rows from the SSR pass"),
        algorithm("motion", motion, "camera reprojection from scene depth", units="render pixels", origin="lower-left"),
        algorithm("motion", replay, "optional object-motion draw replay"),
        algorithm("jitter", jitter, "Halton viewport offsets", source="add-on", units="pixels"),
    ]
    # The known hashes inherited from The New Order already have source
    # evidence. This new observation is the different grade seen in TOB.
    game.add("grade", "ps", "grading", observed.args,
             "The Old Blood uses the shared id Tech 5 grade semantics but the documented capture has a distinct shader identity.",
             fields, core, decoder, shader_source="OpenGL fragment program", origin="lower-left")


# Metadata only. All signatures and binding indices come from the respective
# pass readers, including both branches of the multi-API Resident Evil 3 loader.
READERS = {
    "acsyndicate": (syndicate, "assassins-creed-syndicate", "ac-syndicate", "AnvilNext 2"),
    "doom2016": (doom_2016, "doom-2016", "doom-2016", "id Tech 6"),
    "evilwithin": (evil_within, "the-evil-within", "evilwithin", "id Tech 5"),
    "evilwithin2": (evil_within_2, "the-evil-within-2", "evilwithin2", None),
    "nfs2015": (nfs, "need-for-speed-2015", "nfs-2015", None),
    "re2": (resident, "resident-evil-2", "re2", "RE Engine"),
    "re3": (resident, "resident-evil-3", "re3", "RE Engine"),
    "thehunter": (hunter, "thehunter-call-of-the-wild", "thehunter", None),
    "watchdogs": (watch_dogs, "watch-dogs", "watch-dogs", "Disrupt"),
    "wolfneworder": (wolfenstein, "wolfenstein-the-new-order", "wolfenstein-tno", "id Tech 5"),
    "wolfoldblood": (wolf_old_blood, "wolfenstein-the-old-blood", "wolfenstein-tob", "id Tech 5"),
}


def extract(src):
    license_text = src.text("LICENSE")
    require("MIT License" in license_text and "Gabarsolon" in license_text, "review add-on license")
    index = src.text("README.md")
    records = []
    for folder in sorted({f.partition("/")[0] for f in src.files if "/src/" in f and f.endswith(".cpp")}):
        require(folder in READERS, f"review new add-on {folder}")
        function, game_id, doc, engine = READERS[folder]
        title = re.search(rf"^\|\s*([^|]+?)\s*\|\s*\[{re.escape(folder)}\]", index, flags=re.M)
        require(title is not None, f"missing title for {folder}")
        name = re.sub(r", DX1[12].*$", "", title[1])
        if folder == "doom2016":
            name = re.sub(r", OpenGL and Vulkan$", "", name)
        if folder in ("re2", "re3"):
            name = re.sub(r" \(\d{4}\)$", "", name)
        addon = Game(src, folder, name, game_id, doc, engine)
        if folder in {"doom2016", "wolfoldblood"}:
            Unit(src, folder + "/THIRD-PARTY-NOTICES.txt").need("sourceislicensedundertheincludedMITLICENSE")
        if folder == "thehunter":
            notice = Unit(src, "thehunter/NOTICE.txt")
            notice.need("Add-onsource:MIT")
        function(addon)
        records.extend(addon.records)
    require(records, "no add-on source folders found")
    return records
