"""A pad's Filter and Res modulation: Amount 100 % moves the knob the whole 100 % (asked 26 Dec 2026: "just ensure the
amount 100% is really 100%"). Whole firmware under Unicorn (fwrig.Sim), bank 2 live, the real audio output compared
sample for sample, flush-to-zero + default-NaN on (as stock's reset sets them on the unit, 0x080403e4).

The rule (stock FUN_0806fb30, which bank 2's filter calls: filter_dsp.c fw_param): what is heard is
clamp(knob + sum(Amount x source), lo, hi) on the knob's own bar: Filter -100 % .. +100 % (-1 .. +1), Res 0 .. 100 %
(0 .. 1); an Amount is its int16 / 1000 (seqsrc.c setup_a / setup_b for SEQ, stock for the others).

Checked on a Sample, a Multisample, a Clip, a Slicer, a Wavetable and an Oscillator pad, one source in slot 0:
  SEQ (seq 1, glide 0, at step 127: stepmod_value stubbed, seqsrc.c real); LFO 1 (stock's, Square, depth 100 %, held:
  its oscillator's phase put at 0x40000000 (trough) / 0xC0000000 (peak) with increment 0 before every evaluation,
  from the voice's first); LFO 2 (lfo.c, Square, 32 bars, Free, its phase put at 0x40000000 (+1) / 0xC0000000 (-1),
  where it stays for thousands of blocks); SEQ and LFO 2 at (+1) and (-1), LFO 1 at (-1) (its peak: below):
    knob 0      + Amount +100 % x (+1)  ==  knob +100 %                (x (-1): knob -100 %)
    knob 0      + Amount -100 % x (+1)  ==  knob -100 %                (x (-1): knob +100 %)
    knob -100 % + Amount +100 % x (+1)  ==  knob 0                     (x (-1): knob -100 %, clamped)
    knob -100 % + Amount  50 % x (+1)   ==  knob -50 %                 (x (-1): knob -100 %, clamped)
    knob +50 %  + Amount +100 % x (+1)  ==  knob +100 %, clamped       (x (-1): knob -50 %)
    Res 0       + Amount +100 % x (+1)  ==  Res 100 % (Filter -50 %)   (x (-1): Res 0, clamped)
    Res 50 %    + Amount +100 % x (+1)  ==  Res 100 %, clamped         (x (-1): Res 0, clamped)
  each: the 8 output slots of the NB blocks from the note on, byte for byte, equal to the same pad played with the knob
  alone (set through stock's set handler FUN_0809fa50, as a knob turn does), AND the value the engine summed for the
  voice's Filter / Res in every block (FUN_0806fb30's result, stored at + 0x30) exactly the expected +1.0 / -1.0 / 0.0
  / -0.5 / 1.0 / 0.0, so a bound moved or a source short of its end fails even where both sides would move together.
  Slots are given the way the engine gets them from the app (message 0x3a: target, slot, source, Amount; the setup a
  project load runs); six more pads carry their slot in the project file (the load path, every kind and source once)
  and must sound as the knob alone does on the pad of their kind.
Setting: Clip / Slicer pads render only once the transport position is past 0 (FUN_08067fa4 @0x080687e4); this rig's
boot plays from a negative position and stops itself near -760, so that stop is held off until the position is past
0, then made (stock's FUN_08069a94); every pad then plays at once from a stopped transport (Clip: clipsel.c's audition).
LFO 1 AT ITS PEAK (choice A, 26 Dec 2026: stock's LFO 1 stays as it is). Stock's LFO 1 tops out at +0.9999945, not
+1.0, in stock 3.1.9 itself: Square / Saw / Tri are -1 + phase x k (VFMA), k = 0x307fffd2 / 0x2fffffd2 at 0x08070794 /
0x0807078c, 2^31 x k = 1.99999451 (Square @0x080706b0: the peak 0x3f7fffa4 = 4194281 / 4194304); Sine's table at
0x080e55fc peaks at 0.99999988. So knob 0 + 100 % x LFO 1 = +0.9999945 (a high-pass at 20479 Hz, not 20480: 0.0005 %)
and knob -100 % + 100 % = -0.0000055 (a low-pass at 20.48 kHz, not Off). The trough is exactly -1.0 (checked above
with every other source). The 7 cases at the peak check, on every pad and in every block from the note on:
  (1) the engine's sum (FUN_0806fb30's result, at + 0x30) is, bit for bit, clamp(knob + Amount x v) done with stock's
      own float32 operations: +0, then one VFMA (one rounding) per slot in the slot order (0x0806fb36..0x0806fba2),
      then lo / hi by its two VSELGT (0x0806fbb6 / 0x0806fbc2); the knob and the Amount are the test's own, v is the
      value in LFO 1's source object (the voice's LFO + 0x3c, its slot's source + 4) read in that very evaluation;
      the slots must be exactly the knob's (Amount 1.0) and LFO 1's, the bounds the knob bar's;
  (2) v is stock's Square peak 0x3f7fffa4 (pinned here, = VFMA(-1, 2^31, k)): any change of LFO 1's maths fails;
  (3) the audio (8 slots of NB blocks, byte for byte) and the filter's state at every filt_block call (bank 2's struct
      fstate: the smoothed coefficients g, r, drive, the integrators, the mode) equal those of the same pad played with
      the knob alone at that value: the knob turned where thousandths give it (+50 % + 100 % and Res 50 % + 100 %:
      100 %, clamped), else the knob's own value (the float in its source object, which a knob turn sets to its
      thousandths) put at it before the note, its sum checked at that value in every block.
NOT checked here: other targets, ENV / CC / LFO 3, glides (test_seqsrc.py), the stock filter without bank 2
(test_filter.py; SEQ, Wavetable and Oscillator pads need bank 2), how it sounds on the unit.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import copy
import os
import re
import struct
import time
from fractions import Fraction

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_S0

import fwrig

T0 = time.time()
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        FAILS.append(name)


f32 = lambda u: struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]   # noqa: E731
P_CUT, P_RES = 0xC8, 0x11                 # dualfilcutoff / res: the settings' ids and the slot targets (seqsrc.c)
SRC_LFO1, SRC_LFO2, SRC_SEQ1 = 4, 5, 0x4001                  # stepmod.h STEPMOD_SRC_CODE(1, glide 0)
SET_PARAM, RING_PUSH, TAG_REF = 0x0809FA50, 0x08051738, 0x080EAF38
OSC_EVAL, LFO_EVAL_RET = 0x080705E8, 0x0806F116              # stock LFO oscillator; its call in the voice LFO FUN_0806f108
SUM_STORE = 0x0806FBC6                                       # FUN_0806fb30: vstr s0, [r0, #0x30] (the clamped sum)
TRANSPORT_STOP = 0x08069A94
CLK = 0x24037038                                             # the engine clock: + 0x30 position (ticks), + 0x38 playing
NB = int(os.environ.get("NB", "6"))                          # blocks compared from the note on
FR = 48000 * 2
K_SQ, PEAK_SQ = 0x307FFFD2, 0x3F7FFFA4     # stock LFO 1, Square @0x080706b0: VFMA(-1, phase & 0x80000000, k @0x08070794)
ONE, ZERO = 0x3F800000, 0x00000000         # FUN_0806fb30: a knob's slot has Amount 1.0; the sum starts at +0 (@0x0806fbd4)
FILES = {"s.wav": fwrig.wav16(FR, seed=3), "m1.wav": fwrig.wav16(FR, seed=11), "m2.wav": fwrig.wav16(FR, seed=12),
         "m3.wav": fwrig.wav16(FR, seed=13), "m4.wav": fwrig.wav16(FR, seed=14)}

s = fwrig.Sim(fwrig.IMAGE, True, FILES)
assert s.ok, s.b.crashes
e, uc = s.e, s.uc
_ab = s.audio_block


def audio_block(count=400_000_000):
    uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)   # FZ + DN, as stock's reset sets
    return _ab(count)


s.audio_block = audio_block
check("bank 2 live", s.call(e.sym["b2_live"] & ~1)[1] == 1)
ran, one, booted = s.save_project()
assert ran and one
s.settle(5)

# ------------------------------------------------------------------------------------------------ the project
KIND_AT = {(0, 0): "Sample", (0, 1): "Multi", (0, 2): "Clip", (0, 3): "Slicer", (1, 0): "Wavetable", (1, 1): "Oscillator"}
AT_KIND = {k: rc for rc, k in KIND_AT.items()}
# the load path: (row, col): kind, knob, res, (dest, src, amount), hold, the knob alone it must sound like
LOADED = {(1, 2): ("Sample", 0, 500, ("dualfilcutoff", "seq1g0", 1000), None, (1000, 500)),
          (1, 3): ("Clip", -1000, 500, ("dualfilcutoff", "lfo2", 500), ("lfo2", 1), (-500, 500)),
          (2, 0): ("Wavetable", -500, 0, ("res", "seq1g0", 1000), None, (-500, 1000)),
          (2, 1): ("Oscillator", 0, 500, ("dualfilcutoff", "lfo1", -1000), ("lfo1", -1), (1000, 500)),
          (2, 2): ("Slicer", -1000, 500, ("dualfilcutoff", "seq1g0", 1000), None, (0, 500)),
          (2, 3): ("Multi", 0, 500, ("dualfilcutoff", "lfo2", -1000), ("lfo2", -1), (1000, 500))}
x = booted.decode()
SL = "<slices>" + "".join(f'<slice pos="{k * FR // 16}"/>' for k in range(16)) + "</slices>"
zones = []
for (r, c), kind in list(KIND_AT.items()) + [(rc, v[0]) for rc, v in LOADED.items()]:
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
    prm, ind = m.group(2), m.group(1)
    knob, res, mod = (LOADED[(r, c)][1:4] if (r, c) in LOADED else (0, 500, None))
    sets = [("dualfilcutoff", knob), ("res", res), ("lfo2wave", 6), ("lfo2rate", 0), ("lfo2trig", 0), ("lfo2offset", 0)]
    if kind in ("Clip", "Slicer"):
        sets += [("cellmode", 1 if kind == "Clip" else 2), ("deftemplate", 0), ("quantsize", 0)]
    for k, v in sets:
        prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        assert n == 1, k
    lfo1 = 'lfowave="6" lforate="0" lfoamount="1000" '        # LFO 1: Square, depth 100 % (held below)
    ms = f'{ind}<modsource dest="{mod[0]}" src="{mod[1]}" slot="0" amount="{mod[2]}"/>\n' if mod else ""
    if kind in ("Wavetable", "Oscillator"):
        extra = 'wtwave="1" wtdecay="24" ' if kind == "Wavetable" else 'oscshape="1" wtdecay="24" '
        new = (f'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n'
               f'{ind}<params {extra}{lfo1}{prm}/>\n{ms}{m.group(3)}<slices/>')
    else:
        extra = 'multisammode="1" ' if kind == "Multi" else 'slicersync="0" ' if kind in ("Clip", "Slicer") else ""
        if kind == "Multi":
            zones += [(r, c, 48 + 24 * j, j + 1) for j in range(2)]          # both Multi pads: the same two zones
        new = (f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\s.wav" type="sample">\n'
               f'{ind}<params {extra}{lfo1}{prm}/>\n{ms}{m.group(3)}{SL if kind == "Slicer" else "<slices/>"}')
    x = x.replace(m.group(0), new)
z = "".join(f'        <cell row="{i}" filename="\\\\Kit\\\\m{f}.wav" type="asset">\n'
            f'            <params asssrcrow="{r}" asssrccol="{c}" rootnote="{root}"/>\n        </cell>\n'
            for i, (r, c, root, f) in enumerate(zones))
assert '        <cell type="song">' in x and 'globtempo="120"' in x
x = x.replace('        <cell type="song">', z + '        <cell type="song">', 1).replace('globtempo="120"', 'globtempo="250"')
assert s.request_load(x.encode())[0]

SMV = e.sym["stepmod_value"] & ~1                            # seq 1 at step 127 (step number 1), no other sequence
e.stubs[SMV] = lambda: e.ret((1 << 8 | 127) if uc.reg_read(UC_ARM_REG_R0) == 1 else 0xFFFFFFFF)
# Clip / Slicer pads render only once the transport position is past 0 (FUN_08067fa4 @0x080687e4). Here the boot's own
# play starts from a negative position and its stop (FUN_08069a94: playing = 0) comes at about -760: that stop is held
# off until the position is past 0 (as test_livebench.py's PLAYING branch does), then made (stock's own call), so
# every pad plays at once from a stopped transport (a Clip's audition: clipsel.c sel_block). Tempo 250 (its maximum)
# gets there in half the blocks.
e.stub(TRANSPORT_STOP)
pos = lambda: struct.unpack("<q", bytes(uc.mem_read(CLK + 0x30, 8)))[0]   # noqa: E731
k = 0
while (pos() < 64 or k < 120) and k < 2000:
    assert s.step(gui=k % 4 == 0), s.b.crashes
    k += 1
del e.stubs[TRANSPORT_STOP]
assert s.call(TRANSPORT_STOP, CLK, on="audio")[0]
for _ in range(4):
    assert s.step(gui=True), s.b.crashes
check(f"loaded; transport stopped past 0 after {k} steps (position {pos()}, playing {e.r8(CLK + 0x38)})",
      pos() >= 64 and e.r8(CLK + 0x38) == 0)
STORE = lambda rc: fwrig.APP + 0x1840 + rc[0] * 0xF0 + rc[1] * 0x30   # noqa: E731
got = {rc: (s.setting(STORE(rc), P_CUT), s.setting(STORE(rc), P_RES)) for rc in LOADED}
check("the project's Filter / Res are in the pads' stores at ids 0xc8 / 0x11 (the ids set below)",
      all(got[rc] == (v[1] & 0xFFFFFFFF, v[2]) for rc, v in LOADED.items()), got)

# LFO 2 (lfo.c): every pad's in use and its settings read (one pad a tick), so a phase put there holds from the next tick
MB = s.call(e.sym["master_block"] & ~1, on="audio")[1]
LS = MB + 0x56800
assert e.r32(LS) & 0xFFFFFFFF == 0x4C464F73, hex(e.r32(LS))
uc.mem_write(LS + 8, struct.pack("<I", (e.r32(LS + 8) & 0xFFFFFFFF) | 0x55555555))
for _ in range(20):
    assert s.step(gui=False), s.b.crashes
lfo2 = lambda p: LS + 0x18 + p * 2 * 0x1C                     # noqa: E731   struct lfo l[p][0]
check("LFO 2 of every pad: Square, 32 bars, Free, Offset 0 as the project says",
      all(bytes(uc.mem_read(lfo2(p) + 0x14, 3)) == b"\x06\x00\x00" and e.r32(lfo2(p) + 0x18) == 0 for p in range(12)),
      [bytes(uc.mem_read(lfo2(p) + 0x14, 4)).hex() for p in range(12)])


def snap():
    return dict(ctx=uc.context_save(), mem=[(b, bytes(uc.mem_read(b, en - b + 1))) for (b, en, p) in uc.mem_regions()],
                tasks={k: dict(v) for k, v in s.tasks.items()},
                card=copy.deepcopy((s.card.fil, s.card.opens, s.card.written)),
                misc=(s.blocks, s.steps, s.b.ticks, getattr(s.b, "basepri", 0)))


def restore(sn):
    for b, d in sn["mem"]:
        uc.mem_write(b, d)
    uc.context_restore(sn["ctx"])
    s.tasks = {k: dict(v) for k, v in sn["tasks"].items()}
    s.card.fil, s.card.opens, s.card.written = copy.deepcopy(sn["card"])
    s.blocks, s.steps, s.b.ticks, bp = sn["misc"]
    if hasattr(s.b, "basepri"):
        s.b.basepri = bp
    uc.ctl_flush_tb()


S0 = snap()
print(f"     set up in {time.time() - T0:.0f} s", flush=True)

# ------------------------------------------------------------------------------------------------ hooks
# LFO 1 held: FUN_080705e8 (the oscillator, r0 = osc: wave byte, table, phase + 8, increment + 0xc) called from the
# voice's LFO FUN_0806f108 (value = oscillator x depth, at lfo + 0x3c: the source a slot reads) gets its phase put at
# HOLD and its increment at 0 before it runs: every evaluation from the voice's first is the wave at that phase.
# Square (stock's case 2: -1 + (phase & 0x80000000) x k): 0x40000000 = the trough, 0xC0000000 = the peak.
HOLD = {"ph": None, "n": 0, "wave": set(), "lfo": set()}
LFO1_PH = {1: 0xC0000000, -1: 0x40000000}
LFO2_PH = {1: 0x40000000, -1: 0xC0000000}                    # lfo.c W_SQUARE: x < 0.5 -> +1, else -1


def h_osc(u, a, sz, d):
    if HOLD["ph"] is None or (u.reg_read(UC_ARM_REG_LR) & ~1) != LFO_EVAL_RET:
        return
    o = u.reg_read(UC_ARM_REG_R0)
    u.mem_write(o + 8, struct.pack("<II", HOLD["ph"], 0))
    HOLD["n"] += 1
    HOLD["wave"].add(bytes(u.mem_read(o, 1))[0])
    HOLD["lfo"].add((o - 8) & 0xFFFFFFFF)                      # the voice's LFO 1 object (its value at + 0x3c)


SUMS = {}
FOBJ = set()
DET = {"on": False, "p": {}}                                 # FUN_0806fb30's inputs, P -> [(sum, count, slots, lo, hi)]
FST = []                                                     # (filter object, its struct fstate) at every filt_block call
w32 = lambda a: e.r32(a) & 0xFFFFFFFF                        # noqa: E731


def h_sum(u, a, sz, d):
    """FUN_0806fb30 at its vstr (r0 = P, s0 = the clamped sum; nothing it read has been written since): the sum, and
    with DET on its inputs: count @+0x24, the slot order bytes @+0x20, slot j = {source @+8j (value at source + 4),
    Amount @+8j+4}, lo @+0x28, hi @+0x2c"""
    p, s0 = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF
    SUMS.setdefault(p, []).append(s0)
    if DET["on"]:
        cnt = w32(p + 0x24)
        order = bytes(u.mem_read(p + 0x20, 4))
        sl = tuple((w32(p + j * 8), w32(p + j * 8 + 4), w32(w32(p + j * 8) + 4)) for j in order[:min(cnt, 4)])
        DET["p"].setdefault(p, []).append((s0, cnt, sl, w32(p + 0x28), w32(p + 0x2c)))


def h_fb(u, a, sz, d):
    o = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    FOBJ.add(o)
    FST.append((o, bytes(u.mem_read(o + 4, 0x44))))


uc.hook_add(UC_HOOK_CODE, h_osc, begin=OSC_EVAL, end=OSC_EVAL)
uc.hook_add(UC_HOOK_CODE, h_sum, begin=SUM_STORE, end=SUM_STORE)
FB = e.sym["filt_block"] & ~1                                # bank 2's filter: r0 = the voice's / layer's filter object
uc.hook_add(UC_HOOK_CODE, h_fb, begin=FB, end=FB)


def knob_set(rc, pid, v):
    uc.mem_write(fwrig.SCRATCH + 0x800, struct.pack("<IHH", TAG_REF, rc[0] << 4 | rc[1], 0))
    assert s.call(SET_PARAM, fwrig.APP, fwrig.SCRATCH + 0x800, pid, v & 0xFFFFFFFF, on="gui")[0], s.b.crashes


def slot_set(rc, target, code, amount):
    m = struct.pack("<B3xIIIIHh", 0x3A, 0, rc[0] << 8 | rc[1], target, 0, code, amount) + bytes(8)
    uc.mem_write(fwrig.SCRATCH + 0x900, m)
    assert s.call(RING_PUSH, s.bus(), fwrig.SCRATCH + 0x900)[0], s.b.crashes


def render(rc, knob=None, res=None, slot=None, hold=None, poke=None, detail=False):
    """rc's pad played from S0: knob / res set as a knob turn, slot = (target, source, amount), hold = (lfo, +1 / -1),
    poke = {address: float bits} written just before the note (a knob's own value), detail: FUN_0806fb30's inputs.
    -> (the output of NB blocks from the note on, {"cut" / "res": the values summed for the voice}, LFO 1 calls held);
    LAST: the filter objects, their states at every filt_block call and at the end, the inputs, LFO 1's objects"""
    restore(S0)
    if knob is not None:
        knob_set(rc, P_CUT, knob)
    if res is not None:
        knob_set(rc, P_RES, res)
    if slot:
        slot_set(rc, *slot)
    assert s.step(gui=False), s.b.crashes
    HOLD["ph"], HOLD["n"] = None, 0
    HOLD["lfo"].clear()
    if hold and hold[0] == "lfo1":
        HOLD["ph"] = LFO1_PH[hold[1]]
    elif hold:
        uc.mem_write(lfo2(rc[0] * 4 + rc[1]) + 8, struct.pack("<I", LFO2_PH[hold[1]]))
    assert s.step(gui=False), s.b.crashes
    for a, u in (poke or {}).items():                        # after the set messages have reached the engine
        uc.mem_write(a, struct.pack("<I", u))
    s.pad_msg(0x42, rc[0], rc[1], 60, 100)
    SUMS.clear()
    FOBJ.clear()
    FST.clear()
    DET["p"], DET["on"] = {}, detail
    out = []
    for _ in range(NB):
        assert s.step(gui=False), s.b.crashes
        out.append(s.out())
    DET["on"] = False
    held = HOLD["n"]
    HOLD["ph"] = None
    LAST.update(fobj=set(FOBJ), det=DET["p"], lfo=set(HOLD["lfo"]),
                fst=FST + [(o, bytes(uc.mem_read(o + 4, 0x44))) for o in sorted(FOBJ)])
    heard = {"cut": [], "res": []}
    for o in FOBJ:
        p = e.r32(o + 0x84) & 0xFFFFFFFF
        if p:
            heard["cut"] += SUMS.get(p + 8, [])
            heard["res"] += SUMS.get(p + 0x44, [])
    return b"".join(out), heard, held


LAST = {}


def peak(o):
    a = np.frombuffer(o, "<i4").astype(np.int64) & 0xFFFFFF
    return int(np.abs(np.where(a >= 1 << 23, a - (1 << 24), a)).max())


f32b = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]   # noqa: E731


