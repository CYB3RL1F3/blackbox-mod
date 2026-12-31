"""The side a note starts on when LFO 1 is on Reverse (2.11: revmod.c ahead): whole firmware, noise at power-on, FZ + DN, against
stock's waves worked out here on their own (revrig.py). LFO 1 is a note's own: it moves only with its note, from 0 (Key Trig), from where
the voice's last note left it, or from the song's place (Beat Sync); on many waves it is at 0 there and past a step some blocks later.
Nine waves x those three x slow and fast x Amount + and - x the row Off, On, one-shots and loops: each note is on the side its LFO is
going to from its first block, and turns where its wave says; none is started over. Two LFOs at once: their sum.
A note that still sounds as the pad's next one starts LFO 2 again keeps its side until the LFO is past a step; the row by hand and the
Mod Wheel turn it all the same, and a wave that begins past a step (Square) at once."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 5120
AMT, ROW, LOOP = (lambda p: 1000 - 2000 * (p & 1)), (lambda p: p >> 1 & 1), (lambda p: p >> 2 & 1)
pads = lambda more=(), **kw: {p: ("a.wav", {"loopmodes": LOOP(p), "samstart": 0, "samlen": N, "loopstart": 0, "loopend": N, "polymode": 0, "reverse": ROW(p),
                                            "lfoamount": 1000, "lforate": 200, "lfowave": 4, "lfobeatsync": 0, "lforatebeatsync": 2, "lfokeytrig": 1, **kw},
                                  [("reverse", "lfo1", 0, AMT(p)), *more]) for p in range(16)}
u = U({"a.wav": wav(sine(N))}, pads())
r = Starts(u, lambda p: 2, AMT, ROW, LOOP, N)
WAVE, RATE, SYNC, KEYTRIG = 8, 9, 0xC, 0xD


def table(w, x, drawn):
    """stock's: Saw goes down, RevSaw up, Square and Sqr+ start low, Sine is one; Random is what the voice drew last until its cycle is over"""
    if w in (4, 5):
        s = np.sin(x * 2 * np.pi / 4294967296.0)
        return s if w == 4 else .5 + .5 * s
    return lfo_wave((1, 0, 2, 3, 0, 0, 6, 7, 8)[w], (x + ((w in (6, 7)) << 31)) & 0xFFFFFFFF, drawn)


