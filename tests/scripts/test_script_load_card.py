"""SCRIPT's loader (src/scripts/scr_file.c) and the card: slow (each read 20 ms), silent, taken out. The streams, the
GUI and the sound go on during each: the job lets the disk task's loop go round, and never works longer than a moment.
The whole firmware runs, its RAM full of noise, with FatFs on a card (scrloadrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrloadrig import *  # noqa: F401,F403

FILES = {"\\Scripts\\light.ts": LIGHT, "\\Scripts\\other.ts": LIGHT, "\\Scripts\\third.ts": LIGHT,
         "\\Scripts\\long.ts": text_of(60_000)}
SLOW = 8                                   # audio blocks a read takes: 21 ms


def slow_card(u, watch):
    """20 ms a read: the script comes, later, and the GUI draws at every step on the way"""
    u.card.wait = SLOW
    looks = []
    u.hook(u.static("wt_voice", "wt_heap_in", "live_scan"), lambda: looks.append(u.blocks))
    n, before = u.use("\\Scripts\\long.ts"), u.blocks
    seen, frames = set(), 0
    while u.state(n) not in (READY, ERROR):
        seen.add(u.state(n))
        u.step(gui=True)
        frames += 1
    took = u.blocks - before
    check(f"60 KB at 20 ms a read: ready after {took * 128 / 48:.0f} ms, {frames} frames of the GUI on the way",
          u.state(n) == READY and
          frames >= took // 2 and seen == {WAIT, LOADING}, (u.state(n), u.error(n), seen, frames))
    check("the streams' queue was served between any two of its steps", watch.waits <= 1, watch.waits)
    check("the Wavetable's rows were looked at after each of its steps: they stay live", len(looks) >= len(watch.steps),
          (len(looks), len(watch.steps)))
    u.forget()


def over_five_seconds(u):
    """The card answers, but the pads leave the disk task little: 2.7 s go by between two of the load's steps. It fails
    and says so; chosen again when there is time, it is there"""
    u.card.wait, empty = 0, u.free
    n = u.use("\\Scripts\\long.ts")
    u.until(n, (LOADING,))
    for steps in range(1, 10):
        u.later(1000)
        u.disk()
        if u.state(n) == ERROR:
            break
    check("card and reader together over 5 s: an error, told once", steps == 2 and
          (u.state(n), u.error(n), u.told(), u.told()) == (ERROR, "long.ts: over 5 s to read", n, -1),
          (steps, u.state(n), u.error(n)))
    u.steps(4)
    check("nothing of it is left", u.free == empty and u.heap() == [], empty - u.free)
    again = u.use("\\Scripts\\long.ts")
    u.until(again)
    check("chosen again: it is there", again == n and u.state(n) == READY, u.error(n))
    u.forget()


def called_off(u, watch):
    """BACK, or another script, during a load"""
    empty, files = u.free, watch.opened - watch.closed
    n = u.use("\\Scripts\\long.ts")
    u.until(n, (LOADING,))
    u.steps(12)
    u.gui("scr_cancel", n)
    check("BACK: its number is free at once", u.state(n) == NONE and u.state(n) == NONE)
    u.steps(30)
    check("BACK: its file closed, its memory back to the byte",
          u.free == empty and u.heap() == [] and watch.opened - watch.closed == files,
          (empty - u.free, watch.opened - watch.closed - files))
    first = u.use("\\Scripts\\long.ts")
    u.until(first, (LOADING,))
    u.steps(12)
    second = u.use("\\Scripts\\light.ts")
    u.until(second)
    check("another one chosen meanwhile comes first; the first one waits",
          (u.state(second), u.state(first)) == (READY, WAIT) or
          (u.state(second), u.state(first)) == (READY, LOADING), (u.state(second), u.state(first)))
    u.until(first)
    check(".. and comes after it", u.state(first) == READY, u.error(first))
    u.gui("scr_keep", 1 << first)
    u.gui("scr_cancel", first)
    check("BACK on one that is there and named: nothing happens to it", u.state(first) == READY)
    u.forget()
    check("all of it back to the byte", u.free == empty and watch.opened - watch.closed == files, empty - u.free)


def silent_card(u):
    """A card that never answers: 5 s for the GUI, whatever the driver does; then everything works again"""
    empty = u.free
    u.card.wait, u.card.dead = 0, True
    n, before = u.use("\\Scripts\\other.ts"), u.blocks
    u.steps(20, gui=True)
    check("a card that is silent: the script loads, the GUI and the sound go on",
          u.state(n) == LOADING and u.blocks - before >= 20)
    u.later(before + FIVE_SECONDS - u.blocks)
    check("still at 5 s", u.state(n) == LOADING)
    u.later(1)
    check("an error past them",
          (u.state(n), u.error(n), u.told(), u.told()) == (ERROR, "other.ts: the card can't be read", n, -1),
          u.error(n))
    waiting = u.use("\\Scripts\\third.ts")
    u.steps(4, gui=True)
    check("the next one waits for the disk task", u.state(waiting) == WAIT, u.state(waiting))
    u.later(FIVE_SECONDS + 1)
    check(".. not longer than 5 s", u.state(waiting) == ERROR, u.state(waiting))
    u.card.dead, u.card.left = False, None
    u.steps(10)
    again = u.use("\\Scripts\\other.ts")
    u.until(again)
    check("the card answers again: so does the disk task, and the script is there", again == n and u.state(n) == READY,
          u.error(n))
    u.card.dead = True
    u.card.gives_up = 3                    # (blocks, to see it at once)
    third = u.use("\\Scripts\\third.ts")
    u.until(third)
    u.card.dead, u.card.gives_up = False, SlowCard.gives_up
    u.steps(5)
    check("the driver gives up: the same error, and no other script is hurt",
          (u.state(third), u.state(n)) == (ERROR, READY) and
          "can't be read" in u.error(third), (u.state(third), u.error(third)))
    u.forget()
    check("nothing of them is left", u.free == empty and u.heap() == [], empty - u.free)


def no_card(u):
    """Taken out before and during a load, and put back"""
    u.card.out = True
    n = u.use("\\Scripts\\light.ts")
    u.until(n)
    check("no card: an error", u.state(n) == ERROR and "can't be read" in u.error(n), u.error(n))
    u.card.out = False
    n = u.use("\\Scripts\\light.ts")
    u.until(n)
    check("put back: the script is there", u.state(n) == READY, u.error(n))
    n = u.use("\\Scripts\\long.ts")
    u.until(n, (LOADING,))
    u.steps(6)
    u.card.out = True
    u.until(n)
    check("taken out during a load: an error", u.state(n) == ERROR and "can't be read" in u.error(n), u.error(n))
    u.card.out = False
    u.forget()


if __name__ == "__main__":
    unit = Rig(FILES, clusters=512)
    unit.use("\\Scripts\\light.ts")
    unit.forget()
    watched = Watch(unit)
    slow_card(unit, watched)
    over_five_seconds(unit)
    called_off(unit, watched)
    silent_card(unit)
    no_card(unit)
    unit.sane("all of it")
    end()
