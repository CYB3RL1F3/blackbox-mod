"""Clip Speed (2.12: clipspd.inc, clipspd.h, clipsel.c sel_setup): whole firmware, noise at power-on, the transport on.
- a project without it: not one of its functions runs, the launch included, and the gate of the audio block stays shut;
- x1/4 to x4 on every Stretch: a clip lasts its length / Speed, to the frame, pass after pass, on Sync's slices, at markers, without Sync;
- Stretch Stock is a tape (an octave down at x1/2), a model keeps the pitch; no hole, no click where two slices meet."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from spdrig import *

OURS = ("spd_tick", "spd_any", "spd_clip", "spd_slip", "spd_setup", "spd_own", "str_tx")


# ---- without it
def plain():
    pads = {p: ("a.wav", {**CLIP, "stretch": p % 4, "synctype": (5, 0, 6)[p % 3], "slices": [0, 9000, 15000]}, []) for p in range(4)}
    pads[8] = ("a.wav", {**CLIP, "cellmode": 2, "stretch": 3, "slices": [0, 9000, 15000]}, [])
    u = Clips({"a.wav": TONE}, pads)
    want, seen = {u.sym[k] & ~1: k for k in OURS if k in u.sym}, set()
    for a in want:
        u.uc.hook_add(UC_HOOK_CODE, lambda uc, at, *_: u.s.b.stage == "audio" and seen.add(want[at]), begin=a, end=a)
    u.uc.ctl_flush_tb()
    u.play()
    u.run(20)
    u.run(130, {0: lambda: [u.note(36 if p == 8 else 60, p=p) for p in pads], 60: lambda: u.set(2, 0x5C, 7000), 70: lambda: u.set(3, STRETCH, 1)})
    return u.gate(), sorted(seen), len(u.got) > 400, [k for k in OURS if k not in u.sym]


r = forked(plain)
check("Clips and a Slicer without it: the gate shut, none of its functions runs, the launch included", r == (0, [], True, []), r)


# ---- every Speed at once: ten Clips, Stock and the three models of 2.11 in turn
def every():
    u = Clips({"a.wav": TONE}, {k: ("a.wav", {**CLIP, "beatcount": 1, "stretch": k % 4, "clipspeed": k}, []) for k in range(10)})
    u.play()
    u.run(20)
    u.run(270, {0: lambda: [u.note(60, p=p) for p in range(10)]})
    o = []
    for p in range(10):
        s = spawns(u.got, p)
        far = max((c[2] for c in s), key=len)[256:-256]
        o.append((*off(s, L / X[p]), len(passes(s)), hz(far) if len(far) > 2200 else 0))
    return o, u.s.b.crashes, u.s.b.wild[:2]


o, cr, wild = forked(every)
bad = [(NAME[p], v) for p, v in enumerate(o) if v[0] > 1 or v[1] < 2 or v[2] < int(270 * 128 * X[p] / L)]
check("x1/4 to x4: every slice of every pass starts its place / Speed after the note, to the frame (up to 6 passes, no drift)", not bad and not cr and not wild,
      (bad, o, cr, wild))
bad = [(NAME[p], p % 4, v[3]) for p, v in enumerate(o) if v[3] and abs(v[3] / (F0 * (1 if p % 4 else X[p])) - 1) > (0.04 if p % 4 else 0.012)]
check("Stretch Stock: the pitch goes with the Speed; Smooth, Keyframe, Cyclic: it stays", not bad and sum(v[3] > 0 for v in o) >= 5, (bad, o))

# ---- one clip in every way it is cut
CUT = [0, 5000, 12500, 17750]
WAYS = [("Sync 1/16, Stock, x1/2", {"stretch": 0, "clipspeed": 2, "beatcount": 1}, 0, L, 48000), ("markers, Smooth, x1/2", {"stretch": 1, "clipspeed": 2, "synctype": 0, "slices": CUT}, 0, L, 48000),
        ("no Sync, Cyclic, x1/2", {"stretch": 3, "clipspeed": 2, "synctype": 6}, 0, L, 47744), ("markers, Stock, x2", {"stretch": 0, "clipspeed": 7, "synctype": 0, "slices": CUT}, 0, L, 12000),
        ("no Sync, Stock, x3/2", {"stretch": 0, "clipspeed": 6, "synctype": 6}, 0, L, 15744),
        ("half of it selected, Cyclic, x1/2", {"stretch": 3, "clipspeed": 2, "selstart": 6000, "selend": 18000, "selbeats": 1}, 6000, 12000, 48000)]
w = Clips({"a.wav": TONE}, {p: ("a.wav", {**CLIP, **k[1]}, []) for p, k in enumerate(WAYS)})
w.play()
w.run(20)


def cut(p):
    _, st, lo, n, want = WAYS[p]
    o = w.run(int(want * 1.02 / 128) + 30, {0: lambda: w.note(60, p=p)})
    s = spawns(w.got, p)
    at = passes(s, lo)
    return at, off(s, want, n, lo), smooth(o, s[0][0], F0 * (1 if st["stretch"] else X[st["clipspeed"]]), at), w.s.b.crashes


# the lowest level and the sharpest bend allowed: stock fades one slice into the next a little low (-2 dB, at x1 too); a model starts afresh at every slice, 2.11's too (a tone at x1 over twice its
# beats: Smooth -7 dB where two slices meet, Cyclic a bend of 26 at each of its own joints)
LIMIT = {0: (-3, 12), 1: (-7, 9), 3: (-7, 36)}
for p, k in enumerate(WAYS):
    r = forked(cut, p)
    lim = LIMIT[k[1]["stretch"]]
    check(f"{k[0]}: a pass lasts {k[4]} frames, each slice in its place; no hole, no click", len(r) == 4 and len(r[0]) > 1 and abs(r[0][1] - k[4]) <= 1 and r[1][0] <= 1 and
          r[2][0] > lim[0] and r[2][1] < lim[1] and not r[3], (r, lim))
check("no crash, no wild read", not w.s.b.crashes and not w.s.b.wild, (w.s.b.crashes, w.s.b.wild[:3]))
done()