def notes(confs, sums=lambda p, look: 0.0):
    """confs: (wave, rate, key trig, beat sync) a pad. sums(p, blocks since the first look): what else is on it"""
    for p, (w, rate, key, sync) in enumerate(confs):
        for k, v in ((WAVE, w), (RATE, rate), (KEYTRIG, key), (SYNC, sync)):
            u.set(p, k, v)
        u.block()                                            # (the engine's queue holds a few)
    at, k, bad = {}, len(r.over), []

    def first():                                             # (before block 1: the voices have stepped once)
        for p in range(16):
            o = u.voices(p)[-1] + 0x4E8
            at[p] = (u.r32(o + 0x10) - u.r32(o + 0x14) * 128) % (1 << 32), u.r32(o + 0x14) * 128, u.rf(o + 0x3C)
    tr = r.play({1: first})[0]
    for p in range(16):
        w = confs[p][0]
        ph, st, drawn = at[p]
        if confs[p][2] and ph:
            bad.append((p, confs[p], "Key Trig does not start at 0", ph))
        look = np.arange(2, 3 + max(r.n, min((1 << 32) // st, 40000)), dtype=np.int64)    # (block 3's look sees its third value)
        s = table(w, ph + look * st, drawn)
        s = s * AMT(p) / 1000 + sums(p, look - 1)
        side = sides(s, ROW(p), r.n) if w not in (6, 7, 8) or abs(s[0]) > SMALL else [int(v > 0) if abs(v) > SMALL else ROW(p) for v in s[:r.n]]
        side = r.heard([side[0]] * 3 + side[:r.n - 3], LOOP(p))
        n = min(len(side), len(tr[p]))
        if w == 8:
            n = min(n, ((1 << 32) - ph) // st)
        if tr[p][:n] != side[:n] or (w != 8 and abs(len(tr[p]) - len(side)) > 1):
            bad.append((p, confs[p], hex(ph), hex(st), (len(tr[p]), len(side)), "".join(map(str, tr[p])), "".join(map(str, side))))
    return bad, len(r.over) - k


ALL = [(w, rate, *m) for m in ((1, 0), (0, 0), (1, 1), (0, 1)) for rate in (200, 900) for w in range(9)]
bad, again = [], 0
for i in range(18):
    b, o = notes([ALL[(p // 4 + 4 * i + (p % 4 * 18)) % 72] for p in range(16)])
    bad += b
    again += o
check("LFO 1, Key Trig, its voice's own way, Beat Sync, nine waves, slow and fast, + and -, the row Off and On: 288 notes, each on its side from its first block, for as long as it says",
      not bad and not again, (len(bad), again, bad[:3]))

more = ("reverse", "lfo2", 1, 600)
u.load(u.project(pads([more], lfo2wave=4, lfo2rate=6, lfo2trig=1)))
bad, again = [], 0
for i in range(2):
    b, o = notes([((p * 2 + i) % 5, (200, 900)[p >> 3], 1, 0) for p in range(16)],
                 lambda p, look: lfo_wave(4, (look * lfo_step(6)) & 0xFFFFFFFF) * .6)
    bad += b
    again += o
check("LFO 1 and LFO 2 at once: their sum's side", not bad and not again, (len(bad), again, bad[:3]))


# ---- an older note, as a new one starts LFO 2 again
KIND = (4, 8), (3, 8), (6, 8), (4, 0)                        # Sine, Tri+, Square of a beat (187.5 blocks), Sine of 32 bars
u.load(u.project({p: ("a.wav", {"loopmodes": 1, "samstart": 0, "samlen": N, "loopstart": 0, "loopend": N, "polymode": 3, "reverse": ROW(p), "lfo2wave": KIND[p >> 2][0],
                                "lfo2rate": KIND[p >> 2][1], "lfo2trig": 1}, [("reverse", "lfo2", 0, AMT(p)), ("reverse", "modwheel", 1, 1000)]) for p in range(16)}))
for _ in range(18):
    u.block()


def older(at, n=36, do={}):
    """a note of every pad, another at block `at`: the first one's side in each of the n blocks from there on"""
    o, first = {p: "" for p in range(16)}, {}
    for b in range(at + n):
        if b in (0, at):
            for p in range(16):
                u.note(60 + 4 * (b > 0), 100, p=p)
        do.get(b - at, lambda: 0)()
        u.block()
        if b == 0:
            first = {p: u.r32(u.voices(p)[0] + 8) for p in range(16)}
        for p in range(16):
            v = [v for v in u.voices(p) if u.r32(v + 8) == first[p]]
            if b >= at and v:
                o[p] += str(u.way(v[0]))
    return o


def says(at, n=36):
    """what the waves say: the side it has (block 1's look still sees the LFO before), from block 2 on the first value past a step"""
    o = {}
    for p in range(16):
        w, st, amt, row = KIND[p >> 2][0], lfo_step(KIND[p >> 2][1]), AMT(p) / 1000, ROW(p)
        of = lambda x: row if abs(x) <= SMALL else int(x > 0)
        x = lfo_wave(w, np.arange(at + n, dtype=np.int64) * st) * amt
        k = [of(v) for v in x[at - 2:at]]
        held = True
        for v in x[:n - 2]:
            held = held and abs(v) <= SMALL
            k.append(k[-1] if held else of(v))
        o[p] = "".join(map(str, k))
    return o


for at in (40, 130):                                         # (in the wave's upper half, in its lower)
    g, w = forked(older, at), says(at)
    check(f"an older note as another starts LFO 2 again, {at} blocks later: its side until the wave is past a step, a Square's at once", g == w, {p: (g[p], w[p]) for p in w if g[p] != w[p]})
row = lambda x: lambda: [u.set(p, REV, ROW(p) ^ x) for p in (12, 13, 14, 15)]
wheel = lambda x: lambda: [u.uc.mem_write(u.A(p) + 0x128, struct.pack("<f", x * (1 - 2 * int(AMT(p) > 0)))) for p in (12, 13, 14, 15)]
g = forked(older, 40, 20, {6: row(1), 10: row(0)}), forked(older, 40, 20, {6: wheel(1.0)})
to = {p: int(AMT(p) > 0) for p in range(12, 16)}
w = {p: str(to[p]) * 6 + str(1 - ROW(p)) * 4 + str(ROW(p)) * 10 for p in to}, {p: str(to[p]) * 6 + str(1 - to[p]) * 14 for p in to}
check("...held there, the row by hand and the Mod Wheel turn it in the next block", all(g[i][p] == w[i][p] for i in (0, 1) for p in to), (g, w))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
