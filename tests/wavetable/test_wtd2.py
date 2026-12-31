"""FAST MEMORY (2.6): the audio task reads a drawn Wavetable table from its copy in the D2 domain's SRAM1-3.

Under Unicorn, nothing of ours stubbed (the rig of test_wtvoice.py): the GUI draws Warm into its block of stock's SDRAM
heap (wt_poll -> wt_gui_step -> wt_cache_step), then, a step at a time in the GUI frames with nothing to draw, copies it to
0x30000000 and compares the copy with the block; the voice is rendered through stock's class-A render FUN_08056fd0 and our
reader (wt_voice_read in bank 2). FPSCR with FZ+DN, as the unit's reset handler sets it (0x080403e4).
Checked:
 - the copy is made, byte for byte, with the SRAMs' clocks on (RCC_AHB2ENR SRAM1/2/3EN), and the heap is never called
   for it (no take, no free, the heap's top where it was): the heap's own behaviour is test_wtheap's / test_wtvoice's;
 - each GUI frame's part stays under a ceiling while it copies or compares; the frames that draw do no copy step;
 - the voice sounds the SAME, sample for sample, from the copy as from the heap (the same note rendered with the copy
   named and with it not), every table read of the copied render goes to D2 and none to the heap block; one sample
   changed in the copy changes the sound (the copy really is what is read);
 - the audio lookup costs at most 3 instructions a block more with the copy than without (miss path: test_wtlive's ceiling);
 - an idle GUI frame with no copy step, wait or look due costs wt_gui_step no more of its own instructions than the base
   (2.6 before the copy, the same frame: one Wavetable pad, two): nothing of the copy runs then;
 - ...and in those idle frames none of the bytes only the copy's steps read (struct wt_live's d2, ms, mw: d2_step's,
   d2_drop's) is read and D2 is not written (run on a copy of the state, put back after);
 - wt_rescue's take_out stops the copy's use at once (the table gone: silent, as before, on the steady path and through
   wt_live's lookup, table_get), the GUI drops it at its next step and writes D2 again only 2 audio blocks later; the
   copy is then made again;
 - the copy is read for its own table only: with msrc naming Warm's block, a note on another table drawn whole in
   another block plays the same, sample for sample, as with msrc 0 and reads nothing from D2, on the steady path, through
   wt_live's lookup (table_get) and in a crossfade (each A/B from the very same emulator state);
 - take_out (wt_rescue) while the copy is being made (each step 2..40 due), the pads emptied: the next GUI frame (idle,
   nothing to draw) drops it before any copy step (mt 0, mj MJ_WAIT), writes nothing into D2 and reads nothing from the
   emptied slot's null base (run on a copy of the state, put back after);
 - the victim path: wt_cache_step gives the copied block to another table (no take_out): the GUI's next step clears
   msrc (d2_drop) before that table can be whole there, and that table's note never reads the old copy;
 - a copy that reads back different (one word changed between its copy and its check) is never used and D2 is never
   written again this boot (the heap, as before);
 - without bank 2: all of it is bank 2's (wt_gui_step, wt_voice_read and the lookup), and no bank-1 byte names D2 or
   the RCC register; stock's one write of RCC_AHB2ENR is SystemInit's at reset, which already sets SRAM1/2/3EN.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import subprocess

import numpy as np
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

sys.path.insert(0, "host")
import render_wt as W  # noqa: E402
from emu import BASE, RET, STACK, Emu  # noqa: E402

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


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


# ---- the RTOS critical section (as test_wtvoice.py): BASEPRI writes and `cpsie i` against stand-ins; heap calls logged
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
    assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)
    e.stubs[a] = _msr(a)
for a in (0x08087FEA, 0x0808801A, 0x0808803C):
    assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)
    e.stubs[a] = _cpsie(a)
for a, n in ((0x08044404, "take"), (0x08044470, "free")):
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d, n=n: crit.append((n, uc.reg_read(UC_ARM_REG_R0))), begin=a, end=a)
for a in (0x0808801C, 0x0808803E, 0x0808A37C):
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: (crit.append(("hang", 0)), uc.emu_stop()), begin=a, end=a)

# ---- SDRAM: master.c's block, CYBERBOX's, the heap (empty) ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x2400008C, 0xC3100000)
e.w32(0x24000088, 0xC4000000)
e.w32(0x24002E7C, 0)
e.meter_up()

# j3.h's offsets, evaluated from the header (struct wt_live at J3_WTLIVE; its fast-memory bytes after its 44)
defs = {}
for line in open("src/core/j3.h"):
    m = re.match(r"#define (J3_\w+) (.+?)(/\*.*)?$", line.strip())
    if m:
        defs[m.group(1)] = eval(re.sub(r"(0x[0-9a-fA-F]+|\d+)u", r"\1", m.group(2)), {}, defs)
LIVE = J3 + defs["J3_WTLIVE"]
L_D2, L_MT, L_MS, L_MJ, L_MW = (LIVE + 44 + k for k in range(5))
MSRC = AREA + 0x60 + 52                              # struct wt_heap's msrc (WTA_HEAP + 52)
D2, RCC_AHB2ENR, BLOCKS = 0x30000000, 0x580244DC, 0x2400A58C
MJ_COPY = (162816 + 0x1FFF) // 0x2000

APP_PADS = 0x24020088 + 0x1840
ENTRIES = 0x24064000
P = dict(MODE=0x8B, MULTISAM=0xEA, WT=0x18B, POS=0x192, SWEEP=0x193, DECAY=0x163, DETUNE=0x165)


def settings(**kw):
    vals = {P["MODE"]: 0, P["MULTISAM"]: 0, P["WT"]: 0, P["POS"]: 0, P["SWEEP"]: 0, P["DECAY"]: 23, P["DETUNE"]: 0}
    vals.update({P[k]: v for k, v in kw.items()})
    uc.mem_write(ENTRIES, b"".join(struct.pack("<HHi", i, 0, v) for i, v in vals.items()))
    uc.mem_write(APP_PADS, struct.pack("<IIBBHH", 0, ENTRIES, 3, 0, len(vals), 104))


cache = lambda: (struct.unpack("<8b", uc.mem_read(AREA + 8, 8)), list(uc.mem_read(AREA + 16, 8)),
                 struct.unpack("<8I", uc.mem_read(AREA + 56, 32)))
TABLE = W.FRAMES * W.FRAME_LEN * 2                   # 162,816 B
d2_writes = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, addr, _s, _v, _d: d2_writes.append(addr), begin=D2, end=D2 + 0x48000 - 1)
counter = [0]


def counted_poll():
    counter[0] = 0
    h = uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: counter.__setitem__(0, counter[0] + 1))
    call("wt_poll", count=400_000_000)
    uc.hook_del(h)
    return counter[0]


def draw_whole():
    """GUI frames until slot 0 holds its table whole, then one more (the scratch back); D2 writes in drawing frames"""
    wrote, n = 0, 0
    while cache()[1][0] < 8 and n < 80:
        d2_writes.clear()
        call("wt_poll", count=400_000_000)
        wrote += len(d2_writes) if cache()[1][0] < 8 else 0
        n += 1
    call("wt_poll", count=400_000_000)
    return wrote, n


# wt_gui_step's own cost: the base's, measured the same way on 2.6 before the copy (snap2215's build, this rig's frames):
# an idle frame (nothing to draw, the scratch back) with one Wavetable pad, and with two
BASE_OWN = {1: 298, 2: 309}
syms_s = {}
for _line in subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True,
                            check=True).stdout.splitlines():
    _p = _line.split()
    if len(_p) == 4:
        syms_s[_p[3]] = int(_p[0], 16)
OWN_SKIP = {syms_s[n] for n in ("osc_wt", "plain", "wt_cache_step")}   # the pad loop's reads, the cache's step: theirs
OWN_GS, OWN_TAIL = syms_s["wt_gui_step"], syms_s["wts_poll"]


def gui_own():
    """one GUI frame (wt_poll): the instructions wt_gui_step runs itself, its inlined helpers and its own callees
    included, from its entry to its tail call of wts_poll, without osc_wt / plain / wt_cache_step (and what they call)"""
    st = {"in": False, "skip": 0, "n": 0}

    def hk(_u, a, _s, _d):
        if st["skip"]:
            if a != st["skip"]:
                return
            st["skip"] = 0
        if a == OWN_GS:
            st["in"] = True
        elif a == OWN_TAIL:
            st["in"] = False
        if not st["in"]:
            return
        if a in OWN_SKIP:
            st["skip"] = uc.reg_read(UC_ARM_REG_LR) & ~1
            return
        st["n"] += 1
    h = uc.hook_add(UC_HOOK_CODE, hk)
    call("wt_poll", count=400_000_000)
    uc.hook_del(h)
    return st["n"]


# ---- 1. the table drawn into the heap, then copied ----
settings(WT=2)                                       # Warm (table 1)
drew_d2, n = draw_whole()
t, fr, base = cache()
check("the GUI draws Warm whole into its heap block (162,816 B under 0xC4000000); no frame that draws writes D2",
      fr[0] == 8 and t[0] == 1 and base[0] == 0xC4000000 - TABLE and drew_d2 == 0, (t, fr, hex(base[0]), drew_d2, n))
top0, crit0 = e.r32(0x24000088) & 0xFFFFFFFF, len(crit)
costs = []
while e.r32(MSRC) & 0xFFFFFFFF == 0 and len(costs) < 2 * MJ_COPY + 6:
    costs.append(counted_poll())
heap_tab = bytes(uc.mem_read(base[0], TABLE))
check(f"the copy is made in {len(costs)} GUI frames ({MJ_COPY} copy + {MJ_COPY} check steps, after the frame that gave "
      f"the scratch back): msrc names the table's block", e.r32(MSRC) & 0xFFFFFFFF == base[0] and len(costs) <= 2 * MJ_COPY + 1,
      (hex(e.r32(MSRC) & 0xFFFFFFFF), len(costs)))
check("...byte for byte at 0x30000000, the SRAMs' clocks on (RCC_AHB2ENR SRAM1/2/3EN)",
      bytes(uc.mem_read(D2, TABLE)) == heap_tab and e.r32(RCC_AHB2ENR) & 0xE0000000 == 0xE0000000,
      hex(e.r32(RCC_AHB2ENR) & 0xFFFFFFFF))
check("...and the heap never called for it: no take, no free, its top where it was",
      len(crit) == crit0 and e.r32(0x24000088) & 0xFFFFFFFF == top0, (crit[crit0:], hex(e.r32(0x24000088))))
check(f"cost: a GUI frame that copies or compares at most 16,000 instructions (the most: {max(costs):,}; an 8 KB step; "
      f"a frame that draws: up to 1,000,000, test_wtdraw)", max(costs) <= 16_000, costs)
d2_writes.clear()
idle = [counted_poll() for _ in range(3)]
check(f"...once it is made the GUI frames copy nothing more ({idle} instructions, against {min(costs):,} to {max(costs):,} "
      f"while copying)", not d2_writes and max(idle) < min(costs) // 4, (idle, len(d2_writes)))
own1 = [gui_own() for _ in range(3)]
check(f"cost: an idle GUI frame with no D2 work due (the copy made, nothing to draw, one Wavetable pad): wt_gui_step's own "
      f"instructions at most the base's {BASE_OWN[1]} ({own1})", max(own1) <= BASE_OWN[1] and e.r8(L_MJ) == 0, own1)


def snapshot():
    return [(lo, bytes(uc.mem_read(lo, hi - lo + 1))) for lo, hi, _ in uc.mem_regions()]


def put_back(snap):
    for lo, data in snap:
        uc.mem_write(lo, data)


D2_ONLY = (L_D2, L_MS, L_MW)                         # struct wt_live's bytes that only d2_step / d2_drop read


def d2_work(frames=3):
    """`frames` GUI frames run on a copy of the whole state (put back after, and the D2 writes logged meanwhile
    dropped): the reads of d2 / ms / mw (wt_gui_step's guard reads only mj, drew, mt), the D2 writes"""
    snap, w0, got = snapshot(), len(d2_writes), []
    h = uc.hook_add(UC_HOOK_MEM_READ, lambda _u, _a, ad, _s, _v, _d: got.append(ad) if ad in D2_ONLY else None,
                    begin=L_D2, end=L_MW)
    for _ in range(frames):
        call("wt_poll", count=400_000_000)
    uc.hook_del(h)
    wrote = len(d2_writes) - w0
    del d2_writes[w0:]
    put_back(snap)
    return len(got), wrote


work1 = d2_work()
check(f"cost: ...and those idle frames do no D2 work at all: none of the bytes only the copy's steps read (d2, ms, mw) is "
      f"read, D2 not written ({work1[0]} reads, {work1[1]} writes in 3 frames)", work1 == (0, 0), work1)

# ---- 2. the engine: stock's pad, its voice pool ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC0100000, 0xC0200000, 0xC0300000, 0xC0400000, 0xC0500000
call(0x08055450, PAD)
call(0x0805BE88, POOL)
e.w32(PAD + 0x18, 0)
e.w32(PAD + 0x20, ZPOOL)
e.w32(PAD + 0x24, POOL)
uc.mem_write(PAD + 0x29, b"\x01")
e.w32(ZPOOL, 0)
e.w32(ZPOOL + 4, 0)


def start(note):
    call(0x08058548, PAD, CTX, 0, note, stack=(100, ENG, 1))
    n = e.r32(PAD + 0x6C)
    return e.r32(PAD + 0x2C + 4 * (n - 1)) & 0xFFFFFFFF if n else 0


FR = 128
SCR, TMP, VOUT, MIX = 0xC0600000, 0xC0610000, 0xC0620000, 0xC0630000


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)


