"""Clip Stretch models (src/stretch/stretch.c + stretch_dsp.c), under Unicorn.

Real firmware runs for: the hooked clip reader (clip_read_b -> clip_read -> stretch_read -> str_clip -> str_render, bank
1 and bank 2 of this build), stock's settings lookup and buffer helpers, stretch_tick reading the pad's store.
Stubbed: the sample source (fetch / length / stereo), as test_clip.py does.
Reference: the same DSP built for the Mac (host/stretch_host.c render_segment), read in the same blocks.
NOT checked: stock's segment engine around it (spawn, slot fades, the hand-over between slices), the real pad
object's field values on a unit (offsets are from the disassembly: stretch_re.md), how it sounds, card streaming.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import ctypes
import math
import os
import struct
import subprocess

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R11, UC_ARM_REG_S0, UC_ARM_REG_SP

from emu import STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
PAD, SRC, SCR, OUT, SCRD, SCRR, OUTD, OUTR, ARR, VARS = (0x24060000, 0x24061000, 0x24062000, 0x24062100, 0x24064000, 0x24066000,
                                                         0x24068000, 0x2406A000, 0x24073000, 0x24062200)
APP_PADS = 0x24020088 + 0x1840
VOICE = PAD + 0x260 + 0x410
MASTER, AREA = 0xC0000000, 0xC0100000
PMEM, PCHECK = 0x38800F70, 0x38800F74
MB_CACHE = 0x2405FF54                               # master_alloc's own copy of PMEM's address, as at every boot (master.c)
SEG = PAD + 0x30
N = 256                                           # stock's engine block
LEN = 96000
SPS, SLOT = 6000.0, 5454.5454                     # a 1/16 slice of a 120 BPM loop played at 132 BPM (+10 %)
fails = 0
# a stereo test loop: a decaying "drum" every 6000 frames over two tones (deterministic)
left, right = [], []
for i in range(LEN):
    k = i % 6000
    hit = math.exp(-k / 600.0) * math.sin(2 * math.pi * 180 * k / 48000)
    left.append(0.4 * hit + 0.2 * math.sin(2 * math.pi * 330 * i / 48000))
    right.append(0.4 * hit + 0.2 * math.sin(2 * math.pi * 440 * i / 48000))


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def fstr(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


e = Emu(IMAGE, "out/cave.elf")
e.fetches = []


def fetch():
    dst, n, pos = e.arg(1), e.arg(2), e.arg(3)
    e.fetches.append((pos, n))
    e.uc.mem_write(dst, struct.pack(f"<{n}f", *[left[p] if 0 <= p < LEN else 0.0 for p in range(pos, pos + n)]))


def fetch2():
    l, r, n, pos = e.arg(1), e.arg(2), e.arg(3), e.r32(e.uc.reg_read(UC_ARM_REG_SP))
    e.fetches.append((pos, n))
    e.uc.mem_write(l, struct.pack(f"<{n}f", *[left[p] if 0 <= p < LEN else 0.0 for p in range(pos, pos + n)]))
    e.uc.mem_write(r, struct.pack(f"<{n}f", *[right[p] if 0 <= p < LEN else 0.0 for p in range(pos, pos + n)]))


e.stub(0x08063634, fetch)
e.stub(0x08063608, fetch2)
e.stub(0x080636F0, value=LEN)
e.stub(0x08063790, value=1)
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x200000)
e.w32(PAD + 0x24, SRC)
e.w32(PAD + 0x18, 1 << 8 | 2)                     # row 1, col 2 = pad 6
Q = 6
e.uc.mem_write(MASTER, b"\xa5" * 0x94910)         # whatever the SDRAM held (the stretch area is magic-checked)
e.uc.mem_write(AREA, b"\xa5" * 0x80000)
e.w32(PMEM, MASTER)
e.w32(PCHECK, MASTER ^ 0x5052534D)
e.w32(MB_CACHE, MASTER)
e.w32(MASTER + 0x94900, AREA)
e.meter_up()


def setting(model):
    store = APP_PADS + 1 * 0xF0 + 2 * 0x30
    e.uc.mem_write(ARR, struct.pack("<HHI", 0x14C, 0, model))
    e.w32(store + 4, ARR)
    e.uc.mem_write(store + 10, struct.pack("<H", 1))
    for _ in range(16):
        e.call("stretch_tick")


def pad(sync=1, divs=16, step=240, slicer=0, sps=SPS, slot=SLOT):
    e.uc.mem_write(PAD + 0x1F5, bytes([sync]))
    e.uc.mem_write(PAD + 0x1FC, struct.pack("<f", sps))
    e.uc.mem_write(PAD + 0x204, struct.pack("<f", slot))
    e.w32(PAD + 0x210, divs)
    e.w32(PAD + 0x220, step)
    e.uc.mem_write(PAD + 0x254, bytes([slicer]))


def segment(i, pos, slice_, end=0, active=1):
    s = SEG + i * 0x70
    e.uc.mem_write(s, bytes([active, 0]))
    e.uc.mem_write(s + 8, struct.pack("<qq", pos, end))
    e.w32(s + 0x34, slice_)


def read(pos, frac, rate, n=N):
    for buf, d, r in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
        e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, r, 0, 1))
    e.uc.mem_write(OUTD, bytes(4 * n))
    e.uc.mem_write(OUTR, bytes(4 * n))
    e.uc.mem_write(VARS, struct.pack("<ifI", -1, frac, 0))
    e.uc.reg_write(UC_ARM_REG_S0, fstr(rate))
    for k, v in enumerate((n, VARS, VARS + 4, SCR, OUT, VARS + 8)):
        e.w32(STACK + 4 * k, v)
    e.fetches.clear()
    e.uc.reg_write(UC_ARM_REG_R11, VOICE)
    e.call("clip_read_b", PAD, 0, pos, 0, count=50_000_000)
    ok = e.uc.reg_read(UC_ARM_REG_R0)
    used, nfrac, res = struct.unpack("<ifI", e.uc.mem_read(VARS, 12))
    dl, dr = (OUTD, OUTR) if res == OUT else (SCRD, SCRR)
    l = list(struct.unpack(f"<{n}f", e.uc.mem_read(dl, 4 * n)))
    r = list(struct.unpack(f"<{n}f", e.uc.mem_read(dr, 4 * n)))
    return ok, used, nfrac, l, r


cnt = [0]
counting = [False]
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: cnt.__setitem__(0, cnt[0] + 1) if counting[0] else None)


def play(slice_, rate, blocks, seg=0):
    """a segment from its slice start, position += used the way stock's caller does; returns l, r, instr per block"""
    pos, frac = int(slice_ * SPS + 0.5), 0.0
    segment(seg, pos, slice_)
    l, r, cost = [], [], []
    for _ in range(blocks):
        counting[0], cnt[0] = True, 0
        ok, used, frac, bl, br = read(pos, frac, rate)
        counting[0] = False
        cost.append(cnt[0])
        l += bl
        r += br
        pos += used
        e.uc.mem_write(SEG + seg * 0x70 + 8, struct.pack("<q", pos))
    return l, r, cost


