# -*- coding: utf-8 -*-
"""Keep ADDON.DAT equal to ADDON.DAT.uiscale_lock. Run while playing."""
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
USER = os.environ.get("USERNAME", "")


def unprotect(p: Path) -> None:
    subprocess.run(
        ["attrib", "-R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    if USER:
        subprocess.run(
            ["icacls", str(p), "/remove:d", USER],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def protect(p: Path) -> None:
    subprocess.run(
        ["attrib", "+R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    if USER:
        subprocess.run(
            ["icacls", str(p), "/deny", f"{USER}:W"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def main() -> None:
    if not LOCK.is_file():
        return
    want = LOCK.read_bytes()
    while True:
        try:
            if not ADDON.is_file() or ADDON.read_bytes() != want:
                unprotect(ADDON)
                ADDON.write_bytes(want)
                protect(ADDON)
        except Exception:
            pass
        time.sleep(1.0)


if __name__ == "__main__":
    main()
