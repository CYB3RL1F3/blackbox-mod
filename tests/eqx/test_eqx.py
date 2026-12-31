"""EQ points 5-60 (eqx.c, eqx.h, eqx_thunk.S; savexml.c, rta_dsp.c, rename_thunk.S) on the whole firmware (fwrig.py).

What runs real: the boot, the GUI task's frames on the EQ screen (set_screen 0x36: the view, its graph, rta.c's draw),
stock's EQ audio stage (FUN_08047600) and ours around it on the engine's own Out 1 buffer, the app's message path for
the record's parameters, savexml and the project loader (FUN_08096ad8) through the disk task. The finger and the knobs
are the graph's / view's own vtable calls (stock's touch dispatch is not run: the screen's touch read is stubbed out).
Checks:
  - FACTS: the DTCM pool limit patch and what the pool holds after boot; the block (0x2001D800..0x2001F800) written only
    by eqx code through boot, the EQ screen, edits, save and load; stock's designer FUN_08060be4 writes 5 floats only;
  - SCREEN: the vtables installed; "+" adds a Param point at 0 dB, Q 1.0 in the widest gap, selected, count 5/60;
    knobs edit the extra point (not stock's record); a tap within 12 px selects the nearest point, a drag moves it;
    INFO walks all points in frequency order; "-" removes and selects the nearest; at 60 "+" does nothing; "-" x 58
    down to 2 points in use (stock's removed: None, not counted), a third refused; "+" back to 60 (stock's first), a
    61st refused; the strip greys "-" at 2 and "+" at 60;
  - AUDIO: no extra point -> the stage's output bit-identical to stock's (also with stock's points on); extra points =
    a cascade of stereo biquads with the published coefficients (numpy reference); a new point starts from rest; the
    measured response (impulse through the real stage, stock's four + ours) matches the drawn curve within 0.5 dB from
    30 Hz to 16 kHz at 4 and at 60 points; CPU (instructions) at 4, 16, 32 and 60 points;
  - FILE: savexml writes <eqpoint> elements in the EQ record's cell; a reload gives the same points; a file without
    points clears them; values are clamped and points past 60 dropped; without bank 2 the loader (stock's reader)
    loads the same stores from a file with or without the elements, and savexml writes none.
NOT run: the M7's cycle counts (instructions are counted), the glass, stock's touch driver, a real power cycle.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import math
import re
import struct

import numpy as np
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R1

from fwrig import APP, IMAGE, RET, SCRATCH, STOCK, Sim

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def info(s):
    print("INFO " + s)


BLK, BLK_END = 0x2001D800, 0x2001F800
MAGIC = 0x36585145
SLOTS = 56
# struct eqx offsets (eqx.h)
O_SEL, O_USED, O_PUB, O_PT = 4, 8, 0x18, 0x1c
O_SET = O_PT + 16 * SLOTS
SET_BYTES = 5 * 4 * SLOTS + 2 * SLOTS + 8
O_RUN = O_SET + 2 * SET_BYTES + 5 * 4 * SLOTS + 4 * 4 * SLOTS

stock = open(STOCK, "rb").read()
img = open(IMAGE, "rb").read()
check("patch: stock's DTCM pool ends at 0x1c800 (cmp.w r2, #0x1f800 -> #0x1c800 @0x080443c6; 2.4: 0x1d800, 2.5 puts "
      "FX3 / FX4's buses in the 4 KB between it and this block)",
      stock[0x43C6:0x43CA] == bytes.fromhex("b2f5fc3f") and img[0x43C6:0x43CA] == bytes.fromhex("b2f5e43f"))

s = Sim(IMAGE)
e, uc = s.e, s.uc
sym = e.sym
r32 = lambda a: e.r32(a) & 0xFFFFFFFF
check("boot: stock's DTCM pool holds less than its new end (0x1c800) after boot", r32(0x24002E80) < 0x1C800,
      hex(r32(0x24002E80)))
info(f"DTCM pool after boot: {r32(0x24002E80):#x} of 0x1c800 (stock's end 0x1f800); FX3 / FX4's buses 0x2001c800..0x2001d800; "
     f"the block: 0x2001d800..0x2001f800")

def map_range(obj):
    """[start, end) of obj's .text in out/cave.map"""
    lines = open("out/cave.map").read().splitlines()
    for i, l in enumerate(lines):
        m = re.match(r"\s*\.text\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+out/obj/" + obj + r"\.o", l)
        if not m and l.strip() == ".text" and i + 1 < len(lines):
            m = re.match(r"\s+0x([0-9a-f]+)\s+0x([0-9a-f]+)\s+out/obj/" + obj + r"\.o", lines[i + 1])
        if m:
            return int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)
    raise KeyError(obj)


EQX_CODE = [map_range("eqx_thunk"), map_range("eqx")]
MEMO = BLK_END - 48                                         # 2.10: the block's last 48 bytes are groove.c's kept conversion
GROOVE = sym["groove_s2t"] & ~1
GROOVE = (GROOVE, min(v & ~1 for v in sym.values() if GROOVE < v & ~1 < 0x08200000))
check("eqx.h's struct ends before the block's last 48 bytes (groove.c's, 2.10)", BLK + O_RUN <= MEMO, hex(BLK + O_RUN))
check("map: eqx.o is in bank 2, eqx_thunk.o in the bank 1 cave (DEAD2 is full since test_room.py)",
      EQX_CODE[1][0] >= 0x08100000 and 0x080F1E78 <= EQX_CODE[0][0] < EQX_CODE[0][1] <= 0x08100000, EQX_CODE)
writers = set()


def wr(uc_, acc, addr, size, val, u):
    pc = uc_.reg_read(UC_ARM_REG_PC)
    a, b = GROOVE
    if not (a <= pc < b and addr >= MEMO) and not (addr + size <= MEMO and any(a <= pc < b for a, b in EQX_CODE)):
        writers.add(hex(pc))


watch = uc.hook_add(UC_HOOK_MEM_WRITE, wr, begin=BLK, end=BLK_END - 1)
bus_writers = set()                                         # 2.5: FX3 / FX4's buses (fx34.h FX34_BUS), below the block
uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, sz, v, u: bus_writers.add(hex(uc_.reg_read(UC_ARM_REG_PC))),
            begin=0x2001C800, end=0x2001D7FF)
s.settle(3)
gui = r32(0x24002E6C)
VIEW = gui + 0x8DE50
GRAPH = VIEW + 0x34


def vt(obj, i):
    return r32(r32(obj) + 4 * i)


def frames(n=1):
    for _ in range(n):
        assert s.step(), s.b.crashes


def pts():
    out = []
    for k in range(SLOTS):
        f, g, q, t, used, gen, _ = struct.unpack_from("<iiiBBBB", uc.mem_read(BLK + O_PT + 16 * k, 16))
        if used:
            out.append((k, f, g, q, t))
    return out


