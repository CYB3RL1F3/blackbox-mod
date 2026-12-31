"""SCRIPT on the settings, what it costs (2.13; src/seqs/seqsrc.c, fxsend.c, fx34.c): instructions, the whole firmware
(scrdestrig.py), noise at power-on.
  unused   no slot on a script: sixteen pads with slots on MOD SEQs, LFOs, macros, controllers. Not one instruction
           more than before SCRIPT in an audio block, in a frame's look at the sends; the sound the same to the bit. An
           edit, once a touch: EDIT_MOST more than before at most, all of them EDITS_MOST of what they were
  slots    what a slot takes in an audio block, on a script and on a real MOD SEQ, one of each and sixteen of each
    test_script_dest_cost.py [scene ..]
The numbers of before: this script on that tree (test_script_dest_cost.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import seqrig
from scrdestrig import (EQ, FX3, FX4, FX_CELL, KINDS, MOD_SEQ, NOTE, REVERB, SOURCE, Dest, fxcell, hashlib, par,
                        run_scenes, scene, unit)

# the tree before SCRIPT: {what: (48 blocks, their sound, 32 frames' looks in order, the edits)}
WAS = {
    "no slot": ([289374, 204710, 204820, 203011, 205069, 204742, 203590, 204698, 204795, 203789, 204904, 204511,
        204670, 203273, 205070, 204478, 203641, 205034, 204554, 203464, 204465, 204860, 205228, 203730, 204680,
        204795, 203536, 204567, 204897, 203674, 205321, 204383, 204804, 204062, 205299, 204665, 203787, 204698,
        205447, 203323, 205277, 204993, 204606, 204175, 204800, 204948, 204511, 205178], "e86c9302a0936dd9", [95,
        95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 95, 124, 124, 124,
        124, 124, 124, 124, 124], [3439, 3661, 3837, 3253, 3699, 3439, 4130, 5717, 3522, 2963, 1165, 806, 1084]),
    "MOD SEQs": ([325360, 238960, 240019, 238012, 239323, 239219, 238051, 238950, 240376, 238441, 239253, 238988,
        239822, 237808, 239406, 240137, 238492, 239067, 239033, 238137, 239840, 239370, 239172, 238215, 239936,
        239297, 238429, 239894, 240157, 237929, 239652, 239318, 240234, 238697, 239489, 239331, 238788, 239103,
        239849, 238438, 240320, 239651, 239304, 239213, 240347, 239861, 238490, 239908], "3bf40638bd3c9fcb", [133,
        133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133, 133,
        133, 133, 160, 160, 160, 160, 160, 160, 160, 160], [2012, 4567, 3560, 3603, 4063, 2792, 5568, 6468, 4216,
        3617, 1277, 882, 1196]),
    "LFOs, macros, controllers": ([321928, 238859, 238839, 238294, 238779, 240419, 241190, 241254, 241542, 243303,
        243374, 243948, 244133, 246435, 246280, 246013, 246418, 247824, 247571, 248323, 246246, 247996, 247611,
        247961, 246231, 247777, 247866, 248348, 246577, 247282, 247515, 247974, 247159, 247704, 247446, 247968,
        246858, 248114, 248344, 247222, 246749, 247831, 248028, 248686, 246287, 248093, 247908, 248161],
        "ef4dac7ed9b966a3", [142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142, 142,
        142, 142, 142, 142, 142, 142, 142, 169, 169, 169, 169, 169, 169, 169, 169], [4105, 4314, 4199, 3483, 3929,
        4105, 4797, 6317, 4097, 3538, 1257, 900, 1176]),
}
EDIT_MOST, EDITS_MOST = 2000, 1.1
EDIT_PARTS = ("seqsrc_setup_b2", "seqsrc_setup_b_b2", "seqsrc_fx_b2", "fxs_frame")
MOD_PATTERN = r'<cell row="0" column="1" layer="1" seqsublayer="0".*?</cell>'


# ---- no script
SEQ_SLOTS = [("pitch", "seq1g0", 0, 300), ("pfcutoff", "seq2g20", 0, 400), ("fx3send", "seq3g0", 0, 500),
             ("fx1send", "seq1g5", 1, -300)]
OTHER_SLOTS = [("pitch", "lfo1", 0, 200), ("panpos", "mod5", 0, 300), ("fx3send", "lfo2", 0, 500),
               ("fx1send", "mod6", 1, 300), ("dualfilcutoff", "modwheel", 0, -400)]
# {what: (the slots of each pad, those of FX 3)}
UNUSED = {"no slot": ([], []), "MOD SEQs": (SEQ_SLOTS, []),
          "LFOs, macros, controllers": (OTHER_SLOTS, [("fx3crush", "mod5", 0, 300)])}
# the edits: (cell, setting, source)
EDITS = [(0, "pitch", "seq1g0"), (0, "pitch", "lfo1"), (0, "fx3send", "seq2g0"), (0, "fx3send", "mod5"),
         (0, "fx3send", "none"), (1, "pitch", "seq1g0"), (1, "pitch", "midivol"), (0, "pfcutoff", "seq1g0"),
         (0, "panpos", "seq4g0"), (0, "panpos", "none"), (FX_CELL + REVERB, "decay", "seq1g0"),
         (FX_CELL + REVERB, "decay", "none"), (FX_CELL + EQ, "macro1", "seq1g0")]


def mean(numbers):
    return sum(numbers) / len(numbers)


def sixteen(slots, fx3_slots=()):
    """Samples, Clips, Slicers and Oscillators, four of each, with these slots; every effect in use"""
    pads = {}
    for pad in range(16):
        mode, settings, wav, _ = KINDS[("Sample", "Clip", "Slicer", "Oscillator")[pad & 3]]
        at = {**NOTE, "pfilter": 1, "pfcutoff": 600, "fx1send": 200, "fx2send": 200, "fx3send": 100, **settings}
        pads[pad] = (mode, at, slots, wav)
    x = fxcell(u.project(pads), FX3, {"fx34s1": 500, "fx3crush": 300}, fx3_slots)
    x = fxcell(x, FX4, {"fx34s1": 300, "fx4depth": 500})
    u.load(x + " " * max(0, 120000 - len(x)))


def without_script(what):
    """-> each block's instructions with sixteen notes, its sound; the frames' look at the sends; each edit's parts"""
    sixteen(*UNUSED[what])
    u.count_blocks(scripts=False)
    u.steps(24)
    for pad in range(16):
        u.key(pad, KINDS[("Sample", "Clip", "Slicer", "Oscillator")[pad & 3]][3])
    u.count(*EDIT_PARTS)
    blocks, sound = [], hashlib.sha256()
    for _ in range(48):
        u.n = 0
        sound.update(u.blocks(1).encode())
        blocks.append(u.n)
        u.s.disk_step()
    u.fn["fxs_frame"].clear()
    u.steps(32)
    looks = sorted(u.fn["fxs_frame"])
    edits = []
    for cell, setting, source in EDITS:
        for calls in u.fn.values():
            calls.clear()
        u.put(cell, setting, u.source(source), 300, steps=2)
        edits.append(sum(sum(calls) for calls in u.fn.values()))
    return blocks, sound.hexdigest()[:16], looks, edits


