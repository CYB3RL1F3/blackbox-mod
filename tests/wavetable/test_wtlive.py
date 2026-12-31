"""A sounding Wavetable note follows its pad's rows, live (wt_voice.c THE LIVE ROWS, wt_live, keep, rows_mix; the
crossfade wt_dsp.c wt_render_xf), its Root Note is the one it started at (both engines), a note held in Sustain at
level 0 is parked as stock's sample voice is (park) while Gate / Toggle holds it and ends under Trigger, under Unicorn.

Real firmware runs for: stock's pad and voice-pool constructors, voice start FUN_08058548 (-> wt_find -> wt_source),
the class-A render FUN_08056fd0 -> voice_read -> wt_voice_read -> wt_render_set / wt_render_xf / osc_render, stock's
post-process and envelope, its pad step FUN_08055740 (it frees ended voices); the GUI frame's wt_gui_step (the rows'
mix, the tables a pad keeps, the real cache step drawing a table into a heap block from FUN_08044404). Tables Warm and
Strings put in the cache as the ARM build draws them (host/render_wt.py: byte for byte, test_wtvoice.py).
Checked:
 - IDENTITY: notes of every shape of the render (Sweep 0 / up / down, Detune 0 / 3 / 12 / 50, Unison 3 / 5 / 7, a timed
   Decay and Hold, Position 0..1000) rendered with a GUI frame before every block and no row moved: every block's
   output and every slot byte (but the latch's generation nibble) as the same notes rendered with no GUI frame at all
   (where no live code can run) - the rows' first mix after a boot (a generation step with nothing changed) included;
 - LIVE: Position (the place moved by the change, glided over one block, no step), Sweep (the new rate from where the
   note is), Decay (timed -> timed: the level goes on from where it is, the note ends at the new length; -> Hold: full
   level over one block; Hold -> timed: the fade from full), Detune (5..50: the sides' pitch only, no crossfade; 0 ->
   12: crossfaded), Unison 3 -> 7 (decided by the CPU guard, crossfaded), Wave (crossfaded, from the same phases): each
   reaches the sounding note within a block of the GUI frame that sees it, and the worst sample step of the edit block
   stays within the note's own;
 - THE TABLE A NOTE NEEDS: Wave changed to a table not drawn yet: the sounding note plays its old table (kept in the
   cache, the new one drawn into a block of its own) until the new one is whole, then crossfades to it; a note begun
   meanwhile plays the pad's last table drawn whole; the old table then leaves `want`;
 - ROOT NOTE: Root 60 -> 72 under a sounding Wavetable and Oscillator note: the frequency handed the engine unchanged;
   a new note plays its own pitch at the new Root;
 - SUSTAIN 0: a Gate + Hold note whose envelope sits in Sustain at level 0 stays (its voice kept, silent, nothing
   rendered or charged); Sustain raised, it sounds again; with noise in the reader's buffers before every voice call,
   each parked block is exactly 0.0 on both channels and the run is the clean run, bit for bit; Toggle the same, bit
   for bit; under Trigger (or Launch Mode not set yet, or a note that saw Trigger at any point, or a parked note whose
   pad goes to Trigger) nothing holds the note and it ends in its first block there as before 2.6 (zeros, slot
   untouched, the voice freed after stock's next block, 0 instructions after, at most END_B2 in that block); a parked
   Gate note whose slot holds another note's stamp with Trigger seen stays parked; Oscillator notes alike (Gate /
   Toggle after Trigger included); a parked block handed 120 frames from offset 8 into noisy buffers: all +0.0, the
   frames before the offset untouched, the note kept, its time run by 120 (Wavetable and Oscillator);
 - THE CROSSFADE'S BUFFERS: both renders of a crossfade block add into the reader's buffers, so it clears them first: a
   Wave crossfade over noise is the same block over clean buffers, bit for bit, on both channels (the firmware's own
   render; the reader handed 128 frames, and part blocks whose length is not a multiple of 16, from an offset), and the
   frames outside the span stay as they were;
 - the code is all in bank 2 (no BBEXTRA.BIN: wavetable.c never reaches it); the cost: a note no row reaches spends at
   most LIVE_CHECK instructions a block more than its render chain, an edit block at most 2.6's own bank-2
   instructions on this rig (EDIT_26), a Wave crossfade block at most 2.6's (XF_26), the GUI frame's part at most 2.6's, with no Wavetable pad and with 16.
NOT run: the glass, the app's set path (the rows are written into the store as stock's set does), M7 cycles.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from unicorn.arm_const import UC_ARM_REG_S0, UC_ARM_REG_SP

sys.path.insert(0, "host")
import render_wt as W  # noqa: E402
from emu import RET, STACK, Emu  # noqa: E402

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
fails = 0
PARK_B2 = 500                            # a parked block's bank-2 instructions (426; 741 eight frames a str.w step, 1,148 one)
LIVE_CHECK = 16                          # (the 2.6 base measures 211 instructions to the engine)


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def rf(a):
    return struct.unpack("<f", uc.mem_read(a, 4))[0]


def wf(a, v):
    uc.mem_write(a, struct.pack("<f", v))


SP0 = STACK - 0x100


def call(fn, *args, stack=(), count=50_000_000):
    for i, v in enumerate(stack):
        e.w32(SP0 + 4 * i, v)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=count)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return"
    return uc.reg_read(UC_ARM_REG_R0)


# ---- SDRAM: master.c's block, CYBERBOX's, a heap with room; Warm and Strings in the cache ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
SLOTS, GUARD, IDX = AREA + 0xF0, AREA + 0xD4, AREA + 0x9C
J3H = open("src/core/j3.h").read()


def j3_offset(name):
    import re
    env = {}
    for m in re.finditer(r"^#define\s+(J3_\w+)\s+(.+?)\s*(/\*.*)?$", J3H, re.M):
        env[m.group(1)] = m.group(2).replace("u", "") if "0x" in m.group(2) else m.group(2).rstrip("u")
    def ev(k):
        x = env[k]
        for kk in sorted(env, key=len, reverse=True):
            if kk in x and kk != k:
                x = x.replace(kk, f"({ev(kk)})")
        return eval(x)
    return ev(name)


try:
    LIVE = J3 + j3_offset("J3_WTLIVE")
except KeyError:                                         # (an image without the live rows: its checks fail, not crash)
    LIVE = J3 + 0x8000
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x2400008C, 0xC3100000)
e.w32(0x24000088, 0xC4000000)
e.w32(0x24002E7C, 0)
e.meter_up()
for a in (0x08087FD8, 0x08088024):                       # the RTOS critical section (one task here)
    e.stub(a)
AUDIO_BLOCKS = 0x2400A58C
TAB = {1: 0xC3800000, 2: 0xC3830000}                     # Warm (P_WT 2), Strings (P_WT 3)
for t, a in TAB.items():
    uc.mem_write(a, W.table(t).tobytes())


def cache_reset(tables=(1, 2)):
    slots = list(tables) + [-1] * (8 - len(tables))
    uc.mem_write(AREA, struct.pack("<II8b8B8I8I", 0x43545733, 1, *slots, *[8 if t >= 0 else 0 for t in slots],
                                   *[1] * 8, *[TAB.get(t, 0) for t in slots]))


cache_reset()

# ---- pad 0's settings, in the app's store layout {vt, entries, type, count, cap}: chop_defaults' order ----
APP_PADS = 0x24020088 + 0x1840
ENTRIES = 0x24064000
P = dict(MODE=0x8B, MULTISAM=0xEA, CHOP=0x14D, WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165, OSC=0x13D,
         WIDTH=0x13E, SUB=0x13F, SYNC=0x140, FM=0x141, RATIO=0x142, UNISON=0x164)
ORDER = ("MODE", "MULTISAM", "CHOP", "WT", "POS", "SWEEP", "DECAY", "DETUNE", "OSC", "WIDTH", "SUB", "SYNC", "FM",
         "RATIO", "UNISON")
HOLD = 24


def settings(**kw):
    vals = dict(MODE=0, MULTISAM=0, CHOP=0, WT=2, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0, OSC=0, WIDTH=50, SUB=0, SYNC=0,
                FM=0, RATIO=1, UNISON=0)
    vals.update(kw)
    uc.mem_write(ENTRIES, b"".join(struct.pack("<HHi", P[k], 0, vals[k]) for k in ORDER))
    uc.mem_write(APP_PADS, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(ORDER), 110))


def setrow(k, v):
    """a row set in place, as stock's store set does"""
    e.w32(ENTRIES + 8 * ORDER.index(k) + 4, v)


