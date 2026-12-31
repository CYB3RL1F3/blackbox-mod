"""The Oscillator pad mode inside the engine, end to end, under Unicorn: nothing of ours stubbed.

Real firmware runs for: stock's pad and voice-pool constructors, stock's voice start FUN_08058548 with our lookup hook
(wt_find -> wt_source, the fake source), stock's class-A render FUN_08056fd0 through our reader hook (voice_read_a ->
voice_read -> wt_voice_read -> osc_render, bank 2), stock's post-process FUN_08055bb8 and envelope, stock's pad step
FUN_08055740 (it frees ended voices), stock's note-off FUN_080552d0 (what class A's release calls in Gate, and its
second press in Toggle), the reader for a sample voice (voice_read -> FUN_08055f0c and its kernels; the sample source
stubbed as test_machine.py does) for the stack comparison.
Checked: the call chain a note takes (voice start -> wt_find -> the fake source; each block voice_read -> wt_voice_read
-> osc_render), the stock lookup never reached; the rows' settings reach the engine as stored (Width, Sub and FM per
mille -> %, the Sync list index -> its ratio, the FM Ratio index, Detune, Decay, the start stamp as the noise seed):
the render is the Mac build's (host, src/osc/osc_dsp.c) for the same note, and its pitch the note's (A4 = 440 Hz);
Hold per Launch Mode - Trigger fades out over 20 ms and ends at 60 s, launch 0 (not set yet) too, Gate / Toggle end by
stock's Release and a Gate note held past 60 s still sounds, Trigger -> Gate after the release still ends at 60 s,
Gate -> Trigger past 60 s ends 20 ms later; a corrupt Decay (30) is 60 s, never Hold; a note in Sustain at level 0
ends under Trigger and, held (Gate), is parked (2.6: as stock's sample voice) and sounds again when Sustain rises;
a held Gate + Hold note ends when stock takes the pad away (its pad reset, the pad leaving Sample mode) and plays
on to its release when the pad goes Oscillator -> Sample under it; Oscillator over Wavetable when a store has both (no
table taken); a slot's engine follows its note (kind change -> a new note; a mode change under a sounding note keeps
its engine); the CPU guard (a heavy 4-note chord at C6-C7: every block's bank-2 instructions under the budget, the
first notes full, the rest lite and never silent, lite for good; a note already sounding keeps its sound when a new
heavy one comes, on its pad or on one the engine renders first; the block before a note is the audio block just before
it (a pause spent nothing; a zeroed guard is nothing spent); 32 voices of the heaviest patch come back under OSC_CEIL
and stay there, none silent; the cost estimate over a fresh sweep is an upper bound of the measured cost); the guard
counts Wavetable voices in the same budget (29 notes at Detune 50: the ones begun past OSC_CEIL play lite, without
their Detune sides, never silent, none ended; a lite one plays exactly the same note at Detune 0, a full one exactly
the note alone; a heavy Oscillator note begun over them plays lite; under OSC_CEIL / the budget nothing is lite; a
Wavetable voice's render stays under its charge); the guard and the kept places of P_OSC / P_WT (wt_voice.c osc_wt: the
stores changed behind them between notes - a layout reversed, a store copied over another with its entries elsewhere,
a value set in place, the count cut, garbage in the places -: each note's engine stock's search's, and every block's
audio, every slot and the guard byte for byte what the same run gives with every read walking the store; neither
writes the other's bytes); notes past the render's old stop at 6 octaves over the Root Note (Root Note C1, notes up to
127, both engines) handed and charged at their own pitch, the charge covering the render; the stack (the task's size
from the image, the path the real block takes down to the voice render - its depth measured by test_audioblock.py -,
the Oscillator reader's depth against a sample voice's): the margin.
NOT run: the app's note-on path in front of voice start (pads, MIDI, sequencer), the M7's real cycle counts (Unicorn
counts instructions), the glass.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import ctypes
import os
import random
import struct
import subprocess

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_R4, UC_ARM_REG_S0, UC_ARM_REG_S1, UC_ARM_REG_SP)

from emu import BASE, RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
img = open(IMG, "rb").read()
B2 = 0x08100000
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def rf(a):
    return struct.unpack("<f", uc.mem_read(a, 4))[0]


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


# ---- the Mac build of the engine (src/osc/osc_dsp.c + wt_dsp.c), the reference for what the chain renders ----
LIB = "host/libosc.dylib"
SRCS = ["src/osc/osc_dsp.c", "src/osc/osc.h", "src/wavetable/wt_dsp.c", "src/wavetable/wt.h"]
if not os.path.exists(LIB) or os.path.getmtime(LIB) < max(os.path.getmtime(s) for s in SRCS):
    subprocess.run(["clang", "-O2", "-shared", "-fPIC", "-Isrc", "-Wno-unknown-pragmas", "-Wno-ignored-pragmas", "-o", LIB,
                    "src/osc/osc_dsp.c", "src/wavetable/wt_dsp.c"], check=True)
MAC = ctypes.CDLL(LIB)


class OscParams(ctypes.Structure):
    _fields_ = [(k, ctypes.c_uint8) for k in ("shape", "width", "sub", "sync", "fm", "fm_ratio", "detune", "r0")] + \
               [("seed", ctypes.c_uint32)]


class OscVoice(ctypes.Structure):
    _fields_ = [("ph", ctypes.c_uint32 * 3), ("mod", ctypes.c_uint32 * 3), ("t", ctypes.c_uint32),
                ("dur", ctypes.c_uint32), ("rng", ctypes.c_uint32 * 2)] + \
               [(k, ctypes.c_uint8) for k in ("shape", "width", "sub", "sync", "fm", "fm_ratio", "detune", "flags")]


MAC.osc_note_on.argtypes = [ctypes.POINTER(OscVoice), ctypes.POINTER(OscParams), ctypes.c_uint]
MAC.osc_render.argtypes = [ctypes.POINTER(OscVoice), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_float,
                           ctypes.c_int]
MAC.osc_render.restype = ctypes.c_int

# ---- SDRAM: master.c's block, CYBERBOX's (the Wavetable / Oscillator area at J3 + 0x40), an empty heap ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
SLOTS, SLOT_BYTES, GUARD = AREA + 0xF0, 0x40, AREA + 0xD4      # wt_voice.h WTA_SLOTS / WTA_SLOT_BYTES / WTA_GUARD
WT_SRC = open("src/wavetable/wt_voice.c").read()


def wt_const(name):
    """a #define of src/wavetable/wt_voice.c (plain integer arithmetic)"""
    import re
    return int(eval(re.search(r"^#define\s+%s\s+(\([^)]*\)|\d+)" % name, WT_SRC, re.M).group(1)))


OSC_BUDGET, OSC_CEIL = wt_const("OSC_BUDGET"), wt_const("OSC_CEIL")    # 2800 x 128, 3200 x 128
VOICE_COST, WT_COST, WT_COST_LITE = wt_const("VOICE_COST"), wt_const("WT_COST"), wt_const("WT_COST_LITE")
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x2400008C, 0xC3100000)
e.w32(0x24000088, 0xC4000000)
e.w32(0x24002E7C, 0)
e.meter_up()
AUDIO_BLOCKS = 0x2400A58C

# ---- pad 0's settings in the app's store layout {vt, entries, type, count, cap} ----
APP_PADS = 0x24020088 + 0x1840
ENTRIES = 0x24064000
P = dict(MODE=0x8B, MULTISAM=0xEA, WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165, OSC=0x13D, WIDTH=0x13E,
         SUB=0x13F, SYNC=0x140, FM=0x141, RATIO=0x142)
HOLD = 24


def settings(**kw):
    vals = dict(MODE=0, MULTISAM=0, WT=0, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0, OSC=1, WIDTH=50, SUB=0, SYNC=0, FM=0,
                RATIO=1)
    vals.update(kw)
    uc.mem_write(ENTRIES, b"".join(struct.pack("<HHi", P[k], 0, v) for k, v in vals.items()))
    uc.mem_write(APP_PADS, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(vals), 110))


# ---- the engine: stock's pad, its voice pool, a pool of samples with none in it ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC0100000, 0xC0200000, 0xC0300000, 0xC0400000, 0xC0500000
SCR, TMP, VOUT, MIX = 0xC0600000, 0xC0610000, 0xC0620000, 0xC0630000
FR = 128
LAUNCH, POLY = 0x11C, 0x110


def fresh_pad(launch, A=0.0, D=0.0, S=1.0, R=0.3, poly=8):
    """stock's pad and pool, as the engine builds them; launch: pad + 0x11c (1 Trigger, 2 Gate, 3 Toggle, 0 not set)"""
    uc.mem_write(PAD, bytes(0x1000))
    uc.mem_write(POOL, bytes(0xB000))
    call(0x08055450, PAD)
    call(0x0805BE88, POOL)
    e.w32(PAD + 0x18, 0)
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    e.w32(ZPOOL, 0)
    e.w32(ZPOOL + 4, 0)
    e.w32(PAD + POLY, poly)
    uc.mem_write(PAD + LAUNCH, bytes([launch]))
    for off, v in ((0x370, A), (0x378, D), (0x384, S), (0x380, R)):  # class A 0x3c / 0x3e / 0x3f / 0x40 (/1000)
        uc.mem_write(PAD + off, struct.pack("<f", v))
    uc.mem_write(SLOTS, bytes(32 * SLOT_BYTES))                        # j3_alloc's clean start
    uc.mem_write(GUARD, bytes(SLOTS - GUARD))                          # the CPU guard: nothing spent


lookups = []
uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: lookups.append(1), begin=0x08055054, end=0x08055054)


def start(note):
    lookups.clear()
    call(0x08058548, PAD, CTX, 0, note, stack=(100, ENG, 1))
    n = e.r32(PAD + 0x6C)
    return e.r32(PAD + 0x2C + 4 * (n - 1)) & 0xFFFFFFFF if n else 0


