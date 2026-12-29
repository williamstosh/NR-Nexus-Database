"""Small, pinned source readers. Output is data, never executable shader or C++ text."""

from __future__ import annotations

import re

from catalog import require


def code(text):
    """Ignore commented-out matches and string literals, including diagnostic messages."""
    return re.sub(r'''//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])' ''',
                  " ", text, flags=re.S | re.X)


def compact(text):
    return re.sub(r"\s+", "", code(text))


def one(pattern, text, label):
    matches = list(re.finditer(pattern, text, re.S))
    require(len(matches) == 1, f"review missing or ambiguous {label}")
    return matches[0]


def expect(text, *markers):
    for marker in markers:
        require(marker in text, f"review changed semantics at {marker[:56]}")


def temporal(files, game):
    """Cross-check actual CS dispatch, shader declarations, camera and motion against the probe."""
    host = compact(files["src/upscaler11.cpp"])
    dispatch = one(r"boolOnDispatch\([^{}]+\)\{([^{}]+)\}", host, "dispatch body")[1]
    expect(dispatch, "if(!IsTaa(cl,b))returnfalse;", "constboolskip=OnTaa(cl,b);")
    expect(host, "register_event<reshade::addon_event::dispatch>(&OnDispatch)",
           "pipeline_subobject_type::compute_shader", "uint32_th=2166136261u;",
           "h=(h^p[i])*16777619u;", "Fnv(s.code,s.code_size)", "if(slot==0)b.uav0=",
           "output=Res(dev,b.uav0)", "d[0].texture.width==1&&d[0].texture.height==1",
           "d[2].texture.format==format::r32_g8_typeless", "IsVelocityFormat(d[3].texture.format)",
           "if(!velocity.handle)returng_resetNext=true", "vd.texture.width<size[0]",
           "vd.texture.height<size[1]", "b.cb[slot].offset", "rectMin[0]||rectMin[1]",
           "memcpy(p,v+kViewClipToPrevClip/4,64)", "floatp[24]={};",
           "v[kViewToClipJitterRow/4]==v[kViewJitter/4]",
           "jitterClip[0]*size[0]*0.5f,-jitterClip[1]*size[1]*0.5f")
    require(not re.search(r"p\[22\]\s*=", host), "review changed object motion mode")
    slots = [int(one(name + r"=Res\(dev,b\.srv\[(\d+)\]\)", host, name)[1])
             for name in ("color", "depth", "velocity")]
    require(slots == [1, 2, 3], "unexpected input ordering")
    offsets = [int(one("kView" + name + r"=(\d+)[;,]", host, name)[1]) for name in
               ("ToClipJitterRow", "ClipToPrevClip", "Jitter", "RectMin", "Size")]
    require(offsets == [480, 1952, 2016, 2064, 2080], "review UE4 view ranges")
    motion = compact(files["src/motion11.hlsl"])
    expect(motion, "constfloat4prev=screen.x*Row0+screen.y*Row1+z*Row2+Row3;",
           "float2v=screen-prev.xy/prev.w;", "constboolwritten=e.x>0;",
           "if(written&&ObjectMode!=2){", "constfloatinv=1.0/(0.499*0.5);",
           "v=e.xy*inv-(32767.0/65535.0)*inv;", "Motion[id]=-v*float2(0.5*Size.x,-0.5*Size.y);",
           "DepthOut[id]=z;")
    main = compact(files["src/main.cpp"])
    expect(main, "constShaderDecld=ParseDxbc(code,size);")
    expect(compact(files["src/dxbc.hpp"]), "ShaderDeclParseDxbc(", "uint64_tsrv[2]", "uint64_tuav")
    # Restrict matches to the game's DX11 observations. Other sections include unrelated dispatches.
    findings = files["docs/FINDINGS.md"]
    build = one(r"Steam (?:594330, )?build (\d+)", findings, "test build")[1]
    if game == "stray":
        region = findings.split("### DX11 probe run 1", 1)[-1].split("- Next pass", 1)[0]
        shaders = list(one(r"\x60cs([0-9a-f]{8})\x60 at 100%.*?\x60cs([0-9a-f]{8})\x60 at\s+50%",
                           region, "DX11 shader pair").groups())
        known = one(r"kTaaMain=0x([0-9a-f]{8});", compact(files["src/common.hpp"]), "main TAA shader")[1]
        expect(host, "rd::CodeHasTaaRegisters(s.code,s.code_size)", "IsHdrColor(d[5].texture.format)",
               "kTaaIds[]={rd::kTaaMain,0x" + shaders[1] + "};")
        require(known == shaders[0], "DX11 shader ID disagrees with probe")
        expect(main, "returnd.valid&&d.srv[0]==0x3f&&d.srv[1]==0&&d.uav==1;")
        expect(region, "t4 stencil", "r32f_x8x24", "t5 history", "8x8 groups")
    else:
        region = findings.split("Post-processing order:", 1)[-1].split("UE 4.24's TAA declares", 1)[0]
        shaders = list(one(r"\*\*cs([0-9a-f]{8})\*\* \(100%\).*?\*\*cs([0-9a-f]{8})\*\* \(TAAU,",
                           region, "DX11 shader pair").groups())
        expect(host, "rd::CodeTaaSrvCount(s.code,s.code_size)", "hist=d[n-1];",
               "d[1].texture.width==d[2].texture.width", "d[3].texture.height==d[2].texture.height")
        expect(main, "if(!d.valid||d.srv[1]||d.uav!=1)return0;",
               "returnd.srv[0]==0x3f?6:d.srv[0]==0x1f?5:0;")
        expect(region, "t4 history", "r32g8x24", "same bindings")
    require(len(set(shaders)) == 2 and not set(shaders) & {"dead0000", "00000000"},
            "placeholder or duplicate shader")
    region = " ".join(region.replace("*", "").split())
    expect(region, "t0 exposure 1x1 rgba32f", "t2 depth", "b1 ", "u0 output")
    color, velocity, history = one(
        r"t1 scene colour (\w+).*?t3 velocity (\w+).*?t([45]) history.*?rgba16f.*?u0 output.*?rgba16f",
        region, "probe SRVs and UAV").groups()
    formats = {"rgba16f": 10, "r11g11b10f": 26, "rg16unorm": 35, "rgba16unorm": 11}
    require(color in {"rgba16f", "r11g11b10f"} and velocity in {"rg16unorm", "rgba16unorm"}
            and history == ("5" if game == "stray" else "4"), "review probe formats")
    inputs = [2, formats[color], 21, formats[velocity]] + ([22] if history == "5" else []) + [10]
    return {"classification": "direct", "build": build, "inputs": inputs, "outputs": [10],
            "view_offsets": offsets, "fnv1a32": shaders, "stage": "cs",
            "timing": "before-dispatch", "history": int(history),
            "coordinates": {"camera": "row-vector-clip-to-previous-clip", "depth": "device-z",
                            "jitter": "clip-to-render-pixels-x-plus-y-minus",
                            "motion": "ue4-linear-ndc-to-previous-pixels-x-minus-y-plus"},
            "algorithm": "object-velocity-when-written-else-camera-reprojection"}


