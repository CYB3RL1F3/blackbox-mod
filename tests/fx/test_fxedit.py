"""2.6: an FX setting changed while the effect sounds no longer clicks, cuts or drops the sound (patched image under
Unicorn, FZ + DN set as on the unit). Each check below was a click, a cut or a dropout on the 2.6 tree before (the base):
 1 F1 FX OUT Low Cut (fxout.c, fx34.c): a cut-off detent kept the filter's state (stock's Cutoff keeps it; only its
   on / off starts from rest). DLY OUT / RVB OUT through fxout_run, CRSH OUT through fx34_mix_b2 (FX 3's wet).
 2 F4 Room Size (fx2_room.c): the lines' read points glide (a ring of 4096 a line, read len back): no crackle while
   Size turns; while it holds, the wet bit for bit the base's (pinned digests), at no more instructions.
 3 F3 Reverb Type Plate <-> Room (fx2_room.c rv_core_b2, fxtype_thunk.S): the old Type fades out over a block, the 12
   lines are cleared over the next two (no 208 KB clear inside one block), then the new Type starts.
 4 F2 Delay Type (fx34.c dly_type_b2 / fx34_mix_b2, fxtype_thunk.S): a change that clears the three lines plays the old
   Type one more block, faded out, instead of cutting it dead.
 5 F5 Compressor Limit (compm.c, comp.c clip_stage, smash.c): a fresh Limit plays the undelayed input until its look-ahead
   line is full (no 72-frame dropout); leaving it for another model, Off, Stock or Smash splices its last 72 frames in.
 6 F6 Prism Vibrato / Cassette (prism.c): a line started empty fades in from the dry signal (no Out 1 dropout); a switch
   among Doubler / Vibrato / Pitch keeps the Motion line. F7 Prism Space: the old effect fades out over a block.
 7 Without bank 2: fx_type is stock's settings lookup (registers as the caller left them), clip_stage runs no bank 2.
Steady state (no edit): outputs pinned to the base's digests, and instructions per block against ceilings (base + the
measured cost of the new checks, each well under 300).
NOT run: cycles, caches, DMA (instructions only); the GUI (these are audio-side steps)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, math, os, struct
os.environ.setdefault("BANK2_NEW", "1")
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_S0
from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
PIN = os.environ.get("FXEDIT_PIN") == "1"            # print the digests / costs instead of checking them (to pin a base)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def pinned(name, got, want, ceil=None):
    """a pinned base value: a digest to equal, or (ceil) an instruction count to stay under"""
    if PIN:
        print(f"PIN {name} {got}")
    elif ceil is None:
        check(f"{name}: bit for bit the base's ({got})", got == want, (got, want))
    else:
        check(f"{name}: {got:,} instructions a block <= {ceil:,} (base {want:,})", got <= ceil, (got, want))


class Rig:
    """an Emu with FZ + DN, an instruction counter and (optionally) master.c's block with the J3 block in it"""
    def __init__(self, j3=True):
        e = self.e = Emu(IMG, "out/cave.elf")
        e.uc.reg_write(UC_ARM_REG_FPSCR, e.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
        e.uc.mem_map(0x38800000, 0x1000)
        e.uc.mem_map(0x58024000, 0x1000)
        e.uc.mem_map(0xC0000000, 0x800000)
        self.MB, self.J3 = 0xC0600000, 0xC0700000
        if j3:
            e.w32(0x580244E0, 1 << 28)                   # backup SRAM's clock (master_block_b2 asks)
            e.w32(0x38800F70, self.MB)
            e.w32(0x38800F74, self.MB ^ 0x5052534D)
            e.w32(self.MB + 0x56800 + 0x3E104, self.J3)
        self.n, self.on, self.cache, self.md = 0, False, {}, Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        e.uc.hook_add(UC_HOOK_BLOCK, self._blk)

    def _blk(self, uc, addr, size, _):
        if self.on:
            c = self.cache.get((addr, size))
            if c is None:
                c = self.cache[(addr, size)] = sum(1 for _ in self.md.disasm(bytes(uc.mem_read(addr, size)), addr))
            self.n += c

    def call(self, *a, **kw):
        self.n, self.on = 0, True
        try:
            self.e.call(*a, **kw)
        finally:
            self.on = False
        return self.n


def f32s(e, a, n):
    return list(struct.unpack(f"<{n}f", e.uc.mem_read(a, 4 * n)))


def wf(e, a, xs):
    e.uc.mem_write(a, struct.pack(f"<{len(xs)}f", *xs))


def steps(x):
    return [abs(x[i] - x[i - 1]) for i in range(1, len(x))]


def d4(x):
    return [x[i] - 4 * x[i - 1] + 6 * x[i - 2] - 4 * x[i - 3] + x[i - 4] for i in range(4, len(x))]


def digest(xs):
    return hashlib.sha256(struct.pack(f"<{len(xs)}f", *xs)).hexdigest()[:16]


BASE = {   # the base tree's (2.6 before these steps) digests and instructions a block, this file's scenarios (FXEDIT_PIN=1)
    "fxout_cost": 103,
    "room_500_0": "d3dfa90fec0db745", "room_230_0": "bf93b98167ca4d5b", "room_870_0": "23bc4bed3a37722f",
    "room_500_300": "c4d4b759ffc1988c", "room_230_300": "2167170f7d0121da", "room_870_300": "b70c50ac085d433c",
    "room_cost": 146391,
    "plate": "84326a1b319bffe7", "plate_cost": 47105,
    "dly_0": "571b0fa5c5f4e85d", "dly_cost_0": 1290, "dly_2": "3ddc9464ad7d70bc", "dly_cost_2": 7381,
    "comp_0": "337f7f087c7798ab", "comp_cost_0": 270, "comp_1": "337f7f087c7798ab", "comp_cost_1": 291,
    "comp_2": "7539e3d6878ff96b", "comp_cost_2": 14668, "comp_6": "0b69ad329c50255b", "comp_cost_6": 16189,
    "comp_7": "85b20b03417b1e7c", "comp_cost_7": 66235,
    "prism": "413e1526f332c160", "prism_cost": 58166,
    "prism_fill_100": "64a3c9d00e47de2d", "prism_fill_020": "843e4e55c8a1f4ea", "prism_fill_122": "d0e082b86176185f",
}


def base(name):
    return BASE.get(name)


# ===================================================================== 1. F1 FX OUT Low Cut
r = Rig(j3=False)
e = r.e
e.uc.mem_map(0x30000000, 0x20000)
STORE, ARR, BL, BR = 0x30000000, 0x30000100, 0x30001000, 0x30001400
N = 128


def lc_store(cut, level=0):
    items = [(0x149, level), (0x14A, cut)]
    e.uc.mem_write(ARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in items))
    e.w32(STORE + 4, ARR)
    e.uc.mem_write(STORE + 10, struct.pack("<H", len(items)))


