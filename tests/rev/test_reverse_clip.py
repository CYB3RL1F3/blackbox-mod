"""Reverse on a Clip pad (2.11: stretch_dsp.c slip_read, revmod.c rv_side): whole firmware, noise at power-on, FZ + DN, the
transport on, stock's own reader (the others: test_reverse_clip_model.py; its slots: test_reverse_clip_src.py).
- what sounds, frame for frame: turned, the file goes back from where it was, round the clip's first frame on from its last; turned
  again, or back, the clip where it would be, stock's bytes; slices, Loop Off, Start / Length, stereo;
- a note that starts On: from the clip's last frame down;
- no step at a turn, at the clip's start passed backwards, at the way back; its Start and Length moved while it plays backwards;
- the row alone, and by hand while it plays; two notes, each its own; a clip armed by Launch Quant starts as it is by then;
- a Clip that was a Sample with Reverse On: forwards, as before."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 24000                                                    # a beat at 120
rng = np.random.default_rng(3)
FL, FR = [(np.round(rng.uniform(-0.5, 0.5, 2 * N) * 32767)) / 32768 for _ in range(2)]
stereo = wav(FL)[:44] + np.stack([FL * 32768, FR * 32768], 1).round().astype("<i2").tobytes()
LR = np.stack([sine(N, 220.3), sine(N, 330.7, .9)], 1)       # a sine on the left, another on the right: neither is the other
two_sines = wav(LR[:, 0])[:44] + (LR * 32767).round().astype("<i2").tobytes()
W, H = [("reverse", "modwheel", 0, 1000)], {**CLIP, "gaindb": -18000}
u = Clips({"n.wav": wav(FL[:N]), "2.wav": stereo, "s.wav": two_sines, "u.wav": UPWAV(N)}, {
    0: ("n.wav", H, W), 1: ("2.wav", {**H, "selstart": 9000, "selend": 33000, "selbeats": 1}, W), 2: ("2.wav", {**H, "loopmode": 0}, W), 3: ("s.wav", H, W),
    4: ("n.wav", H, [("reverse", "key", 0, 1000)]), 5: ("n.wav", {**H, "cliprev": 1}, []), 6: ("n.wav", {**H, "reverse": 1}, []), 7: ("n.wav", {**H, "quantsize": 4}, W),
    8: ("u.wav", {**H, "synctype": 6, "cliprev": 1}, [])})
u.play()
u.run(24)
wh = lambda p, v: lambda: u.wheel(p, v)


def content(p, turns, n, *file, **kw):
    if turns[0][1]:
        u.wheel(p, 1)
        u.steps(3)
    st = u.go(p, n, {b: wh(p, w) for b, w in turns[1:]})
    return like(st, turns, *file, **kw), len(st)


T = [(0, 0), (45, 1), (140, 0), (160, 1), (163, 0), (200, 1), (430, 0)]
g = {"slices": forked(content, 0, T, 480, FL), "Start / Length, stereo": forked(lambda: content(1, T, 480, FL, FR, S=9000, E=33000)),
     "Loop Off, 2 beats": forked(lambda: content(2, T[:4], 300, FL, FR, E=2 * N)), "started On": forked(content, 0, [(0, 1), (300, 0), (330, 1)], 400, FL)}
print("   ", g)
check("what sounds: the file's own frames back from where it turned, round the clip's start, and the clip where it would be again",
      all(len(x) == 2 and x[0][0] == 0 and x[0][1] > 20000 for x in g.values()), g)


def steps(turns, n=460, edit=None):
    at = {b: wh(3, w) for b, w in turns}
    if edit:                                                 # Start and Length by hand, as stock posts them to the engine
        at[90] = lambda: (u.w32(u.part(3) + 0x238, edit[0]), u.w32(u.part(3) + 0x23C, edit[1]))
    st = [(s, max(2, int(np.searchsorted(s["v"], N - 2)))) for s in u.go(3, n, at)]
    return [max(step(s[c][:k]) for s, k in st) / step(LR[:, i]) for i, c in enumerate("xr")]


g = [forked(steps, t) for t in ([(45, 1), (140, 0)], [(33, 1), (57, 0), (58, 1), (59, 0), (90, 1)])]
check("a sine on each side: no step on either at a turn, at the clip's start passed backwards, at the way back", all(len(v) == 2 and max(v) < 1.35 for v in g), g)
g = [forked(steps, [(45, 1)], 200, e) for e in ((0, 22000), (2000, N), (16000, N))]
check("...nor when the clip's Start or end is moved while it plays backwards, what sounds in it or outside", all(len(v) == 2 and max(v) < 1.6 for v in g), g)


def inside(S, E):
    """the clip's bounds moved while it plays backwards (block 60): what it reads from 4 blocks later on is in them, and goes round in them.
    (Before its loop comes round, block 187 and more: stock takes the pad's own bounds again there)"""
    st = u.go(8, 180, {60: lambda: (u.w32(u.part(8) + 0x238, S), u.w32(u.part(8) + 0x23C, E))})
    at = [frames(s["x"][i:i + 8]) for s in st for i in range(max(0, 64 * 128 - s["t0"]), len(s["x"]) - 8, 32)]
    at = [f[0] for f in at if None not in f and {b - a for a, b in zip(f, f[1:])} == {-1}]      # (what is mixed, at the way round, is no frame)
    return sum(not S <= f < E for f in at), len(at), min(at), max(at)


g = {w: forked(inside, *w) for w in ((8000, 20000), (6000, N), (21000, N))}
check("...what it reads then is the new clip, all of it", all(len(x) == 4 and x[0] == 0 and x[1] > 300 and x[2] < S + 300 and x[3] > E - 300 for (S, E), x in g.items()), g)


def row():
    """by hand: the row Off, and On again, while it plays, on a pad without a slot"""
    a = like(u.go(5, 300, {100: lambda: u.set(5, CREV, 0)}), [(0, 1), (100, 0)], FL)
    u.note(60, 0, p=5, on=0)
    u.gui = True                                             # (nothing is with the pad any more: the next frame's look finds the row)
    u.steps(380)                                             # (the rig's faked card change stops every note once, late after a load)
    st = u.go(5, 300, {100: lambda: u.set(5, CREV, 1)})
    return a, min(like(st, [(0, 0), (100 + k, 1)], FL) for k in range(5))


g = forked(row)
check("the row alone, no slot: On from the clip's last frame down; by hand while it plays: Off the clip where it would be, On back from there",
      len(g) == 2 and all(x[0] == 0 and x[1] > 20000 for x in g), g)


def two():
    st = u.go(4, 200, {100: lambda: u.note(72, 100, p=4)})   # (an octave up: two frames a sample)
    a, b = [s for s in st if s["v"][1] - s["v"][0] == 1], [s for s in st if s["v"][1] - s["v"][0] == 2]
    return like(a, [(0, 0)], FL), max(s["t0"] + len(s["x"]) for s in a) // 128, float(b[0]["x"][0]) in FL[N - 2:N], b[0]["t0"] // 128


g = forked(two)
check("KEY: a second note as the first still fades: the first forwards, the second backwards", len(g) == 4 and g[0][0] == 0 and g[0][1] > 12000 and g[2] and g[1] >= g[3] >= 100, g)


def armed(on):
    if on:
        u.wheel(7, 1)
        u.steps(3)
    st = u.go(7, 420, {30: wh(7, 1 - on)})
    return st[0]["t0"] // 128, starts(st, FL)


g = forked(armed, 0), forked(armed, 1)
check("armed by Launch Quant, turned before it begins: it starts the way it is by then", all(len(x) == 2 and x[0] > 30 for x in g) and [x[1] for x in g] == ["R", "F"], g)
g = forked(lambda: starts(u.go(6, 80), FL)), u.s.call(0x08093E9C, APP + 0x1840 + 0xF0 + 2 * 0x30, REV)[1]
check("a Clip that was a Sample with Reverse On: forwards, as before", g == ("F", 1), g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
