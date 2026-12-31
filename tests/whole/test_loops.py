"""2.6 inner loops: the filter's kernels (filter_dsp.c + filt_kern.inc) and Room's unrolled loops (fx2_room.c room,
room_glide). Faster, and bit for bit the same output as the loops they replace.

 1. FILTER, IDENTITY (and 500 more with FZ off / DN on and tiny inputs): 1,500 random filter_process blocks (45 % cross the centre or switch on/off, n of 1/7/33/64/128/256,
    stereo / mono / right only / one buffer for both, leading +0 frames, NaN / inf / 1e30 / denormals, with and without
    the SDRAM block, FZ+DN as on the unit) give the digest the previous loops gave (pinned, taken on the base).
 2. FILTER, COST: a steady 128-frame stereo block costs at most 11,050 instructions driven and 5,200 clean (the
    previous loops: 11,182 / 5,545).
 3. FILTER, WITHOUT BANK 2: b2_live() 0 -> stock's filter runs and no instruction of a kernel executes.
 4. FILTER, PLACEMENT: the 24 kernels sit in bank 2 (or ITCM), each in its own section, self-contained (no call, no
    literal load: copyable as they are), and nothing in the cave branches to one.
 5. ROOM, IDENTITY: 300 random room() blocks plus every buffer after them give the pinned digest (taken on the base;
    100 more with FZ+DN off and tiny inputs);
    the same for room_glide (Size moving: fxedit.h's room_len away from the lengths), 300 blocks.
 6. ROOM, COST: an 80-sample block costs at most 50,000 instructions (the rolled loops: 68,800); a gliding block at most
    55,000 (rolled: 77,238).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, math, os, random, re, struct, subprocess

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

from emu import RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
FAIL = []


def check(label, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    if not cond:
        FAIL.append(label)


f32 = lambda x: struct.unpack("<f", struct.pack("<f", x))[0]
e = Emu(IMG, ELF)
uc = e.uc
sym = e.sym
KERNELS = [f"fk_{f}h{h}{c}" for f in ("id0", "id1", "x00d0", "x10d1", "x11d1", "x00d1") for h in (0, 1) for c in ("st", "mo")]


def counter():
    n = [0]
    h = uc.hook_add(1 << 2, lambda u, a, sz, _: n.__setitem__(0, n[0] + 1))      # UC_HOOK_CODE
    return n, h


# ------------------------------------------------------------------------------------------------ 4. placement
ksize = {}
for line in subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 4 and p[3] in KERNELS:
        ksize[p[3]] = (int(p[0], 16) & ~1, int(p[1], 16))
check("filter: the 24 kernels are linked", sorted(ksize) == sorted(KERNELS), sorted(set(KERNELS) - set(ksize)))
in_b2 = lambda a: 0x08100000 <= a < 0x081C0000
in_itcm = lambda a: 0x400 <= a < 0x10000
check("filter: every kernel sits in bank 2's sectors 0-5 or in ITCM, never in the cave",
      all(in_b2(a) or in_itcm(a) for a, _ in ksize.values()), {k: hex(a) for k, (a, _) in ksize.items()})
hdr = subprocess.run(["arm-none-eabi-objdump", "-h", "out/obj/filter_dsp.o"], capture_output=True, text=True).stdout
check("filter: each kernel in its own section .text.<name> (placed by section)",
      all(f".text.{k} " in hdr + " " or f".text.{k}\n" in hdr for k in KERNELS), "")
b2img = open("out/bank2.bin", "rb").read()
cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
bad = []
for k, (a, sz) in ksize.items():
    if not in_b2(a):
        continue
    code = b2img[a - 0x08100000:a - 0x08100000 + sz]
    dec = list(cs.disasm(code, a))
    if sum(i.size for i in dec) != sz:
        bad.append((k, "not all decoded"))
    for ins in dec:
        if ins.mnemonic in ("bl", "blx", "bx") and not (ins.mnemonic == "bx" and ins.op_str == "lr"):
            bad.append((k, hex(ins.address), ins.mnemonic, ins.op_str))
        if "pc" in ins.op_str and ins.mnemonic.startswith(("ldr", "vldr", "ldm", "add", "adr")):
            bad.append((k, hex(ins.address), ins.mnemonic, ins.op_str))
        if ins.mnemonic.startswith("b") and ins.op_str.startswith("#"):
            t = int(ins.op_str[1:], 16)
            if not a <= t < a + sz:
                bad.append((k, hex(ins.address), "branch out", ins.op_str))
check("filter: the kernels are self-contained (no call, no literal pool, no branch out of the kernel)", not bad, bad[:6])
cave = open(IMG, "rb").read()[0xF1E78:0x100000]
kr = [(a, a + sz) for a, sz in ksize.values()]
hits = []
for off in range(0, len(cave) - 3, 2):                   # every halfword as the first of a 32-bit B.W / BL / BLX
    h1, h2 = struct.unpack_from("<HH", cave, off)
    if h1 >> 11 != 0b11110 or not h2 & 0x8000 or (h2 >> 12 & 5) == 0:
        continue
    s_, j1, j2 = h1 >> 10 & 1, h2 >> 13 & 1, h2 >> 11 & 1
    imm = (s_ << 24) | ((1 - (j1 ^ s_)) << 23) | ((1 - (j2 ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    imm -= (1 << 25) if s_ else 0
    t = 0x080F1E78 + off + 4 + imm
    if any(lo <= (t & ~3 if not h2 & 0x1000 else t) < hi for lo, hi in kr):
        hits.append(hex(0x080F1E78 + off))
check("filter: nothing in bank 1's cave branches to a kernel (bank 2 only)", not hits, hits)

# ------------------------------------------------------------------------------------------------ the filter rig
OBJ, PARAMS, PAD, BUF, LBUF, RBUF = 0x24060000, 0x24061000, 0x24062000, 0x24063000, 0x24064000, 0x24066000
values = {}


def param():
    uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", values.get(e.arg(0), 0.0)))[0])


e.stub(0x0806FB30, param)
e.w32(OBJ + 0x84, PARAMS)
uc.mem_map(0x38800000, 0x1000); uc.mem_map(0x58024000, 0x1000); uc.mem_map(0xC0000000, 0x200000)
APP_PADS, ARR = 0x24020088 + 0x1840, 0x24073000


def set_interp(v, row=1, col=2, sat=0):
    store = APP_PADS + row * 0xF0 + col * 0x30; arr = ARR + (row * 4 + col) * 0x40
    uc.mem_write(arr, struct.pack("<HHI", 0x8B, 0, 0) + struct.pack("<HHI", 0xF1, 0, v) + struct.pack("<HHI", 0xDB, 0, sat))
    e.w32(store + 4, arr); uc.mem_write(store + 10, struct.pack("<H", 3))


set_interp(0); e.w32(PAD + 0x18, 1 << 8 | 2); e.w32(PAD + 0x578, 0)


def sdram(on=True):
    e.w32(0x38800F70, 0xC0000000 if on else 0); e.w32(0x38800F74, 0xC0000000 ^ 0x5052534D)


sdram(True)
uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)   # FZ+DN as the unit
CLK = 0x2405FF74


def blk(L, R, layout, clock=None):
    n = len(L)
    if n:
        uc.mem_write(LBUF, struct.pack(f"<{n}f", *L)); uc.mem_write(RBUF, struct.pack(f"<{n}f", *R))
    lp, rp = {"st": (LBUF, RBUF), "mono": (LBUF, 0), "right": (0, RBUF), "same": (LBUF, LBUF)}[layout]
    uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, lp, rp, 0, int(rp != 0)))
    if clock is not None:
        e.w32(CLK, clock)
    e.call("filter_process", OBJ, BUF, PAD, 0, count=20_000_000)
    return bytes(uc.mem_read(LBUF, 4 * n)) + bytes(uc.mem_read(RBUF, 4 * n)) + bytes(uc.mem_read(OBJ, 0x80))


def tone(hz, b, ph=0.0, amp=0.4):
    return [f32(amp * math.sin(2 * math.pi * hz * (b * 128 + i) / 48000 + ph)) for i in range(128)]


# ------------------------------------------------------------------------------------------------ 1. filter identity
SPECIAL = [float("nan"), float("inf"), float("-inf"), 3e38, -3e38, 1e30, -1e30, 1e37, 1e-39, -1e-41]
kexec = [0]


def khooks():
    return [uc.hook_add(1 << 2, lambda u, a, sz, _: kexec.__setitem__(0, kexec[0] + 1), begin=lo, end=hi - 1) for lo, hi in kr]


def filter_digest(seed, trials, amps):
    rng, dig = random.Random(seed), hashlib.sha256()
    clock = 0
    for trial in range(trials):
        if trial % 30 == 0:
            uc.mem_write(OBJ + 4, b"\xa5" * 0x80)
            sdram(rng.random() < 0.85)
        n = rng.choice([128] * 6 + [64, 1, 7, 33, 256])
        layout = rng.choice(["st"] * 4 + ["mono", "right", "same"])
        r = rng.random()
        if r < 0.45:     # cross the centre / go on/off
            values[PARAMS + 8] = rng.choice([-1, 1]) * rng.choice([0.0, 1e-3, 0.05, 0.3, rng.random()])
        elif r < 0.7:
            values[PARAMS + 8] = rng.uniform(-1, 1)
        if rng.random() < 0.4:
            values[PARAMS + 0x44] = rng.choice([0.0, 0.3, 0.5, 0.5000001, 0.51, 0.75, 0.8, 1.0, rng.uniform(0.5, 1.0)])
        amp = rng.choice(amps)
        L = [f32(rng.uniform(-amp, amp)) for _ in range(n)]
        R = [f32(rng.uniform(-amp, amp)) for _ in range(n)]
        if n and rng.random() < 0.15:
            for _ in range(rng.choice([1, 2, 5])):
                (L if rng.random() < 0.6 else R)[rng.randrange(n)] = rng.choice(SPECIAL)
        if n and rng.random() < 0.2:      # a note starting inside the block: leading +0 frames
            z = rng.randrange(n)
            for i in range(z):
                L[i] = 0.0
                R[i] = 0.0
        if rng.random() < 0.9:
            clock += 128
        dig.update(blk(L, R, layout, clock=clock))
    return dig.hexdigest()[:16]


kh = khooks()
fd = filter_digest(2627, 1500, [0.01, 0.5, 1.0, 1.5, 4.0, 40.0])
for x in kh:
    uc.hook_del(x)
check("filter: 1,500 random blocks (crossings, on/off, every layout, specials, FZ+DN) give the previous loops' digest "
      f"2076b7000c506ad1 [{fd}]", fd == "2076b7000c506ad1", fd)
print(f"     kernel instructions executed in the digest run: {kexec[0]:,}")
# flush-to-zero off, default NaN on: denormal states run through every operation, the same bits. (With default NaN OFF
# a NaN's payload can come from the other operand of a commutative operation: the unit never runs so, below.)
FPSCR0 = uc.reg_read(UC_ARM_REG_FPSCR)
uc.reg_write(UC_ARM_REG_FPSCR, (FPSCR0 & ~0x03000000) | 0x02000000)
fd0 = filter_digest(2628, 500, [1e-37, 1e-35, 3e-38, 0.01, 1.0, 40.0])
uc.reg_write(UC_ARM_REG_FPSCR, FPSCR0)
FD_NOFZ = "5513a608ee9dbdbc"      # the previous loops (base), this rig
check(f"filter: 500 random blocks, tiny inputs (denormal states), FZ off / DN on, give the previous loops' digest "
      f"{FD_NOFZ} [{fd0}]", fd0 == FD_NOFZ, fd0)
# ...and the unit always runs with default NaN (and flush-to-zero): stock's reset sets FPSCR |= 0x03000000 and FPDSCR
# (0xE000EF3C, every task's FP context) |= 0x03000000, and that VMSR is the only FPSCR write in the image and bank 2
img = open(IMG, "rb").read()
fpw = []
for name, data, base in (("image", img, 0x08040000), ("bank2", b2img, 0x08100000)):
    for o in range(0, len(data) - 3, 2):
        h1, h2 = struct.unpack_from("<HH", data, o)
        if h1 == 0xEEE1 and h2 & 0x0FFF == 0x0A10:          # VMSR FPSCR, Rt
            fpw.append(base + o)
csm = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
rst = [(i.mnemonic, i.op_str) for i in csm.disasm(img[0x3E0:0x404], 0x080403E0)]
check("FP mode: the only FPSCR write is stock's reset (vmrs / orrs #0x3000000 / vmsr at 0x080403e0..e8), which also "
      "sets FPDSCR's FZ+DN (0xe000ef3c, 0x080403f4..0x08040402)",
      fpw == [0x080403E8] and rst[:3] == [("vmrs", "r0, fpscr"), ("orrs", "r0, r0, #0x3000000"), ("vmsr", "fpscr, r0")]
      and ("movw", "r1, #0xef3c") in rst and ("movt", "r1, #0xe000") in rst and ("orrs", "r0, r0, #0x3000000") in rst[4:],
      ([hex(a) for a in fpw], rst))

# ------------------------------------------------------------------------------------------------ 2. filter cost
sdram(True)
cost = {}
for nm, (k, res) in {"driven": (-0.5, 1.0), "clean": (-0.5, 0.3)}.items():
    uc.mem_write(OBJ + 4, b"\xa5" * 0x80)
    for b in range(4):
        values[PARAMS + 8], values[PARAMS + 0x44] = k, res
        if b == 3:
            cnt, h = counter()
        blk(tone(220, b), tone(330, b, 1.0), "st", clock=b * 128)
    uc.hook_del(h)
    cost[nm] = cnt[0]
check(f"filter: a steady 128-frame stereo block costs at most 11,050 instructions driven and 5,200 clean (the previous "
      f"loops: 11,182 / 5,545) [{cost['driven']:,} / {cost['clean']:,}]",
      cost["driven"] <= 11050 and cost["clean"] <= 5200, cost)

# ------------------------------------------------------------------------------------------------ 2b. every block's cost
# The switch blocks (crossing the centre, off -> on, on -> off, driven <-> clean) are the owner's peaks: none may cost more
# instructions than the base's loops (2.6 before the kernels, measured on that tree with this very rig), and the steady
# blocks keep the kernels' gain. Each sequence: blocks at the first setting, then the switch block and the block after it.
BASE_COST = {      # [switch block, block after], the base (C / 2.5 loops), this rig
    "st cross LP->HP clean": [11288, 5290], "st off->on LP clean": [6716, 5545], "st on->off clean": [8298, 150],
    "st cross LP->HP driven": [21513, 10918], "st off->on LP driven": [13094, 11182], "st on->off driven": [13932, 150],
    "st cross driven->clean": [17668, 5290],
    "mono cross LP->HP clean": [6300, 3110], "mono off->on LP clean": [3770, 3114], "mono on->off clean": [4918, 150],
    "mono cross LP->HP driven": [10934, 5933], "mono off->on LP driven": [6828, 6067], "mono on->off driven": [7743, 150],
    "mono cross driven->clean": [9256, 3110]}
STEADY_CAP = {"st steady LP clean": 5080, "st steady HP clean": 4817, "st steady LP driven": 10975,
              "st steady HP driven": 10713, "mono steady LP clean": 2836, "mono steady HP clean": 2701,
              "mono steady LP driven": 5788, "mono steady HP driven": 5652}     # the kernels (base: 5545 5290 11182 10918 3114 3110 5942 5808)


def seq_cost(seq, layout, keep):
    uc.mem_write(OBJ + 4, b"\xa5" * 0x80)
    out = []
    for b, (k, res) in enumerate(seq):
        values[PARAMS + 8], values[PARAMS + 0x44] = k, res
        cnt, h = counter()
        blk(tone(220, b), tone(330, b, 1.0), layout, clock=(b + 1) * 128)
        uc.hook_del(h)
        out.append(cnt[0])
    return out[-keep:]


sdram(True)
got = {}
for lay in ("st", "mono"):
    for nm, dr in (("clean", 0.3), ("driven", 1.0)):
        got[f"{lay} steady LP {nm}"] = seq_cost([(-0.5, dr)] * 4, lay, 1)[0]
        got[f"{lay} steady HP {nm}"] = seq_cost([(0.5, dr)] * 4, lay, 1)[0]
        got[f"{lay} cross LP->HP {nm}"] = seq_cost([(-0.5, dr)] * 3 + [(0.5, dr)] * 2, lay, 2)
        got[f"{lay} off->on LP {nm}"] = seq_cost([(0.0, dr)] * 3 + [(-0.5, dr)] * 2, lay, 2)
        got[f"{lay} on->off {nm}"] = seq_cost([(-0.5, dr)] * 3 + [(0.0, dr)] * 2, lay, 2)
    got[f"{lay} cross driven->clean"] = seq_cost([(-0.5, 1.0)] * 3 + [(0.5, 0.3)] * 2, lay, 2)
over = {k: (got[k], v) for k, v in BASE_COST.items() if got[k][0] > v[0] or got[k][1] > v[1]}
check("filter: no switch block (cross the centre, off->on, on->off, driven->clean; stereo and mono) nor the block after "
      "it costs more instructions than the base's loops", not over, over)
print("     switch blocks [switch, after] (base): " + "; ".join(f"{k} {got[k]} ({v})" for k, v in BASE_COST.items()))
over = {k: (got[k], v) for k, v in STEADY_CAP.items() if got[k] > v}
check("filter: every steady block (LP / HP, clean / driven, stereo / mono) costs at most the kernels' count "
      f"[{', '.join(f'{got[k]:,}' for k in STEADY_CAP)}]", not over, over)
# the placement checks above must not pass on an empty set: every kernel found, every one scanned for self-containment
check("filter: the placement checks saw all 24 kernels, and the self-contained scan read every one (none skipped)",
      len(ksize) == len(KERNELS) == 24 and sum(in_b2(a) for a, _ in ksize.values()) == 24,
      (len(ksize), sum(in_b2(a) for a, _ in ksize.values())))

# ------------------------------------------------------------------------------------------------ 3. without bank 2
FOBJ = 0x24068000
uc.mem_write(FOBJ, bytes(0x94))
seen = []
e.stub(0x080762D8, lambda: seen.append(e.arg(0)))
e.stub(sym["b2_live"] & ~1, value=0)
kexec[0] = 0
kh = khooks()
uc.mem_write(LBUF, struct.pack("<128f", *tone(220, 0)))
before = bytes(uc.mem_read(LBUF, 512))
uc.mem_write(BUF, struct.pack("<IIIIBB", 128, 128, LBUF, 0, 0, 0))
e.call("filter_process", FOBJ, BUF, PAD, 0, count=20_000_000)
for x in kh:
    uc.hook_del(x)
del e.stubs[sym["b2_live"] & ~1]
del e.stubs[0x080762D8]
check("filter, bank 2 not live: stock's filter runs, no kernel instruction executes and the block is left to stock",
      seen == [FOBJ] and kexec[0] == 0 and bytes(uc.mem_read(LBUF, 512)) == before, (seen, kexec[0]))

# ------------------------------------------------------------------------------------------------ the room rig
uc.mem_write(0x38800000, bytes(0x1000)); uc.mem_write(0x58024000, bytes(0x1000)); uc.mem_write(0xC0000000, bytes(0x200000))
ST, RP, IN, OL, OR_ = 0xC0000000, 0xC0000200, 0xC0000400, 0xC0000800, 0xC0000C00
BUFW = [0x08, 0x0b, 0x0e, 0x11, 0x14, 0x19, 0x1e, 0x21, 0x25, 0x27, 0x29, 0x2b]
BUFL = [512, 512, 512, 512, 1024, 1024, 8192, 8192, 8192, 8192, 8192, 8192]
a = 0xC0001000
BUFA = []
for w, l in zip(BUFW, BUFL):
    e.w32(ST + 4 * w, a); BUFA.append((a, l)); a += 4 * l
S = 0x38800A00


def fill_rand(rng):
    for (ad, l) in BUFA:
        uc.mem_write(ad, np.random.default_rng(rng.randrange(1 << 30)).uniform(-0.5, 0.5, l).astype(np.float32).tobytes())
    st = struct.pack("<III", 0x46583233, 1, rng.randrange(8192)) + struct.pack("<4H", *[rng.randrange(100) for _ in range(4)]) + \
        struct.pack("<8H", *[rng.randrange(4096) for _ in range(8)]) + bytes(rng.randrange(37) for _ in range(8)) + \
        struct.pack("<8f", *[f32(rng.uniform(-0.3, 0.3)) for _ in range(8)]) + struct.pack("<4I", *[rng.randrange(1 << 32) for _ in range(4)])
    uc.mem_write(S, st)


def room_block(n, decay, damp, rp, inp):
    uc.mem_write(ST, struct.pack("<2f", decay, damp))
    uc.mem_write(RP, struct.pack("<4f", *rp))
    uc.mem_write(IN, struct.pack(f"<{n}f", *inp))
    sp = STACK - 0x100
    e.w32(sp, n); e.w32(sp + 4, RP)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (ST, IN, OL, OR_)):
        uc.reg_write(r, v)
    uc.reg_write(UC_ARM_REG_SP, sp); uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(sym["room"] | 1, RET, count=20_000_000)
    return bytes(uc.mem_read(OL, 4 * n)) + bytes(uc.mem_read(OR_, 4 * n)) + bytes(uc.mem_read(S, 0x60))


# ------------------------------------------------------------------------------------------------ 5/6. room (fxedit off)
rng = random.Random(77)
fill_rand(rng)
tot = 0
for b in range(6):
    if b >= 2:
        cnt, h = counter()
    room_block(80, 0.6, 0.5, (1.0, 0.3, 0.25, 1.0), [f32(rng.uniform(-1, 1)) for _ in range(80)])
    if b >= 2:
        uc.hook_del(h); tot += cnt[0]
room_cost = tot // 4
dig = hashlib.sha256()
SPECIAL = [float("nan"), float("inf"), 1e30, -1e30, 1e-39]
for t in range(300):
    if t % 20 == 0:
        fill_rand(rng)
    n = rng.choice([79, 80, 80, 80, 1, 7, 64, 129])
    inp = [f32(rng.uniform(-2, 2)) for _ in range(n)]
    if rng.random() < 0.05:
        inp[rng.randrange(n)] = rng.choice(SPECIAL)
    rp = (rng.choice([0.5, 1.0, 2.0, rng.uniform(0.5, 2.0)]), rng.choice([0.0, 0.3, 1.0]), rng.choice([0, 0.25, 0.5]), rng.choice([0, 1.0, 0.5]))
    dig.update(room_block(n, rng.choice([0.0, 0.5, 0.93, 1.2]), rng.choice([0.0, 0.5, 1.0]), rp, inp))
dig.update(b"".join(bytes(uc.mem_read(ad, 4 * l)) for ad, l in BUFA))
rd_ = dig.hexdigest()[:16]
check(f"room: 300 random blocks and every buffer after them give the rolled loops' digest 9385d613a1d78e65 [{rd_}]",
      rd_ == "9385d613a1d78e65", rd_)
uc.reg_write(UC_ARM_REG_FPSCR, FPSCR0 & ~0x03000000)
rng0 = random.Random(78)
dig = hashlib.sha256()
for t in range(100):
    if t % 20 == 0:
        fill_rand(rng0)
    n = rng0.choice([79, 80, 80, 80, 1, 7, 64, 129])
    inp = [f32(rng0.uniform(-1, 1) * rng0.choice([1.0, 1e-36, 1e-38])) for _ in range(n)]
    rp = (rng0.choice([0.5, 1.0, 2.0]), rng0.choice([0.0, 0.3, 1.0]), rng0.choice([0, 0.25, 0.5]), rng0.choice([0, 1.0, 0.5]))
    dig.update(room_block(n, rng0.choice([0.0, 0.5, 0.93, 1.2]), rng0.choice([0.0, 0.5, 1.0]), rp, inp))
dig.update(b"".join(bytes(uc.mem_read(ad, 4 * l)) for ad, l in BUFA))
uc.reg_write(UC_ARM_REG_FPSCR, FPSCR0)
rd0 = dig.hexdigest()[:16]
RD_NOFZ = "a6782c1b1f2bf3d3"      # the rolled loops (base), this rig
check(f"room: 100 random blocks, tiny inputs, FZ+DN off, give the rolled loops' digest {RD_NOFZ} [{rd0}]", rd0 == RD_NOFZ, rd0)
check(f"room: an 80-sample block costs at most 50,000 instructions (rolled loops: 68,800) [{room_cost:,}]",
      room_cost <= 50000, room_cost)

# ------------------------------------------------------------------------------------------------ 5/6. room_glide
# fxedit_b2() live: RCC_AHB4ENR bit 28, master.c's block word + check, the J3 pointer (offsets from j3.h, as compiled)
pp = subprocess.run(["cc", "-E", "-P", "-Isrc", "-"], input='#include "core/j3.h"\nJ3_FXEDIT ; J3_PTR_OFFSET ;\n',
                    capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
J3_FXEDIT, J3_PTR = [eval(re.sub(r"(0x[0-9a-fA-F]+|\d+)[uU]", r"\1", x)) for x in pp.split(";")[:2]]
M, J3 = 0xC0040000, 0xC0100000
e.w32(0x580244E0, 1 << 28)
e.w32(0x38800F70, M); e.w32(0x38800F74, M ^ 0x5052534D); e.w32(M + J3_PTR, J3)
RL = J3 + J3_FXEDIT + 4                                  # struct fxedit: room_len[8] after its four bytes
LINE_LEN = [887, 1031, 1153, 1279, 1409, 1543, 1693, 1867]


def lens(size):
    out = []
    for k in range(8):
        l = f32(f32(float(LINE_LEN[k])) * f32(size))
        out.append(64 if l < 64.0 else 4000 if l > 4000.0 else int(l))
    return out


rng = random.Random(4242)
fill_rand(rng)
uc.mem_write(RL, struct.pack("<8f", *[float(x) for x in lens(1.0)]))
tot = 0
for b in range(6):                                       # cost: a gliding block (Size 1.0 -> 1.6, every line moving)
    if b == 2:
        uc.mem_write(RL, struct.pack("<8f", *[float(x) for x in lens(1.0)]))
    if b >= 2:
        cnt, h = counter()
    room_block(80, 0.6, 0.5, (1.6 if b >= 2 else 1.0, 0.3, 0.25, 1.0), [f32(rng.uniform(-1, 1)) for _ in range(80)])
    if b >= 2:
        uc.hook_del(h); tot += cnt[0]
        moving = [struct.unpack("<f", uc.mem_read(RL + 4 * k, 4))[0] for k in range(8)] != [float(x) for x in lens(1.6)]
glide_cost = tot // 4
check("room_glide: the cost rig's blocks glide (room_len still short of the new lengths)", moving)
dig = hashlib.sha256()
nglide = 0
for t in range(300):
    if t % 20 == 0:
        fill_rand(rng)
    n = rng.choice([79, 80, 80, 80, 1, 7, 64, 129])
    inp = [f32(rng.uniform(-2, 2)) for _ in range(n)]
    if rng.random() < 0.05:
        inp[rng.randrange(n)] = rng.choice(SPECIAL)
    size = rng.choice([0.5, 1.0, 2.0, rng.uniform(0.04, 3.0)])
    rp = (size, rng.choice([0.0, 0.3, 1.0, 7.5]), rng.choice([0, 0.25, 0.5]), rng.choice([0, 1.0, 0.5]))
    r = rng.random()
    if r < 0.15:     # every line where its length says: room()'s own loop, with fxedit live
        uc.mem_write(RL, struct.pack("<8f", *[float(x) for x in lens(size)]))
    elif r < 0.6:    # where each line read last: near, far, invalid (restart), exactly there
        to = lens(size)
        uc.mem_write(RL, struct.pack("<8f", *[f32(rng.choice([to[k] + rng.uniform(-3, 3), rng.uniform(64, 4000), 0.0,
                                                               float("nan"), 5000.0, float(to[k]), 64.0, 4000.0]))
                                             for k in range(8)]))
    before = bytes(uc.mem_read(RL, 32))
    dig.update(room_block(n, rng.choice([0.0, 0.5, 0.93, 1.2]), rng.choice([0.0, 0.5, 1.0]), rp, inp))
    after = bytes(uc.mem_read(RL, 32))
    nglide += before != after
    dig.update(after)
dig.update(b"".join(bytes(uc.mem_read(ad, 4 * l)) for ad, l in BUFA))
gd = dig.hexdigest()[:16]
GLIDE_DIGEST = "0591e16cb2d00499"      # the rolled loops (base), this rig
check(f"room_glide: 300 random blocks ({nglide} gliding), room_len and every buffer give the rolled loops' digest "
      f"{GLIDE_DIGEST} [{gd}]", gd == GLIDE_DIGEST, gd)
check(f"room_glide: a gliding 80-sample block costs at most 55,000 instructions (rolled loops: 77,238) [{glide_cost:,}]",
      glide_cost <= 55000, glide_cost)

print(f"{len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
