"""LIVE REC records what a CC slot's knob does (2.7: src/midi/ccabs.c moves the knob for a MIDI CC slot on it, and
liverec_eng.c captures that knob as it captures a hand's turn). Whole firmware under Unicorn (fwrig.Sim: boot, the
GUI / disk / audio tasks, the real loader, MIDI bytes into the MIDI port's receive ring as the UART does), bank 2 live,
flush-to-zero + default-NaN set before every audio block (as stock's reset sets them on the unit, 0x080403e4), the
transport kept running (stock's stop FUN_08069a94 held off), 250 BPM.

THE PROJECT: pad (0,0) Sample with a LIVE REC slot (slot 1) and a MIDI CC slot (slot 2) on Filter (CC 74), on Res
(CC 71, Amount 60 %: its size is not used) and on Pitch (CC 20, Amount -100 %: reversed; a knob take, the knob's int);
pad (0,1) Slicer (class B), LIVE REC + CC 75 on Filter; pad (0,2) Sample, not played, LIVE REC + MIDI Vol (CC 7 on its
MIDI In, channel 2) on Level; pad (0,3) Sample, looped, LIVE REC + a CC on Start (CC 21), Length (CC 22, Amount -70 %:
reversed), Loop Start (CC 23, Amount 50 %) and Loop End (CC 24): four more knobs a CC moves, over the sample's frames;
pad (1,0) Granular, LIVE REC + CC 25 on Start (its sample's frames, as on a Sample pad); pad (1,1) Multisample, LIVE REC +
CC 26 on Start (no knob is played there: 2.6's CC law, the CC adds, the take is a CC take of the sum, as in 2.6).

TWO RUNS from one state (forked: the same boot, load and history), each: REC (block 0), 8 controller moves 14 blocks
apart (the Granular's in the next GUI frame), REC again (block 130: a free take of 130 blocks), two passes of the replay with one more Filter move middle of the first (block 200), notes on the five played pads all along:
  CC:   the moves are MIDI CCs (ccabs.c sets each knob through stock's set path, in the GUI frame that reads them);
  KNOB: the moves are hand turns through stock's set handler FUN_0809fa50 (app message 0x6e), to the law's values, in
        ccabs.c's order, right after the same GUI frame (the Multisample's CC, which moves no knob, is sent as MIDI in both).
  (A knob turn's take replays what the hand made, sum for sum and byte for byte: test_liverec_snd.py C:ui.)
CHECKED:
  1. the law: after each CC every moved knob's setting is ccabs.c's value (CC 0 the bottom, 64 the centre, 127 the top;
     a negative Amount reverses; Pitch in whole semitones; MIDI Vol on Level: 0 dB at 64; Start / Length / Loop Start /
     Loop End: 0 .. the sample's frames), the Multisample's Start never moves;
  2. the takes (CC run): Filter, Res, Level (sum takes: format 0x20) and Filter on the Slicer record the knob - each event
     the knob's own float (Filter: law / 1000), never knob + CC; Pitch is a knob take (format 0x21) of the knob's ints,
     the law's whole semitones, and so are Start, Length, Loop Start and Loop End, of the law's frames, the Granular's
     Start too; the Multisample's Start is a CC take of the sum (2.6's: Amount x CC / 127), its int never written;
  3. CC = KNOB: every block, every lane (value, state, take, events), every evaluation of every watched parameter
     (FUN_0806fb30's sum on the sounding objects, every voice copy) and every output byte are the same: a CC on a CC slot
     is recorded and replayed exactly as a knob turn to the value it set, the move in the replay included (the take
     mutes until its next start, the knob heard);
  4. the replay heard: each Filter evaluation while its take plays = the lane's value; in each replay pass the engine's
     Start, Length, Loop Start and Loop End (the Granular's Start too) go through exactly the frames recorded, in order;
  5. cost: LIVE REC's and ccabs.c's instructions in every audio block of the CC run = the KNOB run's (the capture path
     is the knob's; ccabs.c runs nothing in a block without a bind); ccabs.c per GUI frame during the take: a frame with
     no move at most 90 + 30 a key, a frame with the moves at most 3,000;
  6. bank 2 erased (no BBEXTRA.BIN): the same project, the same CCs: no knob moves (2.6), no crash.
Fails on 2.6 (no ccabs.c: the CC adds to the knob, the take records knob + CC).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import pickle
import re
import struct
import time

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_S0

import fwrig

t0 = time.time()
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    sys.stdout.flush()
    fails += not cond


# ------------------------------------------------------------------------------------------------ firmware facts
CLK = 0x24037038              # the engine: + 0x30 position, + 0x38 playing, + 0x143 REC
TRANSPORT_STOP = 0x08069A94
SUM_STORE = 0x0806FBC6        # FUN_0806fb30: vstr s0, [r0, #0x30] (r0 = the parameter object, s0 = its clamped sum)
SET_PARAM, TAG_REF, TAG_MSG, REC_BTN, APP_MSG = 0x0809FA50, 0x080EAF38, 0x080CFBA4, 0x080524CD, 0x080A1718
STORE_OF, SETTING = 0x08098D0C, 0x08093E9C
MIDI_MGR, MIDI_PTR, MIDI_VT = 0x24002E88, 0x240445D0, 0x080D0128
PAD_STEP, A_OFF, VOICE, NVOICE = 0x1390, 0xDC0, 0x540, 32
TA = {0x04: 0x150, 0x11: 0x334, 0x5C: 0x288, 0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254, 0xC8: 0x2F8}   # class A: the pad's at + off + 4, a voice's
TB = {0xC8: 0x448, 0x11: 0x484}             # class B: both layers (+ 0x410)
KNOB_A = {0x5C: 0x120, 0x8F: 0xF8, 0x90: 0x104, 0x91: 0xFC, 0x92: 0x100}   # the knob ints of the no-knob targets (stock's event 0x39 writes them)
SCR = fwrig.SCRATCH
LIVEREC = open("src/liverec/liverec.h").read()
LR_LANES = int(re.search(r"#define LR_LANES +(\d+)u", LIVEREC).group(1))
LR_CAP = int(re.search(r"#define LR_CAP +(\d+)u", LIVEREC).group(1))

# (cell, target, slot xml of the CC, cc channel, cc number, amount); Level's: MIDI Vol on (0,2)'s MIDI In (channel 2)
FRS = 24000
FILES = {"s.wav": fwrig.wav16(FRS, seed=3), "b.wav": fwrig.wav16(2 * FRS, seed=4)}
LANES = [((0, 0), 0xC8, "dualfilcutoff", 0, 74, 1000), ((0, 0), 0x11, "res", 0, 71, 600),
         ((0, 0), 0x5C, "pitch", 0, 20, -1000), ((0, 1), 0xC8, "dualfilcutoff", 0, 75, 1000),
         ((0, 2), 0x04, "gaindb", 1, 7, 1000), ((0, 3), 0x8F, "samstart", 0, 21, 1000),
         ((0, 3), 0x90, "samlen", 0, 22, -700), ((0, 3), 0x91, "loopstart", 0, 23, 500),
         ((0, 3), 0x92, "loopend", 0, 24, 1000), ((1, 0), 0x8F, "samstart", 0, 25, 1000),
         ((1, 1), 0x8F, "samstart", 0, 26, 800)]
GRAN, MULTI = (1, 0), (1, 1)
MOVED = [ln for ln in LANES if ln[0] != MULTI]                   # the knobs ccabs.c moves
POS4 = (0x8F, 0x90, 0x91, 0x92)
RANGE = {0xC8: (-1000, 1000), 0x11: (0, 1000), 0x5C: (-24000, 24000), 0x04: (-96000, 12000), **{t: (0, FRS) for t in POS4}}
VALS = [10, 100, 64, 0, 127, 40, 90, 20]   # the controller, at take offsets MOVE_AT
MOVE_AT = [6 + 14 * i for i in range(8)]
T_END, NB = 130, 400                         # REC again at block 130; the run's blocks
LATER = {GRAN: 2}                            # the Granular's CC: one GUI frame after the others' (nine moves in a frame at most)
LATE, LATE_V = 200, 115                      # one more Filter move (pad (0,0), CC 74) in the replay's first pass
PLAYED = [(0, 0), (0, 1), (0, 3), GRAN, MULTI]


def cval(t, v):
    """the controller's value for a lane at a move of v: Loop End's own one between v and 127 (it stays past Loop Start,
    whose move of the same frame goes past the old Loop End at times)"""
    return (v + 127) // 2 if t == 0x92 else v


def law(pid, cc, neg):
    lo, hi = RANGE[pid]
    cc = cval(pid, cc)
    if neg:
        cc = 127 - cc
    c = 0 if lo < 0 < hi else (lo + hi) >> 1
    v = c + ((hi - c) * (cc - 64) + 31) // 63 if cc >= 64 else lo + ((c - lo) * cc + 32) // 64
    if pid == 0x5C:
        v = int((v + 500 if v >= 0 else v - 500) / 1000) * 1000
    return v


def project(booted):
    x = booted.decode()
    for (r, c), f, kind in (((0, 0), "s.wav", ""), ((0, 1), "b.wav", "slicer"), ((0, 2), "s.wav", ""),
                            ((0, 3), "s.wav", "loop"), (GRAN, "s.wav", "gran"), (MULTI, "s.wav", "multi")):
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n'
                      rf'( *)<slices/>', x)
        ind, prm = m.group(1), m.group(2)
        tail = "<slices/>"
        if kind == "slicer":
            prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="2"', prm)
            prm = re.sub(r' slicersync="[^"]*"', '', prm) + ' slicersync="0"'
            tail = "<slices>" + "".join(f'<slice pos="{k * 6000}"/>' for k in range(8)) + "</slices>"
        if kind == "loop":
            prm = re.sub(r'\bloopmode="[^"]*"', 'loopmode="1"', prm)
        if kind == "gran":
            prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="3"', prm)
        if kind == "multi":
            prm = 'multisammode="1" ' + re.sub(r' multisammode="[^"]*"', "", " " + prm).strip()
        ms = ""
        for rc, t, name, ch, num, amt in LANES:
            if rc != (r, c):
                continue
            ms += f'{ind}<modsource dest="{name}" src="lv" slot="1" amount="1000"/>\n'
            if t == 0x04:
                ms += f'{ind}<modsource dest="{name}" src="midivol" slot="2" amount="{amt}"/>\n'
            else:
                ms += f'{ind}<modsource dest="{name}" src="midicc" mchan="{ch}" ccnum="{num}" slot="2" amount="{amt}"/>\n'
        new = (f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">\n'
               f'{ind}<params {prm}/>\n{ms}{m.group(3)}{tail}')
        x = x.replace(m.group(0), new)
    zones = "".join(f'        <cell row="{i}" filename="\\\\Kit\\\\s.wav" type="asset">\n            <params asssrcrow="{MULTI[0]}" '
                    f'asssrccol="{MULTI[1]}" rootnote="{48 + 24 * i}"/>\n        </cell>\n' for i in range(2))
    assert 'globtempo="120"' in x and '        <cell type="song">' in x
    x = x.replace('        <cell type="song">', zones + '        <cell type="song">', 1)
    return x.replace('globtempo="120"', 'globtempo="250"').encode()


# ------------------------------------------------------------------------------------------------ fork helpers
def _child(fn, wfd):
    try:
        res = ("ok", fn())
    except BaseException as ex:  # noqa: BLE001
        import traceback
        res = ("error", traceback.format_exc() + repr(ex))
    with os.fdopen(wfd, "wb") as f:
        f.write(pickle.dumps(res))
    os._exit(0)


def spawn(fn):
    sys.stdout.flush()
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(rfd)
        _child(fn, wfd)
    os.close(wfd)
    return pid, os.fdopen(rfd, "rb")


def reap(job):
    pid, f = job
    data = f.read()
    f.close()
    os.waitpid(pid, 0)
    st, res = pickle.loads(data) if data else ("error", "no result")
    return res if st == "ok" else RuntimeError(res[-3000:])


# ------------------------------------------------------------------------------------------------ 6. bank 2 erased
def midi_in(s, rc, ch):
    """pad rc's MIDI In (0x6a) set as its page does (app message 0x6e)"""
    s.uc.mem_write(SCR + 0x7C0, struct.pack("<HHIHHiIi", 0x6E, 0, TAG_MSG, rc[0] << 4 | rc[1], 0, 0x6A, ch, 0))
    assert s.call(APP_MSG, fwrig.APP, SCR + 0x7C0)[0], s.b.crashes


