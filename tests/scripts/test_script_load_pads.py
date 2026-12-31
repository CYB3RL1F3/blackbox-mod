"""SCRIPT's loader (scr_load.c, scr_mem.c) and the scripts that play: an instance a pad, no memory for one more, an
error while it plays, an .als written beside them. The whole firmware runs, its RAM full of noise, with FatFs on a
card (scrloadrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from scrloadrig import *  # noqa: F401,F403

FILES = {"\\Scripts\\a.ts": OBJECTS, "\\Scripts\\b.ts": OBJECTS, "\\Scripts\\c.ts": OBJECTS,
         "\\Scripts\\later.ts": THROWS_LATER}
ALWAYS_LEFT = 0x14000                      # scr_load.h ROOM_LEFT
PAD_STORE = 0x24020088 + 0x1840
SCRIPT_SOURCE = 0x1100                     # scr.h SCR_SRC


def follow(u, scripts, pads=range(16)):
    """these pads follow these scripts, for scr_slots alone: the pads' own slots are as before after it"""
    slots = TEXTS + 0x8000
    for k, n in enumerate(scripts):
        u.uc.mem_write(slots + 12 * k, struct.pack("<iHHhH", 1000, SCRIPT_SOURCE + n, 0x12, k, 0))
    stores = [PAD_STORE + (p >> 2) * 0xF0 + (p & 3) * 0x30 for p in pads]
    before = [bytes(u.uc.mem_read(s + 0x10, 6)) for s in stores]
    for s in stores:
        u.uc.mem_write(s + 0x10, struct.pack("<IH", slots, len(scripts)))
    u.gui("scr_slots")
    for s, b in zip(stores, before):
        u.uc.mem_write(s + 0x10, b)


def settle(u, scripts):
    """steps until nothing has moved for a while: with the memory full a script that is chosen again is read anew"""
    before, still = None, 0
    while still < 60:
        u.step()
        now = [(u.state(n), len(u.ready(n)[1])) for n in scripts]
        before, still = now, still + 1 if now == before else 0


class Order:
    """In which order the loader asks the engine which instances a script takes, enters the critical section and lets an
    instance go"""
    ENTER = 0x08087FD8                     # scr_load.h fw_critical_enter

    def __init__(self, u):
        self.seen = []
        for name, at in (("enter", self.ENTER), ("ask", u.S["scr_insts"] & ~1), ("free", u.S["scr_memory_leave"] & ~1)):
            u.uc.hook_add(UC_HOOK_CODE, lambda uc, address, size, name: self.seen.append(name), name, at, at)
        u.uc.ctl_flush_tb()

    def before_the_first_free(self):
        return self.seen[:self.seen.index("free")][-2:] if "free" in self.seen else None


def stopped(u):
    """An error while it plays"""
    n = u.use("\\Scripts\\later.ts")
    u.until(n)
    u.gui("scr_keep", 1 << n)
    program, instances = u.ready(n)
    instance = next(iter(instances.values()))
    result, k = 0, 0
    while not result and k < 100:
        u.uc.mem_write(TEXTS + 0x7000, bytes(8))
        result, k = u.gui("sc_call", program, instance, 4000, TEXTS + 0x7000), k + 1
    u.gui("scr_stopped", n, instance, result)
    at_once = u.ready(n)[0], u.state(n)
    u.steps(4)
    check(f"an error at its call {k}: no more calls at once, then its words: '{u.error(n)}'",
          1 < k < 100 and at_once == (0, ERROR) and "oh no" in u.error(n)
          and (u.told(), u.told()) == (n, -1) and u.heap() == [], (k, at_once, u.error(n), u.heap()))
    u.forget()


def instances(u):
    """An instance a pad where a script hears its pad, as the slots come and go; no memory for one more: said once,
    tried again"""
    a, b, c = (u.use(f"\\Scripts\\{x}.ts") for x in "abc")
    for n in (a, b, c):
        u.until(n)
    follow(u, [a], range(3))
    u.steps(12)
    check("three pads, three instances", set(u.ready(a)[1]) == {0, 1, 2}, u.ready(a))
    order = Order(u)
    follow(u, [a], [2, 7])
    u.steps(8)
    check("two of them gone, one more", set(u.ready(a)[1]) == {2, 7}, u.ready(a))
    check("which ones may go is asked inside the critical section: no slot can come back in between",
          order.before_the_first_free() == ["enter", "ask"], order.seen[:12])
    b, c = (u.use(f"\\Scripts\\{x}.ts") for x in "bc")
    follow(u, [a, b, c])
    settle(u, (a, b, c))
    there = [len(u.ready(n)[1]) for n in (a, b, c)]
    said = [n for n in (a, b, c) if u.error(n)]
    check(f"48 instances do not fit: {sum(there)} are there, {u.free:,} bytes stay free",
          16 < sum(there) < 48 and ALWAYS_LEFT <= u.free < ALWAYS_LEFT + 60_000,
          (there, u.free))
    check(f"all three play on, '{u.error(said[0]) if said else ''}' is told once each",
          {u.state(n) for n in (a, b, c)} == {READY} and
          sorted(u.told() for _ in said) == said and u.told() == -1, said)
    follow(u, [a, b])
    u.steps(60)
    check("one script less: the others get theirs", [len(u.ready(n)[1]) for n in (a, b)] == [16, 16] and u.told() == -1
          and not u.error(a) + u.error(b),
          ([len(u.ready(n)[1]) for n in (a, b)], u.error(a), u.error(b)))
    return a, b


def als_in_need(u, scripts):
    """Something else has taken permanent memory since: an .als gets what it needs from the scripts, a plain Save takes
    nothing"""
    u.gui(0x0804436C, u.free - 70_000)
    before = u.heap()
    u.run_command(SAVE, 0, "Set")
    plain = u.heap() == before and u.state(scripts[0]) == READY
    u.run_command(SAVE, 1, "Set")
    check("70 KB free: Save leaves the scripts alone, with an .als they make room",
          plain and u.state(scripts[0]) == WAIT, (plain, u.state(scripts[0])))
    u.until(scripts[1])
    check("and come back after it", {u.state(n) for n in scripts} == {READY},
          [(u.state(n), u.error(n)) for n in scripts])


if __name__ == "__main__":
    unit = Rig(FILES, reads_slots=True)
    stopped(unit)
    als_in_need(unit, instances(unit))
    unit.sane("all of it")
    end()