handed = {}


def at_post(u, addr, size, data):
    handed["lr"] = bytes(uc.mem_read(VOUT + 0x100, 8 * FR))


uc.hook_add(UC_HOOK_CODE, at_post, begin=0x08055BB8, end=0x08055BB8)
reads = {"d2": 0, "heap": 0}
uc.hook_add(UC_HOOK_MEM_READ, lambda _u, _a, _ad, _s, _v, _d: reads.__setitem__("d2", reads["d2"] + 1),
            begin=D2, end=D2 + TABLE - 1)
heap_at = [base[0]]
uc.hook_add(UC_HOOK_MEM_READ, lambda _u, _a, ad, _s, _v, _d: reads.__setitem__("heap", reads["heap"] + (
    heap_at[0] <= ad < heap_at[0] + TABLE)), begin=0xC3000000, end=0xC3FFFFFF)


def block(voice):
    for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
        buf(a, f, s)
    handed.clear()
    call(0x08056FD0, PAD, voice, SCR, TMP, stack=(VOUT, MIX))
    return handed.get("lr", b"\0" * 8 * FR)


def play(note, blocks, **kw):
    """a fresh note, `blocks` audio blocks: its output bytes, the table reads (D2, heap block), the instructions of the
    last block in bank 2"""
    settings(**kw)
    voice = start(note)
    out = []
    reads["d2"] = reads["heap"] = 0
    for k in range(blocks):
        if k == blocks - 1:
            counter[0] = 0
            h = uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: counter.__setitem__(0, counter[0] + 1),
                            begin=0x08100000, end=0x081BFFFF)
        out.append(block(voice))
    uc.hook_del(h)
    call(0x08055740, PAD, ENG)                       # stock's cleanup between the notes
    return b"".join(out), dict(reads), counter[0]


