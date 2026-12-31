"""New over a project that is there (bigproj.c, "NEW OVER A FILE THAT IS THERE"): when no project of the card can be read, stock
makes an empty "New Preset", over the one that has that name. Stock's own FatFs on a card in memory, the unit's own commands
(test_bigproj_ui.py's rig), RAM noise at power-on, one unit, no restart:
  big       the card's only project, 2,048 notes, named "New Preset", a sector of it does not read: an empty one opens, as stock does;
            the file is there, whole, as preset.old, and the message says so
  again     the same with a small one, preset.old taken: "preset 2.old", and preset.old is not touched
  refused   a card that does not rename: New writes nothing over the file, and once it reads it is open again, whole
  a loop    a card that takes files and gives none back: stock tries for ever; one file is put aside, not one a round
  New       from the screen, a name that is free: as ever, nothing put aside. One the unit has not listed: it is kept, and said"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

from unicorn.arm_const import UC_ARM_REG_SP

import cardrig
import fwrig
import test_saveload_ui as T
from bigrig import cexpr, lay, project
from test_bigproj_notes import events, held, seqs
from test_bigproj_ui import DISK, U, P
from test_saveload_ui import APP, SCRATCH, check

NEW, RENAME = "New Preset", 0x080876C8


def old(k, name=NEW):
    return f"\\Presets\\{name}\\preset{'' if k == 1 else f' {k}'}.old"


class V(U):
    torn = blind = None

    def olds(self):
        return sorted(p for p in self.card.tree() if p.endswith(".old"))

    def file(self, name=NEW):
        return self.card.tree().get(P(name), b"")

    def where(self, name=NEW):
        """a project's file: its first byte's place on the card"""
        d = self.file(name)
        at = [i for i in range(0, len(self.card.img.d), 512) if self.card.img.d[i:i + 512] == d[:512] and self.card.img.d[i:i + len(d)] == d]
        assert len(at) == 1, at
        return at[0]

    def mark(self, tempo):
        """... that no other file is: its tempo, on the card -> the file"""
        d, at = self.file(), self.where()
        k = re.search(rb'globtempo="(\d+)"', d)
        new = str(tempo).encode()
        assert len(new) == len(k[1])
        self.card.img.d[at + k.start(1):at + k.end(1)] = new
        return self.file()

    def stack(self, fill=False):
        """the disk task's: the part never used so far"""
        base = next(self.r32(t + 0x30) for t in map(self.r32, fwrig.THREAD_HANDLES) if self.r32(t + 0x30) < self.s.disk_sp <= self.r32(t + 0x30) + 0x4000)
        saved = self.uc.context_save()
        self.uc.context_restore(self.s.tasks["disk"]["ctx"])
        n = self.uc.reg_read(UC_ARM_REG_SP) - base
        self.uc.context_restore(saved)
        if fill:
            self.uc.mem_write(base, b"\xa5" * n)
        return next(i for i, b in enumerate(bytes(self.uc.mem_read(base, n))) if b != 0xA5) if not fill else n

    def tear(self, name=NEW):
        """a sector 3/4 through it does not read any more"""
        self.torn = (self.where(name) + len(self.file(name)) * 3 // 4) // 512

    def watch(self):
        read = self.card.read

        def bad():
            sec, n = self.e.arg(2), self.e.arg(3)
            head = bytes(self.card.img.d[sec * 512:sec * 512 + 512])
            if (self.torn is not None and sec <= self.torn < sec + n) or (self.blind and b"<?xml" in head):
                self.e.ret(1)
            else:
                read()
        self.e.stubs[cardrig.SD_READ] = bad
        self.uc.ctl_flush_tb()


def main():
    b = fwrig.Sim(fwrig.IMAGE, True, {})
    b.settle(5)
    base = b.save_project()[2]
    big = project(base, seqs(2048), 120)
    u = V({P(NEW): big, "\\Presets\\Hidden\\preset.xml": project(base, {(0, 0): [lay({}, events(7, 1))]}, 99)})
    u.until(lambda: u.r32(DISK + 0x32C) >= 2)
    u.uc.mem_write(SCRATCH + 0x600, b"Hidden\0")
    u.tcall(0x0804279E, DISK + 0x32C, SCRATCH + 0x600)     # (off the unit's list)
    u.watch()
    u.stack(fill=True)
    says = lambda why, k: ["Project not loaded", why, f"Kept as preset{'' if k == 1 else f' {k}'}.old"]  # noqa: E731
    empty = lambda: u.project() == NEW and u.ram_notes() == 0 and sum(map(len, held(u.file()).values())) == 0  # noqa: E731

    u.tear()
    got = u.load(NEW)
    t = u.card.tree()
    check("a big one, the card's only project, does not read: it is kept, byte for byte", t.get(old(1)) == big and u.olds() == [old(1)],
          (u.olds(), [(p, len(d)) for p, d in t.items() if d is not None and "Presets" in p]))
    check("... an empty one is open in its place", empty(), (u.project(), u.ram_notes()))
    check("... the message says why, and where it is", got[1] == says("Card error", 1) and u.drawn(), got)
    u.seconds(6)

    second = u.mark(133)
    u.tear()
    got = u.load(NEW)
    t = u.card.tree()
    check("a small one, preset.old taken: the next name, and preset.old as it was", t.get(old(2)) == second and t.get(old(1)) == big and u.olds() == sorted((old(1), old(2))), u.olds())
    check("... an empty one is open, the message has the name", empty() and got[1] == says("Card error", 2), got)
    u.seconds(6)

    third = u.mark(144)
    u.tear()
    tries = [0]

    def refuse():
        tries[0] += 1
        u.e.ret(1)
    u.e.stubs[RENAME] = refuse
    u.uc.ctl_flush_tb()
    u.ask(0x08090B78, DISK, NEW)
    u.until(lambda: tries[0] >= 2, 200)
    check("a card that does not rename: nothing is written over the file, stock tries again", tries[0] >= 2 and u.file() == third and len(u.olds()) == 2,
          (tries[0], u.file() == third, u.olds()))
    u.torn = None
    u.until(lambda: u.idle() and u.r32(DISK + 0x120) == u.r32(DISK + 0x124), 60)
    u.steps(12)
    check("... it reads again: it is the one that is open", u.project() == NEW and u.file() == third and u.r8(APP + 0x8CC3) == 0 and len(u.olds()) == 2, (u.project(), u.olds()))
    u.e.stubs.pop(RENAME)
    u.uc.ctl_flush_tb()
    u.seconds(6)

    news = [0]
    u.e.uc.hook_add(4, lambda uc, a, s, d: news.__setitem__(0, news[0] + 1), begin=0x08092C58, end=0x08092C58)      # (UC_HOOK_CODE)
    u.uc.ctl_flush_tb()
    u.blind = True
    u.ask(0x08090B78, DISK, NEW)
    u.until(lambda: news[0] >= 5, 400)
    check(f"a card that gives no file back: {news[0]} rounds of stock's, one file put aside", news[0] >= 5 and u.card.tree().get(old(3)) == third and len(u.olds()) == 3, (news[0], u.olds()))
    u.blind = False
    u.until(u.idle, 60)
    u.steps(12)
    check("... until it reads: the empty one is open", empty() and len(u.olds()) == 3, (u.project(), u.ram_notes(), u.olds()))
    u.seconds(6)

    u.ask(0x0809E160, APP, "Fresh")
    u.until(u.idle, 60)
    u.steps(14)
    check("New from the screen, a free name: made and open, nothing put aside, nothing said",
          u.project() == "Fresh" and len(u.file("Fresh")) > 1000 and len(u.olds()) == 3 and u.lines() is None, (u.project(), u.olds(), u.lines()))
    hidden = u.file("Hidden")
    u.ask(0x0809E160, APP, "Hidden")
    u.until(u.idle, 60)
    u.steps(14)
    check("... a name the unit has not listed: that project is kept, and it says so",
          hidden and u.card.tree().get(old(1, "Hidden")) == hidden and u.ram_notes() == 0 and u.lines() == ["A project was there", "Kept as preset.old"],
          (u.project(), u.olds(), u.lines()))
    j = u.s.call(u.e.sym["j3_block"])[1]
    u.seconds(6)
    check("nothing left for the next frame to do, the card sound, no transfer its DMA cannot do", u.r32(j + cexpr("J3_BIGP")) == 0 and u.card.check() and not u.card.bad,
          (hex(u.r32(j + cexpr("J3_BIGP"))), u.card.bad[:4]))
    left = u.stack()
    check(f"the disk task's stack: {left:,} bytes never used", left >= 1000, left)
    print("%d FAIL" % T.fails if T.fails else "all pass")
    sys.exit(bool(T.fails))


if __name__ == "__main__":
    main()
