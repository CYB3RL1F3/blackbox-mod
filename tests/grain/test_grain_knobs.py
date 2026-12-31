"""What Freeze, Scan and Gran+'s five do to a Granular pad's grains, that nothing of it clicks, and its cost (2.12, grain.c). Whole
firmware, noise at power-on; the grains themselves are looked at, block by block.
1. WHAT EACH DOES: Freeze slows the playhead by its share and stops it; Scan reads Start + its share of Length, wrapped; Pitch Rnd keeps to
   its range and Scale to its notes; Level Rnd only takes away; Spacing Rnd only starts later, as many grains; Glide reaches a new Scan by
   its law.
2. NO CLICK: into use and out of it in a note, knobs and squares of LFO 2 that jump: no step in the sound over what the same pad gives untouched.
3. THE COST: of a slot, of four, of all twelve; the deepest stack.
4. DENSITY AND SIZE TURNED FAST, several messages in one audio block, a grain that waits or none: as the last of them alone, to the bit; no
   grain that waits is lost, each new one reads where the playhead is, and the note's first never stops.
5. A SLOT OFF DENSITY AND BACK, its source at rest: as many grains as before."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from grainrig import *

v = V({"n.wav": wav(noise(48000 * 4, 5)), "s.wav": wav(sine(480000, 200.0, 0.5)), "r.wav": wav(np.linspace(-.9, .9, 480000))})


# ---- 1. what each does
def births(u, ps, blocks, turns={}):
    """a note's playhead each block, and each grain born: (its first frame, place, left gain, right gain, rate)"""
    p, = ps
    u.post(ON, p, 60, 100)
    head, out = [], []
    for b in range(blocks):
        for name, x in turns.get(b, ()):
            u.hand(p, name, x)
        u.block()
        if b % 4 == 0 or b in turns:
            u.gui()
        vs = u.voices(p)
        if not vs:
            break
        head.append(u.pos(vs[0]))
        a = u.r32(vs[0] + 0x13C)
        for k, (on, pos, gl, gr, rate, wait, left, size) in enumerate(u.grains(p)):
            done_ = u.i32(a + 0x40 * k + 0x30)
            if on and not wait and 0 < done_ <= 128 and left:
                out.append((b * 128 + 128 - done_, pos, gl, gr, rate))
    return head, out


R = lambda o, s=(), nb=200, t={}: ([("r.wav", {**GP, **o}, list(s))], births, nb, t)       # noqa: E731
Z = dict(grainfreeze=1000, samstart=48000, samlen=200000, grainsizeperc=60, graindensity=700)
NOTES = {1: range(12), 2: (0,), 3: (0, 7), 4: (0, 2, 4, 5, 7, 9, 11), 5: (0, 2, 3, 5, 7, 8, 10), 6: (0, 3, 5, 7, 10), 7: (0,)}      # of the octave: Free has none
jobs = [R(dict(grainfreeze=x)) for x in (0, 1, 500, 1000)] + [R({**Z, "grainscan": x}) for x in (1, 250, 600, 1000)] + \
       [R({**Z, "grainpitchrnd": 1000, "grainpitchmode": m}, nb=160) for m in range(8)] + [R({**Z, "grainpitchrnd": 500})] + \
       [R({**Z, "grainlevelrnd": x}, nb=200) for x in (1000, 300)] + [R({**Z, "grainspacernd": x}, nb=400) for x in (0, 1000)] + \
       [R({**Z, "grainscanglide": 500}, nb=400, t={100: [("grainscan", 800)]})]
g = v.each(jobs)
go = [(h[-1] - h[50]) / (len(h) - 51) / 128 for h, _ in g[:4]]
check("Freeze 0, 0.1, 50, 100 %: the playhead at 1, 0.999, 0.5 of its speed, and still", all(abs(a - b) < 0.0011 for a, b in zip(go, (1, 0.999, 0.5, 0))) and go[3] == 0, go)
at = [sorted({(p - 48000) / 200000 for _, p, *_ in b[8:]}) for _, b in g[4:8]]
check("Scan 0.1, 25, 60, 100 % over Start .. Length: every grain reads there (100 %: round to Start)",
      all(x and all(abs(y - w) < 0.0012 for y in x) for x, w in zip(at, (0.001, 0.25, 0.6, 0.0))), [(x[0], x[-1]) if x else 0 for x in at])
