"""The Sequence Grid's clipboard (src/seqs/seqclip.c bank 1, src/seqs/seqclip_b2.c bank 2, the last four patches of
patches/seqfix.py, J3_SEQCLIP in src/core/j3.h) under Unicorn, on the built image: cut / copy / paste a whole sequence.

Real firmware runs for all of it, from the PATCHED image and the bank 2 this build linked (out/bank2.bin at 0x08100000):
- the app, booted as far as its cells: the cell-type table, the registry with the mod's registrations (FUN_0808c158),
  the app's constructor FUN_080973a8 and init FUN_0809a028 (20 sequences x 4 pattern layers, UNDO, the stock clip, the
  two event pools), the static constructor FUN_080b4418 (the grid knobs' order tables, which decide when stock's
  selection resets the page knob);
- the once-a-boot hook master_alloc (fault.c's instrument_boot, the delay line, the master / stretch / J3 blocks on the
  real permanent allocator FUN_0804436c; j3_alloc zeroes the J3 block), b2_live (bank 2 summed and paired), j3_block;
- the Sequence Grid view, built by stock's constructor FUN_080b4f34 and driven through its message handler FUN_080b5284:
  0x67 (every cell refreshed), 0x32 (the four knobs; the lower-right one through sc_knob, which gives its stepper the
  third and fourth positions only with the clipboard, the sc_panels hook and stock's show / hide after it), 0xfc and 0x66 as the
  app posts them (the selection echo, with stock's stepper reset through sc_reset; a changed cell's refresh);
- stock's button press / release FUN_080a3834 / FUN_080a3898 and a cell tap through fw_post FUN_080aed14, up the
  panel to the view's patched child notify (sc_child -> sc_child_b2) and on to the GUI holder's own notify
  FUN_080ab4a8, which calls the app dispatch FUN_080a1718 as on the unit (0xfc select, 0xfa tap, 0x26 the grid's
  CLR, 0x11e UNDO all run for real);
- every stock routine the three ops call: the cell FUN_08097ce8, get / set FUN_08093e9c / FUN_08093ecc, the UNDO
  snapshot FUN_08098254, the grid's CLR FUN_0809843c, the store copy FUN_08094bb2, the renumber FUN_08063c58, the
  engine sync FUN_080985a0, the store and list constructors, init, defaults and clear;
- notes added with stock's own sorted insert FUN_08063b38 (511 a layer at most: it refuses the 512th);
- the Wavetable's file-command hold, set and released by wt_fileop (bank 2) as the disk task does.
Stubbed: the engine's commands FUN_0804c59c (a parameter), FUN_0804c7e8 (drop a layer's notes), FUN_0804c798 (one
note) and FUN_0804c87c (play / stop), all recorded; the app -> GUI queue FUN_080b5758 (recorded; the test hands what
it carries, the 0xfc echo and 0x66, to the view as the GUI task would); the engine's play position FUN_08097860 (the
view's cell refresh: nothing playing); the out-of-memory hang FUN_0808a37c (raises).
Without bank 2: the same rig with bank 2's flash erased, so b2_live() really answers no.
STOCK, the reference: the same rig on the stock 3.1.9 image (JOEBOX 2's grid view, its stepper, button and child code
are stock's bytes), run in lockstep with this build's rigs through one script of every kind of input the grid takes:
the lower-right knob from stop to stop by 100 to 1200 a turn, selections on page 0 and page 1 by app (knobs' 0xfc), by
tap, by long press, by the A-D buttons and by knobs 0-2, each followed by the next detents, and the panel's stock
buttons pressed and released in overlapping orders and without a press of their own. After every step the whole state
the view keeps (each stepper's accumulator, position and count, the page shown, both panels, labels, ids, lights, the
selection, the pattern) and what reached the app and the engine are compared.
Checked: the four patch sites hold exactly the expected bytes, the ctor's stepper count is stock's, and no other patch
module touches them; ROOM_MIN keeps its 64 KB margin over BUILD_BYTES; the pages, labels, ids, clamp and PSTE light; the
stepper's count (stock's 2 until a turn sees the clipboard, then 4); COPY / CUT / PSTE / CLR / UNDO through the buttons
(settings, colour, names, notes, the destination's play state, fresh note ids, the engine's traffic, UNDO, the seqmode
tag, written with the backup domain opened by bkp_enable); the clipboard's lists on the clip / UNDO pool; all 9 mode
pairs x both step modes; 4 x 511 notes; PSTE onto the cut source and onto a playing sequence; the hold-and-turn guard on
all four buttons both ways, and a release with no press of its own; the taps; the first page's order since 2.11, SAVE, LOAD,
UNDO, OFF, from its first showing on (sc_load_label), CLR on the clipboard's page alone; LOAD, the button stock leaves blank
(id 0): its release there and only there (one of its own press, on the grid) asks saveload_ui.c's slu_seq_browser (observed and
answered here; test_saveload_ui.py has the rest) for the selected cell, its id 0 still going where stock's blank sends
it; SAVE asking slu_grp_save for the grid on its release and only there; the fourth page (2.11), three blanks and COLOR: its
texts and ids, COLOR asking slu_color for the selected cell, the blanks nothing, no op of another page on the same button
(test_grpui.py, test_colmenu.py have the rest); the refusals (empty clipboard, Wavetable
hold, room, a cell off the grid, another screen); the event pools; a J3 block re-taken over stale SDRAM. Against STOCK,
step for step: without bank 2 and with bank 2 but no J3 block, everything (the knob's two positions and its clamp, every
selection's reset, the buttons in any order); with the clipboard, pages 0 and 1 (all but the turns past A-D, which reach
the clipboard page) and the stock buttons' overlapping touches (UNDO, OFF and the one of id 0, each where its rig has it; CLR,
which is on the clipboard page here, against stock's in the held ones); a stock button's touches while another is held through
a relabel (page 0 <-> page 2 <-> page 3), after a press whose release was lost, and a release with no press after a relabelled
one, against stock's rig given the same stock touches. The clipboard page against this build with the knob's three
sites as they were before (every position's count at the ctor, 3 then and 4 now, the reset NOP'd): the same, from a view's first turn on. The J3 block
gone while the clipboard page is shown (a state the unit never reaches): a selection still gets stock's reset.
NOT run: hardware; drawing (test_padcolour.py draws the grid's cells); a project load or save between COPY and PSTE
(the clipboard is meant to survive one); a real reboot (only j3_alloc over stale SDRAM); the engine's side of the
messages, e.g. a pasted sequence that is playing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import importlib
import os
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

from emu import ARGS, BASE, RET, STACK, Emu

sys.path.insert(0, "patches")
from thumb import bl, symbols, word  # noqa: E402

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
img = open(IMG, "rb").read()
stock = open(STOCK, "rb").read()

APP, ENGINE = 0x24020088, 0x2400A9C0
HEAP_TOP, PERM_LOW, HEAP_HEAD = 0x24000088, 0x2400008C, 0x24002E7C
REF_VT, TAG = 0x080EAF38, 0x080CFBA4
UNDO, UNDO_ID, DIRTY, SCREEN = APP + 0xE868, APP + 0xE91C, APP + 0x8CC4, APP + 0x8CA4
SEQ_POOL, CLIP_POOL = APP + 0x8A7C, APP + 0xE978          # the sequences' event pool; the clip / UNDO / scratch one
SEQMODE_TAG = 0x388006F4                                  # seqmode.c's backup-SRAM tag
RCC_AHB4ENR, BKPRAMEN, PWR_CR1, DBP = 0x580244E0, 1 << 28, 0x58024800, 1 << 8   # od.c's bkp_enable sets both
BANK2 = 0x08100000
OBJ = 0x70000000                                          # the test's own objects: the view and what feeds it
VIEW, MSG, HOLDER, TOUCH, LINE, MGR, SCR = (OBJ, OBJ + 0x10000, OBJ + 0x10100, OBJ + 0x10400, OBJ + 0x10500,
                                            OBJ + 0x10600, OBJ + 0x11000)
P0, P1, STEP, SHOWN, SEL = VIEW + 0x3D5C, VIEW + 0x4010, VIEW + 0x1AE0, VIEW + 0x1AF8, VIEW + 0x1A90
TOP2BOT = (0x214, 0xD4, 0x174, 0x34)                     # panel 0x3d5c's buttons, top to bottom on screen
B_CUT, B_COPY, B_PSTE, B_CLR2 = TOP2BOT                  # page 2
B_SAVE, B_LOAD, B_UNDO, B_OFF = TOP2BOT                  # page 0 (2.11)
S_BLANK, S_UNDO, S_CLR, S_OFF = TOP2BOT                  # stock's page 0, and this build's without bank 2
B_COLOR = 0x34                                           # page 3
OURS = {"blank": B_LOAD, "UNDO": B_UNDO, "OFF": B_OFF}   # the buttons both have, by name ("blank": id 0)
STOCKS = {"blank": S_BLANK, "UNDO": S_UNDO, "CLR": S_CLR, "OFF": S_OFF}
AD = {n: P1 + 0x34 + 0xA0 * k for k, n in enumerate("DCBA")}   # panel 0x4010's buttons (ids 0x18f..0x18c)
ID_CUT, ID_COPY, ID_PSTE = 0x1F5, 0x1F6, 0x1F7
PADS, KEYS, MIDI = 0, 1, 2
P_STEPMODE, P_MODE, P_MODE_ENGINE, P_PLAYING, P_LAYER = 0x88, 0xB7, 0xB8, 0xBE, 0xC0
IDENT = (0x181, 0x185, 0x187, 0x18A)                     # Color and the three name words


def define(src, name):
    m = re.search(rf"#define\s+{name}\s+(.+?)(?:/\*|$)", src, re.M)
    return m.group(1).strip()


def cexpr(src, name):
    """a #define of src as a number: hex / decimal literals and the other defines it names"""
    text = define(src, name)
    text = re.sub(r"\b(0x[0-9a-fA-F]+|\d+)u\b", r"\1", text)
    text = re.sub(r"\b([A-Z_][A-Z0-9_]+)\b", lambda m: str(cexpr(src, m.group(1))), text)
    return eval(text, {})


J3H, WTH, B2C = open("src/core/j3.h").read(), open("src/wavetable/wt_voice.h").read(), open("src/seqs/seqclip_b2.c").read()
J3_SEQCLIP, J3_BYTES = cexpr(J3H, "J3_SEQCLIP"), cexpr(J3H, "J3_BYTES")
WT_HOLD = cexpr(J3H, "J3_WT") + cexpr(WTH, "WTA_HEAP")   # struct wt_heap's first byte: hold
BUILD_BYTES, ROOM_MIN = cexpr(B2C, "BUILD_BYTES"), cexpr(B2C, "ROOM_MIN")
SC_BUILT, SC_FULL, SC_SRC, SC_PRESS = 0xB0, 0xB1, 0xB4, 0xB6   # struct sc after st[4][0x2c]

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def cid(row, col):
    return 0x100 | row << 4 | col


def ecell(cell):
    """the engine's cell number for a sequence id (FUN_080985a0)"""
    return ((cell >> 8) & 0x1F) << 16 | ((cell >> 4) & 0xF) << 8 | (cell & 0xF)


