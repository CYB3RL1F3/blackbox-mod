"""Granular pads, CPU only (CYBERBOX 2.5: src/gran_thunk.S, src/gran_b2.c), on the patched image.
 1 gran_rs: the granular voice's two resampler calls (FUN_080603ec @0x08057f78 left, @0x08057f92 right) in one pass.
 (FUN_0805f614's +0.0 fill, every pad type and the mixer, is patches/cpu.py BUS's in 2.5, in stock's own bytes:
 test_busfast.py holds it against stock's.)
It changes no sample. It is held against stock's own code on random input in the same emulator (stock's call
bytes written back, or bank 2 made to read as absent), then granular projects are rendered and every block's output
is pinned to the base image's (CYBERBOX 2.4 + the peak fixes), and their cost must be under what the base spends."""
import hashlib
import os
import random
import re
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9,
                               UC_ARM_REG_R10, UC_ARM_REG_R11, UC_ARM_REG_R12, UC_ARM_REG_SP, UC_ARM_REG_S0)

fails = 0
T0 = time.time()


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


# The base image's outputs for the two granular projects below (sha256 of the blocks' outputs, first 16 hex digits)
BASE_G = {"g2x4": "57b6b34554502799", "g3": "98f3aca61eee5248"}
# ... and its audio-task instructions in them (block 0, and all blocks), for the ceilings
BASE_I = {"g2x4": (470_332, 9_313_097), "g3": (359_464, 8_433_213)}

s = fwrig.Sim(fwrig.IMAGE, True, {f"g{k}.wav": fwrig.wav16(48000 * 20, seed=k + 3) for k in range(3)})
assert s.ok
e, uc = s.e, s.uc
sym = e.sym
STOCK_RS = bytes.fromhex("08f038fa")          # bl 0x080603ec @0x08057f78
STOCK_FILL = bytes.fromhex("9fed010a")        # vldr s0, [pc, #4] @0x0805f614
img = open(fwrig.IMAGE, "rb").read()
at = lambda a, n: img[a - 0x08040000:a - 0x08040000 + n]
HAVE = all(k in sym for k in ("gran_rs", "gran_rs_b2"))
check("the patched image: 0x08057f78 calls gran_rs, in the cave, its bank 2 half in bank 2",
      at(0x08057F78, 4) != STOCK_RS
      and HAVE and 0x080F1E78 <= sym["gran_rs"] < 0x08100000 and 0x08100000 <= sym["gran_rs_b2"] < 0x081C0000)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)


def decode(a):
    i = next(md.disasm(at(a, 4), a))
    return i.mnemonic, i.op_str
check("... a bl; the fill stub's first word (0x0805f614) and its 0.0 (0x0805f61c) stock's, its tail BUS's b.w",
      HAVE and decode(0x08057F78) == ("bl", f"#{sym['gran_rs'] & ~1:#x}") and at(0x0805F614, 4) == STOCK_FILL
      and at(0x0805F61C, 4) == bytes(4), (decode(0x08057F78), decode(0x0805F614), decode(0x0805F618)))
for _ in range(8):
    assert s.step(gui=True), s.b.crashes
if not HAVE:
    print("  (no gran_rs in this build: the kernel checks are skipped)")
    fails += 3

