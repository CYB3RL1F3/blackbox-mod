"""SCRIPT's loader (scr_load.c, scr_mem.c) and the project: its 16 scripts, and that no other load ever misses the
memory they had: a project's load, Pack and Clean find the heap as they did without SCRIPT.
(test_script_load_next.py: a project after a project; test_script_load_pads.py: their instances.) The whole firmware
runs, its RAM full of noise, with FatFs on a card (scrloadrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrloadrig import *  # noqa: F401,F403

SIXTEEN = [f"\\Scripts\\s{i}.ts" for i in range(16)]
FILES = {p: (LIGHT, HEAVY, OBJECTS)[i % 3] for i, p in enumerate(SIXTEEN)}
FILES.update({"\\Scripts\\shapes.ts": SHAPES, "\\Scripts\\long.ts": text_of(60_000),
              "\\Scripts\\later.ts": THROWS_LATER, "\\Scripts\\seventeen.ts": LIGHT, "\\Scripts\\a.ts": OBJECTS})


class Loads:
    """what stock's project loader finds in the heap each time it starts"""

    def __init__(self, u):
        self.found = []
        u.hook(PROJECT_LOADER, lambda: self.found.append((u.r32(HEAP_FIRST), HEAP_END - u.r32(fwrig.TOP))))


def room_for_a_project(u):
    """bigproj.c counts the block a project with scripts will take"""
    fits = u.static("bigproj", "bp_open_b2", "fits")

    def need(text):
        low, high = 0, 1 << 24
        while low < high:
            mid = (low + high) // 2
            low, high = (low, mid) if u.as_disk(fits, text, len(text), mid) else (mid + 1, high)
        return low
    with_script, without = '<modsource src="js:\\Scripts\\a.ts"/>', '<modsource src="xy:\\Scripts\\a.ts"/>'
    before = need(with_script) - need(without)
    block = value_of("BLOCK_BYTES", "scr_load.h")
    u.use("\\Scripts\\a.ts")
    u.forget()
    check(f"a project with scripts is said to need {before:,} bytes more, once",
          before == block and need(with_script) == need(without), before)


def sixteen(u):
    """A project with 16 scripts: numbers for all while it is read, then one after the other, the GUI going on"""
    u.run_command(SAVE, 0, "Set")
    u.run_command(LOAD, 0, "Set")
    numbers = [u.use(p, "disk") for p in SIXTEEN]
    check("16 scripts, 16 numbers", sorted(numbers) == list(range(16)), numbers)
    u.gui("scr_keep", 0)
    u.steps(3)
    check("the old project's slots take none of them away, none is read yet", {u.state(n) for n in numbers} == {WAIT},
          [u.state(n) for n in numbers])
    u.steps(4, gui=True)                   # the GUI takes the answer: the new slots are there
    u.gui("scr_keep", 0xFFFF)
    steps = sum(u.until(n) for n in numbers)
    check(f"all of them ready {steps} steps later",
          {u.state(n) for n in numbers} == {READY},
          [(u.state(n), u.error(n)) for n in numbers])
    check("the 17th: no number", u.use("\\Scripts\\seventeen.ts") == -1 and u.told() == -1)
    u.gui("scr_keep", 0xFFFE)
    n = u.use("\\Scripts\\seventeen.ts")
    check("one of them let go: its number is the 17th's", n == 0)
    other = u.use("\\Scripts\\later.ts")
    check("no slot has named that one yet: the next one chosen takes its number",
          other == 0 and u.path(0) == "\\Scripts\\later.ts")
    u.until(0)


def loads_find_all(u, loads):
    """Whatever plays or is being read: a project's load finds the heap empty, as without SCRIPT"""
    u.use("\\Scripts\\long.ts")            # (instead of later.ts)
    u.until(0, (LOADING,))
    u.steps(10)
    held = HEAP_END - u.r32(fwrig.TOP)
    loads.found.clear()
    waited = u.run_command(LOAD, 0, "Set")
    check(f"a project's load while a script is read and 15 play: {held:,} bytes went before it, {waited} steps",
          loads.found == [(0, 0)], loads.found)
    u.steps(4, gui=True)
    u.gui("scr_keep", 0)                   # the new slots name none of them
    u.steps(3)
    check("none of the old project's is left", {u.state(n) for n in range(16)} == {NONE} and u.heap() == [])
    a = u.use("\\Scripts\\a.ts")
    u.until(a)
    u.gui("scr_keep", 1 << a)
    for kind, name, two in ((PACK, "Pack", "Set2"), (CLEAN, "Clean", "")):
        loads.found.clear()
        u.run_command(kind, 0, "Set", two)
        now = u.state(a)
        u.steps(3, gui=True)
        u.until(a)
        check(f"{name}: the heap is all its, the script comes back by itself",
              loads.found and set(loads.found) == {(0, 0)} and now != READY
              and u.state(a) == READY and u.told() == -1, (loads.found, now, u.state(a), u.error(a)))
    before = u.heap()
    u.run_command(SAVE, 0, "Set")
    u.run_command(SAVE, 1, "Set")
    check("Save, and Save with an .als: the scripts play on", u.state(a) == READY and u.heap() == before and
          any(k.endswith(".als") for k in u.card.tree()))
    u.forget()


def chosen_before(u):
    """A script is chosen, and before it is read a project that names it too is loaded, from a card so slow that this
    alone takes over 5 s: the script's own 5 s begin after it"""
    slow = []
    u.hook(PROJECT_LOADER, lambda: slow and u.later(slow.pop()))
    for path, state in (("\\Scripts\\a.ts", WAIT), ("\\Scripts\\long.ts", LOADING)):
        number = u.use(path)
        u.until(number, (state,))
        slow.append(6 * 375)
        u.run_command(LOAD, 0, "Set")
        same = u.use(path, "disk")
        u.steps(4, gui=True)
        u.gui("scr_keep", 1 << same)
        u.until(same)
        now = "waiting" if state == WAIT else "being read"
        check(f"chosen ({now}), then a project that takes 6 s to load: ready after it",
              not slow and same == number and u.state(same) == READY and u.told() == -1, (u.state(same), u.error(same)))
        u.forget()


if __name__ == "__main__":
    unit = Rig(FILES, clusters=512)
    room_for_a_project(unit)
    watched = Loads(unit)
    sixteen(unit)
    loads_find_all(unit, watched)
    chosen_before(unit)
    unit.sane("all of it")
    end()
