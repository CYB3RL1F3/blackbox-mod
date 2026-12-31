"""SCRIPT on every setting that can follow a MOD SEQ (2.13; src/seqs/seqsrc.c, fxsend.c, revmod.c, fx34.c): the whole
firmware (scrdestrig.py), noise at power-on, the scripts read and run by the unit's own reader and engine.
  pads      each setting of each kind of pad: a slot on a script sounds to the bit as one on a MOD SEQ that has the
            same values, and not as none; with no file chosen yet as none, also where a script was before (on a grain's
            setting as a MOD SEQ that is not there: any slot there has the grains placed another way)
test_script_dest_fx.py: the effects, the macros, a sequence. test_script_dest_edits.py: slots changed under a note.
test_script_dest_moves.py: three slots, a project's, -48, the times, the needles. test_script_dest_cost.py: the cost.
NOT run: the unit's real time."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrdestrig import (DELAY, FX3, FX4, KINDS, MOD_SEQ, NO_FILE, NOTE, REVERB, SOURCE, fxcell, par, run_scenes, scene,
                        unit)

FILTER = ("pfcutoff", "pfres", "pfmode", "pfilter")
REPEATS = ("pdsend", "pdfeedback", "pdtime", "pddiv", "pdtype")
SENDS = ("fx1send", "fx2send", "fx3send", "fx4send")
VOICE = ("gaindb", "pitch", "panpos", "dualfilcutoff", "res", "envattack", "envrel")
LAYER = ("gaindb", "pitch", "panpos", "dualfilcutoff", "res")
GRAINS = ("grainsizeperc", "graindensity", "grainscat", "gainssrcwin", "grainpanrnd", "grainfreeze", "grainscan",
          "grainpitchrnd", "grainlevelrnd", "grainspacernd", "grainscanglide", "grainpitchmode", "grainreadspeed")
ENDS = ("samstart", "samlen", "loopstart", "loopend")
LFO1 = ("lforate", "lfoamount")
SETTINGS = {
    "Sample": VOICE + ENDS + LFO1 + FILTER + REPEATS + SENDS + ("reverse",),
    "Multisample": ("pitch", "dualfilcutoff", "pfcutoff", "fx2send"),
    "Granular": ("pitch", "dualfilcutoff", "pfcutoff", "fx3send") + GRAINS,
    "Wavetable": ("pitch", "dualfilcutoff", "panpos", "pdsend", "fx2send"),
    "Oscillator": ("pitch", "dualfilcutoff", "panpos", "pfres", "fx4send"),
    "Clip": LAYER + ("pfcutoff", "pdsend", "reverse", "clipsize", "clipscat", "fx2send", "fx3send"),
    "Slicer": LAYER + ("pfcutoff", "pdsend", "reverse", "actslice", "fx2send", "fx4send"),
}
AMOUNT = {"gaindb": -500, "samlen": -400, "loopend": -400, "dualfilcutoff": -700, "pfcutoff": -900, "envattack": 200,
          "pddiv": 100}
MORE = {"Clip": {"stretch": 4}, "Granular": {"graincount": 6, "grainsizeperc": 300, "graindensity": 600},
        "Sample": {"samstart": 0, "samlen": 3000, "loopstart": 500, "loopend": 2500, "loopmodes": 1, "pddiv": 0}}
# a setting that is heard only with another one elsewhere: a synced delay's time, the end of a sample that does not loop
BESIDE = {"pddiv": ("pdtype", 2), "samlen": ("loopmodes", 0)}
NOTHING = {"Granular": MOD_SEQ | 9}                         # {kind: what a script without its file is worth}; no slot
DELAY_SETTLES = 800                                         # the Delay goes to its own time slowly after a load
ZONE = """        <cell row="0" filename="\\\\Kit\\\\g2.wav" type="asset">
            <params asssrcrow="0" asssrccol="0" rootnote="60"/>
        </cell>
"""


def project(kind):
    """one pad of this kind, everything it has that a slot could move in use, the four effects too"""
    mode, settings, wav, _ = KINDS[kind]
    at = {**NOTE, "pfilter": 1, "pfcutoff": 700, "pfres": 300, "pdtype": 1, "pdsend": 300, "pdfeedback": 400,
          "pdtime": 3, "fx1send": 300, "fx2send": 300, "lforate": 700, "lfoamount": 300, "envrel": 300,
          "dualfilcutoff": -200, **settings, **MORE.get(kind, {})}
    x = u.project({0: (mode, at, [("pitch", "lfo1", 2, 60)], wav)})
    if kind == "Multisample":
        x = x.replace('        <cell type="song">', ZONE + '        <cell type="song">', 1)
    if kind == "Slicer":
        slices = "".join(f'<slice pos="{start}"/>' for start in range(0, 24000, 2000))
        x = x.replace("<slices/>", f"<slices>{slices}</slices>", 1)
    x = fxcell(x, DELAY, {"delay": 20, "dealybeatsync": 0, "feedback": 300})
    x = fxcell(x, REVERB, {"decay": 400})
    x = fxcell(x, FX3, {"fx34s1": 300, "fx3crush": 500})
    return fxcell(x, FX4, {"fx34s1": 300, "fx4depth": 700})


def note_with(kind, setting, *codes):
    """slots on settings of pad 1, on one source after the other, then a note held and let go -> its sound, a digest
    every four blocks"""
    _, _, _, key = KINDS[kind]
    if setting in BESIDE:
        name, value = BESIDE[setting]
        u.msg(0x6E, 0, u.ident(name), value)
    for code in codes:
        u.put_all(0, SETTINGS[kind] if setting is None else (setting,), code, AMOUNT)
    if kind in ("Clip", "Slicer"):                          # (they sound with the transport alone)
        u.play()
    u.key(0, key)
    held = [u.blocks(4) for _ in range(7)]
    u.key(0, key, on=0)
    return held + [u.blocks(4) for _ in range(3)]


def kind_of_pad(kind):
    u.load(project(kind))
    u.count_blocks()
    u.steps(20)
    if "fx1send" in SETTINGS[kind]:
        u.blocks(DELAY_SETTLES)
    nothing = NOTHING.get(kind, 0)
    jobs = [(kind, None, *codes) for codes in ((0,), (nothing,), (NO_FILE,), (SOURCE, NO_FILE), (SOURCE, nothing))]
    for setting in SETTINGS[kind]:
        jobs += [(kind, setting, MOD_SEQ | 1), (kind, setting, SOURCE)]
        if setting in BESIDE:
            jobs.append((kind, setting, 0))
    plays = {job[1:]: sound for job, sound in zip(jobs, par(note_with, jobs, 1))}
    differ, silent = [], []
    for setting in SETTINGS[kind]:
        sequence, script = plays[setting, MOD_SEQ | 1], plays[setting, SOURCE]
        if script != sequence:
            differ.append((setting, [a == b for a, b in zip(script, sequence)]))
        if script == plays.get((setting, 0), plays[None, 0]):
            silent.append(setting)
    no_file = [plays[None, *before, NO_FILE] == plays[None, *before, nothing] for before in ((), (SOURCE,))]
    return differ, silent, no_file


@scene
def pads():
    out = []
    for kind, (differ, silent, no_file) in zip(KINDS, par(kind_of_pad, [(k,) for k in KINDS])):
        out.append((f"{kind}, {len(SETTINGS[kind])} settings: a script to the bit as a MOD SEQ with its values",
                    not differ, differ))
        out.append(("... each of them heard", not silent, silent))
        out.append(("... on all of them no file yet: worth nothing, also where a script was", all(no_file), no_file))
    return out


if __name__ == "__main__":
    u = unit()
    run_scenes()
