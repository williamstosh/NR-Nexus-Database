"""Source-only rendering observations for the remaining GreatDanish1026 projects.

Keep selectable requests, submitted work and derived measurements separate. None of
these methods grants a live shader binding or certifies a game or GPU result.
"""
from __future__ import annotations

import re

from community_danish import MAIN, PROBE, Reader, slug

VERSION = 1
TWEAKS = {"DoubleExposureTweaks", "LostRecordsTweaks", "NobodyTweaks",
          "RemnantTweaks", "ReunionTweaks", "StrayTweaks"}
PROJECTS = frozenset("GreatDanish1026/" + name for name in TWEAKS | {
    "DarkPicturesFX", "DarkPicturesRayTracing", "StillWakesTheTweaks",
    "SessionScope", "Game-Manager", "ShaderDeck", "TSC2NoReload",
})


def _number(value):
    return float(value) if "." in value else int(value)


def _settings(r):
    """Read actual per-option assignments, excluding explanatory strings, dumps and prefixes."""
    code = r.read(MAIN)
    table = r.find(MAIN, r"(?s)std::vector<Option>\s+g_options\s*=\s*\{(.*?)\n\};")
    option = re.compile(r'^[ \t]*\{(?:"[^"\n]+"|\w+),\s*"[^"]+",\s*"(\w+)",', re.M)
    pair = r'\{\s*L"([\w.]+)",\s*L"(-?[\d.]+)"\s*\}'
    choice = re.compile(r'\{"[^"\n]*",\s*(-?\d+),\s*\{((?:\s*' + pair + r'\s*,?)+)\}\s*\}')
    options = list(option.finditer(code, *table.span(1)))
    found = 0
    for n, head in enumerate(options):
        stop = options[n + 1].start() if n + 1 < len(options) else table.end(1)
        settings = []
        for match in choice.finditer(code, head.end(), stop):
            requests = {k: _number(v) for k, v in re.findall(pair, match[2])}
            settings.append({"choice": int(match[1]), "requests": requests, "line": r.line(MAIN, match)})
            found += len(requests)
        if not settings:
            continue
        names = {k for entry in settings for k in entry["requests"]}
        role = "render-settings"
        for prefix, name in (("r.TSR.", "format-policy"), ("r.HDR.", "transfer"),
                             ("r.RayTracing", "ray-tracing"), ("r.Lumen", "lighting"),
                             ("r.Shadow", "shadows"), ("r.Tonemapper.", "post-processing")):
            if any(k.startswith(prefix) for k in names):
                role = name
                break
        yield r.field(role, MAIN, head, head[1], "hint", 85, detail={"choices": settings})
    if not found or found != len(re.findall(pair, table[1])):
        raise ValueError(f"{r.repo}: review changed option assignments")


def _timing(r):
    focus = r.find(MAIN, r"if \(!ms \|\| !focused \|\| ms > (\d+)\)")
    timing = r.find(MAIN, r"settleMs = (\d+), sampleMs = (\d+)")
    single = r.find(MAIN, r"if \(perOption\) g_measure.settleMs = (\d+), g_measure.sampleMs = (\d+)")
    r.find(MAIN, r"QueryPerformanceCounter\(&t\)")
    r.find(MAIN, r"g_measure.perOption \? \(r.front\(\) \+ r.back\(\)\) / 2")
    yield r.field("frame_timing", MAIN, focus, "focused-present-interval",
                  detail={"clock": "QPC", "exclude_zero": True, "max_ms": int(focus[1]), "gpu_duration": False})
    yield r.field("frame_timing", MAIN, single, "settle-then-average-present-intervals",
                  detail={"order": ["settle_ms", "sample_ms"], "preset": list(map(int, timing.groups())),
                          "per_option": list(map(int, single.groups())),
                          "per_option_baseline": "mean of game settings before and after the sweep"})
    r.find(MAIN, r"\+\+g_asBuilds")
    r.find(MAIN, r"\+\+g_rayDispatches")
    interval = r.find(MAIN, r"(?s)void RayTracingOnPresent\(\).*?now - last < (\d+).*?as - prevAs.*?rays - prevRays")
    yield r.field("ray-tracing", MAIN, interval, "command-count-deltas-at-present",
                  detail={"min_interval_ms": int(interval[1]), "events": ["AS build", "DispatchRays"],
                          "scope": "API calls, no completion or elapsed GPU time"})


