"""Existing production readers for reviewed facts that need no shader fingerprint.

A match here describes code coverage only. It never selects a resource, changes
confidence, or supplies a rule to the renderer.
"""
from __future__ import annotations

from community_mfg import DASH, PORT


# Match the evidence operation, never the title, engine name or game alone.
# Each group points to the consumer of the algorithm, including optional
# branches of the upstream composer that Nexus actually configures.
MFG = {
    ("compositor", "dx12", "compose-and-audit"): {
        ("motion", "private-compose"): "scene_composer_dx12.cpp submits the private Scene Feed composer with the current guide planes.",
        ("depth", "source-direction"): "SceneCapture preserves the source depth convention for composition.",
        ("history", "prior-luma"): "The private Composer retains luma history across consecutive compatible pictures.",
        ("motion", "image-audit"): "MotionAudits consumes AuditCS measurements for the candidate decoders.",
    },
    ("depth-continuity", None, "scene-depth"): {
        ("depth_selection", "rotating-targets"): "DepthTurns follows alternating targets in DX11 and the legacy scene graph.",
        ("depth_selection", "draw-count-hysteresis"): "DepthPicker selects scene depth using draw counts and target continuity.",
        ("depth_segments", "capture-before-clear"): "scene_depth_dx11.hpp uses SegmentCapture to select the busy segment before a clear.",
        ("depth_direction", "clear-extremes"): "DepthDirection::Cleared records forward or reversed depth from endpoint clears.",
        ("depth_validity", "flat-and-full-coverage"): "scene_composer_dx12.cpp updates DepthContents from sampled depth variation.",
        ("row_order", "image-steps-at-mirrored-depth-edges"): "Orientation and DecideFlip combine edge statistics with the measured velocity row order.",
        ("depth_history", "generator-depth-gap"): "GeneratorDepth::Update tracks short gaps, encoding changes and generator history.",
    },
    ("velocity-learning", None, "motion-validation"): {
        ("motion_validation", "warped-cost-and-win-share"): "LearnedMotion::Add feeds live warp costs to the upstream Audit.",
        ("motion_sparse", "moving-regions-without-dense-vectors"): "ReadMoverCosts passes sparse motion and camera costs to Audit::Add.",
        ("motion_monitor", "watch-loss-and-retry"): "MotionAudits schedules learning and loss checks for unconfirmed decoders.",
        ("motion_layout", "route-and-pass-continuity"): "ReadingLayout uses ReadingSignature for the producer route, pass, depth and grid.",
        ("motion_cache", "proven-transient-resource"): "MotionAudits::Select reuses compatible per-texture audits and keeps alternate pass layouts distinct.",
        ("motion_hint", "cross-run-screen-reading"): "LearnedReading checks the format and screen layout before proposing a saved decoder.",
    },
    ("camera-only", "dx12", "camera-motion"): {
        ("motion_reprojection", "clip-to-previous-clip"): "SceneCameraMotion computes previous minus current UV from the observed depth and camera transform.",
    },
    ("motion-fit", "dx12", "motion-fit"): {
        ("compute_groups", "threads-per-group"): "scene_composer_dx12.cpp uses the upstream DX12 composition kernels and dispatch geometry.",
        ("motion_grid", "fit-flow-judge-and-layer-grids"): "The imported Composer shares the fit, flow, judge and layer grids in compose_layout.hlsli.",
        ("motion_flow", "coarse-to-fine-picture-flow"): "Composer uses CoarseCS and FlowCS on picture-motion paths.",
        ("motion_fit", "iterative-rigid-solve"): "The picture solver dispatches FitCS and SolveCS before judging the fitted model.",
        ("motion_fit", "game-camera-bypass"): "SceneCapture supplies a trusted game camera to the GameCameraCS branch.",
        ("motion_acceptance", "photometric-agreement-and-veto"): "JudgeCS and DecideCS evaluate image support and retain the model veto history.",
        ("motion_layers", "two-elections-and-neighborhood-cost"): "The pictureLayers option reaches the composer's layer votes, tile costs and refinement passes.",
        ("motion_history", "persistent-image-detail"): "The carriedLight option reaches StayCS on supported picture frames.",
    },
    ("motion-local", "dx12", "moving-regions"): {
        ("compute_groups", "threads-per-group"): "The measuredMotion branch uses the upstream movers::Stage compute groups.",
        ("motion_refinement", "depth-aware-block-and-tile-estimation"): "scene_composer_dx12.cpp enables movers::Stage for eligible measured-motion frames.",
        ("motion_tiles", "working-grid"): "movers::Stage::Ensure sizes the working grid from luma dimensions.",
        ("motion_surfaces", "visibility-surface-and-fit-controls"): "The optional movers stage applies the surface and occlusion tests in movers.hlsl.",
    },
    ("camera-confidence", None, "camera-validation"): {
        ("camera_trust", "motion-and-picture-voting"): "CameraTrust::Add compares live camera support with vectors and picture evidence.",
        ("camera_lens", "turn-sample-estimate"): "scene_composer_dx12.cpp collects SampleLens observations before PickLens selects a lens.",
        ("camera_lens", "per-source-exponential-rest"): "LensTrust::Add and Usable track rejected lens sources separately.",
    },
    ("camera-scheduling", "dx11", "camera-discovery"): {
        ("camera_schedule", "learn-and-narrow-buffer-owners"): "CameraOwners11 uses the upstream CameraOwners policy to narrow VS buffer observation.",
    },
    ("ui-composition", "dx12", "ui-composition"): {
        ("ui_separation", "cleared-layer-draw-score"): "The DX11 and DX12 offscreen observers use layers::Apartness for separate UI targets.",
        ("ui_mask", "sparse-overlap-and-motion"): "The DX12 layers::Detector evaluates sparse overlay changes against moving scenery.",
        ("ui_difference", "relative-rgb-difference"): "layers::Detector::Record dispatches CompareCS on the candidate and presented image.",
        ("hudless", "replace-interface-with-pre-ui-pixels"): "The DX12 layer detector selects pre-UI pixels through CleanPS when comparison is needed.",
    },
    ("temporal-timing", None, "frame-timing"): {
        ("jitter_sequence", "centered-halton"): "The render planner uses JitterAt and JitterPhases with actual render and output widths.",
        ("frame_pace", "steady-presentation-window"): "scene_engine_runtime.cpp tracks PresentPace before changing a Unity camera.",
        ("scene_request", "unity-event-retry"): "The Unity engine driver uses PlanSceneEvent to schedule camera event requests.",
    },
    ("mip-bias", None, "texture-sampling"): {
        ("mip_bias", "log2-render-to-output-width"): "The render planner applies mip_bias::Decide and Settle on the delivered upscale path.",
        ("sampler_selection", "linear-repeating-mipmapped-materials"): "DX11 and DX12 sampler controls apply mip_bias::Classify before changing LOD bias.",
    },
    ("unity-urp", None, None): {
        ("motion", "request-motion-pass"): "The Unity driver requests URP motion through unity_screen. A live texture is still resolved separately.",
    },
    ("vk-attachments", "vulkan", "attachments"): {
        ("depth", "depth-attachment"): "vk_attachment_depth.hpp ranks observed depth attachments and tracks the selected subresource.",
        ("motion", "color-attachment"): "The Vulkan scene observer ranks compatible color attachments as raw velocity candidates.",
    },
    ("vk-camera", "vulkan", None): {
        ("camera", "bound-view"): "The Vulkan camera reader associates bound matrices with the observed depth pass.",
        ("history", "motion-agreement"): "The imported Vulkan camera reader compares camera reprojection with observed motion.",
    },
    ("fsr2-chain", "dx12", "fsr2"): {
        ("color", "exposure-input"): "BuiltUpscaler follows the exposure pass input into the embedded DX12 FSR2 chain.",
        ("motion", "scene-vectors"): "BuiltUpscaler tracks the scene vector input before accumulation.",
        ("depth", "scene-depth"): "BuiltUpscaler tracks the scene depth input before accumulation.",
        ("history", "accumulated-image"): "BuiltUpscaler matches the accumulated resource to the subsequent output pass.",
        ("jitter", "halton-and-ratio"): "fsr2_dx12::Decode calls ReadFsr2 with the observed render and output dimensions.",
        ("reset", "output-sequence-gap"): "fsr2_dx12::History::Advance tracks the frame index or associated output sequence.",
        ("sr", "fsr2"): "sr/scene_dx12.hpp consumes the matched embedded FSR2 chain for SR takeover.",
    },
    ("input-motion-scale", None, "upscale"): {
        ("motion_units", "xess-ndc-to-pixels"): "XeSS Scales converts NDC to signed half extents on the actual DX12 or Vulkan motion grid.",
    },
    ("sdk-transfer", "dx12", "sdk-transfer"): {
        ("resource_state", "FfxState"): "FFX ValidateOriginalGuides checks the upstream FfxState mapping for DX12 copies.",
        ("resource_state", "Fsr2State"): "FSR2 MapOriginalFrame decodes the SDK's separate Fsr2State masks.",
        ("camera_history", "consecutive-frame-pair"): "native_fg_input_dx12.hpp converts consecutive valid cameras through ClipToPrevClip.",
    },
}

