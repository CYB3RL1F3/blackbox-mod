"""The High Cut of the reverb and of the delay (fx2_room.c rv_core_b2 / hicut / hicut_ret, fx2.c, fxout.c
fxout_defaults / fxout_list, src/fx/fx34.c fx34_mix_b2, src/fx/hicut.h).

Real firmware runs for: the reverb slot from fx2_core_thunk on (fx2_core, hicut_thunk.S -> rename_thunk.S's dispatcher, bank 2's
rv_core_b2, the High Cut, fxout_run), the settings lookup FUN_08093e9c, the store add FUN_08093ef6, the list fill
FUN_080a50fc / add / clear, munchi_list and fxout_list, b2_live / b2_present; in the save / load part (the rig of
test_savexml.py, trimmed): the settings registry FUN_0808c158 with our registrations, the data block's constructors and
cell defaults, the preset loader FUN_08096ad8 and savexml.
Stubbed: the plate core FUN_08074f50 (it writes a known wet), Room where its parameters are checked; the card (memory).
Checked: Off (also for a store without the setting, and with bank 2 not live) leaves the wet bit for bit as the core
made it and touches no state; -3 dB at each entry's own frequency, -13 dB an octave above 2 kHz; Room and Plate both
filtered, Room given the same parameters as before; no click when the cut-off moves or the filter goes on / off; the
state kept across a change; bounded under random switching; a NaN state or a foreign tag recovered; the reverb's
input (dry) never written; the store / page layout (in ONE place: the 4th knob of RVB OUT and DLY OUT, off the Plate
page and every delay page); THE DELAY'S (its return through fxout.c fxret_mix -> rename_thunk.S's dispatcher ->
fx34_mix_b2, stock's mix stubbed to see the bus it gets): Off (also without the setting, a silent bus, no master block,
bank 2 not live, the reverb's return or a pad's mix) bit for bit and no state written; -3 dB at each entry's frequency at
48 kHz, stereo and mono; its state apart from the reverb's; without bank 2 the store, the pages and the saved file are as
before; save -> fresh boot -> load keeps the value, a preset
without it loads Off, and a unit without bank 2 skips the attribute the way stock does an unknown one.
NOT checked: how it sounds, the stock resampler after it (the response is measured at the core's 29.8 kHz), the knob
screen's drawing of the 8th slot (FUN_080a87b6 shows 8: from the disassembly).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import os
import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

os.environ.setdefault("BANK2_NEW", "1")                # the High Cut is in the bank 2 this build links
from emu import ARGS, BASE, RET, STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
P_HICUT, OFF = 0x14B, 15
FREQS = [500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12000]
FS = 29800.0
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def new_emu(erased=False):
    e = Emu(IMAGE, "out/cave.elf")
    if erased:
        e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)  # BLACKBOX.bin alone: bank 2 never written
    e.uc.mem_map(0x38800000, 0x1000)
    e.uc.mem_map(0x58024000, 0x1000)
    e.uc.mem_map(0x24100000, 0x40000)
    return e


# ---------------------------------------------------------------- the audio path
e = new_emu()
STATE, POOL, OBJ, APPFX, ARR = 0x24040000, 0x24100000, 0x24041000, 0x24020088 + 0x2FC0, 0x24042000
IN, OL, OR_ = 0x24043000, 0x24044000, 0x24045000
HC_L, HC_R, HC_TAG = 0x38800A98, 0x38800AF4, 0x38800AFC
N = 159                                                 # a 256-frame block at 29.8 kHz
wet = {"l": [0.0] * N, "r": [0.0] * N}
cores = []


def plate():
    cores.append("plate")
    n = e.r32(e.uc.reg_read(UC_ARM_REG_SP))
    e.uc.mem_write(e.arg(2), struct.pack(f"<{n}f", *wet["l"][:n]))
    e.uc.mem_write(e.arg(3), struct.pack(f"<{n}f", *wet["r"][:n]))


e.stub(0x08074F50, plate)


def select(hicut=None, alg=0, level=0, cut=0):
    items = [(0x37, 600), (0x198, alg), (0x1D7, 650), (0x1D8, 300), (0x1D9, 500), (0x1DA, 800), (0x149, level),
             (0x14A, cut), (0x148, 0)] + ([(P_HICUT, hicut)] if hicut is not None else [])
    e.uc.mem_write(ARR, b"".join(struct.pack("<HHi", k, 0, v) for k, v in items))
    e.w32(APPFX + 0x18 + 4, ARR)
    e.uc.mem_write(APPFX + 0x18 + 10, struct.pack("<H", len(items)))
    e.w32(OBJ + 0x18, 3 << 16 | 1 << 8)


def block(l, r=None):
    wet["l"], wet["r"] = list(l), list(r if r is not None else l)
    e.uc.mem_write(IN, struct.pack(f"<{N}f", *[0.25] * N))
    cores.clear()
    e.uc.reg_write(UC_ARM_REG_R4, OBJ)
    e.w32(STACK, N)
    e.call("fx2_core_thunk", STATE, IN, OL, OR_, count=20_000_000)
    return (list(struct.unpack(f"<{N}f", e.uc.mem_read(OL, 4 * N))), list(struct.unpack(f"<{N}f", e.uc.mem_read(OR_, 4 * N))))


def f32(xs):
    return list(struct.unpack(f"<{len(xs)}f", struct.pack(f"<{len(xs)}f", *xs)))


def sine(f, b, amp=0.5, ph=0.0):
    return f32([amp * math.sin(2 * math.pi * f * (b * N + i) / FS + ph) for i in range(N)])


def bkp():
    return bytes(e.uc.mem_read(HC_L, 8)) + bytes(e.uc.mem_read(HC_R, 12))


def gain_db(f, entry, blocks=40):
    select(entry)
    out = []
    for b in range(blocks):
        out += block(sine(f, b))[0]
    tail = out[len(out) // 2:]
    rms = math.sqrt(sum(v * v for v in tail) / len(tail))
    return 20 * math.log10(rms / (0.5 / math.sqrt(2)))


e.meter_up()
for i in range(400):                                    # the pairing scan: until bank 2 is live
    e.call("b2_live", count=50_000_000)
    if e.uc.reg_read(UC_ARM_REG_R0):
        break
check("bank 2 is live in this rig", e.uc.reg_read(UC_ARM_REG_R0) == 1)
if "rv_core_b2" not in e.sym:
    check("this build has the High Cut (rv_core_b2)", False)
    sys.exit(1)
rv = e.sym["rv_core"]
pair = [k for k in range(2, 6) if e.r32(rv + 4 * k) == 0x08074F51 and e.r32(rv + 4 * k + 4) == e.sym["rv_core_b2"] | 1]
check("the reverb's core call goes through rename_thunk.S's dispatcher (hicut_thunk.S): pair {plate core, rv_core_b2}",
      pair and e.r16(rv) & 0xFBFF == 0xF20F and "rn_hook" in e.sym, [hex(e.r32(rv + 4 * k)) for k in range(6)])
check("rv_core_b2 and the High Cut are in bank 2", 0x08100000 <= e.sym["rv_core_b2"] < 0x081C0000, hex(e.sym["rv_core_b2"]))

# --- Off: the wet bit for bit, and the High Cut's state never touched
rnd = random.Random(3)
e.uc.mem_write(HC_L, bytes(range(1, 9)))
e.uc.mem_write(HC_R, bytes(range(11, 23)))
before = bkp()
ok = True
for hc in (OFF, None):                                  # Off, and a store without the setting (lookup -> 0 = 500 Hz!)
    select(hc)
    for b in range(6):
        x, y = f32([rnd.uniform(-1, 1) for _ in range(N)]), f32([rnd.uniform(-1, 1) for _ in range(N)])
        l, r = block(x, y)
        ok &= (l == x and r == y and cores == ["plate"])
check("Hi Cut Off (and a store without it): the core's wet comes out bit for bit (Level 0 dB, Low Cut Off)", ok)
check("... and the High Cut's backup SRAM is not written", bkp() == before, (before.hex(), bkp().hex()))
in_before = bytes(e.uc.mem_read(IN, 4 * N))

# --- the response at the core's rate
for k, f in enumerate(FREQS):
    g = gain_db(f, k)
    if abs(g + 3.01) > 0.5:
        check(f"entry {k} ({f} Hz): -3 dB at its frequency", False, round(g, 2))
        break
else:
    check("every entry, 500 Hz .. 12 kHz: -3 dB (+-0.5) at its own frequency", True)
g2, g4, gp = gain_db(2000, 6), gain_db(4000, 6), gain_db(150, 6)
check("Hi Cut 2 kHz: -3 dB (+-0.5) at 2 kHz", abs(g2 + 3) <= 0.5, round(g2, 2))
check("... -13 dB (+-1) at 4 kHz", abs(g4 + 13) <= 1, round(g4, 2))
check("... 150 Hz passes (within 0.1 dB)", abs(gp) < 0.1, round(gp, 3))
check("the reverb's input (the dry side) is never written", bytes(e.uc.mem_read(IN, 4 * N)) == in_before)

# --- Room: its parameters as fx2_core gave them before, and its wet filtered too
rp_seen = []


def room_stub():
    cores.append("room")
    rp_seen.append(struct.unpack("<4f", bytes(e.uc.mem_read(e.r32(e.uc.reg_read(UC_ARM_REG_SP) + 4), 16))))
    n = e.r32(e.uc.reg_read(UC_ARM_REG_SP))
    e.uc.mem_write(e.arg(2), struct.pack(f"<{n}f", *wet["l"][:n]))
    e.uc.mem_write(e.arg(3), struct.pack(f"<{n}f", *wet["r"][:n]))


e.stub(e.sym["room"], room_stub)
select(OFF, alg=1)
block(sine(300, 0))                                     # the block that fades the filter out (it was on above)
block(sine(300, 0))                                     # 2.6: the Type switch's two clearing blocks (fx2_room.c)
block(sine(300, 0))
x = sine(300, 1)
l, r = block(x)
fr = lambda a: struct.unpack("<f", struct.pack("<f", a))[0]
xs = (fr(650 * fr(0.001)) - 0.5) * 2                    # fx2.h exp2_fast, as fx2_core computed it before
ip = math.floor(xs)
size = (1 + (xs - ip) * (0.6565 + (xs - ip) * 0.3435)) * 2 ** ip
check("Room: called through bank 2 with Size / Mod / Early / Width as before (exp2_fast((v x .001 - .5) x 2), x.02, x.0005, x.001)",
      cores == ["room"] and rp_seen and abs(rp_seen[-1][0] - size) < 1e-6
      and rp_seen[-1][1:] == (fr(300 * fr(0.02)), fr(500 * fr(0.0005)), fr(800 * fr(0.001))), (cores, rp_seen[-1:]))
check("... Room's wet bit for bit at Off (once the fade-out block is done)", l == x and r == x and cores == ["room"])
select(6, alg=1)
out = []
for b in range(40):
    out += block(sine(4000, b))[0]
tail = out[len(out) // 2:]
g = 20 * math.log10(math.sqrt(sum(v * v for v in tail) / len(tail)) / (0.5 / math.sqrt(2)))
check("Room's wet is filtered too (2 kHz: -13 dB at 4 kHz)", abs(g + 13) <= 1, round(g, 2))
select(6)                                               # 2.6: back to the Plate (its three switch blocks) while Room is
for b in range(3):                                      # still the stub: this harness gives the reverb no lines
    block(sine(150, b))
del e.stubs[e.sym["room"]]

# --- no click: the cut-off moves, the filter goes on and off, on a 150 Hz tone
seq = [OFF, OFF, 6, 6, 7, 3, 14, 0, 0, OFF, OFF, 6, OFF, 0, 14, OFF, 9, 9]
out = []
for b, hc in enumerate(seq):
    select(hc)
    out += block(sine(150, b))[0]
jump = max(abs(out[i] - out[i - 1]) for i in range(1, len(out)))
slope = 0.5 * 2 * math.pi * 150 / FS
check("no click: a change of cut-off or Off <-> on never steps the output beyond the tone's own slope (x1.3)",
      jump <= 1.3 * slope, (round(jump, 4), round(slope, 4)))
ph = math.pi / 2 - 2 * math.pi * 150 * 101 * N / FS     # the change block starts at the tone's peak
select(6)
prev = block(sine(150, 100, ph=ph))[0]
s1 = struct.unpack("<2f", bytes(e.uc.mem_read(HC_L, 8)))
select(7)
l = block(sine(150, 101, ph=ph))[0]
check("... a new cut-off keeps the filter's state (not cleared: the first sample follows on, at the tone's peak)",
      s1 != (0.0, 0.0) and abs(l[0] - prev[-1]) <= 2 * slope, (s1, prev[-1], l[0]))
check("... the tag holds the entry the state is at", e.r32(HC_TAG) == 0x48430000 | 7, hex(e.r32(HC_TAG)))

# --- bounded under random switching of full-scale noise; a NaN state or a foreign tag recovered
rnd = random.Random(11)
worst, finite = 0.0, True
for b in range(300):
    select(rnd.choice(list(range(16))))
    l, r = block(f32([rnd.uniform(-1, 1) for _ in range(N)]), f32([rnd.uniform(-1, 1) for _ in range(N)]))
    finite &= all(v == v for v in l + r)
    worst = max(worst, max(abs(v) for v in l + r))
check("300 blocks of full-scale noise, a random entry each block: finite and bounded (< 2)", finite and worst < 2, worst)
e.uc.mem_write(HC_L, struct.pack("<2f", float("nan"), float("inf")))
e.w32(HC_TAG, 0x48430000 | 6)
select(6)
l, r = block(sine(1000, 0))
check("a NaN / inf left in the state (the tag ours): recovered at once", all(v == v and abs(v) < 1 for v in l + r))
e.w32(HC_TAG, 0xDEADBEEF)
e.uc.mem_write(HC_R, struct.pack("<2f", float("nan"), 1e30))
l, r = block(sine(1000, 1))
check("a foreign tag (a cold start): taken as Off, the filter starts from rest", all(v == v and abs(v) < 1 for v in l + r)
      and e.r32(HC_TAG) == 0x48430006)

e.uc.mem_write(HC_L, struct.pack("<2f", 0.9, -0.7))      # what the filter held when it went Off, long ago
e.uc.mem_write(HC_R, struct.pack("<2f", -0.8, 0.6))
e.w32(HC_TAG, 0x48430000 | 15)
select(6)
l, r = block([0.0] * N)
check("Off -> on starts from rest, not from the state left at the last Off: silence in, exact silence out",
      all(v == 0 for v in l + r), (max(map(abs, l)), max(map(abs, r))))

# --- CPU: instructions a block, Off vs on
count = [0]
h = e.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, u: count.__setitem__(0, count[0] + 1))


def instr(hc):
    select(hc)
    block(sine(150, 0))
    count[0] = 0
    block(sine(150, 1))
    return count[0]


i_off, i_on, i_chg = instr(OFF), instr(6), None
select(6)
block(sine(150, 0))
select(9)
count[0] = 0
block(sine(150, 1))
i_chg = count[0]
e.uc.hook_del(h)
per_s = 48000 / 256
print(f"     CPU: {i_off} instructions a block at Off, {i_on} on (+{i_on - i_off}), {i_chg} on a change block; "
      f"+{(i_on - i_off) * per_s / 399e6 * 100:.3f} % of 399 MHz at one instruction a cycle")
check("CPU: on costs < 0.5 % of the core (instructions a 256-frame block x 187.5 / 399 M)", (i_on - i_off) * per_s / 399e6 < 0.005)

# --- bank 2 not live: the stock plate, unfiltered, whatever the setting
e.uc.mem_write(0x2405FFD0, bytes(4))                   # the meter not up: b2_live() says "not yet"
select(6)
x = f32([rnd.uniform(-1, 1) for _ in range(N)])
l, r = block(x)
check("bank 2 not live: stock's plate core straight, the setting ignored (bit for bit)", l == x and r == x and cores == ["plate"])
e.meter_up()

# ---------------------------------------------------------------- the delay's High Cut (its return, 48 kHz)
M, DARR, BUS, BL_, BR_ = 0xC0000000, 0x24049800, 0x24049C00, 0x2404A000, 0x2404A800
HCD = M + 0x56800 + 0x2D0E0                             # hicut.h HICUT_DLY_OFFSET: 4 floats + the tag
N48 = 256
e.uc.mem_map(M, 0x100000)
e.w32(0x38800F70, M)                                    # master.c's block, as bank 2 finds it (padshape.c master_block_b2)
e.w32(0x38800F74, M ^ 0x5052534D)
e.w32(0x580244E0, 1 << 28)
e.w32(M + 0x56800 + 0x3E104, 0)                         # no J3 block: fx34_mix_b2 does nothing else
mixed = []
e.stub(0x0804DA6C, lambda: mixed.append(dbus(e.arg(1))))   # stock's "bus += bus": the return as it is mixed in


def dsel(hicut=None, dest=0):
    items = [(0x149, 0), (0x14A, 0), (0x148, dest)] + ([(P_HICUT, hicut)] if hicut is not None else [])
    e.uc.mem_write(DARR, b"".join(struct.pack("<HHi", k, 0, v) for k, v in items))
    e.w32(APPFX + 4, DARR)                              # row 0: the delay
    e.uc.mem_write(APPFX + 10, struct.pack("<H", len(items)))


def dbus(b):
    n = e.r32(b + 4) or e.r32(b)
    return (list(struct.unpack(f"<{n}f", e.uc.mem_read(e.r32(b + 8), 4 * n))),
            list(struct.unpack(f"<{n}f", e.uc.mem_read(e.r32(b + 12), 4 * n))))


def dret(l, r=None, which=0, silent=0, stereo=1):
    """the delay's (which 0) / reverb's (1) return through fxout.c fxret_mix: the bus stock's mix got, and the bus after"""
    e.uc.mem_write(BL_, struct.pack(f"<{N48}f", *l))
    e.uc.mem_write(BR_, struct.pack(f"<{N48}f", *(r if r is not None else l)))
    e.uc.mem_write(BUS, struct.pack("<IIIIBBH", N48, N48, BL_, BR_, silent, stereo, 0))
    mixed.clear()
    e.call("fxret_mix", 0x24049F00, BUS, 0, which, count=20_000_000)
    return mixed[0] if mixed else None


