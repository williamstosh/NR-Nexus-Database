# Dataset extension contract / 数据集扩展约定

[English](#english) · [简体中文](#简体中文) · [README](../README.md)

## English

Scene Feed is the only runtime dataset here today. The following ownership and compatibility rules apply when another dataset has a real consumer. They require no new service, registry, client dependency or change to an existing file.

### Share identity and provenance

| Concern | Common reference | Owned by each dataset |
| --- | --- | --- |
| Game | One stable `game_id`, names, aliases and platform-qualified identifiers. Track executable basenames with their game and platform. | Applicable builds, supported features, tested settings and their evidence. |
| Source | Project, revision, file or symbol, relevant dependency revisions, license, credit and evidence reference. | Extractor and fact versions, meaning, applicability, confidence and limitations. |
| Result | Explicit links to the game and the source revision used to produce the result. | Research facts, algorithms, runtime records, reports, review decisions and withdrawals. |

Today [game profiles](../data/games/) combine identity with Scene Feed details. Edit the identity once. The [alias map](../sources/profile-aliases.json) already links names such as `迷失` to `stray` during research. Keep the ID across renames and builds. Preserve historical references when correcting a mapping. A shared executable, an ambiguous title or a missing store ID cannot establish identity alone. Store build IDs and executable file versions describe different things.

The [current builder](../tools/catalog.py) includes every profile under `data/games/` in Scene Feed. If another dataset needs games outside that list, move the common identity fields to one editable source at that point. Join the fields by ID at build time, record the source revision and include only the games each dataset needs. Preserve existing IDs and reproduce the same v1 snapshot for unchanged inputs. A subsequent name correction affects only projections that include it.

Engine or version observations retain their applicable builds. Scene Feed's `apis`, `routes`, `settings` and `rule_ids` belong to its projection. Another dataset can describe a game without asserting Scene Feed support. Generic Scene Feed rules with `game_id: null` keep working without a profile.

### From evidence to a release

1. **Record facts once.** Follow the [source pins](../sources/community-revisions.json) and [research index](../sources/research-index.json) back to [jobs and facts](../sources/research/). Each dataset can express its own observations, dependencies and methods, including findings with no reader yet. Keep source credibility distinct from verified consumer behavior.
2. **Project independently.** Reuse the [incremental research](../tools/research.py) and [projection](../tools/project_research.py) approach where appropriate. Revisit affected facts when sources or dependencies change, evidence conflicts or meaning is missing. A reader change can reprocess existing facts. Track the input revisions, converter version, resulting records and unmapped findings. Apply the licenses of the actual inputs to each output.
3. **Review contributions in context.** Accept a report separately from a proposed rule. A one-click private inbox is under development for already saved anonymous Scene Feed observations. Retain preview, redaction and explicit submission; see [private intake and review](intake-review.md). Reuse inspection, reviewed digests, replay against the latest base and deterministic builds where useful. Use the receiving dataset's evidence policy. Neither a report ID nor an accepted observation in another dataset grants confidence here.
4. **Publish a self-contained view.** Include applicable records, references, notices and the offline baseline. Leave research archives and private learning files out of the download. Update only outputs whose content changes. A consumer can continue offline without fetching other datasets.

### Compatibility boundaries

A dataset name scopes its object IDs, versions, evidence and withdrawals. Cross-dataset references specify the dataset, object and revision. This convention adds no key to existing Scene Feed JSON.

| Boundary | Scene Feed today | For a future dataset |
| --- | --- | --- |
| Format and history | [Catalog schema](../schema/catalog.schema.json) v1, [data version](../data/version.json), per-rule revisions and append-only reports. | Choose a schema, version sequence, revision policy and compatibility checks independently. A released version identifies immutable content. |
| Delivery | [Single snapshot](../dist/scene-feed.json), bundled by Nexus and NNM. The URL below is configured for this JSON format. | Own the package, offline baseline and download URL. Publish incompatible formats separately. Never redirect existing clients to a manifest. |
| Local state | Nexus and NNM share `scene-feed.json`, `scene-feed.etag` and the writer lock. Nexus keeps local evidence in `Learned/`. | Isolate cache files, validators, update timing, locks and local evidence. An update failure affects only that dataset. |
| Intake | The [private intake candidate](intake-review.md) receives dataset-scoped fragments. The [report form](../.github/ISSUE_TEMPLATE/report.yml), [v1 proposal](../schema/proposal.schema.json) and [review workflow](../.github/workflows/review.yml) accept Scene Feed reports without a dataset key. | Give the submission a distinct destination and matching validator and reviewer. The current workflow also matches `"schema_version"` in Issue text. Disambiguate that routing before sharing the inbox. |
| Correction | The [build check](../.github/workflows/catalog.yml) compares the previous snapshot. A rollback advances the data version, retains reports and honors [withdrawals](../data/revocations.json) through the specified rule revision. | Own the withdrawal scope, review history and rollback policy. Restoring an older payload must respect later withdrawals. A decision cannot revoke another dataset's objects. |

`https://raw.githubusercontent.com/williamstosh/NR-Nexus-Database/main/dist/scene-feed.json`

### When to change storage

The current 16 MiB limit applies per Scene Feed file or response. It does not bound process memory or the sum of learning files. Measure cold and warm startup, peak and steady memory, update and merge costs, time to first correct use and frame-time tails before changing storage. Compare many archived builds with one large active file.

If lookup dominates, derive indexes from the same records. If parsing or transfer dominates, a separate versioned endpoint could group shared rules, game-specific records and reports into independently fetched parts. Activate a consistent revision with its notices and withdrawals, keep the last compatible offline copy and preserve learning evidence. Keep v1 intact. Avoid per-frame catalog scans and age-based deletion.

## 简体中文

当前只有 Scene Feed 运行数据集。下列约定说明将来有其他实际消费者时，如何分配维护职责并兼容现有客户端。现阶段无需新增服务、数据集注册清单、客户端依赖或改动数据文件。

### 共用身份与来源

| 对象 | 共用依据 | 各数据集自行维护 |
| --- | --- | --- |
| 游戏 | 稳定的 `game_id`、名称、别名、带平台的商店标识。EXE 文件名需保留所属游戏和平台。 | 适用构建、支持能力、实测设置及依据。 |
| 来源 | 项目、修订、文件或符号、相关依赖版本、许可、署名和证据引用。 | 提取器与事实版本、语义、适用范围、可信度和局限。 |
| 结果 | 明确关联所用的游戏身份和来源修订。 | 研究事实、算法、运行记录、验证报告、审核结论及撤回。 |

现有[游戏档案](../data/games/)同时保存身份与 Scene Feed 信息。身份只维护一份。研究工具已通过[别名表](../sources/profile-aliases.json)将 `迷失` 等名称关联到 `stray`。改名或更新游戏构建时沿用原 ID，纠正映射时保留历史引用。共用 EXE、标题歧义或商店标识缺失时，单凭这项信息无法确定游戏身份。商店构建号与 EXE 文件版本分别记录。

[现行构建工具](../tools/catalog.py)会把 `data/games/` 下的所有档案纳入 Scene Feed。将来若其他数据集需要单独收录游戏，届时再抽出一份可编辑的共用身份源。构建各数据集时按 ID 关联身份，记录来源修订，只纳入各自需要的游戏。迁移保留既有 ID，原输入不变时复现同一份 v1 快照。此后名称修正只影响引用该名称的产物。

引擎及版本事实保留其适用构建。`apis`、`routes`、`settings` 和 `rule_ids` 属于 Scene Feed 投影。其他数据集收录某款游戏，无须宣称 Scene Feed 支持它。已有 `game_id: null` 通用规则仍可在缺少游戏档案时使用。

### 从证据到发布

1. **事实只记一次。** 由[来源锁](../sources/community-revisions.json)和[研究索引](../sources/research-index.json)追溯到[作业及事实](../sources/research/)。各数据集自主表达观察、依赖和方法，尚无读取器的成果仍保留。来源可信度与消费者实际验证结果分开记录。
2. **独立生成运行数据。** 按需复用[增量研究](../tools/research.py)和[投影](../tools/project_research.py)流程。上游或依赖变化、证据矛盾、语义缺失时定向补研。读取器改进可直接重转已有事实。记录输入修订、转换器版本、输出关联和未映射项，按实际输入保留适用许可。
3. **按所属数据集审核贡献。** 兼容性报告与候选规则分别审核。正在开发一键私有匿名收件，提交已有的场景感知观察；保留预览、脱敏及用户明确提交，见[私有收件和审核](intake-review.md)。按需复用检查、核准摘要、对最新基线重放和可复现构建。按接收方的证据标准裁决，报告编号或其他数据集的认可本身不增加置信度。
4. **独立离线使用。** 各自交付所需记录、引用、许可声明及随包基线。下载包排除研究档案和私人学习文件。只更新内容发生变化的产物，离线使用无需获取其他数据集。

### 兼容边界

对象 ID、版本、证据和撤回均在所属数据集内解释。跨数据集引用明确数据集、对象和修订。这项约定不在 Scene Feed 现有 JSON 中新增字段。

| 边界 | 当前 Scene Feed | 未来数据集 |
| --- | --- | --- |
| 格式与历史 | [运行格式](../schema/catalog.schema.json) v1、[数据版本](../data/version.json)、逐规则修订和追加式报告。 | 独立定义 schema、版本序列、修订策略和兼容检查。已发布的同一版本对应相同内容。 |
| 交付 | Nexus 与 NNM 随包提供[单文件快照](../dist/scene-feed.json)，下方配置地址固定对应这一 JSON 格式。 | 使用独立发布包、离线基线和下载地址。不兼容的格式另设地址，保留老客户端原地址的单文件语义。 |
| 本地状态 | Nexus 和 NNM 共用 `scene-feed.json`、`scene-feed.etag` 和写锁。Nexus 本地证据另存于 `Learned/`。 | 分开管理缓存文件、校验信息、更新时机、锁和本地证据。更新失败只影响对应数据集。 |
| 贡献 | [私有收件候选](intake-review.md)独立接收数据集范围内的分片。[报告表单](../.github/ISSUE_TEMPLATE/report.yml)、[v1 交换格式](../schema/proposal.schema.json)和[审核工作流](../.github/workflows/review.yml)继续接收没有数据集标识的 Scene Feed 报告。 | 区分提交入口、校验器及审核责任。现行工作流也会匹配 Issue 正文中的 `"schema_version"`，共用收件入口前须消除路由歧义。 |
| 纠错 | [构建检查](../.github/workflows/catalog.yml)与前一快照对照。回滚使用新数据版本，保留报告和[撤回记录](../data/revocations.json)，撤回覆盖指定修订及以下版本。 | 独立定义撤回范围、审核历史和回滚策略。恢复旧数据时仍遵守后续撤回，不能连带撤回其他数据集的对象。 |

`https://raw.githubusercontent.com/williamstosh/NR-Nexus-Database/main/dist/scene-feed.json`

### 何时调整存储

现行 16 MiB 上限按 Scene Feed 单文件或单次响应计算。进程内存以及所有学习文件的总容量分别评估。先测冷热启动、峰值及常驻内存、更新及合并成本、首次正确消费和帧时间尾部，区分“历史构建文件多”与“当前文件大”。

若查找耗时突出，可从同一批记录派生索引。若解析或传输占主导，可另设版本化入口，分别按需读取通用规则、游戏记录和报告。启用同一版本的配套数据、许可和撤回信息，保留上次兼容的离线副本及学习证据。保持 v1 兼容，避免每帧扫描全库或按时间自动删除证据。