def voices():
    return [e.r32(PAD + 0x2C + 4 * i) & 0xFFFFFFFF for i in range(max(0, e.r32(PAD + 0x6C)))]


def slot(v):
    return SLOTS + ((v - POOL) // 0x540) * SLOT_BYTES


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)


handed = {}


def at_post(u, addr, size, data):
    handed["l"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100, 4 * FR)), np.float32).copy()
    handed["r"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100 + 4 * FR, 4 * FR)), np.float32).copy()


uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)

# instructions in bank 2 (wt_voice_read and the engine), counted per basic block
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
icache, b2count = {}, [0]


def on_block(u, addr, size, _):
    k = icache.get(addr)
    if k is None:
        k = icache[addr] = len(list(md.disasm(bytes(u.mem_read(addr, size)), addr)))
    b2count[0] += k


uc.hook_add(UC_HOOK_BLOCK, on_block, begin=B2, end=B2 + 0xDFFFF)
blocks_run = [0]


def block(junk=False):
    """one engine block: AUDIO_BLOCKS moves on, every active voice is rendered (FUN_08056fd0), then the pad's step
    FUN_08055740 - as FUN_080596b0 does @0x08059a70 / 0x08059aea. -> {voice: (l, r, bank-2 instructions)}"""
    blocks_run[0] += 1
    e.w32(AUDIO_BLOCKS, blocks_run[0])
    out = {}
    for v in voices():
        if e.r8(v):
            for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
                buf(a, f, s)
            if junk:                                    # the voice's buffers holding audio already
                uc.mem_write(VOUT + 0x100, np.full(2 * FR, 0.25, np.float32).tobytes())
            handed.clear()
            b2count[0] = 0
            call(0x08056FD0, PAD, v, SCR, TMP, stack=(VOUT, MIX))
            z = np.zeros(FR, np.float32)
            out[v] = (handed.get("l", z), handed.get("r", z), b2count[0])
    call(0x08055740, PAD, ENG)
    return out




def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x, np.float64) ** 2)))


def pitch(x):
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))
    return np.argmax(X) * 48000 / (8 * len(x))


# ---- 1. the chain a note takes ----
trace = []
for nm in ("wt_find", "wt_source", "voice_read", "wt_voice_read", "osc_note_on", "osc_render", "wt_render", "wt_render_set"):
    a = e.sym[nm] & ~1      # wt_render_set: the Wavetable engine as wt_voice_read calls it (traced as wt_render)
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d, nm=nm: trace.append(nm.replace("_set", "")), begin=a, end=a)
fresh_pad(2)
settings(OSC=0)
n0 = start(60)
check("a pad that is neither Oscillator nor Wavetable gets stock's lookup (no sample here: no voice)",
      n0 == 0 and lookups == [1], (hex(n0), lookups))
settings(OSC=2, WIDTH=30, SUB=600, SYNC=25, FM=750, RATIO=5, DETUNE=12, DECAY=HOLD)
trace.clear()
v = start(69)
src = e.r32(v + 0xC) & 0xFFFFFFFF
check("an Oscillator pad with no sample starts a voice on the fake source (wt_voice.h WTA_SRC), the stock lookup never "
      "reached", v and src == AREA + 0xA0 and not lookups and trace[:2] == ["wt_find", "wt_source"], (hex(v), hex(src), trace))
trace.clear()
out = block()
check("each block: voice_read -> wt_voice_read -> osc_note_on (its first) -> osc_render, never the Wavetable's render",
      trace == ["voice_read", "wt_voice_read", "osc_note_on", "osc_render"], trace)
trace.clear()
block()
check("...and the next block plays on: no new note", trace == ["voice_read", "wt_voice_read", "osc_render"], trace)
s0 = slot(v)
check("the slot is marked as an Oscillator note (magic '3SCO'), its stamp the voice's",
      e.r32(s0) & 0xFFFFFFFF == 0x4F435333 and e.r32(s0 + 4) == e.r32(v + 8), (hex(e.r32(s0)), e.r32(s0 + 4), e.r32(v + 8)))

# the settings as stored reach the engine: the same note from the Mac build (seed = the start stamp)
fresh_pad(2)
settings(OSC=2, WIDTH=30, SUB=600, SYNC=25, FM=750, RATIO=5, DETUNE=12, DECAY=HOLD)
v = start(69)
stamp = e.r32(v + 8) & 0xFFFFFFFF
arm_l, arm_r = [], []
for _ in range(40):
    o = block()[v]
    arm_l.append(o[0])
    arm_r.append(o[1])
arm_l, arm_r = np.concatenate(arm_l), np.concatenate(arm_r)
mv = OscVoice()
mp = OscParams(2, 30, 60, 34, 75, 5, 12, 0, stamp)             # Sub 600 -> 60 %, Sync index 25 -> 3.4x, FM 750 -> 75 %
MAC.osc_note_on(ctypes.byref(mv), ctypes.byref(mp), HOLD)
cyc = float(np.float32(np.float32(rf(v + 0x18)) * np.float32(8.0) * np.float32(261.6256)) * np.float32(1 / 48000))
lb, rb = np.zeros(FR, np.float32), np.zeros(FR, np.float32)
mac_l, mac_r = [], []
for _ in range(40):
    MAC.osc_render(ctypes.byref(mv), lb.ctypes.data, rb.ctypes.data, FR, ctypes.c_float(cyc), 0)
    mac_l.append(lb.copy())
    mac_r.append(rb.copy())
mac_l, mac_r = np.concatenate(mac_l), np.concatenate(mac_r)
d = max(float(np.abs(arm_l - mac_l).max()), float(np.abs(arm_r - mac_r).max()))
check(f"the rows reach the engine as stored (Square, Width 30, Sub 600 -> 60 %, Sync index 25 -> 3.4x, FM 750 -> 75 %, "
      f"Ratio index 5 = 3.5, Detune 12, Hold, seed = the start stamp): the Mac build's note, sample for sample "
      f"(worst {d:.1e})", d < 2e-4 and rms(arm_l) > 0.05, (d, rms(arm_l)))
fresh_pad(2)
settings(OSC=4, DECAY=HOLD)
v = start(69)
x = np.concatenate([block()[v][0] for _ in range(60)])[FR * 4:]
check(f"A4 from root C4: a Sine at 440 Hz ({pitch(x):.1f})", abs(pitch(x) - 440) < 2, pitch(x))

# ---- 2. Hold: how a note ends, per Launch Mode ----
HOLD_END = 60 * 48000


def ff(v, t):
    """fast-forward a note's clock (the slot's struct osc_voice t) to sample t"""
    e.w32(slot(v) + 16 + 24, t)


def hold_run(launch, blocks, at=None, switch=None, release=False, **kw):
    """a Hold note (a Square: the same level every block): start, 3 blocks, (release), fast-forward to `at`, (switch
    launch), then `blocks` blocks -> (voice, its level a block (RMS) relative to before the fast-forward, the block
    after which stock freed it or None)"""
    fresh_pad(launch, **kw)
    settings(OSC=2, DECAY=HOLD)
    v = start(60)
    block()                                             # (its 2 ms fade-in)
    ref = np.mean([rms(block()[v][0]) for _ in range(2)])
    if release:
        call(0x080552D0, PAD, 60, ENG)
    if at is not None:
        ff(v, at)
    if switch is not None:
        uc.mem_write(PAD + LAUNCH, bytes([switch]))
    lv, freed = [], None
    for k in range(blocks):
        o = block()
        lv.append(round(float(rms(o[v][0]) / ref), 3) if v in o else 0.0)
        if freed is None and e.r32(PAD + 0x6C) == 0:
            freed = k
            break
    return v, lv, freed


v, lv, freed = hold_run(1, 30, at=HOLD_END - 16 * FR)
check(f"Trigger + Hold: full level until 20 ms before 60 s (7.5 blocks), down to 0 over them, then ended at 60 s and "
      f"freed by stock (levels {lv}, freed after block {freed})",
      all(abs(x - 1) < 0.03 for x in lv[:8]) and 0.5 < lv[11] < 0.7 and lv[15] < 0.1 and freed is not None and 15 <= freed <= 18,
      (lv, freed))
v, lv, freed = hold_run(1, 60, at=HOLD_END - 48 * FR)
check(f"...and not before: from 48 blocks before 60 s it plays on at full level for 40 (freed after block {freed})",
      all(abs(x - 1) < 0.03 for x in lv[:40]) and freed is not None and 47 <= freed <= 50, (freed, lv[:42]))
v, lv, freed = hold_run(0, 30, at=HOLD_END - 16 * FR)
check("launch byte 0 (0x93 not arrived yet): treated as Trigger, ends at 60 s",
      freed is not None and 15 <= freed <= 18 and all(abs(x - 1) < 0.03 for x in lv[:8]), (lv, freed))
v, lv, freed = hold_run(2, 40, at=70 * 48000)
check(f"Gate + Hold, the key still held past 60 s (70 s): still sounding at full level, nothing ends it (levels "
      f"{min(lv)}..{max(lv)})", freed is None and all(abs(x - 1) < 0.03 for x in lv), (freed, lv))
v, lv, freed = hold_run(2, 400, release=True)
check(f"Gate + Hold, the key released: stock's Release (0.3 s) ends it and frees the voice (after block {freed})",
      freed is not None and 100 < freed < 400, freed)
v, lv, freed = hold_run(3, 400, release=True)
check(f"Toggle + Hold, the second press: the Release ends it, freed (after block {freed})", freed is not None and freed < 400, freed)
v, lv, freed = hold_run(1, 30, at=HOLD_END - 16 * FR, switch=2)
check("Trigger -> Gate after the (ignored) release: still ends at 60 s - no endless drone",
      freed is not None and 15 <= freed <= 18, (lv, freed))
v, lv, freed = hold_run(2, 30, at=70 * 48000, switch=1)
check(f"Gate -> Trigger on a note already past 60 s: down to 0 over the next 20 ms, then ended (levels {lv})",
      lv[0] < 1 and lv[3] < 0.7 and lv[7] < 0.1 and freed is not None and 7 <= freed <= 10, (lv, freed))


