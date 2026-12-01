#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
實時監測 ADDON.DAT + FFXIV.cfg 是否被覆寫。

分類（會標 IGNORE 的不視為異常覆寫）：
  IGNORE_RES     — 僅解析度／顯示相關 cfg 變更
  IGNORE_LAYOUT  — 僅工作區 0x2E50 對齊某介面設定槽（手動切介面設定）
  TOOL_WRITE     — 與工具 sidecar expected_* 對齊的寫入
  OVERWRITE_*    — 預設槽／工作區／％ 偏離 expected（異常）
  OTHER_ADDON    — ADDON 有變但未落入上列
  CFG_UIHIGH     — UiHighScale 變更（單獨記錄；若伴隨工具寫入則合併）
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import time
from datetime import datetime
from pathlib import Path

def _find_chr() -> Path:
    docs = Path(os.path.expandvars(r"%USERPROFILE%\Documents\My Games"))
    roots = [
        docs / "FINAL FANTASY XIV - TC",
        docs / "FINAL FANTASY XIV - A Realm Reborn",
    ]
    found: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        found.extend(sorted(p.parent for p in root.glob("FFXIV_CHR*/ADDON.DAT")))
    if not found:
        raise SystemExit("找不到 FFXIV_CHR*/ADDON.DAT")
    # Prefer character that already has tool sidecar / lock
    for p in found:
        if (p / "ADDON.hud_uiscale.json").is_file() or (
            p / "ADDON.DAT.uiscale_lock"
        ).is_file():
            return p
    return found[0]


CHR = _find_chr()
ADDON = CHR / "ADDON.DAT"
STATE = CHR / "ADDON.hud_uiscale.json"
CFG = CHR.parent / "FFXIV.cfg"
LOG = Path(__file__).resolve().parents[1] / "addon_live_watch.log"
INTERVAL = 0.4

LAYOUT = {1: 0x31A0, 2: 0x3FA0, 3: 0x4DA0}
HOTBAR1 = 0xC48D3605
WORK = 0x2E50
UIHIGH = {0: 100, 1: 150, 2: 200, 3: 300}


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(line: str) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def load_state() -> dict:
    if not STATE.is_file():
        return {}
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def hb_at(data: bytes, off: int) -> tuple[float, int, int] | None:
    if off + 24 > len(data):
        return None
    if struct.unpack_from("<I", data, off)[0] != HOTBAR1:
        # 找槽內 Hotbar1
        for i in range(112):
            o = off + i * 32
            if o + 24 > len(data):
                break
            if struct.unpack_from("<I", data, o)[0] == HOTBAR1:
                sc = struct.unpack_from("<f", data, o + 12)[0]
                w, h = struct.unpack_from("<HH", data, o + 20)
                return sc, w, h
        return None
    sc = struct.unpack_from("<f", data, off + 12)[0]
    w, h = struct.unpack_from("<HH", data, off + 20)
    return sc, w, h


def region_md5(data: bytes, off: int, n: int = 112 * 32) -> str:
    return hashlib.md5(data[off : off + n]).hexdigest()[:10]


