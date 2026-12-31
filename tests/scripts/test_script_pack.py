"""Pack, Save As, Clean and the scripts of a project (scr_pack.c). The whole firmware runs with FatFs on a card
(scrfilerig.py); the commands are asked for as the Projects page does, stock's own code packs the samples.
 - Pack copies each script that the project uses, and what it imports, beside its samples, at the same place from the
   project's folder as it had on the card; the project finds them there, on another card too
 - one that can not be read stays where it is, and that is told; what lies there already is never written over
 - a project that is not the open one, on a unit that has never had a script
 - Save As copies the scripts of the old project's folder; Clean and a second Pack leave everything as it is"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrfilerig import *  # noqa: F401,F403
from unicorn import UC_HOOK_MEM_WRITE

SHAPES_TOO = SHAPES + "export const other = 1;\n"
LFO, DEEP, STRANGE = "\\Scripts\\lfo.ts", "\\Scripts\\deep\\heavy.ts", "\\Scripts\\heavy & co.ts"
MISSING, WRONG = "\\Scripts\\missing.ts", "\\Scripts\\wrong.ts"
KICK = "\\Samples\\kick.wav"
FILES = {LFO: LIGHT, DEEP: HEAVY, STRANGE: HEAVY, WRONG: UNKNOWN, KICK: fwrig.wav16(3000),
         "\\Scripts\\deep\\shapes.ts": SHAPES_TOO, "\\Scripts\\shapes.ts": SHAPES,
         "\\Scripts\\unused.ts": LIGHT}
PLACES = [(0, n // 4, n % 4, 0) for n in range(5)]
SCRIPTS = [LFO, DEEP, STRANGE, MISSING, WRONG]
HOME = "\\Presets\\Song"
COPIED = [LFO, DEEP, STRANGE, "\\Scripts\\deep\\shapes.ts", "\\Scripts\\shapes.ts"]
NOT_PACKED = ("A script was not packed", "It can't be read")
JOB_STACK = 0x1000                         # scr_load.h JOB_STACK_BYTES


def scripts_of(text):
    return [x[3:] for x in sources(text) if x.startswith("js:")]


def song(blank, scripts=SCRIPTS):
    text = with_slots(blank, {place: [slot("js:" + path)] for place, path in zip(PLACES, scripts)})
    return with_sample(text, 3, 3, KICK)


def others(u, but=HOME):
    """the card, but for that folder"""
    return {path: data for path, data in u.card.tree().items() if not path.startswith(but)}


class Stack:
    """How much of the job's stack a Pack takes: the lowest place that is written while its job runs (scr_pack.c uses
    the lowest bytes as well, once the job has ended)"""
    COPIES = 3                             # scr_load.h JOB_COPY

    def __init__(self, u):
        self.end = u.block() + value_of("__builtin_offsetof(struct loader, stack)", "scr_load.h") + JOB_STACK
        self.kind = u.block() + value_of("__builtin_offsetof(struct loader, job)", "scr_load.h")
        self.lowest = self.end
        u.uc.hook_add(UC_HOOK_MEM_WRITE, self._written, begin=self.end - JOB_STACK, end=self.end - 1)
        u.uc.ctl_flush_tb()

    def _written(self, uc, access, at, size, value, _):
        if at < self.lowest and uc.mem_read(self.kind, 1)[0] == self.COPIES:
            self.lowest = at

    taken = property(lambda self: self.end - self.lowest)


def small_card(u, blank):
    """Stock refuses to pack on a card with less than 100 MB free: the scripts stay too"""
    u.load("Song", song(blank))
    text = u.save()
    u.pack("Song")
    check("a Pack that stock refuses: no copy, the names stay", u.files(HOME) == [preset("Song")] and
          u.text(preset("Song")) == text and u.new_messages() == [])
    u.plenty_of_room()


def pack_the_open_one(u, blank):
    u.ready_all()
    u.new_messages()
    before = others(u)
    u.save()                               # (the page saves it before it packs it: the same file)
    steps = u.pack("Song")
    u.ready_all()
    files = u.files(HOME)
    want = sorted([HOME + path for path in COPIED] + [HOME + "\\kick.wav", preset("Song")])
    check(f"Pack ({steps} steps): the scripts with all they import and the sample are in the project's folder",
          files == want, files)
    names = scripts_of(u.text(preset("Song")))
    check("the project's names: .\\ and the same path; one that is not there, one with an error: as they were",
          sorted(names) == sorted(["." + LFO, "." + DEEP, "." + STRANGE, MISSING, WRONG]), names)     # (whose: below)
    check("the copies are the files", all(u.text(HOME + path) == u.text(path) for path in COPIED))
    check("nothing else on the card has changed", others(u) == before)
    messages = u.new_messages()
    check("the two that stay are told, once", messages == [NOT_PACKED], messages)
    states = [u.state(u.numbers(*place)[0]) for place in PLACES]
    check("the project is there again, on its own scripts", [u.slots(*place)[0][0] for place in PLACES] ==
          [HOME + path for path in SCRIPTS[:3]] + SCRIPTS[3:] and states == [READY] * 3 + [ERROR] * 2, states)
    tree = u.card.tree()
    u.pack("Song")
    check("packed again: the card is the same", u.card.tree() == tree)


def pack_beside(u, blank):
    """The script was changed on the card since, and is chosen again beside the packed one"""
    changed = LIGHT + "// changed\n"
    u.put(LFO, changed)
    text = song(blank, ["." + LFO, LFO, "." + DEEP, STRANGE])
    u.load("Song", text)
    u.pack("Song")
    names = scripts_of(u.text(preset("Song")))
    check("another file with that name: into a folder of its own, the first one stays",
          names == ["." + LFO, ".\\2" + LFO, "." + DEEP, "." + STRANGE] and u.text(HOME + LFO) == LIGHT and
          u.text(HOME + "\\2" + LFO) == changed, names)


def clean(u):
    u.put(HOME + "\\unused.wav", fwrig.wav16(100))
    tree = u.card.tree()
    used = {HOME + name for name in re.findall(r'filename="\.([^"]+)"', u.text(preset("Song")))}
    u.clean("Song")                        # (stock packs a sample again as "kick 2.wav": the first is unused then)
    unused = {path for path in tree if path.startswith(HOME) and path.endswith(".wav")} - used
    left = {path: data for path, data in tree.items() if path not in unused}
    check("Clean: the samples that nobody uses go, no script does", u.card.tree() == left and len(unused) == 2,
          sorted(set(tree) - set(u.card.tree())))


def save_as(u):
    u.load("Song")
    u.put(HOME + "\\Scripts\\never used.ts", LIGHT)
    before = others(u, "\\Presets\\New song")
    u.save_as("New song")
    names = scripts_of(u.text(preset("New song")))
    check("Save As: the project's own scripts are the new one's own", u.current() == "New song" and
          names == ["." + LFO, ".\\2" + LFO, "." + DEEP, "." + STRANGE], names)
    check("nothing else on the card has changed", others(u, "\\Presets\\New song") == before)
    u.gui(DELETE_THIS, MANAGER, "Song")
    u.finish()
    u.load("New song")
    u.ready_all()
    states = [u.state(u.numbers(*place)[0]) for place in PLACES[:4]]
    check("the old one deleted, folder and all: the new one plays",
          not u.files(HOME + "\\") and states == [READY] * 4, states)


def full_card(u, blank):
    """No room for the copies: the project stays as it was"""
    u.load("Song", song(blank, [LFO]))
    u.new_messages()
    text = u.save()
    u.card.fail_after = 0
    u.gui(PACK_THIS, MANAGER, "Song")
    u.finish()
    u.card.fail_after = None
    check("a card that takes nothing more: the names stay, it is told", u.text(preset("Song")) == text and
          u.new_messages() == [NOT_PACKED], scripts_of(u.text(preset("Song")) or ""))


def on_another_card(files, blank):
    """Only the packed project is copied there; and one is packed that is not open, before any script was"""
    u = Unit(files | {preset("Two"): song(blank, [LFO, STRANGE]), "\\Scripts\\heavy & co.ts": HEAVY,
                      preset("Three"): song(blank, [LFO, WRONG]), WRONG: UNKNOWN,
                      "\\Scripts\\shapes.ts": SHAPES, LFO: LIGHT, KICK: FILES[KICK]}, project="Mine")
    u.plenty_of_room()
    block = u.r32(u.j3 + value_of("J3_SCR", "scr.h"))
    u.pack("Two")
    names = scripts_of(u.text(preset("Two")))
    check("a project that is not open is packed, on a unit that has had no script yet", not block and
          names == ["." + LFO, "." + STRANGE] and u.files("\\Presets\\Two\\S") ==
          ["\\Presets\\Two" + path for path in (STRANGE, LFO, "\\Scripts\\shapes.ts")],
          (names, u.files("\\Presets\\Two")))
    check("the open one is still there", u.current() == "Mine" and u.states() == [NONE] * 16)
    u.new_messages()
    u.pack("Three")
    u.steps(20, gui=True)
    messages = u.new_messages()
    check("one that has a script with an error is packed, the open one has none: it is told", messages == [NOT_PACKED],
          messages)
    u.load("Song")
    u.ready_all()
    states = [u.state(u.numbers(*place)[0]) for place in PLACES[:3]]
    check("the packed project alone on another card: its scripts play", states == [READY] * 3, states)
    u.sane("the other card")


def main():
    u = Unit(FILES)
    blank = u.save()
    u.pack("New")
    check("a project without scripts: Pack changes nothing",
          u.save() == blank and u.files("\\Presets") == [preset("New")])
    u.use(LFO)
    small_card(u, blank)
    stack = Stack(u)
    pack_the_open_one(u, blank)
    packed = {path: data for path, data in u.card.tree().items() if path.startswith(HOME) and data is not None}
    check(f"the job's stack: {stack.taken:,} of {JOB_STACK:,} bytes at most", 0 < stack.taken <= JOB_STACK * 3 // 4)
    pack_beside(u, blank)
    clean(u)
    save_as(u)
    full_card(u, blank)
    u.sane("all of it")
    on_another_card(packed, blank)


if __name__ == "__main__":
    main()
    end()