def decode_bl(image, addr):
    h1, h2 = struct.unpack_from("<HH", image, addr - BASE)
    if h1 >> 11 != 0b11110 or h2 >> 14 != 0b11 or not h2 & 0x1000:
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    imm = (s_ << 24) | ((1 - (j1 ^ s_)) << 23) | ((1 - (j2 ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 25) if s_ else imm)


class Rig:
    """The patched image's app booted, the boot hook run, the Sequence Grid view built by stock on top of it, with the
    GUI holder's notify as its parent. bank2=False: bank 2's flash erased, as on a unit given BLACKBOX.bin alone.
    image=STOCK: the same on the stock 3.1.9 image (no boot hook, no J3 block): the reference."""

    def __init__(self, bank2=True, image=IMG):
        e = self.e = Emu(image, ELF)
        self.stock = image == STOCK
        for a, n in ((0xC0000000, 0x4000000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x20000000, 0x20000),
                     (0x30000000, 0x48000), (0x38000000, 0x10000), (0x50003000, 0x1000), (OBJ, 0x20000)):
            e.uc.mem_map(a, n)
        data = open(image, "rb").read()
        e.uc.mem_write(0x24000000, data[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's initialised data
        if not bank2:
            e.uc.mem_write(BANK2, b"\xff" * 0x100000)
        self.unmapped = []
        e.uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._unmapped)
        self.b2_ran = []
        if not bank2:
            e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, _: self.b2_ran.append(a) if len(self.b2_ran) < 8 else None,
                          begin=BANK2, end=BANK2 + 0xFFFFF)
        self.log, self.posts, self.raw_posts, self.arrived, self.perm = [], [], [], [], []
        self.queues = set()           # every queue the app -> GUI posts went to (stock's own and the clipboard's)
        self.tag_writes = []          # (value, BKPRAMEN on, DBP set) at every write of seqmode's tag: on the unit a
                                      # write while the backup domain is locked (DBP clear) is dropped

        def tag_write(uc, access, addr, size, value, _):
            rcc, pwr = struct.unpack("<I", uc.mem_read(RCC_AHB4ENR, 4))[0], struct.unpack("<I", uc.mem_read(PWR_CR1, 4))[0]
            self.tag_writes.append((value, bool(rcc & BKPRAMEN), bool(pwr & DBP)))
        e.uc.hook_add(UC_HOOK_MEM_WRITE, tag_write, begin=SEQMODE_TAG, end=SEQMODE_TAG + 3)
        self.loads = []               # LOAD's requests: slu_seq_browser(view, cell), answered here
        if bank2 and not self.stock and "slu_seq_browser" in e.sym:
            e.stubs[e.sym["slu_seq_browser"] & ~1] = lambda: (self.loads.append((e.arg(0), e.arg(1))), e.ret(0))
        self.saves = []               # SAVE's: slu_grp_save(view, grid)
        if bank2 and not self.stock and "slu_grp_save" in e.sym:
            e.stubs[e.sym["slu_grp_save"] & ~1] = lambda: (self.saves.append((e.arg(0), e.arg(1))), e.ret(0))
        self.colors = []              # the fourth page's COLOR: slu_color(view, cell)
        if bank2 and not self.stock and "slu_color" in e.sym:
            e.stubs[e.sym["slu_color"] & ~1] = lambda: (self.colors.append((e.arg(0), e.arg(1))), e.ret(0))
        self.lay = STOCKS             # where the first page has its buttons (first() below)
        self.b2_entries = []          # sc_child_b2 / sc_relabel_b2 entered (bank 2 live)
        if bank2 and not self.stock:
            for n in ("sc_child_b2", "sc_relabel_b2"):
                a = e.sym[n] & ~1
                e.uc.hook_add(UC_HOOK_CODE, lambda uc, a_, size, _, n=n: self.b2_entries.append(n), begin=a, end=a)

        def param():
            sp = e.uc.reg_read(UC_ARM_REG_SP)
            self.log.append(("param", e.arg(1), e.arg(2), e.arg(3) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFF))
            e.ret(0)

        def note():
            ev = struct.unpack("<BBHIIIHHI", bytes(e.uc.mem_read(e.arg(2), 0x18)))[3:8]
            self.log.append(("note", e.arg(1), e.r32(e.uc.reg_read(UC_ARM_REG_SP)) & 0xFF, ev))
            e.ret(0)

        def post():
            m = bytes(e.uc.mem_read(e.arg(1), 0x18))
            self.posts.append(struct.unpack_from("<H", m, 0) + struct.unpack_from("<H", m, 8) + struct.unpack_from("<I", m, 12))
            self.raw_posts.append(m)
            self.queues.add(e.arg(0))
            e.ret(0)

        def oom():
            raise RuntimeError("out of permanent SDRAM: FUN_0804436c's hang")

        def not_playing():
            e.uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100))
            e.ret(0)

        e.stubs[0x0804C59C] = param
        e.stubs[0x0804C7E8] = lambda: (self.log.append(("drop", e.arg(1), e.arg(3) & 0xFF)), e.ret(0))
        e.stubs[0x0804C798] = note
        e.stubs[0x0804C87C] = lambda: (self.log.append(("play", e.arg(1), e.arg(2), e.arg(3))), e.ret(0))
        e.stubs[0x080B5758] = post
        e.stubs[0x0808A37C] = oom
        e.stubs[0x08097860] = not_playing
        # observers, the real code runs: what reaches the app dispatch, and the permanent allocations
        e.stubs[0x080A1718] = lambda: self.arrived.append((e.r16(e.arg(1)), e.r16(e.arg(1) + 8)))
        e.stubs[0x0804436C] = lambda: self.perm.append(e.arg(0))
        # ---- boot ----
        e.w32(HEAP_TOP, 0xC4000000)
        e.w32(PERM_LOW, 0xC0000000)
        e.w32(HEAP_HEAD, 0)
        self.call(0x08094C64)
        self.call(0x0808E4E8)
        e.uc.mem_write(0x24030000, bytes(0x100))
        self.call(0x0808C158, 0x24030000)
        self.call(0x080973A8, APP)
        self.call(0x0809A028, APP)
        self.call(0x080B4418)                          # the grid knobs' order tables (a static constructor: the reset
                                                       # handler runs it from the list at 0x080cab80)
        self.perm.clear()
        if self.stock:
            self.master = self.j3 = self.clip = 0
        else:
            self.call(e.sym["master_alloc"], LINE, 192000)
            e.meter_up()                               # the audio task's first wake, before any GUI work
            self.master = e.r32(0x38800F70) & 0xFFFFFFFF
            self.j3 = self.call(e.sym["j3_block"]) & 0xFFFFFFFF
            self.clip = self.j3 + J3_SEQCLIP
        self.boot_perm, self.boot_low = list(self.perm), e.r32(PERM_LOW) & 0xFFFFFFFF
        # ---- the Sequence Grid view, its parent the GUI holder (only its vtable: FUN_080ab4a8 uses nothing else) ----
        e.uc.mem_write(HOLDER, bytes(0x200))
        e.w32(HOLDER, HOLDER + 0x100)
        e.w32(HOLDER + 0x100 + 0x30, 0x080AB4A9)
        self.call(0x080B4F34, VIEW)
        e.w32(VIEW + 0x2C, HOLDER)
        e.uc.mem_write(SCREEN, b"\x2c")                # the app is on the Sequence Grid
        self.vmsg(0x67)
        self.sel(cid(0, 0))
        self.forget()

    def _unmapped(self, uc, access, addr, size, value, _):
        self.unmapped.append((hex(addr), hex(uc.reg_read(UC_ARM_REG_PC))))
        return False

    def call(self, fn, *args, count=400_000_000):
        e = self.e
        for i, v in enumerate(args):
            e.uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
        e.uc.reg_write(UC_ARM_REG_SP, STACK)
        e.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        e.uc.emu_start(fn | 1, RET, count=count)
        assert e.uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn:#x} did not return: pc {e.uc.reg_read(UC_ARM_REG_PC):#x}"
        return e.uc.reg_read(UC_ARM_REG_R0)

    def first(self):
        """the grid's first showing with bank 2: saveload_ui.c slu_install's sc_load_label, once. The mark it leaves in stock's
        UNDO copy (nothing of this project: UNDO is then ours, and does nothing) is taken off: the buttons are looked at here"""
        keep = self.e.r32(UNDO + 0x20)
        self.call(self.e.sym["sc_load_label"], VIEW - cexpr(B2C, "G_VIEW"))
        self.e.w32(UNDO + 0x20, keep)
        self.lay = OURS

    def forget(self):
        self.log.clear()
        self.posts.clear()
        self.raw_posts.clear()
        self.arrived.clear()

    # ---- the GUI side ----
    def vmsg(self, kind, a=0, k=0, d=0):
        self.e.uc.mem_write(MSG, struct.pack("<HHIHHii", kind, 0, TAG, a, 0, k, d) + bytes(4))
        self.call(0x080B5284, VIEW, MSG, count=20_000_000)

    def pump(self):
        """the GUI task: what the app posted, handed to the view"""
        for m in self.raw_posts:
            self.e.uc.mem_write(MSG, m)
            self.call(0x080B5284, VIEW, MSG, count=20_000_000)
        self.raw_posts.clear()

    def app(self, kind, cell, a=0):
        self.e.uc.mem_write(SCR, struct.pack("<HHIHHIII", kind, 0, TAG, cell, 0, 0, a, 0))
        return self.call(0x080A1718, APP, SCR)

    def sel(self, cell):
        """select a sequence as knobs 0-2 do: app message 0xfc, its echo to the view"""
        self.app(0xFC, cell)
        self.pump()

    def knob(self, d):
        self.vmsg(0x32, 0, 3, d)

    def goto(self, p):
        for _ in range(40):
            cur = self.e.r32(STEP + 0xC)
            if cur == p:
                return
            self.knob(100 if p > cur else -100)

    def to(self, p):
        """the middle of position p, in one turn of the knob"""
        self.knob(p * 400 + 200 - self.e.r32(STEP))

    def press(self, b):
        """a touch going down on a button (stock's own handler FUN_080a3834; it posts type 1, then counts the touch)"""
        self.e.uc.mem_write(TOUCH, bytes(0x40))
        self.call(0x080A3834, b, TOUCH, 0, count=5_000_000)

    def release(self, b):
        """a touch going up (FUN_080a3898: it posts type 2 with the id the button has NOW; the op runs in here, 4 x 511
        notes take a few million steps)"""
        self.call(0x080A3898, b, TOUCH, 0)

    def click(self, o, to=None):
        """press and release one of panel 0x3d5c's buttons (stock's own touch handlers); to = the knob turned to that
        position, in one turn, while it is held"""
        self.press(P0 + o)
        if to is not None:
            self.to(to)
        self.release(P0 + o)
        self.pump()

    def tap(self, row, col, typ=3):
        """a touch on a grid cell, as the cell's own child message posts it (type 3; 4 = a long press) up to the view"""
        cell = VIEW + 0x34 + row * 0x680 + col * 0x1A0
        c = self.e.r16(cell + 0x38)
        self.e.uc.mem_write(MSG, struct.pack("<HHIHHiii", typ, 0, TAG, c, 0, 0, 0, 0))
        self.call(0x080AED14, cell, MSG, count=5_000_000)
        return c

    def label(self, b):
        return self.e.cstr(b + 0x65)                  # the button's label object (+0x34), its text at +0x31

    def col(self):
        e = self.e
        vis = "0x3d5c" if not e.r8(P0 + 0x30) else ("A-D" if not e.r8(P1 + 0x30) else "none")
        if not e.r8(P0 + 0x30) and not e.r8(P1 + 0x30):
            vis = "BOTH"
        return (e.r32(STEP + 0xC), e.r8(SHOWN), vis,
                tuple((self.label(P0 + o), e.r32(P0 + o + 0x14), bool(e.r8(P0 + o + 0x96))) for o in TOP2BOT))

    def lit(self):
        return bool(self.e.r8(P0 + B_PSTE + 0x96))

    # ---- the app's data ----
    def ref(self, cell):
        self.e.uc.mem_write(SCR + 0x100, struct.pack("<IHH", REF_VT, cell, 0))
        return SCR + 0x100

    def layer(self, cell, l):
        return self.call(0x08097CE8, APP, self.ref(cell), l) & 0xFFFFFFFF

    def get(self, st, pid):
        return self.call(0x08093E9C, st, pid) & 0xFFFFFFFF

    def set(self, st, pid, v):
        self.call(0x08093ECC, st, pid, v)

    def ents(self, st):
        e = self.e
        p, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA)
        raw = bytes(e.uc.mem_read(p, 8 * n)) if n else b""
        return tuple((struct.unpack_from("<H", raw, 8 * k)[0], struct.unpack_from("<i", raw, 8 * k + 4)[0]) for k in range(n))

    def evs(self, st):
        """(start, length, id, pitch, velocity) of every note in a store's list, in list order"""
        e = self.e
        lst = st + 0x18
        h, n, pool = e.r32(lst) & 0xFFFFFFFF, e.r32(lst + 4), e.r32(lst + 0x10) & 0xFFFFFFFF
        if n <= 0:
            return ()
        base = e.r32(pool) & 0xFFFFFFFF
        hs = struct.unpack(f"<{n}H", bytes(e.uc.mem_read(h, 2 * n)))
        return tuple(struct.unpack("<BBHIIIHHI", bytes(e.uc.mem_read(base + 0x18 * (x & 0x3FFF), 0x18)))[3:8] for x in hs)

    def count(self, st):
        return self.e.r32(st + 0x18 + 4)

    def cellstate(self, cell):
        return tuple((self.ents(self.layer(cell, l)), self.evs(self.layer(cell, l))) for l in range(4))

    def undo(self):
        return tuple((self.ents(UNDO + 0x2C * l), self.evs(UNDO + 0x2C * l)) for l in range(4))

    def clipstate(self):
        return tuple((self.ents(self.clip + 0x2C * l), self.evs(self.clip + 0x2C * l)) for l in range(4))

    def add(self, st, start, ln, pitch, vel, nid):
        self.e.uc.mem_write(SCR + 0x200, struct.pack("<BBHIIIHHI", 1, 0, 0, start, ln, nid, pitch, vel, 0))
        self.call(0x08063B38, st + 0x18, SCR + 0x200)

    def fill(self, cell, mode, sm, cur, k, playing=0, notes=None):
        """a sequence with every per-sequence setting and each pattern's Step Len / Count its own; notes = per layer
        how many (default 1..4 + k % 3); the lists emptied first by stock's clear"""
        l0 = self.layer(cell, 0)
        for pid, v in ((P_MODE, mode), (P_STEPMODE, sm), (P_LAYER, cur), (0x46, 2 + k), (0x49, 400 + k), (0xB9, 3 + k),
                       (0x7A, 1 + k), (0x181, 7 + k % 13), (0x185, 0x61620000 + k), (0x187, 0x63640000 + k),
                       (0x18A, 0x65660000 + k), (P_PLAYING, playing)):
            self.set(l0, pid, v)
        for l in range(4):
            st = self.layer(cell, l)
            self.call(0x08063CC0, st + 0x18)
            self.set(st, 0x85, 3 + l + k)
            self.set(st, 0x86, 16 + l + k)
            n = notes[l] if notes else l + 1 + k % 3
            for j in range(n):
                pitch = (j + l) % 16 if mode == PADS else 36 + 12 * l + (j + k) % 40
                self.add(st, 60 * j + 30 * l + (k % 4) * 7, 45 + 15 * (j % 3), pitch, 60 + j % 60, 100 * (l + 1) + j + 1000 * k)

    def kinds(self, kind):
        return [x for x in self.log if x[0] == kind]

    def pools(self):
        """each event pool's used count against the notes of every list that draws on it"""
        e = self.e
        lists = [self.layer(cid(row, c), l) for row in range(4) for c in range(5) for l in range(4)]
        lists += [UNDO + 0x2C * l for l in range(4)] + [APP + 0xE80C, APP + 0xE920, APP + 0xE94C]
        if e.r8(self.clip + SC_BUILT):
            lists += [self.clip + 0x2C * l for l in range(4)]
        out = []
        for pool in (SEQ_POOL, CLIP_POOL):
            notes = sum(self.count(st) for st in lists if e.r32(st + 0x18 + 0x10) & 0xFFFFFFFF == pool)
            out.append((e.r32(pool + 4), notes))
        return out


