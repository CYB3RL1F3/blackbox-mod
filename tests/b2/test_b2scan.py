"""The bank-2 integrity check's cost per word (b2head.c b2_ok, cpu.c b2_paired's ECC scan) under Unicorn, on
the patched image and this build's payload.

The first b2_live after the meter's start runs b2_ok's sum and the sixteen-pass ECC scan over the whole payload, in
whichever task asks first: test_wtdraw.py measures it inside the first GUI frame, and it grows with bank 2 (2.6: 335 KB
of bank 2 took that frame to 1,008,850 instructions, over its 1,000,000 ceiling; 4 instructions a summed word and 4 a
scanned flash word).
Checked, for this build's payload (an even count of flash words), the same payload one flash word shorter (odd), and
payloads of one and two flash words (each self-consistent, b2_expect_sum set to its sum):
- b2_live's every access to bank 2 and to DCIMVAC, in order, is exactly the check as it was: b2_ok reads words 0, 1, 2
  of the header, every payload word once from 0x08100010 up, 32 bits wide, then the sum word; b2_paired reads the sum
  word and the length; then sixteen passes, each: the window watchdog fed once (WWDG_CR = 0xFF), then for every flash
  word from 0x08100000 up, DCIMVAC = its address, then one 32-bit read of it; then (2.7, itcm.c, after a clean scan only) the fast code's image at __itcm_lma read twice
  in order, 32 bits wide - the copy into ITCM, then its read-back - nothing else of bank 2; the verdict is 1;
- b2_ok costs at most 7 instructions per 4 payload words plus 40 (it was 4 a word), and the whole first b2_live at most
  that plus 3 instructions per scanned flash word plus 400 (the scan was 4 a word), plus 11 per 8 bytes of the ITCM image;
- one UNCORRECTABLE ECC error on the first or the last of the scan's reads gives 0, 0; a CORRECTED one there gives 1, 1
  (2.7: the chip handed over the right bits; up to 2.6 it gave 0 too); a flag of either kind left over from before the
  scan gives 1.
Without bank 2 (erased flash, or another build's id): b2_live says 0 and reads only the header words it always read
(word 0; words 0 and 1), b2_present says 0, and nothing is scanned.
Stack (disassembly): b2_ok calls nothing and pushes no more than b2_step, so the deepest point of b2_paired and of
b2_present (each also calls b2_step) is unchanged.
NOT run: the flash's own ECC logic and timing on the unit (instructions are counted, not cycles).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import subprocess

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0

from emu import Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
B2, B2_END = 0x08100000, 0x081C0000
SR2, CCR2, DCIMVAC, SNECC, DBECC, MARK = 0x52002110, 0x52002114, 0xE000EF5C, 1 << 25, 1 << 26, 0x388003C8
WWDG_CR = 0x50003000
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


payload = open("out/bank2.bin", "rb").read()
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.mem_map(0x38800000, 0x1000)                           # backup SRAM (the scan's mark) and RCC (its clock)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0x50003000, 0x1000)                           # the window watchdog
EXPECT = e.sym["b2_expect_sum"]
expect0 = e.r32(EXPECT)

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
ninstr, count, events, st = {}, [0], [], {"misread": None, "reads": 0, "inval": None, "flag": SNECC}


def _blk(u, addr, size, _d):
    n = ninstr.get((addr, size))
    if n is None:
        n = ninstr[(addr, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(addr, size)), addr)) or 1
    count[0] += n


def _wr(u, acc, addr, size, value, _d):
    if addr == DCIMVAC:
        events.append(("i", value & 0xFFFFFFFF))
        st["inval"] = value & 0xFFFFFFFF
    elif addr == CCR2:
        e.w32(SR2, e.r32(SR2) & ~value & 0xFFFFFFFF)
    elif 0x50003000 <= addr < 0x50004000:
        events.append(("wdg", addr, value & 0xFFFFFFFF))


def _rd(u, acc, addr, size, value, _d):
    events.append(("r", addr, size))
    if st["inval"] == addr:                              # a scan read: the line was just dropped from the cache
        if st["reads"] == st["misread"]:
            e.w32(SR2, e.r32(SR2) | st["flag"])
        st["reads"] += 1
        st["inval"] = None


uc.hook_add(UC_HOOK_BLOCK, _blk)
uc.hook_add(UC_HOOK_MEM_WRITE, _wr, begin=0x52002000, end=0x52002FFF)
uc.hook_add(UC_HOOK_MEM_WRITE, _wr, begin=0xE000EF00, end=0xE000EFFF)
uc.hook_add(UC_HOOK_MEM_WRITE, _wr, begin=0x50003000, end=0x50003FFF)
uc.hook_add(UC_HOOK_MEM_READ, _rd, begin=B2, end=B2_END - 1)


def run(fn, misread=None, stale=False, flag=SNECC):
    """one fresh boot's first call of fn: (r0, instructions, events). flag: the ECC flag a misread raises / stale leaves"""
    e.meter_up()                                         # b2chk clean: not checked yet this boot
    e.w32(MARK, 0)                                       # no mark left by an earlier boot
    e.w32(SR2, flag if stale else 0)
    st.update(flag=flag, misread=misread, reads=0, inval=None)
    events.clear()
    count[0] = 0
    e.call(fn, count=8_000_000)
    return uc.reg_read(UC_ARM_REG_R0), count[0], list(events)


