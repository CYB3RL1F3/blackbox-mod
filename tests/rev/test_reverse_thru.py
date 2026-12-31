"""A slice that follows another one without a note of its own, and an LFO on the Slicer's Direction that is in time with the slices
(2.11: revmod.c rv_side, ahead; stretch_dsp.c slip_read): whole firmware, noise at power-on, FZ + DN, the transport on, a file whose
every frame says where it is, against the LFO's own state and the waves worked out here on their own (revrig.py). The LFO's jump comes
one or two blocks after such a slice's first read.
- one note, Play Thru, 1/16 slices, Sync: the waves that jump, Random at three rates, LFO 3 as it comes, and waves that move, Amount +
  and -: a slice is on one side, the one its LFO has 4 blocks on, from its first frame, and never plays a frame of another slice; a wave
  that crosses its middle inside a slice turns it there;
- a sequence: MOD SEQ, Play Thru and a note a slice, and the LFOs the same two ways: each slice whole on its side;
- what the look ahead can't know (a Mod Wheel that comes 1 to 3 blocks after the slice's start), alone or beside an LFO on Retrig: the slice
  from its own end, not the one before it;
- a slot taken off, or its Amount set to 0, while a note is held on the side its LFO is going to: back to its row (Sample, Clip, Slicer)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import revrig as V
import seqrig as S
from revrig import *

LEN, CUTS, SLICE, HEARD = 6000, 8, 46, 6                     # frames; slices; whole blocks of one (46.9); the slices heard from one note
SL = {**CLIP, "cellmode": 2, "synctype": 1, "slicersync": 1, "beatcount": 0, "quantsize": 0, "playthru": 1, "slices": [k * LEN for k in range(CUTS)]}
SQUARE, SQRP, SAW, REVSAW, RANDOM = 6, 7, 0, 1, 8
Q8, Q4, Q16 = 10, 8, 12                                      # rates: 1/8, 1/4, 1/16
# wave, rate, offset, amount (a tenth of a percent), and the slices' sides where the wave only says one thing a slice
WAVES = [(SQUARE, Q8, 0, 1000, "10101010"), (SQUARE, Q4, 0, 1000, "11001100"), (SQUARE, Q8, 0, -1000, "01010101"), (SQRP, Q8, 0, 1000, "10101010"),
         (REVSAW, Q8, 0, 1000, "10101010"), (SAW, Q8, 0, 1000, "01010101"), (SAW, Q4, 0, -1000, "11001100"), (RANDOM, Q8, 0, 1000, ""),
         (RANDOM, Q16, 0, 1000, ""), (RANDOM, Q4, 0, -1000, ""), (10, Q8, 0, 500, "11111111"), (9, Q8, 0, 300, ""), (4, Q4, 250, 1000, "")]
LFO3 = {13: 1000, 14: -1000, 15: 1000}                       # as it comes: Random, 1/4, Retrig
P = {p: ("u.wav", {**SL, "lfo2wave": w, "lfo2rate": r, "lfo2trig": 1, "lfo2offset": o}, [("reverse", "lfo2", 0, a)]) for p, (w, r, o, a, _) in enumerate(WAVES)}
P.update({p: ("u.wav", SL, [("reverse", "lfo3", 0, a)]) for p, a in LFO3.items()})
u = Clips({"u.wav": UPWAV(LEN * CUTS), "s.wav": wav(sine(96000))}, P)
AMT = lambda p: LFO3[p] if p in LFO3 else WAVES[p][3]
at = Starts(u, lambda p: 3 if p in LFO3 else 2, AMT, lambda p: 0, lambda p: 1, 0)
u.play()
u.run(40)


def says(w, off, a, b, phase):
    return lfo_wave(w, (phase + off * 4294967) & 0xFFFFFFFF, a, b)


def heard(st, side):
    """one slice's reads against its side in each block: how many times looked at, how many wrong; the frames of another slice"""
    lo, x = st["pos0"], st["x"]
    turned = [i for i in range(1, len(side)) if side[i] != side[i - 1]]
    n = wrong = other = 0
    for i in range(0, min(len(x), SLICE * 128) - 8, 32):
        k = (st["t0"] % 128 + i) // 128
        if k >= len(side) or any(t <= k < t + 5 for t in turned):
            continue
        f = frames(x[i:i + 4])
        d = {b - a for a, b in zip(f, f[1:])} if None not in f else {0}
        n += 1
        wrong += d != {-1 if side[k] else 1}
        other += not turned and not all(a is not None and lo <= a < lo + LEN for a in f)
    return n, wrong, other, frames(x[:1])[0] == (lo + LEN - 1 if side[0] else lo)


