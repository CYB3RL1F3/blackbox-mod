"""CYBER2.7: the filter's switch block (filter_dsp.c) runs the generated kernel and then fade_pass (run_x) for what
runs after a switch, instead of 2.6's C loop with the fade inline: every crossing (X_IN) and every start from off
(X_SELF, run_xs) but a clean high-pass's, which keeps 2.6's C loop (as cheap a frame); filt_block's +0 lead-in scan
tests four frames a step. Under Unicorn, on the image this tree links (FZ + DN set, as the unit):
 1. IDENTITY: 2,000 random 128-frame switch blocks (stereo and mono; crossings LP <-> HP clean, driven, the same drive
    on both sides (shared: X_IN without the input clip) and different drives; starts from off with +0 lead-ins of
    0..128 frames, -0 / denormal edges, a lead-in on one channel only; NaN / inf / huge / tiny inputs) and the block
    after each: every output buffer and the whole filter object equal 2.6's (the digest taken on 2.6). 600 more with
    flush-to-zero off (default NaN on): denormal states through every operation, the same bits.
 2. COST: no switch block costs more instructions than 2.6's: every start from off over every lead-in z = 0..128 (stereo
    and mono, LP / HP, clean / driven / Res 60 %: 1,548 blocks), the crossings (LP->HP, HP->LP; clean, driven, shared,
    driven <-> clean, another drive), on -> off, and the block after each. And every switch block the kernel path
    takes (crossings; starts but a clean high-pass's, lead-ins of 0 / 1 / 64 / 127 frames) costs at most its ceiling,
    below 2.6's count (2.6 is over every one).
 3. STACK: run_x's frame (its push and sub sp) and run_xs's are no bigger than run_xo's, fade_pass is a leaf without
    stack (no push, no sub sp, no call), run_xs reaches run_x by a tail call, and, measured, the deepest point under
    run_x and under run_xs (kernel and fade included) is no deeper than under run_xo (2.6's deepest path under
    filt_block, pinned at its 2.6 depth).
 4. WITHOUT BANK 2: b2_live() 0 -> stock's filter takes the switch blocks, and no instruction of run_x, run_xs, run_xo,
    fade_pass or a kernel executes.
NOT run: cycles, caches, SDRAM latency (instructions only)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, math, os, random, re, struct, subprocess
import numpy as np
os.environ.setdefault("BANK2_NEW", "1")
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_S0, UC_ARM_REG_SP
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


e = Emu(IMG, ELF)
uc, sym = e.uc, e.sym
FZDN = 0x03000000


def fpmode(bits):
    uc.reg_write(UC_ARM_REG_FPSCR, (uc.reg_read(UC_ARM_REG_FPSCR) & ~FZDN) | bits)


# ------------------------------------------------------------------------------------------------ the rig (test_perf26's)
OBJ, PARAMS, PAD, BUF, LBUF, RBUF = 0x24060000, 0x24061000, 0x24062000, 0x24063000, 0x24064000, 0x24066000
values = {}
e.stub(0x0806FB30, lambda: uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", values.get(e.arg(0), 0.0)))[0]))
e.w32(OBJ + 0x84, PARAMS)
uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x100000)
SDRAM = 0xC0000000
APP_PADS, ARR = 0x24020088 + 0x1840, 0x24073000
store = APP_PADS + 1 * 0xF0 + 2 * 0x30
uc.mem_write(ARR, struct.pack("<HHI", 0x8B, 0, 0) + struct.pack("<HHI", 0xF1, 0, 0) + struct.pack("<HHI", 0xDB, 0, 0))
e.w32(store + 4, ARR)
uc.mem_write(store + 10, struct.pack("<H", 3))
e.w32(PAD + 0x18, 1 << 8 | 2)
e.w32(0x38800F70, SDRAM)                                 # the SDRAM block (the switch block's scratch) is there
e.w32(0x38800F74, SDRAM ^ 0x5052534D)
FP = [FZDN]


def fblock(L, R, layout, n=128):
    uc.mem_write(LBUF, np.asarray(L, "<f4").tobytes())
    uc.mem_write(RBUF, np.asarray(R, "<f4").tobytes())
    lp, rp = {"st": (LBUF, RBUF), "mono": (LBUF, 0)}[layout]
    uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, lp, rp, 0, int(rp != 0)))
    fpmode(FP[0])
    e.call("filter_process", OBJ, BUF, PAD, 0, count=40_000_000)


def fstate(n=128):
    return bytes(uc.mem_read(LBUF, 4 * n)) + bytes(uc.mem_read(RBUF, 4 * n)) + bytes(uc.mem_read(OBJ, 0x80))


def fresh():
    uc.mem_write(OBJ + 4, b"\xa5" * 0x80)                # stale words: filt_block zeroes it, on = 0 (from off)


SPECIAL = [float("nan"), float("inf"), float("-inf"), 3e38, -3e38, 1e30, -1e30, 1e-39, -1e-41, -0.0]


def identity(seed, trials, amps):
    rng, dig, seen = random.Random(seed), hashlib.sha256(), set()
    for trial in range(trials):
        layout = rng.choice(["st", "st", "st", "mono"])
        kind = rng.random()
        side = rng.choice([-1, 1])
        k0 = side * rng.choice([0.25, 0.5, 0.9, 1.0, 1e-3, rng.random()])
        r0 = rng.choice([0.0, 0.3, 0.5, 0.6, 0.75, 1.0, rng.uniform(0.5, 1.0)])
        amp = rng.choice(amps)
        L = np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4")
        R = np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4")
        if rng.random() < 0.15:
            for _ in range(rng.choice([1, 2, 5])):
                (L if rng.random() < 0.6 else R)[rng.randrange(128)] = rng.choice(SPECIAL)
        if kind < 0.45:                                  # a crossing: X_OUT (what ran) then X_IN (what runs)
            fresh()
            r1 = r0 if rng.random() < 0.4 else rng.choice([0.0, 0.3, 0.6, 1.0, rng.uniform(0.5, 1.0)])   # shared / not
            k1 = -side * rng.choice([0.25, 0.5, 1.0, 1e-3, rng.random()])
            for b in range(rng.choice([1, 2, 3])):       # some blocks on the first side
                values[PARAMS + 8], values[PARAMS + 0x44] = k0, r0
                fblock(np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4"),
                       np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4"), layout)
            values[PARAMS + 8], values[PARAMS + 0x44] = k1, r1
            seen.add(("cross", layout, r0 == r1 and r0 > 0.5))
        else:                                            # from off: X_SELF over a +0 lead-in of z frames
            fresh()
            z = rng.choice([0, 0, 1, 2, 3, 4, 5, 63, 64, 125, 126, 127, 128, rng.randrange(129), rng.randrange(129)])
            L[:z] = 0.0
            R[:z] = 0.0
            edge = rng.random()
            if z < 128 and edge < 0.15:
                L[z] = -0.0                              # -0 ends the lead-in (not +0 bits)
            elif z < 128 and edge < 0.25:
                R[z] = np.float32(1e-40)                 # a denormal ends it
            elif edge < 0.35 and z > 0:
                R[rng.randrange(z)] = rng.uniform(-amp, amp)   # a lead-in on one channel only
            values[PARAMS + 8], values[PARAMS + 0x44] = k0, r0
            seen.add(("off", layout, min(z, 2) if z < 128 else "all"))
        fblock(L, R, layout)
        dig.update(fstate())
        values[PARAMS + 8] = values[PARAMS + 8] if rng.random() < 0.8 else -values[PARAMS + 8]   # the block after
        fblock(np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4"),
               np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4"), layout)
        dig.update(fstate())
    return dig.hexdigest()[:16], seen


# ------------------------------------------------------------------------------------------------ 4. without bank 2 (first:
# nothing of ours has run yet in this emulator)
names = ("run_x", "run_xs", "run_xo", "fade_pass")
fsz = {}
for line in subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 4 and (p[3] in names or re.fullmatch(r"fk_(id[01]|x\d\dd\d)h[01](st|mo)", p[3])):
        fsz[p[3]] = (int(p[0], 16) & ~1, int(p[1], 16))
check("run_x, run_xs, run_xo, fade_pass and the 24 kernels are linked", all(n in fsz for n in names) and len(fsz) == 28,
      sorted(fsz))
ours = [0]
hk = [uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: ours.__setitem__(0, ours[0] + 1), begin=lo, end=lo + sz - 1)
      for lo, sz in fsz.values()]
called = []
e.stub(sym["b2_live"] & ~1, value=0)
e.stub(0x080762D8, lambda: called.append((e.arg(0), e.r32(e.arg(0) + 0x60))))   # stock's filter (test_filter.py)
fresh()
values[PARAMS + 8], values[PARAMS + 0x44] = -0.25, 0.6
L0 = [0.4 * math.sin(2 * math.pi * 220 * i / 48000) for i in range(128)]
fblock(L0, L0, "st")
values[PARAMS + 8] = 0.25
fblock(L0, L0, "st")
check("bank 2 not live: a start from off and a crossing go to stock's filter (twice, the object's + 0x60 back at + 4), "
      f"and no instruction of run_x, run_xs, run_xo, fade_pass or a kernel runs [{ours[0]}]",
      called == [(OBJ, OBJ + 4)] * 2 and ours[0] == 0, (called, ours[0]))
del e.stubs[sym["b2_live"] & ~1]
del e.stubs[0x080762D8]
for h in hk:
    uc.hook_del(h)

# ------------------------------------------------------------------------------------------------ 1. identity
D_FZ, seen = identity(2701, 2000, [1e-6, 0.01, 0.5, 1.0, 4.0, 40.0])
FP[0] = 0x02000000                                       # flush-to-zero off, default NaN on
D_NOFZ, seen0 = identity(2702, 600, [1e-37, 1e-35, 3e-38, 0.01, 1.0, 40.0])
FP[0] = FZDN
print(f"     digests: FZ+DN {D_FZ}, FZ off {D_NOFZ}; cases seen {len(seen | seen0)}")
want = {(c, l, s) for c in ("cross",) for l in ("st", "mono") for s in (False, True)} | \
       {("off", l, z) for l in ("st", "mono") for z in (0, 1, 2, "all")}
check("the identity run saw every case: crossings shared / not, starts from off with lead-ins 0 / 1 / 2+ / all, stereo "
      "and mono", want <= (seen | seen0), sorted(map(str, want - (seen | seen0))))
check(f"2,000 random switch blocks and the block after each (FZ+DN): outputs and the filter object equal 2.6's "
      f"[{D_FZ}]", D_FZ == "14a914e17b0fd49a", D_FZ)
check(f"600 random switch blocks, tiny inputs, FZ off / DN on: equal 2.6's [{D_NOFZ}]", D_NOFZ == "58002ed6e1c13448",
      D_NOFZ)

# ------------------------------------------------------------------------------------------------ 2. cost
_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
_nc, cnt = {}, [0]


def _onb(u, a, sz, _):
    k = _nc.get((a, sz))
    if k is None:
        k = _nc[(a, sz)] = sum(1 for _ in _md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    cnt[0] += k


hc = uc.hook_add(UC_HOOK_BLOCK, _onb)                    # instructions executed (test_perf26.py's counter)
uc.ctl_flush_tb()


def tone(hz, b, ph=0.0, amp=0.4):
    return [amp * math.sin(2 * math.pi * hz * (b * 128 + i) / 48000 + ph) for i in range(128)]


def counted(L, R, layout):
    cnt[0] = 0
    fblock(L, R, layout)
    return cnt[0]


def seq(steps, layout, lead=0):
    """blocks at steps[i] = (knob, res); the last two (the switch block and the block after) counted"""
    fresh()
    out = []
    for b, (k, res) in enumerate(steps):
        values[PARAMS + 8], values[PARAMS + 0x44] = k, res
        L, R = tone(220, b), tone(330, b, 1.0)
        if b == len(steps) - 2 and lead:
            L[:lead] = [0.0] * lead
            R[:lead] = [0.0] * lead
        out.append(counted(L, R, layout))
    return out[-2:]


VARIANTS = [(lay, side, nm) for lay in ("st", "mono") for side in ("LP", "HP") for nm in ("clean", "driven", "Res 60 %")]
KNOB, RES = {"LP": -0.5, "HP": 0.5}, {"clean": 0.3, "driven": 1.0, "Res 60 %": 0.6}
seq([(-0.5, 0.3)] * 2, "st")                             # warm the emulator (the first call reads the payload)
sweep = {}
for lay, side, nm in VARIANTS:                           # every start from off, every lead-in
    row = []
    for z in range(129):
        fresh()
        values[PARAMS + 8], values[PARAMS + 0x44] = KNOB[side], RES[nm]
        L, R = tone(220, 0), tone(330, 0, 1.0)
        L[:z] = [0.0] * z
        R[:z] = [0.0] * z
        row.append(counted(L, R, lay))
    sweep[f"{lay} {side} {nm}"] = row
got = {}
for lay in ("st", "mono"):
    for nm, dr in (("clean", 0.3), ("driven", 1.0), ("Res 60 %", 0.6)):
        got[f"{lay} cross LP->HP {nm}"] = seq([(-0.5, dr)] * 3 + [(0.5, dr)] * 2, lay)
        got[f"{lay} cross HP->LP {nm}"] = seq([(0.5, dr)] * 3 + [(-0.5, dr)] * 2, lay)
        got[f"{lay} off->on LP {nm}"] = seq([(0.0, dr)] * 3 + [(-0.5, dr)] * 2, lay)
        got[f"{lay} off->on HP {nm}"] = seq([(0.0, dr)] * 3 + [(0.5, dr)] * 2, lay)
        got[f"{lay} on->off {nm}"] = seq([(-0.5, dr)] * 3 + [(0.0, dr)] * 2, lay)
    got[f"{lay} cross driven->clean"] = seq([(-0.5, 1.0)] * 3 + [(0.5, 0.3)] * 2, lay)
    got[f"{lay} cross clean->driven"] = seq([(-0.5, 0.3)] * 3 + [(0.5, 1.0)] * 2, lay)
    got[f"{lay} cross driven->driven, another drive"] = seq([(-0.5, 1.0)] * 3 + [(0.5, 0.6)] * 2, lay)
    for z in (1, 64, 127):
        got[f"{lay} off->on LP driven, {z} +0 frames"] = seq([(0.0, 1.0)] * 3 + [(-0.5, 1.0)] * 2, lay, lead=z)
        got[f"{lay} off->on LP clean, {z} +0 frames"] = seq([(0.0, 0.3)] * 3 + [(-0.5, 0.3)] * 2, lay, lead=z)
        got[f"{lay} off->on HP clean, {z} +0 frames"] = seq([(0.0, 0.3)] * 3 + [(0.5, 0.3)] * 2, lay, lead=z)
uc.hook_del(hc)
if os.environ.get("RUNX_DUMP"):
    print("GOT", repr(got))
    print("SWEEP", repr(sweep))
# 2.6 (its C loop), this rig: [switch block, block after]
BASE = {"st cross LP->HP clean": [10714, 4828], "st cross HP->LP clean": [11744, 5092],
    "st off->on LP clean": [6726, 5092], "st off->on HP clean": [5699, 4828], "st on->off clean": [7841, 156],
    "st cross LP->HP driven": [20719, 10724], "st cross HP->LP driven": [21108, 10987],
    "st off->on LP driven": [13104, 10987], "st off->on HP driven": [12757, 10724], "st on->off driven": [13733, 156],
    "st cross LP->HP Res 60 %": [20719, 10724], "st cross HP->LP Res 60 %": [21108, 10987],
    "st off->on LP Res 60 %": [13391, 10987], "st off->on HP Res 60 %": [13003, 10724],
    "st on->off Res 60 %": [13733, 156], "st cross driven->clean": [16608, 4828],
    "st cross clean->driven": [17629, 10724], "st cross driven->driven, another drive": [23793, 10724],
    "st off->on LP driven, 1 +0 frames": [13010, 10987], "st off->on LP clean, 1 +0 frames": [6684, 5092],
    "st off->on HP clean, 1 +0 frames": [5665, 4828], "st off->on LP driven, 64 +0 frames": [7130, 10987],
    "st off->on LP clean, 64 +0 frames": [4038, 5092], "st off->on HP clean, 64 +0 frames": [3523, 4828],
    "st off->on LP driven, 127 +0 frames": [1453, 10987], "st off->on LP clean, 127 +0 frames": [1392, 5092],
    "st off->on HP clean, 127 +0 frames": [1381, 4828], "mono cross LP->HP clean": [6108, 2712],
    "mono cross HP->LP clean": [6242, 2848], "mono off->on LP clean": [3780, 2848],
    "mono off->on HP clean": [3264, 2712], "mono on->off clean": [4648, 156],
    "mono cross LP->HP driven": [10737, 5663], "mono cross HP->LP driven": [10870, 5800],
    "mono off->on LP driven": [6838, 5800], "mono off->on HP driven": [6426, 5663], "mono on->off driven": [7597, 156],
    "mono cross LP->HP Res 60 %": [10737, 5663], "mono cross HP->LP Res 60 %": [10870, 5800],
    "mono off->on LP Res 60 %": [6988, 5800], "mono off->on HP Res 60 %": [6601, 5663],
    "mono on->off Res 60 %": [7597, 156], "mono cross driven->clean": [9058, 2712],
    "mono cross clean->driven": [8936, 5663], "mono cross driven->driven, another drive": [12019, 5663],
    "mono off->on LP driven, 1 +0 frames": [6793, 5800], "mono off->on LP clean, 1 +0 frames": [3760, 2848],
    "mono off->on HP clean, 1 +0 frames": [3248, 2712], "mono off->on LP driven, 64 +0 frames": [3958, 5800],
    "mono off->on LP clean, 64 +0 frames": [2500, 2848], "mono off->on HP clean, 64 +0 frames": [2240, 2712],
    "mono off->on LP driven, 127 +0 frames": [1273, 5800], "mono off->on LP clean, 127 +0 frames": [1240, 2848],
    "mono off->on HP clean, 127 +0 frames": [1232, 2712]}
BASE_SWEEP = {   # starts from off, cost by lead-in z = 0..128
    "st LP clean": [6789, 6747, 6705, 6663, 6621, 6579, 6537, 6495, 6453, 6411, 6369, 6327, 6285, 6243, 6201, 6159,
        6117, 6075, 6033, 5991, 5949, 5907, 5865, 5823, 5781, 5739, 5697, 5655, 5613, 5571, 5529, 5487, 5445, 5403,
        5361, 5319, 5277, 5235, 5193, 5151, 5109, 5067, 5025, 4983, 4941, 4899, 4857, 4815, 4773, 4731, 4689, 4647,
        4605, 4563, 4521, 4479, 4437, 4395, 4353, 4311, 4269, 4227, 4185, 4143, 4101, 4059, 4017, 3975, 3933, 3891,
        3849, 3807, 3765, 3723, 3681, 3639, 3597, 3555, 3513, 3471, 3429, 3387, 3345, 3303, 3261, 3219, 3177, 3135,
        3093, 3051, 3009, 2967, 2925, 2883, 2841, 2799, 2757, 2715, 2673, 2631, 2589, 2547, 2505, 2463, 2421, 2379,
        2337, 2295, 2253, 2211, 2169, 2127, 2085, 2043, 2001, 1959, 1917, 1875, 1833, 1791, 1749, 1707, 1665, 1623,
        1581, 1539, 1497, 1455, 1402],
    "st LP driven": [13167, 13073, 12979, 12885, 12791, 12697, 12610, 12523, 12436, 12349, 12262, 12175, 12088, 12001,
        11914, 11827, 11740, 11653, 11566, 11479, 11392, 11305, 11218, 11124, 11030, 10936, 10842, 10748, 10654, 10560,
        10466, 10372, 10278, 10184, 10090, 9996, 9902, 9808, 9714, 9620, 9526, 9432, 9338, 9244, 9157, 9070, 8983,
        8896, 8809, 8722, 8635, 8548, 8461, 8374, 8287, 8200, 8113, 8026, 7939, 7852, 7765, 7678, 7591, 7504, 7417,
        7330, 7243, 7156, 7062, 6968, 6874, 6780, 6686, 6592, 6498, 6404, 6310, 6216, 6122, 6028, 5934, 5840, 5746,
        5652, 5558, 5464, 5370, 5276, 5182, 5088, 4994, 4900, 4806, 4712, 4618, 4524, 4430, 4336, 4242, 4148, 4054,
        3960, 3866, 3772, 3678, 3584, 3490, 3396, 3302, 3208, 3114, 3020, 2926, 2832, 2738, 2644, 2550, 2456, 2362,
        2268, 2174, 2080, 1986, 1892, 1798, 1704, 1610, 1516, 1408],
    "st LP Res 60 %": [13454, 13360, 13266, 13172, 13078, 12984, 12890, 12796, 12702, 12608, 12514, 12420, 12326,
        12232, 12138, 12044, 11950, 11856, 11762, 11668, 11574, 11480, 11386, 11292, 11198, 11104, 11010, 10916, 10822,
        10728, 10634, 10540, 10446, 10352, 10258, 10164, 10070, 9976, 9882, 9788, 9694, 9600, 9506, 9412, 9318, 9224,
        9130, 9036, 8942, 8848, 8754, 8660, 8566, 8472, 8378, 8284, 8190, 8096, 8002, 7908, 7814, 7720, 7626, 7532,
        7438, 7344, 7250, 7156, 7062, 6968, 6874, 6780, 6686, 6592, 6498, 6404, 6310, 6216, 6122, 6028, 5934, 5840,
        5746, 5652, 5558, 5464, 5370, 5276, 5182, 5088, 4994, 4900, 4806, 4712, 4618, 4524, 4430, 4336, 4242, 4148,
        4054, 3960, 3866, 3772, 3678, 3584, 3490, 3396, 3302, 3208, 3114, 3020, 2926, 2832, 2738, 2644, 2550, 2456,
        2362, 2268, 2174, 2080, 1986, 1892, 1798, 1704, 1610, 1516, 1408],
    "st HP clean": [5762, 5728, 5694, 5660, 5626, 5592, 5558, 5524, 5490, 5456, 5422, 5388, 5354, 5320, 5286, 5252,
        5218, 5184, 5150, 5116, 5082, 5048, 5014, 4980, 4946, 4912, 4878, 4844, 4810, 4776, 4742, 4708, 4674, 4640,
        4606, 4572, 4538, 4504, 4470, 4436, 4402, 4368, 4334, 4300, 4266, 4232, 4198, 4164, 4130, 4096, 4062, 4028,
        3994, 3960, 3926, 3892, 3858, 3824, 3790, 3756, 3722, 3688, 3654, 3620, 3586, 3552, 3518, 3484, 3450, 3416,
        3382, 3348, 3314, 3280, 3246, 3212, 3178, 3144, 3110, 3076, 3042, 3008, 2974, 2940, 2906, 2872, 2838, 2804,
        2770, 2736, 2702, 2668, 2634, 2600, 2566, 2532, 2498, 2464, 2430, 2396, 2362, 2328, 2294, 2260, 2226, 2192,
        2158, 2124, 2090, 2056, 2022, 1988, 1954, 1920, 1886, 1852, 1818, 1784, 1750, 1716, 1682, 1648, 1614, 1580,
        1546, 1512, 1478, 1444, 1398],
    "st HP driven": [12820, 12729, 12638, 12547, 12456, 12365, 12280, 12195, 12110, 12025, 11940, 11855, 11770, 11685,
        11600, 11515, 11430, 11345, 11260, 11175, 11090, 11005, 10920, 10829, 10738, 10647, 10556, 10465, 10374, 10283,
        10192, 10101, 10010, 9919, 9828, 9737, 9646, 9555, 9464, 9373, 9282, 9191, 9100, 9009, 8924, 8839, 8754, 8669,
        8584, 8499, 8414, 8329, 8244, 8159, 8074, 7989, 7904, 7819, 7734, 7649, 7564, 7479, 7394, 7309, 7224, 7139,
        7054, 6969, 6878, 6787, 6696, 6605, 6514, 6423, 6332, 6241, 6150, 6059, 5968, 5877, 5786, 5695, 5604, 5513,
        5422, 5331, 5240, 5149, 5058, 4967, 4876, 4785, 4694, 4603, 4512, 4421, 4330, 4239, 4148, 4057, 3966, 3875,
        3784, 3693, 3602, 3511, 3420, 3329, 3238, 3147, 3056, 2965, 2874, 2783, 2692, 2601, 2510, 2419, 2328, 2237,
        2146, 2055, 1964, 1873, 1782, 1691, 1600, 1509, 1404],
    "st HP Res 60 %": [13066, 12975, 12884, 12793, 12702, 12611, 12520, 12429, 12338, 12247, 12156, 12065, 11974,
        11883, 11792, 11701, 11610, 11519, 11428, 11337, 11246, 11155, 11064, 10973, 10882, 10791, 10700, 10609, 10518,
        10427, 10336, 10245, 10154, 10063, 9972, 9881, 9790, 9699, 9608, 9517, 9426, 9335, 9244, 9153, 9062, 8971,
        8880, 8789, 8698, 8607, 8516, 8425, 8334, 8243, 8152, 8061, 7970, 7879, 7788, 7697, 7606, 7515, 7424, 7333,
        7242, 7151, 7060, 6969, 6878, 6787, 6696, 6605, 6514, 6423, 6332, 6241, 6150, 6059, 5968, 5877, 5786, 5695,
        5604, 5513, 5422, 5331, 5240, 5149, 5058, 4967, 4876, 4785, 4694, 4603, 4512, 4421, 4330, 4239, 4148, 4057,
        3966, 3875, 3784, 3693, 3602, 3511, 3420, 3329, 3238, 3147, 3056, 2965, 2874, 2783, 2692, 2601, 2510, 2419,
        2328, 2237, 2146, 2055, 1964, 1873, 1782, 1691, 1600, 1509, 1404],
    "mono LP clean": [3823, 3823, 3803, 3783, 3763, 3743, 3723, 3703, 3683, 3663, 3643, 3623, 3603, 3583, 3563, 3543,
        3523, 3503, 3483, 3463, 3443, 3423, 3403, 3383, 3363, 3343, 3323, 3303, 3283, 3263, 3243, 3223, 3203, 3183,
        3163, 3143, 3123, 3103, 3083, 3063, 3043, 3023, 3003, 2983, 2963, 2943, 2923, 2903, 2883, 2863, 2843, 2823,
        2803, 2783, 2763, 2743, 2723, 2703, 2683, 2663, 2643, 2623, 2603, 2583, 2563, 2543, 2523, 2503, 2483, 2463,
        2443, 2423, 2403, 2383, 2363, 2343, 2323, 2303, 2283, 2263, 2243, 2223, 2203, 2183, 2163, 2143, 2123, 2103,
        2083, 2063, 2043, 2023, 2003, 1983, 1963, 1943, 1923, 1903, 1883, 1863, 1843, 1823, 1803, 1783, 1763, 1743,
        1723, 1703, 1683, 1663, 1643, 1623, 1603, 1583, 1563, 1543, 1523, 1503, 1483, 1463, 1443, 1423, 1403, 1383,
        1363, 1343, 1323, 1303, 1274],
    "mono LP driven": [6862, 6862, 6817, 6772, 6727, 6682, 6637, 6592, 6547, 6502, 6457, 6412, 6367, 6322, 6277, 6232,
        6187, 6142, 6097, 6052, 6007, 5962, 5917, 5872, 5827, 5782, 5737, 5692, 5647, 5602, 5557, 5512, 5467, 5422,
        5377, 5332, 5287, 5242, 5197, 5152, 5107, 5062, 5017, 4972, 4933, 4894, 4855, 4816, 4777, 4738, 4699, 4660,
        4621, 4582, 4543, 4504, 4465, 4426, 4387, 4348, 4309, 4270, 4231, 4192, 4153, 4114, 4075, 4036, 3991, 3946,
        3901, 3856, 3811, 3766, 3721, 3676, 3631, 3586, 3541, 3496, 3451, 3406, 3361, 3316, 3271, 3226, 3181, 3136,
        3091, 3046, 3001, 2956, 2911, 2866, 2821, 2776, 2731, 2686, 2641, 2596, 2551, 2506, 2461, 2416, 2371, 2326,
        2281, 2236, 2191, 2146, 2101, 2056, 2011, 1966, 1921, 1876, 1831, 1786, 1741, 1696, 1651, 1606, 1561, 1516,
        1471, 1426, 1381, 1336, 1280],
    "mono LP Res 60 %": [7006, 7006, 6961, 6916, 6871, 6826, 6781, 6736, 6691, 6646, 6601, 6556, 6511, 6466, 6421,
        6376, 6331, 6286, 6241, 6196, 6151, 6106, 6061, 6016, 5971, 5926, 5881, 5836, 5791, 5746, 5701, 5656, 5611,
        5566, 5521, 5476, 5431, 5386, 5341, 5296, 5251, 5206, 5161, 5116, 5071, 5026, 4981, 4936, 4891, 4846, 4801,
        4756, 4711, 4666, 4621, 4576, 4531, 4486, 4441, 4396, 4351, 4306, 4261, 4216, 4171, 4126, 4081, 4036, 3991,
        3946, 3901, 3856, 3811, 3766, 3721, 3676, 3631, 3586, 3541, 3496, 3451, 3406, 3361, 3316, 3271, 3226, 3181,
        3136, 3091, 3046, 3001, 2956, 2911, 2866, 2821, 2776, 2731, 2686, 2641, 2596, 2551, 2506, 2461, 2416, 2371,
        2326, 2281, 2236, 2191, 2146, 2101, 2056, 2011, 1966, 1921, 1876, 1831, 1786, 1741, 1696, 1651, 1606, 1561,
        1516, 1471, 1426, 1381, 1336, 1280],
    "mono HP clean": [3311, 3311, 3295, 3279, 3263, 3247, 3231, 3215, 3199, 3183, 3167, 3151, 3135, 3119, 3103, 3087,
        3071, 3055, 3039, 3023, 3007, 2991, 2975, 2959, 2943, 2927, 2911, 2895, 2879, 2863, 2847, 2831, 2815, 2799,
        2783, 2767, 2751, 2735, 2719, 2703, 2687, 2671, 2655, 2639, 2623, 2607, 2591, 2575, 2559, 2543, 2527, 2511,
        2495, 2479, 2463, 2447, 2431, 2415, 2399, 2383, 2367, 2351, 2335, 2319, 2303, 2287, 2271, 2255, 2239, 2223,
        2207, 2191, 2175, 2159, 2143, 2127, 2111, 2095, 2079, 2063, 2047, 2031, 2015, 1999, 1983, 1967, 1951, 1935,
        1919, 1903, 1887, 1871, 1855, 1839, 1823, 1807, 1791, 1775, 1759, 1743, 1727, 1711, 1695, 1679, 1663, 1647,
        1631, 1615, 1599, 1583, 1567, 1551, 1535, 1519, 1503, 1487, 1471, 1455, 1439, 1423, 1407, 1391, 1375, 1359,
        1343, 1327, 1311, 1295, 1270],
    "mono HP driven": [6454, 6454, 6412, 6370, 6328, 6286, 6244, 6202, 6160, 6118, 6076, 6034, 5992, 5950, 5908, 5866,
        5824, 5782, 5740, 5698, 5656, 5614, 5572, 5530, 5488, 5446, 5404, 5362, 5320, 5278, 5236, 5194, 5152, 5110,
        5068, 5026, 4984, 4942, 4900, 4858, 4816, 4774, 4732, 4690, 4655, 4620, 4585, 4550, 4515, 4480, 4445, 4410,
        4375, 4340, 4305, 4270, 4235, 4200, 4165, 4130, 4095, 4060, 4025, 3990, 3955, 3920, 3885, 3850, 3808, 3766,
        3724, 3682, 3640, 3598, 3556, 3514, 3472, 3430, 3388, 3346, 3304, 3262, 3220, 3178, 3136, 3094, 3052, 3010,
        2968, 2926, 2884, 2842, 2800, 2758, 2716, 2674, 2632, 2590, 2548, 2506, 2464, 2422, 2380, 2338, 2296, 2254,
        2212, 2170, 2128, 2086, 2044, 2002, 1960, 1918, 1876, 1834, 1792, 1750, 1708, 1666, 1624, 1582, 1540, 1498,
        1456, 1414, 1372, 1330, 1276],
    "mono HP Res 60 %": [6622, 6622, 6580, 6538, 6496, 6454, 6412, 6370, 6328, 6286, 6244, 6202, 6160, 6118, 6076,
        6034, 5992, 5950, 5908, 5866, 5824, 5782, 5740, 5698, 5656, 5614, 5572, 5530, 5488, 5446, 5404, 5362, 5320,
        5278, 5236, 5194, 5152, 5110, 5068, 5026, 4984, 4942, 4900, 4858, 4816, 4774, 4732, 4690, 4648, 4606, 4564,
        4522, 4480, 4438, 4396, 4354, 4312, 4270, 4228, 4186, 4144, 4102, 4060, 4018, 3976, 3934, 3892, 3850, 3808,
        3766, 3724, 3682, 3640, 3598, 3556, 3514, 3472, 3430, 3388, 3346, 3304, 3262, 3220, 3178, 3136, 3094, 3052,
        3010, 2968, 2926, 2884, 2842, 2800, 2758, 2716, 2674, 2632, 2590, 2548, 2506, 2464, 2422, 2380, 2338, 2296,
        2254, 2212, 2170, 2128, 2086, 2044, 2002, 1960, 1918, 1876, 1834, 1792, 1750, 1708, 1666, 1624, 1582, 1540,
        1498, 1456, 1414, 1372, 1330, 1276],
}
# the kernel path's switch blocks: a ceiling each, below 2.6's count (the clean high-pass starts keep 2.6's C loop)
CEIL = {"st cross LP->HP clean": 10710, "st cross HP->LP clean": 10716, "st off->on LP clean": 6224,
    "st cross LP->HP driven": 20076, "st cross HP->LP driven": 20081, "st off->on LP driven": 12115,
    "st off->on HP driven": 11857, "st cross LP->HP Res 60 %": 20076, "st cross HP->LP Res 60 %": 20081,
    "st off->on LP Res 60 %": 12115, "st off->on HP Res 60 %": 11857, "st cross driven->clean": 16604,
    "st cross clean->driven": 16603, "st cross driven->driven, another drive": 22505,
    "st off->on LP driven, 1 +0 frames": 12066, "st off->on LP clean, 1 +0 frames": 6221,
    "st off->on LP driven, 64 +0 frames": 6697, "st off->on LP clean, 64 +0 frames": 3750,
    "st off->on LP driven, 127 +0 frames": 1385, "st off->on LP clean, 127 +0 frames": 1336,
    "mono cross LP->HP clean": 5816, "mono cross HP->LP clean": 5822, "mono off->on LP clean": 3439,
    "mono cross LP->HP driven": 10509, "mono cross HP->LP driven": 10513, "mono off->on LP driven": 6386,
    "mono off->on HP driven": 6256, "mono cross LP->HP Res 60 %": 10509, "mono cross HP->LP Res 60 %": 10513,
    "mono off->on LP Res 60 %": 6386, "mono off->on HP Res 60 %": 6256, "mono cross driven->clean": 8766,
    "mono cross clean->driven": 8765, "mono cross driven->driven, another drive": 11723,
    "mono off->on LP driven, 1 +0 frames": 6365, "mono off->on LP clean, 1 +0 frames": 3441,
    "mono off->on LP driven, 64 +0 frames": 3735, "mono off->on LP clean, 64 +0 frames": 2260,
    "mono off->on LP driven, 127 +0 frames": 1139, "mono off->on LP clean, 127 +0 frames": 1113}   # this tree's count + 16, below 2.6's
print("     [switch, after] (2.6): " + "; ".join(f"{k} {got[k]} ({BASE.get(k)})" for k in got))
missing = sorted(set(got) ^ set(BASE)) + sorted(set(sweep) ^ set(BASE_SWEEP))
check("every cost case has 2.6's count", not missing, missing)
over = {k: (got[k], BASE[k]) for k in got if k in BASE and (got[k][0] > BASE[k][0] or got[k][1] > BASE[k][1])}
check(f"no switch block (crossings, starts from off, on -> off, {len(got)} cases) nor the block after it costs more "
      "instructions than 2.6's", not over, over)
over = {k: [(z, v, BASE_SWEEP[k][z]) for z, v in enumerate(r) if v > BASE_SWEEP[k][z]] for k, r in sweep.items()
        if k in BASE_SWEEP}
over = {k: v[:4] for k, v in over.items() if v}
gain = {k: min(b - v for v, b in zip(r, BASE_SWEEP[k])) for k, r in sweep.items() if k in BASE_SWEEP}
check(f"no start from off over a +0 lead-in costs more than 2.6's: every z of 0..128, {len(sweep)} variants "
      f"({sum(len(r) for r in sweep.values()):,} blocks; the least saved in each: {gain})", not over and len(sweep) == 12,
      over)
over = {k: (got[k][0], CEIL[k], BASE[k][0]) for k in CEIL if got[k][0] > CEIL[k]}
check(f"every switch block the kernel path takes ({len(CEIL)} cases, crossings and starts over 0 / 1 / 64 / 127 +0 "
      "frames) costs at most its ceiling, each below 2.6's count",
      len(CEIL) == 40 and not over and all(CEIL[k] < BASE[k][0] for k in CEIL), over)
# ------------------------------------------------------------------------------------------------ 3. stack
csm = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
img = open("out/bank2.bin", "rb").read()


def code(nm):
    if nm not in fsz:
        return []
    a, sz = fsz[nm]
    if a < 0x10000:                                      # ITCM: its bytes sit in bank 2 at the load address
        a = a - sym["__itcm_vma"] + sym["__itcm_lma"]
    return list(csm.disasm(img[a - 0x08100000:a - 0x08100000 + sz], fsz[nm][0]))


def frame(ins):
    """bytes the prologue takes: push / stmdb sp! / vpush, then sub sp, #k"""
    f = 0
    for i in ins[:8]:
        if i.mnemonic in ("push", "push.w") or (i.mnemonic.startswith("stmdb") and i.op_str.startswith("sp!")):
            f += 4 * len(i.op_str.split("{")[1].split(","))
        elif i.mnemonic.startswith("vpush"):
            r = i.op_str.strip("{}").split(",")
            f += sum(8 if x.strip().startswith("d") else 4 for x in r) if "-" not in i.op_str else 0
            if "-" in i.op_str:
                lo, hi = i.op_str.strip("{}").split("-")
                f += (int(hi.strip()[1:]) - int(lo.strip()[1:]) + 1) * (8 if lo.strip()[0] == "d" else 4)
        elif i.mnemonic.startswith("sub") and i.op_str.startswith("sp, #"):
            f += int(i.op_str.split("#")[1], 0)
    return f