if HAVE:
    # ---- the kernels against stock's, in this emulator
    MEM = 0x71000000
    while any(lo < MEM + 0x40000 and MEM <= hi for lo, hi, _p in uc.mem_regions()):
        MEM += 0x01000000                      # not memory on the unit: the kernels' own buffers
    uc.mem_map(MEM, 0x40000)
    FRAME = (s.audio_sp - 0x600) & ~7
    MAGIC_AT = 0x2405FFD0                          # cpu.c M->magic: anything else and b2_live() says no
    INFO = {}
    CNT = [0]


    def onb(u, a, sz, _):
        k = INFO.get((a, sz))
        if k is None:
            k = INFO[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
        CNT[0] += k


    hb = uc.hook_add(UC_HOOK_BLOCK, onb)
    uc.ctl_flush_tb()                          # blocks translated before the hook would not report to it


    def flash(a, b):
        uc.mem_write(a, b)
        uc.ctl_remove_cache(a, a + len(b))


    def mode(m):
        """'new': the patched image with bank 2; 'off': the same without bank 2 (the gate's stock path); 'stock': stock's
        call bytes written back."""
        flash(0x08057F78, STOCK_RS if m == "stock" else at(0x08057F78, 4))
        flash(0x0805F614, STOCK_FILL if m == "stock" else at(0x0805F614, 4))
        if m == "off":
            mode.magic = e.r32(MAGIC_AT)
            e.w32(MAGIC_AT, 0)
        elif hasattr(mode, "magic"):
            e.w32(MAGIC_AT, mode.magic)
            del mode.magic


    CALLEE = (UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_R10,
              UC_ARM_REG_R11, UC_ARM_REG_SP)


    def f32(v):
        return struct.pack("<f", v)


    def resample(case, m):
        """FUN_08057db8 from 0x08057f5a (after its output buffers are fetched) to 0x08057f96 (after the second call):
        the frame, both outputs, both indexes and phases, the callee-saved registers."""
        n, lim, rate, ph, srcl, srcr = case
        mode(m)
        SL, SR, DL, DR, V = MEM, MEM + 0x8000, MEM + 0x10000, MEM + 0x14000, MEM + 0x18000
        uc.mem_write(SL, srcl)
        uc.mem_write(SR, srcr)
        uc.mem_write(DL, b"\xA5" * 0x4000)
        uc.mem_write(DR, b"\x5A" * 0x4000)
        uc.mem_write(V, bytes(range(256)) * 1)
        uc.mem_write(V + 0x20, f32(ph) if not isinstance(ph, bytes) else ph)
        uc.mem_write(V + 0x24, f32(rate))
        fr = bytes(random.Random(n).randrange(256) for _ in range(0x60))
        fr = bytearray(fr)
        struct.pack_into("<IIIII", fr, 0x14, n, 0x11111111, 0x22222222, 0x33333333, 0x44444444)
        struct.pack_into("<IIII", fr, 0x24, SL, SR, DL, DR)
        uc.mem_write(FRAME, bytes(fr))
        regs = dict(zip(CALLEE, (V, 0x55, lim, 0, 0x88, 0x99, 0xAA, 0xBB)))
        for r, v in regs.items():
            uc.reg_write(r, v)
        CNT[0] = 0
        ok = s.b.run(0x08057F5A, 0x08057F96, FRAME, 100_000, "gran")
        return ok, CNT[0], (bytes(uc.mem_read(FRAME, 0x60)), bytes(uc.mem_read(DL, 0x4000)), bytes(uc.mem_read(DR, 0x4000)),
                            bytes(uc.mem_read(V, 0x100)), [uc.reg_read(r) for r in CALLEE])


    R = random.Random(2025)


    def rnd_src(k, words):
        if k % 7 == 6:   # raw bit patterns: NaNs, infinities, denormals
            return bytes(R.randrange(256) for _ in range(4 * words))
        return struct.pack(f"<{words}f", *(R.gauss(0, 0.5) for _ in range(words)))


    cases = []
    for k in range(160):
        st = R.uniform(-24, 24) if k % 5 else R.choice((-24, -12, -7, 0.01, 7, 12, 19, 24))
        rate = 2 ** (st / 12)
        n = R.choice((0, 1, 2, 3, 7, 64, 127, 128, 200, 256)) if k % 3 == 0 else R.randrange(1, 257)
        need = int(n * rate) + 8
        lim = R.choice((need, max(0, need // 2), R.randrange(0, need + 1), 3, 4, 5))   # cut short: the fetch fell short
        ph = R.random() if k % 11 else R.choice((0.0, 0.99999994, struct.pack("<I", 0x7FC00000), 1.5))
        words = 0x1F00
        cases.append((n, lim, rate, ph, rnd_src(k, words), rnd_src(k + 1, words)))
    bad, cost = [], [0, 0, 0]
    for i, c in enumerate(cases):
        a, b, d = resample(c, "stock"), resample(c, "new"), resample(c, "off")
        if not (a[0] and b[0] and d[0] and a[2] == b[2] == d[2]):
            bad.append((i, c[:4], a[0], b[0], d[0]))
        cost[0] += a[1]; cost[1] += b[1]; cost[2] += d[1]
    mode("new")
    check(f"1: the two resampler calls, {len(cases)} random cases (-24..+24 semitones, n 0..256, limits cut short, NaN / "
          "denormal input): both outputs, both indexes and phases, the frame and callee-saved registers bit for bit "
          "stock's, with bank 2 and without it", not bad, bad[:4])
    print(f"  (instructions over them: stock {cost[0]:,}, with bank 2 {cost[1]:,} ({100 * cost[1] / cost[0]:.0f}%), "
          f"without {cost[2]:,})")
    check("... with bank 2 at most 85% of stock's instructions; without it at most 1% more (the gate)",
          cost[1] <= 0.85 * cost[0] and cost[2] <= 1.01 * cost[0], cost)


    uc.hook_del(hb)
    check("the kernels left the machine running: one more step", s.step(gui=True), s.b.crashes)

# ---- granular projects, whole firmware: every block's output against the base image's
GP = dict(graincount=8, grainsize=500, graindensity=500, grainscat=300, grainreadspeed=1000, grainpanrnd=500,
          grainsizeperc=500)


def scenario(name, pads, nb, refire):
    """pads: [(grain overrides, polymode, notes)]; notes again 12 up at `refire`. -> per block (instructions, SDRAM
    reads, digest)"""
    s = fwrig.Sim(fwrig.IMAGE, True, {f"g{k}.wav": fwrig.wav16(48000 * 20, seed=k + 3) for k in range(3)})
    e, uc = s.e, s.uc
    x = s.save_project()[2].decode()
    for c, (over, poly, _n) in enumerate(pads):
        m = re.search(rf'<cell row="1" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        g = dict(GP, **over)
        prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="3"', m.group(2))
        prm = re.sub(r'\bpolymode="[^"]*"', f'polymode="{poly}"', prm)
        for k, v in (("fx1send", 600), ("fx2send", 500)):
            prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        extra = "".join(f'{k}="{v}" ' for k, v in g.items())
        x = x.replace(m.group(0), f'<cell row="1" column="{c}" layer="0" filename="\\\\Kit\\\\g{c}.wav" type="sample">\n'
                                  f'{m.group(1)}<params {extra}{prm}/>\n')
    s.settle(5)
    assert s.request_load(x.encode())[0]
    for _ in range(80):
        assert s.step(gui=True), s.b.crashes
    y = s.save_project()[2].decode()
    got = re.findall(r'<cell row="1" column="\d"[^\n]*type="sample">\n *<params [^\n]*cellmode="3"', y)
    info = {}
    cnt = [0, 0]

    def onb(u, a, sz, _):
        if s.b.stage == "audio":
            k = info.get((a, sz))
            if k is None:
                k = info[(a, sz)] = len(list(md.disasm_lite(bytes(u.mem_read(a, sz)), a))) or 1
            cnt[0] += k

    def onr(u, acc, a, size, v, _):
        if s.b.stage == "audio":
            cnt[1] += 1
    uc.hook_add(UC_HOOK_BLOCK, onb)
    uc.hook_add(UC_HOOK_MEM_READ, onr, begin=0xC0000000, end=0xC3FFFFFF)
    uc.ctl_flush_tb()

    def fire(off):
        for c, (_o, _p, notes) in enumerate(pads):
            for nt in notes:
                s.pad_msg(0x42, 1, c, nt + off, 100)
    fire(0)
    res = []
    for b in range(nb):
        if b == refire:
            fire(12)
        cnt[0] = cnt[1] = 0
        assert s.audio_block(), s.b.crashes
        res.append((cnt[0], cnt[1], hashlib.sha256(s.out()).hexdigest()[:16]))
        assert s.disk_step()
        if b % 4 == 0:
            assert s.gui_frame()
    dg = hashlib.sha256("".join(r[2] for r in res).encode()).hexdigest()[:16]
    tot = sum(r[0] for r in res)
    print(f"  ({name}: {len(got)} granular pads; block 0 {res[0][0]:,} instructions, {res[0][1]:,} SDRAM reads; "
          f"{nb} blocks {tot:,} / {sum(r[1] for r in res):,}; digest {dg} [{time.time() - T0:.0f}s])", flush=True)
    return len(got), res, dg, tot


# 2 pads x 4 notes, pitched (the profile's heavy case), Poly; notes again 12 up at block 24 (+12 and more: the fetch
# cut short)
n, r, dg, tot = scenario("g2x4", [({}, 2, (48, 52, 55, 59)), (dict(grainreadspeed=1700, grainscat=800), 2, (62, 65, 69, 72))],
                         40, 24)
check("3: two granular pads x 4 notes (pitched, read speed 1.0 and 1.7), again 12 up at block 24: 40 blocks, each the "
      "base image's output", n == 2 and dg == BASE_G["g2x4"], (n, dg))
check(f"... block 0 {r[0][0]:,} instructions (base {BASE_I['g2x4'][0]:,}), at most 92% of it; all 40 at most 92%",
      r[0][0] <= 0.92 * BASE_I["g2x4"][0] and tot <= 0.92 * BASE_I["g2x4"][1], (r[0][0], tot))
# 3 pads: one at its root (rate 1.0: no resampler), small grains and wide scatter, long grains slow read; Mono
n, r, dg, tot = scenario("g3", [({}, 0, (60,)), (dict(grainsize=40, grainscat=1000, graincount=16), 2, (36, 84)),
                                (dict(grainsize=1000, grainreadspeed=250), 2, (47, 73))], 32, 16)
check("4: three granular pads (root note, tiny grains, long slow grains; -24..+24 semitones): 32 blocks, each the "
      "base image's output", n == 3 and dg == BASE_G["g3"], (n, dg))
check(f"... all 32 blocks in at most 95% of the base's instructions (base {BASE_I['g3'][1]:,})",
      tot <= 0.95 * BASE_I["g3"][1], tot)
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'} [{time.time() - T0:.0f}s]")
sys.exit(1 if fails else 0)