# Mac reference
lib = os.path.join("host", "libstretch.dylib")
subprocess.run(["clang", "-O2", "-Isrc", "-DSTR_HOST", "-shared", "-fPIC", "-o", lib, "src/stretch/stretch_dsp.c", "host/stretch_host.c"], check=True)
L = ctypes.CDLL(os.path.abspath(lib))
F = ctypes.POINTER(ctypes.c_float)
L.render_segment.argtypes = [F, F, ctypes.c_int, ctypes.c_int32, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int, F, F, ctypes.c_int, ctypes.c_int]
LA, RA = (ctypes.c_float * LEN)(*left), (ctypes.c_float * LEN)(*right)


def mac(start, rate, model, n):
    ol, orr = (ctypes.c_float * n)(), (ctypes.c_float * n)()
    L.render_segment(LA, RA, LEN, start, SPS, rate, SPS / SLOT, model, ol, orr, n, N)
    return list(ol), list(orr)


pad()
BLOCKS = 22                                       # 5632 frames: the whole slot and a little run-on
for model, name in ((1, "Smooth"), (2, "Keyframe"), (3, "Cyclic")):
    setting(model)
    for rate in (1.0, 0.9187, 1.26):
        l, r, cost = play(3, rate, BLOCKS)
        ml, mr = mac(int(3 * SPS + 0.5), rate, model, BLOCKS * N)
        err = max(max(abs(a - b) for a, b in zip(l, ml)), max(abs(a - b) for a, b in zip(r, mr)))
        check(f"{name}, rate {rate}: the firmware's output matches the Mac build of the same DSP (max diff {err:.2e})", err < 2e-4, err)
        live = max(abs(v) for v in l) > 0.05
        check(f"{name}, rate {rate}: not silent", live)
        if rate == 1.0:
            cost = cost[1:] if model == 1 else cost       # the first read of the run also pays the one-off bank 2 pairing scan
            avg, peak = sum(cost) / len(cost) / N, max(cost) / N
            print(f"     cost {name}: {avg:.0f} instructions / frame on average, peak block {peak:.0f} / frame "
                  f"(~{avg / 100:.1f} % / {peak / 100:.1f} % of the CPU per playing stereo clip at ~100 instr = 1 %)")