fx, fxs, fxo, ffp = frame(code("run_x")), frame(code("run_xs")), frame(code("run_xo")), code("fade_pass")
last = max([k for k, i in enumerate(ffp) if (i.mnemonic, i.op_str) == ("bx", "lr")] or [-1])
ffp = ffp[:last + 1]                                     # its code, without the literal word after it
leaf = bool(ffp) and not [i for i in ffp if i.mnemonic.startswith(("push", "vpush", "stm")) or
                          i.mnemonic in ("bl", "blx", "b.w", "bx") and i.op_str != "lr" or "sp" in i.op_str]
xs = code("run_xs")
inside = range(fsz["run_xs"][0], sum(fsz["run_xs"])) if "run_xs" in fsz else ()
calls = [(i.mnemonic, int(i.op_str[1:], 16)) for i in xs if i.mnemonic.startswith("b") and i.op_str.startswith("#")
         and int(i.op_str[1:], 16) not in inside]       # every branch that leaves it, conditional ones too
# one plain jump to run_x: b.w, or its 2-byte form b when the two sit close enough (src/b2/itcm.list off: one section)
tail = "run_x" in fsz and calls in ([("b.w", fsz["run_x"][0])], [("b", fsz["run_x"][0])])
check(f"run_x's frame {fx} B and run_xs's {fxs} B are no bigger than run_xo's {fxo} B; fade_pass is a leaf without "
      "stack (no push, no sub sp, no call); run_xs reaches run_x by a tail call (a plain jump, its own frame already popped) "
      "and calls nothing else", 0 < fx <= fxo == 128 and 0 < fxs <= fxo and leaf and tail, (fx, fxs, fxo, leaf, calls))
