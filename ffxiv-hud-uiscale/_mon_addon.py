#!/usr/bin/env python3
"""Watch ADDON.DAT Hotbar scales/wh while user tests."""
from __future__ import annotations

import hashlib
import struct
import time
from datetime import datetime
from pathlib import Path

CHR = Path(
    r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC"
    r"\FFXIV_CHR004000028FAAA496"
)
ADDON = CHR / "ADDON.DAT"
TMPL = CHR / "HUD_UIScale_template" / "ADDON.DAT"
LOG = Path(r"E:\Project\FFXIV-UI-SET\addon_live_watch.log")
OFF = {1: 0x31A0, 2: 0x3FA0, 3: 0x4DA0}
WORK = 0x2E50


def now() -> str:
    return datetime.now().strftime("%H:%M:%S")


def log(msg: str) -> None:
    line = f"[{now()}] {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def snap(data: bytes) -> str:
    parts = []
    for name, o in [("w", WORK), ("s1", OFF[1]), ("s2", OFF[2]), ("s3", OFF[3])]:
        sc = struct.unpack_from("<f", data, o + 12)[0]
        wh = struct.unpack_from("<HH", data, o + 20)
        parts.append(f"{name}={sc:.4f}/{wh[0]}x{wh[1]}")
    return " ".join(parts)


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    log("START monitor (Hotbar work/s1/s2/s3)")
    if TMPL.is_file():
        log("TMPL  " + snap(TMPL.read_bytes()))
    prev = None
    while True:
        try:
            data = ADDON.read_bytes()
        except Exception as e:
            log(f"read fail: {e}")
            time.sleep(0.5)
            continue
        h = hashlib.sha256(data).hexdigest()[:10]
        s = snap(data)
        key = (h, s)
        if key != prev:
            log(f"CHANGE sha={h} {s}")
            prev = key
        time.sleep(0.35)


if __name__ == "__main__":
    main()
