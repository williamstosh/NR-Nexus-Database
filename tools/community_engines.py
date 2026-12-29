"""Read game-side rendering contracts from six public upscalers, without loading their code."""
from __future__ import annotations

from dataclasses import dataclass
import re

from catalog import require

VERSION = 1

# Keep line coordinates stable when stripping disabled examples and diagnostic text.
_COMMENT = re.compile(r'//[^\n]*|/\*.*?\*/', re.S)
_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')
_FORMAT = {"r16g16_float": 34, "r16g16_unorm": 35, "r24_g8_typeless": 44, "r24g8_typeless": 44,
           "r16g16b16a16_float": 10, "r11g11b10_float": 26, "x24_typeless_g8_uint": 47}


def _blank(m):
    return re.sub(r"[^\n]", " ", m[0])


@dataclass(frozen=True)
class Site:
    path: str
    line: int
    groups: tuple

    def integer(self, index=0):
        return int(self.groups[index], 0)


class File:
    def __init__(self, src, path):
        require(path in src.files, f"{src.project}: missing {path}")
        self.path = path
        text = src.text(path)
        for tag in re.findall(r"SPDX-License-Identifier:\s*([^\r\n]+)", text):
            require(tag.strip() == "MIT", f"{path}: review changed license")
        self.text = _COMMENT.sub(_blank, text)
        self.code = _STRING.sub(_blank, self.text)

    def hits(self, pattern, *, strings=False, scope=None):
        text = self.text if strings else self.code
        begin, end = 0, len(text)
        if scope:
            fn = re.search(r"(?m)^[ \t]*(?:\w+[ \t*]+)+" + scope + r"\s*\([^;{}]*\)\s*\{", self.code)
            require(fn, f"{self.path}: missing function {scope}")
            begin, depth = fn.end(), 1
            for brace in re.finditer("[{}]", self.code[begin:]):
                depth += 1 if brace[0] == "{" else -1
                if not depth:
                    end = begin + brace.start()
                    break
            require(not depth, f"{self.path}: incomplete function {scope}")
        return [Site(self.path, text.count("\n", 0, m.start()) + 1, m.groups())
                for m in re.compile(pattern, re.S).finditer(text, begin, end)]

    def one(self, pattern, *, strings=False, scope=None):
        hits = self.hits(pattern, strings=strings, scope=scope)
        require(len(hits) == 1, f"{self.path}: expected one {pattern[:68]}, found {len(hits)}")
        return hits[0]

    def number(self, name):
        return self.one(r"\b" + name + r"\s*=\s*(0x[\da-fA-F]+|\d+)\b").integer()

    def check(self, *terms):
        for term in terms:
            require(re.search(term, self.code, re.S), f"{self.path}: review {term[:68]}")


def fact(site, role, value, *, kind="algorithm", score=88, **detail):
    field = dict(field=role, kind=kind, score=score, path=site.path, line=site.line, value=value)
    if detail:
        field["detail"] = detail
    return field


def binding(site, role, slot, *, value="srv", offsets=(), fmt=0, score=96, **detail):
    method = "shader.output" if role == "pass" else "shader.cbv" if offsets else "shader.srv"
    return dict(fact(site, role, value, kind="binding", score=score, **detail),
                method=method, format=fmt, words=[slot, *offsets])


class Game:
    def __init__(self, src, game_id, name, engine, api):
        self.src = src
        license_text = src.text("LICENSE")
        require(license_text.lstrip().startswith("MIT License"), f"{src.project}: review root license")
        authors = re.findall(r"Copyright \(c\) \d{4} ([^\r\n]+)", license_text)
        require(authors, f"{src.project}: review attribution")
        self.info = dict(game_id=game_id, name=name, engine=engine, api=api,
                         route="native", license="MIT", authors=authors)
        self.rows = []

    def file(self, path):
        return File(self.src, "src/" + path)

    def add(self, ident, reason, match, fields, *sources):
        paths = list(dict.fromkeys([s.path for s in sources] + [f["path"] for f in fields]))
        self.rows.append(dict(self.info, id=ident, reason=reason, paths=paths, match=match, fields=fields))


def _styx_shaders(host):
    # The hash seed is shorter than the FNV-1a 64-bit offset basis.
    host.check(r"pipeline_subobject_type::pixel_shader", r"\bh\s*=\s*1469598103934665603ull",
               r"\bb\s*<\s*d->code_size", r"\bh\s*=\s*\(h\s*\^[^;]+d->code\)\[b\]\)\s*\*\s*1099511628211ull",
               r"PsHash\(g_ps\)")
    table = host.one(r"\bkTaaShaders\s*\[\]\s*=\s*\{([^{}]+)\}")
    values = table.groups[0].strip().removesuffix(",").split(",")
    hashes = [re.fullmatch(r"0x([0-9a-fA-F]{1,16})[uUlL]*", value.strip()) for value in values]
    require(all(hashes), f"{host.path}: unsupported hash initializer")
    indices = [x.integer() for x in host.hits(r"ps\s*!=\s*kTaaShaders\[(\d+)\]")]
    require(indices and max(indices) < len(hashes), f"{host.path}: unresolved TAA identity")
    return [{"algorithm": "fnv1a64-short", "hash": hashes[i][1].lower().zfill(16)} for i in indices]