# ---- the engine ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC0100000, 0xC0200000, 0xC0300000, 0xC0400000, 0xC0500000
SCR, TMP, VOUT, MIX = 0xC0600000, 0xC0610000, 0xC0620000, 0xC0630000
FR = 128
call(0x08055450, PAD)
call(0x0805BE88, POOL)
PAD_IMAGE, POOL_IMAGE = bytes(uc.mem_read(PAD, 0x1000)), bytes(uc.mem_read(POOL, 0xB000))


def fresh_pad(launch=2, A=0.0, D=0.0, S=1.0, R=0.3, root=0, poly=8):
    uc.mem_write(PAD, PAD_IMAGE)
    uc.mem_write(POOL, POOL_IMAGE)
    e.w32(PAD + 0x18, 0)
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    e.w32(ZPOOL, 0)
    e.w32(ZPOOL + 4, 0)
    e.w32(PAD + 0x110, poly)
    uc.mem_write(PAD + 0x11C, bytes([launch]))
    e.w32(PAD + 0x554, root)
    for off, v in ((0x370, A), (0x378, D), (0x384, S), (0x380, R)):
        wf(PAD + off, v)
    uc.mem_write(SLOTS, bytes(32 * 0x40))
    uc.mem_write(GUARD, bytes(SLOTS - GUARD))


def start(note):
    call(0x08058548, PAD, CTX, 0, note, stack=(100, ENG, 1))
    n = e.r32(PAD + 0x6C)
    return e.r32(PAD + 0x2C + 4 * (n - 1)) & 0xFFFFFFFF if n else 0


def voices():
    return [e.r32(PAD + 0x2C + 4 * i) & 0xFFFFFFFF for i in range(max(0, e.r32(PAD + 0x6C)))]


def slot(v):
    return SLOTS + ((v - POOL) // 0x540) * 0x40


DIRTY = [None]                                           # a numpy Generator: the reader's buffers hold noise


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)
    if DIRTY[0] is not None and addr != MIX:             # finite noise, as scratch a previous voice has left
        uc.mem_write(addr + 0x100, (DIRTY[0].standard_normal(2 * frames).astype(np.float32) * 0.5).tobytes())


handed, seen = {}, {}


def at_post(u, addr, size, data):
    handed["l"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100, 4 * FR)), np.float32).copy()
    handed["r"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100 + 4 * FR, 4 * FR)), np.float32).copy()


def at_engine(u, addr, size, data):
    seen["cycles"] = struct.unpack("<f", struct.pack("<I", uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]


uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)
for nm in ("wt_render_set", "wt_render_xf", "osc_render"):
    if nm in e.sym:
        uc.hook_add(UC_HOOK_CODE, at_engine, begin=e.sym[nm] & ~1, end=e.sym[nm] & ~1)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
icache, b2count, counting = {}, [0], [False]


def on_block(u, addr, size, _):
    if counting[0]:
        k = icache.get(addr)
        if k is None:
            k = icache[addr] = len(list(md.disasm(bytes(u.mem_read(addr, size)), addr)))
        b2count[0] += k


uc.hook_add(UC_HOOK_BLOCK, on_block, begin=0x08100000, end=0x081BFFFF)
ITCM_END = e.sym.get("__itcm_end", 0x400)   # 2.7: bank 2's code that runs from ITCM (itcm.list) counts as bank 2's
if ITCM_END > 0x400:
    uc.hook_add(UC_HOOK_BLOCK, on_block, begin=0x400, end=ITCM_END - 1)
blocks = [0]


def block():
    """one engine block: every active voice rendered, then the pad's step -> {voice: (l, r, bank-2 instructions)}"""
    blocks[0] += 1
    e.w32(AUDIO_BLOCKS, blocks[0])
    out = {}
    for v in voices():
        if e.r8(v):
            for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
                buf(a, f, s)
            handed.clear()
            b2count[0] = 0
            counting[0] = True
            call(0x08056FD0, PAD, v, SCR, TMP, stack=(VOUT, MIX))
            counting[0] = False
            z = np.zeros(FR, np.float32)
            out[v] = (handed.get("l", z), handed.get("r", z), b2count[0])
    call(0x08055740, PAD, ENG)
    return out


MGR = 0xC3700000                                         # the disk task's file manager: an empty queue (+0x120 = +0x124)
uc.mem_write(MGR, bytes(0x200))


def disk(force=True):
    """one pass of the disk task's file step: wt_fileop (live_scan, once an audio block; force: as if a block had passed
    since the last) -> its instructions in bank 2"""
    if force:
        uc.mem_write(LIVE + 6, bytes([(e.r32(AUDIO_BLOCKS) + 1) & 0xFF]))
    b2count[0] = 0
    counting[0] = True
    call("wt_fileop", AREA, MGR, count=50_000_000)
    counting[0] = False
    return b2count[0]