def _hdr(r, enabled):
    wait = r.find(MAIN, r"g_hdrOurs \|\| now < g_hdrSince \+ (\d+)")
    formats = r.find(MAIN, r"f != format::(\w+) && f != format::(\w+)")
    target = r.find(MAIN, r"g_hdrOurs = SetSwapchainColorSpace\(sc, DXGI_COLOR_SPACE_(\w+)\)")
    restore = r.find(MAIN, r"const bool ok = SetSwapchainColorSpace\(sc, DXGI_COLOR_SPACE_(\w+)\)")
    r.find(MAIN, r"DXGI_SWAP_CHAIN_COLOR_SPACE_SUPPORT_FLAG_PRESENT")
    if not enabled:
        # Stray retains a Present callback, but removed the option that could reach this branch.
        r.find(MAIN, r'FindOption\("Hdr"\)')
        return r.field("transfer", MAIN, r"// No HDR option", "dormant-swapchain-hdr-fallback", "hint", 80,
                       detail={"active_option": False, "callback_line": r.line(MAIN, wait)})
    output = r.find(MAIN, r'm\[L"r.HDR.Display.OutputDevice"\] = L"(\d+)"')
    return r.field("transfer", MAIN, wait, "present-hdr10-fallback",
                   detail={"wait_ms": int(wait[1]), "skip_existing_hdr10": True, "requires_present_support": True,
                           "engine_output_device": int(output[1]), "formats": list(formats.groups()),
                           "request": target[1], "restore_if_owned": restore[1]})


def _tweaks(r):
    fields = [*_settings(r), *_timing(r)]
    if "void HdrOnPresent(" in r.read(MAIN):
        fields.append(_hdr(r, any(f["value"] == "Hdr" for f in fields)))
    if "void HwRtGuardOnPresent(" in r.read(MAIN):
        guard = r.find(MAIN, r"(?s)void HwRtGuardOnPresent\(\).*?!g_asPerSec.*?now - since < (\d+)")
        fields.append(r.field("ray-tracing", MAIN, guard, "persist-hardware-rt-after-build-activity",
                              detail={"min_ms": int(guard[1]), "reset": "no acceleration structure builds"}))
    return [r.entry("controls-" + r.game[0], None,
                    "Per-choice engine requests and Present observations. Actual resource contents and GPU cost are unknown.",
                    {"timing": "present", "settings": "selectable requests"}, fields, MAIN, "README.md", game=r.game)]


def _rt_requests(table):
    requests = {}
    for choice in re.finditer(r'(?s)^    \{"([^"]+)",\s*"[^"]*",\s*(\{.*?\})\},', table, re.M):
        values = re.findall(r'\{L"([\w.]+)", (-?[\d.]+)\}', choice[2])
        requests[choice[1]] = {k: _number(v) for k, v in values}
    if not requests or sum(map(len, requests.values())) != table.count('{L"'):
        raise ValueError("Review changed ray tracing presets")
    return requests