def sel():
    v = r32(BLK + O_SEL)
    return v - (1 << 32) if v >> 31 else v


def stock_get(param):
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    s.call(0x08099504, APP, VIEW + 0x1BC8, param, SCRATCH + 0x900, on="gui")
    return struct.unpack("<i", uc.mem_read(SCRATCH + 0x900, 4))[0]


def send(param, value):
    rec = struct.unpack("<H", uc.mem_read(VIEW + 0x1BCC, 2))[0]
    uc.mem_write(SCRATCH + 0x880, struct.pack("<HHIIIiI", 0x6E, 0, 0x080CFBA4, rec, param, value, 0))
    s.call(0x080AED14, VIEW, SCRATCH + 0x880, on="gui")


def touch(slot, x, y):
    uc.mem_write(SCRATCH + 0x800, struct.pack("<ii", x, y))
    ok, _ = s.call(vt(GRAPH, slot), GRAPH, SCRATCH + 0x800, on="gui")
    assert ok, s.b.crashes


def tap(x, y):
    touch(4, x, y)
    touch(6, x, y)


def knob(i, delta):
    uc.mem_write(SCRATCH + 0x840, struct.pack("<HHIIHHhH", 0x32, 0, 0, 0, i, 0, delta, 0) + bytes(12))   # [6] knob, [8] delta (80 a step here)
    ok, _ = s.call(vt(VIEW, 13), VIEW, SCRATCH + 0x840, on="gui")
    assert ok, s.b.crashes


def view_msg(kind):
    uc.mem_write(SCRATCH + 0x840, struct.pack("<H", kind) + bytes(30))
    ok, _ = s.call(vt(VIEW, 13), VIEW, SCRATCH + 0x840, on="gui")
    assert ok, s.b.crashes


def rect():
    return struct.unpack("<4i", uc.mem_read(GRAPH + 4, 16))


# ---------------------------------------------------------------- the screen
s.call(0x0809EAEC, APP, 0x36, 0, 0, on="gui")
frames(4)
check("screen: the EQ view and its graph run eqx.c's vtables once the graph has drawn (bank 2 live)",
      r32(VIEW) == sym["view_vt"] and r32(GRAPH) == sym["graph_vt"], (hex(r32(VIEW)), hex(r32(GRAPH))))
check("screen: the block starts clean (magic, no point, nothing selected)",
      r32(BLK) == MAGIC and not pts() and sel() == -1)
for name, base, n, ours in (("view", 0x080F06BC, 14, {1, 12, 13}), ("graph", 0x080F065C, 14, {1, 4, 5, 6})):
    mine = struct.unpack("<14I", uc.mem_read(sym[name + "_vt"], 56))
    theirs = struct.unpack_from("<14I", stock, base - 0x08040000)
    check(f"screen: the {name}'s vtable copy is stock's but for its slots {sorted(ours)}",
          all(mine[i] == theirs[i] for i in range(n) if i not in ours) and all(mine[i] != theirs[i] for i in ours))
gx, gy, gw, gh = rect()
cx = gx + gw // 2
PLUS, MINUS = (cx + 49, gy + gh - 14), (cx - 49, gy + gh - 14)
stock_freqs = [stock_get(0x119 + 5 * i) for i in range(4)]
info(f"graph {gx},{gy} {gw}x{gh}; stock's points at freq {stock_freqs}; selected (0x12e) {stock_get(0x12e)}")

tap(*PLUS)
p = pts()
check("'+': one Param point at 0 dB, Q 1.0 (q 443), in the widest gap (stock's four at 200/400/600/800: the first "
      "of five equal ones, 0..200: 100), selected",
      p == [(0, 100, 0, 443, 3)] and sel() == 0, (p, sel()))
q10 = 0.1 * 2 ** (7.5 * 443 / 1000)
check(f"... q 443 is Q {q10:.4f} (stock's map 0.1 * 2^(7.5 q / 1000))", abs(q10 - 1.0) < 0.001)
frames(2)
cnt_before = stock_get(0x118)
knob(0, 800)                                   # Gain (top left)
knob(2, 800)                                   # Freq (top right)
knob(1, 800)                                   # Q (bottom left)
p = pts()
check("knobs: Gain / Freq / Q move the selected extra point, not stock's record",
      len(p) == 1 and p[0][2] != 0 and p[0][1] != 100 and p[0][3] != 443 and stock_get(0x118) == cnt_before
      and [stock_get(0x119 + 5 * i) for i in range(4)] == stock_freqs, (p, stock_get(0x118)))
info(f"after the knobs: {p}")
knob(3, 1600)                                  # Type (bottom right): Param -> another
t_after = pts()[0][4]
check("knobs: Type moves the extra point's type (Param -> another), stock's types untouched",
      t_after != 3 and all(stock_get(0x11C + 5 * i) == 0 for i in range(4)), pts())
knob(3, -1600)
frames(2)
check("knobs: ... and back to Param", pts()[0][4] == 3, pts())

# a tap within 12 px of stock's point 2 (freq 400) selects it; one on the extra point selects that
n2 = struct.unpack("<4i", uc.mem_read(GRAPH + 0x19D0 + 2 * 0x34 + 4, 16))
tap(n2[0] + 5 + 7, n2[1] + 5 + 6)
frames(3)
check("tap within 12 px of stock's point 3: it is selected (the record's 0x12e), the extra point is not",
      sel() == -1 and stock_get(0x12E) == 2, (sel(), stock_get(0x12E)))