PORT_FACTS = {
    "host-vulkan": {
        ("pass", "submission-order"): "The Vulkan scene observer and Bridge resolve recorded commands in queue submission order.",
        ("pass", "present"): "The Vulkan frontends end the observed frame at presentation.",
    },
    "port-viewport-jitter": {
        ("jitter_schedule", "dynamic-viewport-and-depth-comparison"): "vk_raster.hpp uses ComparesDepth and CoversTarget before shifting dynamic viewports.",
        ("jitter_validity", "mixed-draw-counts"): "The Vulkan scene paths carry JitterUse::Mixed into the captured frame.",
    },
}


GRAPH = {
    ("pass", "display-trace"): "The submitted scene graph traces the displayed resource back to the temporal pass.",
    ("history", "feedback-output"): "The temporal graph follows feedback from prior outputs to the current pass.",
    ("depth", "draw-weighted-depth"): "The scene graph associates the pass with the observed depth target and draw counts.",
    ("motion", "format-and-graph"): "The scene graph uses typed velocity candidates and temporal resource dependencies.",
    ("jitter", "periodic-pair"): "FindGameJitter and RefindGameJitter locate the periodic pair in pass constants.",
}
SDK = {
    ("dx11", "DLSS"): "Ngx11Evaluate reads the game's DLSS evaluation parameters in d3d11_bridge.hpp.",
    ("dx12", "DLSS"): "The DX12 NGX observer reads the game's DLSS evaluation parameters in dlssnr.hpp.",
    ("dx12", "XeSS"): "sr/xess_dx12.hpp maps game execution resources and constants in Execute.",
    ("dx12", "FFX"): "sr/ffx_dx12.hpp maps the FFX upscale dispatch and validates original DX12 guides.",
    ("dx12", "FSR2-FSR3"): "The FSR2 side of this shared layout is read by MapOriginalFrame and MapFrame on DX12.",
    ("vulkan", "FFX"): "The Vulkan FFX observer calls game_inputs::ReadFfxVk on the original dispatch.",
    ("vulkan", "FSR2"): "The Vulkan FSR2 observer calls game_inputs::ReadFsr2Vk on the original dispatch.",
    ("vulkan", "XeSS"): "The Vulkan XeSS observer calls game_inputs::ReadXessVk on the original execution.",
}
NGX = {"depth": "NGX.Depth", "motion": "NGX.MotionVectors", "color": "NGX.Color",
       "jitter": "NGX.Jitter_Offset", "reset": "NGX.Reset"}
