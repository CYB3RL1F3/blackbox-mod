"""SCRIPT's loader (scr_load.c, scr_file.c, scr_mem.c), one script at a time: what comes of a file, of its name, of
its errors, and that every byte goes back. (test_script_load_card.py: a card that is slow, dead or gone, and 500 KB;
test_script_load_project.py: a project's scripts.) The whole firmware runs, its RAM full of noise, with FatFs on a
card."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random

from scrloadrig import *  # noqa: F401,F403

LONG = "n" * 57 + ".ts"                    # 60 characters
DEEP = "\\Scripts" + "\\a folder of scripts" * 5
AT_MOST = DEEP + "\\" + "p" * (127 - len(DEEP) - 4) + ".ts"
FILES = {"\\Scripts\\light.ts": LIGHT, "\\Scripts\\heavy.ts": HEAVY, "\\Scripts\\shapes.ts": SHAPES,
         "\\Scripts\\unknown.ts": UNKNOWN,
         "\\Scripts\\objects.ts": OBJECTS, "\\Scripts\\throws.ts": THROWS, "\\Scripts\\endless.ts": ENDLESS,
         "\\Scripts\\twin.ts": LIGHT, "\\Scripts\\twin.js": UNKNOWN, "\\Scripts\\x.ts": LIGHT,
         f"\\Scripts\\{LONG}": LIGHT, AT_MOST: LIGHT,
         "\\Scripts\\dir.ts\\inside.ts": LIGHT, "\\Scripts\\over.ts": text_of(TEXT_MAX + 1), "\\Scripts\\noname": LIGHT,
         "\\Scripts\\needs.ts": 'import { shape } from "./nowhere";\n' + LIGHT, "\\Scripts\\empty.ts": ""}


def before_any(u):
    """Nothing is taken and next to nothing runs before the first script"""
    check("no block before the first script", u.gui("scr_takes") == value_of("BLOCK_BYTES", "scr_load.h")
          and u.heap() == [])
    check("no script: NONE, no words, nothing to tell",
          [u.state(0), u.error(0), u.name(0), u.path(0), u.told()] == [NONE, "", "", "", -1])
    u.gui("scr_keep", 0)
    u.gui("scr_cancel", 3)
    looked = []
    u.hook(u.S["scr_disk"], lambda: looked.append(1))
    u.steps(5)
    check("the disk task's pass does not even call it", not looked)
    free = u.free
    n = u.use("\\Scripts\\light.ts")
    took = free - u.free
    check(f"the first script takes the block, {took:,} bytes, once and for good",
          n == 0 and took == value_of("BLOCK_BYTES", "scr_load.h") + 16
          or took == value_of("BLOCK_BYTES", "scr_load.h"), took)
    check("it waits", u.state(0) == WAIT)
    watch = Watch(u)
    passes = u.until(0)
    # (the reader stops for the others long before 100,000 instructions: more passes than it needs, each a short one)
    work, longest = sum(watch.steps), max(watch.steps)
    check(f"a small script is ready after {passes} passes, {work:,} instructions, {longest:,} at once",
          u.state(0) == READY and passes <= 16 and work <= 250000 and longest <= 100000, (u.state(0), u.error(0)))
    program, instances = u.ready(0)
    check("its program and its first instance are there", program and len(instances) == 1, (program, instances))
    check("its row: the name alone, the path as it was", (u.name(0), u.path(0)) == ("light", "\\Scripts\\light.ts"),
          (u.name(0), u.path(0)))
    check("nothing to tell", (u.told(), u.error(0)) == (-1, ""))


def idle_cost(u):
    """What a pass of the disk task's loop costs"""
    def cost():
        before = u.meter.count
        u.as_disk("scr_disk")
        return u.meter.count - before
    one = cost()
    u.gui("scr_keep", 1)
    u.gui("scr_keep", 0)
    u.steps(5)
    none = cost()
    check(f"a pass costs {none} instructions with no script left, {one} with one that plays",
          none <= 650 and one <= 900)