SRC = base[0]
scenes = [dict(note=69, blocks=40, WT=2, DECAY=23, POS=1000), dict(note=60, blocks=40, WT=2, DECAY=23, POS=0, SWEEP=500),
          dict(note=48, blocks=30, WT=2, DECAY=23, POS=517, DETUNE=37), dict(note=84, blocks=30, WT=2, DECAY=0, POS=999)]
same, rd_ok, cost = [], [], []
for sc in scenes:
    kw = {k: v for k, v in sc.items() if k not in ("note", "blocks")}
    e.w32(MSRC, 0)
    heap0, r0, c0 = play(sc["note"], sc["blocks"], **kw)
    e.w32(MSRC, SRC)
    fast, r1, c1 = play(sc["note"], sc["blocks"], **kw)
    e.w32(MSRC, 0)
    heap1, r2, _ = play(sc["note"], sc["blocks"], **kw)
    same.append((heap0 == heap1, fast == heap0, np.max(np.abs(np.frombuffer(fast, np.float32)))))
    rd_ok.append((r0["d2"], r0["heap"] > 0, r1["d2"] > 0, r1["heap"]))
    cost.append(c1 - c0)
e.w32(MSRC, SRC)
check("the voice sounds the same, sample for sample, from the D2 copy as from the heap block (4 notes: Position, Sweep, "
      "Detune / unison, Decay 0; each also rendered twice from the heap, the same)",
      all(a and b and m > 0.01 for a, b, m in same), same)