def _styx(game):
    host, motion = game.file("addon.cpp"), game.file("shaders/motion.hlsl")
    signatures = _styx_shaders(host)
    host.check(r"indexCount\s*!=\s*3", r"!g_dsv", r"vi\.fmt\s*=\s*d\.texture\.format",
               r"NVSDK_NGX_DLSS_Feature_Flags_DepthInverted", r"Jitter_Offset_X,\s*jitterNdc\[0\]\s*\*\s*0\.5f",
               r"Jitter_Offset_Y,\s*-jitterNdc\[1\]\s*\*\s*0\.5f")
    color = host.one(r"ViewInfo\s+color\s*=\s*GetViewInfo\(dev,\s*g_psSrv\[(\d+)\]\)")
    inputs = host.one(r"resource_view\s+srvs\[3\]\s*=\s*\{([^;]+)\};")
    slots = list(map(int, re.findall(r"g_psSrv\[(\d+)\]", inputs.groups[0])))
    require(len(slots) == len(set(slots)) == 3 and slots[2] == color.integer(), "Styx: changed prepass inputs")
    formats = {s.integer(): _FORMAT[s.groups[1]] for s in host.hits(
        r"GetViewInfo\(dev,\s*g_psSrv\[(\d+)\]\)\.fmt\s*==\s*format::(\w+)")}
    out = host.one(r"rt\.fmt\s*!=\s*format::(\w+)")
    target = host.one(r"ViewInfo\s+out\s*=\s*GetViewInfo\(dev,\s*g_rtv(\d+)\)")
    cb = host.one(r"PSGetConstantBuffers\((\d+),\s*1,\s*&viewCb\)").integer()
    size = host.number("kViewSize")
    matrices = [host.one(r"memcpy\(p\." + name + r",\s*view\.data\(\)\s*\+\s*(\d+),\s*64\)")
                for name in ("clipToTranslatedWorld", "prevTranslatedWorldToClip")]
    delta = host.one(r"translationDelta\[i\]\s*=\s*ReadF\(view,\s*(\d+)\s*\+\s*4\s*\*\s*i\)"
                     r"\s*-\s*ReadF\(view,\s*(\d+)\s*\+\s*4\s*\*\s*i\)")
    jitter = [host.one(r"p\." + name + r"\[" + str(i) + r"\]\s*=\s*ReadF\(view,\s*(\d+)\)")
              for name in ("jitterNdc", "prevJitterNdc") for i in range(2)]
    dims = host.one(r"memcpy\(size,\s*src\s*\+\s*(\d+),\s*16\)")
    offsets = [m.integer() for m in matrices] + [delta.integer(), delta.integer(1)]
    require(all(0 <= off <= size - n for off, n in zip(offsets, (64, 64, 12, 12)))
            and all(j.integer() <= size - 4 for j in jitter) and dims.integer() <= size - 16,
            f"{host.path}: constants outside the view")
    motion.check(r"SceneDepth\s*:\s*register\(t0\)", r"Velocity\s*:\s*register\(t1\)",
                 r"SceneColor\s*:\s*register\(t2\)", r"row_major\s+float4x4\s+ClipToTranslatedWorld",
                 r"row_major\s+float4x4\s+PrevTranslatedWorldToClip", r"enc\.x\s*>\s*0",
                 r"0\.499\s*\*\s*0\.5", r"32767\.0\s*/\s*65535\.0", r"JitterNdc\s*-\s*PrevJitterNdc",
                 r"float2\(-deltaNdc\.x\s*\*\s*0\.5,\s*deltaNdc\.y\s*\*\s*0\.5\)")
    decode = motion.one(r"\bdeltaNdc\s*=\s*\(enc\s*\*")
    game.info["engine_version"] = "4.13"
    game.add("styx2-taa", "The main and responsive TAA draws share the same View buffer and source textures.",
             {"stage": "ps", "pass": "taa", "shaders": signatures, "draw_count": 3, "dsv": True,
              "view_bytes": size, "color_extent": "same-as-rtv"}, [
        binding(inputs, "depth", slots[0], resource_format=formats[slots[0]], reversed_z=True),
        binding(color, "color", color.integer()),
        binding(inputs, "motion", slots[1], resource_format=formats[slots[1]], coverage="written-objects"),
        binding(out, "pass", target.integer(), value="rtv", resource_format=_FORMAT[out.groups[0]]),
        binding(matrices[0], "camera", cb, value="clip-world-prev", offsets=offsets,
                order=["clip-to-translated-world", "previous-translated-world-to-clip",
                       "previous-pre-view-translation", "pre-view-translation"], major="row", jittered=True),
        binding(jitter[0], "jitter", cb, value="ndc+-", offsets=[j.integer() for j in jitter],
                order=["x", "y", "previous-x", "previous-y"]),
        binding(dims, "dimensions", cb, value="float2", offsets=[dims.integer()], includes_reciprocals=True),
        fact(decode, "motion", "ue4-object-or-translated-camera", object_when="encoded-x-positive",
             bias=[32767, 65535], divisor=0.2495, subtract_jitter_difference=True, ndc_to_uv=[-0.5, 0.5]),
        fact(host.one(r"if\s*\(!Evaluate\(ctx,\s*g_pass\.color,\s*w,\s*h,"), "sr", "native-hdr-at-taa"),
    ], host)
    host.check(r"g_pending\.frame\s*!=\s*g_frameId", r"g_pending\.upscale\s*=\s*true",
               r"g_backBuffers\.begin\(\)", r"src\.width\s*==\s*g_pending\.width",
               r"src\.height\s*==\s*g_pending\.height")
    final = host.one(r"ViewInfo\s+src\s*=\s*GetViewInfo\(dev,\s*g_psSrv\[(\d+)\]\)")
    game.add("styx2-final", "Below display resolution the same frame's TAA inputs are consumed after tone mapping.",
             {"stage": "ps", "pass": "final-upscale", "same_frame": "styx2-taa", "target": "backbuffer"}, [
        binding(final, "hudless", final.integer(), score=85, timing="before-ui", extent="pending-render-size"),
        fact(host.one(r"if\s*\(!Evaluate\(ctx,\s*g_pass\.color,\s*rw,\s*rh,"), "sr", "deferred-after-tonemap"),
    ], host)


def _packed(text, vector=False):
    """Offsets for packed 32-bit members, or a sequence of full HLSL registers."""
    members = {}
    offset = 0
    for entry in text.split(";"):
        if not entry.strip():
            continue
        m = re.fullmatch(r"\s*(float4|float|uint32_t)\s+(.+?)\s*", entry, re.S)
        require(m and (m[1] == "float4") == vector, "review constant buffer layout")
        for name in m[2].split(","):
            token = re.fullmatch(r"\s*(\w+)(?:\[(\d+)\])?\s*", name)
            require(token and token[1] not in members, "ambiguous constant buffer member")
            members[token[1]] = offset
            offset += int(token[2] or 1) * (16 if vector else 4)
    return members, offset


def _grb_projection(pair, basis):
    """The same pass buffer supplies both jittered VPs, their projection and the eye."""
    require(pair["words"][0] == basis["words"][0], "GRB: camera inputs no longer share one CB")
    position = basis["words"][1]
    return {**pair, "words": [*pair["words"], pair["detail"]["projection"], position],
            "detail": {**pair["detail"], "eye": position, "previous_projection": "prior-frame"}}