def hcd():
    return bytes(e.uc.mem_read(HCD, 20))


def dsine(f, b, amp=0.5):
    return f32([amp * math.sin(2 * math.pi * f * (b * N48 + i) / 48000.0) for i in range(N48)])


def dgain(f, entry, blocks=30):
    dsel(entry)
    out = []
    for b in range(blocks):
        out += dret(dsine(f, b))[0]
    tail = out[len(out) // 2:]
    return 20 * math.log10(math.sqrt(sum(v * v for v in tail) / len(tail)) / (0.5 / math.sqrt(2)))


e.uc.mem_write(HCD, bytes(range(40, 60)))
hc0, rv0 = hcd(), bkp()
x, y = f32([rnd.uniform(-1, 1) for _ in range(N48)]), f32([rnd.uniform(-1, 1) for _ in range(N48)])
ok = True
for sel in (None, OFF):
    dsel(sel)
    ok &= dret(x, y) == (x, y)
check("delay Hi Cut Off (and a delay store without it): its return reaches stock's mix bit for bit, the state not written",
      ok and hcd() == hc0 and bkp() == rv0, hcd().hex())
dsel(6)
got = dret(x, y, silent=1)
check("... a silent bus (Hi Cut 2 kHz): untouched, nothing written", got == (x, y) and hcd() == hc0)
for name, how in (("the reverb's return (tag 2: its High Cut is at the core)", dict(which=1)),):
    got = dret(x, y, **how)
    check(f"... {name}: untouched by the delay's", got == (x, y) and hcd() == hc0)
e.w32(0x38800F74, 0)
got = dret(x, y)
check("... no master block (its check word wrong): untouched, nothing written", got == (x, y) and hcd() == hc0)
e.w32(0x38800F74, M ^ 0x5052534D)
e.uc.mem_write(0x2405FFD0, bytes(4))
got = dret(x, y)
check("... bank 2 not live: stock's mix straight, unfiltered", got == (x, y) and hcd() == hc0)
e.meter_up()
worst = max(abs(dgain(f, k) + 3) for k, f in enumerate([500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000,
                                                         6300, 8000, 10000, 12000]))
check(f"delay Hi Cut on, every entry 500 Hz .. 12 kHz: -3 dB (+-0.5) at its own frequency at 48 kHz (worst {worst:.2f} dB off)",
      worst <= 0.5)
g4, gp = dgain(4000, 6), dgain(150, 6)
check(f"... 2 kHz: -13 dB (+-1) at 4 kHz ({g4:.2f}), 150 Hz passes within 0.1 dB ({gp:.3f})", abs(g4 + 13) <= 1 and abs(gp) < 0.1)
dsel(6)
e.uc.mem_write(HCD, struct.pack("<4fI", 0, 0, 0, 0, 0x48430006))   # the state at rest, the filter on at 2 kHz
lr = dret(dsine(4000, 0), [0.0] * N48)
check("... both channels filtered, each its own (R silent in: silent out)", any(v != 0 for v in lr[0]) and lr[1] == [0.0] * N48)
e.uc.mem_write(HCD, struct.pack("<4fI", 0, 0, 0, 0, 0x48430006))
for b in range(3):
    m = dret(dsine(4000, b), stereo=0)
st = struct.unpack("<4fI", hcd())
check("... a mono bus: L filtered, the R state not run; the tag holds the entry", m[0] != dsine(4000, 2)
      and st[2:4] == (0.0, 0.0) and st[4] == 0x48430006, st)
check("... the reverb's High Cut state never written by the delay's", bkp() == rv0)

# ---------------------------------------------------------------- store and pages
STORE, SARR, LIST, VT = 0x24046000, 0x24046100, 0x24047000, 0x24048000


def reverb_store(em):
    em.w32(STORE + 4, SARR)
    em.uc.mem_write(STORE + 10, struct.pack("<HH", 0, 96))
    code = 0x24049000
    em.uc.mem_write(code, bytes([0x4B, 0x20, 0x70, 0x47]))   # movs r0, #0x4b ; bx lr: a reverb cell
    em.w32(VT, code | 1)
    em.w32(STORE, VT)
    em.call("fx2_defaults", STORE, 0x37, 600, count=20_000_000)
    em.call(0x08093EF6, STORE, 0x3B, 40)                  # stock's Predelay, between the two hooks
    em.call("fx2_defaults_last", STORE, 0x3A, 500, count=20_000_000)
    return [struct.unpack("<HHi", bytes(em.uc.mem_read(SARR + 8 * i, 8)))[::2] for i in range(em.r16(STORE + 10))]


def page(em, alg, out_page=False, cell=0x4B):
    code = 0x24049000 + (cell & 0xF0) * 0x10 + 0x100     # a fresh address per cell type: Unicorn caches code
    em.uc.mem_write(code, bytes([cell, 0x20, 0x70, 0x47]))
    em.w32(VT, code | 1)
    em.uc.mem_write(SARR + 4, struct.pack("<i", alg))
    em.uc.mem_write(0x38800A64, bytes([(1 if cell == 0x26 else 2) if out_page else 0, 0]))   # fxout's page: bit 0 delay, bit 1 reverb
    em.w32(0x24002E6C, 0x24050000)
    em.w32(LIST, 0)
    em.call("munchi_list", LIST, STORE, count=20_000_000)
    return [em.r16(LIST + 4 + 12 * i) for i in range(em.r32(LIST))]


del e.stubs[0x08074F50]
st = reverb_store(e)
check("reverb store (bank 2 present): stock's and FX OUT's, then Hi Cut Off last",
      st[-4:] == [(0x149, 4000), (0x14A, 0), (0x148, 0), (P_HICUT, OFF)] and len(st) == 12, st)
e.uc.mem_write(0x38800A60, struct.pack("<I", 0x46584F31) + bytes(52))   # fxout's state, no OUT page up
p = page(e, 0)
check("Plate page: 7 knobs, Hi Cut not on it any more (it is on RVB OUT only, like Low Cut's one place for every Type)",
      p == [0x198, 0x37, 0x3B, 0x3A, 0x149, 0x14A, 0x148], [hex(i) for i in p])
p = page(e, 1)
check("Room page: its first 8 as before (Hi Cut beyond what the screen shows)", p[:8] == [0x198, 0x37, 0x3B, 0x3A, 0x1D7, 0x1D8, 0x1D9, 0x1DA], [hex(i) for i in p])
for alg in (0, 1):
    p = page(e, alg, out_page=True)
    check(f"RVB OUT page ({'Room' if alg else 'Plate'}): Level, Low Cut, Output, Hi Cut (4th, bottom right) with its value",
          p == [0x149, 0x14A, 0x148, P_HICUT] and e.r32(LIST + 4 + 36 + 8) == OFF, [hex(i) for i in p])
p = page(e, 0, out_page=True, cell=0x26)
check("DLY OUT page: Level, Low Cut, Output, Hi Cut (4th, bottom right), as RVB OUT", p == [0x149, 0x14A, 0x148, P_HICUT],
      [hex(i) for i in p])
p = page(e, 0, cell=0x26)
check("the delay's own page (its store holding Hi Cut): no Hi Cut there (munchi_list takes it off every page but OUT)",
      P_HICUT not in p and 0x149 in p, [hex(i) for i in p])
e.uc.mem_write(0x2405FFD0, bytes(4))
p = page(e, 1, out_page=True)
check("RVB OUT page with bank 2 not live: no Hi Cut", p == [0x149, 0x14A, 0x148], [hex(i) for i in p])
p = page(e, 0, out_page=True, cell=0x26)
check("DLY OUT page with bank 2 not live: no Hi Cut", p == [0x149, 0x14A, 0x148], [hex(i) for i in p])

ex = new_emu(erased=True)
st = reverb_store(ex)
check("WITHOUT bank 2: the reverb store as with it (Hi Cut Off last, so a project keeps its value)",
      len(st) == 12 and st[-1] == (P_HICUT, OFF), st)
ex.uc.mem_write(0x38800A60, struct.pack("<I", 0x46584F31) + bytes(52))
p = page(ex, 0)
check("... the Plate page as before (7 knobs: Hi Cut is not shown)", p == [0x198, 0x37, 0x3B, 0x3A, 0x149, 0x14A, 0x148], [hex(i) for i in p])
p = page(ex, 0, out_page=True)
check("... the RVB OUT page as before", p == [0x149, 0x14A, 0x148], [hex(i) for i in p])
p = page(ex, 0, out_page=True, cell=0x26)
check("... the DLY OUT page as before", p == [0x149, 0x14A, 0x148], [hex(i) for i in p])
del ex

# ---------------------------------------------------------------- save, power off, load (test_savexml.py's rig)
TOP, LOW, HEAD = 0x24000088, 0x2400008C, 0x24002E7C
DATA, FIL, PATH, BUF, FILPTR = 0x24038000, 0x24053000, 0x24053100, 0x24054000, 0x24020084
REVERB = DATA + 0x1780 + 0x18                           # the FX cells, row 1 (test_savexml.py CELLS)


class Rig:
    def __init__(self, erased=False):
        em = self.e = Emu(IMAGE, "out/cave.elf")
        if erased:
            em.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
        em.uc.mem_map(0xC0000000, 0x4000000)
        em.uc.mem_map(0x2001D000, 0x3000)                # DTCM's top: an EQ record's reset clears eqx.h's block
        em.uc.mem_map(0x38800000, 0x1000)
        em.uc.mem_map(0x58024000, 0x1000)
        img = open(IMAGE, "rb").read()
        em.uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])
        em.w32(FILPTR, FIL)
        em.uc.mem_write(PATH, b"preset.xml\0")
        self.xml, self.pos, self.out = b"", 0, []

        def f_open():
            self.pos = 0
            em.w32(em.arg(0) + 0x10, len(self.xml))
            em.ret(0)

        def f_read():
            n = min(em.arg(2), len(self.xml) - self.pos)
            em.uc.mem_write(em.arg(1), self.xml[self.pos:self.pos + n])
            self.pos += n
            em.w32(em.arg(3), n)
            em.ret(0)

        def f_write():
            self.out.append(bytes(em.uc.mem_read(em.arg(1), em.arg(2))))
            em.w32(em.arg(3), em.arg(2))
            em.ret(0)
        em.stubs[0x08086534], em.stubs[0x08086866], em.stubs[0x08086A06] = f_open, f_read, f_write
        em.stubs[0x08086D76] = lambda: em.ret(0)
        em.w32(TOP, 0xC4000000)
        em.w32(LOW, 0xC0000000)
        em.w32(HEAD, 0)
        self.call(0x08094C64)
        self.call(0x0808E4E8)
        em.uc.mem_write(0x24030000, bytes(0x100))
        self.call(0x0808C158, 0x24030000)               # the registry, with our registrations
        em.uc.mem_write(DATA, bytes(0x7400))
        self.call(0x08090298, DATA)
        self.call(0x0808FD30, DATA)
        em.w32(LOW, 0xC4000000 - 0x3000000)
        em.w32(TOP, 0xC4000000)
        em.w32(HEAD, 0)

    def call(self, fn, *args):
        em = self.e
        for i, v in enumerate(args):
            em.uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
        em.uc.reg_write(UC_ARM_REG_SP, STACK)
        em.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        em.uc.emu_start(fn | 1, RET, count=3_000_000_000)
        assert em.uc.reg_read(UC_ARM_REG_PC) == RET, hex(em.uc.reg_read(UC_ARM_REG_PC))
        return em.uc.reg_read(UC_ARM_REG_R0)

    def entries(self, cell=REVERB):
        en, n = self.e.r32(cell + 4) & 0xFFFFFFFF, self.e.r16(cell + 0xA)
        return [struct.unpack("<HHi", bytes(self.e.uc.mem_read(en + 8 * i, 8)))[::2] for i in range(n)]

    def save(self):
        self.out = []
        self.call(self.e.sym["savexml"], PATH, BUF, 0x1000, DATA)
        return b"".join(self.out)

    def load(self, xml):
        self.xml = xml
        return self.call(0x08096AD8, PATH, BUF, 0x1000, DATA)