def lowcut_run(a, b, which):
    e.uc.mem_write(0x38800A60, b"\0" * 0x40)
    out, cost = [], 0
    for k in range(30):
        lc_store(a if k < 20 else b)
        x = [0.35 * math.sin(2 * math.pi * 60 * (k * N + i) / 48000) + 0.2 * math.sin(2 * math.pi * 220 * (k * N + i) / 48000 + 1)
             for i in range(N)]
        wf(e, BL, x)
        wf(e, BR, x)
        e.w32(STACK, N)
        c = r.call("fxout_run", which, STORE, BL, BR)
        cost = c if k == 15 else cost
        out += f32s(e, BL, N)
    d = d4(out)
    return max(abs(v) for v in d[20 * N - 10:20 * N + 2]), max(abs(v) for v in d[8 * N:19 * N]), cost


def lowcut_seq(seq, which, zero_at=None):
    """fxout_run over len(seq) blocks, block k at Low Cut entry seq[k]; zero_at: the state block cleared before that
    block (the reference: the filter from rest there)"""
    e.uc.mem_write(0x38800A60, b"\0" * 0x40)
    out = []
    for k, cut in enumerate(seq):
        if k == zero_at:
            e.uc.mem_write(0x38800A60, b"\0" * 0x40)
        lc_store(cut)
        x = [0.35 * math.sin(2 * math.pi * 60 * (k * N + i) / 48000) + 0.2 * math.sin(2 * math.pi * 220 * (k * N + i) / 48000 + 1)
             for i in range(N)]
        wf(e, BL, x)
        wf(e, BR, [0.8 * v for v in x])
        e.w32(STACK, N)
        r.call("fxout_run", which, STORE, BL, BR)
        out += f32s(e, BL, N) + f32s(e, BR, N)
    return out


NAMES = ["Off", "30", "60", "100", "150", "200", "300", "400", "600"]
for which, tag in ((0, "DLY OUT"), (1, "RVB OUT")):
    bursts = [lowcut_run(a, b, which)[0] for a, b in ((2, 3), (3, 4), (7, 8))]
    check(f"F1 {tag} Low Cut: a cut-off detent (60->100, 100->150, 400->600 Hz) while the wet sounds, the state carried on: "
          f"bursts (largest 4th difference) {', '.join(f'{v:.4f}' for v in bursts)} (base 0.47 .. 0.74, the state cleared)",
          max(bursts) < 0.02, bursts)
burst_off, steady, _ = lowcut_run(3, 0, 0)
burst_on, steady2, cost = lowcut_run(0, 3, 0)
check(f"F1 Low Cut on / off: as before (stock's own filter on / off starts from rest): Off -> 100 Hz small "
      f"({burst_on:.4f}), 100 Hz -> Off the unfiltered wet at once ({burst_off:.3f})", burst_on < 0.01 and burst_off > 0.3,
      (burst_on, burst_off))
pinned("F1 cost: fxout_run, Low Cut 100 Hz held", cost, base("fxout_cost"), (base("fxout_cost") or 0) + 0)
ONOFF = ([3] * 10 + [0] * 5 + [3] * 15, [0] * 15 + [3] * 15)    # On -> Off -> On, and Off -> On: the same from block 15
for which, tag in ((0, "DLY OUT"), (1, "RVB OUT")):
    x, y = (lowcut_seq(s, which) for s in ONOFF)
    check(f"F1 {tag} Low Cut 100 Hz -> Off (5 blocks) -> 100 Hz: back on from rest, as stock (L and R bit for bit an "
          f"Off -> 100 Hz run's)", x[15 * 2 * N:] == y[15 * 2 * N:] and max(abs(v) for v in x) > 0.1)
