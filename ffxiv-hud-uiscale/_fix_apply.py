import struct, hashlib
from pathlib import Path
import importlib.util

tmpl=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\HUD_UIScale_template\ADDON.DAT").read_bytes()
live=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT").read_bytes()
fac=200/150.0
LAYOUT={1:0x31A0,2:0x3FA0,3:0x4DA0}

# Classify each element
for slot,off in LAYOUT.items():
    print("==== SLOT", slot)
    for i in range(112):
        o=off+i*32
        uid=struct.unpack_from("<I",tmpl,o)[0]
        if uid==0: continue
        tsc=struct.unpack_from("<f",tmpl,o+12)[0]
        lsc=struct.unpack_from("<f",live,o+12)[0]
        tw,th=struct.unpack_from("<HH",tmpl,o+20)
        lw,lh=struct.unpack_from("<HH",live,o+20)
        expect=tsc*fac
        # whole element equal to tmpl?
        same_elem = live[o:o+32]==tmpl[o:o+32]
        scale_ok = abs(lsc-expect)<1e-4
        scale_tmpl = abs(lsc-tsc)<1e-6
        wh_ok = (lw,lh)==(tw,th)
        if not scale_ok:
            tag = "TMPL" if scale_tmpl else f"OTHER({lsc:.4f})"
            print(f"  i={i:3d} {uid:08X} sc {tsc:.4f}->{lsc:.4f} expect {expect:.4f} [{tag}] wh {tw}x{th}->{lw}x{lh} elemSame={same_elem}")

# Compare to backup right before 003552 conversion
bak=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\backup_HUD_20261201_003552\ADDON.DAT")
print("bak==tmpl", bak.read_bytes()==tmpl if bak.exists() else None)

# Re-apply with current library onto REAL path now and verify
spec=importlib.util.spec_from_file_location("m", r"E:\Project\FFXIV-UI-SET\ffxiv-hud-uiscale\ffxiv_hud_uiscale.py")
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
addon=Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC\FFXIV_CHR004000028FAAA496\ADDON.DAT")
# First restore from template
print(m.restore_template(addon))
print(m.apply_conversion(addon, 150, [1,2,3], sync_cfg=True))
live2=addon.read_bytes()
ok=True
for slot,off in LAYOUT.items():
    bad=0
    for i in range(112):
        o=off+i*32
        uid=struct.unpack_from("<I",tmpl,o)[0]
        if not uid: continue
        tsc=struct.unpack_from("<f",tmpl,o+12)[0]
        lsc=struct.unpack_from("<f",live2,o+12)[0]
        if abs(lsc-tsc*fac)>1e-4:
            bad+=1; ok=False
            if bad<=3: print("STILL BAD", slot, i, lsc, tsc*fac)
    print(f"slot{slot} bad={bad}")
sc2=struct.unpack_from("<f", live2, 0x3FA0+12)[0]
print("FINAL slot2 Hotbar1", sc2, "OK" if abs(sc2-0.6666666865348816*fac)<1e-4 else "FAIL")
print("ALL_SLOTS_OK", ok)
