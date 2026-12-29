"""Normalize the Scene Feed implementations and their actual host bindings.

v1 owns the engine-motion predicates, Dunia pass checks and GPU composer
decoder. Only the distinct port behavior is emitted a second time.
"""
from __future__ import annotations

import json
from pathlib import Path
import re

from catalog import require
import upstream_extractors as v1

VERSION = 1
DASH = "dashdogy/MFG-Unlocker"
PORT = "mavismmg/MFGAdaUnlock-RenoDx"
HOST = "src/addons/mfgunlock/scene_feed/"
DROOT = "source/native/scene_feed/"
MROOT = HOST + "vendor/scene_feed/"
INPUTS = "source/native/game_inputs/"
LOCKS = Path(__file__).resolve().parents[1] / "sources"


class Tree:
    def __init__(self, src):
        self.src = src
        self.port = src.project == PORT
        self.root = MROOT if self.port else DROOT
        self.raw = {}
        self.lines = {}
        self.rows = []

    def path(self, key):
        return key[1:] if key.startswith("@") else self.root + key

    def __getitem__(self, key):
        if key not in self.raw:
            path = self.path(key)
            require(path in self.src.files, f"{self.src.project}: missing {path}")
            self.raw[key] = self.src.text(path)
        return self.raw[key]

    def line(self, key, token, start=None):
        """Use original line numbers, excluding examples in source comments."""
        if key not in self.lines:
            clean = re.sub(r"//[^\n]*|/\*.*?\*/", lambda m: "\n" * m[0].count("\n"),
                           self[key], flags=re.S)
            self.lines[key] = clean.splitlines()
        begin = 0 if start is None else self.line(key, start) - 1
        for index in range(begin, len(self.lines[key])):
            if start and self.lines[key][index].startswith("}"):
                break
            if token in self.lines[key][index]:
                return index + 1
        raise ValueError(f"{self.path(key)}: no {token} after {start}")

    def field(self, role, kind, score, value, key, token, *, start=None, **data):
        return dict(field=role, kind=kind, score=score, value=value,
                    path=self.path(key), line=self.line(key, token, start), **data)

    def add(self, slug, name, api, reason, match, fields, *extra, engine=None, **optional):
        paths = list(dict.fromkeys([f["path"] for f in fields] + [self.path(k) for k in extra]))
        for key in extra:
            self[key]
        require(paths, f"{slug}: no evidence")
        self.rows.append(dict(id=slug, name=name, game_id=optional.pop("game_id", None), engine=engine, api=api, route="native",
                              reason=reason, match=match, fields=fields, paths=paths,
                              license="MIT", authors=["Michael Robles", "ImDreamt"] if self.port
                              else ["Michael Robles"], **optional))


def locked_facts(tree):
    lock = json.loads((LOCKS / ("mavis.json" if tree.port else "dash.json")).read_text("utf-8"))
    require(lock["repository"] == tree.src.project, "MFG repository identity")
    v1.expect(tree["@LICENSE"], "MIT License", "ImDreamt" if tree.port else "Michael Robles", "Permission is hereby granted")
    if tree.port:
        v1.expect(tree["@" + HOST + "vendor/LICENSE.dashdogy.txt"], "MIT License", "Michael Robles")
        origin, revision = lock["derived_from"].split("@")
        v1.expect(tree["@" + HOST + "PROVENANCE.md"], origin, revision[:7])
    facts = {"motion": v1.motion_hints(tree), "compose": v1.composer(tree, tree.port)}
    if not tree.port:
        facts["dunia"] = v1.dunia(tree)
    # A newer snapshot is replayed, never forced to retain old values or hashes.
    if tree.src.commit == lock["commit"]:
        for job, fact in facts.items():
            require(fact == lock["jobs"][job]["facts"], f"v1 mismatch: {job}")
    return facts


def fingerprints(tree):
    key = "engine_fingerprint.h"
    signatures = v1.one(r'kSignatures\[\]\s*=\s*R"SIG\((.*?)\)SIG"', tree[key], "engine signatures")[1]
    names = v1.one(r"kEngineNames\[\]\s*=\s*\{(.*?)\};", tree[key], "engine names")[1]
    names = dict(re.findall(r'\{"(\w+)",\s*"([^"]+)"\}', names))
    v1.expect(v1.compact(tree[key]), "ParseSignatures(kSignatures)", "if(!tally.strong)continue;",
              "best->strong+best->weak>=2?Confidence::eKnown:Confidence::eLikely")
    return names, parse_signatures(names, signatures)


def parse_signatures(names, signatures):
    groups = {}
    for line in signatures.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        engine, weight, scope, pattern = line.split(None, 3)
        require(weight in ("strong", "weak") and engine in names, f"invalid engine signature {line}")
        groups.setdefault(engine, {}).setdefault(weight, []).append([scope, pattern.strip()])
    require(groups and all("strong" in group for group in groups.values()), "missing engine identity")
    return groups


def engines(tree, facts):
    names, groups = fingerprints(tree)
    key = "engine_motion.h"
    policy = tree[key]
    selections = v1.one(r"inline Family FamilyOf\(.*?\n\{(.*?)\n\}", policy, "motion engine selection")[1]
    entries = {}
    for condition, choice in re.findall(r'if\s*\(engine == "(\w+)"\)\s*return\s+([^;]+);', selections):
        for family in re.findall(r"Family::e(\w+)", choice):
            if family != "None":
                entries[family] = condition
    hints = facts["motion"]
    v1.expect(policy, 'flavour == "ue4" ? Family::eUnreal4', 'flavour == "ue5" ? Family::eUnreal5',
              'pipeline == "built-in" ? Family::eUnityBuiltIn', 'flavour == "respawn" ? Family::eRespawn')
    v1.expect(tree["engine_fingerprint.h"], 'verdict.flavour = "respawn"', '"materialsystem_dx11.dll"',
              '"unity.renderpipelines.universal.runtime.dll"')
    decoder = v1.compact(tree["live_policy.h"])
    v1.expect(decoder, "unitX=unitY=float(height)", "span=1.0f/(0.499f*0.5f)",
              "span=0.5f/((0.499f*0.5f)*(0.499f*0.5f))", "decode.curve=1;",
              "decode.biasX=decode.biasY=127.0f/255.0f;span=0.1f;decode.curve=2;",
              "span=1.0f/1024.0f;", "decode.biasX=-1024.0f*offsetX;", "decode.biasY=-1024.0f*offsetY;")
    v1.expect(v1.compact(tree["shaders/compose.hlsl"]), "if(curve==1u)value*=abs(value);", "elseif(curve==2u)")
    encodings = {"Unreal": {"zero": [32767, 65535], "curve": "linear", "span": "inverse-0.2495"},
                 "Unreal5": {"zero": [32767, 65535], "curve": "signed-square", "span": "0.5-over-0.2495-squared"},
                 "Dunia": {"zero": [127, 255], "curve": "dunia", "span": 0.1},
                 "Respawn": {"bias_scale": -1024, "span": [1, 1024], "reference": "live-offset"}}
    for family, hypothesis in hints["table"].items():
        engine = entries[family]
        criteria = dict(engine=engine, evidence=groups[engine], timing=hints["timing"],
                        coordinates=hints["coordinates"])
        if family in ("Unreal4", "Unreal5", "Unreal"):
            criteria["flavour"] = {"Unreal4": "ue4", "Unreal5": "ue5", "Unreal": "unspecified"}[family]
        if family == "UnityBuiltIn":
            criteria["pipeline"] = "built-in"
        if family == "Respawn":
            criteria.update(flavour="respawn", module="materialsystem_dx11.dll")
        fields = [tree.field("motion", "hint", 72, "audit-seed", key, "case Family::e" + family + ":",
                             start="bool UsualReading(", detail={**hypothesis, **encodings.get(hypothesis["bias"], {})})]
        if family == "Creation":
            v1.expect(v1.compact(policy), "family==Family::eCreation&&format==DXGI_FORMAT_R16G16_UNORM")
            fields.append(tree.field("motion", "blocked", 0, "excluded-by-engine-policy", key,
                                     "DXGI_FORMAT_R16G16_UNORM", start="bool NeverVelocity(", format=35))
        tree.add("motion-" + family.lower(), names[engine] + " motion hint", None,
                 "A fingerprint and matching view format seed the first image audit. No texture slot is implied.",
                 criteria, fields, "engine_fingerprint.h", "discovery.cpp", "live.cpp", "live_policy.h", "shaders/compose.hlsl",
                 engine=names[engine])
    # Identity alone does not imply an engine-specific scene reader.
    for engine in sorted(groups.keys() - set(entries.values())):
        options = {}
        if engine == "redengine3" and ["exe", "witcher3.exe"] in groups[engine]["strong"]:
            options = dict(game_id="the-witcher-3", executables=["witcher3.exe"])
        tree.add("identity-" + engine, "The Witcher 3" if options else names[engine], None,
                 "The detector identifies the runtime. Its motion decoder table has no matching family.",
                 dict(engine=engine, evidence=groups[engine]), [], "engine_fingerprint.h", key,
                 engine=names[engine], **options)

    dunia = facts["dunia"]
    fields = []
    for role, source, marker in (("motion", "current_motion", "now = reads[0]"),
                                  ("history", "prior_motion", "VectorPair(now, reads[1])"),
                                  ("color", "picture", "picture = reads[2]")):
        slot = int(dunia["bindings"][source][1:])
        fields.append(tree.field(role, "binding", 96, "srv", key, marker, method="shader.srv", words=[slot],
                                 format=0, detail={"role": source}))
    tree.add("dunia-temporal", "Dunia temporal vector pair", "dx11",
             "The pixel draw supplies distinct current and prior vector textures. The prior texture is motion history, not color.",
             {"stage": dunia["stage"], "pass": dunia["pass"], "timing": dunia["timing"],
                  "vector_formats": dunia["formats"], "requirements": dunia["requirements"]},
             fields, "live_d3d11.cpp", engine="Dunia")