def wt_hold_run(launch, blocks, at, switch=None):
    """the same for a WAVETABLE note on Hold (its table not drawn here: silent, but its clock and its end are the same
    code's) -> (its clock after the fast-forward's first block, the block after which stock freed it or None)"""
    fresh_pad(launch)
    settings(OSC=0, WT=1, DECAY=HOLD)
    wv = start(60)
    for _ in range(3):
        block()
    e.w32(slot(wv) + 16 + 12, at)                       # struct wt_voice t
    if switch is not None:
        uc.mem_write(PAD + LAUNCH, bytes([switch]))
    t1, gone = None, None
    for k in range(blocks):
        block()
        if t1 is None:
            t1 = e.r32(slot(wv) + 16 + 12) & 0xFFFFFFFF
        if e.r32(PAD + 0x6C) == 0:
            gone = k
            break
    return t1, gone


t1, freed = wt_hold_run(1, 30, HOLD_END - 16 * FR)
check(f"Wavetable on Hold, Trigger: ends at 60 s too (freed after block {freed})", freed is not None and 15 <= freed <= 18,
      (t1, freed))
t1, freed = wt_hold_run(2, 30, 70 * 48000)
check("...Gate, held past 60 s: still sounding, its clock running on", freed is None and t1 == 70 * 48000 + FR, (t1, freed))
t1, freed = wt_hold_run(2, 30, 0x7FFFFFF0, switch=1)
check("...its clock stops at 2^31 - 1 (held half a day), and Gate -> Trigger then still ends it",
      t1 == 0x7FFFFFFF and freed is not None and freed <= 2, (hex(t1), freed))
# a Wavetable note whose table is not drawn yet (none is here), its buffers already holding audio: silence, every sample
# (wt_render_set writes none of them, so the reader clears them all)
fresh_pad(1)
settings(OSC=0, WT=1, DECAY=9)
wv = start(60)
outs = [block(junk=True).get(wv) for _ in range(3)]
check("a Wavetable note with its table not drawn yet hands on silence, whatever its buffers held",
      all(o is not None and not o[0].any() and not o[1].any() for o in outs),
      [None if o is None else (float(abs(o[0]).max()), float(abs(o[1]).max())) for o in outs])
fresh_pad(2)
settings(OSC=1, DECAY=30)
v = start(60)
block()
check("a corrupt Decay (30) is 60 s, never Hold (the note's length 2,880,000 samples)",
      e.r32(slot(v) + 16 + 28) == HOLD_END, e.r32(slot(v) + 16 + 28))
ff(v, HOLD_END - 2 * FR)
fr_ = None
for k in range(8):
    block()
    if e.r32(PAD + 0x6C) == 0:
        fr_ = k
        break
check("...so it ends there even in Gate", fr_ is not None, fr_)
fresh_pad(1)
settings(OSC=1, DECAY=0)
v = start(60)
st = []
for k in range(42):
    block()
    st.append(e.r32(PAD + 0x6C))
check("Decay 0.1 s: the note ends at its Decay and stock frees it (4,800 samples = 37.5 blocks)",
      st[35] == 1 and st[41] == 0, st[30:])

# Sustain 0: an envelope that has decayed to silence in Sustain. Under Trigger nothing holds the note: it ends there
# (as before 2.6), and stock frees it
fresh_pad(1, A=0.0, D=0.1, S=0.0, R=0.1)
settings(OSC=1, DECAY=HOLD)
v = start(60)
stages, freed = [], None
for k in range(120):
    stages.append((e.r8(v + 0x2C), round(rf(v + 0x44), 4), round(rf(v + 0x48), 4)))
    block()
    if e.r32(PAD + 0x6C) == 0:
        freed = k
        break
check(f"Sustain 0 (D 0.1 s, Trigger): once the envelope sits in Sustain (voice + 0x2c = 3) at level 0 (voice + 0x44 / "
      f"0x48) the note ends and stock frees it (after block {freed}, not after 60 s)",
      freed is not None and freed < 60 and (3, 0.0, 0.0) in stages and stages[-1][0] >= 3, (freed, stages[-6:]))
# held (Gate; Toggle the same) it is parked as stock's sample voice is (2.6, wt_voice.c park; test_wtlive.py has the rest)
fresh_pad(2, A=0.0, D=0.1, S=0.0, R=0.1)
settings(OSC=1, DECAY=HOLD)
v = start(60)
stages, freed, quiet = [], None, []
for k in range(120):
    stages.append((e.r8(v + 0x2C), round(rf(v + 0x44), 4), round(rf(v + 0x48), 4)))
    if k == 100:
        uc.mem_write(PAD + 0x384, struct.pack("<f", 0.5))          # Sustain raised: stock's stage 3 reads it live
    o = block()
    if e.r32(PAD + 0x6C) == 0:
        freed = k
        break
    quiet.append(float(np.max(np.abs(o[v][0]))) if v in o else -1.0)
check(f"Sustain 0 (D 0.1 s, Gate, held): once the envelope sits in Sustain (voice + 0x2c = 3) at level 0 (voice + 0x44 "
      f"/ 0x48) the note is parked as stock's sample voice is: its voice kept (freed: {freed}), its reader writing silence "
      f"({sum(1 for q in quiet[:100] if q == 0.0)} blocks); Sustain 0.5 at block 100: it sounds again (peak "
      f"{max(quiet[101:]):.3f})", freed is None and (3, 0.0, 0.0) in stages and quiet[90:100] == [0.0] * 10
      and max(quiet[101:]) > 0.1, (freed, stages[-6:], quiet[95:105]))
fresh_pad(2, A=0.0, D=0.1, S=0.5, R=0.1)
settings(OSC=1, DECAY=HOLD)
v = start(60)
for k in range(80):
    block()
check("...but Sustain 0.5 keeps it sounding (Gate, held)", e.r32(PAD + 0x6C) == 1 and e.r8(v + 0x2C) == 3,
      (e.r32(PAD + 0x6C), e.r8(v + 0x2C)))

# a Gate + Hold note held (nothing of ours ends it) when stock takes the pad away under it


def held_gate():
    fresh_pad(2)
    settings(OSC=2, DECAY=HOLD)
    hv_ = start(60)
    for _ in range(4):
        block()
    return hv_


def until_free(most=400):
    for k in range(most):
        block()
        if not e.r32(PAD + 0x6C):
            return k
    return None


v = held_gate()
uc.reg_write(UC_ARM_REG_R4, PAD)                         # class A's pad reset, as FUN_080596b0 runs it: every voice
uc.reg_write(UC_ARM_REG_SP, SP0)                         # fw_env_kill'ed, then the pad's settings (Launch Mode 0)
uc.emu_start(0x08059C66 | 1, 0x08059D98, count=1_000_000)
st_, ln_ = e.r8(v + 0x2C), e.r8(PAD + LAUNCH)
fr_ = until_free()
check(f"a Gate + Hold note held through stock's pad reset (0x08059c66: its voices killed, Launch Mode 0): it ends and "
      f"stock frees it (stage {st_}, launch {ln_}, freed after block {fr_})", st_ == 4 and ln_ == 0 and fr_ is not None
      and fr_ <= 3, (st_, ln_, fr_))
v = held_gate()
uc.mem_write(PAD + 0x29, b"\x00")                        # the pad leaves Sample mode (class A: 0x8b not 0 / 3)
call(0x08055D9C, PAD)
call(0x08055A0C, PAD)
fr_ = until_free()
check(f"...through the pad leaving Sample mode (stock's choke FUN_08055d9c): ended, freed after block {fr_}",
      fr_ is not None and fr_ <= 3, fr_)
v = held_gate()
settings(OSC=0, DECAY=HOLD)                              # Oscillator -> Sample under it: still a Sample pad to stock
for _ in range(20):
    block()
alive = e.r32(PAD + 0x6C) == 1 and e.r8(v + 0x2C) == 3
call(0x080552D0, PAD, 60, ENG)
fr_ = until_free()
check(f"...the pad switched Oscillator -> Sample while held: the note plays on as it began, and the key's release ends "
      f"it (freed after block {fr_})", alive and fr_ is not None and 100 < fr_ < 400, (alive, fr_))

# ---- 3. one source of truth: Oscillator over Wavetable; a slot's engine follows its note ----
crit = []
for a in (0x08044404, 0x08087FD8):                     # the heap's take, the critical section: a table being taken
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: crit.append(1), begin=a, end=a)
fresh_pad(2)
settings(OSC=3, WT=5)
crit.clear()
call("wt_poll", count=50_000_000)
call("wt_poll", count=50_000_000)
v = start(60)
trace.clear()
block()
check("a store with both selectors (P_OSC 3, P_WT 5) plays the Oscillator (Triangle), and the GUI takes no table for it",
      e.r32(slot(v)) & 0xFFFFFFFF == 0x4F435333 and "osc_render" in trace and "wt_render" not in trace and not crit,
      (hex(e.r32(slot(v))), trace, crit))
settings(OSC=0, WT=5, DECAY=23)
trace.clear()
block()
check("the pad changed to Wavetable under the sounding note (same stamp): it plays on as the Oscillator note it is "
      "(its slot read as nothing else)", "osc_render" in trace and "wt_render" not in trace, trace)
call(0x080552D0, PAD, 60, ENG)
for _ in range(400):
    block()
    if not e.r32(PAD + 0x6C):
        break
v2 = start(60)
trace.clear()
block()
check("a new note on that voice (a new stamp): the pad's engine now, the Wavetable ('3WTV'), its own state",
      v2 == v and e.r32(slot(v)) & 0xFFFFFFFF == 0x56545733 and "wt_render" in trace and "osc_note_on" not in trace,
      (hex(v2), hex(v), hex(e.r32(slot(v))), trace))