def nob2():
    s = fwrig.Sim(fwrig.IMAGE, False, dict(FILES))
    assert s.ok, s.b.crashes
    booted = s.save_project()[2]
    s.settle(3)
    assert s.request_load(project(booted))[0]
    for k in range(30):
        assert s.step(gui=True), s.b.crashes
    midi_in(s, (0, 2), 2)
    for k in range(24):
        assert s.step(gui=True), s.b.crashes
    e, uc = s.e, s.uc

    def setting(rc, pid):
        uc.mem_write(SCR + 0x300, struct.pack("<IHH", TAG_REF, rc[0] << 4 | rc[1], 0))
        st = s.call(STORE_OF, fwrig.APP, SCR + 0x300)[1] & 0xFFFFFFFF
        v = s.call(SETTING, st, pid)[1] & 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v
    before = {(rc, t): setting(rc, t) for rc, t, *_ in LANES}
    for v in (10, 127, 0, 90):
        for rc, t, name, ch, num, amt in LANES:
            midi_into(e, uc, bytes([0xB0 | ch, num, v]))
        for k in range(6):
            uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            assert s.step(gui=k % 2 == 0), s.b.crashes
    after = {(rc, t): setting(rc, t) for rc, t, *_ in LANES}
    vt = e.r32(e.r32(MIDI_PTR) & 0xFFFFFFFF) & 0xFFFFFFFF
    return dict(before=before, after=after, vt=vt, crashes=list(s.b.crashes))


