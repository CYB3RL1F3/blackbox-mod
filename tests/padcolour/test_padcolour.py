"""Pad and sequence colours (padcolour.c, padcol_thunk.S, padcol_draw.c) and the name words (name.c: their
registration and defaults, bank 1; src/name/rename.c: reading and writing them, bank 2) under Unicorn.

Real firmware runs for: the shared pad-cell class itself - stock's constructor FUN_080a4a0c, its setRect and its draw
FUN_080a43b8 from the PATCHED image, so the two fill hooks run where the unit runs them, with stock's mute bar, labels
and outline around them; stock's status setter under padcol_status; the dot hook through its thunk with r4 = the
overlay; the CLUT load; registration and defaults through the real chains (chop_register, chop_defaults, seq_defaults).
Stubbed: the settings store (FUN_08098d0c / FUN_08097ce8 / FUN_08093e9c / FUN_08093ecc: a model, also written into the
store's own memory in stock's layout, which padcol_draw.c reads itself), the fill and outline
primitives (recorded), the label draw, the DMA2D's CLUT functions (recorded), stock's register / add functions.
Checked: Auto, a colour idle, playing and selected on a Pads cell; the label colour follows the fill and goes back to
stock when the colour is taken off; out-of-range values read as Auto; the Mixer's and the FX grid's pad cells (both pages) as
the Pads screen's, their pad found by where the cell sits, and their playing shade (padcol_frame); the FX grid's FX cells and any
other view's (layer grid, EXT) stock's; a Sequence Grid
cell and its empty-step dots; a start / stop of a coloured pad asks for a full redraw (an Auto pad does not); the CLUT
load (74 entries, live palette first, both layers) happens once, on a frame redrawn whole; the
Color row on every pad Conf page and the Seq tab; every hook in place; a name round-trips through the three words.
NOT run: the glass (the colours as they look, the double frame of a selected coloured pad), the Sequence Grid's real
overlay draw (test_padcost.py runs it), a project saved and loaded on the unit.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn import UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_SP

from emu import Emu

BASE = 0x08040000

def decode_bl(image, addr):
    """The target of the 4-byte BL at addr (findbl.py's decoder)."""
    o = addr - BASE
    h1, h2 = struct.unpack_from("<HH", image, o)
    if h1 >> 11 != 0b11110 or (h2 >> 14) != 0b11:
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = 1 - (j1 ^ s_), 1 - (j2 ^ s_)
    imm = (s_ << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 25) if s_ else imm)


IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)                   # backup SRAM + the RCC page: chop_register asks b2_present (Wavetable)
e.uc.mem_map(0x58024000, 0x1000)
img = open(IMG, "rb").read()
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


P_COLOR, NAMES = 0x181, (0x185, 0x187, 0x18A)
table = open("src/padcolour/padcolour_table.inc").read()
argb = [int(w, 16) for w in re.findall(r"0x(ff[0-9a-f]{6})u", table)]
IDLE, PLAY = argb[:20], argb[20:]
LABEL = [list(map(int, row.split(","))) for row in re.findall(r"\{([0-9, ]+)\}", table.split("padcol_label_pal")[1])]

# ---- the store: stock's get / set stubbed on a model, which is also written into the store's own memory (stock's
# layout: entries at +4, count at +0xa, 8-byte entries {u16 id, -, i32 value}), after FILLER other entries as on the
# unit, where Color comes late: padcol_draw.c reads the entries itself ----
STORE_PAD, STORE_SEQ = 0x24060000, 0x24061000
FILLER = {STORE_PAD: 90, STORE_SEQ: 12}


def mirror(st):
    items = [(0x200 + i, 0) for i in range(FILLER[st])] + list(values[st].items())
    e.uc.mem_write(st, struct.pack("<IIHHH", 0, st + 0x100, 3, len(items), 110))
    e.uc.mem_write(st + 0x100, b"".join(struct.pack("<HHI", pid, 0, v & 0xFFFFFFFF) for pid, v in items))


class Model(dict):
    def __init__(self, st, d):
        super().__init__(d)
        self.st = st

    def __setitem__(self, pid, v):
        super().__setitem__(pid, v)
        mirror(self.st)


class Stores(dict):
    def __setitem__(self, st, d):
        super().__setitem__(st, Model(st, d))
        mirror(st)


