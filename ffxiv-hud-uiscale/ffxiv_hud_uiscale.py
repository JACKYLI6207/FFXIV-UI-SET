#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FFXIV HUD 介面縮放轉換工具

遊戲規則（UiHighScale）：
  0=100%  1=150%  2=200%  3=300%
  實際畫面大小 ≈ ADDON 內 scale × 引擎有效倍率

介面設定槽位對應解析度：
  1 = 4K (3840×2160)
  2 = 2K (2560×1440)
  3 = 1080P (1920×1080)

ADDON 布局區（只改 scale）：
  0x31A0 / 0x3FA0 / 0x4DA0 = 介面設定 1/2/3（4K/2K/1080），各 112 元件
  0x2E50 = 目前 HUD 工作區（align16；若其它副本漏改，遊戲會讀舊值再寫回這裡）
  0x5BA0.. = 設定3 後續／含 0x5DE0 第四套 Hotbar 布局
  0x3140 = 設定1 前方三段高 scale
  另：全檔 align0 + align16 上「预设槽 UID 白名單」副本必須一併改，否則會回蓋

補償：以正確 200% 範本為錨；全槽 factor = 範本％/目標％（200→150 即 ×4/3）

重要：轉換前關遊戲；禁止無白名單的盲目 float 掃描
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import struct
import sys
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

LAYOUT_COUNT = 112
ELEMENT_SIZE = 32
LAYOUT_OFFSETS = {
    1: 0x31A0,  # 介面設定 1（4K）
    2: 0x3FA0,  # 介面設定 2（2K）
    3: 0x4DA0,  # 介面設定 3（1080P）
}
SLOT_LABELS = {1: "4K", 2: "2K", 3: "1080P"}
HOTBAR1 = 0xC48D3605
EXPECTED_SIZE = 98336
DEFAULT_BASELINE = 200
# 舊 200% 範本把 1080P 槽按 1920/3840=1/2 縮過猛；修正為與 2K 槽同級 scale（×4/3）
SLOT3_TEMPLATE_SCALE_FIX = (2.0 / 3.0) / 0.5  # == 4/3
# 1080 穩定式（详见 .cursor/skills/ffxiv-hud-uiscale/SKILL.md）：
# - 寬高永遠保留範本设定3（312…），绝不抄设定2
# - 100/150：scale = 線性 × SLOT3_STABLE_VS_LINEAR（0.73125；150% Hotbar=0.65）
# - 300%：设定2/3 factor 对齐 200% 绝对；设定3 extra=1 → Hotbar≈0.667
SLOT3_STABLE_REF_TEMPLATE_SC = 2.0 / 3.0
SLOT3_STABLE_REF_FACTOR_150 = 200.0 / 150.0
SLOT3_STABLE_HOTBAR_TARGET_150 = 0.65
SLOT3_STABLE_VS_LINEAR = SLOT3_STABLE_HOTBAR_TARGET_150 / (
    SLOT3_STABLE_REF_TEMPLATE_SC * SLOT3_STABLE_REF_FACTOR_150
)  # == 0.73125
# 兼容舊訊息／測試別名：指 150% 目標 Hotbar
SLOT3_STABLE_HOTBAR_TARGET = SLOT3_STABLE_HOTBAR_TARGET_150
# 槽外工作區：(偏移, 最大元件數)。0x2E50 與 0x31A0 不對齊，最多 50 格，禁止用 112。
# 0x5BA0=設定3 結尾之後；含 0x5DE0 前方約 18 格漏網 UI（300% 右上巨大常見來源）
EXTRA_LAYOUTS: tuple[tuple[int, int], ...] = (
    (0x2E50, 50),
    (0x5BA0, 98),
)
# 設定1 Hotbar 前方三段（高 scale，先前漏改）
ORPHAN_SCALE_OFFSETS: tuple[int, ...] = (0x3140, 0x3160, 0x3180)

UI_SCALES = {
    100: "100% (HD) — 基本尺寸",
    150: "150% (FullHD) — 1728×972 及以上",
    200: "200% (WQHD) — 2304×1296 及以上",
    300: "300% (4K) — 3456×1944 及以上",
}

# FFXIV.cfg: UiHighScale 0/1/2/3 ↔ 100/150/200/300
UIHIGH_TO_PCT = {0: 100, 1: 150, 2: 200, 3: 300}
PCT_TO_UIHIGH = {v: k for k, v in UIHIGH_TO_PCT.items()}

# 相對正確 200% 範本：
# 设定1：factor = 範本％/目標％
# 设定2/3：100/150/200 同上；300% 例外——保持「200% 时的绝对 scale」
#   （再 ×2/3 会过小：2K/1080 分辨率下要切设定1 才正常）
# Hotbar@150 ≈ (1.333, 0.889, 0.65)；@100 ≈ (2.0, 1.333, 0.975)
# Hotbar@300 ≈ (0.667, 0.667, 0.667)  # 2/3 不再相对 200% 缩小
FACTOR_FROM_200: dict[int, dict[int, float]] = {
    1: {100: 2.0, 150: 200.0 / 150.0, 200: 1.0, 300: 200.0 / 300.0},
    2: {100: 2.0, 150: 200.0 / 150.0, 200: 1.0, 300: 1.0},
    3: {100: 2.0, 150: 200.0 / 150.0, 200: 1.0, 300: 1.0},
}


def scale_factor(template_pct: int, target_pct: int, slot: int = 1) -> float:
    """範本％ → 目標％。设定1 恒为 範本/目標；设定2/3 在 300% 对齐 200% 绝对 scale。"""
    if template_pct not in UI_SCALES:
        raise ValueError(f"無效範本％: {template_pct}")
    if target_pct not in UI_SCALES:
        raise ValueError(f"無效目標％: {target_pct}")
    if slot not in LAYOUT_OFFSETS:
        raise ValueError(f"無效槽位: {slot}")
    if template_pct == target_pct:
        return 1.0
    # 100/150/200：三槽同一公式（已驗證正確，勿改）
    if target_pct != 300 or slot == 1:
        return float(template_pct) / float(target_pct)
    # 300% 设定2/3：落到与「範本→200%」相同的绝对 scale（通常即保持 200% 範本值）
    return float(template_pct) / 200.0


def factor_matrix_text(template_pct: int) -> str:
    """顯示此範本對四種目標、三個槽位的倍率表。"""
    lines = [f"範本 {template_pct}% → 各槽位 scale 倍率（宽高：设定1/2 不變；设定3 穩定式保留範本1080）："]
    for tgt in UI_SCALES:
        mark = "  ← 還原範本" if tgt == template_pct else ""
        parts = [
            f"{SLOT_LABELS[s]}×{scale_factor(template_pct, tgt, s):.4f}"
            for s in LAYOUT_OFFSETS
        ]
        line = f"  → {tgt}%  {', '.join(parts)}{mark}"
        if tgt != template_pct:
            fac3 = scale_factor(template_pct, tgt, 3)
            line += (
                f" ｜设定3 Hotbar≈{slot3_stable_hotbar_target(fac3, tgt):.3f}"
            )
        lines.append(line)
    return "\n".join(lines)


def is_addon_path(addon: Path) -> bool:
    try:
        return bool(addon) and addon.name not in ("", ".", "..") and str(addon) not in (".", "")
    except Exception:
        return False


def tool_state_path(addon: Path) -> Path:
    """Sidecar JSON next to ADDON.DAT (baseline + template pointers)."""
    if not is_addon_path(addon):
        raise ValueError("ADDON.DAT 路徑無效")
    return addon.with_name("ADDON.hud_uiscale.json")


def template_dir_for(addon: Path) -> Path:
    return addon.parent / "HUD_UIScale_template"


def template_addon_path(addon: Path) -> Path:
    return template_dir_for(addon) / "ADDON.DAT"


def uiscale_lock_path(addon: Path) -> Path:
    """遊戲切设定1/2 會把 4K 槽抄成 2K；保護行程用此檔反覆蓋回正確轉換結果。"""
    return addon.with_name(addon.name + ".uiscale_lock")


def write_uiscale_lock(addon: Path, data: bytes) -> Path:
    lock = uiscale_lock_path(addon)
    clear_readonly(lock)
    lock.write_bytes(data)
    return lock


def template_meta_path(addon: Path) -> Path:
    return template_dir_for(addon) / "template.json"


def load_state(addon: Path) -> dict:
    if not is_addon_path(addon):
        return {}
    sp = tool_state_path(addon)
    if sp.is_file():
        try:
            return json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_state(addon: Path, **fields) -> None:
    sp = tool_state_path(addon)
    data = load_state(addon)
    data.update(fields)
    data["addon"] = str(addon)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    sp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_baseline(addon: Path) -> int:
    data = load_state(addon)
    try:
        pct = int(data.get("baseline_pct", DEFAULT_BASELINE))
        if pct in UI_SCALES:
            return pct
    except Exception:
        pass
    return DEFAULT_BASELINE


def load_template_pct(addon: Path) -> int | None:
    meta = template_meta_path(addon)
    if meta.is_file():
        try:
            pct = int(json.loads(meta.read_text(encoding="utf-8")).get("template_pct"))
            if pct in UI_SCALES:
                return pct
        except Exception:
            pass
    data = load_state(addon)
    try:
        pct = int(data.get("template_pct", 0))
        if pct in UI_SCALES:
            return pct
    except Exception:
        pass
    return None


def has_template(addon: Path) -> bool:
    return template_addon_path(addon).is_file() and load_template_pct(addon) is not None


def default_addon_candidates() -> list[Path]:
    docs = Path(os.path.expandvars(r"%USERPROFILE%\Documents\My Games"))
    roots = [
        docs / "FINAL FANTASY XIV - TC",
        docs / "FINAL FANTASY XIV - A Realm Reborn",
    ]
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        for p in sorted(root.glob("FFXIV_CHR*/ADDON.DAT")):
            found.append(p)
    return found


