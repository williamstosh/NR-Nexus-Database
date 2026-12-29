# Game compatibility / 游戏兼容性

[Home](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Home) · [GPU and feature compatibility](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Compatibility) · [English](#english) · [简体中文](#简体中文)

## English

Selected developer-tested configurations on RTX 5090 D. Earlier version results are retained; each newer result identifies the tested route or release candidate. Community results on different GPUs are welcome.

| Game | API | Documented result | Status |
| --- | --- | --- | --- |
| The Witcher 3 | DX12 | Native Dynamic MFG 4×→3×→4×; targeted NR and HDR/FG tests; v2.1.0 development: dual NR and 2× XeSS-FG / Streamline with FrameView telemetry; v2.1.0: native DLSS-G input → Intel SDK XeSS-FG 3×, physical NR off/on verified (195 complete display groups); v2.2.0 integrated candidate: 50 physically joined native FG groups and NR off/on; v2.3.0 final ordinary candidate: 364 complete 3× display groups, including 260 with strict dual physical association; NR off/on and normal exit | ✅ Developer-tested |
| Stray | DX11 Bridge | Luma input, independent XeSS-FG and 67% Foveated NR on selected routes; v2.1.0: XeSS-FG / Streamline 3×, physical NR off/on verified (174 complete display groups); v2.2.0 integrated candidate: 241 physically joined 3× groups and NR off/on; v2.3.0 final ordinary candidate: 408 complete 3× groups, including 274 with strict dual physical association, NR off/on and normal exit | ✅ Developer-tested |
| Sword and Fairy 7 | DX12 | Independent XeSS-FG generated frames using game motion/depth | ✅ Developer-tested |
| The Bridge Curse: Road to Salvation | DX11 / DX12 | Selected XeSS-FG tests; DX12 ReShade 6.9.0 and RTSS 7.3.7 compatibility test; v2.3.0 High 4× DirectML vs CUDA same-scene [measured comparison](https://github.com/williamstosh/DLSS5-NR-Nexus/blob/v2.3.0/docs/VFG_PORTABLE.md) | ✅ Developer-tested |
| Baldur's Gate 3 | Vulkan | v2.0.0: 3× and NR on/off confirmed; v2.1.0 development: Render, Render → After SR, After SR → Present, independent working sizes; v2.1.0: dual-pass NR + XeSS-FG / Streamline 3×, physical NR off/on verified (70 complete display groups); v2.2.0 integrated candidate: 69 physically joined 3× groups and NR off/on; v2.3.0 final ordinary candidate: 94 complete 3× groups, including 72 with strict dual physical association; NR off/on and normal exit | ✅ Developer-tested |
| Like a Dragon: Infinite Wealth | DX12 | Native FSR 3.0 FG input to Streamline; 3× confirmed; dynamic switching tested | ✅ Developer-tested |
| Luto | DX12 | Native DLSS render-ratio settings and compatible FSR-to-DLSS input | ✅ Developer-tested |
| Mafia: Definitive Edition | DX11 | Independent FG in menus and pre-rendered cutscenes; Frayxel-FG enhanced HUD protection independently verified, player confirmed menu ghosting resolved | ✅ Developer-tested |
| Lost Records: Bloom & Rage | DX12 | Native DLSS-G 2× and dual-pass NR toggle tested in earlier build | ✅ Developer-tested |
| vkQuake / LibreQuake | Vulkan | Three HDR algorithms without FG; HAnS with Frayxel-FG / Streamline 3×; RenoFX/HAnS on Radeon iGPU | ✅ Developer-tested |
| Phantom Blade Zero | DX12 | Startup and local save play; native DLSS-G to XeSS-FG / Streamline 3×, 316/316 complete groups | ✅ Developer-tested |
| Cyberpunk 2077 | DX12 | Native DLSS-G 4× with RenoFX and HAnS HDR10; TrueHDR fell back in that run; corrected TrueHDR still needs game retest | ✅ Developer-tested (RenoFX/HAnS) |
| Red Dead Redemption 2 | Vulkan | v2.1.0 development: NR initialization fix with RenoDX HDR and After SR; separate loading crash remains pending | ✅ Developer-tested (NR fix) |

### v2.3.0 early APIs / 32-bit game coverage

| Game | Actual API → route | Observed result | Status |
| --- | --- | --- | --- |
| Tomb Raider II (original Venice demo) | x86 Direct3D (DX5) → dgVoodoo2 → Carrier | Actual Venice game level, 466/466 NR evaluations; 209 hardware base frames in 7 seconds. Normal exit verified in follow-up. | ✅ Developer-tested |
| Tomb Raider IV: The Last Revelation (1999) | x86 Direct3D 6.1 → dgVoodoo2 → Carrier | Original 640×480 game with NR; 209 hardware base frames in 7 seconds (~30 FPS), 439/439 NR evaluations, normal exit. | ✅ Developer-tested |
| Cave Story (original Japanese version) | DirectDraw → dgVoodoo2 → Carrier | 4K output; 296 hardware display receipts in 6 seconds. | ✅ Developer-tested output |
| Unreal Tournament (348 demo) | Direct3D 7 / Glide 2 → dgVoodoo2 → Carrier | 4K output with 416 hardware display receipts in each renderer sample. | ✅ Developer-tested |
| Live for Speed 0.2F | DX8 → d3d8to9, DXVK or dgVoodoo2 | All three wrapper routes exercised; 9Ex with source depth + flow used SR 1024×768→2880×2160, 562 hardware base frames. | ✅ Developer-tested |
| Just Cause 2 | x86 DX10.1 → DX11 interop → Carrier | Present DLSS SR consumed optical flow + game depth, 1920×1080→3840×2160 (game benchmark 119.97 FPS); independent 4K NR + Streamline VFG 2× sample: 1195 hardware frames in 10 seconds, median / P95 PCL 40.51 / 49.19 ms. Original game exit hang also reproduced; protected exit and restoration. | ✅ Developer-tested |
| Batman: Arkham City GOTY | x86 DX9 / DX11 → Carrier | DX11 native-depth + optical-flow SR 1080p→4K + RenoFX + VFG 2×, 1192 hardware frames in 10 seconds; DX9 SR used flat depth because offscreen depth could not be reliably associated with final color. | ✅ Developer-tested with limitation |
| Portal 2 | x86 DX9Ex / built-in Vulkan → Carrier | Both renderer routes ran at forced borderless 4K/120 Hz in an actual laser room, 99-second refresh-mode samples unchanged; Streamline VFG 3×, 1189 hardware display receipts each. Local RHI Full/Core/Bridge install/update/output/uninstall verified; normal exit of final built-in Vulkan run not established because of an overlay recognition issue. Integration not yet public. | ✅ Developer-tested |
| Xonotic | x86/x64 OpenGL/WGL → Carrier | x86 game depth + flow consumed by Present SR, 640×360→1920×1080. 4K/120 Hz NR + HDR + Streamline VFG 2× yielded 1191/1192 hardware frames in separate x86/x64 samples; both SDL bitness routes tested forced borderless. | ✅ Developer-tested |
| DOOM 3 (Xbox PC edition) | x64 OpenGL/WGL → Carrier | 4K main menu NR + RenoFX HDR10 + Streamline VFG 2×: 2155 hardware frames in 18 seconds, 120 FPS, 1% low 116.05 FPS, frame interval P95 8.35 ms, PCL median/P95 40.23/46.90 ms; normal exit. No combat or SR validation in this run. | ✅ Developer-tested (main menu) |
| Tomb Raider (2013) | x86 DX11 → Carrier | NR + VSR 1080p→4K + TrueHDR + Streamline VFG 2×, 598 base + 598 generated hardware frames, 120 FPS and 1% low 116.11 FPS. Separate game-depth + optical-flow Present DLSS SR 1080p→4K + NR + RenoFX + Streamline VFG 2×: 1195 hardware frames; both normal exits. Published v2.3.0 same-scene 4K XeSS-FG 3×: Intel SDK compatibility 119.68 FPS (402/402 groups), Streamline 119.92 FPS (403/403 groups), both normal exits. | ✅ Developer-tested |

**Other actual GPU validation (not game results):** a 32-bit DX12 test program through the Carrier produced HAnS SDR→HDR10 output, 479 hardware base frames in 8 seconds (59.999 FPS). See [32-bit long-run and queue/latency measurements](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.3.0).

Crysis original launcher/game startup also failed without Nexus in the tested installation; this is not a confirmed Nexus regression. Different versions and renderers need further verification.

Measured display receipts establish the specific output tests, not subjective moving-image quality or every GPU/feature combination. [v2.3.0 release details](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.3.0) · [Bridge route and setup](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Compatibility#en-legacy-bridge)

[Guide evidence](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/User-Guide) · [v2.2.0 release evidence](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.2.0) · [v2.1.0 release evidence](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.1.0) · [v2.0.0 release evidence](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.0.0)

### Submit your compatibility results

Report via [GitHub Issues](https://github.com/williamstosh/DLSS5-NR-Nexus/issues).

| Field | Requested detail |
| --- | --- |
| Game/API | Name, EXE, bitness, actual rendering API and wrapper (if any) |
| GPU and driver | GPU model, driver version; render GPU for mixed systems |
| Software | Nexus, ReShade and game runtime versions; RHI/manual installation |
| NR/SR/FG | NR pass count/location, FG algorithm, input, output route |
| Multiplier | Fixed or Dynamic; requested and actual displayed multiplier |
| Measurements | Displayed FPS, base FPS, 1% LOW, frame time, PCL if available |
| Result | Works / partial / fails; switching, stutter, ghosting, flicker, crash |
| Evidence | Repro steps and redacted diagnostics; do not include private data |

## 简体中文

下表记录 RTX 5090 D 开发者实测的具体游戏和配置；保留较早版本的有效结果，新实测注明实际路线或发布候选。欢迎不同显卡的玩家提交实测结果。

| 游戏 | API | 已公开实测结果 | 状态 |
| --- | --- | --- | --- |
| 巫师 3 | DX12 | 原生动态倍率 4×→3×→4×；部分 NR、HDR／FG 路径；v2.1.0 开发阶段：双层 NR、2× XeSS-FG／Streamline 与 FrameView 监视器对照；v2.1.0：原生 DLSS-G 输入 → Intel SDK XeSS-FG 3×，真实基础帧 NR 开关验证通过（195 组完整送显）；v2.2.0 整合候选：50 组实际关联原生补帧及 NR 开关核验；v2.3.0 最终普通候选：364 组完整 3×，其中 260 组严格双连接；NR 开关与正常退出 | ✅ 开发者实测 |
| 迷失（Stray） | DX11 Bridge | Luma 输入、独立 XeSS-FG、部分 67% 注视区域 NR 路径；v2.1.0：XeSS-FG / Streamline 3×，真实基础帧 NR 开关验证通过（174 组完整送显）；v2.2.0 整合候选：241 组实际关联 3× 帧组及 NR 开关核验；v2.3.0 最终普通候选：408 组完整 3×，其中 274 组严格双连接；NR 开关与正常退出 | ✅ 开发者实测 |
| 仙剑奇侠传七 | DX12 | 独立 XeSS-FG 实际使用游戏运动矢量与深度生成帧 | ✅ 开发者实测 |
| 女鬼桥：开魂路 | DX11／DX12 | 部分 XeSS-FG 验证；DX12 ReShade 6.9.0 + RTSS 7.3.7 兼容性实测；v2.3.0 高档 4× DirectML 与 CUDA [同场性能实测](https://github.com/williamstosh/DLSS5-NR-Nexus/blob/v2.3.0/docs/VFG_PORTABLE.md) | ✅ 开发者实测 |
| 博德之门 3 | Vulkan | v2.0.0：实显 3× 和 NR 开关；v2.1.0 开发阶段：超分前、超分前→超分后、超分后→呈现及独立工作尺寸；v2.1.0：双 Pass NR + XeSS-FG / Streamline 3×，真实基础帧 NR 开关验证通过（70 组完整送显）；v2.2.0 整合候选：69 组实际关联 3× 帧组及 NR 开关核验；v2.3.0 最终普通候选：94 组完整 3×，其中 72 组严格双连接；NR 开关与正常退出 | ✅ 开发者实测 |
| 如龙 8 | DX12 | 原生 FSR 3.0 FG 输入至 Streamline；实显 3× 和动态切换 | ✅ 开发者实测 |
| Luto | DX12 | 原生 DLSS 输入比例调整及兼容 FSR 转 DLSS | ✅ 开发者实测 |
| Mafia: Definitive Edition（黑手党：最终版） | DX11 | 菜单和预渲染过场独立补帧；Frayxel-FG 增强 HUD 保护独立验收，玩家确认所报菜单拖影消失 | ✅ 开发者实测 |
| Lost Records: Bloom & Rage | DX12 | 较早版本实测原生 DLSS-G 2× 及双层 NR 开关 | ✅ 开发者实测 |
| vkQuake／LibreQuake | Vulkan | 关闭补帧下三种 HDR 算法；HAnS + Frayxel-FG／Streamline 3×；Radeon 集显 RenoFX／HAnS | ✅ 开发者实测 |
| 影之刃零 | DX12 | 启动、本地读档游玩；原生 DLSS-G 转 XeSS-FG／Streamline 3×，316/316 完整帧组 | ✅ 开发者实测 |
| 赛博朋克2077 | DX12 | 游戏原生 DLSS-G 4× 搭配 RenoFX、HAnS HDR10；该次 TrueHDR 回退，修正后待游戏复验 | ✅ 开发者实测（RenoFX／HAnS） |
| 荒野大镖客：救赎 2 | Vulkan | v2.1.0 开发阶段：RenoDX HDR＋超分后 NR 初始化崩溃修复；独立载档崩溃待确认 | ✅ 开发者实测（NR 修复） |

### v2.3.0 早期 API 与 32 位游戏实测

| 游戏 | 实际 API → 路线 | 已核实结果 | 状态 |
| --- | --- | --- | --- |
| 古墓丽影 2（原版 Venice 演示） | 32 位 Direct3D（DX5）→ dgVoodoo2 → Carrier | 原版 Venice 实际关卡，466/466 次 NR 执行；7 秒 209 张硬件实显基础帧；后续验证正常退出。 | ✅ 开发者实测 |
| 古墓丽影 4：最后的启示（1999） | 32 位 Direct3D 6.1 → dgVoodoo2 → Carrier | 原版 640×480 画面开启 NR；7 秒 209 张硬件实显基础帧（约 30 FPS），439/439 次 NR 执行，正常退出。 | ✅ 开发者实测 |
| Cave Story（原版日文版） | DirectDraw → dgVoodoo2 → Carrier | 4K 输出，6 秒 296 张硬件实显回执。 | ✅ 已验证输出 |
| 虚幻竞技场（348 演示版） | Direct3D 7／Glide 2 → dgVoodoo2 → Carrier | 4K 输出，两种渲染器样本各 416 张硬件实显回执。 | ✅ 开发者实测 |
| Live for Speed 0.2F | DX8 → d3d8to9、DXVK 或 dgVoodoo2 | 三种转换路线均实测；9Ex 路径使用源深度＋光流进行 1024×768→2880×2160 超分，562 张硬件实显基础帧。 | ✅ 开发者实测 |
| 正当防卫 2 | 32 位 DX10.1 → DX11 互操作 → Carrier | Present DLSS 超分实际使用光流和游戏深度，1920×1080→3840×2160（游戏内基准 119.97 FPS）；独立 4K NR＋Streamline VFG 2× 样本 10 秒 1195 张硬件实显帧，PCL 中位／P95 为 40.51／49.19 ms。原版退出挂起也已复现，受保护结束并还原。 | ✅ 开发者实测 |
| 蝙蝠侠：阿卡姆之城 GOTY | 32 位 DX9／DX11 → Carrier | DX11 原生深度＋光流 SR 1080p→4K＋RenoFX＋VFG 2×，10 秒 1192 张硬件实显帧；DX9 超分因离屏深度与最终画面无法可靠关联而使用平面深度。 | ✅ 开发者实测（有限制） |
| 传送门 2 | 32 位 DX9Ex／内置 Vulkan → Carrier | 两条路线均在实际激光关卡强制无边框 4K／120 Hz，99 秒采样刷新模式无变动；Streamline VFG 3× 各采到 1189 张硬件实显回执。匹配 Full/Core/Bridge 本地 RHI 安装、更新、输出及卸载通过；最后一轮内置 Vulkan 因识别工具受叠层干扰，尚未取得正常退出证据，集成尚未公开。 | ✅ 开发者实测 |
| Xonotic | 32／64 位 OpenGL/WGL → Carrier | 32 位 Present 超分实际使用游戏深度＋光流，640×360→1920×1080；双位数分别进行 4K120 NR＋HDR＋Streamline VFG 2× 实测，1191／1192 张硬件实显帧；另验 SDL 双位数强制无边框。 | ✅ 开发者实测 |
| DOOM 3（Xbox PC 版） | 64 位 OpenGL/WGL → Carrier | 主菜单 4K NR＋RenoFX HDR10＋Streamline VFG 2×，18 秒 2155 张硬件实显帧，120 FPS、1% Low 116.05 FPS、帧间隔 P95 8.35 ms、PCL 中位／P95 40.23／46.90 ms，正常退出；本轮未验证战斗和 SR。 | ✅ 开发者实测（主菜单） |
| 古墓丽影（2013） | 32 位 DX11 → Carrier | NR＋1080p→4K VSR＋TrueHDR＋Streamline VFG 2×，598 张基础帧＋598 张生成帧，120 FPS、1% Low 116.11 FPS。另有原生深度＋光流 Present DLSS SR 1080p→4K＋NR＋RenoFX＋Streamline VFG 2×，1195 张硬件实显帧；两轮正常退出。正式 v2.3.0 同场 4K XeSS-FG 3×：Intel SDK 兼容排帧 119.68 FPS（402/402 完整组），Streamline 119.92 FPS（403/403 完整组），均正常退出。 | ✅ 开发者实测 |

**其他真实 GPU 验证（非游戏实测）：** 32 位 DX12 测试程序通过 Carrier 执行 HAnS SDR→HDR10，8 秒 479 张硬件实显基础帧（59.999 FPS）。另见[32 位长期运行与队列／延迟实测](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.3.0)。

当前本机的《孤岛危机》原版无 Nexus 启动也失败，尚未确认是 Nexus 回归；其他版本及渲染器待验。

上述实显回执反映具体输出测试，动态画质人工观感及不同 GPU、功能组合另行验证。[v2.3.0 发布说明](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.3.0) · [Bridge 接入与安装](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Compatibility#zh-legacy-bridge)

[玩家手册依据](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/User-Guide) · [v2.2.0 实测记录](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.2.0) · [v2.1.0 实测记录](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.1.0) · [v2.0.0 实测记录](https://github.com/williamstosh/DLSS5-NR-Nexus/releases/tag/v2.0.0)

### 提交兼容性反馈

欢迎在 [GitHub Issues](https://github.com/williamstosh/DLSS5-NR-Nexus/issues) 反馈。

| 项目 | 建议填写 |
| --- | --- |
| 游戏与 API | 游戏名、EXE、位数、实际渲染 API 与兼容层（如有） |
| 显卡和驱动 | GPU 型号、驱动版本；混合显卡注明实际渲染卡 |
| 软件版本 | Nexus、ReShade、游戏 Runtime 版本，RHI／手动安装 |
| NR／SR／补帧 | NR 层数与处理位置、补帧算法、输入、送显方式 |
| 倍率 | 固定／原生动态；请求与实际送显倍率 |
| 性能指标 | 实显帧率、基础帧、1% LOW、帧间隔、PCL（如有） |
| 结果 | 正常／部分可用／失败；热切、卡顿、拖影、闪烁、崩溃 |
| 依据 | 复现步骤和脱敏诊断，不上传隐私数据 |
