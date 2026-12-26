"""LIVE REC's take engine (2.6: src/liverec_eng.c, bank 2; the sends in src/fxsend.c; the glue in src/seqsrc.c and
src/wavetable_b2.c) under Unicorn.

Real firmware runs for the Sample / Multi pad's slot setup and list (env_mod_setup -> FUN_08056810), the parameter
attach and sum (FUN_0806fcd4, FUN_0806fb30), a sequence's step (FUN_0805cac0), the permanent allocator
(FUN_0804436c), seqsrc_tick (LIVE REC's tick inside it), fxsend.c's GUI read of the slots (fxs_frame) and its send mixes
(fxs_mix, fxs_mod34). Stubbed: b2_live, the RTOS critical section, stepmod_value (SEQ), stock's REC press (its call
recorded), the class B stock setup, stock's send mix (its gain recorded). The sequencer is modelled: each playing
sequence's "now" in seqfix.c's clock slots and its pattern's loop start, moved once a block after the tick, as the
engine's control tick does. FPSCR has FZ + DN set as on the unit (0x080403e4).
Checked: REC (arm playing / stopped / busy, disarm, +0x144 disarming an armed take, stock's REC press while playing not
arming through its held flag), the loop-aligned take (longest loop, lowest cell on a tie, bar clock from a bar start),
1 / 2 loops, the 2-loop auto-stop through stock's REC press (stubbed as its code acts: +0x128d4 written, +0x143 toggled)
in the block that reaches 2 loops, the held byte put back, STOP, touch-latch re-record, Clear, a slot setup while the
take plays (its own: Amount re-sent or turned; another slot's: the block it lands in plays the take, 2.6), manual
override and its
resume at the next loop start (a 2-loop take's 2nd loop), the take's clock stepping back mid-take (events still rise, its
src= decodes to them, exact replay), a loaded lane's playback anchor reset, a pasted pad's copy of the code (the owner
keeps its take; the copy's own lane is test_liverec_xml.py's), the Take state asked for another slot (no lane), CC +
LREC, an LFO on top, tempo / Step Count changes, LR_CAP and the byte budget, exact replay on every class A (17) and
class B (9) target and FX 1-4 in every slot order with knob and knob + CC, the empty slot's source (H5), C2 (no SEQ
state), a load (cancel, lanes freed, claim), stale generations, the pool (lazy, refused under the margin), the cost per
block, and bank 2 off.
NOT checked here: the screens (test_liverec_ui.py), preset.xml (test_liverec_xml.py), how it sounds on the unit.
"""
import random
import struct
import subprocess
import sys

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_S0

from emu import BASE, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def f32(a):
    return struct.unpack("<f", uc.mem_read(a, 4))[0]


def b32(a):
    return e.r32(a) & 0xFFFFFFFF


def wf(a, v):
    uc.mem_write(a, struct.pack("<f", v))


def fbits(v):
    return struct.unpack("<I", struct.pack("<f", v))[0]


def fbits_f(b):
    return struct.unpack("<f", struct.pack("<I", b))[0]


from unicorn.arm_const import UC_ARM_REG_R0


def call(fn, *a):
    e.call(fn, *a)
    return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


def fs0():
    return struct.unpack("<f", struct.pack("<I", uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]


# ---- memory: master.c's block, the J3 block, the allocator's words
uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x400000)
M, J3 = 0xC0000000, 0xC0100000
J3_LREC, J3_FXS, J3_SEQSRC = 0x3310, 0xB30, 0x4210
ST = J3 + J3_LREC                                   # struct lr_state (liverec.h; ARM layout)
G = ST + 24                                         # its eng: liverec_eng.c struct lre
e.w32(0x580244E0, 1 << 28)
e.w32(0x38800F70, M)
e.w32(0x38800F74, M ^ 0x5052534D)
e.w32(M + 0x94904, J3)
PERM, HEAP = 0x2400008C, 0x24000088
POOL_AT = 0xC0200000
e.w32(PERM, POOL_AT)
e.w32(HEAP, 0xC0380000)
BLOCKS = 0x2400A58C

live = [1]
e.stubs[e.sym["b2_live"] & ~1] = lambda: e.ret(live[0])
e.stubs[e.sym["stepmod_value"] & ~1] = lambda: e.ret(0xFFFFFFFF)
e.stub(0x08087FD8)                                   # vPortEnterCritical / vPortExitCritical
e.stub(0x08088024)
presses = []


def rec_press_logic(eng, pressed):
    """stock's REC press FUN_080524cc(engine, pressed), as its code does it (0x080524cc..0x080525c6): + 0x128d4 = pressed;
    pressed while playing: + 0x143 (or + 0x144) set -> + 0x143 cleared (recording off), else + 0x143 set (on); its two
    messages are left out (the screens')"""
    uc.mem_write(eng + 0x128D4, bytes([pressed & 0xFF]))
    if pressed and e.r8(eng + 0x38):
        uc.mem_write(eng + 0x143, b"\0" if e.r8(eng + 0x143) or e.r8(eng + 0x144) else b"\1")


def rec_press_stub():
    eng, pressed = e.arg(0), e.arg(1)
    presses.append((eng, pressed, e.r8(eng + 0x128D4), tick_now[0], g_tstart(), e.r8(eng + 0x143)))
    rec_press_logic(eng, pressed)


e.stub(0x080524CC, rec_press_stub)
stock_b = []
e.stub(0x08067018, lambda: stock_b.append(e.r16(e.arg(1) + 0x14)))

# ---- the engine, the sequencer
ENGINE = 0x24040000
uc.mem_write(ENGINE, bytes(0x13000))
CLK = 0x38800700
SEQS = 0x24054000                                    # 16 sequence objects of 0x1000, their patterns inside
seqs = {}                                            # cell -> dict(steps, idx, base)
tick_now = [0]
samples = [1_000_000]


def seq_obj(c):
    return SEQS + c * 0x1000


def make_seq(c, steps, idx=10, play=True):
    s = seq_obj(c)
    uc.mem_write(s, bytes(0x1000))
    pat = s + 0xD00
    e.w32(s + 0xC20, pat)
    e.w32(pat, idx)                                  # Step Len index (0x080eca6c: 10 = 1/4 of 960 = 240 ticks)
    e.w32(pat + 4, steps)
    e.w32(s + 0x18, 0x10000 | (c >> 2) << 8 | (c & 3))
    seqs[c] = dict(steps=steps, idx=idx, base=tick_now[0] - tick_now[0] % loop_of(steps, idx))
    set_playing(c, play)
    uc.mem_write(pat + 0x38, struct.pack("<q", seqs[c]["base"]))
    clk_write(c)


STEP_TAB = [32.0, 16.0, 8.0, 4.0, 2.0, 4 / 3, 1.0, 2 / 3, 0.5, 1 / 3, 0.25, 1 / 6, 0.125, 1 / 12, 0.0625]


def loop_of(steps, idx):
    return steps * int(STEP_TAB[idx] * 960 + 0.5)


def set_playing(c, on):
    s = seq_obj(c)
    uc.mem_write(s + 0x58, bytes([on]))
    uc.mem_write(s + 0x30, bytes([on]))
    uc.mem_write(s + 0x60, bytes([0]))
    seqs[c]["play"] = on


def clk_write(c):
    e.w32(CLK, 0x53514332)
    uc.mem_write(CLK + 8 + 16 * c, struct.pack("<I4xq", seq_obj(c), tick_now[0]))


def flags(play=None, rec=None, rec2=None, held=None):
    for off, v in ((0x38, play), (0x143, rec), (0x144, rec2), (0x128D4, held)):
        if v is not None:
            uc.mem_write(ENGINE + off, bytes([v]))


renders = []                                         # callables run after the control tick (the render)