check("...the copied render reads the table from D2 only (none from the heap block), the heap render from the heap only",
      all(a == 0 and b and c and d == 0 for a, b, c, d in rd_ok), rd_ok)
check(f"cost: the audio block with the copy at most 3 instructions over the same block without it ({cost})",
      all(-3 <= c <= 3 for c in cost), cost)
s0 = bytes(uc.mem_read(D2, TABLE))
uc.mem_write(D2, (np.frombuffer(s0, np.int16) ^ np.int16(0x0100)).tobytes())
sc = scenes[0]
bent, _, _ = play(sc["note"], sc["blocks"], **{k: v for k, v in sc.items() if k not in ("note", "blocks")})
uc.mem_write(D2, s0)
e.w32(MSRC, 0)
plain, _, _ = play(sc["note"], sc["blocks"], **{k: v for k, v in sc.items() if k not in ("note", "blocks")})
e.w32(MSRC, SRC)
check("...and one sample changed in the copy changes the sound (the copy is what is read)", bent != plain)

# ---- 3. take_out (wt_rescue): the copy's use stops at once; the GUI drops it; D2 rewritten only 2 audio blocks later
settings(WT=2)
crit.clear()
call("wt_rescue", AREA)
check("wt_rescue: the table's block back to the heap and msrc cleared at once, inside take_out",
      ("free", SRC) in crit and e.r32(MSRC) == 0 and cache()[2][0] == 0, (crit, hex(e.r32(MSRC) & 0xFFFFFFFF)))
silent, rds, _ = play(69, 4, WT=2, DECAY=23)
check("...a note then: silent, no table read from D2 (as before: the table is gone)",
      not np.any(np.frombuffer(silent, np.float32)) and rds["d2"] == 0, rds)