def summed(heard, want):
    """every block's Filter sum is want's, and its Res sum too (Filter 0 = off: Res is then not summed at all)"""
    c, r = set(heard["cut"]), set(heard["res"])
    return (len(heard["cut"]) >= NB and c == {f32b(want[0] / 1000)}
            and (r == {f32b(want[1] / 1000)} and len(heard["res"]) >= NB or want[0] == 0 and not r))


shown = lambda h: (sorted({round(f32(q), 7) for q in h["cut"]}), sorted({round(f32(q), 7) for q in h["res"]}))   # noqa: E731


def rnd32(q):
    """an exact non-zero rational -> the float32 nearest to it (ties to even) as bits; normal range only (all here)"""
    neg, m = q < 0, abs(q)
    x = m.numerator.bit_length() - m.denominator.bit_length()
    while Fraction(2) ** x > m:
        x -= 1
    while Fraction(2) ** (x + 1) <= m:
        x += 1
    n = m / Fraction(2) ** (x - 23)
    i = n.numerator // n.denominator
    if n - i > Fraction(1, 2) or (n - i == Fraction(1, 2) and i & 1):
        i += 1
    if i == 1 << 24:
        i, x = i >> 1, x + 1
    assert -126 <= x <= 127, q
    return neg << 31 | (x + 127) << 23 | (i - (1 << 23))


