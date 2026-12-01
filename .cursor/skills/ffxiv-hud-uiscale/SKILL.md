---
name: ffxiv-hud-uiscale
description: >-
  Maintains FFXIV HUD UIScale conversion (ADDON.DAT slots 1/2/3 for 4K/2K/1080,
  100/150/200/300%). Documents final verified scale factors, 1080 stable-mode
  pitfalls, whitelist/entangle rules, and git snapshot before edits. Use when
  changing ffxiv_hud_uiscale.py / EXE, tuning slot3 Hotbar, fixing 2K/1080
  entangle, 150%/300% HUD size, or the user says UIScale / 介面設定 / 設定3 /
  HUD 比例 / 1080 穩定式.
---

# FFXIV HUD UIScale（最終校準版）

程式：`ffxiv-hud-uiscale/ffxiv_hud_uiscale.py`  
EXE：專案根目錄 **唯一** `FFXIV_HUD_UIScale.exe`（`ffxiv-hud-uiscale/build_exe.bat` 輸出至此）  
角色存檔：`Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR*\ADDON.DAT`  
範本：同目錄 `HUD_UIScale_template\ADDON.DAT`（以正確 **200%** 擷取）

改程式／重編 EXE 前必跑：

```powershell
.\scripts\git_snapshot.ps1 -Message "snapshot: <簡述>"
```

確認 `git log -1` 出現**新** commit 再動手。腳本在無 `user.name`/`email` 時會用一次性 `-c` 提交；若仍失敗＝沒有還原點，禁止假還原。

---

## 核心模型（勿搞反）

| 概念 | 含義 |
|------|------|
| 遊戲 UiHighScale % | 引擎把介面乘大／乘小 |
| ADDON 元件 scale | **反向補償**：引擎 %↑ → 存檔 scale 通常↓ |
| 介面設定 1／2／3 | 4K／2K／1080 三套預設布局（偏移 `0x31A0`／`0x3FA0`／`0x4DA0`） |
| 工作區 `0x2E50` | 當前畫面；切設定時遊戲會把某槽抄進來 |

200%→更高 %：**不是**在存檔上「再放大 HUD 數字」；是引擎更大、存檔補償縮小。  
例外见下方 **300% 设定2／3**。

---

## 最終倍率（200% 範本 → 目標）

### A. `scale_factor`（写进各槽预设区）

| 目标％ | 设定1 (4K) | 设定2 (2K) | 设定3 (1080) 线性 factor |
|--------|------------|------------|---------------------------|
| 100% | ×2 | ×2 | ×2 |
| 150% | ×4/3 ≈1.333 | ×4/3 | ×4/3 |
| 200% | ×1 | ×1 | ×1（还原範本） |
| 300% | ×2/3 ≈0.667 | **×1（保持 200% 绝对）** | **×1（保持 200% 绝对）** |

代码：`target_pct != 300 or slot == 1` → `範本％/目標％`；  
`target==300 && slot in (2,3)` → `範本％/200`（200% 範本时即 1.0）。

### B. 设定3「1080 穩定式」（在 factor 之后）

```
scale = 範本_sc × factor × extra
wh    = 永遠範本设定3（如 Hotbar 312×36），绝不抄设定2 的 624×72
```

| 目标％ | extra (`SLOT3_STABLE_VS_LINEAR`) | 参考 Hotbar（範本 sc≈2/3） |
|--------|----------------------------------|----------------------------|
| 100% | 0.73125 | ≈ **0.975** |
| 150% | 0.73125 | **0.65**（实证校准点） |
| 200% | （不跑稳定式） | ≈0.667 |
| 300% | **1.0**（不再额外缩） | ≈ **0.667** |

校准来源：150% 时设定2≈0.889、设定3 目标 0.65 →  
`0.65 / (2/3 × 4/3) = 0.73125`。

### C. 典型 Hotbar1 终值（200% 正确範本）

| 目标 | 设定1 | 设定2 | 设定3 | 设定3 wh |
|------|-------|-------|-------|----------|
| 100% | ≈2.0 | ≈1.333 | ≈0.975 | 312×36 |
| 150% | ≈1.333 | ≈0.889 | **0.65** | 312×36 |
| 200% | ≈1.0 | ≈0.667 | ≈0.667 | 312×36 |
| 300% | ≈0.667 | ≈0.667 | ≈0.667 | 312×36 |

**已验证正确：100%／150%／200%。300% 用上表特例后应可在 2K／1080 下用设定2／3，不必再切设定1。**  
勿再把 150% 设定3 改回 0.75／0.69／0.70／1.1 等试验值，除非用户明确要求重调。