def play_gen(note, blocks, **kw):
    """play() on a fresh pad, voice pool and note slots (as 3b's play_x), the rows' gen (struct wt_live's, LIVE + 4) moved
    on before every audio block, so each block's render goes through wt_live and its lookup (table_get); the audio block
    count moves on with it"""
    call(0x08055450, PAD)
    call(0x0805BE88, POOL)
    e.w32(PAD + 0x18, 0)
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    uc.mem_write(AREA + 0xF0, bytes(32 * 0x40))
    settings(**kw)
    voice = start(note)
    assert e.r32(PAD + 0x6C) == 1 and voice, "the note did not start"
    out = []
    reads["d2"] = reads["heap"] = 0
    for _ in range(blocks):
        e.w32(BLOCKS, e.r32(BLOCKS) + 1)
        uc.mem_write(LIVE + 4, bytes([(e.r8(LIVE + 4) + 1) & 15]))
        out.append(block(voice))
    call(0x08055740, PAD, ENG)
    return b"".join(out), dict(reads)


gone, rdg = play_gen(69, 8, WT=2, DECAY=23)
check("...and through wt_live's lookup (table_get, the rows' gen moved on before every block): silent, no table read "
      "from D2 (msrc 0 names no block: a lookup that finds no table never takes the copy, which still holds Warm)",
      not np.any(np.frombuffer(gone, np.float32)) and rdg["d2"] == 0 and bytes(uc.mem_read(D2, 64)) == heap_tab[:64], rdg)
e.w32(BLOCKS, 1000)
d2_writes.clear()
drew_d2, n = draw_whole()
check("...the GUI's next step drops the copy (mt 0, waiting since the audio block it saw) and the table drawn again "
      "whole writes nothing into D2", e.r8(L_MT) == 0 and e.r8(L_MJ) == 0xFF and e.r8(L_MW) == 1000 & 0xFF
      and drew_d2 == 0 and cache()[1][0] == 8, (e.r8(L_MT), e.r8(L_MJ), e.r8(L_MW), drew_d2, cache()[1]))
d2_writes.clear()
for _ in range(4):
    call("wt_poll", count=400_000_000)
e.w32(BLOCKS, 1001)
for _ in range(2):
    call("wt_poll", count=400_000_000)
check("...no D2 write while fewer than 2 audio blocks have passed since", not d2_writes and e.r32(MSRC) == 0, len(d2_writes))
e.w32(BLOCKS, 1002)
k = 0
while e.r32(MSRC) == 0 and k < 2 * MJ_COPY + 4:
    call("wt_poll", count=400_000_000)
    k += 1
base2 = cache()[2][0]
check("...then the copy is made again, of the new block", e.r32(MSRC) & 0xFFFFFFFF == base2 and base2 and
      bytes(uc.mem_read(D2, TABLE)) == bytes(uc.mem_read(base2, TABLE)), (hex(e.r32(MSRC) & 0xFFFFFFFF), hex(base2), k))

# ---- 3b. the copy is read for ITS table only: another table drawn whole in another block, msrc naming Warm's ----
GEN = LIVE + 4                                       # struct wt_live's gen: a change sends a note through wt_live
PAD1, ENTRIES1 = APP_PADS + 0x30, ENTRIES + 0x200    # pad (0,1)'s store and its rows


def pad1(wt):
    if wt is None:
        uc.mem_write(PAD1, b"\0" * 16)
        return
    vals = {P["MODE"]: 0, P["MULTISAM"]: 0, P["WT"]: wt, P["POS"]: 0, P["SWEEP"]: 0, P["DECAY"]: 23, P["DETUNE"]: 0}
    uc.mem_write(ENTRIES1, b"".join(struct.pack("<HHi", i, 0, v) for i, v in vals.items()))
    uc.mem_write(PAD1, struct.pack("<IIBBHH", 0, ENTRIES1, 3, 0, len(vals), 104))


def slot_of(t):
    tb, fr, bs = cache()
    return next((s for s in range(8) if tb[s] == t and fr[s] == 8 and bs[s]), -1)


def play_x(note, blocks, kw, each=None):
    """play(), with each(k) run before audio block k (a rows change, a gen bump), and the audio block count moving on
    a block at a time as the audio task's does (the CPU guard's charges are per block: wt_voice.c guard_now)"""
    call(0x08055450, PAD)                            # a fresh pad and voice pool each note (as section 2 set them up:
    call(0x0805BE88, POOL)                           # notes of 60 s never end here, and a full voice list would hand
    e.w32(PAD + 0x18, 0)                             # start() a stale voice)
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    uc.mem_write(AREA + 0xF0, bytes(32 * 0x40))     # the 32 note slots (WTA_SLOTS): a new note on a fresh voice
    settings(**kw)
    voice = start(note)
    assert e.r32(PAD + 0x6C) == 1 and voice, "the note did not start"
    out = []
    reads["d2"] = reads["heap"] = 0
    for k in range(blocks):
        e.w32(BLOCKS, e.r32(BLOCKS) + 1)
        if each:
            each(k)
        out.append(block(voice))
    call(0x08055740, PAD, ENG)
    return b"".join(out), dict(reads)


def bump(_k):
    uc.mem_write(GEN, bytes([(e.r8(GEN) + 1) & 15]))


