"""CYBER2.6 bit-identical performance batch under Unicorn, on the image this tree links (FZ + DN set, as the unit):
 1. filt_block's switch block (filter_dsp.c run_x: the filter crossing the centre in two passes) and its start from
    off over a +0 lead-in (the frames before a note that starts inside the block are left as they are). Every output
    buffer, the whole filter object and the scratch are pinned to the base image's (CYBER2.6 before this batch):
    3,000 random blocks weighted to switches (every layout, n from 1 to 513, scratch on / off, drive on / off, tiny and
    large amplitudes) and 1,200 starts from off with lead-ins of 0..n frames (+0 in both channels, -0 or a denormal at
    the boundary, a lead-in on one channel only, mono / stereo / right only / one buffer).
 2. head_read (src/stretch/stretch_dsp.c, bank 2): the rate-1 Hermite and on-a-frame reads at gain 1. 2,500 random calls
    (rates 1 and others, fractions of 1..23 bits, gains, add / store, mono / stereo, with and without dr, zero runs,
    16-bit-quantised sources), outputs and the head pinned to the base image's.
 3. The reverb's first core call (src/fx/fx2.c): a magic that is not ours (no core ran this boot) leaves the 12 lines as
    the constructor left them and still resets the small state; an algorithm change still clears the lines; the
    output and the whole state equal a run that cleared them (Room in bank 2 and, with bank 2 not live, the plate).
 Costs: instructions against ceilings the base image is over.
NOT run: cycles, caches (instructions only)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, math, os, random, struct
import numpy as np
os.environ.setdefault("BANK2_NEW", "1")
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import *
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


def fz(e):
    e.uc.reg_write(UC_ARM_REG_FPSCR, e.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)   # FZ + DN, as the unit


_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)


def counter(e):
    nc, cnt = {}, [0]

    def onb(u, a, sz, _):
        k = nc.get((a, sz))
        if k is None:
            k = nc[(a, sz)] = sum(1 for _ in _md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        cnt[0] += k
    e.uc.hook_add(UC_HOOK_BLOCK, onb)
    e.uc.ctl_flush_tb()
    return cnt


# ============================================================ 1. the filter's switch block
e = Emu(IMG, "out/cave.elf")
OBJ, PARAMS, PAD, BUF, LBUF, RBUF = 0x24060000, 0x24061000, 0x24062000, 0x24063000, 0x24064000, 0x24066000
values = {}
e.stub(0x0806FB30, lambda: e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", values.get(e.arg(0), 0.0)))[0]))
e.w32(OBJ + 0x84, PARAMS)
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x100000)
SDRAM = 0xC0000000
APP_PADS, ARR = 0x24020088 + 0x1840, 0x24073000
store = APP_PADS + 1 * 0xF0 + 2 * 0x30
e.uc.mem_write(ARR, struct.pack("<HHI", 0x8B, 0, 0) + struct.pack("<HHI", 0xF1, 0, 0) + struct.pack("<HHI", 0xDB, 0, 0))
e.w32(store + 4, ARR)
e.uc.mem_write(store + 10, struct.pack("<H", 3))
e.w32(PAD + 0x18, 1 << 8 | 2)
fz(e)


def sdram(on):
    e.w32(0x38800F70, SDRAM if on else 0)
    e.w32(0x38800F74, SDRAM ^ 0x5052534D)


cnt = counter(e)


def fblock(L, R, layout, n):
    e.uc.mem_write(LBUF, np.asarray(L, "<f4").tobytes())
    e.uc.mem_write(RBUF, np.asarray(R, "<f4").tobytes())
    lp, rp = {"st": (LBUF, RBUF), "mono": (LBUF, 0), "right": (0, RBUF), "same": (LBUF, LBUF)}[layout]
    e.uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, lp, rp, 0, int(rp != 0)))
    cnt[0] = 0
    e.call("filter_process", OBJ, BUF, PAD, 0, count=40_000_000)
    fz(e)
    return cnt[0]


def fstate(n):
    # the scratch (XF) is left out: a work area each switch block fills before it reads it (the base copied the dry
    # signal there, run_x writes what ran there), never read across blocks
    return bytes(e.uc.mem_read(LBUF, 4 * n)) + bytes(e.uc.mem_read(RBUF, 4 * n)) + bytes(e.uc.mem_read(OBJ, 0x80))


# 1a. random blocks weighted to switches (as the XF2 rig: knob sign flips, exact 0, fresh objects)
rng, dig = random.Random(2606), hashlib.sha256()
sdram(True)
knob = 0.3
for trial in range(3000):
    if trial % 97 == 0:
        e.uc.mem_write(OBJ + 4, b"\xa5" * 0x80)          # fresh object (stale words): the next block starts from off
        sdram(rng.random() < 0.85)
    n = rng.choice([128, 128, 128, 128, 64, 1, 7, 33, 256, 512, 513])
    layout = rng.choice(["st", "st", "st", "st", "mono", "mono", "right", "same"])
    r = rng.random()
    if r < 0.45:
        knob = -knob if knob else rng.uniform(-1, 1)
    elif r < 0.55:
        knob = 0.0
    elif r < 0.6:
        knob = rng.choice([1.0, -1.0, 1e-3, -1e-3, 1e-30])
    else:
        knob = rng.uniform(-1, 1)
    res = rng.choice([0.0, 0.3, 0.5, 0.51, 0.6, 0.6, 1.0, rng.random()])
    values[PARAMS + 8], values[PARAMS + 0x44] = knob, res
    amp = rng.choice([1e-6, 0.01, 0.5, 1.0, 4.0, 40.0])
    fblock([rng.uniform(-amp, amp) for _ in range(n)], [rng.uniform(-amp, amp) for _ in range(n)], layout, n)
    dig.update(fstate(n))
D_SWITCH = dig.hexdigest()[:16]

# 1b. starts from off over a +0 lead-in
rng, dig, z_seen = random.Random(2607), hashlib.sha256(), set()
for trial in range(1200):
    e.uc.mem_write(OBJ + 4, b"\xa5" * 0x80)              # fresh object: filt_block zeroes it, on = 0 (from off)
    sdram(rng.random() < 0.85)
    n = rng.choice([128, 128, 128, 128, 128, 64, 100, 7, 1, 256])
    layout = rng.choice(["st", "st", "st", "mono", "mono", "right", "same"])
    z = min(n, rng.choice([0, 1, 2, n // 2, n - 1, n, rng.randrange(n + 1), rng.randrange(n + 1)]))
    knob = rng.choice([-1.0, 1.0, -0.25, 0.25, rng.uniform(-1, 1), 1e-3, -1e-3])
    res = rng.choice([0.0, 0.3, 0.6, 1.0, rng.random()])
    values[PARAMS + 8], values[PARAMS + 0x44] = knob, res
    amp = rng.choice([1e-6, 0.5, 1.0, 40.0])
    L = np.array([rng.uniform(-amp, amp) for _ in range(n)], "<f4")
    R = np.array([rng.uniform(-amp, amp) for _ in range(n)], "<f4")
    L[:z] = 0.0
    R[:z] = 0.0
    edge = rng.random()
    if z < n and edge < 0.15:
        L[z] = -0.0                                      # -0 ends the lead-in (not +0 bits)
    elif z < n and edge < 0.25:
        R[z] = np.float32(1e-40)                         # a denormal ends it
    elif edge < 0.4 and z > 0:
        R[rng.randrange(z)] = rng.uniform(-amp, amp)     # a lead-in on one channel only
    if z == n and rng.random() < 0.3:
        L[:] = 0.0
        R[:] = 0.0
    z_seen.add(min(z, 3) if z < n else "all")
    fblock(L, R, layout, n)
    dig.update(fstate(n))
    if rng.random() < 0.5:                               # and the block after it (the states carried on)
        values[PARAMS + 8] = knob if rng.random() < 0.7 else -knob
        L2 = np.array([rng.uniform(-amp, amp) for _ in range(n)], "<f4")
        fblock(L2, L2[::-1].copy(), layout, n)
        dig.update(fstate(n))
D_LEADIN = dig.hexdigest()[:16]
print(f"     filter digests: switch {D_SWITCH} lead-in {D_LEADIN} (lead-ins seen {sorted(map(str, z_seen))})")
check("filter switch block: 3,000 random blocks (switches, every layout, n 1..513, scratch on / off, drive on / off), "
      "every output and the filter object equal the base image's", D_SWITCH == "aab657fe07a527ba", D_SWITCH)
check("filter from off over a +0 lead-in: 1,200 starts (lead-in 0..n frames, -0 / denormal edges, one channel only, every "
      "layout) and the block after, equal the base image's", D_LEADIN == "50d4174afc39d83c", D_LEADIN)


def sines(b):
    return ([0.4 * math.sin(2 * math.pi * 220 * (b * 128 + i) / 48000) for i in range(128)],
            [0.4 * math.sin(2 * math.pi * 330 * (b * 128 + i) / 48000) for i in range(128)])


sdram(True)
values[PARAMS + 0x44] = 0.6                              # driven (the owner's Wavetable pad, Res 60 %)
cost = {}
for case, seq in (("LP->HP", [-0.25, -0.25, -0.25, 0.25]), ("HP->LP", [0.25, 0.25, 0.25, -0.25])):
    for b, k in enumerate(seq):
        values[PARAMS + 8] = k
        cost[case] = fblock(*sines(b), "st", 128)
e.uc.mem_write(OBJ + 4, b"\xa5" * 0x80)
values[PARAMS + 8] = -0.25
L, R = sines(0)
L[:64] = [0.0] * 64
R[:64] = [0.0] * 64
cost["from off, 64 +0 frames"] = fblock(L, R, "st", 128)
e.uc.mem_write(OBJ + 4, b"\xa5" * 0x80)
cost["from off, no lead-in"] = fblock(*sines(0), "st", 128)
values[PARAMS + 8] = -0.25
cost["steady"] = fblock(*sines(1), "st", 128)
print("     filter costs (stereo, 128 frames, Res 60 %):", ", ".join(f"{k} {v:,}" for k, v in cost.items()))
check(f"cost: the crossing (driven, stereo) LP->HP {cost['LP->HP']:,} and HP->LP {cost['HP->LP']:,} instructions <= 23,000 "
      "(base 25,523 / 25,534)", cost["LP->HP"] <= 23_000 and cost["HP->LP"] <= 23_000, cost)
check(f"cost: from off with 64 +0 frames {cost['from off, 64 +0 frames']:,} <= 9,500 (base 14,6xx); no lead-in "
      f"{cost['from off, no lead-in']:,} <= 14,000; steady {cost['steady']:,} <= 13,000 (unchanged)",
      cost["from off, 64 +0 frames"] <= 9_500 and cost["from off, no lead-in"] <= 14_000 and cost["steady"] <= 13_000, cost)

# the filter without bank 2: stock's filter, called as before (test_filter.py has the register detail)
called = []
e.stub(e.sym["b2_live"] & ~1, value=0)
e.stub(0x080762D8, lambda: called.append((e.arg(0), e.r32(e.arg(0) + 0x60))))   # stock's filter (test_filter.py)
values[PARAMS + 8] = 0.25
fblock(*sines(0), "st", 128)
check("bank 2 not live: filter_process hands the block to stock's filter, once, with the object's + 0x60 back at + 4",
      called == [(OBJ, OBJ + 4)], called)
del e.stubs[e.sym["b2_live"] & ~1]
del e.stubs[0x080762D8]
del e

# ============================================================ 2. head_read
e = Emu(IMG, "out/cave.elf")
fz(e)
SRC, H, DL, DR, SCR, FETCH = 0x24070000, 0x24070100, 0x24068000, 0x2406A000, 0x24040000, 0x081F0001
e.uc.mem_write(FETCH & ~1, b"\x70\x47")
src_data = dict(L=None, R=None)


def fetch():
    u = e.uc
    l, r, n = u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3)
    pos = struct.unpack("<i", bytes(u.mem_read(u.reg_read(UC_ARM_REG_SP), 4)))[0]
    idx = np.arange(pos, pos + n) + 64
    u.mem_write(l, src_data["L"][idx].tobytes())
    if r:
        u.mem_write(r, src_data["R"][idx].tobytes())
    e.ret()


e.stubs[FETCH & ~1] = fetch
cnt = counter(e)
HR = e.sym["head_read"] & ~1


def hread(L, R, stereo, hi, hf, rate, n, g0, dg, add, use_dr, dl0, dr0):
    u = e.uc
    src_data["L"], src_data["R"] = L, R
    u.mem_write(SRC, struct.pack("<IiiIII", 0, 0, 1 << 20, stereo, FETCH, 0))
    u.mem_write(H, struct.pack("<if", hi, hf))
    u.mem_write(DL, dl0.tobytes() + b"\xee" * 16)
    u.mem_write(DR, dr0.tobytes() + b"\xee" * 16)
    sp = STACK - 0x40
    u.mem_write(sp, struct.pack("<III", DR if use_dr else 0, add, SCR))
    for reg, v in ((UC_ARM_REG_R0, SRC), (UC_ARM_REG_R1, H), (UC_ARM_REG_R2, n), (UC_ARM_REG_R3, DL)):
        u.reg_write(reg, v)
    for reg, v in ((UC_ARM_REG_S0, rate), (UC_ARM_REG_S1, g0), (UC_ARM_REG_S2, dg)):
        u.reg_write(reg, struct.unpack("<I", struct.pack("<f", v))[0])
    u.reg_write(UC_ARM_REG_SP, sp)
    u.reg_write(UC_ARM_REG_LR, 0x0807FFF0 | 1)
    cnt[0] = 0
    u.emu_start(HR | 1, 0x0807FFF0, count=2_000_000)
    assert u.reg_read(UC_ARM_REG_PC) == 0x0807FFF0
    fz(e)
    return (bytes(u.mem_read(DL, 4 * n + 16)) + bytes(u.mem_read(DR, 4 * n + 16)) + bytes(u.mem_read(H, 8))), cnt[0]


rng, dig, M = np.random.default_rng(11), hashlib.sha256(), 1 << 14
for c in range(2500):
    kind = rng.integers(0, 10)
    L = (rng.standard_normal(M) * rng.choice([0.3, 1.0, 1e-3])).astype("<f4")
    R = (rng.standard_normal(M) * 0.3).astype("<f4")
    if rng.random() < 0.2:
        L[rng.random(M) < 0.3] = 0.0
    if rng.random() < 0.1:
        L = (np.round(L * 32767) / 32768).astype("<f4")
    stereo = int(rng.random() < 0.7)
    n = int(rng.choice([128, 96, 35, 32, 1, 2, 3, 240, int(rng.integers(1, 241))]))
    if kind < 6:
        rate = 1.0
        bits = int(rng.integers(1, 24))
        hf = float(rng.integers(1, 1 << bits)) / (1 << bits)
        if rng.random() < 0.1:
            hf = float(np.float32(rng.random()))
    elif kind < 8:
        rate, hf = 1.0, 0.0
    else:
        rate, hf = float(np.float32(rng.uniform(0.25, 3.0))), float(np.float32(rng.random()))
    hf = float(np.float32(hf))
    hi = int(rng.integers(8, M - 1000))
    if rng.random() < 0.15:
        hi = int(rng.choice([1, 2, 3, 4, 7, 8, 15, 16, 31, 63, 127, 255, 511, 1023, 2047, 4095]))   # near powers of two
    gsel = rng.integers(0, 6)
    a0 = float(np.float32(rng.random()))
    dgv = float(np.float32((rng.random() - a0) / max(n, 1)))
    g0, dg = [(1.0, 0.0), (1.0, 0.0), (a0, dgv), (float(np.float32(1 - a0)), -dgv), (1.0, -0.0), (0.0, 0.0)][gsel]
    add = int(rng.random() < 0.3)
    use_dr = int(rng.random() < 0.85)
    dl0 = (rng.standard_normal(n) * 0.5).astype("<f4")
    dr0 = (rng.standard_normal(n) * 0.5).astype("<f4")
    dig.update(hread(L, R, stereo, hi, hf, rate, n, g0, dg, add, use_dr, dl0, dr0)[0])
D_HR = dig.hexdigest()[:16]
print(f"     head_read digest {D_HR}")
check("head_read: 2,500 random calls (rate 1 and others, fractions of 1..23 bits, heads near powers of two, gains, add / "
      "store, mono / stereo, with and without dr), outputs (and the words after them) and the head equal the base image's",
      D_HR == "bb114adf4e9c729b", D_HR)
rng0 = np.random.default_rng(5)
L0 = (rng0.standard_normal(M) * 0.3).astype("<f4")
R0 = (rng0.standard_normal(M) * 0.3).astype("<f4")
z128 = np.zeros(128, "<f4")
c_herm = hread(L0, R0, 1, 5000, 0.9375, 1.0, 128, 1.0, 0.0, 0, 1, z128, z128)[1]
c_plain = hread(L0, R0, 1, 5000, 0.0, 1.0, 128, 1.0, 0.0, 0, 1, z128, z128)[1]
c_gen = hread(L0, R0, 1, 5000, 0.40625, 1.0, 96, 0.0, 1 / 96, 0, 1, z128[:96], z128[:96])[1]
print(f"     head_read costs: rate-1 Hermite {c_herm:,}, on a frame {c_plain:,}, join fade {c_gen:,}")
check(f"cost: head_read stereo 128 frames at gain 1, rate-1 Hermite {c_herm:,} <= 6,500 (base 7,614) and on a frame "
      f"{c_plain:,} <= 1,000 (base 2,858) instructions; join fade {c_gen:,} <= 5,900 (as before)",
      c_herm <= 6_500 and c_plain <= 1_000 and c_gen <= 5_900, (c_herm, c_plain, c_gen))
del e

# ============================================================ 3. the reverb's first core call
e = Emu(IMG, "out/cave.elf")
fz(e)
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
STATE, POOL, ROBJ, APPFX, RARR = 0x24040000, 0x24100000, 0x24041000, 0x24020088 + 0x2FC0, 0x24042000
IN, OL, OR_ = 0x24043000, 0x24044000, 0x24045000
e.uc.mem_map(0x24100000, 0x40000)
BUFS = [(0x08, 512), (0x0B, 512), (0x0E, 512), (0x11, 512), (0x14, 1024), (0x19, 1024),
        (0x1E, 8192), (0x21, 8192), (0x25, 8192), (0x27, 8192), (0x29, 8192), (0x2B, 8192)]
LINES = sum(k for _, k in BUFS) * 4
a = POOL
for w, k in BUFS:
    e.w32(STATE + 4 * w, a)
    a += k * 4
cnt = counter(e)
NR = 256
MAGIC_AT = 0x38800A00


def select(v, row=1):
    data = (struct.pack("<HHI", 0x37, 0, 600) + struct.pack("<HHI", 0x198, 0, v)
            + b"".join(struct.pack("<HHI", k, 0, x) for k, x in {0x1D7: 500, 0x1D8: 300, 0x1D9: 500, 0x1DA: 1000}.items()))
    e.uc.mem_write(RARR, data)
    e.w32(APPFX + row * 0x18 + 4, RARR)
    e.uc.mem_write(APPFX + row * 0x18 + 10, struct.pack("<H", 6))
    e.w32(ROBJ + 0x18, 3 << 16 | row << 8)


def rblock(x):
    e.uc.mem_write(IN, np.asarray(x, "<f4").tobytes())
    e.uc.reg_write(UC_ARM_REG_R4, ROBJ)
    e.w32(STACK, NR)
    cnt[0] = 0
    e.call("fx2_core_thunk", STATE, IN, OL, OR_, count=40_000_000)
    fz(e)
    return cnt[0]


def rstate():
    return (bytes(e.uc.mem_read(OL, 4 * NR)) + bytes(e.uc.mem_read(OR_, 4 * NR)) + bytes(e.uc.mem_read(POOL, LINES))
            + bytes(e.uc.mem_read(MAGIC_AT, 0x100)) + bytes(e.uc.mem_read(STATE, 0x400)))


SNAP = {}


def fresh_boot(magic_word, alg_word):
    """lines as the constructor leaves them (zeros), the small state stale, the magic / algorithm words given; the
    plate's own words in its state block and the rest of backup SRAM (FX OUT's state) as at the first fresh_boot"""
    if not SNAP:
        SNAP.update(state=bytes(e.uc.mem_read(STATE, 0x400)), bkp=bytes(e.uc.mem_read(MAGIC_AT + 0x5C, 0x600 - 0x5C)))
    e.uc.mem_write(STATE, SNAP["state"])
    e.uc.mem_write(MAGIC_AT + 0x5C, SNAP["bkp"])
    e.uc.mem_write(POOL, bytes(LINES))
    e.uc.mem_write(MAGIC_AT, b"\xa5" * 0x5C)             # struct fx2_state: 0x38800a00..0x38800a5b
    e.uc.mem_write(MAGIC_AT, struct.pack("<II", magic_word, alg_word))
    e.uc.mem_write(STATE, struct.pack("<ff", 0.6 * 0.93, 0.4))


sig = [[0.3 * math.sin(i * 0.05 + b) + (0.5 if (b == 0 and i == 3) else 0.0) for i in range(NR)] for b in range(6)]
# struct fx2_state from er_pos on, as fx2.c clear() leaves it: positions and filters 0, the four modulation phases a
# quarter apart
CLEARED = bytes(4 + 8 + 16 + 8 + 32) + struct.pack("<4I", 0, 0x40000000, 0x80000000, 0xC0000000)
select(1)
rblock(sig[0])                                           # learn our magic (written by the first call)
MAGIC = struct.unpack("<I", bytes(e.uc.mem_read(MAGIC_AT, 4)))[0]
for alg, live in ((1, True), (0, True), (1, False)):
    SNAP.clear()
    if not live:
        e.stub(e.sym["b2_live"] & ~1, value=0)
    select(alg)
    run_alg = alg if live else 0
    fresh_boot(0xA5A5A5A5, 0xA5A5A5A5)                   # no core ran this boot
    c_first = rblock(sig[0])
    first = rstate()
    outs_a = [first] + [(rblock(s), rstate())[1] for s in sig[1:]]
    if live:                                             # 2.6: with bank 2 live a Type change clears in bank 2 over
        fresh_boot(MAGIC, run_alg)                       # its own blocks (fx2_room.c): the same zero lines, as a clear
        e.uc.mem_write(MAGIC_AT + 8, CLEARED)            # leaves them, small state included
    else:
        fresh_boot(MAGIC, run_alg ^ 1)                   # the very same zero lines, cleared (an algorithm change)
    c_clear = rblock(sig[0])
    outs_b = [rstate()] + [(rblock(s), rstate())[1] for s in sig[1:]]
    tag = {(1, True): "Room", (0, True): "Plate", (1, False): "Room selected, bank 2 not live (plate)"}[(alg, live)]
    check(f"reverb {tag}: the first call with a magic not ours, 6 blocks, output + lines + small state + magic equal a "
          "run that cleared the zero lines", outs_a == outs_b)
    if live:
        check(f"cost: reverb {tag} first call {c_first:,} instructions <= a block on lines already cleared {c_clear:,} + 1,000 "
              "(no clear in it)", c_first <= c_clear + 1_000, (c_first, c_clear))
    else:
        check(f"cost: reverb {tag} first call {c_first:,} instructions <= the clearing call {c_clear:,} - 45,000",
              c_first <= c_clear - 45_000, (c_first, c_clear))
    if not live:
        del e.stubs[e.sym["b2_live"] & ~1]
# the skip never leaves stale lines: an algorithm change this boot still clears them, the small state is reset either way
select(1)
fresh_boot(MAGIC, 0)
e.uc.mem_write(POOL, b"\x3f\x80\x00\x00" * (LINES // 4))   # stale lines from the plate
e.stub(e.sym["fxout_run"] & ~1)
for _ in range(3):                                       # 2.6, bank 2 live: the old Type's faded block, then the clear
    rblock(sig[0])                                       # over two (fx2_room.c rv_core_b2)
lines = bytes(e.uc.mem_read(POOL, LINES))
w = struct.unpack("<II", bytes(e.uc.mem_read(MAGIC_AT, 8)))
check("Plate -> Room this boot: the 12 lines are cleared, magic and algorithm set", lines == bytes(LINES) and w == (MAGIC, 1), w)
e.stub(e.sym["rv_core"] & ~1)
fresh_boot(0x12345678, 1)
e.uc.mem_write(POOL, b"\x3f\x80\x00\x00" * (LINES // 4))
e.uc.mem_write(MAGIC_AT + 8, b"\x77" * 0x54)
rblock(sig[0])
small_new = bytes(e.uc.mem_read(MAGIC_AT, 0x5C))
lines = bytes(e.uc.mem_read(POOL, LINES))
small_clear = struct.pack("<II", MAGIC, 1) + CLEARED   # (2.6: a Type change with bank 2 live clears in bank 2)
check("a magic not ours: the lines are left as they are (the constructor's), the small state is reset as by a clear",
      lines == b"\x3f\x80\x00\x00" * (LINES // 4) and small_new == small_clear, (small_new.hex()[:64], small_clear.hex()[:64]))
fresh_boot(MAGIC, 1)
e.uc.mem_write(POOL, b"\x3f\x80\x00\x00" * (LINES // 4))
e.uc.mem_write(MAGIC_AT + 8, b"\x77" * 0x54)
rblock(sig[0])
check("same algorithm, our magic: nothing is cleared or reset (as before)",
      bytes(e.uc.mem_read(POOL, LINES)) == b"\x3f\x80\x00\x00" * (LINES // 4) and bytes(e.uc.mem_read(MAGIC_AT + 8, 0x54)) == b"\x77" * 0x54)

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
