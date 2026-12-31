"""UNDO on the Pads page, the button and the words (grp_ui.c, saveload_ui.c slu_undo, loaded): the fourth position of the lower-right
knob is SAVE, LOAD, UNDO, COLOR. The whole firmware with its own engine side, stock's FatFs and an exFAT card in memory, driven with fingers and
the knob: nothing is answered by the test (the rig is test_grpround.py's).

  grey     nothing to undo: UNDO is grey, a touch does nothing, no memory is taken for it; after a load it is lit, its letters as COLOR's;
           the other three positions (their third button is PSTE and SOLO) are the same to the last pixel either way
  round    a .clipgrp loaded over changed pads, UNDO: all 16 as they were, the Pads page, no message, grey again; a .clip on one pad,
           from the Pads page and from the pad's own Record page: that pad as it was
  name     SAVE proposes after UNDO what it did before the load: another group's name, or the project's
  asked    a card with no room for the old pads: "No UNDO: card full", "Replace all 16 pads?"; nothing touched before the answer, no half
           file left; CANCEL: the browser as it was to the last pixel, the pads and the UNDO before it too; REPLACE: loaded, nothing to undo;
           with room: no question; a .clip: loaded, "Loaded, no UNDO: card"
  words    a WAV gone meanwhile: "Undone, not found:" and its name; UNDO while a save runs: "Busy, try again", the save ends well
  held     UNDO held while the knob turns: nothing, in either direction (PSTE is under the finger then)
  hidden   UNDO's own files are in no list of the unit's; the card's folders and chains are sound
Here: grey, a group's round, name, asked; test_undoui2.py: one pad's round, held, words, hidden.
Not here: what exactly comes back (test_undopads.py), the sound (test_undopads_snd.py), a card pulled out (test_undopads_card.py).
Written to catch: a page put in before the answer, the UNDO before it lost by a CANCEL (asked), UNDO still lit after it is used
up (round), PSTE or SOLO left grey (grey), the loaded group's name kept (name).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import time

import fwrig
import test_grpui as G
import test_saveload_ui as T
from emu import Emu
from test_grpround import Both
from test_saveload_ui import APP, REC, WAV, check, clip

W, H = 320, 240


def main():
    t0 = time.time()
    if "slu_undo" not in Emu(fwrig.IMAGE, fwrig.ELF).sym:
        check("this build has UNDO on the Pads page", False)
        sys.exit(1)
    u = Both({"\\Loops\\one.wav": WAV, "\\Loops\\two.wav": WAV})
    get = lambda st, p: (u.s.call(0x08093E9C, st, p)[1] ^ 0x80000000) - 0x80000000
    ids = {}
    for p in range(0x1F4):
        a = u.s.call(0x0808E33C, p, on="gui")[1]
        if a:
            ids.setdefault(u.cstr(a), p)
    gain, name = ids["gaindb"], lambda q: u.cstr(u.s.call(0x080460BA, u.store(q >> 2, q & 3) + 0x18)[1])
    u.goto(2), u.to(3)
    at = {t: u.panel + o for (t, _), o in zip(u.pads(), (0x34, 0xD4, 0x174, 0x214))}
    widget = lambda n: at[n]
    px = lambda g, w: {g[(H - 1 - y) * W + x] for x0, y0, ww, h in [u.rect(w)] for x in range(x0 + 2, x0 + ww - 2) for y in range(y0 + 2, y0 + h - 2)}
    lit = lambda: px(u.glass(), widget("UNDO")) == px(u.glass(), widget("COLOR"))
    is_ = lambda: u.s.call(u.e.sym["sl_undo_is"], on="gui")[1]
    pads = lambda: [(u.r8(u.store(q >> 2, q & 3) + 8), name(q), get(u.store(q >> 2, q & 3), gain)) for q in range(16)]
    idle = lambda: u.until(lambda: not u.s.call(u.e.sym["sl_busy"], on="gui")[1] and not any(
        u.s.call(u.e.sym["sl_waiting"], 0, q >> 2 << 4 | q & 3, on="gui")[1] for q in range(16)), 900)

    def page():
        if u.screen() != 2:
            u.goto(2)
        u.to(3)
        u.steps(4)

    def wav(q, w):
        u.record(q >> 2, q & 3)
        u.on(u.gui + REC + 0x97C, 20)
        if u.folder() != "\\Loops":
            u.pick("\\Loops"), u.head(4, 20)
        u.pick(w), u.head(4, 40)

    def quiet():
        """a touch that only takes the message away: on the title bar where the lower right has COLOR"""
        u.away() if u.screen() == 2 else u.tap(300, 5, 3)

    def undo():
        """a finger on UNDO -> the message at the end, the screen"""
        page()
        u.on(widget("UNDO"), 1)
        idle(), u.steps(8)
        return u.lines(), u.screen()

    def load(file, answer=None):
        page()
        u.on(widget("LOAD"), 20)
        seen = u.names()
        u.pick(file), u.head(4, 3)
        if u.buttons():
            u.answer(answer or "REPLACE", 2)
        u.until(lambda: u.screen() != 8, 900)
        idle(), u.steps(8)
        return seen, u.lines(), u.screen()

    def save(as_=None):
        """-> the name proposed"""
        page()
        u.on(widget("SAVE"))
        proposed = u.text()
        if as_ is None:
            u.goto(2)
            return proposed
        u.uc.mem_write(T.SCRATCH + 0x7F0, as_.encode() + b"\0")
        u.tcall(0x080C42AC, u.kb, T.SCRATCH + 0x7F0)
        u.enter(2)
        u.until(lambda: (u.lines() or ["Saving..."])[0] != "Saving...", 600)
        u.steps(4), quiet()
        return proposed

    if not sys.argv[1:]:
        # ---- nothing to undo
        page()
        state0, before = u.state(), u.glass()
        grey = px(before, widget("UNDO"))
        u.on(widget("UNDO"), 10)
        check("grey: the first thing after a boot, UNDO on the fourth position: grey, a touch does nothing, no memory taken", not is_() and grey != px(before, widget("LOAD"))
              and (u.screen(), u.lines(), u.glass() == before, u.state()) == (2, None, True, state0) and state0 == 0, (is_(), grey, state0, u.state(), u.lines()))

    # ---- a group
    wav(0, "one.wav"), wav(6, "two.wav")
    u.project("Presets\\Live A")
    u.s.setting(u.store(1, 2), gain, -4000)
    save("Kit one")
    save_pad(u, 0x12)
    clips = [n for n in u.names_on_card("\\Clips") if n.endswith(".clip")]
    wav(15, "two.wav")
    u.pad(0, 0)
    u.s.call(0x0809DFA0, APP, APP + 0x10)                     # (0, 0) emptied, as stock's PASTE does it
    u.steps(4)
    u.s.setting(u.store(1, 2), gain, 1000)

    if not sys.argv[1:]:
        # ---- a card with no room
        keep = []

        def full(on):
            if on:
                keep.append(bytes(u.card.img.d))
                u.card.img.add("\\full.bin", bytes(u.card.img.free() * u.card.img.spc * 512))
            else:
                u.card.img.d[:] = keep.pop()
            u.card.mount()

        def ask(file):
            """LOAD on it -> the question, the browser before it, the pads under it"""
            page()
            u.on(widget("LOAD"), 20)
            u.pick(file), u.steps(4)
            glass = u.glass()
            u.head(4, 3)
            u.until(u.buttons, 900)
            return (u.screen(), u.lines(), sorted(u.buttons())), glass
        QUESTION = 8, ["Kit one.clipgrp", "No UNDO: card full", "Replace all 16 pads?"], ["CANCEL", "REPLACE"]
        was = pads()
        full(1)
        q, glass = ask("Kit one.clipgrp")
        before = pads() == was, [p for p in u.card.tree() if ".undo" in p]
        u.answer("CANCEL", 6)
        after = u.screen(), u.lines(), u.glass() == glass, pads() == was, is_()
        check("asked: no room on the card for the old pads: the question, nothing touched, no half file; CANCEL: the browser as it was", q == QUESTION
              and before == (True, []) and after == (8, None, True, True, 0), (q, before, after))
        q, _ = ask("Kit one.clipgrp")
        u.answer("REPLACE", 2)
        u.until(lambda: u.screen() != 8, 900)
        idle(), u.steps(8)
        page()
        got = u.lines(), u.screen(), pads() != was, is_(), lit(), [p for p in u.card.tree() if ".undo" in p]
        check("asked: ... REPLACE: loaded, no message, UNDO grey, no half file", q == QUESTION and got == (None, 2, True, 0, False, []), (q, got))
        u.pad(3, 3)
        u.uc.mem_write(u.v + G.PADS_SEL, bytes([0x33, 0]))
        was = pads()
        got = load(clips[0])
        page()
        check("asked: ... a .clip: no question, it goes in and says that there is no UNDO", got[1:] == (["Loaded, no UNDO: card"], 2) and (is_(), lit()) == (0, False)
              and [q for q in range(16) if pads()[q] != was[q]] == [15], (got, is_()))
        quiet()
        full(0)
        wav(3, "one.wav")
        u.s.setting(u.store(1, 2), gain, 2000)
        save("Kit two")                                           # (the name SAVE proposes from here on)
        was = pads()
        got = load("Kit one.clipgrp")
        page()
        on, pics = (is_(), lit()), {}
        for p in (0, 1, 2, 3):
            u.to(p), u.steps(4)
            pics[1, p] = u.glass()
        u.s.call(u.e.sym["sl_new_project"], on="gui")             # (nothing to undo, the same pads)
        for p in (0, 1, 2, 3):
            u.to(p), u.steps(4)
            pics[0, p] = u.glass()
        check("grey: after a load UNDO is lit, its letters as COLOR's; the other positions the same to the last pixel with it lit or grey", got[1:] == (None, 2)
              and on == (1, True) and [pics[0, p] == pics[1, p] for p in range(4)] == [True, True, True, False], (got, on, [pics[0, p] == pics[1, p] for p in range(4)]))
        u.s.setting(u.store(1, 2), gain, 2500)
        wav(3, "two.wav")
        was = pads()
        got = load("Kit one.clipgrp")
        loaded, now = pads(), u.names_on_card("\\Clips")
        full(1)
        q, _ = ask("Kit two.clipgrp")
        u.answer("CANCEL", 6)
        kept = q[1][1:] == QUESTION[1][1:], pads() == loaded, is_(), u.names_on_card("\\Clips") == now
        said = undo()
        check("asked: with an UNDO before it, CANCEL: the pads as they were, that UNDO still there", kept == (True, True, 1, True), (q, kept))
        full(0)
        page()
        check("round: a .clipgrp over changed pads, UNDO: all 16 as they were, the Pads page, no message, grey again", got[1:] == (None, 2) and loaded != was
              and said == (None, 2) and pads() == was and (is_(), lit()) == (0, False), (got, said, [(a, b) for a, b in zip(was, pads()) if a != b], is_()))
        again = undo()
        check("round: ... a second touch: nothing", again == (None, 2) and pads() == was, again)
        save("Kit three")                                         # (Kit one was the last group loaded before too)
        load("Kit one.clipgrp")
        a = save()
        undo()
        b = save()
        u.project("Presets\\Other")
        c = save()
        load("Kit one.clipgrp")
        d = save()
        undo()
        e = save()
        check("name: SAVE proposes the group loaded; after UNDO the one before it, or the project's own name", (a, b, c, d, e) == ("Kit one", "Kit three", "Other", "Kit one", "Other"),
              (a, b, c, d, e))

    else:
        # ---- one pad
        wav(3, "one.wav")
        u.s.setting(u.store(1, 2), gain, 2000)
        save("Kit two")
        was = pads()
        u.pad(3, 1)
        u.uc.mem_write(u.v + G.PADS_SEL, bytes([0x31, 0]))
        got = load(clips[0])
        one = [q for q in range(16) if pads()[q] != was[q]]
        said = undo()
        check("round: a .clip on an empty pad from the Pads page, UNDO: that pad empty again, the others untouched", got[1:] == (None, 2) and one == [13]
              and said == (None, 2) and pads() == was, (clips, got, one, said))
        u.record(3, 2), clip(u), u.steps(20)
        u.pick(clips[0]), u.head(4, 2)
        u.until(lambda: u.screen() != 8, 900)
        idle(), u.steps(6)
        scr = u.screen()
        one = [q for q in range(16) if pads()[q] != was[q]]
        said = undo()
        check("round: ... from the pad's own Record page: the same", scr == 6 and one == [14] and said == (None, 2) and pads() == was, (scr, one, said))

        # ---- held, busy
        load("Kit one.clipgrp")
        now = pads()
        page()
        u.held(widget("UNDO"), lambda: u.to(1))
        a = pads() == now and is_(), u.screen()
        u.to(1)
        u.held(widget("UNDO"), lambda: u.to(3))                   # (PSTE there)
        idle(), u.steps(6)
        check("held: UNDO held while the knob turns to CUT COPY PSTE, PSTE held while it turns to UNDO: nothing", a == (1, 2) and pads() == now and is_() == 1, (a, is_()))
        disk, u.s.disk_step = u.s.disk_step, lambda *a, **k: True   # (a card that takes its time)
        page()
        u.on(widget("SAVE"))
        u.uc.mem_write(T.SCRATCH + 0x7F0, b"Kit four\0")
        u.tcall(0x080C42AC, u.kb, T.SCRATCH + 0x7F0)
        u.enter(2)
        u.on(widget("UNDO"), 3)
        seen = u.lines(), u.screen()
        u.s.disk_step = disk
        idle(), u.steps(8)
        after = pads() == now, is_(), "Kit four.clipgrp" in u.names_on_card("\\Clips")
        quiet()
        check("words: UNDO while a save runs: Busy, try again; nothing undone, the file saved", seen == (["Busy, try again"], 2) and after == (True, 1, True), (seen, after))
        said = undo()
        check("words: ... and then it works", said == (None, 2) and not is_(), said)

        # ---- the card itself; a WAV gone
        load("Kit one.clipgrp"), load("Kit two.clipgrp")
        page()
        u.on(widget("LOAD"), 20)
        seen, real = u.names(), u.names_on_card("\\Clips")
        check("hidden: UNDO's two files are on the card and in no list; its folders and chains are sound", {".undo1.clipgrp", ".undo2.clipgrp"} <= set(real)
              and not [n for n in seen if "undo" in n] and len(seen) == len(real) - 2 and u.card.check(), (seen, real))
        wav(2, "two.wav")
        was = pads()
        load("Kit one.clipgrp")
        d = u.card.img.d                                          # two.wav goes, as another device deletes it
        k = d.index("two.wav".encode("utf-16le")) // 32 * 32 - 64
        for i in range(3):
            d[k + 32 * i] &= 0x7F
        u.card.mount()
        said = undo()
        now = pads()
        gone = [q for q in range(16) if "two.wav" in was[q][1]]
        check("words: a WAV gone since: its name, the other pads as they were, those with their settings", said == (["Undone, not found:", "two.wav"], 2) and gone
              and all(now[q] == was[q] or q in gone and now[q][2] == was[q][2] for q in range(16)), (said, gone, [(a, b) for a, b in zip(was, now) if a != b]))
        quiet()

    check("the card's transfers as its DMA can take them; no crash", not u.card.bad and not u.s.b.crashes and not u.s.b.wild,
          (u.card.bad[:3], u.s.b.crashes, u.s.b.wild[:3]))
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


def save_pad(u, pad):
    """that pad saved from its Mode list, as a .clip"""
    u.pad(pad >> 4, pad & 15), u.goto(6)
    u.tap(60, 201, 3)
    u.on(u.gui + T.WAVE + 0x23FC + 0x34 + 9 * 0xA0)
    u.enter(2)
    u.until(lambda: (u.lines() or ["Saving..."])[0] != "Saving...", 600)
    u.steps(4), u.tap(300, 5, 3)


if __name__ == "__main__":
    main()