def ab(note, blocks, kw, each=None):
    """the note played from the state as it is, then from that very state again (every mapped byte restored: a note's
    output also depends on the voice slot it gets) with msrc 0; the state as it was after the first"""
    s0 = [(lo, bytes(uc.mem_read(lo, hi - lo + 1))) for lo, hi, _ in uc.mem_regions()]
    a, ra = play_x(note, blocks, kw, each)
    s1 = [(lo, bytes(uc.mem_read(lo, hi - lo + 1))) for lo, hi, _ in uc.mem_regions()]
    for lo, data in s0:
        uc.mem_write(lo, data)
    e.w32(MSRC, 0)
    b, rb = play_x(note, blocks, kw, each)
    for lo, data in s1:
        uc.mem_write(lo, data)
    return a, ra, b, rb


pad1(3)                                              # pad (0,1): table 2, wanted with pad (0,0)'s Warm
d2_writes.clear()
k = 0
while slot_of(2) < 0 and k < 120:
    call("wt_poll", count=400_000_000)
    k += 1
s2 = slot_of(2)
call("wt_poll", count=400_000_000)                  # (the scratch back: an idle step, which copies nothing new)
B2 = cache()[2][s2] if s2 >= 0 else 0
check("table 2 drawn whole into a block of its own while Warm's copy is in use: msrc still names Warm's block, D2 "
      "never written", s2 > 0 and B2 and B2 != base2 and slot_of(1) == 0 and e.r32(MSRC) & 0xFFFFFFFF == base2
      and not d2_writes, (s2, hex(B2), slot_of(1), hex(e.r32(MSRC) & 0xFFFFFFFF), len(d2_writes), k))
own2 = [gui_own() for _ in range(3)]
check(f"cost: ...an idle GUI frame then (two Wavetable pads, Warm's copy in use, a table drawn since its look): "
      f"wt_gui_step's own instructions at most the base's {BASE_OWN[2]} ({own2})",
      max(own2) <= BASE_OWN[2] and e.r8(L_MJ) == 0 and not d2_writes, own2)
work2 = d2_work()
check(f"cost: ...and those idle frames do no D2 work at all (a table drawn since the copy's look, the copy held: no look "
      f"runs): none of d2, ms, mw read, D2 not written ({work2[0]} reads, {work2[1]} writes in 3 frames)",
      work2 == (0, 0), work2)
heap_at[0] = B2
kw2 = dict(WT=3, DECAY=23, POS=517)
paths = {}
for name, each in (("steady", None), ("wt_live (table_get)", bump)):
    fast, r1, ref, r0 = ab(69, 24, kw2, each)
    paths[name] = (fast == ref, r1["d2"], r1["heap"] > 0, np.max(np.abs(np.frombuffer(ref, np.float32))))
check("...a table 2 note with msrc naming Warm's block: the same, sample for sample, as with msrc 0, and not one read "
      "from D2 (its own block read), on the steady path and through wt_live's lookup (table_get)",
      all(a and d == 0 and h and m > 0.01 for a, d, h, m in paths.values()), paths)


def to_warm(k):                                      # mid-note, the pad's Wave to Warm: wt_live crossfades table 2 out
    if k == 6:
        settings(WT=2, DECAY=23, POS=517)
        bump(k)


heap_at[0] = B2
fast, r1, ref, r0 = ab(69, 16, kw2, to_warm)
check("...a crossfade from table 2 to Warm (both drawn whole): the same as with msrc 0; table 2's part from its block, "
      "Warm's from D2 (table_get for each)", fast == ref and r1["d2"] > 0 and r1["heap"] > 0 and r0["d2"] == 0,
      (fast == ref, r1, r0))

# ---- 3c. the victim path: the copied block given to another table by wt_cache_step (no take_out): msrc cleared at the
# GUI's next step, before that table can be whole; that table's notes never read the old copy
settings(WT=4)                                       # pad (0,0): table 3; Warm wanted by no pad, pad (0,1) keeps table 2
crit.clear()
d2_writes.clear()
k = 0
while cache()[0][0] == 1 and k < 8:
    call("wt_poll", count=400_000_000)
    k += 1
victim = cache()
call("wt_poll", count=400_000_000)
after = (e.r32(MSRC) & 0xFFFFFFFF, e.r8(L_MT), e.r8(L_MJ), cache()[1][0])
check("wt_cache_step gives Warm's block (slot 0) to table 3 (no block freed, none taken but the scratch); the GUI's "
      "next step clears msrc and "
      "drops the copy, while table 3 is not yet whole there",
      victim[0][0] == 3 and victim[2][0] == base2 and not [c for c in crit if c[0] != "take"] and after[0] == 0
      and after[1] == 0 and after[2] == 0xFF and after[3] < 8, (victim[0][0], hex(victim[2][0]), crit, after))
k = 0
while slot_of(3) < 0 and k < 120:
    call("wt_poll", count=400_000_000)
    k += 1