def _anthology(r):
    rt = r.repo == "DarkPicturesRayTracing"
    path = PROBE if rt else "src/fx.cpp"
    if rt:
        table = r.find(path, r"(?s)const Preset kPresets\[\] = \{(.*?)\n\};")
        requests = _rt_requests(table[1])
        r.find(path, r"\(std::min\)\(s.max, GameValue\(s\)")
        r.find(path, r"g_boundRt\[cmd\] = pipe.handle")
        r.find(path, r"s.width = width;\s*s.height = height;")
        r.find(path, r"g_capture = kCaptureRecording;")
        r.find(path, r"StepCapture\(\);")
        tool = "tools/patch_tmax.py"
        amount = r.find(tool, r"fmul fast float \{tmax\}, ([\de.+-]+)")
        r.find(tool, r'if "sqrt" in kinds and kinds <= \{"sqrt", "tiny"\}')
        fields = [
            r.field("ray-tracing", path, table, "reflection-resolution-history-and-ao", "hint", 85,
                    detail={"requests": requests, "negative": "multiply the original by the magnitude, capped at the setting maximum"}),
            r.field("ray-dispatch", path, r"g_dispatches\[g_boundRt\[cmd\]\]", "per-pipeline-dispatch-capture",
                    detail={"window": "one frame between Presents after arming", "identity": "last RT pipeline per command list",
                            "observations": ["count", "last dispatch width", "last dispatch height"]}),
            r.field("shadows", tool, amount, "optional-light-end-distance-bias",
                    detail={"applies_to": "light-distance rays", "operation": "subtract bias from maximum ray distance",
                            "minimum_fraction": float(amount[1]), "offline": True}),
        ]
        reason = "D3D12 ray dispatch extents describe individual effects. The optional shadow adjustment is offline."
    else:
        table = r.find(path, r"(?s)Effect g_effects\[\] = \{(.*?)\n\};")
        settings = {key: int(off) for key, off in re.findall(r'\{L"([\w.]+)"[^}]*?,\s*(-?\d+)\}', table[1])}
        if not settings or len(settings) != table[1].count('{L"'):
            raise ValueError("Review changed post-processing controls")
        r.find(path, r"e.data\[0\] = e.data\[1\] = e.off")
        r.find(path, r"e.data\[0\] = e.data\[1\] = e.gameValue")
        fields = [r.field("post-processing", path, r"void OnReshadePresent", "override-and-restore-engine-effects",
                          detail={"off_requests": settings, "timing": "ReShade Present",
                                  "restore": "last observed game value before forcing", "table_line": r.line(path, table)})]
        reason = "Per-effect controls depend on the variables exposed by the game. Extra game post-processing can remain."
    for title in ("House of Ashes", "The Devil in Me", "Man of Medan", "Little Hope"):
        if title not in r.read("README.md") and title not in r.read(path):
            continue
        specific = list(fields)
        if not rt and title == "The Devil in Me":
            specific.append(r.field("post-processing", "README.md", r"shafts, which that game doesn't expose",
                                    "light-shafts-unavailable", "hint", 75))
        yield r.entry("controls-" + slug(title), "dx12" if rt else None, reason, {"timing": "present"},
                      specific, path, "README.md", game=(slug(title), title))


