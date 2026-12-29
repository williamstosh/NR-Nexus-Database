# Game compatibility / 游戏兼容性

[Home](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Home) · [GPU and feature compatibility](https://github.com/williamstosh/DLSS5-NR-Nexus/wiki/Compatibility) · [English](#english) · [简体中文](#简体中文)

## English

<!-- nexus:en:start -->
### Scene Feed test results

Each row covers one test. **dev** marks a development build, including locally compiled Release builds. Read the inputs after each feature as **motion/depth**. A dash means unknown. Content FPS counts output frames. Hardware pairs have display timestamps for both a base and a generated frame. SDK success alone cannot confirm display or picture quality.

GPU and driver · NVIDIA GeForce RTX 5090 D · 621.47

| Game and route | Input → output | NR / SR / FG | Observations and limits | Measurements |
| --- | --- | --- | --- | --- |
| **Baldur's Gate 3**<br>Vulkan · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV32<br>Game build 27290467 | 2560×1440 → 3840×2160 | NR · OK · game/game<br>SR · OK · DLSS SR<br>FG · Off | Native DLSS SR succeeded at 1440p input. NR used game motion and depth at the sample endpoints, including after switching to Lite. Creation hint K. Actual model unknown.<br><sub>baldurs-gate-3-20261228-d32a</sub> | — |
| **Baldur's Gate 3**<br>Vulkan · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV39<br>Game build 27290467 | 3840×2160 → 3840×2160 | NR · OK · NVOF/found<br>SR · OK · DLAA · NVOF/found<br>FG · Off | Game DLSS off. Present DLAA and NR used NVOF and discovered D24S8 depth at all six endpoints. Motion was missing during part of warm-up.<br><sub>baldurs-gate-3-20261228-n39a</sub> | — |
| **Cave Story (original Japanese version)**<br>DX11 · Carrier<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 426d30bc | — → 3840×2160 | NR · OK · rebuilt/flat<br>SR · Off<br>FG · Off | Original DirectDraw via dgVoodoo2. Picture Layers off, on and off again produced 0, 16 and 0 layer bindings. No game depth. This tests layer use, not image quality.<br><sub>cave-story-20261229-layers05</sub> | — |
| **Just Cause 2**<br>DX10 · Carrier<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV59<br>Game build 251893 | — → 3840×2160 | NR · Partial · mixed/found<br>SR · Off<br>FG · Partial · XeSS-FG · mixed/found | DX10.1 benchmark. For both NR and XeSS-FG, 35 frames used reconstructed motion and 563 used optical flow. All used game depth. The game hung on exit and needed a protected stop.<br><sub>just-cause-2-20261228-cjc02</sub> | 119.998 display FPS |
| **Portal 2**<br>DX9Ex · Carrier<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV54<br>Game build 27196539 | — → 3840×2160 | NR · OK · NVOF/found<br>SR · Off<br>FG · OK · XeSS-FG · NVOF/found | MSAA off. NR and XeSS-FG each used optical flow and real depth for 598 frames in the laser room. There were 596 complete base and generated display pairs.<br><sub>portal-2-20261228-9ex07</sub> | 119.7 display FPS<br>444.1 board W<br>596 display pairs |
| **Portal 2**<br>Vulkan · Carrier<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV59<br>Game build 27196539 | — → 3840×2160 | NR · OK · rebuilt/found<br>SR · Off<br>FG · OK · XeSS-FG · rebuilt/found | Built-in DXVK with 4× MSAA. NR and XeSS-FG each used reconstructed motion and game depth for 597 frames. One hardware timestamp had an unknown frame type. Jitter was unverified.<br><sub>portal-2-20261228-vk07</sub> | 119.697 display FPS<br>455.76 board W |
| **Resident Evil 4 (2023)**<br>DX12 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV r24-r25<br>Game build 22377325 | 2560×1440 → 3840×2160 | NR · OK · found/found<br>SR · OK · DLSS SR · found/found<br>FG · OK · XeSS-FG · found/found | Scene Feed on. XeSS-FG used scene motion and depth in all 957 groups. The short turn lasted 1.78 s. The SDK did not report the DLSS model.<br><sub>resident-evil-4-20261229-r24</sub> | 58.006 base FPS<br>116.016 content FPS<br>9.794 content P95 ms<br>441.222 board W |
| **Resident Evil 4 (2023)**<br>DX12 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV r24-r25<br>Game build 22377325 | 3840×2160 → 3840×2160 | NR · OK · NVOF/flat<br>SR · OK · DLAA · NVOF/flat<br>FG · OK · XeSS-FG · NVOF/flat | Scene Feed off. All 945 XeSS-FG groups used optical flow and flat depth. The 1.78 s turn used Present DLAA, a different SR path from the enabled run.<br><sub>resident-evil-4-20261229-r25</sub> | 58.043 base FPS<br>116.072 content FPS<br>9.162 content P95 ms<br>423.638 board W |
| **Resident Evil 4 (2023)**<br>DX12 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV e160a6ad<br>Game build 22377325 | 2560×1440 → 3840×2160<br>PQ10 | NR · OK · found/found<br>SR · OK · DLSS SR · found/found<br>FG · OK · XeSS-FG · found/found | FSR 2 Quality input. 5,387 successful SR evaluations. All three consumers were matched on 1,892 frames. The DLSS model was unreported. Performance covers the last 10 s at rest.<br><sub>resident-evil-4-20261229-r33</sub> | 59.738 base FPS<br>119.476 content FPS<br>8.63 content P95 ms<br>441.414 board W<br>1891 display pairs<br>1814 hardware pairs |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV e160a6ad<br>Game build 12863654 | 3840×2160 → 3840×2160<br>scRGB | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | Native scRGB. 846 clean scene images matched the converted PQ10 inputs tagged for XeSS-FG. Performance covers the 1.78 s turn. HDR brightness and motion quality await visual review.<br><sub>stray-20261229-hdr22</sub> | 52.643 base FPS<br>105.514 content FPS<br>17.428 content P95 ms<br>462.386 board W<br>845 display pairs<br>548 hardware pairs |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 8f98caab<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | With interface separation enabled, XeSS-FG bound a clean scene image, motion and depth in 973 groups. Tutorial text was visible. Moving HUD quality still needs review.<br><sub>stray-20261229-hud</sub> | 972 display pairs<br>966 hardware pairs |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | Built-in UE4 input path. No shared velocity binding was reported. Still and turn. Full capture includes screenshots. HUD quality requires separate review.<br><sub>stray-20261229-kb-builtin</sub> | 60.043 base FPS<br>119.97 display FPS<br>8.391 P99 ms<br>8.656 P99.9 ms<br>Base P99/P99.9 · 20.55/23.42 ms<br>Base &gt; 33.333 ms · 0 frames, 0.00 ms total<br>Display runs &gt; 33.333 ms · 0 frames, 0.00 ms total |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | Built-in UE4 input path. No shared velocity binding was reported. Still and turn. Full capture includes screenshots. HUD quality requires separate review.<br><sub>stray-20261229-kb-catalog</sub> | 60.046 base FPS<br>Base P99/P99.9 · 20.60/34.16 ms<br>Base &gt; 33.333 ms · 1 frame, 34.16 ms total<br>Display runs P99/P99.9 · 8.41/18.54 ms<br>Display runs &gt; 33.333 ms · 0 frames, 0.00 ms total |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | A shared binding identified object velocity. The final motion image includes reconstruction. Still and turn. Full capture includes screenshots. HUD quality requires separate review.<br><sub>stray-20261229-kb-directed</sub> | 60.082 base FPS<br>Base P99/P99.9 · 20.10/23.54 ms<br>Base &gt; 33.333 ms · 0 frames, 0.00 ms total<br>Display runs P99/P99.9 · 8.37/9.63 ms<br>Display runs &gt; 33.333 ms · 0 frames, 0.00 ms total |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | Built-in UE4 input path. No shared velocity binding was reported. Four still and turn cycles with full-resolution NR and XeSS-FG present pacing disabled. Capture includes screenshots.<br><sub>stray-20261229-kb-native-scale</sub> | 49.174 base FPS<br>Base P99/P99.9 · 26.93/29.81 ms<br>Base &gt; 33.333 ms · 0 frames, 0.00 ms total<br>Display runs P99/P99.9 · 26.20/29.54 ms<br>Display runs &gt; 33.333 ms · 0 frames, 0.00 ms total |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | A shared binding identified object velocity. The final motion image includes reconstruction. Four still and turn cycles with full-resolution NR and XeSS-FG present pacing disabled. Capture includes screenshots.<br><sub>stray-20261229-kb-shared-scale</sub> | 50.209 base FPS<br>Base P99/P99.9 · 25.45/28.36 ms<br>Base &gt; 33.333 ms · 0 frames, 0.00 ms total<br>Display runs P99/P99.9 · 25.01/28.78 ms<br>Display runs &gt; 33.333 ms · 0 frames, 0.00 ms total |
| **Stray**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 8f98caab<br>Game build 12863654 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | The SDK accepted 726 guide sets. Of 306 groups with a fitted lens, 305 had both display phases and 264 had two hardware timestamps. No numeric field of view was reported.<br><sub>stray-20261229-lens</sub> | 725 display pairs<br>635 hardware pairs |
| **The Bridge Curse: Road to Salvation**<br>DX11 · In process<br>Nexus · 2026-12-27<br>2.4.0-dev.1<br>Game build 9958263 | 3840×2160 → 3840×2160 | NR · —<br>SR · —<br>FG · Off | Offline replay of 32 captured frames. Depth was present in all 32, and the camera reduced error for 23 of 23 usable pairs. No valid object motion or SDK consumption was established.<br><sub>the-bridge-curse-20261227-17</sub> | — |
| **The Bridge Curse: Road to Salvation**<br>DX11 · In process<br>Nexus · 2026-12-27<br>2.4.0-dev.1<br>Game build 9958263 | 3840×2160 → 3840×2160 | NR · —<br>SR · —<br>FG · Off | Offline replay of 32 captured frames. Depth was present in all 32, and the camera reduced error for 20 of 20 usable pairs. No valid object motion or SDK consumption was established.<br><sub>the-bridge-curse-20261227-18</sub> | — |
| **The Bridge Curse: Road to Salvation**<br>DX12 · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV39<br>Game build 9958263 | — → 1920×1080 | NR · OK · NVOF/found<br>SR · Off<br>FG · Off | With both game and Nexus scaling off, NR used optical flow and discovered depth. 1,319 samples at rest and 333 during a turn.<br><sub>the-bridge-curse-20261228-104</sub> | — |
| **The Bridge Curse: Road to Salvation**<br>DX12 · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV39<br>Game build 9958263 | — → 1920×1080 | NR · OK · game/game<br>SR · Partial · DLSS SR<br>FG · Off | Switching Scene Feed off and back on preserved game motion and depth in six NR observations. FSR to DLSS requested 720p input. No independent display sample.<br><sub>the-bridge-curse-20261228-105</sub> | — |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 027c90fe<br>Game build 20229486 | 2560×1440 → 3840×2160 | NR · Off<br>SR · OK · DLSS SR · rebuilt/found<br>FG · Off | In the forest, 1,344 hardware display timestamps were recorded. Returning to 100% restored 4K DLAA. Menu clicks required scaling in this build, fixed in a later test.<br><sub>the-forest-20261229-13</sub> | — |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 Release d4cfc715<br>Game build 20229486 | 2560×1440 → 3840×2160 | NR · Off<br>SR · OK · DLSS SR · rebuilt/found<br>FG · Off | Full-screen menu clicks worked at their original positions. Hardware display timestamps were available for all 675 presents. Gameplay was tested separately.<br><sub>the-forest-20261229-19</sub> | 17.272 P95 ms |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Cold start. DLAA used scene motion and depth for 556 of 556 samples during camera turns. The motion reading took 12 valid pairs to confirm.<br><sub>the-forest-20261229-20</sub> | 119.998 display FPS<br>8.345 P95 ms<br>8.553 P99 ms |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>Game build 20229486 | — → — | NR · Off<br>SR · —<br>FG · Off | The game crashed during loading, before the matching layout appeared. Cause unknown. The next start completed.<br><sub>the-forest-20261229-21</sub> | — |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Restart with a saved hint. The same reading was verified on four new pairs. All 557 turn samples used scene motion and depth. The scene varied between runs.<br><sub>the-forest-20261229-22</sub> | 119.999 display FPS<br>8.343 P95 ms<br>8.404 P99 ms |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Empty cache. The motion decoder learned from images. The location was still learning. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-cold</sub> | 119.948 base FPS<br>Base P99/P99.9 · 9.37/10.11 ms<br>Base &gt; 33.333 ms · 1 frame, 71.60 ms total<br>Display runs P99/P99.9 · 8.39/8.64 ms<br>Display runs &gt; 33.333 ms · 1 frame, 57.79 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Fresh local profile with shared readings. The motion slot and decoder were used directly. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-direct5</sub> | 118.117 base FPS<br>Base P99/P99.9 · 11.15/12.88 ms<br>Base &gt; 33.333 ms · 1 frame, 70.02 ms total<br>Display runs P99/P99.9 · 12.15/18.50 ms<br>Display runs &gt; 33.333 ms · 1 frame, 57.80 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Empty cache. The motion decoder learned from images. The location was still learning. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-learn5</sub> | 119.913 base FPS<br>Base P99/P99.9 · 9.55/10.31 ms<br>Base &gt; 33.333 ms · 2 frames, 140.10 ms total<br>Display runs P99/P99.9 · 8.42/8.65 ms<br>Display runs &gt; 33.333 ms · 1 frame, 99.40 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Third launch with confirmed local rules. Motion binding and decoding were direct. No calibration pairs on this layout. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-local</sub> | 119.947 base FPS<br>Base P99/P99.9 · 9.27/10.05 ms<br>Base &gt; 33.333 ms · 1 frame, 67.30 ms total<br>Display runs P99/P99.9 · 8.40/8.67 ms<br>Display runs &gt; 33.333 ms · 1 frame, 57.26 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Fresh local profile with shared readings. The motion slot and decoder were used directly. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-shared</sub> | 119.238 base FPS<br>Base P99/P99.9 · 10.19/11.93 ms<br>Base &gt; 33.333 ms · 1 frame, 67.99 ms total<br>Display runs P99/P99.9 · 10.58/18.09 ms<br>Display runs &gt; 33.333 ms · 1 frame, 57.78 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Second launch with the saved observations. Motion binding and decoding qualified for direct use. The crash site differed. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-warm</sub> | 119.942 base FPS<br>119.942 display FPS<br>8.396 P99 ms<br>8.65 P99.9 ms<br>Base P99/P99.9 · 9.26/10.04 ms<br>Base &gt; 33.333 ms · 1 frame, 68.81 ms total<br>Display runs &gt; 33.333 ms · 1 frame, 68.84 ms total |
| **The Forest**<br>DX11 · In process<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>Game build 20229486 | 3840×2160 → 3840×2160 | NR · Off<br>SR · OK · DLAA · found/found<br>FG · Off | Second launch with the saved observations. Motion binding and decoding qualified for direct use. The crash site differed. Outdoor still and pan windows. Four cycles. Frame times cover this segment only.<br><sub>the-forest-20261229-kb-warm5</sub> | 119.858 base FPS<br>Base P99/P99.9 · 9.50/10.18 ms<br>Base &gt; 33.333 ms · 1 frame, 70.29 ms total<br>Display runs P99/P99.9 · 8.50/17.14 ms<br>Display runs &gt; 33.333 ms · 1 frame, 57.78 ms total |
| **The Witcher 3**<br>DX12 · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV30 | 2560×1440 → 3840×2160 | NR · OK · game/game<br>SR · OK · DLSS SR<br>FG · Off | Native DLSS-G off. Native SR succeeded 334 times at rest and 97 while turning. Both NR passes used game data. Bright highlights need visual review. SR creation hint K, driver override M, actual model unknown.<br><sub>the-witcher-3-20261228-w28</sub> | — |
| **The Witcher 3**<br>DX12 · In process<br>Nexus · 2026-12-28<br>2.4.0-dev.1 DEV30 | 2560×1440 → 3840×2160 | NR · OK · game/game<br>SR · OK · DLSS SR<br>FG · Partial · DLSS-G | Native DLSS-G on. Native DLSS SR succeeded 9 times at rest and 8 while turning. Both NR passes used game data. SDK callbacks do not establish hardware display. SR creation hint K, driver override M, actual model unknown.<br><sub>the-witcher-3-20261228-w29</sub> | — |
| **Tomb Raider (2013)**<br>DX11 · Carrier<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV d4cfc715<br>Game build 9573671 | 3840×2160 → 3840×2160 | NR · OK · rebuilt/found<br>SR · OK · DLAA · rebuilt/found<br>FG · OK · XeSS-FG · rebuilt/found | In the benchmark, NR, DLAA and XeSS-FG each consumed 599 frames with reconstructed motion and discovered depth. Hardware timestamps covered 599 base and 598 generated frames.<br><sub>tomb-raider-2013-20261229-owners03</sub> | 60.004 base FPS<br>119.999 display FPS<br>8.343 P95 ms |
| **Xonotic**<br>OpenGL · Carrier<br>Nexus · 2026-12-29<br>2.4.0-dev.1 DEV 04 | 640×360 → — | NR · OK · rebuilt/found<br>SR · Off<br>FG · Off | WGL. All 599 NR records used reconstructed motion and discovered depth. Of 595 display receipts, 584 had hardware times and 11 had only OS times. Three gaps in coverage.<br><sub>xonotic-20261229-wgl04</sub> | — |

### Game settings to check

- **Cave Story (original Japanese version)** · Try Picture Layers in 2D scenes without depth. The tested scene used a flat depth plane.
- **Portal 2** · For depth on DX9Ex, try switching off MSAA. The built-in Vulkan renderer also worked with 4× MSAA.
- **Resident Evil 4 (2023)** · For in-game DLSS replacement, the tested input was FSR 2 on Quality with other upscaling mods disabled.
- **Stray** · On DX11, try separating the interface for XeSS-FG. The tutorial supplied a separate scene image.
- **The Forest** · If motion vectors are missing, check whether anti-aliasing is set to TAA in the game.

### Earlier compatibility results
<!-- nexus:en:end -->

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

<!-- nexus:zh:start -->
### 场景数据实测

每行对应一次测试，**dev** 表示开发版本，包括本地编译的普通构建。功能后的两项依次为**运动／深度**来源，横线表示未知。内容帧率按输出帧统计，双相硬件组要求基础帧和生成帧均有硬件显示时间。SDK 成功、实际显示和画质观感分别验证。

显卡与驱动 · NVIDIA GeForce RTX 5090 D · 621.47

| 游戏与路径 | 输入 → 输出 | NR／超分／补帧 | 实测与限制 | 测量值 |
| --- | --- | --- | --- | --- |
| **博德之门 3**<br>Vulkan · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV32<br>游戏构建 27290467 | 2560×1440 → 3840×2160 | NR · 通过 · 游戏/游戏<br>SR · 通过 · DLSS SR<br>FG · 关 | 原生 DLSS 超分以 1440p 输入成功运行。采样端点和切到 Lite 后的 NR 均使用游戏运动和深度。创建提示 K，实际模型未知。<br><sub>baldurs-gate-3-20261228-d32a</sub> | — |
| **博德之门 3**<br>Vulkan · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV39<br>游戏构建 27290467 | 3840×2160 → 3840×2160 | NR · 通过 · NVOF/发现<br>SR · 通过 · DLAA · NVOF/发现<br>FG · 关 | 游戏 DLSS 关闭。六个采样端点的呈现时 DLAA 和 NR 均使用 NVOF 和发现的 D24S8 深度。预热期间有短暂运动缺失。<br><sub>baldurs-gate-3-20261228-n39a</sub> | — |
| **洞窟物语（原版日文版）**<br>DX11 · Carrier<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 426d30bc | — → 3840×2160 | NR · 通过 · 重建/平面<br>SR · 关<br>FG · 关 | 原版 DirectDraw 经 dgVoodoo2 转换。关闭、开启、再关闭画面分层，各有 0、16、0 次实际绑定。游戏没有可用深度，画质收益待评。<br><sub>cave-story-20261229-layers05</sub> | — |
| **正当防卫 2**<br>DX10 · Carrier<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV59<br>游戏构建 251893 | — → 3840×2160 | NR · 部分 · 混合/发现<br>SR · 关<br>FG · 部分 · XeSS-FG · 混合/发现 | DX10.1 基准。NR 与 XeSS-FG 各有 35 帧使用重建运动、563 帧使用光流，均有真实深度。游戏退出时挂起，需受保护终止。<br><sub>just-cause-2-20261228-cjc02</sub> | 119.998 实显 FPS |
| **传送门 2**<br>DX9Ex · Carrier<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV54<br>游戏构建 27196539 | — → 3840×2160 | NR · 通过 · NVOF/发现<br>SR · 关<br>FG · 通过 · XeSS-FG · NVOF/发现 | MSAA 关闭。激光房间内 NR 和 XeSS-FG 各有 598 帧使用光流和真实深度。基础帧与生成帧有 596 组完整显示配对。<br><sub>portal-2-20261228-9ex07</sub> | 119.7 实显 FPS<br>444.1 整卡瓦<br>596 双相显示组 |
| **传送门 2**<br>Vulkan · Carrier<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV59<br>游戏构建 27196539 | — → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 关<br>FG · 通过 · XeSS-FG · 重建/发现 | 内置 DXVK，4× MSAA。NR 和 XeSS-FG 各有 597 帧使用重建运动和真实深度。1 条硬件记录帧类型未知，抖动量未确认。<br><sub>portal-2-20261228-vk07</sub> | 119.697 实显 FPS<br>455.76 整卡瓦 |
| **生化危机 4（2023）**<br>DX12 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV r24-r25<br>游戏构建 22377325 | 2560×1440 → 3840×2160 | NR · 通过 · 发现/发现<br>SR · 通过 · DLSS SR · 发现/发现<br>FG · 通过 · XeSS-FG · 发现/发现 | 开启场景数据。XeSS-FG 的 957 组均使用真实运动与深度。转镜约 1.78 秒，SDK 未回报 DLSS 模型。<br><sub>resident-evil-4-20261229-r24</sub> | 58.006 基础 FPS<br>116.016 内容 FPS<br>9.794 内容 P95 毫秒<br>441.222 整卡瓦 |
| **生化危机 4（2023）**<br>DX12 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV r24-r25<br>游戏构建 22377325 | 3840×2160 → 3840×2160 | NR · 通过 · NVOF/平面<br>SR · 通过 · DLAA · NVOF/平面<br>FG · 通过 · XeSS-FG · NVOF/平面 | 关闭场景数据。XeSS-FG 的 945 组均使用光流和固定深度平面。转镜约 1.78 秒，采用呈现时 DLAA，与开启时的超分路径不同。<br><sub>resident-evil-4-20261229-r25</sub> | 58.043 基础 FPS<br>116.072 内容 FPS<br>9.162 内容 P95 毫秒<br>423.638 整卡瓦 |
| **生化危机 4（2023）**<br>DX12 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV e160a6ad<br>游戏构建 22377325 | 2560×1440 → 3840×2160<br>PQ10 | NR · 通过 · 发现/发现<br>SR · 通过 · DLSS SR · 发现/发现<br>FG · 通过 · XeSS-FG · 发现/发现 | 输入为 FSR 2 质量档，SR 成功 5,387 次，1,892 帧可同时关联三项消费。DLSS 未回报模型。性能取末段静止 10 秒。<br><sub>resident-evil-4-20261229-r33</sub> | 59.738 基础 FPS<br>119.476 内容 FPS<br>8.63 内容 P95 毫秒<br>441.414 整卡瓦<br>1891 双相显示组<br>1814 双相硬件组 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV e160a6ad<br>游戏构建 12863654 | 3840×2160 → 3840×2160<br>scRGB | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 游戏原生 scRGB。846 组无界面画面与转为 PQ10 后的 XeSS-FG 标签相符。性能取 1.78 秒转镜，HDR 亮度和动态观感待评。<br><sub>stray-20261229-hdr22</sub> | 52.643 基础 FPS<br>105.514 内容 FPS<br>17.428 内容 P95 毫秒<br>462.386 整卡瓦<br>845 双相显示组<br>548 双相硬件组 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 8f98caab<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 开启界面分离后，XeSS-FG 在 973 组中绑定了无界面画面、运动和深度。教程文字可见，动态界面观感待评。<br><sub>stray-20261229-hud</sub> | 972 双相显示组<br>966 双相硬件组 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 沿用内置 UE4 输入，未收到共享运动绑定回执。静止与转镜，统计包含截图在内的整个采集段。界面画质另行评估。<br><sub>stray-20261229-kb-builtin</sub> | 60.043 基础 FPS<br>119.97 实显 FPS<br>8.391 P99 毫秒<br>8.656 P99.9 毫秒<br>基础帧 P99/P99.9 · 20.55/23.42 ms<br>基础帧 &gt; 33.333 ms · 0 帧，共 0.00 毫秒<br>连续硬件送显段 &gt; 33.333 ms · 0 帧，共 0.00 毫秒 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 沿用内置 UE4 输入，未收到共享运动绑定回执。静止与转镜，统计包含截图在内的整个采集段。界面画质另行评估。<br><sub>stray-20261229-kb-catalog</sub> | 60.046 基础 FPS<br>基础帧 P99/P99.9 · 20.60/34.16 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 34.16 毫秒<br>连续硬件送显段 P99/P99.9 · 8.41/18.54 ms<br>连续硬件送显段 &gt; 33.333 ms · 0 帧，共 0.00 毫秒 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 共享绑定定位物体运动，最终运动场含重建。静止与转镜，统计包含截图在内的整个采集段。界面画质另行评估。<br><sub>stray-20261229-kb-directed</sub> | 60.082 基础 FPS<br>基础帧 P99/P99.9 · 20.10/23.54 ms<br>基础帧 &gt; 33.333 ms · 0 帧，共 0.00 毫秒<br>连续硬件送显段 P99/P99.9 · 8.37/9.63 ms<br>连续硬件送显段 &gt; 33.333 ms · 0 帧，共 0.00 毫秒 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 沿用内置 UE4 输入，未收到共享运动绑定回执。原尺寸 NR、关闭 XeSS-FG 送显节奏控制，四轮静止与转镜，统计包含截图。<br><sub>stray-20261229-kb-native-scale</sub> | 49.174 基础 FPS<br>基础帧 P99/P99.9 · 26.93/29.81 ms<br>基础帧 &gt; 33.333 ms · 0 帧，共 0.00 毫秒<br>连续硬件送显段 P99/P99.9 · 26.20/29.54 ms<br>连续硬件送显段 &gt; 33.333 ms · 0 帧，共 0.00 毫秒 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 共享绑定定位物体运动，最终运动场含重建。原尺寸 NR、关闭 XeSS-FG 送显节奏控制，四轮静止与转镜，统计包含截图。<br><sub>stray-20261229-kb-shared-scale</sub> | 50.209 基础 FPS<br>基础帧 P99/P99.9 · 25.45/28.36 ms<br>基础帧 &gt; 33.333 ms · 0 帧，共 0.00 毫秒<br>连续硬件送显段 P99/P99.9 · 25.01/28.78 ms<br>连续硬件送显段 &gt; 33.333 ms · 0 帧，共 0.00 毫秒 |
| **迷失**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 8f98caab<br>游戏构建 12863654 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | SDK 接受 726 组输入。其中 306 组使用拟合镜头，305 组双相显示，264 组双相均有硬件时间。没有回报视场角数值。<br><sub>stray-20261229-lens</sub> | 725 双相显示组<br>635 双相硬件组 |
| **女鬼桥：开魂路**<br>DX11 · 同进程<br>开发者 · 2026-12-27<br>2.4.0-dev.1<br>游戏构建 9958263 | 3840×2160 → 3840×2160 | NR · —<br>SR · —<br>FG · 关 | 32 帧实机输入离线回放。全部有深度，23 对有效图像均在使用相机后降低误差。未确认有效物体运动或 SDK 消费。<br><sub>the-bridge-curse-20261227-17</sub> | — |
| **女鬼桥：开魂路**<br>DX11 · 同进程<br>开发者 · 2026-12-27<br>2.4.0-dev.1<br>游戏构建 9958263 | 3840×2160 → 3840×2160 | NR · —<br>SR · —<br>FG · 关 | 32 帧实机输入离线回放。全部有深度，20 对有效图像均在使用相机后降低误差。未确认有效物体运动或 SDK 消费。<br><sub>the-bridge-curse-20261227-18</sub> | — |
| **女鬼桥：开魂路**<br>DX12 · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV39<br>游戏构建 9958263 | — → 1920×1080 | NR · 通过 · NVOF/发现<br>SR · 关<br>FG · 关 | 游戏与 Nexus 超分均关闭。NR 使用光流与发现的深度，静止时有 1,319 次记录，转镜时有 333 次。<br><sub>the-bridge-curse-20261228-104</sub> | — |
| **女鬼桥：开魂路**<br>DX12 · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV39<br>游戏构建 9958263 | — → 1920×1080 | NR · 通过 · 游戏/游戏<br>SR · 部分 · DLSS SR<br>FG · 关 | 关闭再开启场景数据的 6 次 NR 观察均保留游戏运动与深度。FSR 转 DLSS 请求 720p 输入，没有独立显示样本。<br><sub>the-bridge-curse-20261228-105</sub> | — |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 027c90fe<br>游戏构建 20229486 | 2560×1440 → 3840×2160 | NR · 关<br>SR · 通过 · DLSS SR · 重建/发现<br>FG · 关 | 森林场景取得 1,344 次硬件显示时间，切回 100% 后恢复 4K DLAA。此构建的菜单点击需缩放，后续已复测修正。<br><sub>the-forest-20261229-13</sub> | — |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 Release d4cfc715<br>游戏构建 20229486 | 2560×1440 → 3840×2160 | NR · 关<br>SR · 通过 · DLSS SR · 重建/发现<br>FG · 关 | 全屏菜单原坐标点击有效，675 次呈现均有硬件显示时间。关卡游玩另行测试。<br><sub>the-forest-20261229-19</sub> | 17.272 P95 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 冷启动。转镜时 DLAA 在 556 个样本中均使用真实运动和深度。运动读法由 12 对有效图像确认。<br><sub>the-forest-20261229-20</sub> | 119.998 实显 FPS<br>8.345 P95 毫秒<br>8.553 P99 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>游戏构建 20229486 | — → — | NR · 关<br>SR · —<br>FG · 关 | 加载时游戏崩溃，尚未出现匹配的布局。原因未确定，下一次启动正常完成。<br><sub>the-forest-20261229-21</sub> | — |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 0e5bd321<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 重新启动后，保存的提示经 4 对新图像复核。转镜的 557 个样本均使用真实运动和深度。两次实录的场景有差异。<br><sub>the-forest-20261229-22</sub> | 119.999 实显 FPS<br>8.343 P95 毫秒<br>8.404 P99 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 空缓存启动，运动解码由图像校准，绑定位置仍在学习。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-cold</sub> | 119.948 基础 FPS<br>基础帧 P99/P99.9 · 9.37/10.11 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 71.60 毫秒<br>连续硬件送显段 P99/P99.9 · 8.39/8.64 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 57.79 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 全新本地配置使用共享规则，运动绑定和解码均直取。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-direct5</sub> | 118.117 基础 FPS<br>基础帧 P99/P99.9 · 11.15/12.88 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 70.02 毫秒<br>连续硬件送显段 P99/P99.9 · 12.15/18.50 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 57.80 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 空缓存启动，运动解码由图像校准，绑定位置仍在学习。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-learn5</sub> | 119.913 基础 FPS<br>基础帧 P99/P99.9 · 9.55/10.31 ms<br>基础帧 &gt; 33.333 ms · 2 帧，共 140.10 毫秒<br>连续硬件送显段 P99/P99.9 · 8.42/8.65 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 99.40 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 第三次启动使用本地已确认规则，直接定位和解码运动，此布局没有重新采集校准帧。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-local</sub> | 119.947 基础 FPS<br>基础帧 P99/P99.9 · 9.27/10.05 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 67.30 毫秒<br>连续硬件送显段 P99/P99.9 · 8.40/8.67 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 57.26 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 全新本地配置使用共享规则，运动绑定和解码均直取。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-shared</sub> | 119.238 基础 FPS<br>基础帧 P99/P99.9 · 10.19/11.93 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 67.99 毫秒<br>连续硬件送显段 P99/P99.9 · 10.58/18.09 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 57.78 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV f4db7b15<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 第二次启动继承学习记录，运动定位与解码经复核后直取。坠机地点不同。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-warm</sub> | 119.942 基础 FPS<br>119.942 实显 FPS<br>8.396 P99 毫秒<br>8.65 P99.9 毫秒<br>基础帧 P99/P99.9 · 9.26/10.04 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 68.81 毫秒<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 68.84 毫秒 |
| **森林**<br>DX11 · 同进程<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV feb57aca<br>游戏构建 20229486 | 3840×2160 → 3840×2160 | NR · 关<br>SR · 通过 · DLAA · 发现/发现<br>FG · 关 | 第二次启动继承学习记录，运动定位与解码经复核后直取。坠机地点不同。室外静止与转镜四轮，帧时间仅统计此段。<br><sub>the-forest-20261229-kb-warm5</sub> | 119.858 基础 FPS<br>基础帧 P99/P99.9 · 9.50/10.18 ms<br>基础帧 &gt; 33.333 ms · 1 帧，共 70.29 毫秒<br>连续硬件送显段 P99/P99.9 · 8.50/17.14 ms<br>连续硬件送显段 &gt; 33.333 ms · 1 帧，共 57.78 毫秒 |
| **巫师 3**<br>DX12 · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV30 | 2560×1440 → 3840×2160 | NR · 通过 · 游戏/游戏<br>SR · 通过 · DLSS SR<br>FG · 关 | 游戏原生 DLSS-G 关闭。原生 SR 在静止和转镜时各成功 334 和 97 次。两个 NR Pass 均使用游戏数据，高亮区域观感待评。 SR 创建提示 K，驱动覆盖 M，实际模型未知。<br><sub>the-witcher-3-20261228-w28</sub> | — |
| **巫师 3**<br>DX12 · 同进程<br>开发者 · 2026-12-28<br>2.4.0-dev.1 DEV30 | 2560×1440 → 3840×2160 | NR · 通过 · 游戏/游戏<br>SR · 通过 · DLSS SR<br>FG · 部分 · DLSS-G | 游戏原生 DLSS-G 开启。原生 SR 在静止和转镜时各成功 9 和 8 次。两个 NR Pass 均使用游戏数据。SDK 回调不能确认硬件显示。 SR 创建提示 K，驱动覆盖 M，实际模型未知。<br><sub>the-witcher-3-20261228-w29</sub> | — |
| **古墓丽影（2013）**<br>DX11 · Carrier<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV d4cfc715<br>游戏构建 9573671 | 3840×2160 → 3840×2160 | NR · 通过 · 重建/发现<br>SR · 通过 · DLAA · 重建/发现<br>FG · 通过 · XeSS-FG · 重建/发现 | 基准中 NR、DLAA 和 XeSS-FG 各有 599 帧使用重建运动和发现的深度。硬件时间记录覆盖 599 张基础帧和 598 张生成帧。<br><sub>tomb-raider-2013-20261229-owners03</sub> | 60.004 基础 FPS<br>119.999 实显 FPS<br>8.343 P95 毫秒 |
| **Xonotic**<br>OpenGL · Carrier<br>开发者 · 2026-12-29<br>2.4.0-dev.1 DEV 04 | 640×360 → — | NR · 通过 · 重建/发现<br>SR · 关<br>FG · 关 | WGL。599 次 NR 均使用重建运动和发现的深度。595 条显示记录中，584 条有硬件时间，11 条只有系统时间。记录中有 3 处间断。<br><sub>xonotic-20261229-wgl04</sub> | — |

### 可检查的游戏设置

- **洞窟物语（原版日文版）** · 在缺少深度的二维场景中可尝试画面分层。实测场景使用固定深度平面。
- **传送门 2** · DX9Ex 下缺少深度时可尝试关闭 MSAA。游戏内置 Vulkan 渲染器已实测支持 4× MSAA 深度。
- **生化危机 4（2023）** · 游戏内 DLSS 替换已实测的设置为 FSR 2 质量档，测试时关闭了其他超分模组。
- **迷失** · DX11 下使用 XeSS-FG 时可尝试分离界面。教程场景已取得不含界面的画面。
- **森林** · 如果缺少运动矢量，请检查游戏内的抗锯齿是否设为 TAA。

### 历史兼容性记录
<!-- nexus:zh:end -->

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
