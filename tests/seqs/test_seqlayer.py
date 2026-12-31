"""A sequence's Color is the sequence's, not one pattern's (src/seqs/seqlayer_thunk.S, hooked by patches/padcolour.py).

Stock keeps a sequence's own settings in layer 0 by a hard-coded list in its get (FUN_08099504) and its set (FUN_0809fa50);
every other id goes to the CURRENT pattern, layer = setting 0xc0 of layer 0. Color 0x181 is not on that list, so before
the thunk a colour chosen with pattern B current went to layer B, where nothing that draws looks. seq_layer_get /
seq_layer_set replace each one's `bl FUN_08093e9c` that reads 0xc0 (@0x08099654, @0x0809fe48): 0 for Color, stock's
read for anything else.

Real firmware runs for all of it, from the PATCHED image: the cell-type table, the registry with the mod's own
registrations (FUN_0808C158), the app's constructor FUN_0809a028 (its data block through FUN_08090298 / FUN_0808FD30:
20 sequences x 4 pattern layers, type 0x47; the clipboard, undo and scratch cells), the app's message handler
FUN_080a1718 with message 0x6e (the Seq tab's knob: the mod's chop_set, then stock's set FUN_0809fa50 and the thunk),
the get FUN_08099504, the Seq tab's page builder FUN_08098d40, the Sequence Grid's draws on a grid view of the test's
own (the cell's fill padcol_fill -> padcol_fill_b2, the empty-step dots padcol_dot_thunk -> padcol_dot_b2, the name
strip seqov_draw: each finds the sequence's store from its cell itself, through fw_seq_cell), padcol_index, the thunk
itself. Stubbed: the engine's two messages (a parameter, FUN_0804c59c; a sequence's events, FUN_0804c7e8) and the
app queue post FUN_080b5758 (all recorded), the out-of-memory hang (raises), and for the draws fw_fill (recorded),
stock's step dots and the name's text.
Checked: both hook sites call the thunk where stock read 0xc0; the thunk on its own; with pattern B and with pattern D
current the Color goes to layer 0 only (the patterns keep their own values), the engine hears layer 0, the get, the
page builder, the grid's fill, its dots and the name strip all show layer 0's; Step Len 0x85 and Step Count 0x86 still
go to the current pattern, MIDI Out 0x6b to layer 0; a sweep over every registered id (set + get, whole RAM compared) on this image and on the same
image with stock's two bls put back: only 0x181 differs.
NOT run: the GUI's knob and its redraw, the engine's side of the message, undo / copy / paste of a sequence, a save and
load (test_savexml.py), hardware.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R8,
                               UC_ARM_REG_SP)

from emu import ARGS, BASE, RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
img = open(IMG, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
APP = 0x24020088
DATA = APP + 0x1840                                  # the app's data block
HEAP_TOP, PERM_LOW, HEAP_HEAD = 0x24000088, 0x2400008C, 0x24002E7C
REF, MSG, OUT, LIST = 0x2405E000, 0x2405E040, 0x2405E080, 0x2405E100
GET, SET, FW_SETTING, APP_MSG, PAGE = 0x08099504, 0x0809FA50, 0x08093E9C, 0x080A1718, 0x08098D40
GET_SITE, SET_SITE = 0x08099654, 0x0809FE48
P_COLOR, P_LAYER, P_STEPLEN, P_STEPCOUNT, P_MIDIOUT = 0x181, 0xC0, 0x85, 0x86, 0x6B
ROW, COL = 2, 3

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def decode_bl(image, addr):
    h1, h2 = struct.unpack_from("<HH", image, addr - BASE)
    if h1 >> 11 != 0b11110 or h2 >> 14 != 0b11 or not h2 & 0x1000:
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    imm = (s_ << 24) | ((1 - (j1 ^ s_)) << 23) | ((1 - (j2 ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 25) if s_ else imm)


def bl(at, target):
    off = target - (at + 4)
    s_, i1, i2 = (off >> 24) & 1, (off >> 23) & 1, (off >> 22) & 1
    return struct.pack("<HH", 0xF000 | (s_ << 10) | ((off >> 12) & 0x3FF),
                       0xD000 | ((~i1 ^ s_) & 1) << 13 | ((~i2 ^ s_) & 1) << 11 | ((off >> 1) & 0x7FF))


class Rig:
    """The patched image booted as far as the app's data block. stock_bls: stock's two `bl FUN_08093e9c` put back."""

    def __init__(self, stock_bls=False):
        e = self.e = Emu(IMG, ELF)
        e.uc.mem_map(0xC0000000, 0x4000000)                 # SDRAM: the permanent allocator's arena
        e.uc.mem_map(0x2001D000, 0x3000)                    # DTCM's top: an EQ record's reset clears eqx.h's block
        e.uc.mem_map(0x38800000, 0x1000)
        e.uc.mem_map(0x58024000, 0x1000)
        e.uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's initialised data
        if stock_bls:
            e.uc.mem_write(GET_SITE, bl(GET_SITE, FW_SETTING))
            e.uc.mem_write(SET_SITE, bl(SET_SITE, FW_SETTING))
        self.engine, self.posts, self.ran = [], [], []

        def engine():
            sp = e.uc.reg_read(UC_ARM_REG_SP)
            self.engine.append((e.arg(1), e.arg(2), e.arg(3), e.r32(sp + 4) & 0xFF))   # cell, id, value, layer
            e.ret(0)

        def oom():
            raise RuntimeError("out of permanent SDRAM: FUN_0804436c's hang (b .)")

        def engine_seq():
            self.engine.append(("events", e.arg(1), e.arg(2), e.arg(3)))                  # cell, .., layer
            e.ret(0)

        e.stubs[0x0804C59C] = engine
        e.stubs[0x0804C7E8] = engine_seq
        e.stubs[0x080B5758] = lambda: (self.posts.append(e.r16(e.arg(1))), e.ret(0))
        e.stubs[0x0808A37C] = oom
        for name, at in (("chop_set", e.sym["chop_set"]), ("set", SET), ("get", GET),
                         ("seq_layer_get", e.sym["seq_layer_get"]), ("seq_layer_set", e.sym["seq_layer_set"])):
            e.stubs[at & ~1] = lambda name=name: self.ran.append(name)   # observers: the real code runs
        e.w32(HEAP_TOP, 0xC4000000)
        e.w32(PERM_LOW, 0xC0000000)
        e.w32(HEAP_HEAD, 0)
        self.call(0x08094C64)                               # the cell-type table
        self.call(0x0808E4E8)
        e.uc.mem_write(0x24030000, bytes(0x100))
        self.call(0x0808C158, 0x24030000)                   # the registry, the mod's registrations with it
        e.uc.mem_write(APP, bytes(0xF000))
        self.call(0x08090298, DATA)                         # the data block ...
        self.call(0x0809A028, APP)                          # ... and the app's cells: FUN_0808FD30 builds the block
                                                            # (pads, 20 sequences x 4 layers, ...), then the clipboard,
                                                            # the undo and scratch cells a set may copy into

    def call(self, fn, *args, stack=(), regs=None):
        e = self.e
        for i, v in enumerate(args):
            e.uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
        for reg, v in (regs or {}).items():
            e.uc.reg_write(reg, v & 0xFFFFFFFF)
        for k, v in enumerate(stack):
            e.w32(STACK + 4 * k, v)
        e.uc.reg_write(UC_ARM_REG_SP, STACK)
        e.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        e.uc.emu_start(fn | 1, RET, count=500_000_000)
        assert e.uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn:#x} did not return: pc {e.uc.reg_read(UC_ARM_REG_PC):#x}"
        return e.uc.reg_read(UC_ARM_REG_R0)

    def layer(self, sub, row=ROW, col=COL):
        return DATA + 0x3C0 + col * 0xB0 + row * 0x370 + sub * 0x2C

    def entries(self, st):
        e = self.e
        en, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA)
        raw = bytes(e.uc.mem_read(en, 8 * n))
        return {struct.unpack_from("<H", raw, 8 * k)[0]: struct.unpack_from("<i", raw, 8 * k + 4)[0] for k in range(n)}

    def per_layer(self, pid):
        return [self.entries(self.layer(k)).get(pid) for k in range(4)]

    def poke(self, sub, pid, value):
        """write a layer's setting straight into its store (no message)"""
        st = self.layer(sub)
        en, n = self.e.r32(st + 4) & 0xFFFFFFFF, self.e.r16(st + 0xA)
        k = next(k for k in range(n) if self.e.r16(en + 8 * k) == pid)
        self.e.w32(en + 8 * k + 4, value)

    def ref(self, row=ROW, col=COL):
        self.e.uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, 0x100 | row << 4 | col, 0))   # a Seq-layer cell ref
        return REF

    def forget(self):
        self.engine.clear()
        self.posts.clear()
        self.ran.clear()

    def msg(self, pid, value):
        """the app's message 0x6e, as the Seq tab's knob sends it: {type, .., cell @+8, id @+0xc, value, extra}"""
        self.forget()
        self.e.uc.mem_write(MSG, struct.pack("<H6xIIii", 0x6E, 0x100 | ROW << 4 | COL, pid, value, 0))
        return self.call(APP_MSG, APP, MSG)

    def set(self, pid, value):
        self.forget()
        return self.call(SET, APP, self.ref(), pid, value, stack=(0, 0))

    def get(self, pid):
        self.e.w32(OUT, 0x5A5A5A5A)
        ok = self.call(GET, APP, self.ref(), pid, OUT)
        return ok, self.e.r32(OUT)

    def page_row(self, pid, page=0):
        """the Seq tab's page builder: page 0 is layer 0's rows; {u32 n, n x {u16 id, .., i32 value @+8}}"""
        self.e.uc.mem_write(LIST, bytes(0x400))
        self.call(PAGE, APP, self.ref(), LIST, page)
        rows = [struct.unpack_from("<H6xi", bytes(self.e.uc.mem_read(LIST + 4 + 12 * i, 12)))
                for i in range(self.e.r32(LIST))]
        return [v for i, v in rows if i == pid]

    def ram(self):
        """everything a set can change: SRAM but the stack, the permanent SDRAM in use, the heap"""
        e = self.e
        low, top = e.r32(PERM_LOW) & 0xFFFFFFFF, e.r32(HEAP_TOP) & 0xFFFFFFFF
        return (bytes(e.uc.mem_read(0x24000000, STACK - 0x8000 - 0x24000000)),
                bytes(e.uc.mem_read(0xC0000000, low - 0xC0000000)), bytes(e.uc.mem_read(top, 0xC4000000 - top)))


