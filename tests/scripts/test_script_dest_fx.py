"""SCRIPT on the settings that are no pad's (2.13; seqsrc.c, fxsend.c, fx34.c): the whole firmware (scrdestrig.py),
noise at power-on. A slot on a script beside one on a MOD SEQ that has the same values: the same to the bit, and heard;
with no file chosen yet as no slot.
  effects   the Delay and the Reverb; the knobs of FX 3 and FX 4, beside a macro at the script's value too
  macros    a macro's own slots
  sequence  a sequence's Step Len, Step Count, Transpose
    test_script_dest_fx.py [scene ..]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import seqrig
from scrdestrig import (DELAY, EQ, FX3, FX4, FX_CELL, MOD_SEQ, NO_FILE, NOTE, REVERB, SEQUENCE, SOURCE, fxcell, par,
                        run_scenes, scene, unit)

CRUSHER = ("fx3crush", "fx3drive", "fx3gain", "fx3bits")
FLANGER = ("fx4depth", "fx4feedback", "fx4rate", "fx4delay")
DELAY_SETTLES = 800                                         # the Delay goes to its own time slowly after a load


def heard_through(row, setting, code, blocks):
    """a slot on a setting of an effect, then a short sound through it -> its digests"""
    u.put_all(FX_CELL + row, setting if isinstance(setting, tuple) else (setting,), code)
    u.note(0)
    u.blocks(4)
    u.note(0, on=0)
    return [u.blocks(blocks // 8) for _ in range(8)]


def through(row, at):
    """a project with one pad that plays a short sound into this effect alone"""
    send = {DELAY: "fx1send", REVERB: "fx2send", FX3: "fx3send", FX4: "fx4send"}[row]
    x = u.project({0: (0, {**NOTE, "loopmodes": 0, "envrel": 0, send: 900}, [], 1)})
    u.load(fxcell(x, row, at))
    u.steps(10)


def each_heard(row, settings, beside, blocks):
    """a script on each setting beside another source at the same values -> (no file yet sounds as no slot, [(setting,
    the same to the bit, heard)])"""
    jobs = [(row, (), 0, blocks), (row, settings, NO_FILE, blocks)]
    jobs += [(row, setting, code, blocks) for setting in settings for code in (beside, SOURCE)]
    none, no_file, *plays = par(heard_through, jobs, 1)
    pairs = zip(settings, plays[::2], plays[1::2])
    return no_file == none, [(setting, script == other, script != none) for setting, other, script in pairs]


def beside_a_sequence(row, at, settings, blocks):
    """the Delay's, the Reverb's, FX 3's and FX 4's: a script that steps beside a MOD SEQ with the same steps"""
    through(row, at)
    if row == DELAY:
        u.blocks(DELAY_SETTLES)
    # The scripts begin at 0 and are still there when the slots are put: in a slot's first block a MOD SEQ still gives
    # 0, a script what it is at
    u.count_blocks()
    return each_heard(row, settings, MOD_SEQ | 1, blocks)


def beside_a_macro(row, settings):
    """FX 3's or FX 4's: a constant script beside MAC1 at the same value (and MAC1 on none of them)"""
    through(row, {"fx34s1": 1000})
    u.begin(0, "export default () => 0.6")
    u.mac(0, 600)
    u.steps(40)
    return each_heard(row, settings, u.source("mod5"), 160)


@scene
def effects():
    delay, reverb = {"delay": 20, "dealybeatsync": 0, "feedback": 300}, {"decay": 300, "damping": 200}
    jobs = {"the Delay": (beside_a_sequence, DELAY, delay, ("feedback", "delay"), 960),
            "the Reverb": (beside_a_sequence, REVERB, reverb, ("decay", "damping", "predelay"), 160),
            "FX 3": (beside_a_sequence, FX3, {"fx34s1": 1000}, CRUSHER, 160),
            "FX 4": (beside_a_sequence, FX4, {"fx34s1": 1000}, FLANGER, 160),
            "FX 3, a macro": (beside_a_macro, FX3, CRUSHER),
            "FX 4, a macro": (beside_a_macro, FX4, FLANGER)}
    out = []
    for name, (no_file, settings) in zip(jobs, par(lambda heard, *a: heard(*a), list(jobs.values()))):
        beside = "a macro at the script's value" if name.endswith("a macro") else "a MOD SEQ"
        out.append((f"{name}, {len(settings)} settings: a script to the bit as {beside}, each heard",
                    all(same and heard for _, same, heard in settings), settings))
        out.append(("... no file yet: as no slot", no_file, ""))
    return out


# ---- a macro's own slots, a sequence's settings
def macro_moved(code):
    """MAC1 moved by a slot of its own; it plays Pitch, Main+'s Cutoff and the send to FX 3 of pad 1"""
    u.put_all(FX_CELL + EQ, ("macro1",) if code else (), code)
    u.note(0)
    return [u.blocks(10) for _ in range(8)]


@scene
def macros():
    at = {**NOTE, "pfilter": 1, "pfcutoff": 100, "fx3send": 0}
    from_mac1 = [("pitch", "mod5", 0, 500), ("pfcutoff", "mod5", 0, 900), ("fx3send", "mod5", 0, 1000)]
    u.load(fxcell(u.project({0: (0, at, from_mac1, 1)}), FX3, {"fx34s1": 1000, "fx3crush": 700}))
    u.count_blocks()
    u.steps(10)
    none, no_file, sequence, script = par(macro_moved, [(0,), (NO_FILE,), (MOD_SEQ | 1,), (SOURCE,)])
    return [("a macro's own slot: a script to the bit as a MOD SEQ, heard", script == sequence != none,
             (script, sequence)), ("... no file yet: as no slot", no_file == none, "")]


FIRST_PATTERN = r'<cell row="0" column="0" layer="1" seqsublayer="0".*?</cell>'


def sequence_plays(setting, code):
    """a slot on a setting of the KEYS sequence on pad 1, played for a second"""
    if setting:
        u.put(SEQUENCE, setting, code, 600)
    u.steps(6)
    u.play()
    return [u.blocks(20) for _ in range(20)]


@scene
def sequence():
    settings = ("notesteplen", "notestepcount", "notetrans")
    keys = {"dispmode": 1, "seqplayenable": 1, "notesteplen": 8, "notestepcount": 5}
    layer = seqrig.lay(keys, [seqrig.note(k, pitch=48 + 3 * k) for k in range(16)])
    x = u.project({0: (0, {**NOTE, "loopmodes": 0, "envrel": 0}, [], 1)}).replace('globtempo="120"', 'globtempo="240"')
    u.load(re.sub(FIRST_PATTERN, lambda _: seqrig.cell_text(0, 0, 0, layer), x, count=1, flags=re.S))
    u.count_blocks()                                        # (at 0 when the slots are put: beside_a_sequence)
    jobs = [(None, 0)] + [(setting, code) for setting in settings for code in (MOD_SEQ | 1, SOURCE, NO_FILE)]
    none, *plays = par(sequence_plays, jobs)
    triples = zip(settings, plays[::3], plays[1::3], plays[2::3])
    got = [(setting, script == sequence, script != none, no_file == none)
           for setting, sequence, script, no_file in triples]
    return [("a sequence's Step Len, Step Count, Transpose: a script to the bit as a MOD SEQ, each heard; no file yet: "
             "as no slot", all(all(row[1:]) for row in got), got)]


if __name__ == "__main__":
    u = unit()
    run_scenes()
