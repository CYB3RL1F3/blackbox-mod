"""Granular resampler and Keyframe playhead, CPU only (CYBERBOX 2.6, 2.8: gran_b2.c, stretch_dsp.c kf_render), on
the patched image. No sample changes.

 A gran_grain_b2 (bank 2, the grain renderer; 2.8, until 2.7 its resampler alone, gran_rs_b2): the two channels' kernels
   interleaved, the kernel's coefficients computed once per source index (a pitched-down grain reuses them while the index
   stays), an overlap check that hands any grain whose resampled outputs overlap the samples it reads to stock's own two
   calls, and the mix without a division a frame. Held against stock's code in the same emulator (stock's call bytes
   written back) and against the image without bank 2, on random input (rates -24..+24 semitones, mostly pitched down,
   NaN / denormal samples) and on overlapping buffers (tools/diff_gran.py's rig: the whole renderer, from the voice's
   call); then the cost of its stages, between the same two calls of stock's getters on both sides: instructions, and the
   cycles of a static in-order dual-issue Cortex-M7 scoreboard over the instructions it ran (FP latencies 3 / fma 4,
   loads 2; the scratch model the 2.6 research used, reduced to this loop).
 B kf_render (bank 2, Clip Stretch model Keyframe): the playhead held in registers between keyframe windows. Every
   read of the Keyframe runs below (stereo and mono, five rates, splices included) is pinned to the base image's
   output bytes (2.6 before the change), and its cost per frame must stay under a ceiling the base exceeds; without bank
   2 a Keyframe pad reads stock's own way.
NOT checked here: the real unit's cycles (the scoreboard is a model; the instruction counts and outputs are exact)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import math
import os
import random
import struct
import time

sys.path.insert(0, "tools")
import diff_gran as D
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_REG
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R11, UC_ARM_REG_S0, UC_ARM_REG_SP

fails = 0
T0 = time.time()


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


# ---------------------------------------------------------------- the scoreboard (static, in-order, dual issue)
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
MD.detail = True


def _keys(ids):
    out = []
    for r in ids:
        n = MD.reg_name(r)
        if n in ("pc", "itstate", "fpexc"):
            continue
        if n.startswith("fpscr"):
            out.append("fpscr")
        elif n in ("cpsr", "apsr", "apsr_nzcv"):
            out.append("cpsr")
        elif n[0] == "d" and n[1:].isdigit() and int(n[1:]) < 16:
            out += [f"s{2 * int(n[1:])}", f"s{2 * int(n[1:]) + 1}"]
        else:
            out.append(n)
    return out


def _cls(ins):
    """-> (pipe, occupancy, latency, solo, branch kind)"""
    n, base = ins.insn_name(), ins.mnemonic.split(".")[0]
    if n in ("b", "bl", "blx", "bx", "cbz", "cbnz", "tbb", "tbh"):
        return "br", 1, 1, False, ("cond" if n in ("cbz", "cbnz") or (n == "b" and base != "b") else "jmp")
    if n in ("pop", "push", "ldm", "ldmia") or n.startswith("stm"):
        occ = max(1, (len(ins.operands) - (0 if n in ("pop", "push") else 1) + 1) // 2)
        return "ls", occ, occ + 1, True, ("ret" if n in ("pop", "ldm", "ldmia") and "pc" in ins.op_str else None)
    if base in ("vpush", "vpop") or base.startswith("vldm") or base.startswith("vstm"):
        regs = [op.reg for op in ins.operands if op.type == ARM_OP_REG][(0 if base in ("vpush", "vpop") else 1):]
        nd = sum(2 if ins.reg_name(r)[0] == "d" else 1 for r in regs)
        return "ls", max(1, (nd + 1) // 2), max(1, (nd + 1) // 2) + 1, True, None
    if n.startswith("ldr") or n == "vldr":
        return "ls", 1, 2, False, ("ret" if ins.op_str.startswith("pc,") else None)
    if n.startswith("str") or n == "vstr":
        return "ls", 1, 2, False, None
    if n == "fmstat" or base == "vmrs":
        return "fp", 1, 1, False, None
    if base == "vmov":
        first = ins.op_str.split(",")[0].strip()
        return "fp", 1, (2 if first[0] == "r" or first in ("ip", "lr", "sb", "sl", "fp") else 1), False, None
    if base.startswith("v"):
        if base in ("vcmp", "vcmpe"):
            return "fp", 1, 2, False, None
        if base in ("vfma", "vfms", "vfnma", "vfnms"):
            return "fp", 1, 4, False, None
        return "fp", 1, 3, False, None                 # vadd vsub vmul vcvt ...
    return "alu", 1, 1, False, None


DEC = {}


def decoded(uc, a):
    d = DEC.get(a)
    if d is None:
        ins = next(MD.disasm(bytes(uc.mem_read(a, 4)), a))
        r, w = ins.regs_access()
        rk, wk = _keys(r), _keys(w)
        base = ins.mnemonic.split(".")[0]
        lst = [op.reg for op in ins.operands if op.type == ARM_OP_REG]
        if base.startswith("vstm") or base == "vpush":
            rk += _keys(lst[1:] if base.startswith("vstm") else lst)
        if base.startswith("vldm") or base == "vpop":
            wk += _keys(lst[1:] if base.startswith("vldm") else lst)
        if "fpscr" in rk and ins.insn_name() not in ("fmstat", "vmrs"):
            rk = [x for x in rk if x != "fpscr"]
        if "fpscr" in wk and not ins.insn_name().startswith("vcmp"):
            wk = [x for x in wk if x != "fpscr"]
        d = DEC[a] = (_cls(ins), rk, wk, ins.size)
    return d


def model_cycles(uc, trace):
    """the instructions in the order they ran: in-order dual issue (two per cycle, one per non-ALU pipe, loads / stores
    of several registers alone), results ready after their latency, +1 a taken branch, +0.64 a conditional one."""
    ready, cyc, slots, pipes, closed, extra = {}, 0, 0, [], False, 0.0
    for j, a in enumerate(trace):
        (pipe, occ, lat, solo, bk), rk, wk, size = decoded(uc, a)
        e = max((ready.get(k, 0) for k in rk), default=0)
        t = max(cyc, e)
        if t == cyc and slots and (closed or solo or slots >= 2 or (pipe != "alu" and pipe in pipes)):
            t = cyc + 1
        if t > cyc:
            cyc, slots, pipes, closed = t, 0, [], False
        slots += 1
        pipes.append(pipe)
        closed = closed or solo
        for k in wk:
            ready[k] = cyc + lat
        if occ > 1:
            cyc += occ - 1
            closed = True
        if pipe == "br" or bk == "ret":
            taken = j + 1 < len(trace) and trace[j + 1] != a + size
            extra += (1.0 if taken else 0.0) + (0.64 if bk == "cond" else 0.0) + (3.0 if bk == "ret" else 0.0)
    return cyc + 1 + extra


# ---------------------------------------------------------------- A: gran_grain_b2
img = open(fwrig.IMAGE, "rb").read()
at = lambda a, n: img[a - 0x08040000:a - 0x08040000 + n]
rig = D.Rig(fwrig.IMAGE)
sym = rig.sym
HAVE = "gran_grain_b2" in sym and "gran_grain" in sym
check("A: the patched image calls gran_grain at 0x08058086, its bank 2 half gran_grain_b2 in bank 2; stock's two resampler "
      "calls (bl 0x080603ec @0x08057f78, @0x08057f92) untouched",
      HAVE and at(D.CALL, 4) != D.STOCK_CALL and 0x08100000 <= sym.get("gran_grain_b2", 0) < 0x081C0000
      and at(0x08057F78, 4) == bytes.fromhex("08f038fa") and at(0x08057F92, 4) == bytes.fromhex("08f02bfa"))
WORDS = 0x1F00


def grain(n, lim, rate, ph, srcl, srcr, lay=(0, 0x8000, 0x10000, 0x14000)):
    """one grain of n frames whose resampler reads at most lim samples (its calls' limit). lay: byte offsets of the left
    source, right source, left output, right output (they may overlap)"""
    image = bytearray(b"\xC3" * D.SIZE)
    b = D.BUF - D.MEM
    for o, src in zip(lay, (srcl, srcr)):
        image[b + o:b + o + len(src)] = src[:D.SIZE - b - o]
    return D.case(bytes(image[:D.SIZE]), n=n, room=lim, rate=rate, phase=ph if isinstance(ph, float) else struct.unpack("<I", ph)[0],
                  at=[o // 4 for o in lay] + [None, None], what="granclip")


def same(c, modes=("new", "off")):
    a = rig.run(c, "stock")
    return a[0] is True and all(rig.run(c, m) == a for m in modes)


def stage(c, m, name):
    """-> (got to its end, instructions, the addresses that ran) of one stage: 'resample', from stock's getter of the
    resampler's buffers to that of the output's, or 'mix', from there to the end"""
    ok = rig.run(c, m)[0]
    tr = []
    for st, a, sz in rig.trace:
        e_ = a + sz
        while st == name and a < e_:
            tr.append(a)
            a += decoded(rig.uc, a)[3]
    assert len(tr) == rig.count.get(name, 0)
    return ok is True, len(tr), tr


R = random.Random(2612)


def rnd_src(k, words=WORDS):
    if k % 9 == 8:                             # raw bit patterns: NaNs, infinities, denormals
        return bytes(R.randrange(256) for _ in range(4 * words))
    return struct.pack(f"<{words}f", *(R.gauss(0, 0.5) for _ in range(words)))


cases = []
for k in range(420):
    if k % 4 == 0:
        st = R.uniform(0, 24)                  # pitched up
    elif k % 4 == 3:
        st = R.choice((-24, -19, -12, -7, -0.01, 0.01, 12, 24))
    else:
        st = R.uniform(-24, 0)                 # pitched down: the coefficients reused
    rate = 2 ** (st / 12)
    n = R.choice((0, 1, 2, 3, 5, 64, 127, 128, 255, 256)) if k % 3 == 0 else R.randrange(1, 257)
    need = int(n * rate) + 8
    lim = R.choice((need, max(0, need // 2), R.randrange(0, need + 1), 3, 4, 5, -1))
    ph = R.random() if k % 13 else R.choice((0.0, 0.99999994, struct.pack("<I", 0x7FC00000), 1.5))
    cases.append((n, lim, rate, ph, rnd_src(k), rnd_src(k + 1)))
bad, cost = [], [0, 0, 0]
rig.meter(True)
for i, c in enumerate(cases):
    g = grain(*c)
    r = [(rig.run(g, m), rig.count.get("resample", 0)) for m in ("stock", "new", "off")]
    if not (r[0][0][0] is True and r[0][0] == r[1][0] == r[2][0]):
        bad.append((i, c[:3], [x[0][0] for x in r]))
    cost = [k + x[1] for k, x in zip(cost, r)]
rig.meter(False)
check(f"A1: {len(cases)} random grains (-24..+24 semitones, three in four pitched down; n 0..256; limits cut short, -1; "
      "NaN / denormal samples and phases): the resampled channels, the outputs, the grain with its index and phase, the "
      "callee-saved registers and all memory around them bit for bit stock's, with bank 2 and without", not bad, bad[:4])
print(f"  (instructions of the resampler's stage: stock {cost[0]:,}, with bank 2 {cost[1]:,}, without {cost[2]:,})")

# outputs overlapping the samples read: stock's own two calls (the left call ends before the right one starts)
OVL = [("left output on the right source", (0, 0x8000, 0x8000 + 0x40, 0x14000)),
       ("right output on the left source", (0x40, 0x8000, 0x10000, 0)),
       ("left output on the left source", (0x100, 0x8000, 0x0, 0x14000)),
       ("right output on the right source", (0, 0x8000, 0x10000, 0x8000 + 0x10)),
       ("left output ending on the right source's first sample", (0, 0x8000, 0x8000 - 0x200 + 4, 0x14000)),
       ("both outputs on one source", (0, 0x10000, 0x10000 + 0x100, 0x10000 + 0x300))]
bad = []
for name, lay in OVL:
    for k in range(6):
        rate = (0.5, 0.7071, 0.9, 1.0001, 1.5, 2.0)[k]
        n = 128
        c = (n, int(n * rate) + 8, rate, R.random(), rnd_src(k), rnd_src(k + 1))
        if not same(grain(*c, lay)):
            bad.append((name, rate))
check(f"A2: outputs overlapping the samples read ({len(OVL)} layouts x 6 rates): everything bit for bit stock's two "
      "calls", not bad, bad[:4])
# a channel's output two samples into its own source, pitched down: stock reads the sample its previous frame wrote,
# so the one-pass loop's reused coefficients would differ; the overlap check's same-channel tests send these to stock
R2 = random.Random(2613)
src2 = lambda: struct.pack(f"<{WORDS}f", *(R2.gauss(0, 0.5) for _ in range(WORDS)))
SAME = [("left output 2 samples into the left source", (0, 0x8000, 0x8, 0x14000)),
        ("right output 2 samples into the right source", (0, 0x8000, 0x10000, 0x8000 + 0x8))]
bad = []
for name, lay in SAME:
    for rate in (0.5, 0.7071):
        for k in range(3):
            c = (128, int(128 * rate) + 8, rate, (0.1, 0.6, R2.random())[k], src2(), src2())
            if not same(grain(*c, lay)):
                bad.append((name, rate, k))
check(f"A2b: a channel's output 2 samples into its own source ({len(SAME)} layouts x rates 0.5, 0.7071 x 3 phases): "
      "everything bit for bit stock's two calls, with bank 2 and without", not bad, bad[:4])
# A2c: overlaps only the four ends' exact values catch (an RNG of its own: R's draws for A3 on stay as they were).
# Sources at 0x1000 / 0x9000, n 128, limit 128 x rate + 8: each source's read range is 4 (limit + 4) bytes.
#  - each output starting in the upper half of a source's read range, for all four output/source pairs (a source end
#    computed short, as half its range, would miss these): pitched up, the other channel's reads reach what the output
#    wrote before stock's first call would have finished;
#  - the right output overlapping a source only past the left output's end (the left output below both sources): across
#    a source's start (pitched down: the reads fall behind the writes) and inside its upper half (pitched up), so a right
#    output end taken from anything but the right output misses them.
R7 = random.Random(2615)
src7 = lambda: struct.pack(f"<{WORDS}f", *(R7.gauss(0, 0.5) for _ in range(WORDS)))
SL7, SR7 = 0x1000, 0x9000
upper = lambda src, rate: src + (4 * (int(128 * rate) + 8 + 4) * 5 // 8 & ~3)   # 5/8 of the way into the read range
A2C = [("left output in the upper half of the left source's read range", lambda r: (SL7, SR7, upper(SL7, r), 0x14000)),
       ("right output in the upper half of the left source's read range", lambda r: (SL7, SR7, 0x14000, upper(SL7, r))),
       ("left output in the upper half of the right source's read range", lambda r: (SL7, SR7, upper(SR7, r), 0x14000)),
       ("right output in the upper half of the right source's read range", lambda r: (SL7, SR7, 0x14000, upper(SR7, r))),
       ("right output across the left source's start, the left output below it", lambda r: (SL7, SR7, 0, SL7 - 32)),
       ("right output across the right source's start, the left output below it", lambda r: (SL7, SR7, 0, SR7 - 32)),
       ("right output in the upper half of the left source's, the left output below it",
        lambda r: (SL7, SR7, 0, upper(SL7, r))),
       ("right output in the upper half of the right source's, the left output below it",
        lambda r: (SL7, SR7, 0, upper(SR7, r)))]
bad = []
for name, lay in A2C:
    for rate in (0.5, 0.7071, 1.5, 2.0, 4.0):
        c = (128, int(128 * rate) + 8, rate, R7.random(), src7(), src7())
        if not same(grain(*c, lay(rate))):
            bad.append((name, rate))
check(f"A2c: outputs in the upper half of a source's read range (4 output/source pairs), the right output on a source "
      f"only past the left output's end (4 layouts) x 5 rates 0.5..4: everything bit for bit stock's two calls, with "
      f"bank 2 and without", not bad, bad[:4])
# just apart: the one-pass loop runs (fewer instructions than stock's two calls) and still matches
lay = (0, 0x8000, 0x8000 + 4 * (136 + 4), 0x14000)
c = (128, 136, 1.0001, 0.25, rnd_src(1), rnd_src(2))
rig.meter(True)
c = grain(*c, lay)
a, b = stage(c, "stock", "resample"), stage(c, "new", "resample")
check("A3: the left output starting just past the samples the right kernel may read: bit for bit stock's, through the "
      f"one-pass loop ({b[1]:,} instructions, stock {a[1]:,})", same(c) and b[1] < 0.8 * a[1], (a[1], b[1]))

# cost: instructions and the scoreboard's cycles per frame, one 128-frame grain per rate
per, mix = {}, {}
for rate in (0.5, 0.7071, 1.5):
    c = grain(128, int(128 * rate) + 8, rate, 0.375, rnd_src(3), rnd_src(4))
    ok, ins, tr = stage(c, "new", "resample")
    per[rate] = (ins / 128, model_cycles(rig.uc, tr) / 128, len(tr) / 128)
    for m in ("stock", "new"):
        ok, ins, tr = stage(c, m, "mix")
        mix[(rate, m)] = (ins / 128, model_cycles(rig.uc, tr) / 128)
    print(f"  (rate {rate}: {per[rate][2]:.1f} instructions / frame in the resampler's stage, {per[rate][1]:.1f} model cycles / "
          f"frame; in the mix {mix[(rate, 'new')][0]:.1f} / {mix[(rate, 'new')][1]:.1f})")
# the base (2.6 before the change, same calls): rate 0.5 46.1 instructions 76.8 model cycles a frame; 0.7071 47.8 / 78.6;
# 1.5 50.1 / 81.1. 2.7 (gran_rs_b2 alone): 35.3 / 38.5, 41.5 / 44.2, 50.3 / 52.3. This build, the whole stage (its overlap
# check and what stock does around the two calls included): 36.7 / 31.8, 41.3 / 35.1, 47.7 / 39.6
check(f"A4: model cycles / frame: rate 1.5 (every frame a new index: the interleave alone) {per[1.5][1]:.1f} <= 60 (base "
      f"81.1); rate 0.7071 {per[0.7071][1]:.1f} <= 50 (base 78.6); rate 0.5 {per[0.5][1]:.1f} <= 44 (base 76.8)",
      per[1.5][1] <= 60 and per[0.7071][1] <= 50 and per[0.5][1] <= 44, per)
check(f"A4b: ... and under 2.7's: {per[1.5][1]:.1f} <= 44 (52.3), {per[0.7071][1]:.1f} <= 39 (44.2), {per[0.5][1]:.1f} <= 35 (38.5)",
      per[1.5][1] <= 44 and per[0.7071][1] <= 39 and per[0.5][1] <= 35, per)
check(f"A5: instructions / frame: rate 0.5 {per[0.5][2]:.1f} <= 38 (base 46.1); rate 1.5 {per[1.5][2]:.1f} <= 51 "
      "(base 50.1)", per[0.5][2] <= 38 and per[1.5][2] <= 51, per)
# the mix: stock divides once a frame (26.3 model cycles a frame, the division counted as one cycle here); 2.8 9.7
check(f"A5b: the mix, model cycles / frame: {mix[(1.5, 'new')][1]:.1f} <= 11 (stock {mix[(1.5, 'stock')][1]:.1f}), in no more "
      "instructions than stock's", all(mix[(r, "new")][1] <= 11 and mix[(r, "new")][0] <= mix[(r, "stock")][0] for r in per), mix)
# no rate costs more than the base (2.6 before tonight's items, snap2215: the one-pass loop without the coefficient
# cache or the overlap check), full 128-frame calls, phase 0.375: instructions / frame in gran_rs_b2 then, in the whole
# stage now (rate 1.0 has none: stock reads the sample as it is)
BASE6 = {0.25: 44.133, 0.5: 46.133, 0.7071: 47.758, 0.9: 49.320, 1.0: 50.133, 1.0001: 50.133, 1.5: 50.133, 2.0: 50.133,
         2.9966: 50.133, 4.0: 50.133}
R6 = random.Random(2614)
src6 = lambda: struct.pack(f"<{WORDS}f", *(R6.gauss(0, 0.5) for _ in range(WORDS)))
got6 = {}
for rate in BASE6:
    ok, ins, _ = stage(grain(128, int(128 * rate) + 8, rate, 0.375, src6(), src6()), "new", "resample")
    got6[rate] = round(ins / 128, 3) if ok else 1e9
check("A6: instructions / frame, full 128-frame calls, -24..+24 semitones: no rate above the base's ("
      + ", ".join(f"{r} {got6[r]:.2f}/{BASE6[r]:.2f}" for r in BASE6) + ")",
      all(got6[r] <= BASE6[r] for r in BASE6), got6)
del rig

# ---------------------------------------------------------------- B: Keyframe (emu.py rig, as test_stretch.py)
from emu import STACK, Emu

IMAGE = fwrig.IMAGE
PAD, SRC, SCR, OUT, SCRD, SCRR, OUTD, OUTR, ARR, VARS = (0x24060000, 0x24061000, 0x24062000, 0x24062100, 0x24064000,
                                                         0x24066000, 0x24068000, 0x2406A000, 0x24073000, 0x24062200)
APP_PADS = 0x24020088 + 0x1840
VOICE = PAD + 0x260 + 0x410
MASTER, AREA = 0xC0000000, 0xC0100000
PMEM, PCHECK = 0x38800F70, 0x38800F74
SEG = PAD + 0x30
N = 256
LEN = 96000
SPS, SLOT = 6000.0, 5454.5454
left, right = [], []
for i in range(LEN):
    k = i % 6000
    hit = math.exp(-k / 600.0) * math.sin(2 * math.pi * 180 * k / 48000)
    left.append(0.4 * hit + 0.2 * math.sin(2 * math.pi * 330 * i / 48000))
    right.append(0.4 * hit + 0.2 * math.sin(2 * math.pi * 440 * i / 48000) + 0.05 * math.sin(i * 0.37))
LB, RB = struct.pack(f"<{LEN}f", *left), struct.pack(f"<{LEN}f", *right)


def span(buf, pos, n):
    out = bytearray(4 * n)
    lo, hi = max(pos, 0), min(pos + n, LEN)
    if hi > lo:
        out[4 * (lo - pos):4 * (hi - pos)] = buf[4 * lo:4 * hi]
    return bytes(out)


e = Emu(IMAGE, "out/cave.elf")
STEREO = [1]


def fetch():
    dst, n, pos = e.arg(1), e.arg(2), e.arg(3)
    e.uc.mem_write(dst, span(LB, pos, n))


def fetch2():
    l, r, n, pos = e.arg(1), e.arg(2), e.arg(3), e.r32(e.uc.reg_read(UC_ARM_REG_SP))
    e.uc.mem_write(l, span(LB, pos, n))
    e.uc.mem_write(r, span(RB, pos, n))


e.stub(0x08063634, fetch)
e.stub(0x08063608, fetch2)
e.stub(0x080636F0, value=LEN)
e.stub(0x08063790, fn=lambda: e.uc.reg_write(UC_ARM_REG_R0, STEREO[0]))
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x200000)
e.w32(PAD + 0x24, SRC)
e.w32(PAD + 0x18, 1 << 8 | 2)
e.uc.mem_write(MASTER, b"\xa5" * 0x94910)
e.uc.mem_write(AREA, b"\xa5" * 0x80000)
e.w32(PMEM, MASTER)
e.w32(PCHECK, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x94900, AREA)
e.meter_up()


def setting(model):
    store = APP_PADS + 1 * 0xF0 + 2 * 0x30
    e.uc.mem_write(ARR, struct.pack("<HHI", 0x14C, 0, model))
    e.w32(store + 4, ARR)
    e.uc.mem_write(store + 10, struct.pack("<H", 1))
    for _ in range(16):
        e.call("stretch_tick")


def pad(sync=1, divs=16, step=240, slicer=0, sps=SPS, slot=SLOT):
    e.uc.mem_write(PAD + 0x1F5, bytes([sync]))
    e.uc.mem_write(PAD + 0x1FC, struct.pack("<f", sps))
    e.uc.mem_write(PAD + 0x204, struct.pack("<f", slot))
    e.w32(PAD + 0x210, divs)
    e.w32(PAD + 0x220, step)
    e.uc.mem_write(PAD + 0x254, bytes([slicer]))


def segment(i, pos, slice_, end=0, active=1):
    sg = SEG + i * 0x70
    e.uc.mem_write(sg, bytes([active, 0]))
    e.uc.mem_write(sg + 8, struct.pack("<qq", pos, end))
    e.w32(sg + 0x34, slice_)


def read(pos, frac, rate, n=N):
    for buf, d, r in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
        e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, r, 0, 1))
    e.uc.mem_write(OUTD, bytes(4 * n))
    e.uc.mem_write(OUTR, bytes(4 * n))
    e.uc.mem_write(VARS, struct.pack("<ifI", -1, frac, 0))
    e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", rate))[0])
    for k, v in enumerate((n, VARS, VARS + 4, SCR, OUT, VARS + 8)):
        e.w32(STACK + 4 * k, v)
    e.uc.reg_write(UC_ARM_REG_R11, VOICE)
    e.call("clip_read_b", PAD, 0, pos, 0, count=50_000_000)
    ok = e.uc.reg_read(UC_ARM_REG_R0)
    used, nfrac, res = struct.unpack("<ifI", e.uc.mem_read(VARS, 12))
    dl, dr = (OUTD, OUTR) if res == OUT else (SCRD, SCRR)
    return ok, used, nfrac, bytes(e.uc.mem_read(dl, 4 * n)) + bytes(e.uc.mem_read(dr, 4 * n)) + struct.pack("<iif", ok, used, nfrac)


cnt, counting = [0], [False]
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: cnt.__setitem__(0, cnt[0] + 1) if counting[0] else None)


def play(slice_, rate, blocks, seg=0):
    pos, frac = int(slice_ * SPS + 0.5), 0.0
    segment(seg, pos, slice_)
    out, cost = [], []
    for _ in range(blocks):
        counting[0], cnt[0] = True, 0
        ok, used, frac, data = read(pos, frac, rate)
        counting[0] = False
        cost.append(cnt[0])
        out.append(data)
        pos += used
        e.uc.mem_write(SEG + seg * 0x70 + 8, struct.pack("<q", pos))
    return out, cost


# the base image's digest of every read below (2.6 before the change, same rig)
BASE_KF = "ba977e3dfcec1ce8"
pad()
setting(2)
reads, costs = [], {}
for stereo in (1, 0):
    STEREO[0] = stereo
    for sl, rate in ((3, 1.0), (4, 0.9187), (5, 1.26), (6, 0.5), (7, 1.9)):
        out, cost = play(sl, rate, 22)
        reads += out
        costs[(stereo, rate)] = cost
dg = hashlib.sha256(b"".join(reads)).hexdigest()[:16]
live = max(abs(v) for v in struct.unpack(f"<{N}f", reads[5][:4 * N])) > 0.05
check(f"B1: Keyframe, stereo and mono, rates 1.0 / 0.9187 / 1.26 / 0.5 / 1.9 (+10 % tempo: splices), {len(reads)} reads: "
      f"every output byte, used and frac the base image's (digest {dg})", dg == BASE_KF and live, (dg, live))
st = costs[(1, 1.0)]
avg, peak = sum(st) / len(st) / N, max(st) / N
mono = costs[(0, 1.0)]
mavg = sum(mono) / len(mono) / N
allavg = sum(sum(c) for c in costs.values()) / sum(len(c) for c in costs.values()) / N
print(f"  (Keyframe instructions / frame: stereo rate 1.0 mean {avg:.1f}, peak block {peak:.1f}; mono rate 1.0 mean "
      f"{mavg:.1f}; all reads {allavg:.1f})")
# the base: stereo 1.0 mean 148.6, peak block 377.2; mono 1.0 mean 85.6; all reads 126.3 (this build: 128.5, 357.0, 72.5,
# 109.6)
check(f"B2: Keyframe cost, stereo rate 1.0: mean {avg:.1f} <= 136 / frame (base 148.6), mono {mavg:.1f} <= 79 (base "
      f"85.6), all reads {allavg:.1f} <= 117 (base 126.3)", avg <= 136 and mavg <= 79 and allavg <= 117,
      (avg, mavg, allavg))
# without bank 2: a Keyframe pad reads stock's way (the Stock model's read, with bank 2)
STEREO[0] = 1
setting(0)
segment(0, int(2 * SPS), 2)
ref = read(int(2 * SPS), 0.0, 1.0)
saved = bytes(e.uc.mem_read(0x08100000, 0x40000))
e.uc.mem_write(0x08100000, b"\xff" * 0x40000)
e.meter_up()
setting(2)
segment(0, int(2 * SPS), 2)
got = read(int(2 * SPS), 0.0, 1.0)
check("B3: without bank 2, a Keyframe pad's read is stock's own (the Stock model's, byte for byte)",
      got[3] == ref[3] and max(abs(v) for v in struct.unpack(f"<{N}f", got[3][:4 * N])) > 0.05)
e.uc.mem_write(0x08100000, saved)
e.meter_up()
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'} [{time.time() - T0:.0f}s]")
sys.exit(1 if fails else 0)
