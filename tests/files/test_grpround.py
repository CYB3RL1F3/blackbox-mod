"""A whole page saved and loaded (CYBER2.10), one round of each kind with nothing answered by the test: the screens (grp_ui.c,
seqclip_b2.c, saveload_ui.c), the requests (saveload.c), the pads (clipgrp.c), the sequences (seqgrp.c), stock's FatFs and an exFAT
card in memory (cardrig.py), driven with fingers and the knob: the rigs are test_grpui.py's and test_saveload_ui3.py's.
Checked: SAVE on the Pads writes \\Clips\\<project>.clipgrp; the pads changed, emptied and filled meanwhile are as saved after LOAD, without
a question, and as they were after UNDO (2.11; more: test_undoui.py); no room on the card for UNDO's file: the question, CANCEL: nothing
touched, REPLACE: as saved; a second SAVE on that name, REPLACE: one file still; a WAV gone from the card: the page loaded, its words, that pad's settings
there; the same on the Sequence Grid, stopped, with UNDO and without a question; both files read again after a project of another
name is open. The parts one by one: test_grpui.py, test_grpfile.py, test_clipgrp*.py, test_seqgrp*.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import time

import fwrig
import test_grpui as G
import test_saveload_ui as T
import test_saveload_ui3 as R
from emu import Emu
from test_grpui import AT, G_AT
from test_saveload_ui import APP, REC, WAV, check


class Both(R.Real, G.U):
    """test_grpui.py's hands on the build's own engine side"""

    def __init__(self, files):
        super().__init__(files)
        self.e.stubs.pop(self.e.sym.get("sl_load_over", 0) & ~1, None)
        self.uc.ctl_flush_tb()


def main():
    t0 = time.time()
    if "slu_grp_save" not in Emu(fwrig.IMAGE, fwrig.ELF).sym:
        check("this build has the pages' LOAD and SAVE", False)
        sys.exit(1)
    u = Both({"\\Loops\\one.wav": WAV, "\\Loops\\two.wav": WAV})
    get = lambda st, p: (u.s.call(0x08093E9C, st, p)[1] ^ 0x80000000) - 0x80000000
    ids = {}
    for p in range(0x1F4):
        a = u.s.call(0x0808E33C, p, on="gui")[1]
        if a:
            ids.setdefault(u.cstr(a), p)
    gain, mode, name = ids["gaindb"], 0xB7, lambda q: u.cstr(u.s.call(0x080460BA, u.store(q >> 2, q & 3) + 0x18)[1])

    def clips():
        """\\Clips without UNDO's own files"""
        return [n for n in u.names_on_card("\\Clips") if n not in (".undo1.clipgrp", ".undo2.clipgrp")]

    def wav(q, w):
        u.record(q >> 2, q & 3)
        u.on(u.gui + REC + 0x97C, 20)
        if u.folder() != "\\Loops":
            u.pick("\\Loops"), u.head(4, 20)
        u.pick(w), u.head(4, 40)

    def pads():
        return [(u.r8(u.store(q >> 2, q & 3) + 8), name(q), get(u.store(q >> 2, q & 3), gain)) for q in range(16)]

    def seqs():
        return [get(u.seqstore(q >> 2, q & 3), mode) for q in range(16)]

    def ends(n=600):
        return u.until(lambda: u.screen() != 0x10 and (u.buttons() or (u.lines() or ["Saving..."])[0] not in ("Saving...", "Loading...")), n)

    def save(page, answer=None):
        u.goto(0x2C if page else 2), u.to(0 if page else 3)
        u.on((u.g + 0x3D5C + G_AT[0]) if page else (u.panel + AT[1]))
        proposed = u.text()
        u.enter(2), ends()
        asked = None
        if answer:
            asked = u.lines(), sorted(u.buttons())
            u.answer(answer, 2), ends()
        said = u.lines()
        u.away()
        return proposed, asked, said

    def load(page, file, answer=None):
        u.goto(0x2C if page else 2), u.to(0 if page else 3)
        u.on((u.g + 0x3D5C + G_AT[1]) if page else (u.panel + AT[0]), 20)
        seen = u.names()
        u.pick(file), u.head(4, 3)
        if answer:
            u.until(u.buttons, 900)
        asked = (u.lines(), sorted(u.buttons())) if u.buttons() else None
        if answer:
            u.answer(answer, 2)
        u.until(lambda: u.screen() != 8 and not u.s.call(u.e.sym["sl_busy"], on="gui")[1]
                and not any(u.s.call(u.e.sym["sl_waiting"], page, q >> 2 << 4 | q & 3 | page << 8, on="gui")[1] for q in range(16)), 900)
        u.steps(6)
        said = u.lines()
        return seen, asked, said, u.screen()

    # ---- the pads
    wav(0, "one.wav"), wav(6, "two.wav")
    u.project("Presets\\Live A")
    u.s.setting(u.store(1, 2), gain, -4000)
    was = pads()
    got = save(0)
    files = u.names_on_card("\\Clips")
    check("SAVE on the Pads: the project's name, \\Clips made, Live A.clipgrp written and named", got == ("Live A", None, ["Saved: Live A.clipgrp"])
          and files == ["Live A.clipgrp"] and u.card.check(), (got, files))
    u.pad(0, 0)
    u.s.call(0x0809DFA0, APP, APP + 0x10)                     # emptied, as stock's PASTE does it
    u.steps(4)
    u.s.setting(u.store(1, 2), gain, 1000)
    wav(15, "two.wav")
    other = pads()
    card = bytes(u.card.img.d)
    u.card.img.add("\\full.bin", bytes(u.card.img.free() * u.card.img.spc * 512))    # no room for UNDO's file
    u.card.mount()
    load(0, "Live A.clipgrp", "CANCEL")
    kept = u.screen(), pads() == other, clips(), len(u.names_on_card("\\Clips"))
    got = load(0, "Live A.clipgrp", "REPLACE")
    now = pads()
    check("the pads changed, no room on the card, LOAD: the question, CANCEL: nothing; REPLACE: all 16 as they were saved, the Pads page, no message",
          other != was and kept == (8, True, ["Live A.clipgrp"], 1) and got == (["Live A.clipgrp"], (["Live A.clipgrp", "No UNDO: card full", "Replace all 16 pads?"],
          ["CANCEL", "REPLACE"]), None, 2) and now == was, (kept, got, [(q, a, b) for q, (a, b) in enumerate(zip(was, now)) if a != b]))
    u.card.img.d[:] = card
    u.card.mount()
    u.s.setting(u.store(1, 2), gain, 1000)
    wav(4, "one.wav")
    other = pads()
    got = load(0, "Live A.clipgrp")
    now = pads()
    u.on(u.panel + 0x174)                                     # UNDO
    u.until(lambda: pads() == other, 300)
    u.steps(10)
    check("...with room: no question, all 16 as they were saved; UNDO: the pads from before the load", other != was and got == (["Live A.clipgrp"], None, None, 2)
          and now == was and pads() == other, (got, [(q, a, b) for q, (a, b) in enumerate(zip(was, now)) if a != b], [(q, a, b) for q, (a, b) in enumerate(zip(other, pads())) if a != b]))
    load(0, "Live A.clipgrp")
    again = save(0, "REPLACE")                               # (stock sets an untouched pad's own modulation up when it is
    first = u.card.tree()["\\Clips\\Live A.clipgrp"]        # loaded, so the first file is not the one to compare with)
    load(0, "Live A.clipgrp"), save(0, "REPLACE")
    same = u.card.tree()["\\Clips\\Live A.clipgrp"] == first
    u.s.setting(u.store(0, 0), gain, -7000)
    new = save(0, "REPLACE")
    tree = u.card.tree()
    asked = (["Live A.clipgrp", "exists already"], ["CANCEL", "KEEP BOTH", "REPLACE"])
    check("saved again on that name: the question; loaded and written again it is the same file to the byte; a pad changed: the new one in its "
          "place, one file (and the hidden ones of UNDO, 2.11: one or two)", again == ("Live A", asked, ["Saved: Live A.clipgrp"]) == new and same
          and clips() == ["Live A.clipgrp"] and len(u.names_on_card("\\Clips")) in (2, 3)
          and tree["\\Clips\\Live A.clipgrp"] != first and u.card.check(), (again, new, same, u.names_on_card("\\Clips")))
    # ---- the grid
    for q in range(16):
        u.s.setting(u.seqstore(q >> 2, q & 3), mode, (0, 1, 2, 3)[q % 4])
    was = seqs()
    got = save(1)
    check("SAVE on the Sequence Grid: the project's name again, Live A.seqgrp in \\Sequences", got == ("Live A", None, ["Saved: Live A.seqgrp"])
          and u.names_on_card("\\Sequences") == ["Live A.seqgrp"] and u.card.check(), got)
    for q in range(16):
        u.s.setting(u.seqstore(q >> 2, q & 3), mode, (2, 0, 1)[q % 3])
    other = seqs()
    got = load(1, "Live A.seqgrp")
    now = seqs()
    check("the grid changed, LOAD, nothing plays: no question, at once, all 16 as they were saved, the grid, no message",
          other != was and got == (["Live A.seqgrp"], None, None, 0x2C) and now == was, (got, was, now))
    u.on(u.g + 0x3D5C + G_AT[2])                              # UNDO, on the same page
    u.steps(10)
    check("UNDO: the grid from before the load, all 16", seqs() == other, (seqs(), other))
    was = pads(), was
    u.project("Presets\\Another")
    a, b = load(0, "Live A.clipgrp"), load(1, "Live A.seqgrp")
    check("with another project open: both load there too", a[2:] == (None, 2) and b[2:] == (None, 0x2C) and (pads(), seqs()) == was
          and u.card.check(), (a, b))
    was = pads()
    d = u.card.img.d                                          # two.wav goes, as another device deletes it
    k = d.index("two.wav".encode("utf-16le")) // 32 * 32 - 64
    for i in range(3):
        d[k + 32 * i] &= 0x7F
    u.card.mount()
    got = load(0, "Live A.clipgrp")
    now = pads()
    check("a WAV gone: the page is loaded, its name said, the other pads whole, that one with its settings", got[2:] == (["Loaded, not found:", "two.wav"], 2)
          and [q for q in range(16) if now[q] != was[q]] in ([], [6]) and now[6][2] == -4000, (got, was[6], now[6]))
    u.away()
    check("the card's transfers as its DMA can take them; no crash", not u.card.bad and not u.s.b.crashes and not u.s.b.wild,
          (u.card.bad[:3], u.s.b.crashes, u.s.b.wild[:3]))
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


if __name__ == "__main__":
    main()
