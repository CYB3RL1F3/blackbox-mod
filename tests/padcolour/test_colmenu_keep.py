"""COLOR of the pages (CYBER2.11, colmenu.c), the rest of it: what plays meanwhile, what is kept, what it costs. The menu
itself: test_colmenu.py. The whole firmware under Unicorn with noise in RAM (colrig.py).
Checked:
 - a pad that plays gets the colour's playing shade at once, as a full redraw has it, and the idle one when it ends; so does a
   sequence that runs, and a tap that chooses it starts and stops nothing;
 - the cost: nothing is drawn while it waits; another swatch by finger or knob is one pass of the popups' layer in that frame, never
   the page; YES draws the page once; while a pad plays, whose line is in that layer, a frame fills about what it does with the
   question of a SAVE up (2.10), not the box twice;
 - saved with the project (savexml), a pad's, an empty pad's and a sequence's, and there after its load;
 - that load asked for with the menu up: the menu goes at once, sets nothing, and gives the knobs back;
 - the sound: a pad played over and over, the menu used and YES pressed meanwhile: both outputs, block for block, as without a touch.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import time

from unicorn import UC_HOOK_CODE

import fwrig
from colrig import APP, Col, T, built, fill_of, play_of
from seqrig import Count
from test_saveload_ui import EXISTS, check, wav_on

PLAYS, FILL, POLL = 0x0809A96C, 0x0808EA22, (0x0807ABC2, 0x0807AC20)   # a pad's play position; stock's fill, its wait for the DMA2D


class Frames(Count):
    """GUI instructions without the wait for the DMA2D, which on the unit is the fill's own time"""
    def _b(self, uc, a, sz, d):
        if not POLL[0] <= a < POLL[1]:
            super()._b(uc, a, sz, d)


