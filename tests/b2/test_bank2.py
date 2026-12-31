"""Flash bank 2 AS IT IS ON THE TEST UNIT, against the image just built. The test that did not exist.

Bank 2 is programmed once and survives every bank 1 install; the image is rebuilt and reflashed constantly. Every
other suite used to load the bank 2 that the SAME build had just linked, so the two always agreed - while on the
test unit they had drifted apart, and Confetti crashed on every build from 3.2.m to 3.2.r:

    confetti_block + 0xa10 (bank 2):  bl rev4_step        the reverb, which lives in the cave
        as 3.2.r linked it:   bl 0x080f8e30  -> rev4_step
        as programmed (3.2.l): bl 0x080f8b40  -> by then, relapse_block + 0x3dc

Captured off the test unit 2026-10-11: PC relapse_block + 0x40a, LR confetti_block + 0xa14, a precise bus fault at
0x24cb8d7c. The pairing check passed throughout, because the id hashes bank 2's SOURCES and the sum only checked
the payload against itself.

Nothing here needs hardware. emu.py now loads the deployed payload by default, so this is the real pair.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct
import subprocess

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE

from emu import DEPLOYED_BANK2, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
B2, CAVE_LO, CAVE_HI, OLD_PIN = 0x08100000, 0x080F1E78, 0x08100000, 0x080F8B40

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


linked = open("out/bank2.bin", "rb").read()
# BANK2_NEW=1: this build goes out with a bank 2 of its own, which the card loader writes from BBEXTRA.BIN on the
# first boot. The payload to hold the image against is then the one it ships with, not the one on the test unit today.
NEW = os.environ.get("BANK2_NEW") == "1"
deployed = linked if NEW else open(DEPLOYED_BANK2, "rb").read()
funcs, funcs_all = {}, {}
for line in subprocess.run(["arm-none-eabi-nm", "-n", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) >= 3 and p[-2] in "TtWw":
        funcs[int(p[0], 16) & ~1] = p[-1]
        funcs_all[p[-1]] = int(p[0], 16) & ~1
# 2.7 FAST CODE (src/b2/itcm.c, build.sh): bank 2 stores .itcm's image at __itcm_lma, right after the header, but it is
# linked for - and runs from - ITCM at __itcm_vma. Its bytes are code at those addresses: every scan below decodes them
# there (at(o)), a branch inside the image lands in the image, and the payload proper is what follows it.
itcm = {p[-1]: int(p[0], 16) for p in (l.split() for l in subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True,
        text=True, check=True).stdout.splitlines()) if len(p) == 3 and p[-1] in ("__itcm_vma", "__itcm_end", "__itcm_lma")}
IV, IE, IOFF = itcm.get("__itcm_vma", 0), itcm.get("__itcm_end", 0), itcm.get("__itcm_lma", B2) - B2   # none: no image
IEND = IOFF + IE - IV                                     # bank2.bin offset where the payload proper starts


def at(o):
    """the address the byte at bank2.bin offset o runs at"""
    return IV + o - IOFF if IOFF <= o < IEND else B2 + o


def in_image(t):
    return IV <= t < IE


check(f"the ITCM image ({IE - IV:,} B, linked for {IV:#x}) is stored right after the header, 16-aligned at both ends, "
      "and inside ITCM above its first KB", IOFF == 16 and IV == 0x400 and IE <= 0x10000 and (IE - IV) % 16 == 0
      and IEND <= len(linked), itcm)

# --- 1. the build links the payload that is physically on the unit
if NEW:
    on_unit = open(DEPLOYED_BANK2, "rb").read()
    check("BANK2_NEW: the card file is the payload this build links", open("out/BBEXTRA.BIN", "rb").read() == linked)
    print(f"     (differs from the payload on the test unit in {sum(a != b for a, b in zip(linked, on_unit)) + abs(len(linked) - len(on_unit))} bytes)")
else:
    check("the bank 2 this build links is byte-identical to the payload on the test unit", linked == deployed,
          f"{sum(a != b for a, b in zip(linked, deployed))} bytes differ")

# --- 2. THE INVARIANT, since 3.3.c: bank 2 calls NOTHING in the cave
# The cave is relinked every build and its addresses move; bank 2 is written once and lives through every bank 1
# install. A branch from one into the other is the crash that hit every build from 3.2.m to 3.2.r. The reverb that
# Confetti and Prism share used to be the one such call (through a jump pinned at 0x080f8b40); it is in bank 2 now.
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)      # a Cortex-M: mrs / msr PRIMASK are its (pgm.c, 2.12)
# DATA in bank 2 is not code: the boot graphic (splash_img.c, 3.3.t) is ~21 KB of run-length bytes that decode as
# anything, branches included. Its symbols' ranges (nm -S) are skipped by the scan and the literal check.
data = []
for line in subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 4 and p[3] in ("splash_clut", "splash_colours", "splash_rle", "splash_rle_len"):   # .bank2 marks them T
        data.append((int(p[0], 16) - B2, int(p[0], 16) - B2 + int(p[1], 16)))


def in_data(o):
    return any(lo <= o < hi for lo, hi in data)


check("the boot graphic's tables are found and sit in bank 2", len(data) >= 4 and all(0 < lo < hi <= len(deployed) for lo, hi in data), data)
# THE BOUNDARIES ARE THE LINK'S OWN (TESTS-1, 12-21): its mapping symbols ($t = Thumb code from here on, $d = data from
# here on; nm --special-syms), the ones objdump disassembles by. Up to CYBERBOX the sweep stepped through the bytes
# guessing each instruction's length from its first halfword: a literal pool word whose high half looks like a 32-bit
# prefix (0xffff8001 at 0x08116794, wt_generate_frame's pool) made it step over the real instruction after it
# (0x08116798) without reading it, and the strict sweep then excused that instruction as a "second half" (decoded from
# the function's symbol start, which does the same guessing). A branch there would have been missed. Now every $t range
# is decoded from its start, an instruction at a time, and every direct branch in it (b, bl, b<c>, b<c>.w, cbz, cbnz)
# is checked.
from capstone import CS_GRP_CALL, CS_GRP_JUMP
from capstone import arm_const as ARM

maps = {}
for line in subprocess.run(["arm-none-eabi-nm", "--special-syms", "-n", "out/cave.elf"], capture_output=True, text=True,
                           check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 3 and p[2].split(".")[0] in ("$t", "$d", "$a") and B2 <= int(p[0], 16) < B2 + len(linked):
        maps.setdefault(int(p[0], 16) - B2, set()).add(p[2].split(".")[0])
    elif len(p) == 3 and p[2].split(".")[0] in ("$t", "$d", "$a") and in_image(int(p[0], 16)):
        maps.setdefault(IOFF + int(p[0], 16) - IV, set()).add(p[2].split(".")[0])   # the ITCM image, where it is stored
marks = sorted(maps)
code = [(o, marks[k + 1] if k + 1 < len(marks) else len(linked)) for k, o in enumerate(marks) if maps[o] == {"$t"}]
mdd = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
mdd.detail = True


def walk(blob):
    """Every instruction of bank 2's code ranges, from its true start -> (starts, second halves, offsets that do not
    decode, direct branches [(site, mnemonic, target)])"""
    starts, seconds, bad, branches = set(), set(), [], []
    for lo, hi in code:
        o = lo
        while o < hi:
            ins = list(mdd.disasm(blob[o:min(hi, o + 4)], at(o), 1))
            if not ins:
                bad.append(at(o))
                o += 2
                continue
            i = ins[0]
            starts.add(o)
            if i.size == 4:
                seconds.add(o + 2)
            if (CS_GRP_JUMP in i.groups or CS_GRP_CALL in i.groups) and i.operands and i.operands[-1].type == ARM.ARM_OP_IMM:
                branches.append((at(o), i.mnemonic, i.operands[-1].imm))
            o += i.size
    return starts, seconds, bad, branches


def strict_sweep(blob):
    """JOEBOX 2's sweep: every halfword after a non-branch decoded; the bl / b.w / blx it finds leaving bank 2"""
    hits, off = [], 16
    while off < len(blob) - 4:
        if in_data(off):
            off += 2
            continue
        h1, h2 = struct.unpack_from("<HH", blob, off)
        if (h1 & 0xF800) == 0xF000 and (h2 & 0xD000) in (0xD000, 0x9000, 0xC000):
            ins = list(md.disasm(blob[off:off + 4], at(off), 1))   # the ITCM image at the addresses it runs at
            if ins and ins[0].mnemonic in ("bl", "blx", "b"):
                tgt = int(ins[0].op_str.lstrip("#"), 16)
                if 0x08000000 <= tgt < 0x08200000 and not B2 <= tgt < B2 + len(blob):
                    hits.append(off)
                off += 4
                continue
        off += 2
    return hits


