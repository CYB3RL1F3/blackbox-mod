"""The WAV reader ends on every file (wavnext_thunk.S, patches/fault.py), and reads every sound file as stock does.

Stock's reader (FUN_08076af4: a preview, a load, a stream's open) walks the chunks by adding lengths in 32 bits. A damaged
length near 4 GB makes it read the same header for ever, a length of 0xffffffff makes it read the whole sound as
headers, and nBlockAlign above 0xc000 makes the disk's fill (FUN_080713bc) read 0 frames a turn, for ever. The disk task then never comes
back and stock's supervisor resets the unit.
On the stock image and on this build, stock's own code over a card in Python, with and without the slice / loop record:
  A. sound files (every format, chunk order, odd lengths, slices, loops, tempo, truncated, padded, garbage: 700 seeded
     ones too): the same answer, the same reader and record bytes, the same calls to the card, one by one;
  B. damaged lengths: this build ends within the file's chunks, with what stock's walk had found before the bad one;
  C. an unknown length (0xffffffff, a streamed recording): the same answer and record as stock, without the walk;
  D. nBlockAlign: 1..0x7fff as stock, 0x8000 and more refused like stock's 0.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct
import subprocess

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc, UcError
from unicorn.arm_const import *

import fwrig

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


new, stock = (open(p, "rb").read() for p in (fwrig.IMAGE, "firmware/BLACKBOX-3.1.9.bin"))
OPEN_WAV, RET, SP = 0x08076AF4, 0x0807FFF0, 0x2407F000
RD, FIL, REC, PATH = 0x24050000, 0x24051000, 0x24052000, 0x24056000
F_OPEN, F_READ, F_LSEEK, F_CLOSE, LOG = 0x08086534, 0x08086866, 0x08086D96, 0x08086D7A, 0x08043DE4


class Rig:
    def __init__(self, img):
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        uc.mem_map(0x08000000, 0x200000)
        uc.mem_map(0x24000000, 0x80000)
        uc.mem_write(0x08040000, img)
        uc.reg_write(UC_ARM_REG_C1_C0_2, 0xF << 20)
        uc.reg_write(UC_ARM_REG_FPEXC, 1 << 30)
        for a, f in ((F_OPEN, self.f_open), (F_READ, self.f_read), (F_LSEEK, self.f_lseek), (F_CLOSE, self.ret),
                     (LOG, self.ret)):
            uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, f: f(), f, begin=a, end=a)

    def ret(self, v=0):
        self.uc.reg_write(UC_ARM_REG_R0, v)
        self.uc.reg_write(UC_ARM_REG_PC, self.uc.reg_read(UC_ARM_REG_LR))

    def args(self):
        return [self.uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)]

    def f_open(self):
        self.pos = 0
        self.uc.mem_write(FIL + 0x38, bytes(8))
        self.calls.append(("open", self.args()[2]))
        self.ret()

    def f_read(self):
        _, buf, n, br = self.args()
        d = self.data[self.pos:self.pos + n]
        self.calls.append(("read", self.pos, n))
        self.pos += len(d)
        self.uc.mem_write(buf, d)
        self.uc.mem_write(br, struct.pack("<I", len(d)))
        self.uc.mem_write(FIL + 0x38, struct.pack("<Q", self.pos))
        self.ret()
        if len(self.calls) > self.limit:
            self.uc.emu_stop()

    def f_lseek(self):                                                      # a file open for reading: never past its end
        a = self.args()
        self.pos = min(a[2] | a[3] << 32, len(self.data))
        self.calls.append(("seek", self.pos))
        self.uc.mem_write(FIL + 0x38, struct.pack("<Q", self.pos))
        self.ret()

    def open(self, data, rec, limit=4000):
        """-> (ended, answer, the reader's 0x2c bytes, the record, the card's calls)"""
        uc = self.uc
        self.data, self.calls, self.pos, self.limit = data, [], 0, limit
        uc.mem_write(RD, b"\xa5" * 0x200)
        uc.mem_write(RD, struct.pack("<II", 0, FIL))
        uc.mem_write(RD + 0x28, b"\0")
        uc.mem_write(REC, struct.pack("<I", REC + 0x10) + b"\x5a" * 0x2FFC)  # -> the slice / loop / tempo record
        uc.mem_write(0x2407E000, b"\x33" * 0x1000)                          # the stack: the same noise for both
        uc.mem_write(PATH, b"\\Sounds\\x.wav\0")
        for r, v in ((UC_ARM_REG_R0, RD), (UC_ARM_REG_R1, PATH), (UC_ARM_REG_R2, REC if rec else 0), (UC_ARM_REG_SP, SP),
                     (UC_ARM_REG_LR, RET | 1)):
            uc.reg_write(r, v)
        uc.emu_start(OPEN_WAV | 1, RET, count=40_000_000)
        return (uc.reg_read(UC_ARM_REG_PC) == RET, uc.reg_read(UC_ARM_REG_R0), bytes(uc.mem_read(RD, 0x2C)),
                bytes(uc.mem_read(REC, 0x3000)), list(self.calls))


S, N = Rig(stock), Rig(new)
rng = random.Random(29)


def chunk(name, data, size=None, pad=True):
    return struct.pack("<4sI", name, len(data) if size is None else size) + data + (b"\0" if pad and len(data) & 1 else b"")


def fmt(tag=1, ch=2, rate=48000, bits=16, align=None, ext=b""):
    al = ch * bits // 8 if align is None else align
    return chunk(b"fmt ", struct.pack("<HHIIHH", tag, ch, rate, rate * al & 0xFFFFFFFF, al, bits) + ext)


GUID = {1: b"\1\0\0\0\0\0\x10\0\x80\0\0\xaa\0\x38\x9b\x71", 3: b"\3\0\0\0\0\0\x10\0\x80\0\0\xaa\0\x38\x9b\x71"}


def ext(sub, bits=24, ch=2):
    return fmt(0xFFFE, ch, 48000, bits, ext=struct.pack("<HHI", 22, bits, 3) + GUID[sub])


def smpl(loops=1, start=100, end=900):
    return chunk(b"smpl", struct.pack("<9I", 0, 0, 20833, 60, 0, 0, 0, loops, 0) + b"".join(
        struct.pack("<6I", k, 0, start + k, end + k, 0, 0) for k in range(loops)))


def cue(n):
    return chunk(b"cue ", struct.pack("<I", n) + b"".join(struct.pack("<II4sIII", k + 1, k * 500, b"data", 0, 0, k * 500)
                                                          for k in range(n)))


def acid():
    return chunk(b"acid", struct.pack("<IHHfIHHf", 0, 60, 0x8000, 0.0, 16, 4, 4, 120.0))


def riff(*parts, size=None):
    body = b"WAVE" + b"".join(parts)
    return b"RIFF" + struct.pack("<I", len(body) if size is None else size) + body


snd = bytes(rng.randrange(256) for _ in range(6000))
data = chunk(b"data", snd)
good = {
    "16 bit": riff(fmt(), data), "mono 24 bit": riff(fmt(1, 1, 44100, 24), data), "8 bit": riff(fmt(1, 1, 22050, 8), data),
    "float": riff(fmt(3, 2, 48000, 32), data), "extensible PCM": riff(ext(1), data), "extensible float": riff(ext(3, 32), data),
    "data first": riff(data, fmt()), "a LIST of odd length": riff(fmt(), chunk(b"LIST", b"abc"), data),
    "50 empty chunks": riff(fmt(), chunk(b"LIST", b"") * 50, data), "slices": riff(fmt(), data, cue(16)),
    "128 slices": riff(fmt(), cue(128), data), "a loop": riff(fmt(), data, smpl()), "no loop in smpl": riff(fmt(), smpl(0), data),
    "acid": riff(fmt(), acid(), data), "a short smpl": riff(fmt(), chunk(b"smpl", b"1234"), data),
    "a short cue": riff(fmt(), chunk(b"cue ", b"12"), data), "cue with more than it holds": riff(
        fmt(), chunk(b"cue ", struct.pack("<I", 900) + bytes(48)), data),
    "bext, then all": riff(chunk(b"bext", bytes(602)), fmt(), acid(), cue(4), smpl(), data, chunk(b"id3 ", b"x" * 77)),
    "ADPCM (refused)": riff(fmt(2), data), "0 channels (refused)": riff(fmt(1, 0, align=4), data),
    "rate 0 (refused)": riff(fmt(rate=0), data), "align 0 (refused)": riff(fmt(align=0), data), "empty": b"", "12 bytes": riff(),
    "text": b"no sound at all " * 40, "no data chunk": riff(fmt()), "data longer than the file": riff(
        fmt(), chunk(b"data", snd, 1 << 20)), "a 3 GB length": riff(fmt(), chunk(b"data", snd, 3 << 30)),
    "a chunk past the end": riff(fmt(), data, chunk(b"LIST", b"", 0x70000000)), "cut in a header": riff(fmt(), data, b"LI"),
}
for k in range(700):
    parts = [rng.choice((fmt, lambda: fmt(3, 2, 48000, 32), lambda: ext(1), lambda: fmt(1, 1, 44100, 24)))()]
    for _ in range(rng.randrange(8)):
        parts.append(rng.choice((lambda: chunk(rng.choice((b"LIST", b"junk", b"bext", b"iXML")), bytes(
            rng.randrange(256) for _ in range(rng.randrange(80))), pad=rng.random() < 0.8), acid, lambda: cue(rng.randrange(20)),
            lambda: smpl(rng.randrange(3)), lambda: data))())
    parts.append(data)
    if rng.random() < 0.3:
        rng.shuffle(parts)
    f = riff(*parts)
    if rng.random() < 0.3:
        f = f[:rng.randrange(len(f))]
    if rng.random() < 0.3:                                                  # a flipped byte, away from a length's top one
        b = bytearray(f)
        if len(b) > 60:
            b[rng.randrange(12, 60)] ^= 1 << rng.randrange(7)
        f = bytes(b)
    good[f"seeded {k}"] = f

bad, ended, found = [], 0, 0
for name, f in good.items():
    for rec in (0, 1):
        o, n = S.open(f, rec), N.open(f, rec)
        if not o[0]:                                                        # a flipped length stock itself cannot walk: B's
            continue
        ended += 1
        found += o[1] == 1
        if o != n:
            bad.append((name, rec, o[1], n[1], len(o[4]), len(n[4])))
check(f"A. {len(good)} files, with and without the record: {ended:,} opens stock ends ({found:,} accepted) have the same answer, "
      "reader, record and card calls", not bad and ended > 1_300 and found > 700, (len(bad), bad[:4], ended, found))

# --- B: lengths that wrap
loops = same = 0
bad = []
for size in (0xFFFFFFF7, 0xFFFFFFF8, 0xFFFFFFF6, 0xFFFFFFF0, 0xFFFFFFE0, 0xFFFFFFCF, 0xFFFFFF00, 0xFFFFF000, 0xFFFFFFFD, 0xFFFFFFFE):
    for where, f in (("after the data", riff(fmt(), data, chunk(b"LIST", b"abcd", size), smpl())),
                     ("before the data", riff(fmt(), chunk(b"LIST", b"abcd", size), data)),
                     ("the data's own", riff(fmt(), acid(), chunk(b"data", snd, size))),
                     ("first of all", riff(chunk(b"LIST", b"abcd", size), fmt(), data))):
        for rec in (0, 1):
            o, n = S.open(f, rec, 3000), N.open(f, rec, 3000)
            loops += not o[0]
            cut = riff(fmt(), data) if where == "after the data" else riff(fmt()) if where == "before the data" else \
                riff(fmt(), acid(), chunk(b"data", snd, 1 << 30)) if where == "the data's own" else riff()
            ref = S.open(cut, rec)                                          # stock on the same file without what follows
            fields = lambda r: (r[1], r[2][0x18:0x28], r[2][0x2B:0x2C], r[2][8:12] if r[1] else b"")
            if not n[0] or len(n[4]) > 40 or fields(n) != fields(ref):
                bad.append((hex(size), where, rec, n[0], n[1], len(n[4]), ref[1]))
            same += n[0]
check(f"B. 80 opens with a length that wraps ({loops} of them never end in stock): this build ends each within 40 card calls, "
      "with the chunks before it", not bad and loops >= 16 and same == 80, (loops, same, bad[:4]))

# --- C: 0xffffffff
f = riff(fmt(), acid(), cue(4), chunk(b"data", bytes(6000), 0xFFFFFFFF))     # near silence: every length stock reads there is 0
for rec in (0, 1):
    o, n = S.open(f, rec), N.open(f, rec)
    check(f"C. an unknown data length{' (with the record)' if rec else ''}: stock's answer, reader and record, in {len(n[4])} card calls "
          f"(stock {len(o[4]):,}, two for every 8 bytes of sound)", o[0] and n[0] and o[1:4] == n[1:4] and o[1] == 1 and len(n[4]) < 40
          and len(o[4]) > 1_000, (o[:3], n[:3], len(o[4]), len(n[4])))

# --- D: nBlockAlign
bad = []
for al in (0, 1, 2, 3, 4, 6, 8, 16, 0x100, 0x1000, 0x7FFF, 0x8000, 0xC000, 0xC001, 0xFFFF):
    for rec in (0, 1):
        o, n = S.open(riff(fmt(align=al), data), rec), N.open(riff(fmt(align=al), data), rec)
        if (n != o) if al < 0x8000 else (n[1] != 0 or o[1] != 1):
            bad.append((hex(al), rec, o[1], n[1]))
check("D. nBlockAlign 0..0x7fff as stock; from 0x8000 the file is refused (stock takes it, and above 0xc000 its fill never ends)",
      not bad, bad)
print("ALL PASS" if not fails else f"{fails} FAILED")
raise SystemExit(1 if fails else 0)