def install(body_len):
    """a self-consistent payload of body_len bytes (header included) from this build's, bank 1 expecting its sum"""
    uc.mem_write(B2, b"\xff" * (B2_END - B2))
    p = bytearray(payload[:body_len])
    s = sum(struct.unpack_from(f"<{(body_len - 16) // 4}I", p, 16)) & 0xFFFFFFFF
    struct.pack_into("<II", p, 8, body_len, s)
    uc.mem_write(B2, bytes(p))
    e.w32(EXPECT, s)


def first_diff(got, want):
    return len(got), len(want), next(((i, got[i], want[i]) for i in range(min(len(got), len(want))) if got[i] != want[i]), None)


def want_ok(n):
    return [("r", B2, 4), ("r", B2 + 4, 4), ("r", B2 + 8, 4)] + [("r", a, 4) for a in range(B2 + 16, B2 + n, 4)] + \
           [("r", B2 + 12, 4)]


ITCM_LMA, ITCM_BYTES = e.sym["__itcm_lma"], e.sym["__itcm_end"] - e.sym["__itcm_vma"]   # src/b2/itcm.c's image (build.sh)


def want_live(n):
    scan = [("wdg", WWDG_CR, 0xFF)] + [x for a in range(B2, B2 + n, 32) for x in (("i", a), ("r", a, 4))]
    itcm = [("r", a, 4) for a in range(ITCM_LMA, ITCM_LMA + ITCM_BYTES, 4)]   # itcm_load: the copy, then the read-back
    return want_ok(n) + [("r", B2 + 12, 4), ("r", B2 + 8, 4)] + 16 * scan + 2 * itcm


