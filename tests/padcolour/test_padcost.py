"""What the pad and sequence colours cost a redraw (padcol_thunk.S, padcolour.c, padcol_draw.c) under Unicorn.

CYBERBOX's colours made a full Sequence Grid redraw 2.1x JOEBOX 2's (every one of its ~2,300 empty-step dots looked the
sequence's colour up: b2_live, the store, stock's get), a full Pads redraw dearer by a linear get over each pad's ~110
settings, and every Mixer / FX grid / EXT cell's fill ran b2_live before stock's fill. Now: one look-up per overlay draw,
kept in the overlay draw's own frame; a get from the end of the store; the view tested before b2_live.

Real firmware runs for: stock's Sequence Grid overlay draw FUN_080c18f2 from the PATCHED image (so the dot hook at
0x080c196e and its thunk run where the unit runs them, in that draw's own frame), stock's sequence-cell lookup
FUN_08097ce8 on real store headers in the app, stock's get FUN_08093e9c on the same stores, b2_live, bank 2's
padcol_dot_b2 / padcol_of, padcol_fill, padcol_status and stock's status setter FUN_080a4f38. Stubbed: the fill
primitive FUN_0808ea22 (recorded, with who called it); a pad's store lookup FUN_08098d0c for the status checks.
Checked: every empty-step dot of every overlay draw gets the colour the old per-dot code gave (stock's 0x10 / 1 for
Auto, out of range, no bank 2; the shade for a colour, the other one while it plays; 1 past Step Count) for empty,
full, sparse, dense, first-column-full, all-but-last patterns, Step Counts 0..16, playing or not; nothing carries over
from one draw to the next (the same overlay drawn again with another colour, the frame word poisoned first); exactly
one colour look-up per draw; the dots' own cost; the Mixer's, FX grid's and EXT strip's cells reach stock's fill in a
few instructions without b2_live, a Pads / grid cell still asks; bank 2's get (store_last, from the end of the store)
gives stock's first-match get's answer for every store size 0..110 and every position (no store holds an id twice:
test_stores.py), and padcol_of's and name_get's costs on a pad's 110 settings; a call that is not the overlay draw's
own gets the whole look-up, never the frame word; without bank 2 the Pads, grid and Mixer cell fills are stock's fill
with stock's colour and padcol_status leaves a cell exactly as stock's setter does, nothing run in bank 2; with bank 2
padcol_status is stock's setter plus a whole redraw only for a coloured pad that starts or stops playing; an overlay
draw calls b2_live and padcol_dot_b2 with sp 8-byte aligned.
NOT run: the glass, the GUI loop (research: the whole screens are rendered before / after, byte for byte).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_SP

from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


P_COLOR, APP = 0x181, 0x24020088
VT_PADS, VT_GRID, VT_MIXER, VT_FXGRID, VT_EXT = 0x080F0E50, 0x080F0E90, 0x080F0F10, 0x080F0808, 0x080F1244
OV_DRAW, DOT_RET, SET_RET = 0x080C18F2, 0x080C1972, 0x080C1922   # the overlay draw; its dot fill's / set step's return
mod_lo = 0x080F1E78                                 # the cave, then bank 2: the mod's own code

# ---- instruction counting (all code, or the mod's own only), and the colour look-ups ----
count = {"mod": 0, "all": 0, "on": False}
looked = []


def every(uc, a, size, _):
    if count["on"]:
        count["all"] += 1
        count["mod"] += a >= mod_lo


e.uc.hook_add(UC_HOOK_CODE, every)
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: looked.append(e.arg(0)), begin=e.sym["padcol_of"], end=e.sym["padcol_of"])
b2_asked = []
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: b2_asked.append(1), begin=e.sym["b2_live"] & ~1,
              end=e.sym["b2_live"] & ~1)
fills = []
e.stub(0x0808EA22, lambda: fills.append(((e.uc.reg_read(UC_ARM_REG_LR) & ~1),
                                         struct.unpack("<4i", e.uc.mem_read(e.arg(0), 16)), e.arg(1))))

# ---- a grid view of our own: 16 cells, 16 overlays; the sequences' stores where stock's FUN_08097ce8 finds them ----
VIEW, DC, CANVAS, ENTRIES = 0x24050000, 0x2404F000, 0x2404F100, 0x24070000
e.uc.mem_write(VIEW, bytes(0x4000))
e.w32(VIEW, VT_GRID)


def cell(row, col):
    return VIEW + 0x34 + row * 0x680 + col * 0x1A0


def ov(row, col):
    return VIEW + 0x1B08 + row * 0x610 + col * 0x184


def store(row, col):
    return APP + 0x1C00 + col * 0xB0 + row * 0x370    # FUN_08097ce8: layer 0 of sequence (row, col)


def set_store(st, items, at):
    """a store: entries at +4, count at +0xa (stock's layout); items [(id, value)]"""
    e.uc.mem_write(st, struct.pack("<IIHHH", 0, at, 0x47, len(items), 110))
    e.uc.mem_write(at, b"".join(struct.pack("<HHi", i, 0, v) for i, v in items))


def seq_colour(row, col, c):
    """twelve stock settings, then Color (absent when c is None), then the three name words: the defaults' order"""
    items = [(0x80 + k, k) for k in range(12)] + ([] if c is None else [(P_COLOR, c)]) + [(0x185, 0), (0x187, 0), (0x18A, 0)]
    set_store(store(row, col), items, ENTRIES + (row * 4 + col) * 0x100)


for r in range(4):
    for c in range(4):
        e.uc.mem_write(cell(r, c) + 0x38, struct.pack("<H", r << 4 | c))
        e.w32(cell(r, c) + 0x2C, VIEW)
        e.w32(ov(r, c) + 0x2C, VIEW)
        geo = {0x15C: 10 + c * 70, 0x160: 20 + r * 50, 0x164: 2, 0x168: 4, 0x16C: 2, 0x170: 4}
        for off, v in geo.items():
            e.w32(ov(r, c) + off, v)
        seq_colour(r, c, None)
e.uc.mem_write(DC, struct.pack("<BBHI", 1, 0, 0, CANVAS))           # the full pass
SLOT = STACK - 64 + 0x18                                              # FUN_080c18f2's frame word, called from the top


def draw(row, col, notes, steps=16, playing=0, poison=None):
    o = ov(row, col)
    e.uc.mem_write(o + 0x38, bytes(b for n in notes for b in (1 if n else 0, 0)))
    e.w32(o + 0x17C, steps)
    e.uc.mem_write(cell(row, col) + 0x19E, bytes([playing]))
    if poison is not None:
        e.w32(SLOT, poison)
    fills.clear()
    looked.clear()
    count["all"], count["on"] = 0, True
    e.call(OV_DRAW, o, DC, count=5_000_000)
    count["on"] = False
    return [(rect, colour) for lr, rect, colour in fills if lr == DOT_RET], list(looked), count["all"]


def model(row, col, notes, steps, playing, colour, live=True):
    """the old per-dot code (padcol_dot_b2 per empty step): stock's colour, or the colour's other shade"""
    o = ov(row, col)
    x0, y0 = e.r32(o + 0x15C), e.r32(o + 0x160)
    out = []
    for p, n in enumerate(notes):
        if n:
            continue
        cc, rr = divmod(p, 9)
        stock = 1 if steps <= cc else 0x10
        ok = live and colour is not None and 1 <= colour <= 20 and stock != 1
        out.append(((x0 + 4 * cc, y0 + 4 * rr, 2, 2), (34 if playing else 54) + colour - 1 if ok else stock))
    return out


# ---- what the thunk relies on: the overlay draw is stock's, but for the hooked bl, and its frame word is free ----
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
stock_img = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
img = open(IMG, "rb").read()
END = 0x080C1A14                                       # FUN_080c18f2 .. its pop (the next function starts here)
lo, hi = OV_DRAW - 0x08040000, END - 0x08040000
check("FUN_080c18f2 in the image is stock's, byte for byte, but for the hooked bl @0x080c196e",
      img[lo:hi] != stock_img[lo:hi] and img[lo:0x080C196E - 0x08040000] == stock_img[lo:0x080C196E - 0x08040000]
      and img[0x080C1972 - 0x08040000:hi] == stock_img[0x080C1972 - 0x08040000:hi])
ins = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS).disasm(stock_img[lo:hi], OV_DRAW))
moves = [(i.address, i.mnemonic, i.op_str) for i in ins
         if i.op_str.startswith("sp,") or i.mnemonic.startswith(("push", "pop", "ldm", "stm", "vpush", "vpop"))]
