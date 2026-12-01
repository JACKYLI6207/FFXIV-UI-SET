# -*- coding: utf-8 -*-
"""Keep ADDON.DAT equal to ADDON.DAT.uiscale_lock while playing.

FFXIV 切介面设定 1↔2 時，常把设定1(4K) 部分 HUD 抄成设定2(2K)。
轉換工具寫入後會產生 uiscale_lock；本保護行程每 0.5s 對齊一次。
只用 attrib ±R，不用 icacls DENY（避免進不去角色）。
"""
import os
import subprocess
import time
from pathlib import Path

ADDON = Path(
    os.path.expandvars(
        r"%USERPROFILE%\Documents\My Games\FINAL FANTASY XIV - TC"
        r"\FFXIV_CHR004000028FAAA496\ADDON.DAT"
    )
)
LOCK = ADDON.with_name("ADDON.DAT.uiscale_lock")


def unprotect(p: Path) -> None:
    subprocess.run(
        ["attrib", "-R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def protect(p: Path) -> None:
    subprocess.run(
        ["attrib", "+R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def main() -> None:
    if not LOCK.is_file():
        return
    want = LOCK.read_bytes()
    while True:
        try:
            if LOCK.is_file():
                want = LOCK.read_bytes()
            if not ADDON.is_file() or ADDON.read_bytes() != want:
                unprotect(ADDON)
                ADDON.write_bytes(want)
                protect(ADDON)
        except Exception:
            pass
        time.sleep(0.5)


if __name__ == "__main__":
    main()
