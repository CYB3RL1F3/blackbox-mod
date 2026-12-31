"""Granular pads under a slow card and a rough hand (2.12, src/grain/grain.c). Whole firmware, noise at power-on.
1. SCAN OVER A MINUTE OF SOUND, the card giving each read 10.7 ms late, Freeze at 100 %, the note held: grains only read what the streamer
   has, so the sound never stops: a random place each 1/16, a sine a bar, a saw a beat. The same with that look taken out: it does.
2. 150 rounds of notes, turns, slots, copies, modes and projects on 8 pads, by a seed: no crash, no wild read, and with everything of
   ours at nothing every pad is stock's again and the gate is shut."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random

import padfxrig as Q
from grainrig import *

v = V({"long.wav": wav(sine(48000 * 60, 200.0, 0.5))})
LATE = dict(lfo2trig=0, lfo2offset=0, grainfreeze=1000, grainsizeperc=60, graindensity=700)


def scan(u, ps, look, blocks=500, late=4):
    p, = ps
    if not look:
        u.uc.mem_write(u.sym["gr_loaded"] & ~1, bytes.fromhex("01207047"))        # movs r0, #1; bx lr
        u.uc.ctl_flush_tb()
    u.latency(lambda: late)
    u.capture()
    u.post(ON, p, 60, 100)
    u.block()
    st = u.r32(u.r32(u.voices(p)[0] + 0xC) + 0x20)
    was, miss = u.r32(st + 0x8F70), []                       # the streamer's own count of reads it had nothing for
    for b in range(blocks):
        u.block()
        miss.append(u.r32(st + 0x8F70) - was)
        if b % 4 == 0:
            u.gui()
    y = np.concatenate([x for _, x in u.cap[1:]])
    e = np.sqrt(np.mean(y[: len(y) // 128 * 128].reshape(-1, 128) ** 2, 1))
    return miss[-1], miss[-1] - miss[19], float(np.mean(e[20:] < 0.02))


CASES = {"a random place each 1/16": dict(lfo2wave=8, lfo2rate=12), "a sine a bar": dict(lfo2wave=5, lfo2rate=6), "a saw a beat": dict(lfo2wave=0, lfo2rate=8, grainscan=500)}
job = lambda o, look: ([("long.wav", {**GP, **LATE, **o}, [("grainscan", "lfo2", 0, 500 if "grainscan" in o else 1000)])], scan, look)             # noqa: E731
g = v.each([job(o, 1) for o in CASES.values()] + [job(CASES["a sine a bar"], 0)])
for (name, _), (all_, late, silent) in zip(CASES.items(), g):
    check(f"Scan by LFO 2, {name}: after the note's first 53 ms {late} reads of nothing, {100 * silent:.1f} % of the blocks near silence", late == 0 and silent < 0.03, (all_, late, silent))
check(f"(without the look, the sine: {g[3][1]} reads of nothing, {100 * g[3][2]:.0f} %)", g[3][1] > 100 and g[3][2] > 0.2, g[3])

# ---- 2. rough
SEED, ROUNDS = (int(a) for a in (sys.argv[1:3] + ["7", "150"][len(sys.argv) - 1:]))
r = random.Random(SEED)
MORE = TWELVE + ["grainreadspeed", "reverse", "pitch", "samstart", "samlen", "loopstart", "loopend"]
GRAN = 4                                                     # the Mode message's list has ChopShop before it
SRC = ["velocity", "key", "env1", "lfo1", "lfo2", "lfo3", "modwheel", "mod1", "mod3", "mod5", "mod8", "lfo2"]
q = Q.Unit()
s = q.s
for i in range(3):
    s.card.files[f"g{i}.wav"] = wav(noise([96000, 700, 300000][i], i) * .5)


def params():
    a = {**GP, "lfo2rate": r.randrange(15), "lfo2wave": r.randrange(12), "lfo3rate": r.randrange(15), "lforate": r.randrange(1001), "lfoamount": 1000,
         "loopmodes": r.randrange(4), "samlen": 90000, "loopend": 60000, "reverse": r.randrange(2)}
    for n in TWELVE:
        if r.random() < .5:
            a[n] = r.randrange(8 if n == "grainpitchmode" else 1001)
    a["grainreadspeed"] = r.choice((0, 1000, 2000, r.randrange(2001)))
    a["pitch"] = r.choice((0, 12000, -24000, 24000, r.randrange(-24000, 24001)))
    return a


def slots():
    return [(d, r.choice(SRC), k, r.randrange(-1000, 1001)) for d in r.sample(MORE, r.randrange(8)) for k in r.sample(range(3), r.randrange(1, 3))][:12]


def pads():
    return {p: (3, params(), slots(), r.randrange(3)) for p in range(8)}


q.load(q.project(pads()))
peak = 0
for n in range(ROUNDS):
    p, k = r.randrange(8), r.random()
    if k < .35:
        s.pad_msg(0x42, p >> 2, p & 3, r.randrange(30, 90), r.randrange(1, 128))
    elif k < .55:
        s.pad_msg(0x43, p >> 2, p & 3, r.randrange(30, 90), 0)
    elif k < .75:
        i = r.randrange(12)
        s.call(q.sym["pf_ensure"] | 1, q.cell(p), ID[TWELVE[i]])
        q.msg(Q.SET, p, ID[TWELVE[i]], r.randrange(8 if i == 11 else 1001), steps=0)
    elif k < .8:
        s.call(q.sym["mac_set"] | 1, r.randrange(4), r.randrange(1001))
    elif k < .85:
        q.msg(Q.COPY, p, steps=0)
        q.msg(Q.PASTE, r.randrange(8), steps=0)
    elif k < .88:
        q.msg(Q.SET, p, Q.P_MODE, r.randrange(4), steps=r.randrange(3))
        q.msg(Q.SET, p, Q.P_MODE, GRAN, steps=0)
    elif k < .9:
        q.w16(q.cell(p) + 0x14, 0)                           # its slots off
    elif k < .91:
        q.load(q.project(pads()), steps=r.randrange(1, 60))
    q.steps(r.randrange(1, 6))
    peak = max(peak, float(np.abs(np.frombuffer(s.out(), dtype="<i4").astype("f8")).max()) / 2 ** 31)
    assert not s.b.crashes and not s.b.wild, (n, s.b.crashes, s.b.wild)
w = view(q)
check(f"seed {SEED}, {ROUNDS} rounds: no crash, no wild read, sound to {peak:.2f}", 0 < peak <= 1 and w.gate() & 16, (peak, w.gate()))
for p in range(8):
    q.w16(q.cell(p) + 0x14, 0)
    q.msg(Q.SET, p, Q.P_MODE, GRAN, steps=0)
    for i in OWN:
        if q.store(p).get(i):
            q.msg(Q.SET, p, i, 0, steps=1)
q.steps(400)
end = [(q.r32(w.A(p) + 0x590) >> 28, q.r32(w.A(p) + 0x5A4) >> 28, w.i32(w.A(p) + 0x58C)) for p in range(8)]
check("all of ours at nothing: every pad stock's, the gate shut", not w.gate() & 0x1C and all(a == b == 0 and 1 <= c <= 8 for a, b, c in end), (w.gate(), end))
check("no crash, no wild read", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