for which, tag in ((0, "DLY OUT"), (1, "RVB OUT")):
    for a, b in ((2, 3), (7, 8)):
        seq = [a] * 20 + [b] * 10
        kept = lowcut_seq(seq, which)                    # bank 2 live: the detent keeps the state
        e.uc.mem_write(0x2405FFD0, bytes(4))             # the meter not up: b2_live() says no (no bank 2)
        x, ref = lowcut_seq(seq, which), lowcut_seq(seq, which, zero_at=20)
        e.meter_up()
        check(f"F1 without bank 2: {tag} Low Cut {NAMES[a]} -> {NAMES[b]} Hz starts from rest, as before (rule 12: "
              f"bit for bit a run cleared at the detent)", x == ref and x != kept)
del r, e

# CRSH OUT: FX 3's wet (the crusher at Bits 16, Crush / Drive / Gain 0: its input bit for bit) through fx34.c's OUT stage,
# a pad's send into FX 3 then the reverb's return (fx34_mix_b2 tags pad / 2), Out 1's bus from stock's bus lookup
r = Rig()
e = r.e
e.uc.mem_map(0x20000000, 0x20000)                        # DTCM: FX 3 / FX 4's buses (fx34.h FX34_BUS)
e.uc.mem_map(0x30000000, 0x10000)
APPFX3 = 0x24020088 + 0x2FC0 + 3 * 0x18
SARR, PADOBJ, PADBUS, PADL, SCR, SCRL, O1, O1L, O1R, RET2 = (0x30000000, 0x30001000, 0x30001100, 0x30001200, 0x30001600,
                                                           0x30001700, 0x30002000, 0x30002100, 0x30002500, 0x30003000)
e.stub(0x0805F37C, value=O1)


def fbus(a, l, rr, silent=0):
    e.uc.mem_write(a, struct.pack("<IIIIBB", N, N, l, rr, silent, 1))


def fx3_store(cut):
    items = [(0x166, 16), (0x167, 0), (0x168, 0), (0x169, 0), (0x149, 0), (0x14A, cut), (0x148, 0), (0x14B, 15)]
    e.uc.mem_write(SARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in items))
    e.w32(APPFX3 + 4, SARR)
    e.uc.mem_write(APPFX3 + 10, struct.pack("<HH", len(items), 16))


e.uc.mem_write(PADOBJ + 0x18, bytes(4))                  # pad (0, 0) of bank 0
fbus(RET2, SCRL, SCRL, 1)
fx3_store(0)
fbus(SCR, SCRL, SCRL)
e.call("fx34_mix_b2", SCR, RET2, 1, 0)                   # FX 3 / FX 4's state started (its magic)
j3 = bytes(e.uc.mem_read(r.J3, 0x8000))
F34 = r.J3 + j3.index(struct.pack("<I", 0x34335846))
e.w32(F34 + 4, 1)                                        # pad 0 sends to FX 3 ...
e.uc.mem_write(F34 + 8, struct.pack("<f", 1.0))          # ... at gain 1


def crsh_run(a, b):
    out = []
    for k in range(30):
        fx3_store(a if k < 20 else b)
        x = [0.35 * math.sin(2 * math.pi * 60 * (k * N + i) / 48000) + 0.2 * math.sin(2 * math.pi * 220 * (k * N + i) / 48000 + 1)
             for i in range(N)]
        wf(e, PADL, x)
        fbus(PADBUS, PADL, PADL)
        fbus(SCR, SCRL, SCRL)
        e.call("fx34_mix_b2", SCR, PADBUS, PADOBJ, 0)
        e.uc.mem_write(O1L, b"\0" * 8 * N)
        fbus(O1, O1L, O1R)
        e.call("fx34_mix_b2", O1, RET2, 2, 0x30004000)
        out += f32s(e, O1L, N)
    d = d4(out)
    return max(abs(v) for v in d[20 * N - 10:20 * N + 2]), max(abs(v) for v in d[8 * N:19 * N]), out


def crsh_seq(seq):
    out = []
    for k, cut in enumerate(seq):
        fx3_store(cut)
        x = [0.35 * math.sin(2 * math.pi * 60 * (k * N + i) / 48000) + 0.2 * math.sin(2 * math.pi * 220 * (k * N + i) / 48000 + 1)
             for i in range(N)]
        wf(e, PADL, x)
        fbus(PADBUS, PADL, PADL)
        fbus(SCR, SCRL, SCRL)
        e.call("fx34_mix_b2", SCR, PADBUS, PADOBJ, 0)
        e.uc.mem_write(O1L, b"\0" * 4 * N)
        e.uc.mem_write(O1R, b"\0" * 4 * N)
        fbus(O1, O1L, O1R)
        e.call("fx34_mix_b2", O1, RET2, 2, 0x30004000)
        out += f32s(e, O1L, N) + f32s(e, O1R, N)
    return out