values = Stores()
values[STORE_PAD], values[STORE_SEQ] = {}, {}
e.stub(0x08098D0C, value=STORE_PAD)                 # pad ref -> its store
e.stub(0x08097CE8, value=STORE_SEQ)                 # seq ref, layer -> its cell (store first)
asked = []


def setting():
    st, pid = e.arg(0), e.arg(1)
    asked.append((st, pid))
    e.uc.reg_write(UC_ARM_REG_R0, values.get(st, {}).get(pid, 0) & 0xFFFFFFFF)


e.stub(0x08093E9C, setting, value=None)
e.stub(0x08093ECC, lambda: values[e.arg(0)].__setitem__(e.arg(1), e.arg(2) & 0xFFFFFFFF) if e.arg(0) in values
       else values.__setitem__(e.arg(0), {e.arg(1): e.arg(2) & 0xFFFFFFFF}))
for st in (STORE_PAD, STORE_SEQ):                   # a store read without stock's get (padcol_draw.c) counts as asked too
    e.uc.hook_add(UC_HOOK_MEM_READ, lambda uc_, acc, a, size, v, st=st: asked.append((st, "read")), begin=st, end=st + 0xF)
draws = []


def rect(a):
    return tuple(struct.unpack("<4i", e.uc.mem_read(a, 16)))


e.stub(0x0808EA22, lambda: draws.append(("fill", rect(e.arg(0)), e.arg(1))))
e.stub(0x0808E994, lambda: draws.append(("outline", rect(e.arg(0)), e.arg(1))))
e.stub(0x080C3D2C, lambda: draws.append(("label", e.arg(0), e.r8(e.arg(0) + 0x53))))

# ---- a Pads cell, built by stock ----
VIEW_PADS, VIEW_MIX, VIEW_SEQ = 0x24050000, 0x24052000, 0x24054000
for v, vt in ((VIEW_PADS, 0x080F0E50), (VIEW_MIX, 0x080F0F10), (VIEW_SEQ, 0x080F0E90)):
    e.w32(v, vt)
CELL, R, DC = 0x24058000, 0x24057F00, 0x24057E00
e.call(0x080A4A0C, CELL)
e.uc.mem_write(R, struct.pack("<4i", 65, 56, 63, 54))
e.call(0x080A4292, CELL, R)
e.uc.mem_write(CELL + 0x38, struct.pack("<H", 0x11))
for off, v in ((0x17B, 0), (0x188, 0), (0x19C, 1), (0x189, 1)):
    e.uc.mem_write(CELL + off, bytes([v]))


def draw(parent, colour=None, selected=0, status=-100, seq_on=0):
    e.w32(CELL + 0x2C, parent)
    values[STORE_PAD] = {} if colour is None else {P_COLOR: colour}
    values[STORE_SEQ] = {} if colour is None else {P_COLOR: colour}
    e.uc.mem_write(CELL + 0x178, bytes([selected]))
    e.uc.mem_write(CELL + 0x190, struct.pack("<i", status))
    e.uc.mem_write(CELL + 0x19E, bytes([seq_on]))
    e.uc.mem_write(DC, bytes([1, 0, 0, 0]) + struct.pack("<I", 0x24070000))
    draws.clear()
    e.call(0x080A43B8, CELL, DC)
    return [d for d in draws if d[0] != "label"], [d[2] for d in draws if d[0] == "label"]


cr = (65, 56, 63, 54)
d, lab = draw(VIEW_PADS)
check("Auto: stock's grey fill, stock's label colour", d[:1] == [("fill", cr, 1)] and set(lab) == {3}, (d, lab))
d, lab = draw(VIEW_PADS, colour=5)
check("Amber idle: the cell filled with its idle shade (CLUT 38)", d[:1] == [("fill", cr, 34 + 4)], d)
check("...and the labels take the label that reads on it", set(lab) == {LABEL[0][4]}, (lab, LABEL[0][4]))
d, lab = draw(VIEW_PADS, colour=5, status=500)
check("Amber playing (progress 500): the playing shade (CLUT 58)", d[:1] == [("fill", cr, 54 + 4)], d)
d, _ = draw(VIEW_PADS, colour=13, selected=1)
check("Blue selected: its colour, then stock's pink as a double frame one pixel inside the edge (stock's white playing "
      "outline goes on the edge itself)", d[:3] == [("fill", cr, 34 + 12), ("outline", (66, 57, 61, 52), 4),
                                                   ("outline", (67, 58, 59, 50), 4)], d)
