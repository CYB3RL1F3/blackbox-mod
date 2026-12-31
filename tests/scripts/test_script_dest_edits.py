"""SCRIPT on the settings, a slot changed under a held note (2.13; src/seqs/seqsrc.c, fxsend.c): the whole firmware
(scrdestrig.py), noise at power-on. The slot comes, its Amount is turned, it goes to another script, to none, to an LFO
and to the script again.
  same    beside MOD SEQs with the same values: every block the same to the bit. The slot comes and goes where both are
          at 0: in a slot's first block a MOD SEQ gives 0 or what the slot had before, a script 0 or what it is at
  clicks  at any value, on a tone, a script with no slot left at 0 as on the unit: around no edit a step between two
          samples that is greater than with MOD SEQs, no silent block
    test_script_dest_edits.py [scene ..]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import numpy as np

import revrig
from scrdestrig import FX_CELL, KINDS, MOD_SEQ, REVERB, SOURCE, STEPS, par, run_scenes, scene, unit

BEFORE = 20                                                 # blocks before the note: an edit comes in mid-step
# the edits: ("first" / "second" / another source, Amount, the blocks until the next)
EDITS = ((None, 0, 16), ("first", 700, 24), ("first", 300, 16), ("second", 300, 16), ("none", 0, 8),
         ("lfo1", 300, 16), ("first", 300, 24))
AT_ZERO = (4, 9, 11, 14)                                    # the steps in which the slot comes or goes
TWO = (STEPS, STEPS[::-1])
KEPT_AT_ZERO = [[0 if k in AT_ZERO else value for k, value in enumerate(steps)] for steps in TWO]
SEQUENCES, SCRIPTS = (MOD_SEQ | 1, MOD_SEQ | 2), (SOURCE, SOURCE + 1)
TOLERANCE = 0.02                                            # how much greater a step at an edit may be
TONE = 200.0


def edited(kind, setting, tables, first, second, let_go=False):
    """-> every block's sound, the quietest block's peak, the greatest step between two samples around each edit.
    let_go: the frames look which scripts have a slot (scr_slots, which the rig leaves out): one that has none on the
    pad is at 0 there. The Reverb's, at Amount 0, have them run on"""
    u.tables = [(steps, 8) for steps in tables]
    u.count_blocks()
    for slot, script in enumerate(SCRIPTS if let_go else ()):
        u.put(FX_CELL + REVERB, "damping", script, 0, slot)
    u.steps(BEFORE)
    if kind == "Clip":
        u.play()
    u.key(0, KINDS[kind][3])
    u.sounds.clear()
    codes, played, edits = {"first": first, "second": second}, [], []
    for source, amount, blocks in EDITS:
        if source:
            edits.append(len(played))
            u.put(0, setting, codes[source] if source in codes else u.source(source), amount)
        for _ in range(blocks):
            if let_go:
                u.look_at_slots()
            u.steps(1)
            played.append(u.sides()[0])
    peaks = [int(np.abs(block).max()) for block in played]
    steps = np.abs(np.diff(np.concatenate(played)))
    return u.sounds, min(peaks[4:]), [int(steps[128 * at - 1:128 * (at + 4)].max()) for at in edits]


def same_on(kind, settings):
    u.load(u.one_pad(kind, {"lforate": 700}))
    jobs = [(kind, setting, KEPT_AT_ZERO, *codes) for setting in settings for codes in (SEQUENCES, SCRIPTS, (0, 0))]
    got = par(edited, jobs, 1)
    bad = []
    for setting, (sequence, *_), (script, *_), (none, *_) in zip(settings, got[::3], got[1::3], got[2::3]):
        differ = [block for block, (a, b) in enumerate(zip(script, sequence)) if a != b]
        if differ or script == none:
            bad.append((setting, differ[:3], script == none))
    return bad


@scene
def same():
    jobs = [("Sample", ("pitch", "panpos", "dualfilcutoff", "pfcutoff", "pdsend", "fx3send", "reverse")),
            ("Granular", ("pitch", "graindensity")), ("Clip", ("pitch", "clipscat")), ("Wavetable", ("pitch",)),
            ("Oscillator", ("dualfilcutoff",))]
    bad = par(same_on, jobs)
    return [("a slot changed six times under a held note, 13 settings on 5 kinds of pad: every block to the bit as "
             "with MOD SEQs", not any(bad), bad)]


def clicks_on(setting):
    """one setting of a Sample that plays a tone -> the script's quietest block; at each edit its greatest step, and a
    MOD SEQ's, or the greatest of the tone left alone if that is more"""
    sends = {"fx3send": 300 if setting == "fx3send" else 0, "pdtype": int(setting == "pdsend")}
    u.load(u.one_pad("Sample", {"lforate": 700, "loopmodes": 0, **sends}))
    jobs = [("Sample", setting, TWO, *codes, True) for codes in (SEQUENCES, SCRIPTS, (0, 0))]
    (_, _, sequence), (_, quietest, script), (_, _, alone) = par(edited, jobs, 1)
    return setting, quietest, script, [max(step, *alone) for step in sequence]


@scene
def clicks():
    for k in range(4):
        u.s.card.files[f"g{k}.wav"] = revrig.wav(revrig.sine(96000, TONE))
    settings = ("pitch", "panpos", "pfcutoff", "pdsend", "fx3send")
    got = par(clicks_on, [(setting,) for setting in settings])
    bad = [play for play in got if not play[1] or any(a > b * (1 + TOLERANCE) for a, b in zip(play[2], play[3]))]
    return [(f"the same at any value, {len(settings)} settings: no edit with a step between two samples greater than "
             "with MOD SEQs, no silent block", not bad, bad)]


if __name__ == "__main__":
    u = unit()
    run_scenes()