def fma32(a, b, c):
    """VFMA.F32 on bits: a x b + c with one rounding (no denormal, infinity or NaN comes in or out here)"""
    for w in (a, b, c):
        assert w & 0x7FFFFFFF == 0 or 0 < (w >> 23) & 0xFF < 0xFF, hex(w)
    q = Fraction(f32(a)) * Fraction(f32(b)) + Fraction(f32(c))
    if q == 0:                                               # IEEE: -0 only for (-0 product) + (-0)
        return 0x80000000 if (a & 0x7FFFFFFF == 0 or b & 0x7FFFFFFF == 0) and (a ^ b) >> 31 and c == 0x80000000 else 0
    return rnd32(q)


def sum32(slots, lo, hi):
    """FUN_0806fb30's float32 work: +0, VFMA(Amount, value) per slot in order, then VSELGT lo (@0x0806fbb6: lo > s ->
    lo) and VSELGT hi (@0x0806fbc2: s > hi -> hi)"""
    acc = ZERO
    for amount, value in slots:
        acc = fma32(amount, value, acc)
    acc = lo if f32(lo) > f32(acc) else acc
    return hi if f32(acc) > f32(hi) else acc


check("LFO 1's Square peak pinned: 0x3f7fffa4 = -1 + 2^31 x k 0x307fffd2 (VFMA), the float32 helpers exact "
      "(1 x v + 0 = v; 0.1 x 3 + 0 = 0x3e99999a; 1 x -0 + -0 = -0)",
      fma32(f32b(2.0 ** 31), K_SQ, f32b(-1.0)) == PEAK_SQ and f32(PEAK_SQ) == 4194281 / 4194304
      and fma32(ONE, PEAK_SQ, ZERO) == PEAK_SQ and fma32(f32b(0.1), f32b(3.0), ZERO) == 0x3E99999A
      and fma32(ONE, 0x80000000, 0x80000000) == 0x80000000 and fma32(ONE, 0x80000000, ZERO) == ZERO)