x, y = (crsh_seq(s) for s in ONOFF)
check("F1 CRSH OUT Low Cut 100 Hz -> Off (5 blocks) -> 100 Hz: back on from rest, as stock (L and R bit for bit an "
      "Off -> 100 Hz run's)", x[15 * 2 * N:] == y[15 * 2 * N:] and max(abs(v) for v in x) > 0.1)
bursts = []
for a, b in ((2, 3), (3, 4), (7, 8)):
    burst, steady, out = crsh_run(a, b)
    bursts.append(burst)
check(f"F1 CRSH OUT Low Cut (fx34.c, FX 3's wet): a cut-off detent, the state carried on: bursts "
      f"{', '.join(f'{v:.4f}' for v in bursts)} (base ~0.5, the state cleared)", max(bursts) < 0.02 and max(abs(v) for v in out) > 0.1,
      bursts)
del r, e

# ===================================================================== 2-3. F4 Room Size, F3 Reverb Type
r = Rig()
e = r.e
STATE, POOL, OBJ, APPFX, RARR = 0x24040000, 0xC0000000, 0x24041000, 0x24020088 + 0x2FC0, 0x24042000
IN, OL, OR_ = 0x24043000, 0x24044000, 0x24045000
NR = 160
ALLOC = [POOL]


def alloc():
    n = e.arg(0)
    a = ALLOC[0]
    ALLOC[0] += (n + 15) & ~15
    e.ret(a)


e.stubs[0x080443A8] = alloc


def rv_select(t, size, mod=0):
    rs = {0x1D7: size, 0x1D8: mod, 0x1D9: 500, 0x1DA: 1000}
    data = struct.pack("<HHI", 0x37, 0, 600) + struct.pack("<HHI", 0x198, 0, t) + b"".join(struct.pack("<HHI", k, 0, x) for k, x in rs.items())
    e.uc.mem_write(RARR, data)
    e.w32(APPFX + 0x18 + 4, RARR)
    e.uc.mem_write(APPFX + 0x18 + 10, struct.pack("<H", 2 + len(rs)))
    e.w32(OBJ + 0x18, 3 << 16 | 1 << 8)


RV_R = [None]                                            # the last block's right channel


def rv_block(x):
    wf(e, IN, x)
    e.uc.reg_write(UC_ARM_REG_R4, OBJ)
    e.w32(STACK, NR)
    c = r.call("fx2_core_thunk", STATE, IN, OL, OR_, count=20_000_000)
    RV_R[0] = f32s(e, OR_, NR)
    return f32s(e, OL, NR), c


def rv_reset():
    e.uc.mem_write(0x38800000, b"\0" * 0x1000)
    e.uc.mem_write(r.J3, b"\0" * 0x20000)
    e.w32(0x580244E0, 1 << 28)
    e.w32(0x38800F70, r.MB)
    e.w32(0x38800F74, r.MB ^ 0x5052534D)
    e.uc.mem_write(STATE, b"\0" * 0x200)
    ALLOC[0] = POOL
    e.uc.mem_write(POOL, b"\0" * 0x40000)
    e.call(0x08074D1C, STATE)                           # the plate's constructor: its 12 buffers and its state
    e.uc.mem_write(STATE, struct.pack("<ff", 0.6 * 0.93, 0.3))


def tone(b, on=True, n=NR, fs=29800):
    return [(0.3 * math.sin(2 * math.pi * 300 * (b * n + i) / fs) + 0.3 * math.sin(2 * math.pi * 470 * (b * n + i) / fs))
            if on else 0.0 for i in range(n)]


