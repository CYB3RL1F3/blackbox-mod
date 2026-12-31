"""The Waveform screen on a Wavetable pad (wtwave.c, padshape.c: bank 2; installed from wavelabel.c
wavelabel_install, which clipsel.c sel_view_tick calls every frame with bank 2 live) under Unicorn, on the built image.

Real firmware runs for: stock's parameter registrar FUN_0808c158 whole (JOEBOX's rows inside it); the pad's cell built
by stock's store and file-name constructors and type set-up FUN_08094a1c, values through stock's setter FUN_08093ecc; the
Waveform view's constructor FUN_080a5b90 and the GUI's boot call FUN_080a51a2 (its seven tiles); what the GUI does to
open the screen for a pad (FUN_080a51b8, the holder's show through the view's vtable +0x20, message 0xd4 -> the setup
FUN_080a54a0, then 0x66), the view's tick (vtable [0]: JOEBOX's sel_view_tick -> wavelabel_install -> wtwave_install,
then stock's FUN_080a6f20 -> the waveform's tick FUN_080c6c34), its draw (FUN_080a6fdc: the waveform widget's draw
through its vtable - ours once swapped - the overview strip, the children walk, the corner labels), the GUI holder's
status bar, stock's fill / text / glyph / pixel primitives and the DMA2D HAL. A GUI FRAME HERE IS THE UNIT'S: bank 1's
wt_poll (the real b2_live, then wt_poll_b2's j3_block_b2 on the master block in backup SRAM) -> bank 2's wt_gui_step,
which takes the table's block from stock's heap FUN_08044404 inside the critical section and draws a part of a frame a GUI frame; then
the view's tick. The table the screen shows is the one the real chain drew; the lookup is bank 2's own j3_block_b2.
Emulated / stubbed: operator new (a bump heap), the DMA2D peripheral (register-level R2M fills and M2M copies), the
views' posts up (recorded), the pad's play state FUN_0809a96c (stopped); for a SAMPLE pad, the app's cell info
FUN_0809ad74 (a file) and its waveform-summary lookup FUN_08097cd8 (a synthetic summary); the critical section's
`msr basepri` / `cpsie i` against stand-ins (the A-profile core has no BASEPRI), as test_wtheap.py does.
STOCK BASELINE: a clean rig on the same image with wtwave_install stubbed out (the widget keeps stock's vtable
0x080f1964, as on an image without this) and no wt_poll: every pad without a shape is held byte for byte against it,
both passes, and its partial pass's stack depth must be the same (the fallback is a real tail call).
Checked: the vtable copy; Strings at 25 % and Dream at 60 % (the 8 frames as a waterfall in palette 17, the cycle at
the Position in 7 on top, the name and the Position); pad_shape_points at every layer against the engine's cycle (a
reference from the table the chain drew: wt_dsp.c's level layout, wt_render's morph), and the plot band pixel for pixel
against a reference picture drawn the plain way (back to front, each frame hiding what is behind it), also at Position
0 / 0.1 / 99.9 / 100 %; every read of the cache, the table and `rescuing` made with gui_in set; nothing drawn outside
the widget; sample, Clip, Slicer, Granular,
Multisample + Wave and empty pads, a ref that is not a pad (kind bits; EXT, with the store it would alias set up as a
Wavetable pad): stock's pixels and stock's stack; the
decider's own frame (-fstack-usage) and its tail calls (disassembly); live turns of Position and Wave (the new table
drawn by the real chain, name and Position only until it is whole); a project load taking the tables back and a rescue
under way (nothing read); Position 0 / 0.1 / 99.9 / 100 %; a table overwritten under the draw (only our colours, only
inside the widget); the bank-2 lookup of the CYBERBOX block against bank 1's on the same memory, and its constants
against master.c / j3.h; the faint frames on every theme (src/theme/theme_palettes.inc: palette 17 against 8, and 16 for
comparison); bank 2 not live: no swap; no cave code run from the widget's draw; the cost of a pass; the frames kept
in J3 (2.5): warm = cold at every Position and after a Wave turn, a table peaking in its last frame (7) drawn as with
nothing kept, a layer missing mid-fill keeps nothing.
THE OSCILLATOR (P_OSC; its settings through wt_voice.c wt_pad_osc, its points from osc_dsp.c osc_shape_points): for
Saw, Square at Width 5 / 25 / 50 / 95, Triangle, Sine, Noise, Saw + Sync 2.5x, Sine + FM 50 % at Ratio 2 and 3.5:
pad_shape_points' 320 points are the ARM osc_shape_cycle's x 32767 (rounded); the plot band pixel for pixel a reference
picture (no waterfall, no faint frames: the one cycle, 2 px in 7); the Shape's name pixel for pixel stock's font
doubled; no Position; the full pass and everything outside the widget stock's; no layers (SHAPE_WAIT), Position -1; a
pad with a sample on it draws the same as an empty one; live turns (Shape / Width / Sync / FM / FM Ratio show, Sub /
Detune / Decay change nothing); Noise holds still (the block count, CYCCNT, SysTick moved: the same widget); a store
with P_OSC and P_WT draws the Oscillator and reads nothing of the Wavetable's (watched); P_OSC on a Multisample pad or in
another mode: stock's draw and depth; its stack and cost next to the Wavetable's.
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
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

from emu import BASE, STACK, Emu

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
VIEW = 0xC0100000
WAVE = VIEW + 0x38               # the waveform widget
SB = 0xC0140000
SURF_BUF, SURF, DC, MSG, REF, SCRATCH = 0xC0200000, 0xC0300000, 0xC0300100, 0xC0300200, 0xC0300300, 0xC0300400
ENGINE, NEW_HEAP, SUMMARY = 0xC0600000, 0xC0800000, 0xC0900000
MASTER, J3 = 0xC0C00000, 0xC0A00000
AREA = J3 + 0x40
HEAP_TOP, PERM_LOW, HEAP_HEAD, AUDIO_BLOCKS = 0x24000088, 0x2400008C, 0x24002E7C, 0x2400A58C
TOP0 = 0xC4000000
DMA2D = 0x52001000
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
WAVE_VT = 0x080F1964
PAD = (1, 2)
P_MODE, P_MULTISAM, P_WT, P_WT_POS = 0x8B, 0xEA, 0x18B, 0x192
P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO, P_DECAY, P_DETUNE = 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x163, 0x165
OSC_ROWS = {P_MODE: 0, P_OSC: 1, P_WIDTH: 50, P_SUB: 0, P_SYNC: 0, P_FM: 0, P_RATIO: 1, P_DECAY: 9, P_DETUNE: 0, 0xDF: 0,
            0x8E: 0}
OSC_SETS = (("Saw", {P_OSC: 1}), ("Square, Width 5", {P_OSC: 2, P_WIDTH: 5}), ("Square, Width 50", {P_OSC: 2, P_WIDTH: 50}),
            ("Square, Width 95", {P_OSC: 2, P_WIDTH: 95}), ("Triangle", {P_OSC: 3}), ("Sine", {P_OSC: 4}),
            ("Noise", {P_OSC: 5}), ("Saw, Sync 2.5x", {P_OSC: 1, P_SYNC: 16}),               # the Sync list: 16 = 2.5x
            ("Sine, FM 50 % x2", {P_OSC: 4, P_FM: 500, P_RATIO: 3}),                         # FM Ratio list: 3 = 2
            ("Sine, FM 50 % x3.5", {P_OSC: 4, P_FM: 500, P_RATIO: 5}),                       # ... 5 = 3.5
            ("Square, Width 25", {P_OSC: 2, P_WIDTH: 25}))
OSC_RENDERS = ("Saw", "Square, Width 25", "Triangle", "Sine", "Noise", "Saw, Sync 2.5x", "Sine, FM 50 % x2")
SHAPE_NAMES = ("--", "Saw", "Square", "Triangle", "Sine", "Noise")    # osc_dsp.c osc_shape_names
VOICE_H = open("src/wavetable/wt_voice.h").read()
WTA = {m[0]: int(m[1], 16) for m in re.findall(r"#define (WTA_\w+)\s+0x([0-9a-f]+)u", VOICE_H)}
RESCUING = AREA + WTA["WTA_HEAP"] + 4             # struct wt_heap: hold, gui_in, giving, gone_n, rescuing
WIDGET_ROW0 = 90                                   # the widget {0, 0, 320, 150}: PNG rows 90..239
sym = Emu(IMG, "out/cave.elf").sym


def wt(wave, pm, loop=0):
    return {P_MODE: 0, P_WT: wave, P_WT_POS: pm, 0x193: 0, 0x163: 9, 0x165: 12, 0xDF: 0, 0x8E: loop}


class Rig:
    """The Waveform screen of pad (1, 2) on the built image, opened as the GUI opens it. clean=True: the stock baseline
    (wtwave_install stubbed: the widget keeps stock's vtable; frame() runs no Wavetable code). sample: a file and a
    waveform summary (stock draws its tiles from it)."""

    def __init__(self, values, kind=0x4C, sample=False, clean=False):
        e = self.e = Emu(IMG, "out/cave.elf")
        uc = e.uc
        self.clean = clean
        for a, n in ((0x00000000, 0x10000), (0x20000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                     (0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x4000000),
                     (DMA2D, 0x1000)):
            uc.mem_map(a, n)
        if clean:
            e.stub(sym["wtwave_install"])
        uc.mem_write(0x24000000, stock[0x080F1D80 - BASE:0x080F1D80 - BASE + 0xF8])   # .data: palette, font
        e.w32(0x24001FAC + 0xA8, DMA2D)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        self.heap, self.posts = NEW_HEAP, []
        e.stub(0x0804436C, lambda: uc.reg_write(UC_ARM_REG_R0, self.alloc(e.arg(0))))   # operator new: a bump heap
        for a in (0x08087FDE, 0x0808800E, 0x08088030, 0x08088048):
            assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)   # msr basepri, r3
            e.stubs[a] = (lambda a=a: uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1))
        for a in (0x08087FEA, 0x0808801A, 0x0808803C):
            assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)       # cpsie i
            e.stubs[a] = (lambda a=a: uc.reg_write(UC_ARM_REG_PC, (a + 2) | 1))
        uc.mem_write(0x580244E0, struct.pack("<I", 1 << 28))       # the backup SRAM's clock, on since the first boot hook
        e.w32(0x38800F70, MASTER)
        e.w32(0x38800F74, MASTER ^ 0x5052534D)
        e.w32(MASTER + 0x56800 + 0x3E104, J3)
        uc.mem_write(J3, bytes(0x800))
        e.w32(HEAP_TOP, TOP0)
        e.w32(PERM_LOW, TOP0 - 0x600000)
        e.w32(HEAP_HEAD, 0)
        e.meter_up()
        e.call(0x0808C158, 0, count=50_000_000)
        row, col = PAD
        self.cell = self.make_cell(row, col, kind, values)
        e.stub(0x0809A96C, lambda: uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100)))   # the pad: stopped
        e.stub(0x080AED14, lambda: self.posts.append(e.r16(e.arg(1))))
        e.w32(0x2400A9C0 + 0x9A74, ENGINE)
        if sample:
            n = 0x10000                                 # a decaying drum loop, 4 hits, one float a column
            import math
            vals = [0.92 * math.exp(-5.0 * ((i % (n // 4)) / (n // 4))) * abs(math.sin(i * 0.37) * 0.6
                                                                             + math.sin(i * 0.051) * 0.4) + 0.02 for i in range(n)]
            uc.mem_write(SUMMARY, struct.pack(f"<{n}f", *vals))
            e.stub(0x0809AD74, lambda: (uc.mem_write(e.arg(2), b"loop.wav\0"), uc.mem_write(e.arg(2) + 0x40, struct.pack("<i", 3))))
            e.stub(0x08097CD8, self._lookup)
        # the view: stock's constructor, the GUI's boot call (the tiles), then the screen opened as the GUI opens it
        uc.mem_write(VIEW, bytes(0x5000))
        e.call(0x080A5B90, VIEW, count=20_000_000)
        e.call(0x080A51A2, VIEW, count=20_000_000)
        uc.mem_write(REF, struct.pack("<IHH", TAG_REF, row << 4 | col, 0))
        e.call(0x080A51B8, VIEW, REF, count=5_000_000)
        vt = e.r32(VIEW) & 0xFFFFFFFF
        uc.mem_write(SCRATCH, struct.pack("<4i", 0, 0, 320, 220))
        e.call(e.r32(vt + 0x20) & 0xFFFFFFFF, VIEW, SCRATCH)
        self.msg(0xD4)
        self.msg(0x66)
        # the GUI holder's status bar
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
        uc.mem_write(APP + 0x8CA4, bytes([0x12]))                      # the Waveform screen
        uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, row << 4 | col))
        uc.mem_write(APP + 0x18, struct.pack("<IH", TAG_REF, 0))
        uc.mem_write(APP + 0xE988, struct.pack("<q", 23 << 20))
        e.call(0x080AB78C, SB, 0, count=5_000_000)

    def line(self, k):
        """corner knob k's line (0 TL, 1 BL, 2 TR, 3 BR: view + 0x670 + k x 0x2e0, its label + 0xf4, the text at + 0x31)"""
        return bytes(self.e.uc.mem_read(VIEW + 0x670 + k * 0x2E0 + 0xF4 + 0x31, 0x20)).split(b"\0")[0].decode()

    def alloc(self, n):
        n = max((n + 7) & ~7, 8)
        a, self.heap = self.heap, self.heap + n
        self.e.uc.mem_write(a, bytes(n))
        return a

    def make_cell(self, row, col, kind, values):
        e = self.e
        cell = APP + 0x1840 + row * 0xF0 + col * 0x30
        e.uc.mem_write(cell, bytes(0x30))
        e.call(0x08093E30, cell)
        e.call(0x08046018, cell + 0x18)
        e.uc.mem_write(SCRATCH, bytes([kind]))
        e.call(0x08094A1C, cell, SCRATCH, count=20_000_000)
        for pid, v in values.items():
            e.call(0x08093ECC, cell, pid, v)
        e.uc.mem_write(APP + 0x8A88 + row * 0x78 + col * 0x18, struct.pack("<ii", row * 4 + col, 0xFFFF) + bytes(16))
        return cell

    def set(self, pid, v):
        self.e.call(0x08093ECC, self.cell, pid, v)

    def _lookup(self):
        """FUN_08097cd8(app, wave + 0x140): 1 = the summary is there; its floats at +4"""
        e = self.e
        blk = e.arg(1)
        pos = struct.unpack("<q", bytes(e.uc.mem_read(blk + 0x10, 8)))[0]
        zoom = struct.unpack("<f", bytes(e.uc.mem_read(blk + 0x28, 4)))[0]
        col = int(pos / zoom) if zoom > 0 else 0
        e.w32(blk + 4, SUMMARY + 4 * (col % (0x10000 - 200)))
        e.uc.reg_write(UC_ARM_REG_R0, 1)

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        """register-to-memory fills, and memory-to-memory copies in the foreground's format (the tiles' blit)"""
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]
        mode = (value >> 16) & 7
        nlr, omar, oor = r(0x44), r(0x3C), r(0x40) & 0xFFFF
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        if mode == 3:
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}[r(0x34) & 7]
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
        else:
            assert mode == 0, mode
            fgmar, fgor = r(0x0C), r(0x10) & 0xFFFF
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2, 5: 1, 6: 1, 7: 2, 9: 1}[r(0x1C) & 0xF]
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, bytes(uc.mem_read(fgmar + y * (pl + fgor) * bpp, pl * bpp)))
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def msg(self, kind):
        row, col = PAD
        self.e.uc.mem_write(MSG, struct.pack("<HHIHHHHhH", kind, 0, TAG_MSG, row << 4 | col, 0, 0, 0, 0, 0) + bytes(12))
        self.e.call(0x080AED32, VIEW, MSG, count=50_000_000)

    def frame(self):
        """one GUI frame's bookkeeping: wt_poll (theme.c's compose hook; not on the clean rig), then the view's tick"""
        e = self.e
        if not self.clean:
            e.call("wt_poll", count=400_000_000)
        e.uc.mem_write(SCRATCH + 0x40, bytes(4))
        vt = e.r32(VIEW) & 0xFFFFFFFF
        e.call(e.r32(vt) & 0xFFFFFFFF, VIEW, SCRATCH + 0x40, count=50_000_000)
        return tuple(e.uc.mem_read(SCRATCH + 0x40, 2))

    def settle(self, n=52):
        """frames until the GUI has nothing left to draw (a table: its block, the scratch, then a part of a frame a GUI
        frame, 40 to 48 of them: test_wtdraw.py); the flags of each"""
        return [self.frame() for _ in range(n)]

    def draw(self, full, partial):
        e = self.e
        e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
        e.uc.mem_write(SURF_BUF, bytes(W * H))
        e.uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        vt = e.r32(VIEW) & 0xFFFFFFFF
        e.call(e.r32(vt + 4) & 0xFFFFFFFF, VIEW, DC, count=200_000_000)
        e.call(e.r32((e.r32(SB) & 0xFFFFFFFF) + 4) & 0xFFFFFFFF, SB, DC, count=50_000_000)
        return bytes(e.uc.mem_read(SURF_BUF, W * H))

    def passes(self):
        return self.draw(1, 0), self.draw(0, 1)

    def cache(self):
        e = self.e
        return (list(struct.unpack("<8b", e.uc.mem_read(AREA + 8, 8))), list(e.uc.mem_read(AREA + 16, 8)),
                list(struct.unpack("<8I", e.uc.mem_read(AREA + 56, 32))))


