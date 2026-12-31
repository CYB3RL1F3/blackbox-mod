"""The piano roll's grid lines as spans (stepmod.c roll_line_b2, rollline_thunk.S, patches/master.py).

Why: the Piano Roll screen (screen 0x12) is drawn whole every GUI frame, stopped or playing, empty or not: stock's
view tick FUN_080c17e0 sets the roll's redraw flag (+ 0xa938) unconditionally (strb @0x080c183e) and the roll tick ORs
it into the frame's redraw (@0x080bd1de). That is stock, so it stays. Its grid (about 31 straight lines) went through
stock's line FUN_0808ea7e one pixel call at a time (FUN_0808f524); bank 2 now writes a straight line on the 8-bit
surface as a span: the same pixels.
Real firmware runs for: stock's line and pixel calls as the reference (B), and (C) a real boot (fwrig.Sim) with the
Piano Roll screen of a KEYS sequence with notes, its real draw, the view / roll ticks, the vtables, the dispatcher.
Checked: (A) the three line calls of the roll draw FUN_080bc974 go to roll_line, whose pair is {stock's line,
roll_line_b2}; (B) roll_line_b2 leaves memory exactly as stock's line does over 600 lines (vertical, horizontal, single
pixels, reversed ends, off every edge, coordinates past 16 bits and negative ones that wrap; diagonals and the other
orientations / formats go to stock's own line), and costs a fraction of it on the roll's real grid; roll_line takes
roll_line_b2 with bank 2 live and stock's line (registers as the caller left them) with bank 2 erased; (C) on the
whole firmware, a frame drawn with the spans and the next one drawn with stock's line (the pair pointed back at it)
leave the same surface, idle, scrolled and folded; the frame costs at most ROLL_CEILING instructions (DMA2D poll left
out; the base: 388,082).
NOT run: the glass. The frame-by-frame comparison against the base image over 141 scripted frames (PADS / KEYS / MOD
rolls, taps, drags, knobs, fold, play) is the rig's (b25/roll/rig/fb.py), not this suite's.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs

import fwrig
from emu import RET, Emu

IMG = fwrig.IMAGE
STOCK_IMG = "firmware/BLACKBOX-3.1.9.bin"
B = 0x08040000
LINE, SITES = 0x0808EA7E, (0x080BCB12, 0x080BCBB8, 0x080BCDF4)
ROLL_CEILING = 260_000          # one Piano Roll frame (KEYS, notes, idle), DMA2D poll left out (base: 388,082)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def bl_target(img, a):
    h1, h2 = struct.unpack_from("<HH", img, a - B)
    if (h1 & 0xF800) != 0xF000 or (h2 & 0xD000) != 0xD000:
        return None
    s = (h1 >> 10) & 1
    i1, i2 = 1 - (((h2 >> 13) & 1) ^ s), 1 - (((h2 >> 11) & 1) ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return a + 4 + off - (s << 25)


# ======================================================================================= (A) the patch
img, stock = open(IMG, "rb").read(), open(STOCK_IMG, "rb").read()
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a in (0x38800000, 0x58024000):
    uc.mem_map(a, 0x1000)
pair = struct.unpack("<II", uc.mem_read((e.sym["roll_line"] & ~1) + 8, 8))   # adr.w + b.w, then the pair
check("the roll draw's three line calls are stock's line in 3.1.9 and roll_line here",
      all(bl_target(stock, a) == LINE for a in SITES) and all(bl_target(img, a) == e.sym["roll_line"] & ~1 for a in SITES),
      [hex(bl_target(img, a) or 0) for a in SITES])
check("roll_line's pair: stock's line, then roll_line_b2 (bank 2)", pair == (LINE | 1, e.sym["roll_line_b2"] | 1)
      and e.sym["roll_line_b2"] >= 0x08100000, [hex(p) for p in pair])

# ======================================================================================= (B) the same pixels
BUF, PTS = 0x30000000, 0x24070000
uc.mem_map(BUF, 0x40000)
SURF = PTS + 0x40
rng = random.Random(25)
PAT = bytes(rng.randrange(256) for _ in range(0x40000))
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
cache, cnt = {}, {"on": False, "n": 0}


def onb(u, a, sz, _):
    if cnt["on"]:
        k = cache.get((a, sz))
        if k is None:
            k = cache[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
        cnt["n"] += k


uc.hook_add(UC_HOOK_BLOCK, onb)
uc.ctl_flush_tb()


def run(fn, p0, p1, c, surf):
    uc.mem_write(BUF, PAT)
    uc.mem_write(PTS, struct.pack("<4i", *p0, *p1))
    uc.mem_write(SURF, struct.pack("<IHHBB", BUF + 0x100, *surf) + bytes(2))
    cnt["on"], cnt["n"] = True, 0
    e.call(fn, PTS, PTS + 8, c, SURF, count=60_000_000)
    cnt["on"] = False
    return bytes(uc.mem_read(BUF, 0x40000)), cnt["n"]


ent = []
hb = uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: ent.append(a), begin=LINE, end=LINE)
cases = []
for surf in ((320, 240, 5, 1), (40, 30, 5, 1), (1, 1, 5, 1), (40, 30, 5, 2), (40, 30, 5, 3), (20, 10, 3, 1), (40, 30, 5, 0)):
    w, h = surf[0], surf[1]
    if surf[3] == 1:                      # the screen's orientation: off every edge, and negative
        pick = lambda n: rng.choice((rng.randrange(-8, n + 8), rng.randrange(-3, 3), n - 1, n, 0, -1))
    else:                                 # the others (stock's alone, unclipped): inside
        pick = lambda n: rng.randrange(0, n)
    for _ in range(60 if surf[3] == 1 and surf[2] == 5 else 25):
        x0, y0, x1, y1 = pick(w), pick(h), pick(w), pick(h)
        kind = rng.randrange(4)
        if kind == 0:
            x1 = x0                       # vertical
        elif kind == 1:
            y1 = y0                       # horizontal
        elif kind == 2:
            x1, y1 = x0, y0               # one pixel
        cases.append(((x0, y0), (x1, y1), rng.choice((13, 0x1FF, 255, 7)), surf))
cases += [((5, 3), (5, 65540), 13, (40, 30, 5, 1)), ((5, -65540), (5, 10), 13, (40, 30, 5, 1)),     # y past 16 bits
          ((65530, 4), (65545, 4), 13, (40, 30, 5, 1)), ((-6, 4), (6, 4), 13, (40, 30, 5, 1)),       # x wraps
          ((70000, 2), (70000, 20), 13, (40, 30, 5, 1)), ((-1, 0), (-1, 29), 9, (40, 30, 5, 1)),
          ((10, 4), (318, 4), 13, (320, 240, 5, 1)), ((34, 1), (34, 181), 13, (320, 240, 5, 1))]   # the roll's own
bad, fell, own = [], 0, 0
for p0, p1, c, surf in cases:
    ref, _ = run(LINE, p0, p1, c, surf)
    ent.clear()
    got, _ = run("roll_line_b2", p0, p1, c, surf)
    straight = surf[2] == 5 and surf[3] == 1 and (p0[0] == p1[0] or p0[1] == p1[1])
    fell += bool(ent)
    own += straight and not ent
    if got != ref or bool(ent) == straight:
        bad.append((p0, p1, c, surf, bool(ent)))
uc.hook_del(hb)
check(f"roll_line_b2 leaves memory exactly as stock's line on {len(cases)} lines ({own} as spans, {fell} handed to "
      "stock's line: diagonals, other orientations / formats)", not bad and own > 150 and fell > 100, bad[:4])

grid = [((x, 1), (x, 181)) for x in range(34, 303, 18)] + [((10, y), (318, y)) for y in range(4, 178, 11)] + [((10, 1), (10, 180))]
cs = sum(run(LINE, a, b, 13, (320, 240, 5, 1))[1] for a, b in grid)
cb = sum(run("roll_line_b2", a, b, 13, (320, 240, 5, 1))[1] for a, b in grid)
check(f"the roll's grid ({len(grid)} lines): {cb:,} instructions as spans, stock's line {cs:,}", cb * 5 < cs, (cb, cs))

# the dispatcher: bank 2 live -> roll_line_b2; erased -> stock's line, the caller's registers as they were
seen = []
for a in (LINE, e.sym["roll_line_b2"] & ~1):
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: seen.append((a, [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1,
                UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_LR)])), begin=a, end=a)
seen.clear()
ref, _ = run("roll_line", (34, 1), (34, 181), 13, (320, 240, 5, 1))
check("roll_line with bank 2 live: roll_line_b2", [a for a, _ in seen] == [e.sym["roll_line_b2"] & ~1], seen)
e2 = Emu(IMG, "out/cave.elf")
e2.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
e2.meter_up()
e, uc = e2, e2.uc
for a in (0x38800000, 0x58024000, BUF):
    uc.mem_map(a, 0x40000 if a == BUF else 0x1000)
seen.clear()
for a in (LINE, e.sym["roll_line_b2"] & ~1):
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: seen.append((a, [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1,
                UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_LR)])), begin=a, end=a)
got, _ = run("roll_line", (34, 1), (34, 181), 13, (320, 240, 5, 1))
check("roll_line with bank 2 erased: stock's line, r0-r3 and lr as the caller left them, the same pixels",
      [a for a, _ in seen] == [LINE] and seen[0][1] == [PTS, PTS + 8, 13, SURF, RET | 1] and got == ref, seen)

# ======================================================================================= (C) the whole firmware
APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, PIANO, ROLL = 0x24002E6C, 0x45E40, 0x38
TAG_CELL, TAG_REF = 0x080CFBA4, 0x080EAF38
s = fwrig.Sim(IMG, True)
assert s.ok, s.b.crashes
s.settle(5)
e, uc = s.e, s.uc
gui = e.r32(GUI_PTR) & 0xFFFFFFFF
roll = gui + PIANO + ROLL


def tcall(fn, *args, count=80_000_000):
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
    for k, v in enumerate(args[4:]):
        uc.mem_write(sp + 4 * k, struct.pack("<I", v & 0xFFFFFFFF))
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    pc, skip = fn, False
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


def ref(row, col, at=0x600):
    uc.mem_write(SCRATCH + at, struct.pack("<IHH", TAG_CELL, 0x100 | row << 4 | col, 0))
    return SCRATCH + at


def touch(slot, x, y):
    uc.mem_write(SCRATCH + 0x6A0, struct.pack("<ii", x, y))
    tcall(e.r32((e.r32(roll) & 0xFFFFFFFF) + 4 * slot) & 0xFFFFFFFF, roll, SCRATCH + 0x6A0, 0)


C = dict(on=False, n=0, poll=None)
POLL = 0x0807ABC2


def onb2(u, a, sz, _):
    if not C["on"]:
        return
    if C["poll"] is not None:
        if a != C["poll"]:
            return
        C["poll"] = None
    if a == POLL:
        C["poll"] = u.reg_read(UC_ARM_REG_LR) & ~1
        return
    k = cache.get((a, sz))
    if k is None:
        k = cache[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
    C["n"] += k


uc.hook_add(UC_HOOK_BLOCK, onb2)
uc.ctl_flush_tb()
PAIR = (e.sym["roll_line"] & ~1) + 8


def frame():
    assert s.audio_block(), s.b.crashes
    assert s.disk_step()
    uc.mem_write(roll + 0xA938, b"\1")   # stock's redraw request: G4 (redraw-on-change) skips idle passes (owner-approved 26 Dec)
    C["on"], C["n"], C["poll"] = True, 0, None
    assert s.gui_frame()
    C["on"] = False
    sf = gui + 0x274
    buf, w, h = e.r32(sf) & 0xFFFFFFFF, e.r16(sf + 4), e.r16(sf + 6)
    return bytes(uc.mem_read(buf, w * h)), C["n"]


def both(label):
    """a frame as spans, the next with the pair back on stock's line: the same surface (the scene is still)"""
    frame()
    frame()
    a, na = frame()
    uc.mem_write(PAIR + 4, struct.pack("<I", LINE | 1))
    b, nb = frame()
    uc.mem_write(PAIR + 4, struct.pack("<I", e.sym["roll_line_b2"] | 1))
    c, nc = frame()
    check(f"{label}: the same surface drawn as spans ({na:,} / {nc:,} instructions), by stock's line between ({nb:,})",
          a == b == c and max(na, nc) + 150_000 < nb, (na, nb, nc))
    return max(na, nc)