d, _ = draw(VIEW_SEQ, colour=13, selected=1, seq_on=1)
check("...a Sequence Grid cell selected AND playing: stock's white outline on the edge, the pink double frame still whole "
      "inside it",
      ("outline", cr, 3) in d and d.index(("outline", cr, 3)) > d.index(("outline", (67, 58, 59, 50), 4))
      and ("outline", (66, 57, 61, 52), 4) in d, d)
e.uc.mem_write(CELL + 0x189, b"\0")              # muted: stock paints its red bar over the top 4 rows
d, _ = draw(VIEW_PADS, colour=1)
check("Red, muted: its colour, a dark band (2) over the top 6 rows, then stock's red mute bar (12) on that band, so the "
      "bar reads on every colour", d[:3] == [("fill", cr, 34), ("fill", (65, 104, 63, 6), 2), ("fill", (65, 106, 63, 4), 12)], d)
d, _ = draw(VIEW_PADS)
check("...an Auto muted pad: stock's grey and red bar only, no band", d[:2] == [("fill", cr, 1), ("fill", (65, 106, 63, 4), 12)], d)
e.uc.mem_write(CELL + 0x189, b"\1")
d, lab = draw(VIEW_PADS, colour=0)
check("colour taken off: stock's fill and the label back to 3", d[:1] == [("fill", cr, 1)] and set(lab) == {3}, (d, lab))
d, _ = draw(VIEW_PADS, colour=99)
check("a value the loader brought back out of range reads as Auto", d[:1] == [("fill", cr, 1)], d)
d, _ = draw(VIEW_PADS, colour=21)
check("...21 too (the list is Auto + 20)", d[:1] == [("fill", cr, 1)], d)
# ---- the Mixer and the FX grid: the same look, the pad found by the cell's place in its view ----
refs = []
e.stub(0x08098D0C, lambda: refs.append(e.r16(e.arg(1) + 4)), value=STORE_PAD)
FXCOPY = 0x24062800                              # fxsend.c's / fx34.c's copy of the grid's vtable: stock's tick in word 0
e.w32(FXCOPY, 0x080AC3B5)
OTHER = 0x24062900                               # any other view (the layer grid, EXT): a vtable of its own
e.w32(OTHER, 0x080F1000)
VIEWS = (("Mixer", 0x080F0F10, 0x3AC), ("FX grid", 0x080F0808, 0x34), ("FX grid (fx34.c's vtable copy)", FXCOPY, 0x34))


def at(vt, first, row, col, extra=0):
    view = CELL - first - row * 0x680 - col * 0x1A0 - extra
    e.w32(view, vt)
    return view


for name, vt, first in VIEWS:
    refs.clear()
    d, lab = draw(at(vt, first, 2, 1), colour=5)
    check(f"{name} pad cell (row 2, col 1), Amber: its idle shade and the label that reads on it, pad 0x21's store",
          d[:1] == [("fill", cr, 34 + 4)] and set(lab) == {LABEL[0][4]} and refs == [0x21], (d, lab, refs))
    d, _ = draw(at(vt, first, 3, 3), colour=13, selected=1)
    check(f"...{name} selected (pad 0x33): its colour and stock's pink double frame inside the edge",
          d[:3] == [("fill", cr, 34 + 12), ("outline", (66, 57, 61, 52), 4), ("outline", (67, 58, 59, 50), 4)]
          and refs[-1] == 0x33, (d, refs))
    d, _ = draw(at(vt, first, 0, 0), colour=5, status=500)
    check(f"...{name} playing (the status padcol_frame keeps): the playing shade", d[:1] == [("fill", cr, 54 + 4)], d)
    e.uc.mem_write(CELL + 0x189, b"\0")
    d, _ = draw(at(vt, first, 0, 2), colour=1)
    check(f"...{name} muted: the dark band under stock's red bar",
          d[:3] == [("fill", cr, 34), ("fill", (65, 104, 63, 6), 2), ("fill", (65, 106, 63, 4), 12)], d)
    e.uc.mem_write(CELL + 0x189, b"\1")
    d, lab = draw(at(vt, first, 2, 1), colour=0, selected=1)
    check(f"...{name} Auto: stock's pink fill and label colour", d[:1] == [("fill", cr, 4)] and set(lab) == {3}, (d, lab))
