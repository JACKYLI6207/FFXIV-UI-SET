import struct, hashlib
from pathlib import Path
from collections import defaultdict

addon = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
tmpl = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT")
data = bytearray(addon.read_bytes())
td = tmpl.read_bytes()
HOTBAR1 = 0xC48D3605
ELEMENT = 32

print("=== header ===")
print(data[:64].hex())
print("magic16", data[16:20], data[16:20]==b"ADDN")
# dump ints/floats near start
for off in range(0, 0x80, 4):
    u = struct.unpack_from("<I", data, off)[0]
    f = struct.unpack_from("<f", data, off)[0]
    print(f"  +{off:04X} u32={u:10} f={f:.6f}")

print("\n=== ALL Hotbar1 (C48D3605) occurrences in file ===")
hits = []
for off in range(0, len(data)-4, 4):
    if struct.unpack_from("<I", data, off)[0] == HOTBAR1:
        # try parse as element if scale looks sane
        if off + 24 <= len(data):
            x,y,sc = struct.unpack_from("<fff", data, off+4)
            w,h = struct.unpack_from("<HH", data, off+20)
            hits.append((off, sc, w, h, x, y))
            print(f"  off=0x{off:04X} scale={sc:.6f} wh={w}x{h} xy=({x:.2f},{y:.2f})")

print(f"total Hotbar1 hits: {len(hits)}")

print("\n=== known layout slots Hotbar1 ===")
for s,off in [(1,0x31A0),(2,0x3FA0),(3,0x4DA0)]:
    sc=struct.unpack_from("<f", data, off+12)[0]
    tsc=struct.unpack_from("<f", td, off+12)[0]
    print(f"slot{s} @0x{off:X} live={sc:.6f} tmpl={tsc:.6f}")

# Is there a 4th layout?
off4 = 0x4DA0 + 112*32
print(f"\nslot4 candidate @0x{off4:X}")
uid = struct.unpack_from("<I", data, off4)[0]
sc = struct.unpack_from("<f", data, off4+12)[0]
print(f"  uid={uid:08X} scale={sc:.6f} isHotbar={uid==HOTBAR1}")

# Search active layout index: scan for small ints 0-3 near header / before layouts
print("\n=== bytes before first layout 0x31A0 looking for slot index ===")
region = data[0x3000:0x31A0]
# show non-zero runs
for i in range(0, len(region), 16):
    chunk = region[i:i+16]
    if any(chunk):
        print(f"  0x{0x3000+i:04X} {chunk.hex()}")
