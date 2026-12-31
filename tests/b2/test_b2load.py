"""The card loader (src/b2/b2load.c): flash bank 2 written from a file on the SD card.

Runs the loader as built, against a model of the card (stock's f_open / f_read / f_close stubbed) and a model of
bank 2's flash controller that keeps a list of everything the code should never do: a write to bank 1's flash
registers, an erase or a program outside sectors 0-6, a program with the controller locked or PG clear, a word
programmed over cells that were not erased.

What this cannot show, and the hardware has to: that stock's file calls behave from our hook in the disk task,
that the real controller takes the sequence from firmware as it took it over USB, and the timing (an erase is
0.87 s on the test unit; here it is instant).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from emu import BASE, DEPLOYED_BANK2, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
B2, LIMIT, SECTOR = 0x08100000, 0xE0000, 0x20000      # LIMIT: the end of sector 6, all the loader may ever look at or program
PAY_LIMIT, CLAIM_AT, CLAIM = 0xC0000, 0xC0000, 0x43324242   # sectors 0-5 hold the payload; the claim is sector 6's first word
FOREIGN = 0x40
M, MAGIC = 0x2405FFD0, 0x43505534
B2CHK = M + 35
PAIRED, UNPAIRED, LOOKED = 1, 2, 4
FILE_OK, FILE_NONE, FILE_WRONG = 1, 2, 3
CARD_FOUND = 0x240021A4 + 0x15
WDG_DISK, WDG_NOW = 0x2400A584, 0x2400A58C
F_OPEN, F_READ, F_CLOSE, FILE_STEP = 0x08086534, 0x08086866, 0x08086D76, 0x08092F5C
KEYR1, CR1, KEYR2, CR2, SR2, CCR2 = 0x52002004, 0x5200200C, 0x52002104, 0x5200210C, 0x52002110, 0x52002114
LOCK, PG, SER, START = 1, 2, 4, 0x80
ERRORS = (1 << 17) | (1 << 18) | (1 << 19) | (1 << 21) | (1 << 22) | (1 << 23) | (1 << 24)

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


img = open(IMAGE, "rb").read()
e = Emu(IMAGE, "out/cave.elf")
uc = e.uc
if "diag_restart" in e.sym:
    # DIAG_RESTART=1 (a diagnostic build, not shipped): restart() first shows its screen for ~8 s by the cycle counter (test_diag.py
    # proves that part); here it returns at once, so what this file checks - the loader's logic up to SYSRESETREQ - runs
    # as in any build. diag_snap (three words into backup SRAM's free hole) runs as it is.
    e.stub(e.sym["diag_restart"])
uc.mem_map(0x38800000, 0x1000)                      # backup SRAM: the scan mark and the loader's try count live here
uc.mem_map(0x58024000, 0x1000)                      # RCC / PWR: bkp_enable switches the backup SRAM on
MARK, TRIES_ID, TRIES_N, SCAN_MARK = 0x388003C8, 0x388003CC, 0x388003D0, 0x4E435332
NAME_MARK = 0x4D414E32
SCANNING = 8
DCCMVAC = 0xE000EF68
payload = open("out/bank2.bin", "rb").read()      # the payload THIS image was linked with (= the test unit's, unless BANK2_NEW)
PSECT = list(range((len(payload) + 0x1FFFF) // 0x20000))   # the sectors it takes (two since CYBERBOX's Oscillator, 138 KB)
on_unit = open(DEPLOYED_BANK2, "rb").read()      # what is in the test unit's bank 2 today
WRITES = uc.mem_read(e.sym["b2load_writes"], 1)[0]  # 1 = this build lets the loader program bank 2


# ---------------------------------------------------------------- the card
class Card:
    def __init__(self):
        self.data, self.pos, self.opens, self.closes, self.reads, self.names = None, 0, 0, 0, 0, []
        self.fail_read_at = None                    # byte offset at which f_read starts returning a disk error
        self.swap_after_close = None                # a different file for the second open (the card changed)


card = Card()


def f_open():
    card.opens += 1
    card.names.append(e.cstr(e.arg(1)))
    if card.opens > 1 and card.swap_after_close is not None:
        card.data = card.swap_after_close
    card.pos = 0
    e.ret(4 if card.data is None else 0)            # FR_NO_FILE


def f_read():
    card.reads += 1
    to, n, got = e.arg(1), e.arg(2), e.arg(3)
    if card.fail_read_at is not None and card.pos >= card.fail_read_at:
        uc.mem_write(got, struct.pack("<I", 0))
        return e.ret(1)                             # FR_DISK_ERR
    chunk = card.data[card.pos:card.pos + n]
    uc.mem_write(to, chunk)
    uc.mem_write(got, struct.pack("<I", len(chunk)))
    card.pos += len(chunk)
    e.ret(0)


def f_close():
    card.closes += 1
    e.ret(0)


e.stubs[F_OPEN], e.stubs[F_READ], e.stubs[F_CLOSE] = f_open, f_read, f_close


# ---------------------------------------------------------------- bank 2's flash controller
class Flash:
    def __init__(self):
        self.reset()

    def reset(self):
        self.locked, self.key1, self.cr, self.sr = True, False, 0, 0
        self.bad, self.erased, self.words, self.partial = [], [], [], []
        self.claims, self.order = [], []            # claim words programmed; and everything in the order it happened
        self.stuck_locked = False                   # the keys do nothing
        self.erase_error = None                     # sector whose erase reports OPERR
        self.word_error = None                      # offset of the flash word whose programming reports PGSERR


flash = Flash()


def sync(cr=True):
    """Put the model's registers where the firmware reads them. (A read hook that rewrites the word being read does
    not change what Unicorn returns, so they are kept current from the write side instead.)"""
    uc.mem_write(SR2, struct.pack("<I", flash.sr))
    if cr:
        uc.mem_write(CR2, struct.pack("<I", flash.cr | (LOCK if flash.locked else 0)))


def reg_write(_uc, _access, addr, _size, value, _user):
    value &= 0xFFFFFFFF
    if addr in (KEYR1, CR1):
        flash.bad.append(f"write to bank 1's flash register {addr:#x}")
    elif addr == KEYR2:
        if value == 0x45670123:
            flash.key1 = True
        elif value == 0xCDEF89AB and flash.key1 and not flash.stuck_locked:
            flash.locked = False
        else:
            flash.key1 = False
        sync()
    elif addr == CR2:
        # the value written lands in the model's memory as it is, which is what a real unlocked CR2 reads back
        # (bar START, which nothing reads); a write to a LOCKED controller is ignored by the chip, so it is an error here
        if flash.locked:
            if value != (flash.cr | LOCK) and value & ~0x31:
                flash.bad.append(f"CR2 = {value:#x} written while locked")
            return
        if value & LOCK:
            flash.locked, flash.key1 = True, False
        flash.cr = value & ~(START | LOCK)
        if value & SER and value & START:
            n = (value >> 8) & 7
            if n > 5:
                flash.bad.append(f"ERASE OF SECTOR {n} - " + ("the claim" if n == 6 else "THE CALIBRATION"))
                return
            flash.erased.append(n)
            flash.order.append(("erase", n))
            if flash.erase_error == n:
                flash.sr |= 1 << 22
            else:
                uc.mem_write(B2 + n * SECTOR, b"\xff" * SECTOR)
            sync(cr=False)
    elif addr == CCR2:
        flash.sr &= ~value
        sync()
    elif addr != SR2:
        flash.bad.append(f"write to flash register {addr:#x}")


def bank_write(_uc, _access, addr, size, value, _user):
    off = addr - B2
    if not 0x08100000 <= addr < B2 + LIMIT:
        flash.bad.append(f"flash write at {addr:#x}, outside bank 2 sectors 0-6")
        return
    if flash.locked or not flash.cr & PG or size != 4 or off & 3:
        flash.bad.append(f"write to bank 2 at {addr:#x} with the controller {'locked' if flash.locked else 'not in PG'}")
        return
    if bytes(uc.mem_read(addr, 4)) != b"\xff\xff\xff\xff":
        flash.bad.append(f"programmed over cells that were not erased at {addr:#x}")
    if flash.partial and flash.partial[-1] + 4 != off:
        flash.bad.append(f"flash word written out of order at {addr:#x}")
    flash.partial.append(off)
    if len(flash.partial) == 8:
        word = flash.partial[0]
        if word & 31:
            flash.bad.append(f"flash word does not start on a 32-byte boundary: {word:#x}")
        (flash.claims if word == CLAIM_AT else flash.words).append(word)
        flash.order.append(("claim" if word == CLAIM_AT else "word", word))
        if flash.word_error == word:
            flash.sr |= 1 << 18
            sync()
        flash.partial = []


uc.hook_add(UC_HOOK_MEM_WRITE, reg_write, begin=0x52002000, end=0x52002FFF)

# SECTOR 7 (0x081E0000..0x081FFFFF), the unit's factory calibration: a pattern that must come through every scenario of
# this suite byte for byte, and every attempt on it, write or erase, from any scenario
CAL, CAL_SIZE = B2 + LIMIT, SECTOR
cal = bytes((i * 131 + (i >> 9) * 7 + 5) & 0xFF for i in range(CAL_SIZE))
uc.mem_write(CAL, cal)
cal_hits = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _uc, _a, addr, _s, _v, _u: cal_hits.append(("write", hex(addr))), begin=CAL,
            end=CAL + CAL_SIZE - 1)
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _uc, _a, _addr, _s, value, _u: cal_hits.append(("erase", value & 0xFFFFFFFF))
            if value & SER and value & START and (value >> 8) & 7 == 7 else None, begin=CR2, end=CR2 + 3)

# every read of bank 2 (with what the mark said at that moment), and every cache line written out to backup SRAM
reads, cleaned = [], []
uc.hook_add(UC_HOOK_MEM_READ, lambda _uc, _a, addr, _s, _v, _u: reads.append(struct.unpack("<I", uc.mem_read(MARK, 4))[0])
            if len(reads) < 4 else None, begin=B2, end=B2 + LIMIT - 1)
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _uc, _a, _addr, _s, value, _u: cleaned.append(value & 0xFFFFFFFF), begin=DCCMVAC, end=DCCMVAC + 3)
uc.hook_add(UC_HOOK_MEM_WRITE, bank_write, begin=0x08000000, end=0x081FFFFF)

# THE WRITE SHIELD (2.7): MPU region 10 over bank 2 from before the first erase to after the last word, so the core never
# reaches bank 2 speculatively while its controller is busy. Watched through every scenario of this suite: what is
# written to the MPU, whether each erase / payload word found region 10 up, and whether it is down again at the rescan
# and whenever a poll returns or restarts the unit. (The claim, one flash word in sector 6 written once in a unit's life, is
# programmed by owned() before the shield goes up: not covered.)
MPU_RNR, MPU_RBAR, MPU_RASR = 0xE000ED98, 0xE000ED9C, 0xE000EDA0
SHIELD = (1 << 28) | (3 << 24) | (1 << 18) | (1 << 16) | (19 << 1) | 1   # XN, full access, shareable Device, 1 MB, on
mpu = {"rnr": None, "rbar": None, "rasr": 0}
shield = {"ops": 0, "rescans": 0, "bad": []}


def shield_up():
    return mpu["rasr"] == SHIELD and mpu["rbar"] == B2


def mpu_write(_uc, _access, addr, _size, value, _user):
    value &= 0xFFFFFFFF
    if addr == MPU_RNR:
        mpu["rnr"] = value
    elif mpu["rnr"] != 10 or addr not in (MPU_RBAR, MPU_RASR):
        shield["bad"].append(f"MPU register {addr:#x} = {value:#x} with region {mpu['rnr']} selected")
    elif addr == MPU_RBAR:
        if mpu["rasr"] & 1 and value != mpu["rbar"]:
            shield["bad"].append("region 10 moved while it is on")
        mpu["rbar"] = value
    else:
        if value not in (0, SHIELD):
            shield["bad"].append(f"region 10's attributes {value:#x}")
        mpu["rasr"] = value


def shield_erase(_uc, _access, _addr, _size, value, _user):
    if value & SER and value & START and not flash.locked:
        shield["ops"] += 1
        if not shield_up():
            shield["bad"].append(f"sector {(value >> 8) & 7} erased without the shield")


def shield_word(_uc, _access, addr, _size, _value, _user):
    shield["ops"] += 1
    if not shield_up():
        shield["bad"].append(f"{addr:#x} programmed without the shield")


uc.hook_add(UC_HOOK_MEM_WRITE, mpu_write, begin=0xE000ED90, end=0xE000EDB8 - 1)
uc.hook_add(UC_HOOK_MEM_WRITE, shield_erase, begin=CR2, end=CR2 + 3)
uc.hook_add(UC_HOOK_MEM_WRITE, shield_word, begin=B2, end=B2 + PAY_LIMIT - 1)   # (uc.mem_write from here is not seen)


def bank2(n=None):
    return bytes(uc.mem_read(B2, len(payload) if n is None else n))


def fresh(bank=payload, file=payload, chk=0, magic=MAGIC, found=1, mark=0xA5A5A5A5, tries=(0xA5A5A5A5, 0xA5A5A5A5), claim=False):
    """A boot: this much in bank 2, this file on the card, the meter's state as given. Backup SRAM comes up as
    garbage unless told otherwise, as after a power-on."""
    global card
    uc.mem_write(MARK, struct.pack("<3I", mark, *tries))
    cleaned.clear()
    reads.clear()
    card = Card()
    card.data = file
    flash.reset()
    uc.mem_write(B2, b"\xff" * LIMIT)
    uc.mem_write(B2, bank)
    if claim:                                       # a unit the loader has written before: its claim is in sector 6
        uc.mem_write(B2 + CLAIM_AT, struct.pack("<8I", CLAIM, ~CLAIM & 0xFFFFFFFF, 1, 0, 0, 0, 0, 0))
    uc.mem_write(M, struct.pack("<I", magic))
    uc.mem_write(B2CHK, bytes([chk]))
    uc.mem_write(CARD_FOUND, bytes([found]))
    uc.mem_write(WDG_DISK, struct.pack("<I", 0))
    uc.mem_write(WDG_NOW, struct.pack("<I", 0x1234))
    sync()


def word(a):
    return struct.unpack("<I", uc.mem_read(a, 4))[0]


def state():
    return uc.mem_read(B2CHK, 1)[0]


def verdict():
    return (state() >> 4) & 3


restarts = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _uc, _a, _addr, _s, value, _u: (restarts.append(value & 0xFFFFFFFF), uc.emu_stop()),
            begin=0xE000ED0C, end=0xE000ED0F)


def poll():
    """One pass of the disk task through the loader. True if it asked for a restart (SYSRESETREQ) instead of returning."""
    restarts.clear()
    uc.reg_write(UC_ARM_REG_SP, 0x2407F000)
    uc.reg_write(UC_ARM_REG_LR, 0x0807FFF0 | 1)
    uc.emu_start(e.sym["b2_load_poll"] | 1, 0x0807FFF0, count=2_000_000_000)
    assert restarts or uc.reg_read(UC_ARM_REG_PC) == 0x0807FFF0, "the loader neither returned nor restarted"
    if mpu["rasr"] & 1:
        shield["bad"].append("the shield still up when the poll ended")
    return restarts == [0x05FA0004]


def reboot():
    """The next boot of the same unit: bank 2 (its claim included) and backup SRAM as the last one left them, the
    controller locked again, b2chk back to 0 (cpu_boot), the meter up, the same card. What the model objects to is
    kept across boots."""
    uc.mem_write(M, struct.pack("<I", MAGIC))
    uc.mem_write(B2CHK, b"\x00")
    uc.mem_write(CARD_FOUND, b"\x01")
    bad = flash.bad
    flash.reset()
    flash.bad = bad
    card.opens = card.closes = card.reads = card.pos = 0
    sync()


# a marginal flash: while ecc["on"], every read of the payload's sectors raises ecc["flag"] (SNECCERR, SR2 bit 25: a
# corrected error; or DBECCERR, bit 26: an uncorrectable one) - except in the loader's own rescan after its write (b2_rescan switches it off: observed, the real code runs)
ECC_CORRECTED, ECC_UNCORRECTABLE = 1 << 25, 1 << 26
ecc = {"on": False, "flag": ECC_CORRECTED}


def ecc_read(_uc, _a, _addr, _s, _v, _u):
    if ecc["on"]:
        uc.mem_write(SR2, struct.pack("<I", struct.unpack("<I", uc.mem_read(SR2, 4))[0] | ecc["flag"]))


uc.hook_add(UC_HOOK_MEM_READ, ecc_read, begin=B2, end=B2 + PAY_LIMIT - 1)


def at_rescan():
    ecc["on"] = False
    shield["rescans"] += 1
    if mpu["rasr"] & 1:
        shield["bad"].append("the shield still up at the rescan")


e.stubs[e.sym["b2_rescan"] & ~1] = at_rescan


def crafted(length):
    """A payload of another length that still passes for this image's: same id, same sum."""
    want = struct.unpack_from("<I", payload, 12)[0]
    body = bytearray((i * 37 + 11) & 0xFF for i in range(length - 16))
    struct.pack_into("<I", body, len(body) - 4, 0)
    s = sum(struct.unpack(f"<{len(body) // 4}I", bytes(body))) & 0xFFFFFFFF
    struct.pack_into("<I", body, len(body) - 4, (want - s) & 0xFFFFFFFF)
    return struct.pack("<4I", 0x21324242, struct.unpack_from("<I", payload, 4)[0], length, want) + bytes(body)


