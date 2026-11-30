# FFXIV-UI-SET

依遊戲「高解析度用介面尺寸」(100% / 150% / 200% / 300%) 轉換 `ADDON.DAT` 介面設定 1 / 2 / 3。

## 縮放規則

畫面大小 ≈ `ADDON.scale × UiHighScale%`

要維持範本視覺大小，只對 **scale** 做反向補償：

`factor = 範本％ / 目標％`

範本可以是 **100 / 150 / 200 / 300 任一％**；對四種目標都用同一公式（例：範本 150→100 = ×1.5，150→300 = ×0.5）。

**不改** width / height / X/Y（避免與引擎雙重縮放）。每次都從擷取範本重算，不累乘。

```bat
python ffxiv-hud-uiscale\ffxiv_hud_uiscale.py --self-test
```

## 執行

- `FFXIV_HUD_UIScale.exe`
- 說明：`FFXIV_HUD_UIScale_使用說明.txt`

建議流程：關閉遊戲 → 擷取 200% 範本 → 選目標％轉換 → 開遊戲核對。

## Git 備份（修改前必做）

本專案已用 git 追蹤工具原始碼；**每次改程式或重編 EXE 前先建還原點**：

```powershell
.\scripts\git_snapshot.ps1 -Message "snapshot: 要改什麼"
```

還原範例：

```powershell
git restore .
git checkout HEAD -- ffxiv-hud-uiscale\ffxiv_hud_uiscale.py
```

角色存檔 `ADDON.DAT` 仍在 Documents，請繼續用工具內的 `backup_HUD_*` 備份。

## 原始碼 / 重建

```
ffxiv-hud-uiscale\ffxiv_hud_uiscale.py
```

```bat
cd ffxiv-hud-uiscale
pyinstaller --noconfirm --clean --onefile --windowed --name FFXIV_HUD_UIScale ffxiv_hud_uiscale.py
copy /Y dist\FFXIV_HUD_UIScale.exe ..\
```