def widget(buf):
    return buf[WIDGET_ROW0 * W:]


def plot(buf):
    """the plot band (y up 20..126: PNG rows 113..219), clear of the corner labels"""
    return buf[(H - 127) * W:(H - 20) * W]


def depth(rig, full, partial):
    lo = STACK - 0x4000
    rig.e.uc.mem_write(lo, b"\xa5" * 0x4000)
    rig.draw(full, partial)
    m = bytes(rig.e.uc.mem_read(lo, 0x4000))
    return 0x4000 - next(i for i, b in enumerate(m) if b != 0xA5)


def cost(rig, full, partial):
    n = [0]
    h = rig.e.uc.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1))
    rig.e.uc.ctl_flush_tb()
    rig.draw(full, partial)
    rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return n[0]


# ---- the references: the points from the engine's own table layout and morph, and the picture done the plain way ----
FRAMES, FRAME_LEN, TABLE_BYTES = 8, 10176, 162816      # wt.h
DSP_C = open("src/wavetable/wt_dsp.c").read()


def c_levels(text):
    """wt_dsp.c's level layout (padshape.c keeps a copy): lvl_off, lvl_bits, lvl_h"""
    return [[int(v) for v in re.search(rf"static const \w+ {k}\[WT_LEVELS\] = \{{([^}}]+)\}};", text).group(1).split(",")]
            for k in ("lvl_off", "lvl_bits", "lvl_h")]