e.uc.mem_write(CELL + 0x11B, b"\6")              # ccvis.c's cyan: a Mixer Level a controller drives (put back after the draw)
d, lab = draw(at(0x080F0F10, 0x3AC, 1, 1), colour=5)
check("a Mixer value in ccvis.c's cyan stays cyan on a coloured pad (its other labels take the colour's)",
      lab.count(6) == 1 and set(lab) == {6, LABEL[0][4]}, lab)
d, lab = draw(at(0x080F0F10, 0x3AC, 1, 1), colour=0)
check("...and on an Auto pad", lab.count(6) == 1 and set(lab) == {6, 3}, lab)
e.uc.mem_write(CELL + 0x11B, b"\3")
asked.clear()
for what, view, sel in (("the FX grid's FX 1 cell (its row 4)", at(0x080F0808, 0x34, 4, 0), 0),
                        ("a Mixer child not on a cell's place", at(0x080F0F10, 0x3AC, 0, 0, 0x100), 0),
                        ("any other view's cell (layer grid, EXT)", OTHER, 1)):
    d, lab = draw(view, colour=5, selected=sel)
    check(f"{what}: stock's fill and label, no store asked", d[:1] == [("fill", cr, 4 if sel else 1)] and set(lab) == {3}
          and not asked, (d, lab, asked))

# ---- padcol_frame: the Mixer's and the FX grid's playing shade ----
GUIP = 0x24063000
e.w32(0x24002E6C, GUIP)
prog = {}
e.stub(0x0809A96C, lambda: e.w32(e.arg(0) + 8, prog.get(e.r16(e.arg(2) + 4), -100) & 0xFFFFFFFF))


def frame(vt, first, colour, status):
    e.w32(GUIP + 0x2B4, at(vt, first, 1, 2))
    values[STORE_PAD] = {} if colour is None else {P_COLOR: colour}
    prog.clear()
    prog[0x12] = status
    e.uc.mem_write(CELL + 0x17C, b"\0")
    e.call("padcol_frame")
    return e.r8(CELL + 0x17C), e.r32(CELL + 0x190)


for name, vt, first in VIEWS:
    e.w32(CELL + 0x190, 0xFFFFFF9C)
    check(f"{name} on screen: a coloured pad that starts playing takes its status and is redrawn whole",
          frame(vt, first, 3, 250) == (1, 250))
    check(f"...{name}: not redrawn again while it keeps playing", frame(vt, first, 3, 400) == (0, 400))
    check(f"...{name}: redrawn when it stops", frame(vt, first, 3, -100) == (1, -100))
    e.w32(CELL + 0x190, 0xFFFFFF9C)
    check(f"...{name}: an Auto pad left alone", frame(vt, first, None, 250) == (0, -100))
e.w32(GUIP + 0x2B4, VIEW_PADS)
asked.clear()
e.call("padcol_frame")
check("any other screen (the Pads screen: its own tick sets the status): padcol_frame asks no store", not asked, asked)
e.w32(0x24002E6C, 0)
e.stub(0x08098D0C, value=STORE_PAD)
d, _ = draw(0, colour=5)
check("a cell with no parent is left to stock", d[:1] == [("fill", cr, 1)], d)
d, _ = draw(VIEW_SEQ, colour=8)
check("Sequence Grid cell, Lime idle (its store via the seq ref, layer 0)", d[:1] == [("fill", cr, 34 + 7)], d)
d, _ = draw(VIEW_SEQ, colour=8, seq_on=1)
check("...and playing", d[:1] == [("fill", cr, 54 + 7)] and ("outline", cr, 3) in d, d)

# ---- start / stop redraws ----
def status(colour, old, new):
    values[STORE_PAD] = {} if colour is None else {P_COLOR: colour}
    e.w32(CELL + 0x2C, VIEW_PADS)
    e.uc.mem_write(CELL + 0x190, struct.pack("<i", old))
    e.uc.mem_write(CELL + 0x17C, b"\0")
    e.call("padcol_status", CELL, new)
    return e.r8(CELL + 0x17C), e.r32(CELL + 0x190)


check("a coloured pad that starts playing is redrawn whole (and stock's status is set)", status(3, -100, 0) == (1, 0))
check("...and when it stops", status(3, 900, -100) == (1, -100))
check("...but not while it keeps playing", status(3, 100, 200)[0] == 0)
check("an Auto pad is never redrawn whole for this", status(None, -100, 0)[0] == 0)

