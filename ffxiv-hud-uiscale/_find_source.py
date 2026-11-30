import struct
from pathlib import Path

addon = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
tmpl = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT")
data = addon.read_bytes()
td = tmpl.read_bytes()
E=32; N=112
slot2 = td[0x3FA0:0x3FA0+N*E]
# find exact copies of template slot2 anywhere in LIVE file
print("search template-slot2 blob in live file...")
idx=0; found=[]
while True:
    i = data.find(slot2[:64], idx)  # first 2 elements as needle
    if i<0: break
    # check longer match
    match=0
    while match < len(slot2) and i+match < len(data) and data[i+match]==slot2[match]:
        match+=1
    found.append((i, match))
    idx=i+4
print("hits (offset, matched_bytes):", found[:20], "count", len(found))

# Also search first Hotbar1 element of tmpl slot2 only
hb = slot2[:32]
print("\nsearch tmpl slot2 Hotbar1 element alone:")
idx=0
while True:
    i=data.find(hb, idx)
    if i<0: break
    print(f"  exact Hotbar1 tmpl element at 0x{i:04X}")
    idx=i+1

# Compare: after previous "revert", first 44 of slot2 matched tmpl exactly.
# Currently slot2 is compensated. Check if ANY other region has tmpl slot2 first-44
first44 = td[0x3FA0:0x3FA0+44*E]
idx=0
print("\nsearch tmpl slot2 first-44 elements:")
while True:
    i=data.find(first44[:32], idx)
    if i<0: break
    matched = data[i:i+len(first44)]==first44
    print(f"  at 0x{i:04X} full44match={matched}")
    idx=i+1

# Dump structure around 0x2E00-0x3200 more carefully - list all uids
print("\n=== elements walking back from 0x31A0 ===")
# assume 32-byte elements ending such that 0x31A0 is aligned
# try alignment: offs % 32 == 0x31A0 % 32
align = 0x31A0 % 32
print("slot1 align", align)
for off in range(0x2C00, 0x31A0, 32):
    if off % 32 != align:
        # force align to same as layouts
        continue
# use layout alignment
base_align = 0x31A0
for off in range(base_align - 40*32, base_align, 32):
    uid=struct.unpack_from("<I",data,off)[0]
    sc=struct.unpack_from("<f",data,off+12)[0]
    w,h=struct.unpack_from("<HH",data,off+20)
    mark=""
    if uid==0xC48D3605: mark=" <<HOTBAR1"
    if uid:
        print(f"  0x{off:04X} uid={uid:08X} sc={sc:.4f} {w}x{h}{mark}")

# Header float 1.4 at 0x7C - UiBase 140%. Any other scale globals?
print("\n=== floats near 1.0/1.5/2.0/0.666 in first 0x1000 ===")
for off in range(0, 0x1000, 4):
    f=struct.unpack_from("<f",data,off)[0]
    if f in (0.5, 2/3, 0.75, 1.0, 1.333333, 1.4, 1.5, 2.0, 3.0) or (0.66<f<0.67) or (0.88<f<0.89):
        print(f"  0x{off:04X} {f}")
