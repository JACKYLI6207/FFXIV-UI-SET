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


def find_addon() -> Path | None:
    """Prefer ADDON that has uiscale_lock; else first TC character save."""
    docs = Path(os.path.expandvars(r"%USERPROFILE%\Documents\My Games"))
    roots = [
        docs / "FINAL FANTASY XIV - TC",
        docs / "FINAL FANTASY XIV - A Realm Reborn",
    ]
    addons: list[Path] = []
    for root in roots:
        if not root.is_dir():
            continue
        addons.extend(sorted(root.glob("FFXIV_CHR*/ADDON.DAT")))
    if not addons:
        return None
    locked = [p for p in addons if p.with_name("ADDON.DAT.uiscale_lock").is_file()]
    return locked[0] if locked else addons[0]


def unprotect(p: Path) -> None:
    subprocess.run(
        ["attrib", "-R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def protect(p: Path) -> None:
    subprocess.run(
        ["attrib", "+R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )


def main() -> None:
    addon = find_addon()
    if addon is None:
        return
    lock = addon.with_name("ADDON.DAT.uiscale_lock")
    if not lock.is_file():
        return
    want = lock.read_bytes()
    while True:
        try:
            # Re-resolve in case user switches characters / creates new lock
            cur = find_addon()
            if cur is not None:
                addon = cur
                lock = addon.with_name("ADDON.DAT.uiscale_lock")
            if lock.is_file():
                want = lock.read_bytes()
            if not addon.is_file() or addon.read_bytes() != want:
                unprotect(addon)
                addon.write_bytes(want)
                protect(addon)
        except Exception:
            pass
        time.sleep(0.5)


if __name__ == "__main__":
    main()
