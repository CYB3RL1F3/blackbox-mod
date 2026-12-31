"""MOD SEQ and LIVE REC on a pad's Reverse (2.11: revmod.c, seqsrc.c, liverec_eng.c): whole firmware, noise at power-on, real
sequences, stock's REC button.
- MOD SEQ: a note played on the step of the value: the side is the step's from the note's first block, none starts over; a note held
  over the steps turns with them; a step at 0: the row;
- LIVE REC: the hand's taps on the row, recorded while a note is held, play back tap for tap, the note turning with them, loop after
  loop; saved with the project under Reverse's name and loaded again; the take taken off: the row."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

import revrig as V
import seqrig as S
from revrig import check, cvalue, done
from fwrig import APP, SCRATCH
from unicorn import UC_HOOK_CODE

REV, SETPAR, REC_BTN = 0x6C, 0x0809FA50, 0x080524CD


def view(u):
    """revrig's eyes on another rig's unit"""
    v = V.U.__new__(V.U)
    v.s, v.e, v.uc, v.sym = u.s, u.s.e, u.s.uc, u.s.e.sym
    return v


def on_pads(x, pads):
    """{pad: (settings, slots' lines)} into a project"""
    for p, (at, mods) in pads.items():
        m = re.search(rf'(<cell row="{p >> 2}" column="{p & 3}" layer="0" filename="[^"]*" type="sample">\n *<params )([^\n]*)(/>\n)', x)
        prm = m.group(2)
        for k, w in {**V.FLAT, **at}.items():
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{w}"', prm)
            prm += "" if n else f' {k}="{w}"'
        x = x.replace(m.group(0), m.group(1) + prm + m.group(3) + "".join(f'<modsource dest="{d}" src="{s}" slot="{k}" amount="{a}"/>\n' for d, s, k, a in mods))
    return x


# ---- MOD SEQ. A sequence for pads (1/16 at 120: a step is 46.9 blocks) taps pad 2 on every step, pad 3 on the first; sequence 2 is MOD
VALUES = [127, 0, 1, 90, 0, 0, 64, 0, 127, 127, 0, 5, 0, 0, 1, 0]
LOOP = {"loopmodes": 1, "samstart": 0, "samlen": 6000, "loopstart": 0, "loopend": 6000, "polymode": 0}
S.FILES.update({"h2.wav": V.wav(V.sine(6000)), "h3.wav": V.wav(V.sine(6000)), "h4.wav": V.wav(V.sine(6000))})
u = S.Unit()
SEQS = {(0, 0): [S.lay(events=[S.note(k, chan=0x102, vel=100) for k in range(16)] + [S.note(0, chan=0x103, ln=16)] + [S.note(k, chan=0x104) for k in range(16)])],
        (0, 1): [S.lay(dict(dispmode=3), events=[S.note(k, pitch=v) for k, v in enumerate(VALUES) if v])]}
SLOT = lambda a=1000: [("reverse", "seq2g0", 0, a)]
u.load(on_pads(S.project(u.base, SEQS, 120).decode("utf-8"), {2: (LOOP, SLOT()), 3: ({**LOOP, "samtrigtype": 1}, SLOT()), 4: ({**LOOP, "reverse": 1}, SLOT(-1000))}).encode())
v = view(u)
over = [0]
u.uc.hook_add(UC_HOOK_CODE, lambda *_: over.__setitem__(0, over[0] + 1), begin=v.sym["start_over"] & ~1, end=v.sym["start_over"] & ~1)
u.uc.ctl_flush_tb()
u.play([(0, 0), (0, 1)])
seen, held, had = {2: [], 4: []}, [], {}
for b in range(790):
    for p in (2, 4):
        w = v.voices(p)
        if w:
            n = max(w, key=lambda a: v.r32(a + 8))
            if had.get(p) != v.r32(n + 8):
                had[p] = v.r32(n + 8)
                seen[p].append("")
            seen[p][-1] += str(v.way(n))
    w = v.voices(3)
    if w:
        held.append(v.way(max(w, key=lambda a: v.r32(a + 8))))
    u.step(1)
want = ["1" if x else "0" for x in VALUES]
g = [x[:40] for x in seen[2][:16]]
check("MOD SEQ: sixteen notes on its steps: each on its step's side from its first block, all along the step, none started over",
      [x[0] for x in g] == want and all(len(set(x)) == 1 and len(x) == 40 for x in g) and not over[0], (g, over))
g4 = [x[:40] for x in seen[4][:16]]
check("...Amount -100 % on a row that is On: Off on a step with a value, the row on one at 0", [x[0] for x in g4] == [str(1 - int(x)) for x in want] and all(len(set(x)) == 1 for x in g4), g4)
runs = [a for a, b in zip(held[8:740], [None] + held[8:739]) if a != b]
check("...a note held over the steps turns with them", runs == [int(x) for x, y in zip(want, [None] + want) if x != y], (runs, want))

# ---- LIVE REC
import padfxrig as Q  # noqa: E402
ENGINE, LANE = 0x24037038, 128
q = Q.Unit()
s, e = q.s, q.e
s.card.files["g0.wav"] = V.wav(V.sine(96000))
e.stub(0x08069A94)                              # stock's transport stop: held off while the takes play
L2 = {"loopmodes": 1, "samstart": 40000, "samlen": 56000, "loopstart": 0, "loopend": 96000, "samtrigtype": 1}
q.load(q.project({0: (0, L2, [("reverse", "lv", 0, 1000)], 0)}).replace('globtempo="120"', 'globtempo="250"'))
v = view(q)
state = s.call(q.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF


def lanes():
    pool = q.r32(state)
    return [(q.r16(a + 14), q.r8(a + 16), q.r32(a + 20)) for a in range(pool + 32, pool + 32 + 16 * LANE, LANE) if q.r8(a + 9)] if pool else []


def rec():
    for down in (1, 0):
        assert s.call(REC_BTN, ENGINE, down, on="audio")[0], s.b.crashes


def run(n, taps={}):
    o = []
    for b in range(n):
        if b in taps:
            q.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, 0, 0))
            assert s.call(SETPAR, APP, SCRATCH + 0x800, REV, taps[b])[0], s.b.crashes
        q.steps(1)
        w = v.voices(0)
        o.append(v.way(w[0]) if w else None)
    return o


def start():
    q.steps(360)                                # (the rig's faked card change stops every note once, late after a load)
    q.uc.mem_write(ENGINE + 0x38, b"\x01")      # playing
    q.steps(4)
    if q.r8(ENGINE + 0x143):
        rec()
        q.steps(1)
    s.pad_msg(0x42, 0, 0, 60, 100)
    q.steps(4)


start()
check("a LIVE REC slot on Reverse: a lane, no take, the row", lanes() == [(REV, 0, 0)] and run(2) == [0, 0], (lanes(), run(1)))
TAPS = {6: 1, 20: 0, 50: 1, 58: 0, 90: 1, 110: 0}
rec()
took = run(130, TAPS)
rec()
flips = lambda o: [i for i in range(1, len(o)) if o[i] != o[i - 1]]
check("while it records: the note turns with the taps, a block after them at most", len(flips(took)) == 6 and all(0 <= a - b <= 1 for a, b in zip(flips(took), TAPS)), flips(took))
q.steps(1)
l = lanes()
play = run(390)
at = next((a for a in range(131) if all(play[a + i] == took[i] for i in range(1, 129))), None)
check("played back tap for tap, three times round", l == [(REV, 1, 130)] and at is not None and all(play[i] == play[i + 130] for i in range(260)), (l, at, flips(play)))
x = q.save()
name = re.findall(r'<modsource dest="reverse" src="(lv[\w-]+)" slot="0" amount="1000"/>', x)
q.uc.mem_write(ENGINE + 0x38, b"\0")
q.load(x)
v = view(q)
start()
again = run(390)
at = next((a for a in range(131) if all(again[a + i] == play[i] for i in range(130))), None)
check("saved under Reverse's name, loaded again: the same", len(name) == 1 and len(name[0]) > 20 and lanes() == [(REV, 1, 130)] and at is not None, (name, lanes(), at, flips(again)))
q.w16(q.cell(0) + 0x14, 0)                      # the slot taken off
q.steps(30)
check("taken off: the row", set(run(140)) == {0} and q.store(0)[REV] == 0 and not lanes(), (lanes(), q.store(0)[REV]))
check("no crash, no wild read", not any(k.b.crashes or k.b.wild for k in (u.s, s)), (u.s.b.crashes, s.b.crashes))
done()