# ---------------------------------------------------------------- the hook
def is_bl(at, target):
    h1, h2 = struct.unpack_from("<HH", img, at - BASE)
    s = (h1 >> 10) & 1
    i1, i2 = 1 - (((h2 >> 13) & 1) ^ s), 1 - (((h2 >> 11) & 1) ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    imm -= (1 << 25) if s else 0
    return (h1 >> 11) == 0b11110 and (h2 >> 12) & 0xD == 0xD and at + 4 + imm == target


check("the disk task's three calls to the file command step go through file_step (wavetable.c: the loader first, then file_cmd)",
      all(is_bl(at, e.sym["file_step"] & ~1) for at in (0x0807443E, 0x0807446E, 0x080744D8)))
check("the payload the suites load is the one this image expects",
      struct.unpack_from("<I", payload, 12)[0] == struct.unpack("<I", uc.mem_read(e.sym["b2_expect_sum"], 4))[0])

fresh()
step = []
e.stub(FILE_STEP, lambda: step.append(tuple(uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))))
e.w32(0x2401F508 + 0x124, e.r32(0x2401F508 + 0x120) + 1)      # a command is asked for (none: bigproj.c returns, as stock's own first look)
e.call("file_step", 0x2401F508, 0x11, 0x22, 0x33, count=400_000_000)
check("file_step runs the loader, then stock's step with its argument", [s[0] for s in step] == [0x2401F508] and card.opens == 1,
      (step, card.opens))


