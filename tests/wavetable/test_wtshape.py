"""The pad editing view's header on a Wavetable pad (wtshape.c, padshape.c, wavetable_b2.c: bank 2; the stub
padview_draw: bank 1, rename_thunk.S; the vtable word 0x080f1288 from patches/slice.py) under Unicorn, on the built image.

Real firmware runs for: stock's parameter registrar FUN_0808c158 whole (JOEBOX's rows inside it); the pad's cell built
by stock's store and file-name constructors and stock's type set-up FUN_08094a1c, values through stock's setter
FUN_08093ecc; the pad view's constructor FUN_080b8c0c, its open FUN_080b87b4 (app screens 0x18..0x1d), its refresh
FUN_080b892c (message 0x66: JOEBOX's page builder and pn_header inside it), its tick (vtable [0]: chop_view_tick ->
FUN_080b9590) and its draw THROUGH THE PATCHED VTABLE WORD (padview_draw -> padview_draw_b2: stock's FUN_080aeaf8, then
wts_header_draw), every child's draw, stock's fill / line / text / glyph / pixel primitives and the DMA2D HAL; the GUI
holder's status bar; the encoder message 0x32 on the Position and Wave rows and the app's set handler for the 0x6e the
view posts (chop_set -> FUN_0809fa50). A GUI FRAME HERE IS THE UNIT'S: bank 1's wt_poll (theme.c's compose hook: the real
b2_live, then bank 2's wt_poll_b2 and j3_block_b2 on the master block in backup SRAM) -> bank 2's wt_gui_step (which takes the table's block from
stock's heap FUN_08044404 inside vPortEnterCritical / vPortExitCritical and draws a part of one frame of it a GUI
frame) -> wts_poll at its end; then the view's tick, whose flags say which passes the frame draws. Nothing
of ours is stubbed.
Emulated / stubbed: operator new (a bump heap), the DMA2D peripheral (register-level R2M fills), the views' posts up
(recorded, not dispatched), the pad's play state FUN_0809a96c (stopped), the sequence's engine state and cell for the
status bar, Song mode (off); the critical section's `msr basepri` / `cpsie i` run against stand-ins (the A-profile core
has no BASEPRI), as test_wtheap.py does.
STOCK BASELINE: a clean rig on the same image with the vtable word put back to stock's 0x080aeaf9 before anything runs,
and no wt_poll (no Wavetable code at all): both passes of a sample pad, an empty plain pad, a Wavetable pad turned into
a plain one, and any pad with bank 2 not live, are held byte for byte against it.
Checked: the image's word and where everything links; one partial pass on the first frame, then none while nothing
changes; layer 0 never touched; the header box only; the Position knob (25 % -> 75 %) and the Wave knob (Strings ->
Dream -> Analog: the new table drawn by the real chain, a placeholder until it is whole); the press; the other bar;
a pad's own name; another screen; the scope's line through every point of the engine's cycle (a reference from the
table the chain drew: wt_dsp.c's level layout, wt_render's morph), which pad_shape_points gives exactly; the handshake
with the disk task (every read of the cache, the table and `rescuing` made with gui_in set; gui_in held across a read;
wt_fileop waits, also when its take_out came after a read began: nothing freed until wt_table_out; a rescue under way:
nothing read); the state word at wt_voice.h WTA_SHAPE leaves struct wt_heap alone, and the static assert
that guards it fires when the struct grows; the stack the header adds; no cave code run from bank 2.
THE OSCILLATOR (P_OSC; its settings through wt_voice.c wt_pad_osc, its points from osc_dsp.c osc_shape_points): for
Saw, Square at Width 5 / 25 / 50 / 95, Triangle, Sine, Noise, Saw + Sync 2.5x, Sine + FM 50 % at Ratio 2 and 3.5 the
header asks one pass, shows the Shape's name and a scope through every point of the reference - the ARM osc_shape_cycle
on the settings the engine's note start read before wt_pad_osc, x 32767 rounded - which pad_shape_points gives at 1..1000
points, and which is the shape itself (worked out on its own in float64); layer 0 and everything outside the box stock's;
Shape / Width / Sync / FM / FM Ratio change its sig and redraw, Sub / Detune / Decay do not; no layers; an out-of-range
Shape (6, 7, 100, 255, ...) is a Saw; Noise holds still (the block count, CYCCNT, SysTick moved: the same points); the
pad changed between the two readings of its rows: SHAPE_NONE; a Wave value left on an Oscillator pad draws no table
(nothing from the heap, wt_pad_table -1); an empty Oscillator pad (the other bar) and one with a sample show the same
box; a pad's own name; a store with P_OSC and P_WT draws the Oscillator and reads nothing of the Wavetable's (no cache,
no table, no wt_table_in: watched); P_OSC on a Multisample pad or in another mode is SHAPE_NONE and stock's draw byte
for byte; its stack and cost next to the Wavetable's. ONE RULE: the note the engine starts (the real chain, every row at
and past its edges, rows missing / twice / shuffled) is sample for sample the one its own lines started before
wt_pad_osc; wt_pad_osc on 600 random stores is those lines' answer and settings, and pad_shape_points draws exactly them.
NOT run: the glass (layer composition by the LTDC), the app task's own timing (the store is set when the test says).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import subprocess

import numpy as np
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_S0, UC_ARM_REG_SP)

from emu import BASE, RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK_IMG = "firmware/BLACKBOX-3.1.9.bin"
img, stock = open(IMG, "rb").read(), open(STOCK_IMG, "rb").read()
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def info(text):
    print("     " + text)


W, H = 320, 240
APP = 0x24020088
GUI_PTR = 0x24002E6C
VIEW = 0xC0100000                # the pad view (0x12000 bytes); the GUI object it belongs to at VIEW - 0x732d8
GUI = VIEW - 0x732D8
SB = 0xC0140000                  # the GUI holder's status bar
SURF_BUF, SURF, DC, MSG, REF, SCRATCH = 0xC0200000, 0xC0300000, 0xC0300100, 0xC0300200, 0xC0300300, 0xC0300400
ENGINE, NEW_HEAP = 0xC0600000, 0xC0800000
MASTER, J3 = 0xC0C00000, 0xC0A00000
AREA = J3 + 0x40                 # j3.h J3_WT
HEAP_TOP, PERM_LOW, HEAP_HEAD = 0x24000088, 0x2400008C, 0x24002E7C
TOP0 = 0xC4000000                # stock's heap, empty: it grows down from the top of SDRAM (FUN_08044470 puts it back there)
DMA2D = 0x52001000
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
PAD = (1, 2)
P_MODE, P_MULTISAM, P_WT, P_WT_POS, P_NAMES = 0x8B, 0xEA, 0x18B, 0x192, (0x185, 0x187, 0x18A)
STRINGS = {P_MODE: 0, P_WT: 3, P_WT_POS: 250, 0x193: 600, 0x163: 9, 0x165: 12, 0xDF: 0}   # Strings, 25 %, +60 %, 4 s, 12
P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO, P_DECAY, P_DETUNE = 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x163, 0x165
OSC_ROWS = {P_MODE: 0, P_OSC: 1, P_WIDTH: 50, P_SUB: 0, P_SYNC: 0, P_FM: 0, P_RATIO: 1, P_DECAY: 9, P_DETUNE: 0, 0xDF: 0}
OSC_SETS = (("Saw", {P_OSC: 1}), ("Square, Width 5", {P_OSC: 2, P_WIDTH: 5}), ("Square, Width 50", {P_OSC: 2, P_WIDTH: 50}),
            ("Square, Width 95", {P_OSC: 2, P_WIDTH: 95}), ("Triangle", {P_OSC: 3}), ("Sine", {P_OSC: 4}),
            ("Noise", {P_OSC: 5}), ("Saw, Sync 2.5x", {P_OSC: 1, P_SYNC: 16}),               # the Sync list: 16 = 2.5x
            ("Sine, FM 50 % x2", {P_OSC: 4, P_FM: 500, P_RATIO: 3}),                         # FM Ratio list: 3 = 2
            ("Sine, FM 50 % x3.5", {P_OSC: 4, P_FM: 500, P_RATIO: 5}),                       # ... 5 = 3.5
            ("Square, Width 25", {P_OSC: 2, P_WIDTH: 25}))
OSC_RENDERS = ("Saw", "Square, Width 25", "Triangle", "Sine", "Noise", "Saw, Sync 2.5x", "Sine, FM 50 % x2")
SHAPE_NAMES = ("--", "Saw", "Square", "Triangle", "Sine", "Noise")    # osc_dsp.c osc_shape_names
FM_RATIOS = (0.5, 1, 1.41421356, 2, 3, 3.5, 4, 5, 6, 7, 8)
VT_DRAW, STOCK_DRAW = 0x080F1288, 0x080AEAF9
BOX_NAME, BOX_WIDE = VIEW + 0xAD0, VIEW + 0xB70
VOICE_H = open("src/wavetable/wt_voice.h").read()
WTA = {m[0]: int(m[1], 16) for m in re.findall(r"#define (WTA_\w+)\s+0x([0-9a-f]+)u", VOICE_H)}
SHAPE_SIG = AREA + WTA["WTA_SHAPE"]
GUI_IN, RESCUING = AREA + WTA["WTA_HEAP"] + 1, AREA + WTA["WTA_HEAP"] + 4   # struct wt_heap: hold, gui_in, giving, gone_n, rescuing


class Rig:
    """The pad view of pad (1, 2) on the built image, opened on its POS page as the GUI opens it. clean=True: the stock
    baseline (the draw word put back first, and frame() runs no Wavetable code)."""

    def __init__(self, values=STRINGS, kind=0x4C, path=None, slot=None, clean=False, page=1):
        e = self.e = Emu(IMG, "out/cave.elf")
        self.clean = clean
        uc = e.uc
        for a, n in ((0x00000000, 0x10000), (0x20000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                     (0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x4000000),
                     (DMA2D, 0x1000)):
            uc.mem_map(a, n)
        if clean:
            e.w32(VT_DRAW, STOCK_DRAW)
        uc.mem_write(0x24000000, stock[0x080F1D80 - BASE:0x080F1D80 - BASE + 0xF8])   # .data: palette, font
        e.w32(0x24001FAC + 0xA8, DMA2D)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        self.heap, self.posts = NEW_HEAP, []
        e.stub(0x0804436C, lambda: uc.reg_write(UC_ARM_REG_R0, self.alloc(e.arg(0))))   # operator new: a bump heap
        # the critical section around a heap take, as built; its BASEPRI writes and `cpsie i` against stand-ins
        for a in (0x08087FDE, 0x0808800E, 0x08088030, 0x08088048):
            assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)   # msr basepri, r3
            e.stubs[a] = (lambda a=a: uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1))
        for a in (0x08087FEA, 0x0808801A, 0x0808803C):
            assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)       # cpsie i
            e.stubs[a] = (lambda a=a: uc.reg_write(UC_ARM_REG_PC, (a + 2) | 1))
        # backup SRAM -> master.c's block -> CYBERBOX's (j3.c), zeroed as j3_alloc leaves it; stock's heap, empty
        e.w32(0x38800F70, MASTER)
        e.w32(0x38800F74, MASTER ^ 0x5052534D)
        e.w32(MASTER + 0x56800 + 0x3E104, J3)
        uc.mem_write(J3, bytes(0x800))
        e.w32(HEAP_TOP, TOP0)
        e.w32(PERM_LOW, TOP0 - 0x600000)
        e.w32(HEAP_HEAD, 0)
        e.meter_up()
        e.call(0x0808C158, 0, count=50_000_000)                     # the parameter registry, JOEBOX's rows inside
        row, col = PAD
        self.cell = self.make_cell(row, col, kind, values, path, slot)
        e.stub(0x0809A96C, lambda: uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100)))   # the pad: stopped
        e.stub(0x080AED14, lambda: self.posts.append((e.arg(0) & 0xFFFFFFFF, bytes(uc.mem_read(e.arg(1), 24)))))
        # the view: stock's constructor, then what the GUI does on app message 0xcd (screen 0x18 + page)
        uc.mem_write(VIEW, bytes(0x12000))
        e.call(0x080B8C0C, VIEW, count=20_000_000)
        uc.mem_write(REF, struct.pack("<IHH", TAG_REF, row << 4 | col, 0))
        e.call(0x080B87B4, VIEW, REF, page, count=20_000_000)
        self.msg(0x66)
        self.tick()
        e.w32(GUI_PTR, GUI)
        # the GUI holder's status bar, one tick of it
        st = self.alloc(0x30)
        e.call(0x08093E30, st)
        for pid, v in ((0xC0, 0), (0x86, 16)):
            e.call(0x08093EF6, st, pid, v)
        e.stub(0x08097CE8, value=st)
        e.stub(0x08097860, lambda: uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100)))
        e.stub(0x0809B798, value=0)
        uc.mem_write(SB, bytes(0x400))
        e.call(0x080AB614, SB, count=5_000_000)
        uc.mem_write(APP + 0x8CB8, b"\1")
        uc.mem_write(APP + 0x8CA4, bytes([0x18 + page]))                       # the pad view, this page
        uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, row << 4 | col))
        uc.mem_write(APP + 0x18, struct.pack("<IH", TAG_REF, 0))
        e.w32(0x2400A9C0 + 0x9A74, ENGINE)
        uc.mem_write(APP + 0xE988, struct.pack("<q", 23 << 20))
        e.call(0x080AB78C, SB, 0, count=5_000_000)
        # the rebuild's own first frame (2.9, page2.c p2_frame, from wt_poll): stock's four-tab bar comes back, on the clean
        # rig too (no Wavetable code in it); it asks for the view, which the rebuild has already asked for on the unit
        e.call("p2_frame", J3, count=5_000_000)
        self.tabs = self.tick(), self.tick()

    # ---- the app's data, built by stock ----
    def alloc(self, n):
        n = max((n + 7) & ~7, 8)
        a, self.heap = self.heap, self.heap + n
        self.e.uc.mem_write(a, bytes(n))
        return a

    def make_cell(self, row, col, kind, values, path, slot):
        e = self.e
        cell = APP + 0x1840 + row * 0xF0 + col * 0x30
        e.uc.mem_write(cell, bytes(0x30))
        e.call(0x08093E30, cell)
        e.call(0x08046018, cell + 0x18)
        e.uc.mem_write(SCRATCH, bytes([kind]))
        e.call(0x08094A1C, cell, SCRATCH, count=20_000_000)
        for pid, v in values.items():
            e.call(0x08093ECC, cell, pid, v)
        if path:
            e.call(0x0804604A, cell + 0x18)
            e.uc.mem_write(e.r32(cell + 0x18) & 0xFFFFFFFF, path.encode() + b"\0")
        e.uc.mem_write(APP + 0x8A88 + row * 0x78 + col * 0x18, struct.pack("<ii", *(slot or (row * 4 + col, 0xFFFF))) + bytes(16))
        return cell

    def set(self, pid, v):
        self.e.call(0x08093ECC, self.cell, pid, v)

    def get(self, pid):
        self.e.call(0x08093E9C, self.cell, pid)
        v = self.e.uc.reg_read(UC_ARM_REG_R0)
        return v - (1 << 32) if v >> 31 else v

    # ---- the DMA2D at register level: CR START runs the transfer at once, sets TCIF, reads back done ----
    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]
        assert (value >> 16) & 7 == 3, "only register-to-memory fills are emulated"
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}[opf]
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    # ---- the GUI ----
    def msg(self, kind, a=0, b=0):
        """a view message {u16 kind, u16, u32 tag, u16 pad, u16, u16 a, u16, i16 b}"""
        row, col = PAD
        self.e.uc.mem_write(MSG, struct.pack("<HHIHHHHhH", kind, 0, TAG_MSG, row << 4 | col, 0, a, 0, b, 0) + bytes(12))
        self.e.call(0x080B91CC, VIEW, MSG, count=50_000_000)

    def tick(self):
        """the view's tick (vtable [0]), as the compose runs it: -> (full, partial) wanted"""
        e = self.e
        e.uc.mem_write(SCRATCH + 0x40, b"\0\0")
        vt = e.r32(VIEW) & 0xFFFFFFFF
        e.call(e.r32(vt) & 0xFFFFFFFF, VIEW, SCRATCH + 0x40, count=20_000_000)
        return tuple(e.uc.mem_read(SCRATCH + 0x40, 2))

    def frame(self):
        """one GUI frame's bookkeeping: theme.c's compose hook calls wt_poll (not on the clean rig), then the tick"""
        if not self.clean:
            self.e.call("wt_poll", count=400_000_000)
        return self.tick()

    def stock_draw(self, on):
        """the draw word put back to stock's (on) or ours, on this rig: the same state drawn both ways"""
        self.e.w32(VT_DRAW, STOCK_DRAW if on else sym["padview_draw"] | 1)

    def settle(self, n=52):
        """frames until the GUI has nothing left to draw (a table: its block, the scratch, then a part of a frame a GUI
        frame, 40 to 48 of them: test_wtdraw.py); the flags of each"""
        return [self.frame() for _ in range(n)]

    def draw(self, full, partial):
        e = self.e
        e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
        e.uc.mem_write(SURF_BUF, bytes(W * H))                       # each pass starts from a cleared surface
        e.uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        vt = e.r32(VIEW) & 0xFFFFFFFF
        e.call(e.r32(vt + 4) & 0xFFFFFFFF, VIEW, DC, count=100_000_000)
        e.call(e.r32((e.r32(SB) & 0xFFFFFFFF) + 4) & 0xFFFFFFFF, SB, DC, count=50_000_000)
        return bytes(e.uc.mem_read(SURF_BUF, W * H))

    def passes(self):
        return self.draw(1, 0), self.draw(0, 1)

    def knob(self, row, counts):
        """the value encoder (1) on list row `row`, as the hardware sends it, the posts up run for real (the list to the
        view, the view on up): the 0x6e the view posts, {pad, param, value}"""
        e = self.e
        fn = e.stubs.pop(0x080AED14)
        posts = []

        def hook(uc, a, s, _):
            if e.arg(0) & 0xFFFFFFFF == VIEW:
                posts.append(bytes(uc.mem_read(e.arg(1) & 0xFFFFFFFF, 24)))
        h = e.uc.hook_add(UC_HOOK_CODE, hook, begin=0x080AED14, end=0x080AED14)
        e.w32(VIEW + 0xD50 + 0x986C, row)
        self.msg(0x32, 1, counts)
        e.uc.hook_del(h)
        e.stubs[0x080AED14] = fn
        p = [p for p in posts if struct.unpack_from("<H", p)[0] == 0x6E][-1]
        return struct.unpack_from("<H", p, 8)[0], struct.unpack_from("<I", p, 12)[0], struct.unpack_from("<i", p, 16)[0]

    def app_set(self, pad, pid, value):
        """the app task's handling of the 0x6e: its set handler (chop_set at the patched bl -> FUN_0809fa50)"""
        self.e.uc.mem_write(SCRATCH + 0x100, struct.pack("<IHH", TAG_REF, pad, 0))
        self.e.call("chop_set", APP, SCRATCH + 0x100, pid, value, 0, count=50_000_000)

    def cache(self):
        """wt.h struct wt_cache: table[8] at +8, frames[8] at +16, base[8] at +56"""
        e = self.e
        return (list(struct.unpack("<8b", e.uc.mem_read(AREA + 8, 8))), list(e.uc.mem_read(AREA + 16, 8)),
                list(struct.unpack("<8I", e.uc.mem_read(AREA + 56, 32))))


