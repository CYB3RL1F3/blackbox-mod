"""SCRIPT slots in what is no whole project (scr_xml.c, scr_load.c): one pad, sequence or FX as a file, or the 16 of
them; copy, cut, paste and clear on the Pads page; each UNDO. The whole firmware runs with FatFs on a card.
 - .clip, .clipgrp, .seq, .seqgrp, .fx1 .. .fx4 have the script's whole path, from a project's own folder too; loaded in
   another project the script is there and plays; UNDO: it is let go
 - a script that no slot names gives its memory back and keeps its number: a paste or an UNDO brings it back
 - 16 other scripts are chosen meanwhile: the clipboard and UNDO have lost the slot, never another script in its place
 - no number for a file's script: that slot is left out, and it is told; no number is taken while a Save waits"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrfilerig import *  # noqa: F401,F403

OWN, LFO, STRANGE = "\\Presets\\Own\\Scripts\\own.ts", "\\Scripts\\lfo & co.ts", "\\Scripts\\strange.ts"
KICK = "\\Samples\\kick.wav"
FILES = {OWN: LIGHT, LFO: LIGHT, STRANGE: LIGHT, KICK: fwrig.wav16(3000)}
SIXTEEN = [f"\\Scripts\\s{n}.ts" for n in range(16)]
FILES.update({path: LIGHT for path in SIXTEEN})
PAD, OTHER_PAD, PATTERN, REVERB = (0, 0, 1, 0), (0, 2, 2, 0), (1, 0, 0, 0), (3, 1, 0, 0)
PAD_ID, OTHER_ID, SEQUENCE_ID, REVERB_ID = 0x01, 0x22, SEQUENCE, EFFECT | 1


def scripts_of(text):
    return [x[3:] for x in sources(text) if x.startswith("js:")]


def script_at(u, place):
    """the script of a cell's first script slot, and its state"""
    numbers = u.numbers(*place)
    return (u.path(numbers[0]), u.state(numbers[0])) if numbers else None


def written(u, blank):
    """each kind of file, from a project with scripts on a pad, a sequence and an FX"""
    slots = {PAD: [slot("js:.\\Scripts\\own.ts")], PATTERN: [slot("js:" + LFO, "seqstepcount")],
             REVERB: [slot("js:" + STRANGE, "decay")]}
    u.load("Own", with_slots(with_sample(blank, *PAD[1:3], KICK), slots))
    u.ready_all()
    u.put("\\Clips\\x", "")
    u.put("\\Sequences\\x", "")
    u.put("\\FX\\x", "")
    files = {"one pad": u.save_file(CLIP, PAD_ID, "\\Clips", "c"),
             "16 pads": u.save_file(CLIPS, 0, "\\Clips", "g"),
             "a sequence": u.save_file(SEQ, SEQUENCE_ID, "\\Sequences", "s"),
             "16 sequences": u.save_file(SEQS, SEQUENCE_ID, "\\Sequences", "g"),
             "an FX": u.save_file(FX, REVERB_ID, "\\FX", "r")}
    got = {name: scripts_of(text) for name, text in files.items()}
    want = {"one pad": [OWN], "16 pads": [OWN], "a sequence": [LFO], "16 sequences": [LFO], "an FX": [STRANGE]}
    check("a pad, a sequence, an FX, 16 pads, 16 sequences as files: the script's whole path", got == want, got)
    check("nothing of it in the project's own file", scripts_of(u.save()) == [".\\Scripts\\own.ts", LFO, STRANGE])


def loaded(u, name, kind, number, path, place, script, undo):
    """That file in a project without scripts, and UNDO"""
    u.load("Plain")
    before = u.slots(*place)
    u.load_file(kind, number, path)
    u.ready_all()
    check(f"{name}, loaded in another project: its script plays", script_at(u, place) == (script, READY),
          script_at(u, place))
    u.gui(undo[0], *undo[1:])
    if undo[0] == "sl_undo":               # (this one is a load of its own)
        u.file_ends()
    u.steps(10, gui=True)
    check(".. UNDO: as before, nothing in memory", u.slots(*place) == before and u.states() == [NONE] * 16 and
          u.heap() == [], (u.slots(*place), u.states(), u.heap()))


def files_loaded(u):
    loaded(u, "a .clip", CLIP, OTHER_ID, "\\Clips\\c.clip", OTHER_PAD, OWN, ("sl_undo",))
    loaded(u, "a .clipgrp", CLIPS, 0, "\\Clips\\g.clipgrp", PAD, OWN, ("sl_undo",))
    loaded(u, "a .seq", SEQ, SEQUENCE_ID, "\\Sequences\\s.seq", PATTERN, LFO, ("sf_undo",))
    loaded(u, "a .seqgrp", SEQS, SEQUENCE_ID, "\\Sequences\\g.seqgrp", PATTERN, LFO, ("sg_undo",))
    loaded(u, "an .fx2", FX, REVERB_ID, "\\FX\\r.fx2", REVERB, STRANGE, ("fx_undo", 1))