for m in range(8):
    st = [12 * float(np.log2(b[4])) for b in g[8 + m][1][8:]]
    ok = len(st) >= 20 and max(abs(x) for x in st) <= 12.01 and max(st) > 5 and (min(st) >= -0.01 if m == 7 else min(st) < -5)
    ok = ok and (len({round(x, 1) for x in st}) > 15 if m == 0 else all(abs(x - round(x)) < 0.02 for x in st) and {round(x) % 12 for x in st} <= set(NOTES[m]))
    check(f"Pitch Rnd 100 %, scale {m}: {len(st)} grains within an octave, on its notes", ok, sorted({round(x, 2) for x in st})[:30])
st = [12 * float(np.log2(b[4])) for b in g[16][1][8:]]
check("Pitch Rnd 50 %: half an octave each way, no further", 5 < max(st) <= 6.01 and -6.01 <= min(st) < -5 + 0.5, (min(st), max(st)))
lv = [[b[2] for b in x[1][8:]] for x in g[17:19]]
full = g[16][1][20][2]
check("Level Rnd 100 %: from the full level to nearly none, never louder; 30 %: the last 30 % at most",
      min(lv[0]) < 0.15 * full and 0.85 * full < max(lv[0]) <= full * 1.0001 and min(lv[1]) >= 0.699 * full and max(lv[1]) <= full * 1.0001, (min(lv[0]), max(lv[0]), min(lv[1]), full))
