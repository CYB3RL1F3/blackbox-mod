"""A stereo sample voice off its root note: both channels resampled in one pass (pitch_dsp.c, read_kernel in filter.c).

Real firmware runs for: the stock sample-voice reader FUN_08055f0c end to end through voice_read (fetch into scratch,
reverse, kernel choice), its two stock kernels FUN_080619d0 (Normal) / FUN_08061a64 (HighQ), pair_read in bank 2,
and the unpatched 3.1.9 image's own reader as the reference.
Stubbed: the sample source (FUN_08063634 / FUN_08063608 fetch, FUN_080636f0 length, FUN_08063790 mono / stereo).
Checked:
 1. pair_read against stock's two kernel calls, bit for bit (both outputs, both fractions, the position), on random
    sources, rates 0.01 - 8, fractions and lengths 0 - 129, Normal and HighQ;
 2. a stereo voice through the patched reader is bit for bit the 3.1.9 reader's, Normal and HighQ, up, down and in
    reverse, over consecutive blocks; pair_read runs once a block and no stock kernel runs;
 3. what stays stock: a mono voice, a machine Fidelity (its reader on both channels), and no bank 2 (stock kernels,
    the same output);
 4. cost ceilings: instructions for one 128-frame stereo block, a fifth up and a fourth down, Normal and HighQ
    (stock's two kernel calls cost more than each ceiling: this fails on a tree without the pair).
NOT checked: cycles on the chip (instructions counted here).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_SP

from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
stock = Emu("firmware/BLACKBOX-3.1.9.bin", "out/cave.elf")
PARK = 0x2405FFF4
PAD, SRC, SCR, OUT = 0x24060000, 0x24061000, 0x24062000, 0x24062100
SCRL, SCRR, OUTL, OUTR = 0x24064000, 0x24066000, 0x24068000, 0x2406A000
APP_PADS = 0x24020088 + 0x1840
ARR = 0x24073000
N = 128
LEN = 400000
rng = random.Random(25)
streams = ([0.6 * math.sin(i * 0.031) + 0.3 * math.sin(i * 0.77) + 0.05 * rng.uniform(-1, 1) for i in range(LEN)],
           [0.5 * math.sin(i * 0.013) + 0.2 * math.sin(i * 1.91) + 0.05 * rng.uniform(-1, 1) for i in range(LEN)])
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def fstr(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def src_rig(em, stereo):
    def chan(c, pos, n):
        return struct.pack(f"<{n}f", *[streams[c][p] if 0 <= p < LEN else 0.0 for p in range(pos, pos + n)])

    def fetch1():
        em.uc.mem_write(em.arg(1), chan(0, em.arg(3), em.arg(2)))

    def fetch2():
        pos = struct.unpack("<i", em.uc.mem_read(em.uc.reg_read(UC_ARM_REG_SP), 4))[0]
        em.uc.mem_write(em.arg(1), chan(0, pos, em.arg(3)))
        em.uc.mem_write(em.arg(2), chan(1, pos, em.arg(3)))
    em.stub(0x08063634, fetch1)
    em.stub(0x08063608, fetch2)
    em.stub(0x080636F0, value=LEN)
    em.stub(0x08063790, value=1 if stereo else 0)


def set_interp(v):
    """the pad's Fidelity (its settings store, as test_machine.py sets it): 0 Normal, 1 HighQ, 2.. the machines"""
    store = APP_PADS + 1 * 0xF0 + 2 * 0x30
    e.uc.mem_write(ARR, struct.pack("<HHI", 0xF1, 0, v))
    e.w32(store + 4, ARR)
    e.uc.mem_write(store + 10, struct.pack("<H", 1))
    e.w32(PAD + 0x18, 1 << 8 | 2)


def block(em, P, rate, entry):
    for o, l, r in ((SCR, SCRL, SCRR), (OUT, OUTL, OUTR)):
        em.uc.mem_write(o, struct.pack("<IIIIBB", 4096, 4096, l, r, 0, 0))
    em.uc.mem_write(OUTL, bytes(4 * N))
    em.uc.mem_write(OUTR, bytes(4 * N))
    ip = math.floor(P)
    em.uc.reg_write(UC_ARM_REG_S0, fstr(P - ip))
    em.uc.reg_write(UC_ARM_REG_S1, fstr(rate))
    for k, v in enumerate((N, 0, SCR, OUT)):
        em.w32(STACK + 4 * k, v)
    em.call(entry, PAD, SRC, ip, 0, count=5_000_000)
    return bytes(em.uc.mem_read(OUTL, 4 * N)) + bytes(em.uc.mem_read(OUTR, 4 * N))