def midi_into(e, uc, data):
    head = e.r32(MIDI_MGR + 0x204) & 0xFFFFFFFF
    for k, byte in enumerate(data):
        uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
    e.w32(MIDI_MGR + 0x204, head + len(data))


J_NOB2 = spawn(nob2)

# ------------------------------------------------------------------------------------------------ boot, load
s = fwrig.Sim(fwrig.IMAGE, True, dict(FILES))
assert s.ok, s.b.crashes
e, uc = s.e, s.uc
_ab = s.audio_block


def audio_block(count=400_000_000):
    uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)   # FZ + DN, as stock's reset sets
    return _ab(count)


s.audio_block = audio_block
w32 = lambda a: e.r32(a) & 0xFFFFFFFF        # noqa: E731
r16 = lambda a: e.r16(a) & 0xFFFF            # noqa: E731
f32 = lambda a: struct.unpack("<f", bytes(uc.mem_read(a, 4)))[0]   # noqa: E731
f32b = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]   # noqa: E731
bf32 = lambda u: struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]   # noqa: E731
HAS_CCA = "cca_frame" in e.sym
HAS_LR = "lr_state" in e.sym
check("bank 2 live (LIVE REC and ccabs.c in this build)", s.call(e.sym["b2_live"] & ~1)[1] == 1 and HAS_LR,
      (HAS_LR, HAS_CCA))
