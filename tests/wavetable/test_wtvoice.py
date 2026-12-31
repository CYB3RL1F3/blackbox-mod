"""The Wavetable pad mode inside the engine, end to end, under Unicorn: nothing of ours stubbed.

Real firmware runs for: stock's pad and voice-pool constructors, stock's voice start FUN_08058548 with our lookup hook
(wt_find -> wt_find_b2 -> wt_source, the fake source and its stream in bank 2), stock's class-A render FUN_08056fd0 through our reader
hook (voice_read_a -> voice_read -> wt_voice_read in bank 2) and stock's own post-process FUN_08055bb8, stock's envelope;
the GUI-side table drawing (wt_poll -> wt_gui_step -> wt_cache_step -> its parts of a frame) as the ARM build, its blocks
from stock's SDRAM heap FUN_08044404 / FUN_08044470 (the unit's state: top 0x24000088, bottom 0x2400008C, list head
0x24002E7C) inside vPortEnterCritical / vPortExitCritical as built - the A-profile core here has no BASEPRI, so their
`msr basepri` and `cpsie i` run against stand-in registers, as emu.py does for PRIMASK.
Checked: the ARM build draws a table byte for byte as the Mac build does (host/render_wt.py, the demos); it takes a
block from the heap, then a scratch, then draws a part of a frame a GUI frame and hands the table out only whole; every enter of
the critical section is matched by an exit; a Wavetable pad with NO sample starts a voice (the stock lookup alone finds
nothing); that voice gets the fake source, stereo, rate 0.125 at the root; it sounds, in both channels, at the note's
pitch (A4 = 440 Hz from root C4) and at the root's octave above; its position stays pinned every block, so a pad whose
Length was once set (pad + 0x5c0 cleared: stock would release at Start + Length) keeps playing; a pad's own Root Note
other than C4 plays its root at the root's pitch; the S950 rate word is zeroed; the note ends at its Decay and the voice
is freed, and a new note on that voice starts afresh; a pad that is not Wavetable gets stock's lookup (it runs once), a
Wavetable pad never reaches it.
NOT run: the app's note-on path (pads, MIDI, sequencer) in front of voice start, the GUI on the glass. The heap's
handshake with the disk task and the permanent allocator: test_wtheap.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

sys.path.insert(0, "host")
import render_wt as W  # noqa: E402
from emu import BASE, RET, STACK, Emu  # noqa: E402

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def rf(a):
    return struct.unpack("<f", uc.mem_read(a, 4))[0]


def call(fn, *args, stack=(), count=20_000_000):
    sp = STACK - 0x100
    for i, v in enumerate(stack):
        e.w32(sp + 4 * i, v)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=count)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return"
    return uc.reg_read(UC_ARM_REG_R0)


# ---- the RTOS critical section around a take (wt_voice.c take): vPortEnterCritical 0x08087FD8 / vPortExitCritical
# 0x08088024 as built; their BASEPRI writes and `cpsie i` against stand-ins. Each enter and exit recorded. ----
img = open(IMG, "rb").read()
cpu = {"basepri": 0}
crit = []


def _msr(a):
    def op():
        cpu["basepri"] = uc.reg_read(UC_ARM_REG_R3) & 0xFF
        uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1)
    return op


def _cpsie(a):
    def op():
        e.primask = 0
        uc.reg_write(UC_ARM_REG_PC, (a + 2) | 1)
    return op


for a in (0x08087FDE, 0x0808800E, 0x08088030, 0x08088048):
    assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)       # msr basepri, r3
    e.stubs[a] = _msr(a)
for a in (0x08087FEA, 0x0808801A, 0x0808803C):
    assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)           # cpsie i
    e.stubs[a] = _cpsie(a)
for a, n in ((0x08087FD8, "in"), (0x08088024, "out"), (0x08044404, "take"), (0x08044470, "free")):
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d, n=n: crit.append((n, cpu["basepri"], e.r32(0x240000CC))), begin=a, end=a)
for a in (0x0808801C, 0x0808803E, 0x0808A37C):           # vPortEnterCritical from an ISR / an exit with no enter /
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: (crit.append(("hang", 0, 0)), uc.emu_stop()), begin=a, end=a)  # the heap's hang

# ---- SDRAM: master.c's block, CYBERBOX's, the heap (empty: its top at 0xC4000000, no block in its list) ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x2400008C, 0xC3100000)
e.w32(0x24000088, 0xC4000000)
e.w32(0x24002E7C, 0)
e.meter_up()

# ---- pad 0's settings, in the app's store layout {vt, entries, type, count, cap} ----
APP_PADS = 0x24020088 + 0x1840
ENTRIES = 0x24064000
P = dict(MODE=0x8B, MULTISAM=0xEA, WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165)


def settings(**kw):
    vals = {P["MODE"]: 0, P["MULTISAM"]: 0, P["WT"]: 0, P["POS"]: 0, P["SWEEP"]: 0, P["DECAY"]: 23, P["DETUNE"]: 0}
    vals.update({P[k]: v for k, v in kw.items()})
    uc.mem_write(ENTRIES, b"".join(struct.pack("<HHi", i, 0, v) for i, v in vals.items()))
    uc.mem_write(APP_PADS, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(vals), 104))


# ---- the tables: drawn by the ARM build into a block of the heap, a part of a frame a GUI frame ----
settings(WT=2)                                       # Warm
# wt.h struct wt_cache: table[8] at +8, frames[8] at +16, base[8] (each slot's block) at +56
cache = lambda: (struct.unpack("<8b", uc.mem_read(AREA + 8, 8)), list(uc.mem_read(AREA + 16, 8)),
                 struct.unpack("<8I", uc.mem_read(AREA + 56, 32)))
TABLE = W.FRAMES * W.FRAME_LEN * 2                   # 162,816 B
call("wt_poll", count=400_000_000)
call("wt_poll", count=400_000_000)
t, fr, base = cache()
check("the GUI takes the table's block from the heap (162,816 B under 0xC4000000), then the drawing scratch under it",
      base[0] == 0xC4000000 - TABLE and [c[0] for c in crit if c[0] in ("take", "free")] == ["take", "take"]
      and e.r32(0x24000088) & 0xFFFFFFFF < base[0] - 16, ([hex(x) for x in base], crit))
check("...each take inside the critical section (BASEPRI 0x50, nesting 1), every enter matched by an exit",
      [c[1:] for c in crit if c[0] == "take"] == [(0x50, 1), (0x50, 1)] and [c[0] for c in crit if c[0] in ("in", "out")]
      == ["in", "out", "in", "out"] and e.r32(0x240000CC) == 0 and cpu["basepri"] == 0, crit)
counts = []
while cache()[1][0] < 7 and len(counts) < 60:
    call("wt_poll", count=400_000_000)
    counts.append(cache()[1][0])
t, fr, base = cache()
check(f"the GUI draws a table a part of a frame a GUI frame: 7 frames after {len(counts)} more polls (the count up one at a "
      f"time), not handed out yet", t[0] == 1 and fr[0] == 7 and len(counts) > 7
      and all(b - a in (0, 1) for a, b in zip([0] + counts, counts)), (t, fr, counts))
n = 0
while cache()[1][0] < 8 and n < 20:
    call("wt_poll", count=400_000_000)
    n += 1
t, fr, base = cache()
check("...whole after 8", fr[0] == 8, fr)
arm = np.frombuffer(bytes(uc.mem_read(base[0], TABLE)), np.int16)
check("the ARM build draws Warm byte for byte as the Mac build does (the demos are what the unit plays)",
      np.array_equal(arm, W.table(1)), int(np.max(np.abs(arm.astype(np.int32) - W.table(1).astype(np.int32)))))
call("wt_poll", count=400_000_000)
check("...the scratch given back once it is whole: the heap's top is the table's block again",
      e.r32(0x24000088) & 0xFFFFFFFF == base[0] - 16 and crit[-1][0] in ("free", "out") and "hang" not in [c[0] for c in crit],
      (hex(e.r32(0x24000088)), crit[-3:]))

# ---- the engine: stock's pad, its voice pool, a pool of samples with none in it ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC0100000, 0xC0200000, 0xC0300000, 0xC0400000, 0xC0500000
call(0x08055450, PAD)
call(0x0805BE88, POOL)
e.w32(PAD + 0x18, 0)                                 # pad id: row 0, col 0
e.w32(PAD + 0x20, ZPOOL)
e.w32(PAD + 0x24, POOL)
uc.mem_write(PAD + 0x29, b"\x01")
e.w32(ZPOOL, 0)
e.w32(ZPOOL + 4, 0)


lookups = []                                         # stock's sample lookup FUN_08055054, each time it runs
uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: lookups.append(1), begin=0x08055054, end=0x08055054)


def start(note):
    lookups.clear()
    call(0x08058548, PAD, CTX, 0, note, stack=(100, ENG, 1))
    n = e.r32(PAD + 0x6C)
    return n, (e.r32(PAD + 0x2C + 4 * (n - 1)) & 0xFFFFFFFF if n else 0)


settings(WT=0)
n, _ = start(60)
check("a pad that is not Wavetable gets stock's lookup (no sample here: no voice)", n == 0 and len(lookups) == 1,
      (n, len(lookups)))
settings(WT=2, DECAY=23)
n, v = start(60)
src = e.r32(v + 0xC) & 0xFFFFFFFF
check("a Wavetable pad with no sample starts a voice", n == 1 and v and not lookups, (n, hex(v), len(lookups)))
check("...on the fake source (in the SDRAM block at wt_voice.h WTA_SRC), its stream ours, handle 0x240, stereo",
      src == AREA + 0xA0 and e.r32(src + 0x20) & 0xFFFFFFFF == e.sym["wt_stream"] and e.r32(src + 0x24) == 0x240 and e.r8(src + 0x1C) == 1,
      (hex(src), hex(e.r32(src + 0x20)), e.r8(src + 0x1C)))
check("...rate 0.125 at the root (6000 Hz reported)", abs(rf(v + 0x18) - 0.125) < 1e-6, rf(v + 0x18))

FR = 128
SCR, TMP, VOUT, MIX = 0xC0600000, 0xC0610000, 0xC0620000, 0xC0630000


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)


# What the reader hands stock: the voice buffer as stock's post-process FUN_08055bb8 receives it (it then applies the
# pad's level, pan and envelope - this bare pad's level is 0 - and mixes it into the pad's buffer).
handed = {}


def at_post(u, addr, size, data):
    handed["l"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100, 4 * FR)), np.float32).copy()
    handed["r"] = np.frombuffer(bytes(uc.mem_read(VOUT + 0x100 + 4 * FR, 4 * FR)), np.float32).copy()
    handed["flags"] = bytes(uc.mem_read(VOUT + 0x10, 2))


from unicorn import UC_HOOK_CODE  # noqa: E402
uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)


def block(voice):
    for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
        buf(a, f, s)
    handed.clear()
    call(0x08056FD0, PAD, voice, SCR, TMP, stack=(VOUT, MIX))
    if not handed:
        return np.zeros(FR, np.float32), np.zeros(FR, np.float32)
    return handed["l"], handed["r"]


def play(note, blocks, **kw):
    settings(**kw)
    n0 = e.r32(PAD + 0x6C)
    _, voice = start(note)
    ls, rs = [], []
    for _ in range(blocks):
        l, r = block(voice)
        ls.append(l)
        rs.append(r)
    return voice, np.concatenate(ls), np.concatenate(rs)


def pitch(x):
    x = x[FR * 4:]
    X = np.abs(np.fft.rfft(x * np.hanning(len(x)), 8 * len(x)))
    return np.argmax(X) * 48000 / (8 * len(x))


voice, l, r = play(69, 60, WT=2, DECAY=23, SWEEP=0, POS=1000)
check("it sounds: a Wavetable note through stock's render", np.max(np.abs(l)) > 0.05, float(np.max(np.abs(l))))
check("...in both channels, the buffer marked stereo and not silent for stock's post-process",
      np.max(np.abs(r)) > 0.05 and handed.get("flags") == b"\x00\x01", handed.get("flags"))
f = pitch(l)
check("A4 from root C4: 440 Hz", abs(f - 440) < 3, round(f, 1))
# after a block the position is the pin plus stock's own step (n x rate, added after the reader): it never builds up
check("...the position pinned every block (stock's end and loop logic never fire): after 60 blocks still the pin plus "
      "one block's step", -0x10000 <= e.r32(voice + 0x10) < -0x10000 + FR * 8 and e.r32(voice + 0x14) == -1 and e.r8(voice + 0x24) == 1,
      (e.r32(voice + 0x10), e.r32(voice + 0x14)))
check("...and the S950 machine modes told no reader ran (voice + 0x108 = 0)", rf(voice + 0x108) == 0.0)
voice, l, r = play(72, 40, WT=2, DECAY=23)
f = pitch(l)
check("C5 from root C4: 523 Hz (an octave up)", abs(f - 523.25) < 4, round(f, 1))
# the pad's own Root Note (pad + 0x554, 0 = C4): a note at the root sounds at the root, whichever it is
got = []
for root, hz in ((69, 440.0), (57, 220.0), (72, 523.25)):  # A4, A3, C5 (each through a different branch of root_hz)
    e.w32(PAD + 0x554, root)
    voice, l, _ = play(root, 40, WT=2, DECAY=23)
    got.append((root, hz, round(rf(voice + 0x18), 4), round(pitch(l), 1)))
e.w32(PAD + 0x554, 0)
check("a pad's Root Note other than C4: root A4 plays A4 at 440 Hz, root A3 A3 at 220 Hz, root C5 C5 at 523 Hz (rate 0.125 "
      "at each root)", all(r == 0.125 and abs(f / hz - 1) < 0.005 for _, hz, r, f in got), got)
uc.mem_write(PAD + 0x5C0, b"\x00")
e.w32(PAD + 0x104, 48000)
voice, l, _ = play(60, 120, WT=2, DECAY=23)
check("a pad whose Length was once set (0x5c0 cleared, Length 48000): still playing after 120 blocks",
      e.r8(voice) != 0 and np.max(np.abs(l[-FR:])) > 0.05, (e.r8(voice), float(np.max(np.abs(l[-FR:])))))
uc.mem_write(PAD + 0x5C0, b"\x01")
e.w32(PAD + 0x104, 0)

# ---- the note's end: Decay 0.1 s = 4800 samples = 37.5 blocks ----
voice, l, _ = play(60, 37, WT=2, DECAY=0)
check("Decay 0.1 s: sounding through its first 37 blocks", np.max(np.abs(l[-FR * 4:-FR * 2])) > 0.005)
stage = []
for k in range(6):
    block(voice)
    stage.append(e.r8(voice + 0x2C))
check("...then its envelope is ended (fast kill: stage 4 or later) right after its 38th block", stage[0] >= 4, stage)
n0 = e.r32(PAD + 0x6C)
call(0x08055740, PAD, ENG)
check("...and stock's cleanup frees the voice", e.r32(PAD + 0x6C) < n0 and e.r32(voice + 0xC) == 0, (n0, e.r32(PAD + 0x6C)))
# stock hands that voice to the next note: our slot of it must start afresh (a new start stamp at voice + 8), not carry
# on the ended note's time and Decay
freed = voice
voice, l, _ = play(60, 40, WT=2, DECAY=23)
check("a new note on the voice the 0.1 s note ended on starts afresh: its own Decay (60 s), still sounding after 40 blocks",
      voice == freed and np.max(np.abs(l[-FR:])) > 0.05 and e.r8(voice + 0x2C) < 4,
      (hex(voice), hex(freed), float(np.max(np.abs(l[-FR:]))), e.r8(voice + 0x2C)))

# ---- a table not drawn yet: silent, but the note still ends on time ----
uc.mem_write(AREA + 8, bytes([0xFF] * 8))           # forget every table
voice, l, _ = play(60, 38, WT=5, DECAY=0)
stage = [e.r8(voice + 0x2C) for _ in range(1)]
check("a note whose table is still being drawn is silent, and still ends at its Decay",
      np.max(np.abs(l)) == 0 and stage[0] >= 4, (float(np.max(np.abs(l))), stage))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