def find_ffxiv_cfg(addon: Path) -> Path | None:
    # .../FINAL FANTASY XIV - TC/FFXIV_CHR.../ADDON.DAT → sibling FFXIV.cfg
    parent = addon.parent.parent
    cfg = parent / "FFXIV.cfg"
    return cfg if cfg.is_file() else None


def read_cfg_int(cfg: Path, key: str) -> int | None:
    try:
        for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith(key):
                parts = line.split()
                if len(parts) >= 2:
                    return int(parts[1])
    except Exception:
        pass
    return None


def suggest_work_slot(addon: Path) -> int:
    """依目前解析度建議工作區：≤1920→设定3（1080），否則设定2。"""
    cfg = find_ffxiv_cfg(addon)
    if cfg is not None:
        w = read_cfg_int(cfg, "ScreenWidth")
        if w is not None and w <= 1920:
            return 3
    return 2


def read_uihigh_pct(cfg: Path) -> int | None:
    try:
        for line in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("UiHighScale"):
                parts = line.split()
                if len(parts) >= 2:
                    return UIHIGH_TO_PCT.get(int(parts[1]))
    except Exception:
        pass
    return None


def write_uihigh_pct(cfg: Path, pct: int) -> None:
    val = PCT_TO_UIHIGH[pct]
    lines = cfg.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    replaced = False
    for line in lines:
        if line.startswith("UiHighScale"):
            nl = "\n" if line.endswith("\n") else ""
            if line.endswith("\r\n"):
                nl = "\r\n"
            elif line.endswith("\n"):
                nl = "\n"
            out.append(f"UiHighScale\t{val}{nl}")
            replaced = True
        else:
            out.append(line)
    if not replaced:
        out.append(f"\nUiHighScale\t{val}\n")
    cfg.write_text("".join(out), encoding="utf-8")


def game_seems_running() -> list[str]:
    """回傳仍在執行、會蓋寫 ADDON.DAT 的行程名稱。"""
    if sys.platform != "win32":
        return []
    names = ("ffxiv_dx11.exe", "ffxiv.exe", "ffxiv_dx9.exe")
    found: list[str] = []
    try:
        import subprocess

        for name in names:
            out = subprocess.check_output(
                ["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"],
                text=True,
                errors="ignore",
            )
            if name.lower() in out.lower():
                found.append(name)
    except Exception:
        pass
    return found


def require_game_closed() -> None:
    running = game_seems_running()
    if running:
        raise RuntimeError(
            "偵測到仍在執行："
            + ", ".join(running)
            + "\n請先結束後再寫入，避免與工具同時改 ADDON.DAT。"
        )


def parse_element(buf: bytes | bytearray, off: int) -> dict:
    uid = struct.unpack_from("<I", buf, off)[0]
    x, y, scale = struct.unpack_from("<fff", buf, off + 4)
    w, h = struct.unpack_from("<HH", buf, off + 20)
    return {"uid": uid, "x": x, "y": y, "scale": scale, "w": w, "h": h}


def scale_layout_range_inplace(
    data: bytearray,
    template: bytes,
    layout_off: int,
    factor: float,
    count: int = LAYOUT_COUNT,
) -> tuple[int, int]:
    """改 layout_off 起 count 個元件的 scale。回傳 (changed, hotbar_hits)。"""
    changed = 0
    hotbar_hits = 0
    for i in range(count):
        o = layout_off + i * ELEMENT_SIZE
        if o + 16 > len(data) or o + 16 > len(template):
            break
        uid = struct.unpack_from("<I", template, o)[0]
        if uid == 0:
            continue
        tsc = struct.unpack_from("<f", template, o + 12)[0]
        struct.pack_into("<f", data, o + 12, tsc * factor)
        changed += 1
        if uid == HOTBAR1:
            hotbar_hits += 1
    return changed, hotbar_hits


def scale_orphan_offsets_inplace(
    data: bytearray, template: bytes, factor: float, offsets: tuple[int, ...]
) -> int:
    """逐一偏移寫 scale（設定1 前方漏網元件）。"""
    changed = 0
    for o in offsets:
        if o + 16 > len(data) or o + 16 > len(template):
            continue
        uid = struct.unpack_from("<I", template, o)[0]
        if uid == 0:
            continue
        tsc = struct.unpack_from("<f", template, o + 12)[0]
        struct.pack_into("<f", data, o + 12, tsc * factor)
        changed += 1
    return changed


def scale_extra_layouts_inplace(
    data: bytearray,
    template: bytes,
    factors_by_off: dict[int, float],
) -> tuple[int, int, list[int]]:
    """工作區整區等比例；各區可用不同倍率；0x2E50 長度受限防錯位。"""
    changed = 0
    hotbar_hits = 0
    hotbar_offs: list[int] = []
    for extra, count in EXTRA_LAYOUTS:
        if extra + ELEMENT_SIZE > len(data):
            continue
        factor = factors_by_off.get(extra)
        if factor is None:
            continue
        n, hb = scale_layout_range_inplace(
            data, template, extra, factor, count=count
        )
        changed += n
        hotbar_hits += hb
        for i in range(count):
            o = extra + i * ELEMENT_SIZE
            if o + 4 > len(data):
                break
            if struct.unpack_from("<I", data, o)[0] == HOTBAR1:
                hotbar_offs.append(o)
                break
    return changed, hotbar_hits, hotbar_offs


def apply_slot_factors_inplace(
    data: bytearray,
    template: bytes,
    factors: dict[int, float],
    slots: list[int],
    *,
    work_slot: int = 2,
) -> tuple[int, int, list[int]]:
    """
    直寫预设槽。
    work_slot：工作區 0x2E50 對齊哪一槽（2=2K 預設；測 1080 請用 3，並抄寬高）。
    """
    changed = 0
    hotbar_hits = 0
    hotbar_offs: list[int] = []

    for slot in slots:
        fac = factors[slot]
        n, hb = scale_layout_range_inplace(
            data, template, LAYOUT_OFFSETS[slot], fac
        )
        changed += n
        hotbar_hits += hb
        off = LAYOUT_OFFSETS[slot]
        for i in range(LAYOUT_COUNT):
            o = off + i * ELEMENT_SIZE
            if struct.unpack_from("<I", data, o)[0] == HOTBAR1:
                hotbar_offs.append(o)
                break
        if slot == 1:
            changed += scale_orphan_offsets_inplace(
                data, template, fac, ORPHAN_SCALE_OFFSETS
            )

    if slots:
        fac1 = factors[1] if 1 in slots else factors[slots[0]]
        fac_work = (
            factors[work_slot]
            if work_slot in factors
            else factors[2] if 2 in factors else fac1
        )
        n, hb, offs = scale_extra_layouts_inplace(
            data,
            template,
            {
                0x2E50: fac_work,
                0x5BA0: fac1,
            },
        )
        changed += n
        hotbar_hits += hb
        hotbar_offs.extend(offs)
        # 工作區對齊指定槽；1080 必須連 w/h 一起抄，否則畫面仍是 2K 尺寸
        if work_slot in slots:
            changed += sync_work_area_from_slot(
                data,
                template,
                slot=work_slot,
                work_off=0x2E50,
                work_count=50,
                copy_geometry=(work_slot == 3),
            )
        n2, hb2, offs2 = scale_uid_whitelist_copies_inplace(
            data, template, factors, slots
        )
        changed += n2
        hotbar_hits += hb2
        hotbar_offs.extend(offs2)
    return changed, hotbar_hits, hotbar_offs


def slot3_stable_extra_mult(
    factor: float, target_pct: int | None = None
) -> float:
    """
    相對「範本×factor」的額外收縮。
    100/150：150% 校準 ×0.731；300%：不再額外縮（2/3 槽已用特殊 factor）。
    """
    _ = factor
    if target_pct == 300:
        return 1.0
    return SLOT3_STABLE_VS_LINEAR


def slot3_stable_hotbar_target(
    factor: float, target_pct: int | None = None
) -> float:
    """參考 Hotbar（範本≈2/3）在此 factor／目標％下的稳定式目標 scale。"""
    return (
        SLOT3_STABLE_REF_TEMPLATE_SC
        * factor
        * slot3_stable_extra_mult(factor, target_pct)
    )


def slot3_stable_scale(
    template_sc: float, factor: float, target_pct: int | None = None
) -> float:
    return template_sc * factor * slot3_stable_extra_mult(factor, target_pct)


def stabilize_slot3_for_game_wh_copy(
    data: bytearray,
    template: bytes,
    factor: float,
    target_pct: int | None = None,
) -> int:
    """
    1080 穩定式（修正糾纏版）：
    - scale = 範本 × factor × extra（100/150 用 0.731；300% extra=1）
    - 寬高 = 範本设定3（如 312×36），绝不抄设定2
    绝不修改设定2。
    """
    off3 = LAYOUT_OFFSETS[3]
    n = 0
    for i in range(LAYOUT_COUNT):
        o3 = off3 + i * ELEMENT_SIZE
        uid = struct.unpack_from("<I", template, o3)[0]
        if uid == 0:
            continue
        t3sc = struct.unpack_from("<f", template, o3 + 12)[0]
        t3w, t3h = struct.unpack_from("<HH", template, o3 + 20)
        struct.pack_into(
            "<f", data, o3 + 12, slot3_stable_scale(t3sc, factor, target_pct)
        )
        struct.pack_into("<HH", data, o3 + 20, t3w, t3h)
        n += 1
    return n


def sync_work_area_from_slot(
    data: bytearray,
    template: bytes,
    *,
    slot: int,
    work_off: int,
    work_count: int,
    copy_geometry: bool = False,
) -> int:
    """工作區與指定槽相同 UID：抄 scale；copy_geometry 時連 xy/wh（1080 用）。"""
    slot_off = LAYOUT_OFFSETS[slot]
    by_uid: dict[int, tuple[float, float, float, int, int]] = {}
    for i in range(LAYOUT_COUNT):
        o = slot_off + i * ELEMENT_SIZE
        uid = struct.unpack_from("<I", data, o)[0]
        if uid == 0:
            continue
        x, y, sc = struct.unpack_from("<fff", data, o + 4)
        w, h = struct.unpack_from("<HH", data, o + 20)
        by_uid[uid] = (x, y, sc, w, h)
    n = 0
    for i in range(work_count):
        o = work_off + i * ELEMENT_SIZE
        if o + 24 > len(data):
            break
        uid = struct.unpack_from("<I", template, o)[0]
        if uid == 0 or uid not in by_uid:
            continue
        x, y, sc, w, h = by_uid[uid]
        struct.pack_into("<f", data, o + 12, sc)
        if copy_geometry:
            struct.pack_into("<ff", data, o + 4, x, y)
            struct.pack_into("<HH", data, o + 20, w, h)
        n += 1
    return n