def _lut(r):
    host, shader = "src/hdr.cpp", "src/shaders/lutbuilder.hlsl"
    program = r.find(host, r"kGameLutHash = 0x([\da-fA-F]+)")
    settings = r.find(host, r"kSettingsRegister = (\d+), kSettingsSpace = (\d+), kSettingsDwords = (\d+)")
    r.find(host, r"Crc32c\(sd->code, sd->code_size\) != kGameLutHash")
    r.find(host, r"if \(!IsExtended\(layout.handle\)\)")
    layout = r.find(host, r"(?s)bool IsLutShaped\(.*?\n\}")
    ranges = re.findall(r"IsSingleRange\(params\[(\d+)\], descriptor_type::(\w+), (\d+), (\d+), (\d+)\)", layout[0])
    sampler = r.find(host, r"r->type == descriptor_type::sampler && r->dx_register_space == (\d+)")
    output = r.find(shader, r"RWTexture3D<float4> RWOutputTexture : register\(u(\d+)\)")
    size = r.find(shader, r"#define THREADGROUP_SIZE (\d+)")
    r.find(shader, r"numthreads\(THREADGROUP_SIZE, THREADGROUP_SIZE, THREADGROUP_SIZE\)")
    r.find(shader, r"RWOutputTexture\[DispatchThreadId\] = CombineLUTsCommon")
    r.find(shader, r"SwtdMagic == [\d.]+ && SwtdEnable > 0.5")
    r.find(shader, r"LinearToST2084\(max\(0, mul\(kRec709To2020, Nits709\)\)\)")
    r.find(shader, r"if \(MaxC > PeakRatio\) Color \*= PeakRatio / MaxC")
    r.find(shader, r"return Knee \+ Range .*exp\(")
    defaults = r.find(host, r"(?s)struct HdrSettings \{(.*?)\n\};")
    values = {key: float(v) for key, v in re.findall(r"float (\w+) = ([\d.]+)f", defaults[1])}
    fields = [
        r.field("transfer", host, defaults, "initial-lut-settings", "hint", 85,
                detail={"defaults": values, "peak_zero": "game brightness"}),
        r.field("lut", host, layout, "match-lut-layout-and-original-compute-shader",
                detail={"crc32c": program[1].lower(), "range_order": ["parameter", "type", "register", "space", "count"],
                        "ranges": [[int(i), kind, int(reg), int(space), int(count)] for i, kind, reg, space, count in ranges],
                        "sampler_space": int(sampler[1])}),
        r.field("dispatch", host, r"cmd->push_constants\(shader_stage::compute", "per-dispatch-hdr-settings",
                detail={"register": int(settings[1]), "space": int(settings[2]), "dwords": int(settings[3]),
                        "layout": "LUT pipeline or extended compute layout from descriptor bindings"}),
        r.field("lut", shader, output, "three-dimensional-color-grading-table",
                detail={"replacement_uav": int(output[1]), "threads": [int(size[1])] * 3}),
        r.field("transfer", shader, r"float YExtended = RollOff", "extend-graded-highlight-luminance",
                detail={"anchor": "film curve at 18 percent grey", "curve": "exponential knee toward peak over paper white",
                        "chroma": "optional graded highlight blend", "cap": "uniform rescale at maximum channel"}),
        r.field("transfer", shader, r"float3 Nits709 = SwtdHdr", "rec709-nits-to-rec2020-pq",
                detail={"conditions": ["settings marker", "enabled", "ACES 1000 or 2000 nit ST2084 output"]}),
        r.field("ray-tracing", host, r"g_asBuilds.fetch_add", "acceleration-structure-build-count"),
        r.field("ray-tracing", host, r"g_rayDispatches.fetch_add", "ray-dispatch-count"),
    ]
    return r.entry("controls-" + r.game[0], "dx12",
                   "The replacement computes a grading volume. Its UAV is a LUT and supplies no scene image.",
                   {"pass": "combine-luts", "stage": "cs"}, fields, host, shader, "README.md", game=r.game)