# ------------------------------------------------------------------------------------------------ the knob alone
REFS = [(1000, 500), (-1000, 500), (0, 500), (-500, 500), (-500, 0), (-500, 1000)]
ref = {}
ref_st = {}
for kind, rc in AT_KIND.items():
    for kr in REFS:
        ref[(kind, kr)] = render(rc, *kr)
        ref_st[(kind, kr)] = LAST["fst"]
    hs = {kr: ref[(kind, kr)] for kr in REFS}
    loud = peak(hs[(0, 500)][0])
    distinct = len({v[0] for v in hs.values()})
    exact = all(summed(v[1], kr) for kr, v in hs.items())
    check(f"{kind}: the knob alone at {len(REFS)} settings: heard (peak {loud} with the Filter off), all {distinct} "
          f"different, summed as set in every block", loud > 100000 and distinct == len(REFS) and exact,
          {kr: (peak(v[0]), shown(v[1])) for kr, v in hs.items()})

# ------------------------------------------------------------------------------------------------ Amount x source
CASES = [("knob 0 + 100 %", P_CUT, 0, 500, 1000), ("knob 0 - 100 %", P_CUT, 0, 500, -1000),
         ("knob -100 % + 100 %", P_CUT, -1000, 500, 1000), ("knob -100 % + 50 %", P_CUT, -1000, 500, 500),
         ("knob +50 % + 100 %", P_CUT, 500, 500, 1000), ("Res 0 + 100 % (Filter -50 %)", P_RES, -500, 0, 1000),
         ("Res 50 % + 100 % (Filter -50 %)", P_RES, -500, 500, 1000)]
