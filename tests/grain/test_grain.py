"""A Granular pad's grain settings (2.12, grain.c), the sound against what it must equal, byte for byte. Whole firmware, noise at
power-on. (What each new knob does, clicks and the cost: test_grain_knobs.py.)
1. NOT USED: a Granular pad with none of it: CYBER2.11's bytes, never more instructions (its numbers, WAS: this script on its tree,
   python test_grain.py pin; the same with SCALE and GLIDE set alone, which do nothing alone).
2. NEUTRAL: a slot that adds nothing (Amount 0) makes the grains ours: the same bytes as without it, dense, sparse, scattered, backwards,
   looped, pitched, frozen by its Speed.
3. A SLOT IS THE KNOB: each of the twelve with MAC1 (at 100 %) adding to it = the knob turned up by as much."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from grainrig import *

PIN = sys.argv[1:] == ["pin"]
v = V({"n.wav": wav(noise(48000 * 4, 5))})


def cell(over, slots=()):
    return "n.wav", {**GP, **over}, list(slots)


def sound(u, ps, blocks, count=False):
    """a note on each pad: a digest every 40 blocks, the instructions of the same, the dearest block, the gate, the pads' marks"""
    m, h, digests, cost, top, some, last = u.meter() if count else [0], hashlib.sha256(), [], [], 0, False, 0
    for p in ps:
        u.post(ON, p, 60, 100)
    for b in range(blocks):
        a = m[0]
        o = u.block()
        some |= any(o)
        h.update(o)
        top = max(top, m[0] - a)
        if b % 4 == 3:
            u.gui()
        if b % 40 == 39:
            digests.append(h.hexdigest()[:10])
            cost.append(m[0] - last)
            last = m[0]
    assert some, "silence"
    return digests, cost, top, u.gate(), [u.r32(u.A(p) + 0x590) >> 30 & 1 for p in ps]


# ---- 1. not used
IDLE = {"mid": (1, {}, 240), "sparse, scattered, panned": (2, dict(graindensity=0, grainscat=700, grainpanrnd=500), 480),
        "35 %": (2, dict(graindensity=350, grainsizeperc=100, grainscat=300), 240),
        "tiny, dense, a window": (4, dict(graindensity=1000, grainsizeperc=0, gainssrcwin=300, grainpanrnd=800), 80),
        "SCALE and GLIDE alone": (1, dict(grainpitchmode=5, grainscanglide=800), 240)}
got = v.each([([cell(o)] * n, sound, nb, True) for n, o, nb in IDLE.values()])
if PIN:
    print("WAS =", {k: g[:3] for k, g in zip(IDLE, got)})
    sys.exit(0)
WAS = {"mid": (["9464450f47", "448466dca7", "2b67338953", "30034f3e63", "014534e84e", "f5df7aac62"],
               [2733280, 2850255, 2833076, 2821905, 2827003, 2836635], 75823),
       "sparse, scattered, panned": (["ccd088bb03", "2155447fd1", "6cf7709ec6", "b7359eac0c", "d2f4674d77", "f028b5e3e7", "27333c847e", "e22e9f38ba",
                                      "d3507e2859", "d8fc0feb0f", "1e9df03831", "931daa7e5a"],
                                     [2954441, 2979775, 2680101, 2486077, 2493142, 2503260, 2541119, 2345251, 2140342, 2141990, 2140302, 2141910], 81465),
       "35 %": (["e2c9156dbb", "456a727f72", "169d60478b", "2863a7f182", "f3607ea911", "cb5b2c796f"],
                [2951283, 2978921, 2964589, 2952469, 2957956, 2967946], 81315),
       "tiny, dense, a window": (["43a240a350", "d2ded76ece"], [6863954, 7013074], 183262),
       "SCALE and GLIDE alone": (["9464450f47", "448466dca7", "2b67338953", "30034f3e63", "014534e84e", "f5df7aac62"],
                                 [2730785, 2846592, 2829936, 2820087, 2826301, 2836635], 75731)}
for (name, (n, o, nb)), g in zip(IDLE.items(), got):
    w = WAS[name]
    check(f"not used, {name}: 2.11's bytes, {sum(g[1]) / nb:,.0f} instructions a block (2.11: {sum(w[1]) / nb:,.0f}), {g[2]:,} at most ({w[2]:,}), the gate shut",
          g[0] == w[0] and all(a <= b for a, b in zip(g[1], w[1])) and g[2] <= w[2] and g[3] == 0, (g, w))
if "gr_read" not in v.sym:
    check("this build has the grain settings (grain.c)", False)
    done()

# ---- 2. neutral
SAME = {"mid": ({}, 240), "sparse": (dict(graindensity=0), 600), "scattered": (dict(graindensity=300, grainsizeperc=100, grainscat=200), 240),
        "backwards": (dict(graindensity=700, reverse=1), 240), "Speed 0": (dict(grainreadspeed=0), 200),
        "Speed 170 %, looped": (dict(grainreadspeed=1700, loopmode=1, loopstart=20000, loopend=70000), 280), "pitched": (dict(pitch=5000, graindensity=800, grainsizeperc=300), 200)}
g = v.each([([cell(o, s)], sound, nb) for o, nb in SAME.values() for s in ([], [("grainlevelrnd", "velocity", 0, 0)])])
for k, name in enumerate(SAME):
    a, b = g[2 * k], g[2 * k + 1]
    check(f"a slot that adds nothing, {name}: the same bytes, our grains", a[0] == b[0] and (a[4], b[4]) == ([0], [1]), (a[0], b[0], a[4], b[4]))

# ---- 3. a slot is the knob
BASE = {**{n: 250 for n in TWELVE}, "grainsizeperc": 100, "graindensity": 450, "grainpitchmode": 1}
MORE = [("grainlevelrnd", "velocity", 2, 0)]
jobs = [([cell(BASE, MORE)], sound, 160)]
for n in TWELVE:
    high, by = (5, 571) if n == "grainpitchmode" else (BASE[n] + 250, 250)          # (57.1 % of the list's seven steps: from Semi to Minor)
    jobs += [([cell(BASE, [(n, "mod5", 0, by)] + MORE)], sound, 160), ([cell({**BASE, n: high}, MORE)], sound, 160)]
g = v.each(jobs, macros=(1000, 0, 0, 0))
for k, n in enumerate(TWELVE):
    a, b = g[1 + 2 * k:3 + 2 * k]
    still = n == "grainscanglide"                            # (nothing moves Scan here: no Glide is heard)
    check(f"{n}: the knob with MAC1's share on it = the knob turned up" + ("" if still else ", and not as without it"), a[0] == b[0] and (still or a[0] != g[0][0]), (a[0], b[0], g[0][0]))
done()