LVL_OFF, LVL_BITS, LVL_H = c_levels(DSP_C)


def cdiv(a, b):
    """C's division (toward zero)"""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def table_data(rig, table):
    t, fr, base = rig.cache()
    return struct.unpack(f"<{TABLE_BYTES // 2}h", rig.e.uc.mem_read(base[t.index(table)], TABLE_BYTES))


def ref_points(tab, layer, pm, n):
    """one cycle of n points: the level whose top harmonic is at most n / 2 (the richest that does not alias), layer 0
    between frames pm x 7 / 1000 and the next (wt_render's pos; its last pair at 1000), layers 1..8 frames 0..7"""
    k = next((k for k in range(len(LVL_H) - 1) if 2 * LVL_H[k] <= n), len(LVL_H) - 1)
    f, fr = layer - 1, 0
    if layer == 0:
        f, fr = divmod(pm * (FRAMES - 1), 1000)
        if f > FRAMES - 2:
            f, fr = FRAMES - 2, 1000
    ln, a0 = 1 << LVL_BITS[k], f * FRAME_LEN + LVL_OFF[k]
    a, b = tab[a0:a0 + ln], tab[a0 + FRAME_LEN:a0 + FRAME_LEN + ln] if fr else tab[a0:a0 + ln]
    out = []
    for i in range(n):
        ph = i * (ln << 8) // n
        i0, i1, t = ph >> 8, ((ph >> 8) + 1) & (ln - 1), ph & 255
        va, vb = a[i0] + (((a[i1] - a[i0]) * t) >> 8), b[i0] + (((b[i1] - b[i0]) * t) >> 8)
        out.append(va + cdiv((vb - va) * fr, 1000))
    return out


def shape_pts(rig, store, layer, n):
    """bank 2's pad_shape_points(store, layer, pts, n, 0): (its answer, the points)"""
    e = rig.e
    e.uc.mem_write(STACK, bytes(4))                     # the fifth argument (info) on the stack: 0
    e.call("pad_shape_points", store, layer, SCRATCH + 0x1000, n, count=10_000_000)
    return e.uc.reg_read(UC_ARM_REG_R0), list(struct.unpack(f"<{n}h", e.uc.mem_read(SCRATCH + 0x1000, 2 * n)))


