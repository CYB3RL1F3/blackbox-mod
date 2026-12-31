"""A settings store's reset FUN_08093e44, rewritten in place (patches/cpu.py, 2.6), against stock's, under Unicorn.

The pad stores' capacity went 110 -> 118 for the slices' Directions (patches/duck.py). Stock's reset zeroes every entry
up to the capacity at 8 instructions an entry, and the GUI's periodic frame resets the pad getter's dummy store about
80 times: +5,120 instructions on that frame against 110 entries (prover, frames3 rig). The rewrite does it in 4.
 1 stock's and the patched image's FUN_08093e44 side by side on the same RAM: capacities 0..130, 255, 1,000, random
   bytes everywhere (an entry's bytes +2..+3, the bytes past the capacity, the header), entries 4- and 8-aligned, random
   registers and flags on entry. Every byte of RAM, every core register r0..r12, sp, lr and the N, Z, C, V flags must
   come out the same, and the writes must be the same writes (address, size, value) in the same order: so a task that
   preempts the reset sees only what it could see with stock's. Reads: only the header's entries pointer (+4) and
   capacity (+0xc), as stock.
 2 cost: at most 4 instructions an entry plus 12 a call (stock: 8 an entry), and a reset over 118 entries cheaper than
   stock's over 110. Fails on an image without the rewrite (IMG=<image> to see it).
NOT run here: the GUI frame that calls it (test_guicost.py runs that, whole firmware)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

import fwrig
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
from unicorn.arm_const import *

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


BASE = 0x08040000
RESET = 0x08093E44
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
NEW = open(os.environ.get("IMG", fwrig.IMAGE), "rb").read()
RAM, RAMSZ, STK, RET = 0x24000000, 0x40000, 0x24040000, 0x08000100
REGS = [UC_ARM_REG_R0 + k for k in range(13)] + [UC_ARM_REG_SP, UC_ARM_REG_LR]


class Cpu:
    def __init__(self, img):
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x200000)
        uc.mem_write(BASE, img[:0x200000 - 0x40000])
        uc.mem_write(RET, b"\xfe\xe7")
        uc.mem_map(RAM, RAMSZ)
        self.n, self.wr, self.rd = 0, [], set()
        uc.hook_add(UC_HOOK_CODE, self._count)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._w)
        uc.hook_add(UC_HOOK_MEM_READ, self._r)

    def _count(self, *_):
        self.n += 1

    def _w(self, uc, acc, a, sz, v, _):
        self.wr.append((a, sz, v & ((1 << (8 * sz)) - 1)))

    def _r(self, uc, acc, a, sz, v, _):
        if RAM <= a < RAM + RAMSZ:
            self.rd.add((a, sz))

    def call(self, regs, flags):
        uc = self.uc
        for r, v in regs.items():
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, STK - 0x100)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.reg_write(UC_ARM_REG_CPSR, (uc.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | (flags << 28))
        self.n, self.wr, self.rd = 0, [], set()
        uc.emu_start(RESET | 1, RET, count=200_000)
        return self.n


cs, cn = Cpu(STOCK), Cpu(NEW)
rng = random.Random(26)
CAPS = list(range(0, 131)) + [255, 1000]
bad, cost = [], {}
for k, cap in enumerate(CAPS * 3):
    img = rng.randbytes(RAMSZ - 0x1000)
    hdr = RAM + 0x100 + 4 * rng.randrange(0, 0x40)
    ent = RAM + 0x1000 + (8 if k % 2 else 4) * rng.randrange(0, 0x100) + (4 if k % 3 == 0 else 0)
    head = bytearray(img[hdr - RAM:hdr - RAM + 16])
    head[4:8] = struct.pack("<I", ent)
    head[12:14] = struct.pack("<H", cap)
    img = img[:hdr - RAM] + bytes(head) + img[hdr - RAM + 16:]
    regs = {r: rng.getrandbits(32) for r in REGS[:13]}
    regs[UC_ARM_REG_R0] = hdr
    flags = rng.getrandbits(4)
    out = []
    for c in (cs, cn):
        c.uc.mem_write(RAM, img)
        n = c.call(regs, flags)
        out.append((bytes(c.uc.mem_read(RAM, len(img))), [c.uc.reg_read(r) for r in REGS],
                    c.uc.reg_read(UC_ARM_REG_CPSR) >> 28, list(c.wr), set(c.rd), n))
    s, w = out
    if s[:4] != w[:4]:
        what = [nm for nm, i in (("ram", 0), ("regs", 1), ("flags", 2), ("writes", 3)) if s[i] != w[i]]
        bad.append((cap, hex(ent), what))
    if not w[4] <= s[4] or not all(a in (hdr + 4, hdr + 12) for a, _ in w[4]):
        bad.append((cap, hex(ent), "reads", sorted(hex(a) for a, _ in w[4] - s[4])[:4]))
    if k < len(CAPS):
        cost[cap] = (s[5], w[5])
check(f"1: the reset matches stock on {3 * len(CAPS)} stores (capacities 0..130, 255, 1,000; random RAM, registers, "
      f"flags; entries 4- and 8-aligned): every RAM byte, r0..r12, sp, lr, N Z C V, and the same writes in the same "
      f"order; reads only the header's +4 and +0xc", not bad, bad[:4])

over = [(cap, n) for cap, (_, n) in cost.items() if n > 4 * cap + 12]
for cap in (0, 1, 96, 110, 118):
    print(f"     capacity {cap}: stock {cost[cap][0]:,} -> {cost[cap][1]:,} instructions a call")
check("2: at most 4 instructions an entry + 12 a call, every capacity (stock: 8 an entry)", not over, over[:4])
check(f"... a reset over 118 entries ({cost[118][1]:,}) cheaper than stock's over 110 ({cost[110][0]:,})",
      cost[118][1] < cost[110][0], cost[118])
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