# a long file, its position past frame 2^24 (5 min 49.5 s at 48 kHz): a block reads the few frames it needs, never on to the end
L.most_read.argtypes = [ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int, ctypes.c_int]
TWO24 = 1 << 24
near = L.most_read(0, 96000, 96000, 2, 400)
# (sixteen places of the blocks around it: the old endless read needs one to end between the last keyframe before it and it)
past = [L.most_read(at, 60_000_000, TWO24 + 20000, 2, 60) for at in (*range(TWO24 - 1128, TWO24 - 1000, 8), TWO24 + 30000)]
check(f"Keyframe past frame 2^24 of a 20 min file: the most a block reads is {max(past)} frames (from a file's start: {near})",
      max(past) <= 4 * near and near > 0, (past, near))

# --- what stays stock
setting(0)
ok, used, frac, l, _ = read(int(2 * SPS), 0.0, 1.0)
counting[0], cnt[0] = True, 0
read(int(2 * SPS), 0.0, 1.0)
counting[0] = False
stock_cost = cnt[0]
setting(1)
pad(); segment(0, int(2 * SPS), 2)
counting[0], cnt[0] = True, 0
ok2, used2, frac2, l2, _ = read(int(2 * SPS), 0.0, 1.0)
counting[0] = False
print(f"     (stock's own read of the same block: {stock_cost} instructions)")


def is_stock(label, **kw):
    """the pad / segment as given, model Smooth: the read must equal model Stock's"""
    setting(0)
    a = read(kw.get("pos", int(5 * SPS)), 0.0, 1.0)
    setting(1)
    b = read(kw.get("pos", int(5 * SPS)), 0.0, 1.0)
    check(label, a == b)


pad(sync=0); segment(0, int(5 * SPS), 5)
is_stock("Sync off: stock")
pad(divs=1); segment(0, int(5 * SPS), 5)
is_stock("one slice (no stretch): stock")
pad(step=0xF0000); segment(0, int(5 * SPS), 5)
is_stock("Sync = Slice (markers): stock")
pad(slicer=1); segment(0, int(5 * SPS), 5)
is_stock("a slicer pad: stock")
pad(); segment(0, int(15 * SPS), 15, end=LEN - 1)
is_stock("the last slice (has an end point: stock plays it at its own speed): stock", pos=int(15 * SPS))
pad(); segment(0, int(5 * SPS) + 1000, 5)
is_stock("joined mid-slice (model switched on while it played): stock until the next slice", pos=int(5 * SPS) + 1000)
pad(); segment(0, int(5 * SPS), 5, active=0)
is_stock("no live segment at that position: stock")

# --- the model changed while a slice plays. Owner-decided change (25 Dec 2026, "a Stretch model change applies from the
# next slice"): the slice plays on through the model it started with, to its end, and the next slice takes the new one.
# Up to the 2.6 base the rest of the slice went to stock's reader (a jump in the sound and the tempo).
def mid_switch(to):
    pad(); setting(1)
    segment(0, int(7 * SPS), 7)
    ok, used, frac, _, _ = read(int(7 * SPS), 0.0, 1.0)
    setting(to)
    segment(0, int(7 * SPS) + used, 7)
    return read(int(7 * SPS) + used, frac, 1.0)


a, b, c = mid_switch(1), mid_switch(2), mid_switch(0)           # c: the rest of it through stock's reader
check("Smooth -> Keyframe in the middle of a slice: the slice plays on through Smooth, not stock's reader",
      a == b and a[3] != c[3], (a == b, a[3] != c[3]))
setting(2)
l, r, _ = play(8, 1.0, 2)
ml, _ = mac(int(8 * SPS + 0.5), 1.0, 2, 2 * N)
check("...and the next slice plays through Keyframe", max(abs(x - y) for x, y in zip(l, ml)) < 2e-4)

# --- a new slice after a mid-slice join: the model takes over
pad(); setting(1)
l, r, _ = play(6, 1.0, 2)
ml, _ = mac(int(6 * SPS + 0.5), 1.0, 1, 2 * N)
check("the next slice after a mid-slice join plays through the model", max(abs(a - b) for a, b in zip(l, ml)) < 2e-4)