def ref_band(rig, tab, pm):
    """the plot band of a Wavetable pad at Position pm, drawn the plain way: the frames back to front (frame 0 up and
    right, 8 px across and 7 up a step), each a 1 px line in 17 that paints the background under it (so it hides what
    is behind it below its line), one scale for all (the largest point of the layers), then the cycle at the Position,
    2 px in 7, at its own depth"""
    r = struct.unpack("<4i", rig.e.uc.mem_read(WAVE + 4, 16))
    buf = bytearray([8]) * (W * H)

    def cycle(rect, pts, peak, colour, thick, under):
        x0, y0, _, h = rect
        half = (h - thick) // 2
        mid, top, bot, q, yp = y0 + half, min(y0 + h - 1, H - 1), max(y0, 0), ((half - 2) << 16) // peak, 0
        for i, p in enumerate(pts):
            y = mid + ((p * q) >> 16)
            lo, hi = (yp if i and yp < y else y), (yp if i and yp > y else y) + thick - 1
            yp, lo, hi, x = y, max(lo, bot), min(hi, top), x0 + i
            if x >= W or lo > hi:
                continue
            for yy in range(lo, hi + 1):
                buf[(H - 1 - yy) * W + x] = colour
            for yy in range(bot, lo if under is not None else bot):
                buf[(H - 1 - yy) * W + x] = under
    steps = FRAMES - 1
    n = min(r[2], W) - steps * 8
    pts = [ref_points(tab, layer, pm, n) for layer in range(FRAMES + 1)]
    peak = max(abs(v) for p in pts for v in p)
    peak = 32767 if peak < 256 else peak
    band = (r[0], r[1] + 20, r[2], 107)
    for layer in range(1, FRAMES + 1):
        o = FRAMES - layer
        cycle((band[0] + o * 8, band[1] + o * 7, n, band[3] - steps * 7), pts[layer], peak, 17, 1, 8)
    d = (1000 - pm) * steps
    cycle((band[0] + (d * 8 + 500) // 1000, band[1] + (d * 7 + 500) // 1000, n, band[3] - steps * 7), pts[0], peak, 7, 2,
          None)
    return plot(bytes(buf))


def watched(rig, fn):
    """fn() with every read of the table cache, of each drawn table's block and of wt_heap.rescuing watched: (reads of the
    cache and rescuing, reads of the tables, reads made while gui_in was 0)"""
    uc, seen = rig.e.uc, [0, 0, 0]

    def hook(kind):
        def f(uc_, access, addr, size, value, _):
            seen[kind] += 1
            seen[2] += uc_.mem_read(AREA + WTA["WTA_HEAP"] + 1, 1)[0] != 1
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


# ---- the image: the vtable copy ----
B2 = open("out/bank2.bin", "rb").read()
B2LO = 0x08100000
check("wtwave_install, wtwave_draw, wtwave_vt and pad_shape_points link in bank 2",
      all(B2LO <= sym[s] < B2LO + len(B2) for s in ("wtwave_install", "wtwave_draw", "wtwave_vt", "pad_shape_points", "j3_block_b2")))
vt = struct.unpack_from("<16I", B2, sym["wtwave_vt"] - B2LO)
st_vt = struct.unpack_from("<16I", stock, WAVE_VT - BASE)
check("wtwave_vt: stock's waveform vtable 0x080f1964 (fourteen entries and the two words after) with [1], the draw, ours",
      vt[0] == st_vt[0] and vt[2:] == st_vt[2:] and vt[1] == sym["wtwave_draw"] | 1 and st_vt[1] == 0x080C6339,
      ([hex(v) for v in vt], [hex(v) for v in st_vt]))

# ---- 1. Strings at 25 %: the real chain draws the table, the screen shows it ----
r = Rig(wt(3, 250))
flags = r.settle()
t, fr, base = r.cache()
check("the real chain draws the pad's table (wt_poll -> wt_gui_step: Strings, table 2, whole)", t[0] == 2 and fr[0] == 8, (t, fr))
check("after a tick the widget has our vtable (sel_view_tick -> wavelabel_install -> wtwave_install)",
      r.e.r32(WAVE) & 0xFFFFFFFF == sym["wtwave_vt"])
check(f"the widget's own tick still asks a partial pass every frame, as stock's ({flags[-3:]})", all(f[1] == 1 for f in flags))
cl = Rig(wt(3, 250), clean=True)
cl.settle(3)
check("the clean rig keeps stock's vtable", cl.e.r32(WAVE) & 0xFFFFFFFF == WAVE_VT)
full25, part25 = r.passes()
cfull, cpart = cl.passes()
check("the full pass (layer 0) byte-identical to stock's (the widget draws in the partial pass only)", full25 == cfull)
check("the partial pass differs from stock's only inside the widget (PNG rows 90..239)",
      part25[:WIDGET_ROW0 * W] == cpart[:WIDGET_ROW0 * W] and widget(part25) != widget(cpart))
pl = plot(part25)
check(f"Strings 25 %: the waterfall's frames in palette 17 ({pl.count(17)} px), the cycle at the Position in 7 "
      f"({pl.count(7)} px), on the background 8; the name in 15; the Position on the bottom-right knob's line (wtknob.c: "
      f"{r.line(1)!r} / {r.line(3)!r}), so not again in 7 under the plot",
      pl.count(17) > 1500 and pl.count(7) > 500 and set(widget(part25)) <= {0, 3, 7, 8, 14, 15, 17}
      and widget(part25)[:20 * W].count(15) > 50 and widget(part25)[-20 * W:].count(7) == 0
      and (r.line(1), r.line(3)) == ("Wave: Strings", "Pos: 25.0%"), sorted(set(widget(part25))))
check("gui_in 0 after the draw", r.e.r8(AREA + WTA["WTA_HEAP"] + 1) == 0)

rd = Rig(wt(20, 600))
rd.settle()
fulld, partd = rd.passes()
check("Dream at 60 %: drawn (its own table, by the real chain)", plot(partd).count(17) > 1500 and plot(partd).count(7) > 500)

# ---- 1b. what it draws, against the references (from the table the real chain drew) ----
PS_C = open("src/pads/padshape.c").read()
check("padshape.c's level layout is wt_dsp.c's (lvl_off / lvl_bits / lvl_h)", c_levels(PS_C) == [LVL_OFF, LVL_BITS, LVL_H])
strings, dream = table_data(r, 2), table_data(rd, 19)
bad = []
for rig, tab, pm in ((r, strings, 250), (rd, dream, 600)):
    for layer in range(FRAMES + 1):
        for n in (1, 46, 120, 128, 264, 320):
            got, pts = shape_pts(rig, rig.cell, layer, n)
            if got != 2 or pts != ref_points(tab, layer, pm, n):
                bad.append((pm, layer, n, got))
check("pad_shape_points: every layer (0 = at the Position, 1..8 = the frames) at 1 / 46 / 120 / 128 / 264 / 320 points is "
      "the engine's cycle (its level layout from wt_dsp.c, the richest level that does not alias, the morph of wt_render)",
      not bad, bad[:6])
check("Strings 25 %: the plot band pixel for pixel the reference picture (the frames back to front, each hiding what is "
      "behind it below its line; the cycle at its depth on top)", plot(part25) == ref_band(r, strings, 250),
      sum(a != b for a, b in zip(plot(part25), ref_band(r, strings, 250))))
check("Dream 60 %: the same", plot(partd) == ref_band(rd, dream, 600),
      sum(a != b for a, b in zip(plot(partd), ref_band(rd, dream, 600))))
seen = watched(r, lambda: (r.frame(), r.passes()))
check(f"a frame and both passes: every read of the cache ({seen[0]}), of the table ({seen[1]}) and of `rescuing` made "
      "with gui_in set (wt_table_in first, wt_table_out after the points)", seen[0] > 0 and seen[1] > 1000 and not seen[2],
      seen)

# ---- 2. pads without a shape: stock's draw, byte for byte, at stock's stack depth ----
S = {P_MODE: 0, 0xDF: 0, 0x8E: 0}
for name, vals, kind, sample in (("sample pad", S, 3, True), ("Clip pad", {P_MODE: 1, 0xDF: 0}, 3, True),
                                 ("Slicer pad", {P_MODE: 2, 0xDF: 0}, 3, True), ("Granular pad", {P_MODE: 3, 0xDF: 0}, 3, True),
                                 ("Multisample pad with a Wave value", {P_MODE: 0, P_MULTISAM: 1, P_WT: 3, 0xDF: 0}, 3, True),
                                 ("empty pad, no Wave", {P_MODE: 0, 0xDF: 0}, 0x4C, False),
                                 ("empty pad, Wave 0", {P_MODE: 0, P_WT: 0, 0xDF: 0}, 0x4C, False),
                                 ("empty Clip pad with a Wave value left", {P_MODE: 1, P_WT: 3, 0xDF: 0}, 0x4C, False),
                                 ("Multisample pad with a Shape value (Oscillator)",
                                  {**OSC_ROWS, P_MULTISAM: 1, P_OSC: 2}, 3, True),
                                 ("Clip pad with a Shape value", {**OSC_ROWS, P_MODE: 1, P_OSC: 2}, 3, True),
                                 ("empty Granular pad with a Shape and a Wave value",
                                  {**OSC_ROWS, P_MODE: 3, P_OSC: 4, P_WT: 3}, 0x4C, False)):
    a, b = Rig(vals, kind, sample), Rig(vals, kind, sample, clean=True)
    a.settle(6)
    b.settle(6)
    pa, pb = a.passes(), b.passes()
    ours = a.e.r32(WAVE) & 0xFFFFFFFF == sym["wtwave_vt"]
    da, db = depth(a, 0, 1), depth(b, 0, 1)
    none = shape_pts(a, a.cell, 0, 8)[0] == 0
    check(f"{name}: pad_shape_points says SHAPE_NONE; our vtable in place, both passes byte-identical to stock's, the "
          f"partial pass {da} B deep as stock's ({db} B)", none and ours and pa == pb and da == db,
          (none, ours, pa[0] == pb[0], pa[1] == pb[1], da, db))
    if name == "sample pad":
        sample_pair, smp, smp_clean = pa, a, b
check("...and the sample pad has a waveform (stock's tiles, cyan)", sample_pair[1].count(7) > 1000)

# ---- 3. the decider: its own frame, and both of its exits tail calls ----
CFLAGS = ["-mcpu=cortex-m7", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-d16", "-Os", "-ffreestanding", "-nostdlib",
          "-fno-builtin", "-Wall", "-Wextra", "-Werror", "-Isrc", "-DB2_ID=0", "-DB2LOAD_WRITE=1", "-fstack-usage", "-c"]
os.makedirs("out/su", exist_ok=True)
res = subprocess.run(["arm-none-eabi-gcc", *CFLAGS, "-o", "out/su/wtwave.o", "src/wavetable/wtwave.c"], capture_output=True, text=True)
su = {l.split("\t")[0].split(":")[-1]: (int(l.split("\t")[1]), l.split("\t")[2].strip())
      for l in open("out/su/wtwave.su").read().splitlines()} if res.returncode == 0 else {}
info("-fstack-usage, wtwave.c: " + ", ".join(f"{k} {v[0]} B ({v[1]})" for k, v in sorted(su.items())))
check("-fstack-usage: wtwave_draw's frame is small and static (the points live in wtwave_paint's)",
      su.get("wtwave_draw", (999, ""))[0] <= 32 and su["wtwave_draw"][1] == "static" and su.get("wtwave_paint", (0,))[0] >= 512, su)
dis = subprocess.run(["arm-none-eabi-objdump", "-d", "--no-show-raw-insn", "out/cave.elf",
                      f"--start-address={sym['wtwave_draw']:#x}", f"--stop-address={sym['wtwave_vt']:#x}"],
                     capture_output=True, text=True, check=True).stdout
body = dis[dis.index("<wtwave_draw>:"):]
body = body[:body.index("<wtwave_install>:")] if "<wtwave_install>:" in body else body
calls = re.findall(r"\t(bl|blx|bx|b|b\.n|b\.w)\s+(\S+)", body)
check("wtwave_draw ends both ways in a tail call: `bx` to stock's draw after its frame is popped, `b` to wtwave_paint; its "
      "one call (bl) is pad_shape_points", [c for c in calls if c[0] == "bl"] == [("bl", f"{sym['pad_shape_points']:x}")]
      and not [c for c in calls if c[0] == "blx"] and any(c[0] == "bx" for c in calls)
      and any(c[0].startswith("b") and c[1] == f"{sym['wtwave_paint']:x}" for c in calls), calls)

# ---- 4. a ref that is not a pad: stock's ----
ext = r.make_cell(1, 4, 0x4C, wt(3, 250))          # the store EXT's id (1, 4) would land on, a Wavetable pad's settings:
check("(the store an EXT id would read, row 1's fifth, set up as a Wavetable pad: pad_shape_points draws it)",
      ext == APP + 0x1840 + 0xF0 + 4 * 0x30 and shape_pts(r, ext, 0, 8)[0] == 2)
for rid, what in ((0x0212, "a sequence's ref (kind 2 in bits 8..12)"), (0x0112, "kind 1"), (0x0014, "EXT (col 4)")):
    r.e.uc.mem_write(WAVE + 0x38, struct.pack("<H", rid))
    ours = r.draw(0, 1)
    r.e.w32(WAVE, WAVE_VT)
    theirs = r.draw(0, 1)
    r.e.w32(WAVE, sym["wtwave_vt"])
    check(f"widget id {rid:#06x}, {what}: stock's draw, byte for byte (not pad (1, 2)'s table)", ours == theirs)
r.e.uc.mem_write(WAVE + 0x38, struct.pack("<H", 0x12))
r.e.uc.mem_write(ext, bytes(0x30))                 # (that store empty again)

# ---- 5. live turns: the next frame shows them ----
rd.set(P_WT_POS, 900)
rd.msg(0x66)                                       # (the app sends it after every set: the bottom knobs follow on it)
rd.frame()
dream90 = rd.passes()[1]
check("Position 60 % -> 90 % (the pad's store, as the pad page's knob leaves it): the next frame differs",
      widget(dream90) != widget(partd))
r.set(P_WT_POS, 900)
r.msg(0x66)
r.frame()
strings90 = r.passes()[1]
rd.set(P_WT, 3)
rd.msg(0x66)
rd.frame()
mid = rd.passes()[1]
check("Wave Dream -> Strings: the next frame shows the name and the Position only, while the GUI draws the new table",
      plot(mid).count(17) == 0 and plot(mid).count(7) == 0 and widget(mid)[:20 * W].count(15) > 50)
rd.settle()
check("...and once the real chain has drawn it, the frame of a Strings pad at 90 % (pixel for pixel)",
      widget(rd.passes()[1]) == widget(strings90))
r.set(P_WT_POS, 250)
r.msg(0x66)
r.frame()

# ---- 6. the tables taken back (a project load), a rescue under way: nothing read ----
MGR = 0x2401F508
steps = []
r.e.stub(0x08092F5C, lambda: (steps.append(1), r.e.w32(MGR + 0x120, r.e.r32(MGR + 0x120) + 1)))
r.e.w32(MGR + 0x120, 0)
r.e.w32(MGR + 0x124, 1)
r.e.uc.mem_write(MGR + 0x20, struct.pack("<IBBH", 0, 0x22, 0, 0))
for _ in range(4):
    r.e.call("file_step", MGR, count=50_000_000)
    r.e.w32(AUDIO_BLOCKS, r.e.r32(AUDIO_BLOCKS) + 5)
gone = r.passes()[1]
check("a project load takes the tables back (the disk task's file step, the GUI out of its read): the screen shows the "
      "name and the Position only", steps and not any(r.cache()[2]) and plot(gone).count(17) == 0 and plot(gone).count(7) == 0
      and widget(gone)[:20 * W].count(15) > 50, (steps, r.cache()))
r.e.call("file_step", MGR, count=50_000_000)       # the ring empty: the hold ends
r.settle()
check("...the GUI draws the table again afterwards and the screen is as before", r.passes()[1] == part25)
r.e.uc.mem_write(RESCUING, b"\1")
resc = r.passes()[1]
r.e.uc.mem_write(RESCUING, b"\0")
check("a rescue under way (wt_heap.rescuing): nothing read, name and Position only", plot(resc).count(17) == 0
      and plot(resc).count(7) == 0)

# ---- 7. Position at its ends ----
for pm in (0, 1, 999, 1000):
    r.set(P_WT_POS, pm)
    r.frame()
    p = r.passes()[1]
    txt = {0: "0.0%", 1: "0.1%", 999: "99.9%", 1000: "100.0%"}[pm]
    check(f"Position {txt}: the cycle drawn ({plot(p).count(7)} px of 7) and the waterfall, pixel for pixel the "
          "reference picture", plot(p).count(7) > 500 and plot(p).count(17) > 1500 and plot(p) == ref_band(r, strings, pm))
r.set(P_WT_POS, 250)
r.msg(0x66)
r.frame()

# ---- 8. the table overwritten under the draw (a block reused): only our colours, only inside the widget ----
slot = r.cache()[0].index(2)
blk = r.cache()[2][slot]
saved = bytes(r.e.uc.mem_read(blk, 162816))
hit = [0]


def scramble(uc, a, s, _):
    if hit[0] == 3:                                # after the peak pass has begun: the scale no longer holds
        uc.mem_write(blk, bytes([0x00, 0x80]) * (162816 // 2))
    hit[0] += 1


h = r.e.uc.hook_add(UC_HOOK_CODE, scramble, begin=sym["wt_table_in"], end=sym["wt_table_in"])
torn = r.passes()[1]
r.e.uc.hook_del(h)
r.e.uc.mem_write(blk, saved)
check("a table overwritten with -32768 in the middle of a pass: nothing outside the widget, only palette 0 / 3 / 7 / 8 / "
      "14 / 15 / 17 inside it", torn[:WIDGET_ROW0 * W] == part25[:WIDGET_ROW0 * W]
      and set(widget(torn)) <= {0, 3, 7, 8, 14, 15, 17}, sorted(set(widget(torn))))

# ---- 9. bank 2's lookup of the CYBERBOX block, against bank 1's, on the same memory; its constants ----
e = r.e


def both():
    e.call("j3_block")
    one = e.uc.reg_read(UC_ARM_REG_R0)
    e.call("j3_block_b2")
    return one, e.uc.reg_read(UC_ARM_REG_R0)


J3_BYTES = 0x5D70                                    # j3.h: the J3 block (0x5C70 before 2.13's macros; 0x5710 before the macros; 0x5700 before the title bar readout's peaks; 0x4670 before the Waveform screen's kept layers; 0x4650 before the title bar readout; 0x4210 before the SEQ source and MOD page rows; 0x4010 before the MOD sequences' 0x200; (0x7e0 before the Oscillator's voice slots, 0x9f0
                                                     # before the empty pad screen's buttons, 0xb30 before the FX sends',
                                                     # 0xc80 before FX3 / FX4, 0x3e80 before FX3 / FX4's send modulation)
cases = {"as booted": lambda: None,
         "check word wrong": lambda: e.w32(0x38800F74, 0),
         "master block under SDRAM": lambda: (e.w32(0x38800F70, 0x24000000), e.w32(0x38800F74, 0x24000000 ^ 0x5052534D)),
         "master block too high for its size": lambda: (e.w32(0x38800F70, 0xC3FC0000), e.w32(0x38800F74, 0xC3FC0000 ^ 0x5052534D)),
         "CYBERBOX pointer 0": lambda: e.w32(MASTER + 0x56800 + 0x3E104, 0),
         "CYBERBOX pointer garbage": lambda: e.w32(MASTER + 0x56800 + 0x3E104, 0x12345678),
         "CYBERBOX pointer at the last place it fits": lambda: e.w32(MASTER + 0x56800 + 0x3E104, 0xC4000000 - J3_BYTES),
         "CYBERBOX pointer a word past it": lambda: e.w32(MASTER + 0x56800 + 0x3E104, 0xC4000000 - J3_BYTES + 4)}
answers = {}
for name, setup in cases.items():
    e.w32(0x38800F70, MASTER)
    e.w32(0x38800F74, MASTER ^ 0x5052534D)
    e.w32(MASTER + 0x56800 + 0x3E104, J3)
    setup()
    answers[name] = both()
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
check("bank 2's j3_block_b2 answers as bank 1's j3_block (master.c + j3.c) on " + ", ".join(cases),
      all(a == b for a, b in answers.values()) and answers["as booted"][0] == J3 and answers["check word wrong"][0] == 0
      and answers["CYBERBOX pointer at the last place it fits"][0] and not answers["CYBERBOX pointer a word past it"][0],
      {k: (hex(a), hex(b)) for k, (a, b) in answers.items()})
e.uc.mem_write(0x580244E0, bytes(4))
e.call("j3_block_b2")
off = e.uc.reg_read(UC_ARM_REG_R0)
check("backup SRAM's clock off: bank 2 reads nothing (it cannot switch it on: od.c bkp_enable is bank 1's)", off == 0)
e.uc.mem_write(0x580244E0, struct.pack("<I", 1 << 28))
master_c, j3_h, j3_c, padshape_c = (open(paths.source(f)).read() for f in ("master.c", "j3.h", "j3.c", "padshape.c"))
grab = lambda text, name: re.search(rf"#define {name}\s+(.+?)(?:\s*/\*|$)", text, re.M).group(1).strip()
check("its constants are master.c's and j3.h's: PRISM_MEM / PRISM_CHECK / PRISM_KEY, PRISM_BYTES + EXTRA_BYTES, "
      "J3_PTR_OFFSET (one definition, j3.c uses it), J3_BYTES",
      grab(master_c, "PRISM_MEM") == grab(padshape_c, "PRISM_MEM") and grab(master_c, "PRISM_CHECK") == grab(padshape_c, "PRISM_CHECK")
      and grab(master_c, "PRISM_KEY") == grab(padshape_c, "PRISM_KEY")
      and grab(padshape_c, "MASTER_BYTES") == f"({grab(master_c, 'PRISM_BYTES')} + {grab(master_c, 'EXTRA_BYTES')})"
      and "#define J3_PTR_OFFSET" not in j3_c and "J3_PTR_OFFSET" in j3_c and "J3_PTR_OFFSET" in padshape_c
      and "J3_BYTES" in padshape_c and "#include \"core/j3.h\"" in padshape_c,
      (grab(master_c, "PRISM_MEM"), grab(padshape_c, "MASTER_BYTES")))

# ---- 10. bank 2 not live: no swap ----
nb = Rig(wt(3, 250))
nb.e.uc.mem_write(0x08100000, bytes(16))
nb.e.meter_up()
nb.settle(3)
check("bank 2 not live: the widget keeps stock's vtable, and its plot is stock's empty pad (the corner labels stay stock's "
      "grey too: wavelabel.c is bank 2's)", nb.e.r32(WAVE) & 0xFFFFFFFF == WAVE_VT and plot(nb.passes()[1]) == plot(cpart))

# ---- 11. no cave code from the widget's draw; what a pass costs; its stack ----
ran = {}
h = r.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: ran.__setitem__(a, 1), begin=0x08000000, end=0x081FFFFF)
r.e.uc.ctl_flush_tb()
r.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
r.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
r.e.call(sym["wtwave_draw"], WAVE, DC, count=50_000_000)
r.e.uc.hook_del(h)
r.e.uc.ctl_flush_tb()
CAVE_LO, CAVE_HI = 0x080F1E78, 0x08100000
dead = ((0x08095328, 0x08095328 + 0x5E8), (0x08096754, 0x08096754 + 0x380))


def fill_hook(rr):
    """the cave instructions of stock's rect fill hook (dfill.c: bl @0x0808f95e -> rename_thunk.S's dispatcher ->
    b2_live), one call on the same surface: the only cave code a stock fill under wtwave_draw may run"""
    got = {}
    hh = rr.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: got.__setitem__(a, 1), begin=CAVE_LO, end=CAVE_HI - 1)
    rr.e.uc.ctl_flush_tb()
    rr.e.uc.mem_write(SURF + 0x40, struct.pack("<6H", 0, 0, 2, 2, 0, 0))
    if "dfill" in rr.e.sym:
        rr.e.call(rr.e.sym["dfill"], 0x24001FAC, 0, SURF + 0x40, SURF, count=5_000_000)
    rr.e.uc.hook_del(hh)
    rr.e.uc.ctl_flush_tb()
    return set(got)


hook_cave = fill_hook(r)
check("wtwave_draw runs no cave (or DEAD1 / DEAD2) instruction but the stock fills' hook (dfill.c): bank 2 and stock "
      "only", ran and not [a for a in ran if (CAVE_LO <= a < CAVE_HI and a not in hook_cave) or
                           any(lo <= a < hi for lo, hi in dead)])
c_ours, c_stock, c_smp = cost(r, 0, 1), cost(cl, 0, 1), cost(smp_clean, 0, 1)
info(f"instructions, partial pass of the whole view: Wavetable pad {c_ours}, stock's empty pad {c_stock} (+{c_ours - c_stock}), "
     f"stock's sample pad {c_smp}")
check("a Wavetable pad's partial pass stays under 1.2 M instructions (~2.5 ms at 480 MHz; a GUI frame is 16.7 ms)",
      c_ours < 1_200_000, c_ours)
d_ours, d_stock = depth(r, 0, 1), depth(cl, 0, 1)
info(f"stack of the partial pass: Wavetable pad {d_ours} B, stock's empty pad {d_stock} B")
check("a Wavetable pad's partial pass: under 1 KB more stack than stock's", d_ours - d_stock < 1024, (d_ours, d_stock))

# ---- 12. the themes: the faint frames against the background on each (src/theme/theme_palettes.inc) ----
pal_stock = list(struct.unpack_from("<34I", stock, 0x080F1D80 - BASE))
inc = open("src/theme/theme_palettes.inc").read()
names = re.findall(r'"([^"]+)"', inc[inc.index("theme_names"):inc.index("};")])
words = [int(w, 16) for w in re.findall(r"0x([0-9a-f]{8})u", inc[inc.index("theme_palettes"):])]
themes = {"Stock": pal_stock, **{names[1 + i]: words[34 * i:34 * (i + 1)] for i in range(len(names) - 1)}}


def lum(argb):
    c = [((argb >> s) & 255) / 255 for s in (16, 8, 0)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def ratio(a, b):
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


rows = {n: (ratio(p[17], p[8]), ratio(p[16], p[8]), ratio(p[7], p[8])) for n, p in themes.items()}
info("contrast against the background (8), WCAG ratio: " + "; ".join(f"{n}: 17 {a:.1f}:1, 16 {b:.1f}:1, 7 {c:.1f}:1"
                                                                    for n, (a, b, c) in rows.items()))
check(f"palette 17 (the faint frames) reads on all {len(themes)} themes (3:1 or better against 8) - 16 would not on "
      "every one", len(themes) == 4 and all(a >= 3.0 for a, _, _ in rows.values()) and min(b for _, b, _ in rows.values()) < 1.5
      and all(c >= 3.0 for _, _, c in rows.values()), rows)


# ---- 13. an OSCILLATOR pad (P_OSC; its settings through wt_voice.c wt_pad_osc, its points from osc_dsp.c
# osc_shape_points): the Shape's name, no Position, no faint frames, the one cycle bright across the plot ----
def clip(v, hi):
    return 0 if v < 0 else hi if v > hi else v


def osc_params(rows):
    """an Oscillator pad's settings the way wt_voice.c's note start read them before wt_pad_osc (test_wtshape.py holds
    the two the same): struct osc_params' first six bytes, or None for a pad that is not one"""
    g = lambda pid: rows.get(pid, 0)
    if g(P_MODE) != 0 or g(P_MULTISAM) or not g(P_OSC):
        return None
    sync = clip(g(P_SYNC), 71)
    return (clip(g(P_OSC), 255), clip(g(P_WIDTH), 95), (clip(g(P_SUB), 1000) + 5) // 10, sync + 9 if sync else 0,
            (clip(g(P_FM), 1000) + 5) // 10, clip(g(P_RATIO), 10))


def osc_ref(e, p, n):
    """n points of the ARM build's osc_shape_cycle for p (detune and seed 0) x 32767, rounded half away from 0, clamped"""
    k = max(n, 2)
    e.uc.mem_write(SCRATCH + 0x3100, bytes(p) + bytes(6))
    e.call("osc_shape_cycle", SCRATCH + 0x3100, SCRATCH + 0x3200, k, count=20_000_000)
    y = np.frombuffer(bytes(e.uc.mem_read(SCRATCH + 0x3200, 4 * k)), np.float32)[:n]
    v = (y * np.float32(32767)).astype(np.float64)
    return [int(x) for x in np.clip(np.sign(v) * np.floor(np.abs(v) + 0.5), -32767, 32767)]


def ref_band_osc(rig, pts):
    """an Oscillator pad's plot band drawn the plain way: no layers, so no waterfall - the one cycle, 2 px in 7, across
    the whole band (its depth 0), at its own scale (its largest point)"""
    r = struct.unpack("<4i", rig.e.uc.mem_read(WAVE + 4, 16))
    buf = bytearray([8]) * (W * H)
    peak = max(abs(v) for v in pts)
    peak = 32767 if peak < 256 else peak
    y0, h = r[1] + 20, 107
    half = (h - 2) // 2
    mid, top, bot, q, yp = y0 + half, min(y0 + h - 1, H - 1), max(y0, 0), ((half - 2) << 16) // peak, 0
    for i, p in enumerate(pts):
        y = mid + ((p * q) >> 16)
        lo, hi = (yp if i and yp < y else y), (yp if i and yp > y else y) + 1
        yp, lo, hi, x = y, max(lo, bot), min(hi, top), r[0] + i
        if x >= W or lo > hi:
            continue
        for yy in range(lo, hi + 1):
            buf[(H - 1 - yy) * W + x] = 7
    return plot(bytes(buf))


def bl_line(rig):
    """the bottom-left knob's line (wtknob.c: "Wave: <table>" / "Shape: <shape>")"""
    return bytes(rig.e.uc.mem_read(VIEW + 0x950 + 0xF4 + 0x31, 0x20)).split(b"\0")[0].decode()


def ref_name(rig, name):
    """where wtwave.c puts the name: stock's 6 x 8 font (its pointer at 0x240000d0) doubled, centred, its lower left 21
    px under the widget's top -> (its pixels as (x, PNG row), its box x0, x1, row0, row1)"""
    font = bytes(rig.e.uc.mem_read(rig.e.r32(0x240000D0) & 0xFFFFFFFF, 0x60 * 8))
    r = struct.unpack("<4i", rig.e.uc.mem_read(WAVE + 4, 16))
    x0, y = r[0] + (r[2] - 12 * len(name)) // 2, r[1] + r[3] - 21
    px = set()
    for i, ch in enumerate(name):
        g = font[(ord(ch) - 0x20) * 8:(ord(ch) - 0x20) * 8 + 8]
        for row in range(8):
            for c in range(6):
                if g[row] & (0x80 >> c):
                    px |= {(x0 + 12 * i + 2 * c + dx, H - 1 - (y + 2 * (7 - row) + dy)) for dx in (0, 1) for dy in (0, 1)}
    return px, (x0, x0 + 12 * len(name), H - 1 - (y + 15), H - y)


def code_hits(rig, names, fn):
    hits = {nm: 0 for nm in names}
    hs = [rig.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _, nm=nm: hits.__setitem__(nm, hits[nm] + 1),
                            begin=sym[nm] & ~1, end=sym[nm] & ~1) for nm in names]
    rig.e.uc.ctl_flush_tb()
    fn()
    for h in hs:
        rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return hits


def pos_area(buf):
    """where the Position goes (under the plot, between the corner labels): PNG rows 222..237, columns 90..229"""
    return bytes(buf[y * W + x] for y in range(H - 18, H - 2) for x in range(90, 230))


check("(a Wavetable pad's Position is the bottom-right knob's line now: none in 7 in that area)", 7 not in pos_area(part25))
ro = Rig(OSC_ROWS)                                   # an empty Oscillator pad (no file)
co = Rig(OSC_ROWS, clean=True)
fo = ro.settle(4)
co.settle(2)
check(f"an empty Oscillator pad: our vtable, a partial pass every frame as stock's ({fo}), and no table taken from the heap",
      ro.e.r32(WAVE) & 0xFFFFFFFF == sym["wtwave_vt"] and all(f[1] == 1 for f in fo) and not any(ro.cache()[2])
      and ro.e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0, (fo, ro.cache()))
osc_wave, bad_osc = {}, []
for label, rows in OSC_SETS:
    for pid, v in {**OSC_ROWS, **rows}.items():
        ro.set(pid, v)
        co.set(pid, v)
    ro.msg(0x66)                                    # (the app's, after a set: the bottom knobs read the store on it)
    co.msg(0x66)
    ro.frame()
    full_o, part_o = ro.passes()
    cfull_o, cpart_o = co.passes()
    osc_wave[label] = (full_o, part_o)
    p = osc_params({**OSC_ROWS, **rows})
    got, pts = shape_pts(ro, ro.cell, 0, 320)
    ref = osc_ref(ro.e, p, 320)
    name = SHAPE_NAMES[p[0]]
    px, (x0, x1, y0, y1) = ref_name(ro, name)
    drawn = {(x, y) for y in range(y0, y1) for x in range(x0, x1) if part_o[y * W + x] == 15}
    pl = plot(part_o)
    ok = (got == 2 and pts == ref, full_o == cfull_o, part_o[:WIDGET_ROW0 * W] == cpart_o[:WIDGET_ROW0 * W],
          pl == ref_band_osc(ro, ref), 17 not in pl and pl.count(7) > 400,
          bool(px - drawn) and bl_line(ro) == "Shape: " + name, 7 not in pos_area(part_o),
          set(widget(part_o)) <= {0, 3, 7, 8, 14, 15})
    check(f"Oscillator {label}: pad_shape_points gives the reference's 320 points (the ARM osc_shape_cycle x 32767); the "
          f"full pass and everything outside the widget stock's; the plot band pixel for pixel the reference picture (the "
          f"one cycle, 2 px in 7, no waterfall: {pl.count(7)} px of 7, none of 17); the name {name!r} on the bottom-left "
          f"knob's line, not drawn again over the plot (the top knobs are Width / Sub, wtknob.c); no Position", all(ok), ok)
check("the reference's picture of every setting differs from every other's (the plot follows the settings)",
      len({plot(osc_wave[k][1]) for k, _ in OSC_SETS}) == len(OSC_SETS))

# the info and the layers: no Position, no layers behind the cycle
ro.set(P_OSC, 3)
ro.e.uc.mem_write(STACK, struct.pack("<I", SCRATCH + 0x3000))
ro.e.call("pad_shape_points", ro.cell, 0, 0, 0, count=10_000_000)
nm_, pos_, layers_, sig_ = struct.unpack("<IiiI", ro.e.uc.mem_read(SCRATCH + 0x3000, 16))
lay = [shape_pts(ro, ro.cell, layer, 16)[0] for layer in (1, 4, 8)]
check(f"info: the name 'Triangle', Position -1 (none), 0 layers; layers 1 / 4 / 8 answer SHAPE_WAIT ({lay})",
      ro.e.cstr(nm_) == "Triangle" and pos_ == -1 and layers_ == 0 and lay == [1, 1, 1], (pos_, layers_, lay))

# with a sample on the pad: the same picture (the Oscillator plays no sample; stock's waveform is not drawn)
rs_ = Rig({**OSC_ROWS, P_OSC: 3, P_SUB: 300}, 3, True)
re_ = Rig({**OSC_ROWS, P_OSC: 3, P_SUB: 300})
rs_.settle(3)
re_.settle(3)
ps_, pe_ = rs_.passes()[1], re_.passes()[1]
check("an Oscillator pad with a sample on it (stock would draw the file's waveform there) draws the same widget as an "
      "empty one: the Triangle (its plot as at Sub 0: the top-right knob's line shows the Sub), no Position",
      widget(ps_) == widget(pe_) and plot(pe_) == plot(osc_wave["Triangle"][1]))

# live turns: Shape / Width / Sync / FM / FM Ratio change the next frame; Sub / Detune / Decay change nothing on it
for pid, v in OSC_ROWS.items():
    ro.set(pid, v)
ro.set(P_OSC, 2)
ro.set(P_WIDTH, 30)
ro.frame()
turns = []
for label, pid, v in (("Shape", P_OSC, 3), ("Width", P_WIDTH, 70), ("Sync", P_SYNC, 30), ("FM", P_FM, 250),
                      ("FM Ratio", P_RATIO, 7), ("Sub", P_SUB, 800), ("Detune", P_DETUNE, 25), ("Decay", P_DECAY, 24)):
    before = widget(ro.passes()[1])
    ro.set(pid, v)
    ro.frame()
    turns.append((label, widget(ro.passes()[1]) != before))
check(f"live: a turn of Shape, then Width (on a Triangle: the same picture, as it should be), Sync, FM, FM Ratio shows on "
      f"the next frame; Sub, Detune and Decay change nothing on it {turns}",
      [t[1] for t in turns] == [True, False, True, True, True, False, False, False], turns)

# OSCILLATOR FIRST: Strings drawn and cached, then the pad's Shape set (its Wave still Strings): the Oscillator is drawn,
# and nothing of the Wavetable's is read
r.set(P_WT_POS, 250)
r.msg(0x66)
r.settle(3)
t, fr_, base = r.cache()
check("(the Wavetable pad: Strings drawn and cached)", 2 in t and fr_[t.index(2)] == 8 and base[t.index(2)], (t, fr_))
for pid, v in {P_OSC: 4, P_FM: 500, P_RATIO: 3, P_SUB: 0, P_SYNC: 0, P_WIDTH: 50}.items():
    r.set(pid, v)
r.frame()
seen = watched(r, lambda: (r.passes(), shape_pts(r, r.cell, 0, 320), shape_pts(r, r.cell, 3, 320)))
hits = code_hits(r, ("wt_table_in", "wt_table_out", "j3_block_b2"), lambda: (r.passes(), shape_pts(r, r.cell, 0, 64)))
pri = r.passes()[1]
check(f"a store with P_OSC (Sine, FM 50 % x2) AND P_WT (Strings, cached): the Oscillator's picture, the same as on an "
      f"Oscillator pad; both passes and pad_shape_points read nothing of the Wavetable's - the cache {seen[0]}, the table "
      f"{seen[1]} reads; wt_table_in / wt_table_out / j3_block_b2 run {hits}",
      plot(pri) == plot(osc_wave["Sine, FM 50 % x2"][1]) and seen == [0, 0, 0] and not any(hits.values()), (seen, hits))
r.set(P_OSC, 0)
r.frame()
check("...the Shape taken off: Strings at 25 % again, from its cached table, pixel for pixel as before",
      r.passes()[1] == part25)

# the stack and the cost of a pass, next to the Wavetable's
for pid, v in {**OSC_ROWS, P_OSC: 4, P_FM: 1000, P_RATIO: 10, P_SYNC: 71}.items():
    ro.set(pid, v)
ro.frame()
do_, co_ = depth(ro, 0, 1), cost(ro, 0, 1)
info(f"stack of the partial pass: Oscillator pad {do_} B, Wavetable pad {d_ours} B, stock's empty pad {d_stock} B; "
     f"instructions: Oscillator pad {co_} (+{co_ - c_stock} on stock's empty pad), Wavetable pad {c_ours}")
check("an Oscillator pad's partial pass: under 1 KB more stack than stock's, no deeper than a Wavetable pad's + 64 B, and "
      "under 1.2 M instructions", do_ - d_stock < 1024 and do_ <= d_ours + 64 and co_ < 1_200_000, (do_, d_ours, co_))
ran = {}
h = ro.e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: ran.__setitem__(a, 1), begin=0x08000000, end=0x081FFFFF)
ro.e.uc.ctl_flush_tb()
ro.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
ro.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
ro.e.call(sym["wtwave_draw"], WAVE, DC, count=50_000_000)
ro.e.uc.hook_del(h)
ro.e.uc.ctl_flush_tb()
hook_cave = fill_hook(ro)
check("on an Oscillator pad wtwave_draw runs no cave (or DEAD1 / DEAD2) instruction but the stock fills' hook",
      ran and not [a for a in ran if (CAVE_LO <= a < CAVE_HI and a not in hook_cave) or
                   any(lo <= a < hi for lo, hi in dead)])

# Noise holds still on the screen: frames with the audio block count, DWT CYCCNT and SysTick moved draw the same widget,
# the one drawn for Noise above (a fixed seed: nothing that moves feeds it)
for pid, v in {**OSC_ROWS, P_OSC: 5}.items():
    ro.set(pid, v)
ro.msg(0x66)
ro.frame()
moved = []
saved_ctr = {a: ro.e.r32(a) & 0xFFFFFFFF for a in (0x2400A58C, 0xE0001004, 0xE000E018)}
for blocks, cyc, tick in ((1, 12345, 777), (0x1234567, 0x89ABCDEF, 0x00FFFFFF), (0xFFFFFFFF, 3, 1)):
    ro.e.w32(0x2400A58C, blocks)
    ro.e.w32(0xE0001004, cyc)
    ro.e.w32(0xE000E018, tick)
    ro.frame()
    moved.append(widget(ro.passes()[1]) == widget(osc_wave["Noise"][1]))
for a, v in saved_ctr.items():
    ro.e.w32(a, v)
check(f"Noise holds still: with the audio block count, DWT CYCCNT and SysTick moved, every frame draws the same widget "
      f"as before {moved}", all(moved), moved)


# ---- renders: Strings 25 %, Dream 60 %, a theme, the sample pad (ours / stock) ----
def png(path, frames, pal=pal_stock, scale=3):
    import zlib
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


# ---- 13. the layers kept (wtwave.c struct wview, J3 + J3_WVIEW): a warm frame works out only the cycle at the
#          Position; its pixels are the ones a frame with nothing kept draws, at every Position and after a Wave turn ----
J3_WVIEW = 0x4680                                    # j3.h: after the title bar readout (J3_MON + 0x30; 0x20 before its peaks)
check("j3.h: J3_WVIEW right after J3_MON's 0x30, J3_WVIEW_BYTES 0x1090 (8 frames x 264 points, the key and the peak)",
      "#define J3_WVIEW (J3_MON + J3_MON_BYTES)" in open("src/core/j3.h").read()
      and "#define J3_WVIEW_BYTES 0x1090u" in open("src/core/j3.h").read())
rk = Rig(wt(3, 250))
rk.settle()
forget = lambda: rk.e.w32(J3 + J3_WVIEW, 0)
def calls(fn):
    return code_hits(rk, ["pad_shape_points"], fn)["pad_shape_points"]
forget()
n_cold = calls(lambda: rk.draw(0, 1))
key = rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
n_warm = calls(lambda: rk.draw(0, 1))
check(f"a cold partial pass keeps the 8 frames (key {key:#x} = Strings' table 3 << 16 | 8 << 12 | 264 points) with 11 "
      f"pad_shape_points calls ({n_cold}; 20 with nothing kept), a warm one makes 3 ({n_warm}: the draw's test, the info, "
      f"the cycle at the Position)", key == (3 << 16 | 8 << 12 | 264) and n_cold == 11 and n_warm == 3, (n_cold, n_warm))
same = []
for pm in (0, 1, 250, 500, 571, 999, 1000):
    rk.set(P_WT_POS, pm)
    warm = rk.draw(0, 1)
    forget()
    cold = rk.draw(0, 1)
    same.append(warm == cold and rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF == key)
check(f"Position 0 / 0.1 / 25 / 50 / 57.1 / 99.9 / 100 %: the warm partial pass byte for byte the cold one {same}", all(same))
rk.set(P_WT, 20)
rk.settle()
warm20 = rk.draw(0, 1)
k20 = rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
forget()
check(f"a Wave turn (Dream, table 20, drawn by the chain) keeps the new table's frames (key {k20:#x}); the picture the "
      "cold one's", k20 == (20 << 16 | 8 << 12 | 264) and warm20 == rk.draw(0, 1))
rk.set(P_WT, 3)
rk.settle()
check("back to Strings: the frames kept again for it, the picture the cold one's",
      rk.draw(0, 1) == (forget() or rk.draw(0, 1)) and rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF == key)
rk.e.w32(J3 + J3_WVIEW, key)
rk.e.uc.mem_write(J3 + J3_WVIEW + 8, b"\x7f" * 64)
check("(the test sees the kept points: the same key over altered points draws something else)",
      rk.draw(0, 1) != (forget() or rk.draw(0, 1)))
PSZ = next(int(l.split()[1], 16) for l in subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True,
            text=True, check=True).stdout.splitlines() if l.endswith(" wtwave_paint"))
