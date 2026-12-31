"""MOD SEQ and LIVE REC on Texture's Grain Size and Scatter (2.12: txmod.c, seqsrc.c, liverec_eng.c): whole firmware, noise at power-on, real
sequences, stock's REC button.
- MOD SEQ: a clip held over the steps has each step's Scatter; a slice on each step its Grain Size, from its first grain on;
- LIVE REC: the hand's turns of Scatter, recorded while the clip plays, play back turn for turn, round after round; saved, loaded: the
  same take; the slot taken off: the knob."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import revrig as V
import seqrig as S
from fwrig import APP, SCRATCH
from spdrig import *

SIZE, SCAT, SETPAR, REC_BTN = 0x6F, 0x12C, 0x0809FA50, 0x080524CD


def view(u):
    """revrig's eyes on another rig's unit"""
    v = V.Clips.__new__(V.Clips)
    v.s, v.e, v.uc, v.sym = u.s, u.s.e, u.s.uc, u.s.e.sym
    return v


# ---- MOD SEQ (1/16 at 120: a step is 46.9 blocks, 6000 frames)
VALUES = [127, 0, 1, 90, 0, 0, 64, 0, 127, 127, 0, 5, 0, 0, 1, 0]
SLICER = {"cellmode": 2, "samtrigtype": 0, "loopmode": 0, "playthru": 0, "slicersync": 1, "quantsize": 7, "synctype": 5, "polymode": 0, "interpqual": 0, "stretch": 4, "clipsize": 10, "clipscat": 0, "beatcount": 2}
S.FILES.update({f"h{k}.wav": wav(sine(48000, F0, 0.4)) for k in (2, 3, 4)})
u = S.Unit()
SEQS = {(0, 0): [S.lay(events=[S.note(0, chan=0x102, ln=16)] + [S.note(k, chan=0x103) for k in range(16)])],
        (0, 1): [S.lay(dict(dispmode=3), events=[S.note(k, pitch=w) for k, w in enumerate(VALUES) if w])]}
x = S.project(u.base, SEQS, 120).decode("utf-8")
for p, at, mod, cuts in ((2, {**CLIP, "beatcount": 2, "stretch": 4, "clipsize": 10, "clipscat": 0}, "clipscat", ()), (3, SLICER, "clipsize", range(0, 48000, 6000))):
    m = re.search(rf'(<cell row="0" column="{p}" layer="0" filename="[^"]*" type="sample">\n *<params )([^\n]*)(/>\n)( *<slices/>)', x)
    prm = m.group(2)
    for k, w in {**FLAT, **at}.items():
        prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{w}"', prm)
        prm += "" if n else f' {k}="{w}"'
    x = x.replace(m.group(0), m.group(1) + prm + m.group(3) + f'<modsource dest="{mod}" src="seq2g0" slot="0" amount="1000"/>\n' +
                  ("<slices>" + "".join(f'<slice pos="{c}"/>' for c in cuts) + "</slices>" if cuts else m.group(4)))
u.load(x.encode())
v = view(u)
born = Grains(v, v.part)
u.play([(0, 0), (0, 1)])
clip, hits, turn, was = [], [], -1, 1 << 30
for b in range(760):
    u.step(1)
    if b % 47 == 30:
        clip.append(round((born(2) or (0, -1))[1] * 0.127))
    g = born(3)
    if g:
        if g[2] < was:                                       # a slice begins
            hits.append([])
        was = g[2]
        if 256 <= g[2] < 5400:                               # (its first grain is asked once more a block on: what came with the note)
            hits[-1].append(round((g[0] - 10) / 190 * 127))
at = next((k for k in range(16) if all(c == VALUES[(i + k) % 16] for i, c in enumerate(clip))), None)
check("MOD SEQ on Scatter: a clip held over sixteen steps has each one's", len(clip) == 16 and at is not None, (clip, VALUES))
hits = [set(h) for h in hits if h][:16]
at = next((k for k in range(16) if all(len(h) == 1 and abs(next(iter(h)) - VALUES[(i + k) % 16]) <= 1 for i, h in enumerate(hits))), None)
check("...on Grain Size: a slice on every step has its own from its first grain", len(hits) >= 15 and at is not None, (hits, VALUES))

# ---- LIVE REC
import padfxrig as Q  # noqa: E402
ENGINE, LANE = 0x24037038, 128
q = Q.Unit()
s, e = q.s, q.e
s.card.files["g0.wav"] = wav(sine(48000, F0, 0.4))
e.stub(0x08069A94)                                           # stock's transport stop: held off while the takes play
FREE = {**FLAT, **CLIP, "synctype": 6, "beatcount": 2, "samtrigtype": 1, "stretch": 4, "clipsize": 10, "clipscat": 0}
q.load(q.project({0: (0, FREE, [("clipscat", "lv", 0, 1000)], 0)}).replace('globtempo="120"', 'globtempo="250"'))
v = view(q)
born = Grains(v, v.part)


def rec():
    for down in (1, 0):
        assert s.call(REC_BTN, ENGINE, down, on="audio")[0], s.b.crashes


def run(n, taps={}):
    """what the newest grain was born with, block by block"""
    o = []
    for b in range(n):
        if b in taps:
            q.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, 0, 0))
            s.call(q.sym["pf_ensure"] | 1, APP + 0x1840, SCAT)
            assert s.call(SETPAR, APP, SCRATCH + 0x800, SCAT, taps[b])[0], s.b.crashes
        q.steps(1)
        o.append(born(0)[1])
    return o


def start():
    q.steps(360)                                             # (the rig's faked card change stops every note once, late after a load)
    q.uc.mem_write(ENGINE + 0x38, b"\x01")                   # playing
    q.steps(4)
    if q.r8(ENGINE + 0x143):
        rec()
        q.steps(1)
    s.pad_msg(0x42, 0, 0, 60, 100)
    q.steps(60)


def turns(o): return [(i, b) for i, (a, b) in enumerate(zip(o, o[1:])) if a != b]


TAPS = {6: 100, 20: 250, 50: 1000, 58: 400, 90: 700, 110: 50}
start()
rec()
took = run(130, TAPS)
rec()
q.steps(1)
play = run(390)
t, p = turns(took), turns(play)
ROUND = [*TAPS.values(), 0]                                  # (the hand was at 0 as the take began)
check("LIVE REC on Scatter: while it records the grains follow the hand, three blocks later at most", len(t) == 6 and all(b == y and 0 <= a + 1 - x <= 4 for (a, b), (x, y) in zip(t, TAPS.items())), (t, TAPS))
at = next((k for k in range(7) if [b for _, b in p[k:k + 14]] == ROUND * 2), None)
check("...played back turn for turn, three times round", len(p) >= 20 and at is not None and all(abs(b[0] - a[0] - 130) <= 4 and a[1] == b[1] for a, b in zip(p, p[7:])), (p, at))
x = q.save()
got = re.findall(r'<modsource dest="clipscat"[^>]*>', x)
q.uc.mem_write(ENGINE + 0x38, b"\0")
q.load(x)
v = view(q)
born = Grains(v, v.part)
start()
again = run(270)
check("...saved, loaded again: the same take", len(got) == 1 and {b for _, b in turns(again)} == set(ROUND) and len(turns(again)) >= 13 and all(abs(b[0] - a[0] - 130) <= 4 and a[1] == b[1] for a, b in zip(turns(again), turns(again)[7:])), (got, turns(again)))
q.w16(q.cell(0) + 0x14, 0)                                   # the slot taken off
q.steps(30)
knob = q.store(0).get(SCAT, 200)
check("...taken off: the knob", set(run(140)) == {knob}, knob)
check("no crash, no wild read", not any(k.b.crashes or k.b.wild for k in (u.s, s)), (u.s.b.crashes, s.b.crashes, s.b.wild[:3]))
done()