LEN = struct.unpack_from("<I", payload, 8)[0]
check(f"this build's payload: {LEN:,} B, a whole number of flash words ({LEN // 32:,})", LEN == len(payload) and LEN % 32 == 0)
for n in (LEN, LEN - 32, 32, 64):
    words, groups, flash = (n - 16) // 4, (n - 16) // 16, n // 32
    install(n)
    tag = f"{n:,} B ({flash:,} flash word{'s' if flash > 1 else ''}, {'odd' if flash % 2 else 'even'})"
    r_ok, c_ok, ev_ok = run("b2_ok")
    w_ok = want_ok(n)
    check(f"{tag}: b2_ok says 1, reading header words 0, 1, 2, the {words:,} payload words once each in order (32 bits "
          "wide), then the sum word, nothing else", r_ok == 1 and ev_ok == w_ok, (r_ok, first_diff(ev_ok, w_ok)))
    check(f"...in at most 7 instructions per 4 payload words plus 40 ({c_ok:,} for {words:,} words; it was 4 a word)",
          0 < c_ok <= 7 * groups + 40, c_ok)
    r, c, ev = run("b2_live")
    w = want_live(n)
    check(f"...b2_live says 1: the same sum, the sum word and length, then 16 passes, the watchdog fed before each, of DCIMVAC = a, read a, over every "
          f"flash word in order, then the {ITCM_BYTES:,}-byte ITCM image read twice in order, and nothing else of bank 2",
          r == 1 and ev == w,
          (r, first_diff(ev, w)))
    check(f"...the whole first b2_live in at most b2_ok's ceiling + 3 per scanned flash word + 400 + 11 per 8 bytes of "
          f"the ITCM image ({c:,}; scan and copy {c - c_ok:,} for {16 * flash:,} reads and {ITCM_BYTES:,} B; it was 4 a read)",
          0 < c <= 7 * groups + 40 + 3 * 16 * flash + 400 + 11 * ITCM_BYTES // 8, c)
    if n == LEN:
        print(f"    this build: b2_ok {c_ok:,}, first b2_live {c:,} instructions")
    if n in (LEN, LEN - 32):
        for kind, flag, want in (("UNCORRECTABLE", DBECC, (0, 0, 1)), ("uncorrectable and a corrected", DBECC | SNECC, (0, 0, 1)),
                                 ("corrected", SNECC, (1, 1, 1))):
            verdicts = tuple(run("b2_live", flag=flag, **kw)[0] for kw in (dict(misread=0), dict(misread=16 * flash - 1),
                                                                          dict(stale=True)))
            check(f"...one {kind} ECC error on the first / the last scan read -> {want[0]}, {want[1]}; a stale flag, cleared "
                  "first -> 1", verdicts == want, verdicts)

# ---- without bank 2 ----
uc.mem_write(B2, b"\xff" * (B2_END - B2))
e.w32(EXPECT, expect0)
r, _, ev = run("b2_live")
r2, _, ev2 = run("b2_present")
check("erased bank 2: b2_live says 0 having read only header word 0, nothing scanned; b2_present says 0",
      r == 0 and ev == [("r", B2, 4)] and r2 == 0, (r, ev[:4], r2))
uc.mem_write(B2, payload)
e.w32(B2 + 4, e.r32(B2 + 4) ^ 0x100)
r, _, ev = run("b2_live")
check("another build's id: b2_live says 0 having read only header words 0 and 1, nothing scanned",
      r == 0 and ev == [("r", B2, 4), ("r", B2 + 4, 4)], (r, ev[:4]))
uc.mem_write(B2, payload)

# ---- stack: b2_ok's frame against b2_step's (disassembly) ----


def frame(name):
    """bytes pushed at entry, and whether the function calls anything or moves sp otherwise"""
    a = e.sym[name] & ~1
    size = next(int(l.split()[1], 16) for l in subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True,
                                                              text=True).stdout.splitlines()
                if len(l.split()) == 4 and l.split()[3] == name)
    ins = list(md.disasm(bytes(uc.mem_read(a, size)), a))
    regs = ins[0].op_str.strip("{}").split(", ") if ins[0].mnemonic == "push" else []
    other = any(i.mnemonic in ("bl", "blx") or (i.mnemonic.startswith("sub") and i.op_str.startswith("sp")) or
                (i.mnemonic == "push" and i is not ins[0]) for i in ins)
    return 4 * len(regs), other


f_ok, f_step = frame("b2_ok"), frame("b2_step")
check(f"b2_ok calls nothing and pushes no more than b2_step ({f_ok[0]} B against {f_step[0]} B), so b2_paired's and "
      "b2_present's deepest point is unchanged", not f_ok[1] and f_ok[0] <= f_step[0], (f_ok, f_step))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