def _preset_element_offsets(slots: set[int] | frozenset[int]) -> set[int]:
    covered: set[int] = set()
    for slot in slots:
        off = LAYOUT_OFFSETS[slot]
        for i in range(LAYOUT_COUNT):
            covered.add(off + i * ELEMENT_SIZE)
    return covered


def push_slot_to_non_preset_copies(
    data: bytearray,
    template: bytes,
    *,
    slot: int,
    skip_slots: frozenset[int],
) -> tuple[int, int, list[int]]:
    """
    把指定槽（通常设定3）的 scale+xy+wh 推到全檔同 UID 副本。
    跳過 skip_slots 预设区 —— 150% 2K（设定2）等已正確部分一律不碰。
    漏寫這些副本時，遊戲會讀到舊的 624×72 再回寫工作區／设定3。
    """
    slot_off = LAYOUT_OFFSETS[slot]
    by_uid: dict[int, tuple[float, float, float, int, int]] = {}
    for i in range(LAYOUT_COUNT):
        o = slot_off + i * ELEMENT_SIZE
        uid = struct.unpack_from("<I", data, o)[0]
        if uid == 0:
            continue
        x, y, sc = struct.unpack_from("<fff", data, o + 4)
        w, h = struct.unpack_from("<HH", data, o + 20)
        by_uid[uid] = (x, y, sc, w, h)

    skip = _preset_element_offsets(set(skip_slots) | {slot})
    changed = 0
    hotbar_hits = 0
    hotbar_offs: list[int] = []
    for start in (0, 16):
        for o in range(start, len(template) - 24, ELEMENT_SIZE):
            if o in skip:
                continue
            uid = struct.unpack_from("<I", template, o)[0]
            src = by_uid.get(uid)
            if src is None:
                continue
            if not _plausible_hud_element(template, o):
                continue
            x, y, sc, w, h = src
            struct.pack_into("<ff", data, o + 4, x, y)
            struct.pack_into("<f", data, o + 12, sc)
            struct.pack_into("<HH", data, o + 20, w, h)
            changed += 1
            if uid == HOTBAR1:
                hotbar_hits += 1
                hotbar_offs.append(o)
    return changed, hotbar_hits, hotbar_offs


def _covered_offsets(slots: list[int] | None = None) -> set[int]:
    """
    白名單掃描的跳過區。
    必須永遠含設定 1/2/3 整塊預設區：三槽 UID 相同，是平行配置不是副本。
    slots 參數保留相容，不再用來決定是否保護未勾選槽。
    """
    del slots  # 明示：不依勾選縮小保護範圍
    covered = _preset_element_offsets(frozenset(LAYOUT_OFFSETS))
    for extra, count in EXTRA_LAYOUTS:
        for i in range(count):
            covered.add(extra + i * ELEMENT_SIZE)
    for o in ORPHAN_SCALE_OFFSETS:
        covered.add(o)
    return covered


def _plausible_hud_element(template: bytes, o: int) -> bool:
    if o + 22 > len(template):
        return False
    uid = struct.unpack_from("<I", template, o)[0]
    if uid == 0 or uid < 0x10000:
        return False
    x, y, sc = struct.unpack_from("<fff", template, o + 4)
    if not (-30.0 <= x <= 250.0 and -30.0 <= y <= 250.0):
        return False
    if not (0.25 <= sc <= 4.0):
        return False
    w, h = struct.unpack_from("<HH", template, o + 20)
    return 1 <= w <= 2000 and 1 <= h <= 2000


def scale_uid_whitelist_copies_inplace(
    data: bytearray,
    template: bytes,
    factors: dict[int, float],
    slots: list[int],
) -> tuple[int, int, list[int]]:
    """
    改所有「预设槽出現過的 UID」的槽外副本（align0 + align16）。
    永不寫入設定 1/2/3 預設區（同 UID ≠ 可覆寫副本）。
    漏改槽外副本時，遊戲會讀舊 scale 進記憶體再寫回 0x2E50。
    """
    uid_refs: dict[int, list[tuple[int, float]]] = {}
    for slot in slots:
        off = LAYOUT_OFFSETS[slot]
        for i in range(LAYOUT_COUNT):
            o = off + i * ELEMENT_SIZE
            uid = struct.unpack_from("<I", template, o)[0]
            if uid == 0:
                continue
            sc = struct.unpack_from("<f", template, o + 12)[0]
            uid_refs.setdefault(uid, []).append((slot, sc))

    covered = _covered_offsets()
    changed = 0
    hotbar_hits = 0
    hotbar_offs: list[int] = []
    # align0 與 align16（0x2E50 所在網格）；已覆蓋區跳過
    for start in (0, 16):
        for o in range(start, len(template) - 16, ELEMENT_SIZE):
            if o in covered:
                continue
            uid = struct.unpack_from("<I", template, o)[0]
            refs = uid_refs.get(uid)
            if not refs:
                continue
            if not _plausible_hud_element(template, o):
                continue
            tsc = struct.unpack_from("<f", template, o + 12)[0]
            slot, _ = min(refs, key=lambda r: abs(r[1] - tsc))
            fac = factors[slot]
            struct.pack_into("<f", data, o + 12, tsc * fac)
            changed += 1
            if uid == HOTBAR1:
                hotbar_hits += 1
                hotbar_offs.append(o)
    return changed, hotbar_hits, hotbar_offs


def slot_hotbar_wh(data: bytes, slot: int) -> tuple[int, int] | None:
    off = LAYOUT_OFFSETS[slot]
    for i in range(LAYOUT_COUNT):
        o = off + i * ELEMENT_SIZE
        if struct.unpack_from("<I", data, o)[0] == HOTBAR1:
            return struct.unpack_from("<HH", data, o + 20)
    return None


def work_hotbar_wh(data: bytes) -> tuple[int, int] | None:
    if len(data) < 0x2E50 + 24:
        return None
    if struct.unpack_from("<I", data, 0x2E50)[0] != HOTBAR1:
        return None
    return struct.unpack_from("<HH", data, 0x2E50 + 20)


def resolve_work_slot_for_reapply(
    state: dict, live: bytes, template: bytes
) -> int:
    """
    已啟用 1080 穩定式（slot3_stable_mode / work_slot=3）則維持 3。
    若设定3 scale 仍是未補償值（≈设定2）但宽高已是设定2 → 強制 3 重寫補償。
    """
    ws = int(state.get("work_slot", 2) or 2)
    if ws not in LAYOUT_OFFSETS:
        ws = 2
    if state.get("slot3_stable_mode") or ws == 3:
        return 3
    s2sc = struct.unpack_from("<f", live, LAYOUT_OFFSETS[2] + 12)[0]
    s3sc = struct.unpack_from("<f", live, LAYOUT_OFFSETS[3] + 12)[0]
    s2wh = slot_hotbar_wh(live, 2)
    s3wh = slot_hotbar_wh(live, 3)
    # 典型壞況：宽高已被遊戲抄成设定2，scale 卻還停在 0.889（未×0.5）
    if (
        s2wh
        and s3wh
        and s2wh == s3wh
        and abs(s3sc - s2sc) < 1e-3
        and s2wh[0] >= 500
    ):
        return 3
    return ws


def reapply_working_area_from_template(
    addon_path: Path, *, lock_file: bool = False
) -> str:
    """
    進遊戲後若工作區／设定3 寬高被蓋回 2K，依上次轉換從範本完整重寫
    （三槽 scale + 设定3 幾何推到工作區／副本）。设定1/2 预设区保持範本×倍率，不額外改幾何。
    """
    if not has_template(addon_path):
        raise ValueError("無範本，無法重寫工作區")
    state = load_state(addon_path)
    factors_raw = state.get("last_factors") or {}
    try:
        factors = {int(k): float(v) for k, v in factors_raw.items()}
    except Exception as e:
        raise ValueError(f"無有效 last_factors：{e}") from e
    if not factors:
        raise ValueError("尚未做過轉換，無 last_factors")
    slots = [s for s in LAYOUT_OFFSETS if s in factors]
    template = template_addon_path(addon_path).read_bytes()
    live_before = addon_path.read_bytes()
    work_slot = resolve_work_slot_for_reapply(state, live_before, template)
    # 必須從範本重建：游戏会把设定3 / 工作區 Hotbar wh 盖成 624×72
    live = bytearray(template)
    n, hb, offs = apply_slot_factors_inplace(
        live, template, factors, slots, work_slot=work_slot
    )
    try:
        tgt_pct = int(state.get("last_target_pct") or 0) or None
    except Exception:
        tgt_pct = None
    slot3_stable = 3 in slots and 3 in factors and (
        abs(factors[3] - 1.0) > 1e-9 or tgt_pct == 300
    )
    if slot3_stable:
        n += stabilize_slot3_for_game_wh_copy(
            live, template, factors[3], target_pct=tgt_pct
        )
        if work_slot == 3:
            n += sync_work_area_from_slot(
                live,
                template,
                slot=3,
                work_off=0x2E50,
                work_count=50,
                copy_geometry=True,
            )
            n_push, hb_push, _offs = push_slot_to_non_preset_copies(
                live,
                template,
                slot=3,
                skip_slots=frozenset({1, 2}),
            )
            n += n_push
            hb += hb_push
    clear_readonly(addon_path)
    atomic_write_bytes(addon_path, bytes(live))
    if lock_file:
        set_readonly(addon_path)
    # 記住實際使用的 work_slot，避免下次又用 2 把 624 寫回工作區
    state["work_slot"] = work_slot
    sc = struct.unpack_from("<f", live, 0x2E50 + 12)[0]
    wh3 = slot_hotbar_wh(live, 3)
    wwh = work_hotbar_wh(live)
    state["expected_work_2e50"] = sc
    if wh3:
        state["expected_slot3_wh"] = list(wh3)
    state["slot3_stable_mode"] = bool(slot3_stable and work_slot == 3)
    # state 裡可能已有 addon，不可再傳進 save_state 造成重複參數
    save_state(
        addon_path,
        **{k: v for k, v in state.items() if k not in ("addon", "updated_at")},
    )
    wh3s = f"{wh3[0]}x{wh3[1]}" if wh3 else "?"
    wwhs = f"{wwh[0]}x{wwh[1]}" if wwh else "?"
    return (
        f"已從範本完整重寫：改 {n} 處，Hotbar1 命中 {hb}，"
        f"work_slot={work_slot}，0x2E50={sc:.4f}/{wwhs}，设定3 Hotbar wh={wh3s}"
        + ("，含1080穩定式" if slot3_stable else "")
    )


