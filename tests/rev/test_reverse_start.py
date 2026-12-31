"""The side a note starts on when an LFO that starts again with it is on Reverse (2.11: revmod.c ahead, rv_find, voices): whole
firmware, noise at power-on, FZ + DN; what each voice does, block by block, against the waves worked out here on their own (revrig.py
Starts). Many waves are at 0 as the note begins (Sine, Tri+, ExpUp), where the row says it, and past a step some blocks later. A
one-shot note that turns there ends there, 16 ms after its start: it begins on the side its slots are going to, and stays on it until
they are there.
- LFO 2 and 3: twelve waves x Retrig, Once x 32 bars, 1/32 x Amount + and - x the row Off, On x Loop None, Forward: the side in every
  block, and how long the note lasts, are what the wave says; none is started over (but Drift near 0, whose way the first block draws).
Offsets, Granular, small Amounts, Free, the hand: test_reverse_start2.py; LFO 1: test_reverse_start_lfo1.py; Clip and Slicer:
test_reverse_start_clip.py."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 5120                                                     # a one-shot: 40 blocks
LFO, AMT, ROW, LOOP = (lambda p: 2 + (p & 1)), (lambda p: 1000 - 2000 * (p >> 1 & 1)), (lambda p: p >> 2 & 1), (lambda p: p >> 3 & 1)
u = U({"a.wav": wav(sine(N))}, {p: ("a.wav", {"loopmodes": LOOP(p), "samstart": 0, "samlen": N, "loopstart": 0, "loopend": N, "polymode": 0, "reverse": ROW(p)},
                                    [("reverse", f"lfo{LFO(p)}", 0, AMT(p))]) for p in range(16)})
r = Starts(u, LFO, AMT, ROW, LOOP, N)
ALL = [(w, rate, t, 0) for t in (1, 2) for rate in (0, 14) for w in range(12)]
bad, again = [], 0
for i in range(24):
    b, o = r.round([ALL[(i + 24 * (p & 1)) % 48] for p in range(16)], zero=range(16) if i & 1 else ())
    bad += b
    again += o
check("LFO 2 / 3, Retrig and Once, every wave, 32 bars and 1/32, + and -, the row Off and On, Loop None and Forward: 384 notes, each on its side from its first block, for as long as it says",
      not bad and not again, (len(bad), again, bad[:3]))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