---

## 必避的坑

### 1. 设定3 与设定2 纠缠（最常见）

- **症状**：切 2／3 无差别，或设定3 wh 变成 624×72  
- **原因**：把设定2 的 wh 抄进设定3；或白名单把其他预设槽当「同 UID 副本」覆写  
- **正确**：设定3 只保留**範本 1080 宽高**；`push`／白名单 **永远 skip 预设槽 {1,2,3}**

### 2. 只靠拉高设定3 scale「做出差别」

- 设定2／3 範本 **XY 大量相同**；同 scale 时观感几乎一样  
- scale 拉到 ≥ 设定2（如 1.1）→ 1080 HUD **比 2K 还大**、元件黏在一起  
- 正确差别：scale 略小于设定2（150%→0.65）**且** wh 保持 312

### 3. 300% 对设定2／3 再乘 ×2/3

- 範本里 2／3 已是较小 scale；再 ×2/3 → ≈0.444／0.325，2K／1080 下异常小，只能切设定1  
- **只对设定1 做 200→300 补偿**；设定2／3 保持 200% 绝对 scale

### 4. 补偿方向搞反

- 引擎 % **升高**（→300）≠ 存档 scale 再放大  
- 引擎 % **降低**（→100／150）才放大存档 scale

### 5. 旧 200% 範本设定3 scale 过小（≈0.5）

- Hotbar scale 旧 ≈0.5 → ×4/3 ≈0.667（与设定2 同级）  
- **只改 scale，不要把 624×72 砍成 312×36**：同萤幕预览会更小（0.667×312 < 0.5×624）  
- 真正「原生 1080 布局」才该是 312×36；旧档若已是 2K 宽高纠缠，先保大小再谈拆几何  
- `ensure_template_slot3_fixed` 只做 ×4/3；不要在转换时重复乘

### 6. 工作区／监视误判

- `0x2E50` 开头不一定是 Hotbar1 → 监视 `work=None`／假 `OVERWRITE_WORK`  
- 切分辨率／切介面设定 → `IGNORE_RES`／`IGNORE_LAYOUT`，不是预设槽被盖  
- ADDON **唯读**时游戏改不了盘；工具反复「执行转换」会冲掉手动微调

### 7. 把个人微调坐标写进通用工具

- 已否决：会破坏通用性  
- 坐标留在用户自己的 ADDON／游戏内调整；工具只做 % 与稳定式 scale／wh

### 8. Git 假快照

- `git_snapshot` 若 commit 失败仍打印旧 HEAD → **没有还原点**  
- 勿对「未成功的 snapshot」执行 `git restore .`（会丢掉整段会话修复）  
- 成功标志：`git log -1` 出现刚写的 `snapshot: ...` 信息

### 9. 改完不重编 EXE／游戏开着测

- 改 `SLOT3_*`／`scale_factor` 后必须用 `build_exe.bat` 重编，只覆盖根目录唯一 EXE  
- 写 ADDON 前关游戏；否则记忆体仍是旧值

---

## 改码时检查清单

```
HUD UIScale change:
- [ ] 1. git_snapshot 成功（新 commit）
- [ ] 2. 100/150/200 路径未误伤（用户已确认正确）
- [ ] 3. 设定3：wh=範本1080；未抄设定2
- [ ] 4. 白名单 skip 全部预设槽
- [ ] 5. 300%：设定2/3 factor 对齐 200% 绝对；extra=1
- [ ] 6. python ffxiv_hud_uiscale.py --self-test
- [ ] 7. 重编 EXE → 仅根目录 `FFXIV_HUD_UIScale.exe`（`build_exe.bat`）
- [ ] 8. 测法：还原 200% 範本 → 转目标％ → 关游戏重开
```

---

## 相关文件

| 路径 | 用途 |
|------|------|
| `ffxiv-hud-uiscale/ffxiv_hud_uiscale.py` | 转换逻辑／GUI |
| `FFXIV_HUD_UIScale.exe` | 唯一交付 EXE（根目录） |
| `ffxiv-hud-uiscale/live_watch_addon.py` | ADDON 覆写监视（分类 IGNORE／TOOL／OVERWRITE） |
| `scripts/git_snapshot.ps1` | 修改前还原点 |
| `.cursor/skills/ffxiv-test-crash-triage/` | 测工具时闪退（别跟 UIScale 倍率混谈） |

ADDON.DAT **不在 git**；角色盘改前用工具内建 `backup_HUD_*`。
