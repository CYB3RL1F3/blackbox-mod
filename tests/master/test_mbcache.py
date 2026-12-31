"""master_block's cached answer (2.7, master.c MB_CACHE), under Unicorn.

master_block() found CYBERBOX's SDRAM block with bkp_enable() (two device reads: RCC_AHB4ENR, PWR_CR1) and the backup
SRAM word's check, about 70 times an audio block. Since 2.7 master_alloc (the once-a-boot hook) keeps the answer in
patch RAM (0x2405ff54, symbol ma_cache) and master_block returns it in four instructions; with the word 0 (a rig that
never ran master_alloc) it works the answer out as before.

Checked, on the image, bank 2 and stock (disassembly, every halfword a decode start, constants followed through
registers): every store that can reach RCC_AHB4ENR, RCC_C1_AHB4ENR or PWR_CR1 reads the register and ORs bits in (none
clears BKPRAMEN or DBP); the only stores that reach PRISM_MEM / PRISM_CHECK (0x38800f70..77) and the cache word
(0x2405ff54..57) are master_alloc's; only master_block loads the cache word, and since 2.10 its bank-2 copy
master_block_b2 (padshape.c, which read an RCC register and two backup SRAM words at every call); stock never touches
0x2405ff54..5f (its heap ends there).
A module rig: the cache 0 = the old path (bkp_enable, then the check: valid, bad check, out of range, clock off); the
cache set = its value in exactly four instructions, no device read, no backup SRAM read; master_alloc stores what
prism_mem() reads back (also 0 when the block it got fails the check). The cache 0 runs od.c's bkp_enable inline and
falls into prism_mem: against od.c's bkp_enable then prism_mem, in 16 cases (4 blocks x BKPRAMEN x DBP), the same
device and backup SRAM accesses in the same order, the same r0-r3, r12 kept, no stack, and at least 2 instructions
fewer than 2.6's master_block (pinned; module rigs never run master_alloc, so test_loops and the other module suites
measure this path). master_block_b2: the cache set = its value, one load, no device or backup SRAM read; 0 = 2.9's answer. master_register makes the same 34 calls as 2.6 (its VHS lines became a loop: bytes for the above).
The whole firmware (fwrig.Sim, FZ + DN), bank 2 paired and not: the boot runs master_alloc (in main) before any other
mod code; a project with eight sample pads playing KEYS sequences, an insert, the clipper and FX sends, loaded twice,
the Master FX switched Off / VHS / Prism / Tape / Off while it plays. At every master_block return the value is what
the old path gives at that moment and BKPRAMEN and DBP are already set (the bkp_enable it skips would write nothing);
the old path never runs after the boot; PRISM_MEM / PRISM_CHECK / the cache are written by master_alloc only, once;
no write ever clears BKPRAMEN or DBP or touches RCC_BDCR after master_alloc. The same run with the cache cleared after
the boot (the old path at every call) gives byte-identical audio, the same note-ons (FUN_0805cef4's arguments), and, with the
screen changed through stock's set_screen (Tools, a pad's Conf, the delay's knob screen, Tools) as it plays, the same
picture after every GUI frame (the 320 x 240 L8 surface the DMA2D converts into the LTDC buffer, and which buffer the
LTDC shows) and the same DMA2D register writes (DMA2D fills done at once, as test_guicost.py).
Cost: RCC_AHB4ENR + PWR_CR1 reads per audio block under a ceiling 2.6 is far over, and master_block's own instructions
four a call (the old path's return is prism_mem's bx lr, taken after master_block's old-path entry).
NOT run: the unit's caches and bus timing (the gain is modelled, not measured here), the USB interrupt's call.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re
import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_IMM, ARM_OP_MEM, ARM_OP_REG
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, \
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12, UC_ARM_REG_SP

import fwrig
from emu import STACK, Emu

IMG = fwrig.IMAGE
BASE = 0x08040000
CACHE = 0x2405FF54
PMEM, PCHECK, PKEY, PSIZE = 0x38800F70, 0x38800F74, 0x5052534D, 0x56800 + 0x3E110
RCC_AHB4ENR, RCC_C1_AHB4ENR, RCC_BDCR, PWR_CR1 = 0x580244E0, 0x58024540, 0x58024470, 0x58024800
BKPRAMEN, DBP = 1 << 28, 1 << 8
SETTINGS, ENGINE = 0x24020088 + 0x8C90, 0x24037038
DMA2D, TAG_REF = 0x52001000, 0x080EAF38
P_MFX, P_CLIPPER = 0x1DB, 0x1B4
DEV_CEIL = 160         # RCC_AHB4ENR + PWR_CR1 reads per audio block, mean over the run (2.6: 229-332 on this scene; 2.7: 92-121)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def valid(m, c):
    """master.c prism_mem: the block, or 0"""
    return m if 0xC0000000 <= m < 0xC4000000 - PSIZE and (m ^ PKEY) == c else 0


e0 = Emu(IMG, "out/cave.elf")
sym = e0.sym
check("the cache word is the symbol ma_cache at 0x2405ff54 (master_thunk.S)", sym.get("ma_cache") == CACHE, hex(sym.get("ma_cache", 0)))


def fn_range(name):
    a = sym[name] & ~1
    nxt = min((v & ~1) for v in sym.values() if (v & ~1) > a and 0x08000000 <= v < 0x08200000)
    return a, nxt


MA = fn_range("master_alloc")
MB = fn_range("master_block")
MB2 = fn_range("master_block_b2")


# ---- static: stores through constants, in stock, the image and bank 2 ------------------------------------------------
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
md.detail = True


def scan(blob, base, lo, hi):
    """every load / store whose address, from a constant (ldr literal, movw/movt, mov.w) followed through adds, subs and
    moves for 48 instructions, falls in [lo, hi): (address, 'ld'/'st', ea, the 3 instructions before, the instruction)"""
    out = {}

    def dec(a):
        o = a - base
        return next(md.disasm(blob[o:o + 4], a, 1), None) if 0 <= o <= len(blob) - 2 else None

    def w32(a):
        o = a - base
        return struct.unpack_from("<I", blob, o)[0] if 0 <= o <= len(blob) - 4 else None
    for off in range(0, len(blob) - 2, 2):
        a = base + off
        ins = dec(a)
        if ins is None:
            continue
        m, v = ins.mnemonic, None
        if m in ("ldr", "ldr.w") and len(ins.operands) == 2 and ins.operands[1].type == ARM_OP_MEM \
                and ins.reg_name(ins.operands[1].mem.base) == "pc":
            v = w32(((a + 4) & ~3) + ins.operands[1].mem.disp)
        elif m == "movt":
            p = dec(a - 4)
            if p and p.mnemonic == "movw" and p.operands[0].reg == ins.operands[0].reg:
                v = (ins.operands[1].imm << 16) | p.operands[1].imm
        elif m in ("mov.w", "mov") and len(ins.operands) == 2 and ins.operands[1].type == ARM_OP_IMM:
            v = ins.operands[1].imm & 0xFFFFFFFF
        if v is None or not (lo - 0x1000 <= v < hi + 0x1000):
            continue
        regs, hist, x = {ins.reg_name(ins.operands[0].reg): v}, [], a + ins.size
        for _ in range(48):
            j = dec(x)
            if j is None:
                break
            ops = j.operands
            if (j.mnemonic.startswith("str") or j.mnemonic.startswith("ldr")) and ops and ops[-1].type == ARM_OP_MEM:
                b = j.reg_name(ops[-1].mem.base)
                if b in regs and ops[-1].mem.index == 0:
                    ea = (regs[b] + ops[-1].mem.disp) & 0xFFFFFFFF
                    width = 8 if j.mnemonic.startswith(("strd", "ldrd")) else 4
                    if ea < hi and ea + width > lo:
                        out[j.address] = ("st" if j.mnemonic.startswith("str") else "ld", ea, hist[-3:], j)
            hist.append(j)
            if j.mnemonic.startswith(("add", "sub")) and len(ops) == 3 and ops[2].type == ARM_OP_IMM \
                    and ops[1].type == ARM_OP_REG and j.reg_name(ops[1].reg) in regs:
                regs[j.reg_name(ops[0].reg)] = (regs[j.reg_name(ops[1].reg)] + (ops[2].imm if j.mnemonic.startswith("add") else -ops[2].imm)) & 0xFFFFFFFF
            elif j.mnemonic in ("mov", "movs") and len(ops) == 2 and ops[1].type == ARM_OP_REG and j.reg_name(ops[1].reg) in regs:
                regs[j.reg_name(ops[0].reg)] = regs[j.reg_name(ops[1].reg)]
            elif ops and ops[0].type == ARM_OP_REG and j.reg_name(ops[0].reg) in regs \
                    and not j.mnemonic.startswith(("str", "cmp", "cmn", "tst", "teq", "cb", "b", "push", "it")):
                del regs[j.reg_name(ops[0].reg)]
            if j.mnemonic in ("bx", "pop", "pop.w") and ("pc" in j.op_str or j.op_str == "lr"):
                break
            if not regs:
                break
            x += j.size
    return out


img = open(IMG, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
b2 = open("out/bank2.bin", "rb").read()
BLOBS = (("stock", stock, BASE), ("image", img, BASE), ("bank 2", b2, 0x08100000))


def rmw_orr(rec):
    """ldr rV, [same address]; orr rV, rV, #imm; str rV, [same address] (other instructions may sit between)"""
    _, ea, hist, st = rec
    rv = st.reg_name(st.operands[0].reg)
    o = [h for h in hist if h.mnemonic.startswith("orr") and h.reg_name(h.operands[0].reg) == rv]
    if not o or o[-1].operands[-1].type != ARM_OP_IMM or (len(o[-1].operands) == 3 and o[-1].reg_name(o[-1].operands[1].reg) != rv):
        return False
    ld = [h for h in hist if h.mnemonic.startswith("ldr") and h.operands[0].type == ARM_OP_REG and h.reg_name(h.operands[0].reg) == rv]
    return bool(ld) and hist.index(ld[-1]) < hist.index(o[-1])


