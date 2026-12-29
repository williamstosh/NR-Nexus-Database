"""Offline, evidence-linked research notes. Runtime classifications belong to the caller."""

from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
import json
import re
from urllib.parse import quote

Item = tuple[str, dict, dict, dict]
STATES = ("direct", "native", "existing", "learning", "algorithm", "unmapped", "hint", "blocked")
OPEN = ("unmapped", "algorithm", "learning")

# Order by what a same-input comparison can settle, independently of repository size.
# Select on recorded semantics, never on title, popularity or the research score.
PROBES = (
    ("depth", "Reconstruct the view-space position along the interpolated ray",
     "Match the sampled depth to the same draw’s view ray and projection. Compare against its device depth before using the sampling extent as a scene viewport.",
     "将采样深度与同一绘制的视线和投影配对。先对照设备深度，再核对采样尺寸的适用视口。"),
    ("depth", "srv.x.reciprocal-view-z",
     "Track the reflection pass’s redirected texture separately. Compare its inverse-depth conversion against the matching producer and projection constants.",
     "区分反射通道重定向后的纹理与原输入，按实际生产通道和投影常量核对倒数深度换算。"),
    ("depth", "draw-weighted-depth",
     "Compare draw-weighted depth with the last bound view on the path to display. Count shadow-map picks and CPU time.",
     "沿显示链对比按绘制加权与末次绑定的深度，记录误选阴影图次数和 CPU 耗时。"),
    ("dimensions", "<actualWidth>k__BackingField",
     "Pair actual width and height with the same camera’s final viewport. Track ratio error during resizing against allocation-based estimates.",
     "将实际宽高配对到同一相机的最终视口，变分辨率时与按资源尺寸估算的比例对比误差。"),
    ("camera", "shader.root-cbv",
     "Cache the root parameter and byte range per root signature. Check camera reads and CPU time across signature changes. A root index differs from a shader register.",
     "按根签名缓存根参数与字节范围，换签名时核对相机读取和 CPU 成本。根参数索引与着色器寄存器须分开。"),
    ("*", "Typed texture in a nonzero descriptor space",
     "Resolve descriptor space, register and range once per layout. Compare lookup cost and false matches when two spaces share a slot.",
     "按布局解析并缓存描述符空间、寄存器和范围。同槽跨空间时比较查找成本与误命中。"),
    ("motion", "shader.rtv",
     "Compare the motion target immediately after its draw and at frame end. Measure overwrites and the cost of preserving it early.",
     "比较绘制后与帧末的运动目标，统计中途覆盖次数和提前保留的开销。"),
    ("motion", "R32 packed binary16 to render pixels",
     "Decode the two half lanes only for this packing. Compare direction and edge error with estimated motion on pans and moving objects. R32 alone is ambiguous.",
     "仅对匹配的打包布局拆出两个半精度分量。平移与物体运动时对比估算向量的方向和边缘误差，仅凭 R32 无法判断布局。"),
    ("motion", "UE object velocity with camera reprojection for unwritten pixels",
     "Separate unwritten pixels from valid stationary objects. Compare camera fill against dense estimation on silhouettes and disocclusions.",
     "区分未写像素与有效静止物体，在轮廓和遮挡解除区对比相机补洞与全图估算。"),
    ("motion", "Replace stale object velocity with camera motion when the rejection threshold is active",
     "Compare stale-vector rejection with filling holes alone. Track trails on turns and lost object motion. Retune per encoding.",
     "对比拒绝过期向量与仅补空洞，检查转向拖影和物体运动丢失。阈值须按编码校准。"),
    ("history", "motion-agreement",
     "Compare projected motion with and without jitter against independent motion. Exclude moving objects and camera cuts when measuring residuals.",
     "以独立运动向量对照带抖动与去抖动投影，统计残差时排除运动物体和切镜。"),
    ("jitter", "clip-translation-to-render-pixels",
     "Compare projected offsets with the same frame’s pixel jitter at changing render sizes. Check matrix orientation and signs before reusing indices.",
     "渲染尺寸改变时将投影偏移与同帧像素抖动比较，复用下标前核对矩阵方向和符号。"),
    ("camera", "Fit rotation and translation from motion and depth",
     "When transforms are absent, compare fitted pose against held-out real transforms. Measure residuals and cost with foreground motion. Keep the result classified as estimated.",
     "缺少变换时，可用留出的真实矩阵检验拟合位姿。测量前景运动下的残差和耗时，结果仍归为估算。"),
    ("hudless", "Before first draw of learned GUI target binding",
     "Compare the learned first GUI draw with the final copy. Count UI leakage, missed scene draws and extra copies after menu transitions.",
     "对比学习到的首次 GUI 绘制边界与最后一次拷贝，切换菜单后检查界面残留、场景遗漏和额外拷贝。"),
    ("ui", "recover-premultiplied-ui-from-frame-and-world",
     "Recompose a held-out frame with the recovered layer. Measure translucent-edge errors. Exposure or transfer changes between inputs confound recovery.",
     "将还原图层重新合成到留出的帧，检查半透明边缘误差。两路输入曝光或传递函数不同会干扰还原。"),
    ("dispatch", "dynamic-resolution",
     "Compare the configured flag with actual per-frame render extents. A default alone cannot establish that resolution changed.",
     "将配置标志与逐帧渲染尺寸对照，默认值本身无法证明发生了动态缩放。"),
    ("transfer", "vanilla-encoding-type",
     "Compare the declared encoding with sampled ramps before compositing. Check for double conversion per display mode.",
     "合成前将声明的编码与实采灰阶对照，按显示模式检查重复转换。"),
    ("format-policy", "texture-format-upgrades",
     "Compare precision and bandwidth on the specific views that changed. An allowed upgrade does not establish the live resource format.",
     "只在实际变化的视图上比较精度与带宽。允许升级不能证明资源采用了该格式。"),
)


