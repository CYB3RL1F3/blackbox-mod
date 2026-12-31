"""The side a Clip's note and a Slicer's slice start on when an LFO that starts again with the note is on Reverse (2.11: revmod.c
rv_side, ahead; stretch_dsp.c slip_read): whole firmware, noise at power-on, FZ + DN, the transport on, files whose every frame says where
it is, against the waves worked out here on their own (revrig.py). See test_reverse_start.py.
- twelve waves, Offsets, Retrig and Once, slow and fast, Amount + and -, the Clip's row Off and On, slices 1 and 4: from its first frame
  a slice is its own, or itself from its last frame down, never the one before it; a Clip the clip, or that from its last frame down;
  then each turns where the wave says; Clips that start at once (Launch Quant None) and ones that wait for their place in the bar;
- LFO 1, a note's own: its waves on both, Key Trig and not;
- a slice, a Clip, that still sounds as the pad's next note starts the LFO again: no turn while the LFO is on its way;
- a Clip held on its side while its LFO is on its way: the row by hand turns it at once all the same."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

LEN, N = 6000, 48000
BL, SLICE = 62, 45                                           # blocks; a slice is 46.9
SL = {**CLIP, "cellmode": 2, "synctype": 1, "slicersync": 0, "quantsize": 0, "playthru": 0, "slices": [k * LEN for k in range(8)]}
LFO, ROW = (lambda p: 2 + (p & 1)), (lambda p: int(p & 12 == 12))
AMT = lambda p: (1000 - 2000 * (p >> 1 & 1)) // (4 if p & 12 == 4 else 1)
u = Clips({"u.wav": UPWAV(N)}, {p: ("u.wav", {**({**CLIP, "quantsize": 8 - (p & 1)} if p & 8 else SL), **({"cliprev": 1} if ROW(p) else {})}, [("reverse", f"lfo{LFO(p)}", 0, AMT(p))]) for p in range(16)})
r = Starts(u, LFO, AMT, ROW, lambda p: 1, N)
u.play()
u.run(40)


def expected(p, conf, s, a, b, was):
    """the side in each block from s on, where the note begins (a Clip waits for its place in the bar): a read sees what the LFO is in its
    block, and it starts again in block 1. The first reads take the side from the one after them on"""
    w, rate, trig, off = conf
    st, d = lfo_step(rate), s + 4 if s else 2                # (started without a note: by its LFO 4 blocks on, and so for these 4)
    look = np.arange(d - 1, d + max(BL, (1 << 32) // st + 1), dtype=np.int64) * st
    ph = np.where(look >> 32 != 0, 0xFFFFFFFF, look) if trig == 2 or w in (8, 11) else look
    x = lfo_wave(w, (ph + off * 4294967) & 0xFFFFFFFF, a, b) * AMT(p) / 1000
    k = sides(x, ROW(p), BL) if w not in (6, 7, 8) or abs(x[0]) > SMALL else [int(v > 0) if abs(v) > SMALL else ROW(p) for v in x[:BL]]
    k = [k[0]] * (d - s) + k
    if w == 11 and s == 0:                                   # Drift: where it goes is drawn in the note's first block
        k[0] = ROW(p) if abs(was * AMT(p) / 1000) <= SMALL else int(was * AMT(p) > 0)
    return k, (1 << 32) // st - s if w in (8, 11) else BL


def differ(st, side, s=0):
    """what those reads say of the side in each block from s on: how many times, and how many are wrong (a turn's fade left out)"""
    turned = [i for i in range(1, len(side)) if side[i] != side[i - 1]]
    o = [side[at // 128 - s] == w for at, w in ways(st) if at // 128 - s < len(side) and not any(k <= at // 128 - s < k + 5 for k in turned)]
    return len(o), o.count(False)


def round_(confs, sl):
    """(each in a life of its own: no note before it)"""
    for p in range(16):
        r.put(p, confs[p])
    u.run(18)
    was, ab, bad = [u.rf(r.L(p) + 16) for p in range(16)], {}, []
    u.run(BL, {0: lambda: [u.note(60 if p & 8 else 36 + sl, 100, p=p) for p in range(16)], 3: lambda: ab.update({p: (u.rf(r.L(p) + 12), u.rf(r.L(p) + 16)) for p in range(16)})})
    seen = 0
    for p in range(16):
        st = streams(u.got, p)
        t0 = min(t["t0"] for t in st)
        s = t0 // 128
        side, upto = expected(p, confs[p], s, *ab[p], was[p])
        upto = min(upto, BL - s if p & 8 else SLICE)
        st = st if p & 8 else st[:1]
        lo, hi = (0, N) if p & 8 else (sl * LEN, sl * LEN + LEN)
        f = frames([t for t in st if t["t0"] == t0][0]["x"][:1])[0]
        if upto <= 0:
            continue                                         # (Random and Drift: other draws by then)
        n, wrong = differ(st, side[:upto], s)
        seen += n
        if wrong or f != (hi - 1 if side[0] else lo):
            bad.append((p, confs[p], s, f, "".join(map(str, side[:BL])), "".join(str(w) for at, w in ways(st) if at % 128 < 32)))
    return bad, seen


ALL = [(w, rate, t, o) for o in (0, 500, 1000, 250) for t in (1, 2) for rate in (0, 14, 8) for w in range(12)]
bad, seen = [], 0
for i in range(14):
    if i < 9:
        c = [ALL[(p * 5 + (p >> 2) * 18 + i * 8) % 72] for p in range(16)]           # Offset 0: every wave, rate and Trig, on both kinds of pad
    else:
        c = [ALL[72 + (p * 7 + (i - 9) * 16 * 5) % 216] for p in range(16)]
    b, n = forked(round_, c, (0, 3)[i & 1])
    bad += b
    seen += n
check("a slice and a Clip, on an LFO that starts again: from its first frame on the side the wave goes to, a slice from its own last frame; and it turns where the wave says",
      not bad and seen > 14 * 16 * 60, (len(bad), seen, bad[:3]))


# ---- LFO 1
WAVE, RATE, KEYTRIG = 8, 9, 0xD


def own(confs):
    """a note of each pad by its LFO 1: (wave, rate, key trig)"""
    for p, c in enumerate(confs):
        for k, v in zip((WAVE, RATE, KEYTRIG), c):
            u.set(p, k, v)
        u.run(1)
    u.run(4)
    at, bad, seen = {}, [], 0

    def first():
        for p in range(16):                                  # (its note's layer, the first: it has stepped once)
            o = u.part(p) + 0x350
            at[p] = (u.r32(o + 0x10) - u.r32(o + 0x14) * 128) % (1 << 32), u.r32(o + 0x14) * 128
    u.run(BL, {0: lambda: [u.note(60 if p & 8 else 36, 100, p=p) for p in range(16)], 1: first})
    for p, (w, rate, key) in enumerate(confs):
        ph, st = at[p]
        x = ph + np.arange(2, 3 + max(BL, min((1 << 32) // st, 40000)), dtype=np.int64) * st
        x = np.sin(x * 2 * np.pi / 2 ** 32) if w == 4 else lfo_wave({0: 1, 1: 0, 2: 2, 3: 3, 6: 6}[w], (x + ((w == 6) << 31)) & 0xFFFFFFFF)
        k = sides(x * (1000 - 2000 * (p >> 1 & 1)) / 1000, ROW(p), BL)
        st = streams(u.got, p)
        st = st if p & 8 else st[:1]
        n, wrong = differ(st, ([k[0]] * 2 + k)[:BL if p & 8 else SLICE])
        seen += n
        f = frames(st[0]["x"][:1])[0]
        if wrong or st[0]["t0"] >= 128 or (key and ph) or f != ((N if p & 8 else LEN) - 1 if k[0] else 0):
            bad.append((p, confs[p], hex(ph), f, wrong, n, "".join(map(str, k)), "".join(str(w) for at, w in ways(st) if at % 128 < 32)))
    return bad, seen


def lfo1():
    u.load(u.project({p: ("u.wav", {**({**CLIP, "quantsize": 8} if p & 8 else SL), "cliprev": ROW(p), "lfoamount": 1000, "lfobeatsync": 0},
                          [("reverse", "lfo1", 0, 1000 - 2000 * (p >> 1 & 1))]) for p in range(16)}))
    u.run(60)
    o = [forked(own, [((0, 1, 2, 3, 4, 6)[(p + i) % 6], (200, 900)[(p >> 2) + i & 1], 1 - i % 3 // 2) for p in range(16)]) for i in range(5)]
    return [b for x, _ in o for b in x], sum(n for _, n in o)


g = forked(lfo1)
check("LFO 1: the same", not g[0] and g[1] > 5 * 16 * 60, (len(g[0]), g[1], g[0][:3]))


def older():
    """a note of each pad, another 40 blocks later, Poly, the first one's release a long one: the sides of the first from there on"""
    u.load(u.project({p: ("u.wav", {**({**CLIP, "quantsize": 8} if p & 8 else SL), "cliprev": ROW(p), "envrel": 700, "polymode": 3, "lfo2wave": (4, 3)[p & 1], "lfo2rate": (8, 0)[p >> 2 & 1], "lfo2trig": 1,
                                    "slices": [k * 2 * LEN for k in range(4)]}, [("reverse", "lfo2", 0, 1000 - 2000 * (p >> 1 & 1))]) for p in range(16)}))
    u.run(60)
    u.run(70, {b: (lambda b: lambda: [u.note(60 if p & 8 else 36 + (b > 0), 100, p=p) for p in range(16)])(b) for b in (0, 40)})
    o = {}
    for p in range(16):
        st = streams(u.got, p)
        end = max(t["t0"] + len(t["x"]) for t in st if t["t0"] < 128) // 128
        o[p] = end, {w for at, w in ways([t for t in st if t["t0"] < 128]) if 38 <= at // 128 < end}
    return o


g = forked(older)
check("a slice and a Clip as the next note starts the LFO again: the older one is not turned", all(end == 70 and w == {1 - (p >> 1 & 1)} for p, (end, w) in g.items()), g)


def hand():
    """Sine of 32 bars: past a step from block 23 on; the row the other way from block 9 on, and back at 14"""
    for p in range(16):
        r.put(p, (4, 0, 1, 0))
    u.run(18)
    row = lambda on: lambda: [u.set(p, CREV, ROW(p) ^ on) for p in range(8, 16, 2)]
    u.run(BL, {0: lambda: [u.note(60, 100, p=p) for p in range(8, 16, 2)], 9: row(1), 14: row(0)})
    o = {}
    for p in range(8, 16, 2):
        to, row = int(AMT(p) > 0), ROW(p)
        o[p] = differ(streams(u.got, p), [to] * 9 + [1 - row] * 5 + [row] * 9 + [to] * (BL - 23))
    return o


g = forked(hand)
check("a Clip held on its side: the row by hand turns it at once, and back; then it is where its LFO is", all(n > 150 and not k for n, k in g.values()), g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
