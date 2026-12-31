"""2.6: stock's delay-line gliding read (FUN_0806ab70), its loop rewritten in place (patches/munchi.py, last entry).

The whole function from its entry, stock 3.1.9's bytes against the patched image's, on the same random line states:
- out buffer (and the guard after it), the line struct, callee-saved registers, sp, s16-s31, FPSCR, the line's buffer;
- line sizes 256 .. 96,256 words, block lengths 1 .. 256, the read index anywhere (0, the last three, random), fractions
  [0, 1) with edges, glide targets near and far, the writer near the reader, buffers with NaN / inf / -0 / denormals /
  random bit patterns; chained calls (state carried, the writer advancing) under the unit's FZ+DN and without it;
- six planted mutants of the new bytes, each caught;
- the cost: no divide in the loop, and no more instructions than stock (over all the calls, and a 128-frame call alone:
  the unit's block; test_seqcost.py's ceiling counts instructions).
The function is stock code patched in place and calls nothing of the mod: it runs the same with or without BBEXTRA.BIN.
The two bus calls (frames, channel pointers) are stubbed. The invariants the rewrite relies on (index < size, fraction in
[0, 1), step <= 2) are argued in patches/munchi.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import *  # noqa: F401,F403

BASE, A0, NB = 0x08040000, 0x0806ABDC, 82
FN, LINE, BUS, OUT, BUF, STK, RET = 0x0806AB70, 0x20001000, 0x20001100, 0x20002000, 0xC0000000, 0x20010000, 0x08000100
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
IMG = open("out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin", "rb").read()
P_NEW = bytes.fromhex("2068616900eb830789004218a2f10402d7ed007a97420cbfd0ed006ad7ed016a75ee065abdeee57a77eee66a"
                      "17ee10cab8eec77ae6eec67a07eb8c0735eec76a974288bf7f1ae6ec017a013de0d13b1a9b08")
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def fn_bytes(img):
    return img[FN - BASE:0x0806ACB0 - BASE]


new = IMG[A0 - BASE:A0 - BASE + NB]
check("the patched image holds the rewritten loop at 0x0806abdc (82 bytes), the rest of FUN_0806ab70 is stock's",
      new == P_NEW and fn_bytes(IMG)[:A0 - FN] == fn_bytes(STOCK)[:A0 - FN]
      and fn_bytes(IMG)[A0 - FN + NB:] == fn_bytes(STOCK)[A0 - FN + NB:], new.hex())

MUTS = {
    "it hs (the index wraps at the last word, one early)": (bytes.fromhex("974288bf7f1a"), bytes.fromhex("974228bf7f1a")),
    "ite ne (the next word and the line's first swapped)": (bytes.fromhex("97420cbf"), bytes.fromhex("974214bf")),
    "next word read 8 bytes on": (bytes.fromhex("d7ed016a"), bytes.fromhex("d7ed026a")),
    "vcvtr instead of vcvt (step rounded, not truncated)": (bytes.fromhex("bdeee57a"), bytes.fromhex("bdee657a")),
    "vfma instead of vfms": (bytes.fromhex("e6eec67a"), bytes.fromhex("e6ee867a")),
    "index rebuilt as bytes / 2": (bytes.fromhex("9b08"), bytes.fromhex("5b08")),
}


def mk(code):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
    uc.mem_map(0x08000000, 0x200000)
    img = bytearray(STOCK)
    img[A0 - BASE:A0 - BASE + NB] = code
    uc.mem_write(BASE, bytes(img))
    uc.mem_write(RET, b"\x00\xbf\x00\xbf")
    uc.mem_map(0x20000000, 0x20000)
    uc.mem_map(BUF, 0x200000)
    uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
    uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    st, cnt = {"n": 0}, {"i": 0, "div": 0}

    def len_stub(u, a, s, d):                    # FUN_0804d8e8(bus) -> frames
        u.reg_write(UC_ARM_REG_R0, st["n"])
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def ptr_stub(u, a, s, d):                    # FUN_0804d9c0(bus, &a, &b)
        u.mem_write(u.reg_read(UC_ARM_REG_R1), struct.pack("<I", OUT))
        u.mem_write(u.reg_read(UC_ARM_REG_R2), struct.pack("<I", OUT + 0x1000))
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def ic(u, a, s, d):
        cnt["i"] += 1
        if s == 4 and u.mem_read(a, 2)[1] == 0xFB and u.mem_read(a, 2)[0] & 0xF0 == 0xB0:   # udiv / sdiv (FBBx / FB9x)
            cnt["div"] += 1
    uc.hook_add(UC_HOOK_CODE, len_stub, begin=0x0804D8E8, end=0x0804D8E8)
    uc.hook_add(UC_HOOK_CODE, ptr_stub, begin=0x0804D9C0, end=0x0804D9C0)
    uc.hook_add(UC_HOOK_CODE, ic, begin=FN, end=0x0806ACAF)
    return uc, st, cnt


CALLEE = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
          UC_ARM_REG_R11, UC_ARM_REG_SP]
FREGS = [globals()[f"UC_ARM_REG_S{i}"] for i in range(16, 32)]


def call(m, line, bufdata, n, which, fpscr):
    uc, st, cnt = m
    st["n"] = n
    uc.mem_write(LINE, line)
    uc.mem_write(BUF, bufdata)
    uc.mem_write(OUT, b"\xa5" * 0x2400)
    for i, r in enumerate(CALLEE[:-1]):
        uc.reg_write(r, 0x1111 * (i + 1))
    for i, r in enumerate(FREGS):
        uc.reg_write(r, 0x3F800000 + i)
    uc.reg_write(UC_ARM_REG_SP, STK)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.reg_write(UC_ARM_REG_R0, LINE)
    uc.reg_write(UC_ARM_REG_R1, BUS)
    uc.reg_write(UC_ARM_REG_R2, which)
    uc.reg_write(UC_ARM_REG_FPSCR, fpscr)
    cnt["i"] = cnt["div"] = 0
    uc.emu_start(FN | 1, RET, count=2_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, hex(uc.reg_read(UC_ARM_REG_PC))
    return (bytes(uc.mem_read(OUT, 0x2400)), bytes(uc.mem_read(LINE, 0x20)), tuple(uc.reg_read(r) for r in CALLEE),
            tuple(uc.reg_read(r) for r in FREGS), uc.reg_read(UC_ARM_REG_FPSCR),
            bytes(uc.mem_read(BUF, len(bufdata)))), (cnt["i"], cnt["div"])


SIZES = [256, 257, 258, 300, 511, 1024, 4096, 0x100 + 12000, 0x100 + 96000]
NS = [1, 2, 3, 7, 64, 127, 128, 129, 255, 256]


def trials(rng, trials_per_size):
    """yields (size, buffer bytes, list of chained calls' starting line seeds)"""
    def rfloat():
        c = rng.random()
        if c < 0.03:
            return struct.pack("<I", rng.choice([0x7FC00000, 0xFFC00001, 0x7F800000, 0xFF800000, 0x80000000, 0, 1,
                                                 0x807FFFFF, 0x7F7FFFFF]))
        if c < 0.10:
            return struct.pack("<I", rng.getrandbits(32))
        if c < 0.15:
            return struct.pack("<f", rng.uniform(-1e-38, 1e-38))
        return struct.pack("<f", rng.uniform(-1.5, 1.5))
    for size in SIZES:
        data = b"".join(rfloat() for _ in range(min(size, 4096)))
        data = (data * (size // 4096 + 1))[:size * 4]
        cases = []
        for _ in range(trials_per_size):
            n = rng.choice(NS)
            r = rng.choice([0, size - 1, size - 2, size - 3, rng.randrange(size)])
            tgt = rng.randrange(0x100, max(0x101, size - 0x100 + 1)) if size > 0x200 else 0x100
            w = rng.choice([rng.randrange(size), (r + tgt) % size, (r + tgt + rng.randrange(-3 * n, 3 * n + 1)) % size])
            c = rng.random()
            frac = rng.choice([0.0, 0.5, 0.999999940395, 1e-30, 0.25, 0.75]) if c < 0.1 else rng.random()
            moves = [rng.randrange(0x100, max(0x101, size - 0x100 + 1)) if rng.random() < 0.3 else None for _ in range(6)]
            cases.append((n, struct.pack("<IIIfIIB", BUF, w, r, frac, tgt, size, 0).ljust(0x20, b"\0"),
                          rng.choice([0, 1]), moves))
        yield size, data, cases


def compare(a_m, b_m, rng_seed, per_size, fpscr, stop_at_first=False):
    """chained calls on both; returns (calls, differing, instructions a, instructions b, first difference)"""
    calls = diff = 0
    ia, ib = [0, 0], [0, 0]
    first = None
    for size, data, cases in trials(random.Random(rng_seed), per_size):
        for n, lb, which, moves in cases:
            for c in range(6):
                a, x = call(a_m, lb, data, n, which, fpscr)
                b, y = call(b_m, lb, data, n, which, fpscr)
                calls += 1
                ia = [p + q for p, q in zip(ia, x)]
                ib = [p + q for p, q in zip(ib, y)]
                if a != b:
                    diff += 1
                    first = first or (size, n, c, [k for k, p, q in zip(("out", "line", "regs", "fregs", "fpscr", "buf"), a, b) if p != q])
                    if stop_at_first:
                        return calls, diff, ia, ib, first
                    break
                lb = bytearray(a[1])
                ww = struct.unpack_from("<I", lb, 4)[0]
                struct.pack_into("<I", lb, 4, (ww + n) % size)
                if moves[c] is not None:
                    struct.pack_into("<I", lb, 0x10, moves[c])
                lb = bytes(lb)
    return calls, diff, ia, ib, first


stock_m = mk(STOCK[A0 - BASE:A0 - BASE + NB])
new_m = mk(new)
for fz, label in ((0x03000000, "FZ+DN (the unit)"), (0, "FPSCR 0")):
    calls, diff, ia, ib, first = compare(stock_m, new_m, 1 if fz else 2, 50 if fz else 15, fz)
    check(f"{label}: {calls:,} chained calls on random lines give stock's output, line state, registers and FPSCR "
          f"({diff} differing)", diff == 0 and calls >= (2500 if fz else 700), first)
    if fz:
        cost = (ia, ib)

for name, (old, mut) in MUTS.items():
    code = bytearray(new)
    if code.count(old) != 1:
        check(f"mutant caught: {name} (the patched bytes are not the rewrite)", False)
        continue
    i = code.index(old)
    code[i:i + len(old)] = mut
    try:
        _, diff, _, _, _ = compare(stock_m, mk(bytes(code)), 1, 50, 0x03000000, stop_at_first=True)
        how = f"{diff} differing"
    except UcError as x:                         # it reads off the line: a fault where stock runs on
        diff, how = 1, f"it faults: {x}"
    check(f"mutant caught: {name} ({how})", diff > 0)

(si, sd), (ni, nd) = cost
print(f"     over the FZ+DN calls: stock {si:,} instructions with {sd:,} divides, new {ni:,} with {nd:,}")
# The loop's two UDIVs a sample (2 to 12 cycles each on the M7, and they stall the pipeline) become compares and a
# conditional load, and the index runs as a pointer: 19 instructions a sample against stock's 20, so the instruction count
# (what the emulator's ceilings count, test_seqcost.py) drops too.
check(f"cost: no divide left in the gliding loop ({nd:,} executed, the non-gliding path's once a call; stock {sd:,}: two a "
      f"sample) and no more instructions than stock ({ni / si:.3f})", sd > 0 and nd * 20 < sd and ni <= si, cost)
lb = struct.pack("<IIIfIIB", BUF, 3000, 1000, 0.25, 0x400, 4096, 0).ljust(0x20, b"\0")
data = struct.pack("<4096f", *[((k * 37) % 101) / 50.0 - 1.0 for k in range(4096)])
one = [call(m, lb, data, 128, 0, 0x03000000) for m in (stock_m, new_m)]
check(f"a 128-frame gliding call (the unit's block): stock's result, {one[1][1][0]:,} instructions against stock's "
      f"{one[0][1][0]:,}, no divide in the loop", one[0][0] == one[1][0] and one[1][1][0] < one[0][1][0]
      and one[0][1][1] >= 256 and one[1][1][1] <= 2, (one[0][1], one[1][1]))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