def block(dt=10, n=1):
    """one audio block: duck_block's seqsrc_tick (LIVE REC's tick inside), then the control tick (the sequencer moves
    "now" and wraps the loops), then the render"""
    for _ in range(n):
        samples[0] += 128
        e.w32(ENGINE, samples[0])
        e.call("seqsrc_tick", ENGINE)
        if uc.mem_read(ENGINE + 0x38, 1)[0]:
            tick_now[0] += dt
        uc.mem_write(ENGINE + 0x30, struct.pack("<q", tick_now[0]))
        for c, s in seqs.items():
            if s["play"] and uc.mem_read(ENGINE + 0x38, 1)[0]:
                L = loop_of(s["steps"], s["idx"])
                while tick_now[0] - s["base"] >= L:
                    s["base"] += L
                uc.mem_write(seq_obj(c) + 0xD00 + 0x38, struct.pack("<q", s["base"]))
                clk_write(c)
        e.w32(BLOCKS, b32(BLOCKS) + 1)
        for r in renders:
            r()


def st(field):
    off = dict(pool=0, used=4, phase=8, load=9, pass_=10, bind=11, serial=12, loads=16, progress=20)[field]
    if field in ("pool", "used", "serial", "loads"):
        return b32(ST + off)
    if field == "progress":
        return e.r16(ST + off)
    return e.r8(ST + off)


def g_tstart():
    return struct.unpack("<q", uc.mem_read(G + 8, 8))[0]


def g_len():
    return b32(G + 16)


def lane_addr(k):
    return st("pool") + 32 + 128 * k


def lane(k):
    a = lane_addr(k)
    raw = uc.mem_read(a, 40)
    return dict(value=struct.unpack_from("<f", raw, 4)[0], gen=raw[8], bound=raw[9], slot=raw[10], ccmask=raw[11],
                owner=struct.unpack_from("<H", raw, 12)[0], target=struct.unpack_from("<H", raw, 14)[0], take=raw[16],
                loops=raw[17], bind=raw[18], ui=raw[19], len=struct.unpack_from("<I", raw, 20)[0],
                start=struct.unpack_from("<I", raw, 24)[0], buf=struct.unpack_from("<H", raw, 28)[0],
                count=struct.unpack_from("<H", raw, 30)[0], serial=struct.unpack_from("<I", raw, 32)[0])


def events(k):
    l = lane(k)
    a = st("pool") + 2080 + l["buf"] * 384 * 8
    return [struct.unpack("<If", uc.mem_read(a + 8 * i, 8)) for i in range(l["count"])]


# ---- app slot records (the pads' cells), the GUI side
APP_PADS = 0x24020088 + 0x1840
LIST = 0x24074000


def mods(p, slots):
    cell = APP_PADS + (p >> 2) * 0xF0 + (p & 3) * 0x30
    uc.mem_write(LIST + p * 0x100, b"".join(struct.pack("<iHHhH", a, s, d, k, 0) for a, s, d, k in slots))
    e.w32(cell + 0x10, LIST + p * 0x100)
    uc.mem_write(cell + 0x14, struct.pack("<H", len(slots)))


def frames(n=16):
    for _ in range(n):
        e.call("lr_frame")


def pick(p, target, slot):
    return call("lr_pick", 0x100 + p, target, slot)


# ---- Sample / Multi pads
PAD, CMD = 0x24068000, 0x2406D000
OBJ = 0x2407A000                                     # source objects: knob 0..15, CC 16.., LFO 32..
uc.mem_write(OBJ, bytes(0x1000))


def obj(i):
    return OBJ + 16 * i


def slot_cmd(target, slot, source, amount, fn="env_mod_setup", pad=PAD):
    uc.mem_write(CMD, struct.pack("<BBHIIIIHh", 0x3A, 0, 0, 0, 0, target, slot, source, amount))
    e.call(fn, pad, CMD)


def param_at(p, knob, amt0=1.0, lo=-1e30, hi=1e30):
    uc.mem_write(p, bytes(0x34))
    e.w32(p, knob)
    wf(p + 4, amt0)
    uc.mem_write(p + 0x28, struct.pack("<ff", lo, hi))
    e.call(0x0806FCD4, p, 0, 2)                      # rebuild the active list (slot 2 empty), s0 = 0


def attach(p, amount, src, slot):
    uc.reg_write(UC_ARM_REG_S0, fbits(amount))
    e.call(0x0806FCD4, p, src, slot)


def heard(p):
    e.call(0x0806FB30, p)
    return fbits(fs0())


def has_source(p, src):
    return src in [b32(p + 8 * k) for k in range(4)]


def active(p):
    n = b32(p + 0x24)
    return [e.r8(p + 0x20 + i) for i in range(n)]


TARGETS_A = {2: 0x150, 4: 0x150, 9: 0x47C, 10: 0x4B0, 11: 0x448, 0x11: 0x334, 0x3C: 0x388, 0x3E: 0x3BC, 0x40: 0x3F0,
             0x5C: 0x288, 0x5D: 0x2BC, 0x62: 0x184, 0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254, 200: 0x2F8}
TARGETS_B = {2: 0x2B8, 4: 0x2B8, 0x11: 0x484, 0x3C: 0x514, 0x3E: 0x548, 0x40: 0x57C, 0x5C: 0x2F4, 0x62: 0x26C, 200: 0x448}


def pad_reset(pad=PAD, pid=0x0201):
    uc.mem_write(pad, bytes(0x1000))
    e.w32(pad + 0x18, pid)


def eng_range():
    """liverec_eng.o's code in bank 2 (cave.map): every instruction of the engine, its static helpers included"""
    lines = open("out/cave.map").read().splitlines()
    for i, l in enumerate(lines):
        if l.split()[:1] == [".text"] and l.strip().endswith("out/obj/liverec_eng.o"):
            f = l.split()
            return int(f[1], 16), int(f[1], 16) + int(f[2], 16)
    raise SystemExit("liverec_eng.o not in cave.map")


