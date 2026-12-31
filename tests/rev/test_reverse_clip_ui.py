"""A Clip pad's Reverse on the screens and in the files (2.11: chopmode_b2.c crev_row, page2.c, ccabs.c, padfx.c, eqx.c): whole
firmware, real touches, encoders, the buttons' messages, MIDI bytes, the pixels of the LCD.
- its row on the Pos page, right after Loop Mode as a Sample pad's, Off, with the "..." box; INFO, BACK, the Mod Wheel in cyan, Learn
  and what it moves, as test_reverse_ui.py does on the others;
- the setting is in the pad only while it is On (or while a slot is on it): turned On by the knob, saved, loaded; back Off: gone;
- a Clip that was a Sample pad with Reverse On: Off, as it always played; that setting and the Clip's own never touch each other, through
  every change of mode; a Sample pad's sound never hears the Clip's;
- the words of a Slicer's Directions stay the last of its settings;
- preset.xml, .clip, UNDO, COPY / PASTE, CUT, CLEAR; New; without BBEXTRA.BIN: the Pos page as it was, no row."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import padfxrig as Q
from revui import *

MODE, LOOP, DIRW = 0x8B, 0x8D, 0x114
u = Pos(mods=SRC)
u.show("clip", POS)
rows = sorted(u.rows(), key=u.rows().get)
check("the row is right after Loop Mode", rows[:2] == [LOOP, CREV], list(map(hex, rows)))
pages(u, (("clip", CREV, "MOD: Reverse"),))

# ---- the files
v = Q.Unit()
SL = [("reverse", "velocity", 0, 700), ("reverse", "midicc\" mchan=\"3\" ccnum=\"40", 2, 1000)]
v.load(v.project({0: (1, {"cliprev": 1}, SL, 0), 1: (1, {"reverse": 1}, [], 1), 2: (1, {"cliprev": 0}, [], 2), 3: (1, {"cliprev": 1}, [], 3), 4: (2, {}, [], 0)}))
rv = lambda f: v.r16(v.pf() + cvalue(f"offsetof(struct pf, rv.{f})", "padfx.h"))
row = lambda p: v.store(p).get(CREV)
mine = lambda p: sorted((src, k, a) for a, src, d, k in v.slots(p) if d == REV)
SAID = sorted([(0x0D, 0, 700), (0x8000 | 3 << 7 | 40, 2, 1000)])
state = lambda: ([row(p) for p in range(4)], [mine(p) for p in range(4)], hex(rv("pads")), v.store(1)[REV])
WANT = ([1, None, None, 1], [SAID, [], [], []], "0x9", 1)
v.steps(4)
check("a project: the Clip's own Reverse, its slots; a Clip with a Sample's Reverse On: Off", state() == WANT, state())
x = v.save()
v.load(x)
v.steps(4)
check("saved in preset.xml, loaded again: the same", re.findall(r'cliprev="\d+"', x) == ['cliprev="1"'] * 2 and state() == WANT, (re.findall(r'cliprev="\d+"', x), state()))


def set_(p, param, value, n=6):
    v.msg(Q.SET, p, param, value, steps=n)


knob = lambda p, x: set_(p, CREV, x)


n = v.count(2)
knob(2, 1)
a = (row(2), hex(rv("pads")))
knob(2, 0)
v.steps(90)
check("On by hand: in the pad, played; Off: in it no more, none plays", a == (1, "0xd") and row(2) is None and v.count(2) == n and rv("pads") == 9, (a, row(2), v.count(2), n, hex(rv("pads"))))
# ---- the modes
A = lambda p: v.r8(P0 + ((p & 3) * 4 + (p >> 2)) * 0x1390 + 0xDC0 + 0x10C)
m, k = bytes(v.uc.mem_read(0xC0000000, 0x4000000)), struct.pack("<I", 0x080D0890)
i = m.find(k)
while i % 4 or not all(m[i + j * 0x1390:i + j * 0x1390 + 4] == k for j in range(16)):
    i = m.find(k, i + 1)
P0 = 0xC0000000 + i
del m
o = []
for p, mode in ((3, 0), (1, 0), (0, 0)):                      # Clips turned Samples: 4 has the Clip's row On, 2 the Sample's, 1 the Clip's and slots
    set_(p, MODE, mode, 12)
    o.append((v.store(p)[REV], A(p)))
check("Clips turned into Samples: each its own Reverse there: the Clip's says nothing", o == [(0, 0), (1, 1), (0, 0)], o)
o = []
for p in (3, 1, 0):
    set_(p, MODE, 1, 12)
    o.append((row(p), v.store(p)[REV]))
check("...and back: the Clip's as it was", o == [(1, 0), (None, 1), (1, 0)] and rv("pads") == 9, (o, hex(rv("pads"))))
set_(0, MODE, 2, 12)
a = hex(rv("pads"))
set_(0, MODE, 1, 12)
check("Clip, Slicer, Clip: the slots go with it", a == "0x9" and rv("pads") == 9 and mine(0) == SAID and row(0) == 1, (a, hex(rv("pads")), v.slots(0), row(0)))
# ---- a Slicer's Directions
v.s.call(v.sym["chop_dir_set"] | 1, v.cell(4), 1)
set_(4, MODE, 1, 12)
knob(4, 1)
last = v.r32(v.cell(4) + 4) + 8 * (v.count(4) - 1)
a = (hex(v.r16(last)), row(4))
v.s.call(v.sym["chop_dir_set"] | 1, v.cell(4), 0)
knob(4, 0)
check("a Slicer's Direction word stays the last setting of its pad", a == (hex(DIRW), 1), a)
v.steps(60)

# ---- .clip, UNDO, COPY, PASTE, CUT, CLEAR
clip = v.clip_save(0)
r = v.clip_load(2, clip)
v.steps(6)
a = (row(2), mine(2), hex(rv("pads")))
check("a .clip: On and its slots on another pad, playing", r == 0 and b'cliprev="1"' in clip and a == (1, SAID, "0xd"), (r, a))
v.s.card.files.update({k.rsplit(b"\\", 1)[-1].decode().lower(): d for k, d in v.s.card.written.items() if b".undo" in k})      # (what the card has now)
r = v.s.call(v.sym["sl_undo"] | 1)[1], v.ended()
v.steps(60)
check("UNDO: that pad as it was", (row(2), mine(2), rv("pads")) == (None, [], 9), (r, row(2), v.slots(2), hex(rv("pads"))))
v.screen(2)                                                   # (the Pads page: where these are)
v.msg(Q.COPY, 0, steps=2)
v.msg(Q.PASTE, 5, steps=8)
a = (row(5), mine(5), hex(rv("pads")))
v.msg(Q.CLR, 5, steps=8)
check("COPY and PASTE: On and its slots on the other pad, playing; CLEAR: none left", a == (1, SAID, "0x29") and (row(5), mine(5), rv("pads")) == (None, [], 9),
      (a, row(5), v.slots(5), hex(rv("pads"))))
v.msg(Q.CUT_, 0, steps=8)
v.msg(Q.CLR, 3, steps=8)
v.steps(40)
g = v.r8(v.j3() + cvalue("J3_FXS", "j3.h") + 15)
check("CUT and CLEAR of the last two: none plays, the gate is shut", rv("pads") == 0 and not g & 4, (hex(rv("pads")), g))
check("no crash, no wild read", not any(s.b.crashes or s.b.wild for s in (u.s, v.s)), (u.s.b.crashes, v.s.b.crashes, u.s.b.wild[:3], v.s.b.wild[:3]))
fails += Q.fails

# ---- none
w = Pos(b2live=False, mods=SRC)
w.show("clip", POS)
rows = sorted(w.rows(), key=w.rows().get)
check("without BBEXTRA.BIN: a Clip's Pos page has no Reverse row", CREV not in rows and rows[0] == LOOP and REV not in w.lit(), list(map(hex, rows)))
done()