def _session(r):
    stats = "src-tauri/src/framestats.rs"
    ratio = r.find(stats, r"TWIN_CHAIN_SHARE: f64 = ([\d.]+)")
    gap = r.find(stats, r"OFF_SCREEN_GAP_MS: f64 = ([\d.]+)")
    short = r.find(stats, r"HANDOVER_MS: f64 = ([\d.]+)")
    busy = r.find(stats, r"cpu_busy_ms.is_none_or\(\|c\| c < ([\d.]+)")
    guard = r.find(stats, r"real_p50 < ([\d.]+) \|\| real_p50 < quick_max \* ([\d.]+)")
    share = r.find(stats, r"n_quick \* (\d+) < main.len\(\)")
    run = r.find(stats, r"if run > (\d+)")
    yield r.entry("swapchain-pacing", None, "Derived presentation statistics. Inferred generated frames are heuristic.",
                  {"source": "PresentMon"}, [
        r.field("frame_timing", stats, r"fn main_chain", "prefer-displayed-frames-in-near-busiest-chain",
                detail={"group": ["pid", "swapchain"], "within_same_pid": True, "min_present_share": float(ratio[1])}),
        r.field("frame_timing", stats, r"shown.len\(\) \* 2 >= main.len", "display-intervals-when-half-have-timing",
                detail={"otherwise": "present intervals", "offscreen_gap_ms": float(gap[1]),
                        "gap_fallback": "shorter present interval below the same threshold"}),
        r.field("frame_generation", stats, r'frame_type.is_some_and\(\|t\| t != "Application" && t != "NotSet"',
                "classify-explicit-frame-types-first"),
        r.field("frame_generation", stats, guard, "infer-interleaved-short-presents-only-without-explicit-generated-frames",
                detail={"under_ms": float(short[1]), "cpu_busy_absent_or_under_ms": float(busy[1]),
                        "min_share": 1 / int(share[1]), "max_consecutive": int(run[1]), "exclude_all_short": True,
                        "min_other_median_ms": float(guard[1]), "min_ratio_to_longest_short": float(guard[2])}),
    ], engine=None)
    host, overlay = "overlay-hook/src/overlay.cpp", "overlay-hook/src/hdr.cpp"
    r.find(host, r"cs == -1 && display_hdr && .*DXGI_FORMAT_R10G10B10A2_UNORM")
    r.find(host, r"cs == -1 && .*DXGI_FORMAT_R16G16B16A16_FLOAT")
    yield r.entry("overlay-dxgi", None, "DXGI overlay encoding concerns UI pixels only.",
                  {"surface": "DXGI swap chain"}, [
        r.field("transfer", host, r"void ChooseOutput", "prefer-swapchain-colorspace-before-format-heuristics",
                detail={"unknown_space": {"fp16": "scRGB", "10_bit_on_hdr_output": "HDR10"},
                        "white": "output SDR white or 80 nits on SDR display, subject to override"}),
        _overlay(r, overlay),
    ], engine=None)
    layer = "linux-layer/src/layer.cpp"
    r.find(layer, r"clock_gettime\(CLOCK_MONOTONIC")
    r.find(layer, r"f.present_ns = t")
    r.find(layer, r"changed.pWaitSemaphores = &wait")
    yield r.entry("overlay-vulkan", "vulkan", "The Linux layer timestamps queue presents before drawing its own overlay.",
                  {"platform": "linux", "timing": "vkQueuePresentKHR"}, [
        r.field("frame_timing", layer, r"on_present\(id\)", "first-swapchain-monotonic-timestamps",
                detail={"units": "ns", "transport": "shared memory ring", "scope": "before downstream present"}),
        r.field("ui", layer, r"ss::renderer_draw\(", "wait-for-overlay-semaphore-if-drawn"),
        _overlay(r, "linux-layer/src/overlay.frag"),
    ], engine=None)


def _overlay(r, path):
    white = r.find(path, r"SrgbToLinear\(c.rgb\) \* \(WHITE / ([\d.]+)")
    r.find(path, r"c.rgb = Pq\(.*to2020")
    return r.field("transfer", path, white, "linearize-srgb-overlay-before-scRGB-or-PQ",
                   detail={"scRGB_reference_nits": float(white[1]), "HDR10": "BT.709 to BT.2020 then PQ",
                           "applies_to": "overlay RGB only"})