settings(OSC=4)
e.w32(slot(v), 0x12345678)                              # a slot whose magic is neither (as after j3_alloc's zeroing)
trace.clear()
block()
check("a slot whose magic is neither engine's starts the note afresh, with the pad's engine (Oscillator now)",
      e.r32(slot(v)) & 0xFFFFFFFF == 0x4F435333 and "osc_note_on" in trace, (hex(e.r32(slot(v))), trace))

# ---- 4. the CPU guard ----
HEAVY = dict(OSC=2, WIDTH=50, SUB=1000, DETUNE=12, SYNC=71, FM=1000, RATIO=10, DECAY=HOLD)   # Sync 8.0x, FM 100 % x8
fresh_pad(2)
settings(**HEAVY)
chord = [start(n) for n in (84, 88, 91, 96)]             # C6 E6 G6 C7 from root C4
per_block, lite_seen, quiet = [], [], []
for k in range(12):
    o = block()
    per_block.append(sum(o[v][2] for v in chord))
    lite_seen.append([e.r8(slot(v) + 13) for v in chord])
    quiet.append(min(rms(o[v][0]) for v in chord))
full = [i for i, l in enumerate(lite_seen[-1]) if not l]
check(f"a 4-note heavy chord at C6-C7 (Square, Sub 100 %, Detune 12, Sync 8x, FM 100 % x8): every block's bank-2 "
      f"instructions under the budget ({max(per_block):,} <= {OSC_BUDGET:,})", max(per_block) <= OSC_BUDGET, per_block)
check(f"...{len(full)} note(s) full, the rest lite (the CPU guard), and none silent (quietest {min(quiet):.3f})",
      1 <= len(full) < 4 and min(quiet) > 0.05, (lite_seen[-1], quiet))
check("...lite for good: a note made lite stays so (no flapping block to block)",
      all(lite_seen[k][i] <= lite_seen[k + 1][i] for k in range(len(lite_seen) - 1) for i in range(4)), lite_seen)
alone = []
fresh_pad(2)
settings(**HEAVY)
v = start(96)
for k in range(4):
    alone.append(block()[v][2])
check(f"one heavy note alone at C7 plays full ({max(alone) // FR:,} instructions a sample, "
      f"{max(alone) / FR * 1.25 / 10000:.0%} of the CPU at ~1.25 cycles an instruction)",
      e.r8(slot(v) + 13) == 0, e.r8(slot(v) + 13))
fresh_pad(2)
settings(**HEAVY)
old = [start(n) for n in (88, 89, 91)]                  # E6 F6 G6: the three fit the budget together
for k in range(4):
    block()
was = [e.r8(slot(v) + 13) for v in old]
new = start(96)
for k in range(4):
    block()
now = [e.r8(slot(v) + 13) for v in old]
check(f"three heavy notes sounding (full: {was}), a fourth comes: the three keep their sound, the new one plays lite",
      was == [0, 0, 0] and now == [0, 0, 0] and e.r8(slot(new) + 13) == 1, (was, now, e.r8(slot(new) + 13)))

# two pads on the one voice pool (pad 1 = row 0 column 1, its store the app's next): the engine renders pad 0's voices
# first, so a new note there comes BEFORE the notes already sounding on pad 1 in every block
PAD2 = 0xC0110000


def settings_of(k, **kw):
    vals = dict(MODE=0, MULTISAM=0, WT=0, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0, OSC=1, WIDTH=50, SUB=0, SYNC=0, FM=0,
                RATIO=1)
    vals.update(kw)
    ent = ENTRIES + 0x1000 * k
    uc.mem_write(ent, b"".join(struct.pack("<HHi", P[n], 0, v) for n, v in vals.items()))
    uc.mem_write(APP_PADS + 0x30 * k, struct.pack("<IIBBHH", 0, ent, 3, 0, len(vals), 110))


def two_pads(**kw):
    fresh_pad(2, poly=16)
    uc.mem_write(PAD2, bytes(0x1000))
    call(0x08055450, PAD2)
    e.w32(PAD2 + 0x18, 1)
    e.w32(PAD2 + 0x20, ZPOOL)
    e.w32(PAD2 + 0x24, POOL)
    uc.mem_write(PAD2 + 0x29, b"\x01")
    e.w32(PAD2 + POLY, 16)
    uc.mem_write(PAD2 + LAUNCH, b"\x02")
    for off, val in ((0x370, 0.0), (0x378, 0.0), (0x384, 1.0), (0x380, 0.3)):
        uc.mem_write(PAD2 + off, struct.pack("<f", val))
    settings_of(0, **kw)
    settings_of(1, **kw)


def start_on(pad, note):
    call(0x08058548, pad, CTX, 0, note, stack=(100, ENG, 1))
    k = e.r32(pad + 0x6C)
    return e.r32(pad + 0x2C + 4 * (k - 1)) & 0xFFFFFFFF if k else 0


def block2():
    """one engine block over both pads (pad 0's voices first) -> {voice: (l, bank-2 instructions)}"""
    blocks_run[0] += 1
    e.w32(AUDIO_BLOCKS, blocks_run[0])
    out = {}
    for pad in (PAD, PAD2):
        for i in range(max(0, e.r32(pad + 0x6C))):
            vv = e.r32(pad + 0x2C + 4 * i) & 0xFFFFFFFF
            if e.r8(vv):
                for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
                    buf(a, f, s)
                handed.clear()
                b2count[0] = 0
                call(0x08056FD0, pad, vv, SCR, TMP, stack=(VOUT, MIX))
                out[vv] = (handed.get("l", np.zeros(FR, np.float32)), b2count[0], handed.get("r", np.zeros(FR, np.float32)))
        call(0x08055740, pad, ENG)
    return out


two_pads(**HEAVY)
old = [start_on(PAD2, n) for n in (88, 89, 91)]
for k in range(4):
    block2()
was = [e.r8(slot(v) + 13) for v in old]
new = start_on(PAD, 96)
for k in range(4):
    block2()
now = [e.r8(slot(v) + 13) for v in old]
check(f"...the same when the new note is on another pad that the engine renders FIRST (pad 0, the three on pad 1): the "
      f"new one lite, the three keep their sound (full: {was} -> {now})",
      was == [0, 0, 0] and now == [0, 0, 0] and e.r8(slot(new) + 13) == 1, (was, now, e.r8(slot(new) + 13)))

# the block before is the audio block just before: a pause spent nothing
fresh_pad(2, R=0.0)
settings(**HEAVY)
chord = [start(n) for n in (84, 88, 91)]
for k in range(4):
    block()
for n in (84, 88, 91):
    call(0x080552D0, PAD, n, ENG)
for k in range(400):
    block()
    if not e.r32(PAD + 0x6C):
        break
blocks_run[0] += 400                                     # ~1 s of audio blocks with no Oscillator voice
v = start(96)
for k in range(3):
    block()
check("a heavy chord released and freed, a second's pause, then ONE heavy note: it plays full (the chord's cost is not "
      "taken for the block before it)", e.r8(slot(v) + 13) == 0, e.r8(slot(v) + 13))
fresh_pad(2)                                            # j3_alloc's zeroed guard, and the very first audio block
settings(**HEAVY)
blocks_run[0] = 0
v = start(96)
block()
check("...and a zeroed guard (boot) is nothing spent, even in the first audio block", e.r8(slot(v) + 13) == 0,
      e.r8(slot(v) + 13))
blocks_run[0] = 100000

