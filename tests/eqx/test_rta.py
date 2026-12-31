"""RTA on the master EQ screen (rta.c hooks, rta_dsp.c FFT + drawing) under Unicorn.

Real firmware runs for: rta_graph_draw / rta_tap / rta_frame / rta_feed and the FFT, the bank 2 pairing check, the
stock buffer accessors. Stubbed: stock's line primitive and pixels.c's px_line_b2 (2.6: the spectrum's line; both record
the segments), stock's EQ graph draw (records the call), the bus lookup.
Checks: a 1 kHz sine peaks in the column the EQ grid puts 1 kHz at, at its level; silence falls off the graph; stock's
curve is drawn after (on top of) the spectrum; nothing without bank 2; the audio side stops when the screen does.
2.6 (the spectrum through px_line_b2, the window and bit-reverse tables built once): the same FFT power, the same dB per
column and the same framebuffer bytes as 2.6 before it (DIGEST below, taken with this script from that tree), with the
real line draws (stock's per-pixel FUN_0808ea7e there, px_line_b2 here) on a 320 x 240 8-bit surface, FZ + DN as on the
unit, over noise, sines, an impulse, DC, Nyquist, clipping, tiny, denormal, infinite and NaN input; costs: the first EQ
frame (the tables' build) no dearer than before, an update frame and a drawn frame under their ceilings.
NOT checked: how it looks on the glass (palette index 17 on each theme), the GUI task's real frame rate.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import math
import os
import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR

os.environ.setdefault("BANK2_NEW", "1")
from emu import Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
# 2.6 before the spectrum's line through px_line_b2 (repo before the change, dev build, this script): the identity digest
# and the costs; the ceilings sit under those, so the old per-pixel line and the per-frame bit reversal fail them
DIGEST = "e11fb88d1a1889d8"
FIRST_BASE, UPDATE_BASE, DRAW_BASE = 298_928, 274_585, 346_887   # after the change: 274,780, 236,103, 285,068
UPDATE_MAX, DRAW_MAX = 245_000, 300_000
e = Emu(IMAGE, "out/cave.elf")
for base, size in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x800000), (0x30000000, 0x10000)):
    e.uc.mem_map(base, size)
MEM = 0xC0000000
e.w32(0x38800F70, MEM)                                  # master_block(): Prism's SDRAM block and its check word
e.w32(0x38800F74, MEM ^ 0x5052534D)
RTA = MEM + 0x56800 + 0x2D100
e.call("b2_live", count=50_000_000)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


GRAPH, DC, OBJ, VT, BUFS, BUF, L, R = 0x30000000, 0x30000100, 0x30000200, 0x30000300, 0x30000400, 0x30000500, 0x30001000, 0x30002000
N = 256
e.uc.mem_write(GRAPH + 4, struct.pack("<4i", 0, 0, 320, 220))
e.uc.mem_write(DC, bytes([0, 1, 0, 0]) + struct.pack("<I", 0xCAFE0000))
e.w32(OBJ, VT)
e.w32(VT + 0x54, 0x08046A15)
e.uc.mem_write(OBJ + 0x1E, struct.pack("<H", 0))
segs, order = [], []


LN = {"stock": 0, "px": 0}               # which line primitive drew the segments


def line(who="stock"):
    p0 = struct.unpack("<2i", e.uc.mem_read(e.arg(0), 8))
    p1 = struct.unpack("<2i", e.uc.mem_read(e.arg(1), 8))
    segs.append((p0, p1, e.arg(2)))
    order.append("line")
    LN[who] += 1


PX_LINE = e.sym["px_line_b2"] & ~1
e.stub(0x0808EA7E, line)
e.stub(PX_LINE, lambda: line("px"))   # 2.6: the spectrum's line is pixels.c's (it draws stock's line's pixels)
e.stub(0x080AA13C, lambda: order.append("stock"))
e.stub(0x0805F37C, value=BUF)


def draw(overlay=1):
    segs.clear()
    order.clear()
    e.uc.mem_write(DC + 1, bytes([overlay]))
    e.call("rta_graph_draw", GRAPH, DC, count=20_000_000)


def feed(src, blocks, silent=False):
    for b in range(blocks):
        x = [src(b * N + i) for i in range(N)]
        e.uc.mem_write(L, struct.pack(f"<{N}f", *x))
        e.uc.mem_write(R, struct.pack(f"<{N}f", *x))
        e.uc.mem_write(BUF, struct.pack("<IIIIBB", N, N, L, R, int(silent), 1))
        e.call("rta_tap", OBJ, BUFS, count=5_000_000)


def heights():
    """y per column from the drawn segments (y runs up from the graph's bottom edge, as the GUI's does)"""
    col = {}
    for (x0, y0), (x1, y1), _ in segs:
        col[x0], col[x1] = y0, y1
    return col


def db_at(y):
    return -90.0 + y / 219.0 * 84.0


cnt = [0]


def counting(fn):
    cnt[0] = 0
    h = e.uc.hook_add(UC_HOOK_CODE, lambda *_: cnt.__setitem__(0, cnt[0] + 1))
    fn()
    e.uc.hook_del(h)
    return cnt[0]


# --- first frame builds the tables and wakes the audio side
first = counting(draw)
check("the first overlay frame draws stock's curve (after anything of ours)", order and order[-1] == "stock", order[:3])
check("...and the audio side is now fed (alive)", e.r32(RTA + 4) == 48, e.r32(RTA + 4))

# --- a 1 kHz sine at -20 dBFS
amp = 0.1
feed(lambda t: amp * math.sin(2 * math.pi * 1000 * t / 48000), 12)
for _ in range(3):
    draw()
col = heights()
peak_x = max(col, key=lambda x: col[x]) if col else None
want_x = 32 * math.log2(1000 / 20)
check(f"1 kHz peaks at column {peak_x} (the EQ grid puts 1 kHz at {want_x:.1f})", peak_x is not None and abs(peak_x - want_x) <= 1.5,
      peak_x)
if col:
    lvl = db_at(col[peak_x])
    check(f"...at {lvl:.1f} dB for a -20 dBFS sine (tilt is 0 dB at 1 kHz)", abs(lvl + 20) < 1.5, lvl)
    far = max([db_at(y) for x, y in col.items() if abs(x - want_x) > 40], default=-90.0)   # none drawn = on the floor
    check(f"...and the window keeps the rest of the graph low (highest {far:.0f} dB 40 columns away)", far < -60, far)
check("stock's curve and nodes are drawn last, on top of the spectrum", order[-1] == "stock" and "line" in order, order[-3:])
check("the spectrum is drawn in palette index 17", segs and all(c == 17 for _, _, c in segs), {c for _, _, c in segs})

check("the spectrum is drawn by px_line_b2, never by stock's per-pixel line FUN_0808ea7e (2.6)",
      LN["px"] > 0 and LN["stock"] == 0, LN)

# --- cost
costs = [counting(draw) for _ in range(3)]
blk = counting(lambda: feed(lambda t: 0.1, 1))
print(f"     GUI: {max(costs):,} instructions on an update frame, {min(costs):,} on the others (incl. 320 line stubs); "
      f"audio: {blk:,} a {N}-frame block = {blk / N:.1f} per frame")
check("the audio side costs under 12 instructions a frame (0.12 %), and only while the EQ screen shows", blk / N < 12, blk / N)
print(f"     first EQ frame (tables + an update over silence): {first:,} instructions (2.6 before: {FIRST_BASE:,})")
check(f"the first EQ frame after boot (the tables' build) is no dearer than 2.6's before the change ({FIRST_BASE:,})",
      first <= FIRST_BASE, first)
check(f"an update frame (FFT, columns, 320 line stubs) costs at most {UPDATE_MAX:,} (2.6 before: {UPDATE_BASE:,})",
      max(costs) <= UPDATE_MAX, max(costs))

# --- silence: the line falls away and nothing is drawn along the floor
for _ in range(200):
    feed(lambda t: 0.0, 1, silent=True)
    draw()
check(f"after silence the spectrum has fallen off the graph ({len(segs)} segments drawn)", len(segs) == 0, len(segs))

# --- the screen closes: no draws, so the audio side stops within ALIVE blocks
w0 = e.r32(RTA + 8)
feed(lambda t: 0.0, 60)
w1 = e.r32(RTA + 8)
feed(lambda t: 0.0, 10)
check("with the EQ screen not drawing, the audio side stops writing after ~0.25 s", e.r32(RTA + 8) == w1 and w1 != w0,
      (w0, w1, e.r32(RTA + 8)))

# --- the full (non-overlay) pass: only stock
draw(overlay=0)
check("the full pass is stock's alone", order == ["stock"], order)

# --- no bank 2 payload: stock's screen, untouched
e.uc.mem_write(0x2405FFD0 + 35, bytes([2]))            # b2chk = B2_UNPAIRED
draw()
check("without bank 2: no spectrum, stock's curve as before", order == ["stock"], order)
e.uc.mem_write(0x2405FFD0 + 35, bytes([1]))

# --- identity (2.6): power, dB and the pixels themselves, the real line draws on a real 8-bit surface (y up)
FB, SURF = 0xC0200000, 0xC01FFF00
e.uc.mem_write(SURF, struct.pack("<IHHBB", FB, 320, 240, 5, 1))
e.uc.mem_write(DC + 4, struct.pack("<I", SURF))
del e.stubs[0x0808EA7E], e.stubs[PX_LINE]   # stock's set-pixel and line, pixels.c's line: all real from here on
e.uc.reg_write(UC_ARM_REG_FPSCR, e.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)   # FZ + DN, as the unit runs
e.w32(RTA, 0)                                           # the tables built again
rng = random.Random(26)
SCN = [
    ("noise", lambda t: rng.uniform(-0.5, 0.5)),
    ("1 kHz -20 dB", lambda t: 0.1 * math.sin(2 * math.pi * 1000 * t / 48000)),
    ("50 Hz + 9.1 kHz", lambda t: 0.7 * math.sin(2 * math.pi * 50 * t / 48000) + 0.2 * math.sin(2 * math.pi * 9100 * t / 48000)),
    ("23.9 kHz full scale", lambda t: math.sin(2 * math.pi * 23900 * t / 48000)),
    ("impulse", lambda t: 1.0 if t % 4096 == 1000 else 0.0),
    ("DC", lambda t: 1.0),
    ("Nyquist", lambda t: 1.0 if t & 1 else -1.0),
    ("clipping noise", lambda t: rng.uniform(-8.0, 8.0)),
    ("tiny", lambda t: rng.uniform(-1e-6, 1e-6)),
    ("denormal", lambda t: rng.choice((1e-39, -3e-40, 0.0, 5e-45))),
    ("silence", lambda t: 0.0),
    ("inf / NaN", lambda t: (math.inf, -math.inf, math.nan, 0.25)[t % 4] if t % 997 < 4 else rng.uniform(-0.1, 0.1)),
    ("loud noise", lambda t: rng.uniform(-1.0, 1.0)),
]
h = hashlib.sha256()
dcost, lit = [], 0
for name, src in SCN:
    feed(src, 16)
    for _ in range(3):
        e.uc.mem_write(FB, bytes(320 * 240))
        dcost.append(counting(draw))
        h.update(e.uc.mem_read(RTA + 16400, 4 * 1025))  # pw[]
        h.update(e.uc.mem_read(RTA + 31252, 4 * 320))   # db[]
        fb = bytes(e.uc.mem_read(FB, 320 * 240))
        h.update(fb)
        lit += fb.count(17) > 0 and fb.count(17) + fb.count(0) == len(fb)
dg = h.hexdigest()[:16]
check(f"the digest covers drawn spectra: {lit} of {len(dcost)} frames hold pixels, all palette index 17", lit >= 20, lit)
print(f"     identity digest {dg} over {len(dcost)} frames; drawn frames {min(dcost):,} .. {max(dcost):,} instructions")
check(f"{len(SCN)} inputs x 3 frames: FFT power, dB per column and the framebuffer as 2.6 before the change (DIGEST)",
      dg == DIGEST, dg)
check(f"a drawn frame, real lines included, costs at most {DRAW_MAX:,} (2.6 before: {DRAW_BASE:,})",
      max(dcost) <= DRAW_MAX, max(dcost))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