def gui(count=400_000_000):
    """a disk pass, then one GUI frame's wt_gui_step -> the GUI frame's instructions in bank 2"""
    disk()
    b2count[0] = 0
    counting[0] = True
    call("wt_gui_step", AREA, count=count)
    counting[0] = False
    return b2count[0]


def live():
    d = bytes(uc.mem_read(LIVE, 0x2C))
    return dict(hash=struct.unpack_from("<I", d)[0], gen=d[4], noroom=d[5], keep=struct.unpack_from("<I", d, 8)[0],
                lr=list(d[12:28]), lrs=list(d[28:44]))


def lv(v):
    return bytes(uc.mem_read(slot(v) + 16 + 45, 3))


def tab_of(v):
    return struct.unpack("<b", uc.mem_read(slot(v) + 14, 1))[0]


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)))


def step(x):
    return float(np.max(np.abs(np.diff(np.asarray(x, np.float64)))))


def run(kw, note=60, nblk=12, frames=False, edits=None, launch=2, S=1.0, root=0):
    """a note on a fresh pad: per block (l, r, instr), the slot after each block; edits {block: (row, value)}"""
    settings(**kw)
    fresh_pad(launch, S=S, root=root)
    v = start(note)
    outs, slots = [], []
    for b in range(nblk):
        for k, val in (edits or {}).get(b, ()):
            if k == "ROOT":
                e.w32(PAD + 0x554, val)
            elif k == "SUSTAIN":
                wf(PAD + 0x384, val)
            else:
                setrow(k, val)
        if frames:
            gui()
        o = block()
        outs.append(o.get(v, (np.zeros(FR, np.float32), np.zeros(FR, np.float32), 0)))
        slots.append(bytes(uc.mem_read(slot(v), 0x40)))
    return v, outs, slots


def same_but_gen(a, b):
    return a[:63] == b[:63] and (a[63] & ~15) == (b[63] & ~15)


# ---- 0. the image: all in bank 2 ----
NEW = ("wt_live", "park", "wt_render_xf")
syms = {n: e.sym.get(n, 0) for n in NEW}
check(f"the new code is bank 2's (wt_live, park, wt_render_xf; keep and rows_mix inlined into wt_gui_step: "
      f"{[hex(a) for a in syms.values()]}): "
      "without BBEXTRA.BIN wavetable.c never reaches the reader, as before",
      all(0x08100000 <= a < 0x081C0000 for a in syms.values()), syms)

# ---- 1. identity: no row moved, GUI frames or none ----
CASES = [dict(), dict(SWEEP=1000, DECAY=9), dict(SWEEP=-700, POS=1000, DECAY=3), dict(DETUNE=3), dict(DETUNE=12),
         dict(DETUNE=50, UNISON=1), dict(DETUNE=20, UNISON=2, SWEEP=300, POS=400), dict(POS=650, DETUNE=12, DECAY=0),
         dict(WT=3, DETUNE=12, SWEEP=500)]
idt = []
for kw in CASES:
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    _, a_out, a_sl = run(kw, nblk=10, frames=False)
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    _, b_out, b_sl = run(kw, nblk=10, frames=True)
    idt.append(all(np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) for x, y in zip(a_out, b_out))
               and all(same_but_gen(x, y) for x, y in zip(a_sl, b_sl)) and rms(b_out[-1][0]) > 0.001)
check(f"IDENTITY: {len(CASES)} notes (Sweep 0 / up / down, Detune 0 / 3 / 12 / 50, Unison 3 / 5 / 7, Decay 0.1 s / 1 s "
      "/ 4 s / Hold, Position 0..1000, Warm and Strings): with a GUI frame before every block and no row moved, every "
      "block's output and every slot byte (but the generation nibble) as with no GUI frame (where no live code runs)",
      all(idt), idt)
# another pad's row moved: the generation steps, this pad's rows did not. Every block from the note's second goes through
# wt_live (it takes the rows again: dpos, dur, the guard's decision) and must leave the note as it was
wl_in = [0]
h_wl = uc.hook_add(UC_HOOK_CODE, lambda u, a, s_, d: wl_in.__setitem__(0, wl_in[0] + 1),
                   begin=e.sym["wt_live"] & ~1, end=e.sym["wt_live"] & ~1)
GCASES = CASES + [dict(SWEEP=-991, DECAY=0), dict(SWEEP=333, DECAY=5), dict(SWEEP=-123, POS=500),
                  dict(SWEEP=300, POS=400), dict(SWEEP=1000, DECAY=0), dict(SWEEP=-1000, POS=1000, DECAY=1)]
gid, entered = [], []


def gen_run(kw, bump, nblk=40):
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    settings(**kw)
    fresh_pad(2)
    v = start(60)
    outs, slots, act = [], [], 0
    wl_in[0] = 0
    for b in range(nblk):
        if bump and b >= 1:
            uc.mem_write(LIVE + 4, bytes([(e.r8(LIVE + 4) + 1) & 15]))
        act += b >= 1 and v in voices() and e.r8(v) != 0
        o = block()
        outs.append(o.get(v, (np.zeros(FR, np.float32), np.zeros(FR, np.float32), 0)))
        slots.append(bytes(uc.mem_read(slot(v), 0x40)))
    return outs, slots, (wl_in[0], act)


for kw in GCASES:
    a_out, a_sl, _ = gen_run(kw, False)
    b_out, b_sl, n_in = gen_run(kw, True)
    entered.append(n_in)
    gid.append(all(np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) for x, y in zip(a_out, b_out))
               and all(same_but_gen(x, y) for x, y in zip(a_sl, b_sl)) and max(rms(x[0]) for x in b_out) > 0.001)
uc.hook_del(h_wl)
check(f"IDENTITY (another pad's edit): {len(GCASES)} notes (the shapes above, Sweep -100 % .. +100 % with Decay 0.1 s .. "
      f"Hold): the generation stepped before every block from the second, no row of this pad moved: wt_live taken every "
      f"block it sounds ({sum(x[0] for x in entered)} of {sum(x[1] for x in entered)}), every block's output and every slot byte (but the generation nibble: "
      "Sweep's rate, the length, the guard's decision) as the same note with the generation left alone",
      all(gid) and all(x[0] == x[1] > 30 for x in entered), (gid, entered))