XESS = {"depth": "depth", "motion": "velocity", "color": "color", "jitter": "jitterOffset",
        "reset": "resetHistory", "dimensions": "input-size"}
FSR = {"depth": "depth", "motion": "motionVectors", "color": "color", "jitter": "jitterOffset",
       "reset": "reset", "dimensions": "renderSize"}
FG = {
    "XeSS-FG": {
        ("depth", "XEFG_SWAPCHAIN_RES_DEPTH"): "The XeFG Tag callback captures the matching depth region.",
        ("motion", "XEFG_SWAPCHAIN_RES_MOTION_VECTOR"): "The XeFG Tag callback captures the matching velocity region.",
        ("hudless", "XEFG_SWAPCHAIN_RES_HUDLESS_COLOR"): "The XeFG Tag callback captures HUD-less color for the presentation ID.",
        ("ui", "XEFG_SWAPCHAIN_RES_UI"): "The XeFG Tag callback retains the supported premultiplied UI plane.",
        ("jitter", "jitterOffset"): "The XeFG Constants callback stores the game jitter for the matching presentation ID.",
        ("reset", "resetHistory"): "The XeFG Constants callback propagates the reset flag.",
        ("camera", "matrix-pair"): "CameraFromMatrices and ClipToPrevClip derive the XeFG camera transform from consecutive frames.",
    },
    "FFX": {
        ("depth", "prepare.depth"): "native_fg_ffx.hpp captures depth during the game's prepare dispatch.",
        ("motion", "prepare.motionVectors"): "native_fg_ffx.hpp captures velocity and its active grid during prepare.",
        ("jitter", "prepare.jitterOffset"): "native_fg_ffx.hpp retains the jitter from the game prepare dispatch.",
        ("hudless", "config.hudlessColor"): "native_fg_ffx.hpp captures configured HUD-less color at the display extent.",
        ("camera", "camera-axes"): "BindPrepareCamera reads optional FFX camera axes through CameraFromAxes.",
    },
}
FSR_OFFSETS = {
    20: {"render": 0, "display": 8, "jitter": 40, "motion_scale": 88},
    21: {"render": 0, "display": 16, "jitter": 64, "motion_scale": 72},
}