starts, seconds, undecoded, branches = walk(linked)
check(f"bank 2's code, as its mapping symbols mark it ({len(code)} $t ranges, {sum(h - l for l, h in code):,} B; "
      f"{len(marks) - len(code)} $d ranges between), decodes from end to end: {len(starts):,} instructions, each read "
      f"from its own start, {len(branches):,} direct branches", code and not undecoded and len(branches) > 1000
      and all(len(k) == 1 for k in maps.values()), ([hex(a) for a in undecoded[:5]], [hex(B2 + o) for o, k in maps.items() if len(k) > 1][:5]))
leaving = {}
outside = {}
for site, _, tgt in branches:
    if CAVE_LO <= tgt < CAVE_HI:
        leaving.setdefault(tgt, []).append(site)
    elif not (B2 + IEND <= tgt < B2 + len(linked) or in_image(tgt)):   # the payload proper, or the ITCM image where it runs
        outside.setdefault(tgt, []).append(site)
# the only way between the ITCM image and the rest is the linker's long-branch veneer (ldr.w pc, [pc]; its target word):
# each one in the image or in the payload proper (never in the cave), and each target inside one of the two
veneers = {}
for a, name in funcs.items():
    if name.endswith("_veneer"):
        o = a - IV + IOFF if in_image(a) else a - B2
        word = struct.unpack_from("<HHI", linked, o) if 0 <= o <= len(linked) - 8 else None
        veneers[name] = (a, word)
