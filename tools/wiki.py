"""Build a bilingual Game-Compatibility.md draft. No network or publishing actions."""

import argparse
import html
import re
from pathlib import Path

from catalog import ROOT, Invalid, load_catalog, read_bytes, require, write_atomic

HEADINGS = {"en": "## English", "zh": "## 简体中文"}
STATUS = {"passed": ("OK", "通过"), "partial": ("Partial", "部分"), "failed": ("Failed", "失败"),
          "unknown": ("—", "—"), "off": ("Off", "关")}
SOURCE = {"nexus": ("Nexus", "开发者"), "community": ("Community", "社区"), "upstream": ("Upstream", "上游")}
ROUTE = {"native": ("In process", "同进程"), "bridge": ("Bridge", "Bridge"), "carrier": ("Carrier", "Carrier")}
SIGNAL = {"game": ("game", "游戏"), "discovered": ("found", "发现"), "reconstructed": ("rebuilt", "重建"),
          "nvof": ("NVOF", "NVOF"), "plane": ("flat", "平面"), "mixed": ("mixed", "混合")}
API = {"vulkan": "Vulkan", "opengl": "OpenGL", "dx9ex": "DX9Ex"}


def text(value):
    """Treat report strings as table data even when they contain Markdown."""
    if not value:
        return "—"
    return re.sub(r"[][|!`*_~@#]", lambda m: f"&#{ord(m[0])};", html.escape(value, quote=False))


def dimensions(size):
    return f"{size[0]}×{size[1]}" if size else "—"


def consumer(row, i):
    status = STATUS[row["status"]][i]
    if row["status"] in ("off", "unknown"):
        return status
    labels = [status]
    if row.get("algorithm"):
        labels.append(text(row["algorithm"]))
    if row["motion"] or row["depth"]:
        labels.append("/".join(SIGNAL[k][i] if k in SIGNAL else text(k)
                               for k in (row["motion"], row["depth"])))
    return " · ".join(labels)


def measurements(metrics, i):
    labels = {
        "base_fps": ("base FPS", "基础 FPS"), "display_fps": ("display FPS", "实显 FPS"),
        "content_fps": ("content FPS", "内容 FPS"), "p95_ms": ("P95 ms", "P95 毫秒"),
        "content_p95_ms": ("content P95 ms", "内容 P95 毫秒"), "p99_ms": ("P99 ms", "P99 毫秒"),
        "p999_ms": ("P99.9 ms", "P99.9 毫秒"), "power_w": ("board W", "整卡瓦"),
        "display_pairs": ("display pairs", "双相显示组"), "hardware_pairs": ("hardware pairs", "双相硬件组"),
    }
    cells = []
    for key, label in labels.items():
        number = metrics.get(key)
        if number is not None:
            value = f"{number:.3f}".rstrip("0").rstrip(".") if isinstance(number, float) else str(number)
            cells.append(f"{value} {label[i]}")
    return "<br>".join(cells) or "—"