def _mfg(row, item):
    rid, api, match = row["id"], row["api"], row["match"]
    key = (item["field"], item["value"])
    detail = item.get("detail", {})
    if item["kind"] == "algorithm":
        if group := MFG.get((rid, api, match.get("pass"))):
            return group.get(key)
        if api in ("dx11", "dx12"):
            if rid == api + "-pass" and match.get("pass") == "temporal":
                return GRAPH.get(key)
            if rid == api + "-camera" and match.get("stage") == "vs" and key in {
                    ("camera", "draw-camera"), ("camera", "camera-selection")}:
                return ("SceneCameraHistory evaluates camera locations through SceneCameraAt." if api == "dx11"
                        else "The DX12 camera observer evaluates VS constants and retains the selected CameraLocation.")
            if rid == api + "-layers" and key in {("hudless", "pre-alpha-image"), ("layers", "single-target-sequence")}:
                return "The scene layer observer records the pre-overlay target and follows subsequent writes to that target."
            if rid == api + "-view" and match.get("pass") == "taa":
                if key == ("jitter", "ndc+-"):
                    return "ReadUnrealView converts the paired projection offsets to screen-pixel jitter."
                if api == "dx12" and key == ("dimensions", "unreal-view-region"):
                    return "The DX12 TAA Sampling reader locates the active UnrealViewRegion."
                if (api == "dx11" and key == ("camera", "clip-to-prev")
                        and detail.get("byte_offset") == -64 and detail.get("relative_to") == "temporal-jitter-row"):
                    return "SceneCameraHistory uses the ReadUnrealView transform next to the temporal jitter row."
    if (rid == "vk-camera" and api == "vulkan" and key == ("reset", "frame-reset")
            and detail.get("scope") == "tagged-upscale-call"):
        return "PrepareOriginalGuides passes the tagged upscale reset to camera_vk::Called for depth-based camera recovery."
    if (rid == "dunia-temporal" and api == "dx11" and match.get("stage") == "ps"
            and item["kind"] == "binding" and match.get("pass") == "temporal"):
        slot = {"motion": (0, "current_motion"), "history": (1, "prior_motion"), "color": (2, "picture")}.get(key[0])
        if (slot and item.get("method") == "shader.srv" and key[1] == "srv"
                and item.get("words") == [slot[0]] and detail.get("role") == slot[1]):
            return "TemporalPartner and ReadMotionProfile match the Dunia PS t0/t1 vector pair against the t2 scene image."
    if rid in ("fsr2-20", "fsr2-21") and api == "dx12" and match.get("pass") == "fsr2":
        group = detail.get("group")
        layout = match.get("layout")
        role = {"render": ("dimensions", "uint2"), "display": ("dimensions", "uint2"),
                "motion_scale": ("motion", "uv-scale"), "jitter": ("jitter", "pixels++")}.get(group)
        if (role == key and layout in FSR_OFFSETS and rid == f"fsr2-{layout}" and detail.get("reference") == "matched-constants"
                and detail.get("byte_offset") == FSR_OFFSETS[layout][group]):
            return "fsr2_dx12::Decode reads the matched FSR2 constant layout through ReadFsr2 and ConstantSites."
    interface = match.get("interface")
    if (api == "dx12" and match.get("pass") == "fg"
            and (rid, interface) in {("input-dx12-ffx-fg", "FFX"), ("input-dx12-xefg", "XeSS-FG")}):
        return FG.get(interface, {}).get(key)
    if (match.get("pass") == "upscale" and item["kind"] == "binding"
            and detail.get("scope") == "call-parameter" and detail.get("interface") == interface):
        roles = NGX if interface == "DLSS" else XESS if interface == "XeSS" else FSR
        if roles.get(key[0]) == key[1]:
            return SDK.get((api, interface))
    return None



