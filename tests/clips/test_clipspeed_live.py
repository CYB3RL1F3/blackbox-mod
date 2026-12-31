"""Clip Speed turned by hand (2.12: clipspd.inc spd_own, seqsrc.c tick_mac): whole firmware, noise at power-on, the transport on.
- heard at the next block, on every Stretch: the bar the clip is in stays its bar, the sound never stops, no click; back at x1 too;
- the length the Song hears (message 0x8d) goes with it; the pads beside it: the same bytes;
- Reverse, a new tempo, PLAY again, a first marker that is not the file's start."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from spdrig import *

w = Clips({"a.wav": TONE, "u.wav": UPWAV(L)}, {
    0: ("a.wav", {**CLIP, "beatcount": 1}, []), 1: ("a.wav", {**CLIP, "beatcount": 1, "stretch": 1}, []), 2: ("a.wav", {**CLIP, "stretch": 1, "beatcount": 1}, []),
    3: ("u.wav", {**CLIP, "stretch": 0, "synctype": 6, "cliprev": 1000}, []), 4: ("u.wav", {**CLIP, "stretch": 3, "beatcount": 1}, []), 5: ("u.wav", {}, []),
    6: ("a.wav", {**CLIP, "beatcount": 1, "synctype": 0, "slices": [5000, 12500, 17750]}, [])})
w.play()
w.run(20)                                                    # (no pad has a Speed until it is turned)


def silent(p, n):
    """the blocks, from its launch (Quant) on, in which pad p is not read"""
    b = {g[0] for g in w.got if g[1] == p}
    return len(set(range(min(b), n)) - b)


# ---- turned while it plays, and what is beside it
def live(turn, n, side, p=0):
    """turn: {block: Speed} on pad p; side: with two other pads"""
    told = []
    w.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: told.append(struct.unpack("<8i", uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 32))), begin=0x0809CAF0, end=0x0809CAF0)
    w.uc.ctl_flush_tb()
    at = {0: lambda: [w.note(60, p=p) for p in ((p, 4, 5) if side else (p,))]}
    for b, v in turn.items():
        at[b] = lambda v=v: w.set(p, SPEED, v)
    o = w.run(n, at)
    s = spawns(w.got, p)
    others = hash(b"".join(g[7].tobytes() for g in w.got if g[1] in (4, 5)))
    holes = silent(p, n)
    w.steps(8)
    return passes(s), holes, smooth(o, s[0][0], F0, passes(s)), others, told, w.s.b.crashes, w.gate()


for p, k in ((0, "Stock"), (1, "Smooth")):
    at, holes, (hole, bend), _, told, cr, g = r = forked(live, {100: 2, 480: 7, 600: 5}, 1000, 0, p)
    near = max(min(a % 12000, 12000 - a % 12000) for a in at)
    check(f"Stretch {k}, x1/2, x2, x1 while it plays: read at every block, on its bars still, without a hole or a click", not holes and not cr and near <= 1 and
          hole > (-7 if p else -3) and bend < 12, r)
    check(f"{k}, back at x1: a pass is the clip's length again", at[-1] - at[-2] == L, at)
ticks = [t for m in told for t in m]
check("the Song hears its new length: 1,920 ticks at x1/2, 480 at x2, 960 at x1", all(t in ticks for t in (1920, 480, 960)), told)
a, b = forked(live, {}, 150, 1), forked(live, {60: 2, 100: 9}, 150, 1)
check("the pads beside it: not a sample changed", a[3] == b[3] and a[0] != b[0], (a[3], b[3], a[0], b[0]))


# ---- Reverse, another tempo, PLAY again
def more(p, speed, n, at, lo=0):
    w.set(p, SPEED, speed)
    w.run(n, {0: lambda: w.note(60, p=p), **at})
    s = spawns(w.got, p)
    return passes(s, lo), silent(p, n), s[0][0], [float(v) for v in np.diff(np.round(s[0][2][300:1500] * 32768))[:400]], w.s.b.crashes


r = forked(more, 3, 7, 40, {})
check("Reverse at x2, Stretch Stock: the file backwards, two frames a frame", sum(v == -14 for v in r[3]) > 380 and not r[4], (r[3][:8], r[4]))
at, holes, t0, _, cr = forked(more, 2, 2, 560, {200: lambda: tempo(w, 90.0)})
done_ = 25600 - t0                                          # (at 120: 200 blocks of its 48,000 frames; the rest at 90)
want = done_ + (48000 - done_) * 120 / 90
check("another tempo while it plays: its bars go with the clock, no block without it", len(at) > 1 and abs(at[1] - want) < 200 and not holes and not cr, (at, want, holes, cr))
at, holes, t0, _, cr = forked(more, 2, 2, 600, {200: lambda: again(w)})
check("PLAY again while it plays: it goes on, its next pass on the clock's grid", len(at) > 1 and not holes and not cr, (at, holes, cr))


def after():
    """at x1, PLAY again (the clock is at 0 again), then x1/2: where it was in its pass, and where the new speed takes it up"""
    w.run(300, {0: lambda: w.note(60, p=0), 150: lambda: again(w), 240: lambda: w.set(0, SPEED, 2)})
    s = spawns(w.got, 0)
    now = 240 * 128 - max(t for t, pos, _ in s if pos == 0 and t < 240 * 128)
    return now, [pos for t, pos, _ in s if t == 240 * 128], silent(0, 300), w.s.b.crashes


r = forked(after)
check("...at x1, PLAY again, then turned to x1/2: from the bar it is in, half as far", len(r) == 4 and len(r[1]) == 1 and abs(r[1][0] - r[0] / 2) < 100 and not r[2] and not r[3], r)
at, holes, t0, _, cr = forked(more, 6, 2, 640, {}, 5000)
check("a first marker at frame 5,000: a pass is the rest of the clip / Speed, as stock's own", at == [0, 38000, 76000] and not holes and not cr, (at, holes, cr))


# ---- its place on the clock, whatever was turned just before
def turned(bpm, b):
    """x2 for the first time at block b (0: before the note), the tempo turned at block 300: its later passes' first frames"""
    if not b:
        w.set(0, SPEED, 7)
    w.run(520, {0: lambda: w.note(60, p=0), 300: lambda: tempo(w, bpm), **({b: lambda: w.set(0, SPEED, 7)} if b else {})})
    return [int(t) for t, pos, _ in spawns(w.got, 0) if pos == 0 and t > 400 * 128], w.s.b.crashes


