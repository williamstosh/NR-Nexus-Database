# Game measurements and local Wiki updates / 游戏实测与 Wiki 本地更新

[English](#english) · [简体中文](#简体中文) · [Game Compatibility](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Game-Compatibility)

## English

For player reports, follow the [submission guide](../README.md#send-a-report). The tools here are for maintainers reviewing local Nexus measurements. They run offline with Python 3.11 or later.

### Import a measurement

1. Keep raw logs, captures, screenshots and game files outside the database. Select one game, build, device, API, route and measurement window. Confirm the actual executable, loaded modules and test settings locally.
2. Run the matching reader on one private JSON receipt. It prints only an allowlist of numbers and a fingerprint of those public values. Identical measurements can share a fingerprint. The report ID identifies a run.
3. Create a new [report](../data/reports/) with a stable ID. Add the projected metrics and evidence key, a short evidence label and reviewed context. Write bilingual notes about the scene and limitations. Copy no raw strings, paths, timestamps identifying a process, personal identifiers or diagnostic archives. Use null for missing values. Check the report and review the diff.
4. Add a [game profile](../data/games/) only if needed. Use executable basenames, the public store app ID and only known engine and API facts. A setting tip cites related evidence. A report never promotes a rule automatically.

```sh
python -B tools/import_nexus.py motion-cold learning-cold-warm.json
python -B tools/import_nexus.py motion-cold learning-cold-warm.json --check-report data/reports/the-forest-20261229-20.json
python -B tools/validate.py
```

| Reader | Input and scope |
| --- | --- |
| `motion-cold`, `motion-warm` | Paired restart receipt. Checks independent processes, matching binary, readback, proof, direction and layout. Timing covers the turn. SR totals cover the DX11 instance. |
| `native-sr`, `present-nr` | One consumption trial with static and turn windows. Uses the native instance success delta or Present NR delta respectively. |
| `static`, `turn` | Final matching window in a run summary. Base and content cadence and mean board power are windowed. Display pairs cover the full trace. |
| `performance-turn` | Last turn in a performance receipt. Content intervals and board power are independent of hardware timestamps. |
| `display`, `hud`, `carrier` | Output writer, HUD binding summary or Carrier receipt. Count complete display pairs and hardware pairs separately. Carrier preserves unknown frame roles. |
| `layers` | Picture Layers off, on and restored. Subtract the two counters within each phase. |
| `camera` | Independent offline replay of a real capture. History matches, camera pairs and phase error do not measure SDK consumption. |

`--check-report` checks the projected subset only. Other fields require review of the corresponding run. Dates in this first import use UTC+8. For Carrier, the API is the source API presented to the bridge. In-process DX11 output to DX12 stays under the native route. The notes identify wrappers. A successful SDK call, a consumer receipt, a hardware timestamp and a visual judgment establish different facts. An unknown DLSS model stays unknown even when a creation hint and a driver override are known.

The Forest [cold](../data/reports/the-forest-20261229-20.json) and [warm](../data/reports/the-forest-20261229-22.json) runs verified [one motion decoder](../data/rules/nexus-the-forest-dx11-motion.json) on Steam build 20229486. Both observed the same DX11 screen layout and R16G16_FLOAT reading with known direction. The temporal pass had no associated depth binding. SR obtained depth separately. TAA is a setting to check. The [intervening loading crash](../data/reports/the-forest-20261229-21.json) occurred before that layout appeared and remains unexplained. The timing samples include other valid layouts, so they cannot isolate a speedup from this rule.

### Generate the existing Wiki page

```sh
python -B tools/wiki.py --out artifacts/Game-Compatibility.md
python -B tools/wiki.py --out artifacts/Game-Compatibility.md --check
python -B tools/wiki.py --base Game-Compatibility.md --out review/Game-Compatibility.md
python -B -m unittest discover -s tests -p "test_wiki*.py"
```

The default [base](nexus-history.md) preserves the published v2.3.0 tables and feedback sections. For a preview with current manual edits, pass the page from the local Wiki checkout as `--base` and compare the draft.

### Sync an existing local Wiki

Replace `../project.wiki` with the existing Wiki checkout. The tool reads its own `Game-Compatibility.md`, inserts or replaces only the two marked sections under the language headings, and leaves every other page alone. Keep manual text outside the `<!-- nexus:… -->` markers. Review the diff for history, feedback links, scope and limitations in both languages.

```sh
python -B tools/wiki.py --sync-wiki ../project.wiki
python -B tools/wiki.py --sync-wiki ../project.wiki --check
```

An up-to-date page is left untouched. Before replacing the file, the tool saves its original bytes under the database's Git-ignored `review/wiki/` directory and checks the page again. If a concurrent edit is detected, review the changes and retry. To undo a sync, use the same checkout and database. Rollback requires an exact match with the installed page and a valid backup. Both `--check` commands are read-only.

```sh
python -B tools/wiki.py --rollback-wiki ../project.wiki --check
python -B tools/wiki.py --rollback-wiki ../project.wiki
```

All commands work offline. Committing the Wiki change and publishing it to the remote Wiki require separate authorization.

## 简体中文

玩家提交见[仓库说明](../README.md#简体中文)。维护者可以用 Python 3.11 或更高版本离线复核本地实测。命令和读取器名称见上方示例。

### 导入实测

1. 原始日志、采集、截图和游戏文件留在数据库仓库之外。一次选取一个游戏、构建、设备、API、路径与采样区间，在本机核对实际进程、加载模块与测试设置。
2. 用对应的读取器处理本地 JSON 回执。输出只含白名单内的数值和据此计算的摘要。同值可以有相同摘要，单次运行用报告 ID 区分。
3. 新建独立的[实测报告](../data/reports/)，填入指标、证据键、简短证据名称和已复核的测试条件，双语记录场景和限制。未知项保留空值。不得导入原始文本、路径、进程时间戳、个人标识或诊断包。用 `--check-report` 核对所提取的字段，其他字段逐项对照原回执。运行校验工具并审阅变更。
4. 按需新增[游戏档案](../data/games/)。仅使用 EXE 文件名、公开商店应用编号及已确认的引擎和 API 信息。设置提示关联实测依据。导入不会自动确认规则。

| 读取器 | 证据范围 |
| --- | --- |
| `motion-cold`、`motion-warm` | 独立进程冷暖启动，核对二进制、保存值、当次确认、方向和布局。计时取转镜窗口，SR 计数取 DX11 实例。 |
| `native-sr`、`present-nr` | 同一试验的静止与转镜窗口，分别提取原生 SR 实例成功增量或呈现阶段 NR 增量。 |
| `static`、`turn` | 最后一个对应窗口的基础帧率、内容帧率和整卡平均功耗。双相显示组数按整段采集统计。 |
| `performance-turn` | 性能回执末次转镜的内容帧间隔和整卡功耗，硬件显示另核。 |
| `display`、`hud`、`carrier` | 输出、界面绑定或 Carrier 回执。完整显示组与双相硬件组分别统计，保留未知帧类型。 |
| `layers` | 画面分层关闭、开启、还原，各段只取本段首尾计数差。 |
| `camera` | 实机采集后的独立离线回放。历史匹配数、有效相机图像对与相位误差不计为 SDK 消费。 |

首批实测按 UTC+8 记日期。Carrier 记录接入桥接端的源 API。同进程 DX11 转 DX12 输出仍属同进程路径。转换层见报告说明。SDK 成功、实际消费、硬件显示和人工观感分列。只看到 DLSS 创建提示与驱动覆盖时，实际模型保留未知。

《森林》Steam 构建 20229486 的[冷启动](../data/reports/the-forest-20261229-20.json)与[暖启动](../data/reports/the-forest-20261229-22.json)均确认同一 DX11 屏幕布局、R16G16_FLOAT [运动读法](../data/rules/nexus-the-forest-dx11-motion.json)与方向。该时域阶段没有关联深度绑定，SR 从其他途径得到深度。TAA 只作检查建议。[中间一次加载崩溃](../data/reports/the-forest-20261229-21.json)发生在命中此布局之前，原因未明。计时还包含其他有效布局，无法单独归因于此规则。

### 生成原 Wiki 页面

默认[底稿](nexus-history.md)保留 v2.3.0 兼容表和原反馈入口。预览当前手写内容与新数据合并后的效果时，用 `--base` 传入本地 Wiki 的页面，另存草稿并核对差异。

### 同步已有的本地 Wiki

将上方命令中的 `../project.wiki` 换成已有的 Wiki 检出目录。`--sync-wiki` 直接读取该目录的 `Game-Compatibility.md`，仅在两个语言标题下插入或替换标记区块，其他页面保持不动。手写内容请保留在 `<!-- nexus:… -->` 标记之外。核对两种语言中的历史表格、反馈链接、适用范围和限制。

内容一致时不重写。替换前，工具将原文件逐字节备份至数据仓中 Git 忽略的 `review/wiki/`，并再次核对页面。检测到同期修改时会停止，请先核对差异再重试。使用同一检出目录和数据仓执行 `--rollback-wiki` 可回退，前提是当前页面与同步结果完全一致且备份校验通过。两种命令加 `--check` 均只读。

所有命令均离线执行。提交 Wiki 改动和发布到远程 Wiki 分别需要另行授权。

## Source / 来源

[Original Nexus Wiki page / 原 Wiki 页面](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Game-Compatibility) · v2.3.0 · Git blob `76d1fc11d88d42adc6b87b966833930d17ed0fe0`. The snapshot in `nexus-history.md` preserves the project documentation. Game observations and profile identifiers are factual summaries. See the [database notices](../THIRD_PARTY_NOTICES.md) for third-party sources.