uc.mem_write(LIVE, bytes(0x40))
cache_reset()
gui()
g0 = live()["gen"]
gui()
check(f"the GUI's mix: a frame with nothing moved leaves gen alone ({g0} -> {live()['gen']}); a row set moves it",
      live()["gen"] == g0)
setrow("POS", 123)
gui()
check("...(Position set in place: gen + 1)", live()["gen"] == (g0 + 1) & 15, live())

# ---- 2. live rows ----
BASEKW = dict(WT=2, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0)


def sounded(kw, edits, nblk=12, note=60):
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    settings(**kw)
    gui()
    return run(kw, note=note, nblk=nblk, frames=True, edits=edits)


v, o, sl = sounded(BASEKW, {6: (("POS", 1000),)})
_, o0, _ = sounded(BASEKW, {})
pos = [struct.unpack_from("<f", s, 16 + 20)[0] for s in sl]
nat = max(step(x[0]) for x in o0[2:])
check(f"Position 0 -> 100 % under a sounding note (Sweep 0): its place glides 0 -> 7 across the GUI frame's block "
      f"({pos[5]:.3f} -> {pos[6]:.3f}) and stays; the blocks after differ from the note left alone; the edit block's "
      f"worst step {step(o[6][0]):.4f} within the note's own {nat:.4f} x 1.5",
      pos[5] == 0.0 and abs(pos[6] - 7.0) < 1e-4 and abs(pos[-1] - 7.0) < 1e-4
      and not np.array_equal(o[8][0], o0[8][0]) and step(o[6][0]) <= 1.5 * nat, (pos, step(o[6][0]), nat))
v, o, sl = sounded(dict(BASEKW, DECAY=11), {5: (("SWEEP", 1000),)})
dp = [struct.unpack_from("<f", s, 16 + 24)[0] for s in sl]
want = 1000 * (7 / 1000) / (6 * 48000)
check(f"Sweep 0 -> +100 % (Decay 6 s): the note's rate becomes the new one ({dp[4]} -> {dp[5]:.3e}, want {want:.3e}) "
      "and its place moves on from where it is", dp[4] == 0.0 and abs(dp[5] - np.float32(want)) < 1e-12
      and struct.unpack_from("<f", sl[-1], 16 + 20)[0] > 0.0, dp[3:7])
v, o, sl = sounded(dict(BASEKW, DECAY=11), {6: (("DECAY", 5),)}, nblk=40)
t = [struct.unpack_from("<II", s, 16 + 12) for s in sl]
lev = lambda tt, d: np.cos(np.pi / 2 * tt / d)
check(f"Decay 6 s -> 1 s at 0.016 s: the note's time scaled with its length (t {t[5][0]} of {t[5][1]} -> {t[6][0] - 128} "
      f"of {t[6][1]}): its level goes on from where it is ({lev(*t[5]):.6f} -> {lev(t[6][0] - 128, t[6][1]):.6f}), the "
      "edit block without a step", t[6][1] == 48000 and abs((t[6][0] - 128) / 48000 - t[5][0] / 288000) < 2e-5
      and abs(lev(*t[5]) - lev(t[6][0] - 128, t[6][1])) < 1e-4 and step(o[6][0]) <= 1.5 * max(step(x[0]) for x in o[2:6]),
      t[4:8])
v, o, sl = sounded(dict(BASEKW, DETUNE=12), {5: (("DETUNE", 30),)})
check("Detune 12 -> 30: the slot's Detune 30, no crossfade (only the sides' pitch moves; wt_render_xf not reached), the "
      "edit block without a step", sl[5][15] == 30 and sl[4][15] == 12 and step(o[5][0]) <= 1.5 * max(step(x[0]) for x in o[1:5]),
      (sl[5][15], step(o[5][0])))
v, o, sl = sounded(BASEKW, {5: (("DETUNE", 12),)})
_, on, _ = sounded(dict(BASEKW, DETUNE=12), {})
check(f"Detune 0 -> 12: crossfaded over the block (worst step {step(o[5][0]):.4f}, the note's own "
      f"{max(step(x[0]) for x in o[1:5]):.4f}), then the three oscillators of a note begun at Detune 12 (its oscs 3)",
      sl[5][15] == 12 and sl[5][16 + 44] == 3 and step(o[5][0]) <= 1.5 * max(step(x[0]) for x in on[1:]), (sl[5][15], sl[5][16 + 44]))
v, o, sl = sounded(dict(BASEKW, DETUNE=20), {5: (("UNISON", 2),)})
check(f"Unison 3 -> 7 (Detune 20): the guard lets it in (oscs {sl[4][16 + 44]} -> {sl[5][16 + 44]}), crossfaded, no step",
      sl[4][16 + 44] == 3 and sl[5][16 + 44] == 7 and step(o[5][0]) <= 1.5 * max(step(x[0]) for x in o[1:5]))
# the guard with no room (the block before's Wavetable total at OSC_CEIL): a live Detune 0 -> 12 makes the note LITE (its
# sides never added, oscs 1), charged as LITE, sounding as a LITE note (as one begun at Detune 12 then: Detune 0's sound)
OSC_CEIL, LITE_COST = 3200 * 128, (105 + 40) * FR


def full_guard(kw, edits, nblk=10):
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    settings(**kw)
    gui()
    fresh_pad(2)
    v = start(60)
    outs, slots, charged = [], [], []
    for b in range(nblk):
        for k, val in edits.get(b, ()):
            setrow(k, val)
        gui()
        e.w32(GUARD, blocks[0])                              # the block before: ours, its Wavetable notes at the ceiling
        e.w32(GUARD + 0x14, OSC_CEIL)
        o = block()
        outs.append(o.get(v, (np.zeros(FR, np.float32), np.zeros(FR, np.float32), 0)))
        slots.append(bytes(uc.mem_read(slot(v), 0x40)))
        charged.append(e.r32(GUARD + 0x14))
    return outs, slots, charged


fo, fs, fc = full_guard(BASEKW, {5: (("DETUNE", 12),)})
ro, _, _ = full_guard(BASEKW, {})
lo_, ls_, _ = full_guard(dict(BASEKW, DETUNE=12), {})
check(f"Detune 0 -> 12 with no room in the guard: the note goes LITE (lite {fs[5][13]}, Detune {fs[5][15]}, oscs "
      f"{fs[5][16 + 44]}), charged as LITE every block ({sorted(set(fc))}, LITE {LITE_COST}), its output every block as "
      f"the note left alone and as a note begun LITE at Detune 12 (lite {ls_[0][13]})",
      fs[4][15] == 0 and fs[5][13] == 1 and fs[5][15] == 12 and fs[5][16 + 44] == 1 and set(fc) == {LITE_COST}
      and ls_[0][13] == 1 and all(np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) for x, y in zip(fo, ro))
      and all(np.array_equal(x[0], y[0]) and np.array_equal(x[1], y[1]) for x, y in zip(fo, lo_)) and rms(fo[-1][0]) > 0.01,
      (fs[5][13:16], fs[5][16 + 44], fc))
