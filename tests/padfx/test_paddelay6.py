"""A pad's own delay: its four Modes and its Time in ms (2.10; padfx_dsp.c time_of), the stage alone in pdrig.py's module rig.

Checked, on the sound that comes out of insert_run_a:
 - Time: an impulse comes back on the very frame, 5 ms to 4 s, with and without Ping-Pong; each of the 536 places is its ms; the
   tempo moves none of them;
 - 5 ms (240 frames, under stock's shortest): against the loop in double precision, Feedback 100 %, Ping-Pong, one channel;
 - a new Time glides as a new Sync does; so do the Modes switched while it rings: Time and Sync, Ping-Pong on and off, against the
   same equations, and no step while a sine sounds;
 - Time under a slow source: the read point goes between two frames, against the same equations with one that does; rounded to whole
   frames it would be 20 dB off, the stairs of a delay that jumps; at rest again: a whole, even number of frames;
 - with 2.9's settings at 2.9's ten times: 2.9's own bits, 900 blocks of random switches on three pads.
Cost: a block with Time is a block with Sync."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from pdrig import *

rng = np.random.default_rng(4)
z = np.zeros(N, np.float32)
FREE = dict(send=1.0, free=1)


def through(x, prog, one=False, q=2):
    """the sound of pad q (2 x frames in), prog(block) its settings"""
    m, x, out = Mod(), x.astype(np.float32), []
    for b in range(x.shape[1] // N):
        m.set(q, **prog(b))
        out.append(m.block(q, x[0, b * N:b * N + N], None if one else x[1, b * N:b * N + N]))
    return np.concatenate(out, 1).astype(float), m


# ---- 1. the times --------------------------------------------------------------------------------------------------
check("the list: 536 times, 5 to 4000 ms, each longer than the one before", (len(MS), MS[0], MS[-1]) == (536, 5, 4000) and all(b > a for a, b in zip(MS, MS[1:])))
bad, m, k = [], Mod(), 0
for ms, pings in ((5, (0, 1)), (6, (0, 1)), (20, (0, 1)), (126, (0, 1)), (335, (0, 1)), (1000, (0, 1)), (4000, (0, 1))):
    at = place(ms)
    want = MS[at] * 48
    for ping in pings:
        m.clock += 9                                                           # (a gap: a clean start)
        m.bpm = [97.3, 174.0][ping]
        m.set(2, send=1.0, fb=0.0, free=1, time=at, ping=ping)
        got = [[], []]
        for b in range((1 + ping) * want // N + 4):
            x = z.copy()
            x[7] = b == 2
            y = m.block(2, x, x)
            for c in (0, 1):
                got[c] += [b * N + int(i) - 2 * N - 7 for i in np.nonzero(np.abs(y[c]) > .4)[0]]
        k += 1
        if got != [[0, want], [0, 2 * want if ping else want]]:
            bad.append((MS[at], ping, got, want))
check("Time is exact to the frame: 5, 6, 20, 126, 335, 1000, 4000 ms, with and without Ping-Pong", not bad, bad[:3] or f"{k} cases")
bad, m = [], Mod()
m.set(2, send=1.0, fb=.5, free=1)
for at in range(536):
    m.bpm = float(40 + at % 260)
    m.clock += 9
    m.set(2, time=at)
    m.block(2, .1 * np.ones(N, np.float32), None)
    if m.line(2)[1] != MS[at] * 48:
        bad.append((at, MS[at], m.line(2)[1]))
check("each of the 536 places is its own ms, whatever the tempo", not bad, bad[:4])

# ---- 2. the loop at the shortest, the glides, the Modes ------------------------------------------------------------
n = 420
X = np.zeros((2, n * N))
for at in (5, 150):
    X[:, at * N:(at + 40) * N] = .5 * rng.standard_normal((2, 40 * N)) * np.exp(-np.arange(40 * N) / 1500)
one = np.stack([X[0], X[0]])
P = lambda **k: (lambda b: {**FREE, "fb": .8, **k})
at4 = lambda b, *a: a[(b > 60) + (b > 130) + (b > 200)]                        # (while it rings)
LOUD, LONG = -80, -72                                                          # (at 100 % each time round adds its rounding, and all are heard)
T5, T80, T126 = place(5), place(80), place(126)
MODES = (dict(free=0, ping=0), dict(free=1, ping=1), dict(free=0, ping=1), dict(free=1, ping=0))
for name, x, prog, sets, mono in (
        ("5 ms", X, P(time=T5), lambda b: (240, 1., .8, 0), 0),
        ("5 ms, Feedback 100 %", X * .2, P(time=T5, fb=1.), lambda b: (240, 1., 1., 0), 0),
        ("5 ms, Feedback 100 %, Ping-Pong", X * .2, P(time=T5, fb=1., ping=1), lambda b: (240, 1., 1., 1), 0),
        ("the same, one channel, 5 ms", one * .2, P(time=T5, fb=1., ping=1), lambda b: (240, 1., 1., 1), 1),
        ("6 ms, Ping-Pong", X, P(time=place(6), ping=1), lambda b: (288, 1., .8, 1), 0),
        ("126 ms, 5 ms, 80 ms, 126 ms", X, lambda b: P(time=at4(b, T126, T5, T80, T126))(b), lambda b: (at4(b, 6048, 240, 3840, 6048), 1., .8, 0), 0),
        ("the same, Ping-Pong", X, lambda b: P(ping=1, time=at4(b, T126, T5, T80, T126))(b), lambda b: (at4(b, 6048, 240, 3840, 6048), 1., .8, 1), 0),
        ("Sync, PingPong, PP Sync, Normal in turn", X, lambda b: P(sync=2, time=T80, **at4(b, *MODES))(b),
         lambda b: (at4(b, 6000, 3840, 6000, 3840), 1., .8, at4(b, 0, 1, 1, 0)), 0),
        ("the same, one channel", one, lambda b: P(sync=2, time=T80, **at4(b, *MODES))(b),
         lambda b: (at4(b, 6000, 3840, 6000, 3840), 1., .8, at4(b, 0, 1, 1, 0)), 1)):
    o, m = through(x, prog, mono)
    w = model(x.astype(np.float32).astype(float), sets)
    d = [under((o - w)[c], (w - x)[c]) for c in (0, 1)]
    check(f"the loop in double precision: {name}", max(d) < (LONG if "100 %" in name or name == "the same, one channel, 5 ms" else LOUD) and np.abs(w - x).max() > .1 and np.isfinite(o).all(), f"{d[0]:.1f}, {d[1]:.1f} dB under the repeats")

W = 2 * np.pi * 110 / FS


def corner(mono, before, changes, every=0, lead=230, tail=130, q=5):
    """a 110 Hz sine at .5 through the switch: the largest second difference from it on, and that of a mere change of the read point's
    speed (from 1/2 to 2 at the worst: a corner, stock's own)"""
    m, out = Mod(), []
    m.set(q, cut=.6, sync=2, fb=.5, send=.8).set(q, **before)
    for b in range(lead + tail):
        k = b - lead
        if k >= 0 and (k % every == 0 if every else k == 0):
            m.set(q, **changes[k // every % len(changes) if every else 0])
        t = np.arange(b * N, b * N + N)
        u = np.clip(t / 6400, 0, 1)
        a = .5 * u ** 3 * (10 - 15 * u + 6 * u * u)                             # (a soft start: its echoes would be steps)
        out.append(m.block(q, (a * np.sin(W * t)).astype(np.float32), None if mono else (a * np.cos(W * t)).astype(np.float32)))
    y = np.concatenate(out, 1).astype(float)
    pk = np.abs(y[:, (lead - 8) * N:]).max()
    return np.abs(np.diff(y, 2)).max(0)[lead * N - 4:].max(), pk * W * (1.5 if every else 1) + pk * (2 * W) ** 2


cases = [("Normal to Sync", MODES[3], [MODES[0]], 0), ("Sync to Normal", MODES[0], [MODES[3]], 0), ("PingPong to PP Sync", MODES[1], [MODES[2]], 0),
         ("PP Sync to Normal", MODES[2], [MODES[3]], 0), ("Normal to PingPong", MODES[3], [MODES[1]], 0), ("the four in turn, every 5 blocks", MODES[3], MODES, 5),
         ("the four in turn, every 40", MODES[3], MODES, 40), ("Time 500 to 5 ms", MODES[3], [dict(time=T5)], 0), ("5 to 500 ms, PingPong", {**MODES[1], "time": T5}, [dict(time=place(500))], 0),
         ("the four, Filter Delay", {**MODES[3], "filt": DELAY}, MODES, 40), ("Time a place further each block", MODES[3], [dict(time=100 + k) for k in range(130)], 1)]
for mono in (0, 1):
    got = [(nm, *corner(mono, a, c, ev)) for nm, a, c, ev in cases]
    check(f"no step while a sine sounds, {'one channel' if mono else 'stereo'}: {len(cases)} changes of Mode and Time", all(g <= t for _, g, t in got),
          [g for g in got if g[1] > g[2]] or f"{100 * max(g / t for _, g, t in got):.0f} % of the bound")

# ---- 3. a Time that something moves -------------------------------------------------------------------------------
PLACE = lambda b: 235 + 60 * math.sin(b / 37)                                  # (a slow LFO: 260 to 800 ms)
MSF = lambda x: float(np.interp(x, range(536), MS))


def moved(q8):
    """the same loop in double precision, its read point in 1/q8 frames: Send 100 %, Feedback 0"""
    t = np.arange(900 * N) + 0.0
    x = .4 * np.sin(2 * np.pi * 1000 * t / FS)
    buf = np.concatenate([np.zeros(48000 * 4), x.astype(np.float32).astype(float), np.zeros(N)])
    out, gap = np.zeros(900 * N), None
    for b in range(900):
        d = MSF(PLACE(b)) * 48
        to = int(d * q8) / q8 if q8 > 1 else 2 * round(d / 2)
        gap = to if gap is None else gap
        sp = min(2.0, max(.5, (gap - to + N) / N))
        r = 48000 * 4 + b * N - gap + np.arange(N) * sp
        k = np.floor(r).astype(int)
        out[b * N:b * N + N] = buf[k] + (buf[k + 1] - buf[k]) * (r - k)
        gap = gap - N * sp + N
    return x, out


x, want = moved(128)
m, got = Mod(), []
m.set(2, **{**FREE, "fb": 0.0})
for b in range(900):
    m.set(2, time=PLACE(b))
    v = x[b * N:b * N + N].astype(np.float32)
    got.append(m.block(2, v, None)[0] - v)
got = np.concatenate(got).astype(float)
s = slice(300 * N, 900 * N)
stairs = moved(1)[1]
d, e = under(got[s] - want[s], want[s]), under(stairs[s] - want[s], want[s])
check("Time under a slow LFO: the repeats of a read point that goes between two frames", d < -65 and e > d + 20, f"{d:.1f} dB under them; on whole frames {e:.1f} dB")
at = PLACE(899)
for _ in range(3):
    m.block(2, z, None)
f = m.line(2)[1]
m.clock += 9
imp = []
for b in range(f // N + 5):
    v = z.copy()
    v[7] = b == 2
    imp += [(b * N + int(i) - 2 * N - 7, round(float(a), 3)) for i, a in enumerate(m.block(2, v, None)[0]) if abs(a) > .01]
check("...the LFO at rest: a whole, even number of frames, the nearest, one frame of the repeat for one of the sound",
      f % 2 == 0 and abs(f - MSF(at) * 48) <= 1.01 and imp == [(0, 1.0), (f, 1.0)], (f, MSF(at) * 48, imp))

# ---- 4. 2.9's settings: 2.9's bits ---------------------------------------------------------------------------------
OLD = [T[k] for k in ("1/64", "1/32", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bar", "4 bar", "8 bar")]
PINNED = {1: "4783d51c7a51c2f5", 2: "04c87a984b7f2887"}                        # (2.9's, the same script on its own tree)
for seed, pin in PINNED.items():
    r9, m, h = np.random.default_rng(seed), Mod(), hashlib.sha256()
    for b in range(900):
        for q in (1, 6, 9):
            r, kw = r9.random(9), {}
            if r[0] < .03: kw["send"] = float(r9.random() < .7) * float(r9.random())
            if r[1] < .02: kw["filt"] = int(r9.integers(3))
            if r[2] < .03: kw["sync"] = OLD[int(r9.integers(10))]
            if r[3] < .02: kw["mode"] = int(r9.integers(4))
            if r[4] < .03: kw["ping"] = int(r9.integers(2))
            if r[5] < .04: kw.update(cut=float(r9.random()), res=float(r9.random()), fb=float(r9.random()))
            if kw: m.set(q, **kw)
        if r9.random() < .01: m.bpm = float(r9.choice([60, 90.5, 120, 174]))
        m.tick()
        for q in (1, 6, 9):
            a, c = (.3 * r9.standard_normal((2, N))).astype(np.float32)
            on = r9.random() < .6 or b % 50 < 20
            if m.own(q):
                h.update(m.run(q, a if on else z, None if q == 9 else c if on else z).tobytes())
    check(f"2.9's settings, switched at random ({seed}): 2.9's sound, bit for bit", h.hexdigest()[:16] == pin, h.hexdigest()[:16])

# ---- 5. the cost ---------------------------------------------------------------------------------------------------
m = Mod()
m.count()
x = [(.3 * rng.standard_normal(N)).astype(np.float32) for _ in range(2)]


def cost(mono, moves=0, **kw):
    m.clock += 9
    m.set(4, **{**DEFAULT, "sync": 2, "time": T126, "fb": .6, "cut": .6, "send": 1.0, **kw})
    top = 0
    for b in range(130):
        if moves:
            m.set(4, time=T126 + .01 * (b % 60))
        m.tick()
        m.n = 0
        m.run(4, x[0], None if mono else x[1])
        top = m.n if b < 100 else max(top, m.n)
    return top


for ping in (0, 1):
    a, b, c = [[cost(mono, free=f, moves=mv, ping=ping) for mono in (0, 1)] for f, mv in ((0, 0), (1, 0), (1, 1))]
    top = (9200, 11500)[ping]
    check(f"a block of the delay{', Ping-Pong' if ping else ''}: with Time {b} instructions (stereo, one channel), with Sync {a}; Time on the move {c}",
          all(p <= q + 60 for p, q in zip(b, a)) and max(c) <= top, (a, b, c))
finish()
