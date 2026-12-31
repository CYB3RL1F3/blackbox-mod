"""Stretch's Texture (2.12: stretch_dsp.c str_tx, clipspd.inc): whole firmware, noise at power-on, the transport on. Grains of the clip, two at a
time, each moved by a random part of Scatter.
- Speed x1, Scatter 0: the file itself, to the bit, once the first grain is over; the pitch stays whatever the Speed;
- any Grain Size and Scatter: the level of a tone and of noise stays the file's, no hole, no click, mono and stereo;
- the two knobs while it plays: heard, nothing stops; a Slicer's slices too, and off Texture again while one plays;
- the processor: a stereo clip costs what Cyclic costs, a third of Smooth at most."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from spdrig import *

SIZE, SCAT = 0x6F, 0x12C
NOISE = np.random.default_rng(5).uniform(-0.6, 0.6, L)


def mono(x):
    b = (np.clip(x, -1, 1) * 32767).round().astype("<i2").tobytes()
    b = b"WAVE" + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 16) + struct.pack("<4sI", b"data", len(b)) + b
    return b"RIFF" + struct.pack("<I", len(b)) + b


TX = {**CLIP, "stretch": 4, "beatcount": 1, "synctype": 0, "slices": [0]}      # (one slice a pass: nothing but Texture's own joints)
KIND = [("60 ms, Scatter 20 %, x1/2", "a.wav", {"clipspeed": 2}), ("10 ms, 20 %, x1/2", "a.wav", {"clipspeed": 2, "clipsize": 10}), ("200 ms, 100 %, x1/2", "a.wav", {"clipspeed": 2, "clipsize": 200, "clipscat": 1000}),
        ("60 ms, 100 %, x1/4, an octave up", "a.wav", {"clipspeed": 0, "clipscat": 1000, "pitch": 12000}), ("a mono file, x1/2", "m.wav", {"clipspeed": 2}), ("60 ms, 20 %, x2, an octave down", "a.wav", {"clipspeed": 7, "pitch": -12000}),
        ("noise, 60 ms, 20 %, x1/2", "n.wav", {"clipspeed": 2}), ("noise, 30 ms, 100 %, x2/3", "n.wav", {"clipspeed": 3, "clipsize": 30, "clipscat": 1000})]
PADS = {p: (k[1], {**TX, **k[2]}, []) for p, k in enumerate(KIND)}
PADS[8] = ("u.wav", {**TX, "clipscat": 0}, [])
PADS[9] = ("u.wav", {**TX, "cellmode": 2, "loopmode": 0, "synctype": 5, "slicersync": 1, "quantsize": 0, "beatcount": 2, "slices": [0, 6000, 12000, 18000]}, [])
for k, m in enumerate((4, 3, 1)):                            # Texture, Cyclic, Smooth: the worst rate, stereo
    PADS[10 + k] = ("n.wav", {**CLIP, "stretch": m, "beatcount": 1, "clipspeed": 2, "pitch": 12000}, [])
w = Clips({"a.wav": TONE, "m.wav": mono(sine(L, F0, 0.4)), "n.wav": wav(NOISE), "u.wav": UPWAV(L)}, PADS)
w.play()
w.run(20)


def level(x, n=960):
    m = len(x) // n
    return 20 * np.log10(np.sqrt((np.asarray(x[:m * n], float).reshape(m, n) ** 2).mean(1)) + 1e-9)


def heard(p, n=230):
    w.run(n, {0: lambda: w.note(60, p=p)})
    x = max((c[2] for c in spawns(w.got, p)), key=len)       # (one pass; at its end it turns back)
    x = x[:min(len(x) - 3000, 24000)]
    f = F0 * 2 ** (KIND[p][2].get("pitch", 0) / 12000)      # (the file's own bend, where an octave down has less)
    ref = 20 * np.log10(np.sqrt((NOISE ** 2).mean() if KIND[p][1] == "n.wav" else 0.08))
    e = level(x)
    bend = np.abs(np.diff(x, 2)).max() / (0.4 * (2 * np.pi * max(f, F0) / 48000) ** 2)
    return float(level(x, len(x))[0] - ref), float(e.min() - ref), float(e.max() - ref), hz(x[:14000]) / f, float(bend), all((g[7] == g[8]).all() for g in w.got), w.s.b.crashes


for p, k in enumerate(KIND):
    r = forked(heard, p)
    noise = k[1] == "n.wav"
    check(f"{k[0]}: the file's level, no hole, no click" + ("" if noise else ", its pitch"), len(r) == 7 and abs(r[0]) < 1.5 and r[1] > (-4 if noise else -6) and r[2] < 3.5 and r[5] and not r[6] and
          (noise or (abs(r[3] - 1) < 0.08 or KIND[p][2].get("clipsize") == 10) and r[4] < 26), r)


def itself():
    w.run(120, {0: lambda: w.note(60, p=8)})
    f = frames(np.concatenate([g[7] for g in w.got if g[1] == 8])[:9000])
    return [k for k in range(len(f)) if f[k] != k][:5]


r = forked(itself)
check("x1, Scatter 0: the file itself, to the bit", r == [], r)


def turned(p, note, at, n=200):
    w.run(n, {0: lambda: w.note(note, p=p), **{b: q if callable(q) else (lambda q=q: w.set(p, *q)) for b, q in at.items()}})
    g = [k for k in w.got if k[1] == p]
    b = {k[0] for k in g}
    x = np.concatenate([k[7] for k in g])
    return len(set(range(min(b), max(b) + 1)) - b), len(b), float(level(x[:len(x) // 2], 256).min()), hash(x.tobytes()), w.s.b.crashes


a, b = forked(turned, 0, 60, {}), forked(turned, 0, 60, {80: (SIZE, 15), 120: (SCAT, 1000), 160: (SIZE, 200)})
check("Grain Size and Scatter while it plays: heard, no block without the clip", a[0] == b[0] == 0 and a[1] == b[1] and a[3] != b[3] and b[2] > -22 and not b[4], (a, b))
hit = lambda: w.note(37, p=9)
a, b, c = (forked(turned, 9, 37, k, 60) for k in ({}, {20: (STRETCH, 1)}, {4: (STRETCH, 0), 6: hit}))
d, e = (forked(turned, 9, 37, {**k, 60: hit}, 100) for k in ({}, {20: (STRETCH, 1)}))
check("a Slicer's slice on Texture: the whole slice, another sound than Stock's; Stretch turned to Smooth while it plays: to its end as it was, the next one Smooth",
      a[0] == 0 and a[1] >= 47 and a[3] == b[3] and len({a[3], c[3]}) == 2 and c[1] >= 47 and d[3] != e[3] and d[0] == e[0] and not e[4], (a, b, c, d, e))


# ---- what it costs
def cost(p):
    w.count("str_read_b2")
    w.run(40, {0: lambda: w.note(60, p=p)})
    w.fn["str_read_b2"].clear()
    w.run(130)
    n = w.fn["str_read_b2"]
    return float(np.mean(n)), max(n)


tx, cy, sm = (forked(cost, p) for p in (10, 11, 12))
check("a stereo clip an octave up at x1/2: 11,000 instructions a read at most on average, 19,000 for the dearest, a third of Smooth",
      tx[0] < 11000 and tx[1] < 19000 and tx[0] < sm[0] / 3 and tx[1] < sm[1] / 3 and tx[0] < 1.15 * cy[0], (tx, cy, sm))
print(f"     Texture {tx[0]:.0f} (peak {tx[1]}), Cyclic {cy[0]:.0f} ({cy[1]}), Smooth {sm[0]:.0f} ({sm[1]})")
check("no crash, no wild read", not w.s.b.crashes and not w.s.b.wild, (w.s.b.crashes, w.s.b.wild[:3]))
done()