v, o, sl = sounded(dict(BASEKW, DETUNE=12), {5: (("WT", 3),)})
_, os_, _ = sounded(dict(BASEKW, DETUNE=12, WT=3), {})
spec = lambda x: np.abs(np.fft.rfft(np.concatenate([y[0] for y in x])))
ref_w, ref_s, got = spec(o[1:4]), spec(os_[8:11]), spec(o[8:11])
cos = lambda a, b: float(a @ b / np.linalg.norm(a) / np.linalg.norm(b))
check(f"Wave Warm -> Strings (both drawn): the slot's table 2 from the GUI frame's block, crossfaded (no step), and the "
      f"note's spectrum after it that of Strings (cos {cos(got, ref_s):.3f} vs Warm's {cos(got, ref_w):.3f})",
      tab_of(v) == 2 and sl[4][14] == 1 and sl[5][14] == 2 and cos(got, ref_s) > cos(got, ref_w)
      and step(o[5][0]) <= 1.5 * max(step(x[0]) for x in o[1:5]), (sl[4][14], sl[5][14]))
v, o, sl = sounded(dict(BASEKW, DECAY=3), {150: (("DECAY", HOLD),)}, nblk=156)
r4, r8 = rms(np.concatenate([x[0] for x in o[144:150]])), rms(np.concatenate([x[0] for x in o[151:156]]))
check(f"Decay 0.5 s -> Hold at 0.4 s (level {lev(149 * 128, 24000):.2f}): a Hold note from there (dur 0xffffffff), its "
      f"level up to full over the edit block (rms {r4:.3f} -> {r8:.3f}), crossfaded: its worst step "
      f"{step(o[150][0]):.4f} within twice the note's own", struct.unpack_from("<I", sl[150], 16 + 16)[0] == 0xFFFFFFFF
      and r8 > 2.5 * r4 and step(o[150][0]) <= 2.0 * max(step(x[0]) for x in o[100:150]), (r4, r8))
v, o, sl = sounded(dict(BASEKW, DECAY=HOLD), {5: (("DECAY", 5),)}, nblk=10)
td = struct.unpack_from("<II", sl[5], 16 + 12)
check(f"Hold -> 1 s: the fade starts at full level, past the note's fade-in (t {td[0]} = 96 + the block, of {td[1]}), "
      "the edit block without a step", td == (96 + 128, 48000) and step(o[5][0]) <= 1.5 * max(step(x[0]) for x in o[1:5]), td)

# ---- 3. the table a note needs ----
cache_reset((1,))
uc.mem_write(LIVE, bytes(0x40))
settings(**BASEKW)
fresh_pad(2)
for _ in range(3):
    gui()
    blocks[0] += 1
    e.w32(AUDIO_BLOCKS, blocks[0])
lr0 = live()["lr"][0]
v = start(60)
for _ in range(3):
    gui()
    block()
setrow("WT", 5)                                          # Glass: not drawn
frames_, rm, tabs = 0, [], []
for i in range(80):
    gui()
    o = block()
    rm.append(rms(o[v][0]) if v in o else 0.0)
    tabs.append(tab_of(v))
    if i == 4:
        v2 = start(64)                                   # a note begun while Glass is drawn
    if i == 5:
        tab2 = tab_of(v2) if v2 else None
    if tab_of(v) == 4:
        frames_ = i
        break
ca = bytes(uc.mem_read(AREA + 8, 16))
check(f"THE TABLE A NOTE NEEDS: the pad's last table drawn whole kept ({lr0} = Warm + 1); Wave -> Glass (not drawn): the "
      f"note goes on with Warm, never silent (block rms min {min(rm[:-1]):.4f} over {len(rm) - 1} blocks), while the GUI "
      f"draws Glass into a block of its own (cache tables {list(struct.unpack('<8b', ca[:8]))}), then plays Glass",
      lr0 == 2 and frames_ > 5 and min(rm[:-1]) > 0.01 and tabs[-1] == 4 and 1 in struct.unpack("<8b", ca[:8]),
      (lr0, frames_, rm[:6]))
check(f"...a note begun meanwhile plays Warm (the slot's table {tab2}), waiting for Glass", tab2 == 1, tab2)
for _ in range(4):
    gui()
    block()
check(f"...and once every note plays Glass the pad keeps Glass (lr {live()['lr'][0]}), Warm leaves `want`",
      live()["lr"][0] == 5 and tab_of(v2) == 4, (live()["lr"][0], tab_of(v2)))

# ---- 4. the Root Note a note started at ----
cache_reset()
for osc in (0, 1):
    kw = dict(BASEKW, OSC=4 if osc else 0)
    settings(**kw)
    fresh_pad(2)
    v = start(72)
    cyc = []
    for b in range(6):
        if b == 3:
            e.w32(PAD + 0x554, 72)                        # Root C4 -> C5 under the note
        block()
        cyc.append(seen.get("cycles"))
    v2 = start(72)
    block()
    check(f"ROOT NOTE ({'Oscillator' if osc else 'Wavetable'}): Root 60 -> 72 under a sounding C5: the frequency handed the "
          f"engine stays {cyc[2] * 48000:.2f} Hz ({cyc[5] * 48000:.2f} after); a new C5 at Root 72 plays "
          f"{seen.get('cycles') * 48000:.2f} Hz", cyc[2] == cyc[5] and abs(cyc[2] * 48000 - 523.2511) < 0.05
          and abs(seen.get("cycles") * 48000 - 523.2511) < 0.05, cyc)

# ---- 5. Sustain 0: parked while held (Gate / Toggle), ended under Trigger ----
def sustain0(launch=2):
    settings(**BASEKW)
    fresh_pad(launch, A=0.0, D=0.02, S=0.0, R=0.1)
    v = start(60)
    st, rr, b2, lr = [], [], [], []
    for b in range(70):
        if b == 50:
            wf(PAD + 0x384, 0.5)                         # Sustain raised under the held key
        o = block()
        st.append((e.r8(v + 0x2C), len(voices())))
        rr.append(rms(o[v][0]) if v in o else -1)
        b2.append(o[v][2] if v in o else 0)
        lr.append(np.concatenate([o[v][0], o[v][1]]) if v in o else np.full(2 * FR, np.nan, np.float32))
    return st, rr, b2, np.array(lr)