k0 = pts()[0]
ex = gx + max(5, min(gw - 5, gw * k0[1] // 1000))
ey = gy + max(5, min(gh - 5, int(k0[2] * 0.001 / 24 * (gh // 2) + gh // 2)))
tap(ex + 3, ey - 4)
check("tap within 12 px of the extra point: it is selected", sel() == 0, sel())
before = pts()[0]
touch(4, ex, ey)
touch(5, ex + 40, ey + 30)
touch(6, ex + 40, ey + 30)
after = pts()[0]
check("drag: the selected extra point follows the finger (stock's mapping: x -> freq, y -> gain)",
      after[1] > before[1] and after[2] > before[2]
      and abs(after[1] - (ex + 40 - gx) * 1000 // gw) <= 1, (before, after))
tap(gx + gw // 2, gy + 60)                     # far from every point: the selected one jumps there
far = pts()[0]
check("tap away from every point: the selected point goes there (as stock's do)",
      abs(far[1] - 500) <= 4 and far[2] < 0, far)


def pos(q):
    """an extra Param point's centre (eqx.c place)"""
    return (gx + max(5, min(gw - 5, gw * q[1] // 1000)), gy + max(5, min(gh - 5, int(q[2] * 0.001 / 24 * (gh // 2) + gh // 2))))


fx_, fy_ = pos(far)
n2c = (n2[0] + 5, n2[1] + 5)
tap(*n2c)                                      # stock's point 3 selected
frames(3)
touch(4, fx_ + 3, fy_ - 2)                     # picks the extra point (within 12 px) ...
touch(5, fx_ + 5, fy_ - 1)                     # ... with 2 px of jitter
touch(6, fx_ + 5, fy_ - 1)
check("a tap that picks a point does not nudge it (2 px of jitter)", sel() == 0 and pts()[0] == far, (sel(), pts()[0], far))
cand = (n2c[0], n2c[1] + 14)
centres = [(struct.unpack("<4i", uc.mem_read(GRAPH + 0x19D0 + i * 0x34 + 4, 16))) for i in range(4)]
near = min(math.hypot(r[0] + 5 - cand[0], r[1] + 5 - cand[1]) for r in centres + [(fx_ - 5, fy_ - 5, 0, 0)])
s12e = stock_get(0x12E)
tap(*cand)
frames(3)
check("a tap 14 px from stock's point 3 (no point within 12 px) does not select it: the selected point goes there",
      near > 12 and sel() == 0 and stock_get(0x12E) == s12e and pts()[0] != far, (near, sel(), stock_get(0x12E), pts()[0]))
tap(gx + gw // 2, gy + 60)                     # back where it was
check("(back where it was)", pts()[0] == far, (pts()[0], far))

# INFO: frequency order over all points
for _ in range(3):
    tap(*PLUS)
frames(2)


def sel_id():
    return 4 + sel() if sel() >= 0 else stock_get(0x12E)


def freq_of(i):
    return stock_get(0x119 + 5 * i) if i < 4 else [q[1] for q in pts() if q[0] == i - 4][0]


seq = []
for _ in range(8):
    view_msg(0x164)
    frames(2)
    seq.append(sel_id())
fs_ = [freq_of(i) for i in seq]
drops = sum(1 for i in range(len(fs_) - 1) if fs_[i + 1] < fs_[i])
check("INFO walks all 8 points (4 + 4) in frequency order, wrapping once", len(set(seq)) == 8 and drops <= 1,
      list(zip(seq, fs_)))
# "-": the selected extra goes; the nearest point is selected
target = pts()[1]
select_x = gx + max(5, min(gw - 5, gw * target[1] // 1000))
select_y = gy + max(5, min(gh - 5, int(target[2] * 0.001 / 24 * (gh // 2) + gh // 2)))
tap(select_x, select_y)
check("(the second extra point selected)", sel() == target[0], (sel(), target))
tap(*MINUS)
left = pts()
check("'-': the selected extra point is gone, the count down, another point selected",
      target[0] not in [q[0] for q in left] and r32(BLK + O_USED) & 0xFF == len(left) and
      (sel() >= 0 or stock_get(0x12E) in range(4)), (left, sel()))
while len(pts()) < SLOTS:
    tap(*PLUS)
check("'+' fills to 60 points (4 + 56)", len(pts()) == SLOTS and r32(BLK + O_USED) & 0xFF == SLOTS)
drawn_calls = []
lo_eqx, hi_eqx = EQX_CODE[1]


def prim(kind):
    def h(uc_, a, sz, u):
        from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_LR
        if not lo_eqx <= uc_.reg_read(UC_ARM_REG_LR) < hi_eqx:
            return
        r0, r1, r2 = (uc_.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if kind == "text":
            drawn_calls.append((kind, e.cstr(r0), struct.unpack("<4i", uc_.mem_read(r1, 16)), r2))
        else:
            drawn_calls.append((kind, struct.unpack("<4i", uc_.mem_read(r0, 16)), r1))
    return h


hooks = [uc.hook_add(UC_HOOK_CODE, prim(k), begin=a, end=a) for k, a in (("ring", 0x0808EC56), ("fill", 0x0808EA22),
                                                                          ("text", 0x0808F23C))]
frames(1)
for hk_ in hooks:
    uc.hook_del(hk_)
rings = [c for c in drawn_calls if c[0] == "ring"]
texts = [c[1] for c in drawn_calls if c[0] == "text"]
fills = [c for c in drawn_calls if c[0] == "fill"]
small = [c for c in rings if c[1][2] == 6 and c[2] == 0x0F]
big = [c for c in rings if c[1][2] == 10 and c[2] == 0x18]
check("overlay at 60: 55 small rings (6 px, stock's point colour) then the selected one (10 px, highlight) last, all "
      "inside the graph; '-', '60/60', '+' (greyed: colour 2) in the top strip",
      len(small) == 55 and len(big) == 1 and rings[-1] == big[0] and
      all(gx <= c[1][0] and c[1][0] + c[1][2] <= gx + gw and gy <= c[1][1] and c[1][1] + c[1][3] <= gy + gh for c in rings)
      and texts == ["-", "+", "60/60"] and [c[2] for c in fills] == [9, 2]
      and all(c[1][1] >= gy + gh - 40 for c in fills), (len(small), len(big), texts, [c[2] for c in fills]))
info(f"overlay primitives: rings {len(rings)}, fills {[c[1] for c in fills]}, texts {[(c[1], c[2]) for c in drawn_calls if c[0] == 'text']}")
snap = bytes(uc.mem_read(BLK, 0x2000))
tap(*PLUS)
check("a 61st point is refused with no side effect (the whole block unchanged)", bytes(uc.mem_read(BLK, 0x2000)) == snap)
frames(2)

# Unicorn loses an IT block's condition when a memory hook fires inside it (a conditional store into the block, then a
# call: the callee's first `ldr` was skipped), so the watch ends here: boot, the screen and every edit ran under it.
uc.hook_del(watch)
check("the block is written only by eqx code, its last 48 bytes only by groove_s2t (boot, the EQ screen, '+', '-', knobs, taps, "
      "drags, INFO)", not writers,
      sorted(writers)[:5])
check("2.5: the 4 KB below it (FX3 / FX4's buses, no send up here) is written by nothing (the EQ screen, its edits)",
      not bus_writers, sorted(bus_writers)[:5])

# the owner's limits: "-" never below 2 points in use (a stock point it removes goes None and stops counting), "+" up
# to 60 (a removed stock point comes back first, as a Param point at 0 dB, Q 1.0)
O_GONE = 0x15


def gone():
    return uc.mem_read(BLK + O_GONE, 1)[0]


def in_use():
    return len(pts()) + 4 - bin(gone() & 15).count("1")


def strip():
    """the top strip as drawn: (texts, fill colours)"""
    del drawn_calls[:]
    hk = [uc.hook_add(UC_HOOK_CODE, prim(k), begin=a, end=a) for k, a in (("fill", 0x0808EA22), ("text", 0x0808F23C))]
    frames(1)
    for h in hk:
        uc.hook_del(h)
    return [c[1] for c in drawn_calls if c[0] == "text"], [c[2] for c in drawn_calls if c[0] == "fill"]


GUI_LO = O_RUN + 2 * SLOTS + 8                 # struct eqx's sum[] / resp[] (the audio's own state sits between)


def gui_part():
    """the block but the audio task's own state (cur, st, run, seen, astamp, nrun: it glides on in the frames)"""
    b = bytes(uc.mem_read(BLK, 0x2000))
    return b[:O_SET + 2 * SET_BYTES] + b[GUI_LO:GUI_LO + 2 * 4 * 320]


def stock_rec():
    return [stock_get(0x118 + i) for i in range(0x17)]


taps = 0
while in_use() > 2 and taps < 70:
    tap(*MINUS)
    frames(2)
    taps += 1
check("'-' x 58: from 60 down to 2 points in use (stock's removed ones None in the record)",
      taps == 58 and in_use() == 2 and all(stock_get(0x11C + 5 * i) == 0 for i in range(4) if gone() >> i & 1),
      (taps, in_use(), pts(), bin(gone())))
check("at 2: '-' greyed (colour 2), '+' not, the count '2/60'", strip() == (["-", "+", "2/60"], [2, 9]), strip())
snap, rec0, s0 = gui_part(), stock_rec(), stock_get(0x12E)
tap(*MINUS)
frames(3)
check("at 2: a third '-' is refused with no side effect (the block, stock's record and its selection unchanged)",
      gui_part() == snap and stock_rec() == rec0 and stock_get(0x12E) == s0, (rec0, stock_rec(), s0, stock_get(0x12E)))
was_gone = gone()
taps = 0
while in_use() < 60 and taps < 70:
    tap(*PLUS)
    frames(2)
    taps += 1
check("'+' x 58: back up to 60 (the removed stock points first, Param at 0 dB, Q 1.0; then the 56 extra ones)",
      taps == 58 and in_use() == 60 and gone() == 0 and len(pts()) == SLOTS and was_gone and
      all(stock_get(0x11C + 5 * i) == 3 and stock_get(0x118 + 5 * i) == 0 and stock_get(0x11A + 5 * i) == 443
          for i in range(4) if was_gone >> i & 1), (taps, in_use(), bin(was_gone), stock_rec()))
check("at 60: '+' greyed, '-' not, the count '60/60'", strip() == (["-", "+", "60/60"], [9, 2]), strip())
snap, rec0 = gui_part(), stock_rec()
tap(*PLUS)
frames(3)
check("at 60: a 61st '+' is refused with no side effect (the block and stock's record unchanged)",
      gui_part() == snap and stock_rec() == rec0)
# a removed stock point given a type with its knob counts again
for i in range(4):
    send(0x11C + 5 * i, 0)
frames(3)
uc.mem_write(BLK + O_SEL, struct.pack("<i", -1))    # stock's selected point: the knobs are its own
uc.mem_write(VIEW + 0x1BC4, b"\x01")
frames(2)
i0 = stock_get(0x12E) & 3
uc.mem_write(BLK + O_GONE, bytes([1 << i0]))
knob(3, 1600)                                  # Type (bottom right), through stock's knob path
frames(3)
check("a removed stock point given a type by its knob is in use again", gone() == 0 and stock_get(0x11C + 5 * i0) != 0,
      (i0, gone(), stock_get(0x11C + 5 * i0)))
send(0x11C + 5 * i0, 0)
frames(3)

# ---------------------------------------------------------------- audio
cap = {}


def grab(uc_, a, sz, u):
    cap.setdefault("bufs", uc_.reg_read(UC_ARM_REG_R1))


h = uc.hook_add(UC_HOOK_CODE, grab, begin=0x08053526, end=0x08053526)
s.audio_block()
uc.hook_del(h)
BUS = r32(0x2400A9C0 + 0x9A74)
EQ = r32(BUS + 0x28D8C)
BUFS = cap["bufs"]
check("audio: the EQ stage's object runs eqx.c's vtable (process = eqx_stage)", r32(EQ) == sym["stage_vt"]
      and vt(EQ, 3) == sym["eqx_stage"] | 1, hex(r32(EQ)))
out_idx = struct.unpack("<H", uc.mem_read(EQ + 0x1E, 2))[0]
ok, buf = s.call(0x0805F37C, BUFS, out_idx, on="audio")
s.call(0x0804D9C0, buf, SCRATCH + 0x980, SCRATCH + 0x984, on="audio")
L, R = struct.unpack("<II", uc.mem_read(SCRATCH + 0x980, 8))
N = s.call(0x0804D8E8, buf, on="audio")[1]
info(f"Out 1's buffer {buf:#x}: {N} frames a block, L {L:#x} R {R:#x}")


def run_stage(fn, l, r, count=None):
    """one block of Out 1 through `fn` (stock's process or ours), the chain after it held back"""
    nxt = r32(EQ + 8)
    e.w32(EQ + 8, 0)
    s.call(0x0804D9C0, buf, SCRATCH + 0x980, SCRATCH + 0x984, on="audio")
    uc.mem_write(L, np.asarray(l, "<f4").tobytes())
    uc.mem_write(R, np.asarray(r, "<f4").tobytes())
    n = [0]
    hk = None
    if count:
        def cnt(uc_, a, sz, u):
            n[0] += 1
        hk = uc.hook_add(UC_HOOK_CODE, cnt)
    ok, _ = s.call(fn, EQ, BUFS, on="audio")
    if hk:
        uc.hook_del(hk)
    e.w32(EQ + 8, nxt)
    assert ok, s.b.crashes
    return (np.frombuffer(bytes(uc.mem_read(L, 4 * N)), "<f4").copy(),
            np.frombuffer(bytes(uc.mem_read(R, 4 * N)), "<f4").copy(), n[0])


def snapshot():
    """the EQ's audio state only: the stage object, its four coefficient blocks in DTCM (stage + 0x170, 0x1c apart),
    eqx.c's block (not the whole DTCM: task stacks live there)"""
    regions = [(EQ, 0x1CC), (BLK, 0x2000)] + [(r32(EQ + 0x170 + 0x1C * i), 0x20) for i in range(4)]
    return [(a, bytes(uc.mem_read(a, n))) for a, n in regions]


def restore(sn):
    for a, d in sn:
        uc.mem_write(a, d)


def set_points(lst):
    """the table as given [(freq, gain, q, type)], published the way a load does (eqx_cell_b2's path: publish(-1))"""
    for k in range(SLOTS):
        uc.mem_write(BLK + O_PT + 16 * k + 13, b"\0")
    for k, (f, g, q, t) in enumerate(lst):
        gen = uc.mem_read(BLK + O_PT + 16 * k + 14, 1)[0]
        uc.mem_write(BLK + O_PT + 16 * k, struct.pack("<iiiBBBB", f, g, q, t, 1, (gen + 1) & 255, 0))
    uc.mem_write(BLK + O_USED, bytes([len(lst)]))
    ok, _ = s.call(sym["eqx_publish"], 0xFFFFFFFF, on="gui")
    assert ok, s.b.crashes


def settle_audio(limit=400):
    """blocks of Out 1 through the stage until every extra filter has glided out (as after a delete)"""
    for i in range(limit):
        if not any(uc.mem_read(BLK + O_RUN, SLOTS)):
            return i
        run_stage(sym["eqx_stage"] | 1, np.zeros(N), np.zeros(N))
    return limit


rng = np.random.default_rng(5)
x_l = (0.3 * rng.standard_normal(N)).astype("<f4")
x_r = (0.3 * rng.standard_normal(N)).astype("<f4")
STOCK_PROC = 0x08047601
set_points([])
info(f"the 56 points glided out in {settle_audio()} blocks (stock's glide, 0.0533 a block, to 1e-4)")
for label, stock_on in (("stock's four None", False), ("stock's points 1 and 3 on (Param +6 dB, L Shelf -4 dB)", True)):
    if stock_on:
        for pid, v in ((0x11C, 3), (0x118, 6000), (0x119, 450), (0x121 + 5, 2), (0x118 + 10, -4000), (0x119 + 10, 300)):
            send(pid, v)
        frames(4)
    sn = snapshot()
    a = run_stage(STOCK_PROC, x_l, x_r)
    a2 = run_stage(STOCK_PROC, x_l, x_r)
    restore(sn)
    b = run_stage(sym["eqx_stage"] | 1, x_l, x_r)
    b2 = run_stage(sym["eqx_stage"] | 1, x_l, x_r)
    check(f"audio, no extra point, {label}: Out 1 bit-identical to stock's stage over two blocks",
          a[0].tobytes() + a[1].tobytes() + a2[0].tobytes() + a2[1].tobytes()
          == b[0].tobytes() + b[1].tobytes() + b2[0].tobytes() + b2[1].tobytes())
    if stock_on:
        check("(stock's points do change the signal here)", not np.array_equal(a[0], x_l))


def published():
    pub = r32(BLK + O_PUB) & 1
    base = BLK + O_SET + pub * SET_BYTES
    c = np.frombuffer(bytes(uc.mem_read(base, 5 * 4 * SLOTS)), "<f4").reshape(SLOTS, 5)
    on = bytes(uc.mem_read(base + 5 * 4 * SLOTS, SLOTS))
    return c, on


def ref_cascade(c, on, x, state=None):
    y = x.astype(np.float64)
    for k in range(SLOTS):
        if not on[k]:
            continue
        b0, b1, b2, a1, a2 = (float(v) for v in c[k])
        s1 = s2 = 0.0
        out = np.empty_like(y)
        for i, xi in enumerate(y):
            yi = b0 * xi + s1
            s1 = b1 * xi - a1 * yi + s2
            s2 = b2 * xi - a2 * yi
            out[i] = yi
        y = out
    return y


# stock's four off again for the reference test
for i in range(4):
    send(0x11C + 5 * i, 0)
frames(4)
pts10 = [(100 + 80 * k, ((-1) ** k) * (2000 + 700 * k), 300 + 40 * k, 1 + k % 5) for k in range(10)]
set_points(pts10)
c, on = published()
sn = snapshot()
yl, yr, _ = run_stage(sym["eqx_stage"] | 1, x_l, x_r)
ref_l, ref_r = ref_cascade(c, on, x_l), ref_cascade(c, on, x_r)
err = max(np.max(np.abs(yl - ref_l)), np.max(np.abs(yr - ref_r)))
check(f"audio: 10 extra points = a cascade of stereo biquads with the published coefficients, from rest "
      f"(max error {err:.2e} vs a float64 reference)", err < 2e-5 and sum(on) == 10, (err, sum(on)))
# the coefficients are stock's designer's (FUN_08060be4 on stock's maps FUN_08060640 / FUN_080606c0), 5 floats only
from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3, UC_ARM_REG_R0


def fcall(fn, fl, ints=()):
    for reg, v in zip((UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_S2, UC_ARM_REG_S3), fl):
        uc.reg_write(reg, struct.unpack("<I", struct.pack("<f", v))[0])
    ok = s.b.run(fn, RET, s.audio_sp - 0x400, 2_000_000, "fcall", ints)
    assert ok, s.b.crashes
    return struct.unpack("<f", struct.pack("<I", uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]


bad = []
for k, (f, g, q, t) in enumerate(pts10):
    hz = fcall(0x08060641, [float(np.float32(f) / np.float32(1000))])
    qq = fcall(0x080606C1, [float(np.float32(q) / np.float32(1000))])
    uc.mem_write(SCRATCH + 0xA00, struct.pack("<8f", *([7.0] * 8)))
    fcall(0x08060BE5, [48000.0, hz, qq, float(np.float32(g) / np.float32(1000))], (t, SCRATCH + 0xA00))
    got = struct.unpack("<8f", uc.mem_read(SCRATCH + 0xA00, 32))
    if got[5:] != (7.0, 7.0, 7.0) or tuple(np.float32(c[k])) != tuple(np.float32(got[:5])):
        bad.append((k, got, tuple(c[k])))
check("coefficients: each published point's are stock's designer's (FUN_08060be4 on stock's frequency / Q maps), "
      "which writes 5 floats and no more", not bad, bad[:2])
# measured vs drawn at 4 and at 60 points
def impulse_response(blocks):
    h = []
    first = True
    for _ in range(blocks):
        xl = np.zeros(N, "<f4")
        if first:
            xl[0] = 1.0
            first = False
        yl, _, _ = run_stage(sym["eqx_stage"] | 1, xl, xl)
        h.append(yl)
    return np.concatenate(h)


def drawn():
    frames(2)
    cols = r32(GRAPH + 0x14AC + 0x514)
    vals = np.frombuffer(bytes(uc.mem_read(GRAPH + 0x14C0, 4 * cols)), "<f4")
    f = 20.0 * 2.0 ** (10.0 * np.arange(cols) / cols)
    return f, vals


def compare(label, blocks=160):
    f, d = drawn()
    hh = impulse_response(blocks)
    n = np.arange(len(hh))
    sel_ = (f >= 30) & (f <= 16000)
    meas = np.array([20 * np.log10(abs(np.sum(hh * np.exp(-2j * np.pi * fr / 48000 * n)))) for fr in f[sel_]])
    dev = np.max(np.abs(meas - d[sel_]))
    w = np.argsort(-np.abs(meas - d[sel_]))[:4]
    info(f"{label}: worst columns {[(round(float(f[sel_][i]), 1), round(float(meas[i]), 2), round(float(d[sel_][i]), 2)) for i in w]}")
    check(f"measured response = the drawn curve within 0.5 dB from 30 Hz to 16 kHz, {label} (max {dev:.3f} dB)",
          dev <= 0.5, dev)


set_points([])
for i, (t, g, fq, q) in enumerate(((3, 6000, 450, 400), (2, -4000, 250, 300), (4, 3000, 800, 500), (3, -5000, 650, 600))):
    send(0x11C + 5 * i, t)
    send(0x118 + 5 * i, g)
    send(0x119 + 5 * i, fq)
    send(0x11A + 5 * i, q)
frames(6)
for _ in range(250):                           # stock's coefficients glide in (0.0533 a block): let them land
    run_stage(sym["eqx_stage"] | 1, np.zeros(N), np.zeros(N))
uc.mem_write(BLK + 9, b"\1")
compare("4 points (stock's four on, no extra)")
pts56 = [(40 + 17 * k, int(2500 * math.sin(k * 1.7)) or 500, 250 + (k * 37) % 500, (2, 3, 4, 3, 3)[k % 5]) for k in range(56)]
set_points(pts56)
uc.mem_write(BLK + 9, b"\1")
compare("60 points (stock's four + 56)")
cc, oo = published()
fcols = 20.0 * 2.0 ** (10.0 * np.arange(320) / 320)
zz = np.exp(-2j * np.pi * fcols / 48000)
ana = np.zeros(320)
for k in range(SLOTS):
    if oo[k]:
        b0, b1, b2, a1, a2 = (float(v) for v in cc[k])
        ana += 20 * np.log10(np.abs((b0 + b1 * zz + b2 * zz * zz) / (1 + a1 * zz + a2 * zz * zz)))
gsum = np.frombuffer(bytes(uc.mem_read(BLK + 0x158c + 0x18, 4 * 320)), "<f4")
bad_cols = np.argsort(-np.abs(ana - gsum))[:4]
check(f"screen: the extra points' drawn sum is the exact response of the coefficients that play, within 0.01 dB at "
      f"every column (max {np.max(np.abs(ana - gsum)):.4f} dB)", np.max(np.abs(ana - gsum)) < 0.01,
      [(int(i), round(float(fcols[i])), round(float(ana[i]), 3), round(float(gsum[i]), 3)) for i in bad_cols])

# CPU: 4, 16, 32, 60 points (all active), the stage's instructions a block (stock's four always on)
costs = {}
for total in (4, 16, 32, 60):
    set_points(pts56[:total - 4])
    settle_audio() if total == 4 else None
    for _ in range(2):
        run_stage(sym["eqx_stage"] | 1, x_l, x_r)
    costs[total] = run_stage(sym["eqx_stage"] | 1, x_l, x_r, count=True)[2]
set_points([])
settle_audio()
set_points(pts56[:8])                            # 12: eight extra points in slots 1-8, the other 48 slots idle
for _ in range(2):
    run_stage(sym["eqx_stage"] | 1, x_l, x_r)
costs[12] = run_stage(sym["eqx_stage"] | 1, x_l, x_r, count=True)[2]
set_points([])
settle_audio()
stock_only = run_stage(STOCK_PROC, x_l, x_r, count=True)[2]
for total, n_ in costs.items():
    per = n_ / N
    info(f"CPU, {total} points: the EQ stage {n_:,} instructions a {N}-frame block = {per:.0f} a sample "
         f"= {per * 48000 / 399e6 * 100:.1f} % of 399 MHz at one instruction a cycle (extra points: "
         f"{(n_ - stock_only) / N:.0f} a sample)")
check(f"CPU: no extra point costs the stage under 60 instructions a block over stock's ({costs[4] - stock_only})",
      costs[4] - stock_only < 60,
      costs[4] - stock_only)
check("CPU: an extra point costs under 17 instructions a stereo sample (its glide and the loop's share included)",
      (costs[60] - costs[4]) / N / 56 < 17, (costs[60] - costs[4]) / N / 56)
check("CPU: a point that has arrived skips the glide maths until the next publish: a settled extra point costs under "
      f"15.8 instructions a stereo sample ({(costs[60] - costs[4]) / N / 56:.2f})", (costs[60] - costs[4]) / N / 56 < 15.8)
check("CPU: the walk stops after the last slot that runs: 8 extra points in slots 1-8 cost under 15.6 instructions a "
      f"stereo sample each, the 48 idle slots after them nothing ({(costs[12] - costs[4]) / N / 8:.2f})",
      (costs[12] - costs[4]) / N / 8 < 15.6)

# ---------------------------------------------------------------- audio: edits while playing
tone_at = [0, 300, 0.05]                                 # the next frame, the freq it sits on (a point's), amplitude


def tone_block():
    t = np.arange(tone_at[0], tone_at[0] + N)
    tone_at[0] += N
    v = (tone_at[2] * np.sin(2 * np.pi * 20.0 * 2 ** (tone_at[1] / 100) * t / 48000)).astype("<f4")
    return v, v


def play_blocks(nb, each=None):
    out = []
    for b in range(nb):
        if each:
            each(b)
        out.append(run_stage(sym["eqx_stage"] | 1, *tone_block())[0])
    return np.concatenate(out)


def jump(y):
    return float(np.abs(np.diff(y)).max())          # a click: a sample step far above the tone's own


def put_point(k, f, g, q, t):
    """the slot's values as a knob or a drag leaves them (no new gen), published as edited() does: publish(slot)"""
    gen = uc.mem_read(BLK + O_PT + 16 * k + 14, 1)[0]
    uc.mem_write(BLK + O_PT + 16 * k, struct.pack("<iiiBBBB", f, g, q, t, 1, gen, 0))
    ok, _ = s.call(sym["eqx_publish"], k, on="gui")
    assert ok, s.b.crashes


# coefficients are built in the GUI / disk task only, into the set the audio task is not reading
set_points([])
settle_audio()
set_points([(300, 12000, 500, 3)])
design_calls = [0]
hd = uc.hook_add(UC_HOOK_CODE, lambda *a: design_calls.__setitem__(0, design_calls[0] + 1), begin=0x08060BE4, end=0x08060BE4)
play_blocks(4)
audio_calls = design_calls[0]
live = r32(BLK + O_PUB) & 1
live_lo = BLK + O_SET + live * SET_BYTES
hits = []
hw = uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, sz, v, u: hits.append(a), begin=live_lo, end=live_lo + SET_BYTES - 1)
put_point(0, 320, 9000, 500, 3)
uc.hook_del(hw)
uc.hook_del(hd)
check("double buffer: a publish writes only the set the audio task is not reading, then flips the index; the designer "
      f"runs in the publishing task ({design_calls[0] - audio_calls} calls), never in the audio block ({audio_calls})",
      not hits and audio_calls == 0 and design_calls[0] >= 1 and r32(BLK + O_PUB) & 1 != live, (len(hits), audio_calls))

# a fast drag on a tone: every point glides to its new coefficients (stock's glide), so no click
set_points([])
settle_audio()
set_points([(300, 12000, 500, 3)])
play_blocks(40)
calm = jump(play_blocks(10))
path = [(300 + 50 * b, 12000 - 3000 * b) for b in range(9)] + [(700 - 50 * b, -12000 + 3000 * b) for b in range(9)]
drag = play_blocks(len(path) * 4, lambda b: put_point(0, *path[b // 4], 500, 3) if b % 4 == 0 else None)
drag = np.concatenate([drag, play_blocks(60)])
check(f"a fast drag (freq 300 -> 700 -> 300, gain +12 -> -12 -> +12 dB in 72 blocks) on a tone it boosts: no click "
      f"(largest sample step {jump(drag):.5f} <= 2 x the static boosted tone's {calm:.5f}), finite",
      np.all(np.isfinite(drag)) and jump(drag) <= 2 * calm, (jump(drag), calm))

# the fastest drag: a narrow +24 dB point on a tone thrown to -24 dB in one move. The coefficients glide there (as
# stock's do); jumping straight to them would leave the filter's state to a different filter: a step in the output
tone_at[1:] = [700, 0.01]
set_points([])
settle_audio()
set_points([(700, 24000, 700, 3)])
play_blocks(40)
loud = jump(play_blocks(4))
O_CUR = O_SET + 2 * SET_BYTES
c_old = np.frombuffer(bytes(uc.mem_read(BLK + O_CUR, 20)), "<f4").copy()
thrown = play_blocks(1, lambda b: put_point(0, 700, -24000, 700, 3))
c_one, c_new = np.frombuffer(bytes(uc.mem_read(BLK + O_CUR, 20)), "<f4").copy(), published()[0][0]
check("... the coefficients in use glide there, stock's 0.0533 of the way a block (not straight to the new ones)",
      np.allclose(c_one, c_old + np.float32(0.0533333) * (c_new - c_old), rtol=0, atol=1e-6)
      and not np.allclose(c_one, c_new, rtol=0, atol=1e-4), (c_old, c_one, c_new))
thrown = np.concatenate([thrown, play_blocks(59)])
tone_at[1:] = [300, 0.05]
check(f"a point thrown from +24 to -24 dB on its tone: it glides down, no click (largest step {jump(thrown):.4f} <= the "
      f"boosted tone's own {loud:.4f})", jump(thrown) <= loud, (jump(thrown), loud))

# '-' then '+' at once: the new point takes the slot the deleted one is still gliding out of. The old filter glides on
# out (the new point is flat: Param, 0 dB) instead of vanishing with its state: the same output as '-' alone.
set_points([])
settle_audio()
tone_at[1:] = [700, 0.01]                                # 2.56 kHz, where the glide keeps a boost for a while
set_points([(700, 24000, 700, 3)])
play_blocks(40)
uc.mem_write(BLK + O_PT + 13, b"\0")                     # '-': the slot unused, published (delete_point's publish(k))
ok, _ = s.call(sym["eqx_publish"], 0, on="gui")
assert ok
play_blocks(3)
sn, at = snapshot(), tone_at[0]
only_minus = play_blocks(30)
restore(sn)
tone_at[0] = at
gen = uc.mem_read(BLK + O_PT + 14, 1)[0]                 # '+': the same slot, a new gen, Param 0 dB (add_point)
uc.mem_write(BLK + O_PT, struct.pack("<iiiBBBB", 500, 0, 443, 3, 1, (gen + 1) & 255, 0))
ok, _ = s.call(sym["eqx_publish"], 0, on="gui")
assert ok
minus_plus = play_blocks(30)
tone_at[1:] = [300, 0.05]
check("'-' then '+' within the glide (the slot reused): the old point glides out as with '-' alone, bit for bit, no "
      f"jump (largest difference {float(np.abs(minus_plus - only_minus).max()):.4f})",
      np.array_equal(minus_plus, only_minus), float(np.abs(minus_plus - only_minus).max()))

# a point '+' just made (Param, 0 dB) is flat: skipped, the output stays stock's stage's bit for bit
set_points([])
settle_audio()
set_points([(500, 0, 443, 3)])
sn = snapshot()
a = run_stage(STOCK_PROC, x_l, x_r)
restore(sn)
b = run_stage(sym["eqx_stage"] | 1, x_l, x_r)
check("a new point (Param, 0 dB) is skipped: Out 1 bit-identical to stock's stage, and no slot runs",
      a[0].tobytes() + a[1].tobytes() == b[0].tobytes() + b[1].tobytes() and not any(uc.mem_read(BLK + O_RUN, SLOTS)))

# bypass (0x12d) also bypasses the extra points
set_points(pts10)
send(0x12D, 1)
frames(4)
sn = snapshot()
a = run_stage(STOCK_PROC, x_l, x_r)
restore(sn)
b = run_stage(sym["eqx_stage"] | 1, x_l, x_r)
check("EQ bypass on: the extra points are bypassed too (Out 1 = stock's bypassed stage, bit for bit)",
      uc.mem_read(EQ + 0x2A, 1)[0] == 1 and a[0].tobytes() + a[1].tobytes() == b[0].tobytes() + b[1].tobytes()
      and np.array_equal(b[0], x_l))
send(0x12D, 0)
frames(4)
set_points([])
settle_audio()

# ---------------------------------------------------------------- file
set_points(pts10[:3])
uc.mem_write(BLK + O_GONE, b"\x05")              # stock's points 1 and 3 removed by "-"
ok, ret, xml = s.save_project()
check("save: stock's points that '-' removed are kept as <eqgone mask=\"5\"/>", b'<eqgone mask="5"/>' in xml)
cell = re.search(rb'<cell row="2" layer="3"[^>]*>.*?</cell>', xml, re.S)
found = re.findall(rb'<eqpoint freq="(-?\d+)" gain="(-?\d+)" q="(-?\d+)" type="(-?\d+)"/>', cell.group(0) if cell else b"")
check("save: the EQ record's cell carries one <eqpoint> per extra point, in slot order",
      ok and ret and [tuple(int(v) for v in t) for t in found] == [tuple(p) for p in pts10[:3]], found)


def load(xml_bytes):
    s.request_load(xml_bytes)
    for _ in range(60):
        assert s.disk_step(), s.b.crashes
    frames(3)


set_points([])
load(xml)
check("load: the same three points back (and published: the audio has them), stock's removed ones too",
      [q[1:] for q in pts()] == [tuple(p) for p in pts10[:3]] and sum(published()[1]) == 3 and gone() == 5, (pts(), gone()))
no_pts = re.sub(rb'\s*<eq(point|gone) [^>]*/>', b"", xml)
load(no_pts)
check("load of a file without points: none left (the record's reset cleared them)",
      pts() == [] and sum(published()[1]) == 0 and gone() == 0, (pts(), gone()))
many = b"".join(b'<eqpoint freq="%d" gain="%d" q="%d" type="%d"/>' % (2000, -99999, 1200 + k, 9) for k in range(70))
load(xml.replace(found and cell.group(0)[:cell.group(0).find(b"<eqpoint")] or b"", (cell.group(0)[:cell.group(0).find(b"<eqpoint")] if cell else b"") + many, 1))
p = pts()
check("load: values clamped (freq 1000, gain -24000, q 1000, type 5), points past 60 dropped (56 kept)",
      len(p) == SLOTS and r32(BLK + O_USED) & 0xFF == SLOTS and all(q[1:] == (1000, -24000, 1000, 5) for q in p),
      (len(p), r32(BLK + O_USED) & 0xFF, p[:2]))

# ---------------------------------------------------------------- audio: settled points (the stage's shortcuts)
# Between publishes eqx_run skips the glide maths of a point whose coefficients have arrived and walks only up to the
# last slot still running. A long run through the stage: 56 points (every type, some flat), edits mid-glide, a drag, a
# point edited flat and back mid glide-out, deletes and '+' into slots still gliding out, a table published whole
# mid-glide (a load's path), a real project load, a publish while bypassed, then a long settled stretch. Out 1 and the
# coefficients in use / filter states after every block hashed: the digest is the one the stage before the shortcuts
# gave (computed on it), so the sound and its timing (every glide step) are bit for bit as they were.
SC_DIGEST = "64d898ede7df7533"

sc_hash, sc_rng, sc_n = hashlib.sha256(), np.random.default_rng(11), [0]
sc_finite = [True]


def sc_play(nb, each=None):
    for b in range(nb):
        if each:
            each(b)
        x = (0.05 * sc_rng.standard_normal((2, N))).astype("<f4")
        ol, orr, _ = run_stage(sym["eqx_stage"] | 1, x[0], x[1])
        sc_hash.update(ol.tobytes() + orr.tobytes() + bytes(uc.mem_read(BLK + O_CUR, 36 * SLOTS)))
        sc_finite[0] &= bool(np.all(np.isfinite(ol)) and np.all(np.isfinite(orr)))
        sc_n[0] += 1


def sc_delete(k):
    uc.mem_write(BLK + O_PT + 16 * k + 13, b"\0")    # delete_point: the slot unused, publish(k)
    ok, _ = s.call(sym["eqx_publish"], k, on="gui")
    assert ok, s.b.crashes


def sc_new(k, f, g, q, t):
    gen = uc.mem_read(BLK + O_PT + 16 * k + 14, 1)[0]  # add_point: a new gen in the slot, publish(k)
    uc.mem_write(BLK + O_PT + 16 * k, struct.pack("<iiiBBBB", f, g, q, t, 1, (gen + 1) & 255, 0))
    ok, _ = s.call(sym["eqx_publish"], k, on="gui")
    assert ok, s.b.crashes


sc56 = [(30 + 17 * k, 0 if k % 7 == 3 else int(6000 * math.sin(k * 0.9)) or 700, 200 + (k * 53) % 700, 1 + k % 5)
        for k in range(56)]
set_points([])
settle_audio()
set_points(sc56)
sc_play(20)
put_point(3, 900, 12000, 600, 3)                         # edits mid-glide
sc_play(2)
put_point(3, 200, -9000, 300, 3)
put_point(10, 500, 5000, 800, 2)
sc_play(3)
put_point(3, *sc56[3])
sc_play(40)
sc_play(24, lambda b: put_point(20, 300 + 25 * b, 8000 - 600 * b, 450, 3) if b % 2 == 0 else None)   # a drag
put_point(30, 600, 0, 400, 3)                            # edited flat: it glides out ...
sc_play(5)
put_point(30, 600, 4000, 400, 3)                         # ... and back on before it got there
sc_play(60)
for k in (5, 6, 55):                                     # deletes, then '+' into slots still gliding out
    sc_delete(k)
sc_play(4)
sc_delete(0)
sc_play(1)
sc_new(5, 500, 0, 443, 3)
sc_play(3)
sc_new(6, 700, 6000, 500, 4)
sc_play(80)
put_point(12, 800, -12000, 700, 3)                       # a whole table published mid-glide (a load's path)
sc_play(2)
set_points([(f + 40, -g, q, t) for f, g, q, t in sc56[:20]])
sc_play(80)
put_point(1, 850, 9000, 500, 3)                          # a real project load mid-glide
sc_play(2)
load(xml)
sc_play(60)
send(0x12D, 1)                                           # a publish while bypassed
frames(4)
put_point(2, 400, -6000, 500, 3)
sc_play(3)
send(0x12D, 0)
frames(4)
sc_play(40)
set_points(sc56)
sc_play(150)                                             # settled
info(f"settled-point shortcuts: {sc_n[0]} blocks of Out 1 through the stage, digest {sc_hash.hexdigest()[:16]}")
check(f"audio: with the settled-point shortcuts the stage is bit for bit the stage before them over {sc_n[0]} blocks "
      "(56 points, edits mid-glide, a drag, flat and back, deletes and '+' into gliding slots, publish(-1), a real "
      "load, a publish while bypassed, a long settled stretch): Out 1 and every coefficient / state, block by block",
      sc_hash.hexdigest()[:16] == SC_DIGEST and sc_finite[0], sc_hash.hexdigest()[:16])
set_points([])
settle_audio()

# without bank 2: the stores load the same with or without the elements, and savexml writes none
s2 = Sim(IMAGE, b2live=False)
s2.settle(3)


def stores_after(sim, x):
    sim.request_load(x)
    for _ in range(60):
        assert sim.disk_step(), sim.b.crashes
    for _ in range(3):
        assert sim.step()
    d = sim.e.r32(0x2401F508 + 0x2BC) & 0xFFFFFFFF
    fx = d + 0x1780 + 2 * 0x18
    return [sim.setting(fx, pid) for pid in range(0x118, 0x12F)]


a = stores_after(s2, xml)
b = stores_after(s2, no_pts)
check("bank 2 missing: stock's reader loads the same EQ record from a file with <eqpoint>s and <eqgone> as from one "
      "without", a == b and b"<eqgone" in xml, (a, b))
ok, ret, xml2 = s2.save_project()
check("bank 2 missing: savexml writes no <eqpoint> / <eqgone>", ok and ret and b"eqpoint" not in xml2 and b"eqgone" not in xml2)
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