BOOTED = s.save_project()[2]
s.settle(5)
e.stub(TRANSPORT_STOP)
uc.ctl_flush_tb()
ST = s.call(e.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF


def pads0():
    """engine pad 0's class B object, by the engine's own stages (ccvis.c engine_pad0; test_ccptr.py checks the chain)"""
    p = w32(fwrig.ENGINE + 0x9A74) + 0x12810
    for _ in range(4):
        p = w32(p) + 0x10
    return p - 0x10 - A_OFF


def padb(rc):
    """engine pad q (q = row + 4 x col): its class B object; class A at + 0xdc0"""
    return pads0() + (rc[0] + 4 * rc[1]) * PAD_STEP


def pada(rc):
    return padb(rc) + A_OFF


def ref(rc):
    return rc[0] << 4 | rc[1]


def setting(rc, pid):
    uc.mem_write(SCR + 0x300, struct.pack("<IHH", TAG_REF, ref(rc), 0))
    st = s.call(STORE_OF, fwrig.APP, SCR + 0x300)[1] & 0xFFFFFFFF
    v = s.call(SETTING, st, pid)[1] & 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def knob_par(rc, t):
    """the parameter object the lane's hand is read from (its entry 0: the knob's source): class B for the Slicer"""
    return padb(rc) + TB[t] if rc == (0, 1) else pada(rc) + TA[t] + 4


def knob_turn(rc, pid, v):
    """a hand's turn: stock's set handler (message 0x6e), as the pad page's knob sends it"""
    uc.mem_write(SCR + 0x800, struct.pack("<IHH", TAG_REF, ref(rc), 0))
    assert s.call(SET_PARAM, fwrig.APP, SCR + 0x800, pid, v & 0xFFFFFFFF)[0], s.b.crashes


def midi(data):
    midi_into(e, uc, data)


def rec_press():
    s.call(REC_BTN, CLK, 1, on="audio")
    s.call(REC_BTN, CLK, 0, on="audio")


def lanes_now():
    """{(owner, target, slot): (value bits, ui, take, loops, len, count, events, CC mask)} of the bound lanes"""
    pool = w32(ST)
    out = {}
    if not pool or w32(pool) != 0x4C525031:
        return out
    for k in range(LR_LANES):
        L = pool + 32 + k * 128
        if e.r8(L + 9):
            cnt, buf = r16(L + 30), r16(L + 28)
            evs = ()
            if e.r8(L + 16) and cnt <= LR_CAP:
                a = pool + 32 + LR_LANES * 128 + buf * LR_CAP * 8
                evs = tuple(struct.unpack(f"<{2 * cnt}I", bytes(uc.mem_read(a, 8 * cnt)))) if cnt else ()
            out[(r16(L + 12), r16(L + 14), e.r8(L + 10))] = (w32(L + 4), e.r8(L + 19), e.r8(L + 16), e.r8(L + 17),
                                                             w32(L + 20), cnt, evs, e.r8(L + 11))
    return out


X = project(BOOTED)
assert s.request_load(X)[0], s.b.crashes
for k in range(30):
    assert s.step(gui=True), s.b.crashes
midi_in(s, (0, 2), 2)                        # pad (0,2) listens on MIDI channel 2 (its MIDI Vol)
for k in range(40):                          # (ccabs.c's second look at every store, 30 frames after a change: before
    #                                          the take, so every frame of the run is a quiet one or a move's)
    assert s.step(gui=True), s.b.crashes
uc.mem_write(CLK + 0x38, b"\x01")            # playing
for k in range(4):
    assert s.step(gui=True), s.b.crashes
if e.r8(CLK + 0x143):                        # the boot's transport records already: off first (a rising edge next)
    rec_press()
    assert s.step(gui=True), s.b.crashes
L0 = lanes_now()
check(f"the project: {len(LANES)} LIVE REC lanes bound, each with its CC slot in its CC mask (slot 2; MIDI Vol: none)",
      all(L0.get((0x100 + rc[0] * 4 + rc[1], t, 1), (0,) * 8)[7] == (0 if t == 0x04 else 4) and
          (0x100 + rc[0] * 4 + rc[1], t, 1) in L0 for rc, t, *_ in LANES), {k: v[7] for k, v in L0.items()})
K0 = {(rc, t): setting(rc, t) for rc, t, *_ in LANES}
INT0 = {(rc, t): e.r32(pada(rc) + KNOB_A[t]) for rc, t, *_ in LANES if t in KNOB_A}

# ------------------------------------------------------------------------------------------------ the hooks
H = {"b": -1, "on": False, "watch": {}, "apad": {}, "aoff": set(TA.values()), "pool": 0, "sums": [], "cnt": {}}


def h_sum(u, a, sz, d):
    if not H["on"]:
        return
    p = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    k = H["watch"].get(p)
    if k is None:
        pl = H["pool"]
        if not pl <= p < pl + NVOICE * VOICE:
            return
        v, off = divmod(p - pl, VOICE)
        if off not in H["aoff"]:
            return
        rc = H["apad"].get(w32(pl + v * VOICE + 4))
        if rc is None:
            return
        k = ("A", rc, off, v)
    H["sums"].append((H["b"], k, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))


uc.hook_add(UC_HOOK_CODE, h_sum, begin=SUM_STORE, end=SUM_STORE)
H["pool"] = w32(pada((0, 0)) + 0x24)
for rc in PLAYED + [(0, 2)]:
    H["apad"][w32(pada(rc) + 0x18)] = rc
for ly in (0, 1):
    for t, off in TB.items():
        H["watch"][padb((0, 1)) + off + ly * 0x410] = ("B", (0, 1), off, ly)


def ranges(obj):
    m = re.search(rf"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/{obj}\.o", open("out/cave.map").read())
    return (int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)) if m else None