st, rr, b2, clean = sustain0()
parked = [i for i in range(50) if st[i][0] == 3 and rr[i] == 0.0]
check(f"SUSTAIN 0: the Gate + Hold note in Sustain at level 0 is parked, its voice kept ({len(parked)} silent blocks in "
      f"Sustain, voices {st[49][1]}), as stock's sample voice; Sustain 0.5: it sounds again (block rms {rr[55]:.4f})",
      len(parked) > 20 and st[49][1] == 1 and rr[55] > 0.01, (st[40:52], rr[48:56]))
pk = [i for i in parked if i > 2]
pc = max(b2[i] for i in pk) if pk else -1
check(f"...a parked block's bank-2 instructions (the reader, the zeros, the time): {pc}, at most PARK_B2 {PARK_B2}",
      0 < pc <= PARK_B2, pc)
# the same note with the reader's buffers full of noise before every voice call: park writes every frame of both
# channels, so each parked block is exactly 0.0 left and right, and the whole run is the clean one, bit for bit
DIRTY[0] = np.random.default_rng(1)
st_d, rr_d, b2_d, dirty = sustain0()
DIRTY[0] = None
zero = [i for i in parked if np.all(dirty[i] == 0.0) and not np.signbit(dirty[i]).any()]
diff = [i for i in range(70) if clean[i].tobytes() != dirty[i].tobytes()]
check(f"...with noise in the reader's buffers: {len(zero)} of {len(parked)} parked blocks exactly 0.0 on both channels, "
      f"{len(diff)} of 70 blocks differ from the clean run", len(parked) > 20 and len(zero) == len(parked) and not diff
      and st_d == st, (sorted(set(parked) - set(zero))[:8], diff[:8]))

# Toggle holds a note as Gate does: parked the same, bit for bit, and back when Sustain rises
st_t, rr_t, b2_t, tog = sustain0(3)
check(f"SUSTAIN 0 (Toggle): parked as under Gate ({sum(1 for i in parked if st_t[i] == st[i] and rr_t[i] == 0.0)} of "
      f"{len(parked)} blocks), voices {st_t[49][1]}; Sustain 0.5: it sounds again (block rms {rr_t[55]:.4f}); the run is "
      f"the Gate run, bit for bit", st_t == st and tog.tobytes() == clean.tobytes() and rr_t[55] > 0.01,
      (st_t[40:52], rr_t[48:56]))


# Under Trigger nothing can hold the note (stock ignores letting go there), so in Sustain at 0 it ends as before 2.6:
# the reader writes the block's zeros and returns 1 before reading or marking anything (the slot untouched), stock takes
# the end (stage 4) and frees the voice after its next block, and nothing of it runs again (0 instructions; Sustain
# raised brings nothing). The 2.6 base (no park) measures the same output, stages and voices, bit for bit, in each case.
END_B2 = 1043                            # the ending block's bank-2 instructions (the base's 1,007; 1,024 / 1,034 now)


def sus0(launch, launches=None, kw=None, nblk=60, poke=None):
    """a Hold note decaying into Sustain 0 at 50; launches {block: Launch Mode set before it}; poke(v) before a block
    (-> bool: it acted) -> per block (stage, voices, l+r, bank-2 instructions, slot before, slot after)"""
    settings(**(kw or BASEKW))
    fresh_pad(launch, A=0.0, D=0.02, S=0.0, R=0.1)
    v = start(60)
    rows = []
    for b in range(nblk):
        if launches and b in launches:
            uc.mem_write(PAD + 0x11C, bytes([launches[b]]))
        if b == 50:
            wf(PAD + 0x384, 0.5)
        if poke:
            poke(b, v)
        sb = bytes(uc.mem_read(slot(v), 0x40))
        o = block()
        x = o.get(v)
        rows.append((e.r8(v + 0x2C), len(voices()), None if x is None else np.concatenate([x[0], x[1]]),
                     0 if x is None else x[2], sb, bytes(uc.mem_read(slot(v), 0x40))))
    return v, rows


def ended_at(rows, q, ref, name):
    """the note ends in block q exactly as before 2.6; blocks before q are the held run's (ref), bit for bit"""
    pre = all(rows[i][2] is not None and rows[i][2].tobytes() == ref[i].tobytes() for i in range(q))
    endb = rows[q][2]
    zero = endb is not None and np.all(endb == 0.0) and not np.signbit(endb).any()
    gone = rows[q][0] == 4 and rows[q][1] == 1 and all(r[1] == 0 for r in rows[q + 1:])
    after = sum(r[3] for r in rows[q + 2:]) + sum(r[2] is not None for r in rows[q + 2:])
    check(f"SUSTAIN 0 ({name}): the note ends in its first block in Sustain at 0 (block {q}): its blocks before are the "
          f"held note's, bit for bit ({pre}); that block +0.0 on both channels ({zero}), its slot untouched "
          f"({rows[q][4] == rows[q][5]}), {rows[q][3]} bank-2 instructions (at most END_B2 {END_B2}); stock takes the end "
          f"(stage {rows[q][0]}) and frees the voice after the next block (voices {[r[1] for r in rows[q:q + 3]]}), 0 "
          f"instructions after ({after}), Sustain raised at 50 brings nothing back", pre and zero and gone and after == 0
          and rows[q][4] == rows[q][5] and 0 < rows[q][3] <= END_B2, ([(r[0], r[1], r[3]) for r in rows[q - 2:q + 3]]))


q0 = parked[0]
_, tr = sus0(1)
ended_at(tr, q0, clean, "Trigger")
_, t0r = sus0(0)
ended_at(t0r, q0, clean, "Launch Mode not set yet, as Trigger")
# a note that saw Trigger at any point (as the Hold rule counts it): back in Gate before Sustain 0, it still ends
_, sw = sus0(2, {1: 1, 3: 2})
ended_at(sw, q0, clean, "Gate, Trigger at blocks 1-2, Gate again")
# a parked Gate note whose pad goes to Trigger: nothing holds it any more, it ends in the next block
_, pk2 = sus0(2, {40: 1})
ended_at(pk2, 40, clean, "parked under Gate, Launch Mode -> Trigger at block 40")


# a parked Gate note whose slot is not its own (another note's stamp, Trigger seen: what a slot left by an earlier note
# holds): that slot's Trigger is not the note's, so it stays parked (the slot taken afresh for it)
def stale(b, v):
    if b == 40:
        e.w32(slot(v) + 4, e.r32(v + 8) ^ 0x100)
        uc.mem_write(slot(v) + 12, b"\x01")