def _grb(game):
    host, shaders, config = game.file("mod.cpp"), game.file("shaders.h"), game.file("log_config.cpp")
    marker = host.one(r'MemFind\(code,\s*len,\s*"(\w+)"\)\s*&&\s*MemFind\(code,\s*len,\s*"(\w+)"\)'
                      r'\)\s*\{\s*LONG\s+\w+\s*=\s*InterlockedIncrement\(&s_taaCount\)', strings=True)
    host.check(r"ID3D11PixelShader\*\s+volatile\s+s_taaPS", r"job->color\s*=\s*srvColor",
               r"job->motion\s*=\s*srvMotion", r"job->depth\s*=\s*srvDepth", r"job->resp\s*=\s*srvResp",
               r"PSGetConstantBuffers1\(0,\s*\d+,\s*cb,\s*cbFirst,", r"tc\.subPixelJitter\[0\]\s*\*\s*g_cfg.jitterSignX",
               r"tc\.subPixelJitter\[1\]\s*\*\s*g_cfg.jitterSignY", r"lowW\s*>\s*fullW", r"lowH\s*>\s*fullH")
    base = host.one(r"PSGetShaderResources\((\d+),\s*(\d+),\s*srv\)", scope="HandleTaa")
    inputs = []
    for role, suffix in (("color", "Color"), ("motion", "Motion"), ("depth", "Depth")):
        source = host.one(r"\bsrv" + suffix + r"\s*=\s*srv\[(\d+)\]")
        require(source.integer() < base.integer(1), "GRB: input outside PS descriptor range")
        inputs.append(binding(source, role, base.integer() + source.integer()))
    response = host.one(r"\bsrvResp\s*=\s*srv\[(\d+)\]")
    out = host.one(r"!srvDepth\s*\|\|\s*!rtv\[(\d+)\]")
    cb = host.one(r"ReadShadow\(cb\[(\d+)\],\s*ctx,\s*cbFirst\[\1\]\s*\*\s*16,\s*&job->tc,")
    pass_cb = host.one(r"ReadShadow\(cb\[(\d+)\],\s*ctx,\s*cbFirst\[\1\]\s*\*\s*16,\s*job->pass,")
    packed = host.one(r"#pragma\s+pack\(push,\s*4\)\s*struct\s+TaaConstants\s*\{([^{}]+)\}")
    fields, size = _packed(packed.groups[0])
    require(host.one(r"sizeof\(TaaConstants\)\s*==\s*(\d+)").integer() == size, "GRB: TAA packing changed")
    view = shaders.one(r"cbuffer\s+PassCB\s*:\s*register\(b(\d+)\)\s*\{([^{}]+)\}")
    projection, used = _packed(view.groups[1], True)
    require(view.integer() == pass_cb.integer() and used <= host.number("kPassBytes")
            and shaders.one(r"cbuffer\s+TAACB\s*:\s*register\(b(\d+)\)").integer() == cb.integer(),
            "GRB: copied and visible constant ranges disagree")
    signs = [config.one(r'g_cfg\.jitterSign' + axis + r'\s*=\s*ReadFloat\([^;]+,\s*(-?1\.0)f\)').groups[0]
             for axis in "XY"]
    jitter = "pixels" + "".join("-" if x.startswith("-") else "+" for x in signs)
    reset = host.one(r"job->reset\s*=\s*tc\.isolation\[(\d+)\]\s*==\s*0;")
    dispatch = host.one(r"\bif\s*\(!RunJob\(ctx,\s*j\)\)")
    shaders.check(r"if\s*\(NoMotionVector\s*==\s*0\)", r"dot\(m,\s*m\)\s*!=\s*0", r"vel\s*=\s*m\s*\*\s*0\.5",
                  r"float4\(ndc,\s*ViewZ\(d\),", r"vel\s*=\s*\(prev\s*-\s*ndc\)\s*\*\s*float2\(0\.5,\s*-0\.5\)",
                  r"rev\s*=\s*abs\(z0\)\s*>\s*abs\(z1\)")
    host.check(r"PFN_ExecuteCommandList\)\(ctx,\s*j->prefix,", r"PFN_ExecuteCommandList\)\(ctx,\s*cl,\s*restore\)")
    game.add("grb-taa", "The TAA draw exposes two ranged constant buffers and mixes object motion with view-space depth.",
             {"stage": "ps", "pass": "taa", "shader_markers": list(marker.groups),
              "taa_bytes": size, "cb_origin": "bound-first-constant", "responsive_srv": base.integer() + response.integer()}, [
        *inputs, binding(out, "pass", out.integer(), value="rtv"),
        binding(cb, "dimensions", cb.integer(), value="float2", offsets=[fields["lowResSize"]],
                output_byte_offset=fields["fullResSize"]),
        binding(cb, "jitter", cb.integer(), value=jitter, offsets=[fields["subPixelJitter"]], configurable_sign=True),
        binding(reset, "reset", cb.integer(), value="zero-flag", offsets=[fields["isolation"] + reset.integer() * 4],
                scalar="uint32"),
        binding(cb, "camera", cb.integer(), value="view-z-to-prev", offsets=[fields["reproj"]],
                input="ndc-xy-and-view-z", dot_rows=[0, 1, 3]),
        binding(pass_cb, "camera", pass_cb.integer(), value="projection", offsets=[projection["Proj0"]],
                major="row", clip_z_coefficients=projection["ClipZToViewZ"]),
        fact(shaders.one(r"\bvel\s*=\s*m\s*\*\s*0\.5"), "motion", "objects-or-view-z-reprojection",
             nonzero_xy_to_uv=[0.5, 0.5], disable_flag=[cb.integer(), fields["noMotionVector"]],
             ndc_to_uv=[0.5, -0.5], direction="current-to-previous"),
        fact(shaders.one(r"\brev\s*=\s*abs\(z0\)"), "depth", "compare-projected-endpoints",
             coefficients=[pass_cb.integer(), projection["ClipZToViewZ"]], reversed_if="absolute-view-z0-larger"),
        fact(dispatch, "sr", "deferred-context-evaluation", ordering=["prefix", "evaluation", "recorded-resolve"]),
    ], host, shaders, config)

    # The projection and near/far coefficients are independently used by
    # the pixel preparation and the optional frame-generation camera path.
    camera = game.file("slcam.cpp")
    host.check(r"\bSlCamUpdate\(job->pass,\s*job->tc\.reproj,", r"tc\.lowResSize\[0\]\s*\+\s*0\.5f",
               r"tc\.fullResSize\[0\]\s*\+\s*0\.5f")
    matrix_loads = {m.groups[1]: m for m in camera.hits(
        r"\bPass\(pass,\s*(\d+),\s*f,\s*16\);\s*M4\s+(\w+)\s*=\s*FromFloats\(f\)", scope="SlCamUpdate")}
    params = {name: camera.one(r"Pass\(pass,\s*(\d+),\s*" + name + r",\s*(\d+)\)", scope="SlCamUpdate")
              for name in ("eye", "dir", "vtw", "cz")}
    require(matrix_loads["Pc"].integer() == projection["Proj0"] and params["cz"].integer() == projection["ClipZToViewZ"]
            and all(v.integer() + 64 <= host.number("kPassBytes") for v in matrix_loads.values())
            and all(v.integer() + v.integer(1) * 4 <= host.number("kPassBytes") for v in params.values()),
            "GRB: inconsistent camera packing")
    camera.check(r"\bPu\.m\[0\]\[2\]\s*=\s*0\.0", r"\bPu\.m\[1\]\[2\]\s*=\s*0\.0",
                 r"\bInverse\(Pprev,\s*iPprev\)", r"\bToSL\(C,\s*o\.clipToPrev\)",
                 r"\bVPu\s*=\s*Mul\(Mul\(Pu,\s*iPc\),\s*VP\)",
                 r"\bPVPu\s*=\s*Mul\(Mul\(Pu,\s*iPprev\),\s*PVP\)",
                 r"\beye\[0\]\s*==\s*0\.0f\s*&&\s*eye\[1\]\s*==\s*0\.0f\s*&&\s*eye\[2\]\s*==\s*0\.0f")
    pair = binding(matrix_loads["VP"], "camera", pass_cb.integer(), value="vp-prev-column-jittered",
                   offsets=[matrix_loads[key].integer() for key in ("VP", "PVP")], major="row", vectors="column",
                   projection=matrix_loads["Pc"].integer(), jittered=True, requires_current_snapshot=True)
    basis = binding(params["eye"], "camera", pass_cb.integer(), value="camera-basis",
                    offsets=[params[key].integer() for key in ("eye", "dir", "vtw")],
                    order=["position", "forward", "view-to-world"], major="row")
    game.add("grb-frame-camera", "Frame generation reads view transforms from the TAA pass buffer. They require current-frame constants.",
             {"stage": "ps", "pass": "taa", "shader_markers": list(marker.groups), "cb_origin": "bound-first-constant",
              "pass_bytes": host.number("kPassBytes"), "purpose": "frame-generation"}, [
        pair, basis, _grb_projection(pair, basis),
        fact(camera.one(r"\bC\s*=\s*Mul\(PVPu,\s*iVPu\)"), "camera", "unjitter-current-and-previous-vp",
             previous_projection="prior-frame", requires_invertible=True, reject_origin_placeholder=True),
    ], host, camera, shaders)