sp_uses = sorted({i.op_str.split(", ", 1)[1] for i in ins if "sp" in i.op_str and not i.op_str.startswith("sp,")
                  and i.op_str != "{r4, r5, r6, r7, r8, sb, sl, fp, lr}" and i.op_str != "{r4, r5, r6, r7, r8, sb, sl, fp, pc}"})
check("...its frame: push {r4-fp, lr}; sub sp, #0x1c, sp never moved again before its add sp / pop; it uses [sp, #4] "
      ".. [sp, #0x14] and sp + 8 only, so [sp, #0x18] is the thunk's: " + "; ".join(sp_uses),
      moves == [(OV_DRAW, "push.w", "{r4, r5, r6, r7, r8, sb, sl, fp, lr}"), (OV_DRAW + 4, "sub", "sp, #0x1c"),
                (0x080C1A0E, "add", "sp, #0x1c"), (0x080C1A10, "pop.w", "{r4, r5, r6, r7, r8, sb, sl, fp, pc}")]
      and sp_uses == ["[sp, #0x10]", "[sp, #0x14]", "[sp, #0xc]", "[sp, #4]", "[sp, #8]", "sp, #8"], (moves, sp_uses))
dot = [i for i in ins if i.address in range(0x080C1966, 0x080C196E)]
check("...at the hooked dot fill r0 = sb (its sp + 8), r1 = fp (0x10, or 1 past Step Count)",
      [(i.mnemonic, i.op_str) for i in dot] == [("ldr.w", "r2, [r8, #4]"), ("mov", "r1, fp"), ("mov", "r0, sb")]
      and any((i.mnemonic, i.op_str) == ("add.w", "sb, sp, #8") for i in ins), [(i.mnemonic, i.op_str) for i in dot])