for bpm, b in ((90.0, 302), (174.0, 303)):
    r, v = forked(turned, bpm, b), forked(turned, bpm, 0)
    check(f"Speed turned for the first time {b - 300} blocks after a new tempo ({bpm:.0f}): on the clock, as if it had been set before", len(r[0]) >= 1 and
          len(r[0]) == len(v[0]) and all(abs(x - y) <= 2 for x, y in zip(r[0], v[0])) and not r[1] and not v[1], (r, v))


def back():
    w.run(1000, {0: lambda: w.note(60, p=0), 350: lambda: w.set(0, SPEED, 7), 700: lambda: w.set(0, SPEED, 5)})
    return passes(spawns(w.got, 0))


r = forked(back)
check("x2, then x1 again from the middle of a beat: on the beats it was launched on, not half a beat beside", r[-1] - r[-2] == L and all(x % L == 0 for x in r if x > 700 * 128), r)


def slices():
    w.set(0, SPEED, 2)
    w.run(560, {0: lambda: w.note(60, p=0), 300: lambda: tempo(w, 90.0)})
    s = spawns(w.got, 0)
    return [int(t - s[0][0]) for t, _, _ in s], 300 * 128 - int(s[0][0])


r = forked(slices)                                          # (x1/2 at 120: a slice in 12,000 frames; at 90: 16,000)
want = [0, 12000, 24000, r[1] + (36000 - r[1]) * 4 / 3, r[1] + (36000 - r[1]) * 4 / 3 + 16000]
check("another tempo: the very next slice is the new clock's", len(r[0]) >= 5 and all(abs(x - y) < 40 for x, y in zip(r[0], want)), (r, want))
check("no crash, no wild read", not w.s.b.crashes and not w.s.b.wild, (w.s.b.crashes, w.s.b.wild[:3]))
done()