# ...and r0 is all the step takes: JOEBOX 2's thunk handed r1-r3 on untouched, file_step (C) does not, so it is proved
# here on stock's code instead (TESTS-9). A walk of every path (both ways at each conditional branch, into every call)
# from the step's entry, and from the instruction after each of the disk task's three calls to it: no read of r1, r2 or
# r3 before the path has written it. The step's `push {r3, ...}` only stores r3 in its alignment slot.
def reads_before_write(entry, regs, seen, budget=[400_000], code=None):
    """[(address, instruction)] where a path from entry reads one of regs before writing it. code = (bytes, address of
    its first byte): what to walk, the image by default"""
    blob, base = code or (img, BASE)
    from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs, arm_const as A
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
    md.detail = True
    names = {A.ARM_REG_R1: "r1", A.ARM_REG_R2: "r2", A.ARM_REG_R3: "r3"}
    todo, bad = [(entry, frozenset(r for r, n in names.items() if n in regs))], []
    while todo:
        at, pend = todo.pop()
        lit = {}                                          # registers loaded from a literal on this stretch
        it_left = 0                                       # instructions still to come in an IT block
        while pend:
            budget[0] -= 1
            if budget[0] < 0:
                return bad + [("the walk ran out of steps", "")]
            if (at, pend) in seen:
                break
            seen.add((at, pend))
            i = next(md.disasm(blob[at - base:at - base + 4], at))
            cond = it_left > 0                            # in an IT block: conditional, which an instruction decoded
            it_left -= cond                               # on its own does not show (its cc reads AL)
            if i.id == A.ARM_INS_IT:
                it_left = len(i.mnemonic) - 1             # it, itt, ite, ittt ...
                at += i.size
                continue
            rd, wr = i.regs_access()
            if i.id == A.ARM_INS_PUSH:
                rd = [r for r in rd if r not in names]
            if any(r in pend for r in rd) or i.id in (A.ARM_INS_TBB, A.ARM_INS_TBH):
                bad.append((hex(at), f"{i.mnemonic} {i.op_str}"))
                break
            far = i.operands[0].reg in lit if i.id in (A.ARM_INS_BX, A.ARM_INS_BLX) and i.operands[0].type == A.ARM_OP_REG else False
            if i.id == A.ARM_INS_BL or i.id == A.ARM_INS_BLX and far:
                # into the callee with what is still unwritten; then on, as if it had kept them
                to = i.operands[0].imm if i.id == A.ARM_INS_BL else lit[i.operands[0].reg] & ~1
                bad += reads_before_write(to, [names[r] for r in pend], seen, code=code)
                at += i.size
                lit.clear()
                continue
            if i.id == A.ARM_INS_BX and far:              # a tail call through a register loaded from a literal
                todo.append((lit[i.operands[0].reg] & ~1, pend))
                break
            if i.id == A.ARM_INS_BLX:
                bad.append((hex(at), f"{i.mnemonic} {i.op_str}: a call this walk cannot follow"))
                break
            if i.id == A.ARM_INS_LDR and i.operands[1].type == A.ARM_OP_MEM and i.operands[1].mem.base == A.ARM_REG_PC:
                lit[i.operands[0].reg] = struct.unpack_from("<I", blob, ((at + 4) & ~3) + i.operands[1].mem.disp - base)[0]
            else:
                for r in wr:
                    lit.pop(r, None)
            if i.id in (A.ARM_INS_B, A.ARM_INS_CBZ, A.ARM_INS_CBNZ):
                todo.append((i.operands[-1].imm, pend))
                if i.id == A.ARM_INS_B and i.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID) and not cond:
                    break
                at += i.size
                continue
            sure = i.cc in (A.ARM_CC_AL, A.ARM_CC_INVALID) and not cond   # (a conditional instruction writes
            if sure:                                          # nothing for certain)
                pend = pend - set(wr)
            if A.ARM_REG_PC in wr or i.id == A.ARM_INS_BX:
                ret = (i.id == A.ARM_INS_POP or i.id == A.ARM_INS_BX and i.op_str == "lr"
                       or i.id == A.ARM_INS_LDR and i.op_str.startswith("pc, [sp]"))
                if not ret:
                    bad.append((hex(at), f"{i.mnemonic} {i.op_str}: a jump this walk cannot follow"))
                elif not sure:
                    todo.append((at + i.size, pend))      # a conditional return: the path also goes on
                break
            at += i.size
    return bad


walked = set()
step_bad = reads_before_write(FILE_STEP, ("r1", "r2", "r3"), walked)
callers_bad = [reads_before_write(at + 4, ("r1", "r2", "r3"), walked) for at in (0x0807443E, 0x0807446E, 0x080744D8)]
setter_bad = reads_before_write(0x08093ECC, ("r1", "r2", "r3"), set())     # stock's store set (store, id, value)
check(f"(the walk itself: {len({a for a, _ in walked}):,} instructions on those paths; it does catch a function that takes "
      f"its arguments in r1 / r2, stock's store set FUN_08093ecc: {setter_bad[:2]})",
      len(walked) > 100 and setter_bad and all("cannot follow" not in str(b) for b in setter_bad), setter_bad[:3])
# ...and on six small functions made for it (hand-encoded Thumb at SYN), one for each way a read can hide from a walk
# that only goes straight down: on the taken side of a conditional branch, in a function called, behind a tail call
# through a register loaded from a literal, after a write that an IT block makes conditional, after a return that an IT
# block makes conditional (decoded one at a time, both read as unconditional: the walk keeps the IT state itself); and
# one that writes r1-r3 before it reads them, which must pass
SYN = 0x30000000
syn = {
    "taken": [0xB100, 0x4770, 0x1840, 0x4770],                   # cbz r0, 1f; bx lr; 1: adds r0, r0, r1; bx lr
    "callee": [0xB510, 0xF000, 0xF801, 0xBD10, 0x4610, 0x4770],  # push {r4, lr}; bl 1f; pop {r4, pc}; 1: mov r0, r2; bx lr
    "tail": [0x4A01, 0x4710, 0x4608, 0x4770, SYN + 4 + 1],       # ldr r2, =1f + 1; bx r2; 1: mov r0, r1; bx lr; (literal)
    "it": [0x2800, 0xBF08, 0x2300, 0x4618, 0x4770],              # cmp r0, #0; it eq; moveq r3, #0; mov r0, r3; bx lr
    "it return": [0x2800, 0xBF08, 0x4770, 0x4608, 0x4770],       # cmp r0, #0; it eq; bxeq lr; mov r0, r1; bx lr
    "writes first": [0x2100, 0x2201, 0x2302, 0x1888, 0x18C0, 0x4770],   # movs r1, #0; movs r2, #1; movs r3, #2;
}                                                                       # adds r0, r1, r2; adds r0, r0, r3; bx lr
syn_bad = {k: [a for a, _ in reads_before_write(SYN, ("r1", "r2", "r3"), set(), code=(
    b"".join(struct.pack("<H" if h < 0x10000 else "<I", h) for h in v), SYN))] for k, v in syn.items()}
check("(...and it finds the read on each path a straight walk would miss: the taken side of a conditional branch, a "
      "callee, a tail call through a literal-loaded register, after an IT-conditional write, after an IT-conditional "
      "return; a function that writes r1-r3 first passes)", syn_bad == {
          "taken": [hex(SYN + 4)], "callee": [hex(SYN + 8)], "tail": [hex(SYN + 4)], "it": [hex(SYN + 6)],
          "it return": [hex(SYN + 6)], "writes first": []}, syn_bad)
check("stock's step FUN_08092f5c reads only r0: on every path r1, r2 and r3 are written before anything reads them (r2 / "
      "r3 at 0x08092f5e / 0x08092f62, r1 at 0x08092f7c), and after each of the disk task's three calls nothing reads r1-r3 "
      "before writing them either - so what file_step leaves in them cannot matter", not step_bad and not any(callers_bad),
      (step_bad, callers_bad))

# ---------------------------------------------------------------- when it looks
fresh(magic=0)
poll()
check("before the meter is up (no audio block yet) it does nothing", card.opens == 0 and state() == 0)
fresh(found=0)
poll()
check("until stock has found a card it does nothing, and has not used up its one look",
      card.opens == 0 and not state() & LOOKED, state())
uc.mem_write(CARD_FOUND, b"\x01")
poll()
check("...and looks on the first pass after the card appears", card.opens == 1 and state() & LOOKED)
poll()
poll()
check("one look a boot: later passes do not touch the card again", card.opens == 1 and card.closes == 1)
fresh(chk=UNPAIRED | LOOKED)
poll()
check("a USB tool that has set the bypass with B2_LOOKED keeps the loader out", card.opens == 0 and not flash.bad and not flash.erased)

# ---------------------------------------------------------------- what it makes of the file
fresh()
poll()
check("bank 2 paired and its own payload on the card: verdict OK, pairing settled as paired",
      verdict() == FILE_OK and state() & 3 == PAIRED and card.names == ["BBEXTRA.BIN"], (state(), card.names))
check("...the whole file was read a flash word at a time and closed", card.reads == len(payload) // 32 and card.closes == 1,
      (card.reads, card.closes))
check("...and a paired bank 2 is NEVER written: no unlock, no erase, no word", not flash.erased and not flash.words
      and flash.locked and not flash.bad and bank2() == payload, flash.bad)

fresh(file=None)
poll()
check("no file on the card: verdict NONE, nothing written", verdict() == FILE_NONE and not flash.erased and not flash.words
      and card.closes == 0)

other = bytearray(payload)
struct.pack_into("<I", other, 4, 0x1DFC2DE2)        # the 3.2.l payload's id
fresh(file=bytes(other))
poll()
check("another build's payload (wrong id): verdict WRONG", verdict() == FILE_WRONG and card.closes == 1)

flipped = bytearray(payload)
flipped[5000] ^= 0x04
fresh(file=bytes(flipped))
poll()
check("one flipped bit in the body: verdict WRONG", verdict() == FILE_WRONG)

fresh(file=payload[:len(payload) - 32])
poll()
check("a file cut short: verdict WRONG", verdict() == FILE_WRONG)

fresh(file=payload[:10])
poll()
check("a file shorter than its own header: verdict WRONG", verdict() == FILE_WRONG and card.closes == 1)

huge = bytearray(payload)
struct.pack_into("<I", huge, 8, PAY_LIMIT + 32)
fresh(file=bytes(huge))
poll()
check("a header claiming more than sectors 0-5 hold: verdict WRONG, and the file is not read on",
      verdict() == FILE_WRONG and card.reads == 1, card.reads)

fresh()
card.fail_read_at = 4096
poll()
check("a disk error half way through: verdict WRONG, file closed", verdict() == FILE_WRONG and card.closes == 1)

# ---------------------------------------------------------------- the version label says what it found
e.stub(e.sym["master_title"], value=0)
version = e.cstr(e.sym["fw_version"])


def label():
    e.call("cpu_name", 0x24070000)
    return e.cstr(0x24070000)


# What the user actually looks at: the load readout in the middle of the Tools bar, redrawn on every entry. A leading "!"
# there = bank 2 is not this image's payload. (The version text beside it is fixed when the screen is built.)
tools_labels = []
e.stub(0x080A3DEC, lambda: tools_labels.append((e.arg(0), e.cstr(e.arg(1)))))
uc.mem_write(0x24063000, b"12.3 GB\0")


def bang():
    tools_labels.clear()
    e.call("cpu_tools", 0x24062174, 0x24063000)
    return dict(tools_labels).get(0x24062174 - 0xA0, "").startswith("!")


# cpu_name's own marks ride on the end of the version in the knob-page header, which shows eight characters: a test
# build's "3.3.e" has room for them, a release name that fills the eight ("JOEBOX 1") does not, and they drop off.
for file, bank, want, what, off in ((payload, payload, version + "+", "paired, file good", False),
                                    (None, payload, version + "-", "paired, no file", False),
                                    (bytes(flipped), payload, version + "?", "paired, file damaged", False),
                                    (None, b"", version + "!-", "bank 2 blank, no file", True)):
    fresh(bank=bank, file=file)
    poll()
    check(f"the header name reads {want[:8]!r} ({what})", label() == want[:8], label())
    check(f"...and the Tools load readout {'leads with' if off else 'has no'} '!'", bang() == off)
fresh(found=0)
poll()
check("...and carries no mark while the loader has not looked", label() == version, label())