def read_cfg() -> dict:
    out: dict = {"uihigh": None, "uihigh_raw": None, "w": None, "h": None}
    if not CFG.is_file():
        return out
    try:
        txt = CFG.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return out
    for line in txt.splitlines():
        if line.startswith("UiHighScale"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    v = int(parts[1])
                    out["uihigh_raw"] = v
                    out["uihigh"] = UIHIGH.get(v, v)
                except ValueError:
                    out["uihigh_raw"] = parts[1]
        elif line.startswith("ScreenWidth"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    out["w"] = int(parts[1])
                except ValueError:
                    pass
        elif line.startswith("ScreenHeight"):
            parts = line.split()
            if len(parts) >= 2:
                try:
                    out["h"] = int(parts[1])
                except ValueError:
                    pass
    return out


def ffxiv_running() -> bool:
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq ffxiv_dx11.exe"],
            capture_output=True,
            text=True,
            errors="ignore",
        )
        return "ffxiv_dx11.exe" in (r.stdout or "")
    except Exception:
        return False


def snap_addon() -> dict | None:
    if not ADDON.is_file():
        return None
    data = ADDON.read_bytes()
    slots = {}
    for s, off in LAYOUT.items():
        hb = hb_at(data, off)
        slots[s] = {
            "sc": None if hb is None else round(hb[0], 6),
            "wh": None if hb is None else [hb[1], hb[2]],
            "md5": region_md5(data, off),
        }
    whb = hb_at(data, WORK)
    return {
        "mtime": ADDON.stat().st_mtime,
        "size": len(data),
        "md5": hashlib.md5(data).hexdigest()[:12],
        "slots": slots,
        "work": {
            "sc": None if whb is None else round(whb[0], 6),
            "wh": None if whb is None else [whb[1], whb[2]],
            "md5": region_md5(data, WORK, 50 * 32),
        },
        "readonly": bool(ADDON.stat().st_file_attributes & 0x1)
        if hasattr(ADDON.stat(), "st_file_attributes")
        else None,
    }


def near(a: float | None, b: float | None, eps: float = 1e-3) -> bool:
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) < eps


def classify(prev_a: dict, cur_a: dict, prev_c: dict, cur_c: dict, st: dict) -> list[str]:
    tags: list[str] = []
    cfg_changed = prev_c != cur_c
    addon_changed = prev_a["md5"] != cur_a["md5"]

    res_only = False
    if cfg_changed:
        uih_chg = prev_c.get("uihigh") != cur_c.get("uihigh")
        res_chg = (prev_c.get("w"), prev_c.get("h")) != (cur_c.get("w"), cur_c.get("h"))
        if res_chg and not uih_chg and not addon_changed:
            tags.append("IGNORE_RES")
            res_only = True
        elif uih_chg:
            tags.append(f"CFG_UIHIGH:{prev_c.get('uihigh')}->{cur_c.get('uihigh')}")
        elif res_chg:
            tags.append("IGNORE_RES")
            res_only = True

    if not addon_changed:
        return tags or (["CFG_OTHER"] if cfg_changed and not res_only else tags)

    # 預設槽是否變
    preset_changed = []
    for s in (1, 2, 3):
        if prev_a["slots"][s]["md5"] != cur_a["slots"][s]["md5"]:
            preset_changed.append(s)
    work_changed = prev_a["work"]["md5"] != cur_a["work"]["md5"]

    exp_hb = {int(k): float(v) for k, v in (st.get("expected_hotbar") or {}).items()}
    exp_work = st.get("expected_work_2e50")
    exp_s3wh = st.get("expected_slot3_wh")
    baseline = st.get("baseline_pct") or st.get("last_target_pct")

    # 工具寫入：三槽 scale 接近 expected
    toolish = False
    if exp_hb and all(
        near(cur_a["slots"][s]["sc"], exp_hb.get(s)) for s in exp_hb
    ):
        toolish = True
        if exp_work is not None and near(cur_a["work"]["sc"], float(exp_work)):
            toolish = True

    # 手動切介面設定：預設槽不變，僅工作區變成某槽的 Hotbar 指紋
    if work_changed and not preset_changed:
        matched = None
        for s in (1, 2, 3):
            if (
                near(cur_a["work"]["sc"], cur_a["slots"][s]["sc"])
                and cur_a["work"]["wh"] == cur_a["slots"][s]["wh"]
            ):
                matched = s
                break
        if matched is not None:
            tags.append(f"IGNORE_LAYOUT:work->slot{matched}")
        elif exp_work is not None and not near(cur_a["work"]["sc"], float(exp_work)):
            tags.append(
                f"OVERWRITE_WORK:sc {prev_a['work']['sc']}->{cur_a['work']['sc']}"
                f" wh {prev_a['work']['wh']}->{cur_a['work']['wh']}"
            )
        else:
            tags.append("OTHER_WORK")
        return tags

    if toolish and preset_changed:
        tags.append("TOOL_WRITE")
        if CFG_changed_uihigh_matches(cur_c, baseline):
            tags.append("TOOL_SYNC_CFG")
        return tags

    # 預設槽偏離 expected → 覆寫
    if exp_hb:
        for s in preset_changed:
            exp = exp_hb.get(s)
            got = cur_a["slots"][s]["sc"]
            if exp is not None and not near(got, exp):
                tags.append(
                    f"OVERWRITE_PRESET_s{s}:sc {prev_a['slots'][s]['sc']}->{got}"
                    f" (expect {exp:.4f}) wh {prev_a['slots'][s]['wh']}->{cur_a['slots'][s]['wh']}"
                )
            else:
                tags.append(
                    f"PRESET_TOUCH_s{s}:sc {got} wh {cur_a['slots'][s]['wh']}"
                )
        if (
            3 in preset_changed
            and exp_s3wh
            and cur_a["slots"][3]["wh"] is not None
            and list(cur_a["slots"][3]["wh"]) != list(exp_s3wh)
        ):
            # 若僅 wh 被遊戲抄成 2K，標註
            if cur_a["slots"][3]["wh"] == cur_a["slots"][2]["wh"]:
                tags.append(
                    f"OVERWRITE_S3_WH_COPY_FROM_S2:{cur_a['slots'][3]['wh']}"
                )

    if not tags:
        tags.append(
            "OTHER_ADDON:"
            f"presets={preset_changed or '-'} work={work_changed}"
        )
    return tags