def box(buf, x0=87, x1=320, y0=20, y1=58):
    """screen rows y0..y1-1 (0 = top), columns x0..x1-1"""
    return bytes(buf[y * W + x] for y in range(y0, y1) for x in range(x0, x1))


def changed(a, b):
    d = [i for i in range(W * H) if a[i] != b[i]]
    return d, (min(i % W for i in d), max(i % W for i in d), min(i // W for i in d), max(i // W for i in d)) if d else None


# ---- the references: the cycle from the engine's own table layout and morph; where the scope's line must pass ----
FRAMES, FRAME_LEN, TABLE_BYTES = 8, 10176, 162816      # wt.h
LVL_OFF, LVL_BITS, LVL_H = ([int(v) for v in re.search(rf"static const \w+ {k}\[WT_LEVELS\] = \{{([^}}]+)\}};",
                                                       open("src/wavetable/wt_dsp.c").read()).group(1).split(",")]
                            for k in ("lvl_off", "lvl_bits", "lvl_h"))


def cdiv(a, b):
    """C's division (toward zero)"""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def ref_cycle(rig, pm, n):
    """the cycle at Position pm in n points from the table the real chain drew for the pad's Wave: the level whose top
    harmonic is at most n / 2, between frames pm x 7 / 1000 and the next (wt_render's pos; its last pair at 1000)"""
    t, fr_, base = rig.cache()
    tab = struct.unpack(f"<{TABLE_BYTES // 2}h", rig.e.uc.mem_read(base[t.index(rig.get(P_WT) - 1)], TABLE_BYTES))
    k = next((k for k in range(len(LVL_H) - 1) if 2 * LVL_H[k] <= n), len(LVL_H) - 1)
    f, fr = divmod(pm * (FRAMES - 1), 1000)
    if f > FRAMES - 2:
        f, fr = FRAMES - 2, 1000
    ln, a0 = 1 << LVL_BITS[k], f * FRAME_LEN + LVL_OFF[k]
    a, b = tab[a0:a0 + ln], tab[a0 + FRAME_LEN:a0 + FRAME_LEN + ln]
    out = []
    for i in range(n):
        ph = i * (ln << 8) // n
        i0, i1, t = ph >> 8, ((ph >> 8) + 1) & (ln - 1), ph & 255
        va, vb = a[i0] + (((a[i1] - a[i0]) * t) >> 8), b[i0] + (((b[i1] - b[i0]) * t) >> 8)
        out.append(va + cdiv((vb - va) * fr, 1000))
    return out


def scope_misses(rig, part, box_at, ref=None):
    """the pad's cycle (ref_cycle; ref(n) for a pad that is not a Wavetable's) fitted into the scope as the header lays
    it out (the box's right part, 4 px in; each point at its column, fitted to the cycle's peak): (points whose pixel is
    not the line's colour 5, how many points), and whether bank 2's pad_shape_points gives the same n points. Every point
    but the last starts a segment of stock's line (FUN_0808ea7e), whose end pixel can be left to the next one, so the
    last is not held to it."""
    r = struct.unpack("<4i", rig.e.uc.mem_read(box_at + 4, 16))
    sw = max(48, min(130, r[2] - 111))
    x0, y0, n, h = r[0] + r[2] - 4 - sw + 1, r[1] + 4 + 2, sw - 2, r[3] - 8 - 4
    pts = ref(n) if ref else ref_cycle(rig, rig.get(P_WT_POS), n)
    rig.e.uc.mem_write(STACK, bytes(4))                 # pad_shape_points' fifth argument (info): 0
    rig.e.call("pad_shape_points", rig.cell, 0, SCRATCH + 0x1000, n, count=10_000_000)
    same = rig.e.uc.reg_read(UC_ARM_REG_R0) == 2 and list(struct.unpack(f"<{n}h", rig.e.uc.mem_read(SCRATCH + 0x1000, 2 * n))) == pts
    peak = max(abs(v) for v in pts)
    peak, half = 32767 if peak < 256 else peak, (h - 1) // 2
    miss = 0
    for i, p in enumerate(pts[:-1]):
        v = p * half
        x, y = x0 + i, y0 + half + (cdiv(v + peak // 2, peak) if v >= 0 else -cdiv(-v + peak // 2, peak))   # n columns, n points
        miss += part[(H - 1 - y) * W + x] != 5
    return miss, n, same


def watched(rig, fn):
    """fn() with every read of the table cache, of each drawn table's block and of wt_heap.rescuing watched: (reads of the
    cache and rescuing, reads of the tables, reads made while gui_in was 0)"""
    uc, seen = rig.e.uc, [0, 0, 0]

    def hook(kind):
        def f(uc_, access, addr, size, value, _):
            seen[kind] += 1
            seen[2] += uc_.mem_read(GUI_IN, 1)[0] != 1
        return f
    hs = [uc.hook_add(UC_HOOK_MEM_READ, hook(0), begin=AREA, end=AREA + 0x57),
          uc.hook_add(UC_HOOK_MEM_READ, hook(0), begin=RESCUING, end=RESCUING)]
    hs += [uc.hook_add(UC_HOOK_MEM_READ, hook(1), begin=b, end=b + TABLE_BYTES - 1) for b in rig.cache()[2] if b]
    uc.ctl_flush_tb()
    fn()
    for h in hs:
        uc.hook_del(h)
    uc.ctl_flush_tb()
    return seen


# ---- the Oscillator's references: its settings as the engine's note start read them before wt_pad_osc, its picture
# from the ARM osc_shape_cycle and, on its own, from the shapes' definition ----
def clip(v, hi):
    return 0 if v < 0 else hi if v > hi else v


def osc_params(rows):
    """an Oscillator pad's settings the way wt_voice.c's note start read them before wt_pad_osc (its own lines, CYBERBOX's
    first Oscillator): (the Shape, 0 = not one, and struct osc_params' first six bytes: Shape, Width, Sub %, Sync x 10,
    FM %, FM Ratio index)"""
    g = lambda pid: rows.get(pid, 0)
    if g(P_MODE) != 0 or g(P_MULTISAM) or not g(P_OSC):
        return 0, None
    sync = clip(g(P_SYNC), 71)
    return g(P_OSC), (clip(g(P_OSC), 255), clip(g(P_WIDTH), 95), (clip(g(P_SUB), 1000) + 5) // 10,
                      sync + 9 if sync else 0, (clip(g(P_FM), 1000) + 5) // 10, clip(g(P_RATIO), 10))


def osc_sig(p):
    """padshape.c's sig of an Oscillator: FNV-1a over its tag, Shape, Width, Sync, FM, FM Ratio"""
    s = 0x811C9DC5
    for x in (0x4F534321, p[0], p[1], p[3], p[4], p[5]):
        s = ((s ^ x) * 0x01000193) & 0xFFFFFFFF
    return s | 1


def osc_ref(e, p, n):
    """n points of the ARM build's osc_shape_cycle (bank 2) for p (detune and seed 0) x 32767, rounded half away from 0,
    clamped to +-32767. It gives n >= 2 points; point 0 is phase 0 whatever n, so n = 1 is the first of 2."""
    k = max(n, 2)
    e.uc.mem_write(SCRATCH + 0x3100, bytes(p) + bytes(6))
    e.call("osc_shape_cycle", SCRATCH + 0x3100, SCRATCH + 0x3200, k, count=20_000_000)
    assert e.uc.reg_read(UC_ARM_REG_R0) == k
    y = np.frombuffer(bytes(e.uc.mem_read(SCRATCH + 0x3200, 4 * k)), np.float32)[:n]
    v = (y * np.float32(32767)).astype(np.float64)
    return [int(x) for x in np.clip(np.sign(v) * np.floor(np.abs(v) + 0.5), -32767, 32767)]


def osc_ideal(p, n):
    """the picture from the shapes' definition alone (osc.h: the centre oscillator before band-limiting), float64:
    (points x 32767, which of them sit within 1e-4 cycle of a jump, where rounding may put one either side)"""
    shape = p[0] if 1 <= p[0] <= 5 else 1
    w, sync = min(max(p[1], 5), 95) / 100, 0 if p[3] < 10 else min(p[3], 80)
    R, ic, fr = sync / 10 if sync else 1.0, min(p[4], 100) * 5 / (2 * np.pi) / 100, FM_RATIOS[min(p[5], 10)]
    m = np.arange(n) / n
    psi = R * m + ic * np.sin(2 * np.pi * fr * m)
    u = psi - np.floor(psi)
    edge = np.minimum(u, 1 - u) < 1e-4
    if shape == 2:
        y, near = np.where(u < w, 1.0, -1.0), edge | (np.abs(u - w) < 1e-4)
    elif shape == 3:
        y, near = np.where(u < 0.25, 4 * u, np.where(u < 0.75, 2 - 4 * u, 4 * u - 4)), np.zeros(n, bool)
    elif shape == 4:
        y, near = np.sin(2 * np.pi * u), np.zeros(n, bool)
    elif shape == 5:                                   # xorshift32 from the fixed seed's start (osc_dsp.c mix(0 ^ ...))
        x = 0x2545F491
        x ^= x >> 16
        x = (x * 0x7FEB352D) & 0xFFFFFFFF
        x ^= x >> 15
        x = (x * 0x846CA68B) & 0xFFFFFFFF
        x ^= x >> 16
        ys = []
        for _ in range(n):
            x ^= (x << 13) & 0xFFFFFFFF
            x ^= x >> 17
            x ^= (x << 5) & 0xFFFFFFFF
            ys.append(float(np.float32(x - (1 << 32) if x >> 31 else x)) / 2147483648.0)
        y, near = np.array(ys), np.zeros(n, bool)
    else:
        y, near = 2 * u - 1, edge
    return y * 32767, near


def shape_call(e, store, layer, n, with_info=True):
    """bank 2's pad_shape_points(store, layer, pts or 0, n, info or 0): (its answer, the points, (name, pos, layers, sig))"""
    e.uc.mem_write(SCRATCH + 0x1000, b"\x5a" * (2 * max(n, 1)))
    e.uc.mem_write(SCRATCH + 0x3000, b"\xa5" * 16)
    e.w32(STACK, SCRATCH + 0x3000 if with_info else 0)          # the fifth argument
    e.call("pad_shape_points", store, layer, SCRATCH + 0x1000 if n else 0, n, count=10_000_000)
    got = e.uc.reg_read(UC_ARM_REG_R0)
    pts = list(struct.unpack(f"<{n}h", e.uc.mem_read(SCRATCH + 0x1000, 2 * n))) if n else []
    nm, pos, layers, sig = struct.unpack("<IiiI", e.uc.mem_read(SCRATCH + 0x3000, 16))
    return got, pts, ((e.cstr(nm) if B2LO <= nm < B2HI else None), pos, layers, sig) if with_info else None


def text_calls(rig, fn):
    """fn() with every call of stock's 12 x 16 text (FUN_0808ee54) recorded: (the text, its rect)"""
    seen = []
    h = rig.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: seen.append((rig.e.cstr(rig.e.arg(0) & 0xFFFFFFFF),
                          struct.unpack("<4i", uc.mem_read(rig.e.arg(1) & 0xFFFFFFFF, 16)))), begin=0x0808EE54, end=0x0808EE54)
    rig.e.uc.ctl_flush_tb()
    out = fn()
    rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return out, seen


def code_hits(rig, names, fn):
    """fn() with the entry of each function in names counted"""
    hits = {nm: 0 for nm in names}
    hs = [rig.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _, nm=nm: hits.__setitem__(nm, hits[nm] + 1),
                            begin=sym[nm] & ~1, end=sym[nm] & ~1) for nm in names]
    rig.e.uc.ctl_flush_tb()
    fn()
    for h in hs:
        rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return hits


# ---- the image ----
sym = Emu(IMG, "out/cave.elf").sym
B2LO, B2HI, CAVE_LO, CAVE_HI = 0x08100000, 0x081E0000, 0x080F1E78, 0x08100000
check("the pad view's draw (vtable word 0x080f1288): stock's FUN_080aeaf8 in the stock image, padview_draw (bank 1) here",
      struct.unpack_from("<I", stock, VT_DRAW - BASE)[0] == STOCK_DRAW
      and struct.unpack_from("<I", img, VT_DRAW - BASE)[0] == sym["padview_draw"] | 1 and CAVE_LO <= sym["padview_draw"] < CAVE_HI)
check("wts_header_draw, wts_poll, pad_shape_points, wt_table_in / out, j3_block_b2 link in bank 2",
      all(B2LO <= sym[s] < B2HI for s in ("wts_header_draw", "wts_poll", "pad_shape_points", "wt_table_in", "wt_table_out",
                                          "j3_block_b2", "wt_gui_step")))

# ---- 1. a Wavetable pad (Strings at 25 %): the GUI draws its table, the header asks for one pass ----
r = Rig()
cl = Rig(clean=True)
check(f"a rebuild's first frame puts stock's four tabs back and asks for the view, once ({r.tabs})", r.tabs == ((1, 1), (0, 0))
      and cl.tabs == r.tabs, (r.tabs, cl.tabs))
flags = r.settle()
t, fr, base = r.cache()
check("the real chain draws the pad's table: wt_poll -> wt_gui_step takes a block from stock's heap and draws a part of "
      "a frame a GUI frame, Strings (table 2) whole within 52 frames", t[0] == 2 and fr[0] == 8 and TOP0 - 0x30000 < base[0] < TOP0,
      (t, fr, [hex(b) for b in base]))
check(f"the header asks a partial pass on the first frame (the placeholder), again when the table is whole, and none "
      f"otherwise ({flags})", flags[0] == (0, 1) and flags.count((0, 1)) == 2 and set(flags) <= {(0, 0), (0, 1)}
      and all(f == (0, 0) for f in flags[-2:]), flags)
idle = r.settle(20)
check("then 20 frames with nothing changed ask for nothing", all(f == (0, 0) for f in idle), idle)
check("gui_in is 0 after every frame (the poll's reads released)", r.e.r8(GUI_IN) == 0)
full25, part25 = r.passes()
check("gui_in is 0 after both passes (the draw's read released)", r.e.r8(GUI_IN) == 0)
r.stock_draw(True)
sfull, spart = r.passes()
r.stock_draw(False)
check("layer 0 (the full pass) byte-identical to stock's draw of the same state on a Wavetable pad: nothing drawn "
      "there", full25 == sfull)
d, ext = changed(part25, spart)
check(f"layer 1 (the partial pass) differs from stock's only inside the header box (87, 20, 185 x 38): {len(d)} px in "
      f"columns {ext[0]}..{ext[1]}, rows {ext[2]}..{ext[3]}" if ext else "layer 1 differs", ext and ext[0] >= 87
      and ext[1] <= 271 and ext[2] >= 20 and ext[3] <= 57, ext)
check("stock's own partial pass draws nothing in that box (what we put there covers nothing of stock's layer 1)",
      not any(box(spart, 87, 272)))
px = box(part25, 87, 272)
check("the box: the body in stock's button colour (1), the wave name in the label's (3), the scope (background 2, the "
      "cycle 5 over 26)", {1, 2, 3, 5, 26} <= set(px) and set(px) <= {1, 2, 3, 5, 25, 26} and px.count(5) > 60
      and px.count(26) > 60, sorted(set(px)))
info(f"Strings 25 %: {px.count(5)} px of line, {px.count(26)} px of fill")
miss, n, same = scope_misses(r, part25, BOX_NAME)
check(f"the scope's line passes through every one of the {n} points of the engine's cycle at 25 % (the table the chain "
      "drew, its level layout from wt_dsp.c, wt_render's morph), and pad_shape_points gives exactly those points",
      not miss and same, (miss, same))
seen = watched(r, lambda: (r.frame(), r.passes(), r.e.call("wts_poll", AREA, count=5_000_000)))
check(f"a frame (the poll), both passes and a poll: every read of the cache ({seen[0]}), of the table ({seen[1]}) and of "
      "`rescuing` made with gui_in set (wt_table_in first, wt_table_out after the points)",
      seen[0] > 0 and seen[1] > 100 and not seen[2], seen)

# ---- 2. the Position knob to 75 %, the way the unit gets there ----
pad, pid, val = 0, 0, 0
for _ in range(5):
    pad, pid, val = r.knob(1, 4000)
check("the Position row's encoder, turned, posts 0x6e {0x192, 750}", (pid, val) == (P_WT_POS, 750), (hex(pid), val))
f = r.frame()
check(f"before the app applies it, the row's text asks its partial pass {f} and the store still reads 250",
      f == (0, 1) and r.get(P_WT_POS) == 250)
r.app_set(pad, pid, val)
check("the app's set handler (chop_set -> FUN_0809fa50) stores 750", r.get(P_WT_POS) == 750)
f = r.settle(3)
check(f"the next frame the poll sees the new Position and asks one partial pass, then nothing ({f})",
      f == [(0, 1), (0, 0), (0, 0)])
full75, part75 = r.passes()
check("layer 0 unchanged", full75 == full25)
nd = sum(a != b for a, b in zip(box(part25, 87, 272), box(part75, 87, 272)))
check(f"the scope follows: {nd} px of the box differ between 25 % and 75 %; the rest of the header does not change (the "
      "Position row's own text below it does)", nd > 50 and box(part25, 0, 87, 0, 58) == box(part75, 0, 87, 0, 58)
      and box(part25, 272, 320, 0, 58) == box(part75, 272, 320, 0, 58) and box(part25, 87, 272, 0, 20) == box(part75, 87, 272, 0, 20))
miss, n, same = scope_misses(r, part75, BOX_NAME)
check("...through every point of the engine's cycle at 75 %", not miss and same, (miss, same))

# ---- 3. Wave -> Dream: its table is drawn by the real chain, a placeholder in the header until it is whole ----
def wave_to(rig, want):
    for _ in range(60):
        pad, pid, val = rig.knob(0, 400 if want > rig.get(P_WT) else -400)
        if val == want:
            break
    rig.app_set(pad, pid, val)
    return pid, val


check("the Wave row turned to Dream posts 0x6e {0x18b, 20}; the app stores it", wave_to(r, 20) == (P_WT, 20) and r.get(P_WT) == 20)
f = r.frame()
fullw, partw = r.passes()
scope = box(partw, 194, 268, 24, 54)
check(f"Strings -> Dream: a pass is asked {f}; the table is not drawn yet, so the scope shows its axis only (no 5 / 26) "
      "and the name is the new one", f[1] == 1 and 5 not in scope and 26 not in scope and 25 in scope
      and box(partw, 87, 190) != box(part75, 87, 190))
fl = []
seen = watched(r, lambda: fl.extend(r.settle()))
check(f"while the GUI draws Dream: every read of the cache ({seen[0]}) and of `rescuing` by the chain and the poll made "
      "with gui_in set", seen[0] > 0 and not seen[2], seen)
t, fr, _ = r.cache()
check(f"the GUI draws Dream a part of a frame a GUI frame; one pass when it is whole, none after ({fl})",
      19 in t and fr[t.index(19)] == 8 and fl.count((0, 1)) == 1 and fl[-1] == (0, 0), (t, fr, fl))
fulld, partd = r.passes()
check("Dream at 75 %: the scope drawn", box(partd, 194, 268, 24, 54).count(5) > 60)
miss, n, same = scope_misses(r, partd, BOX_NAME)
check("...through every point of Dream's cycle at 75 %", not miss and same, (miss, same))
check("Wave -> Analog", wave_to(r, 1) == (P_WT, 1))
r.settle()
fulla, parta = r.passes()
miss, n, same = scope_misses(r, parta, BOX_NAME)
check("...and of Analog's", not miss and same, (miss, same))

# ---- 4. the press (+0x96), the other bar, a pad's own name ----
r.e.uc.mem_write(BOX_NAME + 0x96, b"\1")
f = r.frame()
pp = r.passes()[1]
check(f"a press on the header (+0x96): a pass is asked {f}, and our box takes +0x8d's colour as stock's layer-0 box "
      "does (palette 5)", f == (0, 1) and box(pp, 87, 272).count(5) > 1000)
r.e.uc.mem_write(BOX_NAME + 0x96, b"\0")
check("released: a pass is asked", r.frame() == (0, 1))
r.set(P_WT, 3)
r.set(P_WT_POS, 250)
r.settle()
check("back to Strings 25 %: the same header box as before (its table drawn again, into the block Analog's leaves)",
      box(r.passes()[1], 87, 272) == box(part25, 87, 272))

ROW, COL = PAD
SLOT = APP + 0x8A88 + ROW * 0x78 + COL * 0x18
r.e.uc.mem_write(SLOT, struct.pack("<ii", 0xFFFF, 0xFFFF))
r.msg(0x66)                                         # the refresh picks the bar from the slot record
f = r.frame()
fb, pb = r.passes()
r.stock_draw(True)
dw, extw = changed(pb, r.passes()[1])
r.stock_draw(False)
check(f"the other header bar (+0x3ac, the pad's slot record 0xffff, after the refresh 0x66 {f}): the wide box (87, 20, "
      f"233 x 38) drawn, the scope 122 px wide ({extw})", r.e.r8(VIEW + 0x34 + 0x30) == 1 and r.e.r8(VIEW + 0x3AC + 0x30) == 0
      and f[1] == 1 and extw and extw[0] >= 87 and extw[1] <= 319 and extw[2] >= 20 and extw[3] <= 57
      and box(pb, 194, 316, 24, 54).count(5) > 100, extw)
miss, n, same = scope_misses(r, pb, BOX_WIDE)
check(f"...its line through every one of the {n} points of the cycle", n == 120 and not miss and same, (miss, n, same))
r.e.uc.mem_write(SLOT, struct.pack("<ii", ROW * 4 + COL, 0xFFFF))
r.msg(0x66)
r.settle(2)

for text in (b"Pad Lead", b"Pad Lead 123"):
    for pid_, word in zip(P_NAMES, struct.unpack("<3I", text.ljust(12, b"\0"))):
        r.set(pid_, word)
    r.msg(0x66)                                     # rename.c sends it after a rename
    f = r.frame()
    fn_, pn_ = r.passes()
    r.stock_draw(True)
    dl, extl = changed(pn_, r.passes()[1])
    r.stock_draw(False)
    lbl = r.e.cstr(BOX_NAME + 0x34 + 0x31)
    check(f"a pad with its own name ({lbl!r}, stock's label as pn_header sets it): the header shows it, not the wave's; "
          f"the scope as before; nothing outside the box ({extl})", lbl == text.decode() and f[1] == 1
          and box(pn_, 87, 190) != box(part25, 87, 190) and box(pn_, 194, 272) == box(part25, 194, 272)
          and extl and extl[0] >= 87 and extl[1] <= 271 and extl[2] >= 20 and extl[3] <= 57, extl)
    if text == b"Pad Lead":
        named_pass = (fn_, pn_)
for pid_ in P_NAMES:
    r.set(pid_, 0)
r.msg(0x66)
r.settle(2)
check("the name taken off: the wave's name again, the same header box as before", box(r.passes()[1], 87, 272) == box(part25, 87, 272))

# ---- 5. pads without a shape: pixel for pixel stock, and nothing asked ----
for label, kw in (("a sample pad", dict(kind=3, path="Kick 01.wav", values={P_MODE: 0})),
                  ("an empty plain pad", dict(values={P_MODE: 0, 0xDF: 0})),
                  ("a sample pad with a Wave value but MultiSam on", dict(kind=3, path="Kick 01.wav",
                                                                           values={P_MODE: 0, P_WT: 3, P_MULTISAM: 1})),
                  ("a pad in another mode (Clip) with a Wave value", dict(values={P_MODE: 1, P_WT: 3})),
                  ("a sample pad with a Shape value (Oscillator) but MultiSam on",
                   dict(kind=3, path="Kick 01.wav", values={**OSC_ROWS, P_OSC: 2, P_MULTISAM: 1})),
                  ("a pad in another mode (Clip) with a Shape value", dict(values={**OSC_ROWS, P_MODE: 1, P_OSC: 2})),
                  ("an empty pad in another mode (Slicer) with a Shape and a Wave value",
                   dict(values={**OSC_ROWS, P_MODE: 2, P_OSC: 3, P_WT: 3})),
                  ("a sample pad on the other bar", dict(kind=3, path="Kick 01.wav", values={P_MODE: 0}, slot=(0xFFFF, 0xFFFF)))):
    rs, cs = Rig(**kw), Rig(clean=True, **kw)
    view0 = bytes(rs.e.uc.mem_read(VIEW, 0x12000))
    fs = rs.settle(3)
    check(f"{label}: the poll asks nothing ({fs}), its word stays 0, and it leaves the view's bytes alone; "
          "pad_shape_points says SHAPE_NONE", fs == [(0, 0)] * 3 and rs.e.r32(SHAPE_SIG) == 0
          and bytes(rs.e.uc.mem_read(VIEW, 0x12000)) == view0 and shape_call(rs.e, rs.cell, 0, 8)[0] == 0)
    a, b = rs.passes(), cs.passes()
    check(f"{label}: both passes byte-identical to the clean stock rig's", a == b,
          [changed(x, y)[1] for x, y in zip(a, b)])
    if label == "a sample pad":
        sample_pair = (a, b)

r.set(P_WT, 0)
f = r.settle(3)
check(f"a Wavetable pad made plain (Wave 0): one pass (our box goes from layer 1), then nothing ({f})",
      f == [(0, 1), (0, 0), (0, 0)] and r.e.r32(SHAPE_SIG) == 0)
a = r.passes()
r.stock_draw(True)
check("...and both passes are stock's draw of the same state", a == r.passes())
r.stock_draw(False)
r.set(P_WT, 3)
r.settle()

# ---- 6. another screen up; bank 2 not live; no CYBERBOX block ----
sig = r.e.r32(SHAPE_SIG)
r.e.uc.mem_write(APP + 0x8CA4, b"\x2c")
r.set(P_WT_POS, 900)
check("another screen up (app screen 0x2c): the poll touches nothing", r.frame() == (0, 0) and r.e.r32(SHAPE_SIG) == sig)
r.e.uc.mem_write(APP + 0x8CA4, b"\x19")
check("back on the pad view: the change is picked up", r.frame() == (0, 1))
r.set(P_WT_POS, 250)
r.settle(3)

nb = Rig()
nb.e.uc.mem_write(0x08100000, bytes(16))           # bank 2's header wiped: no payload (b2_live answers 0)
nb.e.meter_up()
fnb = nb.settle(3)
check(f"bank 2 not live: a Wavetable pad draws byte-identical to the clean stock rig, and no frame asks anything ({fnb})",
      nb.passes() == cl.passes() and fnb == [(0, 0)] * 3)
nj = Rig()
nj.e.w32(0x38800F74, 0)                             # master.c's check word wrong: no master block, no CYBERBOX block
nj.settle(3)
fj, pj = nj.passes()
check("no CYBERBOX block (bank 2's lookup finds none, the engine has no tables): the name and an empty scope, as for a "
      "table not drawn yet; layer 0 stock's", fj == cl.passes()[0] and 5 not in box(pj, 194, 268, 24, 54)
      and 25 in box(pj, 194, 268, 24, 54))

# ---- 7. the handshake with the disk task, from a screen's side (wt_table_in / wt_table_out) ----
MGR = 0x2401F508
steps = []
r.e.stub(0x08092F5C, lambda: (steps.append(1), r.e.w32(MGR + 0x120, r.e.r32(MGR + 0x120) + 1)))   # stock's step: pops one


def queue(cmd):
    wr = r.e.r32(MGR + 0x124)
    r.e.uc.mem_write(MGR + 0x20 + 16 * (wr & 15), struct.pack("<IBBH", 0, cmd, 0, 0))
    r.e.w32(MGR + 0x124, wr + 1)


r.e.w32(MGR + 0x120, 0)
r.e.w32(MGR + 0x124, 0)
t, fr, base = r.cache()
r.e.call("wt_table_in", AREA, 2)
got = r.e.uc.reg_read(UC_ARM_REG_R0)
queue(0x22)                                         # a project load: the tables go back to the heap first
for _ in range(3):
    r.e.call("file_step", MGR, count=50_000_000)
t2, fr2, base2 = r.cache()
check("a screen's read (wt_table_in: Strings' block, gui_in set) holds the disk task off: three passes of a project "
      "load free nothing, take nothing out, run nothing", got == base[t.index(2)] and r.e.r8(GUI_IN) == 1 and not steps
      and base2 == base and r.e.r32(HEAP_HEAD) != 0, (hex(got), steps, base2 == base))
r.e.call("wt_table_out", AREA)
r.e.w32(0x2400A58C, r.e.r32(0x2400A58C) + 5)
for _ in range(4):
    r.e.call("file_step", MGR, count=50_000_000)
    r.e.w32(0x2400A58C, r.e.r32(0x2400A58C) + 5)
check("released (wt_table_out): the blocks go back and the load runs on an empty heap", steps and r.e.r8(GUI_IN) == 0
      and r.e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0 and r.e.r32(HEAP_HEAD) == 0 and not any(r.cache()[2]), (steps, hex(r.e.r32(HEAP_TOP))))
r.e.call("file_step", MGR, count=50_000_000)       # the ring empty: the hold ends
f = r.frame()
fz, pz = r.passes()
check(f"after the load the header shows the placeholder (the table is gone) {f}", f == (0, 1)
      and 5 not in box(pz, 194, 268, 24, 54))
r.settle()
r.e.uc.mem_write(RESCUING, b"\1")
r.e.call("wt_table_in", AREA, 2)
check("a rescue under way (wt_heap.rescuing): wt_table_in reads nothing", r.e.uc.reg_read(UC_ARM_REG_R0) == 0)
r.e.call("wt_table_out", AREA)
r.e.uc.mem_write(RESCUING, b"\0")

# the window the two tasks leave (one core, time-sliced): the disk task tests gui_in (0) and is preempted; a screen's read
# comes in and finds the table; the disk task takes the blocks out of the cache. No later pass may free them while the
# read is in: wt_fileop's gui_in test comes before free_gone in every pass
GIVING, GONE = AREA + WTA["WTA_HEAP"] + 2, AREA + WTA["WTA_HEAP"] + 16    # struct wt_heap: ... giving, gone_n; gone[] at +16
t, fr, base = r.cache()
blk, n_steps, top = base[t.index(2)], len(steps), r.e.r32(HEAP_TOP)
queue(0x22)
r.e.call("wt_table_in", AREA, 2)
got = r.e.uc.reg_read(UC_ARM_REG_R0)
r.e.uc.mem_write(GUI_IN, b"\0")                    # (the disk task's pass, as if its gui_in test came before the read's)
r.e.call("file_step", MGR, count=50_000_000)
r.e.uc.mem_write(GUI_IN, b"\1")                    # the read, still in
out_now = not any(r.cache()[2]) and r.e.r8(GIVING) == 1 and blk in struct.unpack("<9I", r.e.uc.mem_read(GONE, 36))
for _ in range(4):
    r.e.w32(0x2400A58C, r.e.r32(0x2400A58C) + 5)
    r.e.call("file_step", MGR, count=50_000_000)
check("a read that came in between the disk task's gui_in test and its take_out: the blocks leave the cache, and four "
      "more passes (the audio blocks long past) free nothing and run nothing while the read is in", got == blk and out_now
      and r.e.r32(HEAP_TOP) == top and r.e.r8(GIVING) == 1 and len(steps) == n_steps
      and blk in struct.unpack("<9I", r.e.uc.mem_read(GONE, 36)), (hex(got), out_now, hex(r.e.r32(HEAP_TOP)), len(steps)))
r.e.call("wt_table_out", AREA)
for _ in range(3):
    r.e.w32(0x2400A58C, r.e.r32(0x2400A58C) + 5)
    r.e.call("file_step", MGR, count=50_000_000)
check("...wt_table_out: the next pass frees them and the load runs", r.e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0
      and r.e.r8(GIVING) == 0 and len(steps) > n_steps, (hex(r.e.r32(HEAP_TOP)), len(steps)))
r.e.call("file_step", MGR, count=50_000_000)       # the ring empty: the hold ends
r.settle()

# ---- 8. the state word: where it is, and the assert that keeps struct wt_heap out of it ----
gone = bytes(r.e.uc.mem_read(AREA + WTA["WTA_HEAP"], WTA["WTA_SHAPE"] - WTA["WTA_HEAP"]))
r.set(P_WT_POS, 600)
r.frame()
check(f"the poll's word is at wt_voice.h WTA_SHAPE (area + {WTA['WTA_SHAPE']:#x}): it changes, struct wt_heap's bytes "
      "before it do not", r.e.r32(SHAPE_SIG) != sig and bytes(r.e.uc.mem_read(AREA + WTA["WTA_HEAP"],
                                                                                WTA["WTA_SHAPE"] - WTA["WTA_HEAP"])) == gone)
CFLAGS = ["-mcpu=cortex-m7", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-d16", "-Os", "-ffreestanding", "-nostdlib",
          "-fno-builtin", "-Wall", "-Wextra", "-Werror", "-fsyntax-only", "-Isrc"]
src = open("src/wavetable/wt_voice.c").read()
grown = src.replace("    void *gone[WT_SLOTS + 1];\n", "    void *gone[WT_SLOTS + 1];\n    uint32_t more[2];\n", 1)
os.makedirs("out", exist_ok=True)
for name, text in (("as built", src), ("struct wt_heap 8 bytes longer", grown)):
    open("out/wt_voice_assert.c", "w").write(text)
    res = subprocess.run(["arm-none-eabi-gcc", *CFLAGS, "out/wt_voice_assert.c"], capture_output=True, text=True)
    if name == "as built":
        check("wt_voice.c compiles as built", res.returncode == 0, res.stderr[-300:])
    else:
        check("...and with struct wt_heap 8 bytes longer the build fails on its static assert (the handshake would run "
              "into the header's state)", grown != src and res.returncode != 0 and "header's state" in res.stderr,
              res.stderr[-300:])

# ---- 9. the stack the header adds, and no cave code run from bank 2 ----
def depth(rig, full, partial):
    lo = STACK - 0x4000
    rig.e.uc.mem_write(lo, b"\xa5" * 0x4000)
    rig.draw(full, partial)
    m = bytes(rig.e.uc.mem_read(lo, 0x4000))
    return 0x4000 - next(i for i, b in enumerate(m) if b != 0xA5)


rs, cs = Rig(kind=3, path="Kick 01.wav", values={P_MODE: 0}), Rig(kind=3, path="Kick 01.wav", values={P_MODE: 0}, clean=True)
ds, dc_ = depth(rs, 0, 1), depth(cs, 0, 1)
dw_, dwc = depth(r, 0, 1), depth(cl, 0, 1)
info(f"stack of a partial pass (the view's draw and the status bar's): sample pad {ds} B (stock {dc_}), Wavetable pad "
     f"{dw_} B (stock {dwc})")
check("a sample pad's partial pass: stock's depth + padview_draw's 16 B at most", ds - dc_ <= 16, (ds, dc_))
check("a Wavetable pad's: under 1.5 KB more than stock's", dw_ - dwc < 1536, (dw_, dwc))
def count(rig, fn):
    n = [0]
    h = rig.e.uc.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1))
    rig.e.uc.ctl_flush_tb()
    fn()
    rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return n[0]


r.settle(3)
c_poll = count(r, lambda: r.e.call("wts_poll", AREA, count=5_000_000))
c_ours = count(r, lambda: r.draw(0, 1))
r.stock_draw(True)
c_stock = count(r, lambda: r.draw(0, 1))
r.stock_draw(False)
info(f"instructions: wts_poll with nothing changed {c_poll}; a partial pass {c_ours} against stock's draw {c_stock} "
     f"(+{c_ours - c_stock})")
check("the poll costs under 5,000 instructions a frame, the header's partial pass under 60,000 more than stock's",
      c_poll < 5000 and c_ours - c_stock < 60000, (c_poll, c_ours - c_stock))
ran = {}
h = r.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: ran.__setitem__(a, 1), begin=0x08000000, end=0x081FFFFF)
r.e.uc.ctl_flush_tb()
r.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
r.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
r.e.call("wts_header_draw", VIEW, DC, count=50_000_000)
r.set(P_WT_POS, 900)
r.e.call("wts_poll", AREA, count=5_000_000)
r.e.uc.hook_del(h)
r.e.uc.ctl_flush_tb()
dead = ((0x08095328, 0x08095328 + 0x5E8), (0x08096754, 0x08096754 + 0x380))
# The one exception: stock's own text / outline / line draws, which the image sends through pixels_thunk.S (patches/
# pixels.py: bl sites in stock's code, so bank 2 holds no cave address) - their hooks, the dispatcher and b2_live; and
# stock's rect fill's, the same way (dfill: bl @0x0808f95e, patches/padcolour.py, rename_thunk.S's HOOK).
_cave = sorted((v & ~1, k) for k, v in sym.items() if CAVE_LO <= v < CAVE_HI and not k.startswith("$"))
DRAW_REDIRECT = {"px_rect", "px_line", "px_text", "dfill", "rn_hook", "b2_live", "b2_checked"}


