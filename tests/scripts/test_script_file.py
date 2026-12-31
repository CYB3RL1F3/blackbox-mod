"""SCRIPT in a project's preset.xml (scr_xml.c, scr_load.c, bigproj.c; seqpage.c's two lines): what a slot says is
saved and read back. The whole firmware runs with FatFs on a card (scrfilerig.py): the GUI asks for each project, the
disk task writes and reads it, the slots are read from the project's own cells.
 - no script: every source that CYBER2.12 has is saved byte for byte as by CYBER2.12
 - 16 scripts, on pads, a pattern and an FX, under every kind of name; some are not there or have an error: the project
   is open before the first of them is read, their names stay and are saved again
 - the 17th, a path that is too long, "js:" with no file
 - a project in pieces (bigproj.c); New; a project's own folder, renamed
(test_script_file_parts.py: one pad, sequence or FX as a file, copy and paste; test_script_pack.py: Pack, Save As.)
The digests of CYBER2.12: this script on its tree (python test_script_file.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from scrfilerig import *  # noqa: F401,F403

PIN = sys.argv[1:] == ["pin"]
SOURCE_NAME = 0x0808E3D0                   # stock's: a source's code -> its name
MORE_SOURCES = ["seq2g3", "seq16g0", "seq0g1", "mod4p3", "mod1p16", "mod2p2", "mod3p1", "mod5", "mod6", "mod7", "mod8"]
CC = '<modsource dest="panpos" src="midicc" mchan="4" ccnum="21" slot="0" amount="-1000"/>\n'
WAS = {"an empty one": "8f1206156085cb1d", "every source": "c4bae12de1c545b0"}

SHORT = "\\Scripts\\lfo.ts"
LONGEST = "\\Scripts\\" + "n" * (127 - 12) + ".ts"
HOSTILE = [SHORT, "\\Scripts\\a & b 'c'.ts", "\\Scripts\\100% {x} #1;$y=[z]!~`^.ts", "\\Scripts\\sub folder\\deep.js",
           "\\Scripts\\ two  spaces .ts", "\\root.ts", "\\Scripts\\\x82t\x82.ts", LONGEST, "\\Scripts\\&amp;&lt;.ts",
           "\\Scripts\\<\"quoted\">.ts", "\\Scripts\\]]><!--.ts", "\\Scripts\\js:lv.seq2g3.ts", "\\Scripts\\missing.ts",
           "\\Scripts\\wrong.ts", "\\Scripts\\%s%n.ts", "\\Scripts\\last.ts"]
NOT_THERE = {8, 9, 10, 11, 12, 14}         # (9, 10, 11: no card can have such a name)
WRONG = 13
FILES = {path: LIGHT for n, path in enumerate(HOSTILE) if n not in NOT_THERE}
FILES[HOSTILE[WRONG]] = UNKNOWN
FILES["\\Scripts\\\xe9t\xe9.ts"] = FILES.pop(HOSTILE[6])     # (the card's letters are Unicode, the unit's are not)
PLACES = [(0, n // 4, n % 4, 0) for n in range(16)]
OTHERS = {(1, 1, 2, 3): ("seqstepcount", SHORT), (3, 0, 0, 0): ("cutoff", HOSTILE[1])}


def digest(text):
    return hashlib.sha256(text.encode("latin1")).hexdigest()[:16]


def every_source(u, blank):
    """a project with every source that has a name, twelve slots a pad, and those of the mod's own; as it is saved"""
    names = [u.string(at) for at in (u.gui(SOURCE_NAME, code) for code in range(1, 0x60)) if at]
    names = [x for x in dict.fromkeys(names) if x != "midicc"] + MORE_SOURCES
    slots = {}
    for n, name in enumerate(names):
        slots.setdefault(PLACES[n // 8], []).append(slot(name, ("pitch", "gaindb")[n % 2], n % 3, 100 - n))
    slots.setdefault(PLACES[15], []).append(CC)
    u.load("Sources", with_slots(blank, slots))
    return u.save()


def without_scripts(u):
    """what CYBER2.12 saves"""
    blank = u.save()
    return blank, {"an empty one": digest(blank), "every source": digest(every_source(u, blank))}


def all_sixteen(blank):
    slots = {place: [slot("js:" + path, amount=100 + n)] for n, (place, path) in enumerate(zip(PLACES, HOSTILE))}
    for place, (setting, path) in OTHERS.items():
        slots[place] = [slot("js:" + path, setting)]
    return with_slots(blank, slots)


def scripts_of(text):
    return [x[3:] for x in sources(text) if x.startswith("js:")]


def the_slots(u):
    """each place's first slot"""
    return [u.slots(*place)[0] for place in PLACES + list(OTHERS)]


def round_trip(u, blank):
    plain = u.load("Plain", blank)
    text = all_sixteen(blank)
    steps = u.load("Sixteen", text)
    early = u.states()
    want = [(path, 100 + n) for n, path in enumerate(HOSTILE)] + [(path, 400) for _, path in OTHERS.values()]
    check("16 scripts under any name, on pads, a pattern and an FX: every slot has its file",
          the_slots(u) == want, the_slots(u))
    check(f"the project was open after {steps} steps ({plain} with no script), before a script was ready",
          steps <= plain + 2 and early.count(WAIT) + early.count(LOADING) >= 14, (steps, plain, early))
    u.ready_all()
    states = [u.state(n) for n in u_numbers(u)]
    wrong = [ERROR if n in NOT_THERE or n == WRONG else READY for n in range(16)]
    check("those that are there play, the others say what is wrong", states == wrong,
          [(n, s, u.error(u_numbers(u)[n])) for n, s in enumerate(states) if s != wrong[n]])
    saved = u.save()
    check("saved: every name as it was, those of missing files and of files with an error too",
          sorted(scripts_of(saved)) == sorted(scripts_of(text)) and len(scripts_of(saved)) == 18, scripts_of(saved))
    check("written so that every reader of XML understands it",
          'src="js:\\Scripts\\a &amp; b &apos;c&apos;.ts"' in saved
          and 'src="js:\\Scripts\\&lt;&quot;quoted&quot;&gt;.ts"' in saved)
    u.load("Plain")
    check("a project without: no slot, nothing left in memory", u.states() == [NONE] * 16 and u.heap() == [],
          (u.states(), u.heap()))
    u.load("Sixteen")
    check("saved, loaded, saved: the same bytes", the_slots(u) == want and u.save() == saved)
    return saved


def u_numbers(u):
    return [u.numbers(*place)[0] for place in PLACES]


def one_too_many(u, blank):
    paths = [f"\\Scripts\\s{n}.ts" for n in range(16)]
    slots = {place: [slot("js:" + path)] for place, path in zip(PLACES, paths)}
    slots[PLACES[3]] += [slot("lfo1", "pitch", 1, 77)]
    slots[PLACES[15]] += [slot("js:\\Scripts\\seventeenth.ts", "pitch"), slot("js:" + paths[0], "pitch", 1, 55)]
    u.new_messages()
    u.load("TooMany", with_slots(blank, slots))
    got = [[x[0] for x in u.slots(*place) if isinstance(x[0], str)] for place in PLACES]
    want = [[path] for path in paths[:15]] + [[paths[15], paths[0]]]
    check("17 scripts: the last one's slot is left out, every other slot is there", got == want and
          len(u.slots(*PLACES[3])) == len(u.slots(*PLACES[2])) + 1, got)
    check("each number has the file it began with", sorted(filter(None, map(u.path, range(16)))) == sorted(paths))
    messages = u.new_messages()
    check("it is told once", messages == [("16 scripts at most", "A slot was left out")], messages)


def odd_ones(u, blank):
    too_long = "\\Scripts\\" + "n" * (128 - 12) + ".ts"
    text = with_slots(blank, {PLACES[0]: [slot("js:" + too_long)], PLACES[1]: [slot("js:")], PLACES[2]: [slot("js")],
                              PLACES[3]: [slot("js:" + LONGEST)]})
    u.load("Odd", text)
    codes = [[x[0] for x in u.slots(*place)][0] for place in PLACES[:4]]
    check("a path of 127 letters is one; 128: left out", codes[3] == LONGEST and codes[0] != SOURCE, codes)
    messages = u.new_messages()
    check("told so", messages == [("A script's path is too long", "A slot was left out")], messages)
    saved = u.save()
    check('"js:", SCRIPT with no file yet, stays that; "js" is nothing', codes[1] == NO_FILE and
          scripts_of(saved) == ["", LONGEST], (codes, scripts_of(saved)))


def in_pieces(u, saved):
    """The same project with too little memory for its whole text"""
    left, pieces = 700_000, []
    u.hook(u.static("bigproj", "bp_open_b2", "scan"), lambda: pieces.append(1))
    u.load("Plain")                        # (no script has any memory then)
    low = u.r32(fwrig.LOW)
    u.e.w32(fwrig.LOW, low + u.free - left)
    u.load("Sixteen")
    u.e.w32(fwrig.LOW, low)
    check("a project read in pieces, for want of memory: its 16 scripts too", pieces and u.save() == saved, pieces)


def own_folder(u, blank):
    """A project whose scripts lie in its own folder (test_script_pack.py makes one)"""
    own = "\\Presets\\Own one\\Scripts\\lfo.ts"
    u.put(own, LIGHT)
    u.load("Own one", with_slots(blank, {PLACES[0]: [slot("js:.\\Scripts\\lfo.ts")], PLACES[1]: [slot("js:" + own)],
                                         PLACES[2]: [slot("js:" + SHORT)]}))
    u.ready_all()
    first = [u.slots(*place)[0][0] for place in PLACES[:3]]
    check(".\\ is the project's folder: found there", first == [own, own, SHORT] and
          u.state(u.numbers(*PLACES[0])[0]) == READY, (first, u.states()))
    saved = u.save()
    names = [".\\Scripts\\lfo.ts", ".\\Scripts\\lfo.ts", SHORT]
    check("saved with .\\ wherever it lies in that folder", scripts_of(saved) == names, scripts_of(saved))
    u.rename("Own one", "Another")
    moved = own.replace("Own one", "Another")
    check("the project renamed: its script has moved with it, and plays on", u.slots(*PLACES[0])[0][0] == moved and
          u.state(u.numbers(*PLACES[0])[0]) == READY and u.text(moved) == LIGHT, u.slots(*PLACES[0]))
    saved = u.save()
    check(".. saved again", u.current() == "Another" and scripts_of(saved) == names, scripts_of(saved))
    u.load("Another")
    u.ready_all()
    check(".. and loaded", u.slots(*PLACES[0])[0][0] == moved and
          u.state(u.numbers(*PLACES[0])[0]) == READY)


def rename_refused(u, blank):
    """The name asked for is another project's: the card keeps both folders, so the script stays where its file is. Stock
    calls the open project by the new name all the same: the script lies in another one's folder then, with its whole path"""
    own = "\\Presets\\Mine\\Scripts\\lfo.ts"
    u.put(own, LIGHT)
    u.put(preset("Taken"), blank)
    u.load("Mine", with_slots(blank, {PLACES[0]: [slot("js:.\\Scripts\\lfo.ts")]}))
    u.ready_all()
    u.rename("Mine", "Taken")
    check("a rename that is refused: the script's file is still there, its slot names it, and it plays on",
          u.slots(*PLACES[0])[0][0] == own and u.text(own) == LIGHT and u.text(preset("Mine")) is not None and
          u.state(u.numbers(*PLACES[0])[0]) == READY, u.slots(*PLACES[0]))
    saved = u.save()
    check(".. saved: the file is found again", u.current() == "Taken" and scripts_of(saved) == [own],
          (u.current(), scripts_of(saved)))


if __name__ == "__main__":
    unit = Unit(FILES, needs_scripts=not PIN)
    empty, digests = without_scripts(unit)
    if PIN:
        print("WAS =", digests)
        end()
    check("no script: saved byte for byte as by CYBER2.12: " + ", ".join(WAS), digests == WAS, digests)
    written = round_trip(unit, empty)
    in_pieces(unit, written)
    one_too_many(unit, empty)
    odd_ones(unit, empty)
    own_folder(unit, empty)
    rename_refused(unit, empty)
    unit.new("Fresh")
    check("a new project: no script of the last one's", unit.save() == empty and unit.states() == [NONE] * 16 and
          unit.heap() == [])
    unit.sane("all of it")
    end()