def pads_page(u):
    u.load("Own")
    u.ready_all()
    number = u.numbers(*PAD)[0]
    u.press(COPY, PAD[1:3])
    u.press(PASTE, OTHER_PAD[1:3])
    check("copy and paste: the same script, one number", u.numbers(*OTHER_PAD) == [number] == u.numbers(*PAD))
    u.press(CLEAR, OTHER_PAD[1:3])
    check("clear: the slot goes, the script plays on for the other pad", u.numbers(*OTHER_PAD) == [] and
          script_at(u, PAD) == (OWN, READY))
    held = len(u.heap())
    u.press(CUT, PAD[1:3])
    u.steps(10, gui=True)
    check("cut: no slot has it, its memory goes back", u.numbers(*PAD) == [] and u.state(number) == NONE and
          len(u.heap()) < held, (u.state(number), u.heap()))
    u.load("Plain")
    u.press(PASTE, PAD[1:3])
    u.ready_all()
    check("pasted into another project: it is back, and plays", script_at(u, PAD) == (OWN, READY),
          script_at(u, PAD))


def undo_after_many(u, blank):
    """What the clipboard and UNDO hold while 16 other scripts need every number"""
    u.load("Own")
    u.press(CUT, PAD[1:3])
    u.load_file(FX, REVERB_ID, "\\FX\\plain.fx2")
    u.steps(10, gui=True)
    check("an FX file without a script: its script is let go", u.numbers(*REVERB) == [], u.slots(*REVERB))
    for path in SIXTEEN[:14]:
        assert u.use(path) >= 0, path
    kept = [u.string(u.gui("scr_path", n)) for n in range(16)]
    check("14 more are chosen: the 13 numbers nobody has had go first, then the one let go longest ago",
          OWN not in kept and STRANGE in kept and LFO in kept, kept)
    slots = {(0, n // 4, n % 4, 0): [slot("js:" + path)] for n, path in enumerate(SIXTEEN)}
    slots.pop((0, 3, 3, 0))
    slots[REVERB] = [slot("js:" + SIXTEEN[15], "decay")]
    u.load("Many", with_slots(blank, slots))
    u.press(PASTE, (3, 3))
    pasted = u.slots(0, 3, 3)
    check("a paste after 16 others were loaded: no script, never another one", u.numbers(0, 3, 3) == [] and
          len(pasted) == len(u.slots(0, 3, 2)) - 1, pasted)
    u.new_messages()
    u.load_file(CLIP, 0x33, "\\Clips\\c.clip")
    messages = u.new_messages()
    check("a .clip with a 17th script: that slot is left out, and told", u.numbers(0, 3, 3) == [] and
          messages == [("16 scripts at most", "A slot was left out")], (u.slots(0, 3, 3), messages))


def undo_of_an_effect(u, blank):
    """UNDO's own copy of an FX, its script's number taken by another meanwhile"""
    many = {(0, n // 4, n % 4, 0): [slot("js:" + path)] for n, path in enumerate(SIXTEEN[:15])}
    many[REVERB] = [slot("js:" + STRANGE, "decay")]
    u.load("Almost", with_slots(blank, many))
    u.load_file(FX, REVERB_ID, "\\FX\\plain.fx2")
    u.steps(10, gui=True)
    number = u.use(SIXTEEN[15])
    u.gui("fx_undo", 1)
    u.steps(10, gui=True)
    check("UNDO of an FX whose script's number was needed: the slot is gone, the other script is not in its place",
          number >= 0 and u.numbers(*REVERB) == [], (number, u.slots(*REVERB)))


def while_a_save_waits(u):
    """The copy that a Save has made of the project holds numbers"""
    u.load("Almost")
    u.load_file(FX, REVERB_ID, "\\FX\\plain.fx2")
    u.steps(10, gui=True)
    u.gui(SAVE_THIS, MANAGER, PROJECT, 0)
    denied = u.use(LFO)
    u.finish()
    check("no number changes its file while a Save waits; then it does", denied == -1 and u.use(LFO) >= 0, denied)


if __name__ == "__main__":
    unit = Unit(FILES)
    empty = unit.save()
    unit.load("Plain", empty)
    unit.put("\\FX\\x", "")
    unit.save_file(FX, REVERB_ID, "\\FX", "plain")
    written(unit, empty)
    files_loaded(unit)
    pads_page(unit)
    undo_after_many(unit, empty)
    undo_of_an_effect(unit, empty)
    while_a_save_waits(unit)
    unit.sane("all of it")
    end()