def hotbar_scales(data: bytes) -> dict[int, float]:
    out: dict[int, float] = {}
    for slot, off in LAYOUT_OFFSETS.items():
        out[slot] = struct.unpack_from("<f", data, off + 12)[0]
    return out


def verify_scaled_from_template(
    live: bytes,
    template: bytes,
    factors: dict[int, float] | float,
    slots: list[int],
) -> list[str]:
    """確認選取槽位的每個非空元件 scale 都已正確套用；回傳錯誤列表。"""
    errors: list[str] = []
    for slot in slots:
        fac = factors if isinstance(factors, (int, float)) else factors[slot]
        off = LAYOUT_OFFSETS[slot]
        bad = 0
        first = None
        for i in range(LAYOUT_COUNT):
            o = off + i * ELEMENT_SIZE
            uid = struct.unpack_from("<I", template, o)[0]
            if uid == 0:
                continue
            tsc = struct.unpack_from("<f", template, o + 12)[0]
            lsc = struct.unpack_from("<f", live, o + 12)[0]
            expect = tsc * fac
            if abs(lsc - expect) > 1e-4:
                bad += 1
                if first is None:
                    first = (i, uid, tsc, lsc, expect)
        if bad:
            i, uid, tsc, lsc, expect = first  # type: ignore
            errors.append(
                f"介面設定 {slot}: {bad} 個元件未正確寫入 "
                f"(例 i={i} uid={uid:08X} 得到 {lsc:.4f} 期望 {expect:.4f})"
            )
    return errors


def verify_slot3_stabilized(
    live: bytes,
    template: bytes,
    factor: float,
    target_pct: int | None = None,
) -> list[str]:
    """验证设定3：scale=範本×factor×extra；宽高保持範本设定3（不与设定2纠缠）。"""
    errors: list[str] = []
    off3 = LAYOUT_OFFSETS[3]
    bad_sc = bad_wh = 0
    first = None
    for i in range(LAYOUT_COUNT):
        o3 = off3 + i * ELEMENT_SIZE
        uid = struct.unpack_from("<I", template, o3)[0]
        if uid == 0:
            continue
        t3sc = struct.unpack_from("<f", template, o3 + 12)[0]
        t3w, t3h = struct.unpack_from("<HH", template, o3 + 20)
        lsc = struct.unpack_from("<f", live, o3 + 12)[0]
        lw, lh = struct.unpack_from("<HH", live, o3 + 20)
        expect_sc = slot3_stable_scale(t3sc, factor, target_pct)
        expect_wh = (t3w, t3h)
        if abs(lsc - expect_sc) > 1e-4:
            bad_sc += 1
            if first is None:
                first = (i, uid, lsc, expect_sc, lw, lh, expect_wh)
        if (lw, lh) != expect_wh:
            bad_wh += 1
            if first is None:
                first = (i, uid, lsc, expect_sc, lw, lh, expect_wh)
    if bad_sc or bad_wh:
        detail = ""
        if first:
            i, uid, lsc, expect_sc, lw, lh, expect_wh = first
            detail = (
                f" 例 i={i} uid={uid:08X} sc={lsc:.4f}/{expect_sc:.4f} "
                f"wh={lw}x{lh}/{expect_wh[0]}x{expect_wh[1]}"
            )
        errors.append(
            f"介面設定 3（1080 穩定式）: scale錯 {bad_sc}、宽高錯 {bad_wh}{detail}"
        )
    return errors


