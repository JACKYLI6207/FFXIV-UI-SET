import struct
from pathlib import Path
tmpl=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT").read_bytes()
live=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT").read_bytes()
fac=200/150
data=bytearray(tmpl)
for off in [0x31A0,0x3FA0,0x4DA0]:
    for i in range(112):
        o=off+i*32
        uid=struct.unpack_from("<I",data,o)[0]
        if not uid: continue
        sc=struct.unpack_from("<f",data,o+12)[0]
        struct.pack_into("<f",data,o+12, sc*fac)
hybrid=bytearray(data)
off=0x3FA0
hybrid[off:off+44*32]=tmpl[off:off+44*32]
off1=0x31A0
hybrid[off1+109*32:off1+112*32]=tmpl[off1+109*32:off1+112*32]
print("live==full_convert", bytes(data)==live)
print("live==hybrid_slot2_0_44_reverted", bytes(hybrid)==live)
# maybe only scale fields reverted for first 44 of slot2
hybrid2=bytearray(data)
for i in range(44):
    o=off+i*32
    struct.pack_into("<f", hybrid2, o+12, struct.unpack_from("<f", tmpl, o+12)[0])
for i in range(109,112):
    o=off1+i*32
    struct.pack_into("<f", hybrid2, o+12, struct.unpack_from("<f", tmpl, o+12)[0])
print("live==scale_only_reverted_pattern", bytes(hybrid2)==live)