# measured: the deepest SP under each, from its entry (kernels included), over every kind of switch block
deep = {"run_x": 0, "run_xs": 0, "run_xo": 0}
cur = [None, 0]
ranges = [fsz[k] for k in fsz]


def on_entry(u, a, sz, nm):
    cur[0], cur[1] = nm, u.reg_read(UC_ARM_REG_SP)


def on_code(u, a, sz, _):
    if cur[0]:
        d = cur[1] - u.reg_read(UC_ARM_REG_SP)
        if d > deep[cur[0]]:
            deep[cur[0]] = d


fb = [int(l.split()[0], 16) & ~1 for l in subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True,
                                                          check=True).stdout.splitlines() if l.endswith(" filt_block")]
fbsz = [int(l.split()[1], 16) for l in subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True,
                                                      check=True).stdout.splitlines() if l.endswith(" filt_block")]
hs = [uc.hook_add(UC_HOOK_CODE, on_entry, nm, begin=fsz[nm][0], end=fsz[nm][0]) for nm in ("run_x", "run_xs", "run_xo")
      if nm in fsz]
hs.append(uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: cur.__setitem__(0, None), begin=fb[0], end=fb[0] + fbsz[0] - 1))
hs += [uc.hook_add(UC_HOOK_CODE, on_code, None, begin=lo, end=lo + sz - 1) for lo, sz in ranges]
for lay in ("st", "mono"):
    for dr in (0.3, 0.6, 1.0):
        seq([(-0.5, dr)] * 2 + [(0.5, dr)] * 2, lay)
        seq([(0.0, dr)] * 2 + [(0.5, dr)] * 2, lay, lead=5)
        seq([(0.0, dr)] * 2 + [(-0.5, dr)] * 2, lay)
        seq([(-0.5, 1.0)] * 2 + [(0.5, dr)] * 2, lay)
for h in hs:
    uc.hook_del(h)
check(f"measured: the deepest point under run_x ({deep['run_x']} B, its kernel and fade included) and under run_xs "
      f"({deep['run_xs']} B, 2.6's C loop) is no deeper than under run_xo ({deep['run_xo']} B: 2.6's deepest path under "
      "filt_block, unchanged at 208 B)", 0 < deep["run_x"] <= deep["run_xo"] == 208 and 0 < deep["run_xs"] <= 208, deep)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