tcall(0x0809FA50, APP, ref(0, 0), 0xB7, 1, 0)                     # sequence 1: KEYS, 24 notes
for _ in range(2):
    assert s.step()
lst = APP + 0x1C00 + 0x18
for j in range(24):
    uc.mem_write(SCRATCH + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0, j * 480, 240 + 120 * (j % 3), 0, 40 + (j * 7) % 40, 100, 0))
    tcall(0x08063B38, lst, SCRATCH + 0x640)
    tcall(0x08063C58, lst, APP + 0xE808, 0)
tcall(0x080985A0, APP, ref(0, 0), 0)
for at in (0x10, 0x18):
    uc.mem_write(APP + at, struct.pack("<IH", TAG_REF, 0x100))
tcall(0x0809EAEC, APP, 2, 0, 0)
for _ in range(2):
    assert s.step()
tcall(0x0809EAEC, APP, 0x12, 0, 0)
for _ in range(4):
    assert s.step()
n = both("KEYS roll, idle")
check(f"a Piano Roll frame costs at most {ROLL_CEILING:,} instructions (DMA2D poll left out): {n:,}", n <= ROLL_CEILING, n)
x, y, w, h = struct.unpack("<iiii", uc.mem_read(roll + 4, 16))
touch(4, x + w // 2, y + h // 2 - 30)
for k in range(1, 4):
    touch(5, x + w // 2 - 12 * k, y + h // 2 - 30 + 14 * k)
touch(6, x + w // 2 - 36, y + h // 2 + 12)
for _ in range(4):
    assert s.step()
both("KEYS roll, scrolled")
tcall(e.sym["pf_tap"], roll)
for _ in range(3):
    assert s.step()
both("KEYS roll, folded")

print(f"{fails} failed")
sys.exit(1 if fails else 0)
