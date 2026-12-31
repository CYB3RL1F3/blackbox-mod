"""SCRIPT's loader (scr_load.c, scr_mem.c) and a project after a project: whose scripts go, whose stay, and when
their memory goes. The whole firmware runs, its RAM full of noise, with FatFs on a card (scrloadrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrloadrig import *  # noqa: F401,F403

SIXTEEN = [f"\\Scripts\\s{i}.ts" for i in range(16)]
FILES = {p: LIGHT for p in SIXTEEN}
FILES.update({"\\Scripts\\seventeen.ts": LIGHT, "\\Scripts\\a.ts": OBJECTS})


def old_and_new(u):
    """The old project's scripts go when the new one is there, not before: a project that can not be read leaves them"""
    old = [u.use(p) for p in SIXTEEN]
    u.gui("scr_keep", 0xFFFF)
    u.until(old[-1])
    u.run_command(LOAD, 0, "Not there")
    during = {u.state(n) for n in old}
    u.steps(6, gui=True)
    u.until(old[-1])
    check("a project that is not there: the old one's scripts are read again, under their numbers",
          during == {WAIT} and [(u.state(n), u.path(n)) for n in old] == [(READY, p) for p in SIXTEEN], (during, old))
    u.run_command(LOAD, 0, "Set")
    new = [u.use(p, "disk") for p in ("\\Scripts\\a.ts", SIXTEEN[5], "\\Scripts\\seventeen.ts")]
    u.steps(4, gui=True)
    u.gui("scr_keep", sum(1 << n for n in new))
    for n in new:
        u.until(n)
    check("16 of the old project, 3 of the new one, one of them the same: that keeps its number, the others get one",
          new[1] == old[5] and len(set(new)) == 3 and [u.state(n) for n in new] == [READY] * 3
          and [u.state(n) for n in range(16)].count(NONE) == 13, (new, [u.state(n) for n in range(16)]))
    u.forget()


def held_until_read(u):
    """What a script had stays in memory until the audio task can not be in it any more"""
    n = u.use("\\Scripts\\a.ts")
    u.until(n)
    held = u.heap()
    u.gui("scr_keep", 1 << n)
    u.gui("scr_keep", 0)
    seen = [u.ready(n) == (0, {}), u.disk() and u.heap() == held]
    u.step()
    seen.append(u.heap() == held)
    u.steps(2)
    check("let go: nobody finds it any more, its memory waits for two audio blocks",
          seen == [True] * 3 and u.heap() == [], (seen, u.heap()))


if __name__ == "__main__":
    unit = Rig(FILES)
    unit.run_command(SAVE, 0, "Set")
    old_and_new(unit)
    held_until_read(unit)
    unit.sane("all of it")
    end()