# ---------------------------------------------------------------- the write itself (b2_program, whatever the build)
# (b2_program acts only on a settled "not paired", pair bits 2 or 3, as b2_load_poll calls it: chk=UNPAIRED below)
fresh(chk=UNPAIRED, bank=b"")
r = e.call("b2_program", count=400_000_000)
ok = uc.reg_read(UC_ARM_REG_R0)
check("blank bank 2 + the payload on the card: programmed, and it reports clean", ok == 1 and bank2() == payload)
check(f"...the payload's sectors erased ({PSECT}) and no other", flash.erased == PSECT, flash.erased)
check("...and on this never-written unit THE CLAIM GOES ON FIRST, before anything is erased",
      flash.order[:2] == [("claim", CLAIM_AT), ("erase", 0)] and struct.unpack("<I", uc.mem_read(B2 + CLAIM_AT, 4))[0] == CLAIM, flash.order[:3])
check("...every flash word once, in order, THE HEADER LAST",
      flash.words == list(range(32, len(payload), 32)) + [0], flash.words[:4] + flash.words[-2:])
check("...the controller is locked again and the file closed", flash.locked and card.closes == 1)
check("...and the disk task's watchdog stamp was refreshed", struct.unpack("<I", uc.mem_read(WDG_DISK, 4))[0] == 0x1234)
check("...with nothing the model objects to", not flash.bad, flash.bad[:3])
check("...and nothing past the payload was touched", bytes(uc.mem_read(B2 + len(payload), 4096)) == b"\xff" * 4096)
uc.mem_write(B2CHK, bytes([UNPAIRED | LOOKED]))
e.call("b2_rescan", count=400_000_000)
check("b2_rescan then finds it paired and switches the effects on", state() & 3 == PAIRED, state())

stale = bytearray(payload)
stale[100:200] = bytes(100)
struct.pack_into("<I", stale, 12, 0)
fresh(chk=UNPAIRED, bank=bytes(stale) + b"\x55" * 4096, claim=True)
e.call("b2_program", count=400_000_000)
# the 4 KB of debris lie past the payload; whatever of it falls inside the payload's own sectors is erased, and when the
# payload ends within 4 KB of a sector's end the rest lies in the next sector, which the loader leaves alone (erased ==
# PSECT). Every payload up to CYBER2.5 ended more than 4 KB short of a sector end: for those this is the old check exactly
s_end = (PSECT[-1] + 1) * 0x20000                    # the end of the payload's last sector
k_in = min(4096, s_end - len(payload))
check("a claimed bank with an older payload and debris after it is erased first, then replaced",
      uc.reg_read(UC_ARM_REG_R0) == 1 and bank2() == payload and flash.erased == PSECT and not flash.bad
      and bytes(uc.mem_read(B2 + len(payload), k_in)) == b"\xff" * k_in
      and bytes(uc.mem_read(B2 + s_end, 4096 - k_in)) == b"\x55" * (4096 - k_in), (flash.bad[:3], k_in))

two = crafted(SECTOR + 64)
fresh(chk=UNPAIRED, bank=b"", file=two)
e.call("b2_program", count=400_000_000)
check("a payload that runs into sector 1 erases sectors 0 and 1 and no further",
      uc.reg_read(UC_ARM_REG_R0) == 1 and flash.erased == [0, 1] and bank2(len(two)) == two and not flash.bad,
      (flash.erased, flash.bad[:3]))

full = crafted(PAY_LIMIT)
fresh(chk=UNPAIRED, bank=b"", file=full)
e.call("b2_program", count=2_000_000_000)
check("the largest payload there can be fills sectors 0-5 exactly; SECTOR 6 (the claim) AND SECTOR 7 (the calibration) ARE NEVER ERASED",
      uc.reg_read(UC_ARM_REG_R0) == 1 and flash.erased == list(range(6)) and bank2(PAY_LIMIT) == full and not flash.bad
      and flash.claims == [CLAIM_AT], (flash.erased, flash.bad[:3], flash.claims))

# ---------------------------------------------------------------- when the flash or the card lets it down
fresh(chk=UNPAIRED, bank=b"")
flash.stuck_locked = True
e.call("b2_program", count=400_000_000)
check("a controller that will not unlock: gives up before erasing anything",
      uc.reg_read(UC_ARM_REG_R0) == 0 and not flash.erased and not flash.words and not flash.bad, flash.bad[:3])

fresh(chk=UNPAIRED, bank=bytes(stale))
flash.erase_error = 0
e.call("b2_program", count=400_000_000)
check("an erase that reports an error: nothing is programmed, the controller is locked",
      uc.reg_read(UC_ARM_REG_R0) == 0 and not flash.words and flash.locked and not flash.bad, flash.bad[:3])

fresh(chk=UNPAIRED, bank=b"")
flash.word_error = 4096
e.call("b2_program", count=400_000_000)
check("a word that fails to program: it stops there and THE HEADER IS NEVER WRITTEN",
      uc.reg_read(UC_ARM_REG_R0) == 0 and flash.words[-1] == 4096 and 0 not in flash.words
      and bank2(32) == b"\xff" * 32 and flash.locked, flash.words[-3:])
uc.mem_write(B2CHK, bytes([UNPAIRED | LOOKED]))
e.call("b2_rescan", count=400_000_000)
check("...so the half-written bank 2 is not a payload and the effects stay off", state() & 3 == UNPAIRED, state())

fresh(chk=UNPAIRED, bank=b"")
card.fail_read_at = 8192
e.call("b2_program", count=400_000_000)
check("the card failing part way through the write: stops, no header, locked",
      uc.reg_read(UC_ARM_REG_R0) == 0 and 0 not in flash.words and bank2(32) == b"\xff" * 32 and flash.locked)

fresh(chk=UNPAIRED, bank=bytes(stale), file=bytes(other))
e.call("b2_program", count=400_000_000)
check("a file that is not this image's payload is refused BEFORE the erase, even asked directly",
      uc.reg_read(UC_ARM_REG_R0) == 0 and not flash.erased and bank2() == bytes(stale))

fresh(chk=UNPAIRED, bank=b"", file=None)
e.call("b2_program", count=400_000_000)
check("no file: nothing happens", uc.reg_read(UC_ARM_REG_R0) == 0 and not flash.erased and not flash.bad)

# ---------------------------------------------------------------- b2_present's kept "yes" never outlives a write
# cpu.c keeps b2_present's "yes" (b2chk bit 0x80) for the rest of the boot while the sum word on the unit is still this
# image's, so the lists and the splash frames do not sum bank 2 each time. Only the loader changes bank 2 after a boot,
# and only between flash_unlock and the end of b2_program: the "yes" is dropped at both. The proof below writes a file
# whose header is this image's (id, length, sum word) but whose body does not sum to it: kept, the "yes" would outlive it
PRES = 0x80
bad_body = bytearray(payload)
bad_body[0x400] ^= 0x01
fresh(bank=payload, file=bytes(bad_body), chk=UNPAIRED | LOOKED, claim=True)
def ask(fn):
    e.call(fn, count=400_000_000)
    return uc.reg_read(UC_ARM_REG_R0)


r1 = ask("b2_present")
kept = state() & PRES
at_write = []                                     # the bit at each unlock key, erase start and programmed word


def at(_uc, _a, addr, _s, value, _u):
    if addr == KEYR2 or (addr == CR2 and value & (START | PG)):
        at_write.append(state() & PRES)
        if addr == CR2 and value & START and len(at_write) == 3:
            uc.mem_write(B2CHK, bytes([state() | PRES]))   # a b2_present that summed the OLD bank keeps its "yes" now


hk = uc.hook_add(UC_HOOK_MEM_WRITE, at, begin=KEYR2, end=CR2 + 3)
r2 = ask("b2_program")
uc.hook_del(hk)
summed = []
hk = uc.hook_add(UC_HOOK_CODE, lambda *_: summed.append(1), begin=e.sym["b2_ok"] & ~1, end=e.sym["b2_ok"] & ~1)
r3, r4 = ask("b2_present"), ask("b2_present")
uc.hook_del(hk)
check("b2_present's kept \"yes\" (cpu.c B2_PRES): set by a sum that passes; dropped before the loader's first unlock key "
      "(down at both keys and the first erase); one set again mid-write (a b2_present that summed the old bank) is "
      "dropped at the end of the write; then b2_present sums the new bank: 0, and sums again next time",
      r1 == 1 and kept == PRES and r2 == 1 and bank2() == bytes(bad_body) and at_write[:3] == [0, 0, 0]
      and len(at_write) > 3 and r3 == 0 and r4 == 0 and summed == [1, 1] and not state() & PRES,
      (r1, kept, r2, at_write[:4], r3, r4, summed, state()))
fresh(bank=payload, chk=UNPAIRED | LOOKED, claim=True)
summed.clear()
hk = uc.hook_add(UC_HOOK_CODE, lambda *_: summed.append(1), begin=e.sym["b2_ok"] & ~1, end=e.sym["b2_ok"] & ~1)
r = [ask("b2_present") for _ in range(3)]
uc.mem_write(B2 + 12, b"\0\0\0\0")              # the sum word changed underneath (a tool, a power cut mid-write)
r.append(ask("b2_present"))
uc.hook_del(hk)
check("...a whole payload: summed once, then answered from the kept \"yes\" while its sum word is this image's; a sum word "
      "that is not: summed again, 0", r == [1, 1, 1, 0] and summed == [1, 1], (r, summed))
# ...the kept "yes" answers only where the sum would have been taken: with a read of bank 2 under way in another task
# (or dead in an earlier boot: a mark up) b2_present answers 0 as before, kept "yes" or not, and reads nothing of bank 2
fresh(bank=payload, chk=UNPAIRED | LOOKED, claim=True)
r = [ask("b2_present")]
marked = []
for mk in (SCAN_MARK, NAME_MARK, 0x4D4C4332):        # 2CLM (CLAIM_MARK, below)
    uc.mem_write(MARK, struct.pack("<I", mk))
    reads.clear()
    marked.append((ask("b2_present"), len(reads), word(MARK) == mk))
uc.mem_write(MARK, struct.pack("<I", 0))
r.append(ask("b2_present"))
check("...with a mark up (2SCN, 2NAM, 2CLM: another task reading bank 2 now, or a read that died) b2_present answers 0, "
      "kept \"yes\" or not, reads nothing and leaves the mark; the mark down: 1 again from the kept \"yes\"",
      r == [1, 1] and marked == [(0, 0, True)] * 3 and state() & PRES, (r, marked, state()))
# ...and a "yes" left in this RAM by an earlier boot (a restart without a power cycle) is dropped by cpu_boot: a bank
# whose header and sum word are this image's but whose body is not is summed again, 0
fresh(bank=bytes(bad_body), chk=UNPAIRED | LOOKED | PRES, claim=True)
left = ask("b2_present")
fresh(bank=bytes(bad_body), chk=UNPAIRED | LOOKED | PRES, claim=True)
ask("cpu_boot")
gone = state() & PRES
check("...a \"yes\" an earlier boot left (b2chk is not cleared by a reset): cpu_boot drops it, so the bank is summed "
      "again (header and sum word this image's, body not: 0)", left == 1 and not gone and ask("b2_present") == 0,
      (left, gone))

