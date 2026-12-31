"""LOAD and SAVE of a whole page (CYBER2.10, grp_ui.c, seqclip_b2.c, saveload_ui.c): the fourth position of the lower-right
knob on the Pads, the first on the Sequence Grid (2.11), the browser on both kinds of a page's files, the name proposed, the questions, the
messages, the marks. The whole firmware under Unicorn, driven with fingers and knobs: test_saveload_ui.py's rig, the engine
side (saveload.c) answered here. The real card: test_grpfile.py, test_saveload_ui3.py; UNDO: test_undoui.py.
Checked:
 - the fourth position, the last one: SAVE / LOAD / UNDO / COLOR on the Pads, three blank buttons and COLOR on the grid (2.11), whose
   first is SAVE / LOAD / UNDO / OFF from its first showing on; the others have the texts and ids they had, and after a visit to
   the fourth the same picture to the last pixel; on the grid a tap there only selects;
 - a button acts on its release as what it was pressed as: not when the knob turned meanwhile, in either direction;
 - LOAD lists .clip and .clipgrp (.seq and .seqgrp), a .clip goes to the selected pad, a group to the page (id 0 / 0x100); a
   single pad's LOADs list .clip only, and a .clipgrp left from the list before is not loaded there;
 - SAVE proposes the project's name, then the group last saved or loaded, until another project is open; it asks (SL_ASK);
 - a name that is taken, all four kinds: REPLACE / KEEP BOTH / CANCEL, each one's own sl_save, a touch beside them or another
   screen is CANCEL; the button held is lit; nothing is drawn again while it is up; the picture is back after it;
 - a .clipgrp: no question; the engine says that the pads could not be kept for UNDO (2.11: 2.10 asked each time): why, REPLACE /
   CANCEL, nothing loaded before it; none on the grid;
 - missing WAVs in a group: loaded, the first name and how many more, 5 s;
 - 16 sequences that wait for the bar: WAITING on each, a second LOAD refused, all marks gone at the end;
 - nothing under way: not one instruction of grp_ui.c a frame; bank 2 erased: 3 and 2 positions, stock's panels.
COLOR itself: test_colmenu.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import time

from unicorn import UC_HOOK_CODE

import test_saveload_ui as T
from test_saveload_ui import (APP, ASK, BAD, BUSY, CLIP, CLIPS, EXISTS, GRID, GRID_LOAD, KEEP, LOAD, OK, REC, REPLACE, SAVE,
                              SCRATCH, SEQ, SEQS, SOME, WAVE, H, Unit, W, check, clip, wav_on)

PADS, PADS_BUTTONS, PADS_POS, PADS_COUNT, PADS_SEL = 0x490, 0x2B5C, 0x2B6C, 0x2B70, 0x20B8
G_POS, G_COUNT = GRID + 0x1AEC, GRID + 0x1AF0
AT = (0xD4, 0x34, 0x174, 0x214)                              # the Pads' LOAD, SAVE, UNDO, COLOR
G_AT = (0x214, 0xD4, 0x174, 0x34)                            # the grid's, top to bottom
G_SAVE, G_LOAD, G_COLOR = 0x3D5C + 0x214, 0x3D5C + 0xD4, 0x3D5C + 0x34   # on its first position, COLOR on the fourth
MARK = 0x080F1698                                            # stock's vtable of a cell's overlay
NOUNDO = 11                                                  # saveload.h SL_E_NOUNDO


class U(Unit):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        if "sl_load_over" in self.e.sym:
            self.e.stubs[self.e.sym["sl_load_over"] & ~1] = self._over
            self.uc.ctl_flush_tb()
        self.v, self.g = self.gui + PADS, self.gui + GRID
        self.panel = self.r32(self.v + PADS_BUTTONS)

    def _over(self):
        """the load that was asked about"""
        self.calls.append(("load", CLIPS, 0, self.cstr(self.e.arg(0)), "over"))
        self.busy = self.ret == T.WAIT
        self.e.ret(self.ret)

    def turn(self, n, view=None):
        """the lower-right knob over the page"""
        view = view or self.view()
        self.uc.mem_write(SCRATCH + 0x900, struct.pack("<HHIHHiii", 0x32, 0, 0x080CFBA4, 0, 0, 3, n, 0))
        self.tcall(self.r32(self.r32(view) + 0x34), view, SCRATCH + 0x900)
        self.steps(3)

    def to(self, pos):
        """the page's position 0 .. 3, by a turn of the knob from either side"""
        at = self.gui + (PADS + PADS_POS if self.screen() == 2 else G_POS)
        for _ in range(200):
            d = pos - self.r32(at)
            if not d:
                return self.steps(3)
            self.turn(20 if d > 0 else -20)
        raise AssertionError((pos, self.r32(at)))

    def pads(self):
        return [(self.label(self.panel + o), self.r32(self.panel + o + 0x14)) for o in (0x34, 0xD4, 0x174, 0x214)]

    def grid(self):
        return [(self.label(self.g + 0x3D5C + o), self.r32(self.g + 0x3D5C + o + 0x14)) for o in G_AT]

    def away(self, n=3):
        """a touch that only takes a message away: on the title bar, no button there (at the lower right: COLOR, OFF)"""
        self.tap(160, 235, n)

    def held(self, w, meanwhile):
        x, y, ww, h = self.rect(w)
        self.fingers = [(0, x + ww // 2, y + h // 2)]
        self.steps(2)
        meanwhile()
        self.fingers = []
        self.steps(6)

    def marks(self):
        return [self.r32(self.g + 0x1B08 + r * 0x610 + c * 0x184) != MARK for r in range(4) for c in range(4)]

    def project(self, name):
        self.uc.mem_write(SCRATCH + 0x7C0, name.encode() + b"\0")
        self.s.call(0x0804607C, APP + 0x8CA0, SCRATCH + 0x7C0, on="gui")

    def text(self):
        return self.cstr(self.kb + 0x31, 40)

    def enter(self, n=4):
        self.tap(285, 201, n)

    def ends(self, status, name="", more=0):
        self.end(status, name, more)
        return self.screen(), self.lines(), sorted(self.buttons())


T.CARDTREE["clips"] += ["Live A.clipgrp", "old.clip.bak"]
T.CARDTREE["sequences"] += ["Live A.seqgrp"]
Q = ["CANCEL", "KEEP BOTH", "REPLACE"]


def main():
    t0 = time.time()
    u = U()
    if "slu_grp_save" not in u.e.sym:
        check("this build has the pages' LOAD and SAVE", False)
        sys.exit(1)
    wav_on(u, 0, 0, "loop000.wav")
    u.goto(2)
    u.pad(0, 0)
    u.steps(10)

    # ---- the positions
    u.to(1), u.to(0)                                          # (the title bar's memory figure has the WAV in it from then on)
    pics, texts = {}, {}
    for turn in (0, 1):                                       # before the fourth was ever shown, and after
        for p in (0, 1, 2):
            u.to(p)
            pics[turn, p], texts[turn, p] = u.glass(), u.pads()
        u.to(3)
        four = u.pads()
        u.turn(5000)
        last = u.r32(u.v + PADS_POS)
    check("Pads: a fourth and last position, SAVE, LOAD, UNDO, COLOR", four == [
        ("SAVE", 0x7EC), ("LOAD", 0x7EB), ("UNDO", 0x7ED), ("COLOR", 0x7EE)] and last == 3 and u.r32(u.v + PADS_COUNT) == 4, (four, last))
    check("...the other three with the texts and ids they had (VEL; CUT COPY PSTE CLR; the rate, RPT SOLO MUTE), and to the last pixel "
          "the same after a visit to the fourth", [x[0] for x in texts[0, 1]] == ["CUT", "COPY", "PSTE", "CLR"]
          and [x[0] for x in texts[0, 2]][1:] == ["RPT", "SOLO", "MUTE"] and all(texts[0, p] == texts[1, p] for p in (1, 2))
          and all(pics[0, p] == pics[1, p] for p in (0, 1, 2)), (texts, [pics[0, p] == pics[1, p] for p in (0, 1, 2)]))
    u.goto(0x2C)
    gp, gt = {}, {}
    for turn in (0, 1):
        for p in (0, 1, 2):
            u.to(p)
            gp[turn, p], gt[turn, p] = u.glass(), u.grid()
        u.to(3)
        gfour = u.grid()
        u.turn(5000)
        glast = u.r32(u.gui + G_POS)
    check("the Sequence Grid: SAVE, LOAD, UNDO, OFF first, from its first showing on; COLOR alone on the fourth and last; CUT, COPY, PSTE, "
          "CLR on the third; after a visit to the fourth the same to the last pixel", gfour == [("", 0x7ED), ("", 0x7F2), ("", 0x7F3), ("COLOR", 0x7EE)]
          and glast == 3 and u.r32(u.gui + G_COUNT) == 4 and gt[0, 0] == [("SAVE", 0x7EC), ("LOAD", 0), ("UNDO", 0x11E), ("OFF", 0x11F)]
          and [x[0] for x in gt[0, 2]] == ["CUT", "COPY", "PSTE", "CLR"] and all(gt[0, p] == gt[1, p] and gp[0, p] == gp[1, p] for p in (0, 1, 2)),
          (gfour, glast, gt, [gp[0, p] == gp[1, p] for p in (0, 1, 2)]))
    runs = u.s.call(0x08093E9C, u.seqstore(1, 2), 0xBE)[1]
    u.on(u.g + 0x34 + 1 * 0x680 + 2 * 0x1A0)
    sel = u.uc.mem_read(u.g + 0x1A90, 2)[0]
    check("...a tap on a sequence there selects it, the knob stays, nothing starts", sel == 0x12 and u.r32(u.gui + G_POS) == 3
          and u.s.call(0x08093E9C, u.seqstore(1, 2), 0xBE)[1] == runs, (hex(sel), u.r32(u.gui + G_POS)))

    # ---- a button held while the knob turns
    was = (u.screen(), len(u.calls))
    for view, w, name, p in ((2, u.panel + AT[0], "LOAD", 3), (2, u.panel + AT[1], "SAVE", 3), (2, u.panel + AT[2], "UNDO", 3),
                             (2, u.panel + AT[3], "COLOR", 3), (0x2C, u.g + G_LOAD, "LOAD", 0), (0x2C, u.g + G_SAVE, "SAVE", 0),
                             (0x2C, u.g + G_COLOR, "COLOR", 3)):
        u.goto(view)
        if view == 2:
            u.to(3)
            u.held(w, lambda: u.turn(-5000))
            check(f"{name} held on the Pads, the knob turned to VEL: nothing", u.screen() == 2 and not u.buttons(), (u.screen(), u.buttons()))
            before = u.s.call(0x08093E9C, u.store(0, 0), 1)[1], bytes(u.uc.mem_read(u.store(0, 0), 0x40))
            u.to(1)
            u.held(w, lambda: u.turn(5000))
            after = u.s.call(0x08093E9C, u.store(0, 0), 1)[1], bytes(u.uc.mem_read(u.store(0, 0), 0x40))
            check("...the clipboard's button in its place held, turned to the fourth: nothing", u.screen() == 2 and before == after
                  and not u.buttons(), (u.screen(), u.buttons()))
        else:
            u.to(p)
            u.held(w, lambda: u.to(2))
            up = u.screen(), u.buttons()
            u.to(2)
            u.held(w, lambda: u.to(p))
            check(f"the grid's {name}, held through a turn to the clipboard's page, and that page's button to it: nothing",
                  up == (0x2C, {}) == (u.screen(), u.buttons()), (up, u.screen(), u.buttons()))
            u.to(p)
            u.held(w, lambda: u.to(3 - p))
            up = u.screen(), u.buttons()
            u.held(w, lambda: u.to(p))                        # (from there: OFF for COLOR, a blank one for the two others)
            check("...the same with the page at the knob's other end", up == (0x2C, {}) == (u.screen(), u.buttons()), (up, u.screen(), u.buttons()))
    check("...and no request came of it", len(u.calls) == was[1] and u.lines() is None, u.calls[was[1]:])

    # ---- LOAD on the Pads
    u.goto(2), u.pad(1, 2)
    u.uc.mem_write(u.v + PADS_SEL, struct.pack("<H", 0x12))
    u.to(3)
    u.on(u.panel + AT[0], 10)
    names = u.names()
    check("LOAD on the Pads: \\Clips, folders, .clip and .clipgrp files", u.screen() == 8 and u.folder() == "\\Clips" and names == [
        "\\Bass", "\\None", "Acid 1.clip", "Acid 2.clip", "Deep Saw.CLIP", "Live A.clipgrp", "My.old.kit.clip", "old.clip.bak"], names)
    n = len(u.calls)
    u.pick("old.clip.bak"), u.head(4, 4)
    nothing = u.calls[n:]
    u.pick("Acid 1.clip"), u.head(4, 4)
    one = u.calls[n:]
    u.end(OK, "Acid 1.clip")
    check("a .clip there: the selected pad; back on the Pads page, the knob where it was", nothing == [] and one == [
        ("load", CLIP, 0x12, "\\Clips\\Acid 1.clip")] and u.screen() == 2 and u.r32(u.v + PADS_POS) == 3, (nothing, one, u.screen()))

    def pads_load(name="Live A.clipgrp"):
        u.goto(2), u.to(3)
        u.on(u.panel + AT[0], 10)
        u.pick(name)
        u.steps(4)
        glass, n = u.glass(), len(u.calls)
        u.head(4, 4)
        return glass, n
    _, n = pads_load()
    got = u.calls[n:], u.buttons()
    ended = u.ends(OK, "Live A.clipgrp")
    check("a .clipgrp: no question, one sl_load for the page; the Pads page, no message", got == ([
        ("load", CLIPS, 0, "\\Clips\\Live A.clipgrp")], {}) and ended == (2, None, []), (got, ended))
    one = [("load", CLIPS, 0, "\\Clips\\Live A.clipgrp")]
    for why, text in ((T.CARD, "card error"), (T.ROOM, "memory full"), (T.FULL, "card full")):
        glass, n = pads_load()
        u.end(NOUNDO, "Live A.clipgrp", why)
        asked = (u.screen(), u.lines(), sorted(u.buttons()), u.calls[n:])
        u.answer("CANCEL", 6)
        cancelled = (u.screen(), u.lines(), u.calls[n:], u.glass() == glass)
        check(f"...the old pads could not be kept, {text}: the question, no second load; CANCEL: the browser as it was to the last pixel", asked == (
            8, ["Live A.clipgrp", "No UNDO: " + text, "Replace all 16 pads?"], ["CANCEL", "REPLACE"], one) and cancelled == (8, None, one, True), (asked, cancelled))
    n = len(u.calls)
    u.head(4, 4)
    u.end(NOUNDO, "Live A.clipgrp", T.FULL)
    u.pick("Acid 2.clip")                                    # (the knob under the question)
    u.answer("REPLACE", 4)
    got = u.calls[n:]
    ended = u.ends(SOME, "\\Kits\\old\\snare 9.wav", 3)
    u.ms += 4700
    u.steps(1)
    still = u.lines()
    u.ms += 500
    u.steps(2)
    check("REPLACE: that file, whatever the knob did since, not asked again; two WAVs missing: the Pads page, its words for 5 s", got == one + [
        ("load", CLIPS, 0, "\\Clips\\Live A.clipgrp", "over")] and ended == (2, ["Loaded, not found:", "snare 9.wav", "+ 3 more"], [])
        and still == ended[1] and u.lines() is None, (got, ended, still, u.lines()))
    _, n = pads_load()
    ended = u.ends(BAD, "Live A.clipgrp")
    check("not one of ours: the browser stays, for another choice", ended == (8, ["Not a valid .clipgrp", "file"], []), ended)
    _, n = pads_load()
    u.end(NOUNDO, "Live A.clipgrp", T.FULL)
    up = sorted(u.buttons())
    u.key(7)                                                 # BACK
    left = (u.screen(), u.buttons(), u.lines())
    u.goto(2), u.steps(4)
    check("the question left by a key of the unit: no load, and it does not come back", up == ["CANCEL", "REPLACE"] and left[1:] == ({}, None) and u.calls[n:] == one
          and not u.buttons(), (left, u.calls[n:]))

    # ---- one pad's own LOADs
    u.record(3, 3), clip(u)
    only = u.names()
    u.head(0)
    u.goto(2), u.to(3), u.on(u.panel + AT[0], 10), u.pick("Live A.clipgrp")
    u.uc.mem_write(APP + 0xE990, b"*.clip\0")               # that pad's LOAD, its list still to come
    n = len(u.calls)
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHH10x", 2, 0, 0x080CFBA4, 0, 0, 0x13))
    u.tcall(u.r32(u.r32(u.bv) + 0x30) & ~1, u.bv, SCRATCH + 0x700)
    check("the CLIP of one pad lists .clip files only, and takes no .clipgrp left on the list", "Live A.clipgrp" not in only and "Acid 1.clip" in only
          and u.calls[n:] == [] and not u.buttons(), (only, u.calls[n:]))
    u.head(0)

    # ---- SAVE on both pages
    u.project("Presets\\My set")

    def save(page, end=None):
        u.goto(2 if page == 0 else 0x2C), u.to(3 if page == 0 else 0)
        u.on(u.panel + AT[1] if page == 0 else u.g + G_SAVE)
        got = (u.screen(), u.text())
        u.enter()
        return got
    n = len(u.calls)
    first = save(0)
    busy = u.lines()
    u.goto(2), u.to(3), u.on(u.panel + AT[1], 3)
    busy = (busy, u.screen(), u.lines())
    done = u.ends(OK, "My set.clipgrp")
    check("SAVE on the Pads: the keyboard on the project's name; Enter: one sl_save of the page, into \\Clips, that asks if the name "
          "is taken; another SAVE meanwhile is refused; the message", first == (0x10, "My set") and u.calls[n:] == [
              ("save", CLIPS, 0, "\\Clips", "My set", ASK)] and busy == (None, 2, ["Busy, try again"])
          and done == (2, ["Saved: My set.clipgrp"], []), (first, u.calls[n:], busy, done))
    n = len(u.calls)
    first = save(1)
    done = u.ends(OK, "My set.seqgrp")
    check("SAVE on the grid: the same, into \\Sequences", first == (0x10, "My set") and u.calls[n:] == [
        ("save", SEQS, 0x100, "\\Sequences", "My set", ASK)] and done == (0x2C, ["Saved: My set.seqgrp"], []), (first, u.calls[n:], done))
    u.uc.mem_write(SCRATCH + 0x7F0, b"Drums\0")
    got = []
    u.goto(2), u.to(3), u.on(u.panel + AT[1])
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7F0)
    u.enter()
    u.end(OK, "Drums 2.clipgrp")
    got.append(save(0)[1])
    u.end(OK, "Drums 2.clipgrp")
    pads_load()
    u.end(OK, "Live A.clipgrp")
    got.append(save(0)[1]), u.end(OK, "x.clipgrp")
    got.append(save(1)[1]), u.end(OK, "My set.seqgrp")
    u.project("Presets\\" + "Another project of forty characters 1234")
    got.append(save(0)[1]), u.end(OK, "x.clipgrp")
    got.append(save(1)[1]), u.end(OK, "x.seqgrp")
    u.project("")
    got.append(save(0)[1]), u.end(OK, "x.clipgrp")
    got.append(save(1)[1]), u.end(OK, "x.seqgrp")
    cut = "Another project of forty characters 1234"[:31]
    check("the name proposed: the group last saved on that page, last loaded there; another project open: its own (31 characters)", got == [
        "Drums 2", "Live A", "My set", cut, cut, "Pads", "Sequences"], got)

    # ---- the name is taken: all four kinds
    pop = u.gui + WAVE + 0x23FC

    def save_pad():
        u.pad(0, 0), u.goto(6)
        u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.enter()

    def save_seq():
        u.seq(0, 1), u.goto(2), u.goto(0x12)
        ed = u.view()
        u.on(ed + 0xE230, 3)
        u.on(ed + 0xE2D0 + 0x34 + 5 * 0xA0), u.enter()
    kinds = ((CLIP, 0, save_pad, 6, "\\Clips", "loop000.clip"), (SEQ, 0x101, save_seq, 0x12, "\\Sequences", "Seq 2.seq"),
             (CLIPS, 0, lambda: save(0), 2, "\\Clips", "x.clipgrp"), (SEQS, 0x100, lambda: save(1), 0x2C, "\\Sequences", "x.seqgrp"))
    for kind, ident, ask, scr, folder, name in kinds:
        stem, got = name.split(".")[0], []
        for a, how in (("REPLACE", REPLACE), ("KEEP BOTH", KEEP), ("CANCEL", None)):
            ask()
            n = len(u.calls)
            asked = u.ends(EXISTS, name)
            u.answer(a, 6)
            calls = u.calls[n:]
            if how is not None:
                ok = calls == [("save", kind, ident, folder, stem, how)] and u.ends(OK, name)[:2] == (scr, ["Saved: " + name])
                u.away() if scr in (2, 0x2C) else u.tap(300, 5, 3)
            else:
                ok = not calls and u.lines() is None and u.screen() == scr
            got.append((ok, asked, calls))
        check(f"{name} is there already: the question on the screen it was asked from; REPLACE, KEEP BOTH: that sl_save, the same name and "
              "folder; CANCEL: nothing", all(g[0] and g[1] == (scr, [name, "exists already"], Q) for g in got), got)

    # ---- the box itself
    u.goto(2), u.to(3), u.steps(30)
    clean = u.glass()
    save(0)
    u.end(EXISTS, "x.clipgrp")
    u.steps(4)
    up, p0 = u.glass(), list(u.passes)
    u.steps(30)
    idle = [a - b for a, b in zip(u.passes, p0)]
    b = u.buttons()
    r = {k: u.rect(w) for k, w in b.items()}
    px = lambda g, r, m=0: {g[(H - 1 - y) * W + x] for x in range(r[0] + m, r[0] + r[2] - m) for y in range(r[1] + m, r[1] + r[3] - m)}
    row = sorted(r.values())
    check("three buttons side by side, stock's height, on the screen, each with its letters; nothing is drawn again while it waits",
          [v[0] for v in row] == [6, 104, 230] and {v[3] for v in row} == {40} and len({v[1] for v in row}) == 1
          and all(v[0] >= 6 and v[0] + v[2] <= 314 for v in row) and all(px(up, v, 2) == {1, 3} for v in row) and idle == [0, 0], (r, idle, [px(up, v, 2) for v in row]))
    x, y, w, h = r["CANCEL"]
    n = len(u.calls)
    u.fingers = [(0, x + w // 2, y + h // 2)]
    u.steps(4)
    lit, whole = px(u.glass(), r["CANCEL"], 2), px(u.glass(), r["REPLACE"], 2)
    there = sorted(u.buttons())
    u.fingers = []
    u.steps(6)
    check("a button held is lit as stock's, the others not, and nothing is done yet; released: the page to the last pixel", lit != {1, 3}
          and whole == {1, 3} and there == Q and u.glass() == clean and not u.calls[n:], (lit, whole, there, sum(a != b for a, b in zip(u.glass(), clean))))
    out = []
    for at in ((160, 125), (20, 200), (285, 201)):            # the text, a pad, a button of the page
        save(0)
        n = len(u.calls)
        u.end(EXISTS, "x.clipgrp")
        u.tap(*at, 6)
        out.append((sorted(u.buttons()), u.calls[n:], u.screen(), u.glass() == clean))
    check("a touch beside the buttons, on a pad or on the page's own button: CANCEL, and only that", out == [([], [], 2, True)] * 3, out)
    save(0)
    n = len(u.calls)
    u.end(EXISTS, "x" * 27 + ".clipgrp")
    two = u.lines(), u.drawn_ask()
    u.goto(6)
    gone = u.buttons(), u.calls[n:]
    u.goto(2)
    check("a long name on two lines, the box whole on the screen; another screen is CANCEL", len(two[0]) == 3 and "".join(two[0][:2]) == "x" * 27 + ".clipgrp"
          and two[1] and gone == ({}, []) and not u.buttons(), (two, gone))

    # ---- the grid: a group that waits for the bar
    u.goto(0x2C), u.to(0), u.steps(10)
    clean = u.glass()
    u.on(u.g + G_LOAD, 10)
    names = u.names()
    u.pick("Live A.seqgrp")
    n = len(u.calls)
    u.head(4, 3)
    got = u.calls[n:], u.buttons()
    u.busy, u.waits = 0, {(SEQ, 0x100 | i >> 2 << 4 | i & 3) for i in range(16)}
    u.steps(6)
    p0 = list(u.passes)
    u.steps(20)
    waits = (u.screen(), u.marks(), u.lines(), [a - b for a, b in zip(u.passes, p0)], u.glass() != clean)
    check("LOAD on the grid's first page: .seq and .seqgrp; a .seqgrp: no question (it has UNDO), one sl_load for the page, then the grid with "
          "WAITING on all 16, drawn once", names == ["\\Euclid", "Bassline.seq", "Hats 5-8.seq", "Live A.seqgrp", "Seq 3.seq"]
          and got == ([("load", SEQS, 0x100, "\\Sequences\\Live A.seqgrp")], {}) and waits == (0x2C, [True] * 16, None, [0, 0], True), (names, got, waits))
    u.on(u.g + G_LOAD, 4)
    second = u.screen(), u.lines()
    u.away()
    u.waits = set()
    u.done.append((SEQS, LOAD, OK, 0x100, 0, "Live A.seqgrp"))
    u.steps(8)
    check("a second LOAD meanwhile is refused; at the bar the marks go, the page as before to the last pixel", second == (0x2C, ["16 sequences already wait"])
          and not any(u.marks()) and u.lines() is None and u.glass() == clean, (second, u.marks(), u.lines()))
    u.to(3), u.on(u.g + 0x34 + 1 * 0x680 + 2 * 0x1A0), u.to(0)  # (there a tap only selects)
    u.on(u.g + G_LOAD, 10), u.pick("Hats 5-8.seq"), u.head(4, 3)
    u.busy, u.waits = 0, {(SEQ, 0x112)}
    u.steps(4)
    one = u.marks()
    u.waits = set()
    u.done.append((SEQ, LOAD, OK, 0x112, 0, "Hats 5-8.seq"))
    u.steps(6)
    check("a .seq from there: the selected sequence, its mark alone", u.calls[-1] == ("load", SEQ, 0x112, "\\Sequences\\Hats 5-8.seq")
          and [i for i, m in enumerate(one) if m] == [6] and not any(u.marks()), (u.calls[-1], one))
    u.on(u.g + G_LOAD, 10), u.pick("Live A.seqgrp"), u.head(2), u.tap(270, 144)
    ren = u.text()
    u.uc.mem_write(SCRATCH + 0x7C0, b"Live B\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.take(), u.enter(10)
    ren = (ren, u.take())
    u.head(0)
    check("Rename in the list: its own ending stays", ren == ("Live A", [("rename", "\\Sequences\\Live A.seqgrp", "\\Sequences\\Live B.seqgrp")]), ren)

    # ---- nothing under way
    ran = []
    for name in ("panel_hide", "panel_notify", "grp_install", "slu_grp_save", "slu_color", "cm_frame", "cm_draw"):
        if name in u.e.sym:
            u.uc.hook_add(UC_HOOK_CODE, lambda *a: ran.append(a[1]), begin=u.e.sym[name] & ~1, end=(u.e.sym[name] & ~1) + 0x20)
    u.uc.ctl_flush_tb()
    u.goto(2), u.steps(30), u.goto(0x2C), u.steps(30)
    check("nothing under way: the pages' frames run nothing of grp_ui.c, nor of COLOR's menu", not ran, len(ran))

    # ---- bank 2 erased
    b = U(b2live=False)
    b.goto(2)
    b.turn(5000)
    pads = b.r32(b.v + PADS_POS), b.r32(b.v + PADS_COUNT), b.r32(b.panel), [x[0] for x in b.pads()][1:]
    b.goto(0x2C)
    grid = b.grid()
    b.turn(5000)
    check("bank 2 erased: three positions on the Pads (MUTE / SOLO the last), stock's panel; two on the grid, stock's buttons on the first",
          pads == (2, 3, 0x080F1144, ["RPT", "SOLO", "MUTE"]) and (b.r32(b.gui + G_POS), b.r32(b.gui + G_COUNT)) == (1, 2)
          and grid == [("", 0), ("UNDO", 0x11E), ("CLR", 0x26), ("OFF", 0x11F)], (pads, b.r32(b.gui + G_COUNT), grid))
    bad = [x.s.b.crashes + x.s.b.wild for x in (u, b) if x.s.b.crashes or x.s.b.wild]
    check("no crash or wild access in any of it", not bad, bad)
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


def drawn_ask(self):
    """the question whole on the screen: every pixel of its box in the popups' layer, its letters and its buttons in it"""
    st = self.state()
    x, y, w, h = struct.unpack("<iiii", self.uc.mem_read(st + 0xE00 + 8, 16))
    if x < 0 or y < 0 or x + w > W or y + h > H:
        return False
    px = [self.lcd[1][r * W + c] for r in range(H - y - h, H - y) for c in range(x, x + w)]
    return all(px) and sum(p == 15 for p in px) > 8 * sum(map(len, self.lines()))


U.drawn_ask = drawn_ask

if __name__ == "__main__":
    main()
