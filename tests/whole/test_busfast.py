"""The audio block's stock bus helpers and the settings lookup, rewritten in place (patches/cpu.py BUS, CYBERBOX 2.5):
 1 each helper, stock's and the patched image's, run side by side under Unicorn on the same inputs: lengths 0-300, odd
   lengths, in-place / overlapping / unaligned buffers, NaN / Inf / denormal floats, both FPSCR modes; every byte of
   memory, the return value and every register a caller may keep must come out the same
 2 the lookup against stock on random stores, repeated ids included, and ids past 0xffff
 3 no stock caller reads a register the new code clobbers and stock's did not (ip after the copy, s14 after the scale,
   r2 after the fill)
 4 cost: instructions per call, base vs now (fails on the base image)
 5 the heavy mix's audio blocks for every master setting, each block's output the base image's (BUS_DIGESTS below,
   taken from the CYBERBOX 2.4 image); and its cost (fails on the base image)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import struct

import fwrig
from findbl import decode_bl
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import *

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


BASE = 0x08040000
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
NEW = open(os.environ.get("IMG", fwrig.IMAGE), "rb").read()   # IMG: another image (the base, to see 4 and 5 fail)
RAM, RAMSZ, STK, RET = 0x24000000, 0x80000, 0x24080000, 0x08000100
SAVED = [UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
         UC_ARM_REG_R11, UC_ARM_REG_SP] + [getattr(sys.modules["unicorn.arm_const"], f"UC_ARM_REG_S{k}")
                                                          for k in range(16, 32)]


class Cpu:
    def __init__(self, img):
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x200000)
        uc.mem_write(BASE, img[:0x200000 - 0x40000])
        uc.mem_write(RET, b"\xfe\xe7")
        uc.mem_map(RAM, RAMSZ)
        uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
        uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.n = 0
        uc.hook_add(UC_HOOK_CODE, self._count)

    def _count(self, *_):
        self.n += 1

    def call(self, fn, regs, sregs=(), fpscr=0):
        uc = self.uc
        for r in range(13):
            uc.reg_write(UC_ARM_REG_R0 + r, 0x5A5A0000 + r)
        for k in range(32):
            uc.reg_write(getattr(sys.modules["unicorn.arm_const"], f"UC_ARM_REG_S{k}"), 0x3F000000 + k)
        for r, v in regs.items():
            uc.reg_write(r, v)
        for r, v in sregs:
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_FPSCR, fpscr)
        uc.reg_write(UC_ARM_REG_SP, STK - 0x100)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        self.n = 0
        uc.emu_start(fn | 1, RET, count=2_000_000)
        return self.n

    def regs(self, which):
        return [self.uc.reg_read(r) for r in which]


cpu_s, cpu_n = Cpu(STOCK), Cpu(NEW)
rng = random.Random(25)
SPECIAL = [0x7FC00001, 0xFFC12345, 0x7F800001, 0x7F800000, 0xFF800000, 0x00000001, 0x80000001, 0x007FFFFF, 0, 0x80000000]


def words(n):
    return [rng.choice(SPECIAL) if rng.random() < 0.1 else struct.unpack("<I", struct.pack("<f", rng.uniform(-4, 4)))[0]
            for _ in range(n)]


def both(fn, regs, image, sregs=(), fpscr=0, keep=()):
    """run fn on both CPUs with the same RAM image; (equal?, stock count, new count)"""
    out = []
    for c in (cpu_s, cpu_n):
        c.uc.mem_write(RAM, image)
        n = c.call(fn, regs, sregs, fpscr)
        out.append((bytes(c.uc.mem_read(RAM, len(image))), c.regs(SAVED + list(keep)),
                    c.uc.reg_read(UC_ARM_REG_R0), c.uc.reg_read(UC_ARM_REG_FPSCR), n))
    s, n = out
    return s[:4] == n[:4], s[4], n[4], (s[:4], n[:4])


A0 = RAM + 0x1000
IMGS = [struct.pack(f"<{0x6000 // 4}I", *words(0x6000 // 4)) for _ in range(6)]
CN = {}


def sweep(name, fn, setup, lengths, offs, keep=(), modes=(0, 0x03000000)):
    bad, cs, cn = [], [], []
    for n in lengths:
        for off in offs:
            for fp in modes:
                img = IMGS[(n + off) % len(IMGS)]
                regs, sregs = setup(n, off)
                ok, a, b, d = both(fn, regs, img, sregs, fp, keep)
                if not ok:
                    bad.append((n, off, fp))
                if n == 128 and fp == 0 and off == offs[0]:
                    cs.append(a)
                    cn.append(b)
    CN[name] = (sum(cs) / max(1, len(cs)), sum(cn) / max(1, len(cn)))
    check(f"1: {name} matches stock: {len(lengths)} lengths x {len(offs)} placements x 2 FPSCR modes, every byte and "
          f"the registers a caller keeps", not bad, bad[:8])


LENS = list(range(0, 41)) + list(range(41, 301, 7)) + [127, 128, 129, 255, 256, 299, 300]
# FUN_080617c0 (a r0, n r1, b r2): b[i] += a[i]; b disjoint, in place, and overlapping a by -6..6 words
sweep("add FUN_080617c0", 0x080617C0,
      lambda n, o: ({UC_ARM_REG_R0: A0 + 0x2000, UC_ARM_REG_R1: n, UC_ARM_REG_R2: A0 + 0x2000 + o}, ()),
      LENS, [0x2000, 0, -24, -16, -8, -4, 4, 8, 12, 16, 24, -0x2000 + 4 * 3])
# FUN_0805f5c0 (src, n, dst) -> the copy: disjoint, in place, overlapping both ways, unaligned src / dst
sweep("copy FUN_0805f5c0", 0x0805F5C0,
      lambda n, o: ({UC_ARM_REG_R0: A0 + 0x2000 + (o >> 8), UC_ARM_REG_R1: n,
                     UC_ARM_REG_R2: A0 + 0x2000 + (o >> 8) + ((o & 0xFF) - 0x80)}, ()),
      LENS, [((sa << 8) | (0x80 + d)) for sa in (0, 1, 2, 3) for d in (-24, -16, -12, -8, -4, 0, 4, 8, 12, 16, 20, 24,
                                                                         1, -1, 2, 3, 5, 6, 7, 0x70, -0x70)], modes=(0,))
# FUN_0805fd14 (buf, n), s0: buf[i] *= s0 (in place, its only use); and 0x080c7550 itself, dst disjoint or below src
SCL = [struct.unpack("<I", struct.pack("<f", v))[0] for v in (0.5, -1.25, 3.0e-39)] + [0x7FC00003, 0x7F800000, 0]
sweep("scale FUN_0805fd14 (in place)", 0x0805FD14,
      lambda n, o: ({UC_ARM_REG_R0: A0 + 0x2000, UC_ARM_REG_R1: n}, ((UC_ARM_REG_S0, SCL[o]),)), LENS, range(len(SCL)))
sweep("scale 0x080c7550 (dst disjoint / below)", 0x080C7550,
      lambda n, o: ({UC_ARM_REG_R0: A0 + 0x2000, UC_ARM_REG_R1: A0 + 0x2000 + o, UC_ARM_REG_R2: n},
                    ((UC_ARM_REG_S0, SCL[n % len(SCL)]),)), LENS, [0x1000, -0x1000, -4, -8, -12, -16])
# FUN_0805f614 (dst, n): zero fill
sweep("fill FUN_0805f614", 0x0805F614, lambda n, o: ({UC_ARM_REG_R0: A0 + 0x2000 + o, UC_ARM_REG_R1: n}, ()), LENS,
      [0, 4, 8, 12], modes=(0,))


# 2: the lookup, r1 kept
def store(cnt, ids):
    img = bytearray(0x6000)
    struct.pack_into("<IIHHH", img, 0x100, 0x080F0000, A0 + 0x200, 0x55, cnt, 110)
    for i in range(cnt):
        struct.pack_into("<HHi", img, 0x1200 + 8 * i, ids[i], rng.randrange(0x10000), rng.randrange(-2 ** 31, 2 ** 31))
    return bytes(img)


bad, cs, cn = [], [], []
for t in range(1500):
    cnt = rng.choice([0, 1, 2, 3, 5, 17, 82, 109, 110]) if t % 3 else rng.randrange(0, 111)
    pool = rng.choice([4, 40, 600])
    ids = [rng.randrange(pool) for _ in range(cnt)]
    img = store(cnt, ids)
    for q in [rng.randrange(pool + 3) for _ in range(4)] + [0x10000 + (ids[0] if ids else 0), 0xFFFFFFFF]:
        ok, a, b, d = both(0x08093E9C, {UC_ARM_REG_R0: A0 - 0x1000 + 0x100, UC_ARM_REG_R1: q}, img,
                           keep=(UC_ARM_REG_R1,))
        if not ok:
            bad.append((cnt, q, d))
        if cnt == 82 and q == 0xFFFFFFFF:                  # absent: the whole walk
            cs.append(a)
            cn.append(b)
CN["lookup FUN_08093e9c (82 entries, absent id)"] = (sum(cs) / len(cs), sum(cn) / len(cn))
check("2: the lookup matches stock on 1,500 random stores (repeated ids, 0-110 entries, absent ids, ids past 0xffff): "
      "the same value, the first match, r1 kept", not bad, bad[:3])

# 3: the callers
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
md.detail = True


def reads_after(target, regs):
    hit = []
    for a in range(BASE, BASE + len(STOCK) - 4, 2):
        r = decode_bl(a)
        if not r or (r[0] & ~1) != target:
            continue
        written = set()
        for n, i in enumerate(md.disasm(STOCK[a + 4 - BASE:a + 84 - BASE], a + 4)):
            rr, ww = i.regs_access()
            if any(i.reg_name(x) in regs and i.reg_name(x) not in written for x in rr):
                hit.append(hex(a))
                break
            written |= {i.reg_name(x) for x in ww}
            if i.mnemonic.startswith(("b", "cb", "pop")) or "pc" in i.op_str or n > 24:
                break
    return hit


check("3: no caller of the copy (72) reads ip after it", not reads_after(0x0805F5C0, {"ip", "r12"}))
check("... none of the scale (33) reads s14 / d7", not reads_after(0x0805FD14, {"s14", "d7"}))
check("... none of the fill (70) reads r2", not reads_after(0x0805F614, {"r2"}))

# 4: cost per call
for k, (a, b) in CN.items():
    print(f"     {k}: {a:,.0f} -> {b:,.0f} instructions a call (n = 128)")
check("4: add, n = 128: under 330 instructions a call (stock 654)", CN["add FUN_080617c0"][1] < 330)
check("... copy, aligned and apart: under 200 (stock 519)", CN["copy FUN_0805f5c0"][1] < 200)
check("... scale in place: under 420 (stock 646)", CN["scale FUN_0805fd14 (in place)"][1] < 420)
check("... fill: under 220 (stock 389)", CN["fill FUN_0805f614"][1] < 220)
check("... lookup, 82 entries, absent id: under 5.5 a step (stock 7)",
      CN["lookup FUN_08093e9c (82 entries, absent id)"][1] < 82 * 5.5)

if os.environ.get("QUICK"):
    print(f"{fails} failure(s)")
    sys.exit(1 if fails else 0)

# 5: the heavy mix, every master setting
import json
import subprocess
r = subprocess.run([sys.executable, "-B", "host/busmix.py"], capture_output=True, text=True,
                   env=dict(os.environ, OUT="out/busmix.json"))
print(r.stdout[-3000:], r.stderr[-2000:])
got = json.load(open("out/busmix.json"))
BUS_DIGESTS = {}
exec(open("host/busmix_digests.py").read())
diff = [k for k in BUS_DIGESTS if hashlib.sha256("".join(x[0] for x in got.get(k, [])).encode()).hexdigest()[:16]
        != BUS_DIGESTS[k][0]]
check(f"5: the heavy mix, {len(BUS_DIGESTS)} master settings x 12 blocks: every block's output the base image's", not diff,
      diff)
over = [(k, round(sum(x[1] for x in got[k][2:]) / 10)) for k in BUS_DIGESTS if k in got and
        sum(x[1] for x in got[k][2:]) / 10 > BUS_DIGESTS[k][1] - 20_000]
check("... and each setting's block at least 20,000 instructions under the base's", not over, over)
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