def fsr_layouts(tree):
    policy = "live_policy.h"
    host = "live_d3d12.cpp"
    body = v1.compact(tree[policy]).split("inlineFsr2ConstantsReadFsr2(", 1)[-1]
    v1.expect(body, "w=whole(0),h=whole(1)", "w>width||h>height",
              "whole(k.display)!=outWidth||whole(k.display+1)!=outHeight",
              "take(k.jitter,k.scale,w,h)", "out.layout=k.layout",
              "values[scale+2]", "values[scale+3]", "Fsr2Jitter(values[jitter],values[jitter+1])")
    table = v1.one(r"constknown\[\]\{([\d{},]+)\};", body, "FSR2 table")[1]
    layout = parse_fsr_table(table)
    v1.expect(v1.compact(tree[host]), "if(!handler||!pass.compute)returnfalse;",
              "chain.stage=1;chain.frame=now;chain.color=pass.readResources[picture]",
              "chain.stage=2;chain.motion=pass.readResources[motion];chain.depth=pass.readResources[deep]",
              "chain.stage=3;chain.accumulated=pass.writeResources[index]",
              "ReadFsr2(values,floats,made.width,made.height,made.outWidth,made.outHeight)",
              "if(!numbers.found)numbers=made.numbers;", "call.runtime=game_inputs::Runtime::eFsr2",
              "call.jitterX=numbers.jitterX;", "call.jitterY=numbers.jitterY;",
              "call.motionScaleX=numbers.scaleX*float(numbers.renderWidth);",
              "call.motionScaleY=numbers.scaleY*float(numbers.renderHeight);",
              "pass.writeCount!=1||pass.unknownWrites", "groupsX!=(made.outWidth+15)/16",
              "groupsY!=(made.outHeight+15)/16", "before=gBuiltFrame.exchange(now,", "call.reset=before+1!=now;")
    return layout


def parse_fsr_table(table):
    layout = {}
    require(re.fullmatch(r"\{\d+,\d+,\d+,\d+\}(?:,\{\d+,\d+,\d+,\d+\})*", table), "malformed FSR2 table")
    for group in table[1:-1].split("},{"):
        version, display, jitter, scale = map(int, group.split(","))
        require(version not in layout and display >= 2 and display + 2 <= jitter and jitter + 2 <= scale,
                "ambiguous FSR2 group")
        layout[version] = {"render": 0, "display": 4 * display, "jitter": 4 * jitter,
                           "motion_scale": 4 * scale, "ratios": 4 * (scale + 2)}
    require(set(layout) == {20, 21}, "review FSR2 layout variants")
    return layout


def fsr_records(tree):
    policy, host = "live_policy.h", "live_d3d12.cpp"
    for version, offsets in fsr_layouts(tree).items():
        fields = []
        for role, value, ref, token in (("dimensions", "uint2", "render", "w = whole(0)"),
                                        ("dimensions", "uint2", "display", "whole(k.display)"),
                                        ("jitter", "pixels++", "jitter", "take(k.jitter"),
                                        ("motion", "uv-scale", "motion_scale", "take(k.jitter")):
            fields.append(tree.field(role, "binding", 96, value, policy, token, start="inline Fsr2Constants ReadFsr2(",
                                     detail=dict(group=ref, byte_offset=offsets[ref], reference="matched-constants")))
        tree.add("fsr2-" + str(version), f"Embedded FSR {version // 10}.{version % 10} constants", "dx12",
                 "Only after matching accumulation and the output pass. Offsets are relative to the identified buffer, with no fixed CBV slot.",
                 {"stage": "cs", "pass": "fsr2", "layout": version, "offsets_bytes": offsets,
                  "requires": ["matching-output-size", "bounded-render-size", "matching-scale-ratios"]},
                 fields, host)
    tree.add("fsr2-chain", "Embedded FSR2 accumulation and output", "dx12",
             "The pass chain and nonstandard offsets are learned dynamically. The custom reader does not expose an SDK frame counter.",
             {"stage": "cs", "pass": "fsr2", "timing": "same-command-list",
              "ordering": ["exposure", "vectors-depth", "accumulation", "output"]},
             [tree.field("color", "algorithm", 87, "exposure-input", host, "chain.color = pass.readResources"),
              tree.field("motion", "algorithm", 87, "scene-vectors", host, "chain.motion = pass.readResources"),
              tree.field("depth", "algorithm", 87, "scene-depth", host, "chain.depth = pass.readResources"),
              tree.field("history", "algorithm", 87, "accumulated-image", host, "chain.accumulated = pass.writeResources"),
              tree.field("jitter", "algorithm", 79, "halton-and-ratio", policy, "Fsr2Jitter(values[jitter]"),
              tree.field("reset", "algorithm", 87, "output-sequence-gap", host, "call.reset = before + 1 != now"),
              tree.field("sr", "algorithm", 90, "fsr2", host, "call.runtime = game_inputs::Runtime::eFsr2")])


def uint(text, name):
    return int(v1.one(r"\b" + name + r"\s*=\s*(\d+)\b", v1.code(text), name)[1])


def graphics(tree):
    policy, graph, layers = "live_policy.h", "scene_graph.h", "layer_policy.h"
    code = v1.compact(tree[policy])
    v1.expect(code, "SceneCameraAt(", "CameraForm::eViewProjection", "CameraForm::eProjectionView",
              "candidate=kMinGameJitterPeriod;candidate*2<=frames;", "next=UnrealMatrix(values,floats,row+4)",
              "view.pixelsX=x*float(width)*0.5f;", "view.pixelsY=-y*float(height)*0.5f;",
              "constintcameraRow=view.jitterRow-4;")
    v1.expect(v1.compact(tree[graph]), "last=trace.Resolve(displayed,pool,count,feedback,frame);",
              "last.outputs.Feeds(candidate)", "DepthFits(depth)&&MotionFits(motion)")
    v1.expect(v1.compact(tree[layers]), "kind==Draw::Opaque&&instances==1&&(vertices==3||vertices==4||vertices==6)",
              "kind!=Draw::Alpha||vertices<6||vertices%3||!scene||id!=target",
              "return++draws==1?Step::Save:Step::Continue;")
    rank = v1.one(r"VelocityRank\(DXGI_FORMATviewFormat\)noexcept\{switch\(viewFormat\)\{(.+?)default:return0;", code,
                  "velocity format ranks")[1]
    formats = {name: int(n) for name, n in re.findall(r"caseDXGI_FORMAT_(\w+):return(\d+);", rank)}
    require(formats and len(formats) == rank.count("case"), "unparsed velocity rank")
    for api in ("dx11", "dx12"):
        host = "live_d3d" + api[2:] + ".cpp"
        trace = "graph_.Finish(reinterpret_cast" if api == "dx11" else "core.graph.Finish(core.displayed"
        v1.expect(v1.compact(tree[host]), "graph::Describe(", trace, "live_policy::JudgeComputeEffect(",
                  "live_policy::RefindGameJitter(", "live_policy::FindSceneCameras(", "live_policy::ChooseSceneCamera(",
                  "layers::Step::Save", "live_policy::VelocityRank(")
        window = {key: uint(tree[host], name) for key, name in
                  (("slots", "kDumpSlots"), ("floats_per_slot", "kDumpFloats"), ("frames", "kJitterFrames"))}
        window["min_period"] = uint(tree[policy], "kMinGameJitterPeriod")
        tree.add(api + "-pass", "Scene attachment and display trace", api,
                 "Ranks are candidates. The submitted graph and the displayed image determine the current pass and its feedback.",
                 {"pass": "temporal", "timing": "submitted-path-to-display", "min_scene_draws": uint(tree[policy], "kMinSceneDraws")},
                 [tree.field("pass", "algorithm", 88, "display-trace", host, trace),
                  tree.field("history", "algorithm", 88, "feedback-output", graph, "last.outputs.Feeds(candidate)"),
                  tree.field("depth", "algorithm", 85, "draw-weighted-depth", host, "depthPicker.Update("),
                  tree.field("motion", "algorithm", 83, "format-and-graph", host, "live_policy::VelocityRank(",
                             detail={"format_ranks": formats}),
                  tree.field("jitter", "algorithm", 87, "periodic-pair", host, "live_policy::FindGameJitter(", detail=window)], policy)
        tree.add(api + "-view", "Unreal temporal view", api,
                 "Paired projections reveal the current offset. The previous-clip matrix depends on a matching temporal jitter row.",
                 {"pass": "taa", "stage": "cs", "projection_spacing_bytes": 64},
                 [tree.field("jitter", "algorithm", 90, "ndc+-", host, "live_policy::ReadUnrealView("),
                  tree.field("camera", "algorithm", 88, "clip-to-prev", policy, "view.cameraRow = cameraRow",
                             detail={"relative_to": "temporal-jitter-row", "byte_offset": -64})]
                 + ([tree.field("dimensions", "algorithm", 88, "unreal-view-region", host, "live_policy::UnrealViewRegion(")]
                    if api == "dx12" else []), engine="Unreal Engine")
        tree.add(api + "-camera", "Scene draw camera", api,
                 "Both matrix orders and a precomposed transform are candidates. Persist only the verified location and packing.",
                 {"stage": "vs", "pass": "depth", "forms": ["vp", "view-projection", "projection-view"]},
                 [tree.field("camera", "algorithm", 85, "draw-camera", host, "live_policy::FindSceneCameras("),
                  tree.field("camera", "algorithm", 85, "camera-selection", host, "live_policy::ChooseSceneCamera(")], policy)
        tree.add(api + "-layers", "Scene before alpha overlays", api,
                 "A first qualifying alpha draw on the same target triggers a pre-draw save. Later draws can invalidate it.",
                 {"pass": "overlay", "opaque_vertices": [3, 4, 6], "minimum_alpha_vertices": 6},
                 [tree.field("hudless", "algorithm", 85, "pre-alpha-image", host, "layers::Step::Save"),
                  tree.field("layers", "algorithm", 84, "single-target-sequence", layers, "Step::Save : Step::Continue")])