# lite notes piling up under full ones: 32 voices (two pads of 16) of the heaviest patch
for nm, kw, lo, hi in (("Square", HEAVY, 96, 108), ("Sine", dict(HEAVY, OSC=4), 96, 108), ("Square", HEAVY, 36, 60)):
    two_pads(**kw)
    vs = [start_on(PAD2, n) for n in (84, 88, 91)]      # three full notes first,
    for k in range(3):
        block2()
    more = [lo + (i * (hi - lo)) // 28 for i in range(29)]
    vs += [start_on(PAD2, n) for n in more[:13]] + [start_on(PAD, n) for n in more[13:]]   # then 29 more (16 a pad)
    per, quiet = [], []
    for k in range(40):
        o = block2()
        per.append(sum(x[1] for x in o.values()))
        quiet.append(min(rms(x[0]) for x in o.values()))
    lite_now = sum(e.r8(slot(v) + 13) for v in vs)
    check(f"32 voices of the heaviest patch ({nm}, 3 full first, then 29 more at notes {lo}..{hi}): the total comes back "
          f"under OSC_CEIL (40 %) within 10 blocks and stays ({max(per[10:]) // FR:,} instructions a sample at most; "
          f"{lite_now} lite), none silent (quietest {min(quiet):.3f})",
          len(o) == 32 and max(per[10:]) <= 3200 * FR and min(quiet) > 0.02, (len(o), [p // FR for p in per], lite_now))
# 20 lite notes whose cost (each charged with VOICE_COST) sits between the budget's room for one more and OSC_CEIL (so
# nothing is demoted for being over): a new heavy note's room counts them too - it starts lite, it is not let in full
# for the ceiling to take back
two_pads(**HEAVY)
vs = [start_on(PAD2, 96 + i % 3) for i in range(16)] + [start_on(PAD, 96 + i % 3) for i in range(4)]
for k in range(12):
    block2()
used = e.r32(GUARD + 4)                                 # struct wt_guard: block, used, full, prev, over
all_lite = all(e.r8(slot(v) + 13) for v in vs)
new = start_on(PAD, 96)
block2()
check(f"after a pile-up of lite notes (estimated {used // FR:,} instructions a sample, all lite: {all_lite}), a new heavy note at C7 "
      f"starts lite (lite {e.r8(slot(new) + 13)}): the block before's lite notes count against its room",
      all_lite and 1900 * FR < used <= 3200 * FR and e.r8(slot(new) + 13) == 1, (all_lite, used // FR, e.r8(slot(new) + 13)))

# the estimate (osc_cost) is an upper bound of the measured cost: a fresh sweep, the ARM build, full and lite
V, PRM, LB, RB = 0xC0700000, 0xC0700100, 0xC0701000, 0xC0703000


def arm_call(fn, *args, s0=None):
    for i, val in enumerate(args[4:]):
        e.w32(SP0 + 4 * i, val)
    for r, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, val & 0xFFFFFFFF)
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    b2count[0] = 0
    uc.emu_start(e.sym[fn] | 1, RET, count=100_000_000)
    return uc.reg_read(UC_ARM_REG_R0), b2count[0]


random.seed(2112)
worst = (0, None)
heavy_c7 = 0
for it in range(260):
    kw = dict(shape=random.choice([1, 2, 2, 3, 4, 5]), width=random.choice([5, 10, 25, 50, 75, 95]),
              sub=random.choice([0, 100]), sync=random.choice([0, 0, 10, 13, 25, 37, 50, 65, 80]),
              fm=random.choice([0, 0, 10, 25, 50, 75, 100]), fm_ratio=random.randrange(11),
              detune=random.choice([0, 0, 5, 12, 50]))
    f = random.choice([32.7, 65.4, 130.8, 261.6, 523.3, 1046.5, 2093.0, 4186.0]) * random.uniform(0.9, 1.1)
    if it < 8:
        kw = dict(shape=(2, 3, 1, 4)[it % 4], width=50, sub=100, sync=80, fm=100, fm_ratio=10, detune=12)
        f = (1046.5, 2093.0)[it // 4]
    for mode in (0, 1):
        uc.mem_write(V, bytes(48))
        uc.mem_write(PRM, bytes([kw["shape"], kw["width"], kw["sub"], kw["sync"], kw["fm"], kw["fm_ratio"],
                                 kw["detune"], 0]) + struct.pack("<I", it))
        arm_call("osc_note_on", V, PRM, HOLD)
        arm_call("osc_render", V, LB, RB, FR, mode, s0=f / 48000)
        meas = sum(arm_call("osc_render", V, LB, RB, FR, mode, s0=f / 48000)[1] for _ in range(3)) / (3 * FR)
        est = arm_call("osc_cost", V, mode, s0=f / 48000)[0]
        if meas / est > worst[0]:
            worst = (meas / est, dict(f=round(f), mode=mode, meas=round(meas), est=est, **kw))
        if it < 8 and mode == 0:
            heavy_c7 = max(heavy_c7, meas)
check(f"osc_cost is an upper bound of what osc_render executes (520 fresh notes, full and lite: worst measured / "
      f"estimated {worst[0]:.2f})", worst[0] <= 1.0, worst)
print(f"     (the heaviest notes at C6 / C7: {heavy_c7:,.0f} instructions a sample, one voice)")

# ---- 4b. the CPU guard counts Wavetable voices: one budget for both engines (wt_voice.c wt_guard) ----
# the Wavetable cache as if the GUI had drawn tables 1..8 (one block of noise for all eight: what is read costs the same)
TBL = 0xC0800000
uc.mem_write(TBL, np.random.default_rng(5).integers(-20000, 20000, 81408, dtype=np.int16).tobytes())
uc.mem_write(AREA, struct.pack("<II", 0x43545733, 0) + bytes(range(8)) + bytes([8] * 8) + bytes(32) +
             struct.pack("<8I", *[TBL] * 8))
WTKW = dict(OSC=0, WT=1, DETUNE=50, DECAY=HOLD)
WT_FULL = OSC_CEIL // ((WT_COST + VOICE_COST) * FR)            # Wavetable notes with Detune that fit under OSC_CEIL: 13


def wt_run(k, blocks, after=None, **kw):
    """k Wavetable notes at C7..C8 begun before the same block (pad 1 first, 16 a pad), `blocks` blocks (after(i) before
    block i) -> (voices, their notes and pads, [block2's output])"""
    two_pads(**dict(WTKW, **kw))
    notes = [96 + (i * 12) // max(1, k - 1) for i in range(k)]
    vs = [start_on(PAD2, n) for n in notes[:16]] + [start_on(PAD, n) for n in notes[16:]]
    outs = []
    for i in range(blocks):
        if after:
            after(i)
        outs.append(block2())
    return vs, list(zip(notes, [PAD2] * 16 + [PAD] * 16)), outs


def alive():
    return e.r32(PAD + 0x6C) + e.r32(PAD2 + 0x6C)


osc_new = []


def heavy_at(i):                                                # a heavy Oscillator note on pad 0 before block 3
    if i == 3:
        settings_of(0, **HEAVY)
        osc_new.append(start_on(PAD, 96))


vs, nps, outs = wt_run(29, 12, heavy_at)
wl = [e.r8(slot(v) + 13) for v in vs]
check(f"29 Wavetable notes at Detune 50, C7..C8, begun together: {WT_FULL} play with their Detune (OSC_CEIL / (WT_COST + "
      f"VOICE_COST)), the {29 - WT_FULL} begun past OSC_CEIL lite - their sides dropped ({sum(wl)} lite), lite for good",
      sum(wl) == 29 - WT_FULL and all(e.r8(slot(v) + 15) == 50 for v in vs), (wl, [e.r8(slot(v) + 15) for v in vs]))
check(f"...a heavy Oscillator note begun over them plays lite: the Wavetable voices fill the budget (lite "
      f"{e.r8(slot(osc_new[0]) + 13)})", osc_new and e.r8(slot(osc_new[0]) + 13) == 1, osc_new and e.r8(slot(osc_new[0]) + 13))
quiet = min(rms(o[v][0]) for o in outs for v in vs)
check(f"...never silenced, never cut: all 30 notes sound in every block (quietest {quiet:.3f}) and none has ended",
      alive() == 30 and all(len(o) == (29 if i < 3 else 30) for i, o in enumerate(outs)) and quiet > 0.02,
      (alive(), [len(o) for o in outs], quiet))
b2w = [o[v][1] for o in outs[1:] for v in vs if e.r8(slot(v) + 13) == 0]
b2l = [o[v][1] for o in outs[1:] for v in vs if e.r8(slot(v) + 13) == 1]
check(f"...a Wavetable voice's render (bank 2) stays under its charge: with Detune {max(b2w) / FR:.1f} <= WT_COST "
      f"{WT_COST}, lite {max(b2l, default=0) / FR:.1f} <= WT_COST_LITE {WT_COST_LITE} instructions a sample",
      b2l and max(b2w) <= WT_COST * FR and max(b2l) <= WT_COST_LITE * FR, (max(b2w) / FR, max(b2l, default=0) / FR))
# what a lite note plays: the same note with Detune 0, sample for sample; a full one: the note as set, alone
lv = next((i for i, v in enumerate(vs) if e.r8(slot(v) + 13)), len(vs) - 1)    # (the last begun, if none is lite)
fv = next(i for i, v in enumerate(vs) if not e.r8(slot(v) + 13))
got_l = [(o[vs[lv]][0], o[vs[lv]][2]) for o in outs]
got_f = [(o[vs[fv]][0], o[vs[fv]][2]) for o in outs]


def alone(note_pad, **kw):
    two_pads(**dict(WTKW, **kw))
    v_ = start_on(note_pad[1], note_pad[0])
    return [(o[v_][0], o[v_][2]) for o in (block2() for _ in range(12))]


ref_l, ref_f = alone(nps[lv], DETUNE=0), alone(nps[fv])
check(f"...a lite note (note {nps[lv][0]}) plays exactly what the same note at Detune 0 plays, and a full one (note "
      f"{nps[fv][0]}) exactly what it plays alone at Detune 50: 12 blocks, left and right, bit for bit",
      all(np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]) for a, b in zip(got_l, ref_l)) and
      all(np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]) for a, b in zip(got_f, ref_f)) and rms(ref_l[3][0]) > 0.02)
vs, _, _ = wt_run(WT_FULL, 4)
n0 = sum(e.r8(slot(v) + 13) for v in vs)
vs, _, _ = wt_run(WT_FULL + 1, 4)
n1 = sum(e.r8(slot(v) + 13) for v in vs)
check(f"under OSC_CEIL nothing changes: {WT_FULL} Wavetable notes at Detune 50 all keep it ({n0} lite); one more, and "
      f"just that one plays lite ({n1})", n0 == 0 and n1 == 1, (n0, n1))
osc_new.clear()
vs, _, _ = wt_run(4, 8, heavy_at)
check(f"...and under the budget an Oscillator note next to Wavetable notes plays as set: 4 at Detune 50, then a heavy "
      f"note at C7: full (lite {e.r8(slot(osc_new[0]) + 13)})", e.r8(slot(osc_new[0]) + 13) == 0 and
      not any(e.r8(slot(v) + 13) for v in vs), e.r8(slot(osc_new[0]) + 13))
late = []


def late_wt(i):                                                 # a Wavetable note at Detune 50 before block 40
    if i == 40:
        late.append(start_on(PAD, 100))


vs, _, _ = wt_run(4, 42, late_wt)
check(f"...and a Wavetable note at Detune 50 begun after 40 blocks of 4 others at Detune 50 keeps its Detune (each "
      f"block charged on its own, not the blocks before added up: lite {late and e.r8(slot(late[0]) + 13)})",
      late and late[0] and e.r8(slot(late[0]) + 13) == 0 and not any(e.r8(slot(v) + 13) for v in vs),
      (late, [e.r8(slot(v) + 13) for v in vs]))
# ---- 4b'. the Wavetable's Unison (row 0x164: 0 / 1 / 2 = 3 / 5 / 7 oscillators with Detune) ----
# Unison 3 is today's sound bit for bit: the ARM build's wt_render, a fresh note on the noise table at C2 / C7 / C9,
# Detune 0 / 3 / 50, stereo and mono, 6 blocks each, its voice's count zeroed (a voice of before the row) and 3, hashed;
# the digest is the one CYBERBOX's engine of 12-21 (before the row) gives for the same renders.
import hashlib  # noqa: E402
UNI_3_DIGEST = "571f5e59ba8fda9d3cadbf12b81f55bd857c03f888300c85a5402ef7c6e45b54"
WT_COST_5, WT_COST_7 = wt_const("WT_COST_5"), wt_const("WT_COST_7")


def uni3_digest(oscs):
    h = hashlib.sha256()
    for hz in (65.4, 2093.0, 8372.0):
        for det in (0, 3, 50):
            for st in (1, 0):
                uc.mem_write(V, bytes(64))
                arm_call("wt_note_on", V, 11, 300, 1000)
                uc.mem_write(V + 44, bytes([oscs]))                   # struct wt_voice oscs
                for _ in range(6):
                    uc.mem_write(LB, bytes(512))
                    uc.mem_write(RB, bytes(512))
                    arm_call("wt_render", V, TBL, LB, RB if st else 0, 128, det, s0=hz / 48000)
                    h.update(bytes(uc.mem_read(LB, 512)) + (bytes(uc.mem_read(RB, 512)) if st else b""))
    return h.hexdigest()


dg = {o: uni3_digest(o) for o in (0, 3)}
check(f"Unison 3 is the sound before the row, bit for bit: the ARM wt_render's 108 blocks (Detune 0 / 3 / 50, C2 / C7 / "
      f"C9, stereo and mono) hash to the 12-21 engine's digest, its count zeroed and 3 ({dg[0][:12]}, {dg[3][:12]})",
      dg[0] == dg[3] == UNI_3_DIGEST, dg)


def wt_uni_run(k, blocks, uni, **kw):
    """wt_run with the Unison row (0x164) at `uni` on both pads, after their other settings -> (voices, outputs)"""
    two_pads(**dict(WTKW, **kw))
    for pk in (0, 1):
        st_ = APP_PADS + 0x30 * pk
        n_ = e.r16(st_ + 0xA)
        if uni is not None:
            uc.mem_write(ENTRIES + 0x1000 * pk + 8 * n_, struct.pack("<HHi", 0x164, 0, uni))
            uc.mem_write(st_ + 0xA, struct.pack("<H", n_ + 1))
    notes = [96 + (i * 12) // max(1, k - 1) for i in range(k)]
    vs_ = [start_on(PAD2, n_) for n_ in notes[:16]] + [start_on(PAD, n_) for n_ in notes[16:]]
    return vs_, [block2() for _ in range(blocks)]


def oscs_of(v):
    return 1 if e.r8(slot(v) + 13) else e.r8(slot(v) + 16 + 44)     # LITE, else struct wt_voice oscs


CHARGE = {7: WT_COST_7, 5: WT_COST_5, 3: WT_COST, 1: WT_COST_LITE}


def greedy(k, want):
    """the guard's rule for k notes begun together, each asking for `want` oscillators: the most that fits under
    OSC_CEIL among the Wavetable notes so far, 7 -> 5 -> 3, else LITE (always let in)"""
    used, got = 0, []
    for _ in range(k):
        o = want
        while o > 1 and used + (CHARGE[o] + VOICE_COST) * FR > OSC_CEIL:
            o -= 2
        used += (CHARGE[o] + VOICE_COST) * FR
        got.append(o)
    return sorted(got)


for uni, want, k in ((2, 7, 10), (1, 5, 11)):
    seen = []
    vs, outs = wt_uni_run(k, 1, uni)
    seen.append([oscs_of(v) for v in vs])
    for _ in range(5):
        outs.append(block2())
        seen.append([oscs_of(v) for v in vs])
    quiet = min(rms(o[v][0]) for o in outs for v in vs)
    over = [(oscs_of(v), o[v][1] / FR) for o in outs[1:] for v in vs if o[v][1] > CHARGE[oscs_of(v)] * FR]
    worst = {c: round(max(o[v][1] / FR for o in outs[1:] for v in vs if oscs_of(v) == c), 1) for c in set(seen[0])}
    check(f"Unison {want} at Detune 50, {k} notes at C7..C8 begun together: the guard charges each by its oscillators "
          f"and falls back {want} -> {want - 2} -> ... -> LITE before thinning further: {sorted(seen[0], reverse=True)} "
          f"(OSC_CEIL / the charges: {greedy(k, want)[::-1]})", sorted(seen[0]) == greedy(k, want) and seen[0].count(want) >= 6,
          (seen[0], greedy(k, want)))
    check(f"...decided once, kept for the note (never thinned later), none silent (quietest {quiet:.3f}), none ended; each "
          f"count's render stays under its charge (Unison 7 {WT_COST_7}, 5 {WT_COST_5}, 3 {WT_COST}, lite {WT_COST_LITE}; "
          f"worst measured {worst})",
          all(x == seen[0] for x in seen) and quiet > 0.02 and alive() == k and not over, (seen, quiet, alive(), over[:4]))
ref_vs, ref_o = wt_uni_run(1, 6, None)
z_vs, z_o = wt_uni_run(1, 6, 0)
check("a store with the row at 0 (3) plays what a store without it (a project of before the row) plays, bit for bit",
      all(np.array_equal(a[ref_vs[0]][0], b[z_vs[0]][0]) and np.array_equal(a[ref_vs[0]][2], b[z_vs[0]][2])
          for a, b in zip(ref_o, z_o)) and oscs_of(z_vs[0]) == 3)
five_vs, five_o = wt_uni_run(1, 6, 1)
check("...the row at 1: the note plays 5 oscillators (its voice's count), not Unison 3's sound",
      oscs_of(five_vs[0]) == 5 and not np.array_equal(five_o[3][five_vs[0]][0], ref_o[3][ref_vs[0]][0]))
# ---- 4b''. the reader's own work on a Wavetable voice (wt_voice_read): the engine writes the buffers (wt_render_set)
# instead of adding into ones cleared first, and a Hold note's 20 ms fade loop runs only in a block that reaches it ----
WVR = e.sym.get("wt_voice_read_fast", e.sym["wt_voice_read"]) & ~1   # 2.7: its body (src/b2/itcm.list), in ITCM
WVR_END = min(a & ~1 for a in e.sym.values() if (a & ~1) > WVR)
wvr_n = [0]


def on_wvr(u, addr, size, _):
    k = icache.get(addr)
    if k is None:
        k = icache[addr] = len(list(md.disasm(bytes(u.mem_read(addr, size)), addr)))
    wvr_n[0] += k


uc.hook_add(UC_HOOK_BLOCK, on_wvr, begin=WVR, end=WVR_END - 1)
uc.ctl_remove_cache(WVR, WVR_END)                              # (its blocks translated before the hook)


def hold_trig(at=None, blocks=1):
    """a Wavetable note on Hold, Trigger (Detune 12, the table drawn) on pad 1 after 3 blocks; its clock moved to `at`
    -> (the reader's own instructions in each further block, that block's handed l + r)"""
    two_pads(OSC=0, WT=1, DETUNE=12, DECAY=HOLD)
    uc.mem_write(PAD2 + LAUNCH, b"\x01")
    v_ = start_on(PAD2, 60)
    for _ in range(3):
        block2()
    if at is not None:
        e.w32(slot(v_) + 16 + 12, at)                              # struct wt_voice t (the stop stays at 60 s)
    res = []
    for _ in range(blocks):
        wvr_n[0] = 0
        o = block2()
        res.append((wvr_n[0], o[v_][0].tobytes() + o[v_][2].tobytes() if v_ in o else b""))
    return res


own = [n for n, _ in hold_trig(blocks=3)]
check(f"the reader's own work on a sounding Wavetable voice (Hold, Trigger, mid-note): {own} instructions a block, at "
      f"most 400 (it cleared both buffers and ran the fade loop over every sample of every block: ~2,000)",
      max(own) <= 400, own)
fh = hashlib.sha256()
fades, heard = [], 0
for back in (FR + 961, FR + 960, FR + 959, 961, 960, 700, 3):     # samples before the stop (HOLD_FADE 960)
    for n_, out_ in hold_trig(HOLD_END - back, 3):
        fh.update(out_)
        fades.append(n_)
        heard += len(out_) > 0 and np.any(np.frombuffer(out_, np.float32) != 0)
check(f"...and a block that reaches the note's last 20 ms still fades it, bit for bit as before: the 21 blocks around "
      f"the stop (7 places of the fade's start against the block) hash to the 12-21 reader's digest ({fh.hexdigest()[:12]})",
      fh.hexdigest() == "5c52bb2c92f3a33c952af25aa02e904079bfbb3c44f33ca6964bdf1d030156f4" and heard >= 7,
      (fh.hexdigest(), heard, fades))
# ---- 4c. the CPU guard and the kept places of P_OSC / P_WT (wt_voice.c osc_wt, wt_voice.h WTA_IDX) ----
# A voice start (wt_source) and a note's first block (pad_kind) take the pad's engine from the places kept at WTA_IDX;
# the guard (WTA_GUARD) charges each voice by the engine its note got. The stores are changed behind the places between
# notes (layouts, a store copied over another with its entries elsewhere, a value set in place, the count cut, garbage
# in the places), and the whole run is made twice from the same state: with the places kept, and with every read made
# to walk the store (the places spoiled at osc_wt's entry: what every read did before they were kept).
import re as _re                                                # noqa: E402
_h = open("src/wavetable/wt_voice.h").read()
_idx = _re.search(r"#define WTA_IDX\s+(0x[0-9a-fA-F]+)u", _h)
IDX = AREA + (int(_idx.group(1), 16) if _idx else 0x9C)        # (a build without the places: the word there)
SRC = AREA + int(_re.search(r"#define WTA_SRC\s+(0x[0-9a-fA-F]+)u", _h).group(1), 16)
OURS = [P[k] for k in P]                                        # our 13 ids, P's order
FILL = list(range(0x200, 0x200 + 90))                           # 90 settings of stock's (ids of no row of ours)
ORD_A = FILL[:60] + OURS + FILL[60:]                            # P_WT at 62, P_OSC at 67
ORD_B = ([P["WT"], P["MODE"], P["MULTISAM"], P["DETUNE"], P["DECAY"], P["POS"], P["SWEEP"]] + FILL[:10] +
         [P["OSC"], P["WIDTH"], P["SUB"], P["SYNC"], P["FM"], P["RATIO"]] + FILL[10:])   # P_WT at 0, P_OSC at 17
ALT0 = 0xC0900000                                               # another array for pad 0's entries


def ids(**kw):
    vals = dict(MODE=0, MULTISAM=0, WT=0, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0, OSC=0, WIDTH=50, SUB=0, SYNC=0, FM=0,
                RATIO=1)
    vals.update(kw)
    return {P[k]: v for k, v in vals.items()}


def raw_store(k, vals, order, at=None, count=None):
    """pad k's store written raw (stock's memcpy of a store, a load, an undo): `order`'s ids, vals' values"""
    at = at or ENTRIES + 0x1000 * k
    uc.mem_write(at, b"".join(struct.pack("<HHi", i, 0, vals.get(i, 0)) for i in order))
    uc.mem_write(APP_PADS + 0x30 * k, struct.pack("<IIBBHH", 0, at, 3, 0, len(order) if count is None else count, 110))


def rule(k):
    """stock's search of pad k's store as it is (the first entry with an id, else 0): 'osc' / 'wt' / None"""
    en, _, _, n = struct.unpack("<IBBH", uc.mem_read(APP_PADS + 0x30 * k + 4, 8))
    f = {}
    for j in range(n):
        i, v = struct.unpack("<Hxxi", uc.mem_read(en + 8 * j, 8))
        f.setdefault(i, v)
    if f.get(P["MODE"], 0) or f.get(P["MULTISAM"], 0):
        return None
    return "osc" if f.get(P["OSC"], 0) else "wt" if 1 <= f.get(P["WT"], 0) <= 20 else None


cold = {"on": False}
OSCW = e.sym.get("osc_wt")                                      # (none: a build that keeps no places)
if OSCW:
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: uc.mem_write(IDX, b"\xff" * 4) if cold["on"] else None,
                begin=OSCW, end=OSCW)
OSC_WT_END = min(a for a in e.sym.values() if a > OSCW) if OSCW else 0
area_w = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: area_w.append((uc.reg_read(UC_ARM_REG_PC), a)),
            begin=AREA + 0x60, end=AREA + 0xEF)                 # the handshake, the header's state, the places, the
                                                                # source, the guard (all of the area but cache and slots)


def osc_at(k, i, v):
    """set id i's value in place in pad k's store (stock's set)"""
    en, _, _, n = struct.unpack("<IBBH", uc.mem_read(APP_PADS + 0x30 * k + 4, 8))
    j = next(j for j in range(n) if struct.unpack("<H", uc.mem_read(en + 8 * j, 2))[0] == i)
    e.w32(en + 8 * j + 4, v)


def guard_run():
    """12 blocks; before some, a change behind the places and new notes. -> (per block: every voice's L/R, the slots,
    the guard), the notes (pad, note, voice, the rule's engine at its start)"""
    two_pads(**WTKW)
    raw_store(0, ids(WT=1, DETUNE=50), ORD_A)
    raw_store(1, ids(WT=2, DETUNE=50), ORD_A)
    notes, rec = [], []

    def play(pad, k, ns):
        for n_ in ns:
            notes.append((k, n_, start_on(pad, n_), rule(k)))
    for i in range(12):
        if i == 0:
            play(PAD2, 1, range(96, 104))
            play(PAD, 0, range(96, 100))
        elif i == 2:                                            # the same values, the layout reversed in place
            raw_store(1, ids(WT=2, DETUNE=50), ORD_A[::-1])
            play(PAD2, 1, range(104, 108))
        elif i == 4:                                            # a heavy Oscillator store copied over pad 0 (its Wave
            raw_store(0, ids(**dict(HEAVY, WT=3)), ORD_B, at=ALT0)   # 3 too: P_OSC wins), its entries elsewhere
            play(PAD, 0, (96, 100, 103))
        elif i == 6:                                            # garbage in the places; Triangle set in place on pad 1
            uc.mem_write(IDX, b"\xfe\x01\x40\x03")
            osc_at(1, P["OSC"], 3)
            play(PAD2, 1, (108, 110))
        elif i == 8:                                            # pad 0's count cut before P_OSC: a Wavetable pad again
            raw_store(0, ids(**dict(HEAVY, WT=3)), ORD_B, at=ALT0, count=17)
            play(PAD, 0, (101, 105))
        elif i == 10:                                           # the count back: the Oscillator again
            raw_store(0, ids(**dict(HEAVY, WT=3)), ORD_B, at=ALT0)
            play(PAD, 0, (102,))
        out = block2()
        rec.append(([(v, o[0].tobytes(), o[2].tobytes()) for v, o in sorted(out.items())],
                    bytes(uc.mem_read(SLOTS, 32 * SLOT_BYTES)), bytes(uc.mem_read(GUARD, SLOTS - GUARD))))
    return rec, notes


SNAP = [(a, n) for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x24000000, 0x80000), (0x30000000, 0x48000),
                            (0xC0000000, 0xA00000), (MASTER, 0x100000), (J3, 0x1000))]