def counter(lo_name):
    lo = e.sym[lo_name] & ~1
    size = next(int(f[1], 16) for f in (l.split() for l in subprocess.run(
        ["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines())
        if len(f) == 4 and f[3] == lo_name)
    n = [0]

    def hook(u, a, s, d):
        n[0] += 1
    return n, (lo, lo + size), hook


# =====================================================================================================================
# 0. nothing in use: no pool, the tick does nothing
pad_reset()
FP = PAD + 0x288 + 4                                 # the pad's own Filter (target 0x5c)
wf(obj(0) + 4, 0.25)
param_at(FP, obj(0))
make_seq(0, 4)                                       # 4 steps x 240 = 960 ticks
flags(play=1)
before = bytes(uc.mem_read(ST, 0x100))
n_tick, rng_tick, hk = counter("lr_tick")
h = uc.hook_add(UC_HOOK_CODE, hk, begin=rng_tick[0], end=rng_tick[1] - 1)
block(n=50)
uc.hook_del(h)
check(f"no LREC in use: the tick writes nothing (its J3 state unchanged), no pool taken, {n_tick[0] / 50:.1f} instructions a block (<= 10)",
      bytes(uc.mem_read(ST, 0x100)) == before and st("pool") == 0 and b32(PERM) == POOL_AT and n_tick[0] / 50 <= 10, n_tick[0] / 50)
flags(rec=1)
block(n=3)
flags(rec=0)
block(n=3)
check("...stock REC pressed and released: no take, no pool (LREC is only armed with a lane in use)",
      st("phase") == 0 and st("pool") == 0 and b32(PERM) == POOL_AT, (st("phase"), hex(st("pool"))))
slot_cmd(0x5C, 2, 0xD, 300)
check("...a stock slot set up: no pool (lazy: only an LREC pick or load takes it)", st("pool") == 0 and b32(PERM) == POOL_AT)

# ---- the pool: refused under the margin (no hang), then taken on the first pick
e.w32(HEAP, POOL_AT + 67616 + 0x10000)               # 16 bytes short of size + 16 + LR_MARGIN
c0 = pick(9, 0x5C, 1)
check(f"a pick with too little SDRAM free: no pool, code 0x203f (LREC, no lane), the allocator untouched (no hang)",
      c0 == 0x203F and st("pool") == 0 and b32(PERM) == POOL_AT, hex(c0))
e.w32(HEAP, 0xC0380000)
code = pick(9, 0x5C, 1)
check(f"a pick with room: code {code:#x} (0x2000 | gen << 6 | lane 0), the pool taken from the permanent allocator "
      f"({b32(PERM) - POOL_AT} bytes), lane 0 bound to pad 9 / Filter / slot 1",
      code == 0x2000 and st("pool") == POOL_AT and b32(PERM) - POOL_AT == 67616 and b32(POOL_AT) == 0x4C525031
      and lane(0)["bound"] == 2 and lane(0)["owner"] == 0x109 and lane(0)["target"] == 0x5C and lane(0)["slot"] == 1
      and st("used") == 1, (hex(code), hex(st("pool")), lane(0)))
check("...re-picking LREC on the same slot keeps the lane; another slot on the same destination gets no lane",
      pick(9, 0x5C, 1) == code and pick(9, 0x5C, 0) == 0x203F)
mods(9, [(300, 0xD, 0x5C, 2), (1000, code, 0x5C, 1)])
n_before = active(FP)
slot_cmd(0x5C, 1, code, 1000)
ent = [(e.r16(PAD + 0x4F0 + 12 * i), e.r16(PAD + 0x4F2 + 12 * i), e.r8(PAD + 0x4F4 + 12 * i)) for i in range(b32(PAD + 0x54C))]
check("the slot set up (env_mod_setup -> seqsrc.c -> lr_setup_pad): listed with its code (stock's voice attach skips it), "
      "no source on the parameter while the take is empty (H5: the active list as before)",
      (0x5C, code, 1) in ent and active(FP) == n_before and b32(FP + 16) == 0, (ent, active(FP), n_before))
check("C2: an LREC code gets no SEQ state", b32(J3 + J3_SEQSRC) == 0)

# ---- REC: arm while playing, the take at the next loop start
block()
flags(rec=1)
block()
check("REC pressed while playing (+0x143 rising): armed", st("phase") == 1, st("phase"))
base0 = seqs[0]["base"]
k = 0
while st("phase") == 1 and k < 200:
    block()
    k += 1
check(f"...the take starts at the next loop start ({k} blocks later): clock = cell 0, L = 960, start = that pass's loop start",
      st("phase") == 2 and st("bind") == 0 and g_len() == 960 and g_tstart() == base0 + 960, (st("phase"), st("bind"), g_len(), g_tstart(), base0))

rec = {}                                             # take position -> what the parameter summed to


def take_pos():
    return (tick_now[0] - 10 - g_tstart())             # the tick read the previous block's now


shape = [0.25, 0.25, 0.3, 0.35, 0.5, 0.5, 0.42, -0.1, -0.3, -0.3, 0.0, 0.7]
for i in range(96):
    if i % 8 == 0:
        wf(obj(0) + 4, shape[(i // 8) % len(shape)])
    block()
    if st("phase") in (2, 3):
        rec[take_pos()] = heard(FP)
    if i == 40:
        flags(rec=0)                                 # REC again in the first pass: ends at its end
check("REC again during pass 1: the take ends at the end of that pass -> 1 loop", lane(0)["take"] == 1 and lane(0)["loops"] == 1
      and st("phase") == 0, (lane(0), st("phase")))
ev = events(0)
check(f"...{len(ev)} events, the first at 0 with the hand at the start, positions rising and inside the loop, every change once",
      ev[0] == (0, struct.unpack("<f", struct.pack("<f", 0.25))[0]) and all(a[0] < b[0] for a, b in zip(ev, ev[1:]))
      and ev[-1][0] < 960 and len(ev) == len(set(x[1] for x in ev)) + sum(1 for a, b in zip(ev, ev[2:]) if a[1] == b[1]), ev)
check("...the parameter now has the lane as its slot-1 source (attached at commit), the pad's voices too",
      has_source(FP, lane_addr(0)) and 2 in active(FP), (active(FP), [hex(b32(FP + 8 * j)) for j in range(4)]))


def expect(recd, pos):
    """the recorded sum at take position pos: the last recorded block at or before it (the first block of the take
    is the hand at its start, event 0 at position 0)"""
    keys = [x for x in recd if x <= pos]
    return recd[max(keys) if keys else min(recd)]


def replay(p, recd, loops_len, blocks, dt=10, every=None):
    bad = []
    for i in range(blocks):
        block(dt)
        if every:
            every(i)
        pos = (tick_now[0] - dt - g_tstart()) % loops_len
        want = expect(recd, pos)
        got = heard(p)
        if got != want:
            bad.append((pos, hex(got), hex(want)))
    return bad


bad = replay(FP, rec, 960, 200)
check(f"replay, the knob left at {f32(obj(0) + 4)}: every block's parameter sum equals the recorded one bit for bit (2 loops)",
      bad == [], bad[:5])

# ---- manual override: the hand wins until the next loop start
st_ui = []
wf(obj(0) + 4, 0.9)
block()
h1 = heard(FP)
ui1 = lane(0)["ui"]
check("not recording, the knob turned: the lane mutes at once (the parameter is the hand: 0.9)",
      h1 == fbits(0.9) and ui1 & 2, (hex(h1), ui1))
k = 0
while lane(0)["ui"] & 2 and k < 120:
    block()
    k += 1
pos = (tick_now[0] - 10 - g_tstart()) % 960
check(f"...the take resumes at the next loop start ({k} blocks later, position {pos}), against the knob where it is now",
      not lane(0)["ui"] & 2 and pos < 10 and heard(FP) == expect(rec, pos), (lane(0)["ui"], pos))
bad = replay(FP, rec, 960, 100)
check("...and plays the recorded values exactly with the knob at 0.9", bad == [], bad[:5])
# ---- a pasted pad (stock's pad paste copies the slot records, so its slot holds the same LREC code): its setup never
# takes the lane from the pad that owns it
PAD2 = 0x2406A000
pad_reset(PAD2, 0x0302)                              # pad 14
FP2 = PAD2 + 0x288 + 4
wf(obj(2) + 4, 0.5)
param_at(FP2, obj(2))
slot_cmd(0x5C, 1, code, 1000, pad=PAD2)
bad = replay(FP, rec, 960, 100)
check("a pasted pad's slot set up with the same LREC code: the owner's take plays on exactly, still attached to its "
      "Filter; the copy gets no source on its Filter (it plays nothing, as a send's copy, until a save and load gives it "
      "a lane of its own)", bad == [] and has_source(FP, lane_addr(0)) and not has_source(FP2, lane_addr(0))
      and heard(FP2) == fbits(0.5) and lane(0)["owner"] == 0x109, (bad[:5], has_source(FP, lane_addr(0)),
                                                                    has_source(FP2, lane_addr(0)), lane(0)))
# ---- a slot setup while the take plays (2.6). A setup runs in the control tick, after lr_tick and before the block is
# rendered (FUN_08053164's message part, then the mix): the parameter's sum right after it is what that block plays.
# The take plays on in it (before: one block of the hand, then the take again)
for _ in range(60):                                  # a block where the take and the knob differ
    block()
    if abs(f32(obj(0) + 4) - fbits_f(expect(rec, (tick_now[0] - 10 - g_tstart()) % 960))) > 0.2:
        break


def setup_block(*a):
    want = expect(rec, (tick_now[0] - 10 - g_tstart()) % 960)
    before = heard(FP)
    slot_cmd(*a)
    return want, before, heard(FP)


w0, b0, h0 = setup_block(0x5C, 1, code, 1000)        # the LREC slot's own setup sent again (its Amount written back)
check(f"the LREC slot's own setup while its take plays: the block it lands in plays the take ({fbits_f(w0):.4f}), not "
      f"the knob ({f32(obj(0) + 4):.4f}); the knob entry on the zero source again", b0 == w0 and h0 == w0
      and b32(FP) != obj(0) and has_source(FP, lane_addr(0)), (hex(b0), hex(h0), hex(w0), hex(b32(FP))))
w1, b1, h1 = setup_block(0x5C, 1, code, 500)         # its Amount turned to 50 %: the take at once at the new Amount
amt = struct.unpack("<f", struct.pack("<f", 500 * struct.unpack("<f", struct.pack("<f", 0.001))[0]))[0]
want_h = fbits(struct.unpack("<f", struct.pack("<f", amt * fbits_f(w1)))[0])
check("...its Amount turned to 50 %: that block plays the take at the new Amount (Amount x the take's value)",
      h1 == want_h, (hex(h1), hex(want_h)))
slot_cmd(0x5C, 1, code, 1000)
k_ent = b32(FP)
w2, b2, h2 = setup_block(0x5C, 0, 0x8000 | 75, 600)  # another slot of the Filter set up while its take plays
check("a setup of another slot of the playing Filter (CC on slot 0): the block it lands in plays the take, the knob "
      "entry back on the zero source with what stock's setup left (the take had it there before)",
      k_ent != obj(0) and b2 == w2 and h2 == w2 and b32(FP) == k_ent, (hex(k_ent), hex(b32(FP)), hex(h2), hex(w2)))
bad = replay(FP, rec, 960, 100)
check("...and the take plays on exactly", bad == [] and b32(FP) != obj(0), bad[:5])
slot_cmd(0x5C, 0, 0, 0)

# ---- CC + LREC (a second destination: Pan 0x5d on slot 0, CC on slot 2), an LFO on top of the Filter
FPAN = PAD + 0x2BC + 4
wf(obj(1) + 4, 0.0)
param_at(FPAN, obj(1))
codep = pick(9, 0x5D, 0)
mods(9, [(300, 0xD, 0x5C, 2), (1000, code, 0x5C, 1), (1000, codep, 0x5D, 0), (500, 0x8000 | 74, 0x5D, 2)])
slot_cmd(0x5D, 0, codep, 1000)
wf(obj(16) + 4, 0.0)
attach(FPAN, 0.5, obj(16), 2)                        # stock's CC slot: amount 0.5 x the CC's value
frames()
block()
check(f"CC + LREC on Pan: lane 1 bound, its CC mask has slot 2 (from the slot records)", lane(1)["bound"] == 2 and lane(1)["ccmask"] == 4, lane(1))
flags(rec=1)
block()
while st("phase") == 1:
    block()
rec_p = {}
ccs = [0.0, 0.1, 0.2, 0.5, 0.8, 1.0, 0.6, 0.3]
for i in range(300):
    if i % 6 == 0:
        wf(obj(16) + 4, ccs[(i // 6) % len(ccs)])    # the controller moves; the knob stays
    block()
    if st("phase") in (2, 3):
        rec_p[take_pos()] = heard(FPAN)
    if st("phase") == 0:
        break
check(f"...2 loops later the take ends by itself: Pan's take is 2 loops, recorded from the CC alone ({len(events(1))} events)",
      lane(1)["take"] == 1 and lane(1)["loops"] == 2 and len(events(1)) > 10, (lane(1), len(events(1))))
check("...and stock's note recording is turned off by stock's own REC press (FUN_080524cc(engine, 1)), the held byte put back",
      len(presses) == 1 and presses[0][:2] == (ENGINE, 1), presses)
check("...the press comes in the block whose clock first reaches the end of the 2nd loop (now - start = 2 x 960), with "
      "REC on; after it REC is off (+0x143 0) and the held byte (+0x128d4, which the press writes) is back to what it was",
      len(presses) == 1 and presses[0][3] - presses[0][4] == 2 * 960 and presses[0][5] == 1 and e.r8(ENGINE + 0x143) == 0
      and e.r8(ENGINE + 0x128D4) == presses[0][2], (presses, e.r8(ENGINE + 0x143), e.r8(ENGINE + 0x128D4)))
check("touch-latch: the Filter, not moved in this take, keeps its 1-loop take", lane(0)["loops"] == 1 and lane(0)["take"] == 1, lane(0))
flags(rec=0)
block()
bad = replay(FPAN, rec_p, 1920, 200)
check("Pan replays the CC's shape exactly with the CC left where it was", bad == [], bad[:5])
wf(obj(32) + 4, 0.0)
attach(FP, 0.25, obj(32), 2)                          # an LFO-like source on the Filter's slot 3, after LREC
lfo = random.Random(7)
bad = []
for i in range(150):
    wf(obj(32) + 4, lfo.uniform(-1, 1))
    block()
    pos = (tick_now[0] - 10 - g_tstart()) % 960
    hrec = struct.unpack("<f", struct.pack("<I", expect(rec, pos)))[0]
    want = hrec + 0.25 * f32(obj(32) + 4)               # the take, then the LFO's slot added (one rounding)
    got = struct.unpack("<f", struct.pack("<I", heard(FP)))[0]
    if heard(FP) != fbits(want) and abs(got - want) > 1e-6 * max(1.0, abs(want)):
        bad.append((pos, got, want))
check("an LFO on top of the Filter's take: the sum is the take plus the LFO, live", bad == [], bad[:5])
attach(FP, 0.0, 0, 2)
mods(9, [(300, 0xD, 0x5C, 2), (1000, code, 0x5C, 1), (1000, codep, 0x5D, 0), (500, 0x8000 | 74, 0x5D, 2)])

# CC moved while not recording: manual override (in the take's first loop: the resume comes at its 2nd loop's start,
# not at the wrap)
def ppos():
    return (tick_now[0] - 10 - lane(1)["start"]) % 1920   # the take position the last block's tick played


while not 100 <= ppos() < 800:
    block()
wf(obj(16) + 4, 0.95)
block()
check("the CC moved while not recording: Pan's take mutes (the hand: knob + CC)", lane(1)["ui"] & 2 and heard(FPAN) == fbits(0.0 + 0.5 * 0.95),
      (lane(1)["ui"], hex(heard(FPAN))))
k = 0
while lane(1)["ui"] & 2 and k < 300:
    block()
    k += 1
check(f"...resumes at its next loop start ({k} blocks)", not lane(1)["ui"] & 2 and k < 200, k)
check(f"...exactly at its 2nd loop's start (take position {ppos()} = 960 of 1920): a 2-loop take resumes at each loop start",
      ppos() == 960, ppos())
# a hand change (the CC) and a setup of another slot of Pan in the same control tick while the take plays: the block the
# setup lands in plays the hand, as before 2.6 (the setup gives the take back only when the hand has not moved)
block()
ui0, pb, hand = lane(1)["ui"], heard(FPAN), fbits(0.0 + 0.5 * 0.9)
wf(obj(16) + 4, 0.9)
slot_cmd(0x5D, 1, 0, 0)
ph = heard(FPAN)
block()
ui1, pn = lane(1)["ui"], heard(FPAN)
check("a CC change and a setup of another (empty) slot of Pan in one control tick while its take plays: the block the "
      "setup lands in plays the hand (knob + CC), not the take; the next block mutes the take",
      ui0 & 1 and not ui0 & 2 and pb != hand and ph == hand and ui1 & 2 and pn == hand,
      (ui0, hex(pb), hex(ph), hex(pn), ui1, hex(hand)))
k = 0
while lane(1)["ui"] & 2 and k < 2100:
    block()
    k += 1
check(f"...resumes at a loop start ({k} blocks)", not lane(1)["ui"] & 2 and ppos() in (0, 960), (k, ppos()))

# ---- re-record: touch-latch replaces only what moved; STOP ends the take at once
flags(rec=1)
block()
while st("phase") == 1:
    block()
old_p = events(1)
rec2 = {}
for i in range(140):
    if i % 10 == 5:
        wf(obj(0) + 4, 0.1 * (i // 10))
    block()
    if st("phase") in (2, 3):
        rec2[take_pos()] = heard(FP)
    if i == 120:
        flags(play=0)                                # STOP in the second pass
check("STOP in the second pass: the take ends at once with the passes begun (2 loops); the Filter replaced",
      lane(0)["loops"] == 2 and lane(0)["take"] == 1 and st("phase") == 0, (lane(0), st("phase")))
check("...Pan, not moved, keeps its take event for event", events(1) == old_p)
check("...transport stopped: the knobs alone (the lanes give 0)", lane(0)["value"] == 0.0 and lane(1)["value"] == 0.0)
flags(play=1, rec=0)
block()

# ---- REC armed while stopped: the take starts at the first loop start after PLAY
flags(play=0)
block(n=2)
flags(held=1)
block()
flags(held=0)
block()
check("stopped, REC pressed (the held flag rising): armed", st("phase") == 1)
flags(held=1)
block()
flags(held=0)
block()
check("...pressed again while stopped: disarmed", st("phase") == 0)
flags(held=1)
block()
flags(held=0)
tick_now[0] = 0
seqs[0]["base"] = 0
clk_write(0)
uc.mem_write(seq_obj(0) + 0xD00 + 0x38, struct.pack("<q", 0))
flags(play=1)
block(n=3)
check("...armed again, then PLAY: the take starts at position 0", st("phase") == 2 and g_tstart() == 0, (st("phase"), g_tstart()))
flags(rec2=1)
block()
check("+0x144 rising during a take: treated as REC off (the take ends at the pass end)", st("phase") == 3, st("phase"))
flags(rec2=0)
block(n=100)
check("...ended", st("phase") == 0)
flags(rec2=1, rec=1)
block()
check("+0x144 set (stock's other record state): REC arms no take", st("phase") == 0)
flags(rec2=0, rec=0)
block()
flags(rec=1)
block()
armed = st("phase")
flags(rec2=1)
block()
check("armed, then +0x144 rising: disarmed (no take)", armed == 1 and st("phase") == 0, (armed, st("phase")))
flags(rec2=0, rec=0)
block(n=2)
flags(play=0)
block()
flags(rec=1)                                         # REC left on from before (stock's flag), transport stopped
block()
flags(play=1)
block(n=2)
p0 = st("phase")
rec_press_logic(ENGINE, 1)                           # stock's REC press while playing, REC on: REC off, held 1
block()
p1 = st("phase")
rec_press_logic(ENGINE, 0)                           # released: held 0
block()
check("playing with REC on, stock's REC press (+0x143 falls, the held flag rises): no take armed (the held edge arms only "
      "while stopped)", p0 == 0 and p1 == 0 and st("phase") == 0 and e.r8(ENGINE + 0x143) == 0, (p0, p1, st("phase")))
block()

# ---- the longest loop; the bar clock
make_seq(5, 8)                                       # 1920 ticks: the longest
flags(rec=1)
block()
while st("phase") == 1:
    block()
check("two sequences playing (960 and 1920 ticks): the take follows the longest (cell 5)", st("bind") == 5 and g_len() == 1920,
      (st("bind"), g_len()))
flags(rec=0)
block(n=200)
make_seq(3, 8)                                       # 1920 ticks as well: a tie between cells 3 and 5
flags(rec=1)
block()
while st("phase") == 1:
    block()
check("a tie of the longest loops (cells 3 and 5, 1920 ticks): the take follows the lowest cell (3)",
      st("bind") == 3 and g_len() == 1920, (st("bind"), g_len()))
flags(rec=0)
block(n=250)
set_playing(3, 0)
for c in (0, 5):
    set_playing(c, 0)
while not 150 <= tick_now[0] % 3840 < 1800:          # armed with the next half bar nearer than the next bar
    block()
flags(rec=1)
block()
while st("phase") == 1:
    block()
check("no sequence playing, the clock running: a 1-bar take on the clock (3840 ticks, a bar start)",
      st("bind") == 16 and g_len() == 3840 and g_tstart() % 3840 == 0, (st("bind"), g_len(), g_tstart()))
flags(rec=0)
block(n=400)
set_playing(0, 1)

# ---- Clear
call("lr_clear", code)
block()
check("Clear: the take empties at the next block, the parameter has no source on that slot again (H5)",
      lane(0)["take"] == 0 and lane(0)["count"] == 0 and not has_source(FP, lane_addr(0)) and active(FP) == n_before,
      (lane(0), active(FP)))
check("...the Take state: empty (LR_UI_EMPTY 0); Pan: 2 loops (LR_UI_LOOP2 4)",
      call("lr_ui_state", code, 0x109, 0x5C, 1) == 0 and call("lr_ui_state", codep, 0x109, 0x5D, 0) == 4)
check("...the same code asked for another slot (another pad, another slot, another target: a pasted copy's view): no lane "
      "(LR_UI_NOLANE 5)", call("lr_ui_state", codep, 0x10E, 0x5D, 0) == 5 and call("lr_ui_state", codep, 0x109, 0x5D, 1) == 5
      and call("lr_ui_state", codep, 0x109, 0x5C, 0) == 5)

# ---- tempo and Step Count changes after a take
seqs[0]["steps"] = 4
e.w32(seq_obj(0) + 0xD00 + 4, 4)
flags(rec=1)
block()
while st("phase") == 1:
    block()
rec3 = {}
for i in range(400):
    if i % 7 == 3:
        wf(obj(0) + 4, (i % 5) * 0.2 - 0.4)
    block()
    if st("phase") in (2, 3):
        rec3[take_pos()] = heard(FP)
    if i == 10:
        flags(rec=0)
    if st("phase") == 0:
        break
check("a new 1-loop Filter take", lane(0)["loops"] == 1 and lane(0)["take"] == 1, lane(0))
bad = replay(FP, rec3, 960, 140, dt=7)
check("tempo change (7 ticks a block instead of 10): the take follows the clock's ticks exactly", bad == [], bad[:5])
seqs[0]["steps"] = 6
e.w32(seq_obj(0) + 0xD00 + 4, 6)
bad = replay(FP, rec3, 960, 140, dt=10)
check("Step Count changed after the take: its loop stays the one it was recorded on (960)", bad == [] and lane(0)["len"] == 960, bad[:5])
seqs[0]["steps"] = 4
e.w32(seq_obj(0) + 0xD00 + 4, 4)


# ---- the take's clock steps back inside a take (Swing / Groove changed in the window: groove.c's straight "now" goes
# back by tens of ticks): the events still rise, the take saves and replays as recorded
def xml_take(name):
    """liverec_xml.c's src="lv..." back into (loops, bind, len, start, events), or None"""
    if not name.startswith(b"lv") or len(name) < 4:
        return None
    import base64
    t = name[2:].replace(b"'", b"").decode()
    raw = base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))
    if sum(raw[:-2]) & 0xFFFF != raw[-2] | raw[-1] << 8:
        return None
    i = [2]

    def v():
        x = sh = 0
        while True:
            b = raw[i[0]]
            i[0] += 1
            x |= (b & 0x7F) << sh
            sh += 7
            if not b & 0x80:
                return x
    ln, start, n = v(), v(), v()
    evs, pp, pb = [], 0, 0
    for _ in range(n):
        pp += v()
        z = v()
        pb = (pb + ((z >> 1) ^ -(z & 1))) & 0xFFFFFFFF
        evs.append((pp, struct.unpack("<f", struct.pack("<I", pb))[0]))
    return (raw[0] & 15, raw[1], ln, start, evs) if i[0] == len(raw) - 2 else None


flags(rec=1)
block()
while st("phase") == 1:
    block()
t_back = g_tstart()
for v_ in (0.25, 0.40, 0.45):
    wf(obj(0) + 4, v_)
    block(n=3)
tick_now[0] -= 60
for c_ in seqs:
    if seqs[c_]["play"]:
        clk_write(c_)
block()
wf(obj(0) + 4, 0.55)
block()
wf(obj(0) + 4, 0.6)
block(n=2)
flags(rec=0)
k_ = 0
while st("phase") != 0 and k_ < 300:
    block()
    k_ += 1
ev = events(0)
ptr = call("lr_xml_name", code)
sx = bytes(uc.mem_read(ptr, 4096)).split(b"\0")[0] if ptr else b""
back = xml_take(sx)
check(f"the take's clock stepped back 60 ticks mid-take: a 1-loop take of {len(ev)} events, positions rising from 0 inside "
      "the loop, the last value 0.6", lane(0)["take"] == 1 and lane(0)["loops"] == 1 and len(ev) >= 3 and ev[0][0] == 0
      and all(a[0] < b[0] for a, b in zip(ev, ev[1:])) and ev[-1][0] < 960 and abs(ev[-1][1] - 0.6) < 1e-7, ev)
check("...its src= (lr_xml_name) holds the take event for event (decoded here), not a bare \"lv\"",
      back is not None and back[4] == ev and back[:4] == (1, 0, 960, lane(0)["start"]), (sx[:40], back and back[:4]))
recb = {pos: fbits(h) for pos, h in ev}
bad = []
for i in range(120):
    block()
    pos = (tick_now[0] - 10 - lane(0)["start"]) % 960
    want = expect(recb, pos)
    if heard(FP) != want:
        bad.append((pos, hex(heard(FP)), hex(want)))
check("...and replays its events exactly", bad == [], bad[:5])

# ---- a load: cancel, every lane free, the decoder's lanes claimed from the slot records
MGR = 0x24078000
uc.mem_write(MGR, bytes(0x200))


def fileop(cmd):
    if cmd is None:
        e.w32(MGR + 0x120, 0)
        e.w32(MGR + 0x124, 0)
    else:
        e.w32(MGR + 0x120, 3)
        e.w32(MGR + 0x124, 4)
        uc.mem_write(MGR + 0x20 + 3 * 16 + 4, bytes([cmd]))
    e.call("lr_fileop", MGR)


flags(rec=1)
block()
while st("phase") == 1:
    block()
wf(obj(0) + 4, 0.77)
block(n=3)
check("a take recording (the Filter touched)", st("phase") == 2 and lane(0)["ui"] & 4, lane(0)["ui"])
fileop(0x22)
check("a project load at the head of the disk queue: the load is requested", st("load") == 1)
block()
check("...the audio tick cancels the take, frees every lane, takes them off their parameters, answers",
      st("load") == 2 and st("phase") == 0 and st("used") == 0 and lane(0)["bound"] == 0 and lane(1)["bound"] == 0
      and not has_source(FP, lane_addr(0)) and not has_source(FPAN, lane_addr(1)) and b32(G) == 0,
      (st("load"), st("phase"), st("used"), lane(0), hex(b32(G))))
anc_before = struct.unpack("<q", uc.mem_read(lane_addr(0) + 40, 8))[0]
k0 = call("lr_lane_load")
k1 = call("lr_lane_load")
check(f"...the decoder gets lanes {k0} and {k1} (loaded, fresh generations)", k0 == 0 and k1 == 1 and lane(0)["bound"] == 1 and lane(1)["bound"] == 1)
anc = [struct.unpack("<q", uc.mem_read(lane_addr(k) + 40, 8))[0] for k in (0, 1)]
check(f"...their playback anchors are reset (the previous take's {anc_before} gone): a loaded take is placed from its own "
      "start, never from the lane's last take (white box: struct lle's anchor 1 << 62, play() then anchors from start)",
      anc == [1 << 62, 1 << 62] and anc_before != 1 << 62, (anc_before, anc))
c_new = 0x2000 | lane(0)["gen"] << 6
mods(9, [(1000, c_new, 0x5C, 1)])
fileop(0x05)
check("...the load over: idle, loads + 1", st("load") == 0 and st("loads") == 1)
frames(1)
block()
check("...the screens' frame claims the lane a slot names (pad 9 / Filter / slot 1) and frees the other",
      lane(0)["bound"] == 2 and lane(0)["owner"] == 0x109 and lane(0)["target"] == 0x5C and lane(1)["bound"] == 0 and st("used") == 1,
      (lane(0), lane(1), st("used")))
check("stale generation: the old code names no lane (plays nothing, shows no lane)",
      call("lr_ui_state", code, 0x109, 0x5C, 1) == 5 and call("lr_ui_state", codep, 0x109, 0x5D, 0) == 5)
slot_cmd(0x5C, 1, code, 1000)
check("...a setup with the stale code attaches nothing", not has_source(FP, lane_addr(0)))
fileop(None)

# orphan: the slot changed to something else -> the lane goes
mods(9, [(300, 3, 0x5C, 1)])
frames(16)
block()
check("a lane whose slot now holds another source is freed by the frame upkeep", lane(0)["bound"] == 0 and st("used") == 0, lane(0))

# =====================================================================================================================
# exact replay on every target, slot order, knob alone and knob + CC; class A and class B
rnd = random.Random(2026)


def one_target(cls, target, lslot, ccslot, pid=0x0201):
    pad = PAD if cls == "A" else PADB
    pad_reset(pad, pid)
    p = (pid >> 8 & 3) * 4 + (pid & 3)
    par0 = pad + (TARGETS_A[target] + 4 if cls == "A" else TARGETS_B[target])
    pars = [par0] if cls == "A" else [par0, par0 + 0x410]
    amt0 = rnd.choice([1.0, 0.5, 1000.0, 12000.0])
    v0 = rnd.uniform(-1, 1)
    for j, q in enumerate(pars):                     # class B: both layers set alike (the pad's one setting)
        wf(obj(2 + j) + 4, v0)
        param_at(q, obj(2 + j), amt0)
    c = pick(p, target, lslot)
    recs = [(1000, c, target, lslot)]
    if ccslot is not None:
        recs.append((700, 0x8000 | (1 << 7) | 10, target, ccslot))
    mods(p, recs)
    fn = "env_mod_setup" if cls == "A" else "env_mod_setup_b"
    slot_cmd(target, lslot, c, 1000, fn, pad)
    if ccslot is not None:
        wf(obj(17) + 4, 0.3)
        for q in pars:
            attach(q, 0.7, obj(17), ccslot)
    frames()
    flags(rec=0)
    block()
    flags(rec=1)
    block()
    recd = [{} for _ in pars]
    while st("phase") == 1:
        block()
    for j, q in enumerate(pars):
        recd[j][take_pos()] = heard(q)               # the take's first block
    for i in range(200):
        if i % 3 == 0:
            if ccslot is not None and i % 2:
                wf(obj(17) + 4, rnd.uniform(0, 1))
            else:
                v = rnd.uniform(-1, 1)
                for j in range(len(pars)):
                    wf(obj(2 + j) + 4, v)
        block()
        if st("phase") in (2, 3):
            for j, q in enumerate(pars):
                recd[j][take_pos()] = heard(q)
        if i == 30:
            flags(rec=0)
        if st("phase") == 0 and i > 30:
            break
    k = c & 0x3F
    ok = lane(k)["take"] == 1
    bads = []
    for j, q in enumerate(pars):
        b = replay(q, recd[j], 960, 100)
        bads += b
    playing = lane(k)["ui"] & 1
    if cls == "B" and ccslot is not None and playing:
        before = [heard(q) for q in pars]            # another slot's setup (its CC sent again) while the take plays: the
        n_b = len(stock_b)                           # block it lands in plays the take on both layers (2.6, class B)
        slot_cmd(target, ccslot, 0x8000 | (1 << 7) | 10, 700, fn, pad)
        after = [heard(q) for q in pars]
        if after != before:
            bads.append(("other-slot setup block", [hex(v) for v in before], [hex(v) for v in after]))
        if stock_b[n_b:] != [0x808A]:                # stock's class B setup runs for the CC source (not an LREC code)
            bads.append(("stock class B setup for the CC slot", stock_b[n_b:]))
        del stock_b[n_b:]
    before = [heard(q) for q in pars]
    slot_cmd(target, lslot, c, 1000, fn, pad)        # its own setup while the take plays (2.6): the take plays on in
    after = [heard(q) for q in pars]                 # the block it lands in, each layer
    if not playing or after != before:
        bads.append(("setup block", playing, [hex(v) for v in before], [hex(v) for v in after]))
    call("lr_clear", c)
    block()
    mods(p, [])
    frames(16)
    block()
    return ok and not bads, bads[:3]


PADB = 0x24064000
fail_t = []
for target in TARGETS_A:
    for lslot in range(3):
        cc = [s for s in range(3) if s != lslot]
        ccslot = rnd.choice(cc + [None])
        ok, why = one_target("A", target, lslot, ccslot)
        if not ok:
            fail_t.append(("A", hex(target), lslot, ccslot, why))
check(f"exact replay, Sample / Multi pads: all 17 targets x LREC on slot 1 / 2 / 3, knob alone or knob + CC in another slot "
      f"({len(TARGETS_A) * 3} takes, every replayed block bit for bit; the block a setup of the slot lands in plays the "
      f"take)", fail_t == [], fail_t[:4])
fail_t = []
for target in TARGETS_B:
    for lslot in range(3):
        ccslot = rnd.choice([s for s in range(3) if s != lslot] + [None])
        ok, why = one_target("B", target, lslot, ccslot, 0x0302)
        if not ok:
            fail_t.append(("B", hex(target), lslot, ccslot, why))
check(f"exact replay, Clip / Slicer pads: all 9 targets x 3 slots, both layers ({len(TARGETS_B) * 3} takes; the setup "
      f"block too)", fail_t == [], fail_t[:4])
check("...stock's class B setup never called for an LREC slot", stock_b == [], stock_b)

# =====================================================================================================================
# the sends: FX 1 / FX 2 (fxs_mix) and FX 3 / FX 4 (fxs_mod34)
GUI = 0xC0380000
e.w32(0x24002E6C, GUI)
uc.mem_write(GUI, bytes(0x1000))
mixed = []
e.stub(0x0804DB4C, lambda: mixed.append(fbits(fs0())))
SPAD = 0x24060000
uc.mem_write(SPAD, bytes(0x1000))


def fx_frames(n=16):
    for _ in range(n):
        e.call("fxs_frame")


fader = {"g": 0.5}


def send_mix(b, gp_off):
    """stock's send mix for pad p (id 0x0201 = pad 9): called only while the send is not 0 (as stock does)"""
    def run():
        mixed.clear()
        if fader["g"] > 0:
            uc.reg_write(UC_ARM_REG_S0, fbits(fader["g"]))
            e.call("fxs_mix", 0x24061000, 0x24062000, SPAD, SPAD + gp_off)
        fader["out"] = mixed[0] if mixed else None
    return run


def send34(b):
    def run():
        if fader["g"] > 0:
            uc.reg_write(UC_ARM_REG_S0, fbits(fader["g"]))
            e.call("fxs_mod34", SPAD, b, 0)
            fader["out"] = fbits(fs0()) if fs0() > 0 else None   # fx34.c mixes only a gain above 0
        else:
            fader["out"] = None
    return run


def send_take(dest, run, sb_seq34=None, lfo=False):
    e.w32(SPAD + 0x18, 0x0201)
    c = pick(9, dest, 1)
    recs = [(1000, c, dest, 1)]
    if lfo:
        recs.append((300, 5, dest, 2))               # LFO 2 on slot 3 of the same send
    mods(9, recs)
    fx_frames()
    renders[:] = [run]
    fader["g"] = 0.5
    block(n=2)
    flags(rec=0)
    block()
    flags(rec=1)
    block()
    while st("phase") == 1:
        block()
    recd = {tick_now[0] - g_tstart(): fader["out"]}     # a send's mix runs after the sequencer: this block's now
    gs = [0.5, 0.25, 0.0, 0.0, 0.8, 1.0, 0.33, 0.6]
    for i in range(200):
        if i % 9 == 0:
            fader["g"] = gs[(i // 9) % len(gs)]
        block()
        if st("phase") in (2, 3):
            recd[tick_now[0] - g_tstart()] = fader["out"]
        if i == 30:
            flags(rec=0)
        if st("phase") == 0 and i > 30:
            break
    k = c & 0x3F
    fader["g"] = 0.6                                 # the fader left up
    bad = []
    for i in range(110):
        block()
        pos = (tick_now[0] - g_tstart()) % 960
        want = expect(recd, pos)
        if fader["out"] != want:
            bad.append((pos, fader["out"], want))
    take = lane(k)
    call("lr_clear", c)
    block()
    fader["g"] = 0.37
    block()
    after = fader["out"]
    mods(9, [])
    fx_frames()
    renders[:] = []
    return take, bad, after


for dest, run, name in ((0xD9, send_mix(18, 0x558), "FX 1"), (0xDA, send_mix(19, 0x55C), "FX 2"),
                        (0x14E, send34(18), "FX 3"), (0x14F, send34(19), "FX 4")):
    take, bad, after = send_take(dest, run)
    check(f"{name}: a take of the fader's gain (silent stretches recorded as 0) replays exactly at stock's mix with the fader left at 0.6"
          f" ({take['count']} events)", take["take"] == 1 and bad == [], (take, bad[:4]))
    check(f"...{name} cleared: stock's gain again, bit for bit", after == fbits(0.37), after)
fx = J3 + J3_FXS
check("the LREC slots taken off: no LREC send flag, seq34 back to 0", b32(ST + 208) == 0 and b32(ST + 212) == 0 and b32(fx + 0x5C) == 0,
      (hex(b32(ST + 208)), hex(b32(ST + 212)), hex(b32(fx + 0x5C))))

# =====================================================================================================================
# capture limits: LR_CAP events, then the byte budget
pad_reset()
wf(obj(0) + 4, 0.0)
param_at(FP, obj(0))
make_seq(0, 512, 0)                                  # 512 steps of 32 quarter notes: 15,728,640 ticks
c = pick(9, 0x5C, 1)
mods(9, [(1000, c, 0x5C, 1)])
slot_cmd(0x5C, 1, c, 1000)
frames()
flags(rec=0)
block()
flags(rec=1)
block(16384)
while st("phase") == 1:
    block(16384)
r = random.Random(3)
for i in range(420):                                 # any exponent, any mantissa: 5-byte value deltas
    wf(obj(0) + 4, struct.unpack("<f", struct.pack("<I", r.getrandbits(1) << 31 | r.randint(1, 254) << 23 | r.getrandbits(23)))[0])
    block(16384)
k = c & 0x3F
check("byte budget: a take of large jumps stops capturing (FULL) where its encoding would pass 3000 - 19 bytes",
      lane(k)["ui"] & 8 and st("phase") == 2, lane(k))
flags(play=0)
block()
ev = events(k)
enc = 0
pp, pb = 0, 0
for p_, v in ev:
    vb = fbits(v)
    d = (vb - pb) & 0xFFFFFFFF
    d = d - (1 << 32) if d & 0x80000000 else d
    z = ((d << 1) ^ (d >> 31)) & 0xFFFFFFFF
    enc += max(1, (p_ - pp).bit_length() + 6) // 7 + max(1, z.bit_length() + 6) // 7
    pp, pb = p_, vb
check(f"...{len(ev)} events kept, {enc} bytes of events (<= 2981): every committed take fits the save buffer",
      lane(k)["take"] == 1 and enc <= 2981 and len(ev) < 384 and enc > 2981 - 12, (len(ev), enc))
flags(play=1)
seqs[0].update(base=tick_now[0] - tick_now[0] % 960)
make_seq(0, 512, 6)                                  # 512 x 960 = 491,520 ticks
flags(rec=0)
block(8)
flags(rec=1)
block(8)
while st("phase") == 1:
    block(960)
for i in range(400):
    wf(obj(0) + 4, (i % 7) * 0.125)
    block(960)
check("LR_CAP: small changes every block stop capturing (FULL) at 384 events", lane(k)["ui"] & 8, lane(k))
flags(play=0)
block()
check(f"...the take keeps exactly 384 events", lane(k)["count"] == 384, lane(k)["count"])
flags(play=1, rec=0)
call("lr_clear", c)
block()

# =====================================================================================================================
# the cost per audio block (lr_tick's own instructions; the parameter sum's +1 entry is stock's, as for an LFO slot)
make_seq(0, 4)
pad_reset()
mods(9, [])                                          # the capture tests' lane goes
frames(16)
block()
# 16 lanes on 16 pads: each a pad object of its own
PADS16 = 0xC0300000
lanes16 = []
for i in range(16):
    pd = PADS16 + i * 0x800
    uc.mem_write(pd, bytes(0x800))
    e.w32(pd + 0x18, (i // 4) << 8 | (i % 4))
    wf(obj(i) + 4, 0.1 * i)
    param_at(pd + 0x288 + 4, obj(i))
    c = pick(i, 0x5C, 0)
    lanes16.append((pd, c))
    mods(i, [(1000, c, 0x5C, 0)])
    slot_cmd(0x5C, 0, c, 1000, "env_mod_setup", pd)
frames()
block()


ENG = eng_range()


def cost(nblocks, dt=10, every=None):
    n = [0]

    def hk(u, a, s, d):
        n[0] += 1
    h = uc.hook_add(UC_HOOK_CODE, hk, begin=ENG[0], end=ENG[1] - 1)
    for i in range(nblocks):
        if every:
            every(i)
        block(dt)
    uc.hook_del(h)
    return n[0] / nblocks


idle16 = cost(20)


def gui_cost(n=16):
    """lr_frame's instructions a GUI frame"""
    fcount = [0]
    fh = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: fcount.__setitem__(0, fcount[0] + 1), begin=ENG[0], end=ENG[1] - 1)
    frames(n)
    uc.hook_del(fh)
    return fcount[0] / n


# the GUI side, 16 lanes on 16 pads (one LREC slot each): idle, one cell a frame looked at for a pasted copy, as 2.5;
# while a take is armed or recording, every cell every frame (2.6, below)
gui_idle = gui_cost()
check(f"the GUI side: lr_frame with 16 lanes on 16 pads, no take armed: {gui_idle:.0f} instructions a frame (<= 190, "
      f"2.5: 177)", gui_idle <= 190, gui_idle)
flags(rec=0)
block()
flags(rec=1)
block()
while st("phase") == 1:
    block()
rec_still = cost(20)
gui_rec = gui_cost()
print(f"COST lr_frame per GUI frame, 16 lanes on 16 pads: {gui_idle:.0f} idle, {gui_rec:.0f} while recording")
check(f"...while the take records: {gui_rec:.0f} (<= 1,400: every cell, so a copy pasted meanwhile has its lane before the "
      f"commit)", gui_rec <= 1400, gui_rec)
rec_move = cost(20, every=lambda i: [wf(obj(j) + 4, 0.01 * i + j) for j in range(16)])
while st("phase") != 0:
    flags(rec=0)
    block()
check("16 lanes recorded in one take (each lane with no take records into its own buffer)",
      all(lane(c & 0x3F)["take"] == 1 for _, c in lanes16), [lane(c & 0x3F)["take"] for _, c in lanes16])
play16 = cost(40)
# the parameter sum per voice with the take playing (the hand on `zero`, the lane's entry) vs the knob + an LFO there
cnt = [0]
hh = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cnt.__setitem__(0, cnt[0] + 1), begin=0x0806FB30, end=0x0806FBCC)
pd = lanes16[0][0] + 0x288 + 4
heard(pd)
with_lrec = cnt[0]
uc.hook_del(hh)
for i in range(1, 16):
    call("lr_clear", lanes16[i][1])
block(n=2)
play1 = cost(40)
for i in range(16):
    call("lr_clear", lanes16[i][1])
block(n=2)
empty16 = cost(40)
print(f"COST liverec_eng.o per audio block: 16 empty lanes {empty16:.0f} ({idle16:.0f} before any take), 16 recording "
      f"{rec_still:.0f} (hands still) / {rec_move:.0f} (every hand moving every block), 16 playing {play16:.0f}, 1 playing "
      f"{play1:.0f}")
per_play = (play16 - empty16) / 16
per_still = (rec_still - empty16) / 16
per_move = (rec_move - empty16) / 16
check(f"cost per block: an empty lane {(empty16 - 7) / 16:.0f} (<= 50), a playing lane +{per_play:.0f} (<= 230), a recording lane "
      f"+{per_still:.0f} hand still (<= 150) / +{per_move:.0f} hand moving every block (<= 260); an LFO 2 / 3 is about 467 a "
      f"block (lfo_tick, heavy mix)", (empty16 - 7) / 16 <= 50 and per_play <= 230 and per_still <= 150 and per_move <= 260,
      (empty16, per_play, per_still, per_move))
# the parameter sum with an LREC source vs an LFO source on the same slot: the same stock loop (+1 entry)
cnt = [0]
hh = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cnt.__setitem__(0, cnt[0] + 1), begin=0x0806FB30, end=0x0806FBCC)
attach(pd, 1.0, obj(40), 0)
heard(pd)
with_lfo = cnt[0]
uc.hook_del(hh)
check(f"the parameter sum per voice: {with_lrec} instructions with an LREC take on a slot, {with_lfo} with an LFO there (the same)",
      with_lrec == with_lfo, (with_lrec, with_lfo))

# ---- generations wrap at the code's 7 bits: a lane freed at generation 127 comes back at 0, and its code names it
for i in range(16):
    call("lr_clear", lanes16[i][1])
block(n=2)
k15 = lanes16[15][1] & 0x3F
uc.mem_write(lane_addr(k15) + 8, bytes([127]))       # lane k15 at generation 127, its pad's slot with that code
mods(15, [(1000, 0x2000 | 127 << 6 | k15, 0x5C, 0)])
frames(32)
g127 = (lane(k15)["bound"], lane(k15)["gen"])
mods(15, [])                                         # the slot cleared: the GUI frees the lane
frames(32)
block(n=2)
cw = pick(15, 0x5C, 0)
check(f"a lane freed at generation 127 ({g127}) is picked again at generation {lane(k15)['gen']} (code {cw:#x}): the "
      "code names it (lr_lane_of), its state is not 'no lane'",
      g127 == (2, 127) and cw & 0x3F == k15 and lane(k15)["gen"] < 128 and (cw >> 6) & 0x7F == lane(k15)["gen"]
      and call("lr_ui_state", cw, 0x10F, 0x5C, 0) != 5, (g127, lane(k15), hex(cw)))

# =====================================================================================================================
# bank 2 off: stock's setup gets the code (and drops it), no lane, no pool use
live[0] = 0
pad_reset()
param_at(FP, obj(0))
e.w32(PAD + 0x54C, 0)
perm0 = b32(PERM)
slot_cmd(0x5C, 1, 0x2005, 1000)
check("bank 2 off: an LREC code goes to stock's setup as it is (no list entry, nothing on the parameter, no pool taken)",
      b32(PAD + 0x54C) == 0 and b32(FP + 16) == 0 and b32(PERM) == perm0, (b32(PAD + 0x54C), hex(b32(FP + 16))))
live[0] = 1

print(f"{fails} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