for mod in (0, 300):
    for size in (500, 230, 870):
        rv_reset()
        out, cost = [], 0
        for b in range(60):
            rv_select(1, size, mod)
            o, c = rv_block(tone(b, b < 40))
            out += o
            cost += c if b >= 10 else 0
        pinned(f"F4 Room held, Size {size // 10} %, Mod {mod // 10} %: 60 blocks of its wet", digest(out), base(f"room_{size}_{mod}"))
        if size == 500 and mod == 300:
            pinned("F4 cost: Room held", cost // 50, base("room_cost"), base("room_cost"))
for step in (10, -10, 50):
    rv_reset()
    out, size = [], 500
    for b in range(80):
        if 50 <= b < 60:
            size += step
        rv_select(1, size)
        out += rv_block(tone(b))[0]
    d = d4(out)
    held, turn = max(abs(v) for v in d[25 * NR:49 * NR]), max(abs(v) for v in d[50 * NR:])
    lim = 8 if abs(step) <= 10 else 25
    check(f"F4 Room Size {step / 10:+.0f} % a block for 10 blocks: the wet's 4th difference x{turn / held:.1f} the held "
          f"run's, under x{lim} (base x120 .. x300: lines resized at once)", turn < lim * held, (turn, held))
rv_reset()
out, ccost = [], 0
for b in range(50):
    rv_select(0, 500)
    o, c = rv_block(tone(b, b < 30))
    out += o
    ccost += c if b >= 10 else 0
pinned("F3 Plate held: 50 blocks of its wet", digest(out), base("plate"))
pinned("F3 cost: Plate held", ccost // 40, base("plate_cost"), (base("plate_cost") or 0) + 120)
for a, b2 in ((0, 1), (1, 0)):
    rv_reset()
    out, outr, cs = [], [], []
    for b in range(56):
        rv_select(a if b < 40 else b2, 500)
        o, c = rv_block(tone(b, b < 36))
        out += o
        outr += RV_R[0]
        cs.append(c)
    st = steps(out)
    steady, at = max(st[30 * NR:39 * NR]), max(st[40 * NR - 2:44 * NR])
    names = ("Plate", "Room")
    check(f"F3 Reverb Type {names[a]} -> {names[b2]} while its tail sounds: the largest step x{at / steady:.1f} the "
          f"tail's own (base x7.8 / x2.3: the tail cut to silence)", at < 1.2 * steady, (at, steady))
    st = steps(outr)
    steady, at = max(st[30 * NR:39 * NR]), max(st[40 * NR - 2:44 * NR])
    check(f"... its right channel too: the largest step x{at / steady:.1f} the tail's own", at < 1.2 * steady and steady > 0,
          (at, steady))
    check(f"... no block clears all 12 lines: the worst switch block {max(cs[40:44]):,} instructions <= a Room block "
          f"{max(cs[30:39] + cs[46:]):,} + 30,000 (base + 53,000)", max(cs[40:44]) <= max(cs[30:39] + cs[46:]) + 30_000, cs[38:46])
    check(f"... the new Type plays from the 4th block on ({names[b2]}), the switch's step word cleared",
          struct.unpack("<I", e.uc.mem_read(0x38800A04, 4))[0] == b2 and (struct.unpack("<I", e.uc.mem_read(0x38800A5C, 4))[0] >> 16) != 0x5253)
del r, e

# ===================================================================== 4. F2 Delay Type
r = Rig()
e = r.e
e.uc.mem_map(0x50003000, 0x1000)
e.uc.mem_map(0x30000000, 0x10000)
OBJ, VT, BUFS, CTX, BUS, DIN = 0x30000000, 0x30001000, 0x30001100, 0x30001200, 0x30001300, 0x30001400
BUSL, BUSR, INL, INR, ARR = 0x30002000, 0x30002400, 0x30002800, 0x30002C00, 0x30003000
DST, DSTL, DSTR = 0x30004000, 0x30004400, 0x30004800
LIVE, LSTATE, FRZ = 0xC0000000, 0xC0200000, 0xC0300000
LINES = ((0x30, LIVE, 192256), (0x4C, LSTATE, 96256), (0x68, FRZ, 192256))
e.w32(OBJ, VT)
e.w32(VT + 0x54, 0x08046A15)
e.w32(OBJ + 0x18, 3 << 16)
e.uc.mem_write(OBJ + 0x1E, struct.pack("<H", 2))
e.uc.mem_write(OBJ + 0x2C, struct.pack("<f", 0.5))
for off, ptr, floats in LINES:
    e.w32(OBJ + off, ptr)
    e.w32(OBJ + off + 0x14, floats)
e.w32(BUFS, CTX)
e.uc.mem_write(CTX + 0x18, struct.pack("<f", 120.0))


def bus(addr, l, rr):
    e.w32(addr, N)
    e.w32(addr + 4, N)
    e.w32(addr + 8, l)
    e.w32(addr + 12, rr)
    e.uc.mem_write(addr + 0x10, b"\x00\x01")


bus(BUS, BUSL, BUSR)
bus(DIN, INL, INR)
tt = [0]


def stock_delay():                                       # the stock delay, stubbed: a steady wet into its bus
    x = [0.4 * math.sin(2 * math.pi * 317 * (tt[0] + i) / 48000) for i in range(N)]
    wf(e, BUSL, x)
    wf(e, BUSR, x)


e.stub(0x080548C8, stock_delay, value=1)
e.stub(0x0804F0D4)
e.stub(0x0804F270, lambda: e.w32(e.arg(2), DIN))
e.stub(0x0805F37C, value=BUS)
DIDS = {"type": 0x197, "fb": 0x38, "mokind": 0x1BF, "morate": 0x1C0, "modepth": 0x1C1, "size": 0x1E3, "recall": 0x1E4}
dparams = {"fb": 500, "mokind": 1, "morate": 400, "modepth": 600, "size": 5, "recall": 400}


def dstore(**kv):
    dparams.update(kv)
    e.uc.mem_write(ARR, b"".join(struct.pack("<HHI", DIDS[k], 0, v) for k, v in dparams.items()))
    e.w32(APPFX + 4, ARR)
    e.uc.mem_write(APPFX + 10, struct.pack("<H", len(dparams)))


def dblock():
    x = [0.2 * math.sin(2 * math.pi * 200 * (tt[0] + i) / 48000) for i in range(N)]
    wf(e, INL, x)
    wf(e, INR, x)
    c = r.call("munchi_process", OBJ, BUFS, count=200_000_000)
    bus(DST, DSTL, DSTR)
    e.uc.mem_write(DSTL, b"\0" * 4 * N)
    e.uc.mem_write(DSTR, b"\0" * 4 * N)
    c += r.call("fx34_mix_b2", DST, BUS, 1, BUFS)        # the delay's return into Out 1, as the engine does after it
    tt[0] += N
    D_R[0] = f32s(e, DSTR, N)
    return f32s(e, DSTL, N), c


D_R = [None]                                             # the last block's right channel


DN = ["Delay", "Munchi", "Motion", "Relapse", "Confetti"]
for a, b in ((0, 1), (0, 3), (2, 1), (0, 2), (0, 0), (2, 2)):
    e.uc.mem_write(0x38800990, bytes(0x70))              # every run from the same start: Motion's state, the J3 block
    e.uc.mem_write(r.J3, bytes(0x8000))
    tt[0] = 0
    e.w32(0x38800B14, 0x4D32 << 16 | (0 if a in (0, 2) else a))
    dstore(type=a)
    out, outr, cs = [], [], []
    for k in range(40):
        if k == 20:
            dstore(type=b)
        o, c = dblock()
        out += o
        outr += D_R[0]
        cs.append(c)
    st = steps(out)
    steady, at = max(st[15 * N:20 * N - 2]), max(st[20 * N - 2:24 * N])
    if a != b and b not in (0, 2):
        check(f"F2 Delay Type {DN[a]} -> {DN[b]} while the repeats sound: the largest step x{at / steady:.1f} the wet's own "
              f"(base x14 .. x24: cut dead), then the lines cleared and {DN[b]} started as before",
              at < 1.2 * steady and (e.r32(0x38800B14) & 0xFFFFFFFF) == (0x4D32 << 16 | b), (at, steady, hex(e.r32(0x38800B14))))
        st = steps(outr)
        steady, at = max(st[15 * N:20 * N - 2]), max(st[20 * N - 2:24 * N])
        check(f"... its right channel too: the largest step x{at / steady:.1f} the wet's own", at < 1.2 * steady and steady > 0,
              (at, steady))
    if a == b:
        pinned(f"F2 Delay {DN[a]} held: 40 blocks of the return", digest(out), base(f"dly_{a}"))
        pinned(f"F2 cost: Delay {DN[a]} held (slot + return)", cs[18], base(f"dly_cost_{a}"), (base(f"dly_cost_{a}") or 0) + 150)
del r, e

# ===================================================================== 5. F5 Compressor Limit
r = Rig()
e = r.e
APP = 0x24020088
CSTORE, CARR = APP + 0x8C90, 0x24070000
COBJ, CVT, CBUFS, CL, CR = 0x24060000, 0x24061000, 0x24050000, 0x24064000, 0x24066000
CIDS = {"comp": 0xB4, "mfx": 0x1DB, "thresh": 0x1D0, "depth": 0x1EA, "smashtime": 0x1EB, "clipper": 0x1B4, "clip": 0x1B5}


def csettings(**kw):
    vals = {v: 0 for v in CIDS.values()}
    vals[0x1EA] = vals[0x1EB] = 500
    vals.update({CIDS[k]: v for k, v in kw.items()})
    rows = sorted(vals.items())
    e.uc.mem_write(CARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in rows))
    e.w32(CSTORE + 4, CARR)
    e.uc.mem_write(CSTORE + 10, struct.pack("<H", len(rows)))


e.stub(0x0804EDDC, lambda: None, value=1)               # stock's compressor, stubbed: Out 1 passes through
e.w32(COBJ, CVT)
e.w32(CVT + 0x54, 0x08046A15)
e.uc.mem_write(COBJ + 0x1E, struct.pack("<H", 3))
e.w32(COBJ + 8, 0)
CBUF = CBUFS + 3 * 0x14 + 0x150E4
ct = [0]


def cblock():
    x = [0.5 * math.sin(2 * math.pi * 440 * (ct[0] + i) / 48000) for i in range(N)]
    ct[0] += N
    wf(e, CL, x)
    wf(e, CR, x)
    e.uc.mem_write(CBUF, struct.pack("<IIIIBB", N, N, CL, CR, 0, 1))
    c = r.call("comp_process", COBJ, CBUFS, count=40_000_000)
    return f32s(e, CL, N), c


CN = ["Off", "Stock", "Glue", "Punch", "Opto", "Squash", "Limit", "Smash"]


def cscenario(a, b, pre=10, post=5):
    csettings(comp=a)
    out, cs = [], []
    for _ in range(pre):
        o, c = cblock()
        out += o
        cs.append(c)
    csettings(comp=b)
    for _ in range(post):
        o, c = cblock()
        out += o
        cs.append(c)
    k = pre * N
    st = steps(out)
    return max(st[(pre - 4) * N:k - 8]), max(st[k - 8:k + 2 * N]), sum(1 for v in out[k:k + 2 * N] if v == 0.0), out, cs


for a in (0, 2, 7):
    steady, worst, zeros, out, cs = cscenario(a, 6)
    check(f"F5 {CN[a]} -> Limit: no Out 1 dropout ({zeros} exact-zero frames after the switch; base 72)", zeros == 0, zeros)
for b in (2, 5, 0, 1, 7):
    steady, worst, zeros, out, cs = cscenario(6, b)
    check(f"F5 Limit -> {CN[b]}: Limit's last 72 frames spliced in, the largest step x{worst / steady:.1f} Limit's own "
          f"(base x7.7 .. x27: a 72-frame jump)", worst < 2.0 * steady, (worst, steady))
for m in (0, 1, 2, 6, 7):
    e.uc.mem_write(0x38800400, bytes(0x280))             # from the same start (a model that comes on starts clean)
    e.uc.mem_write(r.J3, bytes(0x8000))
    ct[0] = 0
    steady, worst, zeros, out, cs = cscenario(m, m)
    pinned(f"F5 {CN[m]} held: blocks 2-14 of Out 1 (a fresh Limit's first block is its fade-in)", digest(out[2 * N:]),
           base(f"comp_{m}"))
    pinned(f"F5 cost: {CN[m]} held (comp_process)", cs[12], base(f"comp_cost_{m}"), (base(f"comp_cost_{m}") or 0) + 250)
del r, e

# ===================================================================== 6. F6 Prism Vibrato / Cassette, F7 Space
r = Rig(j3=False)
e = r.e
MEM, PAR, PL, PR = 0xC0000000, 0xC0060000, 0xC0061000, 0xC0062000


def pparams(fx, amt, tilt=0.5, rate=0.4, mix=1.0, time=3):
    e.uc.mem_write(PAR, struct.pack("<4I4f3fI", *fx, *amt, tilt, rate, mix, time))


def pblock(x0, x1, fn="prism_block"):
    wf(e, PL, x0)
    wf(e, PR, x1)
    e.w32(STACK, N)
    e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", 120.0))[0])
    c = r.call(fn, MEM, PAR, PL, PR)
    return f32s(e, PL, N), f32s(e, PR, N), c


def psig(k, amp=0.5, hz=440):
    return ([amp * math.sin(2 * math.pi * hz * (k * N + i) / 48000) for i in range(N)],
            [amp * math.sin(2 * math.pi * hz * (k * N + i) / 48000 + 0.3) for i in range(N)])


def near0(seg, thr=0.01):
    best = cur = 0
    for v in seg:
        cur = cur + 1 if abs(v) < thr else 0
        best = max(best, cur)
    return best


cases = (("Doubler -> Vibrato 70 %", lambda k: ([0, 0 if k < 20 else 1, 0, 0], [0, 0.7, 0, 0]), 162),
         ("Phaser -> Vibrato 70 %", lambda k: ([0, 2 if k < 20 else 1, 0, 0], [0, 0.7, 0, 0]), 162),
         ("Vibrato from 0 to 70 %", lambda k: ([0, 1, 0, 0], [0, 0 if k < 20 else 0.7, 0, 0]), 41),
         ("Filter -> Cassette 70 %", lambda k: ([0, 0, 0, 0 if k < 20 else 2], [0, 0, 0, 0.7]), 35),
         ("Cassette from 0 to 100 %", lambda k: ([0, 0, 0, 2], [0, 0, 0, 0 if k < 20 else 1.0]), 15),
         ("entering Prism with its defaults (Cassette 25 %)", lambda k: ([0, 0, 0, 2], [0, 0, 0, 0.25]), 8))
for name, f, was in cases:
    e.uc.mem_write(MEM, b"\0" * 0x800)
    out = []
    for k in range(26):
        fx, amt = f(k)
        pparams(fx, amt)
        out.append(pblock(*psig(k))[0])
    at = 0 if name.startswith("entering") else 20
    run = near0([v for o in out[at:at + 5] for v in o])
    check(f"F6 Prism {name}: Out 1 never drops (longest run under 0.01: {run} frames, a sine's own zero crossing; base {was})",
          run <= 5, run)
for a0, b0 in ((0, 1), (1, 3), (2, 0), (4, 1)):
    e.uc.mem_write(MEM, b"\0" * 0x800)
    out = []
    for k in range(36):
        pparams([0, 0, a0 if k < 30 else b0, 0], [0, 0, 0.7, 0], time=0)
        x0, x1 = psig(k) if k < 26 else ([0.0] * N, [0.0] * N)
        out += pblock(x0, x1)[0]
    st = steps(out)
    steady, at = max(st[26 * N:29 * N]), max(st[30 * N - 2:32 * N])
    check(f"F7 Prism Space {['PingPong', 'Tape', 'Hall', 'Scatter', 'Reverse'][a0]} -> "
          f"{['PingPong', 'Tape', 'Hall', 'Scatter', 'Reverse'][b0]} on its tail: the old one fades out over a block "
          f"(largest step x{at / steady:.1f} the tail's own; base x3 .. x16, cut dead)", at < 1.2 * steady, (at, steady))
# steady: the loop every block runs (prism_steady) is the base's prism_block; prism_edit (the switch blocks' copy) gives
# the same output when no switch step is active
import random
rnd = random.Random(5)
same, tot = True, hashlib.sha256()
cost_new = 0
for case in range(10):
    fx = [rnd.randrange(5) for _ in range(4)]
    if fx[1] == 1:
        fx[1] = 0                                        # (Vibrato / Cassette start with a fill: pinned below instead)
    if fx[3] == 2:
        fx[3] = 0
    amt = [rnd.choice([0.0, 0.25, 0.7, 1.0]) for _ in range(4)]
    kw = dict(tilt=rnd.choice([0.5, 0.2, 0.8]), rate=rnd.random(), mix=rnd.choice([1.0, 0.6]), time=rnd.randrange(8))
    e.uc.mem_write(MEM, b"\0" * 0x800)
    h = hashlib.sha256()
    for k in range(20):
        pparams(fx, amt, **kw)
        if k >= 14 and not PIN:                          # the same state into the edit copy: the same output, bit for bit
            st = bytes(e.uc.mem_read(MEM, 0x56800))
            a1, b1, _ = pblock(*psig(k), fn="prism_edit")
            e.uc.mem_write(MEM, st)
        a, b, c = pblock(*psig(k))
        if k >= 14:
            same &= PIN or (a, b) == (a1, b1)
            cost_new += c
        h.update(struct.pack(f"<{2 * N}f", *(a + b)))
    tot.update(h.digest())
check("F6 Prism: prism_edit (the switch blocks' copy of the loop) gives prism_steady's output bit for bit when no switch "
      "step is active (10 random settings x 6 blocks)", same)
pinned("F6 Prism held, 10 random settings (no Vibrato / Cassette): 20 blocks each", tot.hexdigest()[:16], base("prism"))
pinned("F6 cost: Prism held, 10 random settings", cost_new // 60, base("prism_cost"), (base("prism_cost") or 0) + 150)
for fx in ([0, 1, 0, 0], [0, 0, 0, 2], [2, 1, 0, 2]):
    e.uc.mem_write(MEM, b"\0" * 0x800)
    out = []
    for k in range(24):
        pparams(fx, [0.25, 0.7, 0, 0.5])
        a, b, c = pblock(*psig(k))
        out += a + b if k >= 10 else []
    pinned(f"F6 Prism {fx} held, once its lines are full: blocks 10-23", digest(out), base(f"prism_fill_{fx[1]}{fx[3]}{fx[0]}"))
del r, e

# ===================================================================== 7. without bank 2
if PIN:
    sys.exit(0)
r = Rig()
e = r.e
e.uc.mem_write(0x2405FFD0, bytes(4))                     # the meter not up: b2_live() says no
e.uc.mem_map(0x30000000, 0x10000)
e.uc.mem_write(0x30000100, struct.pack("<HHi", 0x198, 0, 1) + struct.pack("<HHi", 0x197, 0, 3))
e.w32(0x30000004, 0x30000100)
e.uc.mem_write(0x3000000A, struct.pack("<H", 2))
seen = []
e.stub(0x08093E9C, lambda: seen.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))), value=0x5A)
for p in (0x198, 0x197):
    e.uc.reg_write(UC_ARM_REG_R2, 0x1234)
    e.uc.reg_write(UC_ARM_REG_R3, 0x5678)
    seen.clear()
    e.call("fx_type", 0x30000000, p)
    check(f"without bank 2: fx_type({p:#x}) is stock's settings lookup, with every argument register as the caller left it",
          seen == [(0x30000000, p, 0x1234, 0x5678)] and e.uc.reg_read(UC_ARM_REG_R0) == 0x5A, seen)