def cave_run(ran):
    out = set()
    for a in ran:
        if any(lo <= a < hi for lo, hi in dead):
            out.add(hex(a))
        elif CAVE_LO <= a < CAVE_HI:
            name = max((x for x in _cave if x[0] <= a), default=(0, hex(a)))[1]
            if name not in DRAW_REDIRECT:
                out.add(name)
    return sorted(out)


check("wts_header_draw and wts_poll run no cave (or DEAD1 / DEAD2) instruction but stock's draws' redirect "
      "(pixels_thunk.S, dfill): bank 2 and stock only", ran and not cave_run(ran), cave_run(ran))


# ---- 10. an OSCILLATOR pad: the header shows its Shape's name and its cycle (padshape.c, the settings from wt_voice.c
# wt_pad_osc, the points from osc_dsp.c osc_shape_points) ----
def osc_rows(rig, rows):
    for pid, v in {**OSC_ROWS, **rows}.items():
        rig.set(pid, v)


ro = Rig(values=OSC_ROWS, kind=3, path="Kick 01.wav")      # an Oscillator pad with a sample on it: bar + 0x34
co = Rig(values=OSC_ROWS, kind=3, path="Kick 01.wav", clean=True)
fo = ro.settle(4)
check(f"an Oscillator pad (Saw): the poll asks one partial pass on the first frame, then nothing ({fo}); the GUI takes no "
      "block from the heap for it (no table)", fo == [(0, 1)] + [(0, 0)] * 3 and not any(ro.cache()[2])
      and ro.e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0, (fo, ro.cache()))