def nexus(files):
    """Nexus identities are independent of the upstream FNV IDs."""
    reader = compact(files["temporal/scene_ue4_dx11.hpp"])
    expect(reader, "shader.crc32==SHADER_CRC32", "shader.crc32==TAAU_SHADER_CRC32",
           "shader.threads!=std::array{8u,8u,1u}", "in[4].id!=in[2].id", "prior.output_id==history_id")
    layout = compact(files["temporal/scene_ue4_layout_dx11.hpp"])
    offsets = [int(one(name + r"=(\d+)/16;", layout, name)[1]) for name in
               ("VIEW_TO_CLIP_JITTER_ROW", "CLIP_TO_PREV_CLIP", "TEMPORAL_AA_JITTER", "VIEW_RECT_MIN", "VIEW_SIZE")]
    pair = [one(r"uint32_t" + prefix + r"SHADER_CRC32=0x([0-9A-Fa-f]{8})u;", reader, "CRC32")[1].lower()
            for prefix in ("", "TAAU_")]
    sizes = [int(one("uint32_t" + prefix + r"SHADER_BYTES=(\d+);", reader, "shader length")[1])
             for prefix in ("", "TAAU_")]
    require(len(set(pair)) == 2 and min(sizes) > 0, "ambiguous Nexus DXBC identities")
    return {"classification": "direct", "crc32": pair, "byte_lengths": sizes, "view_offsets": offsets}


def motion_hints(files):
    policy = code(files["engine_motion.h"])
    expect(compact(files["discovery.cpp"]), "engine_motion::FamilyOf(verdict.engine,verdict.flavour,verdict.pipeline)")
    expect(compact(files["live.cpp"]), "engine_motion::UsualReading(discovery::MotionFamily(),feed.velocityFormat,usual)",
           "feed.audit.Hint(feed.imageUpsideDown?TurnedReading(feed,index):index);",
           "live_policy::AuditState::eLearning&&!feed.audit.Hinted())HintFromEngine(feed);")
    expect(compact(files["live_policy.h"]), "voidHint(uint32_tindex)")
    body = one(r"bool UsualReading\(.*?switch \(family\) \{(.*?)default:\s*return false;", policy, "engine cases")[1]
    cases = re.split(r"case Family::e(\w+):", body)[1:]
    expect(compact(policy), "two=format==DXGI_FORMAT_R16G16_UNORM", "four=format==DXGI_FORMAT_R16G16B16A16_UNORM",
           "floats=format==DXGI_FORMAT_R16G16_FLOAT")
    formats = {"two": 35, "four": 11, "floats": 34, "format==DXGI_FORMAT_R8G8_UNORM": 49}
    table = {}
    for family, case in zip(cases[::2], cases[1::2]):
        match = re.fullmatch(r"if\(([^()]+)\)\{out=Hypothesis\{Bias::e(\w+),Units::e(\w+),(-?1),(-?1)(,true)?\};"
                             r"returntrue;\}returnfalse;", compact(case))
        require(match and family not in table, "unrecognized motion hypothesis")
        condition, bias, units, x, y, flip = match.groups()
        predicates = condition.split("||")
        require(all(part in formats for part in predicates), "unsupported motion format predicate")
        table[family] = {"formats": [formats[part] for part in predicates], "bias": bias, "units": units,
                         "sign": [int(x), int(y)], "flip_rows": bool(flip)}
    require(table and len(table) == body.count("case "), "unparsed motion cases")
    return {"classification": "hint", "table": table, "coordinates": "presented-image",
            "timing": "learning-without-prior-hint", "requirements": ["engine-fingerprint", "image-audit"]}