R_CCA, R_LR = ranges("ccabs"), ranges("liverec_eng")
CNT = {"cca": 0, "lr": 0}


def h_cca(u, a, sz, d):
    CNT["cca"] += 1


def h_lr(u, a, sz, d):
    CNT["lr"] += 1


if R_CCA:
    uc.hook_add(UC_HOOK_CODE, h_cca, begin=R_CCA[0], end=R_CCA[1] - 1)
if R_LR:
    uc.hook_add(UC_HOOK_CODE, h_lr, begin=R_LR[0], end=R_LR[1] - 1)
_aud = s.audio_block


def counted_block(count=400_000_000):
    c0, l0 = CNT["cca"], CNT["lr"]
    ok = _aud(count)
    H["cnt"].setdefault("aud", []).append((H["b"], CNT["cca"] - c0, CNT["lr"] - l0))
    return ok


s.audio_block = counted_block
_gf = s.gui_frame


def counted_frame(count=400_000_000):
    c0 = CNT["cca"]
    ok = _gf(count)
    H["cnt"].setdefault("gui", []).append((H["b"], CNT["cca"] - c0))
    return ok


s.gui_frame = counted_frame


# ------------------------------------------------------------------------------------------------ one run
def ccmsg(ln, v):
    rc, t, name, ch, num, amt = ln
    return bytes([0xB0 | ch, num, cval(t, v)])