osc_rows(ro, {P_OSC: 5})                                    # (Noise first: every setting below then changes the picture)
ro.settle(2)
osc_pass, bad_pts, bad_ideal, worst = {}, [], [], 0
for label, rows in OSC_SETS:
    osc_rows(ro, rows)
    sig0 = ro.e.r32(SHAPE_SIG)
    f = ro.settle(2)
    shape, p = osc_params({**OSC_ROWS, **rows})
    (full_o, part_o), texts = text_calls(ro, ro.passes)
    ro.stock_draw(True)
    sfull_o, spart_o = ro.passes()
    ro.stock_draw(False)
    osc_pass[label] = (full_o, part_o)
    d_o, ext_o = changed(part_o, spart_o)
    r_box = struct.unpack("<4i", ro.e.uc.mem_read(BOX_NAME + 4, 16))
    got, _, inf = shape_call(ro.e, ro.cell, 0, 0)
    name = SHAPE_NAMES[p[0]]
    miss, n, same = scope_misses(ro, part_o, BOX_NAME, ref=lambda k: osc_ref(ro.e, p, k))
    px = box(part_o, 87, 272)
    check(f"Oscillator {label}: one pass asked ({f}); layer 0 stock's; layer 1 differs from stock's only inside the box "
          f"({ext_o}); the header shows {name!r} (stock's 12 x 16 text at the box's left) and its scope passes through "
          f"every one of the {n} points of the reference (the ARM osc_shape_cycle x 32767), which pad_shape_points gives "
          f"exactly", f == [(0, 1), (0, 0)] and ro.e.r32(SHAPE_SIG) != sig0 and full_o == sfull_o and ext_o
          and ext_o[0] >= 87 and ext_o[1] <= 271 and ext_o[2] >= 20 and ext_o[3] <= 57
          and (name, r_box[0] + 6) in [(t, rc[0]) for t, rc in texts] and inf[0] == name and not miss and same
          and px.count(5) > 40 and set(px) <= {1, 2, 3, 5, 25, 26}, (f, ext_o, texts, inf, miss, same, sorted(set(px))))
    if label in OSC_RENDERS:                       # (for its picture: the page's rows refreshed to the settings too)
        ro.msg(0x66)
        ro.settle(2)
        osc_pass[label] = ro.passes()
    for k in (1, 2, 3, 46, 72, 74, 120, 122, 128, 264, 320, 1000):
        g, pts, inf = shape_call(ro.e, ro.cell, 0, k)
        ref = osc_ref(ro.e, p, k)
        if g != 2 or pts != ref or inf[1:] != (-1, 0, osc_sig(p)) or inf[0] != name:
            bad_pts.append((label, k, g, inf, sum(a != b for a, b in zip(pts, ref))))
        y, near = osc_ideal(p, k)
        off = np.abs(np.array(pts) - y)[~near]
        worst = max(worst, float(off.max()) if len(off) else 0.0)
        if len(off) and (off.max() > 2 or near.sum() > 4):
            bad_ideal.append((label, k, float(off.max()), int(near.sum())))