def vulkan(tree):
    policy = "vulkan_observer_policy.h"
    device = "vulkan_observer.cpp"
    code = v1.compact(tree[policy])
    depth = v1.one(r"DepthFormat\(int32_tformat\)noexcept\{returnformat>=(\d+)&&format<=(\d+)&&format!=(\d+);", code,
                   "Vulkan depth formats")
    first, last, skip = map(int, depth.groups())
    require(0 < first < skip < last < 256, "invalid depth detection range")
    formats = [i for i in range(first, last + 1) if i != skip]
    table = v1.one(r"VelocityRank\(int32_tformat\)noexcept\{return(.+?)0u;\}", code, "Vulkan velocity ranks")[1]
    ranked = re.findall(r"format==(\d+)\?(\d+)u:", table)
    require(ranked and "".join(f"format=={k}?{v}u:" for k, v in ranked) == table, "unparsed Vulkan ranked formats")
    v1.expect(v1.compact(tree[device]), "DepthFormat(int32_t(info.format))&&(info.usage&VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT)",
              "VelocityRank(int32_t(info.format))&&(info.usage&VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT)",
              "gPicker.Update(", "CopyPlan(1)")
    tree.add("vk-attachments", "Vulkan attachment selection", "vulkan",
             "The observed draw sequence and image usage determine copy candidates. Format numbers are Vulkan enumerants.",
             {"pass": "attachments", "format_namespace": "VkFormat"},
             [tree.field("depth", "algorithm", 84, "depth-attachment", policy, "bool DepthFormat(",
                         detail=dict(allowed_formats=formats)),
              tree.field("motion", "algorithm", 80, "color-attachment", policy, "VelocityRank(",
                         detail=dict(ranks={k: int(v) for k, v in ranked}))], device)
    host, camera = "vulkan_front.cpp", "vulkan_camera.cpp"
    camera_policy = "vulkan_camera_policy.h"
    v1.expect(v1.compact(tree[host]), "vulkan_camera::Called(", "vulkan_camera::Present(", "vulkan_camera::Of(")
    v1.expect(v1.compact(tree[camera]), "PlacesIn(", "SamePlace(", "ReadView(", "ReadReprojection(",
              "MotionDifference(game,frame.motion,gPrevious,own.view,false)",
              "MotionDifference(game,frame.motion,gPrevious,own.view,true)")
    sources = v1.one(r"enum class Source\s*:\s*uint8_t\s*\{([^}]+)\}", tree[camera_policy], "Vulkan camera sources")[1]
    channels = re.findall(r"e(\w+)\s*=\s*\d+", sources)
    require(len(channels) == sources.count("=") and channels, "missing camera source kind")
    tree.add("vk-camera", "Vulkan camera and reprojection", "vulkan",
             "The producer compares the camera's own motion against reprojection, both with and without jitter.",
             dict(sources=channels, compare=["plain", "jittered"]),
             [tree.field("camera", "algorithm", 85, "bound-view", camera, "ReadView(sample"),
              tree.field("history", "algorithm", 84, "motion-agreement", camera, "MotionDifference(game"),
              tree.field("reset", "binding", 95, "frame-reset", host, "inputs.jitterY, inputs.reset",
                         detail=dict(scope="tagged-upscale-call"))], camera_policy)


def unity(tree):
    cs, host = "unity/UrpEvents.cs", "unity_screen.cpp"
    v1.expect(v1.compact(tree[cs]), "renderPassEvent=RenderPassEvent.BeforeRenderingPostProcessing;",
              "ConfigureInput(ScriptableRenderPassInput.Motion);", "renderer.EnqueuePass(input);",
              "camera.cameraType!=CameraType.Game||camera.targetDisplay!=0",
              "r.x==0&&r.y==0&&r.width==1&&r.height==1")
    v1.expect(v1.compact(tree[host]), "UrpEvents")
    tree.add("unity-urp", "Unity URP motion request", None,
             "The managed render feature requests motion for a game camera. A request does not establish a bound texture.",
             dict(pipeline="urp", runtime="mono", timing="before-postprocessing", camera="full-primary-display"),
             [tree.field("motion", "algorithm", 79, "request-motion-pass", cs,
                         "ConfigureInput(ScriptableRenderPassInput.Motion)")], host, engine="Unity")