def run(mode, turns=None):
    """mode "cc" / "knob" (see the docstring); turns: the KNOB run's turns {block: [(rc, pid, v)]}, each right after that
    block's step (the CC run's GUI frame of that step sets the knob)"""
    rows, aud, sets, ints, kn = [], [], [], [], []
    H["sums"], H["cnt"], H["on"] = [], {}, True
    for b in range(NB):
        H["b"] = b
        if b in (0, T_END):
            rec_press()
        for ln in LANES:
            m = b - LATER.get(ln[0], 0)
            if b < T_END and m in MOVE_AT:
                v = VALS[MOVE_AT.index(m)]
                if mode == "cc" or ln[0] == MULTI:         # (its CC moves no knob: sent in every run)
                    midi(ccmsg(ln, v))
        if b == LATE and mode == "cc":
            midi(ccmsg(LANES[0], LATE_V))
        if b % 24 == 0:
            for i, rc in enumerate(PLAYED):
                s.pad_msg(0x42, rc[0], rc[1], 60, 100)
        if b % 24 == 18:
            for rc in PLAYED:
                s.pad_msg(0x43, rc[0], rc[1], 60, 0)
        assert s.step(gui=(b % 2 == 0)), s.b.crashes[-3:]
        for rc, pid, v in (turns or {}).get(b, ()):
            knob_turn(rc, pid, v)
        aud.append(s.out())
        rows.append(lanes_now())
        sets.append({(rc, t): setting(rc, t) for rc, t, *_ in LANES})
        ints.append({(rc, t): e.r32(pada(rc) + KNOB_A[t]) for rc, t, *_ in LANES if t in KNOB_A})
        kn.append({(rc, t): f32(w32(knob_par(rc, t)) + 4) for rc, t, *_ in LANES if t not in KNOB_A})
    H["on"] = False
    return dict(rows=rows, aud=b"".join(aud), sums=H["sums"], sets=sets, ints=ints, kn=kn, cnt=H["cnt"],
                phase=None, crashes=list(s.b.crashes))


# the KNOB run's turns: each CC's knobs at the law's values, in ccabs.c's order (its keys: the stores, then their slots)
TURNS = {b + d: [(rc, t, law(t, VALS[i], amt < 0)) for rc, t, _, _, _, amt in MOVED if LATER.get(rc, 0) == d]
         for i, b in enumerate(MOVE_AT) for d in (0, 2)}
TURNS[LATE] = [((0, 0), 0xC8, law(0xC8, LATE_V, 0))]
J_CC, J_KNOB = spawn(lambda: run("cc")), spawn(lambda: run("knob", TURNS))
CC, KN = reap(J_CC), reap(J_KNOB)
assert not isinstance(CC, Exception), CC
assert not isinstance(KN, Exception), KN
SET_AT = {}                                  # the CC run: the step after which each knob's setting changed (less its LATER)
for b in range(1, NB):
    for ln in MOVED:
        key = (ln[0], ln[1])
        if CC["sets"][b][key] != CC["sets"][b - 1][key]:
            SET_AT.setdefault(b - LATER.get(ln[0], 0), []).append(key)

# ------------------------------------------------------------------------------------------------ 1. the law
bad = []
for i, b in enumerate(MOVE_AT):
    for rc, t, name, ch, num, amt in MOVED:
        got = CC["sets"][b + LATER.get(rc, 0) + 2][(rc, t)]
        if got != law(t, VALS[i], amt < 0):
            bad.append((rc, hex(t), VALS[i], got, law(t, VALS[i], amt < 0)))
st_moved = [b for b in range(NB) if CC["sets"][b][(MULTI, 0x8F)] != K0[(MULTI, 0x8F)]]
lat = sorted({b - m for b in SET_AT for m in MOVE_AT + [LATE] if 0 <= b - m <= 4})
check(f"1. the law: after each CC every moved knob's setting is ccabs.c's value ({len(MOVED)} knobs x {len(VALS)} CCs: "
      f"Filter, Res, Pitch reversed in whole semitones, the Slicer's Filter, MIDI Vol on Level, Start, Length reversed, "
      f"Loop Start and Loop End in frames, the Granular's Start), set in the CC's own GUI "
      f"frame (blocks after the CC: {lat}); the Multisample's Start (2.6's law) never moved",
      not bad and not st_moved and lat == [0],
      (bad[:4], st_moved[:3], lat))

