"""SCRIPT: a script that plays is chosen again (src/scripts/scr_load.c, scr_file.c): its file was changed on a computer.
 - it is read again beside the one that plays: at no moment is there none, and the new one takes its place
 - nothing has changed: the old one plays on, the very same
 - an import has changed: that counts too
 - the new file has an error, or takes over 5 s: that is told, and there is none
 - there is no memory for both: the first one goes, then the new one is read
 - every byte goes back"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrfilerig import *  # noqa: F401,F403

MINE, SHAPES_FILE = "\\Scripts\\mine.ts", "\\Scripts\\shapes.ts"
OTHER = HEAVY.replace("export default", "const more = 0.25;\nexport default")
OTHER_SHAPES = SHAPES.replace("Math.sin", "Math.cos")


def chosen_again(u, steps=60):
    """-> the program that plays at each step from now on, 0: none"""
    assert u.use(MINE) == 0
    seen = []
    for _ in range(steps):
        u.step()
        seen.append(u.ready(0)[0])
    return seen


def runs(values):
    """without repeats"""
    return [x for n, x in enumerate(values) if not n or values[n - 1] != x]


def in_memory(u):
    return sum(size for _, size in u.heap())


def nothing_changed(u):
    before, free, reads = u.ready(0), u.free, u.card.reads
    seen = chosen_again(u)
    same = runs(seen) == [before[0]] and u.ready(0) == before and u.free == free
    check("the same file: read again, and the same script plays on", u.card.reads > reads and same,
          (runs(seen), before, free - u.free))


def changed(u, path, text, what):
    before, held = u.ready(0)[0], in_memory(u)
    u.put(path, text)
    seen = runs(chosen_again(u))
    check(f"{what}: another program takes the place of the first, with never none in between",
          len(seen) == 2 and seen[0] == before and seen[1] not in (0, before), (seen, before))
    check(".. it is ready, with nothing to tell", (u.state(0), u.error(0), u.told()) == (READY, "", -1))
    check(".. only one of them is in memory", abs(in_memory(u) - held) < 0x100, (held, in_memory(u)))


def wrong_now(u):
    u.put(MINE, UNKNOWN)
    seen = runs(chosen_again(u))
    check("now it has an error: no script, and it is told", len(seen) == 2 and seen[1] == 0 and u.state(0) == ERROR and
          "unknown name" in u.error(0) and (u.told(), u.told()) == (0, -1), (seen, u.error(0)))
    u.put(MINE, HEAVY)
    chosen_again(u)
    check("put right and chosen again: it plays", u.state(0) == READY, u.error(0))


def over_five_seconds(u):
    """The pads leave the disk task too little time; then the card says nothing at all"""
    for words, silent in (("mine.ts: over 5 s to read", False), ("mine.ts: the card can't be read", True)):
        assert u.use(MINE) == 0
        u.step()
        plays, u.card.dead = u.state(0), silent
        for _ in range(3):
            u.later(900)
            u.disk()
        u.later(FIVE_SECONDS - 1800)
        told = u.state(0), u.error(0), u.told(), u.told()
        u.card.dead, u.card.left = False, None
        check(f"over 5 s, it plays until then: '{told[1]}'", plays == READY and told == (ERROR, words, 0, -1),
              (plays, told))
        u.steps(10)
        chosen_again(u)
        check("chosen once more: it plays", u.state(0) == READY, u.error(0))


def with_free(u, free, text):
    """The script chosen again as `text`, while somebody else has all the memory but `free` bytes"""
    lowest = u.r32(fwrig.LOW)
    u.put(MINE, text)
    u.e.w32(fwrig.LOW, u.r32(fwrig.TOP) - free)
    seen = runs(chosen_again(u))
    u.e.w32(fwrig.LOW, lowest)
    return seen


def no_room_for_both(u):
    """From the least memory in which both have room, a little less"""
    texts, held = [OTHER, HEAVY], in_memory(u)
    too_little, enough = 0, 0x40000
    while enough - too_little > 0x200:
        free = (enough + too_little) // 2
        texts.reverse()
        if 0 in with_free(u, free, texts[0]):
            too_little = free
            u.steps(60)
            if u.state(0) != READY:
                chosen_again(u)
        else:
            enough = free
    texts.reverse()
    seen = with_free(u, enough - held // 2, texts[0])
    check(f"{enough:,} bytes are enough for both. With less the first one goes, and the new one is read",
          len(seen) == 3 and seen[1] == 0 and u.state(0) == READY and u.told() == -1, (seen, u.state(0), u.error(0)))


def called_off(u):
    """A Save comes in the middle, then another script is chosen: it is brought up to date all the same"""
    u.put(MINE, HEAVY)
    chosen_again(u)
    heavy = u.ready(0)[0]
    u.put(MINE, OTHER)
    assert u.use(MINE) == 0
    u.step()
    other = u.use("\\Scripts\\light.ts")
    u.save()
    seen = [u.step() or u.ready(0)[0] for _ in range(60)]
    check("another one chosen in the middle, and a Save: both are ready, the changed one too", 0 not in seen and
          u.state(other) == READY and seen[-1] != heavy, (runs(seen), heavy, u.state(other)))


if __name__ == "__main__":
    unit = Unit({MINE: HEAVY, SHAPES_FILE: SHAPES, "\\Scripts\\light.ts": LIGHT})
    assert unit.use(MINE) == 0
    unit.until(0)
    unit.gui("scr_keep", 1)
    nothing_changed(unit)
    changed(unit, MINE, OTHER, "its file has changed")
    changed(unit, SHAPES_FILE, OTHER_SHAPES, "a file it imports has changed")
    wrong_now(unit)
    over_five_seconds(unit)
    no_room_for_both(unit)
    called_off(unit)
    unit.forget()
    check("nobody wants them: the heap is empty", unit.heap() == [])
    unit.sane("all of it")
    end()