def errors(u):
    """Each kind of file that does not become a program: its words, once, and nothing kept"""
    empty = u.free
    for name, words in (("unknown", "unknown.ts line 3: unknown name spede"), ("none", "no file none.ts"),
                        ("dir", "no file dir.ts"),
                        ("over", "over.ts: the script is over 500 KB"), ("needs", "needs.ts line 1: no file ./nowhere"),
                        ("throws", "oh no"),
                        ("endless", "too long, or an endless loop"), ("no\\such\\folder", "no file folder.ts")):
        reads = u.card.reads
        n = u.use(f"\\Scripts\\{name}.ts")
        u.until(n)
        said = u.error(n)
        check(f"{name}: '{said}'", u.state(n) == ERROR and words in said and len(said) <= 52, (u.state(n), said))
        check(f"{name}: told once", (u.told(), u.told(), u.error(n)) == (n, -1, said))
        if name == "over":
            check("over: its folder is looked at, not one of its pieces",
                  u.card.reads - reads < TEXT_MAX // 0x4000 // 3, u.card.reads - reads)
        check(f"{name}: no program", u.ready(n) == (0, {}))
    u.steps(4)
    check("nothing of them is in memory", u.free == empty and u.heap() == [], (empty - u.free, u.heap()))
    u.forget()


def names(u):
    """The names a card has"""
    for path, name in (("\\Scripts\\x.ts", "x"), (f"\\Scripts\\{LONG}", LONG[:-3]),
                       (AT_MOST, AT_MOST[len(DEEP) + 1:-3]), ("\\Scripts\\noname", "noname")):
        n = u.use(path)
        u.until(n)
        check(f"{len(path)} characters: ready, its row '{u.name(n)[:12]}..'",
              u.state(n) == READY and u.name(n) == name and u.path(n) == path,
              (u.state(n), u.error(n), u.name(n)))
    check("128 characters: refused", u.use(AT_MOST[:-3] + "p.ts") == -1)
    check("no name: refused", (u.use("\\Scripts\\"), u.use("")) == (-1, -1))
    ts, js = u.use("\\Scripts\\twin.ts"), u.use("\\Scripts\\twin.js")
    u.until(ts)
    u.until(js)
    check("twin.ts and twin.js are two scripts", ts != js and (u.state(ts), u.state(js)) == (READY, ERROR)
          and "twin.js" in u.error(js), u.error(js))
    check("other capitals, the other slash: the same script", u.use("/scripts/TWIN.ts") == ts and u.state(ts) == READY)
    heavy = u.use("\\Scripts\\heavy.ts")
    u.until(heavy)
    check("an import without its ending is found", u.state(heavy) == READY, u.error(heavy))
    u.forget()


def once_more(u):
    """A script that had an error is read again when it is chosen again"""
    n = u.use("\\Scripts\\late.ts")
    u.until(n)
    first = u.state(n), u.error(n)
    u.card.img.add("\\Scripts\\late.ts", LIGHT.encode())
    u.card.mount()
    again = u.use("\\Scripts\\late.ts")
    waits = u.state(n), u.error(n)
    u.until(n)
    check("no file, then there is one: read again under the same number",
          first == (ERROR, "no file late.ts") and again == n and waits == (WAIT, "")
          and u.state(n) == READY, (first, again, waits, u.state(n)))
    u.forget()


def back_to_the_byte(u):
    """Any order of coming and going leaves the memory as it was"""
    rng, empty = random.Random(213), u.free
    paths = [f"\\Scripts\\{x}.ts" for x in ("light", "heavy", "objects", "twin", "x", "unknown")]
    lowest, named = empty, set()
    for _ in range(40):
        path = rng.choice(paths)
        n = u.use(path)
        if rng.random() < .8:
            u.until(n)
        named = {k for k in named if rng.random() < .6} | {n}
        u.gui("scr_keep", sum(1 << k for k in named))
        u.steps(rng.randrange(4))
        u.heap()
        lowest = min(lowest, u.free)
    u.forget()
    check("40 comings and goings: the memory back to the byte, the heap empty", u.free == empty and u.heap() == [],
          (empty - u.free, u.heap()))
    check(f"the holes were used again: never more than {empty - lowest:,} bytes at once", empty - lowest < 400_000)


def without_bank_2():
    """No BBEXTRA.BIN: not one instruction of bank 2, so none of SCRIPT"""
    u = Rig({}, b2live=False)
    ran = []
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, at, size, d: ran.append(at), begin=u.S["scr_disk"] & ~0xFFF,
                  end=(u.S["scr_disk"] & ~0xFFF) + 0x1FFF)
    u.uc.ctl_flush_tb()
    u.steps(10, gui=True)
    check("without bank 2 nothing of it runs", not ran and not u.s.b.crashes, ran[:3])


if __name__ == "__main__":
    unit = Rig(FILES, clusters=1024)
    for case in (before_any, idle_cost, errors, names, once_more, back_to_the_byte):
        case(unit)
    unit.sane("all of it")
    without_bank_2()
    end()