heap_at[0] = base2
kw3 = dict(WT=4, DECAY=23, POS=250)
got, r1, ref, r0 = ab(60, 24, kw3)
check("...table 3 drawn whole in that block: msrc still 0, D2 not written (no copy before 2 audio blocks), and its note "
      "reads its block, never the old copy: the same as the reference", slot_of(3) == 0 and e.r32(MSRC) == 0
      and not d2_writes and got == ref and r1["d2"] == 0 and r1["heap"] > 0
      and np.max(np.abs(np.frombuffer(ref, np.float32))) > 0.01, (slot_of(3), hex(e.r32(MSRC)), len(d2_writes), r1))

# back to one pad on Warm, its copy made (as section 3 left it) for section 4
pad1(None)
settings(WT=2)
k = 0
while slot_of(1) < 0 and k < 120:
    call("wt_poll", count=400_000_000)
    k += 1
e.w32(BLOCKS, e.r32(BLOCKS) + 10)
k = 0
while e.r32(MSRC) == 0 and k < 2 * MJ_COPY + 8:
    call("wt_poll", count=400_000_000)
    k += 1
check("...and Warm, drawn again, is copied again (msrc names its block)", slot_of(1) >= 0 and
      e.r32(MSRC) & 0xFFFFFFFF == cache()[2][slot_of(1)], (slot_of(1), hex(e.r32(MSRC) & 0xFFFFFFFF), k))

# ---- 3d. take_out (wt_rescue) while the copy is being made, the pads emptied (nothing wanted: the next GUI frame is
# idle): that frame drops the copy before any copy step (d2_drop before d2_step), so mt 0 and mj MJ_WAIT, no D2 write and
# no read from the emptied slot's null base. Every step due between frames (2..40: step 1 runs in the frame that starts
# the copy), each from the same state; everything put back after (section 4 starts from the state above)
snap3d, crit3d, blocks3d = snapshot(), len(crit), e.r32(BLOCKS)
call("wt_rescue", AREA)
e.w32(BLOCKS, blocks3d + 10)
draw_whole()
e.w32(BLOCKS, blocks3d + 12)                         # MJ_GAP passed: the next idle frame starts the copy
start3d = snapshot()
null_rd = []
bad3d, seen3d = [], []
for due in range(2, 2 * MJ_COPY + 1):
    put_back(start3d)
    k = 0
    while e.r8(L_MJ) != due and k < 2 * MJ_COPY + 4:
        call("wt_poll", count=400_000_000)
        k += 1
    if e.r8(L_MJ) != due or not e.r8(L_MT) or e.r32(MSRC):
        bad3d.append((due, "not reached", e.r8(L_MJ), e.r8(L_MT), hex(e.r32(MSRC) & 0xFFFFFFFF)))
        continue
    seen3d.append(due)
    uc.mem_write(APP_PADS, b"\0" * 16)              # no pad wants a table (pad (0,1) is empty since 3c)
    call("wt_rescue", AREA)                          # take_out: the copied slot emptied, msrc 0
    c0, w0 = len(crit), len(d2_writes)
    null_rd.clear()
    h = uc.hook_add(UC_HOOK_MEM_READ, lambda _u, _a, ad, _s, _v, _d: null_rd.append(ad), begin=0, end=TABLE - 1)
    try:
        call("wt_poll", count=400_000_000)
        ran = True
    except Exception as ex:                          # a read past the low map (a null base + an 8 KB step) faults
        ran = repr(ex)
    uc.hook_del(h)
    got = (ran, e.r8(L_MT), e.r8(L_MJ), hex(e.r32(MSRC) & 0xFFFFFFFF), len(d2_writes) - w0, len(null_rd),
           [c for c in crit[c0:] if c[0] == "take"], cache()[2])
    if not (ran is True and got[1] == 0 and got[2] == 0xFF and e.r32(MSRC) == 0 and got[4] == 0 and not null_rd
            and not got[6] and not any(cache()[2])):
        bad3d.append((due, got))
put_back(snap3d)
del crit[crit3d:]
d2_writes.clear()
check(f"take_out (wt_rescue) while the copy is being made ({len(seen3d)} states: each step 2..{2 * MJ_COPY} due), the pads "
      f"emptied: the next GUI frame (idle, nothing taken) drops the copy (mt 0, mj MJ_WAIT, msrc 0), writes nothing into "
      f"D2 and reads nothing from the emptied slot's null base", not bad3d and len(seen3d) == 2 * MJ_COPY - 1,
      bad3d[:3])

# ---- 4. a copy that reads back different is never used, and D2 is left alone for the rest of the boot
call("wt_rescue", AREA)
e.w32(BLOCKS, 2000)
draw_whole()
e.w32(BLOCKS, 2002)
k = 0
while e.r8(L_MJ) != MJ_COPY + 1 and k < MJ_COPY + 8:  # every copy step done, no check step yet
    call("wt_poll", count=400_000_000)
    k += 1