# ---- the hook sites ----
r = Rig()
e = r.e
for site, name, what in ((GET_SITE, "seq_layer_get", "get FUN_08099504"), (SET_SITE, "seq_layer_set", "set FUN_0809fa50")):
    check(f"the {what}'s read of the current pattern ({site:#010x}) calls {name}",
          decode_bl(img, site) == e.sym[name] & ~1 and decode_bl(stock, site) == FW_SETTING and
          img[site - 2 - BASE:site - BASE] == stock[site - 2 - BASE:site - BASE] == bytes.fromhex("c021"),
          (hex(decode_bl(img, site) or 0), hex(decode_bl(stock, site) or 0), img[site - 2 - BASE:site - BASE].hex()))

# ---- the thunk on its own: r0 = layer 0's store, r1 = 0xc0, the id in r8 (get) / r5 (set) ----
L0 = r.layer(0)
r.poke(0, P_LAYER, 2)
alone = {(name, pid): r.call(e.sym[name], L0, P_LAYER, regs={reg: pid})
         for name, reg in (("seq_layer_get", UC_ARM_REG_R8), ("seq_layer_set", UC_ARM_REG_R5))
         for pid in (P_COLOR, P_STEPLEN, P_MIDIOUT, 0x180, 0x182)}
check("the thunk alone: 0 (layer 0) for Color, layer 0's setting 0xc0 (here 2) for 0x85, 0x6b, 0x180, 0x182",
      all(v == (0 if pid == P_COLOR else 2) for (_, pid), v in alone.items()), alone)
