"""A .clipgrp that comes at an awkward moment (clipgrp.c cg_begin). Whole firmware (clipgrprig.py), 250 BPM: a bar is 360 audio
blocks.

  second   a second page loaded while the pads of the first still wait for their bar: the pads that sounded before both start at
           that bar with the second page's clips, a note each, at the same sample
  rec      while LIVE REC runs, a page is refused as busy and nothing of it is touched: the lanes the running take holds would be
           missing for the page's own takes. REC off again: the same page loads, all its 16 takes with it
  step     a pad that a playing sequence plays once a bar, on step 2: not started at the bar by the load, its own note does it
Written to catch: the bars that wait dropped with the pads' playing state (second); takes lost without a word (rec); a note of ours
for a pad a sequence plays (step).
Cases as arguments split the run.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

CASES = sys.argv[1:]
sys.argv[1:] = []
from clipgrprig import *   # noqa: E402,F401,F403
import clipgrprig as G     # noqa: E402
import cliprig as K        # noqa: E402

G.need("test_clipgrp_twice")
want = lambda n: not CASES or n in CASES   # noqa: E731
s.card.files.update({"a.wav": K.sine(LONG, 150), "b.wav": K.sine(LONG, 400), "bar.wav": K.sine(46080, 150), "bar2.wav": K.sine(46080, 400)})
X = project(BOOTED, [], 0x20, cc=False).decode()
load(X.encode())
s.settle(20)
RAW = re.sub(rb"<modsource [^>]*/>\s*", b"", G.gsave("raw")[1])
G.watch()
OLD = G.grid_of(RAW, "a.wav", 2).replace(b"m1.wav", b"a.wav").replace(b"m2.wav", b"a.wav")
NEW = G.grid_of(RAW, "b.wav", 2).replace(b"bar.wav", b"bar2.wav")
stat = lambda: [rc for rc in ALLP if K.pad_status(rc)["play"]]   # noqa: E731
bars = lambda: w32(w32(J3 + 8) + 0x718) & 0xFFFF   # noqa: E731


def second():
    got = G.playing(X, OLD, {}, {(1, 3)})
    r1 = G.gload(NEW)
    w1 = bars()
    r2 = G.gload(OLD, "y.clipgrp")
    w2, silent = bars(), stat()
    MINE = G.MINE
    MINE.clear()
    step(400, gui=False)
    step(4)
    return got, G.STAT[r1["status"]], w1, G.STAT[r2["status"]], w2, silent, stat(), list(MINE), list(s.b.crashes)


if want("second"):
    got, a, w1, b, w2, silent, after, mine, crash = K.forked(second)
    check("second: both pages load, the first one's pads wait for the bar", a == b == "OK" and w1 and len(got) > 8 and not crash, (a, b, hex(w1), len(got), crash))
    check("second: the same pads wait after the second", w2 == w1 and not silent, (hex(w1), hex(w2), silent))
    check("second: all the pads that sounded sound again a bar later", after == got, (got, after))
    check("second: a note each, at one sample", len(mine) == bin(w1).count("1") and len({m[:2] for m in mine}) == 1, mine)

L16 = [(rc, t) for rc in PADS if PADS[rc] not in ("Clip", "Slicer") for t in (0xC8, 0x11)] + [((0, 3), 0xC8), ((2, 1), 0xC8)]


def page16():
    load(project(BOOTED, L16[:16], 0x20, cc=False))
    s.settle(10)
    return G.gsave("s")[1]


def takes():
    return sorted(len(v) for v in re.findall(rb'src="(lv[^"]*)"', G.gsave("t")[1]))


def rec(page):
    pads = [(0, 0), (1, 3), (2, 0)]
    d = OLD
    for t in pads:
        d = G.sub(d, t, lambda c: K.with_take(c.encode(), 0xC8, "lv.").decode())
    load(G.project_with(X, d, {}).encode())
    s.settle(10)
    K.play()
    for t in pads:
        note(t)
    step(6)
    s.call(REC_BTN & ~1, CLK, 1, on="audio")
    step(3)
    for i in range(20):
        if i % 3 == 0:
            for k, t in enumerate(pads):
                knob_set(t, 0xC8, 100 + 20 * i + k)
        step(1)
    held, before = K.lane_states(), stat()
    r = G.gload(page)
    step(4)
    mid = stat(), K.lane_states(), G.cg()
    s.call(REC_BTN & ~1, CLK, 1, on="audio")
    step(60)
    r2 = G.gload(page)
    step(60)
    return G.STAT[r["status"]], held, before, mid, G.STAT[r2["status"]], takes(), list(s.b.crashes)


if want("rec"):
    page = K.forked(page16)
    n = sorted(len(v) for v in re.findall(rb'src="(lv[^"]*)"', page))
    a, held, before, mid, b, got, crash = K.forked(rec, page)
    check("rec: the page holds 16 takes, LIVE REC runs on three knobs", len(n) == 16 and n[0] > 2 and sum(map(bool, held)) == 3, (n, held))
    check("rec: refused as busy; the pads go on, the take too, nothing is left of the page", a == "BUSY" and mid[0] == before and mid[1] == held
          and mid[2] == dict(phase=0, full=0, give=0, lanes=0), (a, before, mid))
    check("rec: REC off: it loads, with every take whole", b == "OK" and got == n and not crash, (b, n, got, crash))


def stepped():
    G.playing(X, OLD, {(0, 0): G.seqxml((0, 0), [(2, 256, 0)])}, set())
    r = G.over(NEW, 420)
    return r["res"], r["ph"], r["mine"], [h for h in r["hits"] if h[0] > r["ph"]["end"]], stat(), r["crash"]


if want("step"):
    res, ph, mine, hits, after, crash = K.forked(stepped)
    check("step: the other pads start at the bar, not this one", res == "OK" and len(mine) > 6 and all(m[2] != 0 for m in mine) and not crash, (res, mine, crash))
    check("step: its sequence's own note comes after the bar and plays it", len(hits) > 0 and mine and hits[0][0] > mine[0][0] and (0, 0) in after, (hits, mine[:1], after))
K.finish_file("test_clipgrp_twice")
