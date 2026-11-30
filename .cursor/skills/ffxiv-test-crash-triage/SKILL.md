---
name: ffxiv-test-crash-triage
description: >-
  Triages FFXIV launch crashes that appear during local-tool testing (HUD/UIScale,
  ReShade, DLSS5). Distinguishes Documents save edits from game-folder injectors,
  reads Windows faulting-module evidence, and restores a bootable stack without
  blaming the wrong component. Use when ffxiv_dx11 flashes/crashes, official or
  FFXIVSimpleLauncher fails, Dalamud reports PID not found / injection failed,
  DX11 errors appear after testing tools, or the user says 閃退 / 打不開 / DLSS5
  懶人包壞了 after ADDON/cfg experiments.
---

# FFXIV 測試閃退排查

測試 `ADDON.DAT` / `FFXIV.cfg` 工具時若遊戲閃退：**先查系統肇事模組，再動檔。**
Documents 存檔工具與 `game\` 注入層是兩條線，禁止混為一談。

## 立刻核對（證據優先）

```
Crash triage:
- [ ] 1. WinEvent Application Error 1000 → Faulting module path
- [ ] 2. 對照 ReShade.log / dlss5-bridge.log / RenoDX-DLSS5-crash.log
- [ ] 3. 對照 FFXIV.cfg vs FFXIV.cfg.old（解析度／視窗座標）
- [ ] 4. 確認 RTSS 開/關是否改變結論（需實測，不可只看舊堆疊）
- [ ] 5. 最小隔離：移走肇事 .addon64 驗證能否進遊戲
- [ ] 6. 修環境後再恢復 DLSS5；不要先怪測試工具或先整包重佈
```

### 1. Windows 事件

```powershell
Get-WinEvent -FilterHashtable @{LogName='Application'; Id=1000; StartTime=(Get-Date).AddHours(-2)} |
  Where-Object { $_.Message -match 'ffxiv_dx11' } |
  Select-Object -First 5 TimeCreated, Message
```

| Faulting module | 含義 | 優先動作 |
|-----------------|------|----------|
| `dlss5-bridge.addon64` / `renodx-dlss5.addon64` / `dxgi.dll` | `game\` 注入層 | 走下方「注入層恢復」 |
| 無模組／純 hang | 可能卡死或 overlay | 查工作管理員／OSD |
| 僅 Dalamud injector「找不到 PID」 | 多半是遊戲已先死 | **以 Application Error 為準**，不是登入器本身 |

官方啟動器也閃 → **不是 Dalamud**。

### 2. 日誌位置（TC 例）

- 遊戲目錄：`...\FINAL FANTASY XIV TC\game\`
  - `ReShade.log`（最後載入哪個 addon）
  - `dlss5-bridge.log` / `RenoDX-DLSS5-crash.log`
- 存檔：`Documents\My Games\FINAL FANTASY XIV - TC\`
  - `FFXIV.cfg` / `FFXIV.cfg.old`
  - `FFXIV_CHR*\ADDON.DAT`（UIScale 工具只應動這裡）

## 禁止的錯誤反應

- 因「剛測完 UI 工具」就斷定 `ADDON.DAT` 導致 DX11 閃退
- 堆疊裡有 `RTSSHooks64` 就斷定必須關 RTSS（用戶可能長期同開都正常；要 **關 RTSS 複測**）
- 檔案 hash 仍正確時，一上來整包覆蓋懶人包／強制改 `NeuralUplift`
- 在未確認肇事模組前刪除 bridge（DX11 DLSS5 鏡像需要它）

## Documents 工具 vs game 注入

| 範圍 | 路徑 | 典型症狀 |
|------|------|----------|
| UIScale / HUD 工具 | `Documents\...\ADDON.DAT`、`FFXIV.cfg` 的 `UiHighScale` | 進得了遊戲，HUD 大小／槽位不對 |
| ReShade / DLSS5 | `game\dxgi.dll`、`*.addon64`、`nvngx_dlssnr.dll` | 一啟動就閃、DX11 錯誤、官方啟動器也掛 |

UIScale 測試流程若觸發大量切解析度／重開，可能 **順便弄髒注入環境**（視窗座標、NGX cache），仍須按模組修，不是回滾 ADDON 就能當唯一解。

## 注入層恢復（肇事為 bridge / ReShade）

按序做，做一步測一步：

### A. 視窗／顯示 cfg

若 `ScreenLeft` / `ScreenTop` 為巨大無號數（如 `4294963456` ≈ 負座標），改回主螢幕：

```
ScreenLeft	0
ScreenTop	0
ScreenWidth	3840
ScreenHeight	2160
ScreenMode	2
```

並與 `FFXIV.cfg.old` diff，看測試期間是否 1080↔4K 狂切。

### B. 清 NVIDIA 快取（多次閃退後）

可清（存在才清）：

- `%LOCALAPPDATA%\NVIDIA\DXCache`
- `%LOCALAPPDATA%\NVIDIA\GLCache`
- `%LOCALAPPDATA%\NVIDIA Corporation\NV_Cache`

### C. 保留能玩的 ReShade 設定

- 重佈懶人包前先備份 `ReShade.ini`
- **不要**盲改 `NeuralUplift`（能玩時可能是 `0`，懶人包預設常是 `1`）
- `DisabledAddons=` 保持空（Shader Toggler / UI 豁免）
- `NREnableUpscaling=0`（FF14 建議）

### D. 最小隔離

1. 將 `dlss5-bridge.addon64` 移到 `game\_hold_bridge_crash\`（勿刪）
2. 能進 → 確認是 bridge 啟動路徑；再移回並修環境（cfg／cache／ini）
3. 不能進 → 再暫時移走 `renodx-dlss5.addon64` / 檢查 `dxgi.dll`

隔離成功進遊戲後，再恢復 DLSS5 檔案；優先用用戶驗證過的 `game\` 備份或懶人包 **在修完 cfg／cache 之後** 再部署。

### E. 懶人包重佈

僅在確認 `game\` 檔損毀或版本錯亂時使用。部署 skill：懶人包內 `.cursor/skills/ff14-reshade-dlss5`。部署後若又閃，先回到本 skill 的 A–D，不要循環重佈。

## UIScale 測試與閃退並行時

1. 先讓遊戲可啟動（本 skill）
2. 再恢復 UIScale：`200%` 且設定1/2/3 皆正確的範本（設定3 不應再是過縮的 `0.5` Hotbar，若已修過應為約 `0.667`）
3. 測 100/150/300 時一次只改一個目標％，避免與注入層問題纏在一起

## 回報用戶的說法

- 先報 **Faulting module 完整路徑** 與時間
- 分開說明：存檔工具有無改到該模組（通常沒有）
- 列出已做的 cfg／cache／ini／隔離步驟與下一步測試

## 參考路徑（本機常見）

- TC 遊戲：`D:\UJTW\FINAL FANTASY XIV TC\game\`
- TC 存檔：`%USERPROFILE%\Documents\My Games\FINAL FANTASY XIV - TC\`
- 懶人包：`D:\UJTW\FINAL FANTASY XIV TC\Reshade+DLSS_5.0懶人包.zip`