clock = {}
for name, blob, base in BLOBS:
    for reg, rn in ((RCC_AHB4ENR, "RCC_AHB4ENR"), (RCC_C1_AHB4ENR, "RCC_C1_AHB4ENR"), (PWR_CR1, "PWR_CR1")):
        for a, rec in scan(blob, base, reg, reg + 4).items():
            if rec[0] == "st":
                clock[(name, a)] = (rn, rmw_orr(rec), f"{rec[3].mnemonic} {rec[3].op_str} <- " + " | ".join(f"{h.mnemonic} {h.op_str}" for h in rec[2]))
bad = {k: v for k, v in clock.items() if not v[1]}
n_st = {n: sum(1 for k in clock if k[0] == n) for n, _, _ in BLOBS}
check(f"every store that can reach RCC_AHB4ENR / RCC_C1_AHB4ENR / PWR_CR1 ORs bits into what it read (stock {n_st['stock']}, "
      f"image {n_st['image']}, bank 2 {n_st['bank 2']}): nothing clears BKPRAMEN or DBP",
      not bad and n_st["stock"] >= 18 and n_st["image"] > n_st["stock"], {f"{k[0]} {k[1]:#x}": v for k, v in bad.items()})
for name, blob, base in BLOBS:
    hits = scan(blob, base, PMEM, PMEM + 8)
    st = sorted(a for a, r in hits.items() if r[0] == "st")
    if name == "image":
        check("the only stores that reach PRISM_MEM / PRISM_CHECK in the image are master_alloc's two",
              len(st) == 2 and all(MA[0] <= a < MA[1] for a in st), [hex(a) for a in st])
    else:
        check(f"no store in {name} reaches PRISM_MEM / PRISM_CHECK", not st, [hex(a) for a in st])
