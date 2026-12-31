"""The side a note starts on when an LFO that starts again with it is on Reverse (2.11: revmod.c ahead), the rest of
test_reverse_start.py's:
- Offsets of 25, 50, 75 and 100 % (50 and 100 % are a hair before the wave's jump: Square, Sqr+, Saw begin on the side they leave a block
  later), on every wave; Granular pads;
- Amounts of 0.8 % .. 5 %, where the sum is past a step late or not at all;
- Free, Offsets too: nothing is about to move: as the sum is at the note's first look, passing 0 the row; none is started over; an LFO
  that Once has stopped;
- held on its side while its LFO is on its way: the row turned by hand, or the Mod Wheel, turns it at once all the same."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 5120
LFO, ROW, LOOP = (lambda p: 2 + (p & 1)), (lambda p: p >> 2 & 1), (lambda p: p >> 3 & 1)
SMALLS = (8, 10, 13, 20, 35, 50, 8, 15)
W = [("reverse", "modwheel", 1, 1000)]


def project(amt, gran, more=lambda p: []):
    return {p: ("a.wav", {"loopmodes": LOOP(p), "samstart": 0, "samlen": N, "loopstart": 0, "loopend": N, "polymode": 0, "reverse": ROW(p), **({"cellmode": 3} if gran(p) else {})},
                [("reverse", f"lfo{LFO(p)}", 0, amt(p))] + more(p)) for p in range(16)}


def rounds(r, sets, **kw):
    bad, again = [], 0
    for c in sets:
        b, o = r.round(c, **kw)
        bad += b
        again += o
    return len(bad), again, bad[:3]


full = lambda p: 1000 - 2000 * (p >> 1 & 1)
u = U({"a.wav": wav(sine(N))}, project(full, lambda p: p in (1, 2, 4, 7, 8, 11, 13, 14)))
r = Starts(u, LFO, full, ROW, LOOP, N)
g = rounds(r, [[((p * 5 + i) % 12, 14 if i % 3 else 0, 0, (0, 250, 500, 730)[(p + i) % 4]) for p in range(16)] for i in range(3)])
check("Free: as its sum is, Offset and all; none is started over", g[:2] == (0, 0), g)
OFF = [(w, o) for o in (500, 1000, 250, 750) for w in range(12)]
g = rounds(r, [[(*(lambda c: (c[0], (14, 5, 0)[i % 3], 1 + (i + p) % 2, c[1]))(OFF[(p + 16 * i + i // 3 * 5) % 48]),) for p in range(16)] for i in range(9)])
check("Offsets of 25 .. 100 %, every wave, Sample and Granular: 144 notes on their side from their first block, for as long as it says", g[:2] == (0, 0), g)
g = rounds(r, [[((p + i) % 12, 14 if i & 1 else 0, 1 + (p >> 1 & 1), 0) for p in range(16)] for i in (1,)])
check("Offset 0, Granular beside Sample", g[:2] == (0, 0), g)
rounds(r, [[(4, 14, 2, 0)] * 16])
g = rounds(r, [[((p * 5) % 12, 14, 0, 250 * (p & 3)) for p in range(16)]])
check("Free, once Once has stopped it: it stays there", g[:2] == (0, 0) and all(u.r8(r.L(p) + 23) for p in range(16)), g)


# ---- held, and turned
def held():
    for p in range(16):
        r.put(p, (4, 0, 1, 0))                               # Sine, 32 bars: a step after 21 blocks
    for _ in range(18):
        u.block()
    row = lambda v: lambda: [u.set(p, REV, v) for p in range(16) if p & 8]
    wheel = lambda v: lambda: [u.uc.mem_write(u.A(p) + 0x128, struct.pack("<f", v)) for p in range(16) if not p & 8]
    return {p: "".join(map(str, t)) for p, t in r.play({6: row(1), 10: row(0), 14: row(1), 7: wheel(1.0), 11: wheel(0.0), 15: wheel(-1.0)})[0].items()}


u.load(u.project(project(full, lambda p: 0, lambda p: W)))
g = held()
way = lambda p: int(full(p) > 0)
want = {p: [way(p)] * 21 for p in range(16)}
for p in want:
    s = want[p]
    if p & 8:                                                # the hand: On (from 6), Off (from 10), On (from 14): it is held until the row is another
        first = 6 if not ROW(p) else 10
        s[first:] = [1 if 6 <= b < 10 or b >= 14 else 0 for b in range(first, 21)]
    else:                                                    # the wheel: far On, back at 0 (the row says it), far Off
        s[7:] = [1] * 4 + [ROW(p)] * 4 + [0] * 6
bad = {p: (g[p][:21], "".join(map(str, want[p]))) for p in want if len(g[p]) < 14 or g[p][:21] != "".join(map(str, want[p]))[:len(g[p])]}     # (turned back halfway, a one-shot is over sooner)
check("held on its side: the row by hand, and the Mod Wheel, turn it in the next block; then it is as its sum and its row say", not bad, bad)

small = lambda p: SMALLS[p >> 1] * (1 - 2 * (p >> 3 & 1) if p & 1 else 1)
u.load(u.project(project(small, lambda p: 0)))
r.amt = small
g = rounds(r, [[((4, 3, 10, 2, 5, 0, 9, 4)[(p + i) % 8], (14, 6, 0)[i % 3], 1 + (i >> 1 & 1), 0) for p in range(16)] for i in range(6)])
check("Amounts of 0.8 .. 5 %: the side the first step past 0 will be on, however late; never past one: the row", g[:2] == (0, 0), g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
