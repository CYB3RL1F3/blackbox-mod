#!/usr/bin/env python3
"""The FX grid's two send bars, over its two pages (fx34.c), by the hand and on the LCD: a pad picked, its FX 1 / FX 2 or
FX 3 / FX 4 send set by a knob or a finger, the FX button, another pad, INFO, another screen and back. After each step the
pixels of both bars, their grey markers (a send with an LFO slot) and the corner marks of all sixteen cells are held
against the settings of the page shown, and the settings against what the hand did.

 1. a send set on one page never shows on the other (knob and finger, a pad playing or not, the page changed in the very
    frame after the last turn, FX 1 .. FX 4 up);
 2. 2.10: a finger on a bar of page 2 sets FX 3 / FX 4, by stock's set path on FX row 3 / 4 as a knob turn there does (up
    to 2.9 it moved the pad's FX 1 / FX 2 send, which the page does not show);
 3. a finger still on a bar as the page changes moves nothing on the page that comes, until it is lifted;
 4. the markers: FX 2's on page 1 only, FX 4's on page 2 only;
 5. 2.10: a level that is not the send's on a bar of page 2, or old pixels on either page's bars after the FX button, do not
    stay; nothing is drawn while the bars are right;
 6. without bank 2 the grid is stock's: no page 2, the finger moves FX 1 / FX 2."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3

import page2rig as R
from page2rig import APP, check, done

ROW3 = APP + 0x2FC0 + 3 * 0x18                                                         # FX row 3's store, row 4's after it
SEND = [0x150 + i for i in range(12)] + [0x177, 0x178, 0x179, 0x17A]                 # pad q's send in each (fx34.c send_id)
GRID, BAR, CELLS, FILL, FREE, GREY = 0x6BD40, (0x2254, 0x2300), 0x34, 5, 1, 22
KNOB, SET_PARAM = (0x28E8, 0x2BC8), 0x0809FA50
R.SAVED += [("lfo2wave", 4), ("lfo2rate", 14), ("lfo3wave", 4), ("lfo3rate", 13)]


class Grid(R.Unit):
    """page2rig.py's project; LFO slots on two pads only: FX 2's on (0,0), FX 4's on (0,1)"""
    def __init__(self, b2live=True):
        super().__init__(b2live, [("fx2send", "lfo2", 0, 300), ("fx4send", "lfo3", 0, 300)])
        self.v, self.sets = self.gui + GRID, []
        self.uc.hook_add(UC_HOOK_CODE, self._set, begin=SET_PARAM, end=SET_PARAM)
        self.screen(6)
        self.key(0xF9, 4)

    def load(self, x):
        def cell(m):
            keep = {("0", "0"): "fx2send", ("0", "1"): "fx4send"}.get(m.group(1, 2))
            return re.sub(r' *<modsource dest="(fx\dsend)"[^\n]*\n', lambda k: k.group(0) if k.group(1) == keep else "", m.group(0))
        super().load(re.sub(r'<cell row="(\d)" column="(\d)".*?</cell>', cell, x, flags=re.S))

    def _set(self, uc, *_):
        ref = self.r16(uc.reg_read(UC_ARM_REG_R1) + 4)
        self.sets.append((ref, uc.reg_read(UC_ARM_REG_R2) & 0xFFFF, uc.reg_read(UC_ARM_REG_R3)))

    # ---- the settings
    def store(self, at):
        n, o = self.r16(at + 0xA), {}
        b = bytes(self.uc.mem_read(self.r32(at + 4), 8 * n))
        for i in range(n):
            k, v = struct.unpack_from("<H2xi", b, 8 * i)
            o.setdefault(k, v)
        return o

    def sends(self):
        """the sixteen pads' FX 1 .. FX 4 sends"""
        f = self.store(ROW3), self.store(ROW3 + 0x18)
        o = []
        for q in range(16):
            p = self.store(APP + 0x1840 + (q >> 2) * 0xF0 + (q & 3) * 0x30)
            o.append((p.get(0xD9, 0), p.get(0xDA, 0), f[0].get(SEND[q], 0), f[1].get(SEND[q], 0)))
        return o

    # ---- the grid
    def page(self): return 2 if self.r16(self.v + 0x1A34 + 0x38) == 0x330 else 1
    def pad(self): return self.r16(self.v + 0x28D4) if self.r8(self.v + 0x28E0) else None
    def tap_pad(self, col): self.on(self.v + CELLS + col * 0x1A0)

    def knob(self, send, want):
        """the page's knob for FX (send + 1) turned until the setting is at `want`"""
        k = self.v + KNOB[send & 1]
        for _ in range(30):
            now = self.sends()[self.pad() & 15][send]
            if abs(now - want) < 3:
                return
            self.enc(2 * (send & 1), max(-3000, min(3000, (want - now) * self.r32(k + 0x278))), 1)
        raise AssertionError((send, want, self.sends()[self.pad() & 15]))

    def finger(self, side, at, frames=1):
        """a finger on the left / right bar, `at` of its height, not lifted"""
        x, y, w, h = self.rect(self.v + BAR[side])
        self.fingers = [(x + w // 2 + self.s.steps % 2, int(y + h * at))]
        self.steps(frames)

    def lift(self, n=4):
        self.fingers = []
        self.steps(n)

    # ---- what the LCD shows
    def bar(self, p, side):
        """(the fill's height, the markers' heights)"""
        x, y, w, h = self.rect(self.v + BAR[side])
        c = [p[(239 - k) * R.W + x + w // 2] for k in range(y, y + h)]
        n = next((i for i, v in enumerate(c) if v not in (FILL, GREY)), h)     # (a marker can lie across the fill)
        n -= c[n - 1] == GREY                                                  # ... or on top of it
        return (n if set(c[n:-1]) <= {FREE, GREY} else -1), [i for i, v in enumerate(c) if v == GREY]

    def corners(self, p, q):
        """a cell's two marks: a send up (its page's left / right effect)"""
        x, y, w, h = self.rect(self.v + CELLS + (q >> 2) * 0x680 + (q & 3) * 0x1A0)
        t = (239 - (y + h - 2)) * R.W + x
        return p[t + 1] == FILL, p[t + w - 2] == FILL

    def wrong(self):
        """what the LCD shows that is not the settings of its page ([] : all right)"""
        p, s, pg = self.pic(), self.sends(), self.page()
        s = [t[2:] if pg == 2 else t[:2] for t in s]
        bad = [("cell", q, s[q], self.corners(p, q)) for q in range(16) if self.corners(p, q) != (s[q][0] != 0, s[q][1] != 0)]
        for side in (0, 1):
            (n, _), want = self.bar(p, side), s[self.pad() & 15][side]
            if n != max(109 * want // 1000, 1):
                bad.append(("bar", side, want, n))
        return bad

    def look(self, what, page, n=(1, 6)):
        """the page, and every picture over `n` more frames"""
        bad = []
        for k in n:
            for _ in range(k):
                self.steps(1)
                bad += self.wrong()
        ok = self.scr() == 0x30 and self.page() == page and self.pad() is not None and not bad
        check(f"{what}: page {page}, both bars and the cells' marks are its sends'", ok, (self.scr(), self.page(), self.pad(), bad[:3]))


u = Grid()
CLIP, FX = 2, (0xF9, 4)
u.tap_pad(CLIP)
u.look("a clip picked", 1)

# ---- 1: page 1's sends on page 2
u.knob(1, 800)
u.key(*FX, n=0)                                               # the FX button in the frame after the last turn
u.look("FX 2 at 80 % by its knob, then the FX button", 2)
u.s.pad_msg(0x42, 0, CLIP, 60, 100)
u.look("the clip playing", 2)
for _ in range(3):
    u.key(*FX, n=1)
u.look("round the FX pages to the first", 1)
u.knob(0, 300)
u.key(*FX, n=1)
u.look("FX 1 at 30 % too, the FX button", 2)
u.knob(2, 450)
u.knob(3, 620)
check("page 2's knobs set FX 3 and FX 4 only", [abs(a - b) < 3 for a, b in zip(u.sends()[CLIP], (300, 800, 450, 620))] == [True] * 4,
      u.sends()[CLIP])
u.look("FX 3 at 45 %, FX 4 at 62 %", 2)
u.tap_pad(3)
u.look("another pad", 2)
u.tap_pad(CLIP)
u.look("the clip again", 2)
u.key(0xC)
u.key(7)
u.look("INFO, BACK", 2, (6,))
u.screen(6)
u.key(*FX)
u.look("another screen, the FX button", 1)
u.key(*FX)

# ---- 2: a finger on page 2's bars
S0 = u.sends()[CLIP]
u.sets.clear()
u.finger(1, .8)
u.finger(1, .5)
u.look("a finger on FX 4's bar", 2, (1, 2))
u.lift()
S1 = u.sends()[CLIP]
check("... FX 4 is where the finger is, FX 1 .. FX 3 where they were", 440 < S1[3] < 540 and S1[:3] == S0[:3], (S0, S1))
check("... by stock's set path on FX row 4, pad 3's send: as its knob, and nothing else is set",
      u.sets and {s[:2] for s in u.sets} == {(0x340, SEND[CLIP])}, u.sets)
u.sets.clear()
u.finger(0, .9)
u.finger(0, .05)
u.lift()
S2 = u.sends()[CLIP]
check("a finger down FX 3's bar: FX 3 at 0, the rest where they were", S2 == (S1[0], S1[1], 0, S1[3]), (S1, S2))
check("... on FX row 3", u.sets and {s[:2] for s in u.sets} == {(0x330, SEND[CLIP])}, u.sets)
u.look("both bars after the fingers", 2)
KN = u.sends()[CLIP][3]
u.enc(2, 200 * u.r32(u.v + KNOB[1] + 0x278) // 10)
check("FX 4's knob goes on from the finger's value", KN < u.sends()[CLIP][3] < KN + 60, (KN, u.sends()[CLIP]))
KN4 = u.sends()[CLIP][3]

# ---- 3: a finger kept on a bar while the page changes
for _ in range(3):
    u.key(*FX, n=1)
u.finger(1, .3, 2)
S3 = u.sends()[CLIP]
check("a finger on FX 2's bar, page 1: FX 2 follows it", 120 < S3[1] < 230 and S3[2:] == S2[2:3] + (KN4,), (S3, KN4))
u.key(*FX, n=0)
for at in (.3, .32, .3, .9, .3):
    u.finger(1, at)
    u.look("still there on page 2", 2, (1,))
check("... FX 4 is not moved by it, nor FX 2", u.sends()[CLIP] == S3, (S3, u.sends()[CLIP]))
u.lift()
u.finger(1, .7, 2)
u.lift()
check("... lifted and put down again: FX 4 follows", 760 < u.sends()[CLIP][3] < 870 and u.sends()[CLIP][:3] == S3[:3], u.sends()[CLIP])

# ---- 4: the markers
def markers(what, page, want):
    """over some frames: a grey line seen on the bars `want` says, and never on another; the fills stay the sends'"""
    seen, bad = [0, 0], []
    for _ in range(14):
        u.steps(1)
        bad += u.wrong()
        for side in (0, 1):
            seen[side] += len(u.bar(u.pic(), side)[1])
    check(f"{what}: page {page}, a marker on {want}", [bool(n) for n in seen] == [w in want for w in ("the left bar", "the right bar")] and
          u.page() == page and not bad, (u.page(), seen, bad[:3]))


for col in (0, 1):
    u.s.pad_msg(0x42, 0, col, 60, 100)
for _ in range(3):
    u.key(*FX, n=1)
u.tap_pad(0)
u.knob(1, 500)
markers("a pad with an LFO on FX 2", 1, ["the right bar"])
u.key(*FX, n=0)
markers("... the FX button", 2, [])
u.tap_pad(1)
u.knob(3, 500)
markers("a pad with an LFO on FX 4", 2, ["the right bar"])
for _ in range(3):
    u.key(*FX, n=0)
markers("... round to the first page", 1, [])

# ---- 5: the net under the two bars (fx34.c bars_again): a level or pixels that should not be there do not stay
def stay():
    """frames until the LCD is the sends' again (None: not in 60)"""
    return next((n for n in range(60) if not u.wrong() or u.steps(1)), None)


def old_pixels():
    """the right bar's pixels as another page left them, at 80 %, on the LCD's layer that has the bars (0: every whole pass draws all
    of it anew, in the one picture the two layers are made from)"""
    x, y, bw, h = u.rect(u.v + BAR[1])
    m = bytearray(u.lcd[0])
    for k in range(y + 1, y + h - 1):
        a = (239 - k) * R.W + x + 2
        m[a:a + bw - 4] = bytes([FILL if k < y + h * .8 else FREE]) * (bw - 4)
    u.lcd[0] = bytes(m)


u.tap_pad(CLIP)
u.key(*FX, n=1)
u.knob(3, 0)
u.steps(70)
check("page 2 at rest, FX 4 at 0", u.page() == 2 and u.sends()[CLIP][3] < 3 and not u.wrong(), (u.page(), u.sends()[CLIP], u.wrong()))
drawn = [0]
hook = u.uc.hook_add(UC_HOOK_CODE, lambda *_: drawn.__setitem__(0, drawn[0] + 1), begin=0x080C20D0, end=0x080C20D0)
u.steps(40)
check("... nothing is put on the bars while they are right", drawn[0] == 0, drawn)
u.uc.hook_del(hook)
for lv in (800, 1000, 40):
    u.s.call(0x080C20D0 | 1, u.v + BAR[1], 0xDA, lv)
    u.steps(1)
    was, n = u.wrong(), stay()
    check(f"another level on FX 4's bar ({lv / 10:.0f} %), FX 4 at 0: gone within 9 frames", was and n is not None and n <= 9, (was, n))
for _ in range(3):
    u.key(*FX, n=1)
for page, after in ((2, 0), (2, 8), (2, 30), (1, 2)):
    while u.page() == page:
        u.key(*FX, n=1)
    while u.page() != page or u.scr() != 0x30:
        u.key(*FX, n=1)
    u.steps(after)
    old_pixels()
    was, n = u.wrong(), stay()
    check(f"old pixels on the right bar, {after + 1} frames after page {page} came: gone within {48 - after} frames", was and n is not None and n <= 48 - after, (was, n))

# (it costs nothing where it has nothing to do: page 1 once it is settled, the other screens after it)
ran, PF = [0], u.s.e.sym["page_frame"] & ~1
hook = u.uc.hook_add(UC_HOOK_CODE, lambda *_: ran.__setitem__(0, ran[0] + 1), begin=PF, end=PF)
while u.page() != 2:
    u.key(*FX, n=1)
on2 = ran[0]
while u.page() != 1 or u.scr() != 0x30:
    u.key(*FX, n=1)
u.steps(60)
ran[0] = 0
u.steps(20)
at1 = ran[0]
u.screen(6)
u.steps(20)
check("page 1 at rest and the next screen: not a frame of it runs", on2 > 0 and at1 == ran[0] == 0, (on2, at1, ran[0]))
u.uc.hook_del(hook)

# ---- 6: without bank 2
w = Grid(b2live=False)
w.key(*FX)                                                    # (stock's order: XY first, then the grid)
w.tap_pad(CLIP)
w.finger(1, .8, 2)
w.lift()
S5, at = w.sends()[CLIP], w.scr()
w.key(*FX)
check("without bank 2: on the grid a finger moves FX 2, and the FX button leaves for stock's next screen",
      at == 0x30 and 900 < S5[1] <= 1000 and S5[::2] == (0, 0) and not S5[3] and w.scr() == 0x36, (hex(at), S5, hex(w.scr())))
done()
