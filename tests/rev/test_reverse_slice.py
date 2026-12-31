"""A Slicer pad's slots on its Direction row (2.11: they are Reverse's; revmod.c rv_side, stretch_dsp.c slip_read): whole
firmware, noise at power-on, FZ + DN, the transport on, a WAV whose every frame says where it is: what the reader gives is the slice
forwards or backwards, frame for frame.
- On at a slice's start: Reversed, frame for frame what the Direction Reversed plays; Off: the slice's own Direction. VEL, ENV, LFO 1,
  EXP1 on its own pad (each right from the note's first frame), a MIDI CC, LFO 3 Random, the row untouched;
- turned inside a slice: back from the frame it was at, and forwards again where the slice would be; PlayThru: a slice that starts On
  is Reversed whole; past the file's first frame: silence;
- the slots taken off: the slices' own Direction again; a Slicer pad with no slot, beside them: not one instruction for it."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

LEN, CUTS = 6000, 32
f = np.arange(LEN * CUTS)
ramp = ((f * 7) % 60001 - 30000) / 32768.0                   # (each frame its own number, for 60001 frames)
SL = {"cellmode": 2, "samtrigtype": 0, "loopmode": 0, "playthru": 0, "slicersync": 0, "quantsize": 0, "synctype": 0, "polymode": 0,
      "interpqual": 0, "slices": [k * LEN for k in range(CUTS)], "slicedir0": 1 << 8}                                  # slice 4 (from 0): its own Direction is Reversed
R = lambda src, a=1000, sl=0: ("reverse", src, sl, a)
P = {0: ("r.wav", SL, [R("velocity")]), 1: ("r.wav", SL, [R("env1")]), 2: ("r.wav", {**SL, "lfowave": 0, "lforate": 700, "lfoamount": 1000}, [R("lfo1")]),
     3: ("r.wav", SL, [R("mod4p4")]), 4: ("r.wav", {**SL, "midimode": 5}, [R(("cc", 4, 20))]), 5: ("r.wav", {**SL, "playthru": 1}, [R("modwheel")]),
     6: ("r.wav", SL, [R("lfo3")]), 7: ("r.wav", {**SL, "playthru": 1}, []), 8: ("r.wav", {**SL, "lfowave": 1, "lforate": 700, "lfoamount": 1000}, [R("lfo1")]),
     9: ("r.wav", {**SL, "playthru": 1, "slicedir0": 1}, [])}
u = Clips({"r.wav": wav(np.round(ramp * 32768) / 32767)}, P)
u.play()


def says(s):
    """a slice's reads: the runs of what it reads, [slice, way, first frame, frames], by the file's own numbers. ways: F forwards and
    R backwards from the slice's own end, f and r from elsewhere, - silence, ? a fade"""
    n, k, o = s["pos0"] // LEN, 0, []
    v = s["v"].astype(int)
    for x, w in zip(s["x"], v):
        i = round(float(x) * 32768)
        c = "-" if x == 0 else "F" if abs(ramp[w % len(ramp)] * 32768 - i) < .5 else "R" if abs(ramp[(2 * n + 1) * LEN - 1 - w] * 32768 - i) < .5 else "?"
        if not o or o[-1][0] != c:
            o.append([c, 0])
        o[-1][1] += 1
    return n, o