# --- a clip selection (clipsel.c leaves it in pad+0x238 / 0x23c): slice N starts at Start + N x sps, reads stay inside
pad(); setting(1)
e.w32(PAD + 0x238, 12000); e.w32(PAD + 0x23C, 60000)
segment(0, 12000 + int(2 * SPS), 2)
counting[0] = False
ok, used, frac, l, r = read(12000 + int(2 * SPS), 0.0, 1.0)
res = struct.unpack("<I", e.uc.mem_read(VARS + 8, 4))[0]
check("with a selection, slice 2 starts at Start + 2 x sps and plays through the model", res == OUT, hex(res))
check("... and never fetches before Start or past End", all(p >= 12000 - 1 and p + n <= 60000 + 1 for p, n in e.fetches) or not e.fetches, e.fetches[:4])
e.w32(PAD + 0x238, 0); e.w32(PAD + 0x23C, LEN)


# --- past the selection's End: silent, as stock past the file's end (filter.c clip_read)
setting(0); pad()
e.w32(PAD + 0x238, 12000); e.w32(PAD + 0x23C, 30000)
segment(0, 30000 - 100, 3)
ok, used, frac, l, r = read(30000 - 100, 0.0, 1.0)
check("stock reader at End - 100: the first 100 frames sound, the rest is silent",
      ok == 1 and max(abs(v) for v in l[:100]) > 0.01 and all(v == 0.0 for v in l[100:] + r[100:]), (ok, l[98:102]))
ok, used, frac, l, r = read(30000 - 100, 0.0, 1.5)
check("... at rate 1.5: silent from frame 67 (source 30000 reached at 66.7)", all(v == 0.0 for v in l[67:]) and abs(l[66]) > 0.0, l[64:69])
ok = read(30000 + 0x100, 0.0, 1.0)[0]
check("0xff past End: nothing at all (0), as stock past the file", ok == 0, ok)
e.w32(PAD + 0x238, 0); e.w32(PAD + 0x23C, LEN)

# --- slots: 32 live segments at most, the 33rd reads stock
setting(1)
pad()
seq = e.r32(AREA + 4)
OWN = AREA + 444                                  # offsetof(struct str_bank, own), arm-none-eabi
held = sum(1 for i in range(32) if e.r32(OWN + 24 * i) and (seq - e.r32(OWN + 4 + 24 * i)) & 0xFFFFFFFF < 256)
outs = []
for k in range(33):
    p = 0xC0178000 + k * 0x1000              # 33 distinct "pads" (spare SDRAM) sharing pad 6's settings: copy the pad
    e.uc.mem_write(p, bytes(e.uc.mem_read(PAD, 0xC00)))
    s = p + 0x30
    e.uc.mem_write(s, bytes([1, 0]))
    e.uc.mem_write(s + 8, struct.pack("<qq", int(4 * SPS), 0))
    e.w32(s + 0x34, 4)
    for buf, d, rr in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
        e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, rr, 0, 1))
    e.uc.mem_write(VARS, struct.pack("<ifI", -1, 0.0, 0))
    e.uc.reg_write(UC_ARM_REG_S0, fstr(1.0))
    for j, v in enumerate((N, VARS, VARS + 4, SCR, OUT, VARS + 8)):
        e.w32(STACK + 4 * j, v)
    e.uc.reg_write(UC_ARM_REG_R11, p + 0x260 + 0x410)
    e.call("clip_read_b", p, 0, int(4 * SPS), 0, count=50_000_000)
    outs.append(struct.unpack("<I", e.uc.mem_read(VARS + 8, 4))[0])
free = 32 - held
check(f"{free} free slots ({held} still held by recent segments): {free} new segments read through the model, then every "
      "slot is busy and the rest fall back to stock's reader",
      all(o == OUT for o in outs[:free]) and all(o != OUT for o in outs[free:]), [hex(o) for o in outs])

# --- marker slices: Slicer pads (Sync on) and Clip on Sync = Slice (stretch.c mk_spawn + str_clip's marker branch)
MK = AREA + 342248                                # offsetof(struct str_bank, mk), arm-none-eabi; 16 B per [pad][seg]
HOLD, TAIL = 0x28, 0x30


def mk(q, i):
    return struct.unpack("<iiiBB", e.uc.mem_read(MK + (q * 4 + i) * 16, 14))


SPAWNS = []


def fake_spawn():                                 # FUN_08065290: claims seg 1, sizes it the slow way (natural < slot)
    sp = e.uc.reg_read(UC_ARM_REG_SP)
    SPAWNS.append(tuple(e.r32(sp + 4 * k) for k in range(6)))
    s = SEG + 1 * 0x70
    e.w32(s + HOLD, 4800)
    e.w32(s + TAIL, 900)
    e.uc.reg_write(UC_ARM_REG_R0, 1)


e.stub(0x08065290, fake_spawn)