def sdk(tree):
    """Join API parameters with their actual readers. No application shader slots."""
    hooks = "@" + INPUTS + "game_inputs.cpp"
    dlss = "@" + INPUTS + "dlss11.h"
    vk = "@" + INPUTS + "game_inputs_vk.h"
    fg = "@" + INPUTS + "game_inputs_fg.cpp"
    calls = v1.compact(tree[hooks])
    v1.expect(calls, "dlss11::Read(parameters,call)", "OnDlssEvaluate(ID3D12GraphicsCommandList*list,",
              "FfxUpscale(context?", "SdkUpscale(Runtime::eFsr2,", "SdkUpscale(Runtime::eFsr3,",
              "XessUpscale12(module,context,list,*params)", "XessUpscale11(module,context,*params)",
              "ReadFfxVk(", "ReadFsr2Vk(", "ReadXessVk(")

    def api_record(name, api, key, start, specs, *, common=None):
        fields = []
        for role, value, token in specs:
            scope = common if common and role in ("jitter", "reset", "dimensions") else start
            detail = {"interface": name, "scope": "call-parameter"}
            if name == "DLSS" and role == "jitter":
                detail["parameters"] = ["Jitter_Offset_X", "Jitter_Offset_Y"]
                value = "NGX.Jitter_Offset"
            fields.append(tree.field(role, "binding", 96, value, key, token, start=scope, detail=detail))
        tree.add("input-" + api + "-" + name.lower(), f"{name} {api.upper()} inputs", api,
                 "Explicit interface parameters are scoped to the application's matching call. Flags, extents and image validity remain live.",
                 {"pass": "upscale", "interface": name}, fields, hooks if key != fg else fg)

    ngx = [(role, "NGX." + suffix, "NVSDK_NGX_Parameter_" + suffix)
           for role, suffix in (("depth", "Depth"), ("motion", "MotionVectors"), ("color", "Color"),
                                ("jitter", "Jitter_Offset_X"), ("reset", "Reset"))]
    for api, key, start in [("dx11", dlss, "bool Read("), ("dx12", hooks, "void OnDlssEvaluate(")]:
        v1.expect(v1.compact(tree[key]), "NVSDK_NGX_Parameter_Jitter_Offset_Y", "NVSDK_NGX_Parameter_MV_Scale_X",
                  "NVSDK_NGX_Parameter_MV_Scale_Y", "call.reset=reset!=0;")
        api_record("DLSS", api, key, start, ngx)
    for api, key, start in [("dx11", hooks, "Answer XessUpscale11("), ("dx12", hooks, "Answer XessUpscale12("),
                            ("vulkan", vk, "ReadXessVk(")]:
        api_record("XeSS", api, key, start, [
            ("depth", "depth", "call.depth =" if api != "dx12" else "Part(static_cast<ID3D12Resource*>(p.depth)"),
            ("motion", "velocity", "call.motion =" if api != "dx12" else "Part(static_cast<ID3D12Resource*>(p.velocity)"),
            ("jitter", "jitterOffset", "call.jitterX = p.jitterOffsetX"),
            ("reset", "resetHistory", "call.reset = p.resetHistory"),
            ("dimensions", "input-size", "p.inputWidth")] +
            ([("color", "color", "call.color =" if api == "dx11" else "Part(static_cast<ID3D12Resource*>(p.color)")] if api != "vulkan" else []))
    for name, api, key, start in [("FFX", "dx12", hooks, "Answer FfxUpscale("),
                                  ("FSR2-FSR3", "dx12", hooks, "Answer SdkUpscale("),
                                  ("FFX", "vulkan", vk, "ReadFfxVk("), ("FSR2", "vulkan", vk, "ReadFsr2Vk(")]:
        api_record(name, api, key, start, [
            ("depth", "depth", "call.depth =" if api == "vulkan" else "call.depth)"),
            ("motion", "motionVectors", "call.motion =" if api == "vulkan" else "call.motion)"),
            ("jitter", "jitterOffset", "call.jitterX = d.jitterOffset.x"), ("reset", "reset", "call.reset = d.reset"),
            ("dimensions", "renderSize", "d.renderSize")] +
            ([("color", "color", "call.color)")] if api != "vulkan" else []),
            common="ReadFsrCommon(" if api == "vulkan" else None)

    v1.expect(v1.compact(tree[fg]), "data->validity==XEFG_SWAPCHAIN_RV_ONLY_NOW", "record.hudlessCopied=CopyInto(",
              "record.uiCopied=CopyInto(", "call.reset=constants->resetHistory!=0;",
              "CameraFromMatrices(constants->viewMatrix,constants->projectionMatrix,camera)",
              "!reset&&g.cameraBefore.known&&ClipToPrevClip(")
    tags = [("depth", "DEPTH"), ("motion", "MOTION_VECTOR"), ("hudless", "HUDLESS_COLOR"), ("ui", "UI")]
    tree.add("input-dx12-xefg", "XeSS-FG resource tags", "dx12",
             "Resource tags carry a lifetime and a presentation identifier. A previous camera is usable only across continuous history.",
             {"pass": "fg", "interface": "XeSS-FG", "immediate_copy": "only-now"},
             [tree.field(role, "binding", 97, "XEFG_SWAPCHAIN_RES_" + tag, fg, "case XEFG_SWAPCHAIN_RES_" + tag + ":")
              for role, tag in tags] +
             [tree.field("reset", "binding", 97, "resetHistory", fg, "call.reset = constants->resetHistory"),
              tree.field("jitter", "binding", 97, "jitterOffset", fg, "call.jitterX = constants->jitterOffsetX"),
              tree.field("camera", "algorithm", 89, "matrix-pair", fg, "CameraFromMatrices(constants->viewMatrix")])
    tree.add("input-dx12-ffx-fg", "FFX frame generation preparation", "dx12",
             "The prepare dispatch and configuration supply different resources. The axes-based camera is an optional extension.",
             {"pass": "fg", "interface": "FFX"},
             [tree.field("depth", "binding", 96, "prepare.depth", fg, "call.depth = Image12"),
              tree.field("motion", "binding", 96, "prepare.motionVectors", fg, "prepare->motionVectors.resource"),
              tree.field("jitter", "binding", 96, "prepare.jitterOffset", fg, "call.jitterX = prepare->jitterOffset.x"),
              tree.field("hudless", "binding", 96, "config.hudlessColor", fg, "g->hudless = fg->hudlessColor"),
              tree.field("camera", "algorithm", 89, "camera-axes", fg, "CameraFromAxes(info->cameraPosition")])


def composer(tree, facts):
    host, shader = "live_compose.cpp", "shaders/compose.hlsl"
    current = facts["compose"]
    v1.expect(v1.compact(tree["live_compose.h"]), "structInputs{", "live_policy::DepthDirectionblankEncoding{}")
    if tree.port:
        v1.expect(v1.compact(tree["live_compose.h"]), "intgeneratorReversed=-1;")
    match = {"stage": current["stage"], "pass": current["pass"], "scope": current["binding_scope"],
             "bindings": current["bindings"], "threads": current["threads"], "audit_block": current["audit_block"]}
    if tree.port:
        v1.expect(v1.compact(tree["live.cpp"]), "composing.generatorReversed=mfgunlock::scenefeed::callbacks().xemfg_reversed();")
        tree.add("generator-depth", "Generator depth convention", "dx12",
                 "The port can invert the generated depth for a known source convention or a fallback plane. These registers are private.",
                 match, [tree.field("depth", "algorithm", 90, current["depth"], shader, "flow.w & 16u",
                                    detail=dict(flag_mask=16, operation="one-minus-depth"))],
                 "live.cpp", host, "live_compose.h", "shaders/compose_layout.hlsli")
    else:
        tree.add("compositor", "Motion composition and image audit", "dx12",
                 "Internal compute registers are evidence of how source data is consumed. They do not identify a game pass.",
                 match, [tree.field("motion", "algorithm", 89, "private-compose", shader, "void ComposeCS("),
                         tree.field("depth", "algorithm", 89, current["depth"], shader, "depthOut[id.xy]"),
                         tree.field("history", "algorithm", 89, "prior-luma", shader, "lumaBefore :"),
                         tree.field("motion", "algorithm", 88, "image-audit", shader, "void AuditCS(")],
                 host, "live_compose.h", "shaders/compose_layout.hlsli")


def port_differences(tree, facts):
    vendor, host, vk = "@" + HOST + "PROVENANCE.md", "@" + HOST + "feed_host.cpp", "@" + HOST + "feed_vulkan.cpp"
    build = "@" + HOST + "CMakeLists.txt"
    v1.expect(tree[build], "feed_chain.cpp", "feed_vulkan.cpp", "feed_host.cpp", "live_d3d11.cpp", "live_d3d12.cpp",
              "vendor/scene_feed/vulkan_observer.cpp", "vendor/game_inputs/game_inputs.cpp")
    baseline = json.loads((LOCKS / "dash.json").read_text("utf-8"))["jobs"]["motion"]["facts"]["table"]
    hints = facts["motion"]["table"]
    _, groups = fingerprints(tree)
    shared = sorted(k for k, hint in hints.items() if baseline.get(k) == hint)
    # Preserve only distinct hints, not the same upstream family repeated
    # as apparently independent evidence from a second project.
    for family in sorted(hints.keys() - set(shared)):
        key = "engine_motion.h"
        label = v1.one(r'case Family::e' + family + r': return "([^"]+)"', tree[key], family)[1]
        tree.add("port-motion-" + family.lower(), label + " port hint", None,
                 "This vendored reading differs from the primary motion table. It is eligible only as an initial image-audit hint.",
                 {"lineage": DASH, "family": family, "coordinates": facts["motion"]["coordinates"]},
                 [tree.field("motion", "hint", 72, "audit-seed", key, "case Family::e" + family + ":",
                             start="bool UsualReading(", detail=hints[family])],
                 "live_policy.h", "live.cpp", "discovery.cpp", vendor, engine=label)
    v1.expect(v1.compact(tree["live_bridge.cpp"]), "device11_->GetPrivateData(reshade,&size,&wrapped)",
              "returnwrapped->QueryInterface(iid,device);")
    v1.expect(v1.compact(tree["live_d3d11.cpp"]), "FindSceneCameras(", "ReadUnrealView(", "graph::Describe(")
    tree.add("host-dx11", "ReShade DX11 device and bridge", "dx11",
             "The wrapper is returned to the game while the internal bridge retains the native device. The inherited hints are not independent votes.",
             dict(lineage=DASH, shared_families=shared, fingerprint_families=sorted(groups),
                  source="dx11", destination="dx12"),
             [tree.field("pass", "algorithm", 83, "wrapped-device-identity", "live_bridge.cpp",
                         "wrapped->QueryInterface(iid, device)")],
             "engine_motion.h", "engine_fingerprint.h", "live_d3d11.cpp", vendor, build)
    v1.expect(v1.compact(tree["live_d3d12.cpp"]), "OwnerDevice(source,device)", "if(!before&&!after&&!state->direct)continue;")
    v1.expect(v1.compact(tree[host]), "inputs::SetFeedHandler(&OnDlssGameCall,", "call.runtime==inputs::Runtime::eDlss",
              "inputs::FrameGeneration(call.runtime)||call.depth.resource==nullptr||call.motion.resource==nullptr",
              "g_callbacks.upscaler_call(out);")
    v1.expect(v1.compact(tree["live.cpp"]), "NvidiaDriver()&&GameHasDlss()")
    tree.add("host-dx12", "ReShade upscaler input delivery", "dx12",
             "The callback excludes DLSS itself and FG calls. Inherited FSR2 offsets are listed for lineage only. Unnamed compute alias barriers skip the broad invalidation.",
             {"lineage": DASH, "pass": "upscale", "inherited_fsr2": {str(k): v for k, v in fsr_layouts(tree).items()}},
             [tree.field("pass", "algorithm", 84, "compute-alias-exception", "live_d3d12.cpp", "!before && !after && !state->direct")]
             + [tree.field(role, "binding", 95, value, host, token) for role, value, token in (
                 ("motion", "call.motion", "frame.motion = call.motion.resource"),
                 ("depth", "call.depth", "frame.depth = call.depth.resource"),
                 ("jitter", "call.jitter", "frame.jitter_x = call.jitterX"),
                 ("reset", "call.reset", "frame.reset = call.reset"))],
             "live.cpp", "live_policy.h", vendor, build)
    v1.expect(v1.compact(tree[vk]), "front::CanObserve(*output)", "vulkan_observer::Open(*output)",
              "vulkan_front::Submitting(", "front::Present(queue,info,result)")
    tree.add("host-vulkan", "Vulkan observation host", "vulkan",
             "The port tracks submissions and presentation in its own Vulkan entry points. The upstream camera implementation is not inferred.",
             {"lineage": DASH, "pass": "presentation"},
             [tree.field("pass", "algorithm", 85, "submission-order", vk, "vulkan_front::Submitting("),
              tree.field("pass", "algorithm", 85, "present", vk, "front::Present(queue, info, result)")],
             "vulkan_observer.cpp", vendor, build)


NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?"


def controls(text, names, scope=None):
    """Collect only the requested scalar controls from the relevant policy."""
    text = v1.code(text)
    if scope:
        text = v1.one(r"\b(?:struct|class)\s+" + scope + r"\s*\{(.*?)\n\};", text, scope)[1]
    result = {}
    for name in names.split():
        value = v1.one(r"\bk" + name + r"\s*=\s*(" + NUMBER + r")[uUfFlL]*\s*[,;]", text, name)[1]
        key = re.sub(r"(?<!^)([A-Z])", r"_\1", name).lower()
        result[key] = float(value) if re.search(r"[.eE]", value) else int(value)
    return result


def compute_layout(hlsl, host):
    """Only report private variants registered by the matching D3D12 host."""
    registered = set(re.findall(r"\bdxbc::(\w+CS)\b", v1.code(host)))
    kernels = {}
    for group, entry in re.findall(r"\[numthreads\(([^)]+)\)\]\s*void\s+(\w+CS)\s*\(", v1.code(hlsl)):
        if entry in registered:
            require(entry not in kernels, f"duplicate kernel {entry}")
            axes = [int(axis.strip().rstrip("uU")) for axis in group.split(",")]
            require(len(axes) == 3 and min(axes) > 0, f"invalid group shape {entry}")
            kernels[entry] = axes
    require(kernels and set(kernels) == registered, f"unresolved compute groups: {sorted(registered - kernels.keys())}")
    return kernels


def shader_controls(hlsl):
    # Literal tuning controls and enum values only. Derived offsets require
    # preprocessor evaluation and do not describe the application's bindings.
    numbers = {}
    pattern = (r"^(?:static\s+const\s+(?:float|uint)\s+|#define\s+)([A-Z][A-Z_0-9]*)"
               r"(?:[ \t]*=[ \t]*|[ \t]+)(" + NUMBER + r")[uUfF]?[ \t]*(?:;|$)")
    for name, value in re.findall(pattern, v1.code(hlsl), re.M):
        require(name not in numbers, f"ambiguous shader parameter {name}")
        numbers[name.lower()] = float(value) if re.search(r"[.eE]", value) else int(value)
    return numbers


def depth_and_learning(tree):
    policy, host = "live_policy.h", "live.cpp"
    code = v1.compact(tree[policy])
    live = v1.compact(tree[host])
    v1.expect(code, "history_[0]=draws>=kMinSceneDraws?busiest:0;", "mainDraws*2<bestDraws", "uint64_t(learned_)*4/10",
              "if(value<=0.0f){known=true;reversed=true;}", "if(value>=1.0f){known=true;reversed=false;}",
              "step.bridge=encoding_.known&&missing_<=kShortGap;", "pending_=step.hold=true;",
              "stored>kOrientShare*mirrored", "votes_[0]/=2;", "if(velocityKnown)return")
    for api in ("11", "12"):
        v1.expect(v1.compact(tree[f"live_d3d{api}.cpp"]), ".Cleared(", ".depthTurns.Update(")
    v1.expect(live, "feed.depthContents.Add(", "feed.orientation.Add(", "nextDepth.Update(")
    tree.add("depth-continuity", "Depth selection, orientation and continuity", None,
             "Draw history identifies rotating depth targets. Clear values indicate depth direction, while image rows have independent evidence.",
             {"apis": ["dx11", "dx12"], "pass": "scene-depth"},
             [tree.field("depth_selection", "algorithm", 88, "rotating-targets", policy, "class DepthTurns",
                         detail=controls(tree[policy], "History Proof", "DepthTurns")),
              tree.field("depth_selection", "algorithm", 88, "draw-count-hysteresis", policy, "class DepthPicker",
                         detail=dict(controls(tree[policy], "MinSceneDraws DepthSwitchFrames DepthVanishFrames DepthDesertedDraws"),
                                     deserted_below_best_share=0.5, preferred_requires_scene_draws=True)),
              tree.field("depth_segments", "algorithm", 85, "capture-before-clear", policy, "class SegmentCapture",
                         detail={"selection": "busiest segment", "learned_threshold_share": 0.4,
                                 "recovery": "Relax after missed captures and relearn the draw count."}),
              tree.field("depth_direction", "algorithm", 91, "clear-extremes", policy, "void Cleared(float",
                         detail={"reverse_at_or_below": 0, "forward_at_or_above": 1, "interior": "no update"}),
              tree.field("depth_validity", "algorithm", 86, "flat-and-full-coverage", policy, "class DepthContents",
                         detail=controls(tree[policy], "FlatDepthFrames VariedDepthShare FullDepthShare")),
              tree.field("row_order", "algorithm", 89, "image-steps-at-mirrored-depth-edges", policy, "Orient Add(",
                         detail=dict(controls(tree[policy], "MinOrientEdges OrientShare MinOrientVotes OrientMajority OrientWindowVotes"),
                                     vote_decay=0.5, priority=["manual", "velocity", "edge votes", "prior evidence"])),
              tree.field("depth_history", "algorithm", 89, "generator-depth-gap", policy, "struct GeneratorDepth",
                         detail=dict(controls(tree[policy], "ShortGap"),
                                     bridge="Known encoding for synthetic texels only.",
                                     reset=["cut", "nonconsecutive frame", "layout change", "extended loss", "confirmed reversal"],
                                     hold="With established encoding hold an unknown direction or the first contrary reading."))],
             host, "live_d3d11.cpp", "live_d3d12.cpp")
    v1.expect(code, "pairs_>=kHintPairs&&best_==hint_", "BestRatio()<=kProvenRatio", "if(sparse&&state_==AuditState::eLearning&&ProveMovers(pair))",
              "if(lostWindows_>=kLostWindows)", "kRetryFrames<<std::min(", "was.own==texture.own",
              "from==to||!PassKnown(to)||Has(to)", "if(!texture.key||audit.State()!=AuditState::eProven)return;")
    v1.expect(live, "feed.audit.Add(", "feed.proofs.Keep(", "feed.proofs.Take(", "feed.layouts.Carries(",
              "feed.audit.Hint(uint32_t(learned))", "if(feed.hypotheses[feed.audit.Best()].declared)return;")
    tree.add("velocity-learning", "Motion decoding evidence and reuse", None,
             "Successive warped and unwarped image costs test the decoder. Engine and saved readings only seed the audit.",
             {"pass": "motion-validation", "scope": "live-scene-feed"},
             [tree.field("motion_validation", "algorithm", 89, "warped-cost-and-win-share", policy, "AuditState Add(",
                         detail=controls(tree[policy], "MinStillCost MinAuditSamples NeutralShare CameraMovedPixels MinAuditPairs ProvenRatio WinShare DominantWinShare DominantRatio DominantMargin TieShare RejectAuditPairs HintPairs ReprovenRatio")),
              tree.field("motion_sparse", "algorithm", 85, "moving-regions-without-dense-vectors", policy, "bool ProveMovers(",
                         detail=controls(tree[policy], "MoversEmpty MoversOver MinMovers MinMoverPairs MaxMoverPairs MoverShare MoverStillShare MoversLost")),
              tree.field("motion_monitor", "algorithm", 87, "watch-loss-and-retry", policy, "bool Rest()",
                         detail=dict(controls(tree[policy], "WatchEveryFrames WatchWindowPairs LostRatio LostWindows RetryFrames RetryFramesMax RetryHeldFrames"),
                                     retry="Double rejected wait up to the cap, with a separate delay for a held reading.")),
              tree.field("motion_layout", "algorithm", 87, "route-and-pass-continuity", policy, "ReadingSignature(",
                         detail=dict(controls(tree[policy], "Kept RecheckFrames", "LayoutMemory"),
                                     signature=["route", "pass", "depth format", "same grid", "offset"],
                                     carry="On the same texture and route, allow the same, unknown or previously seen pass layout.")),
              tree.field("motion_cache", "algorithm", 88, "proven-transient-resource", policy, "class ProofMemory",
                         detail={"match": ["texture key", "width", "height", "format", "bias", "route"], "remove_on_lookup": True}),
              tree.field("motion_hint", "algorithm", 86, "cross-run-screen-reading", host, "int LearnedReading(",
                         detail={"identity": ["velocity format", "screen orientation convention", "render layout"],
                                 "excludes": "Game-declared readings are not written back.", "requires_new_evidence": True})])