for name, blob, base in BLOBS:
    hi = CACHE + (12 if name == "stock" else 4)        # stock: none of the free gap; ours: the cache word (0x2405ff58 is wt_dsp.c's)
    hits = scan(blob, base, CACHE, hi)
    st = sorted(a for a, r in hits.items() if r[0] == "st")
    ld = sorted(a for a, r in hits.items() if r[0] == "ld")
    if name == "bank 2":
        check("the cache word in bank 2: no store, one load, in master_block_b2", not st and len(ld) == 1 and MB2[0] <= ld[0] < MB2[1],
              ([hex(a) for a in st], [hex(a) for a in ld]))
    elif name == "image":
        check("the cache word: one store, in master_alloc; one load, in master_block; nothing else reaches 0x2405ff54..57",
              len(st) == 1 and MA[0] <= st[0] < MA[1] and len(ld) == 1 and MB[0] <= ld[0] < MB[1], ([hex(a) for a in st], [hex(a) for a in ld]))
    else:
        check(f"nothing in {name} loads or stores {CACHE:#x}..{hi - 1:#x}", not st and not ld, ([hex(a) for a in st], [hex(a) for a in ld]))
lits = sorted(BASE + o for o in range(0, len(stock) - 3, 4) if 0x2405FF54 <= struct.unpack_from("<I", stock, o)[0] < 0x24060000)
check("stock's only words in 0x2405ff54..0x2405ffff are the heap's end (the start-up table, malloc's two bounds)",
      lits == [0x0804057C, 0x080C8964, 0x080C89A0] and all(struct.unpack_from("<I", stock, a - BASE)[0] == CACHE for a in lits), [hex(a) for a in lits])


# ---- module rig: the cache 0 is the old path; the cache set costs four instructions ------------------------------------
e = e0
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0x50003000, 0x1000)                   # WWDG1 and the NVIC: master_alloc runs fault.c's instrument_boot
e.uc.mem_map(0xC0500000, 0x96000)                  # the blocks master_alloc is handed below
e.uc.mem_map(0xC3F00000, 0x100000)
DEV = [0]
BKR = [0]
NI = [0]
e.uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, d: DEV.__setitem__(0, DEV[0] + 1), begin=RCC_AHB4ENR, end=RCC_AHB4ENR + 3)
e.uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, d: DEV.__setitem__(0, DEV[0] + 1), begin=PWR_CR1, end=PWR_CR1 + 3)
e.uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, d: BKR.__setitem__(0, BKR[0] + 1), begin=0x38800000, end=0x38800FFF)
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: NI.__setitem__(0, NI[0] + 1), begin=MB[0], end=MB[1] - 1)


def mb():
    DEV[0] = BKR[0] = NI[0] = 0
    e.call("master_block")
    return e.uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


BLK = 0xC0400000
e.w32(CACHE, 0)
for label, m, c, rcc, want in (("valid", BLK, BLK ^ PKEY, BKPRAMEN, BLK), ("check word wrong", BLK, 0x12345678, BKPRAMEN, 0),
                               ("under SDRAM", 0x24000000, 0x24000000 ^ PKEY, BKPRAMEN, 0),
                               ("too high for its size", 0xC4000000 - PSIZE, (0xC4000000 - PSIZE) ^ PKEY, BKPRAMEN, 0),
                               ("valid, backup SRAM clock off", BLK, BLK ^ PKEY, 0, BLK)):
    e.w32(PMEM, m)
    e.w32(PCHECK, c)
    e.w32(RCC_AHB4ENR, rcc)
    e.w32(PWR_CR1, 0)
    got = mb()
    check(f"cache 0 (no master_alloc yet), block {label}: the old path's answer, through bkp_enable (clock on, DBP set)",
          got == want and e.r32(RCC_AHB4ENR) & BKPRAMEN and e.r32(PWR_CR1) & DBP and DEV[0] >= 2, (hex(got), DEV[0]))
# The cache 0 against the old path itself, in this rig: od.c's bkp_enable, then prism_mem (2.6's master_block was
# push {r3, lr}; bl bkp_enable; pop {r3, lr}; b.w prism_mem: four instructions of its own on top of the two). Every block
# case x BKPRAMEN on / off x DBP on / off: the same RCC / PWR / backup SRAM reads and writes in the same order, the same
# r0-r3 and end state, r12 kept, nothing on the stack, and fewer instructions than 2.6 paid (module rigs never run
# master_alloc: test_loops, test_filter and the others measure this path).
BASE26 = {      # 2.6's master_block, this rig, measured on 2.6 (HEAD 1a1c9c7): [BKPRAMEN+DBP, BKPRAMEN, DBP, neither]
    "valid": [24, 27, 28, 31], "check word wrong": [25, 28, 29, 32], "under SDRAM": [20, 23, 24, 27],
    "too high for its size": [20, 23, 24, 27]}