def section(data, lang):
    i = int(lang == "zh")
    games = {g["game_id"]: g for g in data["games"]}
    reports = sorted(data["reports"], key=lambda r: (games[r["game_id"]]["name"]["en"], r["date"], r["report_id"]))
    lines = [
        ("### Scene Feed test results", "### 场景数据实测")[i], "",
        ("Each row covers one test. **dev** marks a development build, including locally compiled Release builds. "
         "Read the inputs after each feature as **motion/depth**. A dash means unknown. "
         "Content FPS counts output frames. Hardware pairs have display timestamps for both a base and a generated frame. "
         "SDK success alone cannot confirm display or picture quality.",
         "每行对应一次测试，**dev** 表示开发版本，包括本地编译的普通构建。功能后的两项依次为**运动／深度**来源，横线表示未知。"
         "内容帧率按输出帧统计，双相硬件组要求基础帧和生成帧均有硬件显示时间。"
         "SDK 成功、实际显示和画质观感分别验证。")[i], "",
    ]
    devices = {(r["hardware"]["gpu"], r["hardware"]["driver"]) for r in reports}
    shared = len(devices) == 1
    if shared:
        gpu, driver = next(iter(devices))
        lines += [("GPU and driver", "显卡与驱动")[i] + f" · {text(gpu)} · {text(driver)}", ""]
    lines += [
        ("| Game and route | Input → output | NR / SR / FG | Observations and limits | Measurements |",
         "| 游戏与路径 | 输入 → 输出 | NR／超分／补帧 | 实测与限制 | 测量值 |")[i],
        "| --- | --- | --- | --- | --- |",
    ]
    for row in reports:
        game = games[row["game_id"]]
        name = text(game["name"][lang])
        api = row["api"]
        route = ROUTE[row["route"]][i] if row["route"] else "—"
        context = [f"**{name}**", f"{API.get(api, (api or '—').upper())} · {route}",
                   f"{SOURCE[row['source']][i]} · {row['date']}", text(row["nexus_build"])]
        if row["game_build"]:
            context.append(("Game build ", "游戏构建 ")[i] + text(row["game_build"]))
        if not shared:
            context += [text(row["hardware"]["gpu"]), text(row["hardware"]["driver"])]
        size = row["resolution"]
        dimensions_text = dimensions(size["render"]) + " → " + dimensions(size["output"])
        if row["hdr"] and row["hdr"] != "unknown":
            dimensions_text += "<br>" + text(row["hdr"])
        results = [f"{key.upper()} · {consumer(row['results'][key], i)}" for key in ("nr", "sr", "fg")]
        notes = row.get("notes")
        comment = text(notes[lang] if isinstance(notes, dict) else notes)
        description = comment + "<br><sub>" + text(row["report_id"]) + "</sub>"
        lines.append("| " + " | ".join(("<br>".join(context), dimensions_text, "<br>".join(results),
                                        description, measurements(row["metrics"], i))) + " |")
    tips = [(g, tip) for g in sorted(games.values(), key=lambda g: g["name"]["en"]) for tip in g["settings"]]
    if tips:
        lines += ["", ("### Game settings to check", "### 可检查的游戏设置")[i], ""]
        lines += [f"- **{text(g['name'][lang])}** · {text(tip[lang])}" for g, tip in tips]
    lines += ["", ("### Earlier compatibility results", "### 历史兼容性记录")[i]]
    return "\n".join(lines)


def render(data, base):
    lines = base.splitlines()
    for lang, heading in HEADINGS.items():
        require(lines.count(heading) == 1, "missing or duplicate language heading")
        start = f"<!-- nexus:{lang}:start -->"
        end = f"<!-- nexus:{lang}:end -->"
        first = lines.index(heading) + 1
        limit = next((j for j in range(first, len(lines)) if lines[j].startswith("## ")), len(lines))
        block = [start, *section(data, lang).splitlines(), end]
        if start in lines or end in lines:
            require(lines.count(start) == lines.count(end) == 1
                    and first <= lines.index(start) < lines.index(end) < limit,
                    "unpaired or misplaced generated block")
            lines[lines.index(start):lines.index(end) + 1] = block
        else:
            lines[first:first] = ["", *block]
    return "\n".join(lines) + "\n"


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, default=ROOT)
    cli.add_argument("--base", type=Path, help="existing Game-Compatibility.md to preserve")
    cli.add_argument("--out", type=Path, help="default: dist/Game-Compatibility.md")
    cli.add_argument("--check", action="store_true", help="compare without writing")
    args = cli.parse_args()
    base = args.base or args.root / "docs/nexus-history.md"
    target = args.out or args.root / "dist/Game-Compatibility.md"
    try:
        require(base.resolve() != target.resolve(), "keep the source Wiki separate from the draft")
        data = load_catalog(args.root)
        payload = render(data, read_bytes(base).decode("utf-8-sig")).encode()
        if args.check:
            require(read_bytes(target) == payload, "Wiki draft differs from the catalog or base")
        else:
            write_atomic(target, payload)
    except (Invalid, UnicodeError, OSError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