bad_veneers = {n: (hex(a), w) for n, (a, w) in veneers.items()
               if not (in_image(a) or B2 + IEND <= a < B2 + len(linked)) or not w or w[:2] != (0xF85F, 0xF000)
               or not (in_image(w[2] & ~1) or B2 + IEND <= (w[2] & ~1) < B2 + len(linked)) or not w[2] & 1}
check(f"every long-branch veneer ({len(veneers)}) sits in the ITCM image or in bank 2 and goes to Thumb code in one of "
      "the two: nothing reaches stock or the cave through one", not bad_veneers, bad_veneers)
# ... and JOEBOX 2's stricter sweep too, over the payload on the unit: whatever it finds must be the second half of a
# real 32-bit instruction (by the walk above), never an instruction start or data
unexplained = [B2 + o for o in strict_sweep(deployed) if o not in seconds]
check("JOEBOX 2's stricter sweep: every branch out of bank 2 it sees is the second half of a real 32-bit instruction",
      not unexplained, [hex(a) for a in unexplained])
check("no branch in bank 2 lands in the cave", not leaving, {hex(t): [hex(x) for x in sites] for t, sites in leaving.items()})
check("...and none leaves bank 2 at all: it is leaf DSP, calling only itself", not outside,
      {hex(t): [hex(x) for x in sites] for t, sites in outside.items()})
# the sweep must see what the old one could not: a branch into the cave planted at the first instruction after a
# mid-function literal pool, whose last two halfwords are made 0x0000 0xffff - which the old sweep read as a 16-bit
# instruction and a 32-bit prefix, and so stepped over the instruction after them
after_pool = [lo for lo, _ in code if marks.index(lo) and maps[marks[marks.index(lo) - 1]] == {"$d"}
              and lo - marks[marks.index(lo) - 1] >= 4 and B2 + lo not in funcs and lo >= IEND]   # (flash: the cave in reach)