def fitted_motion(tree):
    host, shader, shared = "live_compose.cpp", "shaders/compose.hlsl", "shaders/compose_layout.hlsli"
    movers, local = "movers.h", "shaders/movers.hlsl"
    code = v1.compact(tree[host])
    v1.expect(code, "round<kFitRounds&&!gameCamera", "in.layers&&picture&&!gameCamera&&!freshDepth&&judged",
              "vote(LAYER_START);election(0);vote(LAYER_TELL);vote(LAYER_AGAIN);election(LAYER_SECOND);",
              "pass(pickPipeline_.Get(),1,", "if(movers_.Record(list,moved))", "in.movers&&luma&&sceneDepth&&scene->depthFresh&&scene->reversedKnown&&!in.depthMissed")
    v1.expect(v1.compact(tree[shader]), "TakeRigidDelta();", "points>=JUDGE_MIN_POINTS", "ModelHolds(FIT_ROUNDS-1u)",
              "float(moved)<(was?1.25:1.1)*float(still)", "if(iteration==LAYER_START", "fillState.Store(FILL_GAME,1u)")
    v1.expect(v1.compact(tree[movers]), "overBlocks(eSeek);", "overBlocks(eSpread);", "overBlocks(eSettle);",
              "which<kFills;", "ePick,texel,", "eTidy,texel,", "eApply,apply,")
    tree.add("motion-fit", "Image motion, rigid fitting and competing layers", "dx12",
             "The private compositor can use a game camera or iteratively fit motion. Layer selection is conditional on judged picture flow without a game camera or fresh depth.",
             {"stage": "cs", "pass": "motion-fit", "scope": "private-composer"},
             [tree.field("compute_groups", "algorithm", 91, "threads-per-group", host, "pipeline.CS = dxbc::ComposeCS",
                         detail=compute_layout(tree[shader], tree[host])),
              tree.field("motion_grid", "algorithm", 90, "fit-flow-judge-and-layer-grids", shared, "#define FIT_COLUMNS",
                         detail=shader_controls(tree[shared])),
              tree.field("motion_flow", "algorithm", 86, "coarse-to-fine-picture-flow", shader, "void FlowCS(",
                         detail={"dispatch": ["coarse", "flow"], "inputs": ["luma", "previous luma"]}),
              tree.field("motion_fit", "algorithm", 87, "iterative-rigid-solve", shader, "void FitCS(",
                         detail={"stages": ["fit", "solve", "judge", "decide"], "controls": shader_controls(tree[shader]),
                                 "synchronization": "UAV ordering between reductions and dependent passes."}),
              tree.field("motion_fit", "algorithm", 87, "game-camera-bypass", shader, "void GameCameraCS(",
                         detail={"skips": "iterative fitting", "model": "game camera"}),
              tree.field("motion_acceptance", "algorithm", 87, "photometric-agreement-and-veto", shader, "void DecideCS(",
                         detail={"moved_to_still_ratio_below": {"previously_on": 1.25, "otherwise": 1.1},
                                 "scope": "Judged non-game model with enough points. Hold, reach and veto history also affect acceptance."}),
              tree.field("motion_layers", "algorithm", 88, "two-elections-and-neighborhood-cost", host, "vote(LAYER_START)",
                         detail={"dispatch": ["initial vote", "elect", "support", "revote", "elect again", "tile cost", "pick", "refine"],
                                 "pick_neighborhood": [3, 3]}),
              tree.field("motion_history", "algorithm", 85, "persistent-image-detail", shader, "void StayCS(",
                         detail={"scope": "Judged picture mode with the light option and history surface."})])
    tree.add("motion-local", "Independently moving regions", "dx12",
             "The optional final motion stage needs current depth, known depth convention and luma. It receives the composed motion, the fitted models and available scene vectors.",
             {"stage": "cs", "pass": "moving-regions", "scope": "private-composer"},
             [tree.field("motion_refinement", "algorithm", 86, "depth-aware-block-and-tile-estimation", host, "movers_.Record(",
                         detail={"dispatch": ["prepare", "judge", "seek", "spread", "settle", "take", "fill", "pick", "tidy", "apply"],
                                 "inputs": ["luma", "reversed depth flag", "jitter step", "history continuity", "optional velocity decoder"]}),
              tree.field("compute_groups", "algorithm", 91, "threads-per-group", movers, "dxbc::MoverPrepareCS",
                         detail=compute_layout(tree[local], tree[movers])),
              tree.field("motion_tiles", "algorithm", 88, "working-grid", movers, "kMostAcross",
                         detail=controls(tree[movers], "MostAcross Tile LeastAcross LeastDown Block Fills")),
              tree.field("motion_surfaces", "algorithm", 86, "visibility-surface-and-fit-controls", local, "void MoverJudgeCS(",
                         detail=shader_controls(tree[local]))])