PAINT = (sym["wtwave_paint"] & ~1, (sym["wtwave_paint"] & ~1) + PSZ)   # calls from the widget's paint only
# a layer not SHAPE_OK in the middle of a cold pass (the disk task took the table back between the info call and a
# layer's): nothing kept, the picture the one drawn with nothing kept, never stale points under a valid key
WAIT1 = {"armed": False, "hit": 0}
def psp_wait(uc, a, sz, _):
    if WAIT1["armed"] and uc.reg_read(UC_ARM_REG_R1) == 3:
        WAIT1["armed"], WAIT1["hit"] = False, WAIT1["hit"] + 1
        uc.reg_write(UC_ARM_REG_R0, 1)                               # SHAPE_WAIT
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
hw = rk.e.uc.hook_add(UC_HOOK_CODE, psp_wait, begin=sym["pad_shape_points"] & ~1, end=sym["pad_shape_points"] & ~1)
rk.e.uc.ctl_flush_tb()
rk.set(P_WT_POS, 333)
forget()
rk.e.uc.mem_write(J3 + J3_WVIEW + 8, b"\x7f" * (8 * 264 * 2))   # every kept point
WAIT1["armed"] = True
torn = rk.draw(0, 1)
k_torn = rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
rk.e.uc.hook_del(hw)
rk.e.uc.ctl_flush_tb()
forget()
check(f"layer 3 not there in a cold pass: nothing kept (key {k_torn:#x}), the picture the one with nothing kept; the "
      "next pass keeps the frames", WAIT1["hit"] == 1 and k_torn == 0 and torn == rk.draw(0, 1)
      and rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF == key, (WAIT1["hit"], hex(k_torn)))