t0, t1 = ([b[0] for b in x[1][8:]] for x in g[19:21])
d0, d1 = np.diff(sorted(t0)), np.diff(sorted(t1))
check("Spacing Rnd 0: even; 100 %: as many grains, their distance all over 0 .. 2, never before their turn",
      d0.max() - d0.min() <= 1 and abs(len(t1) - len(t0)) <= max(3, len(t0) // 12) and d1.max() > 1.4 * d0.mean() and d1.min() < 0.6 * d0.mean(), (d0.min(), d0.max(), d1.min(), d1.max(), len(t0), len(t1)))
_, b = g[21]
tau, bad = 48000 * 0.25, []
for t, p, *_ in b:
    if t > 101 * 128 + 256:
        want = 0.8 * (1 - np.exp(-(t - 100 * 128) / tau))
        if abs((p - 48000) / 200000 - want) > 0.02:
            bad.append((t, (p - 48000) / 200000, float(want)))
check("Glide 50 % (a quarter of a second): a turned Scan is reached by that curve", len(b) > 45 and not bad and all((p - 48000) / 200000 < 0.0012 for t, p, *_ in b if 1000 < t < 100 * 128),
      (len(b), bad[:4], [(t, p) for t, p, *_ in b][:12]))


# ---- 2. no click
ONE = 2 * np.pi * 200 / 48000                                # a 200 Hz sine's steepest step, for a level of 1


def steps(u, ps, blocks, turns):
    p, = ps
    u.capture()
    u.post(ON, p, 60, 100)
    for b in range(blocks):
        for name, x in turns.get(b, ()):
            u.hand(p, name, x)
        u.block()
        u.gui()
    y = np.concatenate([x for _, x in u.cap]).astype("f8")
    e = np.sqrt(np.mean(y[: len(y) // 128 * 128].reshape(-1, 128) ** 2, 1))
    a = np.maximum(np.abs(y), 0.1)                           # its level there: the highest within a turn of the sine (a floor for near silence)
    level = np.max([np.roll(a, k) for k in range(-240, 241, 8)] + [a], 0)
    return float((np.abs(np.diff(y)) / level[1:])[300:-300].max() / ONE), float(e[40:].min()), float(np.sqrt(np.mean(y ** 2))), u.r32(u.A(p) + 0x590) >> 30 & 1


SQ = {**LFO2, "lfo2wave": 6}
DENSE = dict(graindensity=1000, grainsizeperc=100)
CASES = {"untouched": ({}, [], {}), "untouched, dense": (DENSE, [], {}), "untouched, Size 0": ({"grainsizeperc": 0}, [], {}),
         "into use and out of it, a note": ({}, [], {150: [("grainlevelrnd", 1)], 300: [("grainlevelrnd", 0)]}),
         "the same each 50 blocks, dense": (DENSE, [], {k: [("grainlevelrnd", k // 50 % 2)] for k in range(50, 450, 50)}),
         "Freeze 0 and 100 % in turn": ({}, [], {k: [("grainfreeze", 1000 * (k // 100 % 2))] for k in range(100, 450, 100)}),
         "Size by a square": ({**SQ, "grainsizeperc": 0}, [("grainsizeperc", "lfo2", 0, 1000)], {}),
         "Density by a square": ({**SQ, "graindensity": 500, "grainsizeperc": 100}, [("graindensity", "lfo2", 0, 500)], {}),
         "Scan by a square, frozen": ({**SQ, "grainfreeze": 1000, "grainsizeperc": 100}, [("grainscan", "lfo2", 0, 700)], {}),
         "all twelve by a sine": ({**LFO2, "lfo2wave": 5, "grainsizeperc": 100}, [(d, "lfo2", 0, 500) for d in TWELVE], {})}
g = dict(zip(CASES, v.each([([("s.wav", {**GP, **o}, s)], steps, 450, t) for o, s, t in CASES.values()])))
for name, (j, low, rms, ours) in g.items():
    if not name.startswith("untouched"):
        # (an octave up by Pitch Rnd: twice as steep. A grain of 840 frames begins inside a block, and stock's then reads on from the
        # next block's start: a step, on a pad as it left the factory too, so Size by a square, down to 0, is held to that)
        most = 2.3 if "twelve" in name else 1.15 * g["untouched, Size 0"][0] if name.startswith("Size") else 1.3
        check(f"{name}: no step over {j:.2f} times the sine's own at that level ({most:.2f} at most; untouched {g['untouched'][0]:.2f}, at Size 0 {g['untouched, Size 0'][0]:.2f}), it sounds on",
              j <= most and rms > 0.03, (j, low, rms, ours))
check("into use and out of it: no quieter anywhere than the same note untouched", g["into use and out of it, a note"][1] > 0.85 * g["untouched"][1] and
      g["the same each 50 blocks, dense"][1] > 0.85 * g["untouched, dense"][1], [(k, x) for k, x in g.items()][:4])
check("out of use: the pad is stock's again; by a slot it is ours", [g[k][3] for k in ("untouched", "into use and out of it, a note", "Size by a square")] == [0, 0, 1], {k: x[3] for k, x in g.items()})


# ---- 3. the cost
def cost(u, ps, blocks):
    p, = ps
    u.alone(p)
    m = u.meter()
    u.post(ON, p, 60, 127)
    I = []
    for b in range(blocks):
        a = m[0]
        u.block()
        I.append(m[0] - a)
        if b % 4 == 3:
            u.gui()
    return sum(I[20:]) // (blocks - 20), max(I[20:]), m[1], u.gate() & 0x1C, u.r16(u.pf() + cvalue("offsetof(struct pf, gr.on)", "padfx.h"))


T = {**LFO2, "lfo2wave": 5, "grainsizeperc": 0, "graindensity": 1000}
M = {**LFO2, "lfo2wave": 5}
FOUR = ("grainsizeperc", "graindensity", "gainssrcwin", "grainpanrnd")
j = lambda o, s: ([("n.wav", {**GP, **o}, s)], cost, 160)    # noqa: E731
g = v.each([j(M, []), j(M, [("grainsizeperc", "velocity", 0, 0)]), j(M, [("panpos", "lfo2", 0, 0)]), j(M, [(d, "lfo2", 0, 0) for d in FOUR]),
            j(T, [("panpos", "lfo2", 0, 0)]), j(T, [(d, "lfo2", 0, 0) for d in FOUR]), j({**T, "pitch": 7000}, []), j({**T, "pitch": 7000}, [(d, "lfo2", 0, 500) for d in TWELVE])])
check("(each alone: the gate and the pads marked)", [x[3] for x in g] == [0, 16, 0, 16, 0, 16, 0, 16], [x[3:] for x in g])
check(f"the first slot of a project: {g[1][0] - g[0][0]} instructions a block more (250 at most)", 0 <= g[1][0] - g[0][0] <= 250, g[:2])
check(f"four settings by LFO 2: {g[3][0] - g[2][0]} more than LFO 2 alone (300 at most), tiny dense grains {g[5][0] - g[4][0]} (1,200 at most)",
      g[3][0] - g[2][0] <= 300 and g[5][0] - g[4][0] <= 1200, g[2:6])
check(f"all twelve on tiny dense pitched grains: {g[7][0]:,} a block, {g[7][1]:,} the dearest: under 4 % over the same pad without them ({g[6][0]:,}, {g[6][1]:,})",
      g[7][0] <= g[6][0] * 1.04 + 3000 and g[7][1] <= g[6][1] * 1.04 + 3000, g[6:])
check(f"the audio task's stack: {g[6][2] - g[7][2]} B deeper than that pad's (200 at most)", g[6][2] - g[7][2] <= 200, [hex(x[2]) for x in g[6:]])


# ---- 4. Density and Size turned fast
D, S, X = "graindensity", "grainsizeperc", "grainlevelrnd"
ENDS = [("nothing", [[], [(D, 350), (D, 400), (D, 300)]]),
        ("Density up", [[(D, 400)], [(D, 350), (D, 400)], [(D, 900), (D, 350), (D, 400)]]),
        ("Density up to more grains", [[(D, 700)], [(D, 350), (D, 400), (D, 700)], [(D, 900), (D, 350), (D, 700)]]),
        ("Density down", [[(D, 200)], [(D, 50), (D, 150), (D, 200)]]),
        ("Size and Density", [[(S, 200), (D, 600)], [(S, 100), (D, 350), (S, 300), (D, 400), (S, 200), (D, 600)], [(D, 350), (D, 400), (S, 200), (D, 900), (D, 600)]])]


def after(u, p, turns):
    """these turns within one block -> (grains that waited and are lost, how far a new one reads from the playhead, blocks where the first is
    off, new ones, the sound)"""
    was = u.grains(p)
    for name, x in turns:
        u.set(p, ID[name], x)
    n, lost, far, off, new = len(u.cap), 0, 0, 0, 0
    for b in range(96):
        u.block()
        g, v = u.grains(p), u.voices(p)[0]
        if not b:
            lost = sum(1 for a, c in zip(was, g) if a[0] and a[5] >= 256 and (c[0], c[5], c[7]) != (a[0], a[5] - 128, a[7]))
        for on, pos, _, _, _, wait, left, size in g:
            if on and not wait and left > 0 and 0 < size - left <= 128:
                far, new = max(far, abs(pos - (u.pos(v) + 128 - (size - left)))), new + 1
        off += not g[0][0]
        if b % 4 == 3:
            u.gui()
    return lost, far, off, new, sha(b"".join(x.tobytes() for _, x in u.cap[n:]))


def turned(u, ps, when, out):
    """a held note, up to where `when` holds; then each list of turns, in a copy of the process"""
    p, = ps
    u.e.stub(0x0804C714)                                     # the GUI's stop-all: here only the rig's changed card sends it
    u.capture()
    u.post(ON, p, 60, 100)
    for b in range(900):
        u.block()
        if b % 4 == 3:
            u.gui()
        if b == 40 and out:                                  # out of use, the note held: it goes on as ours
            u.hand(p, X, 0)
        g = u.grains(p)
        if b % 4 == 3 and b > (60 if out else 1) and {"waits": g[0][5] > 1500, "sounds": 0 < g[0][6] and not g[0][5] and any(x[0] and x[5] > 1500 for x in g[1:]),
                                                      "any": True}[when]:
            return [[forked(after, u, p, t) for t in ts] for _, ts in ENDS]
    return None


HELD = {**GP, D: 300, S: 50, "samlen": 480000}
CASES = {"Spacing Rnd, the first grain waits": ({"grainspacernd": 1000}, "waits", 0), "Spacing Rnd, the first sounds, others wait": ({"grainspacernd": 1000}, "sounds", 0),
         "a note's first cycle": ({X: 1, S: 100}, "sounds", 0), "Scatter": ({X: 1, "grainscat": 1000}, "sounds", 0), "out of use, the note held": ({X: 1}, "any", 1)}
g = dict(zip(CASES, v.each([([("s.wav", {**HELD, **o}, [])], turned, w, out) for o, w, out in CASES.values()])))
for name, r in g.items():
    for (end, ts), xs in zip(ENDS, r or [[]] * len(ENDS)):
        check(f"{name}: {end}, {len(ts)} ways: no grain lost, each new one at the playhead, the first never off, the same sound",
              len(xs) == len(ts) and all(x[0] == 0 and x[1] <= 4 and x[2] == 0 and x[3] >= ("up" in end or "Size" in end) for x in xs) and len({x[4] for x in xs}) == 1, xs or r)
# ---- 5. a slot taken off Density and put back, its source at rest
def back(u, ps, taken):
    """a held note; -> the most grains at once: with the slot, after it was taken off and put back (or left alone)"""
    p, = ps
    at, n = STORE + (p >> 2) * 0xF0 + (p & 3) * 0x30, []
    u.e.stub(0x0804C714)                                     # the GUI's stop-all, as in 4
    u.post(ON, p, 60, 100)
    for b in range(720):
        if taken and b in (260, 380):
            u.uc.mem_write(at + 0x14, struct.pack("<H", b == 380))
            assert u.s.call(u.sym["pf_touch"] | 1, at)[0]
        u.block()
        if b % 4 == 3:
            u.gui()
        n.append(sum(g[0] and not g[5] for g in u.grains(p)))
    return max(n[200:260]), max(n[320:380]), max(n[660:])


SLOT = {**GP, D: 500, S: 100, X: 1, "samlen": 480000}
g = v.each([([("s.wav", SLOT, [(D, "mod5", 0, 500)])], back, k) for k in (0, 1)], [1000, 0, 0, 0])
check("Density's slot on MAC1 taken off and put back under a held note: as many grains as before", g[0][0] == g[0][2] == g[1][0] == g[1][2] > g[1][1], g)
done()