def camera_and_layers(tree):
    policy, host, immediate = "live_policy.h", "live.cpp", "live_d3d11.cpp"
    gpu, camera, study = "shaders/camera.hlsl", "camera_only_motion.cpp", "camera_only_policy.h"
    layers, probe, ui = "layer_policy.h", "layer_probe.h", "shaders/layers.hlsl"
    v1.expect(v1.compact(tree[immediate]), "u.owners.Frame(", "u.owners.Alone(", "u.owners.Owner(")
    v1.expect(v1.compact(tree[host]), "trust.Add(", "feed.lensTrust.Add(", "feed.lensTrust.Usable(")
    v1.expect(v1.compact(tree[policy]), "if(++learnt_<kLearnFrames)", "if(++held_==kSteady)tries_=0;",
              "refused[index]*2>met[index]", "kRestFrames<<(std::min)(distrusts[index],kMaxRestShift)")
    tree.add("camera-scheduling", "Camera constant buffer scheduling", "dx11",
             "A stable set of camera buffers narrows subsequent observation. Losing the active owner reopens collection, subject to the retry budget.",
             {"pass": "camera-discovery"},
             [tree.field("camera_schedule", "algorithm", 88, "learn-and-narrow-buffer-owners", policy, "class CameraOwners",
                         detail=controls(tree[policy], "Most LearnFrames Steady Tries", "CameraOwners"))], immediate)
    tree.add("camera-confidence", "Camera motion and lens source selection", None,
             "Camera contradictions are evaluated against visible motion or, in the absence of vectors, picture evidence. Each lens source has an independent rest interval.",
             {"pass": "camera-validation", "scope": "live-scene-feed"},
             [tree.field("camera_trust", "algorithm", 87, "motion-and-picture-voting", policy, "struct CameraTrust",
                         detail=controls(tree[policy], "TellShare AgainstShare BackedShare ForShare ForBackedShare Votes AgainstVotes RestFrames MaxRestShift TurningPixels TurningFrames PictureMinPoints PictureMinSteps PictureBackShare PictureRefuteShare PictureAloneShare", "CameraTrust")),
              tree.field("camera_lens", "algorithm", 85, "turn-sample-estimate", policy, "kLensSamples =",
                         detail=controls(tree[policy], "LensSamples LensMinSamples LensMinTurn LensSteadySamples LensSteadySpread")),
              tree.field("camera_lens", "algorithm", 87, "per-source-exponential-rest", policy, "struct LensTrust",
                         detail=dict(controls(tree[policy], "Votes RestFrames MaxRestShift", "LensTrust"), refused_share_above=0.5))], host)
    v1.expect(v1.compact(tree[camera]), "calibrator_.AddFrame(", "ResolveExtent(", "ConstantsRejection(", "dxbc::CameraCS")
    v1.expect(v1.compact(tree[gpu]), "mul(float4(ndc,depth,1.0),clipToPrevClip)", "if(previous.w<=1e-9)", "float2(p.x*0.5+0.5,0.5-p.y*0.5)-uv")
    v1.expect(v1.compact(tree[study]), "static_cast<float>(sign)*deltaUv/mvecScale", "usable<kMinFrameSamples")
    tree.add("camera-only", "Camera-only motion and axis calibration", "dx12",
             "The host reads tagged extents and frame constants, rejects reset frames, absent camera motion, 3D vectors and invalid scales, then compares motion per axis.",
             {"stage": "cs", "pass": "camera-motion", "scope": "private-camera"},
             [tree.field("motion_reprojection", "algorithm", 90, "clip-to-previous-clip", gpu, "float2 CameraDelta(",
                         detail={"depth": "pixel center scaled to the depth extent", "coordinates": "row vector, NDC with Y up",
                                 "output": "previous UV minus current UV", "invalid_w_at_or_below": 1e-9,
                                 "motion_component_bits": [16, 32]}),
              tree.field("motion_encode", "algorithm", 89, "signed-uv-divided-by-axis-scale", study, "inline float EncodeMotion("),
              tree.field("motion_calibration", "algorithm", 88, "finite-vector-axis-agreement", study, "class SignCalibrator",
                         detail=controls(tree[study], "GridColumns GridRows MinVectorUv MinAxisUv MaxMagnitudeRatio MinFrameSamples MinFrames MinAxisSamples MinAgreement MaxWindows"))], camera)
    v1.expect(v1.compact(tree[layers]), "common*3>=previous+changed", "changed*4<kPoints", "moving>=kPoints/40",
              "good_>=3&&frame>=last_&&frame-last_<=12", "if(!frame.cleared||frame.solid>frame.laid)")
    v1.expect(v1.compact(tree[probe]), "dxbc::CompareCS", "dxbc::CleanPS", "dxbc::RestorePS", ".Count(", ".Quiet(")
    v1.expect(v1.compact(tree[ui]), "abs(a-b)>0.00024*max(", "Interface(p.xy)?beforeUi.Load(p):finalImage.Load(p)",
              "if(Interface(p.xy)&&Different(beforeUi.Load(p).rgb,shown.rgb))returnshown;")
    tree.add("ui-composition", "Interface validation, cleaning and restoration", "dx12",
             "Sampled RGB differences identify a sparse persistent overlay over moving scenery. The comparison can also accept a quiet frame.",
             {"pass": "ui-composition", "scope": "private-layer-probe"},
             [tree.field("ui_separation", "algorithm", 85, "cleared-layer-draw-score", layers, "uint32_t Apartness(",
                         detail=controls(tree[layers], "SureApart")),
              tree.field("ui_mask", "algorithm", 90, "sparse-overlap-and-motion", layers, "class Proof",
                         detail=dict(controls(tree[layers], "Columns Rows"), changed_min=3, changed_share_below=0.25,
                                     common_min_share_of_sum=1/3, moving_min_share=0.025, ready_votes=3, maximum_gap_frames=12)),
              tree.field("ui_difference", "algorithm", 89, "relative-rgb-difference", ui, "bool Different(",
                         detail={"relative_threshold": 0.00024, "minimum_scale": 1}),
              tree.field("hudless", "algorithm", 89, "replace-interface-with-pre-ui-pixels", ui, "float4 CleanPS("),
              tree.field("ui_restore", "algorithm", 89, "restore-only-changed-interface-pixels", ui, "float4 RestorePS(")], probe)


def size_and_timing(tree):
    timing, host, size, mip = "live_policy.h", "live.cpp", "dynamic_size.h", "mip_bias_policy.h"
    live = v1.compact(tree[host])
    v1.expect(live, "feed.spans.Add(", "feed.dynamicSize.Frame(route,seen)", "feed.mipBias.Update(wanted.centi)", "feed.dlss.Update(in)",
              "live_policy::OwnJitter(capture)", "feed.pace.Present(", "live_policy::PlanSceneEvent(",
              "live_policy::JitterPhases(dlss->renderWidth,dlss->outputWidth)")
    v1.expect(v1.compact(tree[size]), "if(ms>250.0)", "slow_.Load()<0.88", "now>here*1.1", "gain<pixels*0.15",
              "After(own,next)>goal*0.92", "++misses_>=kRefused", "route==Route::eResizes?stops_.Percent():controller_.Percent()")
    v1.expect(v1.compact(tree[timing]), "std::ceil(8.0*ratio*ratio)", "std::clamp(phases,8.0,96.0)",
              "Halton(step,2)-0.5f,Halton(step,3)-0.5f", "usualMs_*0.9+interval*0.1", "waitMs*2,kSceneAskMaxMs",
              "in.range.Contains(in.inputWidth,in.inputHeight)", "in.feedWidth!=in.inputWidth||in.feedHeight!=in.inputHeight")
    stops = v1.one(r"\bkSizes\s*\{([\d,\s]+)\}", v1.code(tree[size]), "resize stops")[1]
    tree.add("dynamic-resolution", "Resolution controller and resize feedback", None,
             "The route distinguishes stepped or continuous controls from actual resizes. Deep scaling can be retired after repeated observed refusals.",
             {"pass": "dynamic-resolution", "scope": "live-scene-feed"},
             [tree.field("dynamic_resolution", "algorithm", 87, "rendered-fps-and-load", size, "class Size",
                         detail=dict(controls(tree[size], "DeepPercent Refused First"),
                                     inputs=["rendered FPS target", "half-scale target", "range", "frame time", "GPU load", "hold", "upscale result"])),
              tree.field("resize_schedule", "algorithm", 87, "asymmetric-windows", size, "class Stops",
                         detail={"stops_percent": [int(x) for x in stops.split(",")],
                                 "seconds": controls(tree[size], "Settle Down DownWait Up UpWait UpMost Held HeldMost", "Stops"),
                                 "reject_above_ms": 250, "low_gpu_load_below": 0.88, "down_over_target_time": 1.1,
                                 "up_projected_time_limit": 0.92, "undo_if_slow_and_gain_below_pixel_saving_share": 0.15}),
              tree.field("sr_continuity", "algorithm", 86, "warmup-provider-range-and-brief-loss", timing, "class DlssGate",
                         detail=dict(controls(tree[timing], "DlssWarmFrames DlssMixedStops DlssHoldFrames"),
                                     checks=["provider range", "input and feed extent", "format", "mixed jitter", "temporal pass state"],
                                     hold="Limited continuity for an existing session, without proving a new evaluation."))], host)
    tree.add("temporal-timing", "Projection jitter and scene request timing", None,
             "Projection offsets use the render and output widths. The Unity scene request follows stable presentation with a bounded retry delay.",
             {"scope": "live-scene-feed", "pass": "frame-timing"},
             [tree.field("jitter_sequence", "algorithm", 91, "centered-halton", timing, "uint32_t JitterPhases(",
                         detail={"bases": [2, 3], "first_step": 1, "center": 0.5, "phases": "Ceiling of eight times the squared output to render width ratio.",
                                 "phase_range": [8, 96]}),
              tree.field("jitter_ownership", "algorithm", 89, "own-offset-requires-unmixed-fresh-depth", timing, "bool OwnJitter(",
                         detail={"excludes": ["declared jitter", "omitted TAA", "no applied jitter", "mixed offsets"]}),
              tree.field("frame_pace", "algorithm", 88, "steady-presentation-window", timing, "class PresentPace",
                         detail=dict(controls(tree[timing], "PaceHitchFactor PaceHitchMinMs"), new_interval_weight=0.1,
                                     hitch="Restart the stability timer and retain the interval average.")),
              tree.field("scene_request", "algorithm", 86, "unity-event-retry", timing, "SceneEventStep PlanSceneEvent(",
                         detail=dict(controls(tree[timing], "UnitySteadyMs SceneAskMs SceneAskMaxMs"), retry_multiplier=2)),
              tree.field("frame_timing", "algorithm", 85, "frame-and-own-processing-time", timing, "struct FrameSpans",
                         detail={"milliseconds": controls(tree[timing], "Slow Pause", "FrameSpans")})], host)
    for api in ("11", "12"):
        v1.expect(v1.compact(tree[f"live_d3d{api}.cpp"]), "mip_bias::Classify(", "mip_bias::Biased(")
    v1.expect(v1.compact(tree[mip]), "std::log2(double(renderWidth)/double(outputWidth))", "ratio+kSharpCenti",
              "if(in.unreal)", "if(!Repeats(s.addressU)&&!Repeats(s.addressV))", "game+float(centi)/100.0f")
    tree.add("mip-bias", "Upscale-aware texture sampler bias", None,
             "Material sampler adjustment is conditional on active upscaling. The upstream excludes competing upscalers and Unreal from this adjustment.",
             {"apis": ["dx11", "dx12"], "pass": "texture-sampling"},
             [tree.field("mip_bias", "algorithm", 89, "log2-render-to-output-width", mip, "int32_t RatioCenti(",
                         detail=dict(controls(tree[mip], "SharpCenti SettleFrames LodBiasMin LodBiasMax"),
                                     unit="hundredth of a mip level", modes=["auto", "sharp", "fixed", "off"],
                                     apply="Add to the existing sampler bias, then clamp to native LOD bias limits.")),
              tree.field("sampler_selection", "algorithm", 87, "linear-repeating-mipmapped-materials", mip, "Verdict Classify(",
                         detail={"exclude": ["comparison", "minimum or maximum reduction", "unnormalized", "point minification", "no mip range", "both axes clamped"]}),
              tree.field("sampler_refresh", "algorithm", 84, "settle-and-renew", mip, "class Renewal",
                         detail=controls(tree[mip], "WaitFrames RestFrames RetryFrames Tries", "Renewal"))],
             host, "live_d3d11.cpp", "live_d3d12.cpp")