# the same with a table kept: Strings kept (warm), then Dream (table 20) whose layer 3 is never there for the widget's
# paint (its layers 1..2 written over Strings' points), then back to Strings: the old key must not survive the torn
# fill, or Strings would be drawn from Dream's points
check("(Strings kept before the torn fill)", rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF == key)
WAIT2 = {"on": False, "hit": 0}
def psp_wait2(uc, a, sz, _):
    if WAIT2["on"] and uc.reg_read(UC_ARM_REG_R1) == 3 and PAINT[0] <= uc.reg_read(UC_ARM_REG_LR) & ~1 < PAINT[1]:
        WAIT2["hit"] += 1
        uc.reg_write(UC_ARM_REG_R0, 1)                               # SHAPE_WAIT
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
hw2 = rk.e.uc.hook_add(UC_HOOK_CODE, psp_wait2, begin=sym["pad_shape_points"] & ~1, end=sym["pad_shape_points"] & ~1)
rk.e.uc.ctl_flush_tb()
WAIT2["on"] = True
rk.set(P_WT, 20)
rk.settle()
rk.draw(0, 1)
k_t20 = rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
WAIT2["on"] = False
rk.set(P_WT, 3)
rk.settle()
back3 = rk.draw(0, 1)
k_b3 = rk.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
rk.e.uc.hook_del(hw2)
rk.e.uc.ctl_flush_tb()
forget()
check(f"Strings kept, then a Dream pass torn at layer 3: nothing kept (key {k_t20:#x}); back to Strings the picture the "
      f"one with nothing kept and Strings kept again (key {k_b3:#x})",
      WAIT2["hit"] >= 1 and k_t20 == 0 and back3 == rk.draw(0, 1) and k_b3 == key, (WAIT2["hit"], hex(k_t20), hex(k_b3)))