def _code(value) -> str:
    if not isinstance(value, str):
        value = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    text = escape(" ".join(value.split()), quote=False)
    return "<code>" + text.replace("|", "&#124;").replace(chr(96), "&#96;") + "</code>"


def _source(item: Item) -> str:
    repo, facts, field, status = item
    path, line, commit = field["path"], field["line"], status["commit"]
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", repo)
            or not re.fullmatch(r"[0-9a-fA-F]{40}", commit)
            or any(part in ("", ".", "..") for part in (repo + "/" + path).split("/"))
            or re.search(r"[:\\\x00-\x1f]", path) or type(line) is not int or line < 1):
        raise ValueError("Expected a pinned repository path and line")
    url = f"https://github.com/{repo}/blob/{commit}/{quote(path, safe='/')}#L{line}"
    context = " · ".join(_code(v) for v in (facts.get("name"), facts.get("api"),
                                            facts.get("match", {}).get("pass")) if v)
    return f"[{repo} L{line}]({url})<br>{context}"


def _reading(field: dict) -> str:
    parts = [_code(field["field"]), _code(field.get("method") or field["kind"])]
    if "value" in field:
        parts.append(_code(field["value"]))
    if "words" in field:
        parts.append(_code(field["words"]))
    detail = field.get("detail")
    if isinstance(detail, dict):
        keys = ("register_space", "srv", "root_cbv", "offset_bytes", "timing", "direction",
                "x_bits", "y_bits", "ndc_to_pixels", "indices", "factor", "stable_frames",
                "enabled", "mode", "default_mode")
        selected = {key: detail[key] for key in keys if key in detail}
        if selected:
            parts.append(_code(selected))
        elif detail and len(json.dumps(detail)) <= 96:
            parts.append(_code(detail))
    return " · ".join(parts)


def _rank(item: Item) -> tuple:
    repo, facts, field, status = item
    # Prefer a concrete source location and a fully described reading. Never rank by score.
    return (field["research_confidence"]["basis"] != "source-artifact",
            not field.get("method"), not field.get("detail"), repo, facts.get("id", ""),
            field["path"], field["line"], status["commit"], status["state"],
            status["reason"], status["rules"], json.dumps(field, sort_keys=True))


