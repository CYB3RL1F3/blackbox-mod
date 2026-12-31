"""The block's output conversion and the amp envelope's smoothing loop, rewritten in place (patches/cpu.py DACENV,
CYBERBOX 2.6):
 1 each kernel, stock's bytes and the patched image's, run side by side under Unicorn on the same inputs, bank 1 only
   (no bank 2 mapped: the path without BBEXTRA.BIN is the same code):
   FUN_0806002c and FUN_0805feb4 (every path: zero 0 / 1 / 2, stride 1-4): lengths 0-300, NaN / Inf / denormals /
   -0.0 / +-1.0 and the 20-bit edges / huge values (saturation both ways), both FPSCR modes; every memory byte, r0,
   the callee-saved registers and FPSCR the same;
   FUN_0806a6c0 (the whole envelope step) on random envelopes: every stage, mono and stereo, levels that snap at
   frame 0, mid-block or never, NaN / Inf / denormal / -0.0 levels and targets, L and R the same buffer, both FPSCR
   modes; every memory byte and EVERY register (r0-r12, sp, lr, s0-s31, flags, FPSCR) the same
 2 the new bytes branch only inside their own stock function; s19, the envelope loop's scratch, is read nowhere else
   in FUN_0806a6c0 (only its vpush / vpop) nor in a function it calls
 3 no caller of the converters (stock's four sites, and usbaud_tap / usbaud_tap1 in the cave) reads a register they
   now leave with another value than stock's
 4 cost a call (fails on the base image: IMG=<base BLACKBOX.bin>)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import *

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


BASE = 0x08040000
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
NEW = open(os.environ.get("IMG", fwrig.IMAGE), "rb").read()   # IMG: another image (the base, to see 4 fail)
RAM, RAMSZ, STK, RET = 0x24000000, 0x80000, 0x24080000, 0x08000100
AC = sys.modules["unicorn.arm_const"]
SREG = [getattr(AC, f"UC_ARM_REG_S{k}") for k in range(32)]
RREG = [UC_ARM_REG_R0 + r for r in range(13)]
SAVED = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
         UC_ARM_REG_R11, UC_ARM_REG_SP] + SREG[16:]
NAMES = [f"r{r}" for r in range(13)] + ["lr", "sp"] + [f"s{k}" for k in range(32)]
ALL = RREG + [UC_ARM_REG_LR, UC_ARM_REG_SP] + SREG
LOOP_BODY, LOOP_DONE, SNAP = 0x0806A85C, 0x0806A87C, 0x0806A88E    # the new envelope loop (coverage)


class Cpu:
    def __init__(self, img):
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x100000)                  # bank 1 only: a reach into bank 2 faults
        uc.mem_write(BASE, img[:0x08100000 - BASE])
        uc.mem_write(RET, b"\xfe\xe7")
        uc.mem_map(RAM, RAMSZ)
        uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
        uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.n, self.hits = 0, []
        uc.hook_add(UC_HOOK_CODE, self._count)

    def _count(self, uc, addr, size, _):
        self.n += 1
        if addr in (LOOP_BODY, LOOP_DONE, SNAP):
            self.hits.append((addr, uc.reg_read(UC_ARM_REG_LR)))

    def call(self, fn, regs, sregs=(), fpscr=0, stack=()):
        uc = self.uc
        for r in range(13):
            uc.reg_write(UC_ARM_REG_R0 + r, 0x5A5A0000 + r)
        for k in range(32):
            uc.reg_write(SREG[k], 0x3F000000 + k)
        for r, v in regs.items():
            uc.reg_write(r, v)
        for r, v in sregs:
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_FPSCR, fpscr)
        uc.reg_write(UC_ARM_REG_APSR, 0)                    # N Z C V Q clear
        uc.reg_write(UC_ARM_REG_SP, STK - 0x100)
        uc.mem_write(STK - 0x100, b"".join(struct.pack("<I", w) for w in stack))
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        self.n, self.hits = 0, []
        try:
            uc.emu_start(fn | 1, RET, count=2_000_000)
            err = None
        except UcError as e:
            err = str(e)
        return err

    def state(self):
        uc = self.uc
        return ([uc.reg_read(r) for r in ALL], uc.reg_read(UC_ARM_REG_FPSCR), uc.reg_read(UC_ARM_REG_CPSR) >> 27)


# the reference: the image under test with the three regions put back to stock's own bytes, so everything around
# them (the 2.5 bus helpers FUN_0806a6c0 calls, for one) is the same on both sides
DACENV_STOCK = [(0x0806002C, 128), (0x0805FF9C, 56), (0x0806A82C, 98)]
REF = bytearray(NEW)
for a, n in DACENV_STOCK:
    REF[a - BASE:a - BASE + n] = STOCK[a - BASE:a - BASE + n]
cpu_s, cpu_n = Cpu(bytes(REF)), Cpu(NEW)
rng = random.Random(26)


def f2u(v):
    return struct.unpack("<I", struct.pack("<f", v))[0]


EDGE = [0x7FC00001, 0xFFC12345, 0x7F800001, 0x7F800000, 0xFF800000, 0x00000001, 0x80000001, 0x007FFFFF, 0x807FFFFF,
        0, 0x80000000] + [f2u(v) for v in (1.0, -1.0, 524287 / 524288, -524287 / 524288, 524288.5 / 524288,
                                            -524288.5 / 524288, 0.5 / 524288, -0.5 / 524288, 1.5 / 524288, -1.5 / 524288,
                                            2.0, -2.0, 4096.0, -4096.0, 1e30, -1e30, 3e38, -3e38, 1e-30, -1e-30)]


def words(n, lo=-1.3, hi=1.3):
    return [rng.choice(EDGE) if rng.random() < 0.15 else f2u(rng.uniform(lo, hi)) for _ in range(n)]


def both(fn, regs, image, sregs=(), fpscr=0, stack=()):
    out = []
    for c in (cpu_s, cpu_n):
        c.uc.mem_write(RAM, image)
        err = c.call(fn, regs, sregs, fpscr, stack)
        out.append((err, bytes(c.uc.mem_read(RAM, len(image))), c.state(), c.n, list(c.hits),
                    c.uc.reg_read(UC_ARM_REG_PC)))
    return out


# 1a: the converters. Clobber sets: the caller-saved registers whose value at return differs from stock's.
A0 = RAM + 0x1000
DIFF = {0x0806002C: set(), 0x0805FEB4: set()}
CNT = {}


def conv_sweep(name, fn, setup, lengths, variants):
    bad = []
    for n in lengths:
        for v in variants:
            for fp in (0, 0x03000000):
                img = struct.pack(f"<{0x6000 // 4}I", *words(0x6000 // 4))
                regs, stack = setup(n, v)
                s, w = both(fn, regs, img, (), fp, stack)
                ok = (s[0] is None and w[0] is None and s[1] == w[1] and s[2][1] == w[2][1]
                      and s[2][0][0] == w[2][0][0] and s[2][2] >> 1 == w[2][2] >> 1
                      and [s[2][0][ALL.index(r)] for r in SAVED] == [w[2][0][ALL.index(r)] for r in SAVED])
                if not ok:
                    bad.append((n, v, fp, s[0], w[0]))
                DIFF[fn] |= {NAMES[i] for i in range(len(ALL)) if s[2][0][i] != w[2][0][i]}
                if n == 128 and fp == 0x03000000:
                    CNT.setdefault((name, v), (s[3], w[3]))
    check(f"1: {name} matches stock: {len(lengths)} lengths x {len(variants)} variants x 2 FPSCR modes, every byte, "
          f"r0, the callee-saved registers, FPSCR, N Z C V", not bad, bad[:6])


LENS = list(range(0, 21)) + list(range(21, 301, 13)) + [127, 128, 129, 256, 300]
# FUN_0806002c (a, b, c, n, dst [sp], stride [sp+4]): stride 4 (the block's, 0x0804cf58), 2, 1 and 3; a / b / c apart
conv_sweep("FUN_0806002c", 0x0806002C,
           lambda n, st: ({UC_ARM_REG_R0: A0, UC_ARM_REG_R1: A0 + 0x500, UC_ARM_REG_R2: A0 + 0xA00, UC_ARM_REG_R3: n},
                          (A0 + 0x1000, st)), LENS, (4, 2, 1, 3))
# FUN_0805feb4 (src, n, dst, zero, stride [sp]): zero 0 with stride 2 / 3 / 4 (the new path; the block's is 4), and stock's other
# paths (stride 1, zero 1 / 2) untouched
conv_sweep("FUN_0805feb4", 0x0805FEB4,
           lambda n, v: ({UC_ARM_REG_R0: A0, UC_ARM_REG_R1: n, UC_ARM_REG_R2: A0 + 0x1000, UC_ARM_REG_R3: v[0]},
                         (v[1],)), LENS, ((0, 2), (0, 3), (0, 4), (0, 1), (1, 2), (2, 2), (1, 1), (2, 1)))
for fn in DIFF:
    print(f"     caller-saved registers {fn:#x} leaves unlike stock: {sorted(DIFF[fn])}")

# 1b: the envelope step, whole function
THR = struct.unpack_from("<f", STOCK, 0x0806A9F8 - BASE)[0]
COEF = struct.unpack_from("<f", STOCK, 0x0806A9FC - BASE)[0]
ENV, SET, MIXP, LB, RB = RAM + 0x100, RAM + 0x400, RAM + 0x500, RAM + 0x1000, RAM + 0x1800
SPEC = [0x7FC00001, 0xFFC00007, 0x7F800000, 0xFF800000, 0x00000001, 0x80000001, 0x007FFFFF, 0, 0x80000000]


def fval(p_spec=0.1, lo=-1.5, hi=1.5):
    return rng.choice(SPEC) if rng.random() < p_spec else f2u(rng.uniform(lo, hi))


def envelope(n):
    img = bytearray(struct.pack(f"<{0x2000 // 4}I", *words(0x2000 // 4, -2, 2)))
    o = ENV - RAM
    stage = rng.choice([0, 0, 3, 3, 5, 6, 9, 1, 2, 4])
    target_kind = rng.random()
    struct.pack_into("<B", img, o + 4, stage)
    struct.pack_into("<I", img, o + 8, SET)
    struct.pack_into("<I", img, o + 0xC, fval())
    cnt = rng.choice([n, n + 1, n + 500, 0x7FFFFFFF]) if stage in (1, 2, 4) else rng.randrange(-5, 1000)
    struct.pack_into("<ii", img, o + 0x10, cnt, rng.choice([0, 0, 1, 37, 1000, cnt]))
    sv = fval(0.15, 0, 1.2)
    struct.pack_into("<I", img, SET - RAM + 0x18, sv)
    tot = struct.unpack_from("<i", img, o + 0x14)[0]
    tgt = (0.0 if stage in (0, 5) else 1.0 if stage == 1 and tot == 0 else
           struct.unpack("<f", struct.pack("<I", sv))[0] if stage in (3, 6, 9) or stage == 2 and tot == 0 else None)
    if tgt is not None and tgt != tgt:
        tgt = None
    struct.pack_into("<I", img, o + 0x34, MIXP if rng.random() < 0.3 else 0)
    struct.pack_into("<II", img, o + 0x38, fval(0.1, 0, 1), 0)
    struct.pack_into("<I", img, MIXP - RAM + 4, fval(0.1, 0, 1))
    # the level: a ramp that snaps at frame k (k past n: never), a far one, or a special value
    k = rng.choice([0, 1, 2, rng.randrange(n + 1) if n else 0, n - 2, n - 2, n - 1, n, n + 50])
    base = tgt if tgt is not None and struct.unpack_from("<I", img, o + 0x34)[0] == 0 else rng.uniform(0, 1.2)
    if target_kind < 0.55:
        d = THR * (1.0 - COEF) ** -max(k, 0) * rng.uniform(1.0, 1.0 / (1.0 - COEF)) * rng.choice([1, -1])
        lvl = f2u(base + d)
    elif target_kind < 0.75:
        lvl = f2u(rng.uniform(-1.5, 1.5))
    else:
        lvl = rng.choice(SPEC + [f2u(base), f2u(base + THR), f2u(base - THR * 0.999)])
    struct.pack_into("<I", img, o + 0x1C, lvl)
    return bytes(img)


bad, cov, tot = [], {"done": 0, "snap1": 0, "snapmid": 0, "snaplast": 0, "same": 0, "mono": 0, "fault": 0}, 0
S19 = NAMES.index("s19")
for t in range(3000):
    n = rng.choice([0, 1, 2, 3, 7, 16, 48, 80, 96, 127, 128, 128, 128])
    img = envelope(n)
    mode = rng.random()
    rb = 0 if mode < 0.12 else (LB if mode < 0.2 else RB)  # mono, L and R the same buffer, or apart
    for fp in (0, 0x03000000):
        s, w = both(0x0806A6C0, {UC_ARM_REG_R0: ENV, UC_ARM_REG_R1: LB, UC_ARM_REG_R2: rb, UC_ARM_REG_R3: n},
                    img, (), fp)
        tot += 1
        if s[0] and s[0] == w[0] and s[5] == w[5]:       # both stopped at the same unmapped read, before the vpop
            cov["fault"] += 1
            s[2][0][S19] = w[2][0][S19]
        if s[0] != w[0] or s[1] != w[1] or s[2] != w[2]:
            diff = [NAMES[i] for i in range(len(ALL)) if s[2][0][i] != w[2][0][i]]
            bad.append((t, n, fp, s[0], w[0], s[1] == w[1], diff, s[2][1:], w[2][1:]))
        h = w[4]
        if any(a == LOOP_DONE for a, _ in h):
            cov["done"] += 1
        if any(a == SNAP and lr == 1 for a, lr in h):
            cov["snap1"] += 1
        if any(a == SNAP and 1 < lr < n - 1 for a, lr in h):
            cov["snapmid"] += 1
        if any(a == SNAP and lr == n - 1 > 1 for a, lr in h):
            cov["snaplast"] += 1
        if h and rb == LB:
            cov["same"] += 1
        if rb == 0:
            cov["mono"] += 1
check(f"1: FUN_0806a6c0 matches stock on {tot} random envelope steps: every memory byte and every register "
      f"(r0-r12, sp, lr, s0-s31, flags, FPSCR)", not bad, bad[:3])
print(f"     coverage of the new loop: {cov}")
# (a snap at frame 0 cannot happen: the loop is entered only when stock's own test of the same difference failed)
check("... the new loop ran to the end, snapped at frame 1, mid-block and at the last frame, and ran with L = R, "
      "each 30+ times; under 10 % of the steps stopped at a read outside the rig", min(cov["done"], cov["snap1"],
      cov["snapmid"], cov["snaplast"], cov["same"]) >= 30 and cov["fault"] < tot // 10, cov)

# 2: branches and s19
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
md.detail = True
PATCHED = [(0x0806002C, 128, 0x0806002C, 0x080600CC), (0x0805FF9C, 56, 0x0805FEB4, 0x08060028),
           (0x0806A82C, 98, 0x0806A6C0, 0x0806AA80)]


def code(img, a, n):
    return img[a - BASE:a - BASE + n]


out = []
for a, n, f0, f1 in PATCHED:
    for i in md.disasm(code(NEW, a, n), a):
        if i.mnemonic.startswith(("b", "cb")) and i.op_str.startswith("#"):
            t = int(i.op_str[1:], 16)
            if not f0 <= t < f1:
                out.append((hex(i.address), hex(t)))
check("2: the new bytes branch only inside their own stock function (no cave, no bank 2)", not out, out)


def s19_uses(img, a0, a1):
    use = []
    a = a0
    while a < a1:
        got = False
        for i in md.disasm(code(img, a, a1 - a), a):
            got = True
            a = i.address + i.size
            ops = i.op_str.replace("{", " ").replace("}", " ").replace(",", " ").split()
            if ("s19" in ops or "d9" in ops) and i.mnemonic not in ("vpush", "vpop"):
                use.append((hex(i.address), i.mnemonic, i.op_str))
        if not got:
            a += 2
    return use


env_fn = [u for u in s19_uses(NEW, 0x0806A6C0, 0x0806A9F8) + s19_uses(NEW, 0x0806AA04, 0x0806AA80)
          if not 0x0806A82C <= int(u[0], 16) < 0x0806A88E]
callees = sorted({int(i.op_str[1:], 16) for a0, a1 in ((0x0806A6C0, 0x0806A9F8), (0x0806AA04, 0x0806AA80))
                  for i in md.disasm(code(NEW, a0, a1 - a0), a0) if i.mnemonic == "bl"})
cal = []
for c in callees:
    end = c
    for i in md.disasm(code(NEW, c, 0x400), c):
        end = i.address + i.size
        if i.mnemonic in ("pop", "pop.w") and "pc" in i.op_str or (i.mnemonic == "bx" and i.op_str == "lr"):
            break
    cal += s19_uses(NEW, c, end)
check(f"2: s19 is read nowhere in FUN_0806a6c0 outside the new loop but by its vpush / vpop, nor in its "
      f"{len(callees)} callees ({', '.join(hex(c) for c in callees)})", not env_fn and not cal and callees, (env_fn, cal))



def mrs_psr(img, base):
    hit, a = [], 0
    while a < len(img) - 2:
        ins = list(md.disasm(img[a:a + 4], base + a, 1))
        if not ins:
            a += 2
            continue
        i = ins[0]
        if i.mnemonic == "mrs" and "psr" in i.op_str and "ipsr" not in i.op_str:
            hit.append((hex(i.address), i.op_str))
        a += i.size
    return hit


B2 = open("out/bank2.bin", "rb").read() if os.path.exists("out/bank2.bin") else b""
q = mrs_psr(NEW, BASE) + mrs_psr(B2, 0x08100000)
check("2: the Q flag, which the new ssat sets on saturation (as stock's own 10 ssat do), is read nowhere: no mrs of "
      "APSR / xPSR in the image or bank 2 (only IPSR)", not q and len(B2) > 0, q[:5])

# 3: the converters' callers
sys.path.insert(0, "patches")
from thumb import symbols
sym = symbols("out/cave.elf")


def reads_after(img, at, regs, stop_bl_args=True):
    """linear walk from the instruction after a call: a read of regs before a write, up to a return or branch"""
    written = set()
    for n, i in enumerate(md.disasm(code(img, at, 120), at)):
        rr, ww = i.regs_access()
        names = {i.reg_name(x) for x in rr}
        if i.mnemonic in ("bl", "blx") and stop_bl_args:
            names |= {"r0", "r1", "r2", "r3"}                 # its arguments (no callee here takes a float)
        for d, pair in (("d7", ("s14", "s15")), ("d6", ("s12", "s13")), ("d5", ("s10", "s11")), ("r12", ("ip",))):
            if d in names:
                names |= set(pair)
        if names & (regs - written):
            return hex(i.address), i.mnemonic, i.op_str
        written |= {i.reg_name(x) for x in ww}
        if i.mnemonic.startswith(("b", "cb", "pop")) or "pc" in i.op_str or n > 30:
            return None
    return None


# each converter's own set (plus s14 / s15 whatever the run saw); the next calls (ring_put, FUN_080452e4) take no float
sites = []
for fn, stock_sites, name in ((0x0806002C, (0x0804CF62, 0x0804CF7C), "usbaud_tap"),
                              (0x0805FEB4, (0x0804CF8E, 0x0804CFA0), "usbaud_tap1")):
    clob = DIFF[fn] - {"lr"} | {"s14", "s15"}
    sites += [(fn, STOCK, a + 4, clob) for a in stock_sites]
    a0 = sym[name] & ~1
    for i in md.disasm(code(NEW, a0, 0x80), a0):
        if i.mnemonic == "blx" or (i.mnemonic == "bl" and int(i.op_str[1:], 16) == fn):      # (through a register, or straight to it)
            sites.append((fn, NEW, i.address + i.size, clob))
            break
hit = [(hex(fn), hex(at), reads_after(img, at, clob)) for fn, img, at, clob in sites if reads_after(img, at, clob)]
check(f"3: none of the converters' {len(sites)} callers (stock's 4 sites, usbaud_tap / usbaud_tap1) reads a register "
      f"the converter now leaves unlike stock (0x0806002c: {sorted(DIFF[0x0806002C] - {'lr'} | {'s14', 's15'})}, "
      f"0x0805feb4: {sorted(DIFF[0x0805FEB4] - {'lr'} | {'s14', 's15'})})", not hit and len(sites) == 6,
      (hit, len(sites)))

# 4: cost
for k, (a, b) in sorted(CNT.items(), key=str):
    print(f"     {k[0]} {k[1]}, n = 128: {a:,} -> {b:,} instructions a call")


def env_cost(img_fp=0x03000000):
    """a 128-frame stereo ramp that never snaps (stage 0, target 1.0, level 0.5)"""
    img = bytearray(0x2000)
    o = ENV - RAM
    struct.pack_into("<B", img, o + 4, 0)
    struct.pack_into("<I", img, o + 0x1C, f2u(0.5))
    for k in range(128):
        struct.pack_into("<ff", img, LB - RAM + 4 * k, 0.25, -0.25)
        struct.pack_into("<f", img, RB - RAM + 4 * k, 0.125)
    s, w = both(0x0806A6C0, {UC_ARM_REG_R0: ENV, UC_ARM_REG_R1: LB, UC_ARM_REG_R2: RB, UC_ARM_REG_R3: 128},
                bytes(img), (), img_fp)
    return s[3], w[3], s[1] == w[1] and s[2] == w[2]


es, en, eok = env_cost()
print(f"     FUN_0806a6c0 stereo ramp, 128 frames: {es:,} -> {en:,} instructions a call")
c2 = CNT[("FUN_0806002c", 4)]
c1 = CNT[("FUN_0805feb4", (0, 4))]
check(f"4: FUN_0806002c, n = 128, stride 4 (the block's): under 3,600 instructions a call (stock {c2[0]:,})",
      c2[1] < 3600, c2)
check(f"... FUN_0805feb4, n = 128, zero 0, stride 4: under 1,800 (stock {c1[0]:,})", c1[1] < 1800, c1)
check(f"... FUN_0806a6c0, 128-frame stereo ramp: under 2,100 and the same output (stock {es:,})", en < 2100 and eok,
      (en, eok))
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