def strip(state, drop=(P_PLAYING,)):
    """a cell's state without the note ids and the given settings"""
    return tuple((tuple(x for x in ents if x[0] not in drop), tuple(ev[:2] + ev[3:] for ev in evs)) for ents, evs in state)


def ids_of(state):
    return [ev[2] for _, evs in state for ev in evs]


# =====================================================================================================================
# 1. The four patch sites
sym = symbols(ELF)
SITES = [
    (0x080B5528, bytes.fromhex("fbf724fb"), bl(0x080B5528, sym.get("sc_knob", 0x080B0B74)),
     "the knob turn's bl FUN_080b0b74 (its stepper update) -> bl sc_knob"),
    (0x080B5540, bytes.fromhex("05f5805282f8f83a"), bytes.fromhex("2846") + bl(0x080B5542, sym["sc_panels"]) +
     bytes.fromhex("0346"), "the page store -> mov r0,r5; bl sc_panels; mov r3,r0"),
    (0x080F0EC0, word(0x080B4DED), word(sym["sc_child"] | 1), "the grid's child notify -> sc_child"),
    (0x080B4D2E, bytes.fromhex("fbf70dfd"), bl(0x080B4D2E, sym.get("sc_reset", 0x080B074C)),
     "the selection's bl FUN_080b074c(view + 0x1ae0, 0) (its stepper reset) -> bl sc_reset"),
]
COUNT_SITE = 0x080B5256                                   # the grid ctor's `movs r1,#2`: the knob stepper's count
for at, old, new, what in SITES:
    o = at - BASE
    check(f"{at:#010x} ({what}): stock holds {old.hex()}, the image exactly {new.hex()}",
          stock[o:o + len(old)] == old and img[o:o + len(new)] == new, (stock[o:o + len(old)].hex(), img[o:o + len(new)].hex()))
check("stock's bytes: 0x080b5528 is bl FUN_080b0b74, 0x080b4d2e bl FUN_080b074c (the calls the hooks stand in for)",
      decode_bl(stock, 0x080B5528) == 0x080B0B74 and decode_bl(stock, 0x080B4D2E) == 0x080B074C)
check("the bls at 0x080b5542 / 0x080b5528 / 0x080b4d2e land on sc_panels / sc_knob / sc_reset, the vtable word on "
      "sc_child (Thumb), all four in bank 1's cave; their halves sc_relabel_b2 / sc_child_b2 in bank 2",
      decode_bl(img, 0x080B5542) == sym["sc_panels"] & ~1 and decode_bl(img, 0x080B5528) == sym.get("sc_knob", 1) & ~1
      and decode_bl(img, 0x080B4D2E) == sym.get("sc_reset", 1) & ~1
      and struct.unpack_from("<I", img, 0x080F0EC0 - BASE)[0] == sym["sc_child"] | 1
      and all(0x080F1E78 <= sym.get(n, 0) < BANK2 for n in ("sc_panels", "sc_child", "sc_knob", "sc_reset"))
      and all(BANK2 <= sym[n] < 0x08200000 for n in ("sc_relabel_b2", "sc_child_b2")),
      {n: hex(sym.get(n, 0)) for n in ("sc_panels", "sc_child", "sc_knob", "sc_reset", "sc_relabel_b2", "sc_child_b2")})
check("0x080b5256 (the grid ctor's count of the knob stepper, movs r1,#2) is stock's in the image: two positions "
      "until sc_knob sees the clipboard", stock[COUNT_SITE - BASE:COUNT_SITE - BASE + 2] == bytes.fromhex("0221") ==
      img[COUNT_SITE - BASE:COUNT_SITE - BASE + 2], img[COUNT_SITE - BASE:COUNT_SITE - BASE + 2].hex())
touch, bad_import = [], []
for name in sorted(f[:-3] for f in os.listdir("patches") if f.endswith(".py") and f != "thumb.py"):
    try:
        mod = importlib.import_module(name)
    except Exception as ex:                              # a module this tree cannot load: the scan is incomplete
        bad_import.append(f"{name}: {ex}")
        continue
    for at, old, new in mod.PATCHES:
        span = max(len(old), len(new))
        for s, _, snew, _ in SITES:
            if at < s + len(snew) and s < at + span:
                touch.append((name, at, new))
        if at < COUNT_SITE + 2 and COUNT_SITE < at + span:
            touch.append((name, at, b"count"))
check("every patch module loads (the scan below covers them all)", not bad_import, bad_import)
check("no patch module but seqfix touches the four sites, seqfix writes each exactly once with the bytes above, and "
      "none touches the ctor's count",
      sorted(touch) == sorted(("seqfix", s, snew) for s, _, snew, _ in SITES), [(m, hex(a)) for m, a, _ in touch])
check("seqfix's last four patches are the clipboard's", importlib.import_module("seqfix").PATCHES[-4:] ==
      [(s, sold, snew) for s, sold, snew, _ in SITES])

# =====================================================================================================================
# 2. The rig: the J3 block, the clipboard's place in it, bank 2
r = Rig()
e = r.e
check(f"the J3 block is the boot hook's last permanent allocation, {J3_BYTES:#x} bytes (j3_alloc), and the one j3_block() "
      f"hands out; the clipboard sits at +{J3_SEQCLIP:#x}, zeroed",
      r.boot_perm[-1:] == [J3_BYTES] and e.r32(r.master + 0x56800 + 0x3E104) & 0xFFFFFFFF == r.j3
      and r.j3 + J3_BYTES == r.boot_low and bytes(e.uc.mem_read(r.clip, 0xC0)) == bytes(0xC0),
      ([hex(x) for x in r.boot_perm], hex(r.j3), hex(r.boot_low)))
