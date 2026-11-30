import struct, hashlib
from pathlib import Path

chr_dir = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496")
live = chr_dir / "ADDON.DAT"
tmpl = chr_dir / "HUD_UIScale_template" / "ADDON.DAT"
good = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\backup_HUD_20261130_234634\ADDON.DAT")

def hb(data, off):
    return struct.unpack_from("<f", data, off+12)[0]

ld, td, gd = live.read_bytes(), tmpl.read_bytes(), good.read_bytes()
print("live", hashlib.md5(ld).hexdigest()[:12], "slot2", hb(ld,0x3FA0))
print("tmpl", hashlib.md5(td).hexdigest()[:12], "slot2", hb(td,0x3FA0))
print("good", hashlib.md5(gd).hexdigest()[:12], "slot2", hb(gd,0x3FA0))
print("json", (chr_dir/"ADDON.hud_uiscale.json").read_text(encoding="utf-8"))

# find every FFXIV_HUD_UIScale.exe
import os
roots = [r"E:\Project\FFXIV-UI-SET", r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC", r"C:\Users\Jacky-PC-New\Desktop", r"C:\Users\Jacky-PC-New\Downloads"]
for root in roots:
    p = Path(root)
    if not p.exists():
        continue
    for f in p.rglob("FFXIV_HUD_UIScale*.exe"):
        print("EXE", f, f.stat().st_size, f.stat().st_mtime)

# OneDrive?
print("live resolved", live.resolve())
print("Documents is symlink/junction?", Path(r"C:\Users\Jacky-PC-New\Documents").is_symlink())