c = after_pool[0]
tgt = CAVE_LO + 0x100
d = tgt - (B2 + c + 4)


def planted_branch(kind):
    """the walk's branches at c, with the pool before it ending 0x0000 0xffff and a branch of this kind at c to the cave:
    bl and b.w (T4: S, J1, J2 and a 24-bit offset), bne.w (T3: S, J2, J1 and a 20-bit offset)"""
    planted = bytearray(linked)
    struct.pack_into("<HH", planted, c - 4, 0x0000, 0xFFFF)
    if kind == "bne.w":
        hw = (0xF000 | ((d >> 20) & 1) << 10 | 1 << 6 | (d >> 12) & 0x3F,
              0x8000 | ((d >> 18) & 1) << 13 | ((d >> 19) & 1) << 11 | (d >> 1) & 0x7FF)
    else:
        s_, imm = (d >> 24) & 1, d & 0x1FFFFFF
        j1, j2 = 1 - (((imm >> 23) & 1) ^ s_), 1 - (((imm >> 22) & 1) ^ s_)
        hw = (0xF000 | (s_ << 10) | ((imm >> 12) & 0x3FF),
              (0xD000 if kind == "bl" else 0x9000) | (j1 << 13) | (j2 << 11) | ((imm >> 1) & 0x7FF))
    struct.pack_into("<HH", planted, c, *hw)
    return [x for x in walk(bytes(planted))[3] if x[0] == B2 + c]


got = {k: planted_branch(k) for k in ("bl", "b.w", "bne.w")}
check(f"...and it is not fooled by a pool: a bl, a b.w and a bne.w into the cave, each planted at {B2 + c:#010x}, the first "
      f"instruction after a mid-function pool ending 0x0000 0xffff (the old sweep's blind spot), are found",
      got == {k: [(B2 + c, k, tgt)] for k in got}, got)
check("the reverb is in bank 2 beside its two callers", B2 <= funcs_all.get("rev4_step", 0) < B2 + len(deployed), hex(funcs_all.get("rev4_step", 0)))
check("the old pinned jump is gone from the cave", "rev4_step_impl" not in funcs_all and funcs.get(OLD_PIN) != "rev4_step", funcs.get(OLD_PIN))
lits = [struct.unpack_from("<I", deployed, o)[0] for o in range(16, len(deployed) - 3, 4) if not in_data(o)]
check("bank 2 holds no data pointers into the cave", not [v for v in lits if CAVE_LO <= (v & ~1) < CAVE_HI])

# --- the payload's size: the card loader takes at most B2_LIMIT (b2.h; sectors 0-5, header included) and erases no more,
# so the link has to refuse anything bigger (src/link/cave.ld.in's BANK2 region): a payload that links and ships but that no
# unit will ever install is effects off and "!" on Tools for everyone (RELEASE-12)
import re
limit = int(re.search(r"#define B2_LIMIT\s+(0x[0-9a-fA-F]+)u?", open("src/b2/b2.h").read()).group(1), 16)
script = open("src/link/cave.ld.in").read()
region = re.search(r"BANK2 \(rx\) : ORIGIN = (0x[0-9a-fA-F]+), LENGTH = (0x[0-9a-fA-F]+)", script)


def link_bank2(n):
    """Link a bank 2 of a 16-byte header and n bytes of code with cave.ld.in, as build.sh links -> (linked, why not)"""
    d = "out/b2limit"
    os.makedirs(d, exist_ok=True)
    open(f"{d}/big.s", "w").write(f'.section .b2head,"a"\n.space 16\n.section .text.big,"ax"\n.space {n}\n')
    subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-c", "-o", f"{d}/big.o", f"{d}/big.s"], check=True)
    open(f"{d}/t.ld", "w").write(script.replace("@B2_OBJS@", f"{d}/big.o(.text .text.*)").replace("@DEAD1_OBJS@", "")
                                 .replace("@DEAD2_OBJS@", ""))
    r = subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-nostdlib", "-T", f"{d}/t.ld", "-Wl,-e,0",
                        "-o", f"{d}/t.elf", f"{d}/big.o"], capture_output=True, text=True)
    return r.returncode == 0, " / ".join(l.split(": ", 1)[-1] for l in r.stderr.splitlines() if "BANK2" in l)