del e.stubs[0x08093E9C]
# comp_process without bank 2: a model is Stock, and clip_stage calls nothing in bank 2 (Limit -> Off: no splice asked)
APP = 0x24020088
CSTORE, CARR = APP + 0x8C90, 0x24070000
COBJ, CVT, CBUFS, CL, CR = 0x24060000, 0x24061000, 0x24050000, 0x24064000, 0x24066000
e.stub(0x0804EDDC, lambda: None, value=1)
e.w32(COBJ, CVT)
e.w32(CVT + 0x54, 0x08046A15)
e.uc.mem_write(COBJ + 0x1E, struct.pack("<H", 3))
e.w32(COBJ + 8, 0)
CBUF = CBUFS + 3 * 0x14 + 0x150E4
into_b2 = []
e.uc.hook_add(UC_HOOK_BLOCK, lambda uc, a, sz, _: into_b2.append(a) if 0x08100000 <= a < 0x081C0000 else None)
for comp in (6, 0, 1):
    rows = sorted({0xB4: comp, 0x1DB: 0, 0x1D0: 0, 0x1EA: 500, 0x1EB: 500, 0x1B4: 0, 0x1B5: 0}.items())
    e.uc.mem_write(CARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in rows))
    e.w32(CSTORE + 4, CARR)
    e.uc.mem_write(CSTORE + 10, struct.pack("<H", len(rows)))
    for _ in range(2):
        e.uc.mem_write(CBUF, struct.pack("<IIIIBB", N, N, CL, CR, 0, 1))
        e.call("comp_process", COBJ, CBUFS, count=40_000_000)
check("without bank 2: comp_process (Limit, then Off, then Stock) runs nothing in bank 2", not into_b2, [hex(a) for a in into_b2[:4]])
for sym in ("dly_type_b2", "fx_type_b2", "comp_leave_b2", "comp_leave_smash", "comp_leave_splice", "prism_edit", "prism_steady"):
    check(f"{sym} is in bank 2", 0x08100000 <= e.sym.get(sym, 0) < 0x081C0000, hex(e.sym.get(sym, 0)))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