def thru(warm):
    """a note a pad, all its slices -> [(pad, slice, ..)] that are not as they should be, slices looked at, sides changed to (On, Off)"""
    u.run(warm)
    look = {p: [] for p in range(16)}

    def see():
        for p in look:
            a = at.L(p)
            look[p].append((u.r32(a + 8), u.rf(a + 12), u.rf(a + 16)))
    n = 47 * HEARD + 2
    u.run(n, {0: lambda: [u.note(36, 100, p=p) for p in range(16)], **{b: see for b in range(1, n)}})
    see()                                                    # look[p][b]: what a read in block b sees
    bad, seen, to = [], 0, [0, 0]
    for p in range(16):
        w, off, amt = (RANDOM, 0, AMT(p)) if p in LFO3 else (WAVES[p][0], WAVES[p][2], AMT(p))
        x = np.array([float(says(w, off, a, b, ph)) * amt / 1000 for ph, a, b in look[p]])
        said, last = "", None
        for c in streams(u.got, p):
            b, k = c["t0"] // 128, c["pos0"] // LEN
            m = min(SLICE, n - b)
            if len(c["x"]) < 20 * 128 or m < 20:
                continue
            d = b + 4 if k else 2
            jumps = w in (SQUARE, SQRP, RANDOM) and abs(x[d]) <= SMALL     # (these go nowhere: at 0 they are at 0)
            side = [int(v > SMALL) for v in x[d:d + m]] if jumps else sides(x[d:], 0, m)
            side = ([side[0]] * (d - b) + side)[:m]
            o = heard(c, side)
            seen += 1
            said += str(side[0])
            if last is not None and side[0] != last:
                to[1 - side[0]] += 1
            last = side[0]
            if o[1] or o[2] or not o[3] or o[0] < 60:
                bad.append((p, k, b, o, "".join(map(str, side))))
        if p < len(WAVES) and WAVES[p][4] and said != WAVES[p][4][:HEARD]:
            bad.append((p, said, WAVES[p][4]))
        if len(said) != HEARD:
            bad.append((p, said))
    return bad, seen, to


g = [forked(thru, w) for w in (1, 61)]
check("Play Thru: each slice on the side its LFO has at its start, from its first frame, never a frame of another one", all(len(x) == 3 and not x[0] and x[1] == 16 * HEARD for x in g),
      [(len(x[0]), x[1:], x[0][:3]) for x in g])
check("(both ways, many times)", all(sum(x[2][i] for x in g) > 24 for i in (0, 1)), [x[2] for x in g])


def late():
    """Mod Wheel on the slots, 1 to 3 blocks after the slice that follows began; pads 3 to 5: with an LFO that starts again beside it, which has
    the slice's side wait until 4 blocks on"""
    both = {**SL, "lfo2wave": SQUARE, "lfo2rate": Q8, "lfo2trig": 1}
    u.load(u.project({p: ("u.wav", both if p > 2 else SL, [("reverse", "modwheel", 0, 1000)] + ([("reverse", "lfo2", 1, 5)] if p > 2 else [])) for p in range(6)}))
    u.run(60)
    o = []
    for after in (1, 2, 3):
        hand = lambda on: lambda: [u.wheel(p, on) for p in range(6)]
        u.run(94, {0: lambda: (hand(0)(), [u.note(36, 100, p=p) for p in range(6)]), 47 + after - 1: hand(1)})
        for p in range(6):
            c = [c for c in streams(u.got, p) if c["pos0"] == LEN and len(c["x"]) > 20 * 128][0]
            f = [frames(c["x"][i:i + 3]) for i in range(6 * 128, SLICE * 128 - 8, 64)]
            o.append(len(f) > 70 and all(b - a == -1 and LEN <= a < 2 * LEN for a, b, _ in f))
        u.run(20, {0: lambda: [u.note(36, 0, p=p, on=0) for p in range(6)]})
    return o


g = forked(late)
check("turned On as it has just begun, by what no look ahead knows: the slice itself from its end", g == [True] * 18, g)


