"""A pad's own filter and delay: the sound (src/padfx/padfx_dsp.c), the stage alone in pdrig.py's module rig.

Checked, on the sound that comes out of insert_run_a:
 - the delay against stock's loop in double precision (the read point's glide 0x0806ab70, the send's law, the linear feedback):
   steady, a time change up and down, Send, Feedback 100 %, quiet and loud; Ping-Pong the same way (left at 1, 3, 5 .. times,
   right at 2, 4, 6 ..), steady, switched, switched every 7 blocks, with a new time, a pad of one channel; the difference stays
   80 dB under the repeats (test_paddelay3.py puts it next to the FX delay itself, in the whole firmware);
 - the time: an impulse comes back on the very frame stock's own rule gives, for the seventeen times and three tempos, 8 bars
   included (the times in ms: test_paddelay6.py);
 - the filter: the four modes on the whole sound (Filter On, the repeats then plain) and in the loop (Filter Delay: once more each
   time round, the direct sound untouched) against the same equations in double precision;
 - switches: On, Off, Delay, the modes, Send, Ping-Pong, Sync, the tempo, made while a sine sounds: no step in what is heard;
 - everything moved at once for 1,200 blocks at Res and Feedback 100 %: finite, bounded, and it rings out;
 - a pad with nothing on, or put back to nothing: not one bit of its sound changes, whatever the insert.
Cost: instructions for a block, under ceilings."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from pdrig import *

rng = np.random.default_rng(4)
dly = dict(send=1.0, sync=2)
D8, BAR = T["1/8"], T["1 bar"]


def through(x, prog, one=False, q=2, bpm=120.0):
    m = Mod()
    m.bpm = bpm
    x = x.astype(np.float32)
    out = []
    for b in range(x.shape[1] // N):
        m.set(q, **prog(b))
        v = x[:, b * N:b * N + N]
        out.append(m.block(q, v[0], None if one else v[1]))
    return np.concatenate(out, 1).astype(float), m


# ---- 1. the loop ---------------------------------------------------------------------------------------------------
n = 420
X = np.zeros((2, n * N))
for at in (5, 150):
    X[:, at * N:(at + 40) * N] = .5 * rng.standard_normal((2, 40 * N)) * np.exp(-np.arange(40 * N) / 1500)
one = np.stack([X[0], X[0]])
P = lambda **k: (lambda b: {**dly, "fb": .8, **k})
step = lambda b, a, z, k: a if b < 60 else z if b < 200 else k
for name, x, prog, sets, mono in (
        ("steady", X, P(), lambda b: (6000, 1., .8, 0), 0),
        ("one channel", one, P(), lambda b: (6000, 1., .8, 0), 1),
        ("Send 50 %", X, P(send=.5), lambda b: (6000, law(.5), .8, 0), 0),
        ("Feedback 100 %", X, P(fb=1.), lambda b: (6000, 1., 1., 0), 0),
        ("+ 18 dB", 8 * X, P(), lambda b: (6000, 1., .8, 0), 0),
        ("1/16, 1/8 at block 60, 1/32 at 200", X, lambda b: P(sync=step(b, 2, D8, 1))(b), lambda b: (step(b, 6000, 12000, 3000), 1., .8, 0), 0),
        ("Ping-Pong", X, P(ping=1), lambda b: (6000, 1., .8, 1), 0),
        ("Ping-Pong, one channel", one, P(ping=1), lambda b: (6000, 1., .8, 1), 1),
        ("Ping-Pong on at 60, off at 200", X, lambda b: P(ping=step(b, 0, 1, 0))(b), lambda b: (6000, 1., .8, step(b, 0, 1, 0)), 0),
        ("the same, one channel", one, lambda b: P(ping=step(b, 0, 1, 0))(b), lambda b: (6000, 1., .8, step(b, 0, 1, 0)), 1),
        ("Ping-Pong switched every 7 blocks, one channel", one, lambda b: P(ping=b // 7 & 1)(b), lambda b: (6000, 1., .8, b // 7 & 1), 1),
        ("Ping-Pong, 1/8 at 60, 1/32 at 200", X, lambda b: P(ping=1, sync=step(b, 2, D8, 1))(b), lambda b: (step(b, 6000, 12000, 3000), 1., .8, 1), 0),
        ("both switched at 60 and 200", X, lambda b: P(ping=step(b, 0, 1, 0), sync=step(b, 2, D8, 1))(b),
         lambda b: (step(b, 6000, 12000, 3000), 1., .8, step(b, 0, 1, 0)), 0)):
    o, m = through(x, prog, mono)
    w = model(x.astype(np.float32).astype(float), sets)
    d = [under((o - w)[c], (w - x)[c]) for c in (0, 1)]
    check(f"the delay is stock's loop: {name}", max(d) < -80 and np.abs(w - x).max() > .1, f"{d[0]:.1f}, {d[1]:.1f} dB under the repeats")

# ---- 2. the times --------------------------------------------------------------------------------------------------
bad, k, m = [], 0, Mod()
for bpm in (120.0, 97.3, 174.0):
    for sync in range(17):
        if sync > BAR and bpm not in (120.0,) and (sync, bpm) != (16, 174.0):
            continue
        want = frames(sync, bpm)
        for ping in (0, 1) if sync <= BAR else (sync & 1,):
            m.clock += 9                                                       # (a gap: a clean start)
            m.bpm = bpm
            m.set(2, send=1.0, fb=0.0, sync=sync, ping=ping)
            z, got = np.zeros(N, np.float32), [[], []]
            for b in range((2 if ping else 1) * want // N + 4):
                x = z.copy()
                x[7] = b == 2
                y = m.block(2, x, x)
                for c in (0, 1):
                    got[c] += [b * N + int(i) - 2 * N - 7 for i in np.nonzero(np.abs(y[c]) > .4)[0]]
            k += 1
            if got != [[0, want], [0, 2 * want if ping else want]]:
                bad.append((bpm, TIMES[sync], ping, got, want))
check("the time is exact to the frame, 1/64 to 8 bars, at 120, 97.3 and 174 BPM, with and without Ping-Pong", not bad, bad[:3] or f"{k} cases")
check("the times at 120 BPM: 1/64 .. 8 bar, each of 2.9's ten twice the one before; a triplet's two thirds, a dotted one's one and a half",
      [frames(T[n], 120.0) for n in ("1/64", "1/32", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bar", "4 bar", "8 bar")] == [1500 << s for s in range(10)] and
      [frames(T[n], 120.0) for n in ("1/8T", "1/4T", "1/2T", "1/16D", "1/8D", "1/4D", "1/2D")] == [8000, 16000, 32000, 9000, 18000, 36000, 72000])

# ---- 3. the filter -------------------------------------------------------------------------------------------------
n = 200
Y = np.zeros((2, n * N))
Y[:, 5 * N:15 * N] = .4 * rng.standard_normal((2, 10 * N))
for mode, nm in enumerate(("Low", "Band", "High", "Notch")):
    for filt, ping in ((ON, 0), (DELAY, 0), (DELAY, 1)):
        cut, res = .55 + .05 * mode, (.3, .5, .9, .6)[mode]
        o, m = through(Y, lambda b: dict(send=1.0, sync=1, fb=.7, filt=filt, mode=mode, cut=cut, res=res, ping=ping))
        f, x = svf(cut, res, mode), Y.astype(np.float32).astype(float)
        c = comp(cut, res, mode) if filt == DELAY else 1.0                     # (the loop never gains at the filter's peak)
        w = model(x, lambda b: (3000, 1., min(.7, c), ping), filt=f if filt == DELAY else None, dry=f if filt == ON else None)
        d = under(o - w, w)
        check(f"Filter {'On' if filt == ON else 'Delay'}, {nm}{', Ping-Pong' if ping else ''}: the filter's equations, where they should be", d < -70, f"{d:.1f} dB")
        if filt == DELAY:
            check(f"   {nm}: the direct sound is untouched", np.array_equal(o[:, :3000 + 5 * N], x[:, :3000 + 5 * N]))

for res, fb in ((.5, .4), (.5, .6), (.3, 1.0), (.8, .5)):
    x = np.zeros((2, 90 * N))
    x[:, 5 * N:7 * N] = .3
    o, m = through(x, lambda b: dict(send=1.0, sync=1, fb=fb, filt=DELAY, mode=LP, cut=1.0, res=res))
    p = [float(o[0, 5 * N + 3000 * k:5 * N + 3000 * k + 3000].sum()) for k in (1, 2, 3)]
    r_ = 10 / 2 ** (7.5 * res)
    want = min(fb, comp(1.0, res, LP)) * (math.sqrt(1.3454 * r_) if r_ < .7433 else 1.0)       # (the last: a resonant Low's own level)
    check(f"Filter Delay, Low open, Res {res:.0%}, Feedback {fb:.0%}: a repeat is {want:.3f} x the one before", max(abs(p[k + 1] / p[k] / want - 1) for k in (0, 1)) < .01,
          f"{p[1] / p[0]:.3f}, {p[2] / p[1]:.3f}")

# ---- 4. switches ---------------------------------------------------------------------------------------------------
W = 2 * np.pi * 110 / FS


def second_difference(one, before, changes, every=0, lead=230, tail=130, q=5):
    """a 110 Hz sine at .5 through the switch: the largest second difference from it on, that of a mere change of the read
    point's speed (from 1/2 to 2 at the worst: a corner, stock's own), and of the sine itself"""
    m, out = Mod(), []
    m.set(q, cut=.6, sync=2, fb=.5).set(q, **before)
    for b in range(lead + tail):
        k = b - lead
        if k >= 0 and (k % every == 0 if every else k == 0):
            m.set(q, **changes[k // every % len(changes) if every else 0])
        t = np.arange(b * N, b * N + N)
        u = np.clip(t / 6400, 0, 1)
        a = .5 * u ** 3 * (10 - 15 * u + 6 * u * u)                             # (a soft start: its echoes would be steps)
        x = (a * np.sin(W * t)).astype(np.float32)
        out.append(m.block(q, x, None if one else (a * np.cos(W * t)).astype(np.float32)))
    y = np.concatenate(out, 1).astype(float)
    d = np.abs(np.diff(y, 2)).max(0)
    pk = np.abs(y[:, (lead - 8) * N:]).max()
    return d[lead * N - 4:].max(), pk * W * (1.5 if every else 1) + pk * (2 * W) ** 2, pk * W * W


D, F, L = dict(send=.8), dict(filt=ON), dict(filt=DELAY)
plain = [("Filter Off to On", {}, [F], 0), ("Filter On to Off", F, [dict(filt=OFF)], 0), ("Filter On: Low to High", F, [dict(mode=HP)], 0),
         ("Filter On: Low to Band", F, [dict(mode=BP)], 0), ("Send 0 to 80 %", {}, [D], 0), ("Send 80 % to 0", D, [dict(send=0.0)], 0),
         ("Send up: Filter Off to Delay", D, [L], 0), ("Send up: Filter Delay to Off", {**D, **L}, [dict(filt=OFF)], 0), ("Send up: Filter On to Delay", {**D, **F}, [L], 0),
         ("Send up: Filter Delay to On", {**D, **L}, [F], 0), ("Cutoff 60 to 20 % at once", F, [dict(cut=.2)], 0), ("Feedback 50 to 100 %", D, [dict(fb=1.0)], 0)] + \
        [(f"Ping-Pong On, {nm} {c} %: Filter Off to Delay", dict(send=1.0, sync=1, fb=.8, ping=1, cut=c / 100, mode=md), [L], 0)    # (its own filter fades in too)
         for nm, md in (("Band", BP), ("High", HP)) for c in (50, 60, 70)]
moves = [(f"Ping-Pong {t}{nm}", {**D, **f, **a}, c, ev) for nm, f in (("", {}), (", Filter On", F), (", Filter Delay", L), (", Filter Delay on Band", {**L, "mode": BP}))
         for t, a, c, ev in (("Off to On", {}, [dict(ping=1)], 0), ("On to Off", dict(ping=1), [dict(ping=0)], 0),
                             ("switched every 3 blocks", {}, [dict(ping=1), dict(ping=0)], 3), ("every 40 blocks", {}, [dict(ping=1), dict(ping=0)], 40))] + \
        [("Sync 1/16 to 1/8", D, [dict(sync=D8)], 0), ("Sync 1/16 to 1/32", D, [dict(sync=1)], 0), ("Ping-Pong On: Filter Off to Delay", {**D, "ping": 1}, [L], 0),
         ("Ping-Pong On: Filter Delay to Off", {**D, **L, "ping": 1}, [dict(filt=OFF)], 0), ("Ping-Pong On: Send 80 % to 0", {**D, "ping": 1}, [dict(send=0.0)], 0)]
for nm, cases in (("switches", plain), ("Ping-Pong and the time", moves)):
    for mono in (0, 1):
        bad, worst = [], 0
        for name, a, c, ev in cases:
            got, corner, sine = second_difference(mono, a, c, ev)
            top = corner if cases is moves else max(12 * sine, .5 * 1.2 / N)       # (a gain on its way over a block)
            worst = max(worst, got / top)
            if got > top:
                bad.append((name, got, top))
        check(f"no step while a sine sounds, {'one channel' if mono else 'stereo'}: {len(cases)} {nm}", not bad, bad[:3] or f"{100 * worst:.0f} % of the bound")

# ---- 5. everything at once -----------------------------------------------------------------------------------------
m, pk, q = Mod(), 0.0, 2
m.set(q, filt=DELAY, fb=1.0, send=1.0, sync=0, res=1.0, cut=.5)
z = np.zeros(N, np.float32)
fin = True
for b in range(1200):
    m.set(q, cut=float(rng.random()))
    if b % 3 == 0:
        m.set(q, mode=int(rng.integers(4)), res=float(rng.choice([0, 1, rng.random()])))
    if b % 7 == 0:
        m.set(q, ping=int(rng.integers(2)))
    if b % 11 == 0:
        m.set(q, sync=int(rng.integers(4)))
    if b % 17 == 0:
        m.bpm = float(rng.uniform(40, 300))
    if b % 23 == 0:
        m.set(q, filt=int(rng.integers(3)))
    x = (4.0 * rng.standard_normal(N)).astype(np.float32) if b < 900 else z
    y = m.block(q, x, x[::-1])
    fin = fin and bool(np.isfinite(y).all())
    pk = max(pk, float(np.abs(y).max()))
check("all eight moved for 1,200 blocks, Res and Feedback at 100 %, a sound 12 dB over full scale: finite, bounded", fin and pk < 400, f"largest {pk:.0f}")
m.set(q, filt=DELAY, mode=LP, cut=.6, res=.5, fb=.5, send=0.0)
for b in range(6000):
    m.tick()
    if not m.live(q):
        break
    y = m.run(q, z, z)
check("then Send at 0: it rings out by itself, the chunks back, the marks off", b < 5000 and np.abs(y).max() < 1e-3 and m.pd("nfree") == CHUNKS and not m.have, f"{b} blocks")

# ---- 6. nothing on -------------------------------------------------------------------------------------------------
same = True
for ins in ({}, dict(ins=1, depth=700, mix=600, rate=400), dict(ins=2, depth=500, mix=500, rate=300)):
    a, b_, u = Mod(), Mod(), []
    for r_ in (a, b_):
        r_.insert(3, **ins)
        for _ in range(16):
            r_.tick()
    r2 = np.random.default_rng(9)
    b_.set(3, send=1.0, filt=ON, cut=.5, sync=0)                               # used, put back to nothing, rung out
    w = [(.5 * r2.standard_normal((2, N))).astype(np.float32) for _ in range(60)]
    for x in w[:10]:
        b_.block(3, *x)
    b_.set(3, **DEFAULT)
    for _ in range(4000):
        b_.block(3, z, z)
        if not b_.have:
            break
    a.uc.mem_write(a.INS + 8 + 16 * O["ins_set"] + 3 * O["ins_state"], bytes(b_.uc.mem_read(b_.INS + 8 + 16 * O["ins_set"] + 3 * O["ins_state"], O["ins_state"])))
    a.uc.mem_write(a.PF, bytes(O["pf_bytes"]))
    a.e.w32(a.J3 + O["j3pf"], 0)                                               # a session that never had one: no state at all
    for x in w[10:]:
        p, s = a.run(3, *x) if a.own(3) else x, b_.block(3, *x)
        a.clock = b_.clock
        a.e.w32(0x2400A58C, a.clock)
        same = same and np.array_equal(p, s)
check("nothing on (never used, or put back): every bit of the pad's sound as without the stage, with no insert, a Phaser, a Flanger", same)

# ---- 7. the cost ---------------------------------------------------------------------------------------------------
m = Mod()
m.count()
x = [(.3 * rng.standard_normal(N)).astype(np.float32) for _ in range(2)]


def cost(ping, mono, **kw):
    m.clock += 9
    m.set(4, **{**DEFAULT, "sync": 2, "fb": .6, "cut": .6}).set(4, ping=ping, **kw)
    for _ in range(130):
        m.tick()
        m.n = 0
        m.run(4, x[0], None if mono else x[1])
    return m.n


for name, kw, tops in (("Filter On, no delay", dict(filt=ON), (4000, None)), ("the delay", dict(send=1.0), (6000, 6700)),
                       ("Filter On and the delay", dict(filt=ON, send=1.0), (8700, 9400)), ("Filter Delay", dict(filt=DELAY, send=1.0), (8700, 10900))):
    for ping in (0, 1):
        if tops[ping]:
            c = cost(ping, 0, **kw), cost(ping, 1, **kw)
            check(f"a block of {name}{', Ping-Pong' if ping else ''}: {c[0]:,} instructions stereo, {c[1]:,} one channel", c[0] <= tops[ping] and c[1] < .8 * c[0])
m.set(4, **DEFAULT)
for _ in range(3):
    m.clock += 9
    m.tick()
m.n = 0
m.call("pfx_tick", m.ENG, m.PF)
check("the tick of a project that no longer uses any", m.n < 60, f"{m.n} instructions")
finish()