# ------------------------------------------------------------------------------------------------ 2. the takes
end = CC["rows"][T_END + 2]
bad = []
for rc, t, name, ch, num, amt in LANES:
    L = end.get((0x100 + rc[0] * 4 + rc[1], t, 1))
    if not L or not L[2]:
        bad.append((rc, hex(t), "no take", L and L[:6]))
        continue
    vals = [L[6][2 * i + 1] for i in range(L[5])]
    if t in KNOB_A and rc != MULTI:
        want = [INT0[(rc, t)] & 0xFFFFFFFF] + [law(t, v, amt < 0) & 0xFFFFFFFF for v in VALS]
        if L[3] != 4 or vals != want:
            bad.append((rc, hex(t), L[3], [x - (1 << 32) if x >> 31 else x for x in vals], want))
    elif t == 0x8F:
        want = [0.0] + [amt / 1000 * v / 127 for v in VALS]        # (2.6's sum: Amount x CC)
        if L[3] != 3 or len(vals) != len(want) or any(abs(bf32(x) - w) > 0.008 for x, w in zip(vals, want)) or \
                any(i_[(rc, t)] != INT0[(rc, t)] for i_ in CC["ints"][:T_END]):
            bad.append((rc, "Start", L[3], [round(bf32(x), 4) for x in vals], want))
    else:
        hands = [CC["kn"][MOVE_AT[0] - 1][(rc, t)]] + [CC["kn"][b + 2][(rc, t)] for b in MOVE_AT]
        want = [f32b(h) for h in hands]
        if t == 0xC8:
            want0 = [f32b(K0[(rc, t)] / 1000)] + [f32b(law(t, v, amt < 0) / 1000) for v in VALS]
            if want != want0:
                bad.append((rc, "Filter knob floats", [hex(x) for x in want], [hex(x) for x in want0]))
        if L[3] != 3 or vals != want:
            bad.append((rc, hex(t), L[3], [round(bf32(x), 4) for x in vals], [round(bf32(x), 4) for x in want]))
check("2. the takes (CC run): Filter, Res, Level and the Slicer's Filter record the knob's own float at each move "
      "(Filter: law / 1000; never knob + CC); Pitch a knob take of the law's ints (whole semitones, reversed), Start, "
      "Length, Loop Start and Loop End knob takes of the law's frames, the Granular's Start too; the Multisample's Start a CC "
      "take of the sum (2.6's), its int never written", not bad, bad[:3])

# ------------------------------------------------------------------------------------------------ 3. CC = KNOB
nrow = [b for b in range(NB) if CC["rows"][b] != KN["rows"][b]]
check("3. CC = KNOB: every lane (value, state, take, events) the same in every block", not nrow,
      nrow[:1] and (nrow[0], {k: (v[:6], w[:6]) for k, v in CC["rows"][nrow[0]].items()
                              for k2, w in KN["rows"][nrow[0]].items() if k == k2 and v != w}))
check(f"... every evaluation of the watched parameters the same ({len(CC['sums'])} sums)",
      CC["sums"] == KN["sums"] and len(CC["sums"]) > 1000,
      next(((i, x, y) for i, (x, y) in enumerate(zip(CC["sums"], KN["sums"])) if x != y), (len(CC["sums"]),
                                                                                         len(KN["sums"]))))
a, k_ = np.frombuffer(CC["aud"], "<u4"), np.frombuffer(KN["aud"], "<u4")
check(f"... every output byte the same ({NB} blocks, {int(np.count_nonzero(a))} words not 0)",
      np.array_equal(a, k_) and np.count_nonzero(a) > 10000, int(np.count_nonzero(a != k_)))
Lf = [r.get((0x100, 0xC8, 1)) for r in CC["rows"]]
muted = [b for b in range(T_END, NB) if Lf[b] and Lf[b][1] & 2]
check(f"... the Filter move in the replay (block {LATE}, CC {LATE_V}): the take mutes from the block after it to its "
      f"next start (blocks {muted[:1]}..{muted[-1:]}), the knob then heard at the law's value",
      muted and muted[0] in (LATE + 1, LATE + 2, LATE + 3) and muted[-1] in (2 * T_END - 1, 2 * T_END) and
      muted == list(range(muted[0], muted[-1] + 1)) and CC["sets"][LATE + 4][((0, 0), 0xC8)] == law(0xC8, LATE_V, 0),
      (muted[:3], muted[-2:], CC["sets"][LATE + 4][((0, 0), 0xC8)]))

