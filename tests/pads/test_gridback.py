"""Tools > Main "Clips Order" (gridorder.c, CYBER2.8): Bottom to top is the layout stock's constructors made, whole.

Real firmware runs (test_gridorder.py's rig: a real boot): a unit that takes Top to bottom as it starts
(the default) and is then set to Bottom to top, against one whose screens were never turned (gord_change does nothing).
Checked:
- the Sequence Grid's second overlay stays 6 above the first one's cells, in both orders;
- the 63 screens opened one after the other: the same pixels, both passes of stock's own full draw;
- after them every byte of the GUI object (0x85000: all screens' widgets, their texts' places, vtables) is the same;
- the Mixer's level texts sit where its constructor puts them after the layout (2 of a cell's 3 texts 4 pixels down: 30
  and 12 above the lowest cell's foot, not the set-rect's 34 and 16), the same height in every cell, in both orders.
test_gridorder.py: Top to bottom is that layout with its rows turned; test_gridboot.py: the setting, the power-on.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import struct

from test_gridorder import GRIDS, GUI_BYTES, P_GORD, SET, Unit

fails = 0
SCREENS = 63


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


class Start(Unit):
    def __init__(self, never):
        super().__init__(settle=False)
        if "gord_change" not in self.e.sym:
            check("gridorder.c links in bank 2", False)
            sys.exit(1)
        if never:
            self.e.stub(self.e.sym["gord_change"] & ~1)
            self.uc.ctl_flush_tb()
        self.s.settle(5)
        self.gui = self.r32(0x24002E6C)

    def texts(self):
        """the y of the Mixer cells' three texts from each cell's own"""
        a, rs, cs = GRIDS["Mixer"]
        y = lambda o: struct.unpack("<i", self.uc.mem_read(self.gui + o, 4))[0]
        return {tuple(y(w + o) - y(w + 8) for o in (0x78, 0xD0, 0x128)) for w in (a + r * rs + c * cs for r in range(4)
                                                                                 for c in range(4))}


    def marks(self):
        """the Sequence Grid's second overlay (it keeps no rect: a y of its own) against the cell of the first it belongs to"""
        v, y = GRIDS["its step dots"][0], lambda o: struct.unpack("<i", self.uc.mem_read(self.gui + o, 4))[0]
        return {y(v + 0x1840 + rr * 0x1E0 + c * 0x78 + 0x60) - y(v + rr * 0x610 + c * 0x184 + 8) for rr in range(4)
                for c in range(4)}


never, back = Start(True), Start(False)
at = (never.top(), back.top())
top_texts = back.texts()
top_marks = back.marks()
for u in (never, back):
    u.s.call(0x08093ECC, SET, P_GORD, 0, on="gui")
    u.steps(3)
check("one unit never turned, the other Top to bottom from its start; both Bottom to top now", at == (0, 1) and
      (never.top(), back.top()) == (0, 0), (at, never.top(), back.top()))
check("the Mixer's texts: at the constructor's height in every cell, both orders", never.texts() == back.texts() == top_texts and
      len(top_texts) == 1 and next(iter(top_texts))[:2] == (29, 11), (never.texts(), top_texts, back.texts()))
check("the Sequence Grid's second overlay goes with the first, both orders", never.marks() == back.marks() == top_marks == {6},
      (never.marks(), top_marks, back.marks()))
bad, seen = [], set()
for n in range(SCREENS):
    p = []
    for u in (never, back):
        u.goto(n)
        p.append(u.pix())
    seen.add(hashlib.sha256(p[0]).digest())
    if p[0] != p[1]:
        bad.append((hex(n), sum(x != y for x, y in zip(*p))))
check(f"{SCREENS} screens ({len(seen)} different ones): the same pixels", not bad and len(seen) >= 30, bad)
a, b = (bytes(u.uc.mem_read(u.gui, GUI_BYTES)) for u in (never, back))
d = [hex(o) for o in range(0, GUI_BYTES, 4) if a[o:o + 4] != b[o:o + 4]]
check("... and the GUI object after them, all 0x85000 bytes: the same", not d, d[:12])
check("no crash", not never.s.b.crashes and not back.s.b.crashes, (never.s.b.crashes[:2], back.s.b.crashes[:2]))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