_, stl = sus0(2, poke=stale, nblk=52)
check(f"SUSTAIN 0 (Gate, parked, its slot another note's with Trigger seen at block 40): still parked (voices "
      f"{[r[1] for r in stl[38:44]]}, silent {all(not np.any(r[2]) for r in stl[38:50])}), the slot the note's again "
      f"(trig {stl[41][5][12]}), back when Sustain rises", all(r[1] == 1 for r in stl[38:52])
      and all(r[2] is not None and not np.any(r[2]) for r in stl[38:50]) and stl[41][5][12] == 0
      and rms(stl[51][2]) > 0.01, [(r[0], r[1], r[3]) for r in stl[38:44]])
# an Oscillator note the same way: Trigger ends, Gate / Toggle park (test_oscvoice.py: the render's side)
OSCKW = dict(BASEKW, OSC=1)
_, og = sus0(2, kw=OSCKW, nblk=56)
oq = next((i for i, r in enumerate(og) if r[0] == 3 and r[2] is not None and not np.any(r[2])), -1)
_, ot = sus0(3, kw=OSCKW, nblk=56)
check(f"SUSTAIN 0 (Oscillator, Gate / Toggle): parked from block {oq}, voices {og[49][1]} / {ot[49][1]}, back when "
      f"Sustain rises (rms {rms(og[55][2]) if og[55][2] is not None else -1:.4f}); Toggle the Gate run bit for bit",
      oq > 0 and og[49][1] == 1 and og[55][2] is not None and rms(og[55][2]) > 0.01
      and all((a[2] is None) == (b[2] is None) and (a[2] is None or a[2].tobytes() == b[2].tobytes())
              for a, b in zip(og, ot)), (oq, og[49][:2], ot[49][:2]))
_, otr = sus0(1, kw=OSCKW, nblk=56)
ended_at(otr, oq, [r[2] for r in og], "Oscillator, Trigger")
# an Oscillator note that saw Trigger at any point: back in Gate / Toggle before Sustain 0, it still ends (its slot's
# Trigger counts for an Oscillator slot as for a Wavetable one)
_, osw = sus0(2, {1: 1, 3: 2}, kw=OSCKW, nblk=56)
ended_at(osw, oq, [r[2] for r in og], "Oscillator, Gate, Trigger at blocks 1-2, Gate again")
_, otw = sus0(3, {1: 1, 3: 3}, kw=OSCKW, nblk=56)
ended_at(otw, oq, [r[2] for r in og], "Oscillator, Toggle, Trigger at blocks 1-2, Toggle again")


# a parked block the reader is handed part of (n frames from an offset, n not a multiple of 16), the buffers full of
# noise: park writes +0.0 to every frame of [offset, offset + n) on both channels (the 16-frame stores, then the rest
# one by one), leaves the frames before the offset as they were, keeps the note (returns 0) and runs its time by n
PB = 0xC0640000


def park_part(kw, n=120, off=8):
    settings(**kw)
    fresh_pad(2, A=0.0, D=0.02, S=0.0, R=0.1)
    v = start(60)
    for _ in range(30):
        block()
    s0 = e.r8(v + 0x2C)
    DIRTY[0] = np.random.default_rng(2)
    buf(PB, FR, 0)
    DIRTY[0] = None
    pre = np.frombuffer(bytes(uc.mem_read(PB + 0x100, 8 * FR)), np.float32).copy()
    sb = bytes(uc.mem_read(slot(v), 0x40))
    uc.reg_write(UC_ARM_REG_S0, 0x3F800000)
    ret = call("wt_voice_read", AREA, PAD, v, n, stack=(off, PB))
    got = np.frombuffer(bytes(uc.mem_read(PB + 0x100, 8 * FR)), np.float32).copy()
    sa = bytes(uc.mem_read(slot(v), 0x40))
    moved = [(i, struct.unpack_from("<I", sb, i)[0], struct.unpack_from("<I", sa, i)[0]) for i in range(0, 0x40, 4)
             if sb[i:i + 4] != sa[i:i + 4]]
    zl, zr = got[off:off + n], got[FR + off:FR + off + n]
    zero = bool(np.all(zl == 0.0) and np.all(zr == 0.0) and not np.signbit(zl).any() and not np.signbit(zr).any())
    kept = got[:off].tobytes() == pre[:off].tobytes() and got[FR:FR + off].tobytes() == pre[FR:FR + off].tobytes()
    return s0, ret, zero, kept, moved, [int(i) for i in np.nonzero(np.concatenate([zl, zr]))[0][:6]]


for nm, kw in (("Wavetable", BASEKW), ("Oscillator", OSCKW)):
    s0, ret, zero, kept, moved, nz = park_part(kw)
    check(f"SUSTAIN 0 ({nm}, parked, 120 frames from offset 8, noise in the buffers): every frame of both channels +0.0 "
          f"({zero}), the 8 before the offset untouched ({kept}), the note kept (returned {ret}), its time run by 120 "
          f"(slot words moved {[(hex(i), b2 - b1) for i, b1, b2 in moved]})", s0 == 3 and zero and kept and ret == 0
          and len(moved) == 1 and moved[0][2] - moved[0][1] == 120, (s0, nz, moved))

# ---- 6. cost ----
cache_reset()
uc.mem_write(LIVE, bytes(0x40))
settings(**dict(BASEKW, DETUNE=12))
gui()
fresh_pad(2)
v = start(60)
for _ in range(3):
    gui()
    block()
plain = []
for _ in range(4):
    plain.append(block()[v][2])
rd = e.sym["wt_voice_read"] & ~1
setrow("POS", 500)
gui()
edit = block()[v][2]
setrow("WT", 3)
gui()
xf = block()[v][2]
print(f"     bank-2 instructions a block: plain {plain}, a Position edit {edit}, a Wave crossfade {xf}")
# The edit block is held to 2.6's own figure on this rig (EDIT_26, measured on the 2.6 release), not to a ratio of the
# plain block: a faster plain path (FR0) must not make an unchanged edit block fail. Owner-approved change (26 Dec).
EDIT_26 = 16343
# The Wave crossfade block is held to 2.6's own figure on this rig too (XF_26, measured on the 2.6 release: plain 14,681,
# edit 16,343, crossfade 38,983), not to 3 x the plain block. Owner-approved change (27 Dec), for FR0.
XF_26 = 38983
check(f"cost: an edit block at most 2.6's ({edit} vs {EDIT_26}; plain {max(plain)}), a crossfade at most 2.6's ({xf} vs {XF_26}; "
      "charged to the CPU guard, which defers it a block while the Wavetable notes leave it no room)",
      edit <= EDIT_26 and xf <= XF_26, (plain, edit, xf))
