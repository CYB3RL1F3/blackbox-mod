"""A Slicer / ChopShop slice's Direction (2.6): the POS page's "Direction:" row (src/chop/chopmode_b2.c dir_row /
chop_dir_set, rename.c pn_notify_b2; all bank 2), under Unicorn on the built image, with test_wtshape.py's pad view
rig (stock's registrar, the pad's cell built by stock, the pad view's constructor / open / refresh / notify / draw, the
app's set handler chop_set -> FUN_0809fa50).

Checked: the row sits right under Slice on a Slicer pad's POS page and on a ChopShop pad's (whose Chop / Roll / Tempo
stay on top); it shows the Direction of the slice Slice names and follows a Slice change (the 0x66 rebuild); a value
knob turn writes that slice's 2 bits (Slice 1, 16, 17, 128: words 0, 0, 1, 7) and nothing else, the 0x6e it posts
reaches stock's set handler, which adds nothing to the store and marks the project changed; the popup's message (0x3d)
writes the same; Forward on a pad without words adds none; no row on a Clip pad, an Oscillator pad, or any pad without
bank 2 (the page is then the base's).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct

_src = open("tests/wavetable/test_wtshape.py").read()
g = {"__name__": "slicedir_ui", "__file__": __file__}
exec(compile(_src[:_src.index("def box(buf")], "wtshape_head", "exec"), g)
Rig, W, H = g["Rig"], g["W"], g["H"]
import emu as _emu
from unicorn import UC_HOOK_CODE

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


import re
IDS = {k: int(v, 16) for k, v in re.findall(r"#define (P_DIRW\d|P_DIR)\s+(0x[0-9a-f]+)", open("src/chop/slicedir.h").read())}
P_DIR = IDS.get("P_DIR", -1)
WORDS = [IDS.get(f"P_DIRW{k}", -1) for k in range(8)]
VIEW = 0xC0100000
APP = 0x24020088


def rows(r):
    e = r.e
    n = e.r32(VIEW + 0xD50 + 0x9868)
    return [struct.unpack("<H", e.uc.mem_read(VIEW + 0xD50 + 0xE8 + k * 0x328 + 0x324, 2))[0] for k in range(n)]


def row_text(r, k):
    """the value text of the row with id P_DIR (k: unused, the row is found as chopmode.c chop_view_tick finds it)"""
    e = r.e
    e.w32(0xC0170100, 0)
    e.call(0x080B9D8B, VIEW + 0xD50, P_DIR, 0xC0170100, count=2_000_000)
    row = e.r32(0xC0170100) & 0xFFFFFFFF
    return bytes(e.uc.mem_read(row + 0x105, 16)).split(b"\0")[0].decode("latin-1") if row else None   # the knob's text


def store_ids(r):
    e = r.e
    ent, cnt = e.r32(r.cell + 4) & 0xFFFFFFFF, struct.unpack("<H", e.uc.mem_read(r.cell + 10, 2))[0]
    return [struct.unpack("<Hxxi", e.uc.mem_read(ent + 8 * i, 8)) for i in range(cnt)]


def word(r, k):
    v = r.get(WORDS[k])
    return v & 0xFFFFFFFF


SL = {0x8B: 2, 0x4E: 16, 0xA2: 1, 0xF4: 1, 0x14C: 0, 0xDF: 0}
CH = dict(SL)
CH.update({0x14D: 7, 0x14C: 3, 0x93: 1})

check("slicedir.h: P_DIR and 8 words", P_DIR > 0 and min(WORDS) > 0, IDS)

# ---- the row, Slicer
r = Rig(values=SL, kind=3, path="AMEN.WAV")
rw = rows(r)
check(f"Slicer POS page: Direction right under Slice ({' '.join(hex(x) for x in rw)})",
      P_DIR in rw and 0x4E in rw and rw.index(P_DIR) == rw.index(0x4E) + 1 and rw.count(P_DIR) == 1, rw)
k = rw.index(P_DIR) if P_DIR in rw else 0
check(f"its label and value: Forward on a pad without words ({row_text(r, k)!r})", row_text(r, k) == "Forward")
n0 = len(store_ids(r))
MSG = 0xC0170000
r.e.uc.mem_write(MSG, struct.pack("<HHIHHiI", 0x3D, 0, 0, 0, 0, 0, P_DIR) + bytes(8))
r.e.call(r.e.sym["pn_notify_b2"], VIEW, MSG, count=20_000_000)
check("a Forward pick on a pad without words adds nothing", len(store_ids(r)) == n0)
for slice_, w, sh in ((1, 0, 0), (16, 0, 30), (17, 1, 0), (128, 7, 30)):
    r.set(0x4E, slice_)
    r.msg(0x66)
    r.tick()
    before = [word(r, j) for j in range(8)]
    p = r.knob(rows(r).index(P_DIR), 400)
    after = [word(r, j) for j in range(8)]
    want = list(before)
    want[w] = (before[w] & ~(3 << sh)) | (1 << sh)
    check(f"Slice {slice_}: a knob turn writes Reversed into word {w} bits {sh}..{sh + 1}, nothing else "
          f"(posts 0x6e {p[1]:#x} = {p[2]})", after == want and p[1] == P_DIR and p[2] == 1, (before, after))
    r.e.uc.mem_write(APP + 0x8CC4, b"\0")
    ids0 = store_ids(r)
    r.app_set(*p)
    check(f"  stock's set handler (chop_set -> FUN_0809fa50): the store unchanged ({len(ids0)} entries), the project "
          f"marked changed", store_ids(r) == ids0 and r.e.r8(APP + 0x8CC4) == 1, (len(store_ids(r)), r.e.r8(APP + 0x8CC4)))
    r.msg(0x66)
    r.tick()
    kk = rows(r).index(P_DIR)
    check(f"  the rebuilt page shows it ({row_text(r, kk)!r})", row_text(r, kk) == "Reversed")
# follows Slice: slice 16 Reversed, 15 Forward, 17 Reversed
for s_, txt in ((15, "Forward"), (16, "Reversed"), (17, "Reversed"), (2, "Forward")):
    r.app_set(1 << 4 | 2, 0x4E, s_)
    r.msg(0x66)
    r.tick()
    kk = rows(r).index(P_DIR)
    check(f"Slice {s_} (a Slice change, the 0x66 that follows it): Direction shows {row_text(r, kk)!r}",
          row_text(r, kk) == txt)
# the popup's message 0x3d, through the view's notify
r.set(0x4E, 3)
r.e.uc.mem_write(MSG, struct.pack("<HHIHHiI", 0x3D, 0, 0, 0, 0, 2, P_DIR) + bytes(8))
r.e.call(r.e.sym["pn_notify_b2"], VIEW, MSG, count=20_000_000)
check(f"the list popup's message (0x3d, Glitch) writes slice 3's bits ({word(r, 0):#x})", (word(r, 0) >> 4) & 3 == 2)
for v in (4, -1):
    w0 = word(r, 0)
    r.e.uc.mem_write(MSG, struct.pack("<HHIHHiI", 0x3C, 0, 0, 0, 0, v, P_DIR) + bytes(8))
    r.e.call(r.e.sym["pn_notify_b2"], VIEW, MSG, count=20_000_000)
    check(f"an out-of-range value ({v}) writes nothing", word(r, 0) == w0)
r.set(0x4E, 0)
w0 = [word(r, j) for j in range(8)]
r.e.uc.mem_write(MSG, struct.pack("<HHIHHiI", 0x3C, 0, 0, 0, 0, 1, P_DIR) + bytes(8))
r.e.call(r.e.sym["pn_notify_b2"], VIEW, MSG, count=20_000_000)
check("Slice 0 (out of range): nothing written", [word(r, j) for j in range(8)] == w0)

# ---- ChopShop
r = Rig(values=CH, kind=3, path="AMEN.WAV")
rw = rows(r)
check(f"ChopShop POS page: Chop / Roll / Tempo on top, Direction under Slice ({' '.join(hex(x) for x in rw)})",
      rw[0] == 0x14D and P_DIR in rw[3:] and rw.index(P_DIR) == rw.index(0x4E) + 1, rw)
k = rw.index(P_DIR)
p = r.knob(k, 800)
check(f"ChopShop: a turn of 2 writes Glitch for Slice 16 ({word(r, 0):#x})", (word(r, 0) >> 30) == 2 and p[2] == 2, p)
r.msg(0x66)
r.tick()
r.knob(rows(r).index(P_DIR), 400)
r.msg(0x66)
r.tick()
check(f"ChopShop: Random ({row_text(r, rows(r).index(P_DIR))!r})", row_text(r, rows(r).index(P_DIR)) == "Random")

# ---- no row: a Clip pad, an Oscillator pad
for vals, label in (({0x8B: 1, 0x14C: 0, 0xDF: 0}, "a Clip pad"), ({0x8B: 1, 0x13D: 1, 0xDF: 0}, "an Oscillator pad")):
    r = Rig(values=vals, kind=3, path="AMEN.WAV")
    check(f"no Direction row on {label}", P_DIR not in rows(r), rows(r))

# ---- without bank 2: the page is the base's (no row)
_Emu = _emu.Emu


class NoB2(_Emu):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.uc.mem_write(0x08100000, b"\xff" * 0x40000)


g["Emu"] = NoB2
r = Rig(values=SL, kind=3, path="AMEN.WAV")
rw = rows(r)
check(f"without bank 2: no Direction row, Slice then Slice Seq as before ({' '.join(hex(x) for x in rw)})",
      P_DIR not in rw and rw.index(0xA2) == rw.index(0x4E) + 1, rw)
g["Emu"] = _Emu

print(f"{fails} failed")
sys.exit(1 if fails else 0)
