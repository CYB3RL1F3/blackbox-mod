"""Reverse's modulation on the screens and in the files (2.11: page2.c, ccvis.c, ccabs.c, seqpage.c, chopmode_b2.c, revmod.c):
whole firmware, real touches, encoders, the buttons' messages, MIDI bytes, the pixels of the LCD.
- the Pos page: a "..." box on Reverse (Sample, Granular) and on a Slicer's Direction, its dots where the pad has a slot; no row of
  another kind of pad gets one; every pixel as drawn afresh;
- INFO on it opens the MOD page of Reverse with its title; so it does when the page comes back with that row selected; INFO on a row
  without a box opens nothing, as before; BACK: the Pos page;
- Learn takes the CC heard, which then moves the row on the screen: 0 Off, 1 and more On; on a Slicer it moves no row: it is heard;
- Mod Wheel: the row says On in cyan, the setting stays; back at 0: as it was; on Direction: Reversed;
- saved in preset.xml and in a .clip, loaded again, UNDO of the .clip, copied and pasted, CLEAR: the slots and what plays them;
- without BBEXTRA.BIN: no box, INFO opens nothing."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import padfxrig as Q
from revui import *

u = Pos(mods=SRC)
stock = set(struct.unpack("<28H", u.uc.mem_read(0x080F12BC, 56)))
for kind in KINDS:
    u.show(kind, POS)
    want = {"sample": REV, "granular": REV, "empty": REV, "slicer": DIR, "chopshop": DIR, "clip": CREV}.get(kind)
    lit, p = u.lit(), u.pic()
    ours = {k for k in lit if k not in stock}
    dots = [False] * 3 if kind == "empty" else [True, False, True]
    check(f"{kind}: " + (f"a \"...\" box on Reverse, {sum(dots)} dots" if want in (REV, CREV) else "a \"...\" box on Direction, two dots" if want else "no box of ours"),
          ours == ({want} if want else set()) and (not want or [bool(v) for v in lit[want]] == dots) and
          p == u.redrawn(), (lit, sorted(map(hex, u.rows()))))

pages(u, (("sample", REV, "MOD: Reverse"), ("granular", REV, "MOD: Reverse"), ("slicer", DIR, "MOD: Direction"), ("chopshop", DIR, "MOD: Direction")))

# ---- the files
v = Q.Unit()
SL = [("reverse", "velocity", 0, 700), ("reverse", "lfo3", 1, -500), ("reverse", "midicc\" mchan=\"3\" ccnum=\"40", 2, 1000)]
v.load(v.project({0: (0, {"reverse": 1}, SL, 0), 1: (0, {}, [], 1), 2: (3, {}, [("reverse", "env1", 0, 1000)], 2)}))
rv = lambda f: v.r16(v.pf() + cvalue(f"offsetof(struct pf, rv.{f})", "padfx.h"))
mine = lambda p: sorted((src, k, a) for a, src, d, k in v.slots(p) if d == REV)
SAID = sorted([(0x0D, 0, 700), (6, 1, -500), (0x8000 | 3 << 7 | 40, 2, 1000)])
v.steps(4)
check("a project with slots on Reverse: in the pads, playing", mine(0) == SAID and rv("pads") == 5 and v.store(0)[REV] == 1, (v.slots(0), hex(rv("pads"))))
x = v.save()
line = re.findall(r'<modsource dest="reverse" [^>]*/>', x)
v.load(x)
v.steps(4)
check("saved in preset.xml, loaded again: the same", len(line) == 4 and mine(0) == SAID and rv("pads") == 5, (line, v.slots(0), hex(rv("pads"))))
clip = v.clip_save(0)
r = v.clip_load(1, clip)
v.steps(6)
a = (mine(1), rv("pads"), v.store(1)[REV])
check("a .clip: its slots on another pad, playing", r == 0 and b'dest="reverse"' in clip and a == (SAID, 7, 1), (r, a))
v.s.card.files.update({k.rsplit(b"\\", 1)[-1].decode().lower(): d for k, d in v.s.card.written.items() if b".undo" in k})      # (what the card has now)
r = v.s.call(v.sym["sl_undo"] | 1)[1], v.ended()
v.steps(6)
check("UNDO: that pad as it was", mine(1) == [] and rv("pads") == 5 and v.store(1)[REV] == 0, (r, v.slots(1), hex(rv("pads"))))
v.screen(2)                                                   # (the Pads page: where these are)
v.msg(Q.COPY, 0, steps=2)
v.msg(Q.PASTE, 5, steps=8)
a = (mine(5), rv("pads"))
v.msg(Q.CLR, 5, steps=8)
check("COPY and PASTE: the slots on the other pad, playing; CLEAR: none left", a == (SAID, 0x25) and mine(5) == [] and rv("pads") == 5, (a, v.slots(5), hex(rv("pads"))))
v.msg(Q.CUT_, 0, steps=8)
v.msg(Q.CLR, 2, steps=8)
v.steps(40)
g = v.r8(v.j3() + cvalue("J3_FXS", "j3.h") + 15)
check("CUT and CLEAR of the last two: none plays, the gate is shut", rv("pads") == 0 and not g & 4, (hex(rv("pads")), g))
check("no crash, no wild read", not any(s.b.crashes or s.b.wild for s in (u.s, v.s)), (u.s.b.crashes, v.s.b.crashes, u.s.b.wild[:3], v.s.b.wild[:3]))
fails += Q.fails

# ---- none
w = Pos(b2live=False, mods=SRC)
w.show("sample", POS)
lit = w.lit()
w.on(w.row(w.rows()[REV]))
w.key(0xC)
check("without BBEXTRA.BIN: no box on Reverse, INFO on it opens nothing", REV not in lit and lit and w.scr() == 0x19, (lit, hex(w.scr())))
done()
