"""The reverb's resampler and a pitched stereo clip, both channels in one pass (2.10, resample_b2.c), under Unicorn.

Stock runs its four-point kernel once a channel: FUN_08075b94 (a resampler object: the reverb's way down to 29.8 kHz, one
channel, and back up, two) and FUN_080662e4 (a pitched Clip / Slicer segment). Both are rewritten in their own bytes
(patches/fx2.py, patches/filter.py): b2_live() ? bank 2 (rs_obj_b2, clip_pair_b2) : stock's calls.
 A FUN_08075b94, stock's own helpers and kernels running, against the same image with stock's bytes put back: with bank 2 and
   without, given cases and random ones: one and two channels, the reverb's rates, others, 0, negative, denormal, infinite,
   NaN, 65,536; noise, silence, tails decaying into denormals, clipped, raw words (NaN, infinite, denormal); buffers that
   run out, are full, empty, shared or overlap; the unit's FPSCR (FZ + DN) and 0. All the memory, r0, r4-r11, sp, s16-s31.
   Then streams: one object fed 128 frames a block down and up for 400 blocks, noise, a tail to nothing, silence, noise.
 B FUN_080662e4 the same way (the sample's reader stubbed, its calls compared).
 C The whole firmware (FZ + DN): a project with a pitched stereo Clip, a pitched stereo Slicer, mono pads and sends into the
   reverb, its four knobs moved past both ends by a fake modulation, Type Plate / Room / Plate: every block's output is the
   one of the image with stock's bytes, with bank 2 and without it.
 D The cost: instructions with bank 2 under a ceiling, without it at most a few more than stock's; the stack no deeper.
NOT run: the unit's cycles (tools/gen_gran.py schedules the loops for the Cortex-M7's two issue slots; the gain is modelled).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import re
import struct
import subprocess
import time

import numpy as np
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UcError
from unicorn import arm_const as A

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import STACK, Emu

BASE = 0x08040000
OBJ_FN, CLIP_FN, KL, KR = 0x08075B94, 0x080662E4, 0x080603EC, 0x08060490
SITES = ((0x08075B94, 0x08075C98), (0x080663CC, 0x0806640A))
MAGIC = 0x2405FFD0                                        # cpu.c M->magic: anything else and b2_live() says no
UNIT = 0x03000000                                         # FZ + DN, the unit's FPSCR
R = [getattr(A, f"UC_ARM_REG_R{k}") for k in range(12)]
S = [getattr(A, f"UC_ARM_REG_S{k}") for k in range(32)]
SP, PC, FPSCR = A.UC_ARM_REG_SP, A.UC_ARM_REG_PC, A.UC_ARM_REG_FPSCR
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
bits = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]  # noqa: E731
T0 = time.time()
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


stock = open(fwrig.STOCK, "rb").read()
img = open(fwrig.IMAGE, "rb").read()
at = lambda b, lo, hi: b[lo - BASE:hi - BASE]  # noqa: E731
rev = bytearray(img)
for lo, hi in SITES:
    rev[lo - BASE:hi - BASE] = at(stock, lo, hi)
REV = os.path.join("out", "resample_stock.bin")
open(REV, "wb").write(rev)

e0 = Emu(fwrig.IMAGE, "out/cave.elf")
sym = e0.sym
check("the two rewrites are in the image and reach bank 2 (rs_obj_b2, clip_pair_b2)",
      all(at(img, lo, hi) != at(stock, lo, hi) for lo, hi in SITES)
      and all(0x08100000 <= sym.get(n, 0) < 0x081C0000 for n in ("rs_obj_b2", "clip_pair_b2")),
      {n: hex(sym.get(n, 0)) for n in ("rs_obj_b2", "clip_pair_b2")})
if fails:
    print(f"{fails} FAILED")
    sys.exit(1)
check("stock's two kernels (0x080603ec-0x08060544) and the clip reader outside the 62 bytes are untouched, as are the "
      "reverb's three calls of the resampler (@0x0806314a, @0x080631c4, @0x080632e6)",
      all(at(img, lo, hi) == at(stock, lo, hi) for lo, hi in ((0x080603EC, 0x08060544), (0x080662E4, 0x080663CC), (0x0806640A, 0x08066454),
                                                              (0x0806314A, 0x0806314E), (0x080631C4, 0x080631C8), (0x080632E6, 0x080632EA))))
r = subprocess.run([sys.executable, "-B", "tools/gen_gran.py", "--check", "src/stretch/resample_b2.c"], capture_output=True, text=True)
check("the loops' bodies are tools/gen_gran.py's", r.returncode == 0, r.stdout[-300:] + r.stderr[-300:])

# ---- the rig: the image, and the image with stock's bytes; one memory of the rig's own ----------------------------------
MEM, SIZE = 0x71000000, 0x10000
OBJ, INB, OUTB, VARS, PAD = MEM, MEM + 0x40, MEM + 0x60, MEM + 0x80, MEM + 0x100
CH = [MEM + 0x1000 + 0x1400 * k for k in range(6)]        # waiting l r, in l r, out l r: 1,024 words, 256 between
NAMES = ("rs2", "rs1", KL, KR)


class Rig:
    def __init__(self, image):
        self.e = e = Emu(image, "out/cave.elf")
        self.uc = uc = e.uc
        uc.mem_map(MEM, SIZE)
        uc.mem_map(0x38800000, 0x1000)                    # b2_live()'s first pairing check
        uc.mem_map(0x58024000, 0x1000)
        self.n, self.deep, self.ran, self.info, self.log = 0, STACK, dict.fromkeys(NAMES, 0), {}, []
        for k in NAMES:
            a = (sym[k] if isinstance(k, str) else k) & ~1
            uc.hook_add(UC_HOOK_CODE, lambda u, _a, _s, name: self.ran.__setitem__(name, self.ran[name] + 1), k, begin=a, end=a)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._deep, begin=STACK - 0x1000, end=STACK - 1)
        for a, right in ((0x08063634, False), (0x08063608, True)):
            e.stub(a, lambda right=right: self._read(right))
        e.stub(0x080636F0, lambda: e.ret(400000))
        e.stub(0x08063790, lambda: e.ret(self.stereo))

    def _deep(self, u, acc, a, sz, v, _):
        self.deep = min(self.deep, a)

    def _read(self, right):                               # the sample's reader: the case's words, from the position's place
        uc = self.uc
        a = [self.e.arg(k) for k in range(4)] + [self.e.r32(uc.reg_read(SP)) & 0xFFFFFFFF]
        self.log.append(a if right else a[:4])
        n, pos = (a[3], a[4]) if right else (a[2], a[3])
        off = 4 * (pos % 1000)
        if 0 < n <= 1024:
            uc.mem_write(a[1], self.src[off:off + 4 * n])
            if right:
                uc.mem_write(a[2], self.src[off + 0x2000:off + 0x2000 + 4 * n])

    def meter(self, on):
        if on:
            self.h = self.uc.hook_add(UC_HOOK_BLOCK, self._block)
        else:
            self.uc.hook_del(self.h)
        self.uc.ctl_flush_tb()

    def _block(self, uc, a, sz, _):
        k = self.info.get((a, sz))
        if k is None:
            k = self.info[(a, sz)] = len(list(MD.disasm_lite(bytes(uc.mem_read(a, sz)), a)))
        self.n += k

    def run(self, fn, args, live=True, fpscr=UNIT, s0=0, st=(), src=b"", stereo=0):
        """-> (how it ended, r0, r4-r11, sp, s16-s31, the reader's calls)"""
        uc, e = self.uc, self.e
        self.src, self.stereo, self.log, self.n, self.deep = src, stereo, [], 0, STACK
        for k, x in enumerate(R):
            uc.reg_write(x, 0x5A5A0000 + k)
        for k, x in enumerate(S):
            uc.reg_write(x, 0x40000000 + k)
        uc.reg_write(S[0], s0)
        uc.mem_write(STACK, struct.pack(f"<{len(st)}I", *st))
        for x, v in zip(R, args):
            uc.reg_write(x, v & 0xFFFFFFFF)
        uc.reg_write(FPSCR, fpscr)
        uc.reg_write(SP, STACK)
        uc.reg_write(A.UC_ARM_REG_LR, 0x0807FFF1)
        magic = e.r32(MAGIC)
        if not live:
            e.w32(MAGIC, 0)
        try:
            uc.emu_start(fn | 1, 0x0807FFF0, count=400_000)
            end = "back" if uc.reg_read(PC) == 0x0807FFF0 else "not back"
        except UcError as ex:
            end = str(ex)
        e.w32(MAGIC, magic)
        return end, uc.reg_read(R[0]), [uc.reg_read(x) for x in R[4:]], uc.reg_read(SP), [uc.reg_read(x) for x in S[16:]], self.log


old, new = Rig(REV), Rig(fwrig.IMAGE)
new.e.call("b2_live")                                     # the pairing check done once, outside what is counted
old.e.call("b2_live")
check("this rig's bank 2 is live", new.uc.reg_read(R[0]) == old.uc.reg_read(R[0]) == 1)

# ---- the samples --------------------------------------------------------------------------------------------------------
g = np.random.default_rng(210)
W = SIZE // 4
noise = [g.normal(0, 0.5, W).astype("<f4") for _ in range(4)]
np.seterr(over="ignore")
tail = (g.normal(0, 1, W) * np.exp(-np.arange(W) % 900 / 5.0) * 1e-30).astype("<f4")         # into the denormals and to 0
tiny = (g.integers(0, 0x00FFFFFF, W, dtype=np.uint32) | (g.integers(0, 2, W, dtype=np.uint32) << 31)).view("<f4")
clipped = np.clip(noise[0] * 40, -1, 1).astype("<f4")
huge = (noise[1] * 3e38).astype("<f4")
raw = g.integers(0, 1 << 32, W, dtype=np.uint64).astype("<u4").view("<f4")
spec = noise[2].copy()
spec[::37] = np.nan
spec[5::41] = np.inf
spec[9::43] = -np.inf
spec[3::29] = -0.0
DATA = {"noise": noise[0], "noise 2": noise[1], "silence": np.zeros(W, "<f4"), "-0.0": np.full(W, -0.0, "<f4"), "tail": tail, "denormal": tiny,
        "clipped": clipped, "huge": huge, "raw": raw, "NaN / infinite": spec}
DATA = {k: v.tobytes() for k, v in DATA.items()}
assert all(len(v) == SIZE for v in DATA.values())
UP, DOWN = 29800 / 48000, 48000 / 29800
ODD = [bits(x) for x in (0.0, -0.0, -0.5, -3.7, 1.0, 0.25, 4.0, 9.5, 65535.99, 65536.0, 1e9, 3e9, 3e38, 0.999999, 1.0000001)] \
    + [1, 0x807FFFFF, 0x00800000, 0x7F800000, 0xFF800000, 0x7FC00000, 0xFFC12345, 0x7F800001]
PH = [bits(x) for x in (0.0, -0.0, 0.5, 0.99999994, 1.0, 1.5, 7.25, -0.2, -1.5, 65535.5, 65536.0)] + [5, 0x7F800000, 0x7FC00001]


# ---- A FUN_08075b94 -----------------------------------------------------------------------------------------------------
def obj_case(data="noise", rate=bits(UP), ph=bits(0.3), wait=4, n_in=80, n=128, stereo=1, st_in=None, silent=(0, 0, 0), cap=1024,
             ch=CH, st_out=None):
    m = bytearray(DATA[data])
    st_in = stereo if st_in is None else st_in
    struct.pack_into("<II", m, 0, rate, ph)
    struct.pack_into("<iiIIBB", m, 8, cap, wait, ch[0], ch[1] if stereo else 0, silent[0], stereo)
    struct.pack_into("<iiIIBB", m, 0x40, 1024, n_in, ch[2], ch[3] if st_in else 0, silent[1], st_in)
    struct.pack_into("<iiIIBB", m, 0x60, 1024, n, ch[4], ch[5] if (stereo if st_out is None else st_out) else 0, silent[2],
                     stereo if st_out is None else st_out)
    return bytes(m)


def obj_run(m, fpscr=UNIT, live=True, rigs=(old, new)):
    """-> (the same, the first difference)"""
    got = []
    for rg in rigs:
        rg.uc.mem_write(MEM, m)
        res = rg.run(OBJ_FN, (OBJ, INB, OUTB), live or rg is old, fpscr)
        got.append((res, bytes(rg.uc.mem_read(MEM, SIZE))))
    (ra, ma), (rb, mb) = got
    if ra[0] == rb[0] != "back":                          # stock faults, at the same instruction: what its caller's registers
        ra = rb = ra[:1]                                  # hold inside that call means nothing
    d = next((k for k in range(0, SIZE, 4) if ma[k:k + 4] != mb[k:k + 4]), None) if ma != mb else None
    return ra == rb and ma == mb, (ra[:2], rb[:2], d and hex(d)), ra[0]


GIVEN = []
for data in DATA:
    for st, rate, n, n_in in ((1, UP, 128, 80), (1, UP, 128, 40), (0, DOWN, 80, 128), (0, DOWN, 79, 128), (0, UP, 128, 80), (1, DOWN, 80, 128)):
        GIVEN.append((f"{data}, {'two channels' if st else 'one channel'}, rate {rate:.4f}, {n_in} in, {n} asked",
                      obj_case(data, bits(rate), stereo=st, n=n, n_in=n_in)))
for st in (0, 1):
    for rate in ODD:
        for ph in (bits(0.3), bits(0.0)):
            GIVEN.append((f"rate {rate:#x}, place {ph:#x}, stereo {st}", obj_case("noise 2", rate, ph, stereo=st)))
    for ph in PH:
        for rate in (UP, DOWN):
            GIVEN.append((f"place {ph:#x}, rate {rate:.3f}, stereo {st}", obj_case("noise", bits(rate), ph, stereo=st)))
    for wait, n_in, n in ((0, 0, 128), (0, 1, 128), (0, 3, 9), (0, 4, 9), (0, 5, 9), (1, 4, 1), (0, 128, 0), (0, 128, 1), (0, 128, 2), (7, 0, 3),
                          (900, 100, 128), (1000, 24, 1000), (600, 300, 1024)):
        for rate in (UP, DOWN, 1.0):
            GIVEN.append((f"{wait} waiting + {n_in} in, {n} asked, rate {rate:.3f}, stereo {st}", obj_case("noise", bits(rate), wait=wait, n_in=n_in, n=n, stereo=st)))
    for k in range(8):
        sl = (k & 1, k >> 1 & 1, k >> 2 & 1)
        GIVEN.append((f"marked silent {sl}, stereo {st}", obj_case("noise", silent=sl, stereo=st)))
    for a, b in ((0, 1), (1, 0)):
        GIVEN.append((f"object stereo {st}, in {a}, out {b}", obj_case("noise", stereo=st, st_in=a, st_out=b)))
for what, ch in (("one buffer out", CH[:5] + [CH[4]]), ("the second out 64 words on", CH[:5] + [CH[4] + 256]), ("out on what waits", CH[:4] + [CH[0], CH[1]]),
                 ("out crossed on what waits", CH[:4] + [CH[1], CH[0]]), ("left out on the right's wait", CH[:4] + [CH[1], CH[5]]),
                 ("right out on the left's wait", CH[:4] + [CH[4], CH[0]]), ("out just after what waits", CH[:4] + [CH[0] + 4 * 84, CH[5]]),
                 ("out 1 word inside what is read", CH[:4] + [CH[0] + 4 * 87, CH[5]]), ("out ending where it starts", CH[:4] + [CH[4], CH[0] - 512]),
                 ("out ending 1 word in", CH[:4] + [CH[4], CH[0] - 508]), ("one waiting buffer", [CH[0], CH[0]] + CH[2:]),
                 ("in = out", CH[:4] + [CH[2], CH[3]])):
    for st in (0, 1):
        GIVEN.append((f"{what}, stereo {st}", obj_case("noise", ch=ch, stereo=st)))


def rand_obj(k):
    r = random.Random(k)
    p = r.random()
    rate = bits(r.choice([UP, DOWN]) * r.uniform(.98, 1.02)) if p < .5 else bits(2 ** r.uniform(-3, 3)) if p < .85 else r.choice(ODD)
    ph = bits(r.random()) if r.random() < .8 else r.choice(PH)
    wait = r.choice([0, 1, 2, 3, 4, 5, 6, r.randrange(40), r.randrange(900)])
    n_in = r.choice([0, 1, 79, 80, 81, 128, r.randrange(1024 - wait)])
    ch = list(CH)
    if r.random() < .15:
        ch[r.randrange(4, 6)] = r.choice(CH) + 4 * r.randrange(-130, 200)
    st = r.random() < .6
    return obj_case(r.choice(list(DATA)), rate, ph, wait, n_in, r.choice([0, 1, 2, 79, 80, 128, 128, 128, r.randrange(1024)]), int(st),
                    silent=[int(r.random() < .1) for _ in range(3)], ch=ch)


for live in (True, False):
    for rg in (old, new):
        rg.ran = dict.fromkeys(NAMES, 0)
    bad, ends = [], {}
    cases = GIVEN + [(f"random {k}", rand_obj(k)) for k in range(1500 if live else 500)]
    for i, (name, m) in enumerate(cases):
        for f in ((UNIT, 0) if live and i < len(GIVEN) else (UNIT if i % 4 else 0,)):
            same, d, how = obj_run(m, f, live)
            ends[how.split(":")[0]] = ends.get(how.split(":")[0], 0) + 1
            if not same:
                bad.append((name, hex(f), d))
    print(f"  ({'with' if live else 'without'} bank 2: {len(cases)} cases, ends {ends}, runs {new.ran}, stock's {old.ran} [{time.time() - T0:.0f}s])")
    check(f"A {'with' if live else 'without'} bank 2: FUN_08075b94 leaves what stock's leaves, in {len(GIVEN)} given cases and "
          f"{len(cases) - len(GIVEN)} random ones", not bad, (len(bad), bad[:3]))
    if live:
        check("... both loops and stock's kernels (the cases they do not take) ran", min(new.ran.values()) >= 50, new.ran)
    else:
        check("... on stock's kernels alone, as many calls of each as stock", new.ran["rs2"] == new.ran["rs1"] == 0
              and new.ran == old.ran and new.ran[KL] >= 100, (new.ran, old.ran))

# streams: the reverb's two objects, block after block, their state carried over
for name, st, rate, n_in, n in (("down, one channel", 0, DOWN, 128, 80), ("up, two channels", 1, UP, 80, 128)):
    env = np.concatenate([np.full(60, 0.7), 0.7 * np.exp(-np.arange(200) * 0.55), np.zeros(60), np.full(80, 0.9)])
    sig = np.random.default_rng(29).standard_normal((len(env), 2, 1024)).astype("<f4")
    ok, digest = True, hashlib.sha256()
    m0 = bytearray(obj_case("silence", bits(rate), 0, wait=0, n_in=n_in, n=n, stereo=st))
    for rg in (old, new):
        rg.uc.mem_write(MEM, bytes(m0))
    for b, a in enumerate(env):
        res = []
        for rg in (old, new):
            for c in range(2):
                x = sig[b][c] * np.float32(a)
                rg.uc.mem_write(CH[2 + c], x.astype("<f4").tobytes())
            rg.uc.mem_write(INB + 4, struct.pack("<i", n_in))
            rg.uc.mem_write(OUTB + 4, struct.pack("<i", n))
            rg.uc.mem_write(OUTB + 0x10, b"\0")
            q = rg.run(OBJ_FN, (OBJ, INB, OUTB))
            res.append((q, bytes(rg.uc.mem_read(MEM, SIZE))))
        ok &= res[0] == res[1] and res[0][0][0] == "back"
        digest.update(res[1][1])
    check(f"A a stream {name}: {len(env)} blocks of noise, a tail dying away, silence, noise: the same at every block "
          f"({digest.hexdigest()[:12]})", ok)


# ---- B FUN_080662e4 -----------------------------------------------------------------------------------------------------
def clip_case(data, rate, ph, n, cap, stereo, pos, ch=CH):
    m = bytearray(DATA[data])
    struct.pack_into("<I", m, PAD - MEM + 0x24, 0x24071234)
    struct.pack_into("<iII", m, VARS - MEM, -1, ph, 0x11111111)
    struct.pack_into("<iiIIBB", m, INB - MEM, cap, cap, ch[0], ch[1] if stereo else 0, 0, stereo)
    struct.pack_into("<iiIIBB", m, OUTB - MEM, 1024, 1024, ch[4], ch[5] if stereo else 0, 0, stereo)
    return bytes(m), rate, n, stereo, pos, DATA[data][0x4000:0x4000 + 0x4000]


def clip_run(c, fpscr=UNIT, live=True):
    m, rate, n, stereo, pos, src = c
    got = []
    for rg in (old, new):
        rg.uc.mem_write(MEM, m)
        res = rg.run(CLIP_FN, (PAD, 0, pos, 0), live or rg is old, fpscr, rate, (n & 0xFFFFFFFF, VARS, VARS + 4, INB, OUTB, VARS + 8), src, stereo)
        got.append((res, bytes(rg.uc.mem_read(MEM, SIZE)), bytes(rg.uc.mem_read(STACK, 24))))
    return got[0] == got[1], [x[0][:2] for x in got], got[0][0][0]


CG = []
for data in DATA:
    for rate in (0.7, 1.26, 2.3):
        for st in (0, 1):
            CG.append((f"{data}, rate {rate}, stereo {st}", clip_case(data, bits(rate), bits(0.25), 128, 1024, st, 5000)))
for st in (0, 1):
    for rate in ODD:
        CG.append((f"rate {rate:#x}, stereo {st}", clip_case("noise", rate, bits(0.25), 128, 1024, st, 77)))
        CG.append((f"rate {rate:#x}, place 0, stereo {st}", clip_case("noise", rate, 0, 128, 1024, st, 77)))
    for ph in PH:
        CG.append((f"place {ph:#x}, stereo {st}", clip_case("noise", bits(0.9), ph, 128, 1024, st, 77)))
    for n, cap in ((0, 1024), (1, 1024), (2, 1024), (128, 100), (128, 8), (128, 5), (128, 4), (128, 0), (400, 1024), (1000, 1024)):
        CG.append((f"{n} frames, room {cap}, stereo {st}", clip_case("noise", bits(1.4), bits(0.5), n, cap, st, 77)))
    CG.append((f"past the sample's end, stereo {st}", clip_case("noise", bits(1.4), bits(0.5), 128, 1024, st, 400300)))
for what, ch in (("one buffer out", CH[:5] + [CH[4]]), ("out on what is read", CH[:4] + [CH[0], CH[1]]), ("out crossed", CH[:4] + [CH[1], CH[0]]),
                 ("the second out 1 word on", CH[:5] + [CH[4] + 4]), ("one buffer read", [CH[0], CH[0]] + CH[2:])):
    CG.append((what, clip_case("noise", bits(0.8), bits(0.5), 128, 1024, 1, 77, ch)))


def rand_clip(k):
    r = random.Random(1000000 + k)
    ch = list(CH)
    if r.random() < .15:
        ch[r.randrange(4, 6)] = r.choice(CH) + 4 * r.randrange(-130, 200)
    return clip_case(r.choice(list(DATA)), bits(2 ** (r.uniform(-24, 24) / 12)) if r.random() < .85 else r.choice(ODD),
                     bits(r.random()) if r.random() < .85 else r.choice(PH), r.choice([1, 2, 63, 127, 128, 128, 128, r.randrange(400)]),
                     r.choice([1024, 1024, r.randrange(1024)]), int(r.random() < .8), r.randrange(300000), ch)


for live in (True, False):
    for rg in (old, new):
        rg.ran = dict.fromkeys(NAMES, 0)
    bad, ends = [], {}
    cases = CG + [(f"random {k}", rand_clip(k)) for k in range(1000 if live else 300)]
    for i, (name, c) in enumerate(cases):
        for f in ((UNIT, 0) if live and i < len(CG) else (UNIT if i % 4 else 0,)):
            same, d, how = clip_run(c, f, live)
            ends[how.split(":")[0]] = ends.get(how.split(":")[0], 0) + 1
            if not same:
                bad.append((name, hex(f), d))
    print(f"  ({'with' if live else 'without'} bank 2: {len(cases)} clip reads, ends {ends}, runs {new.ran}, stock's {old.ran} [{time.time() - T0:.0f}s])")
    check(f"B {'with' if live else 'without'} bank 2: FUN_080662e4 leaves what stock's leaves and reads the sample alike, in "
          f"{len(CG)} given cases and {len(cases) - len(CG)} random ones", not bad, (len(bad), bad[:3]))
    check("... " + ("both channels in one pass, or on stock's kernel where that does not take them" if live else "on stock's kernel alone"),
          (new.ran["rs2"] >= 300 and new.ran[KL] >= 100) if live else new.ran == old.ran and new.ran["rs2"] == 0, new.ran)

# ---- D the cost, the stack ----------------------------------------------------------------------------------------------
for rg in (old, new):
    rg.meter(True)
COST = {}
for name, go in (("the reverb's way up (two channels, 128 frames)", lambda live: obj_run(obj_case("noise", bits(UP), n_in=80, n=128), UNIT, live)),
                 ("its way down (one channel, 80 frames)", lambda live: obj_run(obj_case("noise", bits(DOWN), n_in=128, n=80, stereo=0), UNIT, live)),
                 ("a stereo clip, 128 frames at 1.26", lambda live: clip_run(clip_case("noise", bits(1.26), bits(0.25), 128, 1024, 1, 77), UNIT, live))):
    row = []
    for live in (True, False):
        assert go(live)[0]
        row += [(old.n, STACK - old.deep), (new.n, STACK - new.deep)]
    COST[name] = row
    (o, od), (nw, nd), (_, _), (off, offd) = row
    lim = 0.72 if "two" in name or "stereo" in name else 0.88
    check(f"D {name}: {nw:,} instructions (stock {o:,}, {nw / o:.0%}; ceiling {lim:.0%}), without bank 2 {off:,}; stack {nd} bytes "
          f"(stock {od}), without {offd}: C measures the task's", nw <= lim * o and off <= o + 60 and nd <= 200 and offd <= od, row)
for rg in (old, new):
    rg.meter(False)
del old, new


# ---- C the whole firmware -----------------------------------------------------------------------------------------------
_boot = fwrig.Boot.boot


def boot(b):                                              # FZ + DN as the unit's reset handler sets them; the reverb object
    u = b.uc
    u.reg_write(FPSCR, u.reg_read(FPSCR) | UNIT)
    u.hook_add(UC_HOOK_CODE, lambda uu, a, sz, _: SEEN.__setitem__("rv", uu.reg_read(A.UC_ARM_REG_R4)), begin=0x08063468, end=0x08063468)
    return _boot(b)


SEEN = {}
fwrig.Boot.boot = boot
XML = [None]
FILES = {"clip.wav": fwrig.wav16(96000, ch=2, seed=5), "slice.wav": fwrig.wav16(96000, ch=2, seed=6), "mono.wav": fwrig.wav16(48000, ch=1, seed=7)}
CS = (("deftemplate", 0), ("quantsize", 0), ("loopmode", 1))
PADS = (("clip.wav", (("cellmode", 1), ("pitch", 3500)) + CS), ("slice.wav", (("cellmode", 2), ("pitch", -4100)) + CS),
        ("mono.wav", (("cellmode", 0), ("polymode", 2))), ("mono.wav", (("cellmode", 1), ("pitch", 2300)) + CS))
SLICES = "<slices>" + "".join(f'<slice pos="{12000 * k}"/>' for k in range(8)) + "</slices>"
TRANSPORT_STOP, CLK = 0x08069A94, 0x24037038              # the engine clock: + 0x30 position


def project(x):
    for c, (f, sets) in enumerate(PADS):
        m = re.search(rf'<cell row="0" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
        prm = m.group(2)
        for k, v in sets + (("fx1send", 300), ("fx2send", 800), ("gaindb", -18000)):
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            prm = prm if n else f'{k}="{v}" ' + prm
        x = x.replace(m.group(0), f'<cell row="0" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n{m.group(1)}<params {prm}/>\n'
                                  f'{m.group(3)}{SLICES if f == "slice.wav" else "<slices/>"}')
    assert 'globtempo="120"' in x
    return x.replace('globtempo="120"', 'globtempo="250"')


NB, DEEP = 150, 0x2000                                    # (the audio task's stack: 10,240 bytes, 0x080cfbc8)


def scene(image, live, nb=NB):
    s = fwrig.Sim(image, live, FILES)
    assert s.ok, s.b.crashes
    uc, e, rv = s.uc, s.e, SEEN["rv"]
    s.settle(3)
    if XML[0] is None:
        XML[0] = project(s.save_project()[2].decode())
    assert s.request_load(XML[0].encode())[0]
    e.stub(TRANSPORT_STOP)                                    # Clip and Slicer pads sound once the transport is past 0: the
    k = 0                                                     # boot's own start runs on (its stop held off, test_filtamt.py)
    while (struct.unpack("<q", bytes(uc.mem_read(CLK + 0x30, 8)))[0] < 64 or k < 40) and k < 2000:
        assert s.step(gui=k % 4 == 0), s.b.crashes
        k += 1
    ran = dict.fromkeys(NAMES, 0)
    for k in NAMES:
        a = (sym[k] if isinstance(k, str) else k) & ~1
        uc.hook_add(UC_HOOK_CODE, lambda u, _a, _s, name: ran.__setitem__(name, ran[name] + 1), k, begin=a, end=a)
    src, store, dig, peak, algs = fwrig.SCRATCH + 0x900, None, [], 0, set()
    top = s.audio_sp - 0x40                                   # what is under the audio task's frame: marked, to see how deep it gets
    uc.mem_write(top - DEEP, b"\xA5" * DEEP)
    for b in range(nb):
        if b == 0:
            for c, notes in enumerate(((60,), (36,), (48, 60, 67), (60,))):
                for nt in notes:
                    s.pad_msg(0x42, 0, c, nt, 110)
        if b == 100:
            for c, notes in enumerate(((60,), (36,), (48, 60, 67), (60,))):
                for nt in notes:
                    s.pad_msg(0x43, 0, c, nt, 0)
        for k, o in enumerate((0xB0, 0xEC, 0x128, 0x164)):          # decay, damping, pre-delay, level: a fake source on each
            uc.mem_write(src + 0x10 * k + 4, struct.pack("<f", 1.3 * np.sin((b + 9 * k) / (5.0 + 2 * k))))
            uc.mem_write(rv + o, struct.pack("<If", src + 0x10 * k, 1.0))
            uc.mem_write(rv + o + 0x20, b"\0")
            uc.mem_write(rv + o + 0x24, struct.pack("<I", 1))
        obj = e.r32(0x38800B00) & 0xFFFFFFFF
        if store is None and 0xC0000000 <= obj < 0xC4000000:
            store = 0x24020088 + 0x2FC0 + ((e.r32(obj + 0x18) >> 8) & 0xFF) * 0x18
        if store and b in (50, 80):
            s.setting(store, 0x198, 1 if b == 50 else 0)            # Type: Room, then Plate again
        assert s.audio_block(), s.b.crashes
        o = s.out()
        dig.append(hashlib.sha256(o).hexdigest())
        algs.add(e.r32(0x38800A04))
        peak = max(peak, int(np.abs((np.frombuffer(o, "<i4") << 8) >> 8).max()))
        assert s.disk_step()
        if b % 8 == 0:
            assert s.gui_frame(), s.b.crashes
    under = bytes(uc.mem_read(top - DEEP, DEEP))
    return dig, ran, peak, algs, DEEP - next(k for k in range(DEEP) if under[k] != 0xA5)


for live, nb in ((True, NB), (False, 60)):
    want, ran0, peak, algs, deep0 = scene(REV, live, nb)
    got, ran1, _, _, deep1 = scene(fwrig.IMAGE, live, nb)
    first = next((k for k in range(nb) if want[k] != got[k]), None)
    print(f"  (whole firmware, {'with' if live else 'without'} bank 2: kernels run {ran1}, stock's bytes {ran0}, peak {peak:,}, Types {algs} [{time.time() - T0:.0f}s])")
    check(f"C {'with' if live else 'without'} bank 2: {nb} blocks of pitched stereo clips into the reverb, its knobs"
          f"{' and Type' if live else ''} moving: every block's output is that of stock's bytes "
          f"({hashlib.sha256(''.join(got).encode()).hexdigest()[:12]})", first is None and len(set(want)) == nb
          and 50_000 < peak < 8_000_000, (first, len(set(want)), peak))
    if live:
        check("... the reverb ran both ways every block, the pitched stereo pads in one pass, Plate and Room both; stock's bytes ran two "
              "kernels for each", ran1["rs2"] >= 1.6 * nb and ran1["rs1"] == nb and ran1[KL] == ran1[KR] == 0
              and ran0["rs2"] == ran0["rs1"] == 0 and ran0[KL] + ran0[KR] == 2 * ran1["rs2"] + ran1["rs1"] and algs == {0, 1}, (ran1, ran0, algs))
        check(f"... and the audio task's stack gets no deeper: {deep1:,} bytes, {deep0:,} with stock's bytes", deep1 <= deep0, (deep1, deep0))
    else:
        check("... on stock's kernels, call for call", ran1 == ran0 and ran1["rs2"] == ran1["rs1"] == 0 and ran1[KR] >= nb, (ran1, ran0))
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'} [{time.time() - T0:.0f}s]")
sys.exit(1 if fails else 0)