def fix_slot3_1080_in_addon_bytes(data: bytearray) -> tuple[int, int, float | None]:
    """
    修正舊 200% 範本设定3（1080P）：
    1) scale ×4/3（0.5 → ≈0.667，與设定2 同級）
    2) 若宽高被抄成与设定2 相同（如 Hotbar 624×72），改為一半（312×36）
    不改设定1/2。
    """
    src = bytes(data)
    n_sc, _hb = scale_layout_range_inplace(
        data, src, LAYOUT_OFFSETS[3], SLOT3_TEMPLATE_SCALE_FIX
    )
    off2 = LAYOUT_OFFSETS[2]
    off3 = LAYOUT_OFFSETS[3]
    n_wh = 0
    sample = None
    for i in range(LAYOUT_COUNT):
        o3 = off3 + i * ELEMENT_SIZE
        o2 = off2 + i * ELEMENT_SIZE
        uid = struct.unpack_from("<I", data, o3)[0]
        if uid == 0:
            continue
        w3, h3 = struct.unpack_from("<HH", data, o3 + 20)
        w2, h2 = struct.unpack_from("<HH", data, o2 + 20)
        if (w3, h3) == (w2, h2) and w3 >= 2 and h3 >= 2:
            struct.pack_into("<HH", data, o3 + 20, w3 // 2, h3 // 2)
            n_wh += 1
        if uid == HOTBAR1:
            sample = struct.unpack_from("<f", data, o3 + 12)[0]
    return n_sc, n_wh, sample


def ensure_template_slot3_fixed(addon_path: Path) -> str | None:
    """
    若範本设定3 仍是舊式過小（Hotbar scale≤0.55，或宽高被抄成设定2），
    則 scale×4/3 + 解開 2K 宽高，寫回範本。
    """
    tapp = template_addon_path(addon_path)
    if not tapp.is_file():
        return None
    raw = bytearray(tapp.read_bytes())
    hb = hotbar_scales(bytes(raw))
    wh3 = slot_hotbar_wh(bytes(raw), 3)
    wh2 = slot_hotbar_wh(bytes(raw), 2)
    need_scale = hb[3] <= 0.55
    need_wh = bool(wh3 and wh2 and wh3 == wh2 and wh3[0] >= 500)
    if not need_scale and not need_wh:
        return None
    # 若只缺宽高、scale 已對：暫時把 scale 路徑跳過——fix 函式會再 ×4/3，
    # 故僅 need_wh 時改走「只修宽高」避免重複放大。
    if need_scale:
        n_sc, n_wh, sample = fix_slot3_1080_in_addon_bytes(raw)
    else:
        n_sc = 0
        n_wh = 0
        sample = hb[3]
        off2 = LAYOUT_OFFSETS[2]
        off3 = LAYOUT_OFFSETS[3]
        for i in range(LAYOUT_COUNT):
            o3 = off3 + i * ELEMENT_SIZE
            o2 = off2 + i * ELEMENT_SIZE
            if struct.unpack_from("<I", raw, o3)[0] == 0:
                continue
            w3, h3 = struct.unpack_from("<HH", raw, o3 + 20)
            w2, h2 = struct.unpack_from("<HH", raw, o2 + 20)
            if (w3, h3) == (w2, h2) and w3 >= 2 and h3 >= 2:
                struct.pack_into("<HH", raw, o3 + 20, w3 // 2, h3 // 2)
                n_wh += 1
    atomic_write_bytes(tapp, bytes(raw))
    return (
        f"已修正 200% 範本的介面設定3（1080P）：scale改 {n_sc} 處"
        f"（×{SLOT3_TEMPLATE_SCALE_FIX:.4f}），宽高解開 {n_wh} 處"
        + (f"（Hotbar1 → {sample:.4f}）" if sample is not None else "")
    )


def detect_reverted_to_template(addon_path: Path) -> str | None:
    """若狀態說已轉到別的％，但 Hotbar1 仍等於範本，判定被遊戲蓋回。"""
    if not has_template(addon_path) or not addon_path.is_file():
        return None
    state = load_state(addon_path)
    base = state.get("baseline_pct")
    tpct = load_template_pct(addon_path)
    if base is None or tpct is None or int(base) == int(tpct):
        return None
    live = hotbar_scales(addon_path.read_bytes())
    tmpl = hotbar_scales(template_addon_path(addon_path).read_bytes())
    # 任一槽位 Hotbar 幾乎等於範本 → 被蓋回
    reverted = [
        s for s in LAYOUT_OFFSETS if abs(live[s] - tmpl[s]) < 1e-5
    ]
    if not reverted:
        return None
    return (
        f"警告：狀態標記為 {base}%，但介面設定 "
        f"{','.join(map(str, reverted))} 的 Hotbar1 仍是範本 {tpct}% 數值。"
        "多半是遊戲開著介面設定／保存時把檔案蓋回去了。請關閉遊戲後重新轉換。"
    )


def validate_addon(path: Path) -> str | None:
    if not path.is_file():
        return "找不到 ADDON.DAT"
    size = path.stat().st_size
    if size != EXPECTED_SIZE:
        return f"檔案大小不符（目前 {size}，預期 {EXPECTED_SIZE}）。請確認為本工具支援的版本。"
    data = path.read_bytes()
    if data[16:20] != b"ADDN":
        return "檔案標頭不是 ADDN，可能不是有效的 ADDON.DAT"
    for slot, off in LAYOUT_OFFSETS.items():
        uid = struct.unpack_from("<I", data, off)[0]
        if uid != HOTBAR1:
            return (
                f"介面設定 {slot} 起始偏移 0x{off:X} 不是 Hotbar1 "
                f"（讀到 0x{uid:08X}）。格式可能已變更，已中止。"
            )
    return None


def capture_template(addon_path: Path, template_pct: int) -> str:
    require_game_closed()
    err = validate_addon(addon_path)
    if err:
        raise ValueError(err)
    if template_pct not in UI_SCALES:
        raise ValueError("範本％無效")

    tdir = template_dir_for(addon_path)
    tdir.mkdir(parents=True, exist_ok=True)
    tapp = template_addon_path(addon_path)
    clear_readonly(tapp)
    shutil.copy2(addon_path, tapp)

    meta = {
        "template_pct": template_pct,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "source_addon": str(addon_path),
        "note": "之後所有％轉換都以此檔為唯一來源，不會在改過的檔上累乘",
    }
    template_meta_path(addon_path).write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    save_state(
        addon_path,
        baseline_pct=template_pct,
        template_pct=template_pct,
        template_path=str(tapp),
    )
    return (
        f"已擷取範本：{template_pct}%\n"
        f"範本檔：{tapp}\n"
        f"目前 ADDON 已標記為 {template_pct}%\n\n"
        f"{factor_matrix_text(template_pct)}\n\n"
        "之後按「執行轉換」會永遠從此範本算出任一目標％（不累乘）。"
    )


def restore_template(addon_path: Path) -> str:
    require_game_closed()
    tapp = template_addon_path(addon_path)
    if not tapp.is_file():
        raise ValueError("尚未擷取範本，請先按「擷取目前為範本」。")
    tpct = load_template_pct(addon_path)
    if tpct is None:
        raise ValueError("範本缺少％資訊，請重新擷取。")

    err = validate_addon(tapp)
    if err:
        raise ValueError(f"範本損壞：{err}")
    slot3_note = ensure_template_slot3_fixed(addon_path)

    backup_dir = (
        addon_path.parent.parent
        / f"backup_HUD_{datetime.now().strftime('%Y%m%d_%H%M%S')}_before_restore"
    )
    backup_dir.mkdir(parents=True, exist_ok=True)
    if addon_path.is_file():
        shutil.copy2(addon_path, backup_dir / "ADDON.DAT")

    clear_readonly(addon_path)
    shutil.copy2(tapp, addon_path)
    # 驗證還原
    if addon_path.read_bytes() != tapp.read_bytes():
        raise RuntimeError("還原後讀回不符，寫入失敗。")
    save_state(
        addon_path,
        baseline_pct=tpct,
        template_pct=tpct,
        expected_hotbar=hotbar_scales(tapp.read_bytes()),
    )

    cfg = find_ffxiv_cfg(addon_path)
    cfg_note = ""
    if cfg is not None:
        write_uihigh_pct(cfg, tpct)
        cfg_note = f"\n已同步 FFXIV.cfg UiHighScale → {tpct}%"

    # 還原後預設也鎖唯讀，避免一進遊戲又被蓋掉
    set_readonly(addon_path)

    extra = f"\n{slot3_note}" if slot3_note else ""
    return (
        f"已還原到範本 {tpct}%\n"
        f"來源：{tapp}\n"
        f"安全備份：{backup_dir / 'ADDON.DAT'}"
        f"{cfg_note}{extra}\n"
        "已設唯讀。\n\n"
        "請關閉遊戲後再啟動，並確認遊戲內高解析度介面尺寸也是同一％。"
    )


def clear_readonly(path: Path) -> None:
    if not path.is_file():
        return
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except Exception:
        pass
    if sys.platform == "win32":
        import subprocess

        subprocess.run(
            ["attrib", "-R", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        user = os.environ.get("USERNAME", "")
        if user:
            subprocess.run(
                ["icacls", str(path), "/remove:d", user],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )


def set_readonly(path: Path) -> None:
    """只設 attrib +R。禁止再用 icacls DENY（會導致遊戲「無法創建角色設定存檔」）。"""
    if sys.platform == "win32":
        import subprocess

        # 先清掉舊版留下的 DENY:W
        user = os.environ.get("USERNAME", "")
        if user:
            subprocess.run(
                ["icacls", str(path), "/remove:d", user],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        subprocess.run(
            ["attrib", "+R", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        lock = path.with_name("ADDON.DAT.uiscale_lock")
        try:
            clear_readonly(lock)
            lock.write_bytes(path.read_bytes())
        except Exception:
            pass
    else:
        os.chmod(path, stat.S_IREAD)


def is_readonly(path: Path) -> bool:
    if not path.is_file():
        return False
    if sys.platform == "win32":
        try:
            import subprocess

            out = subprocess.check_output(["attrib", str(path)], text=True, errors="ignore")
            return " R " in f" {out} " or out.lstrip().startswith("R") or " R" in out[:10]
        except Exception:
            return False
    return not (path.stat().st_mode & stat.S_IWRITE)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """同目錄暫存後取代，寫完立刻讀回核對。"""
    clear_readonly(path)
    tmp = path.with_name(path.name + ".tmp_uiscale")
    clear_readonly(tmp)
    tmp.write_bytes(data)
    os.replace(tmp, path)
    got = path.read_bytes()
    if got != data:
        raise RuntimeError(
            f"寫入後讀回不符（期望 {len(data)} bytes，實際 {len(got)}）。"
            "ADDON.DAT 沒有完整寫入。"
        )


def apply_conversion(
    addon_path: Path,
    target_pct: int,
    slots: list[int],
    sync_cfg: bool = True,
    lock_file: bool = True,
    work_slot: int = 2,
) -> str:
    require_game_closed()
    if not has_template(addon_path):
        raise ValueError("尚未擷取範本。請先在正確的％狀態下按「擷取目前為範本」。")
    template_pct = load_template_pct(addon_path)
    assert template_pct is not None
    tapp = template_addon_path(addon_path)

    err = validate_addon(tapp)
    if err:
        raise ValueError(f"範本損壞：{err}")
    if target_pct not in UI_SCALES:
        raise ValueError("目標％無效")
    if not slots:
        raise ValueError("請至少勾選一個介面設定（1/2/3）。")

    # 舊 1080P 範本若仍為 ×1/2，先自動修正再轉換
    slot3_fix_note = ensure_template_slot3_fixed(addon_path)

    factors = {
        s: scale_factor(template_pct, target_pct, s) for s in LAYOUT_OFFSETS
    }
    template_bytes = tapp.read_bytes()
    data = bytearray(template_bytes)

    backup_dir = (
        addon_path.parent.parent
        / f"backup_HUD_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    backup_dir.mkdir(parents=True, exist_ok=True)
    if addon_path.is_file():
        clear_readonly(addon_path)
        shutil.copy2(addon_path, backup_dir / "ADDON.DAT")

    lines = [
        f"範本 {template_pct}% → 目標 {target_pct}%",
        "反向補償（只改 scale，依槽位）： "
        + ", ".join(
            f"{SLOT_LABELS[s]}×{factors[s]:.4f}" for s in LAYOUT_OFFSETS
        ),
        f"來源範本: {tapp}",
        f"備份: {backup_dir / 'ADDON.DAT'}",
        "",
    ]
    if slot3_fix_note:
        lines.append(slot3_fix_note)
        lines.append("")

    slot3_stable = False
    if template_pct == target_pct:
        out = bytes(data)
        atomic_write_bytes(addon_path, out)
        lines.append("目標＝範本％，已直接寫入範本內容（未再縮放）。")
        verify_slots = list(LAYOUT_OFFSETS)
        factors_for_verify: dict[int, float] = {s: 1.0 for s in LAYOUT_OFFSETS}
    else:
        if work_slot not in LAYOUT_OFFSETS:
            work_slot = 2
        # 1080 穩定式：對抗遊戲把 2K 寬高抄進設定3
        # 300% 时 factors[3] 可能为 1.0，仍要跑稳定式锁 wh
        slot3_stable = 3 in slots and (
            abs(factors[3] - 1.0) > 1e-9 or target_pct == 300
        )
        # 只勾 1080（未勾 2K）時工作區必須對齊設定3，否則畫面仍吃 2K 工作區
        if slot3_stable and 2 not in slots:
            work_slot = 3

        n_all, hb_hits, hb_offs = apply_slot_factors_inplace(
            data, template_bytes, factors, slots, work_slot=work_slot
        )
        lines.append(
            f"工作區 0x2E50 對齊設定{work_slot}（{SLOT_LABELS[work_slot]}）"
            + ("，含寬高" if work_slot == 3 else "，只對 scale")
        )
        for slot in sorted(slots):
            lines.append(
                f"介面設定 {slot}（{SLOT_LABELS[slot]}）×{factors[slot]:.4f}"
            )
        if target_pct == 300 and (2 in slots or 3 in slots):
            lines.append(
                "300% 特例：设定2/3 保持 200% 绝对 scale（不再×2/3），"
                "避免 2K/1080 分辨率下过小、只能靠设定1。"
            )

        if slot3_stable:
            n_st = stabilize_slot3_for_game_wh_copy(
                data, template_bytes, factors[3], target_pct=target_pct
            )
            extra = slot3_stable_extra_mult(factors[3], target_pct)
            lines.append(
                f"已套用設定3 1080 穩定式：Hotbar≈"
                f"{slot3_stable_hotbar_target(factors[3], target_pct):.4f} "
                f"（×extra {extra:.4f}）"
                f"+ 保留範本1080寬高"
                f"（預設槽改 {n_st} 處；不抄設定2，避免糾纏）"
            )
            if work_slot == 3:
                n_sync = sync_work_area_from_slot(
                    data,
                    template_bytes,
                    slot=3,
                    work_off=0x2E50,
                    work_count=50,
                    copy_geometry=True,
                )
                # 預設 1/2/3 一律不推；只推槽外副本，避免 1080↔2K 糾纏
                n_push, hb_push, offs_push = push_slot_to_non_preset_copies(
                    data,
                    template_bytes,
                    slot=3,
                    skip_slots=frozenset({1, 2}),
                )
                hb_hits += hb_push
                hb_offs.extend(offs_push)
                lines.append(
                    f"工作區／槽外副本已推設定3："
                    f"sync {n_sync}、push {n_push}（Hotbar1 +{hb_push}）"
                )
            else:
                lines.append(
                    "工作區仍對齊設定2：只穩定設定3 預設槽，不把 1080 幾何推到工作區。"
                )

        lines.append(
            f"全檔合計: {n_all} 處 scale（Hotbar1 命中 {hb_hits} 處）"
        )
        for o in sorted(set(hb_offs)):
            sc = struct.unpack_from("<f", data, o + 12)[0]
            lines.append(f"  Hotbar1 @ 0x{o:X} → scale {sc:.4f}")
        for slot in sorted(slots):
            off = LAYOUT_OFFSETS[slot]
            sample_line = None
            for i in range(LAYOUT_COUNT):
                o = off + i * ELEMENT_SIZE
                el = parse_element(data, o)
                if el["uid"] == HOTBAR1:
                    tel = parse_element(template_bytes, o)
                    sample_line = (
                        f"  設定{slot} Hotbar1 "
                        f"{tel['scale']:.4f}→{el['scale']:.4f}, "
                        f"w/h {tel['w']}×{tel['h']}→{el['w']}×{el['h']}"
                    )
                    break
            if sample_line:
                lines.append(sample_line)
            else:
                lines.append(f"  設定{slot} @ 0x{off:X}: （無 Hotbar1 樣本）")
        unchecked = [s for s in LAYOUT_OFFSETS if s not in slots]
        if unchecked:
            lines.append(
                f"未勾選槽位 {', '.join(map(str, unchecked))}：保持範本原值"
                "（白名單亦不覆寫其預設區）"
            )
        out = bytes(data)
        atomic_write_bytes(addon_path, out)
        verify_slots = list(slots)
        factors_for_verify = {s: factors[s] for s in verify_slots}

    # 硬性驗證：讀回磁碟；設定3 穩定式改用專用檢查
    live = addon_path.read_bytes()
    verify_slots_scale = [
        s for s in verify_slots if not (s == 3 and slot3_stable)
    ]
    verrs = verify_scaled_from_template(
        live, template_bytes, factors_for_verify, verify_slots_scale
    )
    if slot3_stable and 3 in verify_slots:
        verrs.extend(
            verify_slot3_stabilized(
                live, template_bytes, factors[3], target_pct=target_pct
            )
        )
    # 未勾選的預設槽必須仍等於範本（防白名單誤傷）
    for s in LAYOUT_OFFSETS:
        if s in verify_slots:
            continue
        off = LAYOUT_OFFSETS[s]
        for i in range(LAYOUT_COUNT):
            o = off + i * ELEMENT_SIZE
            if struct.unpack_from("<I", template_bytes, o)[0] == 0:
                continue
            if live[o : o + ELEMENT_SIZE] != template_bytes[o : o + ELEMENT_SIZE]:
                verrs.append(
                    f"未勾選介面設定 {s} 被改寫（預設區應保持範本）"
                )
                break
    if verrs:
        atomic_write_bytes(addon_path, out)
        live = addon_path.read_bytes()
        verrs = verify_scaled_from_template(
            live, template_bytes, factors_for_verify, verify_slots_scale
        )
        if slot3_stable and 3 in verify_slots:
            verrs.extend(
                verify_slot3_stabilized(
                    live, template_bytes, factors[3], target_pct=target_pct
                )
            )
        for s in LAYOUT_OFFSETS:
            if s in verify_slots:
                continue
            off = LAYOUT_OFFSETS[s]
            for i in range(LAYOUT_COUNT):
                o = off + i * ELEMENT_SIZE
                if struct.unpack_from("<I", template_bytes, o)[0] == 0:
                    continue
                if live[o : o + ELEMENT_SIZE] != template_bytes[o : o + ELEMENT_SIZE]:
                    verrs.append(
                        f"未勾選介面設定 {s} 被改寫（預設區應保持範本）"
                    )
                    break
    if verrs:
        raise RuntimeError(
            "轉換後驗證失敗（檔案內容與預期不符）：\n"
            + "\n".join(verrs)
            + "\n未回報成功。請把這段訊息回報以便排查。"
        )

    hb = hotbar_scales(live)
    lines.append("寫入後驗證通過：")
    for s in sorted(LAYOUT_OFFSETS):
        mark = "✓" if s in verify_slots else "（未改／範本原值）"
        lines.append(
            f"  設定{s}（{SLOT_LABELS[s]}） Hotbar1 scale={hb[s]:.6f} {mark}"
        )

    work_sc = struct.unpack_from("<f", live, 0x2E50 + 12)[0]
    lines.append(f"  工作區 0x2E50 Hotbar1 scale={work_sc:.6f}")
    wh3 = slot_hotbar_wh(live, 3)
    wh3_tpl = slot_hotbar_wh(template_bytes, 3)
    wh2 = slot_hotbar_wh(live, 2)
    if wh3 and wh3_tpl:
        extra = ""
        if slot3_stable and wh2 and wh3 != wh2:
            extra = f"，與設定2 {wh2[0]}×{wh2[1]} 區隔（防糾纏）"
        lines.append(
            f"  设定3 Hotbar1 wh={wh3[0]}×{wh3[1]}"
            f"（範本 {wh3_tpl[0]}×{wh3_tpl[1]}{extra}）"
        )
    if work_slot != 3:
        lines.append(
            "注意：工作區對齊设定2（2K 預設）。測 1080 請只勾設定3或改選工作區設定3。"
        )
    lines.append(
        "白名單只改槽外副本；設定1/2/3 預設區互不覆寫（同 UID ≠ 副本）。"
    )
    save_state(
        addon_path,
        baseline_pct=target_pct,
        template_pct=template_pct,
        last_target_pct=target_pct,
        last_factors={str(k): v for k, v in factors.items()},
        expected_hotbar={str(k): v for k, v in hb.items()},
        expected_work_2e50=work_sc,
        expected_slot3_wh=list(wh3) if wh3 else None,
        slot3_stable_mode=slot3_stable and work_slot == 3,
        work_slot=work_slot,
    )

    if sync_cfg:
        cfg = find_ffxiv_cfg(addon_path)
        if cfg is not None:
            write_uihigh_pct(cfg, target_pct)
            lines.append(f"已同步 FFXIV.cfg UiHighScale → {target_pct}%")

    # 永遠寫 lock：進遊戲後切设定1↔2 時，遊戲常把设定1(4K)抄成设定2(2K)
    lock_path = write_uiscale_lock(addon_path, live)
    lines.append(f"已寫入保護鎖檔: {lock_path}")
    lines.append(
        "警告：進遊戲後若來回切「介面设定1/2」，遊戲會把部分 4K HUD 蓋成 2K 數值；"
        "請開著「啟動保護_防遊戲蓋檔.bat」再測，或暫時不要切 1↔2。"
    )

    if lock_file:
        set_readonly(addon_path)
        lines.append("已將 ADDON.DAT 設為唯讀（防止遊戲把設定2蓋回舊值）。")
    else:
        clear_readonly(addon_path)

    lines.append("")
    lines.append(f"已寫入 ADDON，狀態 {target_pct}%。驗證：三槽 Hotbar1 已核對。")
    lines.append("進遊戲後把「高解析度用介面尺寸」設成同一％再看。")
    lines.append("唯讀開啟時遊戲無法覆寫；要改介面請先用本工具「還原」或取消唯讀。")
    return "\n".join(lines)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("FFXIV HUD 介面縮放轉換工具")
        self.geometry("760x680")
        self.minsize(680, 600)
        self.resizable(True, True)

        self.addon_var = tk.StringVar()
        self.template_pct_var = tk.IntVar(value=200)
        self.target_var = tk.IntVar(value=150)
        self.sync_cfg_var = tk.BooleanVar(value=True)
        # 預設不鎖：唯讀會導致遊戲「無法創建角色設定存檔」進不去
        self.lock_file_var = tk.BooleanVar(value=False)
        # 2=2K（已測正確，預設）；測 1080 改選 3（會把工作區寬高改成 1080）
        self.work_slot_var = tk.IntVar(value=2)
        self.slot_vars = {
            1: tk.BooleanVar(value=True),
            2: tk.BooleanVar(value=True),
            3: tk.BooleanVar(value=True),
        }

        self._build()
        self._autodetect()

    def _build(self) -> None:
        frm = ttk.Frame(self)
        frm.pack(fill=tk.BOTH, expand=True, padx=10, pady=6)

        ttk.Label(
            frm,
            text=(
                "建議擷取正確 200% 為範本再轉 100／150／300%。轉換前請關閉遊戲。\n"
                "注意：進遊戲後切「介面设定1↔2」時，遊戲會把部分 4K HUD 蓋成 2K；"
                "測切换請同時開「啟動保護_防遊戲蓋檔.bat」。"
            ),
            justify=tk.LEFT,
        ).pack(anchor=tk.W)

        path_fr = ttk.LabelFrame(frm, text="ADDON.DAT 路徑")
        path_fr.pack(fill=tk.X, pady=8)
        row = ttk.Frame(path_fr)
        row.pack(fill=tk.X, padx=8, pady=6)
        ttk.Entry(row, textvariable=self.addon_var).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        ttk.Button(row, text="瀏覽…", command=self._browse).pack(side=tk.LEFT, padx=4)
        ttk.Button(row, text="自動偵測", command=self._autodetect).pack(side=tk.LEFT)

        cap_fr = ttk.LabelFrame(frm, text="範本（擷取／還原）")
        cap_fr.pack(fill=tk.X, pady=8)

        self.template_label = ttk.Label(cap_fr, text="範本: （尚未擷取）")
        self.template_label.pack(anchor=tk.W, padx=8, pady=(6, 2))
        self.baseline_label = ttk.Label(cap_fr, text="目前 ADDON 狀態: 200%")
        self.baseline_label.pack(anchor=tk.W, padx=8, pady=2)
        self.cfg_label = ttk.Label(cap_fr, text="FFXIV.cfg UiHighScale: ?")
        self.cfg_label.pack(anchor=tk.W, padx=8, pady=2)

        row_cap = ttk.Frame(cap_fr)
        row_cap.pack(fill=tk.X, padx=8, pady=6)
        ttk.Label(row_cap, text="擷取時宣告此檔是:").pack(side=tk.LEFT)
        for pct in UI_SCALES:
            ttk.Radiobutton(
                row_cap, text=f"{pct}%", value=pct, variable=self.template_pct_var
            ).pack(side=tk.LEFT, padx=2)

        row_btn = ttk.Frame(cap_fr)
        row_btn.pack(fill=tk.X, padx=8, pady=(0, 8))
        ttk.Button(
            row_btn, text="擷取目前為範本", command=self._capture
        ).pack(side=tk.LEFT, padx=4)
        ttk.Button(
            row_btn, text="還原到範本", command=self._restore
        ).pack(side=tk.LEFT, padx=4)

        mode_fr = ttk.LabelFrame(frm, text="轉換到目標％（永遠從範本計算）")
        mode_fr.pack(fill=tk.X, pady=8)

        row_t = ttk.Frame(mode_fr)
        row_t.pack(fill=tk.X, padx=8, pady=4)
        ttk.Label(row_t, text="改成:", width=8).pack(side=tk.LEFT)
        for pct in UI_SCALES:
            ttk.Radiobutton(
                row_t,
                text=f"{pct}%",
                value=pct,
                variable=self.target_var,
                command=self._update_factor,
            ).pack(side=tk.LEFT, padx=4)

        self.factor_label = ttk.Label(mode_fr, text="", justify=tk.LEFT)
        self.factor_label.pack(anchor=tk.W, padx=8, pady=4)

        for pct, label in UI_SCALES.items():
            ttk.Label(mode_fr, text=f"  · {label}", foreground="#555").pack(
                anchor=tk.W, padx=16
            )

        ttk.Checkbutton(
            mode_fr,
            text="同時寫入 FFXIV.cfg 的 UiHighScale（建議勾選）",
            variable=self.sync_cfg_var,
        ).pack(anchor=tk.W, padx=8, pady=4)
        ttk.Checkbutton(
            mode_fr,
            text="轉換後將 ADDON.DAT 設為唯讀（進遊戲前勿勾：會無法創建角色存檔；進遊戲後若設定被蓋再勾）",
            variable=self.lock_file_var,
        ).pack(anchor=tk.W, padx=8, pady=4)

        slot_fr = ttk.LabelFrame(frm, text="要修改的介面設定")
        slot_fr.pack(fill=tk.X, pady=8)
        row2 = ttk.Frame(slot_fr)
        row2.pack(anchor=tk.W, padx=8, pady=6)
        ttk.Checkbutton(row2, text="1（4K）", variable=self.slot_vars[1]).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Checkbutton(row2, text="2（2K）", variable=self.slot_vars[2]).pack(
            side=tk.LEFT, padx=8
        )
        ttk.Checkbutton(row2, text="3（1080P）", variable=self.slot_vars[3]).pack(
            side=tk.LEFT, padx=8
        )
        row_ws = ttk.Frame(slot_fr)
        row_ws.pack(anchor=tk.W, padx=8, pady=(0, 6))
        ttk.Label(row_ws, text="工作區對齊:").pack(side=tk.LEFT)
        ttk.Radiobutton(
            row_ws, text="設定2（2K，勿改）", value=2, variable=self.work_slot_var
        ).pack(side=tk.LEFT, padx=6)
        ttk.Radiobutton(
            row_ws,
            text="設定3（測1080：連寬高一起抄，勿影響2K請勿預設選此）",
            value=3,
            variable=self.work_slot_var,
        ).pack(side=tk.LEFT, padx=6)

        btn_fr = ttk.Frame(frm)
        btn_fr.pack(fill=tk.X, pady=8)
        ttk.Button(btn_fr, text="執行轉換（會先備份）", command=self._run).pack(
            side=tk.LEFT, padx=4
        )

        log_fr = ttk.LabelFrame(frm, text="訊息")
        log_fr.pack(fill=tk.BOTH, expand=True, pady=8)
        self.log = tk.Text(log_fr, height=10, wrap=tk.WORD)
        self.log.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.addon_var.trace_add("write", lambda *_: self._refresh_labels())
        self._update_factor()

    def _current_addon(self) -> Path:
        return Path(self.addon_var.get().strip().strip('"'))

    def _refresh_labels(self) -> None:
        path = self._current_addon()
        base = load_baseline(path) if is_addon_path(path) else DEFAULT_BASELINE
        warn = detect_reverted_to_template(path) if is_addon_path(path) else None
        base_txt = f"目前 ADDON 狀態: {base}%"
        if warn:
            base_txt += "  ⚠ 與標記不符（可能被蓋回）"
        self.baseline_label.configure(text=base_txt)
        tp = load_template_pct(path) if is_addon_path(path) else None
        if tp and has_template(path):
            self.template_label.configure(
                text=f"範本: {tp}%（{template_addon_path(path)}）"
            )
            self.template_pct_var.set(tp)
        else:
            self.template_label.configure(text="範本: （尚未擷取）")
        cfg_txt = "FFXIV.cfg UiHighScale: ?"
        if is_addon_path(path):
            cfg = find_ffxiv_cfg(path)
            if cfg:
                pct = read_uihigh_pct(cfg)
                cfg_txt = (
                    f"FFXIV.cfg UiHighScale: {pct}%"
                    if pct
                    else f"FFXIV.cfg UiHighScale: （無法解析） {cfg}"
                )
        self.cfg_label.configure(text=cfg_txt)
        self._update_factor()
        if warn:
            self._log(warn)

    def _log(self, text: str) -> None:
        self.log.delete("1.0", tk.END)
        self.log.insert(tk.END, text)

    def _browse(self) -> None:
        p = filedialog.askopenfilename(
            title="選擇 ADDON.DAT",
            filetypes=[("ADDON.DAT", "ADDON.DAT"), ("All", "*.*")],
        )
        if p:
            self.addon_var.set(p)
            self._refresh_labels()

    def _autodetect(self) -> None:
        cands = default_addon_candidates()
        if not cands:
            self._log("自動偵測失敗：找不到 FFXIV_CHR*/ADDON.DAT，請手動選擇。")
            return
        preferred = [p for p in cands if "XIV - TC" in str(p)] or cands
        self.addon_var.set(str(preferred[0]))
        self._refresh_labels()
        self._log(
            "已選取：\n"
            + str(preferred[0])
            + "\n\n偵測到的角色資料：\n"
            + "\n".join(str(p) for p in cands)
        )

    def _update_factor(self) -> None:
        path = self._current_addon()
        src = load_template_pct(path) if is_addon_path(path) else None
        tgt = self.target_var.get()
        if src is None:
            self.factor_label.configure(
                text="尚未擷取範本 — 請先擷取（100/150/200/300 任一正確％皆可）"
            )
            return
        parts = [
            f"{SLOT_LABELS[s]}×{scale_factor(src, tgt, s):.4f}"
            for s in LAYOUT_OFFSETS
        ]
        chosen = (
            f"目前選取: {src}% → {tgt}%  =  "
            + ", ".join(parts)
            + ("（＝還原範本）" if src == tgt else "")
        )
        extra = ""
        if src != tgt:
            fac3 = scale_factor(src, tgt, 3)
            s3t = slot3_stable_hotbar_target(fac3, tgt)
            ex = slot3_stable_extra_mult(fac3, tgt)
            extra = (
                f"\n设定3 1080穩定式 Hotbar≈{s3t:.4f}"
                f"（×extra {ex:.4f}，宽高留範本1080）"
            )
            if tgt == 300:
                extra += "；300% 设定2/3 保持200%绝对scale"
        self.factor_label.configure(
            text=chosen + extra + "\n" + factor_matrix_text(src)
        )

    def _ensure_game_closed(self) -> bool:
        running = game_seems_running()
        if running:
            messagebox.showerror(
                "請先關閉遊戲",
                "仍在執行：" + ", ".join(running) + "\n請結束後再轉換。",
            )
            return False
        return True

    def _capture(self) -> None:
        path = self._current_addon()
        if not path.is_file():
            messagebox.showerror("錯誤", "請先選擇有效的 ADDON.DAT")
            return
        if not self._ensure_game_closed():
            return
        pct = self.template_pct_var.get()
        if not messagebox.askyesno(
            "擷取範本",
            f"把目前 ADDON.DAT 擷取為 {pct}% 範本？\n\n"
            "請確認此刻畫面比例是正確的，且遊戲已關閉。\n"
            "之後所有轉換都以這份範本為唯一來源。",
        ):
            return
        try:
            report = capture_template(path, pct)
            self._refresh_labels()
            self._log(report)
            messagebox.showinfo("完成", f"已擷取 {pct}% 範本")
        except Exception as e:
            self._log(f"錯誤：{e}")
            messagebox.showerror("失敗", str(e))

    def _restore(self) -> None:
        path = self._current_addon()
        if not path.is_file():
            messagebox.showerror("錯誤", "請先選擇有效的 ADDON.DAT")
            return
        if not self._ensure_game_closed():
            return
        if not messagebox.askyesno(
            "還原範本",
            "把 ADDON.DAT 還原成擷取時的範本內容？\n會先備份目前檔案。",
        ):
            return
        try:
            report = restore_template(path)
            self._refresh_labels()
            self._log(report)
            messagebox.showinfo("完成", "已還原到範本")
        except Exception as e:
            self._log(f"錯誤：{e}")
            messagebox.showerror("失敗", str(e))

    def _run(self) -> None:
        path = self._current_addon()
        tgt = self.target_var.get()
        slots = [s for s, v in self.slot_vars.items() if v.get()]
        src = load_template_pct(path)

        if not self._ensure_game_closed():
            return
        if src is None:
            messagebox.showerror("錯誤", "尚未擷取範本，請先擷取。")
            return

        work_slot = self.work_slot_var.get()
        # 與 apply_conversion 一致：只勾 1080 時強制工作區對齊設定3
        if 3 in slots and 2 not in slots and src != tgt:
            work_slot = 3

        fac_txt = ", ".join(
            f"{SLOT_LABELS[s]}×{scale_factor(src, tgt, s):.4f}" for s in slots
        )
        slot3_note = ""
        if 3 in slots and src != tgt:
            fac3 = scale_factor(src, tgt, 3)
            s3_tgt = slot3_stable_hotbar_target(fac3, tgt)
            slot3_note = (
                f"\n設定3 將套用 1080 穩定式（Hotbar≈{s3_tgt:.3f}；"
                "保留範本1080寬高，不抄設定2）。"
            )
            if tgt == 300:
                slot3_note += (
                    "\n300%：设定2/3 不再×2/3（保持200%绝对scale），"
                    "修正 2K/1080 下过小。"
                )
            if 2 not in slots:
                slot3_note += "\n僅勾 1080：工作區自動對齊設定3；4K/2K 預設區不改。"
        if not messagebox.askyesno(
            "確認轉換",
            f"即將修改：\n{path}\n\n"
            f"從範本 {src}% → {tgt}%（{fac_txt}）\n"
            f"{factor_matrix_text(src)}\n\n"
            f"介面設定: {', '.join(f'{s}({SLOT_LABELS[s]})' for s in slots)}\n"
            f"工作區對齊: 設定{work_slot}"
            f"（{SLOT_LABELS[work_slot]}）"
            f"{slot3_note}\n"
            f"同步 FFXIV.cfg: {'是' if self.sync_cfg_var.get() else '否'}\n"
            f"寫入後唯讀鎖定: {'是' if self.lock_file_var.get() else '否'}\n\n"
            "會先建立備份。請確認遊戲已關閉。\n繼續？",
        ):
            return
        try:
            report = apply_conversion(
                path,
                tgt,
                slots,
                sync_cfg=self.sync_cfg_var.get(),
                lock_file=self.lock_file_var.get(),
                work_slot=work_slot,
            )
            self._refresh_labels()
            self._log(report)
            messagebox.showinfo("完成", "轉換完成。詳見視窗下方訊息。")
        except Exception as e:
            self._log(f"錯誤：{e}")
            messagebox.showerror("失敗", str(e))


def self_test_factor_matrix() -> None:
    """驗證倍率：100/150/200 三槽等比例；300% 设定2/3 特例。"""
    for slot in LAYOUT_OFFSETS:
        for src in UI_SCALES:
            assert abs(scale_factor(src, src, slot) - 1.0) < 1e-12
            for dst in UI_SCALES:
                fac = scale_factor(src, dst, slot)
                if src == dst:
                    expect = 1.0
                elif dst == 300 and slot in (2, 3):
                    expect = float(src) / 200.0
                else:
                    expect = float(src) / float(dst)
                assert abs(fac - expect) < 1e-12, (src, dst, slot, fac, expect)
                if src != dst and not (dst == 300 and slot in (2, 3)):
                    assert abs(fac - scale_factor(src, dst, 1)) < 1e-12
    assert abs(scale_factor(200, 100, 2) - 2.0) < 1e-12
    assert abs(scale_factor(200, 150, 2) - 200 / 150) < 1e-12
    assert abs(scale_factor(200, 150, 3) - 200 / 150) < 1e-12
    # 300%：设定1 仍 ×2/3；设定2/3 保持 200% 绝对（factor=1）
    assert abs(scale_factor(200, 300, 1) - 200 / 300) < 1e-12
    assert abs(scale_factor(200, 300, 2) - 1.0) < 1e-12
    assert abs(scale_factor(200, 300, 3) - 1.0) < 1e-12
    # 100/150 校準不變
    assert abs(slot3_stable_hotbar_target(200 / 150, 150) - 0.65) < 1e-9
    assert abs(
        slot3_stable_hotbar_target(2.0, 100)
        - SLOT3_STABLE_REF_TEMPLATE_SC * 2.0 * SLOT3_STABLE_VS_LINEAR
    ) < 1e-9
    # 300%：不再额外缩，Hotbar≈範本 2/3
    assert abs(slot3_stable_hotbar_target(1.0, 300) - SLOT3_STABLE_REF_TEMPLATE_SC) < 1e-9
    for fac, tgt in ((2.0, 100), (200 / 150, 150)):
        linear = SLOT3_STABLE_REF_TEMPLATE_SC * fac
        assert slot3_stable_hotbar_target(fac, tgt) < linear - 1e-6


def self_test_conversion_from_any_template() -> None:
    """用真實 good200 當「若範本是 X%」的數值基準，驗證四種目標 scale-only。"""
    import tempfile

    good = Path(
        os.path.expandvars(
            r"%USERPROFILE%\Documents\My Games\FINAL FANTASY XIV - TC"
            r"\backup_HUD_20261130_234634\ADDON.DAT"
        )
    )
    if not good.is_file():
        # 無本機備份時只跑純數學
        self_test_factor_matrix()
        return

    raw = good.read_bytes()
    # 模擬：把 good200 的數值當成「已在 template_pct 下正確」的範本
    for template_pct in UI_SCALES:
        td = Path(tempfile.mkdtemp())
        chr_dir = td / "FFXIV_CHRTEST"
        chr_dir.mkdir()
        addon = chr_dir / "ADDON.DAT"
        addon.write_bytes(raw)
        capture_template(addon, template_pct)
        # 與正式流程相同：自動修正舊 1080P ×1/2 範本
        ensure_template_slot3_fixed(addon)
        tmpl = template_addon_path(addon).read_bytes()
        base_sc = {
            s: struct.unpack_from("<f", tmpl, off + 12)[0]
            for s, off in LAYOUT_OFFSETS.items()
        }
        base_wh = {
            s: struct.unpack_from("<HH", tmpl, off + 20)
            for s, off in LAYOUT_OFFSETS.items()
        }
        for target_pct in UI_SCALES:
            apply_conversion(
                addon,
                target_pct,
                [1, 2, 3],
                sync_cfg=False,
                lock_file=False,
                work_slot=2,
            )
            data = addon.read_bytes()
            slot3_stable = template_pct != target_pct
            for s, off in LAYOUT_OFFSETS.items():
                fac = scale_factor(template_pct, target_pct, s)
                sc = struct.unpack_from("<f", data, off + 12)[0]
                wh = struct.unpack_from("<HH", data, off + 20)
                if s == 3 and slot3_stable:
                    # 1080：稳定式 scale；寬高保持範本设定3
                    expect_sc = slot3_stable_scale(
                        base_sc[3], fac, target_pct=target_pct
                    )
                    expect_wh = base_wh[3]
                    assert abs(sc - expect_sc) < 1e-4, (
                        f"template={template_pct} target={target_pct} slot3 stable "
                        f"got {sc} expect {expect_sc}"
                    )
                    assert wh == expect_wh, (
                        f"template={template_pct} target={target_pct} slot3 wh "
                        f"got {wh} expect {expect_wh}"
                    )
                else:
                    assert abs(sc - base_sc[s] * fac) < 1e-5, (
                        f"template={template_pct} target={target_pct} slot={s} "
                        f"got {sc} expect {base_sc[s] * fac}"
                    )
                    assert wh == base_wh[s]
            # 4K 槽：線性視覺不變量
            sc1 = struct.unpack_from("<f", data, LAYOUT_OFFSETS[1] + 12)[0]
            assert abs(
                sc1 * target_pct - base_sc[1] * template_pct
            ) < 1e-3

    # 只轉 1080：2K/4K 預設區必須原封不動（白名單不得糾纏）
    td = Path(tempfile.mkdtemp())
    chr_dir = td / "FFXIV_CHRTEST"
    chr_dir.mkdir()
    addon = chr_dir / "ADDON.DAT"
    addon.write_bytes(raw)
    capture_template(addon, 200)
    ensure_template_slot3_fixed(addon)
    tmpl = template_addon_path(addon).read_bytes()
    apply_conversion(
        addon, 150, [3], sync_cfg=False, lock_file=False, work_slot=2
    )
    live = addon.read_bytes()
    for s in (1, 2):
        off = LAYOUT_OFFSETS[s]
        assert live[off : off + LAYOUT_COUNT * ELEMENT_SIZE] == (
            tmpl[off : off + LAYOUT_COUNT * ELEMENT_SIZE]
        ), f"only-slot3 must not touch preset slot {s}"
    assert not verify_slot3_stabilized(
        live, tmpl, scale_factor(200, 150, 3), target_pct=150
    )
    # 300%：设定2 scale 应等于範本设定2（不再×2/3）
    apply_conversion(
        addon, 300, [1, 2, 3], sync_cfg=False, lock_file=False, work_slot=2
    )
    live300 = addon.read_bytes()
    s2_300 = struct.unpack_from("<f", live300, LAYOUT_OFFSETS[2] + 12)[0]
    s3_300 = struct.unpack_from("<f", live300, LAYOUT_OFFSETS[3] + 12)[0]
    s1_300 = struct.unpack_from("<f", live300, LAYOUT_OFFSETS[1] + 12)[0]
    assert abs(s2_300 - struct.unpack_from("<f", tmpl, LAYOUT_OFFSETS[2] + 12)[0]) < 1e-4
    assert abs(s3_300 - struct.unpack_from("<f", tmpl, LAYOUT_OFFSETS[3] + 12)[0]) < 1e-4
    assert abs(s1_300 - struct.unpack_from("<f", tmpl, LAYOUT_OFFSETS[1] + 12)[0] * (200 / 300)) < 1e-4
    assert struct.unpack_from("<HH", live300, LAYOUT_OFFSETS[3] + 20) == struct.unpack_from(
        "<HH", tmpl, LAYOUT_OFFSETS[3] + 20
    )


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--self-test":
        self_test_factor_matrix()
        self_test_conversion_from_any_template()
        print("SELF_TEST_OK: 任意範本％ × 四種目標 + 只轉1080不傷2K 通過")
        return
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
