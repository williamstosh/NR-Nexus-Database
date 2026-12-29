"""Offline coverage page for docs/Research-Coverage.md, using the supplied catalog projection."""

from __future__ import annotations

from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from urllib.parse import quote

from research import DIRECTORY, target
from research_profiles import normalized_game

# Group repeated empty jobs without losing their specific source notes.
EMPTY = {
    "Game identity from the engine module. Its temporal shader and data layout remain runtime decisions.":
        "引擎模块只提供游戏身份，时域着色器和布局须在运行时确定。",
    "The detector identifies the runtime. Its motion decoder table has no matching family.":
        "仅识别运行环境，没有匹配的运动解码族。",
    "Engine camera-effect or ray-tracing controls expose no temporal textures or camera matrices.":
        "相机特效或光追控制未提供时域纹理或相机矩阵。",
    "The graphics controls do not expose a scene texture or a temporal pass.":
        "图形设置未提供场景纹理或时域处理通道。",
    "Executable-specific branch of the shared BioShock module.": "共享模块仅按可执行文件区分游戏。",
    "Executable identifies this branch. No equivalent T2X input capture found.": "仅识别程序分支，未找到对应的 T2X 输入采集。",
    "No supported temporal view, shader sampling or dispatch dataflow identified in this module.":
        "未找到适用的时域视图、采样或调度数据流。",
    "The launcher starts games and manages files outside their frame submission.": "启动器仅管理游戏和文件。",
    "Frame timing and session telemetry contain no scene images or bound temporal inputs.":
        "帧耗时和会话统计不含场景图像或已绑定时域输入。",
    "The installer deploys shader mods without reading their render passes.": "安装器只部署着色器模组。",
    "The LUT pass writes a 3D grading table, not the two-dimensional scene or its layers.":
        "该通道生成三维调色表，没有场景图层。",
    "The gameplay change affects ammunition and does not read the renderer.": "仅修改弹药逻辑。",
}


def _text(value) -> str:
    text = escape(" ".join(str(value).split()), quote=False)
    return text.replace("|", "&#124;").replace("[", "&#91;").replace("]", "&#93;").replace(chr(96), "&#96;")


def _link(section, key, text):
    return f"[{_text(text)}](../data/{section}/{quote(key, safe='')}.json)"


def _source(project, name):
    path = target(Path(DIRECTORY), project).as_posix()
    return f"[{_text(name)}](../{quote(path)})"


