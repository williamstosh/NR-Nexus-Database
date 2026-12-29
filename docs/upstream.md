# Upstream scene bindings / 上游场景绑定

[English](#english) · [简体中文](#简体中文) · [Licenses / 许可](../THIRD_PARTY_NOTICES.md)

## English

The database stores reviewed readings for bounded Nexus readers. It runs no external code or
shaders. Use Python 3.11+ in the repository root. The catalog build and these checks work offline.

```sh
python -B tools/upstream.py verify
python -B -m unittest discover -s tests -p "test_upstream*.py"
```

| Classification | Interpretation and current evidence |
| --- | --- |
| direct | An exact DX11 temporal binding can identify a slot. [Stray](../sources/stray.json) and [Visage](../sources/visage.json) have separate TAA and TAAU shaders. [The Bridge Curse](../sources/ue4-observations.json) has confirmed color, history and depth slots. |
| algorithm | [Luma](../sources/luma.json) classifies resources of UE4 TAA candidates. [MFG Unlocker](../sources/dash.json) recognizes the Dunia frame pair. Its private compute slots belong to its composer. |
| hint | Engine-family motion readings require image verification. [RenoDX MFG Unlock](../sources/mavis.json) incorporates an earlier MFG Unlocker. FromSoftware uses NDC in that port and picture height in the newer source. |
| blocked | An unsupported reading stays out of the executable fields. The Bridge Curse had no object-velocity samples in two independent replays. |

A confirmed slot still needs a matching game, API, route, full shader identity, declared slots,
view formats and valid current resources. Camera reconstruction, history continuity and the
decision to replace a pass remain with the runtime. The two independent hash families use the
full DXBC. A CRC32 and an FNV-1a result are separate keys. A shader length recorded in `match`
describes the observation. The structural key excludes pool dimensions and addresses.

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
| blocked 不可转换 | 未得到支持的读法不进入可执行字段。女鬼桥的两次独立回放均未取得有效物体速度样本。 |

已确认的槽位仍要求游戏、API、路径、完整着色器身份、声明、视图格式和当前帧资源实际匹配。相机重建、历史连续性、是否替换 Pass 仍由运行时负责。CRC32 和 FNV-1a 对完整 DXBC 分别计算，使用不同键。`match` 中的着色器长度描述样本，结构键排除资源池尺寸与地址。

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