uc.mem_write(D2 + 0x1239, bytes([e.r8(D2 + 0x1239) ^ 0x10]))   # one byte of the copy wrong before its check
d2_writes.clear()
for _ in range(MJ_COPY + 4):
    call("wt_poll", count=400_000_000)
check("a copy that differs from its block at the check: never used (msrc 0, D2_BAD), and D2 never written again",
      e.r32(MSRC) == 0 and e.r8(L_D2) == 2 and not d2_writes and e.r8(L_MT) == 0, (hex(e.r32(MSRC)), e.r8(L_D2), len(d2_writes)))
heap_at[0] = cache()[2][0]
_, rds, _ = play(69, 4, WT=2, DECAY=23)
check("...the voice reads its table from the heap block then, nothing from D2", rds["d2"] == 0 and rds["heap"] > 0, rds)

# ---- 5. without bank 2: nothing of it in bank 1; stock never names RCC_AHB2ENR
syms = {}
for line in subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines():
    p = line.split()
    if len(p) == 3:
        syms[p[2]] = int(p[0], 16)
cave = b"".join(open(f, "rb").read() for f in ("out/cave.bin", "out/dead1.bin", "out/dead2.bin"))   # bank 1's mod code
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
patched = open(IMG, "rb").read()
words = lambda blob: {struct.unpack_from("<I", blob, o)[0] for o in range(0, len(blob) - 3, 2)}
cw = words(cave)
check("without bank 2 nothing of it runs: wt_gui_step, wt_voice_read and wt_rescue are bank 2's, and no bank-1 word "
      "names RCC_AHB2ENR", all(0x08100000 <= syms[s] < 0x081C0000 for s in ("wt_gui_step", "wt_voice_read", "wt_rescue"))
      and len(cave) > 50_000 and RCC_AHB2ENR not in cw,
      ({s: hex(syms[s]) for s in ("wt_gui_step", "wt_voice_read", "wt_rescue")}, len(cave)))
check("stock 3.1.9 never names RCC_AHB2ENR (0x580244DC) as a literal word", RCC_AHB2ENR not in words(stock))
# Stock's own write of it: SystemInit (FUN_08077858, the reset handler's bl at 0x080403c4, before any task) ORs
# 0xE0000000 (SRAM1/2/3EN) into RCC base 0x58024000 + 0x4DC at 0x08077862, so on the unit the SRAMs' clocks are on from
# reset and the copy's own enable is redundant (fwrig and this rig start after SystemInit: there it is 0 until the copy)
sysinit = {0x080403C4: "37f048fa", 0x08077858: "194ad2f8dc3443f06043c2f8dc34", 0x080778C0: "00400258"}
check("stock's SystemInit sets RCC_AHB2ENR SRAM1/2/3EN at reset (bytes pinned at 0x08077858 / 0x080403c4, unchanged "
      "in the patched image)", all(stock[a - BASE:a - BASE + len(h) // 2].hex() == h and
                                   patched[a - BASE:a - BASE + len(h) // 2].hex() == h for a, h in sysinit.items()),
      {hex(a): stock[a - BASE:a - BASE + len(h) // 2].hex() for a, h in sysinit.items()})
# The MPU attributes D2 has on the unit, as stock sets them (FUN_0804409c, every boot; no other MPU write in stock):
# r4 = 0, r5 = 1 (0x080440a2, 0x080440b0), AP = r8 = 3; region 9 = {Enable r5, Number 9, Base 0x30000000, Size 0x12
# (512 KB), TEX r4, S r4, C r5, B r5, XN r5} through HAL_MPU_ConfigRegion 0x08078cc0 (RASR = XN<<28 | AP<<24 | TEX<<19 |
# S<<18 | C<<17 | B<<16 | SRD<<8 | SIZE<<1 | EN): Normal, write-back no write-allocate, not shareable, execute-never - as
# SDRAM's region 8 just before it. HAL_MPU_Enable(4) 0x08078ca0: PRIVDEFENA. The patched image keeps those bytes.
mpu = {0x080440A2: "0024", 0x080440B0: "0125", 0x080440C2: "4ff00308",
       0x0804414A: "4ff04053019312238df808308df80f508df80e508df80d4009238df801308df80c50684634f0a7fd"}
check("D2 on the unit: stock's MPU region 9 is 0x30000000 512 KB, write-back no write-allocate, not shareable, XN (bytes "
      "pinned at 0x0804414a, unchanged in the patched image)",
      all(stock[a - BASE:a - BASE + len(h) // 2].hex() == h and patched[a - BASE:a - BASE + len(h) // 2].hex() == h
          for a, h in mpu.items()), {hex(a): stock[a - BASE:a - BASE + len(h) // 2].hex() for a, h in mpu.items()})
print(f"{fails} failed")
sys.exit(1 if fails else 0)