fits, over = link_bank2(limit - 16), link_bank2(limit - 16 + 32)
check(f"bank 2's link region is the card loader's limit: {region and region.group(1)} + {region and region.group(2)} = "
      f"B2_LIMIT {limit:#x}; a payload of exactly that links, one flash word more does NOT ({over[1]}); this build's "
      f"{len(linked):,} B is inside it", region and int(region.group(1), 16) == B2 and int(region.group(2), 16) == limit
      and fits[0] and not over[0] and "BANK2" in over[1] and len(linked) <= limit, (region and region.groups(), fits, over))

# --- 3. the crash itself: Confetti's first block, on the real pair
e = Emu(IMAGE, "out/cave.elf")
for base, size in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x800000), (0x30000000, 0x10000)):
    e.uc.mem_map(base, size)
OBJ, VT, BUFS, CTX, BUS, IN = 0x30000000, 0x30001000, 0x30001100, 0x30001200, 0x30001300, 0x30001400
BUSL, BUSR, INL, INR, ARR = 0x30002000, 0x30002400, 0x30002800, 0x30002C00, 0x30003000
APPFX, N = 0x24020088 + 0x2FC0, 128
e.w32(OBJ, VT)
e.w32(VT + 0x54, 0x08046A15)
e.w32(OBJ + 0x18, 3 << 16)
e.uc.mem_write(OBJ + 0x1E, struct.pack("<H", 2))
e.uc.mem_write(OBJ + 0x2C, struct.pack("<f", 0.5))
e.uc.mem_write(OBJ + 0x21F, b"\x01")
for o, ptr, floats in ((0x30, 0xC0000000, 192256), (0x4C, 0xC0400000, 96256), (0x68, 0xC0500000, 192256)):
    e.w32(OBJ + o, ptr)
    e.w32(OBJ + o + 0x14, floats)
e.w32(BUFS, CTX)
e.uc.mem_write(CTX + 0x18, struct.pack("<f", 120.0))
for addr, l, r in ((BUS, BUSL, BUSR), (IN, INL, INR)):
    e.w32(addr, N)
    e.w32(addr + 4, N)
    e.w32(addr + 8, l)
    e.w32(addr + 12, r)
    e.uc.mem_write(addr + 0x10, b"\x00\x01")
e.stub(0x080548C8, value=1)
e.stub(0x0804F0D4)
e.stub(0x0804F270, lambda: e.w32(e.arg(2), IN))
e.stub(0x0805F37C, value=BUS)
ids = {"type": 0x197, "fb": 0x38, "size": 0x1E3, "tone": 0x1E7, "cfmode": 0x1EC, "cfdensity": 0x1ED, "cfcontour": 0x1EE, "cfspace": 0x1EF}
vals = dict(type=4, fb=500, size=5, tone=300, cfmode=0, cfdensity=500, cfcontour=500, cfspace=800)
e.uc.mem_write(ARR, b"".join(struct.pack("<HHI", ids[k], 0, v) for k, v in vals.items()))
e.w32(APPFX + 4, ARR)
e.uc.mem_write(APPFX + 10, struct.pack("<H", len(vals)))
e.uc.mem_write(INL, struct.pack(f"<{N}f", *([0.3] * N)))
e.uc.mem_write(INR, struct.pack(f"<{N}f", *([0.3] * N)))

check("with the pair as it is on the test unit, bank 2 is accepted as live", e.call("b2_live") == [] and e.uc.reg_read(66) == 1,
      e.uc.reg_read(66))                                   # 66 = UC_ARM_REG_R0

