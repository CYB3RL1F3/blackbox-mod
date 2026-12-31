"""2.5: the delay and the reverb cost less CPU and RAM, and sound the same (patched image under Unicorn).

 A THE DELAY RESTS AFTER 60 s OF NOTHING SENT. Stock already has the reverb's rule for the delay: FUN_080548c8 returns
   at once (@0x080549a4) when its 60 s countdown (obj+0xd0, FUN_0804f0d4 / FUN_0804f120: reloaded to 2,880,000
   samples on every block that brings something, counted down by the block otherwise) has run out AND obj+0x80 is set.
   obj+0x80 is the third line's (obj+0x68) "settled" mark (+0x18 of a line, FUN_0806ab70 @0x0806ac54): set once the
   line's read head has reached its delay, cleared whenever the delay time is set (FUN_0806acb0). After a boot, a
   project load or a time change the read head glides there (x0.5 .. x2 speed), up to ~8 s, so the mark was 0 when the
   profile looked (20 blocks after the load); it is 1 long before any 60 s are up. What still ran in the rest was
   CYBERBOX's own Level + Low Cut on the delay's bus (munchi_process -> fxout_run, ~2,300 instructions a block): the
   bus is still marked empty then, fw_ptrs fills it with +0.0, and with the filter at rest (+0.0) the result is +0.0,
   so fxout_run now keeps its level / filter bookkeeping and skips the rest. Checked: the rest begins exactly when the
   countdown runs out (60 s: 22,500 blocks of 128), a send restarts the delay in the same block, and the output is
   the same sample for sample with the skip as without it (sends, rests, restarts, Level and Low Cut changed while
   resting; the emulator runs with flush-to-zero on, as the unit does from stock's reset @0x080403e4, so a Low Cut
   tail ends in +0.0 as it does there).
 B THE REVERB'S PRE-DELAY LINE AT THE SIZE IT CAN USE (patches/fx2.py): stock builds a stereo 2 x 65,536-float
   buffer (512 KB of SDRAM) and uses one channel; its delay is 256 + 12,000 x the Predelay sum and the sum is clamped
   to 0..1, so it never passes 12,256; a block is at most 128. One channel of N = 12,416 floats now. Checked: stock's
   constants, the clamp (a modulation of +5.0 / -5.0 gives 12,256 / 256), the scratch bus's capacity, and the line
   against stock's own line (the image with stock's bytes put back) call for call over many wraps, then the whole
   audio block with the reverb running, the Predelay swept by a modulation past both ends: the same bytes out.
 C THE DELAY'S LINES are what the longest delay uses: 192,000 samples (4 s at 1.0, @0x080547d8, and the synced times'
   clamp) + 256 for the x2 read glide; line 3 holds twice the time, clamped to the same 192,000; Munchi / Relapse /
   Confetti use all three. Nothing to take back: checked here from stock's constants."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import struct

import numpy as np
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_SP

import fwrig

FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        FAILS.append(name)


BASE = 0x08040000
STOCK = open(fwrig.STOCK, "rb").read()
IMG = open(fwrig.IMAGE, "rb").read()
f32 = lambda b, a: struct.unpack_from("<f", b, a - BASE)[0]
u32 = lambda b, a: struct.unpack_from("<I", b, a - BASE)[0]
N = 0x3080
PD_CTOR, PD_PROC, PD_STOCK_PROC = 0x0806A464, 0x0806A492, 0x0806A488
SITES = ((0x0806A464, 0x0806A510), (0x080630EE, 0x080630F2), (0x08063154, 0x08063158))

# ------------------------------------------------------------------------------------------------- C: stock's limits
check("stock: the Predelay sum's samples are 256 + 12,000 x the sum (@0x080630d6 / @0x080630da)",
      (f32(STOCK, 0x08063324), f32(STOCK, 0x08063328)) == (12000.0, 256.0),
      (f32(STOCK, 0x08063324), f32(STOCK, 0x08063328)))
check("stock: a modulation sum is clamped to [+0x28, +0x2c] = [0.0, 1.0] (FUN_0806faa0 sets them, FUN_0806fb30 "
      "clamps)", STOCK[0x0806FAA4 - BASE:0x0806FAA8 - BASE] == bytes.fromhex("4ff07e51")
      and STOCK[0x0806FABA - BASE:0x0806FABE - BASE] == bytes.fromhex("8262c162"))
check("stock: the delay's time is at most 192,000 samples (x 192,000.0 @0x080547d8, above 191,999 (@0x080547dc) it is "
      "192,000 (@0x080547e0) and the synced @0x080548c0 / @0x080548c4); line 1 / 3 hold 192,256 and a line keeps 256 for its "
      "x2 read glide (FUN_0806acb0), so none can shrink",
      f32(STOCK, 0x080547D8) == 192000.0 and [u32(STOCK, a) for a in (0x080547DC, 0x080547E0, 0x080548C0,
                                                                       0x080548C4)] == [191999, 192000] * 2
      and STOCK[0x0806ACB4 - BASE:0x0806ACB8 - BASE] == bytes.fromhex("a3f58073"))
check(f"B: N = {N:,} >= the longest pre-delay 12,256 + a block of 128 ({12256 + 128:,})", N >= 12256 + 128)

# --------------------------------------------------------------------------------------------- B: the bytes in place
pd = IMG[PD_CTOR - BASE:0x0806A510 - BASE]
check("B: the constructor takes ONE channel of N floats (0xc200 B from FUN_080443a8) and no second",
      bytes.fromhex("4cf20020") in pd[:0x30] and bytes.fromhex("43f28000") in pd[:0x30]
      and IMG[0x0806346C - BASE - 4:0x0806346C - BASE] == STOCK[0x08063468 - BASE:0x0806346C - BASE])
check("B: the setter's call is its store in line (str r1, [r0, #0x14]) and the process call goes to the new one",
      IMG[0x080630EE - BASE:0x080630F2 - BASE] == bytes.fromhex("416100bf")
      and IMG[0x08063154 - BASE:0x08063158 - BASE] == bytes.fromhex("07f09df9"))
REVERT = bytearray(IMG)
for lo, hi in SITES:
    REVERT[lo - BASE:hi - BASE] = STOCK[lo - BASE:hi - BASE]
REV_PATH = os.path.join("out", "fxdr_stock_predelay.bin")
open(REV_PATH, "wb").write(REVERT)

coef = open("src/fx/fxout_coef.inc").read()
dly = [[float(x.rstrip("f")) for x in row.split(",")] for row in
       __import__("re").findall(r"\{([-0-9.e, f]+)\}", coef.split("48 kHz")[1].split("29.8")[0])]
check(f"A: the delay's Low Cut keeps +0.0 at +0.0 (b0, b2, a2 >= 0 in all {len(dly)} filters: b2 x 0 - a2 x 0 = +0.0)",
      len(dly) == 8 and all(c[0] >= 0 and c[2] >= 0 and c[4] >= 0 for c in dly), dly)


class Boot:
    def __init__(self, image):
        self.rv = None
        orig = fwrig.Boot.boot

        def boot(b):
            b.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: setattr(self, "rv", u.reg_read(UC_ARM_REG_R4)),
                          begin=0x08063468, end=0x08063468)
            return orig(b)
        fwrig.Boot.boot = boot
        try:
            self.s = fwrig.Sim(image, True, {})
        finally:
            fwrig.Boot.boot = orig
        assert self.s.ok, self.s.b.crashes


def r32(s, a):
    return s.e.r32(a) & 0xFFFFFFFF


# --------------------------------------------------------------- B: the line itself, call for call against stock's
IO, DATA = fwrig.SCRATCH + 0xA00, fwrig.SCRATCH + 0xA40


def line_run(image, proc, calls):
    b = Boot(image)
    s, line = b.s, b.rv + 0x78
    got = hashlib.sha256()
    for n, d, x in calls:
        s.uc.mem_write(line + 0x14, struct.pack("<i", d))
        s.uc.mem_write(DATA, x.tobytes())
        s.uc.mem_write(IO, struct.pack("<IIIIBBBB", 128, n, DATA, DATA + 0x200, 0, 1, 0, 0))
        ok, _ = s.call(proc, line, IO, on="audio")
        assert ok
        got.update(bytes(s.uc.mem_read(DATA, 4 * n)))
    return got.hexdigest(), r32(s, line), r32(s, line + 0xC), b.s.b.free()


rng = np.random.default_rng(25)
calls = []
for k in range(1600):
    n = int(rng.choice([128, 128, 80, 79, int(rng.integers(1, 129))]))
    d = int(rng.choice([12256, 256, 0, int(rng.integers(256, 12257)), int(rng.integers(256, 12257))]))
    calls.append((n, d, rng.standard_normal(n).astype("<f4")))
new = line_run(fwrig.IMAGE, PD_PROC, calls)
old = line_run(REV_PATH, PD_STOCK_PROC, calls)
total = sum(c[0] for c in calls)
check(f"B: the line of N gives stock's 65,536 line's samples, call for call ({len(calls):,} calls, {total:,} samples "
      f"= {total / N:.1f} wraps, delays 0 / 256..12,256, blocks 1..128)", new[0] == old[0], (new[0][:12], old[0][:12]))
check(f"B: one channel of {new[1]:,} floats (stock {old[1]:,} + a second channel {old[2] != 0})",
      new[1] == N and new[2] == 0 and old[1] == 0x10000 and old[2] != 0, (new[1:3], old[1:3]))
check(f"B: free SDRAM after boot {new[3]:,} B, stock line {old[3]:,} B: {new[3] - old[3]:+,} B "
      f"(2 x 262,144 - 49,664 = 474,624)", new[3] - old[3] == 2 * 0x40000 - 4 * N, new[3] - old[3])
over = [(128, 12416 - 128 + 1 + k % 50, rng.standard_normal(128).astype("<f4")) for k in range(300)]
check("B: and the size is no larger than it must be: a delay past N - 128 (which stock never sets) would not match",
      line_run(fwrig.IMAGE, PD_PROC, over)[0] != line_run(REV_PATH, PD_STOCK_PROC, over)[0])


# ------------------------------------------------- B: the reverb running, its Predelay modulated past both ends
def reverb_run(image, proc, blocks):
    b = Boot(image)
    s, uc, rv = b.s, b.s.uc, b.rv
    s.settle(2)
    src = fwrig.SCRATCH + 0x900                       # a fake modulation source: its value at +4
    sumo = rv + 0x128                                 # the Predelay sum (FUN_0806fb30's object)
    ds, outs = [], hashlib.sha256()
    noise = np.random.default_rng(3)

    def at_line(u, a, sz, _):                         # the line's input this block: the same noise in both runs
        io = u.reg_read(UC_ARM_REG_R1)
        n = r32(s, io + 4) or r32(s, io)
        p = r32(s, io + 8)
        u.mem_write(io + 0x10, b"\0")
        u.mem_write(p, noise.standard_normal(n).astype("<f4").tobytes())
        ds.append(struct.unpack("<i", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0) + 0x14, 4)))[0])
    uc.hook_add(UC_HOOK_CODE, at_line, begin=proc, end=proc)
    for k, v in enumerate(blocks):
        t = rv + 0x94                                 # the 60 s countdown running, the reverb on
        uc.mem_write(t + 1, b"\1\0")
        uc.mem_write(t + 0x14, b"\1\1")
        uc.mem_write(t + 0x18, struct.pack("<I", 2_000_000))
        uc.mem_write(src + 4, struct.pack("<f", v))
        uc.mem_write(sumo, struct.pack("<If", src, 1.0))
        uc.mem_write(sumo + 0x20, b"\0")
        uc.mem_write(sumo + 0x24, struct.pack("<I", 1))
        assert s.audio_block(), s.b.crashes
        outs.update(s.out())
    return outs.hexdigest(), ds


sweep = [5.0, 5.0, -5.0, 1.0, 0.0] + [1.3 * np.sin(k / 9.0) for k in range(240)]
rn = reverb_run(fwrig.IMAGE, PD_PROC, sweep)
ro = reverb_run(REV_PATH, PD_STOCK_PROC, sweep)
check(f"B: modulated past both ends the pre-delay stays 256..12,256 (+5.0 -> {rn[1][0]}, -5.0 -> {rn[1][2]}; "
      f"{len(rn[1])} blocks, max {max(rn[1])})", rn[1][0] == 12256 and rn[1][2] == 256 and max(rn[1]) == 12256
      and min(rn[1]) == 256 and len(rn[1]) == len(sweep), rn[1][:5])
check(f"B: the whole audio block with the reverb running is stock's line's, block for block ({len(sweep)} blocks)",
      rn == ro, (rn[0][:12], ro[0][:12]))


# ------------------------------------------------------------------------------------------------ A: the delay rests
SEQ = (["rest"] * 4 + ["set"] + ["rest"] * 4 + ["send"] * 6 + ["quiet"] * 10 + ["ff"] + ["quiet"] * 6 + ["rest"] * 4
       + ["send"] * 3 + ["quiet"] * 3 + ["ff"] + ["quiet"] * 3 + ["tail"] * 140)


def delay_run(skip):
    """The delay from the boot: its line settles, it rests, Level / Low Cut turned, sends, the countdown, rests,
    a send again. skip False: fxout_run is never told "quiet" (the image as it was). -> per block (label, slot
    instructions, the stock body ran, countdown after), output digests, blocks to settle"""
    from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
    b = Boot(fwrig.IMAGE)
    s, uc, e = b.s, b.s.uc, b.s.e
    D, C, info, act = {}, {"n": 0, "body": 0, "on": False}, {}, []
    noise = np.random.default_rng(11)
    send = {"on": False}

    def at_process(u, a, sz, _):
        o = D.setdefault("o", u.reg_read(UC_ARM_REG_R0))
        if send["on"]:                                # a send: the delay's input bus brings 128 frames this block
            bus = u.reg_read(UC_ARM_REG_R1) + 0x150E4 + 20 * (e.r32(o + 0x1E) & 0xFFFF)
            uc.mem_write(r32(s, bus + 8), (0.3 * noise.standard_normal(128)).astype("<f4").tobytes())
            uc.mem_write(r32(s, bus + 0xC), (0.3 * noise.standard_normal(128)).astype("<f4").tobytes())
            uc.mem_write(bus + 4, struct.pack("<I", 128))
            uc.mem_write(bus + 0x10, b"\0\1")
    uc.hook_add(UC_HOOK_CODE, at_process, begin=0x080548C8, end=0x080548C8)
    fx = e.sym["fxout_run"] & ~1
    if not skip:
        uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: u.reg_write(UC_ARM_REG_R0, u.reg_read(UC_ARM_REG_R0) & 1),
                    begin=fx, end=fx)

    def onb(u, a, sz, _):
        if not C["on"]:
            return
        sp = u.reg_read(UC_ARM_REG_SP)
        while act and a == act[-1][0] and sp >= act[-1][1]:
            act.pop()
        if a == 0x08054F34:
            act.append((u.reg_read(UC_ARM_REG_LR) & ~1, sp))
        if act:
            k = info.get((a, sz))
            if k is None:
                k = info[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
            C["n"] += k
        if a == 0x08054B20:                           # the stock delay's body ran this block
            C["body"] += 1
    s.settle(2)
    o = D["o"]
    for k in range(2500):                             # the third line's read head reaches its delay (stock glide)
        assert s.audio_block(), s.b.crashes
        if e.r32(o + 0x80) & 0xFF:
            break
    settled = k
    uc.hook_add(UC_HOOK_BLOCK, onb)
    uc.ctl_flush_tb()
    log, outs = [], []
    store = 0x24020088 + 0x2FC0                       # the delay's settings (row 0)
    for lab in SEQ:
        if lab == "set":                              # Level and Low Cut turned while it rests
            s.setting(store, 0x149, -6000)
            s.setting(store, 0x14A, 3)
            continue
        if lab == "ff":                               # fast forward: 3 blocks of the 60 s left
            uc.mem_write(o + 0xD0 + 0x18, struct.pack("<I", 3 * 128))
            continue
        send["on"] = lab == "send"
        C.update(n=0, body=0, on=True)
        act.clear()
        uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)   # FZ + DN, as stock's reset sets
        assert s.audio_block(), s.b.crashes                                         # them (@0x080403e4) on the unit
        C["on"] = False
        outs.append(hashlib.sha256(s.out()).hexdigest())
        log.append((lab, C["n"], C["body"], r32(s, o + 0xD0 + 0x18)))
    return dict(settled=settled, log=log, outs=outs, reload=r32(s, o + 0xD0 + 0xC))


A1 = delay_run(True)
A0 = delay_run(False)
L1, L0 = A1["log"], A0["log"]
print("   blocks (label, slot instructions, stock body ran, countdown after): skip", L1[:40], "\n   no skip", L0[:40])
check(f"A: the third line's mark (obj+0x80) is set once its read head has glided to the delay ({A1['settled']} blocks "
      f"after the boot); the countdown reloads to {A1['reload']:,} samples (60 s at 48 kHz)",
      A1["settled"] < 2400 and A1["reload"] == 2_880_000)
check("A: resting (countdown out, mark set) the stock delay's body does not run",
      all(x[2] == 0 and x[3] == 0 for x in L1 if x[0] == "rest"))
sends = [i for i, x in enumerate(L1) if x[0] == "send"]
check("A: a send runs it in that very block; the first block after a send reloads the countdown (2,880,000 - 128)",
      all(L1[i][2] == 1 for i in sends) and L1[sends[5] + 1][3] == 2_880_000 - 128, [L1[i] for i in sends])
q = [x for x in L1 if x[0] == "quiet"]
check("A: while the countdown runs (nothing sent) it keeps running, and it rests the block the countdown reaches 0",
      all((x[2] == 1) == (x[3] > 0) for x in q) and any(x[3] == 0 for x in q) and any(x[3] > 0 for x in q), q)
rest1 = [x[1] for x in L1[:8]]
rest0 = [x[1] for x in L0[:8]]
c1, c0 = sum(rest1[:4]) // 4, sum(rest0[:4]) // 4
d1, d0 = sum(rest1[4:]) // 4, sum(rest0[4:]) // 4
check(f"A: a resting delay's slot costs {c1:,} instructions a block, {c0:,} without the skip ({c1 - c0:+,}); with "
      f"Level -6 dB and Low Cut 100 Hz {d1:,}, {d0:,} without ({d1 - d0:+,})",
      c0 - c1 > 1500 and d0 - d1 > 4000 and max(rest1) < 2500, (rest1, rest0))
tail1 = [x[1] for x in L1 if x[0] == "tail"]
tail0 = [x[1] for x in L0 if x[0] == "tail"]
check(f"A: after a send's tail the skip comes back once the Low Cut's state is at rest (+0.0): the last 10 resting "
      f"blocks {sum(tail1[-10:]) // 10:,} instructions, {sum(tail0[-10:]) // 10:,} without the skip",
      max(tail1[-10:]) < 2500 and min(tail0[-10:]) > 6000 and all(x[2] == 0 for x in L1 if x[0] == "tail"),
      (tail1[::10], tail0[::10]))
check(f"A: the same output, block for block ({len(A1['outs'])} blocks: rests, Level / Low Cut turned while resting, "
      f"sends, the countdown, a restart)", A1["outs"] == A0["outs"],
      [i for i, (a, b) in enumerate(zip(A1["outs"], A0["outs"])) if a != b])
check("A: and the sends did reach the output (the run is not all silence)", len(set(A1["outs"])) > 3)

# A: the skip looks at BOTH channels' Low Cut state: +0.0 in on one side while the other still rings (or holds a -0.0)
# is not at rest. fxout_run called directly (quiet delay, which = 2) against the same call without the skip (which = 0)
# from the same state, +0.0 in, Low Cut 100 Hz: the same output and the same state after
FXS = 0x38800A60                                      # src/fx/fxout.c S: magic, page.., g[2], cut[2], z[2][4] at + 0x18
bz = Boot(fwrig.IMAGE)
sz_, uz = bz.s, bz.s.uc
dstore = 0x24020088 + 0x2FC0
sz_.setting(dstore, 0x14A, 3)
L_, R_ = fwrig.SCRATCH + 0xC00, fwrig.SCRATCH + 0xE00


def fx_call(which, zs):
    uz.mem_write(FXS + 0x18, struct.pack("<4f", *zs))
    uz.mem_write(L_, bytes(512)); uz.mem_write(R_, bytes(512))
    uz.mem_write(sz_.audio_sp - 0x40, struct.pack("<I", 128))
    uz.reg_write(UC_ARM_REG_FPSCR, uz.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
    ok, _ = sz_.call(sz_.e.sym["fxout_run"], which, dstore, L_, R_, on="audio")
    assert ok
    return bytes(uz.mem_read(L_, 512)) + bytes(uz.mem_read(R_, 512)), bytes(uz.mem_read(FXS + 0x18, 16))


fx_call(0, (0.0, 0.0, 0.0, 0.0))                     # the magic, the Low Cut entry and the level kept
uz.mem_write(FXS + 8, struct.pack("<2f", 1.0, 1.0))
zcases = [(0.0, 0.0, 1e-3, -2e-4), (1e-3, -2e-4, 0.0, 0.0), (0.0, 0.0, 0.0, -0.0), (0.0, -0.0, 0.0, 0.0)]
zres = []
for zs in zcases:
    gs = bytes(uz.mem_read(FXS + 8, 16))
    a = fx_call(2, zs)
    uz.mem_write(FXS + 8, gs)
    b = fx_call(0, zs)
    uz.mem_write(FXS + 8, gs)
    zres.append(a == b)
ring = fx_call(0, zcases[0])[0]
check(f"A: one channel's Low Cut still ringing (or a -0.0) while the other's is +0.0: no skip, the output and the state "
      f"those of the call without it {zres}", all(zres) and any(ring[512:]) and not any(ring[:512]), zres)
sys.exit(1 if FAILS else 0)