def spawn(pos, slot, span, slicer=1, thru=0):
    pad(slicer=slicer)
    e.uc.mem_write(PAD + 0x255, bytes([thru]))
    for k, v in enumerate((pos, slot, 0, 0, span, 0)):   # call() passes r0-r3 only: the rest on the stack, as stock
        e.w32(STACK + 4 * k, v)
    e.call("mk_spawn", PAD, 0, 0, 3)
    return e.uc.reg_read(UC_ARM_REG_R0)


setting(1)
OWN1 = OWN + 0                                    # a model slot that still holds seg 1 from its last slice
e.w32(OWN1, SEG + 1 * 0x70)
r = spawn(18000, 6000, 5200)
rec = mk(Q, 1)
check("mk_spawn: stock's spawn runs with the same arguments and its result comes back",
      r == 1 and SPAWNS[-1] == (18000, 6000, 0, 0, 5200, 0), (r, SPAWNS[-1:]))
check("... a Slicer slice (PlayThru off) is recorded as stock sized it: start 18000, span 5200, slot 6000, kind CUT",
      rec[:4] == (18000, 5200, 6000, 1), rec)
check("... stock's silent tail (900) is folded into the hold (4800 -> 5700): the model fills the slot, lifetime unchanged",
      e.r32(SEG + 0x70 + HOLD) == 5700 and e.r32(SEG + 0x70 + TAIL) == 0 and rec[4] == 1,
      (e.r32(SEG + 0x70 + HOLD), e.r32(SEG + 0x70 + TAIL), rec))
check("... the model slot that held the respawned segment is free again", e.r32(OWN1) == 0, hex(e.r32(OWN1)))
spawn(18000, 6000, 5200, thru=1)
check("PlayThru on: kind THRU", mk(Q, 1)[3] == 2, mk(Q, 1))
spawn(18000, 6000, 5200, slicer=0)
check("a Clip on Sync = Slice: kind CLIP", mk(Q, 1)[3] == 3, mk(Q, 1))
spawn(18000, 900, 800)
check("a slice shorter than the model's hop (900 frames): no record, no fold: stock plays it",
      mk(Q, 1)[3] == 0 and e.r32(SEG + 0x70 + HOLD) == 4800 and e.r32(SEG + 0x70 + TAIL) == 900,
      (mk(Q, 1), e.r32(SEG + 0x70 + TAIL)))
setting(0)
spawn(18000, 6000, 5200)
check("Stretch Stock: no record, no fold", mk(Q, 1)[3] == 0 and e.r32(SEG + 0x70 + TAIL) == 900, mk(Q, 1))


def readm(pos, frac, rate, segi, n=N):
    """read() with frac in the segment (seg + 0x1c), as stock passes it at BL @0x08066622"""
    fr = SEG + segi * 0x70 + 0x1C
    for buf, d, rr in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
        e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, rr, 0, 1))
    e.uc.mem_write(OUTD, bytes(4 * n))
    e.uc.mem_write(OUTR, bytes(4 * n))
    e.uc.mem_write(VARS, struct.pack("<iI", -1, 0))
    e.uc.mem_write(fr, struct.pack("<f", frac))
    e.uc.reg_write(UC_ARM_REG_S0, fstr(rate))
    for k, v in enumerate((n, VARS, fr, SCR, OUT, VARS + 4)):
        e.w32(STACK + 4 * k, v)
    e.fetches.clear()
    e.uc.reg_write(UC_ARM_REG_R11, VOICE)
    e.call("clip_read_b", PAD, 0, pos, 0, count=50_000_000)
    ok = e.uc.reg_read(UC_ARM_REG_R0)
    used, res = struct.unpack("<iI", e.uc.mem_read(VARS, 8))
    nfrac = struct.unpack("<f", e.uc.mem_read(fr, 4))[0]
    dl, dr = (OUTD, OUTR) if res == OUT else (SCRD, SCRR)
    return (ok, used, nfrac, list(struct.unpack(f"<{n}f", e.uc.mem_read(dl, 4 * n))),
            list(struct.unpack(f"<{n}f", e.uc.mem_read(dr, 4 * n))), res)


def playm(start, span, slot, rate, blocks, model, thru):
    setting(model)
    spawn(start, slot, span, thru=thru)
    segment(1, start, 3)
    pos, frac, l, r, fetched = start, 0.0, [], [], []
    for _ in range(blocks):
        ok, used, frac, bl, br, res = readm(pos, frac, rate, 1)
        fetched += e.fetches
        l += bl
        r += br
        pos += used
        e.uc.mem_write(SEG + 0x70 + 8, struct.pack("<q", pos))
    return l, r, fetched


def macm(start, span, slot, rate, model, n):
    ol, orr = (ctypes.c_float * n)(), (ctypes.c_float * n)()
    L.render_segment(LA, RA, LEN, start, span, rate, span / slot, model, ol, orr, n, N)
    return list(ol), list(orr)