check("pad_shape_points on an Oscillator pad, every setting above at 1 / 2 / 3 / 46 / 72 / 74 / 120 / 122 / 128 / 264 / "
      "320 / 1000 points: the ARM osc_shape_cycle's cycle for the settings the engine's note start reads (x 32767, "
      "rounded, clamped), point for point; info: the Shape's name, no Position (-1), no layers, sig = FNV-1a over its tag, "
      "Shape, Width, Sync, FM, FM Ratio", not bad_pts, bad_pts[:6])
check(f"...and those points are the shapes themselves (worked out on their own in float64: Saw's ramp, the pulse at its "
      f"Width, the Triangle, the Sine, Sync at 2.5x, FM's bend at 2 and 3.5, the fixed noise): within {worst:.2f} of "
      "32767 x y everywhere but at a jump's own point", not bad_ideal and worst <= 2, bad_ideal[:6])

# the rows that change one cycle's shape redraw it; Sub, Detune and Decay are not in it and redraw nothing
osc_rows(ro, {P_OSC: 2, P_WIDTH: 30})
ro.settle(2)
moves = []
for label, pid, v in (("Shape", P_OSC, 3), ("Width", P_WIDTH, 70), ("Sync", P_SYNC, 30), ("FM", P_FM, 250),
                      ("FM Ratio", P_RATIO, 7), ("Sub", P_SUB, 800), ("Detune", P_DETUNE, 25), ("Decay", P_DECAY, 24)):
    sig0, isig0 = ro.e.r32(SHAPE_SIG), shape_call(ro.e, ro.cell, 0, 0)[2][3]
    ro.set(pid, v)
    f = ro.settle(2)
    moves.append((label, f, ro.e.r32(SHAPE_SIG) != sig0, shape_call(ro.e, ro.cell, 0, 0)[2][3] != isig0))
