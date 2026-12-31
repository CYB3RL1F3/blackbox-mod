"""SCRIPT's loader (scr_file.c, scr_mem.c) and long scripts, up to 500 KB, the most there may be: how long each
takes, how much at a time, how much memory, how much of the job's stack. The whole firmware runs, its RAM full of
noise, with FatFs on a card (scrloadrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrloadrig import *  # noqa: F401,F403

MOMENT = 300_000                           # instructions: under 1 ms at 400 MHz
ROOM_LEFT = 0x14000                        # scr_load.h: always left free

PLAIN = """function shape%d(x: number, amount: number): number {
  const place = x * 2 + amount;
  return place > 1 ? Math.sin(place * 3) : place %% 1;
}
"""
PLAIN_END = "export default (audio: Audio, clock: Clock) => shape0(clock.beats, 0.5) + shape1(clock.beats, 0);\n"
CLASS = """  class Wave%d {
    phase = 0;
    constructor(speed: number) { this.speed = speed; }
    next(amount: number): number {
      this.phase = (this.phase + this.speed) %% 1;
      return Math.sin(this.phase * 2 * Math.PI) * amount;
    }
  }
"""
CLASSES_END = "export default (audio, clock) => clock.beats % 1;\n"
A_FUNCTION = 40                            # classes in one
CLASSES_MOST = 490_000                     # bytes of them that an empty project has the memory for


def code_of(size):
    """a script of that many bytes, all of it functions"""
    count = (size - len(PLAIN_END)) // len(PLAIN % 9999)
    text = "".join(PLAIN % n for n in range(count))
    return text + " " * (size - len(text) - len(PLAIN_END)) + PLAIN_END


def classes_of(size):
    """.. all of it classes: what takes the reader most room for its bytes. Functions that nobody calls have them, or
    they would fill the script's own memory"""
    several = "".join(CLASS % n for n in range(A_FUNCTION))
    count = (size - len(CLASSES_END)) // (len(several) + 40)
    text = "".join(f"function never{n}() {{\n{several}}}\n" for n in range(count))
    return text + " " * (size - len(text) - len(CLASSES_END)) + CLASSES_END


class Load:
    """One script read, and what it took"""

    def __init__(self, u, watch, path):
        self.empty, self.reads, before = u.free, u.card.reads, len(watch.steps)
        self.number, self.passes, self.lowest = u.use(path), 0, u.free
        while u.state(self.number) not in (READY, ERROR):
            u.disk()
            self.passes += 1
            self.lowest = min(self.lowest, u.free)
        self.steps, self.reads = watch.steps[before:], u.card.reads - self.reads
        self.ready, self.error = u.state(self.number) == READY, u.error(self.number)

    def words(self):
        return (f"{self.passes:,} passes of the loop, {self.reads} reads, {sum(self.steps) / 1e6:.1f} M instructions, "
                f"{self.empty - self.lowest:,} bytes of memory")


def of_code(u, watch):
    """5, 50 and 500 KB of functions"""
    for name in ("5 KB", "50 KB", "500 KB"):
        load = Load(u, watch, f"\\Scripts\\{name}.ts")
        check(f"{name} of functions: {load.words()}", load.ready, load.error)
        check(f"{name}: never more than {max(load.steps):,} instructions between two halts ({MOMENT:,})",
              max(load.steps) <= MOMENT, sorted(load.steps)[-5:])
        u.forget()


def of_classes(u, watch):
    """All classes: the reader needs more room than script.h's SC_ROOM says, and gets all there is"""
    load = Load(u, watch, "\\Scripts\\classes.ts")
    usual = value_of("SC_ROOM(SC_TEXT_MAX) + READ_BYTES", "scr_load.h")
    check(f"{CLASSES_MOST // 1024} KB of classes: {load.words()}", load.ready and load.empty - load.lowest > usual and
          load.lowest >= ROOM_LEFT, (load.error, load.lowest))
    u.forget()


def the_longest(u, watch):
    """500 KB, most of it words nobody runs: how much of the job's stack"""
    stack = u.block() + value_of("__builtin_offsetof(struct loader, stack)", "scr_load.h")
    size = value_of("JOB_STACK_BYTES", "scr_load.h")
    u.uc.mem_write(stack, b"\xa5" * size)
    watch.waits = 0
    load = Load(u, watch, "\\Scripts\\most.ts")
    check(f"500 KB of comments: {load.words()}", load.ready, load.error)
    check(f"never more than {max(load.steps):,} instructions between two halts ({MOMENT:,})",
          max(load.steps) <= MOMENT, sorted(load.steps)[-5:])
    check("the streams' queue was served between any two of its steps", watch.waits <= 1, watch.waits)
    check(f"{load.lowest:,} bytes of memory are left at the least", load.lowest >= 0x10000)
    used = size - next(i for i, c in enumerate(u.uc.mem_read(stack, size)) if c != 0xA5)
    check(f"the job's stack: {used} of {size} bytes, room for an interrupted task's registers and half as much again",
          used * 3 // 2 + 212 <= size, used)
    u.forget()
    check("500 KB back to the byte", u.free == load.empty, load.empty - u.free)


if __name__ == "__main__":
    files = {"light": LIGHT, "most": text_of(TEXT_MAX), "classes": classes_of(CLASSES_MOST),
             "5 KB": code_of(5_000), "50 KB": code_of(50_000), "500 KB": code_of(TEXT_MAX)}
    unit = Rig({f"\\Scripts\\{name}.ts": text for name, text in files.items()}, clusters=1024)
    unit.use("\\Scripts\\light.ts")
    unit.forget()
    watched = Watch(unit)
    the_longest(unit, watched)
    of_code(unit, watched)
    of_classes(unit, watched)
    unit.sane("all of it")
    end()
