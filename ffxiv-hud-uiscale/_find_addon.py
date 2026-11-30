import struct, os, subprocess
from pathlib import Path
from datetime import datetime

docs = Path(os.path.expandvars(r"%USERPROFILE%\Documents\My Games"))
print("=== all ADDON.DAT ===")
for p in docs.rglob("ADDON.DAT"):
    try:
        st = p.stat()
        data = p.read_bytes()
        if len(data) < 0x3FA0+16: 
            print(p, "size", len(data))
            continue
        s2 = struct.unpack_from("<f", data, 0x3FA0+12)[0]
        s1 = struct.unpack_from("<f", data, 0x31A0+12)[0]
        attrib = subprocess.check_output(["attrib", str(p)], text=True, errors="ignore").strip()
        print(f"{datetime.fromtimestamp(st.st_mtime)} size={st.st_size} s1={s1:.4f} s2={s2:.4f}")
        print(f"  {attrib}")
    except Exception as e:
        print("ERR", p, e)

print("\n=== FFXIV.cfg UiHighScale ===")
for p in docs.rglob("FFXIV.cfg"):
    try:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for line in txt.splitlines():
            if line.startswith("UiHighScale") or line.startswith("UiBaseScale"):
                print(p.parent.name, repr(line), "mtime", datetime.fromtimestamp(p.stat().st_mtime))
    except Exception as e:
        print(p, e)

print("\n=== our target ===")
target = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
print(subprocess.check_output(["attrib", str(target)], text=True).strip())
data=target.read_bytes()
print("s1", struct.unpack_from("<f", data, 0x31A0+12)[0])
print("s2", struct.unpack_from("<f", data, 0x3FA0+12)[0])
print("s3", struct.unpack_from("<f", data, 0x4DA0+12)[0])