check("bank 2 live (b2_live paired against this image)", r.call(e.sym["b2_live"]) == 1)
check(f"ROOM_MIN ({ROOM_MIN}) is BUILD_BYTES ({BUILD_BYTES}) + the 64 KB margin the Wavetable's blocks leave",
      ROOM_MIN == BUILD_BYTES + 0x10000, (ROOM_MIN, BUILD_BYTES))

# =====================================================================================================================
# 3. The pages (stock grid view, the real knob)
PAGE0 = (("", 0, False), ("UNDO", 0x11E, False), ("CLR", 0x26, False), ("OFF", 0x11F, False))
PAGE0_OURS = (("SAVE", 0x7EC, False), ("LOAD", 0, False), ("UNDO", 0x11E, False), ("OFF", 0x11F, False))
PAGE3 = (("", 0x7ED, False), ("", 0x7F2, False), ("", 0x7F3, False), ("COLOR", 0x7EE, False))
PAGE2 = (("CUT", ID_CUT, False), ("COPY", ID_COPY, False), ("PSTE", ID_PSTE, False), ("CLR", 0x26, False))
check("built: position 0, panel 0x3d5c, stock page 0 (blank / UNDO / CLR / OFF, ids 0 / 0x11e / 0x26 / 0x11f); the "
      "knob stepper's count stock's 2 (the ctor's)", r.col() == (0, 0, "0x3d5c", PAGE0) and e.r32(STEP + 0x10) == 2,
      (r.col(), e.r32(STEP + 0x10)))
r.forget()
r.first()
check("the grid's first showing (sc_load_label): SAVE / LOAD / UNDO / OFF (0x7ec / 0 / 0x11e / 0x11f), CLR not among them; the knob where "
      "it was, its count still 2, nothing posted", r.col() == (0, 0, "0x3d5c", PAGE0_OURS) and e.r32(STEP + 0x10) == 2 and not r.posts
      and not r.arrived and not r.log, (r.col(), e.r32(STEP + 0x10), r.posts, r.arrived, r.log))
r.goto(1)
check("one detent right: position 1, A-D; the turn gave the stepper its third and fourth positions (count 4: the clipboard is "
      "there)", r.col()[:3] == (1, 1, "A-D") and e.r32(STEP + 0x10) == 4, (r.col(), e.r32(STEP + 0x10)))
r.goto(2)
c2 = r.col()
check("two detents right: position 2, panel 0x3d5c relabelled CUT / COPY / PSTE / CLR (0x1f5 / 0x1f6 / 0x1f7 / 0x26), "
      "PSTE unlit (clipboard empty)", c2 == (2, 2, "0x3d5c", PAGE2), c2)
r.goto(3)
c3 = r.col()
r.knob(5000)
check("three detents right: position 3, the same panel relabelled three blanks and COLOR (0x7ed / 0x7f2 / 0x7f3 / 0x7ee); the knob "
      "stops there", c3 == (3, 3, "0x3d5c", PAGE3) == r.col(), (c3, r.col()))
r.goto(2)
check("... back a detent: the clipboard's page as it was", r.col() == c2, r.col())

# =====================================================================================================================
# 4. The ops, through the buttons
A, B, C = cid(0, 0), cid(1, 2), cid(3, 4)
r.fill(A, KEYS, 1, 2, 1, playing=1)
r.fill(B, PADS, 0, 1, 2)
r.fill(C, MIDI, 1, 0, 3)
a0, b0 = r.cellstate(A), r.cellstate(B)
L0 = lambda c: r.layer(c, 0)  # noqa: E731
undo0, uid0 = r.undo(), e.r16(UNDO_ID)

# ---- PSTE with nothing in the clipboard
r.sel(B)
r.forget()
r.click(B_PSTE)
check("PSTE before any COPY: B unchanged, UNDO untouched, no engine traffic, nothing posted, nothing reaches the app",
      r.cellstate(B) == b0 and r.undo() == undo0 and not r.log and not r.posts and not r.arrived, (r.log, r.posts, r.arrived))

# ---- the Wavetable's file-command hold: no permanent memory taken while a heap file command is next
e.uc.mem_write(MGR, bytes(0x200))
e.w32(MGR + 0x120, 0)
e.w32(MGR + 0x124, 1)
e.uc.mem_write(MGR + 0x20 + 4, bytes([0x05, 0]))        # the settings save, queued: wt_fileop holds the GUI off
r.call(e.sym["wt_fileop"], r.j3 + cexpr(J3H, "J3_WT"), MGR)
held = e.r8(r.j3 + WT_HOLD)
r.sel(A)
low = e.r32(PERM_LOW) & 0xFFFFFFFF
r.forget()
r.click(B_COPY)
r.click(B_CUT)
check("hold set (wt_fileop, a file command queued): COPY and CUT build nothing (no permanent memory, clipboard not "
      "built, PSTE unlit) and the CUT leaves A whole, UNDO untouched",
      held == 1 and e.r32(PERM_LOW) & 0xFFFFFFFF == low and e.r8(r.clip + SC_BUILT) == 0 and e.r8(r.clip + SC_FULL) == 0
      and not r.lit() and r.cellstate(A) == a0 and r.undo() == undo0 and not r.log, (held, r.log))
e.w32(MGR + 0x120, 1)                                   # the command has run: the queue is empty again
r.call(e.sym["wt_fileop"], r.j3 + cexpr(J3H, "J3_WT"), MGR)
check("hold released by wt_fileop", e.r8(r.j3 + WT_HOLD) == 0)

# ---- COPY A (the first one builds the clipboard)
r.forget()
r.click(B_COPY)
taken = (e.r32(PERM_LOW) & 0xFFFFFFFF) - low
check("COPY: press and release reach nothing in the app, post nothing, tell the engine nothing",
      not r.arrived and not r.posts and not r.log, (r.arrived, r.posts, r.log))
check("COPY: the clipboard == A (4 layers, every setting, the notes with their ids)", r.clipstate() == a0)
check("COPY: A unchanged, UNDO untouched", r.cellstate(A) == a0 and r.undo() == undo0 and e.r16(UNDO_ID) == uid0)
check(f"COPY: the first build takes {taken} B of permanent SDRAM, within BUILD_BYTES ({BUILD_BYTES})",
      0 < taken <= BUILD_BYTES and e.r8(r.clip + SC_BUILT) == 1 and e.r16(r.clip + SC_SRC) == A, taken)
check("COPY: PSTE lit", r.lit())
check("COPY: the clipboard's 4 note lists draw on the clip / UNDO pool app+0xe978 (as stock's clip), not the sequences'",
      [e.r32(r.clip + 0x2C * l + 0x18 + 0x10) & 0xFFFFFFFF for l in range(4)] == [CLIP_POOL] * 4,
      [hex(e.r32(r.clip + 0x2C * l + 0x18 + 0x10) & 0xFFFFFFFF) for l in range(4)])
r.click(B_COPY)
check("COPY again: no new permanent memory", (e.r32(PERM_LOW) & 0xFFFFFFFF) - low == taken)
caps = [e.r16(r.clip + 0x2C * l + 0xC) for l in range(4)]
check(f"the clipboard's 4 layer stores are 96 entries each, as every layer store (patches/duck.py; a layer holds 15 and a "
      f"store this size is never raw-copied from a pad's: test_storecopy.py), so the build takes 7,744 B ({taken:,} B), "
      f"not the 8,192 of the pads' 110", caps == [96] * 4 and taken == 7744, (caps, taken))

# ---- CUT A
r.forget()
r.click(B_CUT)
aC = r.cellstate(A)
keep = lambda st: tuple(x for x in st[0][0] if x[0] not in IDENT)  # noqa: E731
check("CUT: the clipboard == A as it was", r.clipstate() == a0)
check("CUT: A's notes gone in all 4 patterns", [len(x[1]) for x in aC] == [0, 0, 0, 0], [len(x[1]) for x in aC])
check("CUT: A's other settings kept (layer 0 but colour / names, layers 1-3 whole)",
      keep(aC) == keep(a0) and all(aC[l][0] == a0[l][0] for l in (1, 2, 3)))
check("CUT: A's colour Auto and name none", all(r.get(L0(A), i) == 0 for i in IDENT))
check("CUT: UNDO now holds A, the engine dropped A's 4 layers, A's cell refresh posted and shown, project dirty; "
      "nothing reached the app dispatch (stock's Pads CUT 0x1f5 never sent)",
      e.r16(UNDO_ID) == A and sorted(x[2] for x in r.kinds("drop")) == [0, 1, 2, 3] and
      all(x[1] == ecell(A) for x in r.kinds("drop")) and any(p[:2] == (0x66, A) for p in r.posts) and e.r8(DIRTY) == 1
      and not r.arrived, (r.kinds("drop"), r.posts, r.arrived))
r.goto(0)
r.forget()
r.click(B_UNDO)
check("UNDO (page 0's button: 0x11e reaches the app once) after CUT: A back whole (notes, colour, name)",
      r.arrived == [(0x11E, A)] and r.cellstate(A) == a0, r.arrived)
r.goto(2)
r.click(B_CUT)                                          # cut again, for the move

# ---- PSTE into B (A playing, B stopped)
e.w32(SEQMODE_TAG, 0x534D0000 | B)
r.sel(B)
e.uc.mem_write(DIRTY, b"\0")
e.w32(RCC_AHB4ENR, e.r32(RCC_AHB4ENR) & ~BKPRAMEN)      # the backup domain locked again, as after a reset
e.w32(PWR_CR1, e.r32(PWR_CR1) & ~DBP)
r.tag_writes.clear()
r.forget()
e.w32(APP + 0xEAA0, 0)
r.click(B_PSTE)
bP = r.cellstate(B)
check("PSTE: stock works out how long the song's sections are ten frames later, as after a hand's Step Count (0x0809fe54)",
      e.r32(APP + 0xEAA0) == 10, e.r32(APP + 0xEAA0))
check("PSTE: B == A as copied, but for the note ids and the play state", strip(bP) == strip(a0))
check("PSTE: B keeps its own play state (0xbe = 0)", r.get(L0(B), P_PLAYING) == 0)
ids_a, ids_b = set(ids_of(a0)), ids_of(bP)
check("PSTE: B's notes have fresh ids, none shared with A's, none twice", ids_b and not (ids_a & set(ids_b)) and
      len(set(ids_b)) == len(ids_b), (sorted(ids_a), ids_b))
n_notes = sum(len(l[1]) for l in a0)
check("PSTE: engine 22 params, 4 drops, one per note, no play / stop, all to B's cell; one GUI post {0x66, B, 0}",
      len(r.kinds("param")) == 22 and len(r.kinds("drop")) == 4 and len(r.kinds("note")) == n_notes and not r.kinds("play")
      and all(x[1] == ecell(B) for x in r.log) and r.posts == [(0x66, B, 0)],
      ({k: len(r.kinds(k)) for k in ("param", "drop", "note", "play")}, r.posts))
check("PSTE: the engine's notes are B's, layer by layer", all(
    [x[3] for x in r.kinds("note") if x[2] == l] == list(bP[l][1]) for l in range(4)))