def dunia(files):
    policy = compact(files["engine_motion.h"])
    expect(policy, "FromTemporalPass(Familyfamily)noexcept{returnfamily==Family::eDunia;}",
           "now.id!=before.id", "now.format==DXGI_FORMAT_R8G8_UNORM||now.format==DXGI_FORMAT_R16G16_UNORM",
           "before.format==now.format&&before.width==now.width&&before.height==now.height",
           "now=reads[0];", "picture=reads[2];", "if(!VectorPair(now,reads[1]))return0;",
           "picture.width!=sceneWidth||picture.height!=sceneHeight", "!live_policy::PictureFormat(picture.format)",
           "if(now.width==sceneWidth&&now.height==sceneHeight)return1;",
           "part==whole/2||part==(whole+1)/2", "half(now.width,sceneWidth)&&half(now.height,sceneHeight)?2:0;")
    reader = compact(files["live_d3d11.cpp"])
    expect(reader, "boolState::NoteTemporalVectors()noexcept", "temporalVectorsFrame_==frame_",
           "ID3D11ShaderResourceView*views[3]{};", "immediate_->PSGetShaderResources(0,UINT(std::size(views)),views);",
           "viewDesc.Texture2D.MostDetailedMip", "desc.ArraySize!=1||desc.SampleDesc.Count!=1",
           "engine_motion::TemporalVectors(reads,t.depth[t.mainDepth].width,t.depth[t.mainDepth].height)",
           "gMotionFamily.load(std::memory_order_acquire))&&NoteTemporalVectors();",
           "target.seenFrame=target.temporalFrame=temporalVectorsFrame_=frame_;")
    return {"classification": "algorithm", "api": "dx11", "engine": "Dunia", "pass": "temporal",
            "stage": "ps", "bindings": {"current_motion": "t0", "prior_motion": "t1", "picture": "t2"},
            "formats": [49, 35], "timing": "first-matching-draw-in-current-frame",
            "requirements": ["distinct-same-format-and-extent-pair", "scene-grid-picture-and-depth",
                             "vectors-full-or-rounded-half", "mip0-single-sample-single-slice", "image-audit"]}


def composer(files, port):
    host = compact(files["live_compose.cpp"])
    shader = code(files["shaders/compose.hlsl"])
    layout = code(files["shaders/compose_layout.hlsli"])
    block = int(one(r"#define\s+AUDIT_BLOCK\s+(\d+)u", layout, "audit block")[1])
    expect(host, "pipeline.CS=dxbc::ComposeCS;", "pipeline.CS=dxbc::AuditCS;",
           "SetPipelineState(composePipeline_.Get());list->Dispatch((width+7)/8,(height+7)/8,1);")
    dispatch = re.findall(r"SetPipelineState\((\w+)Pipeline_\.Get\(\)\);", host)
    require(dispatch.index("luma") < dispatch.index("compose") < dispatch.index("audit"),
            "composition and audit order")
    names = ("sceneDepth", "sceneVelocity", "image", "lumaNow", "lumaBefore", "depthOut", "motionOut")
    bindings = {name: one(r"\b" + name + r"\s*:\s*register\(([tu]\d+)\)", shader, name)[1] for name in names}
    require(len(set(bindings.values())) == len(names), "aliased compose registers")
    kernels = re.findall(r"\[numthreads\((\d+),\s*(\d+),\s*(\d+)\)\]\s*void\s+(\w+CS)\(", shader)
    groups = {name: list(map(int, (x, y, z))) for x, y, z, name in kernels if "dxbc::" + name in host}
    require(groups.get("ComposeCS") == [8, 8, 1] and "AuditCS" in groups, "shader dispatch mismatch")
    cs = compact(shader)
    expect(cs, "depth=SceneDepthAt(id.xy);", "depthOut[id.xy]=depth;", "motionOut[id.xy]=")
    depth = "source-direction"
    if port:
        expect(host, "turnDepth=published!=reversed&&(directionKnown||!sceneDepth);", "(turnDepth?16u:0u)")
        expect(cs, "if((flow.w&16u)!=0u)depth=1.0-depth;depthOut[id.xy]=depth;")
        depth = "convert-to-generator-on-known-direction-or-plane"
    else:
        expect(cs, "depth=SceneDepthAt(id.xy);depthOut[id.xy]=depth;")
    return {"classification": "algorithm", "api": "dx12", "pass": "compose-and-audit", "stage": "cs",
            "bindings": bindings, "binding_scope": "private-composer", "threads": groups,
            "conditional_dispatch_sites": dispatch, "audit_block": block, "depth": depth}