def let_go():
    """Sine of 32 bars on LFO 2, + on even pads and - on odd ones, the row the other way: past a step from block 46 on. At block 8 the
    slot goes (pads 1 to 6), or its Amount to 0 (7 to 12): the sides before and after"""
    row = lambda p: p & 1
    kind = lambda p: p % 3                                   # Sample, Clip, Slicer (no row of its own)
    pads = {}
    for p in range(12):
        s = {"loopmodes": 1, "loopend": 96000, "samlen": 96000, "reverse": row(p)} if kind(p) == 0 else {**CLIP, "quantsize": 8, "cliprev": row(p)} if kind(p) == 1 else \
            {**SL, "playthru": 0, "slices": [0, LEN * 4]}
        pads[p] = ("s.wav" if kind(p) == 0 else "u.wav", {**s, "lfo2wave": 4, "lfo2rate": 0, "lfo2trig": 1}, [("reverse", "lfo2", 0, -500 if p & 1 else 500)])
    u.load(u.project(pads))
    u.gui = True
    u.run(60)

    def off():
        for p in range(12):
            a = APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30
            if p >= 6:
                u.w32(u.r32(a + 0x10), 0)
            else:
                u.uc.mem_write(a + 0x14, b"\0\0")
    way = {p: [] for p in range(12)}
    eyes = lambda: [way[p].append(u.way(u.voices(p)[0])) for p in range(12) if kind(p) == 0 and u.voices(p)]
    n = 42
    u.run(n, {**{b: eyes for b in range(1, n)}, 0: lambda: [u.note(36 if kind(p) == 2 else 60, 100, p=p) for p in range(12)], 8: lambda: (eyes(), off())})
    bad = []
    for p in range(12):
        if kind(p) == 0:
            a, b = set(way[p][2:8]), set(way[p][-6:])
        else:
            w = ways(streams(u.got, p))
            a, b = {s for t, s in w if 1 <= t // 128 < 8}, {s for t, s in w if t // 128 >= n - 6}
        if (a, b) != ({1 - (p & 1)}, {row(p) if kind(p) < 2 else 0}):
            bad.append((p, a, b))
    return bad


g = forked(let_go)
check("held on the side its LFO is going to, and the slot goes, or its Amount is set to 0: back to the row", g == [], g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))

# ---- a sequence at 120: its pads' notes, sequence 2 the MOD SEQ
VALUES = [0, 127, 0, 127, 127, 0, 0, 127] * 2
S.FILES.update({f"h{k}.wav": UPWAV(LEN * CUTS) for k in range(2, 7)})


def on_pads(x, pads):
    for p, (conf, mods) in pads.items():
        m = re.search(rf'(<cell row="{p >> 2}" column="{p & 3}" layer="0" filename="[^"]*" type="sample">\n *<params )([^\n]*)(/>\n)( *)(<slices[^\n]*)', x)
        prm = m.group(2)
        for k, w in {**V.FLAT, **conf}.items():
            if k != "slices":
                prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{w}"', prm)
                prm += "" if n else f' {k}="{w}"'
        x = x.replace(m.group(0), m.group(1) + prm + m.group(3) + "".join(f'<modsource dest="{d}" src="{s}" slot="{k}" amount="{a}"/>\n' for d, s, k, a in mods) +
                      "<slices>" + "".join(f'<slice pos="{k}"/>' for k in SL["slices"]) + "</slices>")
    return x


q = S.Unit()
EACH = lambda chan: [S.note(k, pitch=36 + k, chan=chan) for k in range(CUTS)]
ONE = lambda chan: [S.note(0, pitch=36, chan=chan, ln=16)]
SEQS = {(0, 0): [S.lay(events=ONE(0x102) + EACH(0x103) + ONE(0x104) + EACH(0x105) + ONE(0x106))],
        (0, 1): [S.lay(dict(dispmode=3), events=[S.note(k, pitch=v) for k, v in enumerate(VALUES) if v])]}
MOD, LF = [("reverse", "seq2g0", 0, 1000)], {"lfo2wave": SQUARE, "lfo2rate": Q8, "lfo2trig": 1}
NOTES = {**SL, "playthru": 0}
q.load(on_pads(S.project(q.base, SEQS, 120).decode("utf-8"), {2: (SL, MOD), 3: (NOTES, MOD), 4: ({**SL, **LF}, [("reverse", "lfo2", 0, 1000)]),
                                                              5: ({**NOTES, **LF}, [("reverse", "lfo2", 0, 1000)]), 6: ({**SL, **LF}, [("reverse", "lfo2", 0, -1000)])}).encode())
v = V.Clips.__new__(V.Clips)
v.s, v.e, v.uc, v.sym = q.s, q.s.e, q.s.e.uc, q.s.e.sym
v.tap()
q.play([(0, 0), (0, 1)])
for v.bk in range(1, 47 * CUTS):
    q.step(1)
STEPS = "".join(str(int(x > 0)) for x in VALUES[:CUTS])
g = {}
for p in (2, 3, 4, 5, 6):
    said = {}
    for c in streams(v.got, p):
        k = c["pos0"] // LEN
        if len(c["x"]) >= 40 * 128 and k not in said:
            o = [heard(c, [w] * 40) for w in (0, 1)]
            said[k] = "".join(str(w) for w in (0, 1) if o[w][0] > 140 and not o[w][1] and not o[w][2] and o[w][3]) or "?"
    g[p] = "".join(said.get(k, "-") for k in range(CUTS))
check("a sequence, MOD SEQ: each slice whole on its step's side, Play Thru and a note a slice", g[2] == g[3] == STEPS, (g[2], g[3], STEPS))
check("a sequence, LFO 2 Square 1/8: a note a slice, all On; Play Thru, every other one, + and -", (g[5], g[4], g[6]) == ("1" * CUTS, "10" * 4, "01" * 4), g)
check("no crash, no wild read there", not q.s.b.crashes and not q.s.b.wild, (q.s.b.crashes, q.s.b.wild[:3]))
done()