for model, name in ((1, "Smooth"), (2, "Keyframe"), (3, "Cyclic")):
    l, r, _ = playm(18000, 5200, 6000, 1.0, 22, model, thru=1)
    ml, mr = macm(18000, 5200, 6000, 1.0, model, 22 * N)
    err = max(max(abs(a - b) for a, b in zip(l, ml)), max(abs(a - b) for a, b in zip(r, mr)))
    check(f"Slicer slice (PlayThru on), {name}: reads through the model = the Mac build on start 18000 / span 5200 / "
          f"slot 6000 (max diff {err:.2e}), not silent", err < 2e-4 and max(abs(v) for v in l) > 0.05, err)
    l, r, fetched = playm(18000, 5200, 6000, 1.0, 22, model, thru=0)
    inside = all(p >= 18000 - 1 and p + n <= 23200 + 1 for p, n in fetched)
    check(f"Slicer slice (PlayThru off), {name}: never fetches outside the slice [18000, 23200)", inside and bool(fetched),
          [f for f in fetched if not (f[0] >= 17999 and f[0] + f[1] <= 23201)][:3])

# a folded slice that falls back to stock (Stretch changed mid-slice) past its source end: silence, not slice 4
setting(1)
spawn(18000, 6000, 5200)
segment(1, 18000, 3)
pos, frac = 18000, 0.0
for _ in range(4):
    ok, used, frac, _, _, _ = readm(pos, frac, 1.0, 1)
    pos += used
    e.uc.mem_write(SEG + 0x70 + 8, struct.pack("<q", pos))
setting(2)                                         # Keyframe now: this slice goes to stock for the rest
e.uc.mem_write(SEG + 0x70 + 8, struct.pack("<q", 23300))
ok, used, frac, l, r, res = readm(23300, 0.0, 1.0, 1)
check("folded slice, Stretch changed mid-slice, read past the slice's source end (23300 > 23200): silence (not slice 4)",
      ok == 1 and max(abs(v) for v in l + r) == 0.0 and used == 256, (ok, used, max(abs(v) for v in l + r)))

# ---- Stretch set to Stock mid-slice (owner 25 Dec: the fix approved at +2 instructions a Stock read at most): a folded
# slice a model read stays silent past its source end, as the model switch above; every other Stock read is stock's own,
# sample for sample with its bookkeeping: the same read with the note's byte (stretch_dsp.c SEG_FOLD) clear, which every
# build reads stock's way
SEG1 = SEG + 0x70
FOLD = SEG1 + 0x3E                                # stretch_dsp.c SEG_FOLD, in the word every spawn clears (patches/filter.py)
END = 18000 + 5200                                # the slice's source end
b2n, b2on = [0], [False]
e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: b2n.__setitem__(0, b2n[0] + 1) if b2on[0] else None,
              begin=0x08100000, end=0x081BFFFF)   # bank 2's instructions only (str_read_b2 and what it calls there)


def newnote(model, slicer=1, reads=4, folded=True):
    """seg 1 spawned on the slice [18000, 23200) under model (Stock: 0), the spawn's flag word cleared as FUN_08065290's
    str.w does (fake_spawn leaves it), read `reads` blocks from its start, then Stretch set to Stock"""
    setting(model)
    spawn(18000, 6000, 5200, slicer=slicer)
    if not folded:
        e.uc.mem_write(MK + (Q * 4 + 1) * 16 + 13, b"\0")
    e.uc.mem_write(SEG1 + 0x3C, bytes(4))
    segment(1, 18000, 3)
    pos, frac = 18000, 0.0
    for _ in range(reads):
        _, used, frac, _, _, _ = readm(pos, frac, 1.0, 1)
        pos += used
        e.uc.mem_write(SEG1 + 8, struct.pack("<q", pos))
    setting(0)


