import struct
from pathlib import Path

addon = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
tmpl = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT")
data = addon.read_bytes()
td = tmpl.read_bytes()
HOTBAR1=0xC48D3605
E=32
N=112

def elems(buf, off, n=N):
    out=[]
    for i in range(n):
        o=off+i*E
        if o+E>len(buf): break
        uid=struct.unpack_from("<I",buf,o)[0]
        sc=struct.unpack_from("<f",buf,o+12)[0]
        w,h=struct.unpack_from("<HH",buf,o+20)
        out.append((uid,sc,w,h))
    return out

# How many consecutive valid-looking elements from 0x2E50?
print("=== probe length from 0x2E50 ===")
for n in [20,40,60,80,100,112,130]:
    el=elems(data,0x2E50,n)
    nonzero=sum(1 for u,_,_,_ in el if u!=0)
    # count how many uids also exist in slot2
    s2=set(u for u,_,_,_ in elems(data,0x3FA0) if u)
    overlap=sum(1 for u,_,_,_ in el if u in s2)
    print(f"n={n} nonzero={nonzero} overlap_slot2_uids={overlap}")

# Compare 0x2E50 block vs slot2 in LIVE and vs slot2 in TEMPLATE
def compare(a_off, b_buf, b_off, label, n=81):
    same=diff=0
    samples=[]
    for i in range(N):
        ao=a_off+i*E; bo=b_off+i*E
        au=struct.unpack_from("<I",data,ao)[0]
        bu=struct.unpack_from("<I",b_buf,bo)[0]
        if au==0 and bu==0:
            continue
        as_=struct.unpack_from("<f",data,ao+12)[0]
        bs=struct.unpack_from("<f",b_buf,bo+12)[0]
        if au==bu and abs(as_-bs)<1e-5 and data[ao:ao+E]==b_buf[bo:bo+E]:
            same+=1
        else:
            diff+=1
            if len(samples)<5:
                samples.append((i,au,bu,as_,bs))
    print(f"{label}: same_blocks={same} diff={diff} samples={samples}")

print("\n=== 0x2E50 vs live slot2 0x3FA0 ===")
compare(0x2E50, data, 0x3FA0, "work_vs_live_slot2")
print("=== 0x2E50 vs TEMPLATE slot2 0x3FA0 ===")
compare(0x2E50, td, 0x3FA0, "work_vs_tmpl_slot2")
print("=== live slot2 vs TEMPLATE slot2 ===")
compare(0x3FA0, td, 0x3FA0, "live_slot2_vs_tmpl")

# Maybe working copy is shorter - compare only first K elements where uid matches order
print("\n=== first 44 elements: work vs tmpl slot2 ===")
same=diff=0
for i in range(44):
    ao=0x2E50+i*E; bo=0x3FA0+i*E
    if data[ao:ao+E]==td[bo:bo+E]:
        same+=1
    else:
        diff+=1
        if diff<=3:
            print(i, data[ao:ao+16].hex(), td[bo:bo+16].hex())
print(f"first44 same={same} diff={diff}")

# Check 0x5DE0 region - slot4?
print("\n=== Hotbar at 0x5DE0 context ===")
sc=struct.unpack_from("<f",data,0x5DE0+12)[0]
print("scale", sc)
# find if this matches anything in template
for s,off in [(1,0x31A0),(2,0x3FA0),(3,0x4DA0)]:
    tsc=struct.unpack_from("<f",td,off+12)[0]
    print(f"tmpl slot{s}", tsc)

# Where does working copy END? Next Hotbar1 at 0x31A0 is slot1 start.
# Size of region 0x2E50..0x31A0 = 0x350 = 848 bytes = 26.5*32 - so NOT full 112 layout
print("\nregion size 0x2E50 to 0x31A0:", hex(0x31A0-0x2E50), "bytes", 0x31A0-0x2E50, "elems", (0x31A0-0x2E50)/32)

# So 0x2E50 might be ONE element that happens to be Hotbar1 in a different table structure
# Parse backwards: is 0x2E50 part of a denser/different array?
print("\n=== scan: for each Hotbar1, show 8 bytes before ===")
for off in [0x2E50,0x31A0,0x3FA0,0x4DA0,0x5DE0]:
    pre=data[off-8:off].hex() if off>=8 else ""
    uid,sc=struct.unpack_from("<I",data,off)[0], struct.unpack_from("<f",data,off+12)[0]
    print(f"0x{off:04X} pre={pre} scale={sc:.4f}")
