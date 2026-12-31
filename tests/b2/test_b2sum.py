"""b2_ok's sum over the bank-2 payload (src/b2/b2head.c) under Unicorn, on the patched image and this build's payload.

The first b2_live after the meter's start (cpu.c b2_paired) runs b2_ok and the ECC scan over the whole payload, in
whichever task asks first: test_wtdraw.py measures it inside the first GUI frame, and it grows with bank 2 (2.6: the
slice Directions' 4,496 B took that frame from 985,324 to 1,002,244 instructions, over its 1,000,000 ceiling).
Checked: b2_ok reads bank 2 exactly as before - the header words 0, 1, 2, then every payload word from 0x08100010 up,
once each, in order, 32 bits wide, then the sum word - and nothing else of bank 2; it says 1 for this build's payload
and 0 when any one word of the body (first, middle, last) or the sum differs, when the length is not a whole number of
flash words, is under 32 or is past sector 6, and when the magic or the id differs; it costs at most 4 instructions a
payload word plus 40 (the index loop it replaced: 7 a word).
NOT run: the flash's ECC (cpu.c b2_paired's scan: test_bank2.py), timing on the unit (instructions are counted).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_R0

from emu import Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
B2 = 0x08100000
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


payload = open("out/bank2.bin", "rb").read()
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.mem_write(B2, payload)
LEN = struct.unpack_from("<I", payload, 8)[0]
WORDS = (LEN - 16) // 4
check(f"this build's payload carries its own length ({LEN:,} B) and sum", LEN == len(payload) and
      struct.unpack_from("<I", payload, 12)[0] == sum(struct.unpack_from(f"<{WORDS}I", payload, 16)) & 0xFFFFFFFF,
      (LEN, len(payload)))

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
ninstr, count, reads = {}, [0], []


def _blk(u, addr, size, _d):
    n = ninstr.get((addr, size))
    if n is None:
        n = ninstr[(addr, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(addr, size)), addr)) or 1
    count[0] += n


uc.hook_add(UC_HOOK_BLOCK, _blk)
uc.hook_add(UC_HOOK_MEM_READ, lambda u, acc, addr, size, val, d: reads.append((addr, size)), begin=B2, end=B2 + 0x100000 - 1)


def b2_ok():
    count[0] = 0
    reads.clear()
    e.call("b2_ok", count=4_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


r = b2_ok()
want = [(B2, 4), (B2 + 4, 4), (B2 + 8, 4)] + [(B2 + 16 + 4 * i, 4) for i in range(WORDS)] + [(B2 + 12, 4)]
check("b2_ok says 1 for this build's payload", r == 1, r)
check(f"...reading bank 2 as before: words 0, 1, 2 of the header, the {WORDS:,} payload words once each from 0x08100010 up "
      "in order, 32 bits wide, then the sum word, and nothing else", reads == want,
      (len(reads), len(want), next(((i, reads[i], want[i]) for i in range(min(len(reads), len(want))) if reads[i] != want[i]), None)))
cost = count[0]
check(f"...in at most 4 instructions a payload word plus 40 ({cost:,} for {WORDS:,} words; the index loop: 7 a word)",
      0 < cost <= 4 * WORDS + 40, cost)


def variant(at, value):
    uc.mem_write(B2, payload)
    uc.mem_write(B2 + at, struct.pack("<I", value & 0xFFFFFFFF))
    v = b2_ok()
    uc.mem_write(B2, payload)
    return v


w = lambda off: struct.unpack_from("<I", payload, off)[0]
bad = {f"body word at +{off:#x}": variant(off, w(off) ^ 0x40) for off in (16, 16 + 4 * (WORDS // 2), LEN - 4)}
bad["sum word"] = variant(12, w(12) + 1)
bad["magic"] = variant(0, w(0) ^ 1)
bad["id"] = variant(4, w(4) ^ 0x100)
bad["length not a whole flash word"] = variant(8, LEN - 4)
bad["length under 32"] = variant(8, 0)
bad["length past sector 6"] = variant(8, 0xE0020)
check("...and 0 when one body word (first, middle, last), the sum, the magic or the id differs, or the length is not a "
      "whole number of 32-byte flash words, under 32 or past sector 6", all(v == 0 for v in bad.values()), bad)
# a shorter payload that is still whole and self-consistent: the sum stops at its length
short = 32 * ((LEN // 2) // 32)
body = payload[16:short]
uc.mem_write(B2 + 8, struct.pack("<II", short, sum(struct.unpack(f"<{len(body) // 4}I", body)) & 0xFFFFFFFF))
r_short = b2_ok()
reads_short = list(reads)
uc.mem_write(B2, payload)
check(f"...and a shorter whole payload ({short:,} B) is summed to its own length and no further",
      r_short == 1 and max(a for a, _ in reads_short) == B2 + short - 4, (r_short, hex(max(a for a, _ in reads_short))))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
