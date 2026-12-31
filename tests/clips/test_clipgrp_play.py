"""A .clipgrp loaded over 11 pads that sound, measured on the sound (clipgrp.c). Whole firmware (cliprig.py), 250 BPM: a bar is
360 audio blocks. The old grid is a 150 Hz sine of every kind, one pad with Saturation, one with a delay of its own; the new
one 400 Hz. Two sequences: PADS notes on one pad, KEYS notes with another as the Play Pad.

  fade     the old pads together: no step in the output above those they make playing; silent within 52 blocks, not under 48 (one
           rings on behind its mute: Saturation's DC blocker), and nothing of them after it, their delays' repeats neither
  start    the pads that sounded: all at the bar's own sample, a note each, the Clip by its Launch Quant in the same block; a pad
           that did not sound, a Gate pad: none; the two pads the sequences play: none of ours, their next note plays the new WAV;
           a muted pad: muted, and started like the others
  after    the new grid alone is heard (400 Hz)
Written to catch: the pads unmuted one by one as they are put in (start); the mutes not kept (start).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp_play")
s.card.files.update({"a.wav": K.sine(LONG, 150), "b.wav": K.sine(LONG, 400), "bar.wav": K.sine(46080, 150), "bar2.wav": K.sine(46080, 400)})
X = project(BOOTED, [], 0x20, cc=False).decode()
load(X.encode())
s.settle(20)
RAW = re.sub(rb"<modsource [^>]*/>\s*", b"", G.gsave("raw")[1])
G.watch()
QUIET, MUTED, GATED, SEQP, SEQK, SAT, DLY = (1, 3), (2, 1), (2, 0), (0, 0), (2, 2), (1, 1), (1, 2)
idx = lambda rc: rc[0] * 4 + rc[1]   # noqa: E731
OLD = G.grid_of(RAW, "a.wav", 2).replace(b"m1.wav", b"a.wav").replace(b"m2.wav", b"a.wav")
OLD = G.sub(OLD, GATED, lambda c: K.setp(c, samtrigtype=1))
OLD = G.sub(OLD, SAT, lambda c: K.setp(c, overdrive=700))
OLD = G.sub(OLD, DLY, lambda c: K.setp(c, pdsend=700, pdfeedback=800))
NEW = G.grid_of(RAW, "b.wav", 2).replace(b"bar.wav", b"bar2.wav")
NEW = G.sub(NEW, (0, 3), lambda c: K.setp(c, outputbus=1))   # two of them alone on an output: a Slicer, an Oscillator
NEW = G.sub(NEW, (1, 1), lambda c: K.setp(c, outputbus=0))
SEQS = {(0, 0): G.seqxml((0, 0), [(q, 256 + idx(SEQP), 0) for q in range(0, 16, 2)]),
        (0, 1): G.seqxml((0, 1), [(q, 0, 60) for q in range(1, 16, 2)], dispmode=1, seqpadmapdest=idx(SEQK))}
got = G.playing(X, OLD, SEQS, {QUIET})
want = [rc for rc in ALLP if rc in KIND and rc != QUIET]
check(f"{len(got)} pads sound", got == want, got)
uc.mem_write(SCR + 0xA00, struct.pack("<HHIHHIII", 0x44, 0, K.KEY_TAG, K.pid(MUTED), 0, 0, 0, 0))
tcall(0x080A1718, K.APP, SCR + 0xA00)
step(20)
ROWS.clear()

p0 = pos()
r = G.over(NEW, 336)                                      # to 20 blocks after the next bar
ph, rows = r["ph"], r["rows"]
k, out, end = ph[G.FADE], ph[G.CLOSE], ph["end"]
print(f"   phases: {ph}: {end - k} blocks from the first muted one to the unmute; the sequences' notes: {[(h[0], hex(h[2])) for h in r['hits']]}")
z = K.bus_f(rows, 6).reshape(-1)
d = np.abs(np.diff(z))
pk = np.stack([np.abs(K.bus_f(rows, q)).max(axis=1) for q in range(8)], 1).max(axis=1)
BAR = [i for i in range(len(rows)) if POSL[-len(rows) + i] <= 7680 < POSL[-len(rows) + i] + 10.7]
check("fade: the sine of 11 pads faded together: no step above the playing ones'", r["res"] == "OK" and float(d[k * 128 - 128:(out + 2) * 128].max()) <= float(d[:k * 128].max()) * 1.05,
      (r["res"], float(d[:k * 128].max()), float(d[k * 128 - 128:(out + 2) * 128].max())))
check(f"fade: silent {out - k + 1} blocks after it began, until the pads are unmuted: no repeat of the old pads' delay", 48 <= out - k <= 52 and pk[out + 2:end - 1].max() < 1e-6
      and pk[:k].min() > 0.05, (out - k, float(pk[out + 2:end - 1].max()), float(pk[:k].min())))
quarter = [i for i in range(end - 1, len(rows))]
mine = r["mine"]
due = sorted(rc[0] << 8 | rc[1] for rc in want if rc not in (GATED, SEQP, SEQK, (0, 2)))
check(f"start: a note each for the {len(due)} pads that sounded and wait for the bar, all at the same sample of the same block",
      sorted(m[2] for m in mine) == due and len({m[:2] for m in mine}) == 1, (mine, due))
check(f"start: ... the bar's block {BAR}", len(BAR) == 1 and mine and mine[0][0] == BAR[0], (mine[:2], BAR))
on = lambda q, a: next((i for i in range(a, len(rows)) if np.abs(K.bus_f(rows[i:i + 1], q)).max() > 1e-6), None)   # noqa: E731
a4, a2 = on(4, end), on(2, end)
check("start: heard: a Slicer and an Oscillator alone on their outputs, in that block, not before", a4 == a2 == BAR[0], (a4, a2, BAR))
play = {rc: K.pad_status(rc)["play"] for rc in ALLP}
none = [GATED, QUIET] + [rc for rc in ALLP if rc not in KIND]
check("start: a Gate pad, one that did not sound, the empty ones: silent, the others play", all(bool(play[rc]) == (rc not in none) for rc in ALLP), play)


def tone(z, f):
    return float(abs(np.sum(z * np.hanning(len(z)) * np.exp(-2j * np.pi * f * np.arange(len(z)) / 48000))) / len(z))


nxt = [h for h in r["hits"] if h[0] >= end]
f = [(tone(z, 400), tone(z, 150)) for z in (K.bus_f(rows[i:i + 12], 6).reshape(-1) for i in range(nxt[0][0] + 1, BAR[0] - 13, 12))]
check(f"start: the pads the two sequences play: from the next note on ({nxt[0][0] - end} blocks after the unmute) the new WAV", len(f) > 6 and all(a > 0.01 and a > 20 * b for a, b in f), (nxt[:4], f))
check("start: the muted pad is muted (app), the others are not", [rc for rc in ALLP if K.pad_status(rc)["muted"]] == [MUTED])
K.finish_file("test_clipgrp_play")
