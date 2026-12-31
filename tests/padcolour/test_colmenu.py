"""COLOR on the Pads page and on the Sequence Grid (CYBER2.11, colmenu.c, saveload_ui.c's box): the menu, its ways out. The whole
firmware under Unicorn with noise in RAM, driven with fingers, knobs and keys, read off the glass (colrig.py). What is kept, the
sound, the cost: test_colmenu_keep.py. The buttons themselves, held through a turn, bank 2 erased: test_grpui.py, test_seqclip.py.
Checked, on both pages:
 - the box whole on the screen, 21 swatches in 21 different colours, the page's cell's own colour framed, the title in it with the
   pad's name; nothing is drawn while it waits;
 - a finger down on a swatch, or sliding over them, chooses; each of the four knobs moves the choice, to both ends, and neither the
   selection nor the knob's own position moves; down on a swatch and up beside the box is not a way out;
 - CANCEL, a touch beside the box, BACK, a page's key, another screen: the colour, "project changed", the four knobs as they
   were, the page to the last pixel;
 - YES: the colour, "project changed", the page drawn as a full redraw draws it, to the last pixel; a sequence's in layer 0 alone;
   no other setting; YES on the colour it has: nothing; Auto again: the page as it was, to the last pixel;
 - an empty pad: as the Conf page allows it, still there when a WAV is loaded on it;
 - while a save or a load runs: "Busy, try again", no menu; over a message: the menu takes its place;
 - BACK also leaves the questions of a SAVE (REPLACE / KEEP BOTH / CANCEL) as CANCEL does.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import time

from colrig import BACK, H, PAGE_KEY, W, Col, T, built, fill_of
from test_saveload_ui import BUSY, EXISTS, OK, check, wav_on   # noqa: F401


def page(u, seq, rc):
    name = "the grid" if seq else "the Pads"
    diff = lambda a, b: sum(x != y for x, y in zip(a, b))  # noqa: E731
    u.choose(rc, seq), u.color(), u.answer("CANCEL"), u.steps(300)  # (a button's text goes from 252 to 255 white once pressed; a WAV's bar)
    clean, knobs, sel, sets = u.glass(), u.knobs(seq), u.sel_of(seq), u.settings(rc, seq)
    scr = u.screen()
    u.changed(0)
    u.color()
    b, p0 = u.box(), list(u.passes)
    u.steps(30)
    idle = [a - c for a, c in zip(u.passes, p0)]
    g = u.glass()
    inside = b and all(u.lcd[1][(H - 1 - y) * W + x] for x in range(b[0], b[0] + b[2]) for y in range(b[1], b[1] + b[3]))
    fills = [{u.px(x + 3 + i, y + 3, g) for i in range(5)} for x, y, w, h in map(u.swatch, range(21))]
    check(f"{name}, COLOR: a box whole on the screen, 21 swatches in Auto's grey and the 20 colours' shades; nothing is drawn while it waits",
          b and b[0] >= 0 and b[1] >= 0 and b[0] + b[2] <= W and b[1] + b[3] <= H and inside
          and fills == [{fill_of(i)} for i in range(21)] and idle == [0, 0], (b, inside, fills, idle))
    check("... the cell's own colour has the frame, Auto; its name in the title", u.at() == 0 and u.lines() == ["Seq 7" if seq else "loop001"],
          (u.framed(), u.lines()))
    # ---- the choice
    got = []
    for k in range(4):
        a = u.at()
        u.knob(k, 260)
        got.append(u.at() - a)
    u.knob(3, 90000)
    hi = u.at()
    u.knob(3, -90000)
    lo = u.at()
    now = u.knobs(seq)
    check("each of the four knobs moves the choice, to both ends; the selection and the knobs' positions stay", all(x >= 1 for x in got)
          and (hi, lo) == (20, 0) and u.sel_of(seq) == sel and [x[2] for x in now] == [x[2] for x in knobs], (got, hi, lo, now, knobs))
    seen = []
    for i in (1, 2, 9, 16, 20, 0):
        u.fingers = [(0, *u.mid(i))]
        u.steps(2)
        seen.append(u.at())
    u.fingers = [(0, 160, 236)]
    u.steps(2)
    u.fingers = []
    u.steps(4)
    check("a finger chooses the swatch it is on, sliding too; up beside the box: the menu is still there", seen == [1, 2, 9, 16, 20, 0] and u.at() == 0,
          (seen, u.box() and u.at()))
    at = {k: u.rect(b) for k, b in u.buttons().items()}
    (cx, cy, cw, ch), (yx, yy, yw, yh), (bx, _, bw, _) = at["CANCEL"], at["YES"], u.box()
    check("CANCEL on the left, YES on the right: side by side, as wide, over the box's whole width",
          bx < cx < cx + cw < yx < yx + yw < bx + bw and (cy, cw, ch) == (yy, yw, yh) and cx - bx == bx + bw - yx - yw, (at, u.box()))
    u.answer("CANCEL", 6)

    # ---- the ways out
    def back_as_it_was():
        st = u.knobs(seq)
        return (u.box(), u.screen(), u.colour(rc, seq), u.changed(), diff(u.glass(), clean), [x[1:] for x in st] == [x[1:] for x in knobs],
                all(x[0] == x[2] * x[1] + x[1] // 2 for x in st), u.settings(rc, seq) == sets)
    ways = {"CANCEL": lambda: u.answer("CANCEL", 6), "a touch beside the box": lambda: u.tap(160, 236, 6), "BACK": lambda: u.press(BACK),
            "a page's key": lambda: u.press(PAGE_KEY, 2 if seq else 0), "another screen": lambda: u.goto(6)}
    for way, act in ways.items():
        u.color(), u.tap(*u.mid(5)), u.knob(1, 260)
        was = u.at()
        act()
        left = u.box() is None
        if u.screen() != scr:
            u.page(seq)
        u.steps(20)
        got = back_as_it_was()
        check(f"{way}: nothing is changed, the menu gone, the knobs the page's, the page to the last pixel", was and was >= 6 and left
              and got == (None, scr, 0, 0, 0, True, True, True), (was, left, got))

    # ---- YES
    u.color(), u.tap(*u.mid(16)), u.answer("YES", 6)
    a, now = u.glass(), u.settings(rc, seq)
    b = u.redrawn()
    want = [dict(s) for s in sets]
    want[0][0x181] = 16
    want[0].pop(0xDF, 0), now[0].pop(0xDF, 0)
    check("YES: the colour, 'project changed', no other setting" + (", in layer 0 alone" if seq else "") + "; the page as a full redraw has it, to the last pixel",
          u.colour(rc, seq) == 16 and u.changed() == 1 and now == want and diff(a, b) == 0 and a != clean and u.shade(rc, seq) == fill_of(16)
          and [x[1:] for x in u.knobs(seq)] == [x[1:] for x in knobs], (u.colour(rc, seq), u.changed(), diff(a, b), u.shade(rc, seq)))
    u.changed(0)
    u.color()
    opens = u.at()
    u.answer("YES", 6)
    check("opened again: on that colour; YES on it: nothing is sent", opens == 16 and u.changed() == 0 and u.colour(rc, seq) == 16, (opens, u.changed()))
    u.color(), u.tap(*u.mid(0)), u.answer("YES", 6)
    check("Auto again: the page as it was, to the last pixel", u.colour(rc, seq) == 0 and u.changed() == 1 and diff(u.glass(), clean) == 0,
          (u.colour(rc, seq), u.changed(), diff(u.glass(), clean)))


def main():
    t0 = time.time()
    u = Col()
    if not built(u):
        check("this build has the pages' COLOR", False)
        sys.exit(1)
    for i, w in enumerate(("loop000.wav", "loop001.wav")):
        wav_on(u, 0, i, w)
    page(u, 0, (0, 1))
    page(u, 1, (1, 2))

    # ---- an empty pad
    u.choose((2, 2), 0)
    u.color()
    first = u.at(), u.lines()
    u.tap(*u.mid(4)), u.answer("YES", 6)
    a, was = u.glass(), u.colour((2, 2))
    b = u.redrawn()
    wav_on(u, 2, 2, "loop000.wav")
    check("an empty pad: the menu on Auto, YES: its colour, drawn as a full redraw has it, and still there when a WAV is loaded on it",
          first == (0, ["Pad 11"]) and was == 4 and a == b and u.colour((2, 2)) == 4, (first, was, a == b, u.colour((2, 2))))

    # ---- while something runs, over a message
    out = []
    for seq in (0, 1):
        u.page(seq)
        u.busy = 1
        u.color()
        out.append((u.box(), u.lines(), u.screen()))
        u.busy = 0
        u.color()                                            # (that message is still up)
        out.append((u.at(), u.screen()))
        u.answer("CANCEL"), u.steps(4)
        out.append((u.lines(), u.buttons()))
    check("a save or a load runs: 'Busy, try again', no menu; over that message, once it has ended: the menu in its place",
          out == [(None, ["Busy, try again"], 2), (4, 2), (None, {}), (None, ["Busy, try again"], 0x2C), (0, 0x2C), (None, {})], out)

    # ---- BACK and a SAVE's question
    got = []
    for key in (BACK, PAGE_KEY):
        u.goto(2), u.to(3), u.on(u.panel + 0x34), u.enter()
        n = len(u.calls)
        u.end(EXISTS, "x.clipgrp"), u.steps(4)
        asked = sorted(u.buttons())
        u.press(key, 0)
        got.append((asked, u.buttons(), u.lines(), u.calls[n:], u.screen()))
    check("a SAVE's question, BACK or the page's key: CANCEL", got == [(["CANCEL", "KEEP BOTH", "REPLACE"], {}, None, [], 2)] * 2, got)

    bad = u.s.b.crashes + u.s.b.wild
    check("no crash or wild access in any of it", not bad, bad)
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


if __name__ == "__main__":
    main()
