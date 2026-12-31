"""The audio task's real block, under Unicorn: what Oscillator and Wavetable voices cost it, and how deep its stack goes.

What runs real: the boot of test_bootmem.py (reset handler, main, the GUI task's init, its Boot class, taken from that
file), a project saved by savexml with four samples given and loaded through the real loader FUN_08096ad8; then, on the
booted engine, stock's voice start FUN_08058548 on its real class-A pads (vtable 0x080d06c8, one shared pool of 32
voices) and THE AUDIO TASK'S BLOCK CALLBACK FUN_0804cb1c, whole, on the audio task's own stack (painted), 128 frames a
block: the engine's control tick, its walk of the audio graph down to every class-A pad, the voice render FUN_08056fd0
-> voice_read -> wt_voice_read -> osc_render / wt_render, stock's post-process and envelope, the inserts, the reverb and
delay, the compressor, the Master FX, the clipper. Every instruction is counted (bank 2 apart).
Modelled: the pads' mode as the app's mode message sets it (pad + 0x29 = 1), their Launch Mode (pad + 0x11c) and voice
count (pad + 0x110); the Wavetable cache filled as if the GUI had drawn tables 1..8 (one block of noise for all eight:
what is read costs the same); a note's start stamp as stock's voice start writes it.
Checked:
  - THE CPU GUARD COUNTS WAVETABLE VOICES (wt_voice.c): the verifier's scenario, 3 heavy Oscillator notes (Sync, FM 100 %
    x8, Sub, Detune 50) at C8 with 29 Wavetable notes at Detune 50 between C7 and C8 - and 32 Wavetable notes at Detune
    50 alone - every voice still sounding in every block, none ended; the Oscillator notes lite, the Wavetable notes
    past OSC_CEIL lite (Detune sides dropped), and the real block's instructions a sample pinned (CYBERBOX before the
    guard counted them: 7,985 and 7,105 once settled, 9,381 and 8,514 in the notes' first block); what the guard
    charges a block for its voices (struct wt_guard used) is never less than what they really cost it, Hold's fade and
    stock's per-voice work included;
  - THE AUDIO TASK'S STACK: its deepest point in the real block over every kind of voice of ours and the expensive FX
    (Oscillator full and lite, Wavetable at Detune 50, Hold notes in Trigger fading out, Prism / TapeScam / VHS, Room,
    the four inserts, Smash), pinned; the voice render's entry depth (test_oscvoice.py adds its own measured render
    depth to it); and the margin of the task's 10,240 bytes with an interrupt's frame and the context switch's save.
NOT run: the app's note-on path (pads, MIDI, sequencer), the GUI drawing the tables, the M7's real cycle counts (Unicorn
counts instructions), the codec's DMA.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_S0, UC_ARM_REG_SP

# test_bootmem.py's harness (its Boot class and helpers), without its checks
_src = open("tests/whole/test_bootmem.py").read()
BM = {"__name__": "test_bootmem_harness", "__file__": __file__}
exec(compile(_src[:re.search(r"^# -+ the boots$", _src, re.M).start()], "tests/whole/test_bootmem.py", "exec"), BM)
RET = BM["RET"]

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def const(name):
    """a #define of src/wavetable/wt_voice.c, as the C compiler reads it (plain integer arithmetic)"""
    m = re.search(r"^#define\s+%s\s+(\([^)]*\)|\d+)" % name, open("src/wavetable/wt_voice.c").read(), re.M)
    return int(eval(m.group(1)))


OSC_BUDGET, OSC_CEIL = const("OSC_BUDGET"), const("OSC_CEIL")
VOICE_COST, WT_COST, WT_COST_LITE = const("VOICE_COST"), const("WT_COST"), const("WT_COST_LITE")
FR = 128