def rd(pos, frac=0.0, rate=1.0, n=N, ref=False):
    """a read of seg 1 at pos (its out buffers filled with a pattern first); ref: the note's byte clear for this one read
    (stock's own read), then put back. (ok, used, frac, result, samples of the result buffer)"""
    keep = bytes(e.uc.mem_read(FOLD, 1))
    if ref:
        e.uc.mem_write(FOLD, b"\0")
    e.uc.mem_write(SEG1 + 8, struct.pack("<q", pos))
    fr = SEG1 + 0x1C
    for buf, d, rr in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
        e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, rr, 0, 1))
    for a in (SCRD, SCRR, OUTD, OUTR):
        e.uc.mem_write(a, b"\x5a" * (4 * n))
    e.uc.mem_write(VARS, struct.pack("<iI", -1, 0))
    e.uc.mem_write(fr, struct.pack("<f", frac))
    e.uc.reg_write(UC_ARM_REG_S0, fstr(rate))
    for k, v in enumerate((n, VARS, fr, SCR, OUT, VARS + 4)):
        e.w32(STACK + 4 * k, v)
    e.uc.reg_write(UC_ARM_REG_R11, VOICE)
    b2on[0], b2n[0] = True, 0
    e.call("clip_read_b", PAD, 0, pos, 0, count=50_000_000)
    b2on[0] = False
    ok = e.uc.reg_read(UC_ARM_REG_R0)
    used, res = struct.unpack("<iI", e.uc.mem_read(VARS, 8))
    nfrac = struct.unpack("<f", e.uc.mem_read(fr, 4))[0]
    dl, dr = (OUTD, OUTR) if res == OUT else (SCRD, SCRR)
    smp = bytes(e.uc.mem_read(dl, 4 * n)) + bytes(e.uc.mem_read(dr, 4 * n))
    e.uc.mem_write(FOLD, keep)
    return ok, used, nfrac, res, smp


def peak(smp):
    return max(abs(v) for v in struct.unpack(f"<{len(smp) // 4}f", smp))


for model, name in ((1, "Smooth"), (2, "Keyframe"), (3, "Cyclic")):
    newnote(model)
    a, r = rd(END + 100), rd(END + 100, ref=True)
    check(f"Stretch {name} -> Stock mid-slice, folded slice: a read past its source end ({END + 100} > {END}) is silent "
          f"(stock's own read there: slice 4, peak {peak(r[4]):.3f}), used / frac as stock's",
          a[0] == 1 and a[4] == bytes(8 * N) and a[1:3] == r[1:3] and peak(r[4]) > 0.1, (a[:3], r[:3], peak(a[4])))
newnote(1)
check("... the note's byte is set by the model's reads", e.uc.mem_read(FOLD, 1) == b"\1")
edge = [(p, rd(p) == rd(p, ref=True)) for p in (18000, 18000 + 2048, END - 256, END - 1)]
check("... before the source end (18000, 20048, 22944, 23199): stock's own read, sample for sample",
      all(ok for _, ok in edge), edge)
a = rd(END)
check("... at the source end exactly (23200): silent", a[4] == bytes(8 * N) and a[1] == N, a[:3])
s0 = e.r32(AREA + 4)                              # struct str_bank's seq: the model slots' clock
rd(END - 1024)
rd(END + 100)
check("... a Stock read of the folded note leaves the model slots' clock (b->seq) as it was", e.r32(AREA + 4) == s0,
      (s0, e.r32(AREA + 4)))

# random positions, fractions, rates and lengths over each model's note: silent from the source end on, stock's own read
# sample for sample before it. The silent read's bookkeeping is str_quiet's, as every other quiet fallback's: used as
# stock's, frac = p - (int)p with p = frac + n x rate in one float32 rounding (vfma); stock's own frac can differ in its
# last bits (it steps per frame), which only the silent rest of the note carries
import random
from fractions import Fraction
rnd = random.Random(20261225)


def f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


bad, nq = [], 0
for model in (1, 2, 3):
    newnote(model)
    for _ in range(40):
        p = rnd.randrange(18000, 30000)
        f = struct.unpack("<f", struct.pack("<f", rnd.random()))[0]
        rt = struct.unpack("<f", struct.pack("<f", rnd.uniform(0.25, 2.0)))[0]
        n = rnd.choice((1, 2, 7, 64, 128, 256))
        a, r = rd(p, f, rt, n), rd(p, f, rt, n, ref=True)
        if p >= END:
            nq += 1
            q = f32(Fraction(n) * Fraction(rt) + Fraction(f))
            good = a[0] == 1 and a[4] == bytes(8 * n) and a[1] == r[1] == int(q) and a[2] == f32(q - int(q))
        else:
            good = a == r
        if not good:
            bad.append((model, p, f, rt, n, a[:3], r[:3]))
check(f"random reads after the switch (120: {nq} past the end): silent past it, stock's own read before it", not bad, bad[:3])

# the reads it must leave alone: stock's own, sample for sample (the same read with the byte clear)
newnote(0)
a, r = rd(END + 100), rd(END + 100, ref=True)
check("a note spawned on Stock: its byte 0, a read past the source end is stock's own (slice 4)",
      e.uc.mem_read(FOLD, 1) == b"\0" and a == r and peak(a[4]) > 0.1, (a[:3], r[:3]))
newnote(1, folded=False)
a, r = rd(END + 100), rd(END + 100, ref=True)
check("a model's note whose record is not folded: its byte 0, stock's own read past the end",
      e.uc.mem_read(FOLD, 1) == b"\0" and a == r and peak(a[4]) > 0.1, (a[:3], r[:3]))
