"""EXP1 / EXP2 / PUMP / LINR on a chosen trigger pad (2.7: the MOD page's Pad row; duckpad.h, seqsrc.c,
src/seqs/seqpage.c, bank 2). Fails on 2.6 (no per-pad code, no Pad row), passes on 2.7.

Part 1, module rig (emu.py; FZ + DN set as on the unit). Real: duck_block (bank 1), the voice-start thunks, seq_fx ->
seqsrc_fx_b2 (bank 2) or stock's FUN_080519e0 (bank 2 off), seqsrc_tick, stock's FUN_0804e890 (a source object onto
the cell's modules: a fake module records its vtable + 0x40 attach), sx_src_name_b2 / sx_src_code_b2. Stubbed: the
engine's process, the voice-start originals, lfo_tick (it clears the trigger mask, as lfo.c does), insert_tick /
stretch_tick / repeat_tick / mon_block, b2_live, stock's name <-> code lookups.
  - bank 2's envelope tables are duck.c's, number for number;
  - pad 1's codes (0x12 .. 0xf) go to stock's own path unchanged (its global objects), nothing of ours is marked;
  - pad 2..16 codes: one attach of that (shape, pad)'s own envelope at Amount / 1000, the message left with pad 1's
    stock code (what every module handler after it sees), the summary word marks the pad; Amount 0x1000 (row 0x55's
    "on") goes to stock's path for pad 1's code, as pad 1's does;
  - bank 2 off: stock's FUN_080519e0 gets the message as it is, nothing of ours runs;
  - bit identity: every (shape, pad 2..16) envelope equals pad 1's bit for bit over random hit patterns and random
    block lengths (1..256 frames, the 4800-sample edge, clock jumps), retriggers in every stage, two pads on two
    different patterns at once, a pad hit together with pad 1;
  - only used envelopes are worked out: a pad hit with no slot on it leaves its envelope alone and costs nothing;
  - an envelope back at rest is not worked out again: another pad's hit works out that pad's envelopes only;
  - cost of duck_block a block (instructions; the emulator counts no cycles) with 0 / 1 / 16 / 60 envelopes running;
  - preset.xml names: mod<k>p<N> written for pads 2..16, read back, mod4p1 is pad 1's 0x12, malformed names stock's.
Part 2, whole firmware (fwrig.Sim, FZ + DN):
  - pad N triggers exactly as pad 1: a project whose pad (0,1) is ducked by EXP1 on pad 6 (mod4p6), pad 6 hit, plays
    the same output bytes, block for block, as the same project ducked by stock's EXP1 (mod4) with pad 1 hit (the
    trigger pads' samples silent, so only the ducked pad sounds); pad 6's envelope equals pad 1's EXP1 bit for bit;
  - an old project (mod4 / mod3 / mod2 / mod1 only) never reaches the new code: nothing of ours is marked or worked
    out, master.c's block where the envelopes go is left untouched, its slots save as before;
  - several slots on several pads, a slot triggered by its own pad: each its own envelope, each moved by its pad only;
    pad 6 hit together with pad 1: pad 6's EXP1 equals pad 1's;
  - save -> load -> save: the names, the same slots, a byte-identical preset.xml;
  - the MOD page: a Pad row (registry list 'Pad:' 1..16, an id free in stock and in ours) after Source for a duck
    source only (pad 1's codes show Pad 1), not on an FX send's page; turning it writes the code through stock's set
    message (Amount kept, the row kept); another duck shape keeps the pad, the same one changes nothing; Amount acts on
    its own slot; Learn on the Pad row is Learn on its slot's Source row (as on Seq / Glide);
  - the refresh of a page with a Pad row on each slot: our part no dearer than on the same page with a Seq row on each
    slot (2.6's MOD SEQ page, the same rows);
  - bank 2 erased: the loader drops mod4p6 (stock: an unknown name), pad 1's names load as 2.6, the MOD page is
    stock's six rows.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import random
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

import fwrig
from emu import RET, Emu

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def u32f(v):
    return struct.unpack("<f", struct.pack("<I", v & 0xFFFFFFFF))[0]


# =============================================================== part 1: the module rig
IMG = fwrig.IMAGE
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)   # the unit's FZ + DN
sym = e.sym.get
raw = lambda a: e.r32(a) & 0xFFFFFFFF

uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x300000)
M, J3 = 0xC0000000, 0xC0100000
Q = J3 + 0x4210                                     # j3.h J3_SEQSRC
DPW = Q + 972                                       # struct seqsrc's spare word: the summary
DP = M + 0x56800 + 0x600                            # seqsrc.c DP_OFFSET
ENV = lambda s, p: DP + 24 + 12 * (16 * s + p)      # struct dp_state e[s][p]
e.w32(0x580244E0, 1 << 28)
e.w32(0x38800F70, M)
e.w32(0x38800F74, M ^ 0x5052534D)
e.w32(M + 0x56800 + 0x3E104, J3)
uc.mem_write(DP, b"\xa5" * 0x400)                    # SDRAM garbage: not cleared at boot
live = [1]
e.stubs[e.sym["b2_live"] & ~1] = lambda: e.ret(live[0])
for name in ("insert_tick", "stretch_tick", "repeat_tick", "mon_block"):
    e.stubs[e.sym[name] & ~1] = lambda: e.ret(0)
e.stubs[e.sym["lfo_tick"] & ~1] = lambda: (uc.mem_write(0x2405FF7E, b"\0\0"), e.ret(0))   # lfo.c clears the mask
ENGINE, PAD, VT, CMD, VPAD = 0x24040000, 0x24030000, 0x24033000, 0x24032000, 0x24036000
uc.mem_write(0x2405FF70, b"\xa5" * 64)
e.stub(0x08053164, None, value=0)                   # the engine's process
e.stub(0x08058548, None, value=0)                   # class A's voice start (after the thunk)
GLOBAL_OBJ = {0x12: 0xD600, 0x11: 0xD664, 0x10: 0xD6C8, 0xF: 0xD72C}   # FUN_080519e0's objects (value at + 4)
ALT_OBJ = {0x12: 0xD760, 0x11: 0xD788, 0x10: 0xD7B0, 0xF: 0xD7D8}      # ... with Amount 0x1000
VALUE_OFF = [0xD604, 0xD668, 0xD6CC, 0xD730]         # duck.c value_off: EXP1 EXP2 PUMP LINR

clock = [1_000_000]
icount = [0]


def block(frames=128):
    clock[0] += frames
    e.w32(ENGINE, clock[0])
    e.call("duck_block", ENGINE, 0x111, 0x222, count=600_000)


def voice(pid):
    e.w32(VPAD + 0x18, pid)
    e.call("duck_voice_start_a", VPAD, 0, 0, 0)


# ---- tables
def words(name, n, fmt):
    a = sym(name)
    return list(struct.unpack(f"<{n}{fmt}", bytes(uc.mem_read(a & ~1, n * struct.calcsize(fmt))))) if a else None


pairs = [("curve", "dp_curve", 99, "I"), ("attack_ms", "dp_attack", 4, "I"), ("hold_ms", "dp_hold", 4, "I"),
         ("release_ms", "dp_release", 4, "I"), ("shape", "dp_shape", 4, "B")]
check("bank 2's envelope tables are duck.c's (curves, attack, hold, release, shape), bit for bit",
      all(words(a, n, f) is not None and words(a, n, f) == words(b, n, f) for a, b, n, f in pairs),
      [(a, words(b, n, f) is not None) for a, b, n, f in pairs])

# ---- the slot setup (seq_fx: every 0x3A message)
attached = []
e.w32(PAD, VT)
e.w32(VT + 0x40, 0x08070001)
e.stub(0x08070000, lambda: attached.append((e.arg(1), e.arg(2), e.arg(3),   # obj, target, slot, amount
                                            u32f(uc.reg_read(UC_ARM_REG_S0)))))
e.w32(PAD + 0x10, 0)
e.w32(PAD + 0x18, 0x0102)                            # the ducked cell's module (row 1 col 2)
e.w32(ENGINE + 0xFC08, PAD)
stock_in = []
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, _: stock_in.append(e.r16(uc_.reg_read(UC_ARM_REG_R1) + 0x14)),
            begin=0x080519E0, end=0x080519E0)
per_module = []
e.stub(0x0804E724, lambda: per_module.append(e.arg(1)), value=0)   # stock's per-module path (codes 1..0xe, 0x19..)
ran_ours = []
import subprocess  # noqa: E402
SIZES = {f[3]: int(f[1], 16) for f in (l.split() for l in subprocess.run(
    ["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines()) if len(f) == 4}


def slot(code, target=4, slot_=1, amount=-600):
    uc.mem_write(CMD, struct.pack("<BBHIIIIHh", 0x3A, 0, 0, 0, 0x0102, target, slot_, code & 0xFFFF, amount))
    attached.clear()
    stock_in.clear()
    per_module.clear()
    e.call("seq_fx", ENGINE, CMD, count=400_000)
    return list(attached), e.r16(CMD + 0x14)


uc.mem_write(Q, bytes(0x3D0))
ok = True
for c in (0x12, 0x11, 0x10, 0xF):
    a, after = slot(c)
    ok &= [(x[0], x[1], x[2]) for x in a] == [(ENGINE + GLOBAL_OBJ[c], 4, 1)] and after == c and stock_in == [c]
check("pad 1's codes 0x12 / 0x11 / 0x10 / 0xf: stock's own path (FUN_080519e0, its global object), the code left as it "
      "was, nothing of ours marked", ok and raw(DPW) == 0, (a, hex(after), stock_in, hex(raw(DPW))))
ok, detail = True, []
for s in range(4):
    for p in (1, 5, 10, 15):
        a, after = slot(0x1000 | s << 4 | p)
        good = (len(a) == 1 and a[0][0] == ENV(s, p) and a[0][1:3] == (4, 1) and abs(a[0][3] + 0.6) < 1e-6
                and after == 0x12 - s and stock_in == [])
        ok &= good
        if not good:
            detail.append((hex(0x1000 | s << 4 | p), a, hex(after), stock_in))
check("pads 2 / 6 / 11 / 16, each shape: one attach of that (shape, pad)'s own envelope at -0.6, the message then says "
      "pad 1's stock code, stock's setup not called", ok, detail[:3])
check("...the summary word marks pads 2 / 6 / 11 / 16 (bits 1 / 5 / 10 / 15), the state is initialised (magic)",
      raw(DPW) == (1 << 1 | 1 << 5 | 1 << 10 | 1 << 15) and raw(DP) == 0x44504144, (hex(raw(DPW)), hex(raw(DP))))
a, after = slot(0x1005, amount=0x1000)
check("Amount 0x1000 on pad 6's EXP1: stock's path for pad 1's code (its other object, as pad 1's slot gets)",
      [(x[0], x[1], x[2]) for x in a] == [(ENGINE + ALT_OBJ[0x12], 4, 1)] and stock_in == [0x12], (a, stock_in))
used0 = [e.r16(DP + 4 + 2 * s) for s in range(4)]
a, after = slot(0x1003, amount=0x1000)
check("...and marks nothing (pad 4 not in use after it)", [e.r16(DP + 4 + 2 * s) for s in range(4)] == used0 and
      not raw(DPW) >> 3 & 1, ([e.r16(DP + 4 + 2 * s) for s in range(4)], used0))

live[0] = 0
hks = [uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, _: ran_ours.append(a), begin=sym(n) & ~1,
                   end=(sym(n) & ~1) + SIZES[n] - 1) for n in ("dp_tick", "seqsrc_fx_b2", "seqsrc_tick") if sym(n) and n in SIZES]
w0 = raw(DPW)
a, after = slot(0x1005)
in1005, pm = list(stock_in), list(per_module)
a12, after12 = slot(0x12)
check("bank 2 off: stock's FUN_080519e0 gets pad 6's code as it is (its per-module path x4, as 2.6 for any such code), "
      "nothing of ours runs, the summary word untouched; pad 1's 0x12 as with bank 2",
      in1005 == [0x1005] and len(pm) == 4 and after == 0x1005 and a == [] and not ran_ours and raw(DPW) == w0 and
      stock_in == [0x12] and [(x[0], x[1], x[2]) for x in a12] == [(ENGINE + GLOBAL_OBJ[0x12], 4, 1)] and after12 == 0x12,
      (a, hex(after), in1005, pm, ran_ours[:3], a12))
block()
check("bank 2 off: duck_block runs none of our tick", not ran_ours, ran_ours[:3])
for h in hks:
    uc.hook_del(h)
live[0] = 1

# ---- the envelopes
PID = lambda p: (p >> 2) << 8 | (p & 3)             # pad index (row * 4 + col) -> engine id
glob = lambda s: raw(ENGINE + VALUE_OFF[s])
env = lambda s, p: (e.r8(ENV(s, p)), raw(ENV(s, p) + 4), raw(ENV(s, p) + 8))


def rest():
    for _ in range(300):
        block()


rng = random.Random(27)
N = 700
frames = [rng.choice([128] * 6 + [rng.randint(1, 256), 4800, 4801, 100000] if rng.random() < 0.03 else
                     [128, 128, 128, rng.randint(1, 256)]) for _ in range(N)]
pat1 = [rng.random() < 0.06 for _ in range(N)]
pat2 = [rng.random() < 0.05 for _ in range(N)]
for k in (100, 101, 102, 300, 301, 450, 455, 460, 465):   # retriggers: attack, hold, release
    pat1[k] = True
pat2[200] = pat2[201] = pat2[203] = True


def run(hits):
    """one pass: hits[k] = the pads hit before block k; -> per block, pad 1's four values and every used envelope's"""
    rec = []
    for k in range(N):
        for p in hits[k]:
            voice(PID(p))
        block(frames[k])
        rec.append(([glob(s) for s in range(4)], {(s, p): raw(ENV(s, p) + 4) for s in range(4) for p in (1, 5, 10, 15)}))
    return rec


for s in range(4):                                  # every shape on pads 2, 6, 11, 16
    for p in (1, 5, 10, 15):
        slot(0x1000 | s << 4 | p)
rest()
ref1 = run([[0] if pat1[k] else [] for k in range(N)])
rest()
ref2 = run([[0] if pat2[k] else [] for k in range(N)])
rest()
both = run([([1, 10] if pat1[k] else []) + ([5, 15] if pat2[k] else []) for k in range(N)])
diff = []
for k in range(N):
    for s in range(4):
        for p, ref in ((1, ref1), (10, ref1), (5, ref2), (15, ref2)):
            if both[k][1][(s, p)] != ref[k][0][s]:
                diff.append((k, s, p, hex(both[k][1][(s, p)]), hex(ref[k][0][s])))
moved = sum(1 for k in range(N) if ref1[k][0][0] != 0)
check(f"bit identity: pads 2 and 11 on one random pattern, pads 6 and 16 on another, at once, each shape, equal pad 1's "
      f"envelopes on the same pattern over {N} blocks (random lengths, 4800 / 4801 / 100000-sample gaps, retriggers in "
      f"attack, hold and release; pad 1's EXP1 off rest in {moved} blocks)", not diff and moved > 100, diff[:4])
rest()
same = run([[0, 5] if pat1[k] else [] for k in range(N)])
diff = [(k, s) for k in range(N) for s in range(4) if same[k][1][(s, 5)] != same[k][0][s]]
check("pad 6 hit together with pad 1: its four envelopes equal pad 1's in the same blocks, bit for bit", not diff, diff[:4])
rest()
uc.mem_write(ENV(0, 3), b"\x00" * 12)
for _ in range(3):
    voice(PID(3))
    block()
check("pad 4 hit with no slot on it: its envelope is not worked out (left as it was), the summary says nothing runs",
      env(0, 3) == (0, 0, 0) and not raw(DPW) >> 31 and not e.r16(DP + 12) >> 3 & 1, (env(0, 3), hex(raw(DPW))))
# an envelope back at rest is not worked out again: pad 6 hit, its four envelopes back at rest, then pad 11 hit: only pad
# 11's four are worked out (written) in that block, the run words name pad 11 only (a run bit left set would work out
# pad 6's again at every later hit)
rest()
voice(PID(5))
block()
ran6 = [e.r16(DP + 12 + 2 * s) for s in range(4)]
rest()
at_rest = ([e.r16(DP + 12 + 2 * s) for s in range(4)], raw(DPW) >> 31, [env(s, 5)[0] for s in range(4)])
wr = set()
h = uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, sz, v, _: wr.add((a - ENV(0, 0)) // 12), begin=ENV(0, 0),
                end=ENV(3, 15) + 11)
voice(PID(10))
block()
uc.hook_del(h)
ran11 = [e.r16(DP + 12 + 2 * s) for s in range(4)]
check("an envelope back at rest is not worked out again: pad 6 hit (its four run), back at rest (run words 0, nothing "
      "runs), then pad 11 hit: only pad 11's four envelopes are written in that block, the run words name pad 11 only",
      ran6 == [1 << 5] * 4 and at_rest == ([0] * 4, 0, [0] * 4) and wr == {16 * s + 10 for s in range(4)} and
      ran11 == [1 << 10] * 4 and raw(DPW) >> 31, (ran6, at_rest, sorted(wr), ran11, hex(raw(DPW))))

# ---- cost of duck_block (instructions a block)
def cost(n=1, frames_=128):
    h = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, _: icount.__setitem__(0, icount[0] + 1))
    icount[0] = 0
    for _ in range(n):
        block(frames_)
    uc.hook_del(h)
    return icount[0] // n


rest()
c_rest = cost(4)
uc.mem_write(Q, bytes(0x3D0))                       # nothing attached this boot (the summary word as after a boot)
rest()
c0 = cost(4)
voice(0)
block()
c_p1 = cost()
rest()
slot(0x1005)                                        # one envelope: EXP1 on pad 6
rest()
voice(PID(5))
block()
c1 = cost()
rest()
for s in range(4):
    for p in (1, 5, 10, 15):
        slot(0x1000 | s << 4 | p)
for p in (1, 5, 10, 15):
    voice(PID(p))
block()
c16 = cost()
rest()
for s in range(4):
    for p in range(1, 16):
        slot(0x1000 | s << 4 | p)
for p in range(16):
    voice(PID(p))
block()
c60 = cost()
print(f"     duck_block a block: nothing attached {c0} (pad 1's four running {c_p1}); attached, all at rest {c_rest}; "
      f"running: 1 {c1}, 16 {c16}, 60 {c60}")
check(f"cost: nothing attached {c0} <= 222 (2.6's), pad 1's running {c_p1} <= 246 (2.6's); attached at rest {c_rest} "
      f"<= 235; running (the block after the hit: release, the dearest stage) 1 {c1} <= 420, 16 {c16} <= 1,200, "
      f"60 {c60} <= 3,400 (0.32 % of a block's 1.06 M cycles)",
      c0 <= 222 and c_p1 <= 246 and c_rest <= 235 and c1 <= 420 and c16 <= 1200 and c60 <= 3400,
      (c0, c_p1, c_rest, c1, c16, c60))

# ---- preset.xml names
STOCKNAME, TXT = 0x24035000, 0x24034000
uc.mem_write(STOCKNAME, b"stock\0")
asked = []
e.stub(0x0808E3D0, lambda: asked.append(e.arg(0)), value=STOCKNAME)   # stock's code -> name
names = {}
for code in (0x12, 0x11, 0x10, 0xF, 0x1005, 0x101F, 0x102A, 0x1031, 0x100F, 0x1001):
    e.call("sx_src_name_b2", code)
    names[code] = e.cstr(uc.reg_read(UC_ARM_REG_R0))
check("names: pad 1's codes stock's (mod4 .. mod1); pads 2..16 stock's name + p<N> (mod4p6, mod3p16, mod2p11, "
      "mod1p2, mod4p16, mod4p2)",
      [names[c] for c in (0x12, 0x11, 0x10, 0xF, 0x1005, 0x101F, 0x102A, 0x1031, 0x100F, 0x1001)] ==
      ["stock"] * 4 + ["mod4p6", "mod3p16", "mod2p11", "mod1p2", "mod4p16", "mod4p2"], names)
asked.clear()
e.call("sx_src_name_b2", 0x1000)
check("...a pad-1 per-pad code (0x1000, never written by the page) is named as stock's own 0x12", asked == [0x12], asked)
e.stub(0x0808E3F4, None, value=0xEEEE)               # stock's name -> code
back = {}
for txt in ("mod4", "mod1", "mod4p6", "mod3p16", "mod2p11", "mod1p2", "mod1p16", "mod4p1", "mod1p1", "mod4p17",
            "mod4p0", "mod4p", "mod5p3", "mod0p3", "mod4p6x", "mod4p100", "mod4q6", "seq3g2"):
    uc.mem_write(TXT, txt.encode() + b"\0")
    e.call("sx_src_code_b2", TXT, count=400_000)
    back[txt] = uc.reg_read(UC_ARM_REG_R0) & 0xFFFF
check("loads: mod<k>p<N> back into the code (N 2..16), mod4p1 / mod1p1 stock's own 0x12 / 0xf, malformed names "
      "(p17, p0, no digit, k 5 / 0, trailing text, 3 digits) and plain mod4 / mod1 to stock's lookup, seq3g2 as before",
      back["mod4p6"] == 0x1005 and back["mod3p16"] == 0x101F and back["mod2p11"] == 0x102A and back["mod1p2"] == 0x1031
      and back["mod1p16"] == 0x103F and back["mod4p1"] == 0x12 and back["mod1p1"] == 0xF and back["seq3g2"] == 0x4043
      and all(back[t] == 0xEEEE for t in ("mod4", "mod1", "mod4p17", "mod4p0", "mod4p", "mod5p3", "mod0p3", "mod4p6x",
                                          "mod4p100", "mod4q6")), {k: hex(v) for k, v in back.items()})

# =============================================================== part 2: the whole firmware
APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, MODV, MOD_VT, TAG_REF, TAG_MSG = 0x24002E6C, 0x83F58, 0x080F0FEC, 0x080EAF38, 0x080CFBA4
P_MODPAD, RES, P_FX1 = 0x107, 0x11, 0xD9
L_COUNT, L_ROW, L_SEL, ROW, ROW_ID, ROW_VAL = 0x9868, 0x986C, 0x9884, 0x328, 0x40C, 0xE8 + 0x70


def silent(frames):
    pcm = bytes(4 * frames)
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, 48000, 48000 * 4, 4, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


WAVS = {"z.wav": silent(96000 * 3), "s1.wav": fwrig.wav16(96000 * 3, seed=2)}
MS = lambda d, s, sl, a: f'<modsource dest="{d}" src="{s}" slot="{sl}" amount="{a}"/>'
OLD02 = [MS("gaindb", "mod1", 0, -800), MS("dualfilcutoff", "mod2", 1, 600), MS("gaindb", "mod3", 2, -500)]


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, dict(WAVS))
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
        ran, one, self.booted = s.save_project()
        assert ran and one
        s.settle(5)
        self.gui = self.e.r32(GUI_PTR) & 0xFFFFFFFF
        self.M, self.W = self.gui + MODV, self.gui + MODV + 0x5B0
        self.mb = self.e.r32(0x38800F70) & 0xFFFFFFFF
        self.j3 = self.e.r32(self.mb + 0x56800 + 0x3E104) & 0xFFFFFFFF
        self.attaches = []
        self.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: self.attaches.append(
            (uc_.reg_read(UC_ARM_REG_R1), uc_.reg_read(UC_ARM_REG_R2) & 0xFFFF)), begin=0x0804E890, end=0x0804E890)
        self.eng = [0]
        self.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: self.eng.__setitem__(0, uc_.reg_read(UC_ARM_REG_R0)),
                         begin=self.e.sym["duck_block"] & ~1, end=self.e.sym["duck_block"] & ~1)
        self.posts = []
        self.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: self.posts.append(
            struct.unpack("<HHIHHiii", bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R1), 24)))), begin=0x080AED14, end=0x080AED14)

    def project(self, pads, mods):
        x = self.booted.decode()
        for (r, c), f in pads.items():
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
            ms = "".join(f"{m.group(1)}{line}\n" for line in mods.get((r, c), []))
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n'
                                      f'{m.group(1)}<params {m.group(2)}/>\n{ms}')
        return x.encode()

    def load(self, xml):
        self.posts.clear()
        assert self.s.request_load(xml)[0]
        for k in range(60):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes

    def save(self):
        self.s.call(0x08090704, self.e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)
        return self.s.save_project()

    def engine(self):
        if not self.eng[0]:
            self.s.step(gui=False)
        return self.eng[0] & 0xFFFFFFFF

    def mods(self, r, c):
        cl = APP + 0x1840 + r * 0xF0 + c * 0x30
        p, n = self.e.r32(cl + 0x10) & 0xFFFFFFFF, self.e.r16(cl + 0x14)
        return sorted(struct.unpack("<iHHh", bytes(self.uc.mem_read(p + 12 * i, 10))) for i in range(n))

    def play(self, hits, n, sample=None):
        """n blocks; hits {block: [(row, col)]}; -> per block output hash (and sample(k) per block)"""
        out, rec = [], []
        for k in range(n):
            for rc in hits.get(k, []):
                self.s.pad_msg(0x42, rc[0], rc[1], 60, 100)
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes
            out.append(hashlib.sha1(self.s.out()).hexdigest()[:16])
            if sample:
                rec.append(sample(k))
        return out, rec

    def env(self, s, p):
        return self.e.r32(self.mb + 0x56E00 + 24 + 12 * (16 * s + p) + 4) & 0xFFFFFFFF

    def glob(self, s):
        return self.e.r32(self.engine() + VALUE_OFF[s]) & 0xFFFFFFFF

    # ---- the MOD page (as test_seqpage.py drives it)
    def tcall(self, fn, *args, count=60_000_000):
        s, uc_ = self.s, self.uc
        saved = uc_.context_save()
        uc_.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc_.reg_write(reg, v & 0xFFFFFFFF)
        uc_.reg_write(UC_ARM_REG_SP, (uc_.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc_.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc_.emu_start(pc | 1, RET, count=count)
            s.running = None
            pc = uc_.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc_.context_save()
            assert s.audio_block(), s.b.crashes
            uc_.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        r = uc_.reg_read(UC_ARM_REG_R0)
        uc_.context_restore(saved)
        return r

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def vmsg(self, off, mid, c=0, d=0):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", mid, 0, TAG_MSG, 0, 0, c, d, 0))
        vt = self.e.r32(self.M) & 0xFFFFFFFF
        r = self.tcall(self.e.r32(vt + off) & 0xFFFFFFFE, self.M, SCRATCH + 0x7C0)
        self.steps(4)
        return r

    def open(self, target):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, 0))
        self.tcall(0x0809EAEC, APP, 0x13, target, 0)
        self.steps(4)
        self.uc.mem_write(self.M + 0x9E50, struct.pack("<H", target))
        self.vmsg(0x34, 0x66)

    def rows(self):
        n = self.e.r32(self.W + L_COUNT)
        out = []
        for i in range(n):
            pid = self.e.r16(self.W + i * ROW + ROW_ID)
            out.append((pid, None if pid == 0x52 else self.e.r32(self.W + i * ROW + ROW_VAL)))
        return out

    def turn(self, row, value):
        for o in (L_ROW, L_SEL):
            self.uc.mem_write(self.W + o, struct.pack("<I", row))
        self.vmsg(0x30, 0x3C, value, self.e.r16(self.W + row * ROW + ROW_ID))

    def learn(self, row):
        for o in (L_ROW, L_SEL):
            self.uc.mem_write(self.W + o, struct.pack("<I", row))
        self.posts.clear()
        self.vmsg(0x30, 2, 0x13C)
        return [(p[0], p[5], p[6]) for p in self.posts if p[0] in (0x13B, 0x13C)]

    def reg(self, pid):
        r = self.e.r32(0x2401F4FC) & 0xFFFFFFFF
        _, typ, label, tab, n = struct.unpack("<HBxIII", bytes(self.uc.mem_read(r + pid * 28, 16)))
        st = lambda a: bytes(self.uc.mem_read(a, 16)).split(b"\0")[0].decode()
        return typ, st(label) if label else "", [st(self.e.r32(tab + 4 * i) & 0xFFFFFFFF) for i in range(n)] if tab else []


ALL = {(0, 0): "z.wav", (1, 1): "z.wav", (0, 1): "s1.wav", (0, 2): "z.wav", (2, 3): "z.wav"}
HITS_REF = {0: [(0, 1)], 5: [(0, 0)], 60: [(0, 0)], 61: [(0, 0)], 150: [(0, 0)]}
HITS_NEW = {k: [(1, 1) if rc == (0, 0) else rc for rc in v] for k, v in HITS_REF.items()}
NB = 240

# ---- an old project (pad 1's shapes only), bank 2 live: the reference
A = Unit(True)
dpa = A.mb + 0x56E00
A.uc.mem_write(dpa, b"\xa5" * 0x318)
ticked = []
if A.e.sym.get("dp_tick"):
    A.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, s, _: ticked.append(a), begin=A.e.sym["dp_tick"] & ~1, end=A.e.sym["dp_tick"] & ~1)
xml_old = A.project(ALL, {(0, 1): [MS("gaindb", "mod4", 0, -1000)], (0, 2): OLD02})
A.attaches.clear()
A.load(xml_old)
att_old = sorted(set(A.attaches))
ref_out, ref_vals = A.play(HITS_REF, NB, lambda k: A.glob(0))
check("old project (mod4 / mod1 / mod2 / mod3): loaded as stock's codes", A.mods(0, 1) == [(-1000, 0x12, 4, 0)] and
      A.mods(0, 2) == sorted([(-800, 0xF, 4, 0), (600, 0x10, 0xC8, 1), (-500, 0x11, 4, 2)]), (A.mods(0, 1), A.mods(0, 2)))
check("...the engine attaches stock's global objects only (engine + 0xd600 / 0xd72c / 0xd6c8 / 0xd664)",
      {o - A.engine() for o, _ in att_old} <= set(GLOBAL_OBJ.values()) and len(att_old) >= 4, [(hex(o), c) for o, c in att_old])
check("...never reaches the new code: the summary word 0, the envelopes never worked out, master.c's block where they "
      "go untouched", A.e.r32(A.j3 + 0x4210 + 972) == 0 and not ticked and bytes(A.uc.mem_read(dpa, 0x318)) == b"\xa5" * 0x318,
      (A.e.r32(A.j3 + 0x4210 + 972), len(ticked)))
ran, one, xs = A.save()
t = xs.decode()
check("...saved as before: src=\"mod4\" / \"mod1\" / \"mod2\" / \"mod3\"",
      ran and one and all(f'src="{n}"' in t for n in ("mod4", "mod1", "mod2", "mod3")) and "p" not in
      "".join(re.findall(r'src="(mod[^"]*)"', t)), re.findall(r'<modsource[^>]*>', t))
moved = sum(1 for v in ref_vals if v)

# ---- the same project ducked by pad 6
B = Unit(True)
xml_new = B.project(ALL, {(0, 1): [MS("gaindb", "mod4p6", 0, -1000)], (0, 2): OLD02})
B.attaches.clear()
B.load(xml_new)
envo = B.mb + 0x56E00 + 24 + 12 * 5
check("mod4p6 loads as pad 6's EXP1 (0x1005); the engine attaches pad 6's own envelope on pad (0,1), stock's objects "
      "for pad 1's slots", B.mods(0, 1) == [(-1000, 0x1005, 4, 0)] and (envo, 0x0001) in B.attaches and
      {o - B.engine() for o, c in B.attaches if o != envo} <= set(GLOBAL_OBJ.values()),
      (B.mods(0, 1), [(hex(o), c) for o, c in sorted(set(B.attaches))]))
new_out, new_vals = B.play(HITS_NEW, NB, lambda k: B.env(0, 5))
bad = [k for k in range(NB) if new_out[k] != ref_out[k]]
check(f"pad 6 triggers exactly as pad 1: the output bytes of all {NB} blocks equal the pad-1 project's (pad 1's EXP1 off "
      f"rest in {moved} of them)", not bad and moved > 60, bad[:5])
check("...pad 6's envelope equals pad 1's EXP1 block for block, bit for bit; pad 1's own stays at rest",
      new_vals == ref_vals and B.glob(0) == 0, [(k, hex(a), hex(b)) for k, (a, b) in enumerate(zip(new_vals, ref_vals)) if a != b][:4])

# ---- several slots, several pads, the slot's own pad
xml_multi = B.project(ALL, {(0, 1): [MS("gaindb", "mod4p6", 0, -1000), MS("dualfilcutoff", "mod2p2", 1, 700),
                                     MS("gaindb", "mod4", 2, -300)],
                            (0, 2): [MS("gaindb", "mod1p3", 0, -900), MS("res", "mod3p12", 1, -400)]})
B.attaches.clear()
B.load(xml_multi)
want = {(0, 5): 0x0001, (2, 1): 0x0001, (3, 2): 0x0002, (1, 11): 0x0002}
got = set(B.attaches)
check("several slots: (0,1) EXP1 pad 6, PUMP pad 2 (its own pad), EXP1 pad 1; (0,2) LINR pad 3 (its own), EXP2 pad 12: "
      "each its own envelope attached to its cell, pad 1's slot stock's object",
      B.mods(0, 1) == sorted([(-1000, 0x1005, 4, 0), (700, 0x1021, 0xC8, 1), (-300, 0x12, 4, 2)]) and
      B.mods(0, 2) == sorted([(-900, 0x1032, 4, 0), (-400, 0x101B, 0x11, 1)]) and
      all((B.mb + 0x56E00 + 24 + 12 * (16 * s + p), c) in got for (s, p), c in want.items()) and
      (B.engine() + 0xD600, 0x0001) in got, (B.mods(0, 1), B.mods(0, 2), [(hex(o), c) for o, c in sorted(got)]))
B.play({}, 120)                                     # pad 6's envelope back at rest
used = [(0, 5), (2, 1), (3, 2), (1, 11)]
seen = []
for rc, sp in (((1, 1), (0, 5)), ((0, 1), (2, 1)), ((0, 2), (3, 2)), ((2, 3), (1, 11))):
    B.play({0: [rc]}, 2)
    seen.append((sp, [x for x in used if B.env(*x)]))
    B.play({}, 200)                                 # the longest (EXP2: 500 ms) back at rest
check("...each moves when its own pad starts a voice and only then (pad 6, pad 2 = (0,1) itself, pad 3 = (0,2) itself, "
      "pad 12); pad 1's EXP1 stays at rest", all(m == [sp] for sp, m in seen) and B.glob(0) == 0, seen)
_, pair = B.play({0: [(0, 0), (1, 1)]}, 100, lambda k: (B.env(0, 5), B.glob(0)))
check("...pad 6 hit together with pad 1: pad 6's EXP1 equals pad 1's EXP1 bit for bit, block for block",
      all(a == b for a, b in pair) and any(a for a, _ in pair), pair[:3])
ran, one, x1 = B.save()
t = x1.decode()
check("saved: src=\"mod4p6\" / \"mod2p2\" / \"mod4\" / \"mod1p3\" / \"mod3p12\" with their Amounts",
      ran and one and all(s in t for s in (MS("gaindb", "mod4p6", 0, -1000), MS("dualfilcutoff", "mod2p2", 1, 700),
                                         MS("gaindb", "mod4", 2, -300), MS("gaindb", "mod1p3", 0, -900),
                                         MS("res", "mod3p12", 1, -400))), re.findall(r'<modsource[^>]*>', t))
before = (B.mods(0, 1), B.mods(0, 2))
B.load(x1)
_, _, x2 = B.save()
check("load -> save again: the same slots and a byte-identical preset.xml", (B.mods(0, 1), B.mods(0, 2)) == before and
      x2 == x1, ((B.mods(0, 1), B.mods(0, 2)), before, len(x1), len(x2)))

# ---- the MOD page (pad (0,0), target Res)
xml_ui = B.project({(0, 0): "s1.wav"}, {(0, 0): [MS("res", "mod4p6", 0, 500), MS("res", "lfo2", 1, -300),
                                                 MS("res", "mod1", 2, 700)]})
B.load(xml_ui)
sl_of = lambda k, r=0, c=0, tg=RES: next(((a, s) for a, s, d, sl in B.mods(r, c) if d == tg and sl == k), None)
tab = B.e.r32(0x080B7B00) & 0xFFFFFFFF
codes = list(struct.unpack("<%dH" % B.e.r8(0x080B7994), bytes(B.uc.mem_read(tab, 2 * B.e.r8(0x080B7994)))))
LR_ROW = 7
idx = lambda c: codes.index(c) + 2 * (codes.index(c) >= LR_ROW)   # a pad's page lists LIVE REC at LR_ROW, then SCRIPT
EXP1, EXP2, PUMP, LINR, LFO2, LFO = idx(0x12), idx(0x11), idx(0x10), idx(0xF), idx(5), idx(4)
B.open(RES)
check("the Pad row is a registry list: 'Pad:' 1 .. 16", B.reg(P_MODPAD) == (5, "Pad:", [str(i) for i in range(1, 17)]),
      B.reg(P_MODPAD))
r0 = B.rows()
check("slot 0 EXP1 on pad 6: Source, Pad 6, Amount; slot 1 LFO2: no Pad row; slot 2 LINR (pad 1's code): Pad 1",
      r0 == [(0x53, EXP1), (P_MODPAD, 5), (0x52, None), (0x53, LFO2), (0x52, None), (0x53, LINR), (P_MODPAD, 0), (0x52, None)], r0)
B.turn(1, 10)
check("Pad 6 -> 11: the slot's code 0x100a, Amount kept, the page refreshed, the row kept",
      sl_of(0) == (500, 0x100A) and B.rows()[1] == (P_MODPAD, 10) and B.e.r32(B.W + L_ROW) == 1, (sl_of(0), B.rows()))
B.turn(1, 0)
check("Pad -> 1: stock's own EXP1 code 0x12 (the Pad row stays, showing 1)",
      sl_of(0) == (500, 0x12) and B.rows()[1] == (P_MODPAD, 0), (sl_of(0), B.rows()))
B.turn(1, 5)
B.turn(0, EXP1)
check("EXP1 picked again on Source (pad 6): nothing changes", sl_of(0) == (500, 0x1005) and B.rows()[1] == (P_MODPAD, 5),
      (sl_of(0), B.rows()))
res_shape = []
for sh, row in ((1, EXP2), (2, PUMP), (3, LINR), (0, EXP1)):
    B.turn(0, row)
    res_shape.append((sl_of(0), B.rows()[:2]))
check("another duck shape keeps the pad: EXP2 0x1015, PUMP 0x1025, LINR 0x1035, EXP1 0x1005 (Source shows it, Pad 6)",
      res_shape == [((500, 0x1005 | sh << 4), [(0x53, row), (P_MODPAD, 5)])
                    for sh, row in ((1, EXP2), (2, PUMP), (3, LINR), (0, EXP1))], res_shape)
B.turn(6, 15)
check("slot 2's Pad (LINR) -> 16: 0x103f, slots 0 and 1 untouched", sl_of(2) == (700, 0x103F) and sl_of(0) == (500, 0x1005)
      and sl_of(1) == (-300, 5), B.mods(0, 0))
B.turn(7, 900)
check("slot 2's Amount (row 7, not stock's row 7): 900, the others untouched",
      sl_of(2) == (900, 0x103F) and sl_of(0) == (500, 0x1005) and sl_of(1) == (-300, 5), B.mods(0, 0))
B.turn(3, EXP1)
check("slot 1 LFO2 -> EXP1: stock's code 0x12, its Pad row appears showing 1",
      sl_of(1) == (-300, 0x12) and B.rows()[3:6] == [(0x53, EXP1), (P_MODPAD, 0), (0x52, None)], (sl_of(1), B.rows()))
lrn = (B.learn(1), B.learn(1), B.learn(0), B.learn(0), B.learn(7), B.learn(7))
check("Learn on slot 0's Pad row = Learn on its Source row (stock's 0x13b names slot 0); on slot 2's Pad row: slot 2",
      lrn[0] == lrn[2] and lrn[1] == lrn[3] and any(p[0] == 0x13B and p[2] == 0 for p in lrn[0]) and
      any(p[0] == 0x13B and p[2] == 2 for p in lrn[4]), lrn)
B.turn(0, LFO)
check("slot 0 -> LFO: code 4, its Pad row gone", sl_of(0) == (500, 4) and B.rows()[:2] == [(0x53, LFO), (0x52, None)],
      (sl_of(0), B.rows()))
B.open(P_FX1)
B.turn(0, EXP1)
check("an FX send's page (FX 1): EXP1 picked, stock's code 0x12, no Pad row (nothing reads EXP on a send)",
      (sl_of(0, tg=P_FX1) or (0, 0))[1] == 0x12 and P_MODPAD not in [i for i, _ in B.rows()], (sl_of(0, tg=P_FX1), B.rows()))


# the refresh's cost (message 0x66: stock's handler, then our list): a Pad row on each slot against a Seq row on each slot
# (2.6's MOD SEQ page with the same rows), the same build. Our part (the refresh less stock's handler) no dearer
def refresh_cost():
    st = {"all": 0, "stock": 0, "ret": None}

    def hk(uc_, a_, sz, _):
        if B.s.running != "gui":
            return
        st["all"] += 1
        if st["ret"] is None:
            if a_ == 0x080B7878:
                st["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
                st["stock"] += 1
        elif a_ == st["ret"]:
            st["ret"] = None
        else:
            st["stock"] += 1
    h_ = B.uc.hook_add(UC_HOOK_CODE, hk)
    B.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x66, 0, TAG_MSG, 0, 0, 0, 0, 0))
    vt_ = B.e.r32(B.M) & 0xFFFFFFFF
    B.tcall(B.e.r32(vt_ + 0x34) & 0xFFFFFFFE, B.M, SCRATCH + 0x7C0)
    B.uc.hook_del(h_)
    return st["all"], st["all"] - st["stock"]


rc = {}
for nm_, srcs in (("pad", ["mod4p6", "mod2", "mod1p16"]), ("seq", ["seq3g2", "seq5g0", "seq9g1"])):
    B.load(B.project({(0, 0): "s1.wav"}, {(0, 0): [MS("res", x_, k_, 500) for k_, x_ in enumerate(srcs)]}))
    B.open(RES)
    rc[nm_] = refresh_cost() + ([i for i, _ in B.rows()],)
print(f"     refresh (0x66): three Pad rows {rc['pad'][0]} (ours {rc['pad'][1]}), three Seq rows {rc['seq'][0]} (ours "
      f"{rc['seq'][1]})")
check("refresh cost: a page with a Pad row on each slot (EXP1 pad 6, PUMP, LINR pad 16): our part (the refresh less stock's "
      "handler) no dearer than on the same page with a Seq row on each slot (2.6's MOD SEQ page, the same rows)",
      rc["pad"][2] == [0x53, P_MODPAD, 0x52] * 3 and rc["seq"][2] == [0x53, 0x1F2, 0x52] * 3 and
      rc["pad"][1] <= rc["seq"][1], rc)

# the Pad row's id: free in stock and in ours (test_liverec_ui.py's rule for the Take rows)
stock_ids = {int(x, 16) for x in open("research/stock_param_ids.txt").read().splitlines() if x and not x.startswith("#")}
_pid = open("tests/whole/test_param_ids.py").read()
_g = {"__name__": "pid", "__file__": __file__}
exec(compile(_pid[:_pid.index("ours = [")], "test_param_ids_head", "exec"), _g)
ours_ids = {i for ids in _g["per"].values() for i in ids}
lits = {}
for f in paths.sources():
    for xx in re.findall(r"\b0x(1[0-9a-fA-F]{2})u?\b", open(f).read()):
        lits.setdefault(int(xx, 16), set()).add(f)
m = re.search(r"#define P_MODPAD (0x[0-9a-fA-F]+)u", open("src/seqs/seqpage.c").read())
pid = int(m.group(1), 16) if m else None
check(f"the Pad row's registry id {pid and hex(pid)}: below 0x1f4, no stock registration, none of ours, not a Take or Gate "
      "id, no other 0x1xx literal in src/ but seqpage.c's",
      pid == P_MODPAD and pid < 0x1F4 and pid not in stock_ids and pid not in ours_ids and pid not in (0x102, 0x103, 0x105)
      and not 0x1C2 <= pid <= 0x1C6 and lits.get(pid, set()) <= {"src/seqs/seqpage.c"}, (pid, lits.get(pid)))

# ---- bank 2 erased: 2.6
C = Unit(False)
C.load(C.project(ALL, {(0, 1): [MS("gaindb", "mod4p6", 0, -1000)], (0, 2): OLD02}))
check("no bank 2: the loader drops mod4p6 (stock: an unknown name), pad 1's names load as 2.6",
      C.mods(0, 1) == [] and C.mods(0, 2) == sorted([(-800, 0xF, 4, 0), (600, 0x10, 0xC8, 1), (-500, 0x11, 4, 2)]),
      (C.mods(0, 1), C.mods(0, 2)))
C.load(C.project({(0, 0): "s1.wav"}, {(0, 0): [MS("res", "mod4", 0, 500), MS("res", "lfo2", 1, -300)]}))
C.open(RES)
check("no bank 2: the MOD page is stock's (vtable 0x080f0fec), six rows, no Pad row for EXP1",
      C.e.r32(C.M) & 0xFFFFFFFF == MOD_VT and [i for i, _ in C.rows()] == [0x53, 0x52] * 3, (hex(C.e.r32(C.M) & 0xFFFFFFFF), C.rows()))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
