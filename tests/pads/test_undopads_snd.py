"""UNDO on the Pads page while the pads play, measured on the sound (saveload.c sl_undo, clipgrp.c). Whole firmware (undorig.py,
clipgrprig.py), 250 BPM: a bar is 360 audio blocks. The old pads are a 150 Hz sine of every kind, what is loaded over them 400 Hz.

  group    a .clipgrp loaded over 10 pads that sound, then UNDO, against a LOAD of the old page's own file from the same instant: the
           old pads fade with no step above the playing ones', silence, then the pads that sounded start on the bar's own sample, the
           Clip by its Launch Quant; 150 Hz alone is heard; the same notes at the same samples as the LOAD's, and the same silence
  pad      a .clip loaded over a pad that sounds on its own output while 9 others play on another, then UNDO: the pad 400 Hz, then 150 Hz
           again, each time from a bar's own sample; the others' output is the same to the bit as in a run where nothing is loaded
  stop     a .clipgrp loaded while they play, the card with no room for the old pads: the load stops for the question (SL_E_NOUNDO), and
           every output is the same to the bit as in a run where nothing is loaded
Here: group; test_undopads_snd2.py: pad and stop.
The Wavetable pad's table is drawn before the notes start (130 blocks and GUI frames after the project load; all runs go on from there).
Without that the pad plays the last table drawn so far, and any file command, 2.8's .clip as well, puts the next ones off by some GUI
frames (wt_voice.c heap_cmd): its sound then differs between two runs, whether or not something is loaded beside it.
Not here: what comes back (test_undopads.py); the streams while the card is slow (the emulated card answers at once).
Written to catch: UNDO done in place, with no fade (group), at once instead of at the bar (both), on more pads than the .clip's own (pad).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import undorig as R
from undorig import *   # noqa: F401,F403
import cliprig as K
import clipgrprig as G

R.need("test_undopads_snd.py")
picked = sys.argv[1:] or ["group"]                        # noqa: F405  (scenes)
s.card.files.update({"a.wav": K.sine(LONG, 150), "b.wav": K.sine(LONG, 400), "bar.wav": K.sine(46080, 150), "bar2.wav": K.sine(46080, 400)})   # noqa: F405
X = project(BOOTED, [], 0x20, cc=False).decode()          # noqa: F405
load(X.encode())                                          # noqa: F405
s.settle(20)                                              # noqa: F405
RAW = re.sub(rb"<modsource [^>]*/>\s*", b"", G.gsave("raw")[1])   # noqa: F405
G.watch()
QUIET, OWN = (1, 3), (0, 0)
OLD = G.grid_of(RAW, "a.wav", 2).replace(b"m1.wav", b"a.wav").replace(b"m2.wav", b"a.wav")
NEW = G.grid_of(RAW, "b.wav", 2).replace(b"bar.wav", b"bar2.wav")
want = [rc for rc in ALLP if rc in KIND and rc != QUIET]   # noqa: F405


def ready(grp):
    """a project with these pads, the Wavetable's table drawn; the runs' G.playing goes on from here"""
    load(G.project_with(X, grp, {}).encode())             # noqa: F405
    s.settle(130)                                         # noqa: F405
    G.load = lambda x: None


def tone(z, f):
    z = z.reshape(-1)
    return float(abs(np.sum(z * np.hanning(len(z)) * np.exp(-2j * np.pi * f * np.arange(len(z)) / 48000))) / len(z))   # noqa: F405


def frames(n):
    """blocks, a GUI frame every 4"""
    for _ in range(n):
        step(gui=len(ROWS) % 4 == 0)                      # noqa: F405


def before():
    """the old pads sound, then the new ones over them"""
    got = G.playing(X, OLD, {}, {QUIET})
    r = G.over(NEW, 60, limit=2000)
    frames(400)
    z = K.bus_f(ROWS[-20:], 6)                            # noqa: F405
    return got, r["res"], (tone(z, 150), tone(z, 400))


def back(how):
    ROWS.clear(), K.POSL.clear(), MINE.clear()            # noqa: F405
    assert (R.press() if how == "undo" else G.STAT[G.gstart(OLD, "old.clipgrp")]) == "WAIT"
    res, ph = None, {}
    while not res or len(ROWS) < 700:                     # noqa: F405
        frames(1)
        q = G.cg()["phase"]
        if q or ph:
            ph.setdefault(q or "end", len(ROWS))          # noqa: F405
        res = res or K.result()
    z = K.bus_f(ROWS, 6)                                  # noqa: F405
    d = np.abs(np.diff(z.reshape(-1)))                    # noqa: F405
    return dict(end=G.STAT[res["status"]], ph=ph, z=z, notes=list(MINE), pos=list(K.POSL),   # noqa: F405
                play=[rc for rc in ALLP if K.pad_status(rc)["play"]], step=float(d[ph[G.FADE] * 128 - 128:(ph[G.CLOSE] + 2) * 128].max()),   # noqa: F405
                before=float(d[:ph[G.FADE] * 128].max()), crash=s.b.crashes)   # noqa: F405


def sc_group():
    ready(OLD)
    got, loaded, new = before()
    u, l = K.forked(back, "undo"), K.forked(back, "load")
    silent = lambda r: [int(i) for i in np.where(np.abs(r["z"]).max(axis=1) < 1e-6)[0][[0, -1]]]   # noqa: E731, F405
    last = u["z"][-25:]
    bar = [i for i in range(len(u["pos"])) if u["pos"][i] % 3840 < 10.7]
    check(f"group: {len(got)} pads sound, the .clipgrp over them: 400 Hz alone", got == want and loaded == "OK" and new[1] > 0.05   # noqa: F405
          and new[1] > 50 * new[0], (got, new))
    check("group: UNDO: the pads fade together, no step above the playing ones'", u["end"] == "OK" and u["step"] <= u["before"] * 1.05, (u["end"], u["step"], u["before"]))   # noqa: F405
    check(f"group: ... silence to the bar (blocks {silent(u)}), then a note each on the bar's own sample, the Clip by its Launch Quant", len(u["notes"]) == len(want) - 1   # noqa: F405
          and len({n[:2] for n in u["notes"]}) == 1 and u["notes"][0][0] + 1 in bar and silent(u)[1] - silent(u)[0] > 60
          and abs(silent(u)[1] - u["notes"][0][0]) <= 1, (u["notes"], bar, silent(u)))
    check("group: ... 150 Hz alone, the old pads, the same ones as after a LOAD of their file", tone(last, 150) > 0.02 and tone(last, 150) > 50 * tone(last, 400)   # noqa: F405
          and u["play"] == l["play"] and len(u["play"]) >= len(want) - 1, (tone(last, 150), tone(last, 400), u["play"], l["play"]))   # noqa: F405
    at = silent(l)[1]
    same = [bool((a == b).all()) for a, b in zip(u["z"][at:], l["z"][at:])]
    check("group: ... as a LOAD of the old page's file: the same notes at the same samples, the same silence, and from the bar the same sound to the bit",   # noqa: F405
          u["notes"] == l["notes"] and silent(u) == silent(l) and len(same) > 400 and all(same), (u["notes"][:2], l["notes"][:2], silent(u), silent(l), same.count(False)))
    print(f"   phases, UNDO {u['ph']}, LOAD {l['ph']}")
    check("group: no crash", not (u["crash"] or l["crash"]), (u["crash"], l["crash"]))   # noqa: F405


# ---- one pad
old = G.sub(OLD, OWN, lambda c: K.setp(c, outputbus=1))


def own():
    load(G.project_with(X, OLD, {}).encode())             # noqa: F405
    s.settle(20)                                          # noqa: F405
    return K.setp(K.save(OWN, "own")[1].replace(b"a.wav", b"b.wav"), outputbus=1)


def one(clip, grp=False):
    t = {}
    ROWS.clear(), MINE.clear()                            # noqa: F405
    if clip:
        assert K.load_start(OWN, clip, "n.clip") == WAIT  # noqa: F405
    if grp:
        s.card.files["n.clipgrp"] = NEW                   # noqa: F405
        with R.Full():
            t["stop"] = G.STAT[G.gstart(NEW, "n.clipgrp")]
            for _ in range(300):
                frames(1)
                r = K.result()
                if r:
                    t["stop"] = R.STAT[r["status"]], len(ROWS)   # noqa: F405
    while len(ROWS) < (400 if grp else 1300):             # noqa: F405
        frames(1)
        r = K.result()                                    # (asked in both runs)
        if clip and len(ROWS) >= 600 and "undo" not in t:   # noqa: F405
            t["undo"] = R.press()
        elif r:
            t["undone" if "undo" in t else "loaded"] = len(ROWS), G.STAT[r["status"]]   # noqa: F405
    return t, K.bus_f(ROWS, 6), K.bus_f(ROWS, 4), list(MINE), s.b.crashes, [bits(ROWS[i:i + 1]).tobytes() for i in range(400)]   # noqa: F405


def sc_pad():
    clip = K.forked(own)
    ready(old)
    G.playing(X, old, {}, {QUIET})
    a, b = K.forked(one, None), K.forked(one, clip)
    o = (np.abs(a[1] - b[1]).max(axis=1) > 0)                 # noqa: F405
    check(f"pad: 9 others play on another output while a .clip goes over a Sample pad and UNDO takes it back: their {len(o)} blocks are the same to the bit",   # noqa: F405
          not o.any() and np.abs(a[1]).max() > 0.1 and len(o) > 1250, (int(o.sum()), np.where(o)[0][:3], float(np.abs(a[1] - b[1]).max())))   # noqa: F405
    f = [[tone(b[2][i:i + 20], h) for h in (150, 400)] for i in (0, 560, len(b[2]) - 25)]
    notes = b[3]
    check("pad: ... its own output: 400 Hz after the load, 150 Hz after UNDO, each from a bar's own sample", b[0]["undo"] == "WAIT" and b[0]["loaded"][1] == b[0]["undone"][1] == "OK"   # noqa: F405
          and f[1][1] > 0.01 and f[1][1] > 20 * f[1][0] and f[2][0] > 0.01 and f[2][0] > 20 * f[2][1] and len(notes) == 2
          and notes[0][1:] == notes[1][1:] and (notes[1][0] - notes[0][0]) % 360 == 0 and notes[1][0] > b[0]["undone"][0], (b[0], f, notes))
    c = K.forked(one, None, True)
    check(f"stop: a .clipgrp that cannot keep the old pads, read while {len(want)} play: it stops ({c[0]['stop']}), 400 blocks of every output the same to the bit",   # noqa: F405
          c[0]["stop"][0] == "NOUNDO" and c[5] == a[5] and not c[3], (c[0], sum(x != y for x, y in zip(a[5], c[5]))))
    check("pad, stop: no crash", not (c[4] or a[4] or b[4]), (c[4], a[4], b[4]))   # noqa: F405


sc_group() if "group" in picked else sc_pad()
K.finish_file("test_undopads_snd.py")