def main():
    t0 = time.time()
    u = Col()
    if not built(u):
        check("this build has the pages' COLOR", False)
        sys.exit(1)
    for i, w in enumerate(("loop000.wav", "loop001.wav")):
        wav_on(u, 0, i, w)
    px = [0, 0]

    def fill(uc, a, sz, d):
        r = struct.unpack("<4i", uc.mem_read(u.e.arg(0), 16))
        px[0] += max(r[2], 0) * max(r[3], 0)
        px[1] += 1
    u.uc.hook_add(UC_HOOK_CODE, fill, begin=FILL, end=FILL)

    def cost(act, n=1):
        """GUI instructions, pixels filled, passes of the view and of the popups, by frame"""
        px[:] = [0, 0]
        p0 = list(u.passes)
        with Frames(u) as c:
            act()
            got = c.take()
        return (got.get("gui", 0) + got.get("call", 0)) // n, px[0] // n, u.passes[0] - p0[0], u.passes[1] - p0[1]

    # ---- the cost, nothing playing
    u.choose((3, 3), 0), u.color(), u.answer("CANCEL")
    u.choose((0, 1), 0), u.steps(300)
    still = cost(lambda: u.steps(20), 20)
    u.color()
    up = cost(lambda: u.steps(20), 20)
    u.fingers = [(0, *u.mid(3))]
    u.steps(2)
    u.fingers = [(0, *u.mid(4))]
    finger = cost(lambda: u.steps(1))
    u.fingers = []
    u.steps(4)
    knob = cost(lambda: u.knob(3, 260))
    moved = u.at()
    yes = cost(lambda: u.answer("YES", 6))
    check(f"the menu waiting: nothing drawn, {up[0] - still[0]} instructions a frame more than the page alone ({still[0]:,})",
          up[1:] == (0, 0, 0) == still[1:] and up[0] - still[0] < 1000, (still, up))
    check(f"another swatch: by finger {finger[0]:,} instructions, {finger[1]:,} pixels in that frame, by knob {knob[0]:,}: one pass of the popups' layer, "
          "none of the page", moved == 5 and finger[2:] == (0, 1) == knob[2:] and finger[0] < 110000 and finger[1] < 90000 and knob[0] < 110000,
          (moved, finger, knob))
    check(f"YES: the page drawn once ({yes[0]:,} instructions over its six frames)", yes[2] == 1 and u.colour((0, 1)) == 5, yes)

    # ---- a pad that plays
    at = [0, True]

    def position():
        out, ref = u.e.arg(0), u.e.arg(2)
        at[0] += 1
        on = at[1] and u.uc.mem_read(ref + 4, 2)[0] == 1
        u.uc.mem_write(out, struct.pack("<iii", 0, 0, (at[0] // 16 * 3) % 1000 if on else -100))
        u.e.ret(0)
    u.e.stubs[PLAYS] = position
    u.uc.ctl_flush_tb()
    u.steps(20)
    was = u.shade((0, 1), 0)
    u.on(u.panel + 0x34, 10), u.enter(), u.end(EXISTS, "x.clipgrp"), u.steps(6)
    ask = cost(lambda: u.steps(20), 20)
    u.answer("CANCEL"), u.steps(4)
    u.color()
    menu = cost(lambda: u.steps(20), 20)
    u.tap(*u.mid(6)), u.answer("YES", 6)
    now = u.shade((0, 1), 0)
    u.redrawn()
    again = u.shade((0, 1), 0)
    at[1] = False
    u.steps(8)
    check("a pad that plays: the playing shade at once, as a full redraw has it; the idle one when it ends", (was, now, again, u.shade((0, 1), 0)) == (
        play_of(5), play_of(6), play_of(6), fill_of(6)), (was, now, again, u.shade((0, 1), 0)))
    check(f"... with the menu up {menu[1]:,} pixels a frame ({menu[0]:,} instructions), a SAVE's question {ask[1]:,}; the page itself never", menu[2] == 0 == ask[2]
          and 0 < menu[1] < ask[1] * 1.25 and menu[0] < 95000, (menu, ask))
    del u.e.stubs[PLAYS]
    u.uc.ctl_flush_tb()

    # ---- sequences that run
    u.page(1)
    runs = lambda: [rc for rc in ((0, 0), (1, 1), (1, 2)) if u.r8(u.cell(rc, 1) + 0x19E)]   # noqa: E731
    u.play(True, [(0, 0), (1, 1)])
    u.steps(40)
    before = runs()
    u.give((1, 1), 1, 3)
    now = u.shade((1, 1), 1)
    u.redrawn()
    check("a sequence that runs: chosen by a tap it runs on, YES: the playing shade at once, as a full redraw has it",
          before == runs() == [(0, 0), (1, 1)] and now == u.shade((1, 1), 1) == play_of(3) and [u.colour((1, 1), 1, l) for l in range(4)] == [3, 0, 0, 0],
          (before, runs(), now, u.shade((1, 1), 1)))
    u.play(False)
    u.steps(20)

    # ---- the project
    for rc, seq, c in (((0, 1), 0, 13), ((2, 2), 0, 4), ((1, 1), 1, 7)):
        u.give(rc, seq, c)
    path = b"0:/Projects/Boot/preset.xml"
    u.uc.mem_write(fwrig.SCRATCH + 0x100, path + b"\0")
    ok, r = u.s.call(u.e.sym["savexml"], fwrig.SCRATCH + 0x100, u.r32(fwrig.DISK_OBJ + 0x2B0), u.r32(fwrig.DISK_OBJ + 0x2B4), APP + 0x1840,
                     on="disk", count=2_000_000_000)
    xml = u.s.card.written.pop(path, b"")
    has = [(m[1], m[2], m[3], c[1]) for x in re.findall(rb"<cell .*?</cell>", xml, re.S) for m in [re.match(rb'<cell row="(\d)" column="(\d)" layer="(\d)"', x)]
           for c in [re.search(rb'color="(\d+)"', x)] if m and c and c[1] != b"0"]
    check("the project saved: the pad's colour, the empty pad's, the sequence's", ok and r == 1 and sorted(has) == [
        (b"0", b"1", b"0", b"13"), (b"1", b"1", b"1", b"7"), (b"2", b"2", b"0", b"4")], (ok, r, has))
    for rc, seq in (((0, 1), 0), ((2, 2), 0), ((1, 1), 1)):
        u.give(rc, seq, 0)
    gone = [u.colour((0, 1)), u.colour((2, 2)), u.colour((1, 1), 1)]
    u.choose((0, 1), 0), u.color(), u.tap(*u.mid(9))
    was = u.at()
    u.s.request_load(xml)
    u.steps(4)
    left = u.box(), u.colour((0, 1))
    u.steps(400)
    now = [u.colour((0, 1)), u.colour((2, 2)), u.colour((1, 1), 1)]
    check("its load asked for with the menu up: the menu goes, what was chosen in it is not set", gone == [0, 0, 0] and was == 9 and left[0] is None
          and left[1] in (0, 13), (gone, was, left))            # (13: loaded by then)
    u.page(0), u.steps(10)
    check("after the load all three are back; the knobs are the page's", now == [13, 4, 7] and [x[1] for x in u.knobs(0)] == [400] * 4, (now, u.knobs(0)))
    bad = u.s.b.crashes + u.s.b.wild

    # ---- the sound
    def sounds(use):
        v = Col()
        wav_on(v, 0, 1, "loop001.wav")
        v.choose((3, 3), 0), v.color(), v.answer("CANCEL")
        v.choose((0, 1), 0), v.steps(20)
        out, block = [], v.s.audio_block

        def heard(*a, **k):
            ran = block(*a, **k)
            out.append(bytes(v.uc.mem_read(fwrig.AUD_OUT, 0x800)) + bytes(v.uc.mem_read(fwrig.AUD_OUT2, 0x800)))
            if len(out) % 25 == 1:                            # (its sample is 38 blocks long: played again before that)
                assert v.s.pad_msg(0x42, 0, 1, 60, 110)[0]
            return ran
        v.s.audio_block = heard
        v.steps(20)
        if use:
            v.color(), v.tap(*v.mid(6), 3), v.knob(2, 700), v.answer("YES", 6)
        else:
            v.steps(30)
        mark = len(out)
        v.steps(60)
        return out, mark, v.colour((0, 1)), v.s.b.crashes + v.s.b.wild
    a, b = sounds(False), sounds(True)
    n = min(len(a[0]), len(b[0]))
    same = sum(x == y for x, y in zip(a[0], b[0]))
    loud = sum(map(any, a[0][:n]))
    check(f"a pad that sounds through all of it: {n} blocks, {loud} with sound, YES at the {b[1]}th: both outputs bit for bit as without a touch",
          same == n > b[1] + 40 and loud > n - 5 and b[2] >= 6 and a[2] == 0, (n, same, loud, a[1:], b[1:]))
    bad += a[3] + b[3]
    check("no crash or wild access in any of it", not bad, bad)
    print(f"\n{T.fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if T.fails else 0)


if __name__ == "__main__":
    main()
