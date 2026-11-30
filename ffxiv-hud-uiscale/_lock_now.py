import importlib.util, struct, os, subprocess, time, threading
from pathlib import Path

spec = importlib.util.spec_from_file_location("m", r"E:\Project\FFXIV-UI-SET\ffxiv-hud-uiscale\ffxiv_hud_uiscale.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

addon = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
lock_copy = addon.with_name("ADDON.DAT.uiscale_lock")

def unprotect(p: Path):
    subprocess.run(["attrib", "-R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # remove deny ACEs we may have set; reset to inherited
    subprocess.run(["icacls", str(p), "/remove:d", os.environ["USERNAME"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["icacls", str(p), "/grant", f"{os.environ['USERNAME']}:F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def protect(p: Path):
    subprocess.run(["attrib", "+R", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # Deny write/delete for current user (game runs as same user)
    subprocess.run(["icacls", str(p), "/deny", f"{os.environ['USERNAME']}:W"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# write conversion
unprotect(addon)
print(m.apply_conversion(addon, 150, [1,2,3], sync_cfg=True, lock_file=False))
data = addon.read_bytes()
# save immutable lock copy
unprotect(lock_copy) if lock_copy.exists() else None
lock_copy.write_bytes(data)
print("lock_copy written", lock_copy)

# protect live
protect(addon)
print("attrib:", subprocess.check_output(["attrib", str(addon)], text=True).strip())
print("icacls:", subprocess.check_output(["icacls", str(addon)], text=True).strip().splitlines()[:6])

for s,off in [(1,0x31A0),(2,0x3FA0),(3,0x4DA0)]:
    print(f"slot{s}", struct.unpack_from("<f", data, off+12)[0])

# try write as game would - should fail
try:
    addon.write_bytes(data)
    print("WRITE_STILL_POSSIBLE - ACL deny failed")
except Exception as e:
    print("WRITE_BLOCKED_OK", type(e).__name__)