@scene
def unused():
    out = []
    for what, (blocks, sound, looks, edits) in zip(UNUSED, par(without_script, [(what,) for what in UNUSED])):
        blocks_was, sound_was, looks_was, edits_was = WAS[what]
        print(f"   {what}: a block {mean(blocks):.0f} (before {mean(blocks_was):.0f}), a frame's look at the sends "
              f"{mean(looks):.0f} ({mean(looks_was):.0f}), an edit {mean(edits):.0f} ({mean(edits_was):.0f})")
        block, look, edit = (max(a - b for a, b in zip(now, was)) for now, was in
                             ((blocks, blocks_was), (looks, looks_was), (edits, edits_was)))
        print(f"   ... at most, against before: a block {block:+}, a look {look:+}, an edit {edit:+}")
        out.append((f"{what}: not one instruction more in any of 48 blocks, 32 frames, the sound the same to the bit",
                    max(block, look) <= 0 and sound == sound_was, (block, look, sound == sound_was)))
        out.append((f"... {len(EDITS)} edits: none takes {EDIT_MOST} more, all of them no more than {EDITS_MOST} times "
                    "what they took", edit <= EDIT_MOST and sum(edits) <= EDITS_MOST * sum(edits_was),
                    (edits, edits_was)))
    return out


# ---- slots
PLACES = {"Pitch, a Sample": ("Sample", 0, "pitch"), "Pan, a Sample": ("Sample", 0, "panpos"),
          "Pitch, a Clip": ("Clip", 0, "pitch"), "Main+'s Cutoff": ("Sample", 0, "pfcutoff"),
          "the send to FX 3": ("Sample", 0, "fx3send"), "the send to FX 1": ("Sample", 0, "fx1send"),
          "Reverse, a Clip": ("Clip", 0, "reverse"), "Grain Scatter": ("Granular", 0, "grainscat"),
          "the Reverb's Decay": ("Sample", FX_CELL + REVERB, "decay"),
          "a macro's own": ("Sample", FX_CELL + EQ, "macro1")}