r.poke(0, P_LAYER, 0)

# ---- the Seq tab, with pattern B and then pattern D current ----
layers = [r.layer(k) for k in range(4)]
check("the sequence's 4 pattern layers are type-0x47 stores holding Color",
      all(e.r8(st + 8) == 0x47 and P_COLOR in r.entries(st) for st in layers), [hex(e.r8(st + 8)) for st in layers])
for k, c in ((1, 11), (2, 12), (3, 13)):                # each pattern a Color of its own: a read of the wrong one shows
    r.poke(k, P_COLOR, c)
for k in range(4):
    r.poke(k, 0x185, 0x5153)                            # a name "SQ" on every layer: the name strip draws on any of them

# the Sequence Grid's own draws, each of which finds the sequence from its cell itself (padcol_draw.c store_of and
# rename.c store_for: fw_seq_cell(APP, {tag, 0x100 | row << 4 | col}, layer)): a grid view of our own, its cell and
# step-dot overlay at (ROW, COL) where padcol_dot_b2 / seqov_draw work them out, fw_fill recorded
VIEW, CANVAS, DC = 0x24068000, 0x2406C000, 0x2406C100
GRID_CELL = VIEW + 0x34 + ROW * 0x680 + COL * 0x1A0
GRID_OV = VIEW + 0x1B08 + ROW * 0x610 + COL * 0x184
fills = []
e.stubs[0x0808EA22] = lambda: (fills.append(e.arg(1)), e.ret())    # fw_fill: the palette index it was given
e.stubs[0x080C18F2] = lambda: e.ret()                   # stock's step dots under the name strip (rename.c fw_ov_draw)
e.stubs[0x0808F23C] = lambda: e.ret()                   # the name's text