def play(em, P, rate, blocks, entry):
    out = b""
    for _ in range(blocks):
        out += block(em, P, rate, entry)
        P += rate * N
    return out


# instruction and call counters on the patched image
COUNT = {"on": False, "n": 0}
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: COUNT.__setitem__("n", COUNT["n"] + 1) if COUNT["on"] else None)
HITS = {}
PAIR = e.sym.get("pair_read", 0) & ~1
for name, a in (("pair", PAIR), ("normal", 0x080619D0), ("hq", 0x08061A64), ("filt_read", e.sym["filt_read"] & ~1)):
    if a:
        e.uc.hook_add(UC_HOOK_CODE, lambda uc, ad, s, _, k=name: HITS.__setitem__(k, HITS.get(k, 0) + 1), begin=a, end=a)

# --- 1. pair_read against stock's two kernel calls, random cases
FR, SRCL, SRCR, DL, DR, NP = 0x24070000, 0x24071000, 0x24074000, 0x24077000, 0x24077400, 0x24077800


def stock_pair(kern, rate, pos, f, n):
    outs = []
    for s_, d in ((SRCL, DL), (SRCR, DR)):
        e.uc.mem_write(NP + 8, struct.pack("<f", f))
        e.uc.reg_write(UC_ARM_REG_S0, fstr(rate))
        e.w32(STACK, NP + 8)
        e.w32(STACK + 4, d)
        e.w32(STACK + 8, n)
        e.call(kern, s_, 9999, pos, NP, count=2_000_000)
        outs.append((bytes(e.uc.mem_read(d, 4 * max(n, 0))), e.r32(NP + 8) & 0xFFFFFFFF, e.r32(NP) & 0xFFFFFFFF))
    return outs


def fused(rate, pos, f, n, off):
    e.uc.mem_write(FR, bytes(0x70))
    e.w32(FR, FR + 0x34)
    e.w32(FR + 4, DL)
    e.w32(FR + 8, n)
    e.uc.mem_write(FR + 0x1C, struct.pack("<f", f))
    e.uc.mem_write(FR + 0x34, struct.pack("<f", f))
    e.w32(FR + 0x24, SRCR)
    e.w32(FR + 0x2C, DR - 4 * off)
    e.w32(FR + 0x6C, off)
    e.uc.reg_write(UC_ARM_REG_S0, fstr(rate))
    e.call(PAIR, SRCL, pos, NP, FR, count=2_000_000)
    m = 4 * max(n, 0)
    return [(bytes(e.uc.mem_read(DL, m)), e.r32(FR + 0x34) & 0xFFFFFFFF, ~e.r32(NP) & 0xFFFFFFFF),
            (bytes(e.uc.mem_read(DR, m)), e.r32(FR + 0x1C) & 0xFFFFFFFF, ~e.r32(NP) & 0xFFFFFFFF)]


def rnd_src():
    vals = []
    for _ in range(1100):
        r = rng.random()
        vals.append(0.0 if r < 0.05 else rng.gauss(0, 1) * 10 ** rng.uniform(-4, 2))
    return struct.pack("<1100f", *vals)


if PAIR:
    e.w32(PARK, PAD)
    for hq, kern, name in ((0, 0x080619D0, "Normal"), (1, 0x08061A64, "HighQ")):
        e.w32(PAD + 0x578, hq)
        bad, cases = [], 0
        for i in range(400):
            e.uc.mem_write(SRCL, rnd_src())
            e.uc.mem_write(SRCR, rnd_src())
            rate = (0.5, 1.0, 2.0, 1.0000001, 0.9999999, 4.0)[i] if i < 6 else 10 ** rng.uniform(-2, math.log10(8))
            f = (0.0, 0.5, 0.9999999)[i % 3] if i % 7 == 0 else rng.random()
            n = (0, 1, 2, 3, 128, 129)[i % 6] if i % 5 == 0 else rng.randint(1, 128)
            n = min(n, int(1000 / (rate + 1)))
            pos = rng.randint(1, 8)
            rate = struct.unpack("<f", struct.pack("<f", rate))[0]
            ref = stock_pair(kern, rate, pos, f, n)
            got = fused(rate, pos, f, n, rng.randint(0, 5))
            cases += 1
            if got != ref:
                bad.append((rate, f, n, pos))
        check(f"pair_read {name}: {cases} random cases (rate 0.01 - 8, fraction, 0 - 129 frames) bit for bit stock's two "
              f"kernel calls (both outputs, both fractions, the position)", not bad, bad[:3])
