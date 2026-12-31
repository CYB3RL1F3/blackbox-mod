"""Stock's dead preset writer, reused for our code (cave.ld.in DEAD1 / DEAD2, patches/cave.py). The proof it is dead.

Two ranges of bank 1: DEAD2 0x08096754..0x08096ad4 = FUN_08096754 (the preset writer: both parts of its body and the
pool between them), DEAD1 0x08095328..0x080956b0 = the three helpers only it called (FUN_08095328, FUN_08095440, the
first block of FUN_0809557c) with their pools. Every Thumb encoding that can reach an address - BL / BLX / B.W / B<c>.W,
B, B<c>, CBZ / CBNZ, LDR literal (16 and 32 bit), ADR / ADR.W - is decoded at EVERY halfword of the image (data read as
code can only add suspects, never hide one), plus every 32-bit word as a pointer.
Checked on STOCK: nothing reaches into the ranges from outside them but the writer's five calls (savexml.c's sites),
FUN_0809557c's own further blocks, and three decodes that are the second halves of 32-bit instructions (Ghidra: no
instruction starts there - 0x0808f474 bl, 0x080964f6 / 0x080966c4 in FUN_080964f0).
Checked on the PATCHED image: the five calls go to savexml, every reference into the ranges lands on a symbol of ours,
the ranges hold out/dead1.bin / dead2.bin, and bank 2 holds no word pointing in.
Since the CYBERBOX audit, also: TBB / TBH tables, MOVW + MOVT pairs and the byte / halfword / doubleword / VLDR literal
loads are decoded; the rest of FUN_0809557c (DEAD_REST) is proved dead the same way instead of being taken on trust; the
three half-instruction decodes are proved by decoding from 16 earlier starts (all must step over them); nothing can
fall into either range from the code before it; and on the patched image every pointer word in bank 1 into the ranges
is one of ours.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import subprocess

BASE = 0x08040000
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
IMG = open("out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin", "rb").read()
B2 = open("out/bank2.bin", "rb").read()
# DEAD1 runs to 0x08095910 since 12-22 (the room fix, test_room.py): it took in DEAD_REST below, which this test had
# already proved dead and which was left unused until then (904 -> 1,512 bytes)
DEAD = ((0x08095328, 0x08095910), (0x08096754, 0x08096AD4))
WRITER_SITES = {0x08091968, 0x080921F2, 0x08092290, 0x08092750, 0x08092E14}
# the rest of FUN_0809557c after its first block (its body to the pop at 0x080958f8, its pool to 0x0809590f; FUN_08095910
# follows): called only from inside its own first block, so dead with it - proved below, not assumed. Now the end of DEAD1.
DEAD_REST = ((0x080956B0, 0x08095910),)
DEAD_ELSEWHERE = ()
MID_INSN = {0x0808F476, 0x080964F8, 0x080966C6}                          # second halves of 32-bit instructions (proved below)
# the last instruction before each range is an unconditional return, then only a nop and a literal pool
BEFORE = ((0x0809528C, 0x08095328), (0x0809674C, 0x08096754))
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def inside(a, ranges=DEAD):
    return any(lo <= a < hi for lo, hi in ranges)


def sext(v, bits):
    return v - (1 << bits) if v & (1 << (bits - 1)) else v


def targets(img, base, loads=True):
    """(site, target) for every encoding above, at every halfword (loads=False: branches and tables only)."""
    hw = struct.unpack(f"<{len(img) // 2}H", img[:len(img) // 2 * 2])
    out = []
    for i in range(len(hw) - 1):
        a, h1, h2 = base + 2 * i, hw[i], hw[i + 1]
        pc = a + 4
        if h1 >> 11 == 0b11110 and h2 >> 14 & 2:                         # 32-bit branch family
            s, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
            if h2 & 0x1000:                                                # BL / B.W (T4), BLX
                i1, i2 = 1 - (j1 ^ s), 1 - (j2 ^ s)
                off = sext((s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1), 25)
            else:                                                          # B<c>.W (T3)
                off = sext((s << 20) | (j2 << 19) | (j1 << 18) | ((h1 & 0x3F) << 12) | ((h2 & 0x7FF) << 1), 21)
            out.append((a, (pc + off) & ~1))
        if h1 >> 11 == 0b11100:                                            # B (T2)
            out.append((a, pc + sext((h1 & 0x7FF) << 1, 12)))
        if h1 >> 12 == 0b1101 and (h1 >> 8) & 0xF < 0xE:                   # B<c> (T1)
            out.append((a, pc + sext((h1 & 0xFF) << 1, 9)))
        if h1 & 0xF500 == 0xB100:                                          # CBZ / CBNZ
            out.append((a, pc + ((((h1 >> 9) & 1) << 6) | (((h1 >> 3) & 0x1F) << 1))))
        if loads and (h1 >> 11 == 0b01001 or h1 >> 11 == 0b10100):                   # LDR literal (T1), ADR (T1)
            out.append((a, (pc & ~3) + (h1 & 0xFF) * 4))
        if loads and h1 & 0xFF7F == 0xF85F:                                          # LDR.W literal
            out.append((a, (pc & ~3) + (1 if h1 & 0x80 else -1) * (h2 & 0xFFF)))
        if loads and (h1 & 0xFBFF == 0xF20F or h1 & 0xFBFF == 0xF2AF):               # ADR.W (add / sub)
            imm = ((h1 >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)
            out.append((a, (pc & ~3) + (-imm if h1 & 0xFBFF == 0xF2AF else imm)))
        if loads and h1 & 0xFF7F in (0xF81F, 0xF83F, 0xF91F, 0xF93F):                # LDRB / LDRH / LDRSB / LDRSH literal
            out.append((a, (pc & ~3) + (1 if h1 & 0x80 else -1) * (h2 & 0xFFF)))
        if loads and (h1 & 0xFF7F == 0xE95F or h1 & 0xFF3F == 0xED1F):               # LDRD literal, VLDR literal
            out.append((a, (pc & ~3) + (1 if h1 & 0x80 else -1) * (h2 & 0xFF) * 4))
        if h1 == 0xE8DF and h2 & 0xFFE0 == 0xF000:                          # TBB / TBH [pc, Rm]: the table follows
            m, half = h2 & 0xF, h2 & 0x10
            n = 32                                                         # count from the cmp Rm, #k before it
            for k in range(1, 8):
                c = hw[i - k] if i - k >= 0 else 0
                if c & 0xF800 == 0x2800 and (c >> 8) & 7 == m:
                    n = (c & 0xFF) + 1
                    break
            for e in range(n):
                o = 2 * i + 4 + e * (2 if half else 1)
                if o + 2 > len(img):
                    break
                v = struct.unpack_from("<H", img, o)[0] if half else img[o]
                out.append((a, pc + 2 * v))
        if loads and h1 & 0xFBF0 == 0xF240:                                          # MOVW Rd, #lo ... MOVT Rd, #hi
            rd, lo16 = (h2 >> 8) & 0xF, (h1 & 0xF) << 12 | ((h1 >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)
            for k in range(2, 16, 1):
                if i + k + 1 >= len(hw):
                    break
                g1, g2 = hw[i + k], hw[i + k + 1]
                if g1 & 0xFBF0 == 0xF2C0 and (g2 >> 8) & 0xF == rd:
                    hi16 = (g1 & 0xF) << 12 | ((g1 >> 10) & 1) << 11 | ((g2 >> 12) & 7) << 8 | (g2 & 0xFF)
                    out.append((a, (hi16 << 16 | lo16) & ~1))
                    break
    return out


def words(img, base):
    return [(base + o, struct.unpack_from("<I", img, o)[0]) for o in range(0, len(img) - 3, 2)]


# ---- stock: dead ----
ALL = DEAD
check("DEAD1 is the three helpers' whole closure: it ends where FUN_08095910 starts (a push), right after the pool of the "
      "pop at 0x080958f8, and holds all of DEAD_REST",
      DEAD[0][1] == DEAD_REST[0][1] == 0x08095910 and DEAD[0][0] < DEAD_REST[0][0]
      and struct.unpack_from("<H", STOCK, 0x08095910 - BASE)[0] == 0xE92D       # push.w {r4-r10, lr}
      and struct.unpack_from("<H", STOCK, 0x080958F8 - BASE)[0] == 0xE8BD,      # pop.w {r4-r11, pc}
      (hex(DEAD[0][1]), STOCK[0x08095910 - BASE:0x08095912 - BASE].hex(), STOCK[0x080958F8 - BASE:0x080958FA - BASE].hex()))
TGT = targets(STOCK, BASE)
rest_in = sorted({a for a, t in TGT if inside(t, DEAD_REST) and not inside(a, ALL)})
check("stock: the rest of FUN_0809557c is reached from nothing outside the closure (but half-instruction decodes)",
      set(rest_in) <= MID_INSN, [hex(a) for a in rest_in if a not in MID_INSN])
rest_ptr = [(hex(a), hex(w)) for a, w in words(STOCK, BASE) if inside(w & ~1, DEAD_REST) and not inside(a, ALL)]
check("...and no pointer word outside it points into it", not rest_ptr, rest_ptr[:6])
stray = sorted({a for a, t in TGT if inside(t) and not inside(a) and not inside(a, DEAD_ELSEWHERE)})
check("stock: nothing branches or loads into the two ranges but the writer's five calls (and three half-instruction decodes)",
      set(stray) <= WRITER_SITES | MID_INSN, [hex(a) for a in stray if a not in WRITER_SITES | MID_INSN])
check("...and all five calls are there to be redirected", WRITER_SITES <= set(stray), [hex(a) for a in WRITER_SITES - set(stray)])
ptr = [(hex(a), hex(w)) for a, w in words(STOCK, BASE) if inside(w & ~1) and not inside(a) and not inside(a, DEAD_ELSEWHERE)]
check("stock: no pointer word anywhere points into them (vtables, tables, pools)", not ptr, ptr[:6])



def length(h):
    return 4 if (h >> 11) in (0b11101, 0b11110, 0b11111) else 2


for m in sorted(MID_INSN):
    starts_hit = []
    for back in range(34, 66, 2):                                  # 16 earlier starts, decoded by instruction length
        a = m - back
        while a < m:
            a += length(struct.unpack_from("<H", STOCK, a - BASE)[0])
        starts_hit.append(a == m)
    check(f"{m:#x} is the second half of a 32-bit instruction from every one of 16 earlier decode starts",
          not any(starts_hit), sum(starts_hit))
for term, start in BEFORE:
    h = struct.unpack_from("<H", STOCK, term - BASE)[0]
    gap = [a for a, t in targets(STOCK, BASE, loads=False) if term < t < start]
    check(f"nothing falls into {start:#x}: a bx lr at {term:#x}, then only a nop and its pool, which nothing branches into",
          h == 0x4770 and struct.unpack_from("<H", STOCK, term + 2 - BASE)[0] == 0xBF00 and not gap, [hex(a) for a in gap])

# ---- the patched image ----
nm = subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.split("\n")
ours = {int(l.split()[0], 16) & ~1 for l in nm if len(l.split()) == 3 and inside(int(l.split()[0], 16) & ~1)}
check("the ranges hold code of ours (symbols placed there)", len(ours) > 0, ours)
calls = {a: t for a, t in targets(IMG, BASE) if a in WRITER_SITES}
check("the writer's five calls no longer go there", all(not inside(t) for t in calls.values()), {hex(a): hex(t) for a, t in calls.items()})
bad = sorted({(hex(a), hex(t)) for a, t in targets(IMG, BASE)
              if inside(t) and not inside(a) and not inside(a, DEAD_ELSEWHERE) and a not in MID_INSN and t not in ours
              and not (0x080F1E78 <= a < 0x08100000 and t in ours)})
# a load or branch from the cave lands on one of our symbols; from stock, only through a patched hook (also a symbol)
check("every branch / load into them from outside lands on one of our symbols", not bad, bad[:8])
for (lo, hi), name in zip(DEAD, ("dead1.bin", "dead2.bin")):
    code = open(f"out/{name}", "rb").read()
    check(f"{lo:#x}: holds out/{name} ({len(code)} of {hi - lo} bytes)",
          len(code) <= hi - lo and IMG[lo - BASE:lo - BASE + len(code)] == code)
check("everything after our code in each range is stock's bytes (nothing half-written)",
      all(IMG[lo - BASE + len(open(f'out/{n}', 'rb').read()):hi - BASE] == STOCK[lo - BASE + len(open(f'out/{n}', 'rb').read()):hi - BASE]
          for (lo, hi), n in zip(DEAD, ("dead1.bin", "dead2.bin"))))
p1 = [(hex(a), hex(w)) for a, w in words(IMG, BASE) if inside(w & ~1) and not inside(a, ALL) and (w & ~1) not in ours]
check("every pointer word in bank 1 (stock and cave) into the ranges is one of our symbols", not p1, p1[:6])
b2p = [(hex(a), hex(w)) for a, w in words(B2, 0x08100000) if inside(w & ~1)]
check("bank 2 holds no word pointing into them", not b2p, b2p[:6])

print(f"{fails} failed")
sys.exit(1 if fails else 0)