hits = {"impl": 0, "relapse": 0, "cave": 0}
impl, relapse = e.sym["rev4_step"] & ~1, e.sym["relapse_block"] & ~1
confetti = e.sym["confetti_block"] & ~1
e.uc.hook_add(UC_HOOK_CODE, lambda *_: hits.__setitem__("impl", hits["impl"] + 1), begin=impl, end=impl)
e.uc.hook_add(UC_HOOK_CODE, lambda *_: hits.__setitem__("relapse", hits["relapse"] + 1), begin=relapse, end=relapse + 1700)
err = None
try:
    for _ in range(20):                                    # 3.3.y: the type change clears the lines over ~15 blocks,
        e.call("munchi_process", OBJ, BUFS, count=200_000_000)   # then Confetti's first blocks (the one that died)
except Exception as exc:
    err = exc
check("CONFETTI'S FIRST BLOCKS RUN: the crash on the test unit does not happen", err is None, str(err))
check(f"Confetti's Space reaches the reverb, which is now in bank 2 with it ({hits['impl']} entries at {impl:#010x})",
      hits["impl"] > 0 and B2 <= impl < B2 + len(deployed), hits)
check("...and never in relapse_block, which is where the stale call used to land", hits["relapse"] == 0, hits)
out = struct.unpack(f"<{N}f", e.uc.mem_read(BUSL, 4 * N))
check("the output is finite", all(v == v and abs(v) < 100 for v in out))

# --- 4. the failure mode, reconstructed: a payload that is internally consistent but was linked for another cave
# This is exactly what was on the test unit. b2_ok() passes it (right id, sum matches its own contents); only the sum
# bank 1 carries for the payload it was LINKED against can tell.
stale = bytearray(deployed)
site = (e.sym["confetti_block"] & ~1) - B2 + 0x40            # one instruction's worth of difference, anywhere in the code
stale[site] ^= 0x40
body = bytes(stale[16:])
struct.pack_into("<I", stale, 12, sum(struct.unpack(f"<{len(body) // 4}I", body)) & 0xFFFFFFFF)
e2 = Emu(IMAGE, "out/cave.elf")
for base, size in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x800000), (0x30000000, 0x10000)):
    e2.uc.mem_map(base, size)                     # backup SRAM first: the pairing scan leaves its mark there (3.3.a)
e2.uc.mem_write(B2, bytes(stale))
e2.call("b2_ok")
ok_alone = e2.uc.reg_read(66)
e2.call("b2_live")
check("a payload linked for a different cave still passes the old check (right id, self-consistent sum)", ok_alone == 1, ok_alone)
check("...but is REJECTED now: bank 1 knows the sum of the payload it was linked against", e2.uc.reg_read(66) == 0, e2.uc.reg_read(66))

# --- 4b. WITH BANK 2 OFF, CONFETTI MUST BECOME THE PLAIN DELAY - ONCE. Until 3.2.u it cleared the delay's three
# lines on every block in that state (4.5 ms of work in a 2.67 ms block): the test unit ran at 103 blocks a second with
# the button lights stuttering while bank 2 was being rewritten on 2026-10-11. e2 above holds a rejected payload.
e2.uc.mem_write(OBJ, bytes(e.uc.mem_read(OBJ, 0x4000)))                # the same delay object, buffers and store
e2.uc.mem_write(APPFX, bytes(e.uc.mem_read(APPFX, 0x18)))
events = []
e2.stub(0x080548C8, lambda: events.append("stock"), value=1)
e2.stub(0x0806AAC0, lambda: events.append("clear"))
e2.stub(0x0804F0D4)
e2.stub(0x0804F270, lambda: e2.w32(e2.arg(2), IN))
e2.stub(0x0805F37C, value=BUS)
e2.w32(0x38800B14, (0x4D32 << 16) | 1)                                 # Munchi ran last
per_block = []
for _ in range(24):
    events.clear()
    e2.call("munchi_process", OBJ, BUFS, count=200_000_000)
    per_block.append((events.count("clear"), events.count("stock"), (e2.r32(0x38800B14) & 0xFFFFFFFF) >> 16 == 0x4D43))