def grid_draws():
    """the palette index drawn by the grid cell's idle fill, an empty-step dot, and the name strip"""
    e.uc.mem_write(VIEW, bytes(0x4000))
    e.w32(VIEW, 0x080F0E90)                             # a Sequence Grid view (padcol_draw.c VT_SEQGRID)
    e.w32(GRID_CELL + 0x2C, VIEW)                       # the cell's parent; not playing (+0x19e = 0)
    e.uc.mem_write(GRID_CELL + 0x189, b"\x01")           # not muted, as every Sequence Grid cell is on the unit (a muted
                                                        # cell gets padcol_draw.c's dark band under the red bar first)
    e.uc.mem_write(GRID_CELL + 0x38, struct.pack("<H", ROW << 4 | COL))
    e.w32(GRID_OV + 0x2C, VIEW)
    e.uc.mem_write(GRID_OV + 4, struct.pack("<4i", 10, 20, 60, 40))
    e.uc.mem_write(DC, struct.pack("<II", 1, CANVAS))   # the full pass, onto the canvas
    out = []
    for fn, args, regs in (("padcol_fill", (GRID_CELL + 4, 1, CANVAS), None),
                           ("padcol_dot_thunk", (GRID_OV + 4, 6, CANVAS), {UC_ARM_REG_R4: GRID_OV}),
                           ("seqov_draw", (GRID_OV, DC), None)):
        fills.clear()
        r.call(e.sym[fn], *args, regs=regs)
        out.append(list(fills))
    return out