def _table(lines: list[str], *titles: str) -> None:
    lines.extend(("| " + " | ".join(titles) + " |", "|" + "---|" * len(titles)))


def _example(lines: list[str], item: Item, note: str) -> None:
    _, facts, field, status = item
    confidence = field["research_confidence"]
    evidence = f"{_code(confidence['basis'])} {confidence['score']} · {_code(facts['license'])}"
    state = _code(status["state"]) + "<br>" + _code(status["reason"])
    if status["rules"]:
        state += "<br>" + _code(status["rules"][0])
    lines.append(f"| {_source(item)}<br>{evidence} | {_reading(field)} | {state} | {note} |")


def render(items: list[Item]) -> str:
    """Return bilingual Markdown for the source fields and their supplied reverse mapping."""
    counts = defaultdict(Counter)
    examples = defaultdict(list)
    probes = defaultdict(list)
    for item in items:
        _, _, field, status = item
        role, state = field["field"], status["state"]
        counts[role][state] += 1
        examples[state, role].append(item)
        if (state not in OPEN or field["kind"] in ("hint", "blocked")
                or field["research_confidence"]["basis"] != "source-artifact"):
            continue
        for key in (field.get("method"), field.get("value")):
            if isinstance(key, str):
                probes[role, key].append(item)
                probes["*", key].append(item)

    lines = [
        "# Scene research opportunities / 场景研究方向", "",
        "Counts cover individual Raw fields, including repeated layouts and APIs. Status comes from the "
        "reverse mapping. Source confidence describes the evidence only. Neither records in-game success.",
        "",
        "按 Raw 字段条目计数，包含重复布局和不同 API。状态来自反向映射，研究置信度只说明来源依据。"
        "两者均不表示实机成功。", "",
        f"**{len(items)}** fields / 字段 · **{len({row[0] for row in items})}** repositories / 仓库", "",
    ]
    if not items:
        return "\n".join(lines)
    states = (*STATES, *sorted({state for state, _ in examples}.difference(STATES)))
    _table(lines, "Field / 字段", *(_code(state) for state in states))
    for role in sorted(counts):
        cells = " | ".join(str(counts[role][state]) for state in states)
        lines.append(f"| {_code(role)} | {cells} |")

    titles = ("Pinned source / 源码定位", "Reading / 读法", "Status · reason · first rule / 状态、原因、首条规则")
    selected = set()
    tests = []
    for role, key, english, chinese in PROBES:
        matches = probes.get((role, key))
        if matches:
            item = min(matches, key=_rank)
            selected.add((item[3]["state"], item[2]["field"]))
            tests.append((item, english + "<br>" + chinese))
    if tests:
        lines.extend((
            "", "## Same-input comparisons / 同输入对照", "",
            "These are proposed checks for open readings. Match the cited API and layout, keep other inputs "
            "fixed and check the license before adapting any code. No performance gain has been measured here.",
            "",
            "以下为尚需验证的读法。按所引 API 和布局匹配，固定其他输入，复用代码前核对许可。此处没有实测收益。", "",
        ))
        _table(lines, *titles, "Test and limit / 验证与局限")
        for item, note in tests:
            _example(lines, item, note)

    remaining = []
    for state in states:
        roles = [role for role in sorted(counts) if (state, role) in examples and (state, role) not in selected]
        if not roles:
            continue
        if state in OPEN:
            remaining.extend(min(examples[state, role], key=_rank) for role in roles)
        else:
            remaining.append(min((item for role in roles for item in examples[state, role]), key=_rank))
    if remaining:
        lines.extend((
            "", "## Mapping examples / 映射示例", "",
            "One example per remaining open field and state, plus one per other state. A hint or a blocked "
            "entry supplies context only. Check the linked occurrence before generalizing to another game.",
            "",
            "其余未闭合项按字段和状态各举一例，其他状态各举一例。提示和受阻项只供定位，跨游戏推广前需核对具体来源。", "",
        ))
        _table(lines, *titles, "Rows in this field and state / 同字段同状态条数")
        for item in remaining:
            _example(lines, item, str(counts[item[2]["field"]][item[3]["state"]]))
    return "\n".join(lines) + "\n"