# ---- the Sequence Grid's dots through the thunk ----
def dot(row, col, colour, playing=0, stock_colour=0x10):
    ov = VIEW_SEQ + 0x1B08 + row * 0x610 + col * 0x184
    cell = VIEW_SEQ + 0x34 + row * 0x680 + col * 0x1A0
    e.w32(ov + 0x2C, VIEW_SEQ)
    e.uc.mem_write(cell + 0x19E, bytes([playing]))
    e.uc.mem_write(cell + 0x38, struct.pack("<H", row << 4 | col))
    values[STORE_SEQ] = {} if colour is None else {P_COLOR: colour}
    e.uc.mem_write(R, struct.pack("<4i", 10, 20, 2, 2))
    e.uc.reg_write(UC_ARM_REG_R4, ov)
    draws.clear()
    e.call("padcol_dot_thunk", R, stock_colour, 0x24070000)
    return draws[0][2]


check("dots of a coloured sequence (row 2, col 3) take its playing shade over the idle fill", dot(2, 3, 16) == 54 + 15, dot(2, 3, 16))
check("...and the idle shade while it plays (so they stay visible)", dot(2, 3, 16, playing=1) == 34 + 15)
check("Auto sequence: stock's dot colour", dot(1, 1, None) == 0x10)
check("dots past Step Count (colour 1) stay stock", dot(0, 0, 16, stock_colour=1) == 1)

# ---- the CLUT ----
GUI, SURF = 0x24040000, 0x24044000
e.uc.mem_map(0x52001000, 0x1000)
e.uc.mem_write(GUI + 0x274, struct.pack("<IHHBB", SURF, 320, 240, 5, 1))
e.uc.mem_write(0x24000000, struct.pack("<34I", *range(0xFF000000, 0xFF000000 + 34)))
dma = []
e.stub(0x0807AF64, lambda: dma.append(("cfg", e.arg(1), e.arg(2), e.arg(3), e.r32(e.uc.reg_read(UC_ARM_REG_SP)))), value=0)
e.stub(0x0807AB8C, lambda: dma.append(("on", e.arg(1))), value=0)
e.stub(0x0807ABC2, value=0)
FULL = GUI + 0x280 + 0x38                          # the GUI holder's "a full pass is coming this compose" (a screen shown)
e.uc.mem_write(GUI + 0x2B8, b"\0\0")
e.call("padcol_clut", GUI)
check("on a frame that is not redrawn whole: not even a look (never a redraw of its own)", not dma, dma)
e.uc.mem_write(FULL, b"\1")
e.call("padcol_clut", GUI)
clut = list(struct.unpack("<74I", e.uc.mem_read(SURF, 74 * 4)))
check("a frame redrawn whole, the shades not in the DMA2D's CLUT: one 74-entry load for both layers", dma == [("cfg", SURF, 0, 73, 0), ("on", 0), ("cfg", SURF, 0, 73, 1), ("on", 1)], dma)
check("...the live palette first (whatever theme is on), then idle 34..53, playing 54..73",
      clut[:34] == list(range(0xFF000000, 0xFF000000 + 34)) and clut[34:54] == IDLE and clut[54:] == PLAY)
check("...and no redraw asked for of its own (the full pass paints over the surface's first 296 bytes)",
      e.r8(GUI + 0x2B8) == 1 and e.r8(GUI + 0x2B9) == 0)
for base in (0x52001400, 0x52001800):
    e.uc.mem_write(base, struct.pack("<74I", *clut))
dma.clear()
e.call("padcol_clut", GUI)
check("once the DMA2D holds them: nothing more, even on a full pass", not dma)
e.uc.mem_write(0x52001400 + 40 * 4, b"\0\0\0\0")
e.uc.mem_write(FULL, b"\0")
e.call("padcol_clut", GUI)
check("an entry gone (the splash, a reload): nothing until the next full pass - the splash is not fought", not dma)
e.uc.mem_write(FULL, b"\1")
e.call("padcol_clut", GUI)
check("...which loads them again", len(dma) == 4)

# ---- registration and defaults ----
reg = []
e.stub(0x0808C0D8, lambda: reg.append(("list", e.arg(1), e.cstr(e.arg(2)), e.r32(e.uc.reg_read(UC_ARM_REG_SP)),
                                       e.cstr(e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 4)),
                                       [e.cstr(e.r32(e.arg(3) + 4 * i))      # the first 3 names, or all of a shorter
                                        for i in range(min(3, e.r32(e.uc.reg_read(UC_ARM_REG_SP))))])))   # list (2.6: Off / On)