def _marker(host, name, stage="ps"):
    code = host.one(r'Contains\(' + stage + r',\s*"([^"]+)"\)\)\s*return\s+Pass::k' + name + r';', strings=True)
    text = code.groups[0].replace("\\\\", "/")
    match = {"stage": stage, "shader_markers": [text.lstrip("/")]}
    if text.startswith("/"):
        match["marker_path"] = "normalized-separators"
    return match


def _water_depth(game, host, scene_cb, projection_offset):
    # Trace the *replacement* conversion back to the scene VS constants.
    # The shader's b0/t0 belong to the add-on's pass, not the water draw.
    water = host.one(r"BoundResource\(cmd_list,\s*shader_stage::pixel,\s*(\d+)\)\.handle\s*!=\s*g_ssr_linear\.load\(\)",
                     scope="SsrWaterDraw")
    redirect = host.one(r"RedirectShaderResource\(cmd_list,\s*shader_stage::pixel,\s*(\d+),\s*g_water_ssr\.LinearDepthSrv\(\)",
                        scope="SsrWaterDraw")
    require(redirect.integer() == water.integer(), "Review water reflection input redirection")
    projection = host.one(r"out->depth_scale\s*=\s*proj\[(\d+)\];\s*out->depth_bias\s*=\s*proj\[(\d+)\];")
    host.check(r"depth_scale\s*=\s*g_scene\.depth_scale;\s*depth_bias\s*=\s*g_scene\.depth_bias;",
               r"depth_bias\s*>\s*0\.0f", r"depth_param\[2\]\s*=\s*\{depth_scale,\s*1\.0f\s*/\s*depth_bias\}",
               r"g_water_ssr\.ConvertDepth\([^;]*\(full\),\s*depth_param\)", r"g_ssr_linear\s*=\s*linear\.handle;")
    convert = game.file("water_ssr.cpp")
    convert.check(r"kLinearDepthFormat\s*=\s*DXGI_FORMAT_R16_FLOAT\b",
                  r"sv\.Format\s*=\s*kLinearDepthFormat\s*;[^{}]*CreateShaderResourceView\(set\.linear_depth,",
                  r"pso\.RTVFormats\[0\]\s*=\s*kLinearDepthFormat;", r"\{depth_param\[0\],\s*depth_param\[1\]\}")
    shader = game.file("water_ssr.hlsl")
    shader.check(r"float\s+linear_depth\s*:\s*SV_Target\b", r"float\s+d\s*=\s*0;",
                 r"if\s*\(all\(p\s*<\s*g_Share\)\)", r"o\.depth\s*=\s*d;")
    require(len(shader.hits(r"d\s*=\s*max\(d,\s*g_Depth\.Load\(")) == 3, "Review water depth downsampling")
    encode = shader.one(r"o\.linear_depth\s*=\s*-\(g_DepthParam\.y\s*\*\s*\(g_DepthParam\.x\s*-\s*d\)\)\s*;")
    return [
        binding(water, "depth", water.integer(), value="srv.x.reciprocal-view-z", score=86,
                depth_evidence_version=1, encoding="reciprocal-view-z", channels="x",
                scope="Redirected reflection input only. Confirm the producer before decoding the original view.",
                redirect_line=redirect.line, replacement_format=54),
        fact(projection, "depth", "projection-depth-coefficients", source="elden-ring-scene", stage="vs",
             cbv=scene_cb, scale_offset_bytes=projection_offset + 4 * projection.integer(),
             bias_offset_bytes=projection_offset + 4 * projection.integer(1),
             requires="Use projection terms paired with the producer. Cached scene parameters may be from a previous draw."),
        fact(encode, "depth", "reciprocal-view-depth", encode="(device_z - scale) / bias",
             decode="sample * bias + scale", requires="Positive bias and finite projection scale.",
             reduction="maximum device Z over up to 2x2 source texels", reversed_z=True, outside_device_z=0),
    ], convert


