import struct
from pathlib import Path
data=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT").read_bytes()
td=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT").read_bytes()

# Element may start at 0x2E50 with size 32 - how many consecutive match tmpl slot2 sequence by UID order?
# Build uid order from tmpl slot2
s2=[]
for i in range(112):
    o=0x3FA0+i*32
    uid=struct.unpack_from("<I",td,o)[0]
    if uid: s2.append((uid, td[o:o+32]))

print("tmpl slot2 nonempty", len(s2))
# From 0x2E50, walk 32-byte steps and see uid sequence
print("walk from 0x2E50:")
for i in range(30):
    o=0x2E50+i*32
    uid=struct.unpack_from("<I",data,o)[0]
    sc=struct.unpack_from("<f",data,o+12)[0]
    # match against s2[i]?
    same = (i < len(s2) and data[o:o+32]==s2[i][1])
    print(f"  i={i} 0x{o:04X} uid={uid:08X} sc={sc:.4f} exact_tmpl_s2[{i}]={same}")
    if o+32 >= 0x31A0:
        print("  hit slot1 boundary")
        break

# Also check live slot2 first element vs 0x2E50
print("\nlive s2 hb", data[0x3FA0:0x3FA0+32].hex())
print("0x2E50     ", data[0x2E50:0x2E50+32].hex())
print("tmpl s2 hb ", td[0x3FA0:0x3FA0+32].hex())
