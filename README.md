# NR Nexus Database

[English](#english) · [简体中文](#简体中文) · [Game compatibility / 游戏兼容性](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Game-Compatibility)

## English

NR Nexus and its manager share one offline Scene Feed catalog. It describes games, known graphics layouts, tested settings and what NR, SR and frame generation actually received. Each report covers its own game build, graphics API, route and test conditions.

The [dataset extension contract](docs/datasets.md#english) explains how to reuse game identities and source references while keeping formats, updates and reviews independent.

[Research coverage](docs/Research-Coverage.md) lists the sources, games and individual readings. The [research archive](sources/research/) also retains algorithms, rendering details and limitations that cannot yet be used by the plug-in. See [remaining opportunities](docs/Research-Opportunities.md) and the [conversion procedure](docs/upstream.md).

### Send a report

1. Review the JSON export locally. Remove account names, local paths, hardware IDs and tokens. Never attach logs or diagnostic archives.
2. Keep it offline or submit one JSON object through the [public report form](../../issues/new?template=report.yml). An Issue becomes public when you submit it.
3. If you include learned rules, the export may contain a random ID and a digest for each calibration. Keep them intact when resubmitting the same result. They identify the observation, without identifying a player or computer.
4. Reports describe compatibility. Independently verified calibrations from players and maintainers carry equal weight. Separate runs can contribute new findings, even from one player. A repeated export, an inherited cache or a successful SDK call alone adds no weight.

### Review and publish data

Python 3.11 or later runs the tools offline with the standard library. Start in the repository root. The [report envelope](schema/proposal.schema.json) contains one report and optional rule candidates. The [catalog schema](schema/catalog.schema.json) defines Scene Feed v1 records. Use the CLI for cross-record, provenance, privacy and version checks.

```sh
python -B tools/contributions.py inspect incoming.json --output review/proposal.json --summary review/comparison.json
python -B tools/contributions.py apply review/proposal.json --reviewed SHA256
python -B tools/contributions.py apply review/proposal.json --reviewed SHA256 --verify-calibration EVENT_SHA256
python -B tools/project_research.py --apply
python -B tools/project_research.py --check
python -B tools/validate.py
python -B tools/upstream.py verify
python -B tools/build.py
python -B tools/build.py --check --previous previous.json
python -B tools/build.py --out artifacts/scene-feed.json --with-notices
python -B tools/wiki.py --out dist/Game-Compatibility.md
python -B -m unittest discover -s tests
```

- The Issue workflow reads JSON as data. Inspect the normalized artifact and the per-field comparison, then replace `SHA256` with the reviewed digest. Add a reviewed game record first for an unknown title. Remove unsupported claims or correct a game ID in the input and repeat inspection if needed.
- The first `apply` records the report alone. To verify a field, check the binding, decoding and result against independent evidence. Use the second form with the event digest from `comparison.json` for each verified proof or contradiction. Repeat `--verify-calibration` for additional events. A digest links records and cannot establish correctness on its own. The [review procedure](docs/upstream.md#field-evidence) explains the scope and how to replay a batch.
- Apply on the latest reviewed branch. If another change lands, replay the same inspected artifact against the new base and regenerate the output. A writer lock serializes local edits. Each accepted report is appended once. A repeated ID with different content fails. An interrupted edit may leave `.catalog.lock`. Check the affected files against Git and recover any partial edits before removing a stale lock.
- Identical readings for the same game, engine, build, API, route and layout accumulate independent evidence per field. Different builds and layouts coexist. A conflicting reading remains a separate learning candidate. Check the actual bindings, timing, source and contrary evidence before promoting any reading. The CLI discards a submitter's confidence, source claims and revision history.
- Each changed rule retains its previous revision in history. For a reviewed replacement use `python -B tools/contributions.py revise RULE_ID --revision 1 --replacement reviewed.json --reason "Verified binding"`. For withdrawal use `python -B tools/contributions.py revoke RULE_ID --revision 1 --reason "Binding changed"`. Substitute the current revision. The permanent cutoff blocks that revision and all earlier ones. A successor must have a higher, explicitly reviewed revision.
- The edit commands advance `data/version.json`. Advance it manually when editing source records directly. Rollbacks also require a new data version. Keep previous reports and all withdrawals. For the historical comparison use the base branch's published snapshot as `previous.json`. Omit that option on the first build.
- Review both `data/` and [dist/scene-feed.json](dist/scene-feed.json) in the same pull request. Require human approval and the catalog check on `main` in repository settings. The merge workflow verifies the tracked UTF-8 snapshot and produces a Wiki draft. Publishing to the existing Nexus Wiki is a separate step. Details are in the [measurement and Wiki guide](docs/nexus.md) and [upstream guide](docs/upstream.md).

### Licensing

The [MIT terms](LICENSE) cover the original contributions identified there. Luma-derived tools, rules and their generated data retain [Luma's non-commercial terms](sources/luma-license.md). Check the [component list and notices](THIRD_PARTY_NOTICES.md) before contributing or redistributing material. Submit only observations you may share publicly. The snapshot embeds all three texts under `notices` for single-file updates. Distribute the full output of `--with-notices` to keep readable copies beside the snapshot.

## 简体中文

NR Nexus 和管理器共用一份离线 Scene Feed 数据库，记录游戏、图形布局、已测设置，以及 NR、SR 和补帧实际收到的输入。每份报告只覆盖对应的游戏构建、图形 API、运行路径和测试条件。

[数据集扩展约定](docs/datasets.md#简体中文)说明如何复用游戏身份和来源引用，并分别管理各数据集的格式、更新及审核。

[研究覆盖表](docs/Research-Coverage.md)按来源、游戏和字段列出读法。[研究档案](sources/research/)还保留插件暂时无法使用的算法、渲染细节与限制。可查阅[仍待验证的改进方向](docs/Research-Opportunities.md)和[转换方法](docs/upstream.md)。

### 提交报告

1. 先在本地检查导出的 JSON，移除账号、私人路径、硬件标识和令牌。请勿附加日志或诊断包。
2. 可以只保存在本地，也可以在[公开报告表单](../../issues/new?template=report.yml)粘贴一个 JSON 对象。手动提交后，Issue 内容会公开。
3. 选择附带学习规则时，导出文件可能包含每次校准的随机编号和摘要。再次提交同一次结果时请保留原值。编号只关联这项观测，不标识玩家或电脑。
4. 兼容性报告记录实际体验。玩家和维护者提供的独立校准经核实后权重相同。同一玩家的多次独立校准也能积累证据。重复导出、继承缓存或只有 SDK 调用成功都不会加分。

### 审核和发布数据

在仓库根目录使用 Python 3.11 或更新版本运行上方命令。工具只用标准库，可离线运行。[交换包](schema/proposal.schema.json)含一份报告及可选规则候选。[数据格式](schema/catalog.schema.json)定义 Scene Feed v1 记录，命令行工具另行校验记录关联、来源、隐私和版本。

- Issue 工作流只把 JSON 当作数据。人工检查规范化提案和逐字段对照后，把 `SHA256` 换成审核过的摘要。未知游戏先补经审核的游戏记录。如需删除缺乏依据的内容或更正游戏 ID，修改输入后重新检查。
- 第一条 `apply` 只接收报告和候选。按独立证据核实资源绑定、解码和结果后，可用第二种写法逐条确认实证或反证。将 `EVENT_SHA256` 换成 `comparison.json` 列出的事件摘要。多项核证可重复指定 `--verify-calibration`。摘要用于核对事件归属，正确性另行判断。详见[审批与重投方法](docs/upstream.md#字段证据)。
- 在最新已审核版本上应用。若期间已有其他改动合入，用审核过的同一份提案在新基线上重新执行并生成产物。本地写锁避免同时改写文件。每份报告只追加一次，同一 ID 出现不同内容时拒绝合入。若进程中断遗留 `.catalog.lock`，先对照 Git 核实和恢复受影响文件，再移除失效锁。
- 同一游戏、引擎、构建、API、路径和布局下，相同读法逐字段合并独立证据。不同构建或布局可并存。冲突读法保留为独立学习候选，核实绑定、时相、来源和反证后再决定是否确认。提交者自报的置信度、来源和修订历史会被移除。
- `revise` 和 `revoke` 的调用示例见上方英文段落。用实际规则 ID 和当前修订号替换示例值。修订保留前一版摘要。撤回永久覆盖该规则指定修订号及以下版本，重新启用须明确审核更高修订号。
- 编辑命令自动递增 `data/version.json`。手工修改记录时需自行递增。回滚也要使用新的数据版本，并保留既有报告及全部撤回记录。历史对照使用基线分支已发布的快照作为 `previous.json`，首次构建省略此参数。
- 同一个拉取请求同时审核 `data/` 和 [dist/scene-feed.json](dist/scene-feed.json)。仓库维护者应为 `main` 配置人工批准和目录校验。合入工作流复核已跟踪的 UTF-8 快照并生成 Wiki 草稿。同步到 Nexus 现有 Wiki 单独执行。详见[实测和 Wiki 指南](docs/nexus.md)及[上游提取说明](docs/upstream.md)。

### 许可

[MIT 条款](LICENSE)仅适用于其中指明的原创部分。源自 Luma 的工具、规则及其生成数据沿用 [Luma 非商业许可](sources/luma-license.md)。贡献或分发前请核对[组件清单和第三方声明](THIRD_PARTY_NOTICES.md)，只提交有权公开分享的观察记录。单文件更新通过 `notices` 内嵌三份原文，分发快照时请保留 `--with-notices` 生成的完整目录及许可文件。