def _elden(game):
    host, fg, alpha = game.file("addon.cpp"), game.file("frame_generation.cpp"), game.file("ui_alpha.hlsl")
    host.check(r"code\.find\(needle\)", r"shader->code_size", r"Pass::kTaa\s*&&\s*vertex_count\s*==\s*3\s*&&\s*instance_count\s*==\s*1",
               r"md\.texture\.format\s*==\s*format::r16g16_float", r"cd\.texture\.format\s*==\s*td\.texture\.format",
               r"mv_scale\s*=\s*\(g_config\.flip_motion\s*\?\s*1\.0f\s*:\s*-1\.0f\)",
               r"g_mv_full_basis\s*\?\s*height\s*:\s*in_height", r"g_config\.use_depth_copy\s*\?\s*data.depth_copy\s*:\s*data.depth")
    fg.check(r"depthInverted\s*=\s*sl::Boolean::eTrue", r"motionVectorsJittered\s*=\s*sl::Boolean::eFalse")
    host.check(r"RegisterKind::kShaderResource,\s*reg,\s*0,")

    def pixel(var, scope="OnDraw"):
        return host.one(r"\b" + var + r"\s*=\s*BoundResource\(cmd_list,\s*shader_stage::pixel,\s*(\d+)\)", scope=scope)

    depth, copy = pixel(r"data->depth"), pixel(r"data->depth_copy")
    prep = _marker(host, "MotionPrep")
    game.add("elden-ring-motion-prep", "The main depth resource and optional depth copy precede TempAA.",
             {**prep, "pass": "motion-preprocess"}, [
        binding(depth, "depth", depth.integer(), resource="main-depth-stencil", reversed_z=True),
        binding(copy, "depth", copy.integer(), score=90, resource="optional-depth-copy", alternative=True),
    ], host, fg)
    # Only use the actual evaluation site. Development captures read the same resources elsewhere.
    taa = _marker(host, "Taa")
    color = pixel("color", "ReplaceTaa")
    motion = pixel("motion", "ReplaceTaa")
    output = host.one(r"\btarget\s*=\s*dev->get_resource_from_view\(state->render_targets\[(\d+)\]\);\s*resource\s+depth\s*=")
    game.add("elden-ring-taa", "TempAA binds the HDR image and the two-channel velocity field. Depth comes from the earlier prep pass.",
             {**taa, "pass": "taa", "vertices": 3, "instances": 1, "depth_pass": "elden-ring-motion-prep",
              "same_extent": ["color", "depth", "motion", "target"]}, [
        binding(color, "color", color.integer(), format_matches="target"),
        binding(motion, "motion", motion.integer(), resource_format=34, jittered=False),
        binding(output, "pass", output.integer(), value="rtv"),
        fact(host.one(r"in\.mv_scale_x\s*=\s*mv_scale;"), "motion", "height-relative-xy",
             units="render-height", pixel_signs=[-1, -1], configurable_sign=True),
        fact(host.one(r"const\s+bool\s+ok\s*=\s*g_dlss\.Evaluate\(native,\s*in\)"), "sr", "evaluate-at-taa"),
    ], host, fg)
    scene = _marker(host, "Scene", "vs")
    cb = host.number("kSceneParamRegister")
    length = host.number("kSceneParamBytes")
    offsets = {site.groups[0]: site.integer(1) for site in host.hits(r"\bk(\w+)\s*=\s*(\d+)\s*/\s*4\s*;")}
    host.check(r"shader_stage::vertex,\s*RegisterKind::kConstantBuffer,\s*kSceneParamRegister,\s*0",
               r"range\.size\s*<\s*kSceneParamBytes", r"\bproj\s*=\s*f\s*\+\s*kMatrixProj",
               r"out->width\s*=\s*f\[kScreenSize\]", r"out->height\s*=\s*f\[kScreenSize\s*\+\s*1\]",
               r"f\s*\+\s*kScreenPercentage", r"\bscene\.jitter_ndc_x\s*\*\s*0\.5f\s*\*\s*in_width",
               r"-scene\.jitter_ndc_y\s*\*\s*0\.5f\s*\*\s*in_height")
    vp = host.one(r"memcpy\(out->fg\.view_proj,\s*f\s*\+\s*kMatrixViewProj,")
    host.check(r"out->fg\.prev_view_proj,\s*f\s*\+\s*kPrevMatrixViewProj,",
               r"out->fg\.position,\s*f\s*\+\s*kCameraPos,", r"out->fg\.prev_position,\s*f\s*\+\s*kPrevCameraPos,")
    jit = [host.one(r"out->jitter_ndc_" + axis + r"\s*=\s*proj\[(\d+)\]") for axis in "xy"]
    matrices = [offsets[k] for k in ("MatrixViewProj", "PrevMatrixViewProj", "CameraPos", "PrevCameraPos")]
    require(max(matrices) + 64 <= length and offsets["ScreenPercentage"] + 16 <= length, "Elden Ring: CBV extent changed")
    game.add("elden-ring-scene", "Scene vertex constants use camera-relative coordinates. Match the main depth owner and active extent.",
             {**scene, "pass": "scene", "bytes": length, "space": 0, "main_depth": "elden-ring-motion-prep"}, [
        binding(vp, "camera", cb, value="vp-prev", offsets=matrices, major="column",
                order=["vp", "previous-vp", "camera-position", "previous-camera-position"], camera_relative=True),
        binding(jit[0], "jitter", cb, value="ndc+-", offsets=[offsets["MatrixProj"] + 4 * j.integer() for j in jit],
                projection=offsets["MatrixProj"], alternative_to="frame-counter"),
        binding(host.one(r"out->width\s*=\s*f\[kScreenSize\]"), "dimensions", cb,
                value="float2", offsets=[offsets["ScreenSize"]], extent="full-or-active", score=90),
        binding(host.one(r"out->screen_percentage\s*=\s*f\[kScreenPercentage\]"), "dimensions", cb,
                value="render-fraction", offsets=[offsets["ScreenPercentage"]], axes=["x", "y"]),
        fact(fg.one(r"clip_to_prev\s*=\s*Mul\(Mul\(inv_view_proj,"), "camera", "unjitter-and-translate-to-previous",
             translation="current-camera-minus-previous-camera"),
    ], host, fg)
    composite = _marker(host, "BlendUi")
    host.check(r"g_upscale\.frame\s*!=\s*g_frame\.load\(\)", r"g_upscale\.motion\s*=\s*motion",
               r"g_upscale\.depth\s*=\s*depth", r"Pass::kBlendUi\s*&&\s*g_upscale_at_composite")
    hudless, ui = pixel("scene", "FinishUpscale"), pixel("ui", "CaptureUi")
    fg.check(r"no_ui\[4\]\s*=\s*\{\s*0,\s*0,\s*0,\s*1\s*\}", r"ClearRenderTargetView\(ui_rtv,\s*no_ui,")
    game.add("elden-ring-composite", "The final composite has separate finished scene and UI inputs. Deferred SR also requires this frame's TAA data.",
             {**composite, "pass": "ui-composite"}, [
        binding(hudless, "hudless", hudless.integer(), timing="finished-scene"),
        binding(ui, "ui", ui.integer(), value="srv.transmittance", alpha="scene-transmittance", clear=[0, 0, 0, 1]),
        fact(alpha.one(r"g_Alpha\[id\.xy\]\s*=\s*1\.0\s*-\s*g_Ui\.Load"), "layers", "invert-ui-alpha"),
        fact(host.one(r"g_upscale\.frame\s*!=\s*g_frame\.load\(\)"), "sr", "deferred-before-ui", same_frame="elden-ring-taa"),
    ], host, fg)

    guides, ao = game.file("rr_guides.hlsl"), game.file("ao_upscale.hlsl")

    def texture(fn, attr):
        return host.one(r"in\." + attr + r"\s*=\s*reinterpret_cast<ID3D12Resource\*>\(BoundResource\(cmd_list,"
                        r"\s*shader_stage::pixel,\s*(\d+)\)\.handle\)", scope=fn)

    def constant(fn, attr):
        return host.one(r"EditBoundConstants\(cmd_list,\s*shader_stage::pixel,\s*(\d+),\s*(\d+),\s*(\d+),"
                        r"\s*\[&\]\(float\*\s*v\)\s*\{\s*std::memcpy\(in\." + attr + r",", scope=fn)

    host.check(r"Pass::kLightDir\s*&&[^{};]*MakeRrGuides\(cmd_list,", r"Pass::kAoUpscale\s*&&[^{};]*ReplaceAoUpscale\(",
               r"Pass::kDepthHalf\s*&&[^{};]*NoteHalfDepth\(", r"Pass::kSsrConvert\)\s*StartSsrChain\(",
               r"Pass::kSsrWater\s*&&[^{};]*SsrWaterDraw\(", r"\bg_ssr_depth_sources\[half\.handle\]\s*=\s*source\.handle",
               r"g_ssr_depth_sources\.find\(half\.handle\)", r"\bSkipSharpen\(cmd_list\)")
    light = texture("MakeRrGuides", "depth")
    materials = [texture("MakeRrGuides", "gbuffer" + str(n)).integer() for n in range(3)]
    inv, cam = [constant("MakeRrGuides", name) for name in ("inv_proj", "camera")]
    require(inv.integer(2) == 16 and cam.integer(2) == 12, "Elden Ring: unexpected lighting matrix shape")
    guides.check(r"float4\s+g_inv_proj\[4\]", r"float4\s+g_camera\[3\]", r"o\.hardware_depth\s*=\s*depth")
    game.add("elden-ring-lighting", "Ray-reconstruction guides use the directional light pass before later forward geometry changes depth.",
             {**_marker(host, "LightDir"), "pass": "directional-light", "target": "output-size",
              "gbuffer_srvs": materials}, [
        binding(light, "depth", light.integer(), reversed_z=True, timing="opaque-only"),
        binding(inv, "camera", inv.integer(), value="inverse-projection", offsets=[inv.integer(1)], major="row"),
        binding(cam, "camera", cam.integer(), value="camera-rotation", offsets=[cam.integer(1)], rows=3, major="row"),
        fact(guides.one(r"o\.hardware_depth\s*=\s*depth"), "sr", "preserve-guide-depth-before-forward-passes"),
    ], host, guides)
    full, data = texture("ReplaceAoUpscale", "depth"), texture("ReplaceAoUpscale", "src")
    coeff, screen, fraction = [constant("ReplaceAoUpscale", name) for name in ("depth_param", "screen", "percentage")]
    ao.check(r"g_depth\.SampleLevel\(g_point,\s*uv\s*\*\s*g_percentage,", r"frac\(g_screen\.xy\s*\*\s*uv\)")
    game.add("elden-ring-ao", "The bilateral AO upsample consumes full-size depth and scales sampling coordinates by the active fraction.",
             {**_marker(host, "AoUpscale"), "pass": "ao-upscale", "half_ao_srv": data.integer()}, [
        binding(full, "depth", full.integer(), extent="full"),
        binding(coeff, "camera", coeff.integer(), value="depth-parameters", offsets=[coeff.integer(1)],
                elements=coeff.integer(2)),
        binding(screen, "dimensions", screen.integer(), value="float2", offsets=[screen.integer(1)],
                score=89, extent="ao-screen"),
        binding(fraction, "dimensions", fraction.integer(), value="render-fraction", offsets=[fraction.integer(1)],
                axes=["x", "y"]),
    ], host, ao)
    half, convert = pixel("source", "NoteHalfDepth"), pixel("half", "StartSsrChain")
    game.add("elden-ring-depth-half", "A full-depth copy is linked to its downsampled DSV for the reflection chain.",
             {**_marker(host, "DepthHalf"), "pass": "depth-downsample", "output": "half-depth-dsv"}, [
        binding(half, "depth", half.integer(), extent="full", resource="depth-copy"),
    ], host)
    game.add("elden-ring-ssr-convert", "The reflection pass reads the half-size DSV from the preceding downsample.",
             {**_marker(host, "SsrConvert"), "pass": "ssr-convert", "producer": "elden-ring-depth-half"}, [
        binding(convert, "depth", convert.integer(), extent="half", score=88),
    ], host)
    water, conversion = _water_depth(game, host, cb, offsets["MatrixProj"])
    game.add("elden-ring-ssr-water", "The water reflection replacement samples reciprocal view depth derived from the scene projection.",
             {**_marker(host, "SsrWater"), "pass": "ssr-water", "producer": "elden-ring-ssr-convert"},
             water, host, conversion)
    sharp = pixel("source", "SkipSharpen")
    dest = host.one(r"target\s*=\s*dev->get_resource_from_view\(state->render_targets\[(\d+)\]\)", scope="SkipSharpen")
    game.add("elden-ring-sharpen", "This post-temporal pass reads the resolved scene before sharpening.",
             {**_marker(host, "Sharpen"), "pass": "sharpen", "equal_size_and_format": True}, [
        binding(sharp, "color", sharp.integer(), timing="post-taa"),
        binding(dest, "pass", dest.integer(), value="rtv"),
    ], host)