UNITY_BRIDGE = "cdozdil/UnityUpscalerBridge"
WOTR = "Malla-h/WotRUpscaler"
SIRIS = "laurensanp/siris"


def native_sr_path(project, row, field):
    """Explain an upstream SR call separately from evidence of a live Nexus capture."""
    api, match = row.get("api"), row.get("match", {})
    if field.get("kind") != "binding" or match.get("protocol") != "ngx":
        return None
    signature = (project, row["id"], field.get("path"), match.get("pass"))
    if signature == (UNITY_BRIDGE, "ngx-" + str(api), "ngx.cpp", "ngx"):
        source = "Unity passes an NGX SR parameter set on the selected command context."
    elif api == "dx11" and signature == (WOTR, "wotr-dlss", "native/WotRUpscaler.cpp", "dlss"):
        source = "The Unity render event populates NGX D3D11 DLSS evaluation parameters."
    elif api == "vulkan" and signature == (SIRIS, "siris-sr", "dlss-bridge/src/bridge.cpp", "dlss"):
        source = "Siris submits Vulkan NGX SR parameters after unpacking the JNI descriptors."
    else:
        return None
    reader = {
        "dx11": "d3d11_bridge.hpp Ngx11Evaluate",
        "dx12": "dlssnr.hpp ObserveGameSrEvaluation",
        "vulkan": "temporal/vk_present_native.hpp RecordNativePresentGuides",
    }.get(api)
    if reader:
        return f"{source} Nexus observes tracked calls via {reader}. Live capture and downstream use are unverified."