snap = [(a, bytes(uc.mem_read(a, n))) for a, n in SNAP]
b0 = blocks_run[0]
area_w.clear()
warm, notes_w = guard_run()
writes_w = list(area_w)
for a, d in snap:
    uc.mem_write(a, d)
blocks_run[0] = b0
cold["on"] = True
cold_, notes_c = guard_run()
cold["on"] = False
eng = {0x4F435333: "osc", 0x56545733: "wt"}
got = [(k, n_, eng.get(e.r32(slot(v)) & 0xFFFFFFFF) if v else None, r) for k, n_, v, r in notes_c]
wt_lite = sum(1 for k, n_, v, r in notes_c if v and r == "wt" and e.r8(slot(v) + 13))
osc_lite = sum(1 for k, n_, v, r in notes_c if v and r == "osc" and e.r8(slot(v) + 13))
check(f"the guard against the kept places: {len(notes_c)} notes on two pads over 12 blocks, the stores changed behind "
      "the places before five of them (a layout reversed in place, a heavy Oscillator store copied over a Wavetable pad "
      "with its entries elsewhere, garbage in the places and a Shape set in place, the count cut before P_OSC and put "
      "back): each note's engine is stock's search's at its start, and the guard is exercised "
      f"({wt_lite} Wavetable notes without their Detune sides, {osc_lite} Oscillator notes lite)",
      all(g == r for _, _, g, r in got) and all(v for _, _, v, _ in notes_c) and wt_lite and osc_lite
      and {r for *_, r in got} == {"osc", "wt"}, [x for x in got if x[2] != x[3]][:4])