r1 = Rig()
name = r1.e.cstr(r1.call(0x0808E33C, P_HICUT))
check("registered (bank 2 present): xml name fxouthicut", name == "fxouthicut", name)
ent = r1.entries()
check("the booted project's reverb cell: Type first, Hi Cut Off last", ent[0][0] == 0x198 and ent[-1] == (P_HICUT, OFF), ent)
r1.call(0x08093ECC, REVERB, P_HICUT, 6)               # stock's set: as a knob turn stores it
xml = r1.save()
check("savexml writes it on the reverb cell: fxouthicut=\"6\"", b'fxouthicut="6"' in xml)
r2 = Rig()                                              # power off, on
r2.load(xml)
check("save -> fresh boot -> load: Hi Cut 2 kHz again", (P_HICUT, 6) in r2.entries(), r2.entries())
r2.load(xml.replace(b' fxouthicut="6"', b""))
check("a preset from before (no attribute) loads Off", (P_HICUT, OFF) in r2.entries(), r2.entries())
r3 = Rig(erased=True)
name = r3.e.cstr(r3.call(0x0808E33C, P_HICUT))
check("WITHOUT bank 2: still registered under fxouthicut (chopmode.c's \"---\" rows)", name == "fxouthicut", name)
check("... the booted reverb cell has Hi Cut Off, as with bank 2", r3.entries() == ent, (r3.entries(), ent))
r2.load(xml)
r3.load(xml)
check("... a project with Hi Cut 2 kHz loads it: the store as with bank 2", (P_HICUT, 6) in r3.entries()
      and r3.entries() == r2.entries(), (r3.entries(), r2.entries()))
check("... and saves it back: the same file as bank 2 live writes", r3.save() == r2.save())
r3.load(xml.replace(b' fxouthicut="6"', b' unknownattr="6"'))
check("an attribute no build knows (as stock 3.1.9 meets fxouthicut) is skipped: the load completes, the store keeps its "
      "defaults", (P_HICUT, OFF) in r3.entries(), r3.entries())

print(f"{fails} failed")
sys.exit(1 if fails else 0)