# ---- the boot, the project, the engine's pads ----
b = BM["Boot"](BM["IMAGE"])
check("the image boots (reset, main, the GUI task's init)", b.boot(), b.crashes)
e, uc = b.e, b.uc
a1, a2, a3 = (e.r32(BM["DISK_OBJ"] + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
path = BM["SCRATCH"] + 0x100
uc.mem_write(path, BM["PRESET"] + b"\0")
DSP = b.task_stack(BM["DISK_TASK"])
b.written = []
ok = b.run(e.sym["savexml"], RET, DSP, 2_000_000_000, "save", (path, a1, a2, a3))
xml = b"".join(b.written).decode()
for n, (row, col) in enumerate(((0, 0), (2, 0), (1, 2), (3, 4))):
    xml = xml.replace(f'<cell row="{row}" column="{col}" layer="0" filename="" type="samtempl">',
                      f'<cell row="{row}" column="{col}" layer="0" filename="\\\\Kit\\\\s{n}.wav" type="sample">')
b.file = xml.encode()
ok = ok and b.run(BM["LOADER"], RET, DSP, 3_000_000_000, "load", (path, a1, a2, a3))
check("a project saved by savexml, four samples given, loads through the real loader", ok, b.crashes)
OUT = 0x71000000
uc.mem_map(OUT, 0x80000)
CTX, ENG = OUT + 0x40000, OUT + 0x50000
TOP = b.task_stack(0x08043E65)                                  # the audio task's stack: its top, as the task starts
tcb = e.r32(BM["THREAD_HANDLES"][1]) & 0xFFFFFFFF
LOW = e.r32(tcb + 0x30) & 0xFFFFFFFF                            # ... its bottom (the TCB's pxStack)
d = np.frombuffer(bytes(uc.mem_read(0xC0000000, 0x4000000)), np.uint32)
pads = {}
for i in np.nonzero(d == 0x080D06C8)[0]:
    pads[e.r32(0xC0000000 + 4 * int(i) + 0x18) & 0xFFFF] = 0xC0000000 + 4 * int(i)
check(f"the engine's 16 class-A pads, one voice pool ({len(pads)} pads)", len(pads) == 16 and
      len({e.r32(p + 0x24) for p in pads.values()}) == 1, len(pads))


def call(fn, *args, stack=(), sp=None, s0=None):
    sp = sp or DSP - 0x200
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
    for i, v in enumerate(stack):
        e.w32(sp + 4 * i, v)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(fn | 1, RET, count=400_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, hex(uc.reg_read(UC_ARM_REG_PC))
    return uc.reg_read(UC_ARM_REG_R0)


J3 = call(e.sym["j3_block"])
AREA = J3 + 0x40
SLOTS, GUARD = AREA + 0xF0, AREA + 0xD4                         # wt_voice.h WTA_SLOTS / WTA_GUARD
gap = (e.r32(0x2400008C) & 0xFFFFFFFF) + 0x1000                 # the cache, as if the GUI had drawn tables 1..8
uc.mem_write(gap, np.random.default_rng(1).integers(-20000, 20000, 81408, dtype=np.int16).tobytes())
uc.mem_write(AREA, struct.pack("<II", 0x43545733, 0) + bytes(range(8)) + bytes([8] * 8) + bytes(32) +
             struct.pack("<8I", *[gap] * 8))
APP = 0x24020088
SETTINGS, APP_FX = APP + 0x8C90, APP + 0x2FC0
P = dict(WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165, OSC=0x13D, WIDTH=0x13E, SUB=0x13F, SYNC=0x140,
         FM=0x141, RATIO=0x142)
HOLD = 24
SNAP = [(a, bytes(uc.mem_read(a, z - a + 1))) for a, z, _ in uc.mem_regions() if not 0x08000000 <= a < 0x08200000]

# ---- counting, and each voice's render (the buffer wt_voice_read wrote, as stock's post-process FUN_08055bb8 takes it)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
ncache, cnt = {}, {"n": 0, "b2": 0}


def on_block(u, addr, size, _):
    k = ncache.get((addr, size))
    if k is None:
        k = ncache[(addr, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(addr, size)), addr)) or 1
    cnt["n"] += k
    if addr >= 0x08100000:
        cnt["b2"] += k


rendered, pending, fd0 = [], [], []


def at_read(u, a, s, _):
    sp = u.reg_read(UC_ARM_REG_SP)
    pending.append((u.reg_read(UC_ARM_REG_R3), e.r32(sp), e.r32(sp + 4) & 0xFFFFFFFF))


def at_post(u, a, s, _):
    if pending:
        n, off, o = pending.pop()
        lp, rp = e.r32(o + 8) & 0xFFFFFFFF, e.r32(o + 0xC) & 0xFFFFFFFF
        x = np.frombuffer(bytes(u.mem_read(lp + 4 * off, 4 * n)) + bytes(u.mem_read(rp + 4 * off, 4 * n)), np.float32)
        rendered.append(float(np.sqrt(np.mean(x.astype(np.float64) ** 2))))


uc.hook_add(UC_HOOK_CODE, at_read, begin=e.sym["wt_voice_read"] & ~1, end=e.sym["wt_voice_read"] & ~1)
uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)
uc.hook_add(UC_HOOK_CODE, lambda u, a, s, _: fd0.append(TOP - u.reg_read(UC_ARM_REG_SP)), begin=0x08056FD0, end=0x08056FD0)
osc_in = []
uc.hook_add(UC_HOOK_CODE, lambda u, a, s, _: osc_in.append(TOP - u.reg_read(UC_ARM_REG_SP)), begin=e.sym["osc_render"] & ~1,
            end=e.sym["osc_render"] & ~1)


def setv(store, pid, v):
    call(0x08093ECC, store, pid, v)


def store(idx):
    return APP + 0x1840 + (idx // 4) * 0xF0 + (idx % 4) * 0x30


class Run:
    """a scenario from the booted snapshot: groups of (kind 'wt' / 'osc', count, lowest note, highest, rows), up to 8
    voices a pad, pads in order; launch: pad + 0x11c (1 Trigger, 2 Gate); fx: global / reverb / insert settings"""

    def __init__(self, groups, launch=2, fx=None, count=True):
        for a, data in SNAP:
            uc.mem_write(a, data)
        self.hook = uc.hook_add(UC_HOOK_BLOCK, on_block) if count else None
        for k, v in (fx or {}).items():
            if k == "mfx":
                setv(SETTINGS, 0x1DB, v)                        # master.c P_MFX: 1 VHS, 2 Prism, 3 TapeScam
            elif k == "comp":
                setv(SETTINGS, 0xB4, v)                         # comp.c: 7 Smash
            elif k == "room":
                setv(APP_FX + 0x18, 0x198, v)                   # fx2.c: the reverb's Type, 1 Room
            elif k == "ins":
                for idx in range(16):
                    setv(store(idx), 0x1B6, v)                  # insert.c P_INS: 1 Phaser .. 4 Transient
        self.voices, idx = [], 0
        for kind, count, lo, hi, rows in groups:
            left = count
            while left > 0:
                pad, k = pads[(idx // 4) << 8 | idx % 4], min(8, left)
                setv(store(idx), P["OSC"], 0 if kind == "wt" else 1)
                setv(store(idx), P["WT"], 1 + idx % 8 if kind == "wt" else 0)
                for r, v in rows.items():
                    setv(store(idx), P[r], v)
                e.w32(pad + 0x110, k)
                uc.mem_write(pad + 0x11C, bytes([launch]))
                uc.mem_write(pad + 0x29, b"\x01")
                for j in range(k):
                    call(0x08058548, pad, CTX, 0, lo + (j * (hi - lo)) // max(1, k - 1), stack=(100, ENG, 1))
                    self.voices.append(e.r32(pad + 0x2C + 4 * (e.r32(pad + 0x6C) - 1)) & 0xFFFFFFFF)
                idx += 1
                left -= k
        self.blocks = []

    def block(self):
        uc.mem_write(LOW, b"\xA5" * (TOP - 0x100 - LOW))
        cnt.update(n=0, b2=0)
        rendered.clear()
        pending.clear()
        fd0.clear()
        ok = b.run(0x0804CB1C, RET, TOP - 0x40, 800_000_000, "block", (0x2400A9C0, OUT, OUT + 0x10000, FR * 4))
        raw = bytes(uc.mem_read(LOW, TOP - LOW))
        hwm = TOP - LOW - (len(raw) - len(raw.lstrip(b"\xA5")))
        alive = sum(1 for p in pads.values() for q in range(max(0, e.r32(p + 0x6C)))
                    if e.r8(e.r32(p + 0x2C + 4 * q) & 0xFFFFFFFF))
        sl = [bytes(uc.mem_read(SLOTS + 0x40 * k, 16)) for k in range(32)]
        kinds = [("O" if s[:4] == b"3SCO" else "W", s[13]) for s in sl if s[:4] in (b"3SCO", b"3WTV")]   # SLOT_OSC / _MAGIC
        r = dict(ok=ok, n=cnt["n"], b2=cnt["b2"], hwm=hwm, alive=alive, rms=list(rendered), kinds=kinds,
                 used=struct.unpack("<i", bytes(uc.mem_read(GUARD + 4, 4)))[0], fd0=max(fd0) if fd0 else None)
        self.blocks.append(r)
        return r

    def run(self, nblocks, each=None):
        for i in range(nblocks):
            if each:
                each(i)
            self.block()
        if self.hook is not None:
            uc.hook_del(self.hook)
        return self.blocks


def per_sample(bl):
    return [round(x["n"] / FR) for x in bl]


def lite(bl, kind):
    return sum(1 for k, l in bl["kinds"] if k == kind and l), sum(1 for k, l in bl["kinds"] if k == kind)


HEAVY = dict(SYNC=70, FM=1000, RATIO=10, SUB=1000, DETUNE=50)    # Saw, Sync 7.9x, FM 100 % x8, Sub 100 %, Detune 50
idle = Run([]).run(12)
# ---- 1. the CPU guard counts Wavetable voices: the verifier's scenario ----
mix = Run([("osc", 3, 108, 110, HEAVY), ("wt", 29, 96, 108, dict(DETUNE=50))]).run(12)
ps = per_sample(mix)
WT_FULL = OSC_CEIL // ((WT_COST + VOICE_COST) * FR)
check(f"3 heavy Oscillator notes at C8 + 29 Wavetable notes at Detune 50, C7..C8, through the real block: all 32 sound "
      f"in every block, none ended (quietest render {min(min(x['rms']) for x in mix):.3f})",
      all(x["ok"] and x["alive"] == 32 and len(x["rms"]) == 32 and min(x["rms"]) > 0.02 for x in mix),
      [(x["ok"], x["alive"], len(x["rms"])) for x in mix])
check(f"...the Wavetable voices fill the budget: the 3 Oscillator notes go lite, one a block ({[lite(x, 'O')[0] for x in mix[:5]]}), "
      f"{WT_FULL} Wavetable notes keep their Detune and the {29 - WT_FULL} begun past OSC_CEIL play without its sides "
      f"({lite(mix[-1], 'W')} lite)", lite(mix[3], "O") == (3, 3) and lite(mix[-1], "W") == (29 - WT_FULL, 29),
      ([lite(x, "O") for x in mix], lite(mix[-1], "W")))
check(f"...instructions a sample, the whole block: {ps} - settled (blocks 4..11) at most {max(ps[4:]):,} <= 6,000 (CYBERBOX "
      f"before: 7,985), the notes' first block {ps[0]:,} <= 8,500 (before: 9,381); idle {max(per_sample(idle)):,}",
      max(ps[4:]) <= 6000 and ps[0] <= 8500, ps)
wt32 = Run([("wt", 32, 96, 108, dict(DETUNE=50))]).run(8)
ps = per_sample(wt32)
check(f"32 Wavetable notes at Detune 50, C7..C8: all 32 sound in every block, {WT_FULL} keep their Detune, "
      f"{lite(wt32[-1], 'W')[0]} lite; instructions a sample {ps}: settled at most {max(ps[2:]):,} <= 6,000 (before: "
      f"7,105), first block {ps[0]:,} <= 7,500 (before: 8,514)",
      all(x["alive"] == 32 and len(x["rms"]) == 32 and min(x["rms"]) > 0.02 for x in wt32) and
      lite(wt32[-1], "W") == (32 - WT_FULL, 32) and max(ps[2:]) <= 6000 and ps[0] <= 7500,
      (ps, [x["alive"] for x in wt32], lite(wt32[-1], "W")))
# what the guard charges a block (struct wt_guard used, after the block) against what its voices really cost it (the
# block's instructions over the idle block's, same block of the run): Hold in Trigger (the fade loop) everywhere
worst = []
for nm, groups in (("Wavetable, Detune 50", [("wt", 16, 36, 108, dict(DETUNE=50, DECAY=HOLD))]),
                   ("Wavetable, Detune 0", [("wt", 16, 36, 108, dict(DETUNE=0, DECAY=HOLD))]),
                   ("Oscillator, plain Saw", [("osc", 16, 24, 120, dict(DECAY=HOLD))]),
                   ("Oscillator, plain Noise + Sub", [("osc", 16, 24, 120, dict(OSC=5, SUB=1000, DECAY=HOLD))]),
                   ("Oscillator, heavy at C5..C6", [("osc", 2, 72, 84, dict(HEAVY, DECAY=HOLD))]),
                   ("the verifier's mix", [("osc", 3, 108, 110, dict(HEAVY, DECAY=HOLD)),
                                           ("wt", 29, 96, 108, dict(DETUNE=50, DECAY=HOLD))])):
    bl = Run(groups, launch=1).run(6)
    r = [(x["n"] - y["n"]) / max(1, x["used"]) for x, y in zip(bl[2:], idle[2:])]
    worst.append((nm, round(max(r), 3), round(bl[-1]["used"] / FR)))
check(f"the guard's charge (WT_COST {WT_COST} / WT_COST_LITE {WT_COST_LITE} / osc_cost, + VOICE_COST {VOICE_COST} a "
      f"voice) is never less than what its voices really cost the block, Hold's fade and stock's per-voice work "
      f"included (real / charged, settled blocks: {worst})", all(w[1] <= 1.0 for w in worst), worst)

# ---- 2. the audio task's stack ----
TASK_STACK = 0xA00 * 4                                          # test_oscvoice.py: audioTask, 0xa00 words
ENTRY = 8                    # the unit enters the callback 72 B below the top (push {r3, lr} @0x08043e64, then FUN_08041470's
                             # 9 registers + sub sp, #0x1c), here 64 (TOP - 0x40): its depths are 8 B more
EXC = 208                    # an interrupt's frame with FP state (26 words, + 4 B of alignment) and the context switch's
                             # software save (r4-r11, lr, s16-s31: 25 words): the most that lands on the task's stack
stack = []


def ff(t):
    """every note's clock to sample t (Hold in Trigger: the last 20 ms before 60 s, the fade loop running)"""
    def each(i):
        if i == 2:
            for k in range(32):
                m = e.r32(SLOTS + 0x40 * k) & 0xFFFFFFFF
                if m in (0x4F435333, 0x56545733):
                    e.w32(SLOTS + 0x40 * k + 16 + (24 if m == 0x4F435333 else 12), t)
    return each


for nm, groups, kw, nb, each in (
        ("no voice", [], {}, 3, None),
        ("an Oscillator note, heavy, full, at C7", [("osc", 1, 96, 96, HEAVY)], {}, 4, None),
        ("32 heavy Oscillator notes at C7..C8 (lite)", [("osc", 32, 96, 108, HEAVY)], {}, 6, None),
        ("32 Wavetable notes, Detune 50", [("wt", 32, 36, 108, dict(DETUNE=50))], {}, 4, None),
        ("Hold in Trigger, fading out (Oscillator heavy + Wavetable)", [("osc", 4, 84, 96, dict(HEAVY, DECAY=HOLD)),
                                                                         ("wt", 8, 60, 96, dict(DETUNE=50, DECAY=HOLD))],
         dict(launch=1), 8, ff(60 * 48000 - 4 * FR)),
        ("Prism, Room, Phaser on every pad, Smash", [("osc", 4, 84, 108, HEAVY), ("wt", 8, 36, 108, dict(DETUNE=50))],
         dict(fx=dict(mfx=2, room=1, ins=1, comp=7)), 20, None),
        ("TapeScam, Room, Flanger on every pad", [("osc", 4, 84, 108, HEAVY), ("wt", 8, 36, 108, dict(DETUNE=50))],
         dict(fx=dict(mfx=3, room=1, ins=2)), 20, None),
        ("VHS, Gate on every pad", [("osc", 4, 84, 108, HEAVY), ("wt", 8, 36, 108, dict(DETUNE=50))],
         dict(fx=dict(mfx=1, ins=3)), 20, None),
        ("Transient on every pad", [("osc", 4, 84, 108, HEAVY), ("wt", 8, 36, 108, dict(DETUNE=50))],
         dict(fx=dict(ins=4)), 20, None)):
    bl = Run(groups, count=False, **kw).run(nb, each)
    stack.append((nm, max(x["hwm"] for x in bl), min([x["fd0"] for x in bl if x["fd0"]] or [0]),
                  all(x["ok"] for x in bl)))
    print(f"     {nm}: deepest {stack[-1][1]} B below the task's top, the voice render entered at {stack[-1][2]} B")
deep = max(s[1] for s in stack)
fd0s = {s[2] for s in stack if s[2]}
check(f"every scenario's blocks run to their end ({len(stack)} scenarios)", all(s[3] for s in stack), stack)
m = re.search(r"^ABOVE = (\d+) \+ (\d+)", open("tests/osc/test_oscvoice.py").read(), re.M)   # test_oscvoice.py's figure
above = int(m.group(1)) + int(m.group(2)) if m else None
check(f"the voice render FUN_08056fd0 is entered {sorted(fd0s)} B below the task's top in the real block (the callback, "
      f"the control tick, the engine's graph walk FUN_0804f4d4 x 17, FUN_0804e2d4 -[vtable +0xc]-> the class-A pad), "
      f"+ {ENTRY} on the unit: test_oscvoice.py's ABOVE ({above}), which its margin is reckoned from",
      above is not None and fd0s == {above - ENTRY}, (fd0s, above))
# the Oscillator's deepest: osc_render's entry in the real block + its own depth, swept over every shape and path
OSC_IN = max(osc_in)
V, PRM, LB, RB = OUT + 0x60000, OUT + 0x60100, OUT + 0x61000, OUT + 0x62000
SPX = TOP - 0x400
own = (0, None)
for shape in range(1, 6):
    for sync, fm, ratio in ((0, 0, 1), (80, 0, 1), (0, 100, 10), (80, 100, 10), (37, 100, 7), (13, 50, 0)):
        for detune in (0, 50):
            for note in (60, 96, 120):
                uc.mem_write(V, bytes(48))
                uc.mem_write(PRM, bytes([shape, 50, 100, sync, fm, ratio, detune, 0]) + struct.pack("<I", 7))
                call(e.sym["osc_note_on"], V, PRM, HOLD)
                for _ in range(2):
                    uc.mem_write(SPX - 0x1000, b"\xA5" * 0x1000)
                    call(e.sym["osc_render"], V, LB, RB, FR, stack=(0,), sp=SPX, s0=261.6256 * 2 ** ((note - 60) / 12) / 48000)
                    raw = bytes(uc.mem_read(SPX - 0x1000, 0x1000))
                    dd = 0x1000 - (len(raw) - len(raw.lstrip(b"\xA5")))
                    if dd > own[0]:
                        own = (dd, dict(shape=shape, sync=sync, fm=fm, ratio=ratio, detune=detune, note=note))
osc_worst = OSC_IN + own[0]
check(f"the Oscillator's deepest: osc_render entered {OSC_IN} B below the task's top in the real block, its own depth "
      f"{own[0]} B at most over every shape x Sync x FM x Detune at C4 / C7 / C9 ({own[1]}): {osc_worst} B; no scenario "
      f"above went deeper ({deep})", deep <= osc_worst and 0 < own[0] < 640, (deep, osc_worst, own))
worst = max(deep, osc_worst)
check(f"THE AUDIO TASK'S DEEPEST POINT: {worst} B below its top (no voice: {stack[0][1]}; Wavetable at Detune 50: "
      f"{stack[3][1]}): pinned at 4,096 at most", worst <= 4096, stack)
total = worst + ENTRY + EXC
check(f"THE MARGIN: {worst} + {ENTRY} B (the unit's entry frames) + {EXC} B (an interrupt's FP frame and the context "
      f"switch's save) = {total:,} B of the audio task's {TASK_STACK:,} ({TASK_STACK - total:,} B to spare)",
      total <= TASK_STACK // 2, total)
print(f"{fails} failed")
sys.exit(1 if fails else 0)