check(f"the header redraws for a turn of Shape, Width, Sync, FM and FM Ratio (its sig and the poll's word change, one "
      f"pass), and NOT for Sub, Detune or Decay (not in one cycle's shape: neither changes, no pass) {moves}",
      all(m[1] == [(0, 1), (0, 0)] and m[2] and m[3] for m in moves[:5])
      and all(m[1] == [(0, 0), (0, 0)] and not m[2] and not m[3] for m in moves[5:]), moves)
g1 = [shape_call(ro.e, ro.cell, layer, 8)[:2] for layer in (1, 2, 8, 9, -1)]
check("an Oscillator pad has no layers: layers 1, 2, 8, 9 and -1 answer SHAPE_WAIT and write no point",
      all(g == 1 and pts == [0x5A5A] * 8 for g, pts in g1), g1)
osc_rows(ro, {})
for k in (5, 6, 7, 100, 255, 256, -1, 0x7FFFFFFF):
    ro.set(P_OSC, k)
    g, pts, inf = shape_call(ro.e, ro.cell, 0, 64)
    shape, p = osc_params({**OSC_ROWS, P_OSC: k})
    bad = g != 2 or inf[0] != SHAPE_NAMES[p[0] if 1 <= p[0] <= 5 else 1] or pts != osc_ref(ro.e, p, 64)
    check(f"Shape row {k} (what the engine plays: {SHAPE_NAMES[p[0] if 1 <= p[0] <= 5 else 1]}): that name and that cycle",
          not bad, (g, inf))

# Noise holds still: drawn from a fixed seed, never from anything that moves (the audio block count, the cycle counter,
# SysTick, a count of calls): the same points every call, the fixed-seed reference's, and the poll asks for nothing
osc_rows(ro, {P_OSC: 5})
ro.settle(2)
_, p_noise = osc_params({**OSC_ROWS, P_OSC: 5})
ref_noise, still = osc_ref(ro.e, p_noise, 120), []
saved_ctr = {a: ro.e.r32(a) & 0xFFFFFFFF for a in (0x2400A58C, 0xE0001004, 0xE000E018)}
for k, (blocks, cyc, tick) in enumerate(((0, 0, 0), (1, 12345, 777), (0x1234567, 0x89ABCDEF, 0x00FFFFFF),
                                         (0xFFFFFFFF, 3, 1))):
    ro.e.w32(0x2400A58C, blocks)                   # the engine's audio block count (wt_voice.c AUDIO_BLOCKS)
    ro.e.w32(0xE0001004, cyc)                      # DWT CYCCNT
    ro.e.w32(0xE000E018, tick)                     # SysTick VAL
    g, pts, inf = shape_call(ro.e, ro.cell, 0, 120)
    g2, pts2, _ = shape_call(ro.e, ro.cell, 0, 120)
    still.append((g == 2 and g2 == 2, pts == ref_noise, pts2 == ref_noise, ro.settle(1) == [(0, 0)]))
for a, v in saved_ctr.items():
    ro.e.w32(a, v)
check(f"Noise holds still: with the audio block count, DWT CYCCNT and SysTick moved, every call gives the same points, "
      f"the fixed-seed reference's, and the poll asks no pass {still}", all(all(s) for s in still), still)

# the app task changing the pad between pad_shape_points' test and osc_points' own reading (its Shape set to 0 there):
# SHAPE_NONE, no point written, info untouched - never a picture of settings that are not the pad's
osc_rows(ro, {P_OSC: 3})
ro.settle(2)
ent = ro.e.r32(ro.cell + 4) & 0xFFFFFFFF
osc_ent = next(ent + 8 * i for i in range(ro.e.r32(ro.cell + 8) >> 16 & 0xFFFF)
               if struct.unpack("<H", ro.e.uc.mem_read(ent + 8 * i, 2))[0] == P_OSC)
h = ro.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: uc.mem_write(osc_ent + 4, bytes(4)), begin=sym["osc_points"] & ~1,
                     end=sym["osc_points"] & ~1)
ro.e.uc.ctl_flush_tb()
g_race, pts_race, inf_race = shape_call(ro.e, ro.cell, 0, 16)
ro.e.uc.hook_del(h)
ro.e.uc.ctl_flush_tb()
check(f"the pad changed between the two readings (its Shape 0 when osc_points reads it): SHAPE_NONE, no point and no "
      f"info written ({g_race}, {inf_race[1:3]})", g_race == 0 and pts_race == [0x5A5A] * 16
      and inf_race[1:3] == (-0x5A5A5A5B, -0x5A5A5A5B), (g_race, inf_race))
ro.set(P_OSC, 3)

# an Oscillator pad with a Wave value left on it (P_OSC wins over P_WT): no table drawn for it, nothing taken from the
# heap, wt_pad_table says -1 - the engine's rule (wt_voice.c), which the GUI's table step follows
ol = Rig(values={**OSC_ROWS, P_OSC: 2, P_WT: 3, P_WT_POS: 400})
fl = ol.settle(12)
ol.e.call("wt_pad_table", ol.cell)
check(f"an Oscillator pad with a Wave value left (Strings): no table drawn (cache {ol.cache()[0]}), nothing taken from "
      f"the heap, wt_pad_table -1; the header draws the Oscillator ({fl[0]})",
      not any(ol.cache()[2]) and ol.e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0 and ol.e.uc.reg_read(UC_ARM_REG_R0) == 0xFFFFFFFF
      and shape_call(ol.e, ol.cell, 0, 0)[2][0] == "Square" and fl[0] == (0, 1), (ol.cache(), fl))

