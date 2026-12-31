"""Big projects on the screens (bigproj.c), with nothing answered by the test: stock's FatFs on a card in memory, the glass,
the unit's own commands (test_saveload_ui3.py's rig). RAM noise at power-on. In this order, one unit, no restart:
  a pattern too big for the memory   the project does not load: another one of the list does, as stock does for a file it cannot
                  read, and a message says why, on the glass; the file is untouched, and so is the one loaded instead
  a cut file      the same, "Not a valid project" (this one fits: stock's own parser refuses it, and stock says nothing)
  a sector that goes bad once the file has been counted and looked through   the same, "Card error": the loader had cells
                  of it already, none is left
  an older project   (PROJECT.xml in the card's root) whose newer file is cut: stock opens the older one and writes it anew; nothing said
  Pack            of that project: stock ends without an answer and the screens wait for ever; they do not
  Clean           of that project: no WAV is deleted. Of a big one that loads: the one no pad has, only that
  Save As         a big project saved under another name and opened again there; every note in both files
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

import cardrig
import fwrig
import test_saveload_ui as T
from bigrig import cexpr, project
from seqrig import lay
from test_bigproj_notes import events, held, seqs
from test_saveload_ui import APP, SCRATCH, check
from test_saveload_ui3 import Real

DISK = fwrig.DISK_OBJ
P = lambda name: f"\\Presets\\{name}\\preset.xml"  # noqa: E731
WAVS = {f"\\Kit\\h{k}.wav": fwrig.wav16(600, seed=k) for k in range(16)}


class U(Real):
    def ask(self, fn, *args):
        """an app function with a name (and what goes before it)"""
        self.uc.mem_write(SCRATCH + 0x400, args[-1].encode() + b"\0")
        self.tcall(fn, *args[:-1], SCRATCH + 0x400)

    def idle(self):
        """the disk task has done what was asked, the app has taken every answer"""
        return self.r32(DISK + 0x120) == self.r32(DISK + 0x124) and self.r32(DISK + 0x2A8) == self.r32(DISK + 0x2AC)

    def load(self, name):
        self.ask(0x08090B78, DISK, name)
        assert self.until(self.idle, 60) is not None, "the load does not end"
        self.steps(12)
        return self.project(), self.lines()

    def project(self):
        return self.cstr(self.r32(DISK + 0x394))

    def free(self):
        return self.r32(0x24000088) - self.r32(0x2400008C)

    def seconds(self, s):
        """the clock on by this, and a frame"""
        self.ms += int(s * 1000)
        self.steps(4)

    def ram_notes(self):
        n = 0
        for q in range(16):
            for l in range(4):
                n += self.r32(self.seqstore(q // 4, q % 4) + 0x2C * l + 0x1C)
        return n


def main():
    b = fwrig.Sim(fwrig.IMAGE, True, {})
    b.settle(5)
    base = b.save_project()[2]
    big = project(base, seqs(2048), 120)
    small = project(base, {(1, 1): [lay({}, events(20, 3))]}, 77)
    fat = project(base, {(0, 0): [lay({}, events(16, 1))], (2, 2): [lay({}, events(2600, 1))]}, 99)
    files = {P("Older"): small[:len(small) // 2], "\\Older.xml": small, P("Big"): big, P("Fat"): fat, P("Cut"): big[:len(big) * 3 // 4], P("Small"): small, P("Torn"): big,
             "\\Presets\\Big\\mine.wav": fwrig.wav16(300), "\\Presets\\Fat\\mine.wav": fwrig.wav16(300), **WAVS}
    u = U(files)
    if "bp_open_b2" not in u.e.sym:
        check("this build reads a big project in pieces", False)
        sys.exit(1)
    # a bad sector 3/4 through Torn's file (the last one on the card with these bytes)
    first = max(i for i in range(0, len(u.card.img.d), 512) if u.card.img.d[i:i + 2048] == big[:2048])
    torn, stock_read = first // 512 + len(big) * 3 // 4 // 512, u.card.read

    def read():
        sec, n = u.e.arg(2), u.e.arg(3)
        if u.torn and sec <= torn < sec + n:
            u.hits += 1
            if u.hits >= 3:
                u.e.ret(1)
                return
        stock_read()
    u.torn, u.hits = 0, 0
    u.e.stubs[cardrig.SD_READ] = read

    u.until(lambda: u.r32(DISK + 0x32C) >= 5)              # (the list of projects has come)
    got = u.load("Big")
    check("a big project loads, nothing is said", got == ("Big", None) and u.ram_notes() == 2048, (got, u.ram_notes()))
    j = u.s.call(u.e.sym["j3_block"])[1]
    word = lambda: u.r32(j + cexpr("J3_BIGP"))  # noqa: E731
    says = lambda why: ["Project not loaded", why]  # noqa: E731

    got = u.load("Fat")
    check("a pattern too big: another project instead, and why, on the glass", got[0] in ("Big", "Small") and got[1] == says("Not enough free memory") and u.drawn(), (got, u.drawn()))
    check("... that one whole", u.ram_notes() == (2048 if got[0] == "Big" else 20), u.ram_notes())
    free = u.free()                                        # (the messages' block is taken at the first one, for good)
    u.seconds(6)
    check("... gone after its time, nothing left for the next frame to do", u.lines() is None and word() == 0, (u.lines(), word()))
    got = u.load("Small")
    check("a small one after it, nothing said", got == ("Small", None) and u.ram_notes() == 20, got)

    got = u.load("Cut")
    check("a cut file: another one, and why", got[0] in ("Big", "Small") and got[1] == says("Not a valid project") and u.drawn(), (got, u.drawn()))
    u.seconds(6)
    u.torn = 1
    got = u.load("Torn")
    u.torn = 0
    check("a bad sector 3/4 through: another one, and why", u.hits >= 3 and got[0] in ("Big", "Small") and got[1] == says("Card error"), (got, u.hits))
    check("... nothing left of the one that broke", u.ram_notes() == (2048 if got[0] == "Big" else 20) and u.free() == free, (u.ram_notes(), u.free(), free))
    u.seconds(6)

    got = u.load("Older")
    check("a cut file with the older project's beside it: that one, whole, nothing said", got == ("Older", None) and u.ram_notes() == 20 and word() == 0
          and held(u.card.tree()[P("Older")]) == held(small), (got, u.ram_notes(), word()))

    busy = lambda: u.r8(APP + 0x8CC3)  # noqa: E731
    u.load("Small")
    u.ask(0x0809E8E4, APP, "Fat")
    was = busy()
    u.until(u.idle, 60)
    u.steps(14)
    check("Pack of a project that does not load: the screens are free again, and it says why", was == 1 and busy() == 0 and u.lines() == says("Not enough free memory"),
          (was, busy(), u.lines()))
    u.seconds(6)

    u.ask(0x08097AE8, APP, "Fat")
    u.until(u.idle, 60)
    u.steps(14)
    here = lambda n: f"\\Presets\\{n}\\mine.wav" in u.card.tree()  # noqa: E731
    check("Clean of a project that does not load: no WAV deleted", here("Fat") and u.lines() == says("Not enough free memory"), (here("Fat"), u.lines()))
    u.seconds(6)
    u.ask(0x08097AE8, APP, "Big")
    u.until(u.idle, 60)
    u.steps(14)
    check("Clean of a big one that loads: the WAV no pad has is gone, the kit is there", not here("Big") and all(w in u.card.tree() for w in WAVS) and u.lines() is None,
          (here("Big"), u.lines()))

    u.load("Big")
    u.uc.mem_write(APP + 0x8CB8, b"\1")
    u.ask(0x0809E1B0, APP, "Copy")
    u.until(u.idle, 90)
    u.steps(14)
    t = u.card.tree()
    check("Save As of a big one: the copy has every note, it is open, the screens are free", held(t.get(P("Copy"), b"")) == held(big) and u.project() == "Copy"
          and u.ram_notes() == 2048 and busy() == 0, (u.project(), u.ram_notes(), busy(), len(t.get(P("Copy"), b""))))
    check("the files that did not load are as they were, the card sound, no transfer its DMA cannot do",
          all(t[P(n)] == files[P(n)] for n in ("Fat", "Cut", "Torn", "Small")) and held(t[P("Big")]) == held(big) and u.card.check() and not u.card.bad, u.card.bad[:4])

    print("%d FAIL" % T.fails if T.fails else "all pass")
    sys.exit(bool(T.fails))


if __name__ == "__main__":
    main()