# ---------------------------------------------------------------- the whole thing, from the disk task's pass
if WRITES:
    fresh(bank=b"")
    again = poll()
    check("WRITE BUILD - blank bank 2, payload on the card: one pass programs it and it reads back paired",
          state() & 3 == PAIRED and verdict() == FILE_OK and bank2() == payload and flash.erased == PSECT and not flash.bad
          and card.opens == 2, (state(), flash.erased, flash.bad[:3]))
    check("...and THE UNIT RESTARTS, so the next boot builds its lists with the payload in place", again, restarts)
    check("...with the controller locked and the mark down before it goes; the try count stays at 1 (only a boot that "
          "finds bank 2 paired clears it: b2load.c)", flash.locked and word(MARK) == 0 and word(TRIES_N) == 1, word(TRIES_N))
    uc.mem_write(M, struct.pack("<I", MAGIC))            # the boot after the restart
    uc.mem_write(B2CHK, b"\x00")
    flash.reset()
    sync()
    card.opens = 0
    again = poll()
    check("...and that next boot finds bank 2 paired, writes nothing, does NOT restart again, and clears the try count",
          not again and state() & 3 == PAIRED and not flash.erased and not flash.words and card.opens == 1
          and word(TRIES_N) == 0, (again, flash.erased, word(TRIES_N)))
    check("...and Tools shows no '!'", not bang() and label() == (version + "+")[:8], label())
    fresh(bank=bytes(stale))
    again = poll()
    check("WRITE BUILD - a stale payload in bank 2 is replaced the same way", again and state() & 3 == PAIRED and bank2() == payload)
    if on_unit != payload:
        fresh(bank=on_unit)
        poll()
        check("WRITE BUILD - THE TEST UNIT'S FIRST BOOT: the payload in the test unit's bank 2 today is replaced by this build's, the payload's sectors (0 and 1) only",
              state() & 3 == PAIRED and bank2() == payload and flash.erased == PSECT and not flash.bad
              and flash.words == list(range(32, len(payload), 32)) + [0], (state(), flash.erased, flash.bad[:3]))
        if payload[16:] == on_unit[16:]:
            check("...and what changed in bank 2 is the id word alone", payload[:4] == on_unit[:4] and payload[8:] == on_unit[8:])
        else:
            print(f"     (a real change of contents: {len(on_unit)} -> {len(payload)} bytes)")
            check("...and nothing of the old payload is left past the end of the new one",
                  bytes(uc.mem_read(B2 + len(payload), 1024)) == b"\xff" * 1024)
    fresh(bank=b"", file=bytes(flipped))
    again = poll()
    check("WRITE BUILD - a damaged file never reaches the flash, and nothing restarts",
          not again and not flash.erased and not flash.words and state() & 3 == UNPAIRED)
    fresh(bank=b"")
    card.swap_after_close = bytes(other)
    poll()
    check("WRITE BUILD - the card changing between the check and the write is caught before the erase",
          not flash.erased and state() & 3 == UNPAIRED)
    fresh(bank=b"")
    flash.word_error = 2048
    again = poll()
    poll()
    check("WRITE BUILD - a failed write is not tried again this boot, and does not restart the unit",
          not again and flash.erased == PSECT and state() & 3 == UNPAIRED and card.opens == 2, (flash.erased, card.opens))
else:
    fresh(bank=b"")
    poll()
    check("READ-ONLY BUILD - blank bank 2, payload on the card: it reports and writes NOTHING",
          verdict() == FILE_OK and state() & 3 == UNPAIRED and not flash.erased and not flash.words and flash.locked
          and not flash.bad and card.opens == 1, (state(), flash.erased, flash.bad[:3]))
    fresh(bank=bytes(stale))
    poll()
    check("READ-ONLY BUILD - nor does it touch a stale payload", bank2() == bytes(stale) and not flash.erased and not flash.bad)

# ---------------------------------------------------------------- a flash word that cannot be read (the guard, 3.3.a)
fresh(file=None)
poll()
check("THE SCAN ANNOUNCES ITSELF: the mark is up in backup SRAM for every read of bank 2, and written out of the cache first",
      reads and all(m == SCAN_MARK for m in reads) and MARK in cleaned, ([hex(m) for m in reads], [hex(c) for c in cleaned[:3]]))
check("...and is taken down again when the scan comes back, paired", word(MARK) == 0 and state() & 3 == PAIRED and not state() & SCANNING)

fresh(file=None, mark=SCAN_MARK)
poll()
check("A BOOT THAT FINDS THE MARK STILL UP (the last scan died on a bad word): bank 2 is not read AT ALL, and is not paired",
      not reads and state() & 3 == UNPAIRED and word(MARK) == SCAN_MARK, (len(reads), state()))
check("...so Tools shows the '!' and the unit runs with those effects off instead of faulting again", bang())

# the scan dying for real: the first read of bank 2 never returns
fresh(file=None)
died = uc.hook_add(UC_HOOK_MEM_READ, lambda _uc, _a, _addr, _s, _v, _u: uc.emu_stop(), begin=B2, end=B2 + LIMIT - 1)
try:
    uc.reg_write(UC_ARM_REG_R0, 0)
    uc.emu_start(e.sym["b2_load_poll"] | 1, 0x0807FFF0, count=400_000_000)
except Exception:
    pass
uc.hook_del(died)
check("a scan that is cut off mid-read leaves the mark up for the next boot", word(MARK) == SCAN_MARK)
uc.mem_write(M, struct.pack("<I", MAGIC))
uc.mem_write(B2CHK, b"\x00")                        # the next boot: b2chk starts from zero (cpu_boot)
reads.clear()
poll()
check("...and that next boot keeps off bank 2", not reads and state() & 3 == UNPAIRED)

fresh()
uc.mem_write(B2CHK, bytes([SCANNING]))               # another task is inside the scan in THIS boot
e.call("b2_live", count=400_000_000)
check("a task that arrives while another is scanning gets 'not yet' and records NO verdict of its own",
      uc.reg_read(UC_ARM_REG_R0) == 0 and state() & 3 == 0 and not reads, state())

if WRITES:
    fresh(bank=payload, mark=SCAN_MARK, claim=True)
    again = poll()
    check("WRITE BUILD - mark up + the file on the card: the loader rewrites bank 2, takes the mark down, and restarts into a paired boot",
          again and flash.erased == PSECT and bank2() == payload and word(MARK) == 0 and state() & 3 == PAIRED and not flash.bad
          and word(TRIES_N) == 1, (again, flash.erased, hex(word(MARK)), state(), word(TRIES_N)))
    # a flash that will not hold the payload: every write is followed by a bad scan
    key = None
    boots = []
    for boot in range(4):
        fresh(bank=b"", tries=(key, boot if boot < 3 else 2) if key is not None else (0xA5A5A5A5, 0xA5A5A5A5),
              mark=SCAN_MARK if boot else 0xA5A5A5A5, claim=boot > 0)
        flash.word_error = 1024
        poll()
        key = word(TRIES_ID)
        boots.append((len(flash.erased), word(TRIES_N)))
    check("WRITE BUILD - a flash that will not take the payload is written TWICE and then left alone",
          boots == [(len(PSECT), 1), (len(PSECT), 2), (0, 2), (0, 2)], boots)
    fresh(bank=b"", tries=(key ^ 1, 2))
    poll()
    check("WRITE BUILD - ...but a count kept for a DIFFERENT payload does not stop this one", flash.erased == PSECT and state() & 3 == PAIRED
          and word(TRIES_N) == 1)
    fresh(bank=b"")
    poll()
    check("WRITE BUILD - a clean write leaves the count at 1 for the next boot, written out of the cache", word(TRIES_N) == 1
          and word(TRIES_ID) == key and TRIES_N in cleaned and TRIES_ID in cleaned)
    reboot()
    cleaned.clear()
    poll()
    check("WRITE BUILD - ...and the next boot, finding bank 2 paired, sets it back to 0 (written out of the cache too)",
          word(TRIES_N) == 0 and word(TRIES_ID) == key and TRIES_N in cleaned,
          (word(TRIES_N), [hex(c) for c in cleaned]))
    reboot()
    cleaned.clear()
    poll()
    check("WRITE BUILD - ...and the boot after that, paired with the count at 0, does not write the count again",
          state() & 3 == PAIRED and TRIES_N not in cleaned and TRIES_ID not in cleaned, [hex(c) for c in cleaned])

    # MANY BOOTS IN A ROW (bank 2, sector 6 and backup SRAM kept from one to the next; RAM is not, so b2chk starts at 0)
    def boots(n, ecc_at_boot=0, **kw):
        """Power on with fresh(**kw), then follow the unit through n boots, restarts included -> per boot (restarted,
        sectors erased, paired, try count). ecc_at_boot: the pairing scan of every BOOT sees this ECC flag (a marginal
        cell, 3.2.t's kind), the loader's own rescan right after its write does not."""
        fresh(**kw)
        out = []
        for k in range(n):
            if k:
                reboot()
            ecc["on"], ecc["flag"] = bool(ecc_at_boot), ecc_at_boot
            again = poll()
            out.append((again, list(flash.erased), state() & 3, word(TRIES_N)))
        ecc["on"] = False
        return out

    seq = boots(4, bank=bytes(stale), claim=True)
    check("WRITE BUILD - THE NORMAL FIRST BOOT (an older payload in bank 2, this one on the card): one write, ONE restart, then "
          "paired boots that write nothing and leave the count at 0",
          seq == [(True, PSECT, PAIRED, 1), (False, [], PAIRED, 0), (False, [], PAIRED, 0), (False, [], PAIRED, 0)]
          and bank2() == payload and not flash.bad, seq)
    seq = boots(6, ecc_at_boot=ECC_CORRECTED, bank=bytes(stale), claim=True)
    check("WRITE BUILD - A WEAK FLASH WORD THE CHIP CORRECTS (flagged by the scan at every boot, its bits right): one write, "
          "ONE restart, then paired boots that write nothing and leave the count at 0, as on a sound flash (2.7)",
          seq == [(True, PSECT, PAIRED, 1)] + [(False, [], PAIRED, 0)] * 5 and bank2() == payload and not flash.bad, seq)
    seq = boots(6, ecc_at_boot=ECC_UNCORRECTABLE, bank=bytes(stale), claim=True)
    check(f"WRITE BUILD - A MARGINAL FLASH (clean in the rescan right after the write, uncorrectable in the scan at every boot): "
          f"B2_MAX_TRIES = 2 writes and restarts, then it is left alone - effects off, no erase, no restart",
          seq == [(True, PSECT, PAIRED, 1), (True, PSECT, PAIRED, 2)] + [(False, [], UNPAIRED, 2)] * 4 and not flash.bad, seq)
    ecc["on"] = False
    reboot()
    poll()
    check("WRITE BUILD - ...and if a later boot's scan does pass, bank 2 is paired and the count cleared",
          state() & 3 == PAIRED and word(TRIES_N) == 0 and not flash.erased, (state(), word(TRIES_N)))