CONSTANT = "export default () => 0.5"


def taken(place, code, pads):
    """a block's instructions, `pads` pads with a note and this slot; the script's own calls left out"""
    kind, cell, setting = PLACES[place]
    for pad in range(pads if cell < FX_CELL else 1):
        if code:
            u.put(cell + pad if cell < FX_CELL else cell, setting, code, 300)
        u.steps(2)
    if code == SOURCE:
        u.instances(0)
    u.steps(20)
    for pad in range(pads):
        u.key(pad, KINDS[kind][3])
    u.blocks(8)
    u.count("scr_tick")
    blocks = []
    for _ in range(16):
        u.n = 0
        u.blocks(1)
        blocks.append(u.n)
    return mean(blocks), sum(u.fn["scr_tick"]) / len(blocks)


def slots_on(kind):
    """{place: what a slot adds to a block, on a MOD SEQ and on a script: one pad, sixteen; the script's own part}"""
    mode, settings, wav, _ = KINDS[kind]
    at = {**NOTE, "pfilter": 1, "pfcutoff": 600, "fx1send": 300, "fx3send": 300, "polymode": 0, **settings}
    keys = {"dispmode": 3, "seqplayenable": 1, "notesteplen": 12}
    layer = seqrig.lay(keys, [seqrig.note(k, pitch=64) for k in range(16)])
    x = fxcell(u.project({pad: (mode, at, [], wav) for pad in range(16)}), FX3, {"fx34s1": 500})
    x = re.sub(MOD_PATTERN, lambda _: seqrig.cell_text(0, 1, 0, layer), x, count=1, flags=re.S)
    u.load(x + " " * 120000)
    del u.e.stubs[u.sym["stepmod_value"] & ~1]
    u.uc.ctl_flush_tb()
    u.play()
    u.begin(0, CONSTANT, places=())
    places = [place for place, at in PLACES.items() if at[0] == kind]
    jobs = [(place, code, pads) for place in places for pads in (1, 16) for code in (0, MOD_SEQ | 2, SOURCE)]
    got = par(taken, jobs, 1)
    adds = []
    for (none, _), (sequence, _), (script, call) in zip(got[::3], got[1::3], got[2::3]):
        adds.append((sequence - none, script - call - none, call))
    return dict(zip(places, zip(adds[::2], adds[1::2])))


@scene
def slots():
    got = {}
    for part in par(slots_on, [("Sample",), ("Clip",), ("Granular",)]):
        got.update(part)
    print(f"   {'a block, more than with no slot':34}{'one pad':>30}{'sixteen':>30}")
    print(f"   {'':34}" + f"{'MOD SEQ':>10}{'script':>10}{'its call':>10}" * 2)
    for place in PLACES:
        print(f"   {place:34}" + "".join(f"{number:10.0f}" for adds in got[place] for number in adds))
    dear = {place: rows for place, rows in got.items() if any(script > sequence for sequence, script, _ in rows)}
    return [("a slot on a script takes no more than one on a MOD SEQ, the script's own call aside, on every kind of "
             "setting", not dear, dear)]


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        u = Dest()
        for what, numbers in zip(UNUSED, par(without_script, [(what,) for what in UNUSED])):
            print(f"WAS[{what!r}] = {numbers!r}")
        sys.exit()
    u = unit()
    run_scenes()