def _table(lines, *columns):
    lines.extend(("", "| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)))


def _row(lines, *cells):
    lines.append("| " + " | ".join(str(cell) if cell != "" else "—" for cell in cells) + " |")


class Coverage:
    def __init__(self):
        self.projects = set()
        self.names = set()
        self.engines = set()
        self.games = set()
        self.rules = set()
        self.empty = Counter()
        self.counts = Counter()
        self.fields = defaultdict(set)

    def include(self, project, facts, gid):
        self.projects.add(project)
        self.names.add(facts["name"])
        if facts.get("engine"):
            self.engines.add(facts["engine"])
        if gid:
            self.games.add(gid)
        if not facts["fields"]:
            self.empty[facts["reason"]] += 1

    def add(self, field, status, active, reasons):
        state, reason = status["state"], status["reason"]
        linked = active.intersection(status["rules"])
        self.rules.update(linked)
        if (state in {"direct", "learning"} or state == "existing" and status["rules"]) and not linked:
            state, reason = "unmapped", "Inactive rule"
        self.counts[state] += 1
        key = {"direct": "Read", "learning": "Learn", "existing": "Joined", "native": "SDK",
               "algorithm": "Algo", "hint": "Hint", "blocked": "Blocked"}.get(state, state)
        if state == "unmapped":
            key = reasons.get(reason, reason)
        if state == "blocked":
            key = reasons.get(reason, field.get("value", reason))
        self.fields[str(key)].add(field["field"])

    def status(self):
        kinds = set(self.counts)
        if "direct" in kinds:
            if kinds <= {"direct", "existing"}:
                return "Full 完整"
            return "Partial 部分"
        if "learning" in kinds:
            return "Learning 学习"
        if "unmapped" in kinds:
            return "Pending 待转换"
        if "algorithm" in kinds:
            return "Algorithm 算法依赖"
        if "blocked" in kinds:
            return "Blocked 受阻"
        if "native" in kinds:
            return "SDK 原生"
        if "existing" in kinds:
            return "Implemented 已有算法"
        if kinds:
            return "Facts 仅事实"
        return "No field 无适用字段" if self.projects else "Catalog only 仅目录"

    def summary(self, empty_ids):
        order = ["Read", "Learn", "Joined", "SDK", "Algo", "Hint"]
        cells = [f"**{_text(key)}** " + ", ".join(map(_text, sorted(self.fields[key])))
                 for key in order + sorted(self.fields.keys() - set(order)) if key in self.fields]
        cells.extend(f"{empty_ids[note]} ×{n}" for note, n in sorted(self.empty.items()))
        return "<br>".join(cells)


def _scope(rule):
    if rule.get("game_id"):
        return "Game 游戏"
    if rule["match"].get("scope") == "shader":
        return "Shader 着色器"
    if rule["match"].get("scope") == "motion-family":
        return "Motion family 引擎运动格式"
    return "Engine 引擎"


def _measured(rule, field, reports):
    confidence = field["confidence"]
    if not confidence.get("verified_sessions"):
        return []
    # Match catalog.check_rule's producer route. A Carrier report alone cannot verify a Bridge read.
    return sorted(key for key in confidence["evidence_ids"] if key in reports
                  and reports[key]["source"] == "nexus"
                  and all(reports[key][k] == rule[k] for k in ("api", "route"))
                  and all(rule.get(k) in (None, reports[key].get(k)) for k in ("game_id", "game_build")))


def _catalog(lines, items, result, games):
    references = defaultdict(set)
    for gid, game in games.items():
        for rid in game["rule_ids"]:
            references[rid].add(gid)
    reports = {r["report_id"]: r for r in result["reports"]}
    raw = Counter(f["field"] for _, _, f, _ in items)
    rows = defaultdict(Counter)
    scopes = Counter()
    details = []
    for rule in sorted(result["rules"], key=lambda r: r["rule_id"]):
        rid = rule["rule_id"]
        scope = _scope(rule)
        linked = references[rid]
        shared = scope == "Shader 着色器" and len(linked) > 1
        scopes[scope] += 1
        if scope == "Shader 着色器":
            scopes["shared"] += shared
            scopes["unlinked"] += not linked
        measured = []
        for field in rule["fields"]:
            role = field["field"]
            rows[role][field["confidence"]["state"]] += 1
            evidence = _measured(rule, field, reports)
            if evidence:
                rows[role]["measured"] += 1
                links = " ".join(_link("reports", key, n) for n, key in enumerate(evidence, 1))
                measured.append(f"{_text(role)} {links}")
        if shared or measured or scope != "Shader 着色器":
            match = rule["match"]
            label = rid
            if match.get("scope") == "motion-family":
                label = f"{rule['engine']} · {match['family']} / {rule['fields'][0]['format']}"
            owners = ", ".join(map(_text, sorted(linked)))
            readings = [_text(f["field"]) + (" (Learn)" if f["confidence"]["state"] == "learning" else "")
                        for f in rule["fields"]]
            details.append((_link("rules", rid, label), scope, owners, ", ".join(readings), "<br>".join(measured)))

    lines.extend((
        "", "## Runtime catalog / 运行目录", "",
        " · ".join(f"{name} **{scopes[name]}**" for name in
                   ("Game 游戏", "Engine 引擎", "Motion family 引擎运动格式", "Shader 着色器")), "",
        f"Of the shader rules, **{scopes['shared']}** link to multiple profiles and **{scopes['unlinked']}** "
        "have no profile link. A matching shader can span titles. An engine label alone gives no such match.",
        "",
        f"着色器规则中 **{scopes['shared']}** 条关联多个游戏，**{scopes['unlinked']}** 条未关联游戏。"
        "跨游戏匹配依赖同一着色器身份，仅有引擎名称不足以命中。", "",
        "Raw counts source observations. The next two columns count catalog readings, including earlier rules. "
        "One observation can feed several rules or share a reading. Measured counts readings with verified "
        "sessions and a linked Nexus report for the same API, route and applicable build.",
        "",
        "Raw 按来源字段条目计，后两列按目录实际读法计，包含原有规则。来源与读法可多对多。"
        "实测列只计有验证会话且关联同 API、路径和适用构建的 Nexus 报告的读法。",
    ))
    if rows:
        _table(lines, "Field 字段", "Raw", "Confirmed 已确认", "Learning 学习", "Measured 实测")
        for role in sorted(rows):
            _row(lines, _text(role), raw[role], rows[role]["confirmed"], rows[role]["learning"], rows[role]["measured"])
    separate = defaultdict(list)
    for role in sorted(raw.keys() - rows.keys()):
        separate[raw[role]].append(_text(role))
    if separate:
        lines.extend(("", "Raw names without a separate catalog reading / 尚无同名独立读法的 Raw 字段", ""))
        lines.extend(f"- **×{n}** " + ", ".join(separate[n]) for n in sorted(separate, reverse=True))
    if details:
        lines.extend(("", "Game, engine, shared shader and measured rules. Motion entries show family / format. "
                      "Numbers under measured fields link to reports.",
                      "", "下列为游戏、引擎、多游戏着色器和有实测的规则。引擎运动条目列出解码族编号与格式。"
                      "实测字段中的数字链接指向对应报告。"))
        _table(lines, "Rule 规则", "Scope 范围", "Profiles 游戏档案", "Fields 字段", "Measured fields 实测字段")
        for row in details:
            _row(lines, *row)


def render(raw, items, result) -> str:
    """Group existing observations and classifications without rerunning the projection."""
    from project_research import REASONS

    labels = {"unknown": "No binding", "unlocated": "No identity", "unsupported": "No reader",
              "linear": "Linear Z", "reciprocal": "View 1/Z", "extent": "Sample size", "withdrawn": "Withdrawn"}
    reasons = {REASONS[k]: label for k, label in labels.items() if k in REASONS}
    active = {rule["rule_id"] for rule in result["rules"]}
    games = {g["game_id"]: g for g in result["games"]}
    projects, titles, engines = defaultdict(Coverage), defaultdict(Coverage), defaultdict(Coverage)
    empty, reports = Counter(), defaultdict(list)

    def groups(project, facts):
        gid = normalized_game(project, facts)
        yield projects[project], gid
        yield engines[facts.get("engine"), gid is None], gid
        if gid:
            yield titles[gid], gid

    for source in raw:
        project = source["repository"]
        projects[project].projects.add(project)
        for job in source["jobs"].values():
            facts = job["facts"]
            if not facts["fields"]:
                empty[facts["reason"]] += 1
            for bucket, gid in groups(project, facts):
                bucket.include(project, facts, gid)
    for project, facts, field, status in items:
        for bucket, _ in groups(project, facts):
            bucket.add(field, status, active, reasons)
    for report in result["reports"]:
        reports[report["game_id"]].append(report)

    zero = sum(not p.counts for p in projects.values())
    labels = {engine for engine, _ in engines if engine}
    empty_ids = {note: f"Z{n}" for n, note in enumerate(sorted(empty), 1)}
    lines = [
        "# Research coverage / 研究覆盖", "",
        f"**{len(raw)}** projects 项目 · **{zero}** without applicable fields 无适用字段 · "
        f"**{len(titles)}** research game IDs 研究游戏标识 · **{len(games)}** catalog profiles 目录档案 · "
        f"**{len(labels)}** engine and runtime labels 引擎及运行环境原始标签", "",
        "[Catalog 目录](#runtime-catalog--运行目录) · [Projects 项目](#projects--项目) · "
        "[Engines 引擎](#engines--引擎) · [Games 游戏](#games--游戏)", "",
        "Full means every observed field here has a direct source reading or existing implementation. Partial "
        "includes a direct reading alongside other states. Learning still needs a live match. Results "
        "describe conversion of these observations only. They do not certify a game, frame or visual result.",
        "",
        "完整仅指该组的字段条目均可直读或有对应实现。部分表示有直读且存在其他状态。"
        "学习仍需运行时匹配。这些结论只说明研究转换进度，不代表游戏、帧或画质验收。", "",
        "**Read** direct 直读 · **Learn** discovery 学习 · **Joined** existing implementation 已有算法或解码 · "
        "**SDK** existing parameter path 原生参数 · **Algo** needs computation or pass association 依赖算法或通道关联 · "
        "**Hint** identification only 仅线索", "",
        "**No binding** missing executable location 未指定可执行绑定 · **No identity** missing program identity 缺少程序身份 · "
        "**No reader** incompatible stage, units or role 阶段、单位或语义缺少对应读法 · "
        "**Linear Z** needs a matching conversion 线性深度缺少相应换算 · "
        "**View 1/Z** needs the matching projection 倒数深度待匹配投影 · "
        "**Sample size** describes a local read 仅用于当前采样的尺寸", "",
        "A field may recur in different states across passes or APIs. Empty jobs are shown separately. "
        "Follow each project record for its retained revision, files, line numbers and conditions.",
        "",
        "同一字段在不同通道或 API 可有多种状态。空结果单列。点击项目记录可查保留的提取版本、文件、行号和适用条件。",
    ]
    _catalog(lines, items, result, games)
    lines.extend(("", "## Projects / 项目", "",
                  "Revision links open the pinned source tree. Rule counts are distinct within each project.",
                  "", "提交链接打开锁定的上游快照。规则数在各项目内去重。"))
    _table(lines, "Raw 项目记录", "Commit 提交", "Result 结论", "Fields and gaps 字段与缺口", "Rules 规则")
    for source in sorted(raw, key=lambda r: r["repository"]):
        project, revision = source["repository"], source["commit"]
        bucket = projects[project]
        _row(lines, _source(project, project), f"[{revision[:10]}](https://github.com/{project}/tree/{revision})",
             bucket.status(), bucket.summary(empty_ids), len(bucket.rules))
    if empty:
        _table(lines, "No field 无字段", "Jobs 记录", "Source reason 来源原因")
        for note in sorted(empty):
            reason = _text(note) + ("<br>" + EMPTY[note] if note in EMPTY else "")
            _row(lines, empty_ids[note], empty[note], reason)

    lines.extend(("", "## Engines / 引擎", "",
                  "Generic rows have no single game identity. Source labels are retained. The same engine on "
                  "a game profile does not extend these findings to that title.", "",
                  "通用行没有单一游戏身份。保留来源的引擎标注。同引擎的游戏档案不会自动继承这些结论。"))
    _table(lines, "Source engine 来源引擎", "Scope 范围", "Result 结论", "Fields and gaps 字段与缺口")
    for (engine, generic), bucket in sorted(engines.items(), key=lambda pair: (pair[0][0] or "", pair[0][1])):
        _row(lines, _text(engine or "Unspecified 未注明"), "Generic 通用" if generic else f"{len(bucket.games)} games 游戏",
             bucket.status(), bucket.summary(empty_ids))

    lines.extend(("", "## Games / 游戏", "",
                  "Game links open catalog profiles and their rule IDs. Project links open the underlying Raw files. "
                  "A title without a profile stays visible. Reports cover individual runs and may include failures or disabled features.",
                  "",
                  "点击游戏查看目录档案及关联规则，项目链接打开 Raw 证据。无档案的研究游戏也保留。"
                  "报告按运行记录列出，可包含失败或关闭的功能。实测字段见上方目录表。"))
    _table(lines, "Game 游戏", "Engine 引擎", "Sources 来源", "Result 结论", "Fields and gaps 字段与缺口",
           "Rule links 关联规则数", "Reports 运行报告")
    for gid in sorted(games.keys() | titles.keys()):
        bucket, game = titles[gid], games.get(gid)
        if game:
            labels = dict.fromkeys(filter(None, (game["name"].get("en"), game["name"].get("zh"))))
            name = _link("games", gid, " / ".join(labels))
        else:
            name = _text(min(bucket.names, default=gid)) + " (Raw)"
        engine = (game or {}).get("engine") or ", ".join(sorted(bucket.engines))
        sources = "<br>".join(_source(p, p.split("/")[-1]) for p in sorted(bucket.projects))
        runs = " ".join(_link("reports", r["report_id"], f"{r['api']} {r['route']} {n}")
                        for n, r in enumerate(sorted(reports[gid], key=lambda r: r["report_id"]), 1))
        _row(lines, name, _text(engine), sources, bucket.status(), bucket.summary(empty_ids),
             len(active.intersection(game["rule_ids"])) if game else "", runs)
    return "\n".join(lines) + "\n"
