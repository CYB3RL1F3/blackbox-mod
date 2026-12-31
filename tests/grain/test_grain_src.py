"""Every source of a pad's list on a Granular pad's grain settings (2.12, grain.c). Whole firmware, noise at power-on.
1. VEL KEY ENV LFO LFO2 LFO3 MODW PTCH, EXP1 .. LINR (another pad's too), MAC1 .. MAC4, two slots a pad (Scan, and SCALE, a list): each
   moves what the engine reads, by its law; MVOL, MPAN and a CC move the knob itself, as on any other setting.
2. A MACRO turned while a note sounds: heard at once, and again at rest; the gate stays open only for the grains.
3. MOD SEQ: sixteen steps, each read as it plays.
4. LIVE REC on Scan: a hand's turns recorded over a held note, played round and round as taken, saved, loaded, played."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct

import padfxrig as Q
import seqrig as S
from grainrig import *
from fwrig import APP, SCRATCH

SRC = ["velocity", "key", "env1", "lfo1", "lfo2", "lfo3", "modwheel", "pitchbend", "midivol", "midipan", ("cc", 4, 20), "mod5", "mod6", "mod7", "mod8", "mod1p6"]
L = dict(lfowave=6, lforate=900, lfoamount=1000, lfo2wave=6, lfo2rate=12, lfo3wave=6, lfo3rate=12, midimode=5, envattack=0, envsus=1000)
MACS = (250, 500, 750, 1000)
v = V({"n.wav": wav(noise(96000, 5))})


def sources(u):
    for d in ((0xB4, 1, 100), (0xE4, 0, 96), (0xB4, 7, 80), (0xB4, 10, 90), (0xB4, 20, 64)):
        u.midi(*d)
        u.steps(4)
    for p in range(16):
        u.post(ON, p, 72, 120)                               # (stock's VEL is 0 up to velocity 100, its KEY at note 60)
    seen = [set() for _ in range(16)]
    for b in range(120):
        u.steps(1)
        if b % 6 == 0:
            for p in range(16):
                seen[p].add((u.heard(p, "grainscan"), u.heard(p, "grainpitchmode")))
    st = lambda p, i: u.s.call(0x08093E9C, STORE + (p >> 2) * 0xF0 + (p & 3) * 0x30, i)[1]                          # noqa: E731
    return [(sorted(seen[p], key=str), st(p, 0xAA), st(p, 0x5A)) for p in range(16)], u.gate()


def life(cells, macs, fn):
    v.start(cells, macs)
    return fn(v)


g = forked(life, [("n.wav", {**GP, **L}, [("grainscan", s, 0, 800), ("grainpitchmode", s, 1, 1000)]) for s in SRC], MACS, sources)
assert g[0] != "CRASH", g
g, gate = g
got = dict(zip(map(str, SRC), g))
MOVES = ("velocity", "key", "env1", "lfo1", "lfo2", "lfo3", "modwheel", "pitchbend")
for s in MOVES:
    x, a, b = got[s]
    check(f"{s}: moves Scan and SCALE, not their knobs", a == b == 0 and any(p and q for p, q in x), got[s])
for k, s in enumerate(("mod5", "mod6", "mod7", "mod8")):
    x, a, b = got[s]
    check(f"MAC{k + 1} at {MACS[k] / 10:g} %: Scan at {MACS[k] * 0.08:g} %, SCALE at that share of the list, the knobs where they were",
          a == b == 0 and len(x) == 1 and abs(x[0][0] - 0.8 * MACS[k]) <= 1 and x[0][1] in (int(7 * MACS[k] / 1000 + 0.5), int(7 * MACS[k] / 1000), 7 * MACS[k] // 1000 + 1), got[s])
check("another pad's envelope (EXP1 of pad 6): heard", got["mod1p6"][0] and got["mod1p6"][1:] == (0, 0), got["mod1p6"])
for s in ("midivol", "midipan", str(("cc", 4, 20))):
    x, a, b = got[s]
    check(f"{s}: turns the two knobs themselves", a > 0 and b > 0 and x[-1][0] in (None, a), got[s])
check("the gate: the grains', and theirs only", gate & 16 and not gate & 8, gate)


# ---- 2. a macro while it sounds
def macro(u):
    m = u.sym["mac_set"] | 1
    u.post(ON, 0, 60, 100)
    u.steps(20)
    a, o = u.heard(0, "grainscan"), []
    assert u.s.call(m, 0, 1000)[0]
    for _ in range(60):
        u.steps(1)
        o.append((u.heard(0, "grainscan"), u.gate()))
    return a, o


a, o = forked(life, [("n.wav", GP, [("grainscan", "mod5", 0, 1000)])], (0, 0, 0, 0), macro)
x = [s for s, _ in o]
check("MAC1 turned from 0 to 100 % under a note: Scan follows, one way, all the way, within 60 frames", a == 0 and x == sorted(x) and x[-1] >= 999 and x[0] < x[1] < 400 and max(np.diff(x)) < 300, (a, x[:12], x[-1]))
check("...at rest again, the gate is the grains' alone", o[-1][1] == 16, [hex(g) for _, g in o][-3:])

# ---- 3. a MOD SEQ
VALUES = [127, 0, 1, 90, 0, 0, 64, 0, 127, 127, 0, 5, 0, 0, 1, 0]
S.FILES.update({f"h{k}.wav": wav(sine(60000)) for k in (2, 3, 4)})
u = S.Unit()
SEQS = {(0, 0): [S.lay(events=[S.note(0, chan=0x102, ln=16)])], (0, 1): [S.lay(dict(dispmode=3), events=[S.note(k, pitch=w) for k, w in enumerate(VALUES) if w])]}
x = S.project(u.base, SEQS, 120).decode("utf-8")
m = re.search(r'(<cell row="0" column="2" layer="0" filename="[^"]*" type="sample">\n *<params )([^\n]*)(/>\n)', x)
prm = m.group(2)
for k, w in {**FLAT, **GP}.items():
    prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{w}"', prm)
    prm += "" if n else f' {k}="{w}"'
x = x.replace(m.group(0), m.group(1) + prm + m.group(3) + '<modsource dest="grainscan" src="seq2g0" slot="0" amount="1000"/>\n')
u.load(x.encode())
w = view(u)
u.play([(0, 0), (0, 1)])
o = []
for b in range(790):
    u.step(1)
    if b % 47 == 24:
        o.append(w.heard(2, "grainscan"))
o = [round(y * 0.127) if y is not None else None for y in o]
at = next((k for k in range(16) if all(o[i] == VALUES[(i + k) % 16] for i in range(len(o)))), None)
check("MOD SEQ on Scan: its sixteen steps", len(o) >= 16 and at is not None, (o, VALUES))

# ---- 4. LIVE REC
PAR, SETPAR, REC_BTN, ENGINE, LANE = 0xAA, 0x0809FA50, 0x080524CD, 0x24037038, 128
q = Q.Unit()
s, e = q.s, q.e
s.card.files["g0.wav"] = wav(sine(96000))
e.stub(0x08069A94)
q.load(q.project({0: (0, {**GP, "samtrigtype": 1, "samlen": 96000}, [("grainscan", "lv", 0, 1000)], 0)}).replace('globtempo="120"', 'globtempo="250"'))
w = view(q)


def rec():
    for d in (1, 0):
        assert s.call(REC_BTN, ENGINE, d, on="audio")[0], s.b.crashes


def run(n, taps={}):
    o = []
    for b in range(n):
        if b in taps:
            q.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, 0, 0))
            s.call(q.sym["pf_ensure"] | 1, STORE, PAR)
            assert s.call(SETPAR, APP, SCRATCH + 0x800, PAR, taps[b])[0], s.b.crashes
        q.steps(1)
        o.append(w.heard(0, "grainscan"))
    return o


def start():
    q.steps(360)
    q.uc.mem_write(ENGINE + 0x38, b"\x01")
    q.steps(4)
    if q.r8(ENGINE + 0x143):
        rec()
        q.steps(1)
    s.pad_msg(0x42, 0, 0, 60, 100)
    q.steps(4)


start()
rec()
took = run(130, {6: 100, 20: 250, 50: 1000, 58: 400, 90: 700, 110: 50})
rec()
q.steps(1)
play = run(390)
at = next((a for a in range(131) if sum(play[a + i] == took[i] for i in range(1, 129)) > 126), None)
check("LIVE REC on Scan: the turns, played round as they were taken, three times", at is not None and len(set(took)) > 5 and all(play[i] == play[i + 130] for i in range(260)), (at, sorted(set(map(str, took)))))
x = q.save()
check("...saved", 'dest="grainscan"' in x, re.findall(r'<modsource dest="grain[^>]*>', x))
q.uc.mem_write(ENGINE + 0x38, b"\0")
q.load(x)
w = view(q)
start()
again = run(390)
check("...loaded again: the same take", any(all(again[a + i] == play[i] for i in range(130)) for a in range(131)), (play[:20], again[:20]))
check("no crash, no wild read", not s.b.crashes and not s.b.wild and not u.s.b.crashes, (s.b.crashes, s.b.wild[:3]))
done()