ALL, TRC, SWR = [0], [], [0]
e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: ALL.__setitem__(0, ALL[0] + 1))
for lo_, hi_ in ((0x58024000, 0x58024FFF), (0x38800000, 0x38800FFF)):
    e.uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, a, sz, v, d: TRC.append(("r", a, sz)), begin=lo_, end=hi_)
    e.uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, a, sz, v, d: TRC.append(("w", a, sz, v & 0xFFFFFFFF)), begin=lo_, end=hi_)
e.uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, a, sz, v, d: SWR.__setitem__(0, SWR[0] + 1), begin=STACK - 0x1000, end=STACK + 0xFFF)


def traced(name):
    ALL[0] = SWR[0] = 0
    TRC.clear()
    e.uc.reg_write(UC_ARM_REG_R12, 0x12121212)
    e.call(name)
    return ALL[0], list(TRC), [e.uc.reg_read(r) & 0xFFFFFFFF for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R12)], SWR[0]


diff, cost, over, base_off = [], [], [], []
for label, m, c in (("valid", BLK, BLK ^ PKEY), ("check word wrong", BLK, 0x12345678), ("under SDRAM", 0x24000000, 0x24000000 ^ PKEY),
                    ("too high for its size", 0xC4000000 - PSIZE, (0xC4000000 - PSIZE) ^ PKEY)):
    for k, (rcc, pwr) in enumerate(((BKPRAMEN, DBP), (BKPRAMEN, 0), (0, DBP), (0, 0))):
        def setup():
            e.w32(CACHE, 0); e.w32(PMEM, m); e.w32(PCHECK, c); e.w32(RCC_AHB4ENR, rcc); e.w32(PWR_CR1, pwr)
        setup()
        n, tr, regs, sw = traced("master_block")
        end = (e.r32(RCC_AHB4ENR), e.r32(PWR_CR1))
        setup()
        nb, trb, _, _ = traced("bkp_enable")
        np_, trp, regs_old, _ = traced("prism_mem")
        old = nb + np_ + 4
        if tr != trb + trp or regs[:4] != regs_old[:4] or regs[4] != 0x12121212 or end != (e.r32(RCC_AHB4ENR), e.r32(PWR_CR1)) \
                or regs[0] != valid(m, c) or sw:
            diff.append((label, k, len(tr), len(trb + trp), [hex(x) for x in regs], [hex(x) for x in regs_old], sw))
        if old != BASE26[label][k]:
            base_off.append((label, k, old, BASE26[label][k]))
        if n > BASE26[label][k] - 2:
            over.append((label, k, n, BASE26[label][k]))
        cost.append(n)
check("cache 0, 4 block cases x BKPRAMEN on / off x DBP on / off: the same RCC_AHB4ENR / PWR_CR1 / backup SRAM reads and "
      "writes, in the same order, as od.c's bkp_enable then prism_mem; the same r0-r3 and end state; r12 kept; no stack write",
      not diff, diff[:3])
check("...the old path costs in this tree what 2.6's master_block cost (bkp_enable + prism_mem + 4, pinned on 2.6)", not base_off, base_off)
check(f"...and master_block pays at least 2 instructions fewer than 2.6 in all 16 (2.6: {sum(map(sum, BASE26.values()))} in all, "
      f"now {sum(cost)}; the case test_loops measures, a valid block with both bits on: {cost[0]} vs {BASE26['valid'][0]})", not over, over)
e.w32(PMEM, BLK)
e.w32(PCHECK, 0x12345678)                         # a stale word: the cache does not look at it
e.w32(CACHE, 0xC0123450)
got = mb()
check("cache set: its value, in 4 instructions, no device read, no backup SRAM read", got == 0xC0123450 and NI[0] == 4 and DEV[0] == 0 and BKR[0] == 0,
      (hex(got), NI[0], DEV[0], BKR[0]))
# bank 2's copy (2.10): the cache set = its value and nothing else read; the cache 0 = what it answered up to 2.9 (the backup SRAM
# words while their clock is on, 0 while it is off: it turns nothing on)
bad2 = []
for cache in (0xC0123450, BLK, 0):
    for label, m, c in (("valid", BLK, BLK ^ PKEY), ("check word wrong", BLK, 0x12345678), ("under SDRAM", 0x24000000, 0x24000000 ^ PKEY),
                        ("too high for its size", 0xC4000000 - PSIZE, (0xC4000000 - PSIZE) ^ PKEY)):
        for rcc in (BKPRAMEN, 0):
            e.w32(CACHE, cache); e.w32(PMEM, m); e.w32(PCHECK, c); e.w32(RCC_AHB4ENR, rcc); e.w32(PWR_CR1, 0)
            n, tr, regs, _ = traced("master_block_b2")
            want = cache or (valid(m, c) if rcc else 0)
            if regs[0] != want or (cache and (tr or n > 6)) or any(t[0] == "w" for t in tr) or e.r32(RCC_AHB4ENR) != rcc or e.r32(PWR_CR1):
                bad2.append((hex(cache), label, rcc, hex(regs[0]), n, tr[:3]))
check("bank 2's master_block_b2: the cache set = its value in at most 6 instructions, no device or backup SRAM read; the cache 0 = "
      "2.9's answer (4 block cases x BKPRAMEN on / off), nothing written", not bad2, bad2[:3])