e.stub(0x0808C12C, lambda: reg.append(("num", e.arg(1), e.cstr(e.arg(3)), e.r32(e.uc.reg_read(UC_ARM_REG_SP)),
                                      e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 4) & 0xFFFFFFFF, e.cstr(e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 8)))))
e.call("chop_register", 0x24001000)
col = [r for r in reg if r[1] == P_COLOR]
check("Color: registered once, 21 entries (Auto, Red, Crimson..), xml 'color'",
      col == [("list", P_COLOR, "Color:", 21, "color", ["Auto", "Red", "Crimson"])], col)
nm = [r for r in reg if r[1] in NAMES]
check("the name's three words registered as numbers 0..0x7fffffff, xml name1..name3",
      nm == [("num", i, "Name:", 0, 0x7FFFFFFF, f"name{k + 1}") for k, i in enumerate(NAMES)], nm)
# without bank 2 (erased while the app is built: b2_present() 0) the colours are not drawn: JOEBOX 2's pattern, the row
# stays (a project keeps its colours: same id, same xml name) and its entries read Auto (the stock look, as JOEBOX 2's
# lists keep Off / Stock / Plate) and "---" for the 20 colours
kept_b2 = bytes(e.uc.mem_read(0x08100000, 0xE0000))
e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
reg.clear()
e.stub(0x0808C0D8, lambda: reg.append(("list", e.arg(1), e.cstr(e.arg(2)), e.r32(e.uc.reg_read(UC_ARM_REG_SP)),
                                       e.cstr(e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 4)),
                                       [e.cstr(e.r32(e.arg(3) + 4 * i)) for i in range(e.r32(e.uc.reg_read(UC_ARM_REG_SP)))])))
e.w32(0x2401F4FC, 0x24070000)                    # the registry (chop_register writes the Mode list's names there)
e.uc.mem_write(0x24070000, bytes(500 * 0x1C))
e.call("chop_register", 0x24001000)
col = [r for r in reg if r[1] == P_COLOR]
nm = [r for r in reg if r[1] in NAMES]
check("bank 2 erased: Color registered all the same (21 entries, xml 'color'), Auto then 20 '---'; the name's words "
      "as with bank 2", col == [("list", P_COLOR, "Color:", 21, "color", ["Auto"] + ["---"] * 20)]
      and nm == [("num", i, "Name:", 0, 0x7FFFFFFF, f"name{k + 1}") for k, i in enumerate(NAMES)], (col, nm))
e.uc.mem_write(0x08100000, kept_b2)
added = []
e.stub(0x08093EF6, lambda: added.append((e.arg(1), e.arg(2))))
e.call("chop_defaults", STORE_PAD)
check("pad defaults (every pad cell type): ChopShop off, Wavetable off and Oscillator off (and their rows' first values, the Wavetable's Unison 3 last), then Color Auto and an empty name",
      added == [(0x14D, 0), (0x18B, 0), (0x192, 0), (0x193, 1000), (0x163, 9), (0x165, 0), (0x13D, 0), (0x13E, 50), (0x13F, 0),
                (0x140, 0), (0x141, 0), (0x142, 1), (0x164, 0), (P_COLOR, 0)] + [(i, 0) for i in NAMES], added)
added.clear()
e.call("seq_defaults", STORE_SEQ, 0x7A, 0)
check("sequence defaults: stock's last add (0x7a = 0), EUCLID off (0x195 = 0, 2.5), then Color Auto and an empty name",
      added == [(0x7A, 0), (0x195, 0), (P_COLOR, 0)] + [(i, 0) for i in NAMES], added)

# ---- names: three words of four characters ----
NAMEBUF = 0x24062000
e.uc.mem_write(NAMEBUF, b"Strings Pad\0")
values[STORE_PAD] = {}
e.call("name_set", STORE_PAD, NAMEBUF)
words = [values[STORE_PAD].get(i, 0) for i in NAMES]
check("'Strings Pad' packs into three positive words", words == [0x69727453, 0x2073676E, 0x646150] and all(w < 0x80000000 for w in words),
      [hex(w) for w in words])