check("...and run again from the same state with every read walking the store (as before the places were kept): every "
      "block's audio of every voice, every slot (engine, lite, table, Detune, its engine's state) and the guard's "
      "every byte the same, block for block",
      len(warm) == len(cold_) == 12 and all(a == b for a, b in zip(warm, cold_)) and
      [(k, n_, v) for k, n_, v, _ in notes_w] == [(k, n_, v) for k, n_, v, _ in notes_c],
      [i for i, (a, b) in enumerate(zip(warm, cold_)) if a != b][:4])
GN, VR = e.sym.get("guard_now", 0), e.sym.get("wt_voice_read_fast", e.sym["wt_voice_read"])   # 2.7: the body, in ITCM
VR_END = min(a for a in e.sym.values() if a > VR)
GN_END = min(a for a in e.sym.values() if a > GN) if GN else 0
OSCW = OSCW or 0
in_idx = [(pc, a) for pc, a in writes_w if IDX <= a < IDX + 4]
in_guard = [(pc, a) for pc, a in writes_w if GUARD <= a < SLOTS]
by_osc = [(pc, a) for pc, a in writes_w if OSCW <= pc < OSC_WT_END]
check(f"...the places and the guard share the J3 block and neither writes the other's bytes: the places written only "
      f"by osc_wt ({len(in_idx)} writes), osc_wt writing nothing else; the guard's bytes only by the guard "
      f"(guard_now, wt_voice_read's inlined part: {len(in_guard)} writes)",
      in_idx and all(OSCW <= pc < OSC_WT_END for pc, _ in in_idx) and all(IDX <= a < IDX + 4 for _, a in by_osc)
      and in_guard and all(GN <= pc < GN_END or VR <= pc < VR_END for pc, _ in in_guard),
      ([(hex(p), hex(a)) for p, a in in_idx if not OSCW <= p < OSC_WT_END][:3],
       [(hex(p), hex(a)) for p, a in by_osc if not IDX <= a < IDX + 4][:3],
       [(hex(p), hex(a)) for p, a in in_guard if not (GN <= p < GN_END or VR <= p < VR_END)][:3]))


# notes past the stop the class-A render had at 6 octaves over the Root Note (wt_voice.c true_rate): charged at their
# own pitch, which with Root Note C1 is the same note's at C4 (a note's frequency is its own, whatever the Root Note)
handed_c = []
for fn_ in ("osc_render", "wt_render", "wt_render_set"):
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: handed_c.append(
        struct.unpack("<f", struct.pack("<I", uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]), begin=e.sym[fn_],
                end=e.sym[fn_])


def lone(note, root, **kw):
    """one note alone on pad 0 at this Root Note: (the guard's charge for its 2nd block, its render's bank-2
    instructions there, the cycles a sample its engine is handed)"""
    two_pads(**kw)
    e.w32(PAD + 0x554, root)
    v = start_on(PAD, note)
    block2()
    handed_c.clear()
    o = block2()
    return e.r32(GUARD + 4), o[v][1], handed_c[-1]


past = []
for kw in (HEAVY, WTKW):
    for n_ in (100, 110, 120, 127):
        lo, hi = lone(n_, 24, **kw), lone(n_, 0, **kw)          # Root Note C1 (24); 0 = C4 (60)
        past.append((n_, "osc" if kw is HEAVY else "wt", lo[0] // FR, hi[0] // FR, lo[1] // FR, round(lo[2] * 48000),
                     round(hi[2] * 48000), abs(lo[2] - hi[2]) <= 1e-6 * hi[2]))