def _catalyst(game):
    gate, draw = game.file("renderer/taa.cpp"), game.file("renderer/dlss_pass.cpp")
    settings, jitter = game.file("renderer/dlss_pass.h"), game.file("renderer/jitter.cpp")
    runtime = game.file("upscaler/dlss.cpp")
    notes = File(game.src, "docs/taa.md")
    gate.check(r"PSGetShaderResources\(0,\s*kSrvSlots,", r"OMGetRenderTargets\(kRtvSlots,",
               r"is_hdr\(snap.srv\[kSrvColour\]\)\s*&&\s*is_hdr\(snap.rtv\[kRtvOutput\]\)")
    hdr = gate.one(r"t\.format\s*==\s*DXGI_FORMAT_(\w+)\s*\|\|\s*t\.format\s*==\s*DXGI_FORMAT_(\w+)")
    accepted = [_FORMAT[name.lower()] for name in hdr.groups]
    slots = {name: draw.one(r"\bk" + name + r"\s*=\s*(\d+)") for name in
             ("SrvDepth", "SrvVelocity", "SrvColour", "SrvRvMask", "SrvRvHistory",
              "RtvOutput", "RtvHistory", "RtvRvMask", "RtvRvHistory")}
    for name, site in slots.items():
        if gate.hits(r"\bk" + name + r"\s*=\s*(\d+)"):
            require(gate.number("k" + name) == site.integer(), f"Catalyst: different k{name} in draw and selector")
    names = {"depth": "depthTexture", "motion": "velocityTexture", "color": "inputTexture0",
             "history": "historyInputTexture0"}
    observed = {role: notes.one(r"\|\s*PS t(\d+)\s*\|\s*\x60g_" + label + r"\x60") for role, label in names.items()}
    draw.check(r"copy_depth\(ctx,\s*srvs\[kSrvDepth\]", r"srvs\[kSrvVelocity\]->GetResource",
               r"view_size\(srvs\[kSrvColour\]", r"kRtvOutput,\s*kRtvHistory", r"viewport\.Width", r"viewport\.Height",
               r"mv_sign_x\s*\*\s*0\.5f\s*\*\s*render_w", r"mv_sign_y\s*\*\s*0\.5f\s*\*\s*render_h")
    runtime.check(r"Feature_Flags_DepthInverted", r"Feature_Flags_MVLowRes")
    fields = []
    for role, name in (("depth", "SrvDepth"), ("motion", "SrvVelocity"), ("color", "SrvColour")):
        site = slots[name]
        require(observed[role].integer() == site.integer(), f"Catalyst: {role} slot no longer matches capture")
        fields.append(binding(site, role, site.integer(), **({"reversed_z": True} if role == "depth" else {})))

    def sign(name):
        return [settings.one(r"\b" + name + axis + r"\s*=\s*(-?1);").integer() for axis in "xy"]

    fields.extend([
        binding(slots["RtvOutput"], "pass", slots["RtvOutput"].integer(), value="rtv",
                history_rtv=slots["RtvHistory"].integer()),
        binding(observed["history"], "history", observed["history"].integer(), score=90, basis="frame-capture"),
        fact(draw.one(r"\bin\.mv_scale_x\s*="), "motion", "ndc-current-minus-previous",
             ndc_to_uv=[n / 2 for n in sign("mv_sign_")], jittered=False, coverage="full"),
        fact(jitter.one(r"entry\s*=\s*begin\s*\+\s*2\s*\*\s*\(frame_index\s*%\s*s\.count\)"), "jitter",
             "engine-phase-table", default_sign=sign("jitter_sign_"), index_offset=settings.number("jitter_frame_offset")),
        fact(draw.one(r"bool\s+reset\s*=\s*g_reset\s*\|\|\s*recreated\s*\|\|\s*frame_index\s*!=\s*g_last_frame\s*\+\s*1"),
             "reset", "explicit-or-recreated-or-frame-gap"),
        fact(draw.one(r"UINT\s+render_w\s*=\s*static_cast<UINT>\(viewport\.Width\)"), "dimensions",
             "viewport-limited-by-color", output="display-or-larger-taa-target"),
        fact(slots["SrvRvMask"], "layers", "runners-vision-temporal-mask",
             srv=[slots[s].integer() for s in ("SrvRvMask", "SrvRvHistory")],
             rtv=[slots[s].integer() for s in ("RtvRvMask", "RtvRvHistory")]),
    ])
    camera = notes.one(r"viewConstants\x60 cbuffer \((\d+) B")
    constants = {name.groups[1]: name.integer() for name in notes.hits(r"\|\s*(\d+)\s*\|\s*\x60(\w+)\x60")}
    fields.append(fact(camera, "camera", "viewConstants", kind="hint", score=78, bytes=camera.integer(),
                       convention="row-vector", offsets={k: constants[k] for k in (
                           "viewMatrix", "projMatrix", "viewProjMatrix", "crViewProjMatrix", "prevViewProjMatrix", "cameraPos")}))
    game.add("catalyst-taa", "The HDR color resolve excludes the single-channel mask pass. Its shader label is from frame captures.",
             {"stage": "ps", "pass": "taa", "shader_label": "TAAResolvePs", "hdr_formats": accepted,
              "hdr_srv": slots["SrvColour"].integer(), "hdr_rtv": slots["RtvOutput"].integer()},
             fields, gate, draw, settings, runtime, notes)
    cs = notes.one(r"dispatches a compute shader \x60(\w+)\x60")
    game.add("catalyst-compute", "The alternate compute branch has no equivalent verified binding table in the mod.",
             {"stage": "cs", "pass": "taa", "shader_label": cs.groups[0]}, [
        fact(cs, "pass", "compute-layout-unresolved", kind="blocked", score=40,
             reason="Only the pixel path is consumed by the replacement."),
    ], gate, notes)