def _performance(r):
    path = "src-tauri/src/performance_capture.rs"
    columns = r.find(path, r"(?s)let frame_candidates = \[(.*?)\];")
    upper = r.find(path, r"frame_time > ([\d.]+)")
    minimum = r.find(path, r"if rows.len\(\) < (\d+)")
    r.find(path, r"max_by_key\(Vec::len\)")
    windows = r.field("frame_timing", path, columns, "longest-valid-presentmon-stream",
                      detail={"column_preference": re.findall(r'"(\w+)"', columns[1]),
                              "group": ["ProcessID", "SwapChainAddress"], "positive_ms_up_to": float(upper[1]),
                              "min_samples": int(minimum[1])})
    fallback = r.find(path, r"(?s)let frame_time = numeric_at\(&values, frame_time_index\).*?<= ([\d_]+\.0).*?"
                            r"fps_index\).*?<= ([\d_]+\.0).*?1000.0 / fps")
    linux = r.field("frame_timing", path, fallback, "mangohud-frame-time-or-reciprocal-fps",
                    detail={"max_ms": float(fallback[1]), "max_fps": float(fallback[2])})
    spike = r.find(path, r"let spike_threshold_ms = \(median_frame_time_ms \* ([\d.]+)\).max\(([\d.]+)\)")
    r.find(path, r"let one_percent_low_fps = 1000.0 / worst_average")
    stats = r.field("frame_statistics", path, spike, "tail-and-spike-statistics",
                    detail={"one_percent_low": "reciprocal of the mean of the slowest one percent of frame times",
                            "spike_above": {"median_multiple": float(spike[1]), "floor_ms": float(spike[2])}})
    return r.entry("capture-statistics", None, "Offline frame timing analysis without a scene resource.",
                   {"providers": ["PresentMon", "MangoHud"]}, [windows, linux, stats], engine=None)


def _display(r):
    path, api = "src/shaderdeck/hdr.py", "src/shaderdeck/api_detection.py"
    peak = r.find(path, r"nits = round\((\d+) \* 2 \*\* \(code / (\d+)\)\)")
    limit = r.find(path, r"MIN_NITS, MAX_NITS = (\d+), (\d+)")
    spellings = r.find(path, r"SPELLINGS = \((.+)\)")
    key = r.find(path, r'LUMA_KEY = "(\w+)"')
    r.find(path, r"if connector in overrides:")
    r.find(path, r"return max\(found\) if found else None")
    scores = r.find(api, r"if score < (\d+) or \(runner_up and score < runner_up \* ([\d.]+)\)")
    return r.entry("display-and-api", None, "Display and renderer hints support configuration, without live frame access.",
                   {"timing": "configuration"}, [
        r.field("display_peak", path, peak, "decode-cta-hdr-desired-content-maximum",
                detail={"base_nits": int(peak[1]), "codes_per_doubling": int(peak[2]), "round": "nearest"}),
        r.field("display_peak", path, r"if connector in overrides:", "prefer-kwin-over-edid-per-connector",
                detail={"aggregate": "highest available value across connected displays"}),
        r.field("transfer", path, r"def set_preset_nits", "hdr-configuration-keys", "hint", 84,
                detail={"renodx": re.findall(r'"(\w+)"', spellings[1]), "luma": key[1],
                        "clamp_nits": list(map(int, limit.groups()))}),
        r.field("graphics_api", api, scores, "weighted-static-renderer-signals", "hint", 78,
                detail={"minimum_score": int(scores[1]), "min_ratio_to_runner_up": float(scores[2]),
                        "dxgi": "requires version-specific evidence"}),
    ], engine=None)


def extract(src):
    if src.project not in PROJECTS:
        raise ValueError("Unexpected rendering research project")
    r = Reader(src)
    if r.repo in TWEAKS:
        return _tweaks(r)
    if r.repo in {"DarkPicturesFX", "DarkPicturesRayTracing"}:
        return list(_anthology(r))
    if r.repo == "StillWakesTheTweaks":
        return [_lut(r)]
    if r.repo == "SessionScope":
        return list(_session(r))
    if r.repo == "Game-Manager":
        return [_performance(r)]
    if r.repo == "ShaderDeck":
        return [_display(r)]
    r.find("README.md", r"ammo reserve")
    return [r.entry("not-applicable", None, "The gameplay change affects ammunition and does not read the renderer.",
                    {}, [], MAIN, "README.md", engine=None)]
