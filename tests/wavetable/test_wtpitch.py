"""Every note at every Root Note and Pitch plays its own frequency on a Wavetable and an Oscillator pad (wt_voice.c
true_rate), under Unicorn.

The fake source says 6000 Hz, so a note's rate is 0.125 at the pad's root and the true frequency the root's x rate x 8.
Stock stops that rate twice: the class-A render clamps it at 8.0 (0x080570b6: the root + 6 octaves) and voice start's
2^(semitones / 12) table ends 10 octaves from the root (FUN_0805f6b8). A Root Note of C1 then held every note from C7
up at C7, and Pitch past +5 st on the top notes was clamped too. The reader now takes stock's rate while neither stop
was reached and computes it again, as stock would have, past them.
Real firmware runs for: stock's pad and voice-pool constructors, voice start FUN_08058548 (-> wt_find -> wt_source),
the class-A render FUN_08056fd0 (its pitch sum, its modulation FUN_0806fb30, its clamp) -> voice_read -> wt_voice_read
-> wt_render / osc_render (the real engines for the heard pitch; for the sweep they are stubbed and the `cycles` they
are handed recorded), the table: Warm, the Mac build's (test_wtvoice.py: byte for byte the ARM build's), put in a slot.
Checked:
 - the frequency each engine is handed (cycles x 48,000) is the note's own (C4 = 261.6256 Hz, a pad press (note 0) the
   root's), Pitch added, to 0.5 cent (stock's own 2^x table is good to ~0.1 cent), for every note 0..127 at every Root
   Note 0..127 (0 = C4) with Pitch 0, -24 and +24 st (both ends of its row), each mode: 49,152 notes a mode; with a
   pitch modulation (+1, +2 octaves, -3 octaves) through the render's own sum
 - every note stock did NOT stop plays bit for bit what it played before: the engine's `cycles` is exactly the old
   lines' rate x 8 x the root's frequency / 48,000 from the very rate stock hands the reader
 - heard: a Sine Oscillator and the Warm table at C8 / C9 from Root Note C1 / C2, G9 from C#-1, note 127 + 7 st: the
   rendered pitch (FFT) is the note's
NOT run: the app's note-on path, pitch bend and the LFO's own sources (any modulation reaches the reader through the
same sum, checked here with a source of our own), the glass.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import struct

import numpy as np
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


# ---- SDRAM: master.c's block, CYBERBOX's, an empty heap; the Warm table in a cache slot ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
SLOTS, GUARD = AREA + 0xF0, AREA + 0xD4
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x2400008C, 0xC3100000)
e.w32(0x24000088, 0xC4000000)
e.w32(0x24002E7C, 0)
e.meter_up()
AUDIO_BLOCKS = 0x2400A58C
TABLE_AT = 0xC3800000
uc.mem_write(TABLE_AT, W.table(1).tobytes())             # Warm (P_WT 2 = table 1), as the ARM build draws it
uc.mem_write(AREA, struct.pack("<II8b8B8I8I", 0x43545733, 1, 1, *[-1] * 7, 8, *[0] * 7, *[0] * 8,
                               TABLE_AT, *[0] * 7))      # struct wt_cache: magic, clock, table[], frames[], used[], base[]

# ---- pad 0's settings, in the app's store layout {vt, entries, type, count, cap} ----
APP_PADS = 0x24020088 + 0x1840
ENTRIES = 0x24064000
P = dict(MODE=0x8B, MULTISAM=0xEA, WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165, OSC=0x13D, WIDTH=0x13E,
         SUB=0x13F, SYNC=0x140, FM=0x141, RATIO=0x142)
HOLD = 24


def settings(**kw):
    vals = dict(MODE=0, MULTISAM=0, WT=0, POS=0, SWEEP=0, DECAY=HOLD, DETUNE=0, OSC=0, WIDTH=50, SUB=0, SYNC=0, FM=0,
                RATIO=1)
    vals.update(kw)
    uc.mem_write(ENTRIES, b"".join(struct.pack("<HHi", P[k], 0, v) for k, v in vals.items()))
    uc.mem_write(APP_PADS, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(vals), 110))


# ---- the engine: stock's pad and voice pool, built once and put back before each note ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC0100000, 0xC0200000, 0xC0300000, 0xC0400000, 0xC0500000
SCR, TMP, VOUT, MIX, MODSRC = 0xC0600000, 0xC0610000, 0xC0620000, 0xC0630000, 0xC0640000
FR = 128
call(0x08055450, PAD)
call(0x0805BE88, POOL)
PAD_IMAGE, POOL_IMAGE = bytes(uc.mem_read(PAD, 0x1000)), bytes(uc.mem_read(POOL, 0xB000))


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)


seen = {}
handed = []


def s0():
    return struct.unpack("<f", struct.pack("<I", uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))[0]


def at_reader():
    seen["rate"] = s0()           # what stock's render hands the reader (signed, clamped)


e.stubs[e.sym["wt_voice_read"]] = at_reader             # (an observer: the real code runs on)


def wt_engine_stub():
    seen["cycles"] = s0()
    e.ret(e.r32(uc.reg_read(UC_ARM_REG_SP)))            # wt_render(v, table, l, r, n, cycles, detune): n produced


def osc_engine_stub():
    seen["cycles"] = s0()
    e.ret(0)                                             # osc_render(..., cycles, mode): not ended


def at_post(u, addr, size, data):
    handed.append(np.frombuffer(bytes(uc.mem_read(VOUT + 0x100, 4 * FR)), np.float32).copy())


from unicorn import UC_HOOK_CODE  # noqa: E402
uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)


def play(osc, note, root, pitch=0, mod=None, blocks=1):
    """one note on a fresh pad: Oscillator (Sine) or Wavetable (Warm), Root Note `root` (pad + 0x554), Pitch in
    milli-semitones (pad + 0x120), a pitch modulation of `mod` octaves (a source of the voice's own Pitch sum) ->
    (the rate stock handed the reader, the cycles the engine was handed) at the last block"""
    settings(OSC=4 if osc else 0, WT=0 if osc else 2)
    uc.mem_write(PAD, PAD_IMAGE)
    uc.mem_write(POOL, POOL_IMAGE)
    e.w32(PAD + 0x18, 0)
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    uc.mem_write(PAD + 0x11C, b"\x02")                  # Gate: Hold sounds on
    e.w32(PAD + 0x554, root)
    e.w32(PAD + 0x120, pitch)
    uc.mem_write(GUARD, bytes(SLOTS - GUARD + 32 * 0x40))
    call(0x08058548, PAD, CTX, 0, note, stack=(100, ENG, 1))
    if not e.r32(PAD + 0x6C):
        return None, None
    v = e.r32(PAD + 0x2C) & 0xFFFFFFFF
    if mod is not None:                                  # FUN_0806fb30's object: {source, amount} at its index, the
        m = v + 0x288                                    # index at + 0x20, sources + 0x24, the clamp + 0x28 / + 0x2c
        e.w32(m, MODSRC)
        wf(m + 4, mod)
        wf(MODSRC + 4, 1.0)
        uc.mem_write(m + 0x20, b"\0")
        e.w32(m + 0x24, 1)
        wf(m + 0x28, -20.0)
        wf(m + 0x2C, 20.0)
    seen.clear()
    handed.clear()
    for b in range(blocks):
        e.w32(AUDIO_BLOCKS, b + 1)
        for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
            buf(a, f, s)
        call(0x08056FD0, PAD, v, SCR, TMP, stack=(VOUT, MIX))
    return seen.get("rate"), seen.get("cycles")


def want_hz(note, root, pitch=0, mod=0.0):
    n = note if note else (root if root else 60)        # a pad press (note 0) plays the root (0 = C4)
    return 261.6256 * 2 ** ((n - 60) / 12 + pitch / 12000 + mod)


SEMI = np.array([1.0, 1.0594631, 1.1224620, 1.1892071, 1.2599210, 1.3348399, 1.4142136, 1.4983071, 1.5874011,
                 1.6817928, 1.7817974, 1.8877486], np.float32)


def old_cycles(rate, root):
    """the lines before, exactly (float32, their order): |rate| x 8 x root_hz(root) x (1 / 48000)"""
    r = root if root else 60
    r = 0 if r < 0 else 127 if r > 127 else r
    f = np.float32(261.6256)
    while r >= 72:
        f, r = np.float32(f * np.float32(2.0)), r - 12
    while r < 60:
        f, r = np.float32(f * np.float32(0.5)), r + 12
    f = np.float32(f * SEMI[r - 60])
    a = np.float32(abs(np.float32(rate)))
    return np.float32(np.float32(np.float32(a * np.float32(8.0)) * f) * np.float32(np.float32(1.0) / np.float32(48000.0)))


def cents(got, want):
    return 1200 * math.log2(got / want) if got > 0 and want > 0 else float("inf")


# ---- the sweep: the frequency each engine is handed ----
WT_RENDER, OSC_RENDER = e.sym["wt_render_set"], e.sym["osc_render"]   # the Wavetable engine as wt_voice_read calls it
e.stubs[WT_RENDER] = wt_engine_stub
e.stubs[OSC_RENDER] = osc_engine_stub
cases = [(r, p) for r in range(128) for p in (0, -24000, 24000)]
for osc in (1, 0):
    off, same, n_cases, n_stock, n_moved = [], [], 0, 0, 0
    for root, pitch in cases:
        for note in range(128):
            rate, cyc = play(osc, note, root, pitch)
            if cyc is None:
                off.append((note, root, pitch, "no note"))
                continue
            n_cases += 1
            c = cents(cyc * 48000, want_hz(note, root, pitch))
            if abs(c) > 0.5:
                off.append((note, root, pitch, round(c, 2)))
            r = root if root else 60
            d = (note if note else r) - r
            if abs(rate) < 8.0 and abs(d) <= 120:        # stock stopped nothing: the old lines' cycles, bit for bit
                n_stock += 1
                if np.float32(cyc) != old_cycles(rate, root):
                    same.append((note, root, pitch, cyc, float(old_cycles(rate, root))))
            else:
                n_moved += 1
    mode = "Oscillator" if osc else "Wavetable"
    check(f"{mode}: the frequency the engine is handed is the note's own (Pitch added), to 0.5 cent, for every note "
          f"0..127 at every Root Note 0..127, Pitch 0, -24 and +24 st: {n_cases} notes, {n_moved} of them past one of "
          "stock's stops", not off and n_cases == len(cases) * 128, off[:6])
    check(f"{mode}: the {n_stock} notes stock stopped nowhere are handed exactly the old lines' cycles (bit for bit)",
          not same and n_stock > 0, same[:4])

# ---- a modulation of the pitch (the render's own sum: + 0x30 of FUN_0806fb30's object) ----
mbad = []
for osc in (1, 0):
    for note, root, mod in ((127, 60, 1.0), (100, 24, 2.0), (60, 60, 1.0), (30, 120, -3.0), (5, 127, -3.0),
                            (110, 1, 1.0), (72, 60, -1.5)):
        rate, cyc = play(osc, note, root, 0, mod)
        c = cents(cyc * 48000, want_hz(note, root, 0, mod)) if cyc else float("inf")
        if abs(c) > 0.5:
            mbad.append((osc, note, root, mod, round(c, 2)))
check("a pitch modulation (+1, +2 octaves past the 8.0 stop, -3 octaves at the bottom, inside both stops): the "
      "frequency handed is the note's own with it, for both modes", not mbad, mbad)

# ---- heard: the real engines, the pitch of what they render ----
del e.stubs[WT_RENDER]
del e.stubs[OSC_RENDER]


def heard(x):
    x = x[FR * 4:]
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))
    return np.argmax(X) * 48000 / (8 * len(x))


hbad, got = [], []
for osc in (1, 0):
    for note, root, pitch, label in ((108, 24, 0, "C8 from Root Note C1"), (120, 36, 0, "C9 from Root Note C2"),
                                     (127, 1, 0, "G9 from Root Note C#-1"), (127, 60, 7000, "note 127 + 7 st"),
                                     (96, 24, 0, "C7 from C1"), (69, 0, 0, "A4")):
        play(osc, note, root, pitch, blocks=40)
        f = heard(np.concatenate(handed)) if handed else 0
        w = want_hz(note, root, pitch)
        got.append((("Osc" if osc else "WT"), label, round(f, 1), round(w, 1)))
        if abs(cents(f, w)) > 5:
            hbad.append(got[-1])
print("     heard: " + ", ".join(f"{m} {lab} {f} Hz" for m, lab, f, _ in got))
check("heard (FFT of the rendered note): a Sine Oscillator and the Warm table at C8 / C9 from Root Note C1 / C2, G9 from "
      "C#-1, note 127 + 7 st, C7, A4 - each the note's pitch to 5 cents", not hbad, hbad)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