def play(p, notes, n, at={}):
    """notes {block: (slice, velocity)} on pad p: what it played, [(slice, letters)], without what is past the slice's end or fades out
    as the next one begins"""
    ev = {b: (lambda b: lambda: (at.get(b, lambda: 0)(), b in notes and u.note(FIRST + notes[b][0], notes[b][1], p=p)))(b) for b in {*notes, *at}}
    u.run(n, ev)
    st, o = streams(u.got, p), []
    for s in st:
        cut = min([t["t0"] for t in st if t["t0"] > s["t0"]] + [1 << 30]) - s["t0"]
        cut = min(cut, LEN)
        o.append((s["pos0"] // LEN, "".join(c for c, k in says({**s, "x": s["x"][:cut], "v": s["v"][:cut]})[1] if k > 2)))
    return o


FIRST = 36
N = {0: (2, 100), 12: (2, 127), 24: (4, 127), 36: (4, 30), 48: (2, 40), 60: (7, 101)}
g = forked(play, 0, N, 72)
check("VEL: a slice hit harder than 100 is Reversed, from its first frame; else its own: the one that is Reversed stays so",
      g == [(2, "F"), (2, "R"), (4, "R"), (4, "R"), (2, "F"), (7, "R")], g)
T = {k * 8: (k + 1, 100) for k in range(6)}
g = {p: forked(play, p, T, 48) for p in (1, 2, 3, 8, 7)}
want = lambda c: [(k, c if k != 4 else "R") for k in range(1, 7)]
check("ENV, LFO 1 (from its top), EXP1 on its own pad: every slice Reversed from its first frame; LFO 1 from its bottom, no slot: its own",
      [g[p] for p in (1, 2, 3, 8, 7)] == [want("R")] * 3 + [want("F")] * 2, g)
cc = lambda v: lambda: u.midi(0xB4, 20, v)
row = lambda p: u.s.call(0x08093E9C, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, REV)[1]
g = forked(lambda: (play(4, {8: (1, 90), 24: (2, 90), 40: (3, 90)}, 56, {2: cc(1), 24: cc(0), 40: cc(127)}), row(4)))
check("a CC: 1 and more Reversed, 0 the slice's own; no row is moved", g == ([(1, "R"), (2, "F"), (3, "R")], 0), g)

# ---- PlayThru, and inside a slice (one is 46.9 blocks)
whole = lambda p, on: (u.wheel(p, on), play(p, {0: (0, 100)}, 190))[1]
g = forked(whole, 5, 1), forked(whole, 5, 0), forked(whole, 9, 0)
check("PlayThru, On: every slice Reversed whole; Off: its own (the fifth is Reversed)", g[0] == [(k, "R") for k in range(5)] and g[1] == [(k, "F") for k in range(4)] + [(4, "R")] and
      g[2][:2] == [(0, "R"), (1, "F")], g)


def bytes_of(p, on):
    u.wheel(p, on)
    u.go(p, 40, note=FIRST)
    return [(g[0], g[3], g[4], g[7].tobytes().hex()) for g in u.got if g[1] == p]


a, b = forked(bytes_of, 5, 1), forked(bytes_of, 9, 0)
check("On from a slice's start: the very bytes of the Direction Reversed", len(a) > 30 and a == b, (len(a), sum(x != y for x, y in zip(a, b))))


def inside(sl, on, off):
    """turned in slice sl at block `on`, back at `off`: the frames read"""
    st = u.go(5, 46, {on: lambda: u.wheel(5, 1), off: lambda: u.wheel(5, 0)}, note=FIRST + sl)[0]
    x, v = np.round(st["x"] * 32768).astype(int), st["v"].astype(int)
    a, c = on * 128 - st["t0"], off * 128 - st["t0"]
    ref = np.round(ramp * 32768).astype(int)
    b = v[a + 256:c]
    o = 2 * v[a] - 1 - b                                     # back from where it was
    want = np.where(o >= 0, ref[np.maximum(o, 0)], 0)
    d = np.abs(np.diff(st["x"]))
    return bool((x[:a] == ref[v[:a]]).all()), int((x[a + 256:c] != want).sum()), int((o < 0).sum()), bool((x[c + 256:] == ref[v[c + 256:]]).all()), len(x) - c


g = forked(inside, 3, 14, 30), forked(inside, 0, 14, 40)
check("turned inside a slice: back from the frame it was at, also into the slice before; forwards again where the slice would be; before the file's first frame: silence",
      all(len(x) == 5 and x[0] and x[1] == 0 and x[3] and x[4] > 600 for x in g) and g[0][2] == 0 and g[1][2] > 1000, g)
g = forked(play, 6, {k * 12: (k % 7, 100) for k in range(28)}, 340)[7:]                       # (seven from the card first)
check("LFO 3 Random, Retrig: each slice by its note's own draw, both ways, none turned in it", len(g) == 21 and {c for k, c in g if k != 4} == {"F", "R"} and
      {c for k, c in g if k == 4} == {"R"}, g)


def off():
    a = (u.wheel(5, 1), play(5, {8: (1, 100)}, 20))[1]
    u.uc.mem_write(APP + 0x1840 + 0xF0 + 0x30 + 0x14, b"\0\0")
    u.steps(4)
    return a, play(5, {0: (1, 100)}, 12)[-1:]                 # (the last one still fades)


g = forked(off)
check("the slots taken off: the slice's own Direction", g == ([(1, "R")], [(1, "F")]), g)
check("the reader's gate: a bit for the pads with slots, no other", u.slip() == 0b101111111, hex(u.slip()))

check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
