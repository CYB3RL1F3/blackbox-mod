"""The rig of COLOR's tests (test_colmenu.py, test_colmenu_keep.py): test_grpui.py's hands on the whole firmware, and what the
menu shows, read off the glass: its box, its 21 swatches, which one has the frame."""
import struct

import test_grpui as G
import test_saveload_ui as T
from test_saveload_ui import APP, GRID, SCRATCH, H, W

P_COLOR = 0x181                                           # padcolour.c: the Conf page's "Color:"
PADS_AT, GRID_AT = (0x20C0, 0x20D8, 0x20F0, 0x2B60), (0x1A98, 0x1AB0, 0x1AC8, 0x1AE0)    # each page's four knobs' steppers
KEYS = 0x240021BC                                         # stock's ring of the unit's keys: 64 of 0x18, the count at + 0x604
BACK, PAGE_KEY = 7, 0xF9
ENG = 0x2400A9C0
fill_of = lambda c: 33 + c if c else 1                    # noqa: E731  the palette's idle shade, stock's cell for Auto
play_of = lambda c: 53 + c                                # noqa: E731  ... while it plays


class Col(G.U):
    def view_of(self, seq):
        return self.g if seq else self.v

    def sel_of(self, seq):
        return bytes(self.uc.mem_read(self.view_of(seq) + (0x1A90 if seq else G.PADS_SEL), 2))

    def knobs(self, seq):
        """(its count, step, position, positions, wrap) of each of the page's four knobs"""
        return [struct.unpack("<qiiiB", self.uc.mem_read(self.view_of(seq) + a, 21)) for a in (GRID_AT if seq else PADS_AT)]

    def cell(self, rc, seq):
        r, c = rc
        return (self.g + 0x34 + r * 0x680 if seq else self.v + 0x34 + r * 0x820) + c * 0x1A0

    def layer(self, rc, l):
        self.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", 0x080EAF38, 0x100 | rc[0] << 4 | rc[1]))
        return self.s.call(0x08097CE8, APP, SCRATCH + 0x780, l)[1]

    def colour(self, rc, seq=0, l=0):
        return self.s.call(0x08093E9C, self.layer(rc, l) if seq else self.store(*rc), P_COLOR)[1]

    def settings(self, rc, seq=0):
        """every setting of the pad, of the sequence's four layers"""
        out = []
        for st in [self.layer(rc, l) for l in range(4)] if seq else [self.store(*rc)]:
            p, n = self.r32(st + 4), struct.unpack("<H", self.uc.mem_read(st + 0xA, 2))[0]
            raw = bytes(self.uc.mem_read(p, 8 * n)) if n else b""
            out.append({struct.unpack_from("<H", raw, 8 * k)[0]: struct.unpack_from("<i", raw, 8 * k + 4)[0] for k in range(n)})
        return out

    def page(self, seq):
        """the page, the last position of its knob"""
        self.goto(0x2C if seq else 2), self.to(3)

    def choose(self, rc, seq):
        """a tap on the cell, on the last position (there it only selects, on the grid)"""
        self.page(seq), self.on(self.cell(rc, seq), 6)

    def color(self, n=6):
        """the page's COLOR touched"""
        self.on(self.panel + 0x214 if self.screen() == 2 else self.g + G.G_COLOR, n)

    def box(self):
        """the menu's box (x, y up, w, h), None: it is not up"""
        if sorted(self.buttons()) != ["CANCEL", "YES"]:
            return None
        return struct.unpack("<4i", self.uc.mem_read(self.state() + 0xE00 + 8, 16))

    def swatch(self, i):
        """its rect: 7 a row, Auto first, under the title"""
        x, y, w, h = self.box()
        return x + 3 + i % 7 * 44, y + h - 32 - (i // 7 + 1) * 38, 42, 36

    def mid(self, i):
        x, y, w, h = self.swatch(i)
        return x + w // 2, y + h // 2

    def px(self, x, y, g=None):
        return (g or self.glass())[(H - 1 - y) * W + x]

    def framed(self):
        """the swatches with the frame, the title's own colour"""
        g, (x, y, w, h) = self.glass(), self.box()
        framed = [i for i in range(21) if all(self.px(*at, g) == 15 for at in self.corners(i))]
        return framed, self.px(x + 4, y + h - 4, g)

    def corners(self, i):
        x, y, w, h = self.swatch(i)
        return (x - 1, y - 1), (x + w, y - 1), (x - 1, y + h), (x + w, y + h)

    def at(self):
        """the colour chosen, as the menu shows it: one frame, the title in that colour. None if they do not agree"""
        on, title = self.framed()
        return on[0] if len(on) == 1 and title == fill_of(on[0]) else None

    def give(self, rc, seq, c):
        """the whole way: the cell, COLOR, that swatch, YES"""
        self.choose(rc, seq), self.color(), self.tap(*self.mid(c)), self.answer("YES", 6)

    def press(self, kind, index=0):
        """a key of the unit, into stock's ring as its scan puts it there (FUN_080437d4)"""
        n = self.r32(KEYS + 0x604)
        self.uc.mem_write(KEYS + (n & 63) * 0x18, struct.pack("<HHIHHiii", kind, 0, 0x080CFBA4, 0, 0, index, 0, 0))
        self.uc.mem_write(KEYS + 0x604, struct.pack("<I", n + 1))
        self.steps(4)

    def knob(self, k, n):
        v = self.view()
        self.uc.mem_write(SCRATCH + 0x900, struct.pack("<HHIHHiii", 0x32, 0, 0x080CFBA4, 0, 0, k, n, 0))
        self.tcall(self.r32(self.r32(v) + 0x34), v, SCRATCH + 0x900)
        self.steps(2)

    def changed(self, v=None):
        """'project changed' (v: set it first)"""
        if v is not None:
            self.uc.mem_write(APP + 0x8CC4, bytes([v]))
        return self.r8(APP + 0x8CC4)

    def shade(self, rc, seq):
        """what most of the cell is filled with"""
        x, y, w, h = self.rect(self.cell(rc, seq))
        g = self.glass()
        px = [self.px(xx, yy, g) for yy in range(y + 6, y + h - 6) for xx in range(x + 4, x + w - 4)]
        return max(set(px), key=px.count)

    def redrawn(self):
        """the page drawn whole again: another screen and back"""
        scr, pos = self.screen(), self.r32(self.gui + G.G_POS) if self.screen() == 0x2C else self.r32(self.v + G.PADS_POS)
        self.goto(6), self.goto(scr), self.to(pos), self.steps(20)
        return self.glass()

    def play(self, on, cells=()):
        """the transport from its start with these sequences on, or STOP (test_saveload_ui4.py's)"""
        import seqrig as Q
        e, eng = self.e, self.r32(ENG + 0x9A74)
        e.stubs.pop(Q.TRANSPORT_STOP, None)
        self.uc.ctl_flush_tb()
        for r, c in cells:
            self.tcall(0x08093ECC, self.seqstore(r, c), 0xBE, 1)
            self.tcall(0x0804C59C, ENG, 0x10000 | r << 8 | c, 0xBE, 1)
        if on:
            self.uc.mem_write(eng + 0x128D4, bytes(1))
        assert self.s.call(0x08051EB8 if on else 0x08052010, eng, on="audio")[0]
        self.steps(1)
        e.stub(Q.TRANSPORT_STOP)
        self.uc.ctl_flush_tb()
        assert self.r8(eng + 0x38) == int(on)


def built(u):
    return "slu_color" in u.e.sym


__all__ = ["APP", "BACK", "Col", "G", "GRID", "H", "P_COLOR", "PAGE_KEY", "SCRATCH", "T", "W", "built", "fill_of", "play_of"]
