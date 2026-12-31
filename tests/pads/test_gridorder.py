"""Tools > Main "Clips Order:" Top to bottom / Bottom to top (2.8, src/pads/gridorder.c): the screens.

Owner, 2.8: "Top to bottom" is the default: 1 at the top left, 16 at the bottom right on every 4 x 4 grid (Pads, Sequence
Grid, Mixer, Mute / Solo, FX 1 / 2 and FX 3 / 4, the pickers, the header's icon, the Song screen's grids); "Bottom to top"
is the screens as before. Not the piano roll's rows, not MIDI, not projects.

Real firmware runs for all of it (fwrig, the whole firmware booted; DMA2D fills and copies done at once): boot, a project
with samples, names and colours, stock's touch search and touch pass, the knob messages, whole GUI frames, pads playing.
Checked:
  - Bottom to top: every cell's rect is the one a unit without bank 2 has, stock's vtables, stock's knob tables; there
    and back leaves the GUI object as it was, word for word;
  - Top to bottom: each grid's frame is the Bottom to top frame with its four rows of cells turned round, pixel for pixel
    (names, colours, step dots, levels, sounding pads, the selection), Live Mode off and on, and nothing else moves;
  - a touch anywhere finds the cell drawn there, on all 16 places of each grid, both orders, and a real tap picks it;
  - the knobs of Pads and of the Sequence Grid walk the 16 as they are read: left to right then down, down then right;
  - the 9 pickers: 1 at the top left at every opening, the tapped number is the one picked; the header's icon lights the
    square where the pad sits; the Song screen's small and big grids draw and answer turned;
  - a switch writes the GUI object and the two knob tables only (nothing the audio, MIDI or a project reads), is on the
    screen in the frame after it, and the audio is the same bytes with and without it, pads playing;
  - cost: nothing runs but the 12 instructions of the look while the order stays, and a frame's looks (the order's, the
    readout's, the block's) stay under 2.7's; a switch once at most 135,000.
The setting itself (Tools' row, settings.tml, power-on, no bank 2): test_gridboot.py.
NOT checked: the panel's feel, DMA2D timing (the unit).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)

import fwrig
from emu import RET, Emu

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
SET, P_GORD, P_LIVE, GORD_IDX = APP + 0x8C90, 0x196, 0x1F0, 44
TAG, TAB_A, TAB_B = 0x080EAF38, 0x2402EF74, 0x2402EEF4
DMA2D, W, H = 0x52001000, 320, 240
GUI_BYTES = 0x85000
# view, first cell, row stride, column stride (row 0 = 1..4)
GRIDS = {"Pads": (0x490 + 0x34, 0x820, 0x1A0), "Sequence Grid": (0x39F90 + 0x34, 0x680, 0x1A0),
         "its step dots": (0x39F90 + 0x1B08, 0x610, 0x184), "Mixer": (0x3E258 + 0x3AC, 0x680, 0x1A0),
         "FX": (0x6BD40 + 0x34, 0x680, 0x1A0)}
PICKERS = (0x3AEC, 0x12FF0, 0x1EEB0, 0x35D68, 0x55424, 0x55FC8, 0x58460, 0x70C68, 0x80AF0)
ICONS = (0x3A38, 0x10DB0, 0x10E64, 0x17968, 0x18360, 0x1CB54, 0x2A9D0, 0x5179C, 0x51850, 0x582F4, 0x70B98, 0x73C40, 0x73CF4)
SONG, SONG_BIG = 0x59008, 0x69734
MINIS = [SONG + 0x34 + 0x7F8 * k + o for k in range(32) for o in (0x34, 0x3E8)] + [SONG_BIG]
VT_PICKER, VT_ICON, VT_MINI = 0x080EFE94, 0x080F106C, 0x080EFD88
BIG = (("Pads", 2, 0, 0x490), ("Sequence Grid", 0x2C, 0, 0x39F90), ("Mixer", 0x2E, 32, 0x3E258),
       ("Mute / Solo", 0x2F, 32, 0x3E258), ("FX 1 / 2", 0x30, 32, 0x6BD40))
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


class Unit:
    """the whole firmware, bank 2 live or erased, past its start-up countdown (settled), with touch and drawing"""

    def __init__(self, b2live=True, files=None, settle=True):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, dict(files or {}))
        assert s.ok, s.b.crashes
        self.e, self.uc, self.fingers = s.e, s.uc, []
        uc, e = self.uc, self.e
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.mem_map(0x72000000, 0x20000)                 # a drawing surface of our own (not memory on the unit)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0x3FF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 0x3FF)
        self.clk = [0, 0]

        def tick():                                     # HAL_GetTick: one a call; stock's DMA2D poll its own count
            if 0x0807ABC2 <= uc.reg_read(UC_ARM_REG_LR) & ~1 < 0x0807AC38:
                self.clk[1] += 1
            else:
                self.clk = [self.clk[0] + 1, 0]
            e.ret(sum(self.clk))
        e.stubs[fwrig.HAL_GETTICK] = tick
        e.stubs[fwrig.TOUCH_READ] = self._touch
        uc.ctl_flush_tb()
        if settle:
            s.settle(5)
        self.gui = self.r32(0x24002E6C)

    def _dma2d_cr(self, uc, acc, addr, size, value, _):
        if addr in (DMA2D, DMA2D + 0x1C, DMA2D + 0x24):
            v, bit = self.r32(addr), 1 if addr == DMA2D else 0x20
            if v & bit:
                uc.mem_write(addr, struct.pack("<I", v & ~bit))

    def _dma2d(self, uc, acc, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: self.r32(DMA2D + o)
        mode, nlr, omar, oor = value >> 16 & 7, r(0x44), r(0x3C), r(0x40) & 0xFFFF
        pl, nl, obpp = nlr >> 16 & 0x3FFF, nlr & 0xFFFF, {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(r(0x34) & 7, 1)
        if mode == 3:
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * obpp, r(0x38).to_bytes(4, "little")[:obpp] * pl)
        elif mode in (0, 1):
            src, so = r(0x0C), r(0x10) & 0xFFFF
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * obpp, bytes(uc.mem_read(src + y * (pl + so), pl)))
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def _touch(self):                                   # FUN_08042548's struct: count; 12 bytes a finger: x, y, id
        b = struct.pack("<H2x", len(self.fingers)) + b"".join(struct.pack("<hhB7x", x, y, i) for i, x, y in self.fingers)
        self.uc.mem_write(self.e.arg(1), b)
        self.e.ret(1)

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def r16(self, a):
        return struct.unpack("<H", self.uc.mem_read(a, 2))[0]

    def rect(self, w):
        return struct.unpack("<4i", self.uc.mem_read(self.gui + w + 4, 16))

    def tcall(self, fn, *args, count=80_000_000):
        """a call in the GUI task's own context (its waits let the audio run) -> r0"""
        s, uc = self.s, self.uc
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn & ~1, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=count)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return r

    def steps(self, n=3):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def goto(self, screen, a=0, b=0, n=3):
        self.tcall(0x0809EAEC, APP, screen, a, b)
        self.steps(n)

    def screen(self):
        return self.uc.mem_read(APP + 0x8CA4, 1)[0]

    def sel(self):                                      # the pad picked; the sequence picked
        return self.r16(APP + 0x14), self.r16(APP + 0x1C)

    def tap(self, x, y):
        self.fingers = [(0, x, y)]
        self.steps(1)
        self.fingers = []
        self.steps(3)

    def pix(self):
        """the screen as stock's own full draw makes it (FUN_080ab5b8, both passes), into our surface"""
        surf, dc, buf = 0x72000000, 0x72000040, 0x72001000
        self.uc.mem_write(surf, struct.pack("<IHHBBH", buf, W, H, 5, 1, 1))
        self.uc.mem_write(buf, bytes(W * H))
        self.uc.mem_write(dc, struct.pack("<BBHII", 1, 1, 0, surf, 0))
        assert self.s.call(0x080AB5B8, self.gui + 0x280, dc)[0], self.s.b.crashes
        return bytes(self.uc.mem_read(buf, W * H))

    def hit(self, w, x, y):
        """stock's touch search from widget w (FUN_080aeb5e): the widget at (x, y), as an offset in the GUI object"""
        pt = SCRATCH + 0x40
        self.uc.mem_write(pt, struct.pack("<iiI", x, y, 0))
        self.tcall(self.r32(self.r32(self.gui + w) + 0x28), self.gui + w, pt, pt + 8, 0)
        k = self.r32(pt + 8)
        return k - self.gui if k else None

    # ---- the order
    def order(self, top):
        """the setting in the store, then the look gord_frame does before a frame: no time passes in between"""
        self.s.call(0x08093ECC, SET, P_GORD, top, on="gui")
        self.tcall(self.e.sym["gord_change"])

    def top(self):
        return {0x31: 0, 0x01: 1}.get(self.r16(TAB_A + 12))

    def rects(self):
        out = {k: [self.rect(a + r * rs + c * cs) for r in range(4) for c in range(4)] for k, (a, rs, cs) in GRIDS.items()}
        for p in PICKERS:
            out[f"picker {p:#x}"] = [self.rect(p + 0x34 + r * 0x2B0 + c * 0xAC) for r in range(4) for c in range(4)]
        out["Song"] = [self.rect(SONG_BIG + 0x54 + r * 0xD0 + c * 0x34) for r in range(4) for c in range(4)]
        return out

    def vts(self):
        g = self.gui
        return [self.r32(g + p + 0x34 + r * 0x2B0 + c * 0xAC) for p in PICKERS for r in range(4) for c in range(4)] + \
            [self.r32(g + i) for i in ICONS] + [self.r32(g + m) for m in MINIS]

    def tables(self):
        return [self.r16(t + 4 + 8 * i) for t in (TAB_A, TAB_B) for i in range(16)]

    # ---- a project: pads with samples, names and colours on pads and sequences
    def load(self):
        x = self.s.save_project()[2].decode()
        for (r, c), n in {(0, 0): "kick", (0, 1): "snare", (1, 1): "hat", (3, 3): "pad", (2, 0): "bass"}.items():
            self.s.card.files[f"{n}.wav"] = fwrig.wav16(48000, seed=r * 4 + c + 1)
            x, k = re.subn(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">',
                           f'<cell row="{r}" column="{c}" layer="0" filename="\\\\\\\\Kit\\\\\\\\{n}.wav" type="sample">', x)
            assert k == 1, (r, c)
        assert self.s.request_load(x.encode())[0]
        for k in range(70):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes

        def store(k):
            self.uc.mem_write(SCRATCH + 0x20, struct.pack("<IHH", TAG, k, 0))
            return self.s.call(0x08097CE8, APP, SCRATCH + 0x20, 0, on="gui")[1] & 0xFFFFFFFF
        for i, k in enumerate((0x00, 0x01, 0x12, 0x21, 0x33, 0x100, 0x102, 0x113, 0x122, 0x131)):
            self.s.call(0x08093ECC, store(k), 0x181, i % 5 + 2, on="gui")        # Color (padcolour.c)
        for k, n in ((0x100, "Verse"), (0x113, "Chorus"), (0x131, "Break long"), (0x120, "plain")):
            b = n.encode().ljust(12, b"\0")
            for i, pid in enumerate((0x185, 0x187, 0x18A)):                       # its name (name.c)
                self.s.call(0x08093ECC, store(k), pid, struct.unpack_from("<I", b, 4 * i)[0], on="gui")
        return x