be = [x for x in r.kinds("param") if x[2] == P_PLAYING]
check("PSTE: 0xbe sent to the engine is B's own (0)", len(be) == 1 and be[0][3] == 0, be)
check("PSTE: dirty set, seqmode's tag cleared", e.r8(DIRTY) == 1 and e.r32(SEQMODE_TAG) == 0)
check("PSTE: the tag written once, with the backup domain open (bkp_enable: BKPRAMEN on, DBP set; with the domain "
      "locked the unit drops the write)", r.tag_writes == [(0, True, True)], r.tag_writes)
check("PSTE: nothing reaches the app dispatch; the clipboard still == A, A still cut",
      not r.arrived and r.clipstate() == a0 and r.cellstate(A) == aC, r.arrived)
check("PSTE: UNDO holds B's previous content", e.r16(UNDO_ID) == B and r.undo() == b0)
r.goto(0)
r.click(B_UNDO)
check("UNDO after PSTE: B back to its own previous content", r.cellstate(B) == b0)
r.goto(2)
r.click(B_PSTE)
check("PSTE again into B (the clipboard is reusable)", strip(r.cellstate(B)) == strip(a0))
bA, uA, uidA = r.cellstate(B), r.undo(), e.r16(UNDO_ID)
r.forget()
r.call(0x080A3898, P0 + B_PSTE, TOUCH, 0)               # PSTE's release alone: its press was the click's, done with
r.pump()
check("a release with no press of its own after it (PSTE's, right after a PSTE click): nothing (no second paste: UNDO, "
      "B, engine, GUI untouched)", r.cellstate(B) == bA and r.undo() == uA and e.r16(UNDO_ID) == uidA and not r.log
      and not r.posts and not r.arrived, (r.log, r.posts, r.arrived))

# ---- PSTE onto the cut source puts it back
r.sel(A)
r.click(B_PSTE)
check("PSTE onto the cut source A: A whole again (every setting, colour, name, play state, notes), ids aside",
      strip(r.cellstate(A), ()) == strip(a0, ()) and r.get(L0(A), P_PLAYING) == 1)

# ---- PSTE onto a playing destination (the source stopped)
r.fill(C, MIDI, 1, 0, 3, playing=1)
r.fill(B, PADS, 0, 1, 2, playing=0)
bS = r.cellstate(B)
r.sel(B)
r.click(B_COPY)
r.sel(C)
r.forget()
r.click(B_PSTE)
be = [x for x in r.kinds("param") if x[2] == P_PLAYING]
check("PSTE onto a playing C from a stopped B: C == B, C keeps playing (0xbe = 1, and 1 is what the engine hears), "
      "no play / stop", strip(r.cellstate(C)) == strip(bS) and r.get(L0(C), P_PLAYING) == 1 and len(be) == 1
      and be[0][3] == 1 and not r.kinds("play"), be)

# ---- every mode pair, both step modes: the mode and step mode travel, no re-timing
X, Y = cid(2, 1), cid(2, 3)
NAMES = ("PADS", "KEYS", "MIDI")
for ms in (PADS, KEYS, MIDI):
    for md in (PADS, KEYS, MIDI):
        for sm in (0, 1):
            k = 4 + ms * 6 + md * 2 + sm
            r.fill(X, ms, sm, (k % 4), k, playing=sm)
            r.fill(Y, md, 1 - sm, ((k + 1) % 4), k + 20, playing=1 - sm)
            xs = r.cellstate(X)
            r.sel(X)
            r.click(B_COPY)
            r.sel(Y)
            r.forget()
            r.click(B_PSTE)
            ys = r.cellstate(Y)
            p0 = {x[2]: x[3] for x in r.kinds("param") if x[4] == 0}
            check(f"{NAMES[ms]} step mode {sm} -> {NAMES[md]} step mode {1 - sm}: Y == X (mode, step mode, every "
                  f"setting, notes at the same times), Y keeps its play state; the engine hears mode {ms} (0xb8 "
                  f"{int(ms == KEYS)}), step mode {sm} and Y's notes",
                  strip(ys) == strip(xs) and r.get(L0(Y), P_MODE) == ms and r.get(L0(Y), P_STEPMODE) == sm
                  and r.get(L0(Y), P_PLAYING) == 1 - sm and p0.get(P_MODE) == ms
                  and p0.get(P_MODE_ENGINE) == int(ms == KEYS) and p0.get(P_STEPMODE) == sm
                  and p0.get(P_PLAYING) == 1 - sm and len(r.kinds("drop")) == 4
                  and all([x[3] for x in r.kinds("note") if x[2] == l] == list(ys[l][1]) for l in range(4)),
                  (p0, [len(l[1]) for l in xs], [len(l[1]) for l in ys]))

# ---- the hold-and-turn guard: a button held while the knob relabels it does nothing on release
r.fill(C, MIDI, 1, 0, 3)
cS = r.cellstate(C)
r.sel(C)
r.forget()
r.click(B_PSTE, to=0)
check("PSTE held while turning to page 0, released (now UNDO): nothing (no app message, no engine traffic, C unchanged)",
      not r.arrived and not r.log and r.cellstate(C) == cS and r.col()[:2] == (0, 0), (r.arrived, r.log, r.col()))
r.forget()
r.click(B_UNDO, to=2)
check("UNDO held while turning to page 2, released (now PSTE): nothing",
      not r.arrived and not r.log and r.cellstate(C) == cS and r.col()[:2] == (2, 2), (r.arrived, r.log, r.col()))
for b, top, bottom in ((B_CUT, "CUT", "SAVE"), (B_COPY, "COPY", "LOAD"), (B_CLR2, "CLR", "OFF")):
    for start, held, now in ((2, top, bottom), (0, bottom, top)):
        r.goto(start)
        snap = (r.cellstate(C), r.clipstate(), r.undo(), e.r16(UNDO_ID))
        r.forget(), r.loads.clear(), r.saves.clear()
        r.click(b, to=2 - start)
        pressed = [(0, C)] if held == "LOAD" else []      # stock posts its blank button's id 0 on its press
        check(f"{held} held while turning to page {2 - start}, released (now {now}): nothing (only what stock's press "
              "posts reaches the app; no engine traffic, no GUI post; C, the clipboard, UNDO unchanged)",
              r.arrived == pressed and not r.log and not r.posts and not r.loads and not r.saves and r.col()[:2] == (2 - start, 2 - start)
              and (r.cellstate(C), r.clipstate(), r.undo(), e.r16(UNDO_ID)) == snap, (r.arrived, r.log, r.posts, r.col()))
FOUR = ((B_CUT, "a blank button"), (B_COPY, "a blank button"), (B_PSTE, "a blank button"), (B_COLOR, "COLOR"))
for b, name in FOUR:                                      # ... and to and from the fourth page (no clipboard op, no UNDO / CLR
    for other in (0, 2):                                  # / OFF, no SAVE, no COLOR of what was pressed as another button)
        for start, end in ((3, other), (other, 3)):
            r.goto(start)
            snap = (r.cellstate(C), r.clipstate(), r.undo(), e.r16(UNDO_ID))
            r.forget(), r.loads.clear(), r.saves.clear(), r.colors.clear()
            r.click(b, to=end)
            # stock posts its own buttons' ids on their press: the first page's LOAD (0), UNDO, OFF
            first = {B_LOAD: 0, B_UNDO: 0x11E, B_OFF: 0x11F}.get(b)
            pressed = r.arrived[:1] if start == 0 and first is not None else []
            check(f"{name} of page 3's place held from page {start} to page {end}: nothing",
                  [x for x in r.arrived if x not in pressed] == [] and all(x[0] == first for x in pressed) and not r.log and not r.posts
                  and not r.loads and not r.saves and not r.colors and r.col()[:2] == (end, end)
                  and (r.cellstate(C), r.clipstate(), r.undo(), e.r16(UNDO_ID)) == snap,
                  (r.arrived, r.log, r.posts, r.loads, r.saves, r.colors, r.col()))
r.goto(2)
r.forget()
r.click(B_CLR2)
check("page 2 CLR: stock's 0x26 reaches the app once, on release, for the selection; the grid's CLR empties C",
      r.arrived == [(0x26, C)] and [len(x[1]) for x in r.cellstate(C)] == [0, 0, 0, 0], r.arrived)
r.goto(0)
r.forget()
r.click(B_UNDO)
check("UNDO after it: 0x11e once, C back", r.arrived == [(0x11E, C)] and r.cellstate(C) == cS, r.arrived)
clr = []
for p in (0, 3, 2):
    r.goto(p)
    clr.append([x[1] for x in r.col()[3]].count(0x26))
r.forget()
r.press(P0 + B_CLR2)
down = list(r.arrived)
r.release(P0 + B_CLR2)
r.pump()
check("CLR is on the clipboard's page alone, and does it every time: 0x26 once, on release", clr == [0, 0, 1] and down == []
      and r.arrived == [(0x26, C)], (clr, down, r.arrived))
r.goto(0)
r.click(B_UNDO)

# ---- light and labels across the pages
r.goto(2)
check("clipboard full: page 2 with PSTE lit, the other three unlit",
      r.col() == (2, 2, "0x3d5c", PAGE2[:2] + (("PSTE", ID_PSTE, True),) + PAGE2[3:]), r.col())
r.goto(0)
check("back to page 0: SAVE / LOAD / UNDO / OFF, their ids, light off", r.col() == (0, 0, "0x3d5c", PAGE0_OURS), r.col())

# ---- LOAD, on page 0
r.sel(B)
r.forget()
r.loads.clear()
snap0 = (r.cellstate(B), r.clipstate(), r.undo())
r.press(P0 + B_LOAD)
down = (list(r.loads), list(r.arrived))
r.release(P0 + B_LOAD)
check("LOAD: nothing on its press but stock's id 0 to the app, on its release the browser for the selected cell, once; no "
      "engine traffic, the cell, the clipboard, UNDO unchanged",
      down == ([], [(0, B)]) and r.loads == [(VIEW, B)] and r.arrived == [(0, B), (0, B)] and not r.log
      and (r.cellstate(B), r.clipstate(), r.undo()) == snap0, (down, r.loads, r.arrived, r.log))
r.loads.clear()
r.release(P0 + B_LOAD)                                 # a second release, its press long done
r.press(P0 + B_LOAD), r.press(P0 + B_UNDO), r.release(P0 + B_LOAD), r.release(P0 + B_UNDO)
r.press(P0 + B_LOAD), r.goto(2), r.release(P0 + B_LOAD)
r.goto(0)
e.uc.mem_write(APP + 0x8CA4, bytes([2]))                # another screen by the time it is released
r.click(B_LOAD)
e.uc.mem_write(APP + 0x8CA4, bytes([0x2C]))
off = list(r.loads)
r.sel(cid(3, 4))                                        # the grid's fifth column: no sequence
r.click(B_LOAD)
check("...a release without its press, after another button's press, turned to page 2 meanwhile, on another screen, or for "
      "no sequence: no browser", off == [] and r.loads == [], (off, r.loads))
r.sel(B)