def CFG_changed_uihigh_matches(cur_c: dict, baseline) -> bool:
    try:
        return cur_c.get("uihigh") == int(baseline)
    except Exception:
        return False


def fmt_addon(a: dict) -> str:
    parts = [f"md5={a['md5']}"]
    for s in (1, 2, 3):
        sl = a["slots"][s]
        parts.append(f"s{s}={sl['sc']}/{sl['wh']}")
    w = a["work"]
    parts.append(f"work={w['sc']}/{w['wh']}")
    return " ".join(parts)


def main() -> None:
    st = load_state()
    prev_a = snap_addon()
    prev_c = read_cfg()
    if prev_a is None:
        log(f"{now()} FATAL missing ADDON {ADDON}")
        return

    log(
        f"{now()} START game={ffxiv_running()} cfg={prev_c} "
        f"state_baseline={st.get('baseline_pct')} work_slot={st.get('work_slot')} "
        f"slot3_stable={st.get('slot3_stable_mode')}"
    )
    log(f"{now()} SNAP {fmt_addon(prev_a)}")
    log(
        f"{now()} HINT 手動切介面設定／改解析度 → IGNORE；"
        f"預設槽 scale 偏離 expected → 真覆寫告警"
    )

    while True:
        time.sleep(INTERVAL)
        try:
            cur_a = snap_addon()
            cur_c = read_cfg()
            st = load_state()
        except Exception as e:
            log(f"{now()} READ_ERR {e}")
            continue
        if cur_a is None:
            log(f"{now()} ADDON_MISSING")
            continue
        if cur_a["md5"] == prev_a["md5"] and cur_c == prev_c:
            continue

        tags = classify(prev_a, cur_a, prev_c, cur_c, st)
        severe = any(t.startswith("OVERWRITE") for t in tags)
        kind = "ALERT" if severe else "CHANGE"
        log(
            f"{now()} {kind} game={ffxiv_running()} tags={tags} "
            f"cfg={cur_c}"
        )
        if cur_a["md5"] != prev_a["md5"]:
            log(f"{now()}   ADDON {fmt_addon(prev_a)} -> {fmt_addon(cur_a)}")
        prev_a, prev_c = cur_a, cur_c


if __name__ == "__main__":
    main()
