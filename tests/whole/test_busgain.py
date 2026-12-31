"""The bus gain loop 0x080c7550 (x[i] *= s0; patches/cpu.py BUS), four samples a step since 2.8, in the room of stock's loop
and of the two behind it. test_busfast.py holds what it does against stock's loop; this holds what makes it safe to take that
room, and that it is cheaper:
 1 the copy 0x080c7566 and the fill 0x080c7578, whose bytes it takes, are reached by nothing in the built image or in bank 2
   (every branch and every word is looked at; stock's image, the control, has their two callers)
 2 no code after a call of FUN_0805fd14 reads r2, r3, s12, s13 or s14 before writing them: the loop leaves other values there
   than stock's. All five are the called function's to change (AAPCS), and FUN_0805fd14 hands over to code of another file, so
   no caller can have been compiled to count on them; still, every path is followed from the 33 calls to the next call, and
   where it returns first, on in the callers
 3 in place, 0 to 300 samples and both FPSCR modes, against stock's loop once more with wrong versions of the loop, each caught
 4 cost: instructions a call and model cycles a sample (fails on 2.7)
NOT checked here: the unit's cycles (tools/cycles.py's scoreboard is a model)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

sys.path.insert(0, "tools")
import cycles
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_REG
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0,
                               UC_ARM_REG_R1, UC_ARM_REG_S0, UC_ARM_REG_SP, UC_CPU_ARM_MAX)

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


BASE = 0x08040000
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
NEW = open(fwrig.IMAGE, "rb").read()
B2 = open("out/bank2.bin", "rb").read()
SCALE, LOOP, ROOM = 0x0805FD14, 0x080C7550, 54
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
MD.detail = True


# ---- 1: who reaches the room
def branch(b, o, a):
    """the target of the wide branch (bl, blx, b.w, b<cond>.w) at offset o, address a, or None"""
    h1, h2 = struct.unpack_from("<HH", b, o)
    if h1 >> 11 != 0b11110 or not h2 >> 15:
        return None
    s, j1, j2 = h1 >> 10 & 1, h2 >> 13 & 1, h2 >> 11 & 1
    if h2 >> 14 == 0b11 or h2 >> 12 == 0b1001 or h2 >> 12 == 0b1011:
        imm = s << 24 | (1 - (j1 ^ s)) << 23 | (1 - (j2 ^ s)) << 22 | (h1 & 0x3FF) << 12 | (h2 & 0x7FF) << 1
        return a + 4 + imm - (s << 25)
    if (h1 >> 6 & 0xF) < 14:
        return a + 4 + (s << 20 | j2 << 19 | j1 << 18 | (h1 & 0x3F) << 12 | (h2 & 0x7FF) << 1) - (s << 21)
    return None


def reached(b, base, lo, hi):
    """the places of b whose wide branch, short branch or word leads into [lo, hi), from outside it"""
    out = []
    for o in range(0, len(b) - 3, 2):
        a = base + o
        if lo <= a < hi:
            continue
        t = branch(b, o, a)
        h = struct.unpack_from("<H", b, o)[0]
        if h >> 11 == 0b11100:                                     # b.n
            t = a + 4 + ((h & 0x7FF) << 1) - ((h & 0x400) << 2)
        elif h >> 12 == 0b1101 and (h >> 8 & 0xF) < 14:            # b<cond>.n
            t = a + 4 + ((h & 0xFF) << 1) - ((h & 0x80) << 2)
        elif h & 0xF500 == 0xB100:                                 # cbz / cbnz
            t = a + 4 + ((h >> 9 & 1) << 6 | (h >> 3 & 0x1F) << 1)
        if (t is not None and lo <= t & ~1 < hi) or (o % 4 == 0 and lo <= struct.unpack_from("<I", b, o)[0] < hi + 1):
            out.append(a)
    return out


control = reached(STOCK, BASE, LOOP + 22, LOOP + ROOM)
check("1: stock's image reaches the copy and the fill from FUN_0805f5c0's and FUN_0805f614's tail calls, and from nowhere else",
      control == [0x0805F5C6, 0x0805F618], [hex(a) for a in control])
image, bank2 = reached(NEW, BASE, LOOP + 1, LOOP + ROOM), reached(B2, 0x08100000, LOOP, LOOP + ROOM)
check("... in this build nothing reaches the 54 bytes but at their start, FUN_0805fd14's tail call; bank 2 nowhere",
      not image and not bank2 and reached(NEW, BASE, LOOP, LOOP + 1) == [0x0805FD18], [hex(a) for a in image + bank2])
new_loop = NEW[LOOP - BASE:LOOP - BASE + ROOM]
last = 0
for i in MD.disasm(new_loop, LOOP):
    last = i.address + i.size
check("... and the loop fits the 54 bytes, the code after them stock's",
      last <= LOOP + ROOM and NEW[LOOP + ROOM - BASE:LOOP + ROOM - BASE + 64] == STOCK[LOOP + ROOM - BASE:LOOP + ROOM - BASE + 64])


# ---- 2: what stock's code reads after a call
def names(ins):
    """-> (registers read, written) by name, single-precision halves apart, the lists of vldm / vstm / vpush / vpop in"""
    r, w = ins.regs_access()
    b = ins.mnemonic.split(".")[0]
    lst = [o.reg for o in ins.operands if o.type == ARM_OP_REG]
    if b.startswith("vstm") or b == "vpush":
        r = list(r) + (lst if b == "vpush" else lst[1:])
    if b.startswith("vldm") or b == "vpop":
        w = list(w) + (lst if b == "vpop" else lst[1:])
    return set(cycles._keys(MD, r)), set(cycles._keys(MD, w))


CALLS = {}                                                         # target -> the bl / b.w that go there
for o in range(0, len(STOCK) - 3, 2):
    t_ = branch(STOCK, o, BASE + o)
    if t_ is not None and STOCK[o + 3] >> 4 & 1 and BASE <= t_ < BASE + len(STOCK):      # bl, b.w
        CALLS.setdefault(t_ & ~1, []).append(BASE + o)
DEC = {}


def ins_at(a):
    if a not in DEC:
        DEC[a] = next(MD.disasm(STOCK[a - BASE:a - BASE + 4], a), None)
        if DEC[a] is not None:
            DEC[a].rw = names(DEC[a])
    return DEC[a]


def after(call, regs):
    """every path from the instruction after `call`, up to the next call, while a register of regs is not written: the reads
    found, the odd ends met, how many instructions were looked at"""
    hits, odd, seen, todo = [], [], set(), [(call + 4, frozenset(regs))]
    while todo:
        a, live = todo.pop()
        if (a, live) in seen or not live:
            continue
        seen.add((a, live))
        i = ins_at(a)
        if i is None:
            odd.append(hex(a))
            continue
        rd, wr = i.rw
        if rd & live:
            hits.append((hex(call), hex(a), f"{i.mnemonic} {i.op_str}"))
            continue
        left = frozenset(live - wr)
        n, imm, nxt = i.insn_name(), next((o.imm for o in i.operands if o.type == 2), None), a + i.size
        if n in ("bl", "blx") or (n == "bx" and i.op_str != "lr"):
            continue
        if n in ("cbz", "cbnz") or (n == "b" and i.mnemonic.split(".")[0] != "b"):
            todo += [(nxt, left), (imm, left)]
        elif n == "b":
            todo.append((imm, left))
        elif (n in ("pop", "ldm", "ldmia", "ldr") and "pc" in i.op_str.split("[")[0]) or n == "bx":
            f = max(t for t in CALLS if t <= a)                    # it returns: the function it is in, and that one's callers
            todo += [(c + 4, left) for c in CALLS[f] if ins_at(c).insn_name() == "bl"]
        elif n in ("tbb", "tbh"):                                  # a switch: its table is as long as its nearest target allows
            e, k, near = (1 if n == "tbb" else 2), 0, nxt + 1024
            while nxt + k * e < near:
                t = nxt + 2 * int.from_bytes(STOCK[nxt + k * e - BASE:nxt + k * e - BASE + e], "little")
                todo.append((t, left))
                near, k = min(near, t), k + 1
        else:
            todo.append((nxt, left))
    return hits, odd, len(seen)


sites = [a for a in CALLS[SCALE] if ins_at(a).insn_name() == "bl"]
tails = [a for a in CALLS[SCALE] if a not in sites]
HITS, ODD, LOOKED = [], [], 0
for a in sites + tails:
    if a in tails:                                                 # a tail call: on in the callers of the function it ends
        f = max(t for t in CALLS if t <= a)
        starts = [c for c in CALLS[f] if ins_at(c).insn_name() == "bl"]
    else:
        starts = [a]
    for c in starts:
        h, o_, k = after(c, {"r2", "r3", "s12", "s13", "s14"})
        HITS += h
        ODD += o_
        LOOKED += k
check(f"2: after none of the {len(sites)} calls and {len(tails)} tail calls of FUN_0805fd14 is r2, r3, s12, s13 or s14 read "
      f"before it is written ({LOOKED:,} instructions looked at)", len(sites) == 33 and not HITS and not ODD,
      (len(sites), HITS[:8], ODD[:5]))
ctl = sum(bool(after(a, {"r4"})[0]) for a in sites)
check(f"... the search finds reads where there are some (r4: after {ctl} of them)", ctl >= 15, ctl)

# ---- 3: against stock's loop, and wrong versions of it
RAM, RET = 0x24000000, 0x08000100
rng = random.Random(280)
SPECIAL = [0x7FC00001, 0xFFC12345, 0x7F800001, 0x7F800000, 0xFF800000, 1, 0x80000001, 0x007FFFFF, 0, 0x80000000]
WORDS = [rng.choice(SPECIAL) if rng.random() < 0.1 else struct.unpack("<I", struct.pack("<f", rng.uniform(-4, 4)))[0]
         for _ in range(400)]
DATA = struct.pack("<400I", *WORDS)


class Cpu:
    def __init__(self, img):
        self.uc = uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x200000)
        uc.mem_write(BASE, img)
        uc.mem_map(RAM, 0x10000)
        uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
        uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        self.n = 0
        uc.hook_add(UC_HOOK_CODE, lambda *_: setattr(self, "n", self.n + 1))

    def scale(self, n, gain, fpscr):
        uc = self.uc
        uc.mem_write(RAM + 0x1000, DATA)
        for r, v in ((UC_ARM_REG_R0, RAM + 0x1000 + 0x80), (UC_ARM_REG_R1, n), (UC_ARM_REG_S0, gain), (UC_ARM_REG_FPSCR, fpscr),
                     (UC_ARM_REG_SP, RAM + 0x8000), (UC_ARM_REG_LR, RET | 1)):
            uc.reg_write(r, v)
        self.n = 0
        uc.emu_start(SCALE | 1, RET, count=100_000)
        return bytes(uc.mem_read(RAM + 0x1000, len(DATA))), uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_FPSCR)


def differ(img):
    c, out = Cpu(img), 0
    for n in range(0, 301):
        g = GAINS[n % len(GAINS)]
        for fp in (0, 0x03000000):
            try:
                out += c.scale(n, g, fp) != WANT[(n, fp)]
            except UcError:                                        # it ran off the memory
                return out + 1
    return out


GAINS = [struct.unpack("<I", struct.pack("<f", v))[0] for v in (0.5, -1.25, 3.0e-39, 0.7071)] + [0x7FC00003, 0x7F800000, 0]
ref = Cpu(STOCK)
WANT = {(n, fp): ref.scale(n, GAINS[n % len(GAINS)], fp) for n in range(0, 301) for fp in (0, 0x03000000)}
check("3: FUN_0805fd14 in place, 0 to 300 samples, gains with NaN / infinite / denormal / 0, both FPSCR modes: every word, the "
      "ones around the buffer, r0 and the FPSCR stock's", differ(NEW) == 0)


def wrong(a, b):
    assert new_loop.count(a) == 1, a.hex()
    x = bytearray(NEW)
    x[LOOP - BASE:LOOP - BASE + ROOM] = new_loop.replace(a, b)
    return bytes(x)


h = bytes.fromhex
if h("b0ec046a") in new_loop:
    W = {"a register swapped (s13 = s12 * s0)": (h("66ee806a"), h("66ee006a")), "one sample too many": (h("043207d0"), h("053207d0")),
         "the passes run past the end": (h("f1da"), h("f1d1")), "the last n % 4 left out": (h("043207d0"), h("043207e0"))}
    missed = [k for k, (a, b) in W.items() if not differ(wrong(a, b))]
else:
    W, missed = {}, ["not this loop"]
check(f"... {len(W)} wrong versions of the loop are each caught", not missed, missed)

# ---- 4: cost
c = Cpu(NEW)
c.scale(128, GAINS[0], 0x03000000)
ref.scale(128, GAINS[0], 0x03000000)
code = list(MD.disasm(new_loop, LOOP))
ends = {x.operands[0].imm: x for x in code if x.insn_name() == "b" and x.operands[0].imm < x.address}
i = next(x for x in code if x.mnemonic.startswith("vldm") and x.address in ends)      # the first loop
loop = (cycles.Static(c.uc).get(i.address, ends[i.address].address + ends[i.address].size - i.address)[0] + cycles.BR_TAKEN) / (
    len(i.operands) - 1)
print(f"  (128 samples: {c.n} instructions a call, stock {ref.n}; the loop {loop:.2f} model cycles a sample)")
check(f"4: 128 samples in {c.n} instructions <= 280 (2.7: 391, stock {ref.n}), {loop:.2f} model cycles a sample <= 3.5 (2.7: 4.50)",
      c.n <= 280 and loop <= 3.5, (c.n, loop))
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