# the empty Oscillator pad (no sample: stock's other bar, + 0x3ac) and one with a sample on that bar: the same box
oe = Rig(values={**OSC_ROWS, P_OSC: 3, P_SUB: 400}, slot=(0xFFFF, 0xFFFF))
os_ = Rig(values={**OSC_ROWS, P_OSC: 3, P_SUB: 400}, kind=3, path="Kick 01.wav", slot=(0xFFFF, 0xFFFF))
fe, fs_ = oe.settle(3), os_.settle(3)
(pe_full, pe_part), te = text_calls(oe, oe.passes)
ps_full, ps_part = os_.passes()
_, p_tri = osc_params({**OSC_ROWS, P_OSC: 3})
miss_e, n_e, same_e = scope_misses(oe, pe_part, BOX_WIDE, ref=lambda k: osc_ref(oe.e, p_tri, k))
oe.stock_draw(True)
de, exte = changed(pe_part, oe.passes()[1])
oe.stock_draw(False)
check(f"an EMPTY Oscillator pad (Triangle, no sample: the wide bar + 0x3ac): {fe[0]} then nothing; 'Triangle' and the "
      f"scope through every one of its {n_e} points; only the box differs from stock's ({exte}); a pad with a sample on "
      "that bar shows the same box", oe.e.r8(VIEW + 0x3AC + 0x30) == 0 and fe == [(0, 1), (0, 0), (0, 0)]
      and ("Triangle", 93) in [(t, rc[0]) for t, rc in te] and n_e == 120 and not miss_e and same_e and exte
      and exte[0] >= 87 and exte[1] <= 319 and exte[2] >= 20 and exte[3] <= 57
      and box(pe_part, 87, 320) == box(ps_part, 87, 320) and fs_ == fe, (fe, fs_, miss_e, same_e, exte))
osc_empty_pass = (pe_full, pe_part)

# a pad's own name: the header shows it (as on a Wavetable pad), the scope still the Oscillator's
for pid_, word in zip(P_NAMES, struct.unpack("<3I", b"Bass".ljust(12, b"\0"))):
    ro.set(pid_, word)
osc_rows(ro, {P_OSC: 1})
ro.msg(0x66)
ro.settle(2)
(fn_o, pn_o), tn = text_calls(ro, ro.passes)
miss_n, _, same_n = scope_misses(ro, pn_o, BOX_NAME, ref=lambda k: osc_ref(ro.e, osc_params({**OSC_ROWS, P_OSC: 1})[1], k))
check("an Oscillator pad with its own name ('Bass'): the header shows the name, not the Shape's; the scope the Saw",
      ("Bass", 93) in [(t, rc[0]) for t, rc in tn] and ("Saw", 93) not in [(t, rc[0]) for t, rc in tn] and not miss_n
      and same_n, (tn, miss_n))
for pid_ in P_NAMES:
    ro.set(pid_, 0)
ro.msg(0x66)
ro.settle(2)

# OSCILLATOR FIRST: Strings drawn and cached for the Wavetable pad, then its Shape set (P_WT still 3): the Oscillator is
# drawn, and nothing of the Wavetable's is read - not the cache, not the table, not `rescuing`; no wt_table_in
r.set(P_WT_POS, 250)
r.settle(3)
t, fr, base = r.cache()
check("(the Wavetable pad: Strings drawn and cached)", 2 in t and fr[t.index(2)] == 8 and base[t.index(2)], (t, fr))
r.set(P_OSC, 2)
r.set(P_WIDTH, 25)
fpri = r.frame()
seen = watched(r, lambda: (r.passes(), r.e.call("wts_poll", AREA, count=5_000_000),
                           shape_call(r.e, r.cell, 0, 72), shape_call(r.e, r.cell, 1, 72)))
hits = code_hits(r, ("wt_table_in", "wt_table_out", "j3_block_b2"),
                 lambda: (r.draw(0, 1), r.e.call("wts_poll", AREA, count=5_000_000), shape_call(r.e, r.cell, 0, 72)))
full = code_hits(r, ("wt_table_in", "wt_table_out", "j3_block_b2"), lambda: r.draw(1, 0))   # 1: page2.c's own look, last
(pf, pp), tp = text_calls(r, r.passes)
_, p_pri = osc_params({**OSC_ROWS, P_OSC: 2, P_WIDTH: 25})
miss_p, _, same_p = scope_misses(r, pp, BOX_NAME, ref=lambda k: osc_ref(r.e, p_pri, k))
check(f"a store with P_OSC (Square, Width 25) AND P_WT (Strings, its table cached) set: the header shows the Oscillator "
      f"({fpri}: 'Square', its cycle), and both passes, a poll and pad_shape_points read nothing of the Wavetable's - "
      f"the cache {seen[0]}, the table {seen[1]} reads; wt_table_in / wt_table_out / j3_block_b2 run {hits}, in a full pass {full} (page2.c p2_draw's)",
      fpri == (0, 1) and ("Square", 93) in [(t_, rc[0]) for t_, rc in tp] and not miss_p and same_p
      and seen == [0, 0, 0] and not any(hits.values()) and list(full.values()) == [0, 0, 1], (seen, hits, full, tp, miss_p, same_p))
r.set(P_OSC, 0)
r.set(P_WIDTH, 50)
f = r.settle(2)
check(f"...the Shape taken off (P_OSC 0): the Wavetable again, Strings at 25 % from its cached table, the box as before ({f})",
      f[0] == (0, 1) and box(r.passes()[1], 87, 272) == box(part25, 87, 272))

# the stack and the cost on an Oscillator pad, next to the Wavetable's
osc_rows(ro, {P_OSC: 4, P_FM: 500, P_RATIO: 3, P_SYNC: 16})
ro.settle(2)
do_, doc = depth(ro, 0, 1), depth(co, 0, 1)
info(f"stack of a partial pass: Oscillator pad {do_} B (stock {doc}); Wavetable pad {dw_} B (stock {dwc})")
check("an Oscillator pad's partial pass: under 1.5 KB more than stock's, and no deeper than a Wavetable pad's + 64 B",
      do_ - doc < 1536 and do_ <= dw_ + 64, (do_, doc, dw_))
co_poll = count(ro, lambda: ro.e.call("wts_poll", AREA, count=5_000_000))
co_ours = count(ro, lambda: ro.draw(0, 1))
ro.stock_draw(True)
co_stock = count(ro, lambda: ro.draw(0, 1))
ro.stock_draw(False)
info(f"instructions: wts_poll with nothing changed, Oscillator pad {co_poll} (Wavetable pad {c_poll}); a partial pass "
     f"{co_ours} against stock's {co_stock} (+{co_ours - co_stock}; Wavetable +{c_ours - c_stock})")
check("an Oscillator pad: the poll under 5,000 instructions a frame, the header's partial pass under 60,000 more than "
      "stock's", co_poll < 5000 and co_ours - co_stock < 60000, (co_poll, co_ours - co_stock))
ran = {}
h = ro.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: ran.__setitem__(a, 1), begin=0x08000000, end=0x081FFFFF)
ro.e.uc.ctl_flush_tb()
ro.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
ro.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
ro.e.call("wts_header_draw", VIEW, DC, count=50_000_000)
ro.set(P_WIDTH, 60)
ro.e.call("wts_poll", AREA, count=5_000_000)
ro.e.uc.hook_del(h)
ro.e.uc.ctl_flush_tb()
check("on an Oscillator pad wts_header_draw and wts_poll run no cave (or DEAD1 / DEAD2) instruction but stock's draws' "
      "redirect", ran and not cave_run(ran), cave_run(ran))


# ---- 11. ONE RULE: the engine's note start and the screens read an Oscillator pad's rows through wt_voice.c wt_pad_osc,
# and the note the engine starts is the one its own lines started before wt_pad_osc, sample for sample. The real chain
# (as test_oscvoice.py): stock's voice start (wt_find -> the fake source), stock's class-A render -> voice_read ->
# wt_voice_read -> osc_render, stock's post-process; the reference: the ARM osc_note_on / osc_render on the settings
# osc_params works out from the rows as those lines did, at the pitch and mode wt_voice_read hands osc_render ----
ee = Emu(IMG, "out/cave.elf")
euc = ee.uc
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    euc.mem_map(a, n)
E_MASTER, E_J3 = 0xC1000000, 0xC2000000
E_AREA = E_J3 + 0x40
E_SLOTS, E_GUARD = E_AREA + WTA["WTA_SLOTS"], E_AREA + WTA["WTA_GUARD"]
ee.w32(0x38800F70, E_MASTER)
ee.w32(0x38800F74, E_MASTER ^ 0x5052534D)
ee.w32(E_MASTER + 0x56800 + 0x3E104, E_J3)
ee.w32(0x2400008C, 0xC3100000)
ee.w32(0x24000088, 0xC4000000)
ee.w32(0x24002E7C, 0)
ee.meter_up()
E_STORE, E_ENTRIES = APP + 0x1840, 0x24064000         # pad 0's settings store, its entries
E_PAD, E_POOL, E_ENG, E_CTX, E_ZPOOL = 0xC1100000, 0xC1200000, 0xC1300000, 0xC1400000, 0xC1500000
E_SCR, E_TMP, E_VOUT, E_MIX = 0xC1600000, 0xC1610000, 0xC1620000, 0xC1630000
E_V, E_PRM, E_L, E_R = 0xC1700000, 0xC1700100, 0xC1701000, 0xC1702000
E_FR, E_SP0 = 128, STACK - 0x100


def ecall(fn, *args, stack=(), s0=None, count=50_000_000):
    for i, v in enumerate(stack):
        ee.w32(E_SP0 + 4 * i, v)
    for rg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        euc.reg_write(rg, v & 0xFFFFFFFF)
    if s0 is not None:
        euc.reg_write(UC_ARM_REG_S0, s0)
    euc.reg_write(UC_ARM_REG_SP, E_SP0)
    euc.reg_write(UC_ARM_REG_LR, RET | 1)
    euc.emu_start((sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=count)
    assert euc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return"
    return euc.reg_read(UC_ARM_REG_R0)


def store_write(ents):
    """pad 0's store: entries {u16 id, u16, i32 value} in this order (other rows in front, as a real store has them)"""
    ents = [(0x200 + i, 3 * i) for i in range(40)] + list(ents)
    euc.mem_write(E_ENTRIES, b"".join(struct.pack("<HHI", i, 0, v & 0xFFFFFFFF) for i, v in ents))
    euc.mem_write(E_STORE, struct.pack("<IIBBHH", 0, E_ENTRIES, 3, 0, len(ents), 110))


def first(ents):
    """what a store search finds: each id's first entry"""
    d = {}
    for i, v in ents:
        d.setdefault(i, v)
    return d


def fresh_pad(launch):
    euc.mem_write(E_PAD, bytes(0x1000))
    euc.mem_write(E_POOL, bytes(0xB000))
    ecall(0x08055450, E_PAD)
    ecall(0x0805BE88, E_POOL)
    ee.w32(E_PAD + 0x18, 0)
    ee.w32(E_PAD + 0x20, E_ZPOOL)
    ee.w32(E_PAD + 0x24, E_POOL)
    euc.mem_write(E_PAD + 0x29, b"\x01")
    ee.w32(E_ZPOOL, 0)
    ee.w32(E_ZPOOL + 4, 0)
    ee.w32(E_PAD + 0x110, 8)
    euc.mem_write(E_PAD + 0x11C, bytes([launch]))
    for off, v in ((0x370, 0.0), (0x378, 0.0), (0x384, 1.0), (0x380, 0.3)):
        euc.mem_write(E_PAD + off, struct.pack("<f", v))
    euc.mem_write(E_SLOTS, bytes(32 * 0x40))
    euc.mem_write(E_GUARD, bytes(E_SLOTS - E_GUARD))


def ebuf(addr, frames, stereo):
    ee.w32(addr, frames)
    ee.w32(addr + 4, frames)
    ee.w32(addr + 8, addr + 0x100)
    ee.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    euc.mem_write(addr + 0x10, bytes([1, stereo]))
    euc.mem_write(addr + 0x100, b"\0" * 8 * frames)


renders, handed = [], []
euc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: renders.append((bytes(u.mem_read(ee.arg(0) & 0xFFFFFFFF, 48)), ee.arg(3),
             u.reg_read(UC_ARM_REG_S0), ee.r32(u.reg_read(UC_ARM_REG_SP)))), begin=sym["osc_render"] & ~1,
             end=sym["osc_render"] & ~1)