def _kcd(game):
    reflection = game.file("hooks/d3d11_hooks.cpp")
    draw, settings = game.file("renderer/taa_dlss.cpp"), game.file("renderer/taa_dlss.h")
    mask, promote = game.file("renderer/velocity_mask.cpp"), game.file("renderer/velocity_format.cpp")
    markers = reflection.hits(r'!contains\(code,\s*size,\s*"(\w+)"\)', strings=True, scope="reflect_taa")
    textures = reflection.hits(r'!strcmp\(b\.Name,\s*"(\w+)"\)\)\s*out->slot_(\w+)\s*=\s*b\.BindPoint',
                               strings=True, scope="reflect_taa")
    matrix = reflection.one(r'strcmp\(vd\.Name,\s*"(\w+)"\)\s*!=\s*0', strings=True, scope="reflect_taa")
    reflection.check(r"b\.Type\s*==\s*D3D_SIT_TEXTURE", r"out->reproj_offset\s*=\s*vd\.StartOffset",
                     r"td\.Class\s*==\s*D3D_SVC_MATRIX_ROWS", r"out->cb_slot\s*=\s*b\.BindPoint")
    draw.check(r"PSGetConstantBuffers\(taa\.cb_slot,", r"OMGetRenderTargets\(1,\s*&b.rtv,",
               r"RSGetViewports\(&nvp,\s*&b.viewport\)", r"b.viewport.TopLeftX\s*!=\s*0",
               r"b.viewport.TopLeftY\s*!=\s*0", r"obj.x\s*==\s*0\.0", r"uv\s*=\s*tc\s*/\s*Scale",
               r"\(h\.xy\s*/\s*h\.w\s*-\s*uv\)\s*\*\s*Scale", r"e\s*\*\s*e",
               r"g_settings\.depth_mode\s*==\s*0\s*&&\s*g_status.reverse_depth\s*>\s*0")
    labels = dict(velocity="motion", colour="color", history="history", depth="depth")
    bindings = {labels[t.groups[1]]: t.groups[0] for t in textures}
    require(len(bindings) == len(textures) == len(labels) and len(set(bindings.values())) == len(labels),
            "KCD: ambiguous reflected roles")
    names = [site.groups[0] for site in markers]
    require(set(names) == {matrix.groups[0], bindings["depth"]}, "KCD: selector and reflection disagree")
    fields = []
    for site in textures:
        name, member = site.groups
        if member != "history":
            draw.check(r"PSGetShaderResources\(taa\.slot_" + member + r",\s*1,\s*&b\." + member + r"\)")
        fields.append(fact(site, labels[member], name, kind="binding", score=96, source="reflection",
                           optional=member == "history"))
    unpack = draw.one(r"e\s*=\s*\(e\s*-\s*(\d+)\.0\s*/\s*(\d+)\.0\)\s*\*\s*(\d+)\.0")
    read = [draw.one(r"j" + a + r"\s*=\s*read_float\(r,\s*(0x[0-9A-Fa-f]+)\)\s*\*\s*render_\w+\s*\*\s*0\.5f")
            for a in "xy"]
    signs = [-1 if settings.one(r"jitter_flip_" + a + r"\s*=\s*(true|false)").groups[0] == "true" else 1 for a in "xy"]
    fields.extend([
        binding(draw.one(r"OMGetRenderTargets\(1,\s*&b.rtv,"), "pass", 0, value="rtv"),
        fact(matrix, "camera", matrix.groups[0], kind="binding", score=96, source="reflection",
             offset="variable-start-byte", major="reflected", input="full-view-uv-device-z"),
        fact(unpack, "motion", "signed-square-or-camera", center=[unpack.integer(), unpack.integer(1)],
             factor=unpack.integer(2), camera_when="object-x-zero", scale="render-over-target"),
        fact(read[0], "jitter", "renderer-clip-to-pixels", byte_offsets=[q.integer() for q in read], default_sign=signs,
             basis="half-render-extent", scope="engine-renderer-state"),
        fact(draw.one(r"const UINT render_w\s*=\s*static_cast<UINT>\(b.viewport.Width\)"), "dimensions",
             "top-left-viewport-in-target"),
        fact(draw.one(r"ds\.depth_inverted\s*=\s*g_settings\.depth_mode"), "depth", "reverse-depth-cvar-or-override"),
        fact(draw.one(r"in\.reset\s*=\s*g_reset\s*\|\|\s*recreated"), "reset", "explicit-or-recreated"),
    ])
    game.add("kcd1-taa", "Texture names identify reflected bind points. The reprojection matrix also needs its reflected packing.",
             {"stage": "ps", "pass": "taa", "shader_markers": names, "bindings": {"srv_names": bindings}},
             fields, reflection, draw, settings)
    promote.check(r"DXGI_FORMAT_R8G8_SNORM", r"out->Format\s*=\s*DXGI_FORMAT_R16G16_SNORM")
    mask.check(r"DXGI_FORMAT_R8G8_SNORM", r"DXGI_FORMAT_R16G16_SNORM")
    game.add("kcd1-velocity-mask", "A depth snapshot distinguishes visible dynamic objects from later static occluders.",
             {"pass": "object-velocity", "resource_formats": [51, 37]}, [
        fact(mask.one(r"Copy\.Load\(p\)\s*==\s*Depth\.Load\(p\)"), "motion", "discard-occluded-object-velocity",
             depth_sources=["after-objects", "final"]),
        fact(promote.one(r"out->Format\s*=\s*DXGI_FORMAT_R16G16_SNORM"), "motion", "optional-precision-promotion",
             input_resource_format=51, output_resource_format=37),
    ], mask, promote)