def binding_gap(project, row, field):
    """Describe the unresolved access boundary. A private slot is local to the producing pass."""
    if field.get("kind") != "binding" or field.get("method"):
        return None
    detail = field.get("detail", {})
    kind = detail.get("binding")
    if row.get("engine") == "Unity":
        if kind == "managed-field":
            if detail.get("fallback"):
                return "Unity fallback member depends on the active layout"
            if detail.get("optional"):
                return "Optional Unity member may be absent in this version"
            return "Unity member needs the active managed layout"
        if kind == "global-texture":
            return "Unity global texture name needs live resolution"
        if kind == "unity-property":
            return "Unity property ID needs its material or command context"

    stage = row.get("match", {}).get("pass")
    path = field.get("path", "")
    value = field["value"]
    if project == UNITY_BRIDGE:
        if path.endswith(".hlsl"):
            return "Bridge-owned shader layout"
        if stage == "slices":
            return "Per-eye bridge staging needs the active slice"
        if stage == "vulkan-access":
            return "Unity Vulkan view array before NGX submission"
        if stage == "hudless":
            return "Optional Opti HUD-less extension"
        if stage == "hdrp-tnd":
            return "HDRP execution context layout"
        if stage == "instance-motion":
            return "Per-instance transform buffer"
        if stage == "ppv2":
            return "PPv2 capture depends on the temporal draw boundary"
        if stage in {"urp-14-16", "urp-17-compat", "hdrp-dlss", "hdrp-fsr2", "hdrp-stp"} and field["field"] == "pass":
            return "Engine pass callback without shader identity"
        if value == "_CameraDepthTexture":
            return "Unity global texture name needs live resolution"
        if value in {"taaPersistentData", "m_Source"}:
            return "Unity member needs the active managed layout"
        if stage in {"builtin-forced", "ppv1", "urp-14-16", "urp-17-compat", "urp-compat-upscale",
                     "kuro-deferred", "kuro-force", "kuro-taa", "scs"}:
            return "Unity pass argument or transient render target"
    if project == WOTR:
        if stage in {"camera-motion", "object-motion"}:
            return "Plugin compute layout after the game pass"
        if stage == "physics-motion":
            return "Previous simulation buffers require frame and count continuity"
        if stage == "character-mask":
            return "Character stencil requires the matching raster pass"
        if stage in {"grass-motion", "markers", "outline", "preview", "after-post"}:
            return "Owlcat managed pass or camera target"
    if project == SIRIS:
        if stage == "dlss-g" and "float_index" in detail:
            return "Siris JNI camera array uses private float indices"
        if stage == "dlss-g" and "image_index" in detail:
            return "Vulkan DLSS-G image inputs require a separate FG observer"
        if stage == "motion" and ("attachment" in detail or "byte_offsets" in detail):
            return "Siris private reprojection attachments and uniform block"
        if stage in {"world", "ui", "motion"}:
            return "Fabric world or GUI render callback"
    return None