# a table whose largest point is in its LAST frame (table 7: frame 8 peaks at 29548, the others up to 8820; Strings
# and Dream peak in earlier frames): the kept peak must take every frame in. Away from Position 100 % (where the cycle
# drawn is the last frame itself and would hide a peak left short)
# drawn three ways: cold (fills what is kept, then draws from it), warm, and with nothing kept at all (the J3 block not
# found by the widget's paint: the plain path, every layer asked for) - the reference, as the build without the cache
# and tables 4 and 10: their largest |point| is NEGATIVE (4: +19,140 / -21,580; 10: +15,811 / -21,209): a peak that
# counted only the positive points would scale the plot differently
def peak_three_ways(t, pk_want, what):
    rt = Rig(wt(t, 0))
    rt.settle()
    NOJ = {"on": False}
    def no_j3(uc, a, sz, _):
        if NOJ["on"] and PAINT[0] <= uc.reg_read(UC_ARM_REG_LR) & ~1 < PAINT[1]:
            uc.reg_write(UC_ARM_REG_R0, 0)
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))
    rt.e.uc.hook_add(UC_HOOK_CODE, no_j3, begin=sym["j3_block_b2"] & ~1, end=sym["j3_block_b2"] & ~1)
    rt.e.uc.ctl_flush_tb()
    same_t = []
    for pm in (0, 333, 500):
        rt.set(P_WT_POS, pm)
        NOJ["on"] = True
        plain = rt.draw(0, 1)
        NOJ["on"] = False
        rt.e.w32(J3 + J3_WVIEW, 0)
        cold = rt.draw(0, 1)
        kt = rt.e.r32(J3 + J3_WVIEW) & 0xFFFFFFFF
        warm = rt.draw(0, 1)
        same_t.append(warm == cold == plain and kt == (t << 16 | 8 << 12 | 264))
    pk = rt.e.r32(J3 + J3_WVIEW + 4)
    check(f"table {t} ({what}): the cold and the warm partial pass byte for byte the one with nothing kept, at Position "
          f"0 / 33.3 / 50 % {same_t}; the kept peak {pk} (want {pk_want})", all(same_t) and pk == pk_want, (same_t, pk))
    del rt
peak_three_ways(7, 29548, "its largest point in the last frame")
peak_three_ways(4, 21580, "its largest |point| negative")
peak_three_ways(10, 21209, "its largest |point| negative, the largest positive one 15,811")

png("out/wtwave-strings25.png", [(full25, part25)])
png("out/wtwave-dream60.png", [(fulld, partd)])
for n in themes:
    if n != "Stock":
        png(f"out/wtwave-strings25-{n.replace(' ', '').lower()}.png", [(full25, part25)], themes[n])
png("out/wtwave-sample.png", [sample_pair, smp_clean.passes()])
for label in OSC_RENDERS:                          # the Oscillator: its Waveform screen, as each setting draws it
    png("out/oscwave-" + re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") + ".png", [osc_wave[label]])

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