newnote(1)
spawn(18000, 6000, 5200)                          # the next spawn on seg 1, Stock: its flag word cleared, as stock's spawn
e.uc.mem_write(SEG1 + 0x3C, bytes(4))
segment(1, 18000, 3)
a, r = rd(END + 100), rd(END + 100, ref=True)
check("the segment spawned again on Stock: its byte 0 again, stock's own read past the end",
      e.uc.mem_read(FOLD, 1) == b"\0" and a == r and peak(a[4]) > 0.1, (a[:3], r[:3]))
e.uc.mem_write(FOLD, b"\1")                      # a byte set with no record (a spawn Stock made): nothing to keep
a = rd(END + 100)
check("the byte set with no record behind it: stock's own read", a == r, (a[:3], r[:3]))
newnote(1)
e.uc.mem_write(SEG1 + 0x10, struct.pack("<q", 30000))
a, r = rd(END + 100), rd(END + 100, ref=True)
check("a folded note with a segment end set (stock fades it): stock's own read, as str_clip's fallback", a == r, (a[:3], r[:3]))
newnote(1, slicer=0)
a, r = rd(END + 100), rd(END + 100, ref=True)
check("a Clip on Sync = Slice (kind CLIP), Smooth -> Stock: silent past the source end, stock's own read before it",
      a[4] == bytes(8 * N) and a[1:3] == r[1:3] and peak(r[4]) > 0.1 and rd(END - 1) == rd(END - 1, ref=True),
      (a[:3], r[:3]))
setting(0)
pad(); segment(0, int(2 * SPS), 2)
e.uc.mem_write(VARS + 4 + 0x22, b"\1")           # a frac outside the pad's segments with that byte set (no unit caller)
a = read(int(2 * SPS), 0.0, 1.0)
e.uc.mem_write(VARS + 4 + 0x22, b"\0")
check("a Stock read with frac outside the pad's segments and that byte set: stock's own read",
      a == read(int(2 * SPS), 0.0, 1.0))

# cost (bank 2's instructions a Stock read; stock's reader not counted). 110 a Slicer read, 103 a Clip read since 2.10
# (120 and 113 in 2.5, when every look at the master block read the backup RAM)
newnote(0)
rd(END - 1024)
c_slicer = b2n[0]
pad(); segment(0, int(2 * SPS), 2)
b2on[0], b2n[0] = True, 0
read(int(2 * SPS), 0.0, 1.0)
b2on[0] = False
c_clip = b2n[0]
print(f"     bank 2 instructions a Stock read: Slicer {c_slicer}, Clip {c_clip}")
check(f"cost: a Stock read, at most 2 more bank 2 instructions than the base (owner 25 Dec): Slicer {c_slicer} (<= 112), "
      f"Clip {c_clip} (<= 105)", c_slicer <= 112 and c_clip <= 105, (c_slicer, c_clip))

# WITHOUT BANK 2: no record, nothing folded, the byte never read: stock's own read everywhere
saved = bytes(e.uc.mem_read(0x08100000, 0x40000))
e.uc.mem_write(0x08100000, b"\xff" * 0x40000)    # BBEXTRA.BIN never written
e.meter_up()
newnote(1)
rec = mk(Q, 1)
a, r = rd(END + 100), rd(END + 100, ref=True)
check("without bank 2: Smooth records nothing (kind 0), the hold unfolded (4800 / 900), the byte 0, stock's own read "
      "past the end (slice 4)", rec[3] == 0 and e.r32(SEG1 + HOLD) == 4800 and e.r32(SEG1 + TAIL) == 900 and
      e.uc.mem_read(FOLD, 1) == b"\0" and a == r and peak(a[4]) > 0.1, (rec, a[:3], r[:3]))
e.uc.mem_write(MK + (Q * 4 + 1) * 16, struct.pack("<iiiBB", 18000, 5200, 6000, 1, 1))
e.uc.mem_write(FOLD, b"\1")
a = rd(END + 100)
check("without bank 2: a folded record and the byte set (planted): stock's own read", a == r, (a[:3], r[:3]))
e.uc.mem_write(0x08100000, saved)
e.meter_up()

img = open(IMAGE, "rb").read()
check("Slicer POS page: 'Stretch:' (0x14c) in the last slot of both table copies",
      all(struct.unpack_from("<H", img, a - 0x08040000)[0] == 0x14C for a in (0x080EF836, 0x080EF12E)))

print(f"\n{fails} failure(s)" if fails else "\nall passed")
sys.exit(1 if fails else 0)