else:
    check("pair_read is in this build", False)

# --- 2. a stereo voice through the patched reader = the 3.1.9 reader, bit for bit
src_rig(e, True)
src_rig(stock, True)
set_interp(0)
for hq, name in ((0, "Normal"), (1, "HighQ")):
    e.w32(PAD + 0x578, hq)
    stock.w32(PAD + 0x578, hq)
    for rate, P in ((2 ** (7 / 12), 1000.25), (2 ** (-5 / 12), 2000.6), (0.31, 3000.1), (3.7, 4000.9), (-1.3, 300000.5)):
        HITS.clear()
        a = play(e, P, rate, 5, "voice_read")
        b = play(stock, P, rate, 5, 0x08055F0C)
        check(f"stereo {name}, rate {rate:.4f}: 5 blocks bit for bit the 3.1.9 reader's, pair_read once a block, no stock "
              f"kernel", a == b and HITS.get("pair") == 5 and not HITS.get("normal") and not HITS.get("hq"), HITS)

# --- 3. what stays stock
src_rig(e, False)
src_rig(stock, False)
for hq in (0, 1):
    e.w32(PAD + 0x578, hq)
    stock.w32(PAD + 0x578, hq)
    HITS.clear()
    a = play(e, 1000.25, 1.4983, 3, "voice_read")
    b = play(stock, 1000.25, 1.4983, 3, 0x08055F0C)
    check(f"mono voice ({('Normal', 'HighQ')[hq]}): stock's kernel, as 3.1.9, no pair_read",
          a == b and not HITS.get("pair") and HITS.get(("normal", "hq")[hq]) == 3, HITS)
src_rig(e, True)
e.w32(PAD + 0x578, 0)
set_interp(2)
HITS.clear()
play(e, 1000.25, 1.4983, 2, "voice_read")
check("stereo voice in a machine Fidelity: its reader on both channels, no pair_read",
      not HITS.get("pair") and HITS.get("filt_read") == 4 and not HITS.get("normal"), HITS)
set_interp(0)
live = e.sym["b2_live"] & ~1
e.stub(live, value=0)
for hq in (0, 1):
    e.w32(PAD + 0x578, hq)
    stock.w32(PAD + 0x578, hq)
    src_rig(stock, True)
    HITS.clear()
    a = play(e, 1000.25, 1.4983, 3, "voice_read")
    b = play(stock, 1000.25, 1.4983, 3, 0x08055F0C)
    check(f"no bank 2 ({('Normal', 'HighQ')[hq]}): stock's two kernel calls, output as 3.1.9", a == b and not HITS.get("pair")
          and HITS.get(("normal", "hq")[hq]) == 6, HITS)
del e.stubs[live]

# --- 4. cost ceilings: one 128-frame stereo block through voice_read, the reader and its fetch included. With stock's
# two kernel calls (the base tree, 2026-12-22): Normal 23,509 and HighQ 27,363 at any rate; with the pair: Normal
# 22,751 up / 21,983 down, HighQ 26,468 up / 24,932 down
CEIL = {(0, "up"): 23_000, (0, "down"): 22_300, (1, "up"): 26_800, (1, "down"): 25_300}
for hq in (0, 1):
    e.w32(PAD + 0x578, hq)
    for d, rate in (("up", 2 ** (7 / 12)), ("down", 2 ** (-5 / 12))):
        COUNT["n"] = 0
        COUNT["on"] = True
        block(e, 5000.3, rate, "voice_read")
        COUNT["on"] = False
        n = COUNT["n"]
        check(f"cost, stereo {('Normal', 'HighQ')[hq]} block a {('fifth up', 'fourth down')[d == 'down']}: {n:,} "
              f"instructions, ceiling {CEIL[(hq, d)]:,}", n <= CEIL[(hq, d)], n)

sys.exit(1 if fails else 0)