# ---- SAVE, on page 0; COLOR, on the fourth
def asks(b, asked, others, blanks=()):
    """the button b: its press, its release, a second release long after, the blanks beside it, b on another screen"""
    snap0 = (r.cellstate(B), r.clipstate(), r.undo())
    r.forget(), r.loads.clear(), r.saves.clear(), r.colors.clear()
    r.press(P0 + b)
    down = (list(asked), list(r.arrived))
    r.release(P0 + b)
    one = (list(asked), list(r.arrived))
    r.release(P0 + b)
    for x in blanks:
        r.click(x)
    e.uc.mem_write(APP + 0x8CA4, bytes([2]))
    r.click(b)
    e.uc.mem_write(APP + 0x8CA4, bytes([0x2C]))
    same = (r.cellstate(B), r.clipstate(), r.undo()) == snap0
    return down, one, list(asked), list(r.arrived), list(r.log), [len(o) for o in others], same


r.goto(0)
got = asks(B_SAVE, r.saves, (r.loads, r.colors))
check("page 0, SAVE: nothing on its press, on its release the grid's SAVE once (slu_grp_save, grid 1); a release without a press, "
      "another screen: nothing; no app message, no engine traffic, the cell, the clipboard, UNDO unchanged",
      got == (([], []), ([(VIEW, 1)], []), [(VIEW, 1)], [], [], [0, 0], True), got)
r.goto(3)
got = asks(B_COLOR, r.colors, (r.loads, r.saves), (B_CUT, B_COPY, B_PSTE))
check("page 3, COLOR: nothing on its press, on its release the menu for the selected cell once (slu_color); a release without a press, the "
      "three blanks, another screen: nothing; no app message, no engine traffic, the cell, the clipboard, UNDO unchanged",
      got == (([], []), ([(VIEW, B)], []), [(VIEW, B)], [], [], [0, 0], True), got)
r.sel(cid(3, 4))                                        # the grid's fifth column: no sequence
r.colors.clear()
r.click(B_COLOR)
check("... for no sequence: no menu", r.colors == [], r.colors)
r.sel(B)
r.goto(2)
check("clipboard full: back on page 2 PSTE is lit; it was not on page 3",
      r.col() == (2, 2, "0x3d5c", PAGE2[:2] + (("PSTE", ID_PSTE, True),) + PAGE2[3:]), r.col())
r.goto(0)

# ---- taps
r.goto(2)
r.forget()
t = r.tap(1, 3)
check("page 2 cell tap: 0xfc (select only) reaches the app, for that cell; nothing starts or stops",
      r.arrived == [(0xFC, 0x100 | (t & 0xFF))] and not r.kinds("play") and e.r16(APP + 0x1C) == 0x100 | (t & 0xFF),
      (r.arrived, r.log))
r.pump()
check("after the app's 0xfc echo: still position 2, page 2 shown, the selection moved",
      r.col()[:3] == (2, 2, "0x3d5c") and e.r16(SEL) & 0xFF == t & 0xFF, (r.col(), hex(e.r16(SEL))))
r.goto(0)
r.forget()
t = r.tap(1, 3)
check("page 0 cell tap: stock 0xfa", r.arrived[:1] == [(0xFA, 0x100 | (t & 0xFF))], r.arrived)
r.pump()

# ---- full layers: 511 notes each (stock's add refuses the 512th)
F, G = cid(3, 0), cid(3, 2)
r.fill(F, KEYS, 0, 3, 7, notes=(511, 511, 511, 511))
st = r.layer(F, 2)
r.add(st, 999_000, 10, 99, 99, 0x7FFF0000)
check("stock's add refuses a 512th note in a layer: the 4 layers hold 511 each",
      [r.count(r.layer(F, l)) for l in range(4)] == [511] * 4, [r.count(r.layer(F, l)) for l in range(4)])
fS = r.cellstate(F)
r.fill(G, PADS, 1, 0, 8)
r.goto(2)
r.sel(F)
r.click(B_COPY)
r.sel(G)
r.forget()
r.click(B_PSTE)
gS = r.cellstate(G)
ids_g = ids_of(gS)
check("4 x 511 notes: the clipboard holds them all, G == F after PSTE",
      r.clipstate() == fS and strip(gS) == strip(fS), [len(l[1]) for l in gS])
check("4 x 511 notes: fresh ids, none shared with F, none twice; the engine got 2044 notes, layer by layer",
      len(set(ids_g)) == 2044 and not set(ids_g) & set(ids_of(fS)) and len(r.kinds("note")) == 2044
      and all([x[3] for x in r.kinds("note") if x[2] == l] == list(gS[l][1]) for l in range(4)), len(r.kinds("note")))
pl = r.pools()
check("the event pools agree with their lists (sequences' pool, the clip / UNDO pool): no note lost or leaked",
      all(used == notes for used, notes in pl), pl)

# ---- refusals
r.forget()
before = (r.cellstate(F), r.cellstate(G), r.undo())
crash = None
for bad in (0x40, 0x05, 0x45):                        # row 4, column 5: the getter's dummy store
    e.uc.mem_write(SEL, struct.pack("<H", bad))
    try:
        r.click(B_PSTE)
        r.click(B_CUT)
    except Exception as ex:                           # an op on a cell that is not there: a failure, never a pass
        crash = f"selection {bad:#x}: {ex}"
        break
check("a selection outside the grid (row 4 / column 5): PSTE and CUT do nothing",
      crash is None and (r.cellstate(F), r.cellstate(G), r.undo()) == before and not r.log and not r.arrived,
      crash or (r.log, r.arrived))
r.sel(F)
e.uc.mem_write(SCREEN, b"\x01")
r.forget()
r.click(B_PSTE)
r.click(B_CUT)
check("not on the grid screen (app+0x8ca4 != 0x2c): PSTE and CUT do nothing",
      r.cellstate(F) == before[0] and r.undo() == before[2] and not r.log, r.log)
e.uc.mem_write(SCREEN, b"\x2c")

# the room check: the clipboard as a new boot has it (never built), the heap and the permanent side close
e.uc.mem_write(r.clip, bytes(0xC0))
top = e.r32(HEAP_TOP) & 0xFFFFFFFF
e.w32(PERM_LOW, top - ROOM_MIN + 16)
r.forget()
r.click(B_COPY)
r.click(B_CUT)
check(f"COPY / CUT with {ROOM_MIN - 16} B between heap and permanent side (< ROOM_MIN {ROOM_MIN}): refused, nothing "
      "taken, the clipboard not built, F not cut, PSTE unlit",
      e.r32(PERM_LOW) & 0xFFFFFFFF == top - ROOM_MIN + 16 and e.r8(r.clip + SC_BUILT) == 0 and e.r8(r.clip + SC_FULL) == 0
      and r.cellstate(F) == before[0] and not r.lit() and not r.log, r.log)
e.w32(PERM_LOW, top - ROOM_MIN)
r.click(B_COPY)
check(f"... with exactly ROOM_MIN: it builds, leaving {(top - (e.r32(PERM_LOW) & 0xFFFFFFFF))} B (the 64 KB margin), and "
      "copies", e.r8(r.clip + SC_BUILT) == 1 and top - (e.r32(PERM_LOW) & 0xFFFFFFFF) >= ROOM_MIN - BUILD_BYTES
      and r.clipstate() == before[0] and r.lit())

# ---- a boot over stale SDRAM: j3_alloc hands out a zeroed block, so the clipboard is empty
low = e.r32(PERM_LOW) & 0xFFFFFFFF
e.uc.mem_write(low, bytes(e.uc.mem_read(r.j3, J3_BYTES)))   # what a reset left there: a full clipboard's state
r.call(e.sym["j3_alloc"], r.master)
r.j3 = r.call(e.sym["j3_block"]) & 0xFFFFFFFF
r.clip = r.j3 + J3_SEQCLIP
r.sel(G)
gB = r.cellstate(G)
r.forget()
r.click(B_PSTE)
r.goto(0)
r.goto(2)
check("j3_alloc over SDRAM holding a full clipboard: the new J3 block is zeroed, PSTE does nothing and is unlit",
      r.j3 == low and bytes(e.uc.mem_read(r.clip, 0xC0)) == bytes(0xC0) and r.cellstate(G) == gB and not r.log
      and not r.lit(), (hex(r.j3), hex(low), r.log))

# ---- bank 2 live, but no J3 block (j3_block() answers 0, as before the boot allocation or after it failed): stock
J3_PTR = r.master + 0x56800 + 0x3E104
j3_keep = e.r32(J3_PTR) & 0xFFFFFFFF
r.goto(0)
e.w32(J3_PTR, 0)
b2_seen = sorted(set(r.b2_entries))                     # the hook works: both halves ran for the ops above
r.b2_entries.clear()
crash, c_nj, arr, cnt = None, None, None, None
try:                                                    # a clipboard at J3_SEQCLIP from address 0: a crash, not a pass
    r.goto(2)                                           # as far right as it goes
    c_nj, cnt = r.col(), e.r32(STEP + 0x10)
    r.forget()
    t = r.tap(2, 2)
    arr = list(r.arrived)
    r.pump()
    r.goto(0)
except Exception as ex:
    crash = f"{ex}"
check("bank 2 live but no J3 block (j3_block() 0): the knob's right-hand stop is A-D (count back to stock's 2 at the "
      "first turn, from the 4 the clipboard had), page 0's labels and ids untouched, a tap there is stock's 0xfa, back "
      "to page 0 stock; bank 2's halves never entered",
      crash is None and r.call(e.sym["b2_live"]) == 1 and r.call(e.sym["j3_block"]) == 0 and c_nj[:3] == (1, 1, "A-D")
      and cnt == 2 and c_nj[3] == PAGE0_OURS and arr[:1] == [(0xFA, 0x100 | (t & 0xFF))]
      and r.col() == (0, 0, "0x3d5c", PAGE0_OURS) and b2_seen == ["sc_child_b2", "sc_relabel_b2"] and not r.b2_entries,
      crash or (c_nj, cnt, arr, b2_seen, r.b2_entries))
e.w32(J3_PTR, j3_keep)
# the J3 block gone while the clipboard page is shown (a state the unit never reaches: the J3 block is fixed for the
# boot, and b2_live, once paired, stays so): without the clipboard a selection there runs stock's reset all the same
r.goto(2)
p_nj = r.col()[:3]
e.w32(J3_PTR, 0)
for s in (cid(1, 2), cid(3, 3)):                        # two cells: at least one differs from the order table's pick
    r.sel(s)
s_nj = (e.r32(STEP), e.r32(STEP + 0xC), e.r8(SHOWN))
e.w32(J3_PTR, j3_keep)
r.knob(-5000)
check("J3 block gone while the clipboard page is shown: a selection runs stock's stepper reset (sc_reset falls back to "
      "it when the clipboard is not there)", p_nj == (2, 2, "0x3d5c") and s_nj == (200, 0, 2)
      and r.col() == (0, 0, "0x3d5c", PAGE0_OURS), (p_nj, s_nj, r.col()))
check("every app -> GUI post above (stock's and the paste's 0x66) went to the app's own queue app+0x30",
      r.queues == {APP + 0x30}, [hex(q) for q in r.queues])
check("no stray memory access anywhere above", not r.unmapped, r.unmapped)