e.w32(CACHE, 0xC0123450)
ALLOC = []


def perm_stub(val):
    def f():
        ALLOC.append(e.arg(0))
        e.ret(val if len(ALLOC) == 1 else 0)
    return f


for label, mem, want in (("a block that passes the check", 0xC0500000, 0xC0500000), ("one too high for the check", 0xC4000000 - PSIZE, 0)):
    ALLOC.clear()
    e.stubs[0x0804436C] = perm_stub(mem)
    e.stubs[0x0806AA80] = lambda: e.ret()
    e.w32(CACHE, 0xDEADBEEC)
    e.call("master_alloc", 0x24076000, 192000)
    e.meter_up()
    check(f"master_alloc, {label}: PRISM_MEM / PRISM_CHECK written, the cache = what prism_mem() reads back ({want:#x})",
          e.r32(PMEM) & 0xFFFFFFFF == mem and e.r32(PCHECK) & 0xFFFFFFFF == mem ^ PKEY and e.r32(CACHE) & 0xFFFFFFFF == want
          and ALLOC[:1] == [PSIZE], (hex(e.r32(CACHE) & 0xFFFFFFFF), ALLOC))
    e.w32(PMEM, mem)
    e.w32(PCHECK, mem ^ PKEY)
    got = mb()
    check(f"...and master_block then gives the old path's answer ({want:#x})", got == valid(mem, mem ^ PKEY), hex(got))


# ---- master_register: the same 34 registrations as 2.6 (VHS's seven are a loop since 2.7, for the bytes above) --------
REG = []


def reg_rec(kind):
    def f():
        a = [e.arg(i) & 0xFFFFFFFF for i in range(4)]
        sp = e.uc.reg_read(UC_ARM_REG_SP)
        st = [e.r32(sp + 4 * i) & 0xFFFFFFFF for i in range(3)]
        if kind == "num":                              # table, id, type, label, min, max, xml
            REG.append(("num", a[0], a[1], a[2], e.cstr(a[3]), st[0], st[1], e.cstr(st[2])))
        else:                                          # table, id, label, names, count, xml
            REG.append(("list", a[0], a[1], e.cstr(a[2]), tuple(e.cstr(e.r32(a[3] + 4 * j) & 0xFFFFFFFF) for j in range(st[0])),
                        st[0], e.cstr(st[1])))
    return f


e.stub(0x0808C0D8, reg_rec("list"))
e.stub(0x0808C12C, reg_rec("num"))
for nm_ in ("lfo_register", "insert_register", "stretch_register"):
    e.stub(sym[nm_] & ~1, lambda nm_=nm_: REG.append(("call", nm_, e.arg(0) & 0xFFFFFFFF)))
REG_26 = {1: (34, "03734c87e27c391c"), 0: (34, "5ea396c603fcce4b")}     # 2.6 (HEAD 1a1c9c7), this rig
reg_got = {}
for live in (1, 0):
    e.stub(sym["b2_present"] & ~1, value=live)
    REG.clear()
    e.call("master_register", 0x24061000)
    reg_got[live] = (len(REG), hashlib.sha256(repr(REG).encode()).hexdigest()[:16])
check(f"master_register: the same calls, arguments and strings, in the same order, as 2.6, with and without bank 2 ({reg_got})",
      reg_got == REG_26, (reg_got, REG_26))


# ---- the whole firmware -------------------------------------------------------------------------------------------
_boot = fwrig.Boot.boot


def _boot_fzdn(self):                               # FZ + DN as the unit's reset handler sets them
    self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)
    return _boot(self)


fwrig.Boot.boot = _boot_fzdn
code = bytes(e0.uc.mem_read(MB[0], MB[1] - MB[0]))
mb_ins = list(md.disasm(code, MB[0]))
RET_FAST = [i.address for i in mb_ins if i.mnemonic == "bx" and i.op_str == "lr"]
PM = fn_range("prism_mem")
lit0 = ((MB[0] + 4) & ~3) + mb_ins[0].operands[1].mem.disp     # master_block's first literal (the cache word's address)
pm_ins = list(md.disasm(bytes(e0.uc.mem_read(PM[0], lit0 - PM[0])), PM[0]))
RET_PM = [i.address for i in pm_ins if i.mnemonic == "bx" and i.op_str == "lr"]
SLOW = RET_FAST[0] + 2 if RET_FAST else None                   # the old path's first instruction
check("master_block: one return, for the cached answer (bx lr); with the cache 0 it runs on into prism_mem, which follows "
      "it (no call, no push or pop, no other branch out); prism_mem returns with bx lr (twice)",
      len(RET_FAST) == 1 and sum(i.size for i in mb_ins) == len(code) and MB[1] == PM[0] and len(RET_PM) == 2
      and not any(i.mnemonic.startswith(("push", "pop", "ldm", "stm")) or i.mnemonic in ("bl", "blx") or "pc" in i.op_str.split(",")[0]
                  for i in mb_ins)
      and all(MB[0] <= i.operands[-1].imm <= PM[0] for i in mb_ins
              if (i.mnemonic.startswith("b") or i.mnemonic.startswith("cb")) and i.mnemonic not in ("bx", "bl", "blx")),
      ([f"{i.mnemonic} {i.op_str}" for i in mb_ins], hex(MB[1]), hex(PM[0]), RET_PM))
if fails:                                          # (2.6: no cache, nothing below can be measured against it)
    print(f"{fails} failed")
    sys.exit(1)
