import struct
from pathlib import Path
data=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT").read_bytes()
td=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT").read_bytes()

print("align 0x2E50%32", 0x2E50%32, "0x31A0%32", 0x31A0%32)
print("raw 0x2E40..0x2E70 live:", data[0x2E40:0x2E70].hex())
print("tmpl slot2 hb:", td[0x3FA0:0x3FA0+32].hex())
print("live match tmpl hb?", data[0x2E50:0x2E50+32]==td[0x3FA0:0x3FA0+32])

# Maybe element size is not 32 everywhere. Try to find AddonConfigEntry size from client structs
# Write a watcher that logs EVERY change with slot scales - for controlled experiment

watcher = r'''
import struct, time, hashlib
from pathlib import Path
from datetime import datetime

addon = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
log = Path(r"E:\Project\FFXIV-UI-SET\addon_watch_log.txt")

def snap():
    d = addon.read_bytes()
    def sc(off):
        return struct.unpack_from("<f", d, off+12)[0]
    return {
        "mtime": addon.stat().st_mtime,
        "md5": hashlib.md5(d).hexdigest()[:12],
        "s1": sc(0x31A0), "s2": sc(0x3FA0), "s3": sc(0x4DA0),
        "at2E50": struct.unpack_from("<f", d, 0x2E50+12)[0] if len(d)>0x2E50+16 else None,
    }

prev = snap()
log.write_text(f"START {datetime.now().isoformat()} {prev}\n", encoding="utf-8")
print("watching", addon)
print("start", prev)
while True:
    time.sleep(0.5)
    try:
        cur = snap()
    except Exception as e:
        line = f"{datetime.now().isoformat()} READ_ERR {e}\n"
        with log.open("a", encoding="utf-8") as f: f.write(line)
        print(line.strip())
        continue
    if cur["md5"] != prev["md5"] or cur["mtime"] != prev["mtime"]:
        line = f"{datetime.now().isoformat()} CHANGE {prev} -> {cur}\n"
        with log.open("a", encoding="utf-8") as f: f.write(line)
        print(line.strip())
        prev = cur
'''
Path(r"E:\Project\FFXIV-UI-SET\ffxiv-hud-uiscale\watch_addon.py").write_text(watcher, encoding="utf-8")
print("watcher script ready")

# Ensure current file is compensated 150% and unlocked
import importlib.util, subprocess, os
spec=importlib.util.spec_from_file_location("m", r"E:\Project\FFXIV-UI-SET\ffxiv-hud-uiscale\ffxiv_hud_uiscale.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
addon=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
# clear any lock
subprocess.run(["attrib","-R",str(addon)])
subprocess.run(["icacls",str(addon),"/remove:d",os.environ["USERNAME"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
# make sure 150% applied without lock
print(m.apply_conversion(addon, 150, [1,2,3], sync_cfg=True, lock_file=False))
# clear lock again in case
subprocess.run(["attrib","-R",str(addon)])
subprocess.run(["icacls",str(addon),"/remove:d",os.environ["USERNAME"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
d=addon.read_bytes()
print("FINAL unlocked s1/s2/s3", struct.unpack_from("<f",d,0x31A0+12)[0], struct.unpack_from("<f",d,0x3FA0+12)[0], struct.unpack_from("<f",d,0x4DA0+12)[0])
print("attrib", subprocess.check_output(["attrib",str(addon)], text=True).strip())
