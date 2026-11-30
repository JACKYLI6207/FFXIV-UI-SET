import struct, hashlib
from pathlib import Path
from datetime import datetime

root = Path(r"C:\Users\Jacky-PC-New\Documents\My Games\FINAL FANTASY XIV - TC")
chr_dir = root / "FFXIV_CHR004000028FAAA496"

# Compare: what "whole folder restore" does vs tool edit
# Key: after tool write, only ACTIVE slot (2) reverts; 1 and 3 stay.
# That means game SAVE of current hud layout, not full file replace from elsewhere.

live = chr_dir / "ADDON.DAT"
tmpl = chr_dir / "HUD_UIScale_template" / "ADDON.DAT"
data = live.read_bytes()
td = tmpl.read_bytes() if tmpl.exists() else None

print("live mtime", datetime.fromtimestamp(live.stat().st_mtime))
print("live size", len(data))
for name, off in [("slot1",0x31A0),("slot2",0x3FA0),("slot3",0x4DA0)]:
    sc = struct.unpack_from("<f", data, off+12)[0]
    tsc = struct.unpack_from("<f", td, off+12)[0] if td else None
    same = "SAME_AS_TMPL" if tsc is not None and abs(sc-tsc)<1e-5 else ("DIFF" if tsc else "?")
    print(f"  {name} scale={sc:.6f} tmpl={tsc} {same}")

# How much of file differs from template overall?
if td:
    diff = sum(1 for a,b in zip(data,td) if a!=b)
    print(f"bytes differ from 200% template: {diff} / {len(data)}")
    # per-slot element identity
    for s,off in [(1,0x31A0),(2,0x3FA0),(3,0x4DA0)]:
        same_e = diff_e = 0
        for i in range(112):
            o=off+i*32
            if data[o:o+32]==td[o:o+32]:
                same_e += 1
            else:
                diff_e += 1
        print(f"  {s} elem blocks same={same_e} diff={diff_e}")

# cfgcopy / backup folders - user said whole TC copy works
print("\ncfgcopy:", list((root/"cfgcopy").glob("*"))[:10] if (root/"cfgcopy").exists() else None)
print("\nRoot dirs:", [p.name for p in root.iterdir() if p.is_dir()])

# Prove: game does NOT replace entire ADDON - only rewrites active layout region
# If full replace from default, slot1/3 would also reset. They don't.
print("\nCONCLUSION_HINT: slot1/3 stay tool-modified, only slot2 reverts => game saves ACTIVE hud layout slot, not full file regen")