steps = r.per_layer(P_STEPLEN)
counts = r.per_layer(P_STEPCOUNT)
for cur, pat, colour in ((1, "B", 5), (3, "D", 7)):
    r.msg(P_LAYER, cur)
    check(f"pattern {pat}: the Seq tab's set of 0xc0 = {cur} (stock, per sequence) lands in layer 0",
          r.per_layer(P_LAYER) == [cur, 0, 0, 0], r.per_layer(P_LAYER))
    r.msg(P_COLOR, colour)
    ran, eng = list(r.ran), list(r.engine)
    check(f"pattern {pat} current: the Seq tab's Color (message 0x6e -> chop_set -> FUN_0809fa50 -> seq_layer_set) "
          f"goes to layer 0; the patterns keep their own",
          r.per_layer(P_COLOR) == [colour, 11, 12, 13] and ran[:3] == ["chop_set", "set", "seq_layer_set"],
          (r.per_layer(P_COLOR), ran))
    check(f"pattern {pat} current: the engine is told Color = {colour} for layer 0",
          [(p, v, lay) for _, p, v, lay in eng] == [(P_COLOR, colour, 0)], eng)
    r.ran.clear()
    ok, got = r.get(P_COLOR)
    check(f"pattern {pat} current: get-param (FUN_08099504, through seq_layer_get) reads layer 0's Color",
          ok and got == colour and "seq_layer_get" in r.ran, (ok, got, r.ran))
    idle, lit = (r.call(e.sym["padcol_index"], colour, k) for k in (0, 1))
    drawn, row = grid_draws(), r.page_row(P_COLOR)
    check(f"pattern {pat} current: the grid's fill (padcol_fill), its empty-step dots (padcol_dot_thunk) and the name "
          f"strip (seqov_draw) draw layer 0's Color; the Seq tab's row (FUN_08098d40) shows it",
          drawn == [[idle], [lit], [idle]] and row == [colour] and 0 not in (idle, lit), (drawn, (idle, lit), row))
    # per-pattern settings: still the current pattern's
    r.msg(P_STEPLEN, 20 + cur)
    r.msg(P_STEPCOUNT, 30 + cur)
    steps[cur], counts[cur] = 20 + cur, 30 + cur
    gs, gc = r.get(P_STEPLEN), r.get(P_STEPCOUNT)
    check(f"pattern {pat} current: Step Len 0x85 and Step Count 0x86 go to pattern {pat} only, and read back from it",
          r.per_layer(P_STEPLEN) == steps and r.per_layer(P_STEPCOUNT) == counts and gs == (1, 20 + cur)
          and gc == (1, 30 + cur), (r.per_layer(P_STEPLEN), r.per_layer(P_STEPCOUNT), gs, gc))
    before = r.per_layer(P_MIDIOUT)
    r.msg(P_MIDIOUT, 2 + cur)
    check(f"pattern {pat} current: MIDI Out 0x6b goes to layer 0 (stock's list) and reads back",
          r.per_layer(P_MIDIOUT) == [2 + cur] + before[1:] and r.get(P_MIDIOUT) == (1, 2 + cur),
          (r.per_layer(P_MIDIOUT), r.get(P_MIDIOUT)))

# ---- every registered id: the thunk changes nothing but Color ----
table = e.r32(e.r32(0x0808E364) & 0xFFFFFFFF) & 0xFFFFFFFF      # FUN_0808e33c's registry: 0x1c-byte entries by id
registered = [i for i in range(1, 0x1F4) if e.r16(table + 0x1C * i) == i]
built, bare = Rig(), Rig(stock_bls=True)
for rig in (built, bare):
    rig.set(P_LAYER, 2)                                 # pattern C current
ids = [i for i in registered if i not in (P_COLOR, P_LAYER)] + [P_COLOR]   # 0xc0: the selector itself, set above
first, ram_differs, crashed = None, False, None
for pid in ids:
    seen = []
    for rig in (built, bare):
        try:
            rig.set(pid, 0x1234 + pid)
            seen.append((rig.ram(), list(rig.engine), list(rig.posts), rig.get(pid), rig.ram()))
        except Exception as ex:                         # a set the rig cannot run: a failure, never a match
            crashed = f"id {pid:#x}: {ex}"
    if crashed:
        break
    if seen[0] != seen[1]:
        first, ram_differs = pid, seen[0][0] != seen[1][0] and seen[0][4] != seen[1][4]
        break
check("sweep: every set and get ran", crashed is None, crashed)
check(f"sweep: all {len(ids) - 1} other registered ids set (FUN_0809fa50) and read (FUN_08099504) with pattern C "
      "current leave the same RAM, engine messages, posts and values with the thunk as with stock's bl",
      first == P_COLOR, f"first difference at id {first:#x}" if first is not None else "none, not even 0x181")
check("... and Color differs, in RAM too: with stock's bl it goes to pattern C (the bug), with the thunk to layer 0",
      first == P_COLOR and ram_differs and bare.per_layer(P_COLOR)[2] == 0x1234 + P_COLOR and
      built.per_layer(P_COLOR)[0] == 0x1234 + P_COLOR, (ram_differs, bare.per_layer(P_COLOR), built.per_layer(P_COLOR)))
check(f"the sweep covered the registry ({len(registered)} ids, Color's among them)",
      len(registered) > 300 and P_COLOR in registered and P_STEPLEN in registered, len(registered))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