def equivalent(project, row, field):
    """Return a scoped Nexus equivalent, leaving unsupported behavior unclassified."""
    if field["kind"] not in ("algorithm", "binding"):
        return None
    key = (field["field"], field["value"])
    if project == DASH:
        return _mfg(row, field)
    api, match = row.get("api"), row["match"]
    if field["kind"] == "binding":
        if api != "dx11" or match.get("stage") != "ps":
            return None
        if (project == "eonflux7/catalyst-clarity" and row["id"] == "catalyst-taa" and match.get("pass") == "taa"
                and match.get("hdr_rtv") == 1 and match.get("hdr_srv") == 3 and match.get("hdr_formats") == [10, 26]):
            # The Frostbite temporal graph retains candidate roles from a
            # full feedback/mask layout. No executable shader identity.
            slots = {"motion": 1, "history": 4, "color": 3, "depth": 0}
            if ((key[0] in slots and key[1] == "srv" and field.get("method") == "shader.srv"
                 and field.get("words") == [slots[key[0]]])
                    or (key == ("pass", "rtv") and field.get("method") == "shader.output" and field.get("words") == [1])):
                return "DX11 Tracker::Record uses the Frostbite HDR, mask and feedback layout for temporal candidates. Depth and motion remain independent."
        if (project == "MasterBerkay/styx2-upscaler" and row["id"] == "styx2-final"
                and match.get("pass") == "final-upscale" and match.get("target") == "backbuffer"
                and key == ("hudless", "srv") and field.get("method") == "shader.srv" and field.get("words") == [0]):
            return "PictureRead and LastDraw can retain an unambiguous final picture for redraw. Source selection remains dynamic."
        return None
    if project == PORT:
        if api == "dx12" and row["id"] == "host-dx12" and key == ("pass", "compute-alias-exception"):
            return "BuiltUpscaler::Alias ignores a barrier with both resources unnamed, including on compute lists."
        if api == "vulkan":
            return PORT_FACTS.get(row["id"], {}).get(key)
        return None

    detail = field.get("detail", {})
    if (project == WOTR and api == "dx11" and row["id"] in {"wotr-pre-post", "wotr-after-post"}
            and key == ("jitter", "centered-halton-2-3") and field.get("path") == "managed/Jitter.cs"
            and detail.get("bases") == [2, 3] and detail.get("center") == 0.5
            and detail.get("phase_driver") == "squared-output-to-render-width-ratio"
            and detail.get("phase_factor") == 8 and detail.get("phase_range") == [8, 96]
            and detail.get("rounding") == "ceil" and detail.get("index") == "advance-modulo-then-one-based"):
        return ("scene_render_policy.hpp Planner::Next uses live_policy::JitterPhases and JitterAt for the same "
                "phase count and centered sequence. The camera schedule and starting index remain independent.")
    if project == UNITY_BRIDGE and api in ("dx11", "dx12", "vulkan"):
        if (key == ("motion", "negative-render-extent-on-both-axes")
                and detail.get("input_units") == "uv" and detail.get("scale_signs") == [-1, -1]):
            return "MotionProfile supports inverse UV through DecodeOf once the current Unity texture and grid are known."
    if project == "Filoppi/Luma-Framework" and api == "dx11":
        if (key == ("motion", "ue-packed-velocity") and detail.get("channels") == "xy"
                and detail.get("bias_fraction") == [32767, 65535] and detail.get("divisor") == 0.2495
                and detail.get("extent_scale") == [-0.5, 0.5] and detail.get("validity") == "positive x"):
            return "The DX11 Unreal decoder uses the packed XY bias and zero marker. SceneCameraMotion can fill unwritten pixels."
        if row["match"].get("consumer") == "dlss" and key in {
                ("color", "sr-dispatch-color"), ("motion", "sr-dispatch-motion"), ("depth", "sr-dispatch-depth"),
                ("jitter", "sr-dispatch-jitter"), ("reset", "sr-dispatch-reset")}:
            return "sr/runtime_dx11.hpp supplies this DLSS evaluation input from the mapped frame."
    if (project.partition("/")[0] == "GreatDanish1026" and api in ("dx11", "dx12")
            and row.get("engine") == "Unreal Engine"
            and key == ("motion", "UE object velocity with camera reprojection for unwritten pixels")
            and detail.get("channels") == "xy" and detail.get("bias") == "32767/65535"
            and detail.get("divisor") == 0.2495 and detail.get("input") == "current-minus-previous-ndc"
            and detail.get("matrix") == "row-vector-clip-to-prev" and detail.get("scale") == [-0.5, 0.5]
            and detail.get("output") == "previous-minus-current-pixels"
            and detail.get("post_decode") in ("linear", "signed-square-half")):
        return "DecodeOf supports this Unreal XY curve. The scene audit can reproject missing vectors with the matching depth and camera."
    return None