# ---------------------------------------------------------------- whose is it? (3.3.d) - an erase cannot be taken back
CLAIM_MARK = 0x4D4C4332


def claim_word():
    return struct.unpack("<3I", uc.mem_read(B2 + CLAIM_AT, 12))


if WRITES:
    junk = bytes((i * 29 + 3) & 0xFF for i in range(4096))
    for what, bank in (("SOMETHING THAT IS NOT OURS at the start of bank 2", junk),
                       ("a blank start and something that is not ours in sector 4", b"\xff" * (4 * SECTOR + 512) + junk),
                       ("something that is not ours in sector 6, away from the claim word", b"\xff" * (6 * SECTOR + 4096) + junk[:64]),
                       ("an older payload of ours with something else after it", bytes(stale) + b"\xff" * 64 + junk[:64])):
        fresh(bank=bank)
        before = bytes(uc.mem_read(B2, LIMIT))
        again = poll()
        check(f"{what}: NOTHING is erased or programmed, no claim is made, and bank 2 is byte for byte as it was",
              not again and not flash.erased and not flash.words and not flash.claims and not flash.bad and flash.locked
              and bytes(uc.mem_read(B2, LIMIT)) == before, (flash.erased, flash.claims, flash.bad[:2]))
        check("...the unit runs with the effects off, B2_FOREIGN set and '!' on Tools; the try count is not spent on it",
              state() & FOREIGN and state() & 3 == UNPAIRED and bang() and word(MARK) == 0
              and word(TRIES_N) != 1, (hex(state()), word(TRIES_N)))
    fresh(bank=bytes(stale))
    again = poll()
    check("one of the mod's payloads from BEFORE the claim existed, blank after it: claimed, then replaced",
          again and flash.order[0] == ("claim", CLAIM_AT) and flash.erased == PSECT and bank2() == payload and not flash.bad
          and not state() & FOREIGN, (flash.order[:2], flash.bad[:2]))
    fresh(bank=junk * 8, claim=True)
    reads.clear()
    count = {"n": 0}
    # past the payload's own sectors, but for the claim word (32 bytes). (2.13's payload is in all six before it: no sector there)
    rest = [(len(PSECT) * SECTOR, CLAIM_AT), (CLAIM_AT + 32, (CLAIM_AT // SECTOR + 1) * SECTOR)]
    spies = [uc.hook_add(UC_HOOK_MEM_READ, lambda _uc, _a, addr, _s, _v, _u: count.__setitem__("n", count["n"] + 1),
                         begin=B2 + first, end=B2 + past - 1) for first, past in rest if first < past]
    again = poll()
    for spy in spies:
        uc.hook_del(spy)
    check("A CLAIMED bank holding debris (an erase the power cut short): erased and written, no questions asked",
          again and flash.erased == PSECT and bank2() == payload and not flash.claims and not flash.bad, (flash.erased, flash.bad[:2]))
    check("...and with a claim to go on, the rest of the bank is not read through first", count["n"] == 0, count["n"])
    fresh(bank=payload)                               # the test unit today: paired, written before the claim existed
    again = poll()
    check("PAIRED and unclaimed (the test unit): the claim is written - and nothing else, no erase, no restart",
          not again and flash.claims == [CLAIM_AT] and not flash.erased and not flash.words and not flash.bad and flash.locked
          and claim_word()[:2] == (CLAIM, ~CLAIM & 0xFFFFFFFF) and bank2() == payload and state() & 3 == PAIRED,
          (flash.claims, flash.erased, flash.bad[:2]))
    fresh(bank=payload, claim=True)
    again = poll()
    check("paired and claimed: bank 2 is not written at all", not again and not flash.claims and not flash.erased and not flash.words
          and flash.locked and not flash.bad)
    fresh(bank=payload + b"\xff" * (CLAIM_AT - len(payload)) + b"\x00" * 32)
    again = poll()
    check("paired, and sector 6's first word already holds something else: left alone, nothing programmed over it",
          not again and not flash.claims and not flash.bad and state() & 3 == PAIRED, (flash.claims, flash.bad[:2]))
    fresh(bank=b"", mark=CLAIM_MARK)
    again = poll()
    check("the loader's own look died in an earlier boot (its mark is up): it keeps away - no read, no claim, no erase",
          not again and not reads and not flash.claims and not flash.erased and state() & FOREIGN and word(MARK) == CLAIM_MARK,
          (len(reads), flash.claims, hex(state())))
    fresh(bank=payload, mark=SCAN_MARK)               # a dead scan on a bank with NO claim
    again = poll()
    check("a dead scan and no claim: the bank cannot be proved blank without reading the bad word again, so it is left alone",
          not again and not flash.erased and not flash.claims and word(MARK) == SCAN_MARK and state() & FOREIGN,
          (flash.erased, hex(word(MARK))))
    fresh(bank=b"")
    flash.word_error = CLAIM_AT
    again = poll()
    check("the claim itself failing to program: nothing is erased", not again and not flash.erased and not flash.words and flash.locked,
          (flash.erased, flash.words[:2]))

# ---------------------------------------------------------------- what the lists call the effects (3.3.b)
lists = {}


def reg_list():
    names_at, count = e.arg(3), struct.unpack("<I", uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4))[0]
    lists[e.arg(1)] = [e.cstr(struct.unpack("<I", uc.mem_read(names_at + 4 * i, 4))[0]) for i in range(count)]


e.stub(0x0808C0D8, reg_list)
e.stub(0x0808C12C)


REG = 0x24072000                                     # a registry for chop_register's Mode list names (500 x 0x1c)
uc.mem_write(REG, bytes(500 * 0x1C))
uc.mem_write(0x2401F4FC, struct.pack("<I", REG))


def registered():
    lists.clear()
    reads.clear()
    uc.mem_write(REG + 0x8B * 0x1C + 8, bytes(uc.mem_read(0x0808D0E4, 4)))   # the Mode list as stock's registration gives it
                                                                          # (its names: patches/slice.py)
    e.call("insert_register", 0x24070100)
    e.call("master_register", 0x24070100)
    uc.mem_write(0x2407EF00, struct.pack("<2I", 0, 0))
    e.call("munchi_register", 0x24070100, 0x197, 0, 0, count=2_000_000)
    e.call("live_register", 0x24070100)
    names = struct.unpack("<I", uc.mem_read(REG + 0x8B * 0x1C + 8, 4))[0]
    modes = [e.cstr(struct.unpack("<I", uc.mem_read(names + 4 * i, 4))[0]) for i in range(7, 9)]
    j3_lists.update(color=lists.get(0x181), live=lists.get(0x1F0), modes=modes)
    return lists.get(0x1B6), lists.get(0x1DB), lists.get(0x197)


j3_lists = {}
J3_NAMED = dict(color=["Auto", "Red"] + [None] * 19, live=["Off", "On"], modes=["Oscillator", "Wavetable"])
J3_NONE = dict(color=["Auto"] + ["---"] * 20, live=["Off", "---"], modes=["---", "---"])


def j3_is(want):
    got = dict(j3_lists)
    if got.get("color") and want["color"][2] is None:
        got["color"] = got["color"][:2] + [None] * (len(got["color"]) - 2)
    return got == want


fresh()
uc.mem_write(M, bytes(36))                           # as it really is at that moment: the meter is NOT up yet
ins, mfx, dly = registered()
check("payload in bank 2: the lists carry the names - Phaser / Flanger / Gate, Prism / TapeScam, Motion / Relapse / Confetti",
      ins == ["Off", "Phaser", "Flanger", "Gate", "Transnt"] and mfx == ["Off", "VHS", "Prism", "TapeScam"]
      and dly == ["Delay", "Munchi", "Motion", "Relapse", "Confetti"], (ins, mfx, dly))
check("...and CYBERBOX's: the Color row's colours, Live Mode's Off / On, the Mode list's Oscillator and Wavetable",
      j3_is(J3_NAMED), j3_lists)
check("...and asking leaves the mark down", word(MARK) == 0)
for what, kw in (("NO PAYLOAD (BLACKBOX.bin copied to the card and nothing else)", dict(bank=b"")),
                 ("another build's payload", dict(bank=bytes(other))),
                 ("a payload whose sum is not this image's", dict(bank=bytes(stale)))):
    fresh(**kw)
    uc.mem_write(M, bytes(36))
    ins, mfx, dly = registered()
    check(f"{what}: the bank 2 effects are listed as '---' (inserts, Prism, since 3.3.o Motion / Relapse / Confetti, since "
          "3.3.y VHS and Munchi), every other entry as before, and the lists keep their length",
          ins == ["Off", "---", "---", "---", "---"] and mfx == ["Off", "---", "---", "---"]
          and dly == ["Delay", "---", "---", "---", "---"], (ins, mfx, dly))
    check(f"{what}: CYBERBOX's too (the same pattern): Color Auto then 20 '---', Live Mode Off / '---', the Mode list's "
          f"Oscillator and Wavetable '---'", j3_is(J3_NONE), j3_lists)
for what, m in (("the mark up from a dead scan", SCAN_MARK), ("the mark up from a naming read that died", NAME_MARK)):
    fresh(mark=m)
    uc.mem_write(M, bytes(36))
    ins, mfx, dly = registered()
    check(f"{what}: '---' as well (CYBERBOX's lists too), bank 2 is not read to find out, and the mark is left for the "
          f"loader", ins == ["Off", "---", "---", "---", "---"] and mfx[-1] == "---" and dly[-1] == "---" and not reads
          and word(MARK) == m and j3_is(J3_NONE), (ins, len(reads), hex(word(MARK)), j3_lists))
fresh()
uc.mem_write(M, bytes(36))
seen_marks = []
spy = uc.hook_add(UC_HOOK_MEM_READ, lambda _uc, _a, _addr, _s, _v, _u: seen_marks.append(word(MARK)) if len(seen_marks) < 3 else None,
                  begin=B2, end=B2 + LIMIT - 1)
e.call("b2_present", count=2_000_000)
uc.hook_del(spy)
check("the naming read announces itself with its OWN mark, and takes it down", seen_marks and all(m == NAME_MARK for m in seen_marks)
      and word(MARK) == 0 and uc.reg_read(UC_ARM_REG_R0) == 1, [hex(m) for m in seen_marks])
# the audio task arriving at the pairing scan while the screen task is in the middle of that read
fresh(mark=NAME_MARK)
e.call("b2_live", count=400_000_000)
check("a pairing scan that finds the NAMING mark says 'not yet': no verdict, no read of bank 2, and it will ask again",
      uc.reg_read(UC_ARM_REG_R0) == 0 and state() & 3 == 0 and not state() & SCANNING and not reads and word(MARK) == NAME_MARK, state())
uc.mem_write(MARK, struct.pack("<I", 0))             # ...the screen task finishes
e.call("b2_live", count=400_000_000)
check("...and the next block's scan goes ahead and pairs", uc.reg_read(UC_ARM_REG_R0) == 1 and state() & 3 == PAIRED)
if WRITES:
    fresh(mark=NAME_MARK, claim=True)
    ask("cpu_boot")                                   # the boot starts: a NAMING found here is an earlier boot's
    uc.mem_write(M, struct.pack("<I", MAGIC))         # ...then the meter's first block (b2chk = 0)
    uc.mem_write(B2CHK, b"\x00")
    stale_to = word(MARK)
    again = poll()
    check("WRITE BUILD - a NAMING mark stuck from an earlier boot + the file on the card: cpu_boot makes it a dead scan's "
          "mark, the loader rewrites bank 2, clears it, restarts", stale_to == SCAN_MARK and again and flash.erased == PSECT
          and word(MARK) == 0 and state() & 3 == PAIRED and bank2() == payload, (hex(stale_to), again, flash.erased, state()))

# ---------------------------------------------------------------- "no verdict yet" is not "not paired" (2.5)
# 2.5 on the unit: installed, blinked three times, then ran with no bank 2 feature. b2_live() says 0 both for "not
# paired" and for "no verdict yet" (another task inside the pairing scan, or the screen task naming the effects), and the
# loader took the second for the first: it erased a good, live bank 2 under running code, the unit reset mid-write, and
# the try count was spent. Below: the loader waits for a settled verdict; cpu_boot turns an earlier boot's NAMING into a
# dead scan's mark (so nothing waits for good); b2_program refuses anything but a settled "not paired"; b2_present keeps
# off a bank the loader has unlocked; and Tools says why bank 2 is off.
KEY = (struct.unpack_from("<I", payload, 4)[0] ^ word(e.sym["b2_expect_sum"]) ^ 0x54524932) & 0xFFFFFFFF
CR2_LOCKED = lambda: word(CR2) & LOCK


def untouched():
    return not flash.erased and not flash.words and not flash.claims and not flash.bad and bank2() == payload


if WRITES:
    for what, chk, mk in (("another task inside the pairing scan (B2_SCANNING, its mark up)", SCANNING, SCAN_MARK),
                          ("another task inside the pairing scan (B2_SCANNING, its mark not up yet)", SCANNING, 0),
                          ("the screen task naming the effects (mark NAMING, b2chk 0)", 0, NAME_MARK)):
        fresh(bank=payload, claim=True, chk=chk, mark=mk, tries=(KEY, 1))
        r1 = poll()
        first = (r1, untouched(), state() & LOOKED, word(TRIES_N), card.opens, word(MARK))
        uc.mem_write(B2CHK, bytes([(state() & ~(SCANNING | 3)) | PAIRED]))   # ...the other task's verdict: PAIRED
        uc.mem_write(MARK, bytes(4))
        r2 = poll()
        check(f"RACE - {what}; bank 2 paired, its file on the card, try count 1: the loader does NOT act on 'no verdict "
              "yet' - no erase, no write, B2_LOOKED down, the card not opened, the count and the mark as they were",
              first == (False, True, 0, 1, 0, mk), first)
        check("...and at the next file step, the verdict in (PAIRED): it looks, erases nothing, the count goes to 0",
              not r2 and untouched() and state() & LOOKED and verdict() == FILE_OK and word(TRIES_N) == 0,
              (r2, hex(state()), word(TRIES_N)))
    # the other task's verdict lands between the loader's own b2_live ("not yet") and its decision
    fresh(bank=payload, claim=True, chk=SCANNING, mark=SCAN_MARK, tries=(KEY, 1))
    LIVE = e.sym["b2_live"] & ~1


    def live_then_paired():
        uc.mem_write(B2CHK, bytes([(state() & ~(SCANNING | 3)) | PAIRED]))
        uc.mem_write(MARK, bytes(4))
        e.ret(0)


    e.stubs[LIVE] = live_then_paired
    r = poll()
    del e.stubs[LIVE]
    check("RACE - the other task's scan comes back PAIRED just after the loader's own b2_live said 'not yet': the loader "
          "goes by the verdict now in b2chk - no erase, the count to 0", not r and untouched() and state() & LOOKED
          and word(TRIES_N) == 0, (r, hex(state()), word(TRIES_N)))

    # boots A -> B (race) -> C: the owner's unit, from the install on
    oldp = bytearray(payload)
    oldp[4] ^= 0x55                                   # the last release's payload: another id
    fresh(bank=bytes(oldp), claim=True)
    rA, tA = poll(), word(TRIES_N)
    reboot()
    uc.mem_write(B2CHK, bytes([SCANNING]))            # boot B: the screen task's scan under way when the loader asks
    uc.mem_write(MARK, struct.pack("<I", SCAN_MARK))
    rB1, eB1 = poll(), list(flash.erased) + flash.words + [n for n in (state() & LOOKED, word(TRIES_N) - 1) if n]
    uc.mem_write(B2CHK, bytes([(state() & ~(SCANNING | 3)) | PAIRED]))   # ...that scan's verdict lands
    uc.mem_write(MARK, bytes(4))
    rB2, eB2, tB = poll(), list(flash.erased) + flash.words, word(TRIES_N)
    reboot()
    rC = poll()
    check("BOOTS A -> B -> C: A rewrites the old payload and restarts (count 1); B, the loader polling inside the "
          "screen task's scan, erases nothing and clears the count once paired; C: paired, header intact, count 0, "
          "nothing written", rA and tA == 1 and not rB1 and not eB1 and not rB2 and not eB2 and tB == 0 and not rC
          and untouched() and state() & 3 == PAIRED and word(TRIES_N) == 0 and bank2(16) == payload[:16],
          (rA, tA, rB1, eB1[:2], rB2, eB2[:2], tB, rC, hex(state())))

    # an earlier boot's marks never keep the loader waiting
    fresh(bank=bytes(oldp), claim=True, mark=CLAIM_MARK)
    r = poll()
    check("an earlier boot's CLAIMING (the pairing says 'not yet' for good): the loader does not wait - it looks, "
          "flags B2_FOREIGN and erases nothing, as before", not r and state() & LOOKED and state() & FOREIGN
          and not flash.erased and word(MARK) == CLAIM_MARK, hex(state()))
    marks = []
    for mk in (NAME_MARK, SCAN_MARK, CLAIM_MARK, 0, 0xA5A5A5A5):
        fresh(mark=mk)
        flash.locked = False
        sync()
        ask("cpu_boot")
        marks.append((hex(mk), hex(word(MARK)), CR2_LOCKED()))
    check("cpu_boot: an earlier boot's NAMING becomes a dead scan's mark; SCANNING, CLAIMING (untouched), none and "
          "garbage stay; bank 2's controller locked in every case",
          [m[1:] for m in marks] == [(hex(SCAN_MARK), 1), (hex(SCAN_MARK), 1), (hex(CLAIM_MARK), 1), ("0x0", 1),
                                     ("0xa5a5a5a5", 1)], marks)
    # a fresh install, a card with no BBEXTRA.BIN, a bank that is not the mod's: as before
    fresh(bank=b"")
    r1, t1 = poll(), word(TRIES_N)
    reboot()
    r2 = poll()
    check("a fresh install still writes and restarts ONCE; the next boot is paired and writes nothing",
          r1 and t1 == 1 and not r2 and not flash.erased and state() & 3 == PAIRED and word(TRIES_N) == 0, (r1, t1, r2))
    fresh(bank=b"", file=None)
    r = poll()
    check("no BBEXTRA.BIN: nothing written, not paired, the effects off (stock behaviour)",
          not r and not flash.erased and not flash.claims and state() & 3 == UNPAIRED and verdict() == FILE_NONE
          and ask("b2_live") == 0, hex(state()))
    fresh(bank=bytes((i * 29 + 3) & 0xFF for i in range(4096)))
    r = poll()
    check("a bank that is not the mod's: left alone, B2_FOREIGN", not r and not flash.erased and not flash.claims
          and state() & FOREIGN, hex(state()))

# pair bits 3 (two scans disagreed: a settled "not paired"), the file this image's, the try count garbage: rewrite + restart
if WRITES:
    for bank, nm in ((payload, "the good payload"), (bytes(oldp), "an older payload")):
        fresh(bank=bank, chk=3, mark=0, tries=(0xA5A5A5A5, 0xA5A5A5A5), claim=True)
        r = poll()
        check(f"pair bits 3 (the scans disagreed), {nm} in bank 2, its file on the card, a garbage try count: the loader "
              "takes it as settled 'not paired' - erases, rewrites, count 1, restarts",
              r and flash.erased == PSECT and bank2() == payload and word(TRIES_N) == 1 and not flash.bad
              and state() & LOOKED, (r, flash.erased, word(TRIES_N), hex(state()), flash.bad[:2]))
# b2_program: only on a settled "not paired" (pair bits 2 or 3)
got = []
for chk in (0, PAIRED, UNPAIRED, 3):
    fresh(bank=b"", chk=chk)
    r = ask("b2_program")
    got.append((chk, r, flash.erased == PSECT, card.opens))
check("b2_program refuses 'no verdict yet' (0) and PAIRED - nothing opened, nothing erased - and writes on UNPAIRED or 3",
      got == [(0, 0, False, 0), (1, 0, False, 0), (2, 1, True, 1), (3, 1, True, 1)], got)
# b2_present: no read of bank 2 while the loader has the controller unlocked
fresh(bank=payload, chk=UNPAIRED | LOOKED)
flash.locked = False
sync()
reads.clear()
r_unl, n_unl = ask("b2_present"), len(reads)
flash.locked = True
sync()
r_l = ask("b2_present")
check("b2_present answers 0 and reads nothing while bank 2's controller is unlocked (the loader writing); locked: 1",
      r_unl == 0 and n_unl == 0 and r_l == 1, (r_unl, n_unl, r_l))


# ---------------------------------------------------------------- Tools: why bank 2 is off (2.5)
# The reason rides after the card's free space in the bar's LEFT label; the load label keeps 2.5's text ("!" + load).
# In one label, the longest ("!?2S999/999%+99") ran 33 px into the version's letters (fwrig render, 2.5 fix round).
SPACE_TXT = "12.3 GB"


def tools_text(status=0, avg=0, peak=0, late=0, space=SPACE_TXT):
    uc.mem_write(M + 20, struct.pack("<H", 0))
    uc.mem_write(M + 28, struct.pack("<HH", avg, peak))
    uc.mem_write(M + 33, bytes([status, late]))
    uc.mem_write(0x24063000, space.encode() + b"\0")
    tools_labels.clear()
    e.call("cpu_tools", 0x24062174, 0x24063000)
    d = dict(tools_labels)
    return d.get(0x24062174, None), d.get(0x24062174 - 0xA0, None)


def load_str(status, avg, peak, late):
    if status == 1:
        return f"{(avg + 5) // 10}/{(peak + 5) // 10}%" + (f"+{late}" if late else "")
    return "--%" if status == 2 else ""


import random
rng = random.Random(26)
loads = [(1, 9990, 9990, 99), (1, 0, 0, 0), (2, 0, 0, 0), (0, 0, 0, 0), (1, 4, 5, 1), (1, 994, 995, 9)] + [
    (rng.choice((0, 1, 1, 2)), rng.randrange(9991), rng.randrange(9991), rng.choice((0, 0, rng.randrange(100)))) for _ in range(40)]
bad_paired = []
for i, ld in enumerate(loads):
    fresh(bank=payload, chk=PAIRED | LOOKED | ((i & 3) << 4) | (FOREIGN if i & 4 else 0), mark=(0, SCAN_MARK)[i & 1],
          tries=(KEY, i % 3))
    t = tools_text(*ld)
    if t != (SPACE_TXT, load_str(*ld)):
        bad_paired.append((ld, t))
check(f"PAIRED: both Tools labels are exactly the old texts for {len(loads)} loads (edges and random), whatever the "
      "file verdict, marks, flags or count - so the same pixels", not bad_paired, bad_paired[:3])
fresh(magic=0)
check("...and before the meter is up: the free space as stock sets it, the load label empty, as before",
      tools_text(1, 500, 500, 0) == (SPACE_TXT, ""), tools_text(1, 500, 500, 0))
cases = []
SNECC, DBECC = 1 << 25, 1 << 26
for what, kw, sr, want in (
        ("dead scan's mark", dict(mark=SCAN_MARK), 0, "S"), ("naming mark", dict(mark=NAME_MARK), 0, "N"),
        ("claiming mark", dict(mark=CLAIM_MARK), 0, "C"), ("foreign", dict(chk=UNPAIRED | FOREIGN, mark=0), 0, "F"),
        ("uncorrectable ECC latched", dict(mark=0), DBECC | SNECC, "E"), ("corrected ECC latched", dict(mark=0), SNECC, "e"),
        ("no header", dict(bank=b"", mark=0), 0, "h"), ("another id (a header there: the verdict says the rest)", dict(bank=bytes(oldp) if WRITES else payload, mark=0), 0, "-"),
        ("none of those", dict(mark=0), 0, "-")):
    for v in range(4):
        kw2 = dict(dict(bank=payload, chk=UNPAIRED), **kw)
        kw2["chk"] = kw2["chk"] | (v << 4) | (LOOKED if v else 0)
        fresh(tries=(KEY, v % 3), **kw2)
        flash.sr = sr
        sync()
        for ld in loads[:6]:
            t = tools_text(*ld)
            exp = (SPACE_TXT + ".+-?"[v] + str(v % 3) + want, "!" + load_str(*ld))
            if t != exp:
                cases.append((what, v, ld, t, exp))
check("NOT PAIRED: the load label '!' + the load as before; the free-space label + the file verdict (. + - ?), the try "
      "count, the reason (S N C F E e h -)", not cases, cases[:3])
for what, tr, want in (("another payload's count", (KEY ^ 1, 2), "0"), ("backup SRAM garbage", (0xA5A5A5A5, 0xA5A5A5A5), "0"),
                       ("count 2", (KEY, 2), "2")):
    fresh(bank=b"", chk=UNPAIRED, tries=tr, mark=0)
    t = tools_text()
    check(f"...the try count digit: {what} reads {want}", t == (SPACE_TXT + "." + want + "h", "!"), t)
fresh(bank=b"", chk=UNPAIRED, mark=0)
flash.locked = False
sync()
reads.clear()
t = tools_text()
n_unl = len(reads)
flash.locked = True
sync()
check("...'h' only while bank 2's controller is locked: unlocked (the loader erasing or writing) reads '-' and bank 2's "
      "flash is not read at all", t == (SPACE_TXT + ".0-", "!") and n_unl == 0, (t, n_unl))
fresh(bank=b"", chk=UNPAIRED | (3 << 4) | LOOKED, tries=(KEY, 2), mark=SCAN_MARK)
t = tools_text(1, 9990, 9990, 99, space="1234567890AB")
check("...the longest: the free space cut to its first 8 characters + 3, 11 characters and the 0 in cpu_tools' 16-byte "
      "buffer; the load label '!999/999%+99' as 2.5", t == ("12345678?2S", "!999/999%+99"), t)
for sp, want in (("117GB", "117GB?2S"), ("", "?2S")):
    t = tools_text(space=sp)
    check(f"...free space {sp!r}: the left label reads {want!r}", t == (want, "!"), t)

check("SECTOR 7 (0x081E0000.., the factory calibration) came through every scenario above byte for byte: never erased, "
      "never written", bytes(uc.mem_read(CAL, CAL_SIZE)) == cal and not cal_hits, cal_hits[:4])

# ---------------------------------------------------------------- the race in the booted firmware (fwrig)
# The whole image booted, the three tasks as fwrig runs them. The screen task asks b2_live() with no verdict yet (any
# caller can be the first; measured on 2.5, its outline / line / glyph hooks make no b2_live call before the verdict)
# and is stopped inside the pairing scan, at its first cache
# invalidate; the disk task's file step runs the loader right there; then the scan finishes. A unit the loader wrote
# before (claim in sector 6, try count 1) with its file on the card.
if WRITES:
    import fwrig
    from unicorn.arm_const import UC_ARM_REG_SP as _SP
    sim = fwrig.Sim(fwrig.IMAGE, files={"BBEXTRA.BIN": payload})
    fe, fu = sim.e, sim.uc
    fu.mem_write(B2 + CLAIM_AT, struct.pack("<8I", CLAIM, ~CLAIM & 0xFFFFFFFF, 1, 0, 0, 0, 0, 0))
    fu.mem_write(MARK, struct.pack("<3I", 0, KEY, 1))
    fu.mem_write(CARD_FOUND, b"\x01")
    fe.meter_up()                                       # b2chk 0: no verdict, the loader has not looked
    hits = []
    fu.hook_add(UC_HOOK_MEM_WRITE, lambda _uc, _a, addr, _s, value, _u: hits.append((hex(addr), hex(value & 0xFFFFFFFF)))
                if addr == KEYR2 or value & (SER | PG) else None, begin=KEYR2, end=CR2 + 3)
    fu.hook_add(UC_HOOK_CODE, lambda *_: hits.append("b2_program"), begin=fe.sym["b2_program"] & ~1,
                end=fe.sym["b2_program"] & ~1)
    stop = {"armed": True, "at": None}


    def in_scan(_uc, _a, _addr, _s, _v, _u):
        if stop["armed"]:
            stop["armed"], stop["at"] = False, (fu.mem_read(B2CHK, 1)[0], word_f(MARK))
            fu.emu_stop()


    def word_f(a):
        return struct.unpack("<I", fu.mem_read(a, 4))[0]


    hk = fu.hook_add(UC_HOOK_MEM_WRITE, in_scan, begin=0xE000EF5C, end=0xE000EF5F)   # DCIMVAC: the scan's loop
    fu.context_restore(sim.tasks["gui"]["ctx"])
    fu.reg_write(_SP, (fu.reg_read(_SP) - 0x400) & ~7)
    fu.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
    fu.emu_start(fe.sym["b2_live"] | 1, fwrig.RET, count=400_000_000)
    mid = fu.context_save()
    fu.hook_del(hk)
    at_scan_chk, at_scan_mark = stop["at"]
    ok1, _ = sim.call(fe.sym["b2_load_poll"], on="disk")
    during = (list(hits), fu.mem_read(B2CHK, 1)[0], word_f(TRIES_N))
    fu.context_restore(mid)
    fu.emu_start(fu.reg_read(UC_ARM_REG_PC) | 1, fwrig.RET, count=400_000_000)
    live = fu.reg_read(UC_ARM_REG_R0)
    ok2, _ = sim.call(fe.sym["b2_load_poll"], on="disk")
    after = (list(hits), fu.mem_read(B2CHK, 1)[0], word_f(TRIES_N))
    ok3 = all(sim.step() for _ in range(3))
    _, live2 = sim.call(fe.sym["b2_live"], on="audio")
    check("FIRMWARE (fwrig) - the loader's poll run in the middle of the screen task's pairing scan: no unlock, no erase, "
          "no b2_program, B2_LOOKED down, the count 1; the scan then pairs; the next poll looks, writes nothing, the "
          "count 0; and the effects are live after", at_scan_chk & SCANNING and at_scan_mark == SCAN_MARK and ok1
          and during == ([], at_scan_chk, 1) and live == 1 and ok2 and after[0] == [] and after[1] & LOOKED
          and after[1] & 3 == PAIRED and after[2] == 0 and ok3 and live2 == 1
          and bytes(fu.mem_read(B2, len(payload))) == payload, (hex(at_scan_chk), hex(at_scan_mark), during, live,
                                                                 after, ok3, live2, sim.b.crashes[:2]))


check(f"THE WRITE SHIELD, over the whole suite ({shield['ops']:,} erases and payload word writes, {shield['rescans']} rescans): MPU "
      "region 10 (bank 2 as Device, execute-never) is up for every one of them, no other region is touched, and it is down at "
      "every rescan and whenever a poll ends, a failed write included", (shield["ops"] > len(payload) // 4 and shield["rescans"] > 0)
      == bool(WRITES) and not shield["bad"], (shield["ops"], shield["rescans"], shield["bad"][:4]))

print(f"\n{'writes enabled' if WRITES else 'read-only build'}: {fails} failed")
sys.exit(1 if fails else 0)