check("notes 100 / 110 / 120 / 127 with Root Note C1 (past the render's old stop at C7), Oscillator and Wavetable: each "
      "plays and is charged at its own pitch - the cycles its engine is handed and the guard's charge those of the same "
      "note with Root Note C4 - and the charge covers its render (note, engine, charged a sample at C1 / at C4, the "
      f"render's, Hz at C1 / at C4: {[x[:7] for x in past]})",
      all(lo_c == hi_c and r_ <= lo_c and same for _, _, lo_c, hi_c, r_, _, _, same in past)
      and all(abs(h1 - 440 * 2 ** ((n_ - 69) / 12)) <= 0.01 * h1 for n_, _, _, _, _, h1, _, _ in past), past)
uc.mem_write(AREA, bytes(0x60))                                 # the cache as the sections below expect it: empty

# ---- 5. the stack ----
# the audio task's stack: osThreadDef table at 0x080cfbb0 ({name, fn, priority, instances, stacksize} x 3), and
# xTaskCreate FUN_08088ad8 allocating stacksize x 4 (`lsls r5, r2, #2` before pvPortMalloc)
name_at = lambda a: img[a - BASE:img.index(b"\0", a - BASE)].decode()
tdef = [struct.unpack_from("<IIiII", img, 0x080CFBB0 - BASE + 20 * k) for k in range(3)]
audio = [t for t in tdef if name_at(t[0]) == "audioTask"]
check("the audio task's definition: audioTask, entry 0x08043e65, priority Realtime (3), 0xa00 words",
      audio and audio[0][1] == 0x08043E65 and audio[0][2] == 3 and audio[0][4] == 0xA00, [(name_at(t[0]), hex(t[1]), t[2], hex(t[4])) for t in tdef])
xtc = [(i.mnemonic, i.op_str) for i in md.disasm(img[0x08088AE2 - BASE:0x08088AEA - BASE], 0x08088AE2)]
check("...xTaskCreate takes that many WORDS (lsls r5, r2, #2, then pvPortMalloc(r5)): a 10,240-byte stack",
      xtc == [("lsls", "r5, r2, #2"), ("mov", "r0, r5"), ("bl", "#0x8087cd4")], xtc)
TASK_STACK = 0xA00 * 4
NAMES = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "sb", "sl", "fp", "ip", "sp", "lr", "pc"]


def frame(f):
    """bytes a function's prologue takes: push + vpush + sub sp (until its first branch)"""
    code = bytes(uc.mem_read(f, 96))
    tot = 0
    for i in md.disasm(code, f):
        m, s = i.mnemonic, i.op_str
        if m in ("push", "push.w", "vpush"):
            regs = s[s.index("{") + 1:s.index("}")].replace(" ", "").split(",")
            for r in regs:
                if "-" in r:
                    a, b = r.split("-")
                    tot += (int(b[1:]) - int(a[1:]) + 1) * 8 if a[0] == "d" else 4 * (NAMES.index(b) - NAMES.index(a) + 1)
                else:
                    tot += 8 if r[0] == "d" else 4
        elif m in ("sub", "sub.w") and s.startswith("sp, #"):
            tot += int(s.split("#")[1], 0)
        elif m.startswith("b") and m not in ("bic", "bic.w", "bfi", "bfc"):
            break
    return tot


def bl_target(at):
    i = list(md.disasm(bytes(uc.mem_read(at, 4)), at))[0]
    return int(i.op_str.lstrip("#"), 16) if i.mnemonic == "bl" else None


# The path from the task's entry down to the voice render, as the REAL block takes it: test_audioblock.py runs that block
# (FUN_0804cb1c whole, on the booted engine, the task's stack painted) and finds FUN_08056fd0 entered 3,152 B below the
# task's top, the callback entered 64 B down there; the unit enters it 72 B down (the task's entry pushes {r3, lr}, the
# audio loop FUN_08041470 nine registers and sub sp, #0x1c), so 8 B deeper. On the way: duck_block, the control tick
# FUN_08053164, the engine's walk of its audio graph (FUN_0804f4d4, 17 deep), FUN_0804e2d4, whose vtable call (+0xc)
# reaches the class-A pad. (Not the control tick's own vtable call: an older model here summed that chain's prologues,
# 648 B, about 2.5 KB short of the real depth.) Its links at both ends, in the image:
ABOVE = 3152 + 8
calls = [(0x08043E68, 0x08041470), (0x0804150E, 0x0804CB1C), (0x0804CE74, e.sym["duck_block"] & ~1),
         (0x0805BB5A, 0x080596B0), (0x08059A70, 0x08056FD0)]
links_ok = all(bl_target(at) == to for at, to in calls)
vcalls = [[(i.mnemonic, i.op_str) for i in md.disasm(img[at - BASE:at - BASE + 4], at)] for at in (0x0805E83E, 0x0804E420)]
vt_ok = struct.unpack_from("<I", img, 0x080D06D4 - BASE)[0] == 0x0805BB55 and \
    all(v == [("ldr", "r3, [r3, #0xc]"), ("blx", "r3")] for v in vcalls)
entry = frame(0x08043E64) + frame(0x08041470)
check(f"the path to the voice render (task entry -> audio loop -> block callback -> duck_block -> control tick -> the "
      f"graph walk -> FUN_0804e2d4 -[vtable +0xc @0x0804e420]-> class A pad 0x0805bb54 -> FUN_080596b0 -> FUN_08056fd0): "
      f"its links in the image, the unit's entry frames {entry} B (the rig's 64 + 8): the render entered {ABOVE:,} B "
      f"below the task's top (measured in the real block by test_audioblock.py)", links_ok and vt_ok and entry == 72,
      (links_ok, vcalls, entry))
PAINT, LOW = 0xA5A5A5A5, SP0 - 0x2000


def deepest(fn, *args, stack=(), regs=()):
    blocks_run[0] += 1
    e.w32(AUDIO_BLOCKS, blocks_run[0])                  # a block of its own: the CPU guard's budget afresh
    uc.mem_write(LOW, struct.pack("<I", PAINT) * ((SP0 - LOW) // 4))
    for r, val in regs:
        uc.reg_write(r, val)
    call(fn, *args, stack=stack)
    raw = bytes(uc.mem_read(LOW, SP0 - LOW))
    for i in range(0, len(raw), 4):
        if struct.unpack_from("<I", raw, i)[0] != PAINT:
            return SP0 - (LOW + i)
    return 0


fresh_pad(2)
settings(**HEAVY)
v = start(96)
for _ in range(2):
    block()
for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
    buf(a, f, s)
osc_render_depth = max(deepest(0x08056FD0, PAD, v, SCR, TMP, stack=(VOUT, MIX)) for _ in range(3))
check(f"a heavy Oscillator voice (FM, sync, unison, sub, at C7, full): {osc_render_depth} B under the voice render's "
      f"caller (FUN_08056fd0 -> voice_read -> wt_voice_read -> osc_render -> ...): pinned at 896 at most",
      e.r8(slot(v) + 13) == 0 and 0 < osc_render_depth <= 896, osc_render_depth)
osc_reader = 0
for _ in range(2):
    uc.mem_write(VOUT + 0x100, bytes(8 * FR))
    uc.reg_write(UC_ARM_REG_S0, 0)
    uc.reg_write(UC_ARM_REG_S1, struct.unpack("<I", struct.pack("<f", rf(v + 0x18)))[0])
    osc_reader = max(osc_reader, deepest("voice_read", PAD, AREA + 0xA0, 0, v, stack=(FR, 0, SCR, VOUT)))
# a sample voice's reader, today's deepest reader path: stock's FUN_08055f0c and its kernels (test_machine.py's rig),
# every interpolation and machine mode
SPAD, SSRC, SAR = 0x24060000, 0x24061000, 0x24073000
e.stub(0x08063634, lambda: None)
e.stub(0x080636F0, value=3000000)
e.stub(0x08063790, value=0)
sample_reader = 0
for interp in range(0, 12):
    st_ = APP_PADS + 1 * 0xF0 + 2 * 0x30
    uc.mem_write(SAR, struct.pack("<HHI", 0xF1, 0, interp))
    e.w32(st_ + 4, SAR)
    uc.mem_write(st_ + 10, struct.pack("<H", 1))
    e.w32(SPAD + 0x18, 1 << 8 | 2)
    for hq in (0, 1):
        e.w32(SPAD + 0x578, hq)
        for rate in (0.7, 1.0, -1.3):
            uc.mem_write(SCR, struct.pack("<IIIIBB", 4096, 4096, SCR + 0x100, 0, 0, 0))
            uc.mem_write(VOUT, struct.pack("<IIIIBB", 4096, 4096, VOUT + 0x100, 0, 0, 0))
            uc.reg_write(UC_ARM_REG_S0, 0)
            uc.reg_write(UC_ARM_REG_S1, struct.unpack("<I", struct.pack("<f", rate))[0])
            sample_reader = max(sample_reader, deepest("voice_read", SPAD, SSRC, 100000, 0, stack=(64, 0, SCR, VOUT)))
EXC = 208                    # an interrupt's frame with FP state (26 words + 4 B of alignment) and the context switch's
                             # software save (r4-r11, lr, s16-s31): the most that lands on the task's own stack
total = ABOVE + 896 + EXC
check(f"the reader's own depth: a sample voice's {sample_reader} B (every interpolation / machine mode), an "
      f"Oscillator voice's {osc_reader} B ({osc_reader - sample_reader:+} B): the deepest reader path now",
      0 < sample_reader < osc_reader <= 768, (sample_reader, osc_reader))
check(f"THE MARGIN: {ABOVE:,} B above + 896 B the render at most (pinned above) + {EXC} B an interrupt's frame and the "
      f"switch's save = {total:,} B of the audio task's {TASK_STACK:,} ({TASK_STACK - total:,} B to spare; the deepest "
      f"point over every voice and FX in the real block: test_audioblock.py)", total <= TASK_STACK // 2, total)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