# =====================================================================================================================
# 5. Against STOCK, step for step (JOEBOX 2's grid view, stepper, button and child code are stock's bytes)
TURN_MAX = 2 * 0x190 - 1                                  # stock's clamp of the knob stepper: 2 positions x 400, - 1
WATCH = (cid(1, 2), cid(0, 1), cid(3, 3))                 # cells with notes, so CLR and UNDO have work to do


def four(r, count):
    rows = tuple((r.label(P0 + o), r.e.r32(P0 + o + 0x14), r.e.r8(P0 + o + 0x96)) for o in TOP2BOT)
    if count or [x[:2] for x in rows] != [x[:2] for x in (PAGE0 if r.stock else PAGE0_OURS)]:
        return rows
    light = {i: on for _, i, on in rows}
    return "whole", light[0], light[0x11E], light[0x11F], light[0x26 if r.stock else 0x7EC]


def snap(r, count=True):
    """all the view keeps that the knob, a selection or a button touches, the notes of the WATCH cells, and what reached
    the app and the engine since the last step. count=False (the clipboard is there) leaves the lower-right stepper's count
    out, and there the first page is this build's own (2.11), so each rig's must be its own, whole, texts and ids; what is then
    compared is the lights, those of the three buttons both have by their ids"""
    e = r.e

    def stp(o, n=True):
        return (e.r32(VIEW + o), e.r32(VIEW + o + 4), e.r32(VIEW + o + 0xC)) + ((e.r32(VIEW + o + 0x10),) if n else ())
    return (stp(0x1AE0, count), e.r8(SHOWN), e.r8(P0 + 0x30), e.r8(P1 + 0x30),
            four(r, count),
            tuple((r.label(b), e.r32(b + 0x14), e.r8(b + 0x96)) for b in AD.values()),
            e.r16(SEL), e.r32(VIEW + 0x3D58), tuple(stp(o) for o in (0x1A98, 0x1AB0, 0x1AC8)),
            tuple(r.count(r.layer(c, l)) for c in WATCH for l in range(4)), tuple(r.arrived),
            tuple(x for x in r.log if x[:1] != ("param",) or x[2] not in IDENT))   # less CYBERBOX's own rows' sync


def act(r, a):
    """a button by its name: where that rig has it (Rig.lay)"""
    k = a[0]
    if isinstance(a[1], str):
        a = (k, P0 + r.lay[a[1]])
    if k == "turn":                                       # knob a[1] (3 = the lower-right one) turned by a[2]
        r.vmsg(0x32, 0, a[1], a[2])
    elif k == "to":                                       # the lower-right knob to position a[1], in one turn
        r.to(a[1])
    elif k == "sel":                                      # the app selects (0xfc), as knobs 0-2 make it
        r.app(0xFC, a[1])
    elif k == "clear":                                    # the app's CLR of a sequence, an UNDO step (no button)
        r.app(0x26, a[1])
    elif k in ("tap", "long"):
        r.tap(a[1], a[2], 3 if k == "tap" else 4)
    elif k == "click":
        r.press(a[1])
        r.release(a[1])
    elif k == "down":
        r.press(a[1])
    elif k == "up":
        r.release(a[1])
    r.pump()


def notes(r):
    for c in WATCH:
        for l in range(4):
            for j in range(3):
                r.add(r.layer(c, l), 60 * j, 45, 40 + j + l, 100, 1000 * l + 10 * j + c)


def lockstep(ref, dut, script, clip=False):
    """the script on both rigs, compared after every step. clip=True (the clipboard is there): a lower-right turn that
    would take stock's stepper past its right-hand stop (A-D) is left out on both (with the clipboard it reaches the
    clipboard page, which stock does not have), and the stepper's count is not compared (stock's 2, the clipboard's
    4)"""
    ref.forget()
    dut.forget()
    diffs, done, skipped, arrived = [], 0, 0, []
    for i, a in enumerate(script):
        if clip and a[0] == "turn" and a[1] == 3 and ref.e.r32(STEP) + a[2] > TURN_MAX:
            skipped += 1
            continue
        act(ref, a)
        act(dut, a)
        x, y = snap(ref, not clip), snap(dut, not clip)
        arrived += list(ref.arrived)
        if x != y:
            diffs.append((i, a, x, y))
        done += 1
        ref.forget()
        dut.forget()
    return done, skipped, diffs[:3] + ([f"... {len(diffs)} steps differ"] if len(diffs) > 3 else []), arrived


SEL_WAYS = [("sel", cid(1, 2)), ("sel", cid(3, 3)), ("sel", cid(0, 1)), ("sel", cid(0, 1)), ("tap", 2, 2),
            ("tap", 1, 3), ("long", 0, 2), ("click", AD["A"]), ("click", AD["C"]), ("turn", 0, 400), ("turn", 1, 400),
            ("turn", 2, 400), ("turn", 2, -400), ("turn", 0, -800), ("turn", 1, -400)]
KNOB_WALK = []
for d in (100, 200, 300, 400, 500, 800, 1200):            # every detent from stop to stop, at 100 to 1200 a turn
    KNOB_WALK += [("turn", 3, -5000)] + [("turn", 3, d)] * 4 + [("turn", 3, -d)] * 4
KNOB_WALK += [("turn", 3, 5000), ("turn", 3, 5000), ("turn", 3, -400), ("turn", 3, 400), ("turn", 3, -5000)]
SELECT = []
for to_page in ((), (("turn", 3, 600),)):                 # page 0 (the left stop), page 1 (A-D)
    for w in SEL_WAYS:                                    # a selection, then the detents after it
        SELECT += [("turn", 3, -5000), *to_page, w] + [("turn", 3, 400)] * 2 + [("turn", 3, -400)] * 3
TOUCHES = {                                               # the panel's stock buttons, in any order (tools/gridmulti.py)
    "UNDO down, CLR down, UNDO up, CLR up": [("down", "UNDO"), ("down", "CLR"), ("up", "UNDO"), ("up", "CLR")],
    "CLR down, UNDO down, CLR up, UNDO up": [("down", "CLR"), ("down", "UNDO"), ("up", "CLR"), ("up", "UNDO")],
    "OFF down, A down, A up, OFF up": [("down", "OFF"), ("down", AD["A"]), ("up", AD["A"]), ("up", "OFF")],
    "OFF down, CLR down, CLR up, OFF up": [("down", "OFF"), ("down", "CLR"), ("up", "CLR"), ("up", "OFF")],
    "blank down, UNDO down, blank up, UNDO up": [("down", "blank"), ("down", "UNDO"), ("up", "blank"), ("up", "UNDO")],
    "CLR up without a press": [("up", "CLR")],
    "UNDO up without a press": [("up", "UNDO")],
    "OFF up without a press": [("up", "OFF")],
    "blank up without a press": [("up", "blank")],
    "CLR click, then a second CLR up": [("down", "CLR"), ("up", "CLR"), ("up", "CLR")],
    "UNDO held while turning to A-D, UNDO up": [("down", "UNDO"), ("turn", 3, 600), ("up", "UNDO")],
    "CLR held to A-D and back, CLR up": [("down", "CLR"), ("turn", 3, 600), ("turn", 3, -600), ("up", "CLR")],
    "CLR down, UNDO down, to A-D and back, CLR up, UNDO up":
        [("down", "CLR"), ("down", "UNDO"), ("turn", 3, 400), ("turn", 3, -400), ("up", "CLR"), ("up", "UNDO")],
}


def touches(page, clr=True):
    """clr=False: no CLR on the first page (this build's with the clipboard): OFF in its place, beside OFF UNDO. The sequence is
    cleared first, so UNDO has that to take back (without a step of this project it does nothing since 2.11: seqfile.h)"""
    to_page = [("turn", 3, 600)] if page else []
    out = {}
    for k, (n, steps) in enumerate(TOUCHES.items()):
        if not clr:
            put = "UNDO" if "OFF" in n else "OFF"
            n = n.replace("CLR", put)
            steps = [("clear", WATCH[k % len(WATCH)])] + [(a[0], put) if a[1] == "CLR" else a for a in steps]
        out[n] = [("turn", 3, -5000), *to_page, ("sel", WATCH[k % len(WATCH)])] + steps
    return out


SCRIPT = KNOB_WALK + SELECT + [a for page in (0, 1) for steps in touches(page).values() for a in steps]


def show(xs):
    return [(hex(k), hex(c)) for k, c in xs]


# ---- 5a. without bank 2 (bank 2's flash erased): stock throughout
ref, n = Rig(image=STOCK), Rig(bank2=False)
for x in (ref, n):
    notes(x)
check("bank 2 erased: b2_live() says no; the J3 block is there all the same", n.call(n.e.sym["b2_live"]) == 0 and n.j3)
check("no bank 2, built: stock page 0, the knob stepper's count stock's 2",
      n.col() == (0, 0, "0x3d5c", PAGE0) and n.e.r32(STEP + 0x10) == 2, n.col())
done, skipped, diffs, _ = lockstep(ref, n, KNOB_WALK)
check(f"no bank 2, the lower-right knob from stop to stop at 100..1200 a turn ({done} turns): every step as stock's "
      "(accumulator, position, count 2, page, panels, labels, ids); A-D is the right-hand stop", not diffs, diffs)
n.goto(2)
check("no bank 2: no third position (as far right as it goes: position 1, A-D, page 0's labels and ids untouched)",
      n.col()[:3] == (1, 1, "A-D") and n.col()[3] == PAGE0 and n.e.r32(STEP + 0x10) == 2, n.col())
done, skipped, diffs, _ = lockstep(ref, n, SELECT)
check(f"no bank 2, {len(SEL_WAYS)} kinds of selection (app, tap, long press, A-D buttons, knobs 0-2) on page 0 and on "
      f"page 1, each with the detents after it ({done} steps): every step as stock's (stock's stepper reset included)",
      not diffs, diffs)
for page in (0, 1):
    for name, steps in touches(page).items():
        done, skipped, diffs, arrived = lockstep(ref, n, steps)
        check(f"no bank 2, page {page}, {name}: as stock (the app gets {show(arrived)})", not diffs, diffs)
n.goto(0)
n.forget()
t = n.tap(2, 2)
check("no bank 2, a tap: stock 0xfa (play / stop and select)", n.arrived[:1] == [(0xFA, 0x100 | (t & 0xFF))], n.arrived)
n.pump()
check("no bank 2: nothing ran in bank 2, the clipboard's bytes never written, no stray access (nor on stock's rig)",
      not n.b2_ran and bytes(n.e.uc.mem_read(n.clip, 0xC0)) == bytes(0xC0) and not n.unmapped and not ref.unmapped,
      ([hex(a) for a in n.b2_ran], n.unmapped, ref.unmapped))

# ---- 5b. bank 2 live, but no J3 block: stock throughout
ref, nj = Rig(image=STOCK), Rig()
nj.e.w32(nj.master + 0x56800 + 0x3E104, 0)
for x in (ref, nj):
    notes(x)
done, skipped, diffs, _ = lockstep(ref, nj, SCRIPT)
check(f"bank 2 live, no J3 block: the whole script ({done} steps: the knob from stop to stop, every selection, the "
      "buttons in any order) as stock's, every step; bank 2's halves never entered",
      nj.call(nj.e.sym["b2_live"]) == 1 and nj.call(nj.e.sym["j3_block"]) == 0 and not diffs and not nj.b2_entries
      and not nj.unmapped, diffs or (nj.b2_entries, nj.unmapped))

