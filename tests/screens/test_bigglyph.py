"""The doubled glyphs (stock's FUN_0808ed4c): for one whose every line is on the surface pixels.c px_text_b2 fills
both lines of a font row in one go (CYBER2.8; TOOLS, the title bar and the grids' names draw with it).

Real firmware runs for: stock's FUN_0808ed4c (the reference) and the image's hook px_text (rename_thunk.S, b2_live,
pixels.c in bank 2). test_pixels.py compares the two on a 320-wide surface at an even address; here also:
 1. every surface width 40..321 and buffer address modulo 4, both, random glyphs and fonts of 1..24 columns, 1..16 rows,
    across the top and bottom edges too: stock's bytes exactly, guard bytes around the buffer included;
 2. every byte stock writes is written, no other address is: same set, not only the same result;
 3. a cost ceiling a glyph (the hook, the dispatcher and b2_live included).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE

from emu import STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
TEXT = 0x0808ED4C
MEM, SURF, FONT, BITS, BUF = 0xC0000000, 0xC00A0000, 0xC0080000, 0xC0080100, 0xC0010000
GUARD, SIZE = 0x1000, 0x18000                     # 0x1000 bytes either side of the largest surface
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


e = Emu(IMAGE, "out/cave.elf")
uc = e.uc
uc.mem_map(MEM, 0x100000)
uc.mem_map(0x38800000, 0x1000)                    # backup SRAM + the RCC page: b2_live's pairing check
uc.mem_map(0x58024000, 0x1000)
e.call("b2_live")                                 # its checksum of BBEXTRA.BIN: once a boot, no glyph's work
rnd = random.Random(28)
bg = bytes(rnd.getrandbits(8) for _ in range(SIZE))
wr, handed = [], [0]
uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, a, size, v, _: wr.append((a, size)), begin=BUF - GUARD, end=BUF + SIZE)
uc.hook_add(UC_HOOK_CODE, lambda u, a, size, _: handed.__setitem__(0, handed[0] + 1), begin=TEXT, end=TEXT)


def draw(fn, w, h, off, x, y, ch, c):
    uc.mem_write(SURF, struct.pack("<IHHBB", BUF + off, w, h, 5, 1))
    uc.mem_write(BUF - GUARD, bg)
    wr.clear()
    uc.mem_write(STACK, struct.pack("<II", c, SURF))
    e.call(fn, x, y, FONT, ch, count=1_000_000)
    return bytes(uc.mem_read(BUF - GUARD, SIZE)), list(wr)


def font(fw, fh, bits):
    uc.mem_write(FONT, struct.pack("<IHH", BITS, fw, fh))
    uc.mem_write(BITS, bits)


hook = e.sym["px_text"]
bad, sets, fast = [], [], 0
seen = set()
for k in range(1200):
    w, h, off = (40 + k % 282, rnd.choice((32, 33, 57, 240)), k // 282 % 4)
    fw, fh = rnd.randint(1, min(24, w // 2)), rnd.randint(1, 16)
    font(fw, fh, bytes(rnd.getrandbits(8) & rnd.getrandbits(8) for _ in range(0x60 * ((fw + 7) >> 3) * fh)))
    x = rnd.choice((0, w - 2 * fw, rnd.randint(0, w - 2 * fw)))
    y = rnd.choice((0, -1, 1 - 2 * fh, h - 1, h - 2 * fh, h - 2 * fh + 1, rnd.randint(0, h - 1), rnd.randint(-40, h + 40)))
    ch, c = rnd.randint(0x20, 0x7F), rnd.getrandbits(32)
    want, w0 = draw(TEXT, w, h, off, x, y, ch, c)
    handed[0] = 0
    got, w1 = draw(hook, w, h, off, x, y, ch, c)
    fast += not handed[0]
    seen.add((w & 1, off, x & 1))
    case = (w, h, off, fw, fh, x, y, hex(ch))
    if got != want:
        bad.append(case)
    if {a + i for a, size in w1 for i in range(size)} != {a + i for a, size in w0 for i in range(size)}:
        sets.append(case)
check("the hook draws them itself (none handed to stock's), every parity of width, buffer address and x met",
      fast == 1200 and len(seen) == 16, (fast, len(seen)))
check("1200 glyphs on surfaces 40..321 wide at every address modulo 4: stock's bytes, the guard bytes included",
      not bad, bad[:3])
check("... the same addresses written as stock's, no other", not sets, sets[:3])

# the cost: a 6 x 8 font's 'A' (17 set bits), the 12 x 11 'full' block, on the 320 x 240 screen
count, on = [0], [False]
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
md, sizes = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}


def block(u, a, size, _):
    if on[0]:
        if (a, size) not in sizes:
            sizes[(a, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, size)), a)) or 1
        count[0] += sizes[(a, size)]


uc.hook_add(UC_HOOK_BLOCK, block)
uc.ctl_flush_tb()
got = []
for name, fw, fh, bits, x, top in (
        ("6 x 8 'A' at an even x", 6, 8, bytes([0x70, 0x88, 0x88, 0xF8, 0x88, 0x88, 0x88, 0]) * 0x60, 40, 340),
        ("6 x 8 'A' at an odd x", 6, 8, bytes([0x70, 0x88, 0x88, 0xF8, 0x88, 0x88, 0x88, 0]) * 0x60, 41, 340),
        ("6 x 8 space", 6, 8, bytes(8 * 0x60), 40, 180)):
    font(fw, fh, bits)
    cost = []
    for fn in (TEXT, hook):
        count[0], on[0] = 0, True
        draw(fn, 320, 240, 0, x, 60, 0x41, 7)
        on[0] = False
        cost.append(count[0])
    print(f"     {name:28} stock {cost[0]:5}  hook {cost[1]:4}  (ceiling {top})")
    got.append((name, cost[1], top))
check("a glyph's instructions under their ceilings", all(n <= top for _, n, top in got), got)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