def turned(px, x0, w=256):
    """the frame with its four 55-line rows of cells (y up from 0, x0 .. x0 + w) turned round"""
    o = bytearray(px)
    for y in range(220):
        s = (3 - y // 55) * 55 + y % 55
        o[(239 - y) * W + x0:(239 - y) * W + x0 + w] = px[(239 - s) * W + x0:(239 - s) * W + x0 + w]
    return bytes(o)


def turn16(v):                                          # the sixteen, row r in row 3 - r's place
    return [v[(3 - i // 4) * 4 + i % 4] for i in range(16)]


if __name__ == "__main__":
    sym = Emu(fwrig.IMAGE, "out/cave.elf").sym
    check("gridorder.c links in bank 2", all(0x08100000 <= sym.get(n, 0) < 0x081C0000 for n in ("gord_change", "gord_row")))
    if fails:
        print(f"{fails} failed")
        sys.exit(1)

    # ---- the default, and Bottom to top against a unit without bank 2 (stock's own constructors)
    u = Unit()
    g = u.gui
    u.goto(2)
    check("a fresh unit: Top to bottom (1), at its place in the store, applied to the screens",
          u.s.setting(SET, P_GORD) == 1 and u.r16(u.r32(SET + 4) + 8 * GORD_IDX) == P_GORD and u.top() == 1, u.tables()[:4])
    n = Unit(b2live=False)
    n.goto(2)
    r1, t1 = u.rects(), u.tables()
    u.order(0)
    r0, base = u.rects(), n.rects()
    for x_ in (r0, r1, base):                           # a grid no screen has opened yet is laid out at its opening
        x_.pop("Song")
    check("Bottom to top: the cells' rects, the vtables and the knob tables are those of a unit without bank 2",
          r0 == base and u.vts() == n.vts() and u.tables() == n.tables(), [k for k in r0 if r0[k] != base[k]])
    check("Top to bottom: on each grid the rects of rows 1 and 4, 2 and 3 are exchanged; the knob tables' rows turned",
          all(r1[k] == turn16(r0[k]) for k in r0) and t1 == [v ^ 0x30 for v in u.tables()],
          [k for k in r0 if r1[k] != turn16(r0[k])])
    check("... Pads: 1 at the top left, 16 at the bottom right", r1["Pads"][0][:2] == (1, 166) and
          r1["Pads"][15][:2] == (193, 1), (r1["Pads"][0], r1["Pads"][15]))
    del n
    u.load()

    # ---- each grid's frame, turned
    u.uc.mem_write(APP + 0x14, struct.pack("<H", 0x12))
    u.order(1)
    left = []
    for live in (0, 1):
        u.s.setting(SET, P_LIVE, live)
        for name, scr, x0, view in BIG + (("FX 3 / 4", None, 32, 0x6BD40),):
            if scr is None:
                u.goto(0x30)
                u.tcall(u.e.sym["fx34_next"], 0x30)
                u.steps(3)
                assert u.r16(g + 0x6BD40 + 0x1A34 + 0x38) == 0x330, "not the FX 3 / 4 page"
            else:
                u.goto(scr)
            u.s.pad_msg(0x42, 0, 0, 60, 127)            # two pads sounding
            u.s.pad_msg(0x42, 1, 1, 60, 127)
            u.steps(4)
            a = u.pix()
            u.order(0)
            b = u.pix()
            u.order(1)
            c = u.pix()
            t = turned(b, x0)
            d = [i for i in range(W * H) if t[i] != a[i]]
            if d or c != a or a == b or len(set(a)) < 4:
                left.append((name, live, len(d), d[:1], c == a, a == b, len(set(a))))
    check("Top to bottom's frame is Bottom to top's with the four rows of cells turned round, pixel for pixel, and the same "
          "again after a switch there and back: " + ", ".join(x[0] for x in BIG) + ", FX 3 / 4; Live Mode off and on",
          not left, left)
    u.s.setting(SET, P_LIVE, 0)
    u.goto(2)

    # ---- touch: stock's search at the 16 places, then real taps
    bad, taps = [], []
    for top in (1, 0):
        u.order(top)
        for name, scr, x0, view in (BIG[0], BIG[1], BIG[2], BIG[4]):
            u.goto(scr, n=2)
            a, rs, cs = GRIDS[name.split(" 1")[0]]
            for place in range(16):                     # 0 = top left, 15 = bottom right
                r, c = place // 4, place % 4
                w = u.hit(view, x0 + c * 64 + 30, (3 - r) * 55 + 28)
                want = a + (r if top else 3 - r) * rs + c * cs
                if w is None or not want <= w < want + cs:
                    bad.append((name, top, place, hex(w or 0), hex(want)))
            for place in (0, 6, 15):
                r, c = place // 4, place % 4
                u.goto(scr, n=2)
                u.tap(x0 + c * 64 + 30, (3 - r) * 55 + 28)
                ref = (r if top else 3 - r) << 4 | c
                got = {"Pads": u.sel()[0], "Mixer": u.sel()[0], "Sequence Grid": u.r16(g + 0x39F90 + 0x1A90) & 0xFF,
                       "FX 1 / 2": u.r16(g + 0x6BD40 + 0x34 + (ref >> 4) * 0x680 + (ref & 3) * 0x1A0 + 0x38)}[name]
                if name == "FX 1 / 2":
                    continue                            # its pick is a flag of the cell: the frames above and hit() show it
                if got != ref:
                    taps.append((name, top, place, hex(got), hex(ref)))
    check("a touch finds the cell drawn there: 16 places on Pads, Sequence Grid, Mixer and FX, both orders", not bad, bad[:4])
    check("a tap picks it: 3 places on Pads, Sequence Grid and Mixer, both orders", not taps, taps[:6])

    # ---- the knobs walk the grid as it is read
    walks = []
    for top in (1, 0):
        u.order(top)
        rows = (0, 1, 2, 3) if top else (3, 2, 1, 0)
        for name, scr, view, sel in (("Pads", 2, 0x490, lambda: u.sel()[0]),
                                     ("Sequence Grid", 0x2C, 0x39F90, lambda: u.r16(g + 0x39F90 + 0x1A90) & 0xFF)):
            for knob in (0, 1):
                want = [r << 4 | c for r in rows for c in range(4)] if knob == 0 else \
                    [r << 4 | c for c in range(4) for r in rows]
                u.goto(scr, n=2)
                u.tap(30, 193)                          # the top left cell
                seq = [sel()]
                for _ in range(400):
                    u.uc.mem_write(SCRATCH + 0x900, struct.pack("<HHIHHIhH4x", 0x32, 0, 0x080CFBA4, 0, 0, knob, 40, 0))
                    u.tcall(u.r32(u.r32(g + view) + 0x34), g + view, SCRATCH + 0x900)
                    assert u.s.gui_frame(), u.s.b.crashes
                    if sel() != seq[-1]:
                        seq.append(sel())
                    if len(seq) == 16:
                        break
                if seq != want:
                    walks.append((name, top, knob, [f"{v:02x}" for v in seq]))
    check("the knobs of Pads and the Sequence Grid visit all 16 as they are read (left to right then down, the other one "
          "down then right), from the top left, both orders", not walks, walks[:2])

    # ---- the header's icon and the number pickers: every screen that has them
    def shown(w):                                       # visible, and on the screen that is up
        a, view = g + w, u.r32(g + 0x280 + 0x34)
        for _ in range(8):
            if a == view:
                return True
            if u.uc.mem_read(a + 0x30, 1)[0]:
                return False
            a = u.r32(a + 0x2C)
            if not a:
                return False
        return False

    icon_bad, pick_bad, seen = [], [], set()
    for top in (1, 0):
        u.order(top)
        for scr in (0x04, 0x06, 0x12, 0x17, 0x18, 0x1F, 0x2B, 0x31):
            u.uc.mem_write(APP + 0x14, struct.pack("<H", 0x12))
            u.uc.mem_write(APP + 0x1C, struct.pack("<H", 0x112))
            u.goto(scr)
            ics = [i for i in ICONS if shown(i) and u.rect(i)[2]]
            if len(ics) != 1:
                icon_bad.append((hex(scr), "icons", [hex(i) for i in ics]))
                continue
            i = ics[0]
            px, (x, y, w, h), ref = u.pix(), u.rect(i), u.r16(g + i + 0xA4)
            dx, dy = struct.unpack("<ii", u.uc.mem_read(g + i + 0xA8, 8))
            on, off = u.uc.mem_read(g + i + 0xB1, 2)
            lit = [(r, c) for r in range(4) for c in range(4)
                   if px[(239 - (y + dy + 9 * (3 - r) + 3)) * W + x + dx + 9 * c + 3] == on]       # r: 0 = top
            want = [((ref >> 4 if top else 3 - (ref >> 4)), ref & 3)]
            if on == off or lit != want or not ref & 0x30:
                icon_bad.append((hex(scr), top, hex(ref), lit, want))
            u.tap(x + w // 2, y + h // 2)
            up = [p for p in PICKERS if shown(p)]
            if len(up) != 1:
                pick_bad.append((hex(scr), "pickers", [hex(p) for p in up]))
                continue
            p = up[0]
            seen.add(p)
            cells = {(r, c): u.rect(p + 0x34 + r * 0x2B0 + c * 0xAC) for r in range(4) for c in range(4)}
            ox, oy = min(v[0] for v in cells.values()), min(v[1] for v in cells.values())
            ok = all(cells[r, c][:2] == (ox + 34 * c, oy + 34 * (3 - r if top else r)) for r, c in cells)
            before = u.sel()
            r, c = 1, 3                                 # second row from the top, last column
            u.tap(ox + 34 * c + 16, oy + 34 * (3 - r) + 16)
            ref = (r if top else 3 - r) << 4 | c
            if not ok or not (u.sel()[0] == ref or u.sel()[1] & 0xFF == ref) or before == u.sel():
                pick_bad.append((hex(scr), top, hex(p), ok, [hex(v) for v in u.sel()], hex(ref)))
    check("the header's icon lights the one square where the pad / sequence sits: 8 screens, both orders", not icon_bad,
          icon_bad[:4])
    # the ninth (the roll's second) is laid out as stock lays them all out at an opening, in both orders
    for top in (1, 0):
        u.order(top)
        for p in PICKERS:
            u.uc.mem_write(SCRATCH + 0x900, struct.pack("<ii", 8, 200))
            for _ in range(2):
                u.tcall(0x080AE81E, g + p, SCRATCH + 0x900)
            ys = [u.rect(p + 0x34 + r * 0x2B0 + c * 0xAC) for r in range(4) for c in range(4)]
            if ys != [(8 + 34 * c, 200 - 0x88 + 34 * (3 - r if top else r), 32, 32) for r in range(4) for c in range(4)]:
                pick_bad.append((hex(p), top, ys[:2]))
    check("the pickers: 1 at the top left (Top) or the bottom left, at every opening; the number tapped is the one picked "
          f"({len(seen)} opened by touch, all 9 laid out twice in a row)", not pick_bad and len(seen) == 8, pick_bad[:4])

    # ---- the Song screen: a grid with its rows' data turned draws in Bottom to top what Top to bottom draws
    u.order(1)
    u.goto(0x2D)
    song_bad = []
    data = bytes([1, 2, 0, 0, 3, 0, 4, 0, 0, 0, 5, 6, 7, 0, 0, 8]) + bytes([1, 0, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0])
    tdata = b"".join(data[b + 4 * (3 - r):b + 4 * (3 - r) + 4] for b in (0, 16) for r in range(4))
    for name, m in (("small", SONG + 0x34 + 0x34), ("small, right", SONG + 0x34 + 0x3E8), ("big", SONG_BIG)):
        hid = bytes(u.uc.mem_read(g + m + 0x30, 1))
        u.uc.mem_write(g + m + 0x30, b"\0")
        keep = bytes(u.uc.mem_read(g + m + 0x31, 32))
        u.uc.mem_write(g + m + 0x31, data)
        u.order(1)
        a = u.pix()
        same = bytes(u.uc.mem_read(g + m + 0x31, 32)) == data
        u.order(0)
        b0 = u.pix()
        u.uc.mem_write(g + m + 0x31, tdata)
        b = u.pix()
        u.uc.mem_write(g + m + 0x31, keep)
        u.uc.mem_write(g + m + 0x30, hid)
        if a != b or a == b0 or not same:
            song_bad.append((name, a == b, a != b0, same))
    hid = bytes(u.uc.mem_read(g + SONG_BIG + 0x30, 1))
    u.uc.mem_write(g + SONG_BIG + 0x30, b"\0")
    for top in (1, 0):                                  # the big one's sixteen touch cells, whose places are its layout's
        u.order(top)
        x, y, w, h = u.rect(SONG_BIG)
        for place in range(16):
            r, c = place // 4, place % 4
            k = u.hit(SONG_BIG, x + c * (w // 4) + w // 8, y + (3 - r) * (h // 4) + h // 8)
            want = SONG_BIG + 0x54 + (r if top else 3 - r) * 0xD0 + c * 0x34
            if k != want:
                song_bad.append((top, place, hex(k or 0), hex(want)))
    u.uc.mem_write(g + SONG_BIG + 0x30, hid)
    check("the Song screen: its small grids and the big one draw their rows turned (data left as it was), the big one's 16 "
          "places answer with the number drawn there, both orders", not song_bad, song_bad[:4])

    # ---- what a switch touches and costs
    def drawn():                                        # each view shown once: what a draw works out anew is worked out
        for scr in (2, 0x2C, 0x2E, 0x30, 2):
            u.goto(scr)

    u.order(0)
    drawn()
    m00 = bytes(u.uc.mem_read(g, GUI_BYTES))
    drawn()
    m0 = bytes(u.uc.mem_read(g, GUI_BYTES))
    wr, cnt = set(), [0]
    hw = u.uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc, t, a, sz, v, d: wr.add(a))
    hc = u.uc.hook_add(UC_HOOK_CODE, lambda *x: cnt.__setitem__(0, cnt[0] + 1))
    u.s.call(0x08093ECC, SET, P_GORD, 1, on="gui")
    ent = u.r32(SET + 4) + 8 * GORD_IDX
    cnt[0], once = 0, None
    u.tcall(u.e.sym["gord_change"])
    once = cnt[0]
    u.uc.hook_del(hw)
    u.uc.hook_del(hc)
    sp = u.s.b.task_stack(fwrig.GUI_TASK)
    out = sorted(a for a in wr if not (g <= a < g + GUI_BYTES or TAB_B <= a < TAB_A + 0x80 or sp - 0x2000 <= a < sp or
                                       ent <= a < ent + 8))
    check(f"a switch writes {len(wr)} places, all in the GUI object, the two knob tables or the GUI task's stack",
          len(wr) > 4000 and not out, [hex(a) for a in out[:8]])
    check(f"a switch costs {once} instructions, once (at most 135,000)", 60000 < once <= 135000, once)
    u.order(0)
    drawn()
    m1 = bytes(u.uc.mem_read(g, GUI_BYTES))
    d = [hex(i) for i in range(0, GUI_BYTES, 4) if m0[i:i + 4] != m1[i:i + 4] and m0[i:i + 4] == m00[i:i + 4]]
    check("there and back: the GUI object word for word as it was, once each grid was drawn (what counts frames aside)", not d, d[:8])
    calls, own, looks, block = [0], [0], [0], [0]
    hs = [u.uc.hook_add(UC_HOOK_CODE, lambda *x: calls.__setitem__(0, calls[0] + 1), begin=sym[f] & ~1, end=sym[f] & ~1)
          for f in ("gord_change", "icon_draw", "mini_draw", "pcell_rect") if f in sym]
    p0, p1 = sym["wt_poll_b2"] & ~1, min(v & ~1 for v in sym.values() if v & ~1 > sym["wt_poll_b2"] & ~1)
    hs.append(u.uc.hook_add(UC_HOOK_CODE, lambda *x: own.__setitem__(0, own[0] + 1), begin=p0, end=p1 - 1))

    def look(uc, a, sz, f):                             # j3: the frame's call only, not the disk task's (file_cmd_b2)
        looks[0] += f != "j3" or p0 <= uc.reg_read(UC_ARM_REG_LR) < p1
        if a == sym["mon_frame"] & ~1:
            block[0] = uc.reg_read(UC_ARM_REG_R0)

    for f in ("wt_poll_b2", "j3", "mon_frame") + ("mon_look",) * ("mon_look" in sym):
        q0, q1 = sym[f] & ~1, min(v & ~1 for v in sym.values() if v & ~1 > sym[f] & ~1)
        hs.append(u.uc.hook_add(UC_HOOK_CODE, look, f, begin=q0, end=q1 - 1))
    u.uc.ctl_flush_tb()
    idle, update = [], []
    for top in (0, 1):
        u.order(top)
        u.steps(2)
        calls[0] = own[0] = 0
        each = []
        for k in range(10):                              # (one of them may be the readout's: 4 a second)
            looks[0] = 0
            u.steps(1)
            each.append(looks[0])
        idle.append((calls[0], own[0] / 10, sorted(each)[5]))
        span, seen = block[0] + 0x4650 + 34, block[0] + 0x4650 + 36      # j3.h J3_MON, struct mon .span / .seen
        u.uc.mem_write(seen, bytes([u.uc.mem_read(span, 1)[0] ^ 1]))
        looks[0] = 0
        u.steps(1)
        update.append((looks[0], u.uc.mem_read(seen, 1) == u.uc.mem_read(span, 1)))
    for h_ in hs:
        u.uc.hook_del(h_)
    check(f"while the order stays: nothing of gridorder.c runs on Pads, wt_poll_b2's own code {idle[1][1]:.0f} instructions a "
          "frame (at most 48: the look is 12 of them), both orders", all(c == 0 and 20 < o <= 48 for c, o, _ in idle), idle)
    # test_livebench.py's limits are 2.7's frames, on every page: 2.7 spent 60 here (wt_poll_b2 20, 21 with a LIVE REC
    # pool, j3 8, mon_frame 32) and the global store's one more entry costs a page's stock search 5 more a frame
    # (0x08093ea0), so 55 is what is left
    check(f"a settled frame's looks (wt_poll_b2, the J3 block's switches, mon_frame) cost {idle[1][2]:.0f} instructions "
          "(at most 55: 2.7's 60 less the 5 one more setting costs stock's search), both orders",
          all(20 < k <= 55 for *_, k in idle), idle)
    check(f"a frame that works the readout out (4 a second): {update[1][0]} instructions with them (at most 254: 2.7's 259 "
          "less the same 5), both orders", all(150 < k <= 254 and ok for k, ok in update), update)

    # ---- a switch while pads play: the audio the same bytes, the next frame in the new order
    def play(switch):
        v = Unit()
        v.load()
        v.goto(2)
        v.s.pad_msg(0x42, 0, 0, 60, 127)
        v.s.pad_msg(0x42, 1, 1, 60, 100)
        pcm, seen_at, drew = [], None, []
        v.uc.hook_add(UC_HOOK_CODE, lambda uc, *x: drew.append(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 1)[0]),
                      begin=0x080AB5B8, end=0x080AB5B8)      # a frame's draw: its full pass asked for?
        v.uc.ctl_flush_tb()
        for k in range(48):
            if switch and k in (8, 24):                 # as the Tools row's message sets it, with the pads sounding
                v.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, 0x080CFBA4, 0x40, 0, P_GORD, k == 24, 0))
                assert v.s.call(0x080A1718, APP, SCRATCH + 0x7C0)[0]
            drew.clear()
            assert v.s.step(), v.s.b.crashes
            pcm.append(v.s.out())
            if k in (7, 8, 23, 24) and switch:
                seen_at = (seen_at or []) + [(v.top(), v.rect(GRIDS["Pads"][0])[1], any(drew))]
        return b"".join(pcm), seen_at

    a, _ = play(False)
    b, at = play(True)
    sha = hashlib.sha256(a).hexdigest()[:16]
    check(f"two switches with two pads playing: the audio of 48 blocks is the same bytes as without (sha256 {sha}), not silence",
          a == b and any(a), hashlib.sha256(b).hexdigest()[:16])
    check("... and each is on the screens in the very frame after it, drawn whole (to Bottom, back to Top); the frame before "
          "not whole", at == [(1, 166, False), (0, 1, True), (0, 1, False), (1, 166, True)], at)
    check("no crash", not u.s.b.crashes, u.s.b.crashes[:2])
    print(f"{fails} failed")
    sys.exit(1 if fails else 0)