random.seed(12)
N = 144
PATTERNS = {
    "empty": [0] * N, "full": [1] * N, "step 0 set": [1] + [0] * (N - 1), "first column set": [1] * 9 + [0] * (N - 9),
    "all but the last": [1] * (N - 1) + [0], "all but the first": [0] + [1] * (N - 1), "alternate": [p & 1 for p in range(N)],
    "runs": [(p // 5) & 1 for p in range(N)], "sparse": [int(random.random() < 0.2) for _ in range(N)],
    "dense": [int(random.random() < 0.85) for _ in range(N)], "half": [1] * 72 + [0] * 72,
}
bad = []
for name, notes in PATTERNS.items():
    for steps in (16, 5, 1, 0):
        for colour in (None, 0, 7, 20, 21, 99):
            for playing in (0, 1):
                row, col = random.randrange(4), random.randrange(4)
                seq_colour(row, col, colour)
                got, _, _ = draw(row, col, notes, steps, playing, poison=random.choice((0, 40, 61, 0xDEAD)))
                want = model(row, col, notes, steps, playing, colour)
                if got != want:
                    bad.append((name, steps, colour, playing, got[:3], want[:3]))
check(f"every empty-step dot of the real overlay draw gets the old per-dot colour: {len(PATTERNS)} note patterns x "
      f"Step Count 16 / 5 / 1 / 0 x Auto / 0 / 7 / 20 / 21 / 99 x playing or not, the frame word poisoned first",
      not bad, bad[:3])

seq_colour(1, 2, 13)
draw(1, 2, PATTERNS["sparse"])
seq_colour(1, 2, 4)
got, _, _ = draw(1, 2, PATTERNS["sparse"])
check("the same overlay drawn again after its colour changed: the new colour on every dot (nothing kept from the "
      "last draw)", got == model(1, 2, PATTERNS["sparse"], 16, 0, 4), got[:3])
seq_colour(1, 2, None)
got, _, _ = draw(1, 2, PATTERNS["dense"], poison=34 + 3)
check("...and taken off (Auto), with that draw's own colour still in the frame word: stock's dots",
      got == model(1, 2, PATTERNS["dense"], 16, 0, None), got[:3])

for name in ("empty", "dense", "first column set", "all but the last"):
    seq_colour(2, 1, 9)
    _, lk, _ = draw(2, 1, PATTERNS[name])
    check(f"one colour look-up per overlay draw, not one per dot ({name}: "
          f"{PATTERNS[name].count(0)} empty steps)", len(lk) == 1, len(lk))
_, lk, _ = draw(2, 1, PATTERNS["full"])
check("...none when every step is set (no empty-step dot to colour)", lk == [], lk)

seq_colour(0, 0, None)
got, lk, n = draw(0, 0, PATTERNS["empty"])
HOOK = 0x080C196E
patched = bytes(e.uc.mem_read(HOOK, 4))
e.uc.mem_write(HOOK, open("firmware/BLACKBOX-3.1.9.bin", "rb").read()[HOOK - 0x08040000:HOOK - 0x08040000 + 4])
e.uc.ctl_remove_cache(HOOK & ~0xFFF, (HOOK | 0xFFF) + 1)   # code changed: drop the translated blocks
_, _, n_stock = draw(0, 0, PATTERNS["empty"])          # the same draw with stock's `bl FUN_0808ea22` back in place
e.uc.mem_write(HOOK, patched)
e.uc.ctl_remove_cache(HOOK & ~0xFFF, (HOOK | 0xFFF) + 1)
per = (n - n_stock) / len(got)
check(f"an Auto overlay, 144 empty steps: {n} instructions against stock's {n_stock}, {per:.1f} more a dot (the old "
      f"code: about 225 a dot, which made the grid's full redraw 2.1x JOEBOX 2's)", per <= 12.0, (n, n_stock, per))

# ---- without bank 2 ----
b2 = bytes(e.uc.mem_read(0x08100000, 0x100))
e.uc.mem_write(0x08100000, b"\xff" * 0x100)
e.meter_up()
seq_colour(3, 3, 6)
got, lk, _ = draw(3, 3, PATTERNS["runs"], poison=40)
check("no bank 2: stock's dots for a coloured sequence, no look-up in bank 2",
      got == model(3, 3, PATTERNS["runs"], 16, 0, 6, live=False) and lk == [], (got[:3], lk))
e.uc.mem_write(0x08100000, b2)
e.meter_up()
got, lk, _ = draw(3, 3, PATTERNS["runs"], poison=0)
check("...bank 2 back: its colour", got == model(3, 3, PATTERNS["runs"], 16, 0, 6) and len(lk) == 1, (got[:3], lk))

# ---- the cell fills: only a Pads, Sequence Grid, Mixer or FX grid cell asks b2_live ----
CELL, RECT = 0x24058000, 0x24057F00
e.call(0x080A4A0C, CELL)
e.uc.mem_write(RECT, struct.pack("<4i", 65, 56, 63, 54))
e.call(0x080A4292, CELL, RECT)
PARENT = 0x24057000
for vt, name in ((VT_EXT, "EXT strip (FUN_080b8644)"), (0, "none")):
    e.w32(PARENT, vt)
    e.w32(CELL + 0x2C, PARENT if vt else 0)
    fills.clear()
    b2_asked.clear()
    count["mod"], count["all"], count["on"] = 0, 0, True
    e.call("padcol_fill", CELL + 4, 4, CANVAS)
    count["on"] = False
    check(f"a {name} cell's fill: stock's fill with stock's colour in {count['mod']} instructions, b2_live not asked "
          f"(it was: some 36 / 57 more a cell)", [f[2] for f in fills] == [4] and not b2_asked and count["mod"] <= 14,
          (fills, b2_asked, count["mod"]))
for vt, name in ((VT_PADS, "Pads"), (VT_GRID, "Sequence Grid"), (VT_MIXER, "Mixer"), (VT_FXGRID, "FX grid (FUN_080abf48)")):
    e.w32(PARENT, vt)
    e.w32(CELL + 0x2C, PARENT)
    b2_asked.clear()
    e.call("padcol_fill", CELL + 4, 1, CANVAS)
    check(f"a {name} cell's fill still asks b2_live (its colour is in bank 2)", len(b2_asked) == 1, b2_asked)

# ---- bank 2's get is stock's get ----
ST, AT = 0x24060000, 0x24061000


def stock_get(st, pid):
    e.call(0x08093E9C, st, pid)
    v = e.uc.reg_read(UC_ARM_REG_R0)
    return v


def ours(st):
    e.call(e.sym["padcol_of"], st)
    return e.uc.reg_read(UC_ARM_REG_R0)


bad, n_cases = [], 0
VALS = (0, 5, 20, 21, -1, 0x7FFFFFFF)
for n in range(0, 111):
    for pos in range(0, n + 1):                            # pos == n: no Color at all
        v = VALS[(n + pos) % len(VALS)]
        items = [(0x100 + k, k) for k in range(n)]         # ids 0x100..0x16d: none is Color or a name word
        if pos < n:
            items[pos] = (P_COLOR, v)
        set_store(ST, items, AT)
        sg = stock_get(ST, P_COLOR)
        want = sg if sg <= 20 else 0
        n_cases += 1
        if ours(ST) != want:
            bad.append((n, pos, v, ours(ST), want))
check(f"bank 2's get (padcol_of: store_last, from the end) answers what stock's first-match get FUN_08093e9c "
      f"does, clamped to Auto past 20: {n_cases} stores (0..110 entries, Color at every position or absent, values "
      f"in and out of range)", not bad, bad[:4])
items = [(0x100 + k, 0) for k in range(106)] + [(P_COLOR, 7), (0x185, 0), (0x187, 0), (0x18A, 0)]
set_store(ST, items, AT)
count["all"], count["on"] = 0, True
got = ours(ST)
count["on"] = False
check(f"a pad's Color, 107th of 110 settings: {count['all']} instructions (stock's get alone takes some 750; the get "
      f"four entries a turn from the start, 480)", got == 7 and count["all"] <= 60, (got, count["all"]))
NAMEBUF = 0x24062000
nm = b"Big Snare L2".ljust(12, b"\0")
items = [(0x100 + k, 0) for k in range(106)] + [(P_COLOR, 7)] + [(i, struct.unpack_from("<i", nm, 4 * k)[0])
                                                                   for k, i in enumerate((0x185, 0x187, 0x18A))]
set_store(ST, items, AT)
count["all"], count["on"] = 0, True
e.call(e.sym["name_get"], ST, NAMEBUF)
count["on"] = False
check(f"a pad's name, its 108th..110th settings: name_get {count['all']} instructions (three of stock's gets: 2,454)",
      e.cstr(NAMEBUF) == "Big Snare L2" and count["all"] <= 250, (e.cstr(NAMEBUF), count["all"]))

bad = []
for n in (1, 2, 3, 4, 5, 31, 64, 109, 110):
    for pos in range(n):
        items = [(0x100 + k, k * 7 - 3) for k in range(n)]
        set_store(ST, items, AT)
        for pid in (0x100 + pos, 0x100 + n, 0x181):         # one there, one past the last, one never there
            e.call(e.sym["store_last"], ST, pid)
            got = e.uc.reg_read(UC_ARM_REG_R0)
            if got != stock_get(ST, pid):
                bad.append((n, pos, hex(pid), got, stock_get(ST, pid)))
check("store_last (padcol_of's and name_get's get) itself, any id at any position, one past the last, one never "
      "there: stock's get's answer, value for value", not bad, bad[:4])

# ---- a call that is not the overlay draw's own (r0 not its sp + 8): the whole look-up, the frame word never read ----
seq_colour(2, 2, 11)
o22 = ov(2, 2)
e.uc.mem_write(o22 + 0x38, bytes(b for n in [1, 0, 1, 1, 1, 0, 0, 0] + [0] * 136 for b in (n, 0)))
e.uc.mem_write(CELL + 0x100, struct.pack("<4i", 10, 20, 2, 2))
e.uc.mem_write(cell(2, 2) + 0x19E, b"\0")               # not playing: its dots take the playing shade
bad = []
for step in (0, 1, 4, 5, 9, 143):                         # r6 at a step whose steps before it are empty, set, or both
    for poison in (0, 40, 0xDEAD):
        e.w32(SLOT, poison)
        e.w32(STACK + 0x18, poison)
        fills.clear()
        e.uc.reg_write(UC_ARM_REG_R4, o22)
        e.uc.reg_write(UC_ARM_REG_R6, o22 + 2 * step)
        try:
            e.call("padcol_dot_thunk", CELL + 0x100, 0x10, CANVAS)
            got = [f[2] for f in fills]
        except Exception as ex:                       # noqa: BLE001
            got = [f"crashed: {ex}"]
        if got != [54 + 10]:
            bad.append((step, poison, got))
check("a direct call (r0 not the overlay draw's sp + 8, r6 anywhere in the overlay): the whole look-up, never the frame "
      "word nor *0", not bad, bad[:3])

# ---- without bank 2, the cell fill and the status setter are stock's own, and nothing runs in bank 2 ----
in_b2 = []
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: in_b2.append(a) if len(in_b2) < 4 else None, begin=0x08100000,
              end=0x081FFFFF)
b2 = bytes(e.uc.mem_read(0x08100000, 0x100))
e.uc.mem_write(0x08100000, b"\xff" * 0x100)
e.meter_up()
for vt, name in ((VT_PADS, "Pads"), (VT_GRID, "Sequence Grid"), (VT_MIXER, "Mixer")):
    e.w32(PARENT, vt)
    e.w32(CELL + 0x2C, PARENT)
    for colour in (1, 4):
        fills.clear()
        in_b2.clear()
        e.call("padcol_fill", CELL + 4, colour, CANVAS)
        check(f"no bank 2: a {name} cell's fill (colour {colour}) is stock's fill with stock's colour, nothing run in "
              "bank 2", [(f[1], f[2]) for f in fills] == [(struct.unpack("<4i", e.uc.mem_read(CELL + 4, 16)), colour)]
              and not in_b2, (fills, in_b2))


def status_bytes(fn, old, new, colour):
    """the cell after a status set by fn (stock's FUN_080a4f38, or padcol_status), from the same cell"""
    pad_st = 0x24064000
    set_store(pad_st, [(0x100 + k, 0) for k in range(100)] + ([] if colour is None else [(P_COLOR, colour)]), AT + 0x800)
    e.stubs[0x08098D0C] = lambda: e.ret(pad_st)            # the pad's store (stock's lookup, stubbed for this cell)
    e.w32(PARENT, VT_PADS)
    e.w32(CELL + 0x2C, PARENT)
    e.uc.mem_write(CELL + 0x190, struct.pack("<i", old))
    e.uc.mem_write(CELL + 0x17C, b"\0\0")
    in_b2.clear()
    e.call(fn, CELL, new)
    out = bytes(e.uc.mem_read(CELL, 0x1A0))
    del e.stubs[0x08098D0C]
    return out, list(in_b2)


bad = []
for old, new in ((-100, 0), (0, 0), (500, 600), (900, -100), (-100, -200), (1100, 50)):
    for colour in (None, 7):
        want, _ = status_bytes(0x080A4F38, old, new, colour)
        got, ran = status_bytes("padcol_status", old, new, colour)
        if got != want or ran:
            bad.append((old, new, colour, [hex(i) for i in range(len(got)) if got[i] != want[i]], ran))
check("no bank 2: padcol_status leaves the cell exactly as stock's status setter FUN_080a4f38 does (6 changes, Auto "
      "and coloured), nothing run in bank 2", not bad, bad[:3])
e.uc.mem_write(0x08100000, b2)
e.meter_up()
bad = []
for old, new in ((-100, 0), (0, 0), (500, 600), (900, -100)):
    for colour in (None, 7):
        want, _ = status_bytes(0x080A4F38, old, new, colour)
        got, _ = status_bytes("padcol_status", old, new, colour)
        lit_change = (old < 1100 and old >= 0) != (new < 1100 and new >= 0)
        want = bytearray(want)
        if colour and lit_change:
            want[0x17C] = 1                                # a coloured pad that starts / stops playing: redrawn whole
        if got != bytes(want):
            bad.append((old, new, colour, [hex(i) for i in range(len(got)) if got[i] != want[i]]))
check("bank 2: padcol_status is stock's status setter, plus a whole redraw only for a coloured pad that starts or stops "
      "playing", not bad, bad[:3])

# ---- the dots' look-up keeps the stack 8-byte aligned (AAPCS) for b2_live and padcol_dot_b2 ----
aligned = []
for fn in ("b2_live", "padcol_dot_b2"):
    e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: aligned.append(uc.reg_read(UC_ARM_REG_SP) & 7),
                  begin=e.sym[fn] & ~1, end=e.sym[fn] & ~1)
seq_colour(1, 1, 3)
aligned.clear()
draw(1, 1, PATTERNS["dense"])
check(f"an overlay draw calls b2_live and padcol_dot_b2 with sp 8-byte aligned ({len(aligned)} calls)",
      aligned and not any(aligned), aligned[:8])

print(f"{fails} failed")
sys.exit(1 if fails else 0)