clr = [c for _, _, c in per_block]
k = clr.index(False) if False in clr else len(clr)
check(f"bank 2 off + Confetti selected: the lines are cleared ONCE (by the slot, over {k} blocks: 3.3.y), then left alone",
      10 <= k <= 20 and not any(clr[k:]) and all(c == 0 for c, _, _ in per_block), per_block)
check("...and the stock delay runs every block in its place after that", all(st == 1 for _, st, _ in per_block[k:]) and
      all(st == 0 for _, st, _ in per_block[:k]), per_block)

# --- 5. THE FLASH HAS TO READ CLEANLY TOO (3.2.t). The payload on the test unit was byte-perfect and still misread one
# word read in 700: the chip corrects a single flipped bit silently and bus-faults on two. b2_paired now clears the
# ECC flags, reads every flash word of the payload sixteen times past the data cache, and refuses bank 2 if the
# uncorrectable flag is set (since 2.7 a corrected error, whose bits were read right, no longer refuses it). Here the flash controller is modelled just far enough: a write to CCR2 clears flags in SR2, and a read
# hook can raise SNECCERR or DBECCERR the way a marginal word would.
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

SR2_REG, CCR2_REG, DCIMVAC_REG, SNECC, DBECC = 0x52002110, 0x52002114, 0xE000EF5C, 1 << 25, 1 << 26


def boot_check(stale_flag=False, misread_on=None, flag=SNECC):
    """One fresh boot's verdict. misread_on: raise flag on that payload read (counted from 0), or never."""
    em = Emu(IMAGE, "out/cave.elf")
    em.uc.mem_map(0x38800000, 0x1000)                    # backup SRAM + its clock: the scan's mark (3.3.a)
    em.uc.mem_map(0x58024000, 0x1000)
    seen = {"reads": 0, "inval": 0, "words": set()}
    em.w32(SR2_REG, flag if stale_flag else 0)

    def on_write(uc, access, addr, size, value, _):
        if addr == CCR2_REG:
            em.w32(SR2_REG, em.r32(SR2_REG) & ~value & 0xFFFFFFFF)
        elif addr == DCIMVAC_REG:
            seen["inval"] += 1
            seen["last_inval"] = value

    def on_read(uc, access, addr, size, value, _):
        if seen.get("last_inval") == addr:               # a read of a line just dropped from the cache: a real one
            if seen["reads"] == misread_on:
                em.w32(SR2_REG, em.r32(SR2_REG) | flag)
            seen["reads"] += 1
            seen["words"].add(addr)
            seen["last_inval"] = None

    em.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=0x52002000, end=0x52002FFF)
    em.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=0xE000EF00, end=0xE000EFFF)
    em.uc.hook_add(UC_HOOK_MEM_READ, on_read, begin=B2, end=B2 + len(deployed) - 1)
    em.call("b2_live", count=5_000_000)
    return em.uc.reg_read(66), seen


words = len(deployed) // 32
live, seen = boot_check()
check("a payload that reads cleanly is accepted", live == 1, live)
check(f"every one of the {words} flash words is read, sixteen times over ({seen['reads']:,} real reads)",
      len(seen["words"]) == words and seen["reads"] == 16 * words, (len(seen["words"]), seen["reads"]))
check("each of those reads is forced past the data cache first", seen["inval"] >= seen["reads"], seen["inval"])
for kind, flag in (("corrected", SNECC), ("uncorrectable", DBECC)):
    live, _ = boot_check(stale_flag=True, flag=flag)
    check(f"a {kind} flag left over from before the scan does not condemn a good payload (it is cleared first)", live == 1, live)
for label, n in (("the very first read", 0), ("a read in the middle", 8 * words + 123), ("the very last read", 16 * words - 1)):
    live, _ = boot_check(misread_on=n, flag=DBECC)
    check(f"ONE uncorrectable error on {label} -> bank 2 is refused, and the effects bypass", live == 0, live)
    live, _ = boot_check(misread_on=n)
    check(f"ONE corrected bit error on {label} -> read right, so bank 2 stays on (2.7)", live == 1, live)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