# ---- 5c. with the clipboard: pages 0 and 1 as stock, the panel's stock buttons as stock
ref, w = Rig(image=STOCK), Rig()
w.first()
for x in (ref, w):
    notes(x)
done, skipped, diffs, _ = lockstep(ref, w, KNOB_WALK, clip=True)
check(f"clipboard: the lower-right knob on pages 0 and 1 ({done} turns; {skipped} past A-D left out) as stock's, every "
      "step (accumulator, position, page, panels, labels, ids)", not diffs, diffs)
w.goto(1)
w.knob(400)
check("clipboard: one detent past A-D is the clipboard page (stepper count 4)",
      w.col()[:3] == (2, 2, "0x3d5c") and w.e.r32(STEP + 0x10) == 4, w.col())
done, skipped, diffs, _ = lockstep(ref, w, SELECT, clip=True)
check(f"clipboard: {len(SEL_WAYS)} kinds of selection on page 0 and on page 1, each with the detents after it ({done} "
      f"steps; {skipped} turns past A-D left out): every step as stock's - a selection resets the stepper as stock's "
      "does (FUN_080b4c80's FUN_080b074c(view + 0x1ae0, 0))", not diffs, diffs)
for page in (0, 1):
    for name, steps in touches(page, clr=False).items():
        done, skipped, diffs, arrived = lockstep(ref, w, steps, clip=True)
        check(f"clipboard, page {page}, {name}: as stock (the app gets {show(arrived)})", not diffs, diffs)

# ---- the stepper reset itself, seen at its call (FUN_080b074c on view + 0x1ae0)
resets = []


def on_set(uc, a, size, x):
    if uc.reg_read(UC_ARM_REG_R0) == STEP:             # FUN_080b074c on the lower-right stepper: (stock?, which, to)
        resets.append((x is ref, STEP - VIEW, uc.reg_read(UC_ARM_REG_R1)))


for x in (w, ref):
    x.e.uc.hook_add(UC_HOOK_CODE, on_set, x, begin=0x080B074C, end=0x080B074C)
for x in (w, ref):
    x.knob(-5000)
    act(x, ("sel", cid(0, 1)))
    x.knob(-5000)
    x.knob(600)
pre = (w.col()[:3], ref.col()[:3], w.e.r32(STEP), ref.e.r32(STEP))
resets.clear()
for x in (w, ref):
    act(x, ("sel", cid(1, 2)))                            # a cell of knobs 2 / 3's order table, not the one shown
check("clipboard, page 1, a selection: stock's FUN_080b074c(view + 0x1ae0, 0) runs, as on stock: the stepper at "
      "position 0, the page shown still A-D",
      pre == ((1, 1, "A-D"), (1, 1, "A-D"), 600, 600) and resets == [(False, 0x1AE0, 0), (True, 0x1AE0, 0)]
      and w.col()[:3] == (0, 1, "A-D") == ref.col()[:3] and w.e.r32(STEP) == 200 == ref.e.r32(STEP), (pre, resets))

# ---- 5d. the clipboard: a touch held through a relabel (page 0 <-> page 2) leaves the other buttons' touches as
#      stock's. Each case against stock's rig given the same touches less the clipboard's own (its turns past A-D, and
#      the held button's touches once it changed): what reached the app and the WATCH cells' notes.
hs, hw = Rig(image=STOCK), Rig()
hw.first()
for x in (hs, hw):
    notes(x)
TO2, TO0, TO3 = ("to", 2), ("turn", 3, -5000), ("turn", 3, 5000)
H_CLR, H_CUT, H_COPY, H_LAST = P0 + B_CLR2, P0 + B_CUT, P0 + B_COPY, P0 + B_COLOR
BOTH = [("down", "UNDO"), ("down", "OFF"), ("up", "UNDO"), ("up", "OFF")]
HELD = {
    "CUT held through a turn to page 0 (now SAVE); UNDO down, OFF down, UNDO up, OFF up; the held one up":
        ([TO2, ("down", H_CUT), TO0, *BOTH, ("up", H_CUT)], BOTH),
    "COPY held through a turn to page 0 (now LOAD); UNDO down, OFF down, UNDO up, OFF up; the held one up":
        ([TO2, ("down", H_COPY), TO0, *BOTH, ("up", H_COPY)], BOTH),
    "UNDO held through a turn to page 2 (now PSTE); page 2's CLR up without a press; the held one up":
        ([("down", "UNDO"), TO2, ("up", H_CLR), ("up", "UNDO"), TO0], [("up", "CLR")]),
    "UNDO held through a turn to page 2 (now PSTE); page 2's CLR down and up; the held one up":
        ([("down", "UNDO"), TO2, ("down", H_CLR), ("up", H_CLR), ("up", "UNDO"), TO0], [("down", "CLR"), ("up", "CLR")]),
    "page 2's CLR click, then a second CLR up":
        ([TO2, ("down", H_CLR), ("up", H_CLR), ("up", H_CLR), TO0], [("down", "CLR"), ("up", "CLR"), ("up", "CLR")]),
    "page 2's CLR held to page 3 (now COLOR) and back, CLR up":
        ([TO2, ("down", H_CLR), TO3, TO2, ("up", H_CLR), TO0], [("down", "CLR"), ("up", "CLR")]),
    "UNDO down (its release lost), to page 2 and back; UNDO down, OFF down, UNDO up, OFF up":
        ([("down", "UNDO"), TO2, TO0, *BOTH], [("down", "UNDO"), *BOTH]),
    "UNDO held to page 2 and back, UNDO up, a second UNDO up without a press":
        ([("down", "UNDO"), TO2, TO0, ("up", "UNDO"), ("up", "UNDO")], [("down", "UNDO"), ("up", "UNDO"), ("up", "UNDO")]),
    "UNDO held through a turn to page 3 (now a blank); page 3's COLOR up without a press; the held one up; back, OFF":
        ([("down", "UNDO"), TO3, ("up", H_LAST), ("up", "UNDO"), TO0, ("down", "OFF"), ("up", "OFF")], [("down", "OFF"), ("up", "OFF")]),
    "LOAD held to page 3 (now a blank) and back (LOAD again), LOAD up":
        ([("down", "blank"), TO3, TO0, ("up", "blank")], [("down", "blank"), ("up", "blank")]),
    "LOAD held to page 3 and back; UNDO down, OFF down, UNDO up, OFF up; LOAD up: no longer the last press":
        ([("down", "blank"), TO3, TO0, *BOTH, ("up", "blank")], [("down", "blank"), *BOTH]),
    "UNDO click, to page 2 and back, an UNDO up without a press":
        ([("down", "UNDO"), ("up", "UNDO"), TO2, TO0, ("up", "UNDO")], [("down", "UNDO"), ("up", "UNDO"), ("up", "UNDO")]),
}
for k, (name, (cs, ss)) in enumerate(HELD.items()):
    got = []
    for x, steps in ((hw, cs), (hs, ss)):
        for a in (TO0, ("sel", WATCH[k % len(WATCH)]), ("clear", WATCH[k % len(WATCH)])):   # (UNDO has that step to take back)
            act(x, a)
        clip0 = x.clipstate() if x is hw else None
        x.forget()
        for a in steps:
            act(x, a)
        got.append((list(x.arrived), tuple(x.count(x.layer(c, l)) for c in WATCH for l in range(4)),
                    clip0 == (x.clipstate() if x is hw else None)))
        x.forget()
    (ca, cn, cc), (sa, sn, _) = got
    check(f"clipboard, {name}: the app gets what stock's gets for its stock touches ({show(sa)}), the notes as "
          "stock's, the clipboard untouched", sa and ca == sa and cn == sn and cc, (show(ca), show(sa), cn == sn, cc))
check("no stray memory access in 5d", not hw.unmapped and not hs.unmapped, (hw.unmapped, hs.unmapped))

# =====================================================================================================================
# 6. The clipboard page as before: this build against itself with the knob's three sites as they were (the ctor's
#    count of every position, 3 then and 4 now, the turn straight to FUN_080b0b74, the selection's reset NOP'd)
before = bytearray(img)
for at, b in ((COUNT_SITE, "0421"), (0x080B5528, "fbf724fb"), (0x080B4D2E, "00bf00bf")):
    before[at - BASE:at - BASE + len(b) // 2] = bytes.fromhex(b)
BEFORE = "out/test_seqclip_before.bin"
open(BEFORE, "wb").write(bytes(before))
old, w = Rig(image=BEFORE), Rig()
first = []
for x in (old, w):
    x.first()
    first.append(x.e.r32(STEP + 0x10))
    x.knob(800)
    first.append((x.col()[:3], x.e.r32(STEP + 0x10)))
done, skipped, diffs, _ = lockstep(old, w, [("turn", 3, -5000), ("turn", 3, 5000), ("turn", 3, -400), ("turn", 3, 800),
                                          ("turn", 3, -800), ("turn", 3, 400)])
check(f"a view just built (the ctor's count 2 here, all 4 before): its first turn, 800 from position 0, lands on the "
      f"clipboard page as before (sc_knob sets the count before the stepper moves); the {done} turns after it as "
      "before, every step, count included",
      first == [4, ((2, 2, "0x3d5c"), 4), 2, ((2, 2, "0x3d5c"), 4)] and not diffs, (first, diffs))
for x in (old, w):
    notes(x)
    x.goto(2)
PAGE2, PAGE3 = [("to", 2)], [("turn", 3, 5000)]
for way in SEL_WAYS:                                      # a selection on the clipboard page, on COLOR's, then turns about it
    PAGE2 += [way, ("turn", 3, 400), ("turn", 3, -400), ("turn", 3, -400), ("turn", 3, 400)]
    PAGE3 += [way, ("turn", 3, 400), ("turn", 3, -400), ("turn", 3, 400)]
for page, steps in ((2, PAGE2), (3, PAGE3)):
    done, skipped, diffs, _ = lockstep(old, w, steps)
    check(f"{'the clipboard page' if page == 2 else 'the fourth page'}: {len(SEL_WAYS)} kinds of selection there and the turns about it "
          f"({done} steps) as before, every step, count 4 included (the knob stays on that page)", not diffs, diffs)
    r0 = (w.e.r32(STEP), w.col()[:3])
    w.forget()
    t = w.tap(0, 3)
    w.pump()
    old.tap(0, 3), old.pump()
    check("... a tap there: select only (0xfc), the knob stays there, its stepper untouched",
          w.arrived == [(0xFC, 0x100 | (t & 0xFF))] and (w.e.r32(STEP), w.col()[:3]) == r0 and r0[1] == (page, page, "0x3d5c"),
          (w.arrived, r0, w.e.r32(STEP), w.col()))
check("no stray memory access in sections 5 and 6", not w.unmapped and not old.unmapped and not ref.unmapped,
      (w.unmapped, old.unmapped, ref.unmapped))

print(f"{fails} failed")
sys.exit(min(fails, 255))