GROUPS = [("SEQ at step 127", [(SRC_SEQ1, None, 1)]),
          ("LFO 1 at its trough", [(SRC_LFO1, ("lfo1", -1), -1)]),
          ("LFO 2 at its peak and trough", [(SRC_LFO2, ("lfo2", 1), 1), (SRC_LFO2, ("lfo2", -1), -1)])]
clampf = lambda v, lo, hi: max(lo, min(hi, v))               # noqa: E731


def lfo1_peak(kind, rc, target, knob, res, amt):
    """one case at LFO 1's peak (the docstring's (1) (2) (3)) -> (what failed, how the reference was made)"""
    o, heard, held = render(rc, knob, res, (target, SRC_LFO1, amt), ("lfo1", 1), detail=True)
    mine = dict(LAST)
    bad = [] if held >= NB else [("LFO 1 held", held)]
    tp = 8 if target == P_CUT else 0x44
    lo, hi = (f32b(-1.0), ONE) if target == P_CUT else (ZERO, ONE)
    kv, av = f32b((knob if target == P_CUT else res) / 1000), f32b(amt / 1000)
    effs, kobj, n = set(), set(), 0
    for ob in sorted(mine["fobj"]):
        p = w32(ob + 0x84)
        for s0, cnt, sl, plo, phi in (mine["det"].get(p + tp, []) if p else []):
            n += 1
            lf = [x for x in sl if (x[0] - 0x38) & 0xFFFFFFFF in mine["lfo"]]       # LFO 1's source: its LFO + 0x38
            kn = [x for x in sl if x not in lf]
            if not (cnt == 2 and len(lf) == 1 and len(kn) == 1 and kn[0][1:] == (ONE, kv) and lf[0][1] == av
                    and (plo, phi) == (lo, hi)):
                bad.append(("slots / bounds", cnt, [tuple(map(hex, x)) for x in sl], hex(plo), hex(phi)))
                continue
            if lf[0][2] != PEAK_SQ:                          # (2) the value LFO 1's source holds: stock's peak
                bad.append(("LFO 1's value", hex(lf[0][2])))
                continue
            want = sum32([(av, lf[0][2]) if x in lf else (ONE, kv) for x in sl], lo, hi)   # (1), in the slot order
            if s0 != want:
                bad.append(("sum", hex(s0), "expected", hex(want)))
            effs.add(want)
            kobj.add(kn[0][0])
    other, ov = (heard["res"], f32b(res / 1000)) if target == P_CUT else (heard["cut"], f32b(knob / 1000))
    if n < NB or set(other) != {ov} or len(other) < NB:
        bad.append(("evaluations", n, "the other knob's sums", shown(heard)))
    if len(effs) != 1:
        return bad + [("effective values", sorted(map(hex, effs)))], "-"
    eff = effs.pop()
    th = round(f32(eff) * 1000)
    kr = (th, res) if target == P_CUT else (knob, th)
    if f32b(th / 1000) == eff and (kind, kr) in ref:         # (3) the knob turned to it
        ro, rst, how = ref[(kind, kr)][0], ref_st[(kind, kr)], "turned"
    else:                                                    # (3) the knob's own value put at it
        ro, rh, _ = render(rc, knob, res, poke={a + 4: eff for a in kobj})
        rst, how = LAST["fst"], "value put"
        rt, rv = (rh["cut"], rh["res"]) if target == P_CUT else (rh["res"], rh["cut"])
        if not (set(rt) == {eff} and len(rt) >= NB and set(rv) == {ov} and len(rv) >= NB):
            bad.append(("the reference's sums", shown(rh)))
        if (kind, kr) in ref and ref[(kind, kr)][0] == ro:   # it tells the value from the nearest thousandth
            bad.append(("the reference sounds as the knob at", kr))
    if o != ro:
        bad.append(("audio differs from the knob alone at " + hex(eff), how))
    if mine["fst"] != rst or len(rst) <= NB:
        bad.append(("filter state differs from the knob alone at " + hex(eff), how, len(mine["fst"]), len(rst)))
    return bad, how


