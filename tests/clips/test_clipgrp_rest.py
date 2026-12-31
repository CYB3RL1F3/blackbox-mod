"""A .clipgrp loaded while everything plays: what is not a pad goes on (clipgrp.c cg_begin / cg_frame). Whole firmware
(cliprig.py), 250 BPM, 11 pads with something of every kind sounding, two sequences.

  rest     a grid of empty pads loaded over them. From the block its 16 are emptied in, every bus is bit-identical, in every block,
           to a run in which nothing is loaded and the same pads are only muted, by the Mixer's own parameter, at the same moment
           (and then stopped: a muted Clip of stock's is heard for 60 samples where its loop goes round): the FX 1 (delay) and
           FX 2 (reverb) tails go on. The two sequences send the same notes in the same blocks, the transport is at the same place
  cost     the audio task runs no instruction of clipgrp.c, before, in and after the exchange
Written to catch: the transport restarted with the new grid (rest).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp_rest")
s.card.files.update({"a.wav": K.sine(LONG, 150), "bar.wav": K.sine(46080, 400)})
X = project(BOOTED, [], 0x20, cc=False).decode()
load(X.encode())
s.settle(20)
RAW = re.sub(rb"<modsource [^>]*/>\s*", b"", G.gsave("raw")[1])
G.watch()
OLD = G.grid_of(RAW, "a.wav", 0, fx1send=200, fx2send=200)
SEQS = {(0, 0): G.seqxml((0, 0), [(q, 256 + 13, 0) for q in range(0, 16, 2)]),
        (0, 1): G.seqxml((0, 1), [(q, 0, 60) for q in range(1, 16, 2)], dispmode=1, seqpadmapdest=14)}
got = G.playing(X, OLD, SEQS)
check(f"{len(got)} pads sound", got == [rc for rc in ALLP if rc in KIND], got)
N = 130
IN_AUDIO, OURS = [0], []
_ab = s.audio_block


def ab(*a, **k):
    IN_AUDIO[0] += 1
    try:
        return _ab(*a, **k)
    finally:
        IN_AUDIO[0] -= 1


s.audio_block = ab
CGS = sorted(v & ~1 for n, v in e.sym.items() if n.startswith("cg_"))
end = min(v & ~1 for v in e.sym.values() if v & ~1 > CGS[-1])
uc.hook_add(UC_HOOK_BLOCK, lambda u, a, z, _: OURS.append((IN_AUDIO[0], a)), begin=CGS[0], end=end)
uc.ctl_flush_tb()


def muted_at(k, n):
    step(k)
    for rc in KIND:
        tcall(0x0804C59C, ENG, rc[0] << 8 | rc[1], 100, 1, 0, 0)
    step(9)
    for rc in KIND:
        tcall(0x0804C664, ENG, rc[0] << 8 | rc[1], 0)
        tcall(0x0804C59C, ENG, rc[0] << 8 | rc[1], 100, 1, 0, 0)
    step(n - k - 9, gui=False)
    return list(ROWS), list(SEQ_HITS), pos()


r = K.forked(lambda: dict(G.over(G.none_of(RAW), N), ours=(sum(1 for q, _ in OURS if q), len(OURS))))
ph = r["ph"]
k, out = ph[G.FADE], ph[G.CLOSE]
rows0, hits0, p0 = K.forked(muted_at, k, N)
ours = r["ours"]
A, B = G.bits(r["rows"][:N]), G.bits(rows0[:N])
diff = [i for i in range(N) if (A[i] != B[i]).any()]
tail = float(np.abs(K.bus_f(r["rows"], *range(8))[N - 20:N]).max())
print("   phases:", ph)
check(f"rest: loaded in {ph['end'] - k} blocks; every bus bit-identical to the run with the pads muted up to the block they are emptied in ({out}) and from the "
      f"next one to {N}, the FX tails still sounding ({tail:.4f})", r["res"] == "OK" and not r["crash"] and set(diff) <= {out - 1, out} and tail > 1e-5,
      (r["res"], r["crash"], ph, diff[:4], diff[-4:], len(diff), tail))
hits = [h for h in r["hits"] if h[0] < N]
check(f"rest: the two sequences' {len(hits)} notes in the same blocks, the transport at the same place", hits == [h for h in hits0 if h[0] < N] and len(hits) >= 6
      and r["pos"] == p0, (hits, hits0, p0, r["pos"]))
check(f"cost: of the {ours[1]:,} runs through clipgrp.c none is the audio task's", ours[0] == 0 and ours[1] > 100, ours)
K.finish_file("test_clipgrp_rest")