# ------------------------------------------------------------------------------------------------ 4. heard
ok = nb_ = 0
ex = []
for b, kk, v in CC["sums"]:
    if kk[1] != (0, 0) or kk[0] != "A" or kk[2] != TA[0xC8]:
        continue
    L = Lf[b]
    if not (L and L[1] & 1):
        continue
    if v == L[0]:
        ok += 1
    else:
        nb_ += 1
        ex.append((b, round(bf32(v), 4), round(bf32(L[0]), 4)))
check(f"4. the replay heard: each Filter evaluation while its take plays = the lane's value ({ok} evaluations)",
      nb_ == 0 and ok > 50, ex[:3])
bad = []
for rc, t in [((0, 3), t) for t in POS4] + [(GRAN, 0x8F)]:
    evs = end[(0x100 + rc[0] * 4 + rc[1], t, 1)][6]
    rec = [evs[2 * i + 1] for i in range(len(evs) // 2)]
    for ps in range(1, (NB - 1) // T_END):                   # each whole replay pass (blocks T_END x ps + 2 ..)
        got = [CC["ints"][b][(rc, t)] for b in range(ps * T_END + 1, (ps + 1) * T_END)]
        seq = [v for i, v in enumerate(got) if i == 0 or got[i - 1] != v]
        want = [v for i, v in enumerate(rec) if i == 0 or rec[i - 1] != v]
        if seq != want:
            bad.append((rc, hex(t), ps, seq, want))
check(f"... each whole replay pass takes the engine's Start / Length / Loop Start / Loop End (and the Granular pad's Start) "
      f"through exactly the frames recorded, in their order; the settings stay the controller's last (the hand's)",
      not bad and all(CC["sets"][NB - 1][((0, 3), t)] == law(t, VALS[-1], amt < 0) for rc, t, _, _, _, amt in LANES
                      if rc in ((0, 3), GRAN)), bad[:2])

# ------------------------------------------------------------------------------------------------ 5. cost
ca, ka = CC["cnt"].get("aud", []), KN["cnt"].get("aud", [])
check(f"5. cost: LIVE REC's and ccabs.c's instructions in every audio block of the CC run = the KNOB run's "
      f"({sum(x[2] for x in ca)} LIVE REC instructions over {len(ca)} blocks; ccabs.c {sum(x[1] for x in ca)})",
      [x[1:] for x in ca] == [x[1:] for x in ka] and sum(x[1] for x in ca) == 0 and len(ca) >= NB,
      next(((x, y) for x, y in zip(ca, ka) if x != y), None))
g = CC["cnt"].get("gui", [])
movef = {b + d for b in MOVE_AT for d in (0, 2)} | {LATE}
quiet = [n for b, n in g if b not in movef and b < T_END]
moves = [n for b, n in g if b in movef]
nkeys = len(MOVED)
check(f"... ccabs.c per GUI frame during the take: no move max {max(quiet) if quiet else None} (ceiling "
      f"{90 + 30 * nkeys}: {nkeys} keys), a frame with the moves max {max(moves) if moves else None} (ceiling 3,000)",
      HAS_CCA and quiet and moves and max(quiet) <= 90 + 30 * nkeys and max(moves) <= 3000, (quiet[:4], moves[:4]))

# ------------------------------------------------------------------------------------------------ 6. bank 2 erased
nb2 = reap(J_NOB2)
check("6. bank 2 erased: the same project and CCs - no knob moves (2.6), the MIDI object on stock's vtable, no crash",
      not isinstance(nb2, Exception) and nb2["before"] == nb2["after"] and nb2["vt"] == MIDI_VT and not nb2["crashes"],
      nb2 if isinstance(nb2, Exception) else (nb2["before"], nb2["after"], hex(nb2["vt"]), nb2["crashes"][:2]))
check("no crash (runs CC and KNOB)", not CC["crashes"] and not KN["crashes"], (CC["crashes"][:2], KN["crashes"][:2]))
import hashlib  # noqa: E402
print(f"  digests: audio CC {hashlib.sha1(CC['aud']).hexdigest()[:12]} / KNOB {hashlib.sha1(KN['aud']).hexdigest()[:12]}, "
      f"takes {hashlib.sha1(repr(sorted(end.items())).encode()).hexdigest()[:12]}")
print(f"{time.time() - t0:.0f} s")
print("OK" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