for kind, rc in AT_KIND.items():
    bad, hows = [], []
    for cname, target, knob, res, amt in CASES:
        b, how = lfo1_peak(kind, rc, target, knob, res, amt)
        hows.append(how)
        bad += [(cname,) + tuple(b)] if b else []
    check(f"{kind}, LFO 1 at its peak: {len(CASES)} cases, each sum every block bit for bit clamp(knob + Amount x v) in "
          f"stock's float32 order, v = stock's peak 0x3f7fffa4, audio and filter state = the knob alone at that value "
          f"({hows.count('turned')} turned, {hows.count('value put')} its value put: none sounding as the nearest "
          f"thousandth)", not bad, bad[:3])
for kind, rc in AT_KIND.items():
    for gname, srcs in GROUPS:
        bad, n = [], 0
        for cname, target, knob, res, amt in CASES:
            for code, hold, v in srcs:
                want = ((clampf(knob + amt * v, -1000, 1000), res) if target == P_CUT
                        else (knob, clampf(res + amt * v, 0, 1000)))
                o, heard, held = render(rc, knob, res, (target, code, amt), hold)
                n += 1
                same = o == ref[(kind, want)][0]
                ok_sum = summed(heard, want)
                ok_hold = hold is None or hold[0] != "lfo1" or held >= NB
                if not (same and ok_sum and ok_hold):
                    bad.append((cname, v, want, "audio differs" if not same else "", "" if ok_sum else "sum", held, shown(heard)))
        check(f"{kind}, {gname}: {n} cases, each the knob alone's audio sample for sample and its sum every block",
              not bad, bad[:3])
check(f"LFO 1 was stock's Square in every hold (wave byte {sorted(HOLD['wave'])})", HOLD["wave"] == {3}, HOLD["wave"])

# ------------------------------------------------------------------------------------------------ the load path
bad = []
for rc, (kind, knob, res, mod, hold, want) in LOADED.items():
    o, heard, held = render(rc, hold=hold)
    if not (o == ref[(kind, want)][0] and summed(heard, want)):
        bad.append((rc, kind, mod, want, o == ref[(kind, want)][0], shown(heard)))
check(f"the load path: {len(LOADED)} pads with the slot in the project file (each kind, each source) sound as the knob "
      f"alone does on the pad of their kind", not bad, bad)

print(f"     {time.time() - T0:.0f} s, {s.blocks} audio blocks", flush=True)
sys.exit(1 if FAILS else 0)