euc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: handed.append(bytes(u.mem_read(E_VOUT + 0x100, 8 * E_FR))),
             begin=0x08055BB8, end=0x08055BB8)


def note(ents, key, launch, blocks=2):
    """a note on pad 0 through the chain: (the voice's settings when osc_render first ran, [(n, cycles, mode)], the
    blocks handed to stock's post-process, its start stamp, the slot's magic)"""
    fresh_pad(launch)
    store_write(ents)
    renders.clear()
    handed.clear()
    ecall(0x08058548, E_PAD, E_CTX, 0, key, stack=(100, E_ENG, 1))
    nv = ee.r32(E_PAD + 0x6C)
    v = ee.r32(E_PAD + 0x2C + 4 * (nv - 1)) & 0xFFFFFFFF if nv else 0
    if not v:
        return None
    for b in range(blocks):
        ee.w32(0x2400A58C, b + 1)
        for a, f, st in ((E_SCR, 1024, 0), (E_TMP, E_FR, 0), (E_VOUT, E_FR, 0), (E_MIX, E_FR, 1)):
            ebuf(a, f, st)
        ecall(0x08056FD0, E_PAD, v, E_SCR, E_TMP, stack=(E_VOUT, E_MIX))
    return (renders[0][0] if renders else None, [x[1:] for x in renders], list(handed), ee.r32(v + 8) & 0xFFFFFFFF,
            ee.r32(E_SLOTS + ((v - E_POOL) // 0x540) * 0x40) & 0xFFFFFFFF)


def reference(rows, stamp, calls):
    """the old lines' note: osc_note_on(the settings osc_params reads, Detune, the stamp as the seed, the Decay), then
    osc_render at each block's pitch and mode -> (its settings at the start, the blocks)"""
    shape, p = osc_params(rows)
    det = clip(rows.get(P_DETUNE, 0), 50)
    euc.mem_write(E_PRM, struct.pack("<8BI", *p, det, 0, stamp))
    euc.mem_write(E_V, bytes(48))
    ecall("osc_note_on", E_V, E_PRM, rows.get(P_DECAY, 0) & 0xFFFFFFFF)
    v0, out = bytes(euc.mem_read(E_V, 48)), []
    for n_, cyc, mode in calls:
        ecall("osc_render", E_V, E_L, E_R, n_, stack=(mode,), s0=cyc)
        out.append(bytes(euc.mem_read(E_L, 4 * n_)) + bytes(euc.mem_read(E_R, 4 * n_)))
    return v0, out


EDGE = {P_OSC: [1, 2, 3, 4, 5, 6, 255, 256, -1], P_WIDTH: [5, 30, 95, 0, 4, 96, -7], P_SUB: [0, 4, 5, 994, 995, 1000,
        1001, -5], P_DETUNE: [0, 4, 5, 50, 51, -2], P_SYNC: [0, 1, 16, 71, 72, -1], P_FM: [0, 4, 5, 500, 1000, 1004, -9],
        P_RATIO: [0, 3, 5, 10, 11, -3], P_DECAY: [0, 9, 23, 24, 25, 30]}
BASE_ROWS = {P_MODE: 0, P_MULTISAM: 0, P_WT: 0, P_OSC: 2, P_WIDTH: 30, P_SUB: 200, P_DETUNE: 7, P_SYNC: 11, P_FM: 150,
             P_RATIO: 3, P_DECAY: 3}
rnd = __import__("random").Random(1221)
ecases = [({**BASE_ROWS, pid: v}, 48 + 7 * i % 50, 1 + i % 3) for i, (pid, v) in
          enumerate((pid, v) for pid, vals in EDGE.items() for v in vals)]
for i in range(16):
    ecases.append(({**BASE_ROWS, P_OSC: rnd.choice([1, 2, 3, 4, 5, 9]), P_WIDTH: rnd.randrange(0, 120),
                    P_SUB: rnd.randrange(-10, 1100), P_DETUNE: rnd.randrange(0, 60), P_SYNC: rnd.randrange(0, 75),
                    P_FM: rnd.randrange(0, 1050), P_RATIO: rnd.randrange(0, 12), P_DECAY: rnd.randrange(0, 26)},
                   rnd.randrange(24, 108), rnd.choice([1, 2, 3])))
ecases.append(({**BASE_ROWS, P_WT: 3, P_OSC: 4, P_FM: 600}, 60, 2))          # Oscillator over Wavetable
eng_bad, eng_n = [], 0
for rows, key, launch in ecases:
    got = note(list(rows.items()), key, launch)
    if got is None or got[0] is None:
        eng_bad.append(("no note", rows, key))
        continue
    v0, calls, blocks, stamp, magic = got
    r0, rblocks = reference(rows, stamp, calls)
    eng_n += 1
    if v0 != r0 or blocks != rblocks or magic != 0x4F435333 or len(calls) != 2:
        eng_bad.append((rows, key, v0 == r0, [a == b for a, b in zip(blocks, rblocks)], hex(magic), len(calls)))
# the rows not there at all (a store search answers 0), twice (the first counts), in any order
odd = []
for pid in (P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO, P_DECAY, P_DETUNE):
    odd.append([(k, v) for k, v in BASE_ROWS.items() if k != pid])
for dup in (((P_SUB, 900),), ((P_OSC, 4),), ((P_WIDTH, 80), (P_FM, 0)), ((P_RATIO, 2), (P_SYNC, 60))):
    odd.append(list(BASE_ROWS.items()) + list(dup))
    odd.append(list(dup) + list(BASE_ROWS.items()))      # (the second entry of a row before the others are all found)
for pid in (P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO):     # each row twice in a row, the two entries different
    ents = list(BASE_ROWS.items())
    i = [k for k, _ in ents].index(pid)
    odd.append(ents[:i + 1] + [(pid, BASE_ROWS[pid] + 33)] + ents[i + 1:])
for k in range(3):
    ents = list({**BASE_ROWS, P_OSC: 1 + k, P_SYNC: 20 * k, P_FM: 300 * k}.items())
    __import__("random").Random(k).shuffle(ents)
    odd.append(ents)
for ents in odd:
    got = note(ents, 55, 1)
    v0, calls, blocks, stamp, magic = got
    r0, rblocks = reference(first(ents), stamp, calls)
    eng_n += 1
    if v0 != r0 or blocks != rblocks:
        eng_bad.append((ents, v0 == r0, [a == b for a, b in zip(blocks, rblocks)]))
check(f"the engine's note start (now wt_pad_osc) starts exactly the note its own lines did: {eng_n} notes through the real "
      "chain (every row at its edges and past them, random settings, rows missing / twice / in any order, a store with "
      "a Wave too) - the voice's settings bit for bit, then every sample of 2 blocks = the ARM osc_note_on / osc_render "
      "on what those lines read", not eng_bad and eng_n == len(ecases) + len(odd), eng_bad[:3])
for rows in ({**BASE_ROWS, P_MODE: 1}, {**BASE_ROWS, P_MULTISAM: 1}, {**BASE_ROWS, P_OSC: 0}):
    check(f"no Oscillator note where the rule says no (mode {rows[P_MODE]}, MultiSam {rows[P_MULTISAM]}, Shape "
          f"{rows[P_OSC]}): no voice, as before", note(list(rows.items()), 60, 2) is None)

# wt_pad_osc itself, on any store: the old lines' answer and settings; pad_shape_points takes the very same
rnd = __import__("random").Random(77)
direct_bad, screen_bad = [], []
for k in range(600):
    rows = {P_MODE: rnd.choice([0, 0, 0, 1, 2, 3]), P_MULTISAM: rnd.choice([0, 0, 0, 1]),
            P_OSC: rnd.choice([0, 1, 2, 3, 4, 5, 6, -1, 300]), P_WT: rnd.choice([0, 3]),
            P_WIDTH: rnd.randrange(-20, 200), P_SUB: rnd.randrange(-20, 1300), P_SYNC: rnd.randrange(-5, 90),
            P_FM: rnd.randrange(-20, 1300), P_RATIO: rnd.randrange(-3, 15)}
    ents = [(pid, v) for pid, v in rows.items() if rnd.random() > 0.08]
    for _ in range(rnd.choice([0, 0, 1, 2])):            # a row twice now and then, anywhere: the first entry counts
        ents.append((rnd.choice([P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO, P_MODE, P_MULTISAM]),
                     rnd.randrange(-5, 1200)))
    rnd.shuffle(ents)
    store_write(ents)
    euc.mem_write(E_PRM, b"\xee" * 12)
    shape = ecall("wt_pad_osc", E_STORE, E_PRM)
    shape = shape - (1 << 32) if shape >> 31 else shape
    want, p = osc_params(first(ents))
    got_p = bytes(euc.mem_read(E_PRM, 12))
    if shape != want or (p and got_p != bytes(p) + bytes(6)) or (not p and got_p != b"\xee" * 12):
        direct_bad.append((first(ents), shape, want, got_p.hex()))
    if ecall("wt_pad_osc", E_STORE, 0) != (want & 0xFFFFFFFF):
        direct_bad.append(("p = 0", first(ents)))
    if k % 6 == 0:
        g, pts, inf = shape_call(ee, E_STORE, 0, 40)
        if p and (g != 2 or pts != osc_ref(ee, p, 40) or inf[3] != osc_sig(p) or inf[1:3] != (-1, 0)):
            screen_bad.append((first(ents), g, inf))
        if not p and g == 2 and inf[1] == -1:
            screen_bad.append(("not an Oscillator pad, drawn as one", first(ents)))
check("wt_pad_osc on 600 random stores (modes, MultiSam, any Shape, every row in and past its range, rows missing or "
      "twice, any order): the old lines' answer (the Shape, 0 = not an Oscillator pad) and, given p, their settings byte "
      "for byte (detune, r0, seed 0); p untouched when it is not one", not direct_bad, direct_bad[:3])
check("...and pad_shape_points draws exactly those settings (points, sig) and nothing for a pad that is not one",
      not screen_bad, screen_bad[:3])


# ---- renders: Strings 25 % and 75 % (the knob), Dream, the other bar, a sample pad (ours / stock) ----
def png(path, frames, scale=3):
    import zlib
    pal = struct.unpack_from("<34I", stock, 0x080F1D80 - BASE)
    rgb = lambda v: bytes(((((v >> s) & 255) >> 3) << 3 | (((v >> s) & 255) >> 5)) for s in (16, 8, 0))
    raw = bytearray()
    for y in range(H):
        line = bytearray()
        for i, (full, part) in enumerate(frames):
            if i:
                line += bytes([40, 40, 40]) * 8 * scale
            for x in range(W):
                c = part[y * W + x] or full[y * W + x]
                line += rgb(pal[c] if c else pal[2]) * scale
        raw += (b"\0" + bytes(line)) * scale
    width = (W * len(frames) + 8 * (len(frames) - 1)) * scale

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, H * scale, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
    info(path)


png("out/wtshape-pos25.png", [(full25, part25)])
png("out/wtshape-pos75.png", [(full75, part75)])
png("out/wtshape-dream-analog.png", [(fulld, partd), (fulla, parta)])
png("out/wtshape-widebar.png", [(fb, pb)])
png("out/wtshape-named.png", [named_pass])
png("out/wtshape-sample.png", list(sample_pair))
for label in OSC_RENDERS:                          # the Oscillator: its header, as each setting draws it
    png("out/oscshape-" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") + ".png", [osc_pass[label]])
png("out/oscshape-empty-triangle.png", [osc_empty_pass])

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