def _skyrim(game):
    hooks, evaluate, dynamic = game.file("UpscalerHooks.cpp"), game.file("SkyrimUpscaler.cpp"), game.file("DRS.cpp")
    hooks.check(r"ID3D11Device::CreateTexture2D", r"SetupMotionVector\(", r"SetupDepth\(\*ppTexture2D\)",
                r"pDesc->BindFlags\s*&\s*D3D11_BIND_DEPTH_STENCIL", r"SetupTransparentMask\(",
                r"pDesc->Width\s*!=\s*SkyrimUpscaler::GetSingleton\(\)->mDisplaySizeX",
                r"pDesc->Height\s*!=\s*SkyrimUpscaler::GetSingleton\(\)->mDisplaySizeY",
                r"SetJitterOffsets\(-x,\s*-y\)", r"jitter\[1\]\s*=\s*2\s*\*\s*y\s*/\s*h")
    velocity = hooks.one(r"pDesc->Format\s*==\s*DXGI_FORMAT_(\w+)\s*&&\s*pDesc->BindFlags\s*=="
                         r"\s*\(D3D11_BIND_SHADER_RESOURCE\s*\|\s*D3D11_BIND_RENDER_TARGET\)")
    depth = hooks.one(r"pDesc->Format\s*>=\s*DXGI_FORMAT_(\w+)\s*&&\s*pDesc->Format\s*<=\s*DXGI_FORMAT_(\w+)")
    skip = hooks.one(r"\bVRSkip\s*=\s*REL::Module::IsVR\(\)\s*\?\s*(\d+)\s*:\s*(\d+)")
    jitter = hooks.one(r"jitter\[0\]\s*=\s*-2\s*\*\s*x\s*/\s*w")
    scale = evaluate.one(r"mMotionScale\[0\]\s*=\s*REL::Module::IsVR\(\)\s*\?\s*mRenderSizeX\s*/\s*(\d+)\s*:\s*mRenderSizeX")
    evaluate.check(r"mMotionScale\[1\]\s*=\s*mRenderSizeY", r"CopyResource\(mTempColor.mImage,\s*source\)",
                   r"SimpleEvaluate\(0,\s*mTempColor.mImage,\s*mMotionVectors.mImage,\s*mDepthBuffer.mImage",
                   r"GetRenderWidth\(0\)", r"GetRenderHeight\(0\)", r"targetScaleFactor\s*=\s*mRenderScale",
                   r"mEnableTransparentMask\s*\?\s*mTransparentMask.mImage")
    dynamic.check(r"fDynamicResolutionCurrentHeightScale\s*=\s*currentScaleFactor",
                  r"fDynamicResolutionCurrentWidthScale\s*=\s*currentScaleFactor")
    # Allocate-time candidates are hints even if their resource descriptions match exactly.
    for vr, stage in ((False, "Main_DrawWorld_MainDraw"), (True, "BSImagespaceShader_Hook_VR")):
        hooks.check(r"write_thunk_call<" + stage + r">")
        if vr:
            game.info.update(game_id="skyrim-vr", name="The Elder Scrolls V: Skyrim VR")
        target = hooks.one(r"mContext->OMGetRenderTargets\(1,\s*&RTV,\s*&DSV\);\s*ID3D11Resource\*\s+renderTarget"
                           if vr else r"mSwapChain->GetBuffer\(0,\s*IID_PPV_ARGS\(&targetTex\)\)")
        game.add("skyrim-vr" if vr else "skyrim-desktop",
                 "The pre-UI owner supplies color. Creation-order candidates require independent validation.",
                 {"pass": "pre-ui", "vr": vr, "stage_name": stage}, [
            fact(target, "hudless", "bound-color-target" if vr else "swapchain-buffer", index=0),
            fact(velocity, "motion", "creation-candidate", kind="hint", score=67,
                 resource_format=_FORMAT[velocity.groups[0].lower()], flags=["srv", "rtv"],
                 selection="eligible-list" if vr else "first-eligible", extent="display-when-known"),
            fact(depth, "depth", "creation-candidate", kind="hint", score=68, flags=["dsv"],
                 resource_format_range=[_FORMAT[n.lower()] for n in depth.groups], extent="display",
                 skip=skip.integer(0 if vr else 1)),
            fact(scale, "motion", "uv-scale", x_width_divisor=scale.integer() if vr else 1, y_basis="render-height"),
            fact(jitter, "jitter", "generated-phase", render_ndc_signs=[-1, 1], evaluation_pixel_signs=[-1, -1]),
            fact(evaluate.one(r"mRenderScale\s*=\s*float\(mRenderSizeX\)\s*/\s*mDisplaySizeX"),
                 "dimensions", "engine-dynamic-resolution", axes="uniform", ratio="render-width-over-display-width"),
            fact(evaluate.one(r"SimpleEvaluate\(0,"), "sr", "pre-ui-evaluation", copy_color=True,
                 optional_mask="transparent-objects", native_aa="dlaa"),
        ], hooks, evaluate, dynamic)


_READERS = {
    "MasterBerkay/styx2-upscaler": (_styx, "styx-shards-of-darkness", "Styx: Shards of Darkness", "Unreal Engine", "dx11"),
    "masonpetrosky/EldenRingDLSS": (_elden, "elden-ring", "Elden Ring", "FromSoftware", "dx12"),
    "umairBinMohammad/grb-dlss": (_grb, "ghost-recon-breakpoint", "Tom Clancy's Ghost Recon Breakpoint", "AnvilNext", "dx11"),
    "eonflux7/catalyst-clarity": (_catalyst, "mirrors-edge-catalyst", "Mirror's Edge Catalyst", "Frostbite", "dx11"),
    "eonflux7/kcd1-clarity": (_kcd, "kingdom-come-deliverance", "Kingdom Come: Deliverance", "CryEngine", "dx11"),
    "PureDark/Skyrim-Upscaler": (_skyrim, "skyrim-special-edition", "The Elder Scrolls V: Skyrim Special Edition",
                                "Creation Engine", "dx11"),
}


def extract(src):
    require(src.project in _READERS, f"{src.project}: no engine reader")
    reader, *identity = _READERS[src.project]
    game = Game(src, *identity)
    reader(game)
    return game.rows