def sdk_states(text, name):
    body = v1.one(r"bool\s+" + name + r"\([^{}]*\)\s*noexcept\s*\{(.*?)default\s*:\s*return\s+false\s*;", v1.code(text), name)[1]
    states = {}
    for case, value in re.findall(r"case\s*([^:]+):\s*d3d12\s*=\s*(0x[0-9a-fA-F]+);\s*return\s+true;", body):
        bits = case.replace("(", "").replace(")", "").split("|")
        mask = 0
        for bit in bits:
            index = v1.one(r"^\s*1u\s*<<\s*(\d+)\s*$", bit, name)[1]
            mask |= 1 << int(index)
        require(str(mask) not in states, f"duplicate {name} mask {mask}")
        states[str(mask)] = int(value, 16)
    require(states and len(states) == len(re.findall(r"\bcase\b", body)), f"incomplete {name} state map")
    return states


def sdk_semantics(tree):
    policy, sr, fg = ("@" + INPUTS + name for name in ("game_inputs_policy.h", "game_inputs.cpp", "game_inputs_fg.cpp"))
    v1.expect(v1.compact(tree[policy]), "outX=scaleX*0.5f*float(width);outY=-scaleY*0.5f*float(height);",
              "renderWidth<outputWidth&&textureWidth>=outputWidth", "extent.width>textureWidth", "extent.height>textureHeight")
    v1.expect(v1.compact(tree[sr]), "XessPixelScale(", "MotionExtent(", "LooksDisplayResolution(", "FfxState(", "Fsr2State",
              "call.displayMotion=!lowRes;", "width=uint32_t(depthDesc.Width)", "outputHeight=outputDesc.Height",
              "NVSDK_NGX_Parameter_DLSS_Render_Subrect_Dimensions_Width", "NVSDK_NGX_DLSS_Feature_Flags_MVJittered")
    tree.add("input-motion-scale", "SDK motion grid and pixel units", None,
             "Motion buffer size and scale depend on the SDK flags. The texture width test is a fallback for FSR calls without known flags.",
             {"apis": ["dx11", "dx12"], "pass": "upscale", "scope": "sdk-input"},
             [tree.field("motion_units", "algorithm", 91, "xess-ndc-to-pixels", policy, "void XessPixelScale(",
                         detail={"ndc_axis_factors": [0.5, -0.5], "extent": "motion grid", "pixel_mode": "preserve game scales"}),
              tree.field("motion_extent", "algorithm", 89, "fsr-display-or-render", policy, "Extent MotionExtent(",
                         detail={"api": "dx12", "fallback": "Only infer display scale if output exceeds render width and fits the motion texture width.",
                                 "clamp": "Constrain each axis to its known texture dimension."}),
              tree.field("sdk_dimensions", "algorithm", 89, "ngx-dimensions-and-fallbacks", sr, "call.displayMotion = !lowRes;",
                         detail={"api": "dx12", "input_priority": ["render subrect", "width and height", "depth resource"],
                                 "output_priority": ["output parameters", "output resource"],
                                 "motion": "Render grid for low resolution motion, otherwise output grid.",
                                 "flags": ["inverted depth", "low resolution motion", "HDR", "automatic exposure", "jittered motion"],
                                 "limitation": "Resource fallback alone cannot establish an active viewport."})])
    v1.expect(v1.compact(tree[fg]), "data->validity==XEFG_SWAPCHAIN_RV_ONLY_NOW&&list", "record.depthLater=image;",
              "record->depthLater.resource", "frameId==g.cameraFrame+1", "!reset&&g.cameraBefore.known&&ClipToPrevClip(",
              "D3D12_RESOURCE_STATE_COPY_SOURCE,found)", "D3D12_RESOURCE_STATE_COPY_DEST,D3D12_RESOURCE_STATE_NON_PIXEL_SHADER_RESOURCE")
    v1.expect(v1.compact(tree[policy]), "Multiply(inverse,beforeViewProjection,rows)", "doublec[11]")
    tree.add("sdk-transfer", "Resource state translation and FG tag lifetime", "dx12",
             "FFX and FSR2 use distinct state masks. For XeSS-FG, tag lifetime determines whether a copy is recorded immediately or at presentation.",
             {"pass": "sdk-transfer"},
             [tree.field("resource_state", "algorithm", 91, name, policy, "bool " + name + "(",
                         detail={"input_mask_to_d3d12": sdk_states(tree[policy], name), "unknown": "reject"})
              for name in ("FfxState", "Fsr2State")]
             + [tree.field("tag_lifetime", "algorithm", 89, "xefg-tag-or-present-copy", fg, "data->validity ==",
                           detail={"resources": ["depth", "motion", "hudless", "ui"],
                                   "immediate": "Only-now tag and usable graphics command list.",
                                   "copy": "Copy subresource zero, restore source state and leave the destination compute readable."}),
                tree.field("camera_history", "algorithm", 89, "consecutive-frame-pair", fg, "void TakeCamera(",
                           detail={"requires": ["known camera", "consecutive IDs", "no reset"],
                                   "transform": "Current inverse view-projection followed by previous view-projection.",
                                   "normalized_coefficients": 11})], sr)


def port_jitter(tree):
    policy, observer, host = "vulkan_observer_policy.h", "vulkan_observer.cpp", "live.cpp"
    v1.expect(v1.compact(tree[host]), "vulkan_observer::SetJitter(x!=0.0f||y!=0.0f)")
    v1.expect(v1.compact(tree[observer]), "JitterOf(step)", "ComparesDepth(", "CoversTarget(", "put[i].x+=offset.x;",
              "put[i].y+=offset.y;", "eDynamicViewportCount:eDynamicViewport", ".Mixed()")
    v1.expect(v1.compact(tree[policy]), "height<0.0f", "uint64_t(still)*4>moved", "JitterAt(step-1,kJitterSteps)")
    tree.add("port-viewport-jitter", "Vulkan dynamic viewport jitter", "vulkan",
             "The vendored observer applies stepped offsets only to eligible dynamic viewports during depth-tested draws. It tracks mixed offsets within the submitted work.",
             {"pass": "viewport-jitter", "lineage": DASH},
             [tree.field("jitter_schedule", "algorithm", 88, "dynamic-viewport-and-depth-comparison", observer, "void Drawing(",
                         detail=dict(controls(tree[policy], "JitterSteps"), exclude_compare=["always", "never"],
                                     coverage_tolerance_pixels=1, normalize_negative_height=True)),
              tree.field("jitter_validity", "algorithm", 88, "mixed-draw-counts", policy, "struct JitterUse",
                         detail={"mixed": ["different applied offsets", "unmoved draws exceed one quarter of moved draws"]})],
             host, "live_policy.h", "@" + HOST + "PROVENANCE.md")



def extract(src):
    require(src.project in (DASH, PORT), "unknown Scene Feed source")
    tree = Tree(src)
    facts = locked_facts(tree)
    composer(tree, facts)
    if tree.port:
        port_differences(tree, facts)
        port_jitter(tree)
    else:
        engines(tree, facts)
        fsr_records(tree)
        graphics(tree)
        vulkan(tree)
        unity(tree)
        sdk(tree)
        depth_and_learning(tree)
        fitted_motion(tree)
        camera_and_layers(tree)
        size_and_timing(tree)
        sdk_semantics(tree)
    require(len({row["id"] for row in tree.rows}) == len(tree.rows), "duplicate MFG identifiers")
    return tree.rows
