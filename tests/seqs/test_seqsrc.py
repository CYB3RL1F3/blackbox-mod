"""The SEQ modulation source (V2.3: seqsrc.c, bank 2; its hooks in rename_thunk.S, envmod.c, duck.c,
patches/duck.py; the sends in src/fx/fxsend.c) under Unicorn.

Real firmware runs for the Sample / Multi pad's slot list and voice start (FUN_08056810, FUN_0805623c), the parameter
attach and read (FUN_0806fcd4, FUN_0806fb30), the FX cell attach (FUN_0804e890 -> the delay's vtable + 0x40,
FUN_08054454). Stubbed: b2_live (live / not), stepmod_value (the sequencer's MOD mode: another builder's), the class B
stock setup, the FX cell stock setup (calls recorded), stock's send mix (its gain recorded).
NOT checked here: the sequencer itself, the MOD page's Seq / Glide rows, save / load (other builders), how it sounds.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_S0

from emu import BASE, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
img = open(IMG, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def f32(a):
    return struct.unpack("<f", e.uc.mem_read(a, 4))[0]


def fs0():
    return struct.unpack("<f", struct.pack("<I", e.uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]


def set_s0(v):
    e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", v))[0])


def at(a, n=1, fmt="H"):
    size = struct.calcsize(fmt)
    return list(struct.unpack(f"<{n}{fmt}", img[a - BASE:a - BASE + n * size]))


# ---- the lists
names = lambda tab, n: [e.cstr(struct.unpack("<I", img[tab - BASE + 4 * i:tab - BASE + 4 * i + 4])[0]) for i in range(n)]
pad_codes, pad_names = e.sym["duck_source_codes"], e.sym["duck_source_names"]
check("pad Source list: 17 entries, MOD SEQ (code 0x4000) after LFO3, in the order of 2.7 (registration, knob page, MOD page "
      "counts 17)",
      at(pad_codes, 17)[6] == 0x4000 and names(pad_names, 17) ==
      ["none", "VEL", "CC", "LFO", "LFO2", "LFO3", "MOD SEQ", "PTCH", "KEY", "MODW", "MVOL", "MPAN", "ENV", "EXP1", "EXP2",
       "PUMP", "LINR"]
      and img[0x0808CB3E - BASE:0x0808CB40 - BASE] == b"\x11\x21" and img[0x080B67CC - BASE] == 0x11 and img[0x080B7994 - BASE] == 0x11,
      names(pad_names, 17))
fx_codes = struct.unpack("<I", img[0x0809A6A8 - BASE:0x0809A6AC - BASE])[0]
fx_names = struct.unpack("<I", img[0x0808CCC8 - BASE:0x0808CCCC - BASE])[0]
check("delay / reverb Source list (0x54): none CC MOD SEQ (0x4000) PTCH MODW MVOL MPAN, count 7 at registration and on the MOD page",
      at(fx_codes, 7) == [0, 0x8000, 0x4000, 0x19, 0x1A, 0x1C, 0x1D] and names(fx_names, 7) == ["none", "CC", "MOD SEQ", "PTCH", "MODW", "MVOL", "MPAN"]
      and struct.unpack("<I", img[0x080B7B18 - BASE:0x080B7B1C - BASE])[0] == fx_codes and img[0x0808CB52 - BASE] == 7 and img[0x080B7996 - BASE] == 7,
      (at(fx_codes, 7), names(fx_names, 7)))
check("...its tables are in stock's old pad tables (no bank 1 code space), which nothing reads any more",
      fx_codes == 0x080ECCFC and fx_names == 0x080ECD0C and stock[0x080ECCD8 - BASE:0x080ECCF0 - BASE] == img[0x080ECCD8 - BASE:0x080ECCF0 - BASE])
check(f"the whole image fits: {len(img)} bytes of at most 785,651", len(img) <= 785651, len(img))

# ---- memory: master.c's block, the J3 block
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x300000)
M, J3 = 0xC0000000, 0xC0100000
J3_FXS, J3_SEQSRC = 0xB30, 0x4210                  # src/core/j3.h: after J3_STEPMOD (0x4010 + 0x200)
Q = J3 + J3_SEQSRC
SS = Q + 12
e.w32(0x580244E0, 1 << 28)
e.w32(0x38800F70, M)
e.w32(0x38800F74, M ^ 0x5052534D)
e.w32(M + 0x56800 + 0x3E104, J3)

live = [1]
e.stub(e.sym["b2_live"] & ~1, None)
e.stubs[e.sym["b2_live"] & ~1] = lambda: e.ret(live[0])
seqv = {}
asked = []


def stepmod():
    n = e.arg(0)
    asked.append(n)
    e.ret(seqv.get(n, -1) & 0xFFFFFFFF)


e.stubs[e.sym["stepmod_value"] & ~1] = stepmod
ENGINE = 0x24040000
now = [1_000_000]


def tick(frames=256, n=1):
    for _ in range(n):
        now[0] += frames
        e.w32(ENGINE, now[0])
        e.call("seqsrc_tick", ENGINE)


def state(i):
    a = SS + 24 * i
    return dict(owner=e.r16(a), value=f32(a + 4), target=e.r16(a + 2), slot=e.r8(a + 22), seq=e.r8(a + 23))


def used():
    return e.r32(Q) & 0xFFFFFFFF, e.r32(Q + 4) & 0xFFFFFFFF


# ---- Sample / Multi pads (envmod.c -> seq_setup -> seqsrc_setup_b2)
PAD, VOICE, CMD = 0x24068000, 0x2406A000, 0x2406D000
e.uc.mem_write(PAD, bytes(0x800))
e.uc.mem_write(VOICE, bytes(0x800))
e.w32(PAD + 0x18, 0x0201)                      # row 2, col 1: pad 9


def code(seq, glide=0):
    return 0x4000 | glide << 5 | seq


def slot_cmd(target, slot, source, amount, fn="env_mod_setup", pad=PAD):
    e.uc.mem_write(CMD, struct.pack("<BBHIIIIHh", 0x3A, 0, 0, 0, 0, target, slot, source, amount))
    e.call(fn, pad, CMD)


def entries():
    n = e.r32(PAD + 0x54C)
    return [(round(f32(PAD + 0x4EC + 12 * i), 3), e.r16(PAD + 0x4F0 + 12 * i), e.r16(PAD + 0x4F2 + 12 * i), e.r8(PAD + 0x4F4 + 12 * i)) for i in range(n)]


def has_source(param, src):
    return src in [e.r32(param + 4 * k) & 0xFFFFFFFF for k in range(13)]


def param_at(p, base=0.5, at_=0x2406C000):
    e.uc.mem_write(at_, bytes(0x40))
    e.uc.mem_write(at_ + 4, struct.pack("<f", base))
    e.w32(p, at_)
    e.uc.mem_write(p + 4, struct.pack("<f", 1.0))
    e.uc.mem_write(p + 0x28, struct.pack("<ff", 0.0, 1.0))


def read_param(p):
    e.call(0x0806FB30, p)
    return fs0()


live[0] = 0
slot_cmd(0x5C, 1, code(13), 500)
check("without bank 2: a SEQ slot goes to stock's setup, which drops it (no entry, no state)", entries() == [] and used() == (0, 0), (entries(), used()))
live[0] = 1
slot_cmd(0x5C, 0, 0xD, 300)                    # a stock slot first: untouched
param_at(PAD + 0x28C)                          # the pad's own Filter parameter (the voice's is at 0x288)
slot_cmd(0x5C, 1, code(13), 500)
s0 = state(0)
check("bank 2: Filter slot 2 = SEQ 13 -> listed with its code (stock's voice attach skips it), beside the stock velocity slot; one state for pad 9",
      entries() == [(0.3, 0x5C, 0xD, 0), (0.5, 0x5C, code(13), 1)] and used() == (1, 0) and s0["owner"] == 0x109 and s0["target"] == 0x5C and s0["slot"] == 1 and s0["seq"] == 13,
      (entries(), used(), s0))
check("...the state sits on the pad's own parameter (its slot 1)", has_source(PAD + 0x28C, SS), [hex(e.r32(PAD + 0x28C + 4 * k) & 0xFFFFFFFF) for k in range(13)])
e.call("env_mod_attach", PAD, VOICE)
check("a voice started after (stock's FUN_0805623c copies the pad's parameter) reads the state", has_source(VOICE + 0x288, SS))

seqv[13] = 0
tick()
v0 = read_param(VOICE + 0x288)
seqv[13] = 64 | 1 << 8
tick()
v64 = read_param(VOICE + 0x288)
seqv[13] = 127 | 2 << 8
tick()
v127 = read_param(VOICE + 0x288)
check(f"steps 0 / 64 / 127 -> 0 / 50 / 100 %: Filter 0.5 + 0.5 x value = {v0:.4f} / {v64:.4f} / {v127:.4f}",
      abs(v0 - 0.5) < 1e-6 and abs(v64 - (0.5 + 0.5 * 64 / 127)) < 1e-6 and abs(v127 - 1.0) < 1e-6, (v0, v64, v127))
tick(256, 50)
check("...held for the whole step (50 blocks later the same)", abs(read_param(VOICE + 0x288) - 1.0) < 1e-6)
del seqv[13]
tick()
check("the sequence stops / leaves MOD: 0 % at once (the same block)", abs(read_param(VOICE + 0x288) - 0.5) < 1e-6 and state(0)["value"] == 0.0)

slot_cmd(0x5C, 1, 0, 0)
check("the slot set to none: its state freed, the pad's parameter slot reads a silent source", used() == (0, 0) and not has_source(PAD + 0x28C, SS) and entries() == [(0.3, 0x5C, 0xD, 0)], (used(), entries()))
e.uc.mem_write(VOICE, bytes(0x800))
e.call("env_mod_attach", PAD, VOICE)
check("...a voice started after does not read it", not has_source(VOICE + 0x288, SS))
slot_cmd(0x5C, 1, code(13), 500)
slot_cmd(0x5C, 1, 1, 500)                      # ENV (envmod's own) replaces it: the setup sees velocity, frees
check("SEQ then ENV on the same slot: the state is freed, ENV listed as before", used() == (0, 0) and entries()[-1][2] == 1, (used(), entries()))

# ---- glide: on the sample clock, a new step from the value reached, two slots independent
seqv[5] = 0
slot_cmd(0x5C, 1, code(5, 10), 1000)           # Glide 0.50 s
slot_cmd(0x5D, 2, code(5, 2), 1000)            # Glide 0.10 s, same sequence
ia, ib = 0, 1
tick()
for block in (64, 256):
    seqv[5] = 0
    tick(block, 200)
    seqv[5] = 127 | 3 << 8
    tick(block)
    t0 = now[0] - block                        # the step came during this block
    hit = None
    for k in range(1, 2000):
        tick(block)
        if state(ia)["value"] >= 1.0:
            hit = now[0] - t0
            break
    check(f"Glide 0.50 s, {block}-frame blocks: reaches the step's value after {hit} frames (24000 = 500 ms, within one block)",
          hit is not None and 24000 <= hit < 24000 + 2 * block, hit)
seqv[5] = 0
tick(256, 200)
seqv[5] = 127 | 4 << 8
tick(256, 1)
tick(256, 23)                                  # 6144 frames into the 0.10 s glide (4800): b is there, a ramps
va, vb = state(ia)["value"], state(ib)["value"]
check(f"two slots on one sequence: Glide 0.10 s there ({vb:.3f}), Glide 0.50 s on its way ({va:.3f})", vb == 1.0 and 0.2 < va < 0.35, (va, vb))
seqv[5] = 0 | 5 << 8
tick(256)
va2 = state(ia)["value"]
check(f"a new step mid-glide restarts from the value reached ({va:.3f} -> {va2:.3f}, going down)", va2 < va and va2 > va - 0.02, (va, va2))
slot_cmd(0x5C, 1, 0, 0)
slot_cmd(0x5D, 2, 0, 0)
check("both slots off: no state in use", used() == (0, 0), used())

# ---- cost (the SEQ source's own: seqsrc_tick's first call, mon_block - the title bar readout's look at the block,
# 2.6 - is left out here and pinned in test_monitor.py)
import subprocess
mon_lo = e.sym["mon_block"] & ~1
mon_hi = mon_lo + next(int(f[1], 16) for f in (l.split() for l in subprocess.run(
    ["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines())
    if len(f) == 4 and f[3] == "mon_block")
n_ins, n_mon = [0], [0]


def count_ins(uc, a, s, d):
    if mon_lo <= a < mon_hi:
        n_mon[0] += 1
    else:
        n_ins[0] += 1


h = e.uc.hook_add(UC_HOOK_CODE, count_ins)
n_ins[0] = 0
tick()
idle = n_ins[0]
for k in range(8):
    e.w32(PAD + 0x18, k)
    slot_cmd(0x5C, k % 3, code(1 + k % 4, k), 500, pad=PAD)
e.w32(PAD + 0x18, 0x0201)
busy_n = bin(used()[0]).count("1")
n_ins[0] = 0
tick()
busy = n_ins[0]
e.uc.hook_del(h)
check(f"cost per audio block: {idle} instructions with nothing routed, {busy} with {busy_n} SEQ slots on 4 sequences "
      f"(mon_block's {n_mon[0]} in the two blocks apart)", idle < 60 and busy < 120 * busy_n + 200 and 0 < n_mon[0] <= 2 * 48,
      (idle, busy, n_mon[0]))
e.uc.mem_write(Q, bytes(0x3D0))

# ---- Clip / Slicer pads (env_mod_setup_b -> seq_setup_b)
PADB = 0x24064000
e.uc.mem_write(PADB, bytes(0x1000))
e.w32(PADB + 0x18, 0x0302)                     # pad 14
stock_b = []
e.stub(0x08067018, lambda: stock_b.append(e.r16(e.arg(1) + 0x14)))
lay = [PADB + 0x2F4, PADB + 0x2F4 + 0x410]
param_at(lay[0], 0.5, 0x2406F000)
param_at(lay[1], 0.5, 0x2406F040)
slot_cmd(0x5C, 2, code(16), 400, "env_mod_setup_b", PADB)
check("class B, SEQ 16 on Filter: both layers' parameters read one state; stock's setup not called",
      has_source(lay[0], SS) and has_source(lay[1], SS) and stock_b == [] and state(0)["owner"] == 0x10E, (stock_b, state(0)))
seqv[16] = 127
tick()
check(f"...layer 1 / 2 read 0.5 + 0.4 x 1 = {read_param(lay[0]):.2f} / {read_param(lay[1]):.2f}", abs(read_param(lay[0]) - 0.9) < 1e-6 and abs(read_param(lay[1]) - 0.9) < 1e-6)
slot_cmd(0x5C, 2, 0xD, 400, "env_mod_setup_b", PADB)
check("class B, the slot set to velocity: stock's setup gets it, the state is freed", stock_b == [0xD] and used() == (0, 0), (stock_b, used()))

# ---- delay / reverb (bl @0x0805218c -> seq_fx)
check("the FX cell setup call goes to seq_fx", img[0x0805218C - BASE:0x08052190 - BASE] != stock[0x0805218C - BASE:0x08052190 - BASE])
FXE, OBJ, CELL = 0x24040000, 0x24048000, 0x00000301
e.uc.mem_write(OBJ, bytes(0x400))
e.w32(FXE + 0xFC00 + 8, OBJ)
e.w32(OBJ, 0x080D0660)                         # the delay's vtable: its attach (vt + 0x40) is FUN_08054454
e.w32(OBJ + 0x18, CELL)
fx_stock = []
e.stub(0x080519E0, lambda: fx_stock.append(e.r16(e.arg(1) + 0x14)))


def fx_cmd(target, slot, source, amount):
    e.uc.mem_write(CMD, struct.pack("<BBHIIIIHh", 0x3A, 0, 0, 0, CELL, target, slot, source, amount))
    e.call("seq_fx", FXE, CMD)


def obj_refs():
    return [o for o in range(0, 0x400, 4) if e.r32(OBJ + o) & 0xFFFFFFFF == SS]


for target in range(0xE, 0xE + 0x2B):
    e.uc.mem_write(OBJ + 0x20, bytes(0x3E0))
    e.uc.mem_write(Q, bytes(0x3D0))
    fx_cmd(target, 0, code(2), 500)
    if obj_refs():
        break
check(f"delay, SEQ 2 on its target {target:#x}: stock's FX attach puts the state on the delay's parameter (+{obj_refs()[0] if obj_refs() else 0:#x}); stock's setup not called",
      obj_refs() != [] and fx_stock == [] and state(0)["owner"] == 0x8000 | CELL, (fx_stock, state(0)))
param_at(OBJ + 0x1DC, 0.5, 0x2406F080)
fx_cmd(target, 0, code(2), 500)
seqv[2] = 127
tick()
dv = [read_param(OBJ + 0x1DC)]
seqv[2] = 0 | 1 << 8
tick()
dv.append(read_param(OBJ + 0x1DC))
check(f"...the delay's parameter (+0x1dc, base 0.5, Amount 50 %) reads {dv[0]:.3f} at step 127, {dv[1]:.3f} at 0", abs(dv[0] - 1.0) < 1e-6 and abs(dv[1] - 0.5) < 1e-6, dv)
fx_cmd(target, 0, 0x19, 500)
check("...the slot set to PTCH: stock's setup gets it, the state is freed", fx_stock == [0x19] and used() == (0, 0), (fx_stock, used()))
live[0] = 0
fx_stock.clear()
fx_cmd(target, 0, code(2), 500)
check("without bank 2: stock's setup gets the SEQ slot as it is (and drops it), no state", fx_stock == [code(2)] and used() == (0, 0), (fx_stock, used()))
live[0] = 1

# ---- the FX sends (fxsend.c)
GUI = 0xC0180000
e.w32(0x24002E6C, GUI)
APP_PADS = 0x24020088 + 0x1840
LIST = 0x24074000
mix = []
e.stub(0x0804DB4C, lambda: mix.append(fs0()))


def mods(p, slots):
    cell = APP_PADS + (p >> 2) * 0xF0 + (p & 3) * 0x30
    e.uc.mem_write(LIST + p * 0x100, b"".join(struct.pack("<iHHhH", a, s, d, k, 0) for a, s, d, k in slots))
    e.w32(cell + 0x10, LIST + p * 0x100)
    e.uc.mem_write(cell + 0x14, struct.pack("<H", len(slots)))


def frames(n=16):
    for _ in range(n):
        e.call("fxs_frame")


def exp2_f(x):
    i = int(x) - (x < 0)
    f = x - i
    return 2.0 ** i * (1.0 + f * (0.6565 + f * 0.3435))


def law(g, y):
    g *= exp2_f(y * (3.3219281 / 500.0))
    return 1.0 if g > 1 else 0.0 if g <= 0.01 else g


SPAD = 0x24060000
e.uc.mem_write(SPAD, bytes(0x100))
mods(0, [(-500, code(7), 0xD9, 0)])            # pad 1: FX 1 from SEQ 7, Amount -50 %
mods(1, [(800, code(7, 4), 0x14F, 2)])         # pad 2: FX 4 from SEQ 7 (Glide 0.20 s), Amount 80 %, slot 3
frames()
fxs = J3 + J3_FXS
seqbits = e.r32(fxs + 88) & 0xFFFFFFFF, e.r32(fxs + 92) & 0xFFFFFFFF
check("sends: pad 1's FX 1 and pad 2's FX 4 marked as SEQ-modulated, a state each (GUI side)", seqbits == (1, 1 << 3) and used()[1] == 3, (seqbits, used()))


def send(pad_id, gp_off, g):
    mix.clear()
    e.w32(SPAD + 0x18, pad_id)
    set_s0(g)
    e.call("fxs_mix", 0x24061000, 0x24062000, SPAD, SPAD + gp_off)
    return mix[0] if mix else None


seqv[7] = 127
tick(256, 60)
got = [send(0, 0x558, 0.5)]
seqv[7] = 0 | 1 << 8
tick(256, 60)
got.append(send(0, 0x558, 0.5))
check(f"FX 1 at fader gain 0.5, SEQ 7 at 127 / 0: stock's mix gets {got[0]:.4f} / {got[1]:.4f} (the LFOs' law: 0.5 x 10^(-500 x v / 500))",
      abs(got[0] - law(0.5, -500.0)) < 1e-4 and abs(got[1] - 0.5) < 1e-6, got)
check("pad 1's FX 2 (no slot) gets stock's gain bit for bit", send(0, 0x55C, 0.37) == struct.unpack("<f", struct.pack("<f", 0.37))[0])
seqv[7] = 127 | 2 << 8
tick(256, 60)
e.w32(SPAD + 0x18, 1)
e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", 0.25))[0])
e.call("fxs_mod34", SPAD, 3, 0)
g4 = fs0()
check(f"FX 4 of pad 2 (fx34.c's mix), SEQ 7 at 127, Amount 80 %: 0.25 -> {g4:.4f} (at most 1)", abs(g4 - law(0.25, 800.0)) < 1e-4, g4)
seqv[7] = 0 | 3 << 8
steps = []
for _ in range(8):
    tick(64)
    steps.append(state(32)["value"])
check(f"sends: a step never jumps in one block (0.00 s Glide still ramps over 10 ms there): {', '.join(f'{v:.2f}' for v in steps)}",
      max(abs(a - b) for a, b in zip([1.0] + steps, steps)) <= 64 / 480 + 1e-6, steps)
mods(0, [])
mods(1, [(800, 4, 0x14F, 2)])                  # SEQ -> LFO 1: the SEQ state goes, the LFO stays
frames()
check("the SEQ slots taken off: no SEQ send flag, the states freed; pad 2's FX 4 now an LFO slot",
      (e.r32(fxs + 88), e.r32(fxs + 92)) == (0, 0) and used()[1] == 0 and e.r32(fxs + 16) & 0xFFFFFFFF == 1 << 3, (used(), hex(e.r32(fxs + 16))))

# ---- p-mod prover: FX 2 and FX 3 too, each send reads only its own SEQ states
mods(2, [(100, code(7), 0xDA, 0), (100, code(8), 0x14E, 0)])   # pad 3: FX 2 from SEQ 7, FX 3 from SEQ 8, both slot 1
frames()
sb2 = e.r32(fxs + 88) & 0xFFFFFFFF, e.r32(fxs + 92) & 0xFFFFFFFF
seqv[7], seqv[8] = 127 | 6 << 8, 64 | 6 << 8
tick(256, 60)
g2 = send(2, 0x55C, 0.5)
e.w32(SPAD + 0x18, 2)
e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", 0.25))[0])
e.call("fxs_mod34", SPAD, 4, 0)
g3 = fs0()
check(f"pad 3's FX 2 (SEQ 7 at 127) / FX 3 (SEQ 8 at 64), Amount 10 % each: {g2:.4f} / {g3:.4f}, each from its own state only",
      sb2 == (1 << 5, 1 << 4) and abs(g2 - law(0.5, 100.0)) < 1e-4 and abs(g3 - law(0.25, 100.0 * 64 / 127)) < 1e-4, (sb2, g2, g3))
mods(2, [])
frames()
check("...taken off: no SEQ send flag, no state", (e.r32(fxs + 88), e.r32(fxs + 92)) == (0, 0) and used()[1] == 0, used())

# ---- p-mod prover: amounts as envmod.c's, a slot taken off, a clock gap, all states taken
e.uc.mem_write(Q, bytes(0x3D0))
e.w32(PAD + 0x18, 0x0201)
e.uc.mem_write(PAD + 0x4EC, bytes(0x64))
param_at(PAD + 0x4B4, 0.5, 0x2406F100)         # the pad's own Pitch (target 10) copy
slot_cmd(10, 1, code(3), 10)                   # Amount 1 %: x 14 there, as envmod.c's ENV
seqv[3] = 127
tick()
vp = read_param(PAD + 0x4B4)
check(f"Pitch (target 10): Amount 1 % at step 127 counts x 14 as for ENV: 0.5 + 0.14 = {vp:.3f}", abs(vp - 0.64) < 1e-5, vp)
param_at(PAD + 0x28C)
slot_cmd(0x5C, 1, code(3), 500)
slot_cmd(0x5C, 1, 3, 500)                      # SEQ -> LFO on the same slot
check("SEQ -> LFO on a Sample pad's slot: the state freed, the pad's own parameter no longer reads it",
      used() == (1, 0) and not has_source(PAD + 0x28C, SS + 24), (used(), entries()))
slot_cmd(10, 1, 0, 0)
e.uc.mem_write(PAD + 0x4EC, bytes(0x64))
lb = [PADB + 0x26C, PADB + 0x26C + 0x410]      # class B Pitch (0x62): counts double there, as envmod.c's ENV
param_at(lb[0], 0.5, 0x2406F140)
param_at(lb[1], 0.5, 0x2406F180)
slot_cmd(0x62, 1, code(3), 100, "env_mod_setup_b", PADB)
tick()
vb2 = [read_param(x) for x in lb]
check(f"class B Pitch: Amount 10 % at step 127 counts double: 0.5 + 0.2 = {vb2[0]:.3f} / {vb2[1]:.3f}", all(abs(x - 0.7) < 1e-5 for x in vb2), vb2)
slot_cmd(0x62, 1, 0xD, 100, "env_mod_setup_b", PADB)
e.uc.mem_write(Q, bytes(0x3D0))
seqv[4] = 0
slot_cmd(0x5C, 1, code(4, 10), 1000)           # Glide 0.50 s
tick()
seqv[4] = 127 | 1 << 8
tick(256)
g0 = state(0)["value"]
tick(20000)                                    # a clock gap over 100 ms (a stall, the first block): no glide progress
g1 = state(0)["value"]
tick(256)
g2 = state(0)["value"]
check(f"a clock gap over 100 ms moves no glide ({g0:.4f} -> {g1:.4f}), the next block goes on ({g2:.4f})",
      g1 == g0 and abs(g2 - g0 - 256 / 24000) < 1e-4, (g0, g1, g2))
seqv[4] = 200 | 2 << 8                         # out of contract (over 127): never over 100 %
slot_cmd(0x5C, 1, code(4), 1000)
tick()
check("a value over 127 reads 100 %", state(0)["value"] == 1.0, state(0))
slot_cmd(0x5C, 1, 0, 0)
e.uc.mem_write(Q, bytes(0x3D0))
APPP, ENT = 0x24020088 + 0x1840, 0x2406E000
cells = [APPP + (p >> 2) * 0xF0 + (p & 3) * 0x30 for p in range(16)]
saved = [bytes(e.uc.mem_read(c + 0x10, 8)) for c in cells]
e.uc.mem_write(ENT, struct.pack("<IHHHH", 0, code(1), 0x5C, 0, 0) + struct.pack("<IHHHH", 0, code(1), 0x5C, 1, 0))
for p in range(16):
    e.w32(PAD + 0x18, (p >> 2) << 8 | (p & 3))
    for k in range(2):
        e.uc.mem_write(PAD + 0x4EC, bytes(0x64))
        slot_cmd(0x5C, k, code(1), 500)
    e.uc.mem_write(cells[p] + 0x10, struct.pack("<IHH", ENT if p < 8 else 0, 2 if p < 8 else 0, 0))
full = used()[0]
e.w32(PAD + 0x18, 0)
e.uc.mem_write(PAD + 0x4EC, bytes(0x64))
slot_cmd(0x5D, 3, code(2), 500)                # a 33rd: the states whose slot no longer says SEQ (pads 8..15) are freed
own = sorted({state(i)["owner"] for i in range(32) if used()[0] >> i & 1})
check("all 32 states taken: a new SEQ slot frees only those whose slot no longer says SEQ (pads 9..16), keeps pads 1..8",
      full == 0xFFFFFFFF and own == [0x100 + p for p in range(8)] and bin(used()[0]).count("1") == 17, (hex(full), own))
for p in range(8, 16):
    e.w32(PAD + 0x18, (p >> 2) << 8 | (p & 3))
    e.uc.mem_write(cells[p] + 0x10, struct.pack("<IHH", ENT, 2, 0))
    for k in range(2):
        e.uc.mem_write(PAD + 0x4EC, bytes(0x64))
        slot_cmd(0x5C, k, code(1), 500)
fx_stock.clear()
fx_cmd(target, 0, code(2), 500)
check("all 32 taken and every one still SEQ: the delay's SEQ slot gets none from stock's setup (no state), its code kept",
      used()[0] == 0xFFFFFFFF and fx_stock == [0] and e.r16(CMD + 0x14) == code(2), (hex(used()[0]), fx_stock))
for c, b in zip(cells, saved):
    e.uc.mem_write(c + 0x10, b)
e.uc.mem_write(Q, bytes(0x3D0))
e.w32(PAD + 0x18, 0x0201)

# ---- duck_block's per-block call
for fn in ("lfo_tick", "insert_tick", "stretch_tick", "repeat_tick"):
    e.stub(e.sym[fn] & ~1)
e.stub(0x08053164, value=0)
ticks = []
e.stubs[e.sym["seqsrc_tick"] & ~1] = lambda: (ticks.append(e.arg(0)), e.ret())
e.uc.mem_write(0x2405FF70, bytes(0x60))
e.call("duck_block", ENGINE, 0, 0)
live[0] = 0
e.call("duck_block", ENGINE, 0, 0)
check("duck_block: the SEQ tick once per block with bank 2 live (engine passed), never without", ticks == [ENGINE], ticks)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