MODSYM = ("master_block", "j3_block", "bkp_enable", "master_block_b2", "j3_block_b2", "master_alloc")
XML = [None]


def run(b2live, cache, blocks):
    """-> dict of what the run saw"""
    r = dict(order=[], wrong=[], unset=[], slow_after=0, writes=[], clears=[], bdcr=[], dev=[], ni=[], calls=[], notes=[], d2d=[])
    files = {f"m{k}.wav": fwrig.wav16(16000, seed=60 + k) for k in range(8)}
    boot_seen = {"alloc": False}
    orig_boot = fwrig.Boot.boot

    def boot_hooks(self):
        u = self.uc

        def first(name):
            def h(uu, a, sz, d):
                if name == "master_alloc":
                    boot_seen["alloc"] = True
                    r["order"].append((name, self.stage))
                elif not boot_seen["alloc"]:
                    r["order"].append((name, self.stage))
            return h
        for n in MODSYM:
            if n in sym:
                u.hook_add(UC_HOOK_CODE, first(n), begin=sym[n] & ~1, end=sym[n] & ~1)

        def wr(uu, acc, a, sz, v, d):
            pc = uu.reg_read(UC_ARM_REG_PC)
            r["writes"].append((a, pc, self.stage))
        u.hook_add(UC_HOOK_MEM_WRITE, wr, begin=PMEM, end=PMEM + 7)
        u.hook_add(UC_HOOK_MEM_WRITE, wr, begin=CACHE, end=CACHE + 3)

        def clk(uu, acc, a, sz, v, d):
            if boot_seen["alloc"]:
                bit = BKPRAMEN if a == RCC_AHB4ENR else DBP
                if not (v & bit):
                    r["clears"].append((hex(a), hex(v), hex(uu.reg_read(UC_ARM_REG_PC))))
        u.hook_add(UC_HOOK_MEM_WRITE, clk, begin=RCC_AHB4ENR, end=RCC_AHB4ENR + 3)
        u.hook_add(UC_HOOK_MEM_WRITE, clk, begin=PWR_CR1, end=PWR_CR1 + 3)
        u.hook_add(UC_HOOK_MEM_WRITE, lambda uu, acc, a, sz, v, d: boot_seen["alloc"] and r["bdcr"].append(hex(uu.reg_read(UC_ARM_REG_PC))),
                   begin=RCC_BDCR, end=RCC_BDCR + 3)
        return orig_boot(self)
    fwrig.Boot.boot = boot_hooks
    try:
        s = fwrig.Sim(IMG, b2live, files)
    finally:
        fwrig.Boot.boot = orig_boot
    assert s.ok, s.b.crashes
    uc, ee = s.uc, s.e
    r["cache_after_boot"] = ee.r32(CACHE) & 0xFFFFFFFF
    r["block_after_boot"] = valid(ee.r32(PMEM) & 0xFFFFFFFF, ee.r32(PCHECK) & 0xFFFFFFFF)
    if not cache:
        ee.w32(CACHE, 0)                              # the old path at every call from here on
    s.settle(5)
    if XML[0] is None:
        x = s.save_project()[2].decode()
        def setp(prm, key, val):
            prm2, n = re.subn(rf'\b{key}="[^"]*"', f'{key}="{val}"', prm)
            return prm2 if n else f'{key}="{val}" ' + prm
        for k in range(8):
            row, col = k // 4, k % 4
            m = re.search(rf'<cell row="{row}" column="{col}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>', x)
            prm = setp(m.group(2), "polymode", 2)
            if k == 1:
                prm = setp(prm, "insfx", 1)                      # Phaser: insert.c's bank on a playing pad
            if k < 4:
                prm = setp(setp(prm, "fx1send", 400), "fx2send", 300)
            x = x.replace(m.group(0), f'<cell row="{row}" column="{col}" layer="0" filename="\\\\Kit\\\\m{k}.wav" type="sample">\n{m.group(1)}<params {prm}/>')
        NOTE = '<seqevent step="{k}" type="note" strtks="{t}" pitch="{v}" lencount="1" lentks="{n}"/>'
        for k in range(8):
            row, col = k // 4, k % 4
            cell = f'<cell row="{row}" column="{col}" layer="1" seqsublayer="0" type="noteseq">'
            m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
            prm = m.group(1).replace('dispmode="0"', 'dispmode="1"').replace('seqpadmapdest="0"', f'seqpadmapdest="{k}"').replace('seqplayenable="0"', 'seqplayenable="1"')
            ev = [(j * 40 + 10 * (k % 2), 48 + (j * 7 + k) % 24, 30 + 10 * (j % 3)) for j in range(32)]   # ~8 blocks apart
            x = x.replace(m.group(0), cell + prm + "<sequence>" + "".join(NOTE.format(k=j, t=t, v=v, n=n) for j, (t, v, n) in enumerate(ev)) + "</sequence>")
        XML[0] = x
    x = XML[0]

    def load(first):
        assert s.request_load(x.encode())[0]
        for _ in range(40):
            assert s.step(gui=True), s.b.crashes
        if not first:
            return 0                                   # (the first load's sequence objects are gone: not touched)
        mem = bytes(uc.mem_read(0xC0000000, 0x2000000))
        seqs, i, w = {}, 0, struct.pack("<I", 0x080D0744)
        while (i := mem.find(w, i)) >= 0:
            if i % 4 == 0:
                sid = struct.unpack_from("<I", mem, i + 0x18)[0]
                if sid & ~0x303 == 0x10000:
                    seqs[(sid >> 8 & 3, sid & 3)] = 0xC0000000 + i
            i += 4
        assert s.audio_block()
        now = struct.unpack("<q", uc.mem_read(ENGINE, 8))[0]
        s.call(0x08069C94, 0x24063F00, ENGINE, now & 0xFFFFFFFF, now >> 32, on="audio")
        t = struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]
        for k, q in sorted(seqs.items()):
            uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0")
            uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
            uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", t + 20 + 3 * (k[0] * 4 + k[1])))
            uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")
        return len(seqs)
    # per call: master_block's answer against the old path's at that moment, and the bits the skipped bkp_enable sets
    pend = []
    ret_fast = RET_FAST
    slow_now = [False]                                 # master_block took the old path: its return is prism_mem's bx lr

    def on_entry(u, a, sz, d):
        pend.append((valid(ee.r32(PMEM) & 0xFFFFFFFF, ee.r32(PCHECK) & 0xFFFFFFFF),
                     ee.r32(RCC_AHB4ENR) & BKPRAMEN and ee.r32(PWR_CR1) & DBP))

    def on_ret(slow):
        def h(u, a, sz, d):
            want, bits = pend.pop()
            got = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
            if got != want:
                r["wrong"].append((s.b.stage, hex(got), hex(want)))
            if not slow and not bits:
                r["unset"].append(s.b.stage)
            if slow:
                r["slow_after"] += 1
            CALLS[0] += 1
        return h
    CALLS, DEVN, NIN = [0], [0], [0]
    uc.hook_add(UC_HOOK_CODE, on_entry, begin=MB[0], end=MB[0])
    uc.hook_add(UC_HOOK_CODE, on_ret(False), begin=ret_fast[0], end=ret_fast[0])
    uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: slow_now.__setitem__(0, True), begin=SLOW, end=SLOW)
    slow_ret = on_ret(True)

    def pm_ret(u, a, sz, d):                           # prism_mem's own callers (master_on, Prism, TAPESCAM) pass here too
        if slow_now[0]:
            slow_now[0] = False
            slow_ret(u, a, sz, d)
    for a_ in RET_PM:
        uc.hook_add(UC_HOOK_CODE, pm_ret, begin=a_, end=a_)

    def dev(u, acc, a, sz, v, d):
        if s.b.stage.startswith("audio"):
            DEVN[0] += 1
    uc.hook_add(UC_HOOK_MEM_READ, dev, begin=RCC_AHB4ENR, end=RCC_AHB4ENR + 3)
    uc.hook_add(UC_HOOK_MEM_READ, dev, begin=PWR_CR1, end=PWR_CR1 + 3)

    def ni(u, a, sz, d):
        if s.b.stage.startswith("audio"):
            NIN[0] += 1
    uc.hook_add(UC_HOOK_CODE, ni, begin=MB[0], end=MB[1] - 1)

    r["seqs"] = load(True)
    s.setting(SETTINGS, P_CLIPPER, 1)
    def note(u, a, sz, d):
        sp = u.reg_read(UC_ARM_REG_SP)
        r["notes"].append((s.blocks, u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3),
                           ee.r32(sp) & 0xFFFFFFFF, ee.r32(sp + 4) & 0xFFFFFFFF))
    uc.hook_add(UC_HOOK_CODE, note, begin=0x0805CEF4, end=0x0805CEF4)
    try:
        uc.mem_map(DMA2D, 0x1000)
    except Exception:
        pass

    def d_cr(u, acc, a, sz, v, d):                    # the start bit reads back clear: the transfer is done
        cr = ee.r32(DMA2D) & 0xFFFFFFFF
        if cr & 1:
            u.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    surf = []                                          # the sources of the DMA2D's pixel-format conversions: the picture

    def d_w(u, acc, a, sz, v, d):
        r["d2d"].append((s.blocks, a - DMA2D, v & 0xFFFFFFFF))
        if a != DMA2D or not v & 1:
            return
        rd = lambda o: ee.r32(DMA2D + o) & 0xFFFFFFFF  # noqa: E731
        if (v >> 16) & 7 == 1 and rd(0x0C) not in surf:
            surf.append(rd(0x0C))
        if (v >> 16) & 7 == 3:                         # register-to-memory: the fill, at once
            nlr, omar, oor, opf, col = rd(0x44), rd(0x3C), rd(0x40) & 0xFFFF, rd(0x34) & 7, rd(0x38)
            pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
            for y in range(nl):
                u.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        u.mem_write(DMA2D + 4, struct.pack("<I", 2))
    uc.hook_add(UC_HOOK_MEM_WRITE, d_w, begin=DMA2D, end=DMA2D + 0xFFF)
    uc.hook_add(UC_HOOK_MEM_READ, d_cr, begin=DMA2D, end=DMA2D + 3)
    clk = {"t": 0, "spin": 0}

    def tick():                                        # test_guicost.py's clock: the DMA2D poll's own spin moves it
        lr = uc.reg_read(UC_ARM_REG_LR) & ~1
        if 0x0807ABC2 <= lr < 0x0807AC38:
            clk["spin"] += 1
            ee.ret(clk["t"] + clk["spin"])
            return
        clk["t"] += 1
        clk["spin"] = 0
        ee.ret(clk["t"])
    ee.stubs[fwrig.HAL_GETTICK] = tick
    uc.ctl_flush_tb()

    def screen(sid, ref=None):
        if ref is not None:
            uc.mem_write(fwrig.APP + 0x10, struct.pack("<IH", TAG_REF, ref))
            uc.mem_write(fwrig.APP + 0x28, struct.pack("<H", ref))
        ok, _ = s.call(0x0809EAEC, fwrig.APP, sid, 0, 0, on="gui")
        assert ok, s.b.crashes[-3:]
    pages = [(0x25, None), (0x1C, 0x01), (0x23, 0x300), (0x25, None), (0x1C, 0x10)]
    fb = hashlib.sha256()
    h = hashlib.sha256()
    mfx = [0, 1, 2, 3, 0]
    for b in range(blocks):
        if b % (blocks // 5) == 0:
            s.setting(SETTINGS, P_MFX, mfx[min(b // (blocks // 5), 4)])
            screen(*pages[min(b // (blocks // 5), 4)])
        if b == blocks * 3 // 4:
            load(False)                               # a second project load while it plays
        CALLS[0] = DEVN[0] = NIN[0] = 0
        assert s.audio_block(), s.b.crashes
        r["calls"].append(CALLS[0]); r["dev"].append(DEVN[0]); r["ni"].append(NIN[0])
        h.update(s.out())
        assert s.disk_step(), s.b.crashes
        if b % 4 == 0:
            assert s.gui_frame(), s.b.crashes
            fb.update(struct.pack("<II", ee.r32(0x500010AC) & 0xFFFFFFFF, ee.r32(0x5000112C) & 0xFFFFFFFF))   # LTDC layers
            for sa in surf:
                fb.update(bytes(uc.mem_read(sa, 320 * 240)))
    r["sha"] = h.hexdigest()[:16]
    r["fb"] = fb.hexdigest()[:16]
    r["surf"] = surf
    r["notes_sha"] = hashlib.sha256(repr(r["notes"]).encode()).hexdigest()[:16]
    r["blocks"] = blocks
    r["ma"] = MA
    return r


for b2live, nb in ((True, 120), (False, 64)):
    tag = "bank 2 paired" if b2live else "no BBEXTRA"
    A = run(b2live, True, nb)
    B = run(b2live, False, nb)
    first_mod = A["order"][0] if A["order"] else None
    check(f"{tag}: the boot runs master_alloc, in main, before any other mod code that finds the block (no master_block, "
          "j3_block, bkp_enable or bank 2's twins before it)", first_mod == ("master_alloc", "main"), A["order"][:4])
    check(f"{tag}: after the boot the cache holds the block the old path finds ({A['block_after_boot']:#x})",
          A["cache_after_boot"] == A["block_after_boot"] != 0, hex(A["cache_after_boot"]))
    w = A["writes"]
    check(f"{tag}: PRISM_MEM, PRISM_CHECK and the cache are written by master_alloc only, once (3 words)",
          len(w) == 3 and all(A["ma"][0] <= pc < A["ma"][1] for _, pc, _ in w) and sorted(a for a, _, _ in w) == [CACHE, PMEM, PCHECK],
          [(hex(a), hex(pc), st) for a, pc, st in w])
    check(f"{tag}: after master_alloc nothing clears BKPRAMEN or DBP, nothing writes RCC_BDCR", not A["clears"] and not A["bdcr"], (A["clears"], A["bdcr"]))
    tot = sum(A["calls"])
    check(f"{tag}: every master_block answer ({tot} calls, Master FX Off / VHS / Prism / Tape, two loads) is the old path's at that "
          "moment, and BKPRAMEN + DBP were already set at each", tot > 30 * nb and not A["wrong"] and not A["unset"], (A["wrong"][:3], A["unset"][:3]))
    check(f"{tag}: the old path never runs after the boot (the cache cleared: it runs at every call, {sum(B['calls'])})",
          A["slow_after"] == 0 and B["slow_after"] >= sum(B["calls"]) > 0 and not B["wrong"], (A["slow_after"], B["slow_after"]))
    check(f"{tag}: audio and note-ons byte for byte those of the old path ({nb} blocks: audio {A['sha']}, notes {A['notes_sha']}, "
          f"{len(A['notes'])} note-ons, {A['seqs']} sequences)",
          A["sha"] == B["sha"] and A["notes"] == B["notes"] and len(A["notes"]) > 0, (A["sha"], B["sha"], len(A["notes"]), len(B["notes"])))
    check(f"{tag}: screens: the picture ({', '.join(hex(a) for a in A['surf'])}, L8) and the LTDC's buffer the same after each "
          f"of {nb // 4} GUI frames ({A['fb']}), with 5 page changes; the same {len(A['d2d'])} DMA2D register writes",
          A["fb"] == B["fb"] and A["d2d"] == B["d2d"] and len(A["d2d"]) > 0 and A["surf"] == B["surf"] and len(A["surf"]) >= 1,
          (A["fb"], B["fb"], len(A["d2d"]), len(B["d2d"]), A["surf"]))
    dm, dmb = sum(A["dev"]) / nb, sum(B["dev"]) / nb
    check(f"{tag}: RCC_AHB4ENR + PWR_CR1 reads per audio block {dm:.1f} (old path {dmb:.1f}) under {DEV_CEIL}",
          dm <= DEV_CEIL < dmb, (dm, dmb))
    ni_ok = all(n == 4 * c for n, c in zip(A["ni"], A["calls"]))
    check(f"{tag}: master_block costs 4 instructions a call ({sum(A['ni'])} for {tot} calls; old path {sum(B['ni'])} in master_block alone)",
          ni_ok, [(n, c) for n, c in zip(A["ni"], A["calls"]) if n != 4 * c][:3])

print(f"{fails} failed")
sys.exit(1 if fails else 0)
