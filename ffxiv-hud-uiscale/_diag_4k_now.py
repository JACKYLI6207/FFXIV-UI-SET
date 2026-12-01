"""Diagnose current 150% slot1: tool-clean vs live; classify failures."""
from __future__ import annotations

import shutil
import struct
import tempfile
from pathlib import Path

import ffxiv_hud_uiscale as m

m.require_game_closed = lambda: None  # type: ignore

CHR = Path(
    r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC"
    r"\FFXIV_CHR004000028FAAA496"
)
LIVE = CHR / "ADDON.DAT"
TMPL = CHR / "HUD_UIScale_template" / "ADDON.DAT"
OFF = m.LAYOUT_OFFSETS
E = m.ELEMENT_SIZE
N = m.LAYOUT_COUNT
META = CHR / "HUD_UIScale_template" / "template.json"
STATE = CHR / "ADDON.hud_uiscale.json"
# also try alternate state names
STATES = [
    CHR / "ADDON.hud_uiscale.json",
    CHR / "HUD_UIScale_state.json",
]


def sc(d: bytes, o: int) -> float:
    return struct.unpack_from("<f", d, o + 12)[0]


def uid(d: bytes, o: int) -> int:
    return struct.unpack_from("<I", d, o)[0]


def main() -> None:
    tmpl = TMPL.read_bytes()
    live = LIVE.read_bytes()
    tp = m.load_template_pct(LIVE)
    print("template_pct", tp)
    print("tmpl mtime", TMPL.stat().st_mtime, "live mtime", LIVE.stat().st_mtime)
    if META.is_file():
        print("meta", META.read_text(encoding="utf-8")[:300])
    for sp in STATES:
        if sp.is_file():
            print("state", sp.name, sp.read_text(encoding="utf-8")[:400])

    print(
        "Hotbar tmpl",
        [round(sc(tmpl, OFF[s]), 4) for s in (1, 2, 3)],
        "live",
        [round(sc(live, OFF[s]), 4) for s in (1, 2, 3)],
    )
    # Is template still true 200?
    s1, s2, s3 = sc(tmpl, OFF[1]), sc(tmpl, OFF[2]), sc(tmpl, OFF[3])
    print(
        "tmpl looks_200",
        abs(s1 - 1) < 0.02 and abs(s2 - 2 / 3) < 0.02 and abs(s3 - 2 / 3) < 0.02,
        "tmpl looks_150",
        abs(s1 - 4 / 3) < 0.02 and abs(s3 - 0.65) < 0.02,
    )

    fac = {s: m.scale_factor(200, 150, s) for s in OFF}
    print("factors", fac)

    # live vs expect
    for slot in (1, 2, 3):
        ok = bad = unchanged = 0
        bads = []
        for i in range(N):
            o = OFF[slot] + i * E
            if uid(tmpl, o) == 0:
                continue
            t = sc(tmpl, o)
            g = sc(live, o)
            if slot == 3:
                exp = m.slot3_stable_scale(t, fac[3], 150)
            else:
                exp = t * fac[slot]
            if abs(g - t) < 1e-5:
                unchanged += 1
            if abs(g - exp) < 1e-3:
                ok += 1
            else:
                bad += 1
                if len(bads) < 20:
                    s2g = sc(live, OFF[2] + i * E)
                    bads.append(
                        (
                            i,
                            hex(uid(tmpl, o)),
                            round(t, 4),
                            round(g, 4),
                            round(exp, 4),
                            abs(g - s2g) < 1e-3,
                            abs(g - t) < 1e-5,
                        )
                    )
        print(
            f"slot{slot}: ok={ok} bad={bad} still_equal_tmpl={unchanged}"
        )
        if bads:
            print("  (i,uid,tmpl,live,exp,eq_s2,eq_tmpl)")
            for b in bads:
                print(" ", b)

    # offline clean convert
    td = Path(tempfile.mkdtemp())
    c = td / "C"
    c.mkdir()
    addon = c / "ADDON.DAT"
    addon.write_bytes(tmpl)
    tdir = m.template_dir_for(addon)
    tdir.mkdir(parents=True)
    shutil.copy2(addon, m.template_addon_path(addon))
    m.template_meta_path(addon).write_text('{"template_pct":200}', encoding="utf-8")
    m.save_state(addon, baseline_pct=200, template_pct=200)
    m.apply_conversion(
        addon, 150, [1, 2, 3], sync_cfg=False, lock_file=False, work_slot=2
    )
    out = addon.read_bytes()
    print("\nOFFLINE tool Hotbar", [round(sc(out, OFF[s]), 4) for s in (1, 2, 3)])
    for slot in (1, 2, 3):
        ok = bad = 0
        for i in range(N):
            o = OFF[slot] + i * E
            if uid(tmpl, o) == 0:
                continue
            t = sc(tmpl, o)
            exp = (
                m.slot3_stable_scale(t, fac[3], 150)
                if slot == 3
                else t * fac[slot]
            )
            if abs(sc(out, o) - exp) < 1e-3:
                ok += 1
            else:
                bad += 1
        print(f"OFFLINE slot{slot}: ok={ok} bad={bad}")

    # live vs offline
    d1 = sum(
        1
        for i in range(N)
        if uid(tmpl, OFF[1] + i * E)
        and abs(sc(live, OFF[1] + i * E) - sc(out, OFF[1] + i * E)) > 1e-4
    )
    print(f"live slot1 differs from clean tool output: {d1} elems")
    print("live==out", live == out)
    print("game_running", m.game_seems_running())


if __name__ == "__main__":
    main()
