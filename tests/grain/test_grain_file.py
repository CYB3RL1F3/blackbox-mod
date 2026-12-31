"""A Granular pad's grain settings in the files, and the room a pad has for them (2.12, grain.c, patches/duck.py). Whole firmware,
noise at power-on.
- preset.xml, .clip, UNDO, COPY / PASTE, CLEAR: the seven settings and the slots on all twelve; a pad at its defaults says none of it.
- 12 slots a pad, stock's number: a file with 13 is read as 12, by hand the 13th is not taken; nothing else is lost.
- 144 settings a pad: a Slicer with eight Directions and Main+'s nine, made Granular, with ours: none dropped.
- Pad Mode away and back: another mode never plays as ours; back: as it was. The last pad emptied: every pad stock's again, the gate shut.
- struct pf: its size is here (permanent SDRAM, made only once something of 2.9 or later is used)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

import padfxrig as Q
from grainrig import *

q = Q.Unit()
s = q.s
s.card.files["g0.wav"] = wav(noise(96000, 1))
GRAN = 4                                                       # the Mode message's list has ChopShop before it (the file: 3)
SET = dict(zip(OURS, (100, 200, 300, 400, 500, 600, 3)))
MAIN = {"pfcutoff": 700, "pfres": 300, "pfmode": 1, "pfilter": 1, "pddiv": 9, "pdfeedback": 300, "pdsend": 200, "pdtype": 3, "pdtime": 100}
ALL = [(n, "lfo2", 0, 300) for n in TWELVE]
ours = lambda p: [q.store(p).get(i) for i in OWN]                                                                 # noqa: E731
mine = lambda p: sorted((d, k, a) for a, _, d, k in q.slots(p) if d in ID.values())                               # noqa: E731
q.load(q.project({0: (3, {**GP, **SET, **MAIN}, ALL, 0), 1: (3, GP, [(n, "lfo2", 0, 300) for n in ["grainreadspeed"] + TWELVE], 0), 2: (3, GP, [], 0)}))
w = view(q)
SAID, WANT = list(SET.values()), sorted((ID[n], 0, 300) for n in TWELVE)
check(f"a project: all seven and Main+'s nine ({q.count(0)} settings of {q.cap(0)}), a slot on each of the twelve", ours(0) == SAID and mine(0) == WANT and
      [q.store(0).get(i) for i in Q.IDS] == list(MAIN.values()) and q.cap(0) == 144, (ours(0), mine(0), q.count(0), q.cap(0)))
check("a file with 13 slots on a pad: the first 12, as on any pad", len(q.slots(1)) == 12 and {x[2] for x in q.slots(1)} == {ID[n] for n in ["grainreadspeed"] + TWELVE[:11]}, q.slots(1))
check("a pad at its defaults has none of the seven", ours(2) == [None] * 7, ours(2))
for p in (0, 1, 2):
    s.pad_msg(0x42, 0, p, 60, 100)
q.steps(20)
x = q.save()
rows = re.findall(r'<cell row="0" column="(\d)" layer="0"[^\n]*\n *<params ([^\n]*)/>\n((?: *<modsource[^\n]*\n)*)', x)[:3]
check("saved: each by its name; nothing on the pad at its defaults", all(f' {n}="{a}"' in " " + rows[0][1] for n, a in SET.items()) and
      sorted(re.findall(r'dest="(\w+)"', rows[0][2])) == sorted(TWELVE) and not any(n in rows[2][1] for n in OURS), (rows[0], rows[2][1][-200:]))
q.load(x)
w = view(q)
check("loaded again: the same", ours(0) == SAID and mine(0) == WANT and q.store(0).get(0xEB) == 700, (ours(0), mine(0)))

# ---- .clip, UNDO, COPY, PASTE, CLEAR
clip = q.clip_save(0)
r = q.clip_load(6, clip)
q.steps(6)
check("a .clip: all of it on another pad", r == 0 and ours(6) == SAID and mine(6) == WANT and b'grainscanglide="600"' in clip, (r, ours(6), mine(6)))
s.card.files.update({k.rsplit(b"\\", 1)[-1].decode().lower(): d for k, d in s.card.written.items() if b".undo" in k})     # (what the card has now)
s.call(q.sym["sl_undo"] | 1)
q.ended()
q.steps(60)
check("UNDO: that pad as it was", ours(6) == [None] * 7 and mine(6) == [], (ours(6), mine(6)))
q.screen(2)                                                    # (the Pads page: where these are)
q.msg(Q.COPY, 0, steps=2)
q.msg(Q.PASTE, 5, steps=8)
check("COPY and PASTE: all of it on the other pad, and its grains ours", ours(5) == SAID and mine(5) == WANT, (ours(5), mine(5)))
f = lambda n: q.r16(w.pf() + cvalue(f"offsetof(struct pf, gr.{n})", "padfx.h"))                                   # noqa: E731
size = lambda p: q.r32(w.A(p) + 0x590)                                                                          # noqa: E731
q.steps(8)
a = f("on"), [p for p in range(8) if size(p) >> 30 & 1]
check("...the engine too: pads 1, 2 and 6 are marked, no other", a == (0b100011, [0, 1, 5]), a)
q.msg(Q.CLR, 5, steps=30)
check("CLEAR: none left, the pad stock's", ours(5) == [None] * 7 and mine(5) == [] and f("on") == 0b11 and not size(5) >> 30, (ours(5), mine(5), hex(f("on"))))

# ---- the 13th slot by hand (FUN_08094a98, where every "..." assignment ends)
def put(p, name, k, src=5, amount=250):
    q.uc.mem_write(fwrig.SCRATCH + 0x3C0, struct.pack("<iHHhH", amount, src, ID[name], k, 0))
    s.call(0x08094A98, q.cell(p), fwrig.SCRATCH + 0x3C0)
    q.steps(3)


was = q.store(1), q.slots(1)
put(1, "grainpitchmode", 0)
check("a 13th by hand: not taken, the twelve and every setting as they were", (q.store(1), q.slots(1)) == was and len(was[1]) == 12, q.slots(1))
put(1, "grainsizeperc", 0, amount=777)
check("...one of the twelve set again: it is", (777, 5, 0x17C, 0) in q.slots(1) and len(q.slots(1)) == 12, q.slots(1))

# ---- the fullest pad
DIRS = {f"slicedir{k}": 0x5555 + k for k in range(8)}
DIR_IDS = [0x114, 0x160, 0x115, 0x16F, 0x17B, 0x111, 0x112, 0x113]
q.load(q.project({0: (2, {**DIRS, **MAIN}, [], 0)}))
w = view(q)
full = q.count(0)
q.msg(Q.SET, 0, Q.P_MODE, GRAN, steps=12)
for k, i in enumerate(OWN):
    s.call(q.sym["pf_ensure"] | 1, q.cell(0), i)
    q.msg(Q.SET, 0, i, SAID[k], steps=2)
check(f"a Slicer with eight Directions and Main+'s nine made Granular, ours turned: {full} -> {q.count(0)} settings of {q.cap(0)}, none dropped",
      full == 127 and q.count(0) == 134 <= q.cap(0) and ours(0) == SAID and [q.store(0).get(i) for i in Q.IDS] == list(MAIN.values()) and
      [q.store(0).get(i) for i in DIR_IDS] == list(DIRS.values()), (full, q.count(0), ours(0), q.ours(0)))
x = q.save()
q.load(x)
check("...saved and loaded: all of them", ours(0) == SAID and [q.store(0).get(i) for i in Q.IDS] == list(MAIN.values()) and [q.store(0).get(i) for i in DIR_IDS] == list(DIRS.values()),
      (q.count(0), ours(0)))

# ---- Pad Mode, away and back
q.load(q.project({0: (3, {**GP, "grainfreeze": 300}, [("grainscan", "lfo2", 0, 500)], 0)}))
q.screen(2)
w = view(q)
s.pad_msg(0x42, 0, 0, 60, 100)
q.steps(20)
gate = lambda: w.gate() & 0x1C                                 # (Main+'s own bit stays: padfxrig.py stubs what takes its `drop`)   # noqa: E731
a = gate(), size(0) >> 30
o = []
for m in (0, GRAN, 1, GRAN, 2, GRAN):
    q.msg(Q.SET, 0, Q.P_MODE, m, steps=30)
    s.pad_msg(0x42, 0, 0, 60, 100)
    q.steps(6)
    o.append((m, gate(), size(0) >> 30, q.store(0).get(0xA9), len(mine(0))))
check("Granular, in use: the gate open, its grains ours", a == (16, 1), a)
check("made a Sample, a Clip, a Slicer: stock's; Granular again: ours, as it was", all(x[1:] == ((16, 1) if x[0] == GRAN else (0, 0)) + (300, 1) for x in o), o)
q.w16(q.cell(0) + 0x14, 0)                                     # its slot off, its Freeze at 0
s.call(q.sym["pf_ensure"] | 1, q.cell(0), 0xA9)
q.msg(Q.SET, 0, 0xA9, 0, steps=200)
check("the last of it gone: the pad stock's again, the gate shut", (gate(), size(0) >> 30, f("on")) == (0, 0, 0) and q.r32(w.A(0) + 0x5A4) < 1 << 30, (gate(), hex(size(0)), f("on")))
n = cvalue("sizeof(struct gr)", "padfx.h"), cvalue("sizeof(struct pf)", "padfx.h")
check(f"struct gr is {n[0]:,} B of struct pf's {n[1]:,} (15,400 at most; the rest is other parts')", n[0] <= 15_400, n)
check("no crash, no wild read", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