n = 0


def count_live(u, addr, size, _):
    global n
    n += 1


# the per-block check: instructions from wt_voice_read's entry to the engine's, a note no row reaches (Sweep 0, Detune 0)
settings(**BASEKW)
fresh_pad(2)
v = start(60)
block()
path, on = [], [False]
ren = e.sym["wt_render_set"] & ~1


def trace_path(u, a, s, d):
    if a == rd:
        on[0] = True
    if a == ren:
        on[0] = False
    if on[0]:
        path.append(a)


h1 = uc.hook_add(UC_HOOK_CODE, trace_path, begin=0x08100000, end=0x081BFFFF)
h2 = uc.hook_add(UC_HOOK_CODE, trace_path, begin=0x400, end=max(0x400, ITCM_END - 1))
block()
uc.hook_del(h1)
uc.hook_del(h2)
check(f"cost: a note no row reaches: {len(path)} instructions from wt_voice_read's entry to the engine's, at most "
      f"{LIVE_CHECK} over the 2.6 base's 211 (the live check and the latched Root Note)", 0 < len(path) <= 211 + LIVE_CHECK + 3,
      len(path))
for k in range(16):
    uc.mem_write(APP_PADS + 0x30 * k, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(ORDER), 110))
gui()
g16 = gui()
for k in range(16):
    uc.mem_write(APP_PADS + 0x30 * k, bytes(16))
gui()
g0_ = gui()
print(f"     wt_gui_step: {g0_} instructions with no Wavetable pad, {g16} with 16 (nothing to draw)")
check(f"cost: the GUI frame's part: {g0_} instructions with no Wavetable pad, {g16} with 16 (the existing walk included): "
      f"each at most 2.6's own frame on this rig, 977 and 1,756 (the scan is the disk task's)",
      g0_ <= 977 and g16 <= 1756, (g0_, g16))
for k in range(16):
    uc.mem_write(APP_PADS + 0x30 * k, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(ORDER), 110))
d16, d16b = disk(), disk(force=False)
for k in range(16):
    uc.mem_write(APP_PADS + 0x30 * k, bytes(16))
d0 = disk()
print(f"     the disk task's pass: live_scan {d0} instructions with no Wavetable pad, {d16} with 16; a second pass in the "
      f"same audio block {d16b}")
check(f"cost: the disk task's scan, once an audio block: at most 300 instructions a Wavetable pad ({(d16 - d0) / 16:.0f}), "
      f"a second pass in the block at most 60 ({d16b})", (d16 - d0) / 16 <= 300 and d16b <= 60, (d0, d16, d16b))

# ---- 7. the crossfade's buffers (last: nothing above sees its state) ----
# Both renders of a crossfade block add into the reader's buffers, so wt_live clears them first. Its caller does not: a
# voice's block is handed whatever the last one left there. Buffers full of noise must give the clean buffers' block.
XB, XROOM = 0xC0650000, FR + 32                          # (longer than a block: frames after the span on both channels)
XKW = dict(BASEKW, POS=400, SWEEP=300, DECAY=9, DETUNE=12)
xf_in = [0]
h_xf = uc.hook_add(UC_HOOK_CODE, lambda u, a, s_, d: xf_in.__setitem__(0, xf_in[0] + 1),
                   begin=e.sym["wt_render_xf"] & ~1, end=e.sym["wt_render_xf"] & ~1)


def xf_note():
    """a sounding note, its Wave set Warm -> Strings (both drawn) and seen by the GUI: its next block is a crossfade"""
    cache_reset()
    uc.mem_write(LIVE, bytes(0x40))
    settings(**XKW)
    gui()
    fresh_pad(2)
    v = start(60)
    for _ in range(5):
        gui()
        block()
    setrow("WT", 3)
    gui()
    xf_in[0] = 0
    return v


def xf_read(noise, n, off):
    """the crossfade block read by wt_voice_read, n frames from off -> its span's (l, r), the frames outside it kept"""
    v = xf_note()
    DIRTY[0] = np.random.default_rng(3) if noise else None
    buf(XB, XROOM, 0)
    DIRTY[0] = None
    pre = np.frombuffer(bytes(uc.mem_read(XB + 0x100, 8 * XROOM)), np.float32).reshape(2, XROOM).copy()
    t = tab_of(v)
    uc.reg_write(UC_ARM_REG_S0, 0x3F800000)
    ret = call("wt_voice_read", AREA, PAD, v, n, stack=(off, XB))
    got = np.frombuffer(bytes(uc.mem_read(XB + 0x100, 8 * XROOM)), np.float32).reshape(2, XROOM).copy()
    kept = got[:, :off].tobytes() == pre[:, :off].tobytes() and got[:, off + n:].tobytes() == pre[:, off + n:].tobytes()
    return got[:, off:off + n], kept, (ret, t, tab_of(v), xf_in[0])


for n_, off_ in ((FR, 0), (120, 8), (37, 91), (9, 50)):
    c, ck, cs = xf_read(False, n_, off_)
    d, dk, ds = xf_read(True, n_, off_)
    bad = [int(i) for i in np.nonzero((c.view(np.uint32) != d.view(np.uint32)).any(axis=0))[0]]
    check(f"THE CROSSFADE'S BUFFERS ({n_} frames from offset {off_}): the Wave crossfade block (table 1 -> 2, both renders) "
          f"over noise is the block over clean buffers, bit for bit, left and right ({len(bad)} frames differ), sounding "
          f"(rms {rms(c[0]):.4f} / {rms(c[1]):.4f}); the frames outside the span untouched ({ck and dk})",
          not bad and ck and dk and cs == ds == (0, 1, 2, 2) and min(rms(c[0]), rms(c[1])) > 0.001,
          (bad[:4], bad[-4:], ck, dk, cs, ds))


def xf_block(noise):
    v = xf_note()
    DIRTY[0] = np.random.default_rng(4) if noise else None
    o = [block()[v][:2] for _ in range(3)]
    DIRTY[0] = None
    return np.array(o), xf_in[0]


(c, cn), (d, dn) = xf_block(False), xf_block(True)
uc.hook_del(h_xf)
bad = [int((c[i].view(np.uint32) != d[i].view(np.uint32)).any(axis=0).sum()) for i in range(len(c))]
check(f"...and rendered by the firmware (FUN_08056fd0) with noise in the voice's buffers: the crossfade block and the two "
      f"after it as with clean ones, bit for bit (frames that differ {bad})", not any(bad) and cn == dn == 2
      and min(rms(c[0][0]), rms(c[0][1])) > 0.001, (bad, cn, dn))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
