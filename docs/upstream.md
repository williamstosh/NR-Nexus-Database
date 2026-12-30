# Upstream scene bindings / 上游场景绑定

[English](#english) · [简体中文](#简体中文) · [Licenses / 许可](../THIRD_PARTY_NOTICES.md)

## English

The database stores reviewed readings for bounded Nexus readers. It runs no external code or
shaders. Use Python 3.11+ in the repository root. The catalog build and these checks work offline.

```sh
python -B tools/upstream.py verify
python -B tools/project_research.py --check
python -B -m unittest discover -s tests -p "test_upstream*.py"
```

### Render research and runtime readings

[Raw research](../sources/research/) is the source of technical observations. Each job retains the
relevant files, source and extractor versions, dependency digests, license and citations. A field
may describe an algorithm, timing dependency, alternative or resource type unknown to Nexus.
Source confidence rates that observation. [The reverse index](../sources/research-index.json)
lists results in each job's original field order and points to the generated rules. Match its
`fact_digest` to the job. The index, archive and development reports stay out of the installation.

[Rendering observations](../tools/research_rendering_extras.py) also cover controls and processing
outside an upscaler. For example, the study records how an HDR LUT is built, when the user can
request a transfer function, and whether frame timing comes from Present or a display monitor.
An inactive option and a counter of submitted commands have distinct meanings. Neither establishes
that the output changed or that GPU work finished.

The compiler joins equivalent readings across games. The observed API, pass, shader and resource
role determine where a reader applies. A game's name or version is required only for a scoped
recipe. Engine and format hints can start motion learning. The actual frame still supplies the
resources, dimensions and history. Read and write slots are independent, even for the same field.
A reviewed source equivalent can directly identify a slot at score 95 or higher with zero verified
Nexus sessions. Only separate field evidence establishes measured consumption. See
[conversion coverage](Research-Coverage.md) and [opportunities](Research-Opportunities.md).

1. On reader or algorithm changes, run the offline projection only. Omit `--apply` and add
   `--out tmp/preview` to inspect a proposed catalog. Applying it preserves independent reports,
   contradictions and the revision ledger. Include the resulting `data/`, research index, reports
   and built snapshot in the review.
2. To check source revisions, use a private cache. The fetcher checks public branch tips and
   reuses unchanged research. It downloads text only for the repositories that need it.
   Run the commands below with your chosen repository instead of the example. Omit
   `--project` for the whole inventory. Inspect the diff before adopting an updated pin.

```sh
python -B tools/community_sources.py --cache tmp/sources --latest --out tmp/proposed.json
python -B tools/research.py --project Filoppi/Luma-Framework --cache tmp/sources --revisions tmp/proposed.json --out tmp/review --base sources/research --diff tmp/changes.json
python -B tools/research.py --project Filoppi/Luma-Framework --cache tmp/sources --revisions tmp/proposed.json --adopt-revisions
python -B tools/project_research.py --apply
python -B tools/project_research.py --check
python -B tools/build.py
```

3. A source change revisits that repository, including new files and shared dependencies.
   Unchanged jobs keep their citations. Use `--project` with `--replay` only for missing or
   disputed facts or a changed interpretation. To restore the local text snapshot for such
   a replay, run the fetcher with `--project` and without `--latest`. Review any changed terms
   and file overrides before using `--reviewed-license-changes` for that source. A failed source
   can retain its previous pin while unrelated updates proceed.

The pre-existing DX11 records below additionally link exact view formats and independent Nexus
captures. Their evidence stays in the original source jobs. Use the existing review commands
when those specific observations change.

| Classification | Interpretation and current evidence |
| --- | --- |
| direct | An exact DX11 temporal binding can identify a slot. [Stray](../sources/stray.json) and [Visage](../sources/visage.json) have separate TAA and TAAU shaders. [The Bridge Curse](../sources/ue4-observations.json) has confirmed color, history and depth slots. |
| algorithm | [Luma](../sources/luma.json) classifies resources of UE4 TAA candidates. [MFG Unlocker](../sources/dash.json) recognizes the Dunia frame pair. Its private compute slots belong to its composer. |
| hint | Engine-family motion readings require image verification. [RenoDX MFG Unlock](../sources/mavis.json) incorporates an earlier MFG Unlocker. FromSoftware uses NDC in that port and picture height in the newer source. |
| blocked | Two independent replays of [The Bridge Curse with shader CRC32 `8e2dc705`](../sources/ue4-observations.json) yielded no object-velocity pixels. That observation applies to the captured layout. |

The DX11 full-layout records match declared slots, view formats and shader identities. Camera
reconstruction, history continuity and the decision to replace a pass remain with the runtime.
CRC32 and FNV-1a over the full DXBC use separate keys. A shader length recorded in `match`
describes the observation. The structural key excludes pool dimensions and addresses.

For the two Mafia: Definitive Edition TAA pixel shaders, [37b05605](../data/rules/program-dx11-ps-01ffc50e534a62c3.json)
and [7b9b914f](../data/rules/program-dx11-ps-0013937e4683daf6.json), revision 2 reads current color at
`t0`, history at `t1` and RGBA16F motion at `t2`. The reading `srv.xy.uv++.dense.unjittered`
means that adding XY to the current UV gives the previous UV. A zero vector means stationary.
The vectors exclude jitter. The current pixel jitter is in PS `b0` at byte offset 128, with
both signs preserved. Plain `srv.xy.uv++` makes no claim about coverage or jitter.
These bindings come from [Luma's source](../sources/research/Filoppi--Luma-Framework.json) and
add no measured Nexus sessions.

### One shader rule in two games

In catalog v8, only Stray's profile lists the [UE4 compute shader rule](../data/rules/program-dx11-cs-16f3a47861b8970f.json)
for FNV-1a `37876d91`. Revision 1 applies by shader, so the same reader also ran in The Bridge Curse
when its TAAU pass matched. Both games used native DX11. The counts below include a base frame
once when NR, SR and FG all reported direct use of depth from `t2` on that frame and output.

| Game and Steam build | Actual SR input → output | Base frames with all three depth receipts | Motion from `t3` |
| --- | --- | ---: | --- |
| Stray · 12863654 | 3840×2160 → 3840×2160 | 8,577 | All three used sparse object input for reconstruction. |
| The Bridge Curse · 9958263 | 2954×1662 → 3840×2160 | 968 | SR used the motion binding directly. NR and FG reported reconstructed motion. |

The Bridge Curse run used a 76.92% SR request, `r.PostProcessAAQuality=3` and
`r.TemporalAA.AllowDownsampling=0`. Two other shader variants used different depth readings.
The receipts establish field use for the matching pass. Motion pixel coverage was unmeasured.
Calibration scores and profile links stayed unchanged.

### Add a measured layout

Keep the measurement, local learned file and selection manifest outside the repository. In the
manifest, `commit` identifies the exact producer source. Each entry in `sessions` gives the paths
`cost`, `report` and the name of the measured `period`. Supply `learned` for local observations
and `catalog` for the exact snapshot used in a shared reading. Set `settings.catalog_version` in the
report from the deployed snapshot when the cost record lacks that version. In `layouts`, use
`game_id/api/route/layout` as the key and cite each reviewed method in `sources` with its `path`,
`line`, `semantics` and `reviewed_fields`. An empty `layouts` object keeps observations for review.

```sh
python -B tools/import_nexus.py scene-feed-cost ../recording.json --period exterior --check-report ../report.json
python -B tools/research_sessions.py --plan ../selection.json --nexus ../Nexus --out ../candidate.json
python -B tools/project_research.py --measurements ../candidate.json --report ../report.json --out ../preview
```

The tool reads cited Git blobs at the selected revision. Projection merges observations with the
current study and groups independent proofs by launch. Use `--base` for a standalone combined
candidate. Inherited proofs and consumer receipts never add another calibration. The research index
links shared use to a rule revision only when the matching historical reading is unique. For example,
`object_input` identifies the object velocities used in reconstruction. It says nothing about a
complete motion field. Keep an ambiguous receipt as an observation. A report alone needs only
`--report`. Repeat this option for additional reports. Review the sanitized candidate and preview.
Rerun the last command with `--apply` to adopt them together. Recompile existing observations without the
original recordings when readers change. The runtime snapshot contains only the resulting catalog.

The [Mafia: Definitive Edition pre-overlay reading](../data/rules/program-session-606320aa9fca6fe39aa5acac.json)
matches EXE `1.0.0.1`, native DX11 and layout `1416c5a5099d402a`. The reports keep Steam build
`16502642` in `settings.steam_build_id`. The local score rose from
[88 on the first launch](../data/reports/mafia-de-20261230-hud-learning.json) to
[96 on restart](../data/reports/mafia-de-20261230-hud-restart.json). Both Raw samples use the final
cache score. Each launch contributed one distinct `layer.capture` calibration. The separate SR
receipts identify the shared motion binding.

For a captured shader location, use the same selection manifest with `bindings` under the
reviewed layout. Each entry contains a typed reading, an anonymous `detail.measurement` summary with a frame count (`frames`)
and the `detail.semantic_evidence` ID of the matching upstream algorithm. Record the shader
signature in `match` and cite the capture code under `sources`. Leave `sessions` empty if the
capture has no calibration or consumer receipt. Recheck the binding if the underlying algorithm changes.

For example, [Unity Post-processing Stack 1.0.4](../sources/research/Unity-Technologies--PostProcessing.json)
normalizes the projection offset by the render extent. In The Forest, DX11 pixel shader CRC32
`df04e04d` carried the uncentered offset in `b0` at byte 96 for two eight-frame cycles.
Both image axes moved opposite to the stored offset. The `uv--` reading negates both axes
and scales by render width and height. The observed texture had positive texel height.
A separate run with the [v11 shader rule](../data/rules/program-dx11-ps-556a238a38d74d98.json)
matched the eight-phase sequence on all 10,647 jitter pairs forwarded to DLSS, including
1,331 valid zero pairs. This transfer check adds no calibration to the rule.

### Field evidence

Keep the optional `match.calibrations` list with the proposed field. A private launch proof is
assigned a random event ID when the local worker first accepts it. Re-export preserves the ID.
The SHA-256 digest covers the compact UTF-8 JSON array below, without a trailing newline.

```text
["nr-calibration-v1", event_id, outcome, game_id, game_build, api, route, layout, field, method, format, value, words]
```

- A report ID, player, hardware, date or successful SDK call adds no weight. Verify the source view,
  timing, encoding and direction for that field. Use `--verify-calibration` only for reviewed events.
  The offline decision log in `sources/field-reviews.json` first appears on acceptance. Keep it
  together with the reports, Raw facts and generated revisions in the same review.
- The compiler joins event IDs across issuers, report names and batches. When the original launch
  is available, an offline `capture_digest` links repeated imports of its exact recipe. Older
  evidence keeps its original review and report references. It gets no invented event ID. Identical
  metrics cannot collapse two identified calibrations.
- Keep the store build in the measurement report. The proposal digest uses the executable
  version in the cache's `producer_build` (including a known `null`). For an older recording
  with event IDs, supply `settings.producer_build` only if the original cache key or binary
  identifies it. A repeated event joins the two reports without equating different builds.
- A verified event can support or dispute one reading. A different build, API, route, layout,
  field or typed recipe keeps separate evidence. A Carrier report can identify its own Bridge
  source. A conflict only reopens the affected reading. Replaying the same Issue or a copied
  cache cannot promote a rule. The snapshot contains review references and final scores,
  without the event registry, launch keys or Raw observations.
- An existing engine reader can pool reviewed measurements across titles when the engine
  and release, API, producer route, layout and typed field recipe match. The original stamps
  stay with the game and build. A verified Bridge calibration may travel in a Carrier report.
  Shader signatures and motion families keep their own scopes. An engine release without
  matching evidence can still use the binding as a learning hint and keep its own proofs.

### Update a pin

1. Check the full commit, repository and licenses. [Source locks](../sources/) record exact
   paths and SHA-256 digests. `fetch` is optional and reads only listed files at a specified
   public commit. `nexus` uses local source blobs. Keep private snapshots outside the catalog.
2. Supply one or more `--snapshot name=directory` options. The following example replays the
   current Stray pin. For an update, substitute the reviewed full commit in both commands.
   Always use new output directories.

```sh
python -B tools/upstream.py fetch --commit stray=74ab9ac12973f5182c1809b86be742c97be33c8e --out tmp/source
python -B tools/upstream.py verify --snapshot stray=tmp/source/stray
python -B tools/upstream.py extract --snapshot stray=tmp/source/stray --commit stray=74ab9ac12973f5182c1809b86be742c97be33c8e --out tmp/proposal
```

   Use `verify --snapshot` against an existing pin. For a new commit run `extract` first.
   It compares the reviewed dependency sets and replays affected readers only.
   An unrelated commit keeps the previous evidence commit. Changed bytes under the same pin,
   changed terms, ambiguous signatures and unexpected semantics stop extraction.
   The readers check a defined subset of source conventions. Review new path and build
   dependencies in [the reader registry](../tools/upstream.py) when upstream moves code.
3. Inspect `review.json`, updated locks and proposed rules. A changed recipe starts in
   `learning` and carries a digest of the previous revision. Revoked entries stay withdrawn.
   Verify the corresponding reader and its fallback before recording the candidate digest,
   exact fields, date and supporting evidence in [reviews.json](../sources/reviews.json).
   The evidence index references paths at the source commits. The two Stray CRCs come from
   [Nexus](../sources/nexus.json). Zero sessions denotes source equivalence alone.
4. Apply the reviewed changes to the matching source and data paths. For a new confirmation,
   update the field's confidence in the same reviewed change. Preserve independent evidence,
   advance the data version when the catalog changes, and follow the [build instructions](../README.md).
   Repeat `verify` with the new snapshots. No command here publishes changes.

### Replay a Luma-derived resource test

The [Luma adapter](../tools/upstream_luma.py) uses the UE4 CS and PS role test on 2D resource
allocations at the actual render aspect and extent. Nexus supplies an independently recognized
temporal pass and adjacent-frame history. The report importer currently supports the Nexus
`ue4-sm5-native-gaussian5/1` CS profile only. Its jitter check uses b0.c10–14 against b1.c126.
Only this specific native-grid profile implies the exposure, stencil and output formats.

```sh
python -B tools/upstream_luma.py --rules frozen/rules.json --report sample-a/report.json --report sample-b/report.json --game the-bridge-curse --build 9958263 --out tmp/observation.json
```

Compare the reduced result with [the reviewed observations](../sources/ue4-observations.json).
Link each independent sample to its public report ID. Both 32-frame samples had 31 history matches.
The camera reduced error on 23/23 and 20/20 usable pairs. Object motion and final SDK output
remain unverified. Only upload the reviewed public fields through the project's normal process.
The Luma adapter and identified outputs retain [non-commercial terms](../sources/luma-license.md).

## 简体中文

### 渲染研究与运行读法

[Raw 研究档案](../sources/research/)是技术事实主源。每个任务保留相关文件、源码和提取器版本、依赖摘要、许可和具体出处。字段可以记录算法、时序依赖、备选读法和 Nexus 尚未支持的资源类型。研究评分表示这条事实的依据强度。[反向索引](../sources/research-index.json)按原字段顺序记录转换状态和规则 ID，可用 `fact_digest` 与任务核对。索引、研究档案和研发报告不随插件安装。

[渲染技术观察](../tools/research_rendering_extras.py)也涵盖超分之外的控制和处理方法，例如 HDR 调色表的生成、传递函数的可用选项以及帧时间来自 Present 还是显示监测。档案分别标明未开放选项和命令提交计数，避免将其误计为输出变化或 GPU 完成。

编译器合并跨游戏等价读法，依据实际 API、Pass、着色器和资源角色确定适用范围。只有明确限定的规则才关联特定游戏或版本。引擎和格式线索可辅助运动学习。运行时仍从实际画面取得资源、尺寸和历史。同一字段的读写槽独立处理。经审核确认源码语义等价的字段可从 95 分起直取，Nexus 验证会话数仍可为零。实际消费另看逐字段的独立证据。参见[转换覆盖](Research-Coverage.md)与[改进方向](Research-Opportunities.md)。

1. 只变更算法或读取器时直接离线运行上方的 `project_research.py` 和 `build.py`。预览时用 `--out tmp/preview` 代替 `--apply`。应用时保留独立报告、反证和修订历史。将更新的 `data/`、反向索引、研究报告和生成快照一并审核。
2. 检查上游更新时，在私有目录保存缓存。上方 `community_sources.py` 命令先查公开分支的提交号。已有对应版本的研究时复用原结果，只下载确有需要的文本快照。把示例项目换成目标仓库。省略 `--project` 可处理全部来源。先审查差异，再用 `--adopt-revisions` 一并更新选中的源码锁和研究记录。
3. 源码更新仅重访变化的仓库，包含新增文件和共享依赖。未变的任务保留原引用。需要补事实、处理矛盾或修正语义时，对具体 `--project` 用 `--replay`。缺少本地源码快照时，指定项目并去掉 `--latest` 可按锁恢复。核实变更的许可和逐文件例外后，才对该来源加 `--reviewed-license-changes`。个别来源失败可保留旧锁，其余项目独立更新。

下列早期 DX11 记录还关联了具体视图格式与 Nexus 的独立采集结果。证据沿用原有研究任务。仅当这些特定事实变化时，才需按原流程复核。

数据库仅为 Nexus 已有的受限读取器提供经审核的读法，不执行外部源码或着色器。在仓库根目录使用 Python 3.11 及以上版本。构建和以下检查均可离线运行。

```sh
python -B tools/upstream.py verify
python -B -m unittest discover -s tests -p "test_upstream*.py"
```

| 分类 | 适用范围与现有证据 |
| --- | --- |
| direct 直取 | 精确匹配后可确定 DX11 时域槽位。[迷失](../sources/stray.json)和[面容](../sources/visage.json)分别记录 TAA、TAAU 着色器。[女鬼桥](../sources/ue4-observations.json)确认了颜色、历史和深度槽。 |
| algorithm 算法 | [Luma](../sources/luma.json)判定 UE4 时域候选的资源角色。[MFG Unlocker](../sources/dash.json)识别 Dunia 的前后帧资源对。其内部计算管线的槽位仅属于合成器。 |
| hint 线索 | 引擎运动读法仍需画面验证。[RenoDX MFG Unlock](../sources/mavis.json)沿用较早的 MFG Unlocker，FromSoftware 的单位在该移植版中为 NDC，在新版上游中为画面高度。 |
| blocked 不可转换 | [《女鬼桥》CRC32 为 `8e2dc705` 的着色器](../sources/ue4-observations.json)在两次独立回放中均未取得有效物体速度像素。结论仅适用于采集到的布局。 |

DX11 完整布局记录按槽位声明、视图格式和着色器身份匹配。相机重建、历史连续性、是否替换 Pass 仍由运行时负责。CRC32 和 FNV-1a 对完整 DXBC 分别计算，使用不同键。`match` 中的着色器长度描述样本，结构键排除资源池尺寸与地址。

《四海兄弟：最终版》两条 TAA 像素着色器规则 [37b05605](../data/rules/program-dx11-ps-01ffc50e534a62c3.json) 和 [7b9b914f](../data/rules/program-dx11-ps-0013937e4683daf6.json) 的第 2 版从 `t0` 读取当前颜色、`t1` 读取历史、`t2` 读取 RGBA16F 运动。`srv.xy.uv++.dense.unjittered` 表示当前 UV 加上 XY 得到前帧 UV，零向量表示静止，向量不含抖动。当前帧抖动从 PS `b0` 的字节偏移 128 处读取，单位为像素，两轴保留原符号。普通 `srv.xy.uv++` 不指定覆盖率或抖动语义。以上绑定来自 [Luma 源码](../sources/research/Filoppi--Luma-Framework.json)，不增加 Nexus 实测会话数。

### 两款游戏共用一条着色器规则

在 v8 中，只有《迷失》的档案列出 [FNV-1a 为 `37876d91` 的 UE4 计算着色器规则](../data/rules/program-dx11-cs-16f3a47861b8970f.json)。这条规则的第 1 版按着色器匹配，《女鬼桥》命中相同 TAAU Pass 时也复用了该读法。两款游戏均走原生 DX11。下表按基础帧去重，仅统计 NR、SR、FG 在同一输出的同一帧都有 `t2` 深度直取回执的交集。

| 游戏与 Steam 构建 | SR 实际输入 → 输出 | 三路共同直取深度的基础帧数 | `t3` 运动的用途 |
| --- | --- | ---: | --- |
| 迷失 · 12863654 | 3840×2160 → 3840×2160 | 8,577 | 三路均使用稀疏物体运动参与重建。 |
| 女鬼桥 · 9958263 | 2954×1662 → 3840×2160 | 968 | SR 直接使用运动绑定，NR 和 FG 回报重建运动。 |

《女鬼桥》该场请求 76.92% 的 SR 渲染比例，使用 `r.PostProcessAAQuality=3` 和 `r.TemporalAA.AllowDownsampling=0`。另外两个着色器变体采用了不同的深度读法。实测仅确认命中该 Pass 时的字段消费，未测量有效运动像素覆盖率，也未调整校准分数或档案关联。

### 补充实测布局

采集文件、本地学习记录和选择清单留在仓库外。清单的 `commit` 填生产插件对应的完整源码提交，`sessions` 每项提供 `cost`、`report` 文件路径和统计时段 `period`。本地观测附 `learned`，共享读法附当时实际使用的快照 `catalog`。成本记录缺少目录版本时，按实际部署版本填写报告的 `settings.catalog_version`。以 `game_id/api/route/layout` 为 `layouts` 的键，在 `sources` 中逐读法注明 `path`、`line`、`semantics` 和 `reviewed_fields`。留空对象也能保存待核实的观测。

按上方英文示例先用 `import_nexus.py` 核对时段和报告，再用 `research_sessions.py` 生成脱敏候选。工具按对应提交核对引用文件，投影时与当前研究档案合并，按启动归集独立证据。需要单独生成合并候选时可用 `--base`。继承的证明和实际消费回执均不增加校准次数。反向索引仅在历史读法唯一匹配时关联到具体规则修订，有歧义的回执保留为观测。例如 `object_input` 表示参与重建的物体运动，不能据此判定整幅运动场的来源。

单独收录报告只需传入 `--report`，多份报告可重复指定。核实候选和预览后给最后一条命令加上 `--apply` 一并收录。后续读取器变化可直接重新转换已有事实，运行快照只包含生成的目录数据。

[《四海兄弟：最终版》界面叠加前的画面读法](../data/rules/program-session-606320aa9fca6fe39aa5acac.json)匹配 EXE 版本 `1.0.0.1`、原生 DX11 和布局 `1416c5a5099d402a`。报告在 `settings.steam_build_id` 保留 Steam 构建号 `16502642`。本地分数从[首次启动的 88 分](../data/reports/mafia-de-20261230-hud-learning.json)升至[再次启动的 96 分](../data/reports/mafia-de-20261230-hud-restart.json)。两个 Raw 样本都读取最终缓存分数，每次启动各贡献一次独立的 `layer.capture` 校准。另行记录的 SR 回执对应共享运动绑定。

实测着色器位置沿用同一选择清单，在核实的布局下填写 `bindings`。每项包含字段读法、带帧数 `frames` 的匿名实测摘要 `detail.measurement` 和对应上游算法的 `detail.semantic_evidence` 编号。在 `match` 填写着色器签名，在 `sources` 标注采集代码。没有校准或消费者回执的采集将 `sessions` 留为空数组。上游算法变化后重新核对对应绑定。

以 [Unity Post-processing Stack 1.0.4](../sources/research/Unity-Technologies--PostProcessing.json) 为例，投影偏移按渲染宽高归一化。《森林》的 DX11 像素着色器 CRC32 为 `df04e04d`。连续两个八帧周期中，未经居中处理的偏移位于 `b0` 的字节偏移 96 处。实测纹素高度为正，画面在两轴上的位移均与常量方向相反，因此 `uv--` 按渲染宽高还原像素量并对两轴取反。另一次实机运行使用 [v11 着色器规则](../data/rules/program-dx11-ps-556a238a38d74d98.json)，传给 DLSS 的 10,647 组抖动值均符合该八相序列，其中 1,331 组为有效零值。此次传递验证不增加规则校准次数。

### 字段证据

保留候选字段附带的 `match.calibrations`。本地工作线程首次接受校准时分配随机事件 ID，同一证据再次导出沿用原编号。摘要按[英文段落](#field-evidence)列出的顺序，对无尾部换行的紧凑 UTF-8 JSON 数组计算 SHA-256。

- 报告 ID、玩家、硬件、时间和单独的 SDK 成功记录不计分。逐字段核对源视图、时序、编码及方向，只对已核实的事件使用 `--verify-calibration`。首次核证后，离线裁决记录保存在 `sources/field-reviews.json`，与报告、Raw 事实及生成的修订一并审核。
- 编译器按事件 ID 跨来源、报告名称和批次合并。能追溯原始启动时，用离线 `capture_digest` 关联同一采集的同一读法。旧记录保留原有审核和报告引用，不补造事件 ID。两次有独立身份的校准即使测量值相同也分别计入。
- 实测报告保留平台构建号。提案摘要采用缓存 `producer_build` 中的程序文件版本，确认无版本时为 `null`。旧采集已有事件 ID 时，可凭原缓存键或程序文件核实后填写 `settings.producer_build`。同一事件能关联两份报告，不会合并其他构建的独立证据。
- 每次核证只支持或反驳对应读法。不同构建、API、路径、布局、字段或具体格式与参数分别计分。Carrier 报告可以关联同次采集的 Bridge 源端。反证只让对应读法重新学习。重复提交 Issue 或复制缓存不会提高分数。随包快照只含审核引用和最终分数，不带事件登记表、私有启动键或 Raw 观测。
- 已有引擎规则按相同引擎及版本、API、采集路径、布局和字段读法汇总各游戏已核证的实测，保留事件原游戏及构建归属。Carrier 报告可以携带已核证的 Bridge 校准。Shader 和运动家族沿用各自的适用范围。其他版本仍可把该读法作为学习线索，并保留自身的有效校准。

### 更新锁定版本

1. 核对完整提交、项目和许可。[来源锁](../sources/)保存具体文件和 SHA-256。`fetch` 可选，仅从指定的公开提交读取已登记路径。`nexus` 使用本地源码。私人快照留在数据目录之外。
2. 可重复传入 `--snapshot 名称=目录`。以下命令复验《迷失》现有版本。升级时替换为核定的新提交，使用新的输出目录。

```sh
python -B tools/upstream.py fetch --commit stray=74ab9ac12973f5182c1809b86be742c97be33c8e --out tmp/source
python -B tools/upstream.py verify --snapshot stray=tmp/source/stray
python -B tools/upstream.py extract --snapshot stray=tmp/source/stray --commit stray=74ab9ac12973f5182c1809b86be742c97be33c8e --out tmp/proposal
```

   `verify --snapshot` 对照当前锁。新版本先执行 `extract`，按已登记的依赖集合比较，仅重跑受影响的读取器。无关提交保留原始证据版本。同提交内容变化、许可变化、签名歧义或语义不符会停止提取。读取器只支持已核定的源码形式，上游移动实现时需复查[登记的路径和构建依赖](../tools/upstream.py)。
3. 审查 `review.json`、更新的来源锁与候选规则。读法变化后从 `learning` 开始，历史记录保留上一修订的摘要。撤回项不重新生成。复核接收端与回退后，在[审核表](../sources/reviews.json)登记候选摘要、字段、日期和来源证据。证据索引中的路径对应各自固定提交。《迷失》的两条 CRC32 来自 [Nexus](../sources/nexus.json)。会话次数为零表示仅核定源码等价性。
4. 将审核后的改动应用到对应来源和数据路径。新确认字段同步更新置信记录，保留独立证据。目录数据有变化时递增数据版本，按[构建步骤](../README.md)操作，用新快照再次执行 `verify`。以上命令均不发布。

### 复验 Luma 资源识别

[Luma 适配器](../tools/upstream_luma.py)按实际渲染比例、尺寸和二维资源分配信息识别 UE4 CS 或 PS 资源角色。Nexus 独立确认时域候选和前帧历史。报告导入当前仅支持 Nexus 的 `ue4-sm5-native-gaussian5/1` CS 布局。该布局以 b0.c10–14 的五点权重核对 b1.c126 的抖动。曝光、模板和输出格式仅在这个原生分辨率布局下成立。

```sh
python -B tools/upstream_luma.py --rules frozen/rules.json --report sample-a/report.json --report sample-b/report.json --game the-bridge-curse --build 9958263 --out tmp/observation.json
```

将精简结果与[已审核记录](../sources/ue4-observations.json)对照，逐个关联独立样本的公开报告 ID。两组 32 帧均有 31 对历史匹配，相机重投影分别改善了 23/23 和 20/20 对有效帧。未验证物体运动或最终 SDK 输出。仅按项目流程提交已审查的公开字段。Luma 适配器与对应衍生成果保留[非商业许可](../sources/luma-license.md)。