e.uc.mem_write(NAMEBUF + 0x100, bytes(16))
n = e.call("name_get", STORE_PAD, NAMEBUF + 0x100)
e.uc.reg_read(UC_ARM_REG_R0)
check("...and reads back", e.cstr(NAMEBUF + 0x100) == "Strings Pad", e.cstr(NAMEBUF + 0x100))
e.uc.mem_write(NAMEBUF, b"A much longer name\0")
e.call("name_set", STORE_PAD, NAMEBUF)
e.call("name_get", STORE_PAD, NAMEBUF + 0x100)
check("a longer name is cut at 12 characters", e.cstr(NAMEBUF + 0x100) == "A much longe", e.cstr(NAMEBUF + 0x100))
e.uc.mem_write(NAMEBUF, b"Hi\0")
e.call("name_set", STORE_PAD, NAMEBUF)
check("a shorter name clears the words after it", [values[STORE_PAD].get(i, 0) for i in NAMES] == [0x6948, 0, 0])
e.uc.mem_write(NAMEBUF, b"\0")
e.call("name_set", STORE_PAD, NAMEBUF)
e.call("name_get", STORE_PAD, NAMEBUF + 0x100)
check("an empty name clears it", e.cstr(NAMEBUF + 0x100) == "" and not any(values[STORE_PAD].get(i, 0) for i in NAMES))

# ---- the image ----
def word16(a):
    return struct.unpack_from("<H", img, a - BASE)[0]


ROWS = (0x080EFD50, 0x080EFBE6, 0x080EFA7E, 0x080EF916, 0x080EF644, 0x080EF4E0, 0x080EF376, 0x080EF20E, 0x080EF0A4)
check("Color on every pad Conf page (Sample, Multisample, Clip, Slicer, Granular; both copies), each list still ended by 0",
      all(word16(a) == P_COLOR and word16(a + 2) == 0 for a in ROWS), [hex(word16(a)) for a in ROWS])
check("...and on the Seq tab (DispMode PADS / KEYS and MIDI), 5 ids there (FUN_080996b0 holds 9)",
      all(word16(a) == P_COLOR and word16(a + 2) == 0 and all(word16(a - 2 * k) for k in range(1, 5)) for a in (0x080EEF30, 0x080EEEE8)))
SITES = {0x080A444C: "padcol_fill", 0x080A4440: "padcol_fill", 0x080B47D0: "padcol_status", 0x080C196E: "padcol_dot_thunk",
         0x08094426: "seq_defaults"}
bad = [(hex(a), n) for a, n in SITES.items() if decode_bl(img, a) != e.sym[n] & ~1]
check("every hook in place: the two fills, the status setter, the dots, the sequence defaults", not bad, bad)
check("padcol_frame runs once a GUI frame (wt_poll_b2) and is bank 2's", 0x08100000 <= e.sym["padcol_frame"] < 0x081E0000
      and "padcol_frame();" in open("src/wavetable/wavetable_b2.c").read())
check("a pad's store holds 144 entries (110 + a Slicer's 8 slice Direction words + the pad filter's and delay's 9, 2.10, + a Granular pad's 7 and a Clip's Speed and Texture, 2.12): the cell create's pad entry 0x080949e4 and FUN_08093f20's own site 0x08093f26 "
      "(they must stay equal; test_stores.py: none dropped); a sequence's layer stores are 96 (the entry 0x080949e8: "
      "a layer holds 15 with its colour and name)",
      img[0x08093F26 - BASE:0x08093F28 - BASE] == bytes.fromhex("9021") and img[0x080949E4 - BASE:0x080949E6 - BASE]
      == bytes.fromhex("9021") and img[0x080949E8 - BASE:0x080949EA - BASE] == bytes.fromhex("6021"))
check("the Mixer's own mute fills (solo.c) are still solo's", decode_bl(img, 0x080A43E0) == e.sym["solo_mute_fill"] & ~1)
B2LO, B2HI = 0x08100000, 0x081E0000
check("what only bank 2 live draws or reads is bank 2's: padcol_of (padcol_draw.c), name_get / name_set (rename.c); the "
      "names' registration and defaults stay in bank 1 (name.c), as the colour's (padcolour.c)",
      all(B2LO <= e.sym[n] < B2HI for n in ("padcol_of", "name_get", "name_set"))
      and all(e.sym[n] < B2LO for n in ("name_register", "name_defaults", "padcol_register", "padcol_defaults", "seq_defaults")))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
