"""LIVE REC: what a take PLAYS is what the hand made, measured on the SOUND (src/liverec/liverec_eng.c, src/fx/fxsend.c,
fx34.c, envmod.c). Whole firmware under Unicorn (fwrig.Sim: boot, the GUI / disk / audio tasks, the real
loader), bank 2 live, flush-to-zero + default-NaN set before every audio block (as stock's reset sets them on the
unit, 0x080403e4), the transport kept running (stock's stop FUN_08069a94 held off), 250 BPM, the load's preroll
skipped (the play start moved: the position is exactly the case's in both runs).

Every case is a run WITH LIVE REC (LR) and a run of the same project WITHOUT it (HAND), forked from one boot with the
same load history, notes, knob turns, transport moves and reloads; in HAND the parameter is moved by hand along the
take's curve: before every block the knob's own source float (what a knob turn sets) holds the value the take plays in
that block (Pitch / Start / Length / Loop Start / Loop End have no knob entry in the sum: the source of a slot with the
same number, in the base project: Pitch the pad's Mod Wheel, the others a MIDI CC each - on a Sample or Granular pad, where
a CC moves the knob itself, another of stock's sources each, which still add: hand_src; no other cell reads it, checked;
FX 1 / FX 2: the pad's send gain stock mixes at; FX 3 / FX 4: fx34.c's gain). The curve: 2.6 takes, from the take itself
at the bar clock's position the tick reads (independent of the LR run); free takes and the cases, the LR run's lane
(with their own checks of when it plays). Recorded: every parameter of every pad that plays, also of a pad whose cells
are sends only. src/midi/ccabs.c (a CC slot moves its knob) runs in every case, as shipped. For each cell:
  (1) heard: FUN_0806fb30's sum (its store at 0x0806fbc6) on the object that SOUNDS (class A, Sample / Multi /
      Wavetable / Oscillator / Granular: every voice copy of the pad, idle ones that start a note included; class B,
      Clip / Slicer: both layers; the Slice knob: pad + 0xa90, summed by FUN_0806fb30 after every block, as stock sums
      it when it picks a slice) equals the lane's value in every evaluation of every block the lane plays, bit for bit;
  (2) the same evaluations (block, object, voice) give the same sums in LR and in HAND, every block;
  (3) the take plays at its time (2.6: the value of the bar clock's position, every block; free: its 8 values 12
      blocks apart, looping every 96 blocks; sends: stock's mix gets the take's gain, once a block);
  (4) the audio: every output byte of LR equals HAND's.
MATRIX (load path, src="lv..."): every pad kind x every target the engine sums for it: Sample, Multisample, Wavetable,
Oscillator, Granular x Filter, Res, Level, Pan, Attack, Decay, Release (gate mode: read only there), LFO Rate,
LFO Depth, Grain Speed, Pitch, Start, Length, Loop Start, Loop End, FX 1-4; Clip, Slicer x Filter, Res, Level, Pan,
Attack, Decay, Release, Pitch, FX 1-4, and the Slicer's Slice (0x4e); FX 1-4 at fader 30 %, and at fader 0 (Sample,
Slicer: the take mixed at its gain every block). 2.6 takes (0x10, 1 bar, 8 values 120 ticks apart); free takes (0x20,
96 blocks) on 16 cells when the build has them (lr_soft), else NOTE (not checked). Cells the engine never reads on a kind (no evaluation
while the take plays): NOTE, the audio check stands for them.
CASES (each its LR and HAND, the checks above, plus):
  X: on different pads at once: a knob turned by hand during the take (Sample Filter): the take yields within one block
     (the engine's tick runs before its message drain: the hand is heard from the block after the turn's), holds off
     until the take's next start, then plays again, never hand + take; Clear (Granular Level / Filter): the take empty
     from the next block, then no evaluation at 0.0 (the knob on every voice); the take's own slot written again
     (Multisample, Clip, as an Amount turn: stock's slot write): it plays in every block, the setup's included;
  cellmode Slicer -> Sample -> Slicer: the take heard on the cell's sounding object each time (sums, every block); the
     audio compared up to the switch back (after it a Sample voice cut by the switch differs below the LSB: NOTE);
  stop / play: while stopped no take plays (the knob alone on every voice); every take plays again from PLAY;
  steal: two pads take all 32 voices and let them go, then the LIVE REC pad plays on voices they owned: its take heard,
     their voices hear their own knob only;
  reload in the unit's order: the Projects screen's load (FUN_0809e160: stop-all, the 0x32 post, the file command),
     LIVE REC's load request answered by the audio task before the loader reads a take (lr_fileop, one block); after
     it every take plays and is heard (notes after the reload only: a voice sounding across a load is the load's own
     matter, research LOADLEAK);
  UI path: LIVE REC picked on the MOD page's Source row (slot 2), stock's REC press, the knob turned through stock's
     set handler FUN_0809fa50 (Sample Filter, Slicer Filter, Multisample Res, Sample Pitch, Sample Start), REC again:
     every lane records a take, it replays (heard), and the whole run equals the hand's turns repeated one take later
     (among them turns that land in the very block of a note-on of their pad: a take's knob message is handled where a
     hand's turn is, after the block's notes);
  L:free, L:sync: the UI path on the LFO page, seven pads (every kind) at once, each pad's own LFO on its Filter: Rate
     (0x09; L:sync: the synced list, 0x0a), the Clip's and the Slicer's Depth too, picked, recorded with the knobs turned, replayed: the rate each
     sounding voice's (Clip / Slicer: layer's) LFO runs at moves in the hand's blocks to the hand's values, every other sum
     and the audio are the hand's (stock works a rate out at a note's start and at a turn, FUN_0806ef50: a take's moves too);
  S:rec, S:switch, S:load, S:reload: Level on pads with Saturation (stock then plays the knob as the Saturation object's
     make-up gain, the knob's entry of Level's sum at 1.0: 0 dB). S:rec: every pad kind, an LFO on Level too (Trig on), the
     knob (the Oscillator pad: a MIDI CC) recorded through the UI path, Saturation turned, off and on again while it
     records and turned while it replays. S:switch: recorded with Saturation off on some pads, on on others; in the replay
     Saturation on, off, turned, in the blocks of the take's own moves too; a hand's turn with Saturation on, and off then
     on while the take is held off: it yields until its next start; STOP, PLAY, Saturation switched while stopped. S:load:
     free takes loaded (format 0x20), the LFO's Trig off: Clear, the takes' own slots written again, another slot of
     Level's written, the pad pasted onto another, the Slicer's cell mode. S:reload: the project loaded again while they
     play. The hand's run turns the knob by the app's own message at each move of the take (and back to the setting where the
     take stops): every sum and every output byte the same. S:26: 2.6's takes there: the take in the sum, the knob its
     make-up gain (the sum the take's value, bit for bit), as in 2.6;
  paste: free takes on a Sample pad (Filter, Res, FX 1) and a Slicer pad (Filter, Res), the Pads screen's COPY and PASTE
     (the app's messages 0x29 / 0x2a) onto two other pads while everything plays: each copy has a lane of its own within
     16 GUI frames and gives its original's value in every block (in phase, no PLAY in between); then the app's UNDO (0x11e,
     FUN_080988d4: a sequence's four patterns, the only thing stock undoes) after a sequence's CLR: the pads' slots, the
     lanes and the takes are as before it and play on; then Clear on both originals: the copies play on. The hand's run
     copies the pads without the slots, does the same UNDO, and moves both pads' knobs and faders along the lanes' values;
  show: knob takes (0x21) on Pitch, Start, Length, Loop Start and Loop End of a Sample pad: the pad page's Pos rows (Start,
     Length) and the Waveform screen's four knobs draw, in cyan, the very ints the engine's pad holds, at every draw;
     stopped, the settings;
  owner: the two takes of the owner's preset (its Slicer pad (1,0): Filter, Res; every recorded event, squeezed into
     one bar) on a Slicer pad;
  W: a take's slot set to another Source (stock's slot write path; W:ui, W:back: the pick itself, on the MOD page) - each of
     the 18 the list has, on a Sample, Slicer, Clip, Granular and Wavetable pad's Filter, LFO Rate and FX 1 and on the LFO's
     Depth, the takes playing and their notes sounding; also the synced Rate, 2.6's takes, the knob takes, Level with and
     without Saturation; while stopped, armed, recording (an old take playing on, a first take being made); then LIVE REC
     again, and MOD SEQ again. The other unit never had LIVE REC there: its slot holds VEL at Amount 0, its knob follows the
     take's curve up to the switch, then stands at its setting. From that very block every sum, the rate every sounding LFO
     runs at and every output byte are that unit's. The same for what ends a take otherwise: Clear, STOP, the hand taking
     over, the pad pasted over, the pad's mode changed (the takes play on; the knob takes' ints on both of the cell's
     objects); the take's own Amount turned; another slot of its parameter given CC, MOD SEQ, EXP1;
  E: the hand's turn (the app's own set message, as a knob, a touch or ccabs.c's controller sends it) onto the very value the
     take plays there, on every destination a take writes itself (Pitch, Start, Length, Loop Start, Loop End; Level with
     Saturation) and on some of the sum's (Slice, Filter, Pan), on Sample, Granular, Slicer and Clip pads: the take yields from
     the next block to its next start, or just after PLAY plays on against that hand; STOP, Clear, another Source, in the
     turn's own block or the next: the engine's word and the audio are the setting's; REC: the turn is recorded at its place.
     Also the takes' own Amount turned with Saturation on, and Saturation off, then STOP, on both layers of a Clip / Slicer;
  G: FX 1-4 on Sample, Clip and Slicer pads that play notes with gaps (stock mixes no send of a silent pad), and on a pad whose
     faders are at 0: the faders turned at random blocks, pads silent and sounding, REC pressed while they are silent
     (G:silent) and while they sound (G:sounding); then notes at other places of the loop: each send is mixed at the very
     fader the hand held there (read from the engine in every block of the take); a fader nobody moved makes no take; an
     overdub of the Filter leaves the sends' takes bit for bit; a fader moved again in it while its pad is silent is a take of
     its own. The hand's run: the faders held at those gains: every sum and every output byte the same;
  envmod: ENV / LFO 2 / LFO 3 on a Slicer's Slice knob (envmod.c): attached to pad + 0xa90, its sum = stock's float32
     sum (+0, one fused multiply-add per slot in order, the bounds) in every evaluation; LFO 2 on the Filter the same
     (2.6's path); bank 2 erased (a boot of its own): nothing on the Slice knob, as 2.6.
Environment: LRSND_JOBS (children at a time, default 4), LRSND_ONLY (case names or their first letter: M, F, C),
LRSND_PRESET (default ~/CYBERBOX-presets/peak1/preset.xml; missing: NOTE), LRSND_DUMP (a pickle of every run).
NOT here: the screens (test_liverec_ui.py), the take engine's timing model (test_liverec.py, test_lrfree.py), the file
format (test_liverec_xml.py), the owner's preset played by its own sequences (it does not start its Slicer in this rig),
how it sounds on the unit.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import pickle
import random
import re
import struct
import time

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_S0, UC_ARM_REG_SP)

import fwrig  # noqa: E402

T0 = time.time()
JOBS = max(1, int(os.environ.get("LRSND_JOBS", "4")))
ONLY = set(os.environ.get("LRSND_ONLY", "").split(",")) - {""}
PRESET = os.path.expanduser(os.environ.get("LRSND_PRESET", "~/CYBERBOX-presets/peak1/preset.xml"))
FAILS, NOTES = [], []


def log(*a):
    print(*a, flush=True)


def check(name, ok, detail=""):
    log(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        FAILS.append(name)


def note(msg):
    log("NOTE " + msg)
    NOTES.append(msg)


# ------------------------------------------------------------------------------------------------ firmware facts
CLK = 0x24037038              # the engine (its clock): +0 sample count, +0x10 the play start's sample, +0x30 position
TRANSPORT_STOP = 0x08069A94   # (ticks), +0x38 playing, +0x143 REC
SUM_STORE = 0x0806FBC6        # FUN_0806fb30: vstr s0, [r0, #0x30] (r0 = the parameter object, s0 = its clamped sum)
EVAL = 0x0806FB30             # FUN_0806fb30: a parameter object's sum
SET_PARAM, TAG_REF, TAG_MSG = 0x0809FA50, 0x080EAF38, 0x080CFBA4
SET_SCREEN, PROJ_LOAD, SLOT_WRITE, CELL_OF = 0x0809EAEC, 0x0809E160, 0x0809A5AC, 0x0809A474
SLOT_PUT, REC_BTN, FW_MIX = 0x08094A98, 0x080524CD, 0x0804DB4C
PAD_STEP, A_OFF, VOICE, NVOICE = 0x1390, 0xDC0, 0x540, 32
GUI_PTR, MODV = 0x24002E6C, 0x83F58          # the MOD page view (test_seqpage.py's Unit)
L_COUNT, L_ROW, L_SEL, ROW, ROW_ID = 0x9868, 0x986C, 0x9884, 0x328, 0x40C
SPT = 12                                     # samples per tick at 250 BPM (960 ticks a beat)
BAR = 3840
SCR = fwrig.SCRATCH
# the class A pad's parameter objects (the pad's at + off + 4, a voice's copy at voice + off: FUN_0805623c's map)
TA = {0x04: 0x150, 0x09: 0x47C, 0x0B: 0x448, 0x11: 0x334, 0x3C: 0x388, 0x3E: 0x3BC, 0x40: 0x3F0, 0x5C: 0x288,
      0x5D: 0x2BC, 0x62: 0x184, 0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254, 0xC8: 0x2F8, 0x0A: 0x4B0}
# class B: the first layer's (the second at + 0x410); the Slice knob is one object (stock's 0x080672a0 / 0x08067586)
TB = {0x04: 0x2B8, 0x11: 0x484, 0x3C: 0x514, 0x3E: 0x548, 0x40: 0x57C, 0x5C: 0x2F4, 0x62: 0x26C, 0xC8: 0x448,
      0x09: 0x608, 0x0A: 0x63C, 0x0B: 0x5D4}   # (the LFO's three: where stock attaches a CC, FUN_08063ddc 0x08063f26..)
RATES = (0x09, 0x0A)                         # the LFO's Rate, free and synced: summed at a note's start and at a turn only
SLICE, SLICE_OBJ = 0x4E, 0xA90
SENDS = (0xD9, 0xDA, 0x14E, 0x14F)
# the knob ints of the no-knob targets (stock's event 0x39 writes them: class A @0x0805a16c's table, class B FUN_08067648)
KNOB_A = {0x5C: 0x120, 0x8F: 0xF8, 0x90: 0x104, 0x91: 0xFC, 0x92: 0x100}
KNOB_B = {0x5C: 0xA80}
KF_A, KF_B = {**KNOB_A, 0x04: 0x570}, {**KNOB_B, 0x04: 0xB9C}   # and the Saturation object's dB, which Level's writes (0x0805af0a, 0x08067c84)
NAME = {0xC8: "dualfilcutoff", 0x11: "res", 0x04: "gaindb", 0x62: "panpos", 0x5C: "pitch", 0x3C: "envattack",
        0x3E: "envdecay", 0x40: "envrel", 0x09: "lforate", 0x0A: "lforatebeatsync", 0x0B: "lfoamount", 0x8F: "samstart", 0x90: "samlen",
        0x91: "loopstart", 0x92: "loopend", 0x5D: "grainreadspeed", 0x4E: "actslice", 0xD9: "fx1send",
        0xDA: "fx2send", 0x14E: "fx3send", 0x14F: "fx4send"}
SHORT = {0xC8: "Filter", 0x11: "Res", 0x04: "Level", 0x62: "Pan", 0x5C: "Pitch", 0x3C: "Attack", 0x3E: "Decay",
         0x40: "Release", 0x09: "LFORate", 0x0A: "LFORateSync", 0x0B: "LFODepth", 0x8F: "Start", 0x90: "Length", 0x91: "LoopStart",
         0x92: "LoopEnd", 0x5D: "GrainSpeed", 0x4E: "Slice", 0xD9: "FX1", 0xDA: "FX2", 0x14E: "FX3", 0x14F: "FX4"}
NOKNOB = {0x5C, 0x8F, 0x90, 0x91, 0x92}      # no knob entry in the sum (the knob is an int of the object): hand = CC
A_KNOB = [0xC8, 0x11, 0x04, 0x62, 0x3C, 0x3E, 0x40, 0x09, 0x0B, 0x5D]
A_NK = [0x5C, 0x8F, 0x90, 0x91, 0x92]
B_ALL = [0xC8, 0x11, 0x04, 0x62, 0x3C, 0x3E, 0x40, 0x5C, 0x0B]
SLOT = 1                                     # every LIVE REC / CC slot here (slot 0 of Level holds the template's
# velocity on Sample pads: kept, the same in both runs)
U = [0.15, 0.65, 0.9, 0.3, 0.75, 0.2, 0.85, 0.4]
BI = [-0.8, -0.4, 0.3, 0.6, -0.2, 0.9, -0.6, 0.45]
VALS = {0xC8: BI, 0x62: BI, 0x11: U, 0x3C: U, 0x3E: U, 0x40: U, 0x09: U, 0x0B: U, 0x5D: U,
        0x04: [0.5, 0.9, 1.1, 0.7, 0.95, 0.6, 1.15, 0.8], 0x5C: [-0.5, 0.25, 1.0, -1.0, 0.5, -0.25, 0.75, 0.1],
        0x8F: [0.1, 0.2, 0.3, 0.05, 0.25, 0.15, 0.35, 0.02], 0x91: [0.1, 0.2, 0.3, 0.05, 0.25, 0.15, 0.35, 0.02],
        0x90: [-0.1, -0.2, -0.3, -0.05, -0.25, -0.15, -0.35, -0.02],
        0x92: [-0.1, -0.2, -0.3, -0.05, -0.25, -0.15, -0.35, -0.02],
        0x4E: [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8], 0xD9: U, 0xDA: U, 0x14E: U, 0x14F: U}
f32b = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]   # noqa: E731
bf32 = lambda u: struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]   # noqa: E731

# ------------------------------------------------------------------------------------------------ takes (preset.xml)
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def varint(v):
    o = []
    while v >= 0x80:
        o.append((v & 0x7F) | 0x80)
        v >>= 7
    return o + [v]


def take_name(raw):
    raw = list(raw) + [sum(raw) & 0xFF, (sum(raw) >> 8) & 0xFF]
    out, acc, nb = [], 0, 0
    for byte in raw:
        acc, nb = acc << 8 | byte, nb + 8
        while nb >= 6:
            nb -= 6
            out.append(B64[(acc >> nb) & 63])
    if nb:
        out.append(B64[(acc << (6 - nb)) & 63])
    t = "".join(out)
    return "lv" + "&apos;".join(t[i:i + 448] for i in range(0, len(t), 448))


def events(ev):
    raw, pp, pb = [], 0, 0
    for p, h in ev:
        b = f32b(h)
        d = (b - pb) & 0xFFFFFFFF
        d = d - (1 << 32) if d >= 1 << 31 else d
        raw += varint(p - pp) + varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
        pp, pb = p, b
    return raw


def take10(tid):
    """2.6's format: 1 loop of the bar clock (16), L 3840, start 0, 8 values 120 ticks apart"""
    ev = [(120 * i, h) for i, h in enumerate(VALS[tid])]
    return take_name([0x11, 16] + varint(BAR) + varint(0) + varint(len(ev)) + events(ev))


def take20(tid):
    """2.7's free format: mbind 16, mfrac 0, T 96 blocks, 8 values 12 blocks apart"""
    ev = [(12 * i, h) for i, h in enumerate(VALS[tid])]
    return take_name([0x20, 16] + varint(0) + varint(96) + varint(len(ev)) + events(ev))


INTS = {0x5C: [-5000, 2500, 10000, -10000, 5000, -2500, 7500, 1000],
        0x8F: [1001, 2003, 3007, 511, 2511, 1511, 3511, 211], 0x90: [23011, 21013, 23517, 21519, 20021, 23823, 22525, 20527],
        0x91: [531, 1533, 2537, 839, 3041, 1243, 2247, 449], 0x92: [22551, 21553, 20557, 23259, 19061, 22863, 21867, 23669]}


def take21(tid):
    """2.7's knob take: as take20, its events the knob's own ints"""
    raw, pp, pb = [0x21, 16] + varint(0) + varint(96) + varint(8), 0, 0
    for i, v in enumerate(INTS[tid]):
        d = (v - pb + (1 << 31)) % (1 << 32) - (1 << 31)
        raw += varint(12 * i - pp) + varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
        pp, pb = 12 * i, v
    return take_name(raw)


# ------------------------------------------------------------------------------------------------ the project
def pidx(rc):
    return rc[0] * 4 + rc[1]


FRS = 24000
FILES = {"s.wav": fwrig.wav16(FRS, seed=3), "m1.wav": fwrig.wav16(FRS, seed=11), "m2.wav": fwrig.wav16(FRS, seed=12)}
# (row, col): kind; F0: its four sends at 0; E: ENV / LFO 2 / LFO 3 on its Slice knob (envmod.c)
PADS = {(0, 0): "Sample", (0, 1): "Multi", (0, 2): "Clip", (0, 3): "Slicer", (1, 0): "Wavetable",
        (1, 1): "Oscillator", (1, 2): "Granular", (1, 3): "Sample", (2, 0): "Sample", (2, 1): "Slicer",
        (2, 2): "Slicer"}
F0 = {(2, 0), (2, 1)}
POLY16 = {(1, 3), (2, 0)}
EPAD = (2, 2)
CLASS_B = {"Clip", "Slicer"}
KNOB = {"dualfilcutoff": -300, "res": 500, "envattack": 100, "envdecay": 300, "envsus": 500, "envrel": 200}
ENV_SLOTS = [("actslice", "env1", 0, 500), ("actslice", "lfo2", 1, 300), ("actslice", "lfo3", 2, -200),
             ("dualfilcutoff", "lfo2", 0, 400)]
CC0 = 20                                     # MIDI CC numbers of the hand's CC slots (one per cell)
NK_CELLS = [(rc, t) for rc, k in sorted(PADS.items()) if rc != EPAD
            for t in (A_NK if k not in CLASS_B else [0x5C])]
CCNUM = {cell: CC0 + i for i, cell in enumerate(NK_CELLS)}


# a Sample or Granular pad's Start / Loop Start / Loop End: its own pitch bend, MIDI Pan and MIDI Vol (one float a pad each;
# its MIDI In is None: no controller reaches them, ccabs.c moves no knob for them); Length: one of the engine's sources mod5
# .. mod8 a pad (codes 0x13 .. 0x16, FUN_080519e0: nothing here triggers them, a value written there stays)
ADD_SRC = {0x8F: "pitchbend", 0x91: "midipan", 0x92: "midivol"}
CC_MOVES = ("Sample", "Granular")
LEN_SRC = {rc: f"mod{5 + i}" for i, rc in enumerate(rc for kind in CC_MOVES for rc, k in sorted(PADS.items()) if k == kind)}


def hand_src(rc, t):
    """the source of the hand's slot on a no-knob cell: Pitch the pad's own Mod Wheel (2.7's ccabs.c moves the knob for
    a CC slot on Pitch and gives every such slot one shared entry that reads 0: a value written there would reach every
    pad's Pitch); a Sample or Granular pad's Start / Length / Loop Start / Loop End, moved by a CC too, another of stock's
    sources each, which still adds; the others (a CC adds there) a MIDI CC of their own"""
    if t != 0x5C and PADS[rc] in CC_MOVES:
        return f'src="{ADD_SRC.get(t) or LEN_SRC[rc]}"'
    return 'src="modwheel"' if t == 0x5C else f'src="midicc" mchan="0" ccnum="{CCNUM[(rc, t)]}"'


def project(booted, lanes=(), fmt=0x10, extra=None, cc=True, more=()):
    """booted with PADS set up; lanes: (rc, tid) each a LIVE REC slot (slot 1, Amount 100 %) with a take of fmt
    (0x10 / 0x20 / 0x21; 0: an LREC slot with no take ("lv")); every no-knob cell not in lanes: the hand's slot (cc); more: settings every pad gets"""
    x = booted
    SL = "<slices>" + "".join(f'<slice pos="{k * FRS // 16}"/>' for k in range(16)) + "</slices>"
    zones = []
    lanes = set(lanes)
    for (r, c), kind in PADS.items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>'
                      rf'\n( *)<slices/>', x)
        prm, ind = m.group(2), m.group(1)
        send = "0" if (r, c) in F0 else "300"
        sets = list(KNOB.items()) + [("fx1send", send), ("fx2send", send)]
        if kind in CLASS_B:
            sets += [("cellmode", 1 if kind == "Clip" else 2), ("deftemplate", 0),
                     ("quantsize", 3 if kind == "Clip" else 0), ("beatcount", 4 if kind == "Clip" else 0)]
        else:
            sets += [("samtrigtype", 1)]                       # gate: the Release is read
        if kind == "Granular":
            sets += [("cellmode", 3)]
        if (r, c) in POLY16:
            sets += [("polymode", 5)]                         # 16 voices (the steal case's owners of the pool)
        for k, v in sets:
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            assert n == 1, k
        for k, v in more:
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            prm = prm if n else f'{k}="{v}" ' + prm
        ms = ""
        for t in sorted({t for (rc, t) in lanes if rc == (r, c)}):
            src = take10(t) if fmt == 0x10 else take20(t) if fmt == 0x20 else take21(t) if fmt == 0x21 else "lv"
            ms += f'{ind}<modsource dest="{NAME[t]}" src="{src}" slot="{SLOT}" amount="1000"/>\n'
        if cc:
            for (rc, t) in NK_CELLS:
                if rc == (r, c) and (rc, t) not in lanes:
                    ms += f'{ind}<modsource dest="{NAME[t]}" {hand_src(rc, t)} slot="{SLOT}" amount="1000"/>\n'
        if (r, c) == EPAD:
            ms += "".join(f'{ind}<modsource dest="{d}" src="{s_}" slot="{k}" amount="{a}"/>\n'
                          for d, s_, k, a in ENV_SLOTS)
        if extra and (r, c) in extra:
            ms += extra[(r, c)]
        if kind in ("Wavetable", "Oscillator"):
            ex = 'wtwave="1" wtdecay="24" ' if kind == "Wavetable" else 'oscshape="1" wtdecay="24" '
            new = (f'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n'
                   f'{ind}<params {ex}{prm}/>\n{ms}{m.group(3)}<slices/>')
        else:
            ex = 'multisammode="1" ' if kind == "Multi" else 'slicersync="0" ' if kind in CLASS_B else ""
            if kind == "Multi":
                zones += [(r, c, 48 + 24 * j, j + 1) for j in range(2)]
            new = (f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\s.wav" type="sample">\n'
                   f'{ind}<params {ex}{prm}/>\n{ms}{m.group(3)}{SL if kind == "Slicer" else "<slices/>"}')
        x = x.replace(m.group(0), new)
    z = "".join(f'        <cell row="{i}" filename="\\\\Kit\\\\m{f}.wav" type="asset">\n'
                f'            <params asssrcrow="{r}" asssrccol="{c}" rootnote="{root}"/>\n        </cell>\n'
                for i, (r, c, root, f) in enumerate(zones))
    assert '        <cell type="song">' in x and 'globtempo="120"' in x
    x = x.replace('        <cell type="song">', z + '        <cell type="song">', 1).replace('globtempo="120"',
                                                                                         'globtempo="250"')
    return x.encode()


# ------------------------------------------------------------------------------------------------ boot
s = fwrig.Sim(fwrig.IMAGE, True, FILES)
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
sym = lambda n: e.sym[n] & ~1                # noqa: E731
NEW = "lr_soft" in e.sym                     # 2.7's free takes
check("bank 2 live", s.call(sym("b2_live"))[1] == 1)
BOOTED = s.save_project()[2].decode()
s.settle(5)
e.stub(TRANSPORT_STOP)
uc.ctl_flush_tb()
assert s.bus() == CLK, hex(s.bus())
LR_ROW = int(re.search(r"#define LR_ROW +(\d+)u", open("src/liverec/liverec.h").read()).group(1))
J3 = s.call(sym("j3_block"))[1] & 0xFFFFFFFF
_j3txt = open("src/core/j3.h").read()
_j3defs = dict(re.findall(r"#define (J3_\w+) +(\([^\n/]*\)|0x[0-9a-fA-F]+u?|\d+u?)", _j3txt))


def j3off(name):
    v = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", _j3defs[name])
    return eval(re.sub(r"J3_\w+", lambda m: str(j3off(m.group(0))), v))


F34 = J3 + j3off("J3_FX34")                  # fx34.c's struct fx34: magic, mask, g[2][16]
ST = s.call(sym("lr_state"))[1] & 0xFFFFFFFF
# insert.c's bank, set[q].fx34 (insert.h INS_FX34_AT): a pad that sends to FX 3 / FX 4 is mixed in a buffer of its own
# (fx34.c own_buffers, with the mask, every GUI frame from the faders)
OWN_BUF = lambda q: w32(0x38800F70) + 0x56800 + 0xB000 + 8 + 76 * q + 3   # noqa: E731
pos = lambda: struct.unpack("<q", bytes(uc.mem_read(CLK + 0x30, 8)))[0]   # noqa: E731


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


def tcall(fn, *args):
    """fn on the GUI task's own stack below its frame, the other tasks run when it waits"""
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
    for i, v in enumerate(args[4:]):                        # the rest of them on the stack
        uc.mem_write(uc.reg_read(UC_ARM_REG_SP) + 4 * i, (v & 0xFFFFFFFF).to_bytes(4, "little"))
    uc.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
    pc, skip = fn, False
    for _ in range(400):
        s.running, s.yielded, s.skip_yield = "gui", False, skip
        uc.emu_start(pc | 1, fwrig.RET, count=80_000_000)
        s.running = None
        pc = uc.reg_read(UC_ARM_REG_PC)
        if not s.yielded:
            break
        ctx = uc.context_save()
        assert s.audio_block() and s.disk_step(), s.b.crashes
        uc.context_restore(ctx)
        skip = True
    assert pc == fwrig.RET, (hex(fn), hex(pc))
    r = uc.reg_read(UC_ARM_REG_R0)
    uc.context_restore(saved)
    return r & 0xFFFFFFFF


def knob_set(rc, pid, v):
    """a knob turn: stock's set handler (message 0x6e), as the pad page's knob sends it"""
    uc.mem_write(SCR + 0x800, struct.pack("<IHH", TAG_REF, rc[0] << 4 | rc[1], 0))
    tcall(SET_PARAM, fwrig.APP, SCR + 0x800, pid, v)


def fx34_sends(v):
    for rc in PADS:
        for k in range(2):
            s.call(sym("fx34_send_set"), pidx(rc), k, 0 if rc in F0 else v)


def load(xml, how="req", unit_order=False):
    """the project: 'req' = the file command (fwrig request_load), 'screen' = the Projects screen's own load
    (FUN_0809e160: stop-all, the 0x32 post, the file command). unit_order: LIVE REC's load request seen by the disk
    task (lr_fileop) and answered by the audio task before the loader runs (on the unit the audio task preempts the
    disk task long before the loader reads its first take; here the disk task would run both in one pass)"""
    if how == "req":
        assert s.request_load(xml)[0], s.b.crashes
    else:
        s.card.files["preset.xml"] = xml
        uc.mem_write(SCR + 0x400, b"Boot\0")
        assert s.call(PROJ_LOAD, fwrig.APP, SCR + 0x400, on="gui")[0], s.b.crashes
    if unit_order:
        if "lr_fileop" in e.sym:
            assert s.call(sym("lr_fileop"), fwrig.DISK_OBJ, on="disk")[0]
        assert s.audio_block()
    assert s.step(gui=True), s.b.crashes
    assert s.step(gui=True), s.b.crashes


def align(p0):
    """the play start moved so the position is p0 now (the preroll a load starts with skipped): position = (sample
    count - the play start's sample) / 12 + the start position (+8), at 250 BPM"""
    smp, base = struct.unpack("<qq", bytes(uc.mem_read(CLK, 16)))
    uc.mem_write(CLK + 0x10, struct.pack("<q", smp - (p0 - base) * SPT))
    uc.mem_write(CLK + 0x30, struct.pack("<q", p0))     # what the next block's tick reads as "now" (the last block's)


def lanes_now():
    """{(owner, target, slot): (k, value bits, ui, take, gen)} of the bound lanes"""
    pool = w32(ST)
    out = {}
    if not pool or w32(pool) != 0x4C525031:
        return out
    for k in range(16):
        L = pool + 32 + k * 128
        if e.r8(L + 9):
            out[(r16(L + 12), r16(L + 14), e.r8(L + 10))] = (k, w32(L + 4), e.r8(L + 19), e.r8(L + 16), e.r8(L + 8),
                                                             w32(L + 20), e.r8(L + 17))
    return out


def lane_code(info):
    return 0x2000 | (info[4] & 0x7F) << 6 | info[0]


# ------------------------------------------------------------------------------------------------ hooks
H = {"b": -1, "on": False, "watch": {}, "apad": {}, "aoff": set(), "pool": 0, "sums": [], "mix": [], "ctx": []}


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


def h_fxs(u, a, sz, d):                       # fxsend.c fxs_mix(bus, src, pad, gp, gain): stock's send site
    pad, gp = u.reg_read(UC_ARM_REG_R2) & 0xFFFFFFFF, u.reg_read(UC_ARM_REG_R3) & 0xFFFFFFFF
    H["ctx"], H["open"] = [(pad, 0 if gp - pad in (0x558, 0xB84) else 1)], False   # FX 1 / FX 2: the gain's place in the pad


def h_open(u, a, sz, d):                      # fxsend.c fxs_open12(src, pad, class_b, z): sends at fader 0 (2.7)
    pad, z = u.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF, u.reg_read(UC_ARM_REG_R3) & 3
    H["ctx"], H["open"] = [(pad, k) for k in (0, 1) if z >> k & 1], True


OPEN12 = (0, 0)
if "fxs_open12" in e.sym:
    OPEN12 = (sym("fxs_open12"), min(a & ~1 for a in e.sym.values() if a & ~1 > sym("fxs_open12")))


def h_mix(u, a, sz, d):                       # FUN_0804db4c(bus, src, gain): the next of the sends just named
    if H["on"] and H["ctx"] and (not H["open"] or OPEN12[0] <= u.reg_read(UC_ARM_REG_LR) & 0xFFFFFFFE < OPEN12[1]):
        pad, k = H["ctx"].pop(0)             # (a send fxs_open12 left closed: no mix, and the next one is not its)
        H["mix"].append((H["b"], pad, k, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))


def h_step(u, a, sz, d):                      # FUN_0806ef50 @0x0806ef76: the synced Rate's sum to the nearest step
    if H["on"]:                               # (FUN_0806fbd8, s0), its object in the LFO's settings (r4 + 4) + 0x8c
        p = w32((u.reg_read(UC_ARM_REG_R4) & 0xFFFFFFFF) + 4) + 0x8C
        k = H["watch"].get(p)
        if k is None and H["pool"] <= p < H["pool"] + NVOICE * VOICE:
            v, off = divmod(p - H["pool"], VOICE)
            rc = H["apad"].get(w32(H["pool"] + v * VOICE + 4))
            k = ("A", rc, off, v) if off in H["aoff"] and rc is not None else None
        if k is not None:
            H["sums"].append((H["b"], k, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF))


uc.hook_add(UC_HOOK_CODE, h_step, begin=0x0806EF76, end=0x0806EF76)
uc.hook_add(UC_HOOK_CODE, h_sum, begin=SUM_STORE, end=SUM_STORE)
uc.hook_add(UC_HOOK_CODE, h_mix, begin=FW_MIX, end=FW_MIX)
uc.hook_add(UC_HOOK_CODE, h_fxs, begin=sym("fxs_mix"), end=sym("fxs_mix"))
if "fxs_open12" in e.sym:
    uc.hook_add(UC_HOOK_CODE, h_open, begin=sym("fxs_open12"), end=sym("fxs_open12"))


def watch(cells, played):
    """the objects to record: cells (rc, tid), and every parameter of the pads played (rc), also of a pad whose cells
    are sends only; class A pads: every voice copy of theirs (by the voice's pad id when it is evaluated); class B: both
    layers, the Slice object"""
    H["watch"], H["apad"], H["aoff"] = {}, {}, set()
    H["pool"] = w32(pada((0, 0)) + 0x24)
    every = [(rc, t) for rc in played for t in sorted(set(TB) | {SLICE} if PADS[rc] in CLASS_B else set(TA))]
    for rc, t in list(cells) + every:
        if t in SENDS:
            continue
        H["apad"][w32(pada(rc) + 0x18)] = rc
        if t in TA:
            H["aoff"].add(TA[t])
        if t == SLICE:
            H["watch"][padb(rc) + SLICE_OBJ] = ("B", rc, SLICE_OBJ, 0)
        elif t in TB:
            for ly in (0, 1):
                H["watch"][padb(rc) + TB[t] + ly * 0x410] = ("B", rc, TB[t], ly)


# ------------------------------------------------------------------------------------------------ one run
def src_sites(rc, t):
    """the source floats (+4) a cell's sum reads, on both of its objects: its knob's entry, or, with no knob entry in
    the sum, the hand's slot's (entry slot + 1)"""
    out = []
    if t == SLICE:
        out.append(w32(padb(rc) + SLICE_OBJ) + 4)
    else:
        ent = 8 * (SLOT + 1) if t in NOKNOB else 0
        if t in TA:
            out.append(w32(pada(rc) + TA[t] + 4 + ent) + 4)
        if t in TB:
            out += [w32(padb(rc) + TB[t] + ly * 0x410 + ent) + 4 for ly in (0, 1)]
    return sorted(set(a for a in out if a > 0x1000))


SRC_CELLS = [(rc, t) for rc, k in sorted(PADS.items()) for t in sorted(TB if k in CLASS_B else TA)] + \
            [(rc, SLICE) for rc, k in sorted(PADS.items()) if k == "Slicer"]


def poke_sites(rc, t):
    """where the hand's value goes for cell (rc, t): [(address, kind)], kind 'src' = a source object's float (+4: what
    a knob turn sets), 'f' = the send gain stock mixes at, 'g34' = fx34.c's send gain (with its mask bit
    and the pad's own mix buffer). Both of a
    cell's objects (A and B: a cellmode change makes the other one sound)"""
    kind = PADS[rc]
    if t in (0xD9, 0xDA):
        return [(a + 4 * (t - 0xD9), "f") for a in (padb(rc) + 0xB84, pada(rc) + 0x558)[::1 if kind in CLASS_B else -1]]
    if t in (0x14E, 0x14F):
        return [(F34 + 8 + ((t - 0x14E) * 16 + pidx(rc)) * 4, "g34")]
    out = src_sites(rc, t)
    assert out, (rc, hex(t))
    for c2 in SRC_CELLS:                       # a value written there reaches this cell's sum alone
        both = set(out) & set(src_sites(*c2)) if c2 != (rc, t) else None
        assert not both, ("the hand's source is shared", (rc, hex(t)), (c2[0], hex(c2[1])), [hex(a) for a in both])
    return [(a, "src") for a in out]


def notes(b, play):
    for i, (rc, mode) in enumerate(play):
        r, c = rc
        if callable(mode):
            mode(b, r, c)
        elif mode == "hold":
            if b == 0:
                s.pad_msg(0x42, r, c, 60, 100)
        elif mode == "fill":                         # 16 notes at once (polymode 16), all let go at block 20
            if b < 16:
                s.pad_msg(0x42, r, c, 40 + b, 100)
            elif b == 20:
                for k in range(16):
                    s.pad_msg(0x43, r, c, 40 + k, 0)
        elif mode == "late":                         # from block 100, once every voice is owned by another pad
            if b >= 100 and (b - 100) % 12 == 0:
                s.pad_msg(0x42, r, c, 60 + (b - 100) // 12 % 5, 100)
            if b >= 100 and (b - 100) % 12 == 8:
                s.pad_msg(0x43, r, c, 60 + (b - 100) // 12 % 5, 0)
        elif mode == "seq":
            if (b - 3 * i) % 24 == 0:
                s.pad_msg(0x42, r, c, 60, 100)
            if (b - 3 * i) % 24 == 18:
                s.pad_msg(0x43, r, c, 60, 0)


def run(sp, hand=None):
    """one case from the current state. sp: load (bytes) / how / unit, warm (steps), p0 (None: as it is), nb, cells
    [(rc, t)], play [(rc, mode)], acts {b: [callable]} (before block b), gui (a GUI frame every n blocks), fx34.
    hand: {cell: {b: value bits or None}} or a callable (cell, b, the position the tick reads) -> the hand's run: before
    every block the cell's sites hold the value (None: the knob's own, as the hand left it). An act with .follow: the
    audio blocks that run inside its GUI calls are part of the case too (LR: their lanes kept; HAND: moved by them)"""
    if sp.get("load"):
        load(sp["load"], sp.get("how", "req"), sp.get("unit", False))
        for k in range(8):                     # the load's completion first (it resets FX 3 / FX 4's sends)
            assert s.step(gui=True), s.b.crashes
        if sp.get("fx34", True):
            fx34_sends(300)
    for k in range(sp.get("warm", 24)):
        assert s.step(gui=True), s.b.crashes
    watch(sp["cells"], [rc for rc, _ in sp["play"]])
    slices = sorted({rc for rc, t_ in sp["cells"] if t_ == SLICE})
    if sp.get("p0") is not None:
        align(sp["p0"])
    pokes, saved, last, playing = {}, {}, {}, {}
    if hand is not None:
        for cell in (sp["cells"] if callable(hand) else hand):
            pokes[cell] = poke_sites(*cell)
            playing[cell] = False
    rows, aud, act29, posl, phase, kfs, hrows = [], [], [], [], [], [], []
    hidden = 0

    def poke(cell, sites, v):
        cur = [bytes(uc.mem_read(a, 4)) for a, k in sites]
        if playing[cell]:                      # written since the last block by something else (a knob turn, the
            for i in range(len(sites)):        # GUI's FX 3 / FX 4 gains, a load): the hand's own value now
                if cur[i] != last[cell]:
                    saved[cell][i] = cur[i]
        else:
            saved[cell] = cur
        if v is not None:
            last[cell] = struct.pack("<I", v)
            for a, k in sites:
                uc.mem_write(a, last[cell])
                if k == "g34":                 # the fader up from 0: the mask and the pad's own buffer, as the GUI does
                    e.w32(F34 + 4, w32(F34 + 4) | 1 << ((a - F34 - 8) // 4))
                    uc.mem_write(OWN_BUF((a - F34 - 8) // 4 % 16), b"\x01")
        elif playing[cell]:
            for (a, k), old in zip(sites, saved[cell]):
                uc.mem_write(a, old)
        playing[cell] = v is not None
    ab = s.audio_block

    def followed(count=400_000_000):
        if hand is not None and not callable(hand):
            for cell, sites in pokes.items():
                poke(cell, sites, hand[cell].get(("h", len(hrows))))
        ok = ab(count)
        hrows.append(lanes_now())
        return ok
    H["sums"], H["mix"], H["on"] = [], [], True
    for b in range(sp["nb"]):
        H["b"] = b
        b0 = s.blocks
        H["on"] = False                        # (an act's own blocks: not recorded)
        for fn in sp.get("acts", {}).get(b, []):
            s.audio_block = followed if getattr(fn, "follow", False) else ab
            fn()
            s.audio_block = ab
            if getattr(fn, "reloads", False):
                pokes = {cell: poke_sites(*cell) for cell in pokes}
        H["on"] = True
        hidden += s.blocks - b0
        pprev = pos()
        for cell, sites in pokes.items():
            poke(cell, sites, hand(cell, b, pprev) if callable(hand) else hand[cell].get(b))
        notes(b, sp["play"])
        assert s.step(gui=(b % sp.get("gui", 2) == 0)), s.b.crashes[-3:]
        aud.append(s.out())
        for rc in slices:                      # the Slice knob's sum, as the engine computes it (FUN_0806fb30)
            s.call(EVAL, padb(rc) + SLICE_OBJ, on="audio")
        rows.append(lanes_now())
        posl.append(pprev)
        phase.append(e.r8(ST + 8))
        act29.append({rc: (e.r8(pada(rc) + 0x29), e.r8(padb(rc) + 0x29)) for rc, _ in sp["play"]})
        kfs.append({(rc, t): (e.r32(pada(rc) + KF_A[t]) if t in KF_A else None,
                              e.r32(padb(rc) + KF_B[t]) if t in KF_B else None)
                    for rc, t in sp.get("knobs", ())})   # the knob ints the block rendered with
    H["on"] = False
    return dict(rows=rows, aud=b"".join(aud), sums=H["sums"], mix=H["mix"], act=act29, pos=posl, phase=phase,
                hidden=hidden, hrows=hrows, padb={rc: padb(rc) for rc in PADS}, kf=kfs)


def _child(fn, wfd):
    try:
        res = ("ok", fn())
    except BaseException as ex:  # noqa: BLE001
        import traceback
        res = ("error", traceback.format_exc() + repr(ex))
    with os.fdopen(wfd, "wb") as f:
        f.write(pickle.dumps(res))
    os._exit(0)


def forked(fn):
    """fn() in a child process from this exact state; its result back"""
    sys.stdout.flush()
    rfd, wfd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(rfd)
        _child(fn, wfd)
    os.close(wfd)
    with os.fdopen(rfd, "rb") as f:
        data = f.read()
    os.waitpid(pid, 0)
    st, res = pickle.loads(data)
    if st != "ok":
        raise RuntimeError(res[-3000:])
    return res


def par(jobs, follow=None):
    """{name: fn} each in its own child from this state, JOBS at a time -> {name: result or an exception};
    follow(name, result) -> more jobs, queued first"""
    import select
    todo, out, live = list(jobs.items()), {}, {}
    while todo or live:
        while todo and len(live) < JOBS:
            name, fn = todo.pop(0)
            sys.stdout.flush()
            rfd, wfd = os.pipe()
            pid = os.fork()
            if pid == 0:
                os.close(rfd)
                _child(fn, wfd)
            os.close(wfd)
            live[pid] = (name, os.fdopen(rfd, "rb"), time.time())
        rd, _, _ = select.select([f for _, f, _ in live.values()], [], [])
        for pid, (name, f, t1) in list(live.items()):
            if f in rd:
                data = f.read()
                f.close()
                os.waitpid(pid, 0)
                del live[pid]
                st, res = pickle.loads(data) if data else ("error", "no result")
                out[name] = res if st == "ok" else RuntimeError(res[-3000:])
                log(f"     {name}: {time.time() - t1:.0f} s")
                if follow:
                    todo = list(follow(name, out[name]).items()) + todo
    return out


# ------------------------------------------------------------------------------------------------ the checks
def lane_of(rows, rc, t, slot=SLOT):
    key = (0x100 + pidx(rc), t, slot)
    return [r.get(key) for r in rows]


def playing(L):
    return bool(L and L[2] & 1)


def hand_of(res, cells):
    """the hand's curve from an LR run: per cell, per block, the value its lane played (None: not playing); ("h", i):
    in the i-th block that ran inside an act that follows them (run)"""
    at = lambda rows, rc, t: [ln[1] if ln and ln[2] & 1 else None for ln in lane_of(rows, rc, t)]   # noqa: E731
    return {(rc, t): dict(list(enumerate(at(res["rows"], rc, t))) +
                          [(("h", i), v) for i, v in enumerate(at(res["hrows"], rc, t))]) for rc, t in cells}


def heard(res, rc, t, slot=SLOT):
    """(evaluations while the lane plays equal to its value, unequal, examples), on the cell's sounding object"""
    ln = lane_of(res["rows"], rc, t, slot)
    ok = bad = 0
    ex = []
    for b, k, v in res["sums"]:
        if k[1] != rc:
            continue
        cls, off = k[0], k[2]
        if t == SLICE:
            if off != SLICE_OBJ:
                continue
        elif off != (TA if cls == "A" else TB).get(t) or (cls == "B" and off == SLICE_OBJ):
            continue
        a29, b29 = res["act"][b].get(rc) or ((0, 1) if PADS[rc] in CLASS_B else (1, 0))
        if (cls == "A" and not a29) or (cls == "B" and not b29):
            continue
        L = ln[b]
        if not (L and L[2] & 1):
            continue
        if v == L[1]:
            ok += 1
        else:
            bad += 1
            if len(ex) < 3:
                ex.append((b, cls, k[3], round(bf32(v), 4), round(bf32(L[1]), 4)))
    return ok, bad, ex


def same_sums(a, b, rcs, frm=0):
    """LR and HAND: the same evaluations (block, object, voice), the same sums, on the pads rcs (from block frm)"""
    fa = [x for x in a["sums"] if x[1][1] in rcs and x[0] >= frm]
    fb = [x for x in b["sums"] if x[1][1] in rcs and x[0] >= frm]
    if fa == fb:
        return True, None
    for i, (x, y) in enumerate(zip(fa, fb)):
        if x != y:
            return False, (i, x[0], x[1], round(bf32(x[2]), 4), y[1], round(bf32(y[2]), 4))
    return False, ("count", len(fa), len(fb))


def same_audio(a, b, frm=0):
    x, y = np.frombuffer(a["aud"], "<u4")[frm * 1024:], np.frombuffer(b["aud"], "<u4")[frm * 1024:]
    if len(x) == len(y) and np.array_equal(x, y):
        return True, None
    n = min(len(x), len(y))
    d = np.nonzero(x[:n] != y[:n])[0]
    return False, ("words differing", len(d), "first block", frm + int(d[0]) // 1024 if len(d) else None,
                   "nonzero", int(np.count_nonzero(x)), int(np.count_nonzero(y)))


def fit20(vals, ln):
    """a free take (take20): every value played = the take's at (block - b0) mod 96, for one b0"""
    play = [(b, L[1]) for b, L in enumerate(ln) if L and L[2] & 1]
    for b0 in range(96):
        if all(v == f32b(vals[((b - b0) % 96) // 12]) for b, v in play):
            return True, b0
    return False, None


def mixes_of(lr, rc, t):
    """{block: [gains]} stock's FX 1 / FX 2 mix (FUN_0804db4c) got for pad rc's send t"""
    out = {}
    pb = lr["padb"][rc]
    for b, ctx, bus, g in lr["mix"]:
        if ctx in (pb, pb + A_OFF) and bus == t - 0xD9:
            out.setdefault(b, []).append(g)
    return out


def cell_checks(tag, lr, hd, cells, model=None, frm=0, audio_to=None):
    """(1) heard, (2) LR == HAND sums, (3) the take played (at its time: model), (4) the audio"""
    for rc, t in cells:
        nm = f"{tag} {PADS[rc]}{rc} {SHORT[t]}"
        ln = lane_of(lr["rows"], rc, t)
        play = [b for b, L in enumerate(ln) if L and L[2] & 1]
        if t in SENDS:                         # a send's lane is played by its mix (lr_send): blocks it sounds in
            mx = mixes_of(lr, rc, t) if t in (0xD9, 0xDA) else {}
            wrong = [(b, [round(bf32(g), 4) for g in gs], round(bf32(model((rc, t), b, lr["pos"][b])), 4))
                     for b, gs in mx.items() if model not in (None, "free") and gs != [model((rc, t), b, lr["pos"][b])]]
            if t in (0xD9, 0xDA) and model not in (None, "free"):
                check(f"{nm}: stock's mix gets the take's gain at the bar clock's time, once a block ({len(mx)} blocks "
                      f"mixed)", len(mx) >= 20 and not wrong, (len(mx), wrong[:3]))
            else:
                check(f"{nm}: the take plays ({len(play)} blocks)", len(play) >= 20, len(play))
            continue
        if model == "any":                     # a take of its own values: it plays (every block)
            check(f"{nm}: the take plays ({len(play)} blocks, {len({ln[b][1] for b in play})} values)",
                  len(play) == len(ln) and len({ln[b][1] for b in play}) >= 4, len(play))
        elif model == "free":
            ok, b0 = fit20(VALS[t], ln)
            check(f"{nm}: the free take plays its 8 values 12 blocks apart, looping every 96 blocks ({len(play)} "
                  f"blocks)", ok and len(play) == len(ln), (len(play), b0))
        elif model:
            wrong = [(b, round(bf32(ln[b][1]), 4), round(bf32(model((rc, t), b, lr["pos"][b])), 4)) for b in play
                     if ln[b][1] != model((rc, t), b, lr["pos"][b])]
            check(f"{nm}: the take plays its values at the bar clock's time ({len(play)} blocks)",
                  len(play) == len(ln) and not wrong, (len(play), wrong[:3]))
        ok, nbad, ex = heard(lr, rc, t)
        check(f"{nm}: heard = the lane in every evaluation while it plays ({ok} evaluations)", nbad == 0, (nbad, ex))
        if ok + nbad == 0:
            note(f"{nm}: no evaluation of the parameter while the take played (the engine does not read it on this "
                 f"kind here): the audio check stands for it")
    rcs = {rc for rc, _ in cells}
    eq, d = same_sums(lr, hd, rcs, frm)
    check(f"{tag}: every evaluation's sum = the hand's (LR vs HAND, {len([x for x in lr['sums'] if x[1][1] in rcs])} "
          f"evaluations)", eq, d)
    if audio_to is not None:
        a_, h_ = dict(lr, aud=lr["aud"][:audio_to * 4096]), dict(hd, aud=hd["aud"][:audio_to * 4096])
        eq, d = same_audio(a_, h_, frm)
        check(f"{tag}: the audio = the hand's, byte for byte, to block {audio_to} ({(audio_to - frm) * 4096} bytes)",
              eq, d)
    else:
        eq, d = same_audio(lr, hd, frm)
        check(f"{tag}: the audio = the hand's, byte for byte ({len(lr['aud']) - frm * 4096} bytes)", eq, d)
    if lr["hidden"] or hd["hidden"]:
        note(f"{tag}: {lr['hidden']} / {hd['hidden']} audio blocks ran inside the GUI calls between blocks (not "
             f"recorded, the same in both runs)")


# ================================================================================================ the base project
BASE = project(BOOTED)
load(BASE)
for k in range(8):
    assert s.step(gui=True), s.b.crashes
fx34_sends(300)
for k in range(64):
    assert s.step(gui=True), s.b.crashes
check(f"base project loaded: pads' active objects (A / B) as their kinds "
      f"{ {rc: (e.r8(pada(rc) + 0x29), e.r8(padb(rc) + 0x29)) for rc in PADS} }",
      all((e.r8(padb(rc) + 0x29) == 1) == (k in CLASS_B) and (e.r8(pada(rc) + 0x29) == 1) == (k not in CLASS_B)
          for rc, k in PADS.items()))
check("FX 3 / FX 4 sends at 30 % (fx34.c's gains) on the pads but the fader-0 ones, a mix buffer of their own each",
      all((bf32(w32(F34 + 8 + (k * 16 + pidx(rc)) * 4)) > 0) == (rc not in F0) for rc in PADS for k in range(2)) and
      all(e.r8(OWN_BUF(q)) == (q in {pidx(rc) for rc in PADS if rc not in F0}) for q in range(16)),
      [e.r8(OWN_BUF(q)) for q in range(16)])
_own = {c: src_sites(*c) for c in SRC_CELLS if c in NK_CELLS or c[1] not in NOKNOB}
_all = [a for v in _own.values() for a in v]
check(f"the hand's sources: each of the {len(_own)} cells reads its own ({len(_all)} floats; a value written there "
      f"reaches one cell)", all(_own.values()) and len(set(_all)) == len(_all),
      {hex(a): [(rc, SHORT[t]) for (rc, t), v in _own.items() if a in v][:4] for a in _all if _all.count(a) > 1} or
      [c for c, v in _own.items() if not v])
log(f"     set up in {time.time() - T0:.0f} s (free takes in this build: {NEW})")


def want(name):
    return not ONLY or name in ONLY or name.split(":")[0] in ONLY or name[0] in ONLY


def warm_of(rcs):
    return 64 if any(PADS[rc] == "Wavetable" for rc in rcs) else 24   # a Wavetable pad's tables (GUI task)


# ================================================================================================ the matrix
P0 = BAR - 150                               # the bar line 14 blocks in: the take wraps, the Clip launches there
NB = 110


def mplay(cells):
    return [(rc, "hold" if PADS[rc] == "Clip" else "seq") for rc in sorted({rc for rc, _ in cells})]


A_KINDS = [(0, 0), (0, 1), (1, 0), (1, 1), (1, 2)]
ALL_CELLS = []                               # pad by pad: what LIVE REC can take there
for rc in A_KINDS:
    ALL_CELLS += [(rc, t) for t in A_KNOB + A_NK + list(SENDS)]
ALL_CELLS += [((0, 2), t) for t in B_ALL + list(SENDS)] + [((0, 3), t) for t in B_ALL + [SLICE] + list(SENDS)]
ALL_CELLS += [(rc, t) for rc in sorted(F0) for t in SENDS]


def pack(cells, lanes=16, per_pad=12):
    """cells into cases of at most 16 lanes (LR_LANES), at most 12 slots a pad (a cell's slot store holds 12)"""
    out, cur, n = [], [], {}
    for c in cells:
        if len(cur) == lanes or n.get(c[0], 0) == per_pad:
            out.append(cur)
            cur, n = [], {}
        cur.append(c)
        n[c[0]] = n.get(c[0], 0) + 1
    return out + [cur] if cur else out


MATRIX = {}
for i, cells in enumerate(pack(ALL_CELLS)):
    MATRIX[f"M{i + 1}:" + "+".join(sorted({f"{PADS[rc]}{rc[0]}{rc[1]}" for rc, _ in cells}))] = cells
FREE = {"F:A": [((0, 0), 0xC8), ((0, 0), 0x5C), ((0, 0), 0xD9), ((0, 0), 0x14E), ((1, 0), 0x11), ((1, 2), 0x04),
                ((0, 1), 0x62), ((1, 1), 0x3C)],
        "F:B": [((0, 3), 0xC8), ((0, 3), 0x11), ((0, 3), SLICE), ((0, 2), 0xC8), ((0, 2), 0x62), ((0, 3), 0xDA),
                ((2, 0), 0xD9), ((2, 1), 0x14F)]}


def model10(cell, b, pprev):
    """a 2.6 take (take10): its value at the bar clock's position the tick reads (the last block's)"""
    q = pprev % BAR
    return f32b(VALS[cell[1]][max(i for i in range(8) if 120 * i <= q)])


def matrix_lr(cells, fmt, more=()):
    rcs = {rc for rc, _ in cells}
    sp = dict(load=project(BOOTED, cells, fmt, cc=False, more=more), p0=P0, nb=NB, cells=cells, play=mplay(cells), gui=2,
              warm=warm_of(rcs))
    return lambda: run(sp)


def matrix_hand(cells, hand, more=()):
    rcs = {rc for rc, _ in cells}
    sp = dict(p0=P0, nb=NB, cells=cells, play=mplay(cells), gui=2, warm=warm_of(rcs) + 8)
    if more:                                   # (settings of their own: the project without its takes)
        sp.update(load=project(BOOTED, (), cc=False, more=more), warm=warm_of(rcs))
    return lambda: run(sp, hand)


def fader0_check(tag, lr, cells, model):
    """a send take with its fader at 0: FX 1 / FX 2 mixed once a block at the take's gain (FUN_0804db4c's s0)"""
    for rc, t in cells:
        if t not in (0xD9, 0xDA):
            continue
        ln = lane_of(lr["rows"], rc, t)
        mx = mixes_of(lr, rc, t)
        want_ = {b: model((rc, t), b, lr["pos"][b]) if model != "free" else ln[b][1] for b in mx}
        bad = [(b, [round(bf32(g), 4) for g in gs]) for b, gs in mx.items() if gs != [want_[b]]]
        check(f"{tag} {PADS[rc]}{rc} {SHORT[t]} at fader 0: mixed at the take's gain, once a block ({len(mx)} blocks "
              f"mixed)", len(mx) >= 20 and not bad, bad[:3])


# ================================================================================================ the cases
# one project: LIVE REC on Filter / Res of a Sample, a Multisample, a Granular, a Slicer and a Clip pad
SC_LANES = [((0, 0), 0xC8), ((0, 0), 0x11), ((0, 1), 0xC8), ((1, 2), 0x04), ((1, 2), 0xC8), ((0, 3), 0xC8),
            ((0, 3), 0x11), ((0, 2), 0xC8)]
SC_PADS = [(0, 0), (0, 1), (1, 2), (0, 3), (0, 2)]
SC_PLAY = [(rc, "hold" if PADS[rc] == "Clip" else "seq") for rc in SC_PADS]
SC_WATCH = SC_LANES + [((1, 3), 0xC8), ((2, 0), 0xC8)] + [(rc, t) for rc in ((0, 3), (0, 0)) for t in (0x04, 0x62, 0x3C,
                                                                                                    0x3E, 0x40)]
SC_XML = project(BOOTED, SC_LANES, 0x10, cc=False)
SC_HAND = project(BOOTED, (), 0x10, cc=False)
P0C = BAR - 600                              # the bar line 56 blocks in


def clear_lanes(rc):
    def fn():
        for key, info in lanes_now().items():
            if key[0] == 0x100 + pidx(rc):
                s.call(sym("lr_clear"), lane_code(info))
    fn.lr_only = True
    return fn


def stop():
    uc.mem_write(CLK + 0x38, b"\x00")


def play():
    uc.mem_write(CLK + 0x38, b"\x01")


def amount_again(rc, t):
    """the take's own slot written again (its Amount, 100 %), as stock's slot write does: the engine's slot setup"""
    def fn():
        code = next((lane_code(i) for k, i in lanes_now().items() if k == (0x100 + pidx(rc), t, SLOT)), None)
        assert code is not None, ("no lane", rc, hex(t), sorted(lanes_now()))
        uc.mem_write(SCR + 0x900, struct.pack("<IHH", TAG_REF, rc[0] << 4 | rc[1], 0))
        cell = s.call(CELL_OF, fwrig.APP, SCR + 0x900)[1] & 0xFFFFFFFF
        uc.mem_write(SCR + 0xA00, struct.pack("<iHHhH", 1000, code, t, SLOT, 0))
        assert s.call(SLOT_PUT, cell, SCR + 0xA00)[0]
        uc.mem_write(SCR + 0xA40, struct.pack("<HHIHHiii", 0x71, 0, 0, rc[0] << 4 | rc[1], 0, t << 16 | SLOT, 0, 0))
        tcall(SLOT_WRITE, fwrig.APP, SCR + 0xA40)
    fn.lr_only = True
    return fn


def knob(rc, t, v):
    return lambda: knob_set(rc, t, v)


SETUP, TURN = 40, 44
CM1, CM2 = 20, 60                            # the Slicer cell to Sample, back to Slicer
# X: on separate pads at once: a hand override (Sample Filter), Clear (Granular), CELLMODE (Slicer -> Sample ->
# Slicer), AMOUNT (Multisample and Clip: their own slot written again)
CASES = {
    "C:X": dict(p0=P0C, nb=110, acts={SETUP: [clear_lanes((1, 2)), amount_again((0, 1), 0xC8),
                                              amount_again((0, 2), 0xC8)],
                                      TURN: [knob((0, 0), 0xC8, 700)]}),
    "C:cellmode": dict(p0=P0, nb=100, acts={CM1: [knob((0, 3), 0x8B, 0)], CM2: [knob((0, 3), 0x8B, 2)]}),
    "C:stopplay": dict(p0=P0, nb=100, acts={30: [stop], 66: [play]}),
    "C:steal": dict(p0=P0, nb=150, play=[((1, 3), "fill"), ((2, 0), "fill"), ((0, 0), "late")]),
}


def sc_batch(names, xml=None, lrs=None):
    """the case project loaded once, the LR runs of these cases from there; xml / lrs: the HAND runs instead, from the
    same project without its LIVE REC slots (the same load history as LR's), with the LR runs' curves"""
    load(xml or SC_XML)
    for k in range(8):
        assert s.step(gui=True), s.b.crashes
    fx34_sends(300)
    for k in range(warm_of(SC_PADS)):
        assert s.step(gui=True), s.b.crashes
    out = {}
    for name, cfg in CASES.items():
        if want(name) and name in names:
            if lrs is not None:
                if name in lrs:
                    out[name] = forked(case_hand(name, lrs[name]))
                continue
            sp = dict(p0=cfg["p0"], nb=cfg["nb"], cells=SC_WATCH, play=cfg.get("play", SC_PLAY),
                      acts=cfg.get("acts", {}), gui=2, warm=8)
            out[name] = forked(lambda: run(sp))
    return out


def case_hand(name, lr):
    """HAND for a case: the LR run's curve; the hand's own turns at the block the engine hears them (see C:X)"""
    cfg = CASES[name]
    acts = {b: [a for a in v if not getattr(a, "lr_only", False)] for b, v in cfg.get("acts", {}).items()}
    if name == "C:X" and TURN in acts:          # the override: the hand is heard from the block its lane yields
        acts[TURN] = [a for a in acts[TURN] if a.__code__ is not knob((0, 0), 0, 0).__code__]
        ln = lane_of(lr["rows"], (0, 0), 0xC8)
        yb = next((b for b in range(TURN, len(ln)) if not (ln[b] and ln[b][2] & 1)), TURN)
        acts.setdefault(yb, []).insert(0, knob((0, 0), 0xC8, 700))
    sp = dict(p0=cfg["p0"], nb=cfg["nb"], cells=SC_WATCH, play=cfg.get("play", SC_PLAY), acts=acts, gui=2, warm=8)
    return lambda: run(sp, hand_of(lr, SC_LANES))


RELOAD_BLOCKS = 200
SC_WATCH_ALL = [(rc, t) for rc in SC_PADS for t in sorted(set(TA if PADS[rc] not in CLASS_B else TB))]
RL_AT = 10


def after(mode, i, b0):
    """mode's notes (the i-th pad's offset) from block b0 on"""
    def fn(b, r, c):
        bb = b - b0
        if bb >= 0 and mode == "hold" and bb == 0:
            s.pad_msg(0x42, r, c, 60, 100)
        elif bb >= 0 and mode == "seq":
            notes(bb + 3 * i, [((r, c), "seq")])
    return fn


RL_PLAY = [(rc, after(m, i, RL_AT)) for i, (rc, m) in enumerate(SC_PLAY)]


def reload_lr():
    def reload_now():
        b0 = s.blocks
        load(SC_XML, "screen", unit_order=True)
        for k in range(8):
            assert s.step(gui=True), s.b.crashes
        fx34_sends(300)
        for k in range(warm_of(SC_PADS)):
            assert s.step(gui=True), s.b.crashes
        assert s.blocks - b0 <= RELOAD_BLOCKS, s.blocks - b0
        while s.blocks - b0 < RELOAD_BLOCKS:       # the same count in both runs (a load's GUI waits differ); the
            assert s.step(gui=True), s.b.crashes   # GUI frames finish the load (its completion stops every voice)
        fx34_sends(300)                            # (after the load's completion, which resets them)
        align(P0)
    reload_now.reloads = True
    sp = dict(load=SC_XML, p0=P0 - 300, nb=120, cells=SC_WATCH_ALL, play=RL_PLAY, gui=2, warm=warm_of(SC_PADS),
              acts={RL_AT: [reload_now]})
    return run(sp)


def reload_hand(lr):
    def reload_now():
        b0 = s.blocks
        load(SC_HAND, "screen", unit_order=True)     # the case project without its LIVE REC slots
        for k in range(8):
            assert s.step(gui=True), s.b.crashes
        fx34_sends(300)
        for k in range(warm_of(SC_PADS)):
            assert s.step(gui=True), s.b.crashes
        assert s.blocks - b0 <= RELOAD_BLOCKS, s.blocks - b0
        while s.blocks - b0 < RELOAD_BLOCKS:       # the same count in both runs (a load's GUI waits differ); the
            assert s.step(gui=True), s.b.crashes   # GUI frames finish the load (its completion stops every voice)
        fx34_sends(300)                            # (after the load's completion, which resets them)
        align(P0)
    reload_now.reloads = True
    # the same history as LR's (a reload keeps state the earlier loads left: the hand's run loads first too)
    sp = dict(load=SC_HAND, p0=P0 - 300, nb=120, cells=SC_WATCH_ALL, play=RL_PLAY, gui=2, warm=warm_of(SC_PADS),
              acts={RL_AT: [reload_now]})
    return lambda: run(sp, hand_of(lr, SC_LANES))


# ---- the UI path: LIVE REC picked on the MOD page, stock's REC press, the knob, REC again
UI_LANES = [((0, 0), 0xC8, [-800, -400, 300, 600, -200, 900, -600, 450]),
            ((0, 3), 0xC8, [-700, 500, -200, 800, -500, 300, 650, -100]),
            ((0, 1), 0x11, [100, 650, 900, 300, 750, 200, 850, 400]),
            ((0, 0), 0x5C, [-5000, 2500, 10000, -10000, 5000, -2500, 7500, 1000]),
            ((0, 0), 0x8F, [1000, 2000, 3000, 500, 2500, 1500, 3500, 200]),
            # knob takes (the knob's own int: LR_LOOPS_KNOB) of the other kinds: class B Pitch, Length, Loop Start / End
            ((0, 3), 0x5C, [3000, -7000, 12000, -1500, 6000, -9000, 500, 2000]),
            ((0, 1), 0x90, [-1000, -3000, -500, -2500, -4000, -200, -1500, -3500]),
            ((0, 1), 0x91, [500, 1500, 2500, 800, 3000, 1200, 2200, 400]),
            ((0, 0), 0x92, [-500, -1500, -2500, -800, -3000, -1200, -2200, -400])]
UI_K0 = {0xC8: -300, 0x11: 500, 0x5C: 0, 0x8F: 0, 0x90: FRS, 0x91: 0, 0x92: FRS}   # (as loaded)
UI_KNOBS = [(rc, t) for rc, t, _ in UI_LANES if t in KNOB_A]   # no knob entry in the sum: a take of the knob's int
UI_TURN = [6 + 14 * i for i in range(8)]     # take offsets of the 8 turns
UI_END = 130                                 # REC again (2.6: the take then ends at its pass's end)
UI_PLAY = [((0, 0), "seq"), ((0, 3), "seq"), ((0, 1), "seq")]
UI_START, UI_T = (0, UI_END) if NEW else (4, 360)   # 2.7: the take starts in the press's block and lasts to the
#                                                     end press; 2.6: it starts at the next bar line (40 ticks on),
#                                                     one bar (360 blocks at 250 BPM)
UI_NB = UI_START + UI_T + UI_END + 20


UI_SLOT = 2


def mod_pick(rc, t, pick=True):
    """the MOD page of pad rc, target t (as fxsend.c's frame opens one), slot UI_SLOT's Source row -> LIVE REC (not
    pick: the page opened the same way, for as many blocks, nothing picked)"""
    gui = w32(GUI_PTR)
    M, W = gui + MODV, gui + MODV + 0x5B0

    def vmsg(off, mid, c=0, d=0):
        uc.mem_write(SCR + 0x7C0, struct.pack("<HHIHHiii", mid, 0, TAG_MSG, 0, 0, c, d, 0))
        tcall(w32(w32(M) + off) & ~1, M, SCR + 0x7C0)
        for _ in range(3):
            assert s.step(), s.b.crashes
    uc.mem_write(fwrig.APP + 0x10, struct.pack("<IH", TAG_REF, rc[0] << 4 | rc[1]))
    tcall(SET_SCREEN, fwrig.APP, 0x13, t, 0)
    for _ in range(3):
        assert s.step(), s.b.crashes
    uc.mem_write(M + 0x9E50, struct.pack("<H", t))
    vmsg(0x34, 0x66)
    ids = [r16(W + i * ROW + ROW_ID) for i in range(w32(W + L_COUNT))]
    row = [i for i, pid in enumerate(ids) if pid == 0x53][UI_SLOT]
    for o in (L_ROW, L_SEL):
        uc.mem_write(W + o, struct.pack("<I", row))
    if pick:
        vmsg(0x30, 0x3C, LR_ROW, 0x53)
    else:
        for _ in range(3):
            assert s.step(), s.b.crashes


def rec_press():
    s.call(REC_BTN, CLK, 1, on="audio")
    s.call(REC_BTN, CLK, 0, on="audio")


def ui_take(lr):
    """where LR's take began (LIVE REC's phase: recording) and its length in blocks (a free take: its len; 2.6: loops x
    the clock's loop in ticks, 12 samples a tick at 250 BPM)"""
    start = next((b for b, ph in enumerate(lr["phase"]) if ph == 2), UI_START)
    L0 = lane_of(lr["rows"], UI_LANES[0][0], UI_LANES[0][1], UI_SLOT)[-1]
    if not L0 or not L0[3]:
        return start, UI_T
    return start, (L0[5] if L0[6] in (3, 4) else L0[5] * L0[6] * SPT // 128)   # (4: a knob take)


class UI:
    lanes, k0, play, knobs, xml, p0 = UI_LANES, UI_K0, UI_PLAY, UI_KNOBS, None, BAR - 40
    lag = 0                                  # lanes from the 8th on are turned this many blocks later


# ---- L: the LFO's knobs, each cell its own LFO on its Filter: Rate (free), Rate (synced), Depth, on every pad kind.
# Stock works a sounding voice's (layer's) rate out again when the knob is turned: a take has to be heard as that
# Each last turn is back where the knob was at the take's start (the replay starts there: no turn of the hand's needed)
LFO_RATE = [[600, 100, 900, 300, 750, 200, 850, 500], [900, 250, 700, 50, 950, 350, 150, 500],
            [300, 800, 450, 1000, 150, 650, 50, 500]]
LFO_SYNC = [[8, 2, 11, 5, 13, 3, 9, 7], [12, 4, 8, 1, 10, 14, 3, 7], [5, 9, 0, 12, 6, 2, 11, 7]]
LFO_DEPTH = [[200, 900, 400, 1000, 300, 800, 100, 700], [950, 350, 750, 150, 850, 250, 650, 700]]
LFO_KINDS = [(0, 2), (0, 3), (0, 0), (0, 1), (1, 0), (1, 1), (1, 2)]


def lfo_case(sync):
    class C(UI):
        lanes = [(rc, 0x0A if sync else 0x09, (LFO_SYNC if sync else LFO_RATE)[i % 3]) for i, rc in enumerate(LFO_KINDS)] + \
                [(rc, 0x0B, LFO_DEPTH[i]) for i, rc in enumerate(LFO_KINDS[:2])]   # (the others' Depth: the matrix)
        play = [(rc, "hold" if PADS[rc] == "Clip" else "seq") for rc in LFO_KINDS]
        knobs, k0, p0, lag = [], {}, P0, 3
        xml = project(BOOTED, (), cc=False, more=(("lfowave", 4), ("lforate", 500), ("lforatebeatsync", 7),
                                                  ("lfobeatsync", int(sync)), ("lfoamount", 700)),
                      extra={rc: '            <modsource dest="dualfilcutoff" src="lfo1" slot="0" amount="600"/>\n'
                             for rc in LFO_KINDS})
    return C


LCASES = {"L:free": lambda: lfo_case(False), "L:sync": lambda: lfo_case(True)}


def rate_moves(res, rcs):
    """the LFO rates' sums: {object: [(block, value)]}, the last of a block, where it is another value than before (stock
    works the rate out again when Depth is turned too: the same rate)"""
    last = {}
    for b, k, v in res["sums"]:
        if k[1] in rcs and k[2] in ((TB if k[0] == "B" else TA)[t] for t in RATES):
            last.setdefault(k, {})[b] = v
    return {k: [(b, v) for i, (b, v) in enumerate(sorted(d.items())) if not i or v != sorted(d.items())[i - 1][1]]
            for k, d in last.items()}


def ui_run(picks, take=None, U_=UI):
    """LR (picks): LIVE REC picked on each lane's slot, REC (block 0), 8 turns per lane, REC again, the replay.
    HAND: no pick (the same pages opened, for as many blocks: the effects run free, one more block before the case
    changes the audio from its block ~220 on, in 2.6 too), the same presses and turns, the turns again at the same take
    offsets one take later (the knob put back to where it was at the take's start first); take: (start, length) of LR's
    take"""
    start, T = take or (UI_START, UI_T)
    if U_.xml:
        load(U_.xml)
        for k in range(8):
            assert s.step(gui=True), s.b.crashes
        fx34_sends(300)
        for k in range(280):                   # (a load's own end switches recording off some 200 blocks later)
            assert s.step(gui=k % 2 == 0), s.b.crashes
    for rc, t, _ in U_.lanes:
        mod_pick(rc, t, picks)
    tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)
    for _ in range(4):
        assert s.step(gui=True), s.b.crashes
    if e.r8(CLK + 0x143):                      # the boot's transport records already: off first (a rising edge next)
        rec_press()
        assert s.step(gui=True)
    acts = {0: [rec_press], UI_START + UI_END: [rec_press]}
    reps = range(1, (UI_NB - start) // T + 1) if not picks else ()   # every pass of the replay within the run
    for i, off in enumerate(UI_TURN):
        for n, (rc, t, vals) in enumerate(U_.lanes):
            o = off + (U_.lag if n > 6 else 0)
            acts.setdefault(UI_START + o, []).append(knob(rc, t, vals[i]))
            for j in reps:                     # the take's offset of LR's turn, one take later (each pass)
                acts.setdefault(UI_START + o + j * T, []).append(knob(rc, t, vals[i]))
    for j in reps:
        for rc, t, vals in U_.lanes:
            if t in U_.k0:
                acts.setdefault(start + j * T, []).insert(0, knob(rc, t, U_.k0[t]))
    sp = dict(p0=U_.p0, nb=UI_NB, cells=[(rc, t) for rc, t, _ in U_.lanes], play=U_.play, acts=acts, gui=2,
              warm=0, knobs=U_.knobs)
    return run(sp)


# ---- S: Level with Saturation on (the pad's setting "overdrive", 0xdb): stock takes the knob out of Level's sum and plays
# it as the Saturation object's make-up gain (event 0x39: 0x0805af0a, 0x08067c84)
SAT = 0xDB
S_KINDS = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 0), (1, 1), (1, 2)]
S_TURNS = [[-6000, -20000, 3000, -12000, 9000, -30000, -1500, 0], [-9000, 4000, -16000, 11000, -2500, -70000, -7000, 0],
           [2000, -11000, -500, -40000, 6500, -3000, -14000, 0]]   # mdB (-70 dB: past the sum's bottom, silent)
S_CC = (1, 1)                                # its Level turned by a MIDI CC (its slot moves the knob: src/midi/ccabs.c)
S_CCN, S_CCV = 85, [80, 30, 110, 50, 100, 20, 90, 64]   # 64: 0 dB
MIDI_MGR = 0x24002E88


def s_cc_mdb(v):
    """src/midi/ccabs.c's map for Level (-96 dB .. 0 .. +12 dB)"""
    return (12000 // 63 * (v - 64) + (12000 % 63 * (v - 64) + 31) // 63) if v >= 64 else -96000 + (96000 * v + 32 >> 6)


def s_cc(v):
    def fn():
        head = w32(MIDI_MGR + 0x204)
        for k, byte in enumerate((0xB0, S_CCN, v)):
            uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
        e.w32(MIDI_MGR + 0x204, head + 3)
    return fn


def slot_put(rc, t, slot, code, amount):
    """a slot of rc's written (stock's slot write), both runs"""
    def fn():
        uc.mem_write(SCR + 0x900, struct.pack("<IHH", TAG_REF, rc[0] << 4 | rc[1], 0))
        cell = s.call(CELL_OF, fwrig.APP, SCR + 0x900)[1] & 0xFFFFFFFF
        uc.mem_write(SCR + 0xA00, struct.pack("<iHHhH", amount, code, t, slot, 0))
        assert s.call(SLOT_PUT, cell, SCR + 0xA00)[0]
        uc.mem_write(SCR + 0xA40, struct.pack("<HHIHHiii", 0x71, 0, 0, rc[0] << 4 | rc[1], 0, t << 16 | slot, 0, 0))
        tcall(SLOT_WRITE, fwrig.APP, SCR + 0xA40)
    return fn


def s_mdb(bits):
    """the knob (mdB) a value of Level's sum is: 1 + dB / 64, silent at 0"""
    h = bf32(bits)
    return -64000 if h <= 0 else int(round((h - 1) * 64000))


def s_lfo(slot):
    return {rc: f'            <modsource dest="gaindb" src="lfo1" slot="{slot}" amount="60"/>\n' for rc in PADS}


class S_REC:
    """recorded through the UI path; Saturation turned, off and on again while it records, turned in the replay"""
    cells, slot, ui, nb = S_KINDS, UI_SLOT, True, 330
    more, extra = (("overdrive", 400), ("lfowave", 4), ("lforate", 600), ("lfoamount", 800), ("lfokeytrig", 1)), s_lfo(1)
    ccpad = S_CC
    acts = {30: [knob((0, 0), SAT, 800)], 47: [knob((0, 3), SAT, 150)], 33: [knob((0, 2), SAT, 0)],
            75: [knob((0, 2), SAT, 500)], 58: [knob((1, 2), SAT, 0)], 90: [knob((1, 2), SAT, 250)],
            UI_END + 30: [knob((0, 0), SAT, 250)], UI_END + 34: [knob((0, 3), SAT, 700)], UI_END + 61: [knob((1, 0), SAT, 900)]}
    hand = ()
    passes = [(UI_END, 330)]


class S_SWITCH:
    """recorded with Saturation off on three pads; switched on, off and turned in the replay; a hand's turn; STOP, PLAY"""
    T = UI_END
    cells, slot, ui, nb, more, extra, ccpad = S_KINDS, UI_SLOT, True, 3 * T + 120, (("overdrive", 400),), None, None
    acts = {0: [knob(rc, SAT, 0) for rc in ((0, 0), (0, 3), (1, 1))],
            T + 13: [knob((0, 0), SAT, 600)], T + 40: [knob((0, 0), SAT, 0)], T + 41: [knob((0, 0), SAT, 300)],
            T + 20: [knob((0, 3), SAT, 500)], T + 25: [knob((0, 2), SAT, 0)], T + 62: [knob((0, 2), SAT, 350)],
            T + 34: [knob((1, 2), SAT, 0)], T + 45: [knob((0, 1), SAT, 0)], T + 48: [knob((0, 1), SAT, 900)],
            T + 70: [knob((1, 1), SAT, 450)], T + 97: [knob((1, 2), SAT, 800)],
            # (T + 104: a turn in the block a Granular note starts in, where stock reads Level's sum before it handles the
            #  turn; a take in the sum - Saturation off - gives that note its new value at once: not looked at here)
            2 * T + 40: [stop], 2 * T + 50: [knob((0, 0), SAT, 0), knob((1, 2), SAT, 200)], 2 * T + 60: [play],
            2 * T + 75: [knob((0, 0), SAT, 550)]}
    hand = ((T + 50, (1, 0), -8000), (T + 55, (1, 1), 5000))   # (Saturation on; off then on while it is held off)
    late = {(T + 55, (1, 1))}                  # (Saturation off: the take in the sum, the turn heard from the block after,
    #                                            as on any knob: C:X)
    passes = [(T, 2 * T + 40), (2 * T + 60, nb)]
    muted = {(1, 0): (T + 51, 2 * T), (1, 1): (T + 56, 2 * T)}


class S_LOAD:
    """free takes loaded, an LFO of Trig off on Level too"""
    cells, slot, ui, nb = [(0, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 2)], SLOT, False, 170
    more, extra = (("overdrive", 400), ("lfowave", 4), ("lforate", 600), ("lfoamount", 800), ("lfokeytrig", 0)), s_lfo(2)
    ccpad, hand, passes = None, (), None
    acts = {40: [clear_lanes((1, 2))], 44: [amount_again((0, 1), 0x04), amount_again((0, 2), 0x04)],
            4: [lambda: tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)], 52: [lambda: (app_msg(0x29, 0x00), app_msg(0x2A, 0x13))],
            70: [slot_put((1, 1), 0x04, 2, 4, 150), slot_put((0, 2), 0x04, 2, 4, 150)],
            76: [knob((0, 3), 0x8B, 0)], 110: [knob((0, 3), 0x8B, 2)]}
    paste = (52, (0, 0), (1, 3))               # (no take moves in the audio blocks that run inside those GUI calls, the
    #                                            pasted pad's notes start after them)
    audio_to = 110                             # (back to Slicer: a Sample voice it cuts, as C:cellmode's note says)


class S_RELOAD:
    """the project loaded again while its takes play (the Projects screen's load)"""
    cells, slot, ui, nb = [(0, 0), (0, 2), (0, 3), (1, 2)], SLOT, False, 90
    more, extra, ccpad, hand, passes, acts = (("overdrive", 400),), None, None, (), None, {}
    reload_at = 30


S_CASES = {"S:rec": S_REC, "S:switch": S_SWITCH, "S:load": S_LOAD, "S:reload": S_RELOAD}


def s_run(C, lr=None):
    """LR (lr None), or the hand's run: from LR's rows, the knob turned (stock's set handler) before every block where what
    Level is to be moves: the take's value while its lane plays, else the setting"""
    cells = [(rc, 0x04) for rc in C.cells]
    ex = dict(C.extra or {})
    if C.ccpad:
        ex[C.ccpad] = (f'            <modsource dest="gaindb" src="midicc" mchan="0" ccnum="{S_CCN}" slot="1" '
                       f'amount="1000"/>\n')
    xml = project(BOOTED, cells if not C.ui and lr is None else (), 0x20, extra=ex, cc=False, more=C.more)

    def settle():
        for k in range(8):
            assert s.step(gui=True), s.b.crashes
        fx34_sends(300)
        for k in range(280 if C.ui else 64):
            assert s.step(gui=k % 2 == 0), s.b.crashes
    load(xml)
    settle()
    acts = {b: [a for a in v if lr is None or not getattr(a, "lr_only", False)] for b, v in C.acts.items()}
    if C.ui:
        for rc in C.cells:
            mod_pick(rc, 0x04, lr is None)
        tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)
        for _ in range(4):
            assert s.step(gui=True), s.b.crashes
        if e.r8(CLK + 0x143):
            rec_press()
            assert s.step(gui=True)
        acts.setdefault(0, []).append(rec_press)
        acts.setdefault(UI_END, []).insert(0, rec_press)
    turns = list(C.hand)                       # the hand's own turns, in both runs
    natural = set()
    if C.ui:
        for i, off in enumerate(UI_TURN):
            for n, rc in enumerate(C.cells):
                if rc == C.ccpad:
                    turns.append((off, rc, s_cc_mdb(S_CCV[i])))
                    natural.add((off, rc))
                    acts.setdefault(off, []).append(s_cc(S_CCV[i]))
                else:
                    turns.append((off, rc, S_TURNS[n % 3][i]))
    for b, rc, v in turns:
        if (b, rc) not in natural:
            acts.setdefault(b + (lr is not None and (b, rc) in getattr(C, "late", ())), []).append(knob(rc, 0x04, v))
    if getattr(C, "reload_at", None):
        def reload_now():
            b0 = s.blocks
            load(xml, "screen", unit_order=True)
            settle()
            while s.blocks - b0 < 360:
                assert s.step(gui=True), s.b.crashes
            fx34_sends(300)
            align(BAR - 150)
        reload_now.reloads = True
        acts.setdefault(C.reload_at, []).insert(0, reload_now)
    pads = list(C.cells) + ([C.paste[2]] if getattr(C, "paste", None) else [])
    if lr is not None:                         # the hand on the take's curve
        for rc in pads:
            ln, setting, cur = lane_of(lr["rows"], rc, 0x04, C.slot), 0, 0
            for b in range(C.nb):
                if b == getattr(C, "reload_at", None):
                    cur = None                 # (as loaded)
                eff = s_mdb(ln[b][1]) if playing(ln[b]) else setting
                if rc not in C.cells and b <= C.paste[0]:
                    if b == C.paste[0]:        # the pasted pad: at the setting, not where the take had the original's
                        acts[b].append(knob(rc, 0x04, eff))
                elif eff != cur:
                    at = acts.setdefault(b, [])
                    at.insert(1 if at and getattr(at[0], "reloads", False) else 0, knob(rc, 0x04, eff))
                cur = eff
                for b_, rc_, v in turns:
                    if (b_, rc_) == (b, rc):
                        setting = cur = v
    play_ = [(rc, "hold" if PADS[rc] == "Clip" else "seq") for rc in pads]
    if getattr(C, "paste", None):
        play_[-1] = (C.paste[2], after("seq", 0, C.paste[0] + 6))
    if getattr(C, "reload_at", None):
        play_ = [(rc, after(m, i, C.reload_at)) for i, (rc, m) in enumerate(play_)]
    res = run(dict(p0=BAR - (40 if C.ui else 150), nb=C.nb, cells=[(rc, 0x04) for rc in pads], play=play_, acts=acts, gui=2,
                   warm=0))
    return res


# ---- COPY / PASTE / UNDO with the takes playing
PS_LANES = [((0, 0), 0xC8), ((0, 0), 0x11), ((0, 0), 0xD9), ((0, 3), 0xC8), ((0, 3), 0x11)]
PS_TO = {(0, 0): (1, 3), (0, 3): (2, 1)}       # pasted onto a pad of the same kind
PS_COPIES = [(PS_TO[rc], t) for rc, t in PS_LANES]
PS_AT, PS_CLR, PS_UNDO, PS_CLEAR, PS_NB = 30, 76, 80, 110, 170
PS_PLAY = [(rc, "seq") for rc in ((0, 0), (0, 3), (1, 3), (2, 1))]
APP_MSG, UNDO_FN = 0x080A1718, 0x080988D4


def app_msg(mid, cell):
    """a message to the app as a button of the screen sends it (0x29 COPY, 0x2a PASTE, 0x26 CLR, 0x11e UNDO)"""
    uc.mem_write(SCR + 0xB00, struct.pack("<HHIHHiii", mid, 0, TAG_MSG, cell, 0, 0, 0, 0))
    tcall(APP_MSG, fwrig.APP, SCR + 0xB00)


def pads_state():
    """every pad's slot records, and each lane's identity, take and serial"""
    out = []
    for q in range(16):
        c = fwrig.APP + 0x1840 + (q >> 2) * 0xF0 + (q & 3) * 0x30
        out.append(bytes(uc.mem_read(w32(c + 0x10), 12 * r16(c + 0x14))) if w32(c + 0x10) else b"")
    p = w32(ST)
    if p and w32(p) == 0x4C525031:
        for k in range(16):
            L = p + 32 + k * 128
            out.append((bytes(uc.mem_read(L + 8, 11)), bytes(uc.mem_read(L + 20, 16))))   # (not its ui, its value)
    return out


def paste_run(picks, lr=None):
    seen = {}

    def paste():
        for a, b in PS_TO.items():
            app_msg(0x29, a[0] << 4 | a[1])
            app_msg(0x2A, b[0] << 4 | b[1])
    paste.reloads = True                       # (the hand's sites are looked up again: the pads' stores are new)

    def seq_clr():
        app_msg(0x26, 0x100)                   # the first sequence's patterns: UNDO has something to bring back

    def undo():
        n = [0]
        h = uc.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1), begin=UNDO_FN, end=UNDO_FN)
        a = pads_state()
        app_msg(0x11E, 0x100)
        seen["undo"] = (n[0], a == pads_state())
        uc.hook_del(h)
    def pads_screen():
        tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)
    for fn in (pads_screen, paste, seq_clr, undo):
        fn.follow = True
    acts = {4: [pads_screen], PS_AT: [paste], PS_CLR: [seq_clr], PS_UNDO: [undo],
            PS_CLEAR: [clear_lanes((0, 0)), clear_lanes((0, 3))] if picks else []}
    sp = dict(load=project(BOOTED, PS_LANES if picks else (), 0x20, cc=False), p0=P0, nb=PS_NB,
              cells=PS_LANES + PS_COPIES, play=PS_PLAY, acts=acts, gui=2, warm=24)
    r = run(sp, hand_of(lr, PS_LANES + PS_COPIES) if lr else None)
    r.update(seen)
    return r


# ---- what the knobs show while a knob take plays
SHOW_T = [0x8F, 0x90, 0x91, 0x92, 0x5C]


def show_run():
    load(project(BOOTED, [((0, 0), t) for t in SHOW_T], 0x21, cc=False))
    for k in range(24):
        assert s.step(gui=True), s.b.crashes
    knob_set((0, 0), 0x8E, 1)                  # Loop Mode Forward: the Waveform screen shows the two Loop knobs
    stop()
    for k in range(3):
        assert s.step(gui=True), s.b.crashes
    play()                                     # every take from its start (the load's own knob messages are over)
    D2, RAM_ = 0x52001000, 0x74000000          # the DMA2D's fills at register level, a surface to draw on (test_ccvis.py)
    try:
        uc.mem_map(D2 & ~0xFFF, 0x1000)
    except Exception:  # noqa: BLE001
        pass
    from unicorn import UC_HOOK_MEM_WRITE

    def d2(u, acc, a, sz, v, _):
        if a != D2 or not v & 1:
            return
        r = lambda o: struct.unpack("<I", u.mem_read(D2 + o, 4))[0]   # noqa: E731
        if (v >> 16) & 7 == 3:
            pl, nl, bpp = (r(0x44) >> 16) & 0x3FFF, r(0x44) & 0xFFFF, {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(r(0x34) & 7, 1)
            for y in range(nl):
                u.mem_write(r(0x3C) + y * (pl + (r(0x40) & 0xFFFF)) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
        u.mem_write(D2 + 4, struct.pack("<I", 2))
    from unicorn import UC_HOOK_MEM_READ

    def d2cr(u, acc, a, sz, v, _):
        cr = struct.unpack("<I", u.mem_read(D2, 4))[0]
        if cr & 1:
            u.mem_write(D2, struct.pack("<I", cr & ~1))
    uc.hook_add(UC_HOOK_MEM_WRITE, d2, begin=D2, end=D2 + 0xFFF)
    uc.hook_add(UC_HOOK_MEM_READ, d2cr, begin=D2, end=D2 + 3)
    uc.ctl_flush_tb()
    uc.mem_map(RAM_, 0x40000)
    GUIP = w32(GUI_PTR)

    def labels():
        """(text, colour) of every label a full and a partial draw of the page put out"""
        out = []

        def lab(u, a, sz, _):
            p = u.reg_read(UC_ARM_REG_R0)
            out.append((bytes(u.mem_read(p + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), u.mem_read(p + 0x53, 1)[0]))
        hs = [uc.hook_add(UC_HOOK_CODE, lab, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]
        for full, part in ((1, 0), (0, 1)):
            uc.mem_write(RAM_, struct.pack("<IHHBBH", RAM_ + 0x1000, 320, 240, 5, 1, 1))
            uc.mem_write(RAM_ + 0x100, struct.pack("<BBHII", full, part, 0, RAM_, 0))
            assert s.call(0x080AB5B8, GUIP + 0x280, RAM_ + 0x100)[0], s.b.crashes
        for h in hs:
            uc.hook_del(h)
        return out

    def screen(n):
        uc.mem_write(fwrig.APP + 0x10, struct.pack("<IH", TAG_REF, 0))
        uc.mem_write(fwrig.APP + 0x28, struct.pack("<H", 0))
        tcall(SET_SCREEN, fwrig.APP, n, 0, 0)
        for _ in range(4):
            assert s.step(gui=True), s.b.crashes

    def look(n, k):
        """k draws of screen n, 3 blocks apart: (the ints the engine's pad holds, the page's labels)"""
        out = []
        for _ in range(k):
            for j in range(3):
                assert s.step(gui=j == 2), s.b.crashes
            out.append(({t: e.r32(pada((0, 0)) + KNOB_A[t]) for t in SHOW_T}, labels()))
        return out
    align(P0)
    for n in (0x19, 0x1A, 0x1B, 0x1D):         # the pad view's Pos page: the one with a Start row
        screen(n)
        v = w32(w32(GUI_PTR) + 0x2B4)
        if any(w32(v + 0xD50 + 0xE8 + i * 0x328 + 0x38 + 0x14) == 0x8F for i in range(min(w32(v + 0xD50 + 0x9868), 48))):
            break
    out = dict(pos=look(n, 36))
    screen(0x06)
    out["wave"] = look(0x06, 36)
    stop()
    for _ in range(4):
        assert s.step(gui=True), s.b.crashes
    out["wave_stopped"] = look(0x06, 1)
    screen(n)
    out["pos_stopped"] = look(n, 1)
    return out


# ---- the owner's preset: its two Slicer lanes


def owner_notes(b, r, c):
    """its slices by note number from 0 (rootnote 0), as its own sequence plays them: a slice every 24 blocks"""
    if b % 24 == 0:
        s.pad_msg(0x42, r, c, (b // 24) % 8, 100)
    if b % 24 == 18:
        s.pad_msg(0x43, r, c, (b // 24) % 8, 0)


def fresh_sim(b2, files):
    """a boot of its own (this child's), as the module's: FZ + DN, the stop held off, the hooks"""
    global s, e, uc
    s = fwrig.Sim(fwrig.IMAGE, b2, files)
    assert s.ok, s.b.crashes
    e, uc = s.e, s.uc
    ab0 = s.audio_block

    def ab1(count=400_000_000):
        uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
        return ab0(count)
    s.audio_block = ab1
    s.settle(5)
    e.stub(TRANSPORT_STOP)
    uc.ctl_flush_tb()
    uc.hook_add(UC_HOOK_CODE, h_sum, begin=SUM_STORE, end=SUM_STORE)
    uc.hook_add(UC_HOOK_CODE, h_mix, begin=FW_MIX, end=FW_MIX)


def lv_decode(name):
    """a 2.6 take's name (lv + base64url, "'" / &apos; separators) -> (loops, bind, L, start, [(pos, h bits)])"""
    raw, acc, nb = [], 0, 0
    for ch in name[2:].replace("&apos;", "").replace("'", ""):
        acc, nb = acc << 6 | B64.index(ch), nb + 6
        if nb >= 8:
            nb -= 8
            raw.append((acc >> nb) & 255)
            acc &= (1 << nb) - 1
    assert sum(raw[:-2]) & 0xFFFF == raw[-2] | raw[-1] << 8
    p = [2]

    def v():
        r = k = 0
        while True:
            byte = raw[p[0]]
            p[0] += 1
            r |= (byte & 0x7F) << (7 * k)
            k += 1
            if not byte & 0x80:
                return r
    L, start, n = v(), v(), v()
    ev, pp, pb = [], 0, 0
    for _ in range(n):
        pp += v()
        z = v()
        pb = (pb + ((z >> 1) ^ -(z & 1))) & 0xFFFFFFFF
        ev.append((pp, pb))
    return raw[0] & 15, raw[1], L, start, ev


OWNER = {}                                   # target -> its take re-encoded on the bar clock (one loop, every event)
if os.path.exists(PRESET):
    _x = open(PRESET).read()
    _m = re.search(r'<cell row="1" column="0" layer="0" [^\n]*type="sample">\n *<params [^\n]*\n'
                   r'((?: *<modsource [^\n]*\n)*)', _x)
    for _d, _src in re.findall(r'<modsource dest="(dualfilcutoff|res)" src="(lv[^"]*)"', _m.group(1) if _m else ""):
        loops, bind, L, start, ev = lv_decode(_src)
        T = loops * L
        ev = [(min(BAR - 1, p * BAR // T), h) for p, h in ev]   # its whole curve squeezed into one bar
        OWNER[0xC8 if _d == "dualfilcutoff" else 0x11] = take_name(
            [0x11, 16] + varint(BAR) + varint(0) + varint(len(ev)) + events([(p, bf32(h)) for p, h in ev]))
OWNER_CELLS = [((0, 3), t) for t in sorted(OWNER)]


def owner_lr():
    x = project(BOOTED, (), 0x10, cc=False).decode()
    m = re.search(r'(<cell row="0" column="3" layer="0" [^\n]*\n *<params [^\n]*/>\n)', x)
    ms = "".join(f'            <modsource dest="{NAME[t]}" src="{OWNER[t]}" slot="{SLOT}" amount="1000"/>\n'
                 for t in sorted(OWNER))
    x = x.replace(m.group(1), m.group(1) + ms)
    sp = dict(load=x.encode(), p0=P0, nb=200, cells=OWNER_CELLS, play=[((0, 3), "seq")], gui=2, warm=24)
    return run(sp)


def owner_hand(lr):
    sp = dict(load=SC_HAND, p0=P0, nb=200, cells=OWNER_CELLS, play=[((0, 3), "seq")], gui=2, warm=24)
    return lambda: run(sp, hand_of(lr, OWNER_CELLS))


# ---- envmod.c: ENV / LFO 2 / LFO 3 on a Slicer's Slice knob
def env_run(b2):
    if not b2:                                 # bank 2 erased: the same project from a boot of its own
        fresh_sim(False, FILES)
        load(BASE)
        for k in range(24):
            assert s.step(gui=True), s.b.crashes
    pb = padb(EPAD)
    P = pb + SLICE_OBJ
    rec = []

    def h(u, a, sz, d):
        p = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
        if p in (P, pb + TB[0xC8]):
            cnt = w32(p + 0x24)
            order = bytes(u.mem_read(p + 0x20, 4))
            sl = [(w32(p + j * 8), w32(p + j * 8 + 4), w32(w32(p + j * 8) + 4)) for j in order[:min(cnt, 4)]]
            rec.append((p, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF, cnt, sl, w32(p + 0x28), w32(p + 0x2C)))
    hk = uc.hook_add(UC_HOOK_CODE, h, begin=SUM_STORE, end=SUM_STORE)
    align(500)
    for b in range(60):
        notes(b, [(EPAD, "seq")])
        assert s.step(gui=(b % 4 == 0)), s.b.crashes
        s.call(EVAL, P, on="audio")            # the Slice knob's sum (stock reads it at its slice choice only)
    uc.hook_del(hk)
    lfo = [s.call(sym("lfo_source"), pb, k)[1] & 0xFFFFFFFF for k in (0, 1)]
    ents = {j: (w32(P + 8 * j), w32(P + 8 * j + 4)) for j in range(4)}
    return dict(rec=rec, ents=ents, lfo=lfo, env=pb + 0x260 + 0x258 + 0x24, P=P, cut=pb + TB[0xC8])


# ---- W: the slot of a take set to another Source (stock's slot write path), whenever, on every pad mode and destination class.
# The unit it must sound like holds the same project, whose slot never was LIVE REC: the hand on the take's curve up to the
# block of the switch, back at the setting in it, then the new Source alone. Its knob is turned by the app's own message where
# a setting is no float of the sum's (Rate, Level with Saturation, the knob takes' ints), else its source float is moved
W_PADS = [(1, 3), (0, 3), (0, 2), (1, 2), (1, 0)]       # Sample, Slicer, Clip, Granular, Wavetable
W_TRIG = [(0, 0), (2, 0)]                               # the ducks' trigger pads (pad 1: stock's codes), played after the switch
W_AT, W_NB = 40, 84
W_CC = 86
W_SRC = {"none": 0, "VEL": 0xD, "CC": 0x8000 | W_CC, "LFO": 4, "LFO2": 5, "LFO3": 6, "MODSEQ": 0x4001, "PTCH": 0x19,
         "KEY": 0xE, "MODW": 0x1A, "MVOL": 0x1C, "MPAN": 0x1D, "ENV": 1, "EXP1": 0x12, "EXP2": 0x11, "PUMP": 0x10,
         "LINR": 0xF}
W_P9 = [0x1008, 0x1018, 0x1028, 0x1038]                 # EXP1, EXP2, PUMP, LINR triggered by pad 9 (duckpad.h)
W_MOVED = {0x19, 0x1A, 0x1C, 0x1D}                      # sources nothing here moves: their value is written every block
VALS[0x09] = [float(np.float32(v) * np.float32(0.001)) for v in (150, 650, 900, 300, 750, 200, 850, 400)]   # (a turn's floats)
VALS[0x0A] = [8.0, 2.0, 11.0, 5.0, 13.0, 3.0, 9.0, 7.0]
KNOB_OF = {0x09: lambda v: int(round(bf32(v) * 1000)), 0x0A: lambda v: int(round(bf32(v))), 0x04: s_mdb}
W_K0 = {0x09: 500, 0x0A: 7, 0x04: 0, 0x5C: 0, 0x8F: 0, 0x90: FRS, 0x91: 0, 0x92: FRS}   # as loaded
W_MORE = (("lfowave", 4), ("lforate", 500), ("lforatebeatsync", 7), ("lfoamount", 700), ("lfokeytrig", 1))


def w_note(i, hold):
    """the i-th pad's notes: a fourth below the middle one and soft (KEY and VEL are not 0), as mode "seq", or held"""
    def fn(b, r, c):
        t = b - 3 * i
        if b == 0 if hold else t % 24 == 0:
            s.pad_msg(0x42, r, c, 55, 40)
        elif not hold and t % 24 == 18:
            s.pad_msg(0x43, r, c, 55, 0)
    return fn


def w_step(b):
    """what MOD SEQ's sequence gives in block b: a new step every 5 blocks"""
    i = b // 5
    return 0x100 * (i & 0x3F) | (20 + 37 * i) % 128


def w_moves():
    """MOD SEQ's value (no sequence plays here): stepmod.c's answer"""
    def fn(u, a, sz, d):
        u.reg_write(UC_ARM_REG_R0, w_step(max(H["b"], 0)))
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
    uc.hook_add(UC_HOOK_CODE, fn, begin=sym("stepmod_value"), end=sym("stepmod_value"))
    uc.ctl_flush_tb()


def w_entry(rc, t):
    """the source the slot's entry holds, on the pad's own parameter of the sounding object"""
    base = padb(rc) + TB[t] if PADS[rc] in CLASS_B else pada(rc) + TA[t] + 4
    return w32(base + 8 * (SLOT + 1))


def w_drive(cells, codes):
    """the sources nothing moves here: a value of their own for every block, where the slot holds them"""
    def fn(b, r, c):
        for (rc, t), code in zip(cells, codes):
            if t not in SENDS and code in W_MOVED and b > W_AT:
                src = w_entry(rc, t)
                if src > 0x20000000:
                    uc.mem_write(src + 4, struct.pack("<f", ((b * 7 + rc[0] * 5 + rc[1] * 3) % 19) / 20))
    return fn


def w_cc(v):
    def fn():
        head = w32(MIDI_MGR + 0x204)
        for k, byte in enumerate((0xB0, W_CC, v)):
            uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
        e.w32(MIDI_MGR + 0x204, head + 3)
    return fn


def w_amount(rc, t, v):
    """the Amount of rc's slot set, its Source as it is"""
    def fn():
        c = fwrig.APP + 0x1840 + rc[0] * 0xF0 + rc[1] * 0x30
        for i in range(r16(c + 0x14)):
            a = w32(c + 0x10) + 12 * i
            if (r16(a + 6), r16(a + 8)) == (t, SLOT):
                slot_put(rc, t, SLOT, r16(a + 4), v)()
                return
    return fn


def mod_page(rc, t, slot):
    """the MOD page of pad rc, target t, opened on slot's Source row (as mod_pick); -> pick(the list's row)"""
    gui = w32(GUI_PTR)
    M, W_ = gui + MODV, gui + MODV + 0x5B0

    def vmsg(off, mid, c=0, d=0):
        uc.mem_write(SCR + 0x7C0, struct.pack("<HHIHHiii", mid, 0, TAG_MSG, 0, 0, c, d, 0))
        tcall(w32(w32(M) + off) & ~1, M, SCR + 0x7C0)

    def steps(n):
        for _ in range(n):
            assert s.step(), s.b.crashes
    uc.mem_write(fwrig.APP + 0x10, struct.pack("<IH", TAG_REF, rc[0] << 4 | rc[1]))
    tcall(SET_SCREEN, fwrig.APP, 0x13, t, 0)
    steps(3)
    uc.mem_write(M + 0x9E50, struct.pack("<H", t))
    vmsg(0x34, 0x66)
    steps(3)
    ids = [r16(W_ + i * ROW + ROW_ID) for i in range(w32(W_ + L_COUNT))]
    n = [i for i, pid in enumerate(ids) if pid == 0x53][slot]

    def pick(row):
        for o in (L_ROW, L_SEL):
            uc.mem_write(W_ + o, struct.pack("<I", n))
        vmsg(0x30, 0x3C, row, 0x53)
    return pick


class W:
    """a case: cells, the code each slot gets at W_AT (codes), Amount, the project, acts (both units') and lr_acts; ends: the
    block each cell's take is to be gone from; turn: cells the hand turns by the knob's message; on: the blocks every take is
    to play in; new: (REC, the turn, REC again): the take made there; eq: the user's turns land on the take's own values"""
    def __init__(self, cells, codes=None, fmt=0x20, amt=400, more=(), acts=None, at=W_AT, nb=W_NB, ends=None, start=True,
                 sync=0, users=(), extra=None, first=0, kfs=False, ui=None, late=False,
                 half=None, notes=0, uis=(), cut=None, on=None, new=None, eq=False, quiet=False):
        self.cells, self.codes, self.fmt, self.amt, self.at, self.nb = cells, codes, fmt, amt, at, nb
        self.more = W_MORE + (("lfobeatsync", sync),) + tuple(more)
        self.acts, self.start, self.users, self.first, self.kfs = acts or {}, start, users, first, kfs
        self.ends = ends if ends is not None else at
        self.cut, self.extra, self.ui, self.uis, self.late, self.half, self.notes = cut, extra, ui, uis, \
            late, half, notes
        self.on, self.new, self.eq, self.quiet = on, new, eq, quiet


W_LFO = {rc: '            <modsource dest="dualfilcutoff" src="lfo1" slot="2" amount="600"/>\n' for rc in W_PADS}
W_KEY = lambda c: (c.fmt, c.more, tuple(c.cells))   # noqa: E731
W_TURNED = {0x09, 0x0A, 0x04} | NOKNOB


def w_xml(C, lr):
    """the case's project; the other unit's slots: VEL at Amount 0 (stock gives the sounding notes of a Sample-type pad the new
    Source at once where the slot had one, else from the next note on: a slot of LIVE REC had one)"""
    ex = {rc: (C.extra or W_LFO).get(rc, "") for rc in W_PADS}
    if not lr:
        for rc, t in C.cells:
            ex[rc] += f'            <modsource dest="{NAME[t]}" src="velocity" slot="{SLOT}" amount="0"/>\n'
    return project(BOOTED, C.cells if lr else (), C.fmt, cc=False, more=C.more, extra=ex)


def w_run(C, lr=None):
    """one case, from its loaded project: LIVE REC's run (lr None), or the other unit's from LIVE REC's curve"""
    acts = {b: [a for a in v if not getattr(a, "hd_only" if lr is None else "lr_only", False)] for b, v in C.acts.items()}
    if C.codes:
        acts.setdefault(C.at, []).extend(slot_put(rc, t, SLOT, code, C.amt) for (rc, t), code in zip(C.cells, C.codes))
        if any(c == W_SRC["CC"] for c in C.codes):
            acts.setdefault(C.at + 8, []).append(w_cc(90))
            acts.setdefault(C.at + 22, []).append(w_cc(31))
    if C.ui:                                   # the MOD page of that parameter; the pick, in the block of the switch
        rc, t, row = C.ui
        pick = mod_page(rc, t, SLOT)
        for b, row_, hd in ((C.at, row, None),) + tuple(C.uis):   # (a later pick; hd: the other unit's instead)
            acts.setdefault(b, []).extend(hd if hd is not None and lr is not None else
                                          [(lambda r: lambda: pick(r))(row_), w_amount(rc, t, 400)])
    if C.start:
        acts.setdefault(0, []).insert(0, play)
    late = int(C.late and lr is not None)
    for b, rc, t, v in C.users:                # the user's own turns, in both units (late: a take yields in the next block)
        acts.setdefault(b + late, []).append(knob(rc, t, v))
    hand = None
    if lr is not None:
        hand = {}
        for i, (rc, t) in enumerate(C.cells):
            ln = lane_of(lr["rows"], rc, t)
            end = C.ends[i] if isinstance(C.ends, (list, tuple)) else C.ends
            on = [playing(L) and b < end for b, L in enumerate(ln)]
            val = lambda b: ln[b][1] if C.half is None or b < C.half else f32b(bf32(ln[b][1]) / 2)   # noqa: E731
            if t not in W_TURNED or (t == 0x04 and not dict(C.more).get("overdrive")):
                hand[(rc, t)] = {b: val(b) if on[b] else None for b in range(C.nb)}
                for b_, rc_, t_, v in C.users if C.eq else ():   # (its setting from there on: the very float the take had)
                    if (rc_, t_) == (rc, t):
                        hand[(rc, t)].update({b: val(b_ - 1) for b in range(b_ + 1, C.nb) if not on[b]})
                hand[(rc, t)].update({("h", i): L[1] if playing(L) else None for i, L in enumerate(lane_of(lr["hrows"], rc, t))})
                continue
            if C.fmt == 0x10 and t == 0x09 and PADS[rc] not in CLASS_B:
                hand[(rc, t)] = {b: val(b) if on[b] else None for b in range(C.nb)}   # (2.6: heard from the next note on)
                acts.setdefault(end, []).insert(0, knob(rc, t, W_K0[t]))
                continue
            cur = setting = W_K0[t]
            for b in range(C.nb):
                eff = setting if not on[b] else KNOB_OF[t](val(b)) if t in KNOB_OF else lr["kf"][b][(rc, t)][
                    PADS[rc] in CLASS_B]
                if eff != cur:
                    acts.setdefault(b, []).insert(1 if b == 0 and C.start else 0, knob(rc, t, eff))
                cur = eff
                for b_, rc_, t_, v in C.users:
                    if (b_ + late, rc_, t_) == (b, rc, t):
                        cur = setting = v
    play_ = [(rc, w_note(i, PADS[rc] == "Clip")) for i, rc in enumerate(sorted({rc for rc, _ in C.cells}))]
    if C.notes:
        play_ = [(rc, after("seq", i, C.notes)) for i, (rc, _) in enumerate(play_)]
    play_ += [(rc, after("seq", 0, C.at + 3)) for rc in W_TRIG if rc not in dict(play_)]
    if C.codes:
        play_.append(((2, 0), w_drive(C.cells, C.codes)))
    r = run(dict(p0=P0, nb=C.nb, cells=C.cells, play=play_, acts=acts, gui=2, warm=0,
                 knobs=[c for c in C.cells if c[1] in NOKNOB or c[1] == 0x04 and C.kfs]), hand)
    return r


def w_batch(C0, names, lrs=None):
    """the project of these cases loaded once, stopped (the takes start with PLAY, in block 0); each case from there"""
    load(w_xml(C0, lrs is None))
    for k in range(8):
        assert s.step(gui=True), s.b.crashes
    fx34_sends(300)
    if e.r8(CLK + 0x143):                      # the boot's transport records already: off (a case's first press starts a take)
        rec_press()
        assert s.step(gui=True)
    stop()
    for k in range(72):
        assert s.step(gui=k % 2 == 0), s.b.crashes
    w_moves()
    return {n: forked(lambda: w_run(W_CASES[n], None if lrs is None else lrs[n])) for n in names}


def w_cells(rate):
    return [(rc, t) for rc in W_PADS for t in (0xC8, rate, 0xD9)] + [((1, 3), 0x0B)]


W_CASES = {}
for _n, _c in W_SRC.items():                             # the matrix: every Source on all 16 lanes
    W_CASES[f"W:{_n}"] = W(w_cells(0x09), [_c] * 16)
W_CASES["W:pad 9"] = W(w_cells(0x09), [W_P9[(i + i // 4) % 4] for i in range(16)])


_mix = [W_SRC[n] for n in ("MODSEQ", "EXP1", "LFO2", "MODSEQ", "LFO3", "PUMP", "LFO2", "none", "ENV", "MODSEQ", "PTCH", "VEL",
                           "KEY", "MODSEQ", "LFO", "EXP2")]
_mix2 = _mix[5:] + _mix[:5]
_held = lambda v: lambda: uc.mem_write(CLK + 0x128D4, bytes([v]))   # noqa: E731  (the REC button's flag, transport stopped)
W_CASES["W:sync"] = W(w_cells(0x0A), _mix, sync=1)
W_CASES["W:sync2"] = W(w_cells(0x0A), _mix2, sync=1)
# a take of 2.6 (1 bar on the bar clock): the switch, and its Rates
W_CASES["W:26"] = W(w_cells(0x09), _mix, fmt=0x10)
# while stopped; the switch, then PLAY
W_CASES["W:stopped"] = W(w_cells(0x09), _mix2, acts={24: [stop], W_AT + 8: [play]}, ends=24)
# armed (REC pressed while stopped), then PLAY (nothing is left to record but the lanes picked since)
W_CASES["W:armed"] = W(w_cells(0x09), _mix, acts={20: [stop], 26: [_held(1)], 30: [_held(0)], W_AT + 6: [play],
                                                 W_AT + 30: [rec_press]}, ends=20)
# recording, the takes playing on untouched
W_CASES["W:rec"] = W(w_cells(0x09), _mix2, acts={14: [rec_press], W_AT + 24: [rec_press]})
# recording: lanes with no take yet, the knobs turned (the first take of each)
_turns = [(b, rc, t, v[i]) for i, b in enumerate((12, 19, 27, 34)) for rc in W_PADS
          for t, v in ((0xC8, (300, -500, 700, -100)), (0x09, (200, 900, 350, 650)), (0xD9, (700, 150, 900, 400)))]
W_CASES["W:rec0"] = W(w_cells(0x09), _mix, fmt=0, acts={4: [rec_press], W_AT + 24: [rec_press]}, users=_turns, ends=0, first=None)
# Clear instead of another Source
W_CASES["W:clear"] = W(w_cells(0x09), None, acts={W_AT: [clear_lanes(rc) for rc in W_PADS]})
W_CASES["W:clear26"] = W(w_cells(0x09), None, fmt=0x10, acts={W_AT: [clear_lanes(rc) for rc in W_PADS]})
W_CASES["W:clearsync"] = W(w_cells(0x0A), None, sync=1, acts={W_AT: [clear_lanes(rc) for rc in W_PADS]})
# MOD SEQ, then back to LIVE REC (waiting for its take: the knob alone), then MOD SEQ again


for _rc, _t in (((1, 3), 0xC8), ((0, 3), 0x09), ((1, 2), 0xD9)):
    _c = w_cells(0x09)
    W_CASES[f"W:back {PADS[_rc]} {SHORT[_t]}"] = W(
        _c, None, ends=[W_AT if c == (_rc, _t) else W_NB for c in _c], ui=(_rc, _t, 6),
        uis=((W_AT + 14, LR_ROW, [slot_put(_rc, _t, SLOT, 0, 0)]), (W_AT + 30, 6, None)))
# another slot of the takes' parameters set to another Source while they play
_other = lambda code: [slot_put(rc, t, 2, code, 300) for rc in W_PADS for t in (0xC8, 0x09)]   # noqa: E731
W_CASES["W:other"] = W(w_cells(0x09), None, acts={20: _other(W_SRC["CC"]), W_AT: _other(W_SRC["MODSEQ"]),
                                                 W_AT + 16: _other(W_SRC["EXP1"])}, ends=W_NB,
                       extra={(9, 9): ""})
# the pad pasted over by one that never held a take; the pad mode changed (Slicer -> Sample, Sample -> Slicer, Granular ->
# Sample), the takes playing on, then the switch


def _paste():
    for a, b in ((0x00, 0x13), (0x21, 0x03), (0x00, 0x12)):
        app_msg(0x29, a)
        app_msg(0x2A, b)


W_CASES["W:paste"] = W([c for c in w_cells(0x09) if c[0] in ((1, 3), (0, 3), (1, 2))], None,
                       acts={4: [lambda: tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)], W_AT: [_paste]}, notes=W_AT + 2)
def _mode(*to):
    """pads' modes changed in one block (its GUI calls run 3 or 4 audio blocks each: no take moves in them, no turn of the
    other unit's either, which would share the engine's mailbox with the pad's settings)"""
    def fn():
        for rc, v in to:
            knob_set(rc, 0x8B, v)
    fn.follow = True
    return fn


_modes = {13: [_mode(((0, 3), 0), ((1, 3), 2))], 18: [_mode(((1, 2), 0))]}   # (the knob takes', below)
_mcells = [c for c in w_cells(0x09) if c[1] != 0xD9]   # (a send's take knows no pad mode: lr_send)
for _rc, _v, _n in (((0, 3), 0, "Slicer to Sample"), ((1, 3), 2, "Sample to Slicer"), ((1, 2), 0, "Granular to Sample"),
                    ((0, 2), 0, "Clip to Sample")):
    W_CASES[f"W:mode {_n}"] = W(_mcells, _mix[:len(_mcells)], acts={13: [_mode((_rc, _v))]},
                                cut=13 if PADS[_rc] in ("Sample", "Granular") else None)
# knob takes (their int back on both of the cell's objects), Level with Saturation on
_kn = [((1, 3), t) for t in (0x5C, 0x8F, 0x90, 0x91, 0x92)] + [((0, 3), 0x5C), ((0, 2), 0x5C), ((1, 2), 0x5C), ((1, 0), 0x5C)]
W_CASES["W:knobs"] = W(_kn, _mix[:9], fmt=0x21, kfs=True, acts={W_AT + 20: [knob((1, 3), 0x8B, 2), knob((0, 3), 0x8B, 0)]})
W_CASES["W:knobmode"] = W(_kn, None, fmt=0x21, kfs=True, cut=0, acts={**_modes, W_AT: [stop]},
                          ends=[13 if t in A_NK[1:] else W_AT for _, t in _kn])
W_CASES["W:level"] = W([(rc, 0x04) for rc in W_PADS], _mix[:5], more=(("overdrive", 400),))
W_CASES["W:level0"] = W([(rc, 0x04) for rc in W_PADS], _mix2[:5])
# the pick itself, on the MOD page (seqpage.c lets the lane go in the GUI task, stock's notify writes the slot)
for _rc, _t, _row, _n in (((1, 3), 0x09, 6, "MODSEQ"), ((1, 3), 0x09, 4, "LFO2"), ((0, 3), 0xC8, 14, "EXP1"), ((0, 2), 0x09, 16, "PUMP"),
                          ((1, 2), 0xD9, 5, "LFO3"), ((1, 0), 0xC8, 0, "none")):
    _c = w_cells(0x09)
    W_CASES[f"W:ui {PADS[_rc]} {SHORT[_t]} {_n}"] = W(_c, None, ends=[W_AT if c == (_rc, _t) else W_NB for c in _c], ui=(_rc, _t, _row))
# the hand taking over from a Rate's take, its notes sounding on (heard from the block after the turn: C:X)
W_CASES["W:hand"] = W(w_cells(0x09), None, users=[(W_AT + 12, rc, 0x09, v) for rc, v in zip(W_PADS, (333, 720, 90, 980, 560))], late=True,
                      ends=[W_AT + 13 if t == 0x09 else W_NB for _, t in w_cells(0x09)])


# the takes' own Amount turned to 50 % while they play
def _half():
    for rc, t in _am:
        slot_put(rc, t, SLOT, next(lane_code(i) for k, i in lanes_now().items() if k == (0x100 + pidx(rc), t, SLOT)), 500)()


_am = [(rc, t) for rc, t in w_cells(0x09) if t != 0xD9]
_half.lr_only = True
W_CASES["W:amount"] = W(_am, None, acts={W_AT: [_half]}, ends=W_NB, half=W_AT)


# ---- E: the hand's turn onto the very value the take plays there (the engine's word does not change: only the turn's message
# says so): it takes over as any other turn, and after STOP, Clear, another Source, the end of a new take, the engine plays
# the setting, on every destination a take writes itself (Pitch, Start, Length, Loop Start, Loop End, Level with Saturation)
# and on those of the sum (Slice, Filter, Pan)
E_AT, E_STOP, E_PLAY, E_AGAIN, E_STOP2, E_NB = 62, 70, 94, 109, 120, 140   # (the takes play from block 0: 12 blocks a value;
#                                            the second turn within LR_GRACE of PLAY: the take plays on, against that hand)
E_INT = {0x04: lambda i: s_mdb(f32b(VALS[4][i])), 0xC8: lambda i: round(VALS[0xC8][i] * 1000), 0x62: lambda i: round(
    VALS[0x62][i] * 1000), 0x4E: lambda i: 1 + round(VALS[0x4E][i] * 15), **{t: v.__getitem__ for t, v in INTS.items()}}
_eknobs = [((0, 3), 0x5C), ((0, 2), 0x5C)] + [((1, 3), t) for t in A_NK] + [((1, 2), t) for t in A_NK]
_elevel = [(rc, t) for rc in W_PADS[:4] for t in (0x04, 0xC8, 0x62)] + [((0, 3), 0x4E)]
_eq = lambda cells, b, p0=0: [(b, rc, t, E_INT[t]((b - p0) // 12)) for rc, t in cells]   # noqa: E731
_esat = (("overdrive", 400),)
for _n, _c, _kw in (("knobs", _eknobs, dict(fmt=0x21)), ("level", _elevel, dict(more=_esat))):
    _u = _eq(_c, E_AT)
    _kw = dict(_kw, kfs=True, first=None, eq=True)
    # STOP; PLAY, another such turn just after it, STOP
    W_CASES[f"E:{_n}"] = W(_c, None, acts={E_STOP: [stop], E_PLAY: [play], E_STOP2: [stop]}, nb=E_NB, ends=E_NB, users=_u +
                           _eq(_c, E_AGAIN, E_PLAY), on={*range(E_AT + 1), *range(E_PLAY, E_STOP2)}, **_kw)
    # STOP in the turn's own block, in the next
    for _d in (0, 1):
        W_CASES[f"E:{_n} stop+{_d}"] = W(_c, None, acts={E_AT + _d: [stop]}, nb=E_AT + 26, ends=E_NB, users=_u,
                                         on={*range(E_AT + _d)}, **_kw)
    # Clear in the next block; another Source on seven of them, in the turn's own block and in the next
    W_CASES[f"E:{_n} clear"] = W(_c, None, acts={E_AT + 1: [clear_lanes(rc) for rc in W_PADS]}, nb=E_AT + 26, ends=E_NB, users=_u,
                                 on={*range(E_AT + 1)}, quiet=_n == "knobs", **_kw)
    for _d in (0, 1):
        W_CASES[f"E:{_n} none+{_d}"] = W(_c, [0] * 7, at=E_AT + _d, nb=E_AT + 26, users=_u, on={*range(E_AT + 1)} if _d else None,
                                         ends=[E_AT + _d] * 7 + [E_NB] * (len(_c) - 7), **_kw)
    # REC while they play, the turn, REC again: a new take, STOP
    _r = [c for c in _c if c[1] in NOKNOB or c[1] == 0x04]
    W_CASES[f"E:{_n} rec"] = W(_r, None, acts={E_AT - 6: [rec_press], E_AT + 12: [rec_press], E_AT + 50: [stop]}, nb=E_AT + 66, ends=E_NB,
                               users=_eq(_r, E_AT), on={*range(E_AT + 1), *range(E_AT + 12, E_AT + 50)},
                               new=(E_AT - 6, E_AT, E_AT + 12), quiet=_n == "knobs", **_kw)
# Level with Saturation: the takes' own Amount turned to 50 % while they play (heard in that very block); Saturation off while they
# play, then STOP: the knob back on both of a Clip's / Slicer's layers (notes over the ones sounding: the second one plays too)
_lv = [(rc, 0x04) for rc in W_PADS]


def _half_level():
    for rc, t in _lv:
        w_amount(rc, t, 500)()


_half_level.lr_only = True
W_CASES["E:amount"] = W(_lv, None, more=_esat, acts={W_AT: [_half_level]}, ends=W_NB, half=W_AT, kfs=True)
_over = {b: [(lambda rc, k: lambda: s.pad_msg(0x42, *rc, k, 90))(rc, k)] for b, rc, k in ((44, (0, 3), 57), (46, (0, 2), 57), (47, (0, 3), 58))}
W_CASES["E:sat off"] = W(_lv[:3], None, more=_esat, acts={18: [knob(rc, SAT, 0) for rc in W_PADS[:3]], W_AT: [stop], **_over})


# ---- G: FX 1-4 sends on pads that fall silent between their notes (every one-shot; stock mixes no send of a silent pad): the
# hand on a send is its fader, as the engine holds it, whether the pad sounds or not
G_T, G_O1, G_O2, G_NB = 131, 307, 404, 540      # REC at 0 .. G_T; an overdub G_O1 .. G_O2
G_PADS = [(0, 0), (0, 2), (0, 3), (2, 0)]
G_SENDS = [(rc, t) for rc in G_PADS[:3] for t in SENDS] + [((2, 0), 0xD9), ((2, 0), 0x14E)]   # (2, 0): its faders at 0
G_FILT, G_STILL, G_AGAIN = ((0, 0), 0xC8), ((1, 3), 0xD9), ((0, 3), 0xD9)   # the overdub's knob; a fader nobody moves (its
#                                                 pad plays); a fader moved again in the overdub, its pad silent
G_MORE = (("envrel", 50), ("samtrigtype", 1), ("quantsize", 0))


def g_set(rc, t, v):
    """the hand on the fader: FX 1 / FX 2 through the app's set message, FX 3 / FX 4 as the grid's bar sets them"""
    return (lambda: s.call(sym("fx34_send_set"), pidx(rc), t - 0x14E, v)) if t in (0x14E, 0x14F) else knob(rc, t, v)


def g_case(seed, first):
    """the turns, the notes: first: the block of the take's first note (0: the pads sound as REC is pressed)"""
    r = random.Random(seed)
    acts = {0: [rec_press], G_T: [rec_press], G_O1: [rec_press], G_O2: [rec_press]}
    for i, (rc, t) in enumerate(G_SENDS):
        at = sorted(set(r.sample(range(1, G_T - 1), 9)) | ({0} if i % 4 == 1 else set()) | ({G_T - 1} if i % 4 == 2 else set()))
        vals = [r.choice((0, r.randint(1, 1000), r.randint(300, 1000), 1000)) for _ in at]
        if rc == (2, 0):
            vals[2], vals[-1] = 640, 0           # opened by hand, closed at the end: the take plays with the fader at 0
        for b, v in zip(at, vals):
            acts.setdefault(b, []).append(g_set(rc, t, v))
    for b, v in ((G_O1 + 11, 500), (G_O1 + 40, -600), (G_O1 + 77, 250)):
        acts.setdefault(b, []).append(knob(*G_FILT, v))
    gap = [G_O1 + 30, G_O1 + 62]                 # the Slicer pad's notes in the overdub stay clear of these
    for b, v in zip((G_O1 + 45, G_O1 + 49, G_O1 + 58), (120, 930, 410)):
        acts.setdefault(b, []).append(g_set(*G_AGAIN, v))
    on = {}
    for rc in G_PADS + [G_STILL[0]]:
        b = first + r.randint(0, 6) if first else -12
        while b < G_NB:
            n = r.randint(5, 22)
            if not (rc == G_AGAIN[0] and b + n + 8 > gap[0] and b < gap[1]):
                on[(rc, b)] = n
            b += n + r.randint(12, 34)
    return acts, on


G_CASES = {"G:silent": (11, 14), "G:sounding": (12, 0)}


def g_run(name, hand=None):
    """hand None: the LIVE REC run. Else the same project without LIVE REC, its faders held where `hand` says"""
    acts, on = g_case(*G_CASES[name])
    load(project(BOOTED, G_SENDS + [G_FILT, G_STILL] if hand is None else (), 0, cc=False, more=G_MORE))
    for k in range(8):
        assert s.step(gui=True), s.b.crashes
    fx34_sends(300)
    for k in range(280):                       # (a load's own end switches recording off some 200 blocks later)
        assert s.step(gui=k % 2 == 0), s.b.crashes
    tcall(SET_SCREEN, fwrig.APP, 2, 0, 0)
    for _ in range(4):
        assert s.step(gui=True), s.b.crashes
    if e.r8(CLK + 0x143):
        rec_press()
        assert s.step(gui=True)

    def play_(b, r, c):
        for (rc, at), n in on.items():
            if rc == (r, c) and at == b:
                s.pad_msg(0x42, r, c, 60, 100)
            if rc == (r, c) and at + n == b:
                s.pad_msg(0x43, r, c, 60, 0)
    for b in range(-12, 0):
        for rc in G_PADS + [G_STILL[0]]:
            play_(b, *rc)
        assert s.step(gui=b % 2 == 0), s.b.crashes
    ids = {(pada(rc) if PADS[rc] not in CLASS_B else padb(rc)): rc for rc in PADS}
    snd, fade, kept = [], [], []
    uc.hook_add(UC_HOOK_CODE, lambda u, a, z, d: snd and snd[-1].add(ids.get(u.reg_read(UC_ARM_REG_R2) & 0xFFFFFFFF)),
                begin=sym("fx34_mix_b2"), end=sym("fx34_mix_b2"))
    ab = s.audio_block

    def seen(count=400_000_000):
        """each block: the pads that sound, and every fader's gain as that block's mix has it or would have it: the
        part that sounds the cell after its event drain, fx34.c's (nothing but the GUI task writes those)"""
        snd.append(set())
        if len(snd) in (G_O1, G_NB):              # before the overdub, and at the end
            kept.append(g_takes())
        ok = ab(count)
        fade.append({(rc, t): w32(poke_sites(rc, t)[0][0]) for rc, t in G_SENDS + [G_STILL]})
        return ok
    s.audio_block = seen
    res = run(dict(p0=BAR - 40, nb=G_NB, cells=G_SENDS + [G_FILT, G_STILL], play=[(rc, play_) for rc in G_PADS + [G_STILL[0]]],
                   acts=acts, gui=2, warm=0), hand)
    s.audio_block = ab
    assert len(fade) == len(snd) == G_NB, (len(fade), G_NB)
    return dict(res, fade=fade, snd=snd, kept=kept)


def g_takes():
    """{(owner, target): the take: loops, length, start, buffer, count, serial, its events' bytes} of the lanes that hold one"""
    pool, out = w32(ST), {}
    for key, v in lanes_now().items():
        a = pool + 32 + v[0] * 128
        if v[3]:
            out[key[:2]] = (v[6], bytes(uc.mem_read(a + 20, 16)), bytes(uc.mem_read(pool + 2080 + r16(a + 28) * 3072, 8 * r16(a + 30))))
    return out


def g_model(lr, rc, t, b):
    """the gain the send's take plays in block b (bits; None: the hand is heard): the fader the hand held at that place of
    the take, its pad sounding there or not"""
    f = lambda x: lr["fade"][x][(rc, t)]     # noqa: E731
    if b < G_T:
        return None
    if (rc, t) == G_AGAIN:
        if b >= G_O2:
            return f(G_O1 + (b - G_O2) % (G_O2 - G_O1))
        if any(f(x) != f(x - 1) for x in range(G_O1, b + 1)):
            return None                      # (its turn in the overdub: the old take gives way in that block)
    return f((b - G_T) % G_T)


def g_hand(name, lr):
    """the hand's run of a G case: the faders held where the model says, the overdub's Filter as its lane played"""
    return lambda: g_run(name, {**{(rc, t): {b: g_model(lr, rc, t, b) for b in range(G_NB)} for rc, t in G_SENDS},
                                **hand_of(lr, [G_FILT])})



# ================================================================================================ the runs
# long chains first (a case's LR, then its HAND from LR's curve as soon as it is in), the matrix after them
jobs = {}
for i, names in enumerate((("C:stopplay", "C:steal"), ("C:X", "C:cellmode"))):
    if any(want(n) for n in names):
        jobs[f"C:sc{i}"] = (lambda names: lambda: sc_batch(names))(names)
if want("C:reload"):
    jobs["C:reload/lr"] = reload_lr
if want("C:ui"):
    jobs["C:ui/lr"] = lambda: ui_run(True)
    if NEW:                                    # a free take's start and length are the presses': HAND at once
        jobs["C:ui/hand"] = lambda: ui_run(False)
for name, mk in LCASES.items():
    if want(name) and NEW:
        LCASES[name] = mk()
        jobs[name + "/lr"] = (lambda c: lambda: ui_run(True, U_=c))(LCASES[name])
        jobs[name + "/hand"] = (lambda c: lambda: ui_run(False, U_=c))(LCASES[name])
for name, C in S_CASES.items():
    if want(name) and NEW:
        jobs[name + "/lr"] = (lambda c: lambda: s_run(c))(C)
W_GROUPS = {}                                  # the W cases that share a project: loaded once, at most 9 a child
for name, C in W_CASES.items():
    if want(name) and NEW:
        W_GROUPS.setdefault(W_KEY(C), []).append(name)
W_GROUPS = {f"W+{i}.{j // 9}": ns[j:j + 9] for i, ns in enumerate(W_GROUPS.values()) for j in range(0, len(ns), 9)}
for g, names in W_GROUPS.items():
    jobs[g + "/lr"] = (lambda names: lambda: w_batch(W_CASES[names[0]], names))(names)
S26 = [((0, 0), 0x04), ((0, 2), 0x04), ((0, 3), 0x04), ((1, 2), 0x04)]
if want("S:26"):
    jobs["S:26/lr"] = matrix_lr(S26, 0x10, (("overdrive", 400),))
    jobs["S:26/hand"] = matrix_hand(S26, model10, (("overdrive", 400),))
if want("C:paste") and NEW:
    jobs["C:paste/lr"] = lambda: paste_run(True)
for name in G_CASES:
    if want(name) and NEW:
        jobs[name + "/lr"] = (lambda n: lambda: g_run(n))(name)
if want("C:show") and NEW:
    jobs["C:show"] = show_run
if want("C:owner"):
    if len(OWNER) == 2:
        jobs["C:owner/lr"] = owner_lr
    else:
        note(f"C:owner: the owner's preset (its Slicer pad's two takes) is not at {PRESET} (LRSND_PRESET): NOT checked")
for name, cells in FREE.items():
    if want(name):
        if NEW:
            jobs[name + "/lr"] = matrix_lr(cells, 0x20)
        else:
            note(f"{name}: free takes (format 0x20) are not in this build (no lr_soft): {len(cells)} cells NOT checked")
for name, cells in MATRIX.items():
    if want(name):
        jobs[name + "/lr"] = matrix_lr(cells, 0x10)
        jobs[name + "/hand"] = matrix_hand(cells, model10)
if want("C:envmod"):
    jobs["C:envmod"] = lambda: env_run(True)
    jobs["C:envmod-nob2"] = lambda: env_run(False)


def follow(name, res):
    """the HAND run a finished LR run makes possible"""
    if isinstance(res, Exception):
        return {}
    if name.startswith("C:sc"):
        return {"C:hb" + name[4:]: lambda: sc_batch(tuple(res), SC_HAND, res)}
    if name.startswith("F:") and name.endswith("/lr"):
        return {name[:-3] + "/hand": matrix_hand(FREE[name[:-3]], hand_of(res, FREE[name[:-3]]))}
    if name[:-3] in S_CASES and name.endswith("/lr"):
        return {name[:-3] + "/hand": (lambda c: lambda: s_run(c, res))(S_CASES[name[:-3]])}
    if name.startswith("W+") and name.endswith("/lr"):
        return {name[:-3] + "/hand": lambda: w_batch(W_CASES[list(res)[0]], list(res), res)}
    if name[:-3] in G_CASES and name.endswith("/lr"):
        return {name[:-3] + "/hand": g_hand(name[:-3], res)}
    if name == "C:reload/lr":
        return {"C:reload/hand": reload_hand(res)}
    if name == "C:owner/lr":
        return {"C:owner/hand": owner_hand(res)}
    if name == "C:paste/lr":
        return {"C:paste/hand": lambda: paste_run(False, res)}
    if name == "C:ui/lr" and not NEW:
        take = ui_take(res)
        return {"C:ui/hand": lambda: ui_run(False, take)}
    return {}


log(f"     {len(jobs)} runs (and the HAND runs that follow), {JOBS} at a time")
R = par(jobs, follow)
for sc in [n for n in R if n.startswith("C:sc") or n.startswith("C:hb")]:
    if not isinstance(R[sc], Exception):
        for name, res in R.pop(sc).items():
            R[name + ("/lr" if sc.startswith("C:sc") else "/hand")] = res
W_LR, W_HD = {}, {}
for g in W_GROUPS:
    for sfx, to in (("/lr", W_LR), ("/hand", W_HD)):
        r = R.pop(g + sfx, RuntimeError("no run"))
        if isinstance(r, Exception):
            check(f"{g}{sfx} ({', '.join(W_GROUPS[g])}): ran", False, str(r)[-1500:])
        else:
            to.update(r)
if os.environ.get("LRSND_DUMP"):
    pickle.dump({k: v for k, v in R.items() if not isinstance(v, Exception)}, open(os.environ["LRSND_DUMP"], "wb"))


# ================================================================================================ results
def round32(q):
    """the float32 nearest the exact rational q (ties to even), as a Python float"""
    from fractions import Fraction
    x = np.float32(float(q))
    best = None
    for c in (np.nextafter(x, np.float32(-np.inf)), x, np.nextafter(x, np.float32(np.inf))):
        d = abs(Fraction(float(c)) - q)
        if best is None or d < best[0] or (d == best[0] and (f32b(float(c)) & 1) == 0):
            best = (d, float(c))
    return best[1]


def fma_sum(sl, lo, hi):
    """stock's FUN_0806fb30 in float32: +0, then one fused multiply-add per slot in order (one rounding each), then
    the bounds"""
    from fractions import Fraction
    acc = 0.0
    for src, amt, val in sl:
        acc = round32(Fraction(acc) + Fraction(bf32(amt)) * Fraction(bf32(val)))
    v = bf32(lo) if acc < bf32(lo) else acc
    v = bf32(hi) if v > bf32(hi) else v
    return f32b(v)


def pairs():
    for name in sorted(n for n in R if n.endswith("/lr")):
        b_ = name[:-3]
        lr, hd = R.get(name), R.get(b_ + "/hand")
        if isinstance(lr, Exception) or isinstance(hd, Exception) or hd is None:
            check(f"{b_}: ran", False, str(lr if isinstance(lr, Exception) else hd)[-1500:])
            continue
        yield b_, lr, hd


for name, res in R.items():
    if isinstance(res, Exception) and not name.endswith("/lr") and not name.endswith("/hand"):
        check(f"{name}: ran", False, str(res)[-1500:])
for name, lr, hd in pairs():
    if name[0] == "L" or name in S_CASES or name in G_CASES:
        continue
    if name == "S:26":
        cell_checks(name, lr, hd, S26, model10)
        continue
    if name[0] in "MF" and name[1] in "0123456789:":
        cells = MATRIX.get(name) or FREE[name]
        model = model10 if name[0] == "M" else "free"
        cell_checks(name, lr, hd, cells, model)
        if any(c[0] in F0 for c in cells):
            fader0_check(name, lr, [c for c in cells if c[0] in F0], model)
    elif name == "C:X":
        cell_checks(name, lr, hd, SC_LANES)
        ln = lane_of(lr["rows"], (0, 0), 0xC8)
        yb = next((b for b in range(TURN, len(ln)) if not (ln[b] and ln[b][2] & 1)), None)
        nxt = next(b for b in range(TURN + 1, len(ln)) if lr["pos"][b] % BAR < lr["pos"][b - 1] % BAR)
        check(f"C:X override (Sample Filter turned at block {TURN}): the take yields to the hand within one block (it "
              f"yields at block {yb}: the engine's tick runs before its message drain)", yb in (TURN, TURN + 1), yb)
        held = [b for b in range(yb or TURN, nxt) if ln[b] and ln[b][2] & 1]
        back = [b for b in range(nxt, len(ln)) if ln[b] and ln[b][2] & 1]
        check(f"C:X override: the hand holds the take off until its next start (block {nxt}), then the take plays "
              f"again to the end", not held and len(back) == len(ln) - nxt, (held[:4], len(back), len(ln) - nxt))
        eq, d = same_sums(lr, hd, {(0, 0)}, TURN)
        check("C:X override: from the turn on, every evaluation of the Sample pad = the hand's (the hand, then the take "
              "again, never hand + take, idle voices included)", eq, d)
        for rc, t in [((1, 2), 0x04), ((1, 2), 0xC8)]:
            gone = all(not (L and L[3]) for L in lane_of(lr["rows"], rc, t)[SETUP + 2:])
            check(f"C:X clear {PADS[rc]}{rc} {SHORT[t]}: the take empty from the block after Clear", gone)
        zero = [x for x in lr["sums"] if x[1][1] == (1, 2) and x[1][2] in (TA[0x04], TA[0xC8]) and x[0] > SETUP + 1
                and x[2] == 0]
        check("C:X clear: then no evaluation of the Granular pad hears 0.0 (the knob on every voice, idle ones "
              "included)", not zero, zero[:3])
        for rc in [(0, 1), (0, 2)]:
            ln2 = lane_of(lr["rows"], rc, 0xC8)
            gap = [b for b in range(len(ln2)) if not (ln2[b] and ln2[b][2] & 1)]
            check(f"C:X amount {PADS[rc]}{rc} Filter (its own slot written again at block {SETUP}): the take plays in "
                  f"every block, the setup's included", not gap, gap[:4])
    elif name == "C:cellmode":
        # the audio after the switch back differs below 2 LSB on one channel for a few blocks where the Sample-mode
        # voice is cut (stock reads more than the sums there: the knob itself, which a take leaves where it was):
        # measured and reported; every sum is compared over the whole run
        cell_checks(name, lr, hd, SC_LANES, audio_to=CM2)
        acts = sorted({a[(0, 3)] for a in lr["act"] if (0, 3) in a})
        check(f"C:cellmode: the Slicer cell was Sample then Slicer again (active A/B {acts})", acts == [(0, 1), (1, 0)])
        for rc, t in [((0, 3), 0xC8), ((0, 3), 0x11)]:
            ok, nbad, ex = heard(lr, rc, t)
            na = sum(1 for b, k, v in lr["sums"] if k[1] == rc and k[0] == "A" and CM1 < b < CM2)
            check(f"C:cellmode {SHORT[t]}: the take heard on the cell's sounding object each time ({ok} evaluations, "
                  f"{na} of them as a Sample pad)", nbad == 0 and ok > 0 and na > 0, (nbad, ex, na))
        eq, d = same_audio(lr, hd, CM2)
        if not eq:
            x = np.frombuffer(lr["aud"], "<i4")[CM2 * 1024:].astype(np.int64)
            y = np.frombuffer(hd["aud"], "<i4")[CM2 * 1024:].astype(np.int64)
            note(f"C:cellmode: after the switch back the audio differs from the hand's in {d[1]} words, at most "
                 f"{int(np.abs(x - y).max())} (1 LSB = 256)")
    elif name == "C:stopplay":
        cell_checks(name, lr, hd, SC_LANES)
        st_ = [b for b in range(31, 66) for rc, t in SC_LANES if playing(lane_of(lr["rows"], rc, t)[b])]
        check("C:stopplay: no take plays while stopped (the knob alone)", not st_, st_[:5])
        back = [(rc, t) for rc, t in SC_LANES if not all(playing(L) for L in lane_of(lr["rows"], rc, t)[67:])]
        check("C:stopplay: every take plays again from PLAY on", not back, back)
    elif name == "C:steal":
        cell_checks(name, lr, hd, [c for c in SC_LANES if c[0] == (0, 0)])
        mine = [x for x in lr["sums"] if x[1][1] in ((1, 3), (2, 0))]
        check(f"C:steal: the other pads' voices ({len(mine)} evaluations) hear their own knob only (= HAND)",
              mine == [x for x in hd["sums"] if x[1][1] in ((1, 3), (2, 0))] and len(mine) > 0)
        ids = {x[1][3] for x in mine} & {x[1][3] for x in lr["sums"] if x[1][1] == (0, 0)}
        check(f"C:steal: the LIVE REC pad played on voices the other pads owned ({len(ids)} of them)", len(ids) > 0)
    elif name == "C:owner":
        cell_checks(name + " (the owner's two Slicer takes, every event, on a Slicer pad)", lr, hd, OWNER_CELLS, "any")
    elif name == "C:paste":
        cell_checks(name, lr, hd, PS_LANES + PS_COPIES)
        bad, first = [], []
        for (rc, t), (rc2, _) in zip(PS_LANES, PS_COPIES):
            a, c = lane_of(lr["rows"], rc, t), lane_of(lr["rows"], rc2, t)
            on = [b for b, L in enumerate(c) if playing(L)]
            first.append(on[0] if on else None)
            if not on or not PS_AT <= on[0] <= PS_AT + 34 or on != list(range(on[0], PS_NB)):   # (16 frames, 2 blocks each)
                bad.append((PADS[rc2], SHORT[t], "plays from", on[:1], "blocks", len(on)))
            bad += [(PADS[rc2], SHORT[t], b, a[b] and hex(a[b][1]), hex(c[b][1])) for b in on
                    if b < PS_CLEAR and (not playing(a[b]) or a[b][1] != c[b][1] or a[b][0] == c[b][0])][:2]
            if any(playing(L) or (L and L[3]) for L in a[PS_CLEAR + 1:]):
                bad.append((PADS[rc], SHORT[t], "still there after Clear"))
        check(f"C:paste: each copy plays from a lane of its own (from blocks {first}, pasted at {PS_AT}), its original's value "
              f"in every block, to the end; Clear at {PS_CLEAR} empties the originals alone", not bad, bad[:4])
        check("C:paste: UNDO (0x11e, after a sequence's CLR) ran once in both runs, and every pad's slots, every lane and its "
              "take are byte for byte as before it", lr["undo"] == (1, True) and hd["undo"] == (1, True),
              (lr["undo"], hd["undo"]))
    elif name == "C:reload":
        cell_checks(name, lr, hd, SC_LANES)
        back = [(rc, t) for rc, t in SC_LANES if not any(playing(L) for L in lane_of(lr["rows"], rc, t)[RL_AT + 10:])]
        check("C:reload (the Projects screen's load, the unit's order): every take plays again after it", not back,
              back)
if "C:ui/lr" in R and "C:ui/hand" in R:
    lr, hd = R["C:ui/lr"], R["C:ui/hand"]
    if isinstance(lr, Exception) or isinstance(hd, Exception):
        check("C:ui: ran", False, str(lr if isinstance(lr, Exception) else hd)[-1500:])
    else:
        st0, tl0 = ui_take(lr)
        check(f"C:ui: the take began at block {UI_START} ({'the press: a free take' if NEW else 'the bar line: 2.6'}; "
              f"recording seen from block {st0}, the take {tl0} blocks)", st0 == UI_START and (tl0 == UI_T or not NEW),
              (st0, tl0))
        end = len(lr["rows"]) - 1
        for rc, t, vals in UI_LANES:
            L = lane_of(lr["rows"], rc, t, UI_SLOT)[end]
            check(f"C:ui {PADS[rc]}{rc} {SHORT[t]}: the knob turns recorded a take", bool(L and L[3]), L)
            npl = sum(1 for L_ in lane_of(lr["rows"], rc, t, UI_SLOT) if L_ and L_[2] & 1)
            if (rc, t) in UI_KNOBS:            # the knob's own int: the field the engine reads, every block = HAND's
                cls = PADS[rc] in CLASS_B
                kl = [k[(rc, t)][1 if cls else 0] for k in lr["kf"]]
                kh = [k[(rc, t)][1 if cls else 0] for k in hd["kf"]]
                bad = [(b, x, y) for b, (x, y) in enumerate(zip(kl, kh)) if x != y]
                pl = [b for b, L_ in enumerate(lane_of(lr["rows"], rc, t, UI_SLOT)) if L_ and L_[2] & 1]
                check(f"C:ui {PADS[rc]}{rc} {SHORT[t]}: a knob take (LR_LOOPS_KNOB), it replays ({npl} blocks) and the "
                      f"knob int the engine reads ({'B + 0xa80' if cls else hex(KNOB_A[t])}) = the hand's in every block "
                      f"({len(set(kl[b] for b in pl))} values while it plays)",
                      bool(L and L[6] == 4) and npl >= 20 and not bad and len(set(kl[b] for b in pl)) >= 8,
                      (L and L[6], npl, bad[:4]))
                continue
            ok, nbad, ex = heard(lr, rc, t, UI_SLOT)
            check(f"C:ui {PADS[rc]}{rc} {SHORT[t]}: the take replays ({npl} blocks), heard = the lane while it plays "
                  f"({ok} "
                  f"evaluations)", nbad == 0 and npl >= 20, (npl, nbad, ex))
        with_note = sorted({(rc, SHORT[t], b) for rc, t in UI_KNOBS for off in UI_TURN
                            for b in range(UI_START + off + tl0, end + 1, max(tl0, 1))
                            if (b - 3 * [r for r, _ in UI_PLAY].index(rc)) % 24 == 0})
        check(f"C:ui: (the case) knob takes' turns replayed in the very block of a note-on of their pad: {with_note[:4]}",
              len(with_note) >= 2 or not NEW, with_note)
        cells = {rc for rc, _, _ in UI_LANES}
        eq, d = same_sums(lr, hd, cells)
        check("C:ui: every evaluation's sum = the hand's (recording, then the replay = the turns repeated)", eq, d)
        eq, d = same_audio(lr, hd)
        check("C:ui: the audio = the hand's, byte for byte (recording and replay)", eq, d)
for name, C in LCASES.items():
    lr, hd = R.get(name + "/lr"), R.get(name + "/hand")
    if lr is None or isinstance(lr, Exception) or isinstance(hd, Exception):
        continue                               # (not asked for; an exception: a failure above)
    rcs = {rc for rc, _, _ in C.lanes}
    ml, mh = rate_moves(lr, rcs), rate_moves(hd, rcs)
    for rc, t, vals in C.lanes:
        ln = lane_of(lr["rows"], rc, t, UI_SLOT)
        pl = [b for b, L in enumerate(ln) if L and L[2] & 1]
        nv = len({ln[b][1] for b in pl})
        cls, off = ("B", TB[t]) if PADS[rc] in CLASS_B else ("A", TA[t])
        if t in RATES:
            mine = lambda m: {k: v for k, v in m.items() if k[1] == rc and k[2] == off}   # noqa: E731
            a, h = mine(ml), mine(mh)
            during = sum(1 for v in a.values() for b, _ in v if b >= UI_END)
            check(f"{name} {PADS[rc]}{rc} {SHORT[t]}: the take recorded, it replays ({len(pl)} blocks, {nv} values), and "
                  f"the rate its LFO runs at moves when the hand's does, to the same value, on every voice / layer, "
                  f"sounding ones included ({during} moves in the replay)",
                  bool(ln[-1] and ln[-1][3]) and len(pl) >= 120 and nv >= 8 and during >= 7 and a == h,
                  (len(pl), nv, during, next(((k, a.get(k, [])[-4:], h.get(k, [])[-4:]) for k in sorted(set(a) | set(h))
                                              if a.get(k) != h.get(k)), None)))
        else:
            ok, nbad, ex = heard(lr, rc, t, UI_SLOT)
            check(f"{name} {PADS[rc]}{rc} {SHORT[t]}: the take recorded, it replays ({len(pl)} blocks, {nv} values), heard = "
                  f"the lane in every evaluation while it plays ({ok})",
                  bool(ln[-1] and ln[-1][3]) and len(pl) >= 120 and nv >= 8 and nbad == 0 and ok >= 60,
                  (len(pl), nv, ok, nbad, ex))
    rest = lambda r: dict(r, sums=[x for x in r["sums"] if x[1][2] not in   # noqa: E731
                                   ((TB if x[1][0] == "B" else TA)[t] for t in RATES)])
    eq, d = same_sums(rest(lr), rest(hd), rcs)
    check(f"{name}: every other evaluation's sum = the hand's", eq, d)
    eq, d = same_audio(lr, hd)
    check(f"{name}: the audio = the hand's turns repeated, byte for byte, recording and replay (the LFOs on the seven "
          f"Filters)", eq, d)
for name, C in S_CASES.items():
    lr, hd = R.get(name + "/lr"), R.get(name + "/hand")
    if lr is None or isinstance(lr, Exception) or isinstance(hd, Exception):
        continue                               # (not asked for; an exception: a failure above)
    pads = list(C.cells) + ([C.paste[2]] if getattr(C, "paste", None) else [])
    for n, rc in enumerate(pads):
        ln = lane_of(lr["rows"], rc, 0x04, C.slot)
        pl = {b: s_mdb(L[1]) for b, L in enumerate(ln) if playing(L)}
        if C.ui:                               # the hand's turns, at their places of each pass
            vals = [max(-64000, s_cc_mdb(v)) for v in S_CCV] if rc == C.ccpad else [max(-64000, v) for v in S_TURNS[n % 3]]
            m0, m1 = getattr(C, "muted", {}).get(rc, (0, 0))
            want_ = {}
            for a, z in C.passes:
                for b in range(a, z):
                    if not m0 <= b < m1:
                        want_[b] = ([0] + vals)[sum(1 for o in UI_TURN if o <= (b - a) % UI_END)]
            if rc == C.ccpad:                  # (the GUI frame a controller's move is seen in: some blocks later)
                bad = [(b, v) for b, v in want_.items() if pl.get(b) != v and
                       not any(0 <= (b - C.passes[0][0]) % UI_END - o < 8 for o in UI_TURN)]
            else:
                bad = [(b, v, pl.get(b)) for b, v in want_.items() if pl.get(b) != v]
            check(f"{name} {PADS[rc]}{rc} Level: the take recorded with Saturation there, it replays the hand's turns in "
                  f"their blocks ({len(want_)} blocks, {len(set(pl.values()))} values)",
                  not bad and set(pl) == set(want_) and len(set(pl.values())) >= 8,
                  (ln[-1] and ln[-1][3], len(pl), len(want_), bad[:4], sorted(set(pl) ^ set(want_))[:4]))
        else:
            check(f"{name} {PADS[rc]}{rc} Level: the loaded take plays ({len(pl)} blocks, {len(set(pl.values()))} values)",
                  len(pl) >= 36 and len(set(pl.values())) >= 3, (len(pl), sorted(set(pl.values()))))
    eq, d = same_sums(lr, hd, set(pads))
    check(f"{name}: every evaluation's sum = the hand's ({len(lr['sums'])})", eq, d)
    n = getattr(C, "audio_to", C.nb) * 4096
    eq, d = same_audio(dict(lr, aud=lr["aud"][:n]), dict(hd, aud=hd["aud"][:n]))
    check(f"{name}: the audio = the hand's turns, byte for byte ({n} bytes)", eq and any(lr["aud"][:n]), d)
def g_results(name, lr, hd):
    """FX 1-4 takes on pads that fall silent between their notes (G)"""
    k0, k1 = lr["kept"]
    owner = lambda rc, t: (0x100 + pidx(rc), t)   # noqa: E731
    lens = {c: (k0.get(owner(*c)) or (0, bytes(16)))[1][:4] for c in G_SENDS}
    check(f"{name}: REC with every fader moved, the pads silent and sounding: each send a take of the time between the two "
          f"presses ({len(G_SENDS)} takes, {G_T} blocks)", all(v == struct.pack("<I", G_T) for v in lens.values()),
          [(PADS[rc], SHORT[t]) for (rc, t), v in lens.items() if v != struct.pack("<I", G_T)])
    check(f"{name}: a fader nobody moved, its pad playing notes with gaps: no take, in the take or the overdub",
          owner(*G_STILL) not in k0 and owner(*G_STILL) not in k1)
    bad, seen, gaps = [], 0, {}
    for rc, t in G_SENDS:
        mx, ln, held = mixes_of(lr, rc, t), lane_of(lr["rows"], rc, t), 0
        for b in range(G_NB):
            if rc not in lr["snd"][b]:
                if mx.get(b):
                    bad.append((PADS[rc], SHORT[t], b, "mixed, its pad silent"))
                continue
            w = g_model(lr, rc, t, b)
            x = lr["fade"][b][(rc, t)] if w is None else w
            if t in (0xD9, 0xDA):
                got, wanted = mx.get(b, []), [x] if x else []
            else:
                got, wanted = (playing(ln[b]) and ln[b][1], w) if w is not None else (0, 0)
            if got != wanted:
                bad.append((PADS[rc], SHORT[t], b, got, wanted))
            seen += w is not None
            held += w is not None and rc not in lr["snd"][(b - G_T) % G_T] and (rc, t) != G_AGAIN
        gaps[(PADS[rc], SHORT[t])] = held
    check(f"{name}: in every block a pad sounds its send is mixed at the fader the hand held at that place of the take, bit for "
          f"bit ({seen} mixes replayed; {sum(gaps.values())} of them at places where the pad was silent as it was recorded)",
          not bad and min(v for k, v in gaps.items() if k != (PADS[G_AGAIN[0]], SHORT[G_AGAIN[1]])) >= 15, (len(bad), bad[:4], gaps))
    same = [c for c in G_SENDS if c != G_AGAIN]
    diff = [(PADS[rc], SHORT[t]) for rc, t in same if not k0.get(owner(rc, t)) or k0.get(owner(rc, t)) != k1.get(owner(rc, t))]
    check(f"{name}: an overdub of the Filter (and of one fader, its pad silent): the {len(same)} takes of the sends not touched "
          f"stay as they were, bit for bit", not diff and owner(*G_FILT) in k1 and owner(*G_FILT) not in k0 and
          k1.get(owner(*G_AGAIN), (0, b""))[1][:4] == struct.pack("<I", G_O2 - G_O1), diff[:4])
    pads = {rc for rc, _ in G_SENDS + [G_STILL]}
    eq, d = same_sums(lr, hd, pads)
    check(f"{name}: every evaluation's sum = the hand's ({len(lr['sums'])})", eq, d)
    eq, d = same_audio(lr, hd)
    check(f"{name}: the audio = the hand's, its faders held at those gains, byte for byte ({len(lr['aud'])} bytes)",
          eq and any(lr["aud"]), d)


for name, lr, hd in pairs():
    if name in G_CASES:
        g_results(name, lr, hd)


def w_results(name, C, lr, hd, none=None):
    pads = {rc for rc, _ in C.cells}
    ends = C.ends if isinstance(C.ends, (list, tuple)) else [C.ends] * len(C.cells)
    bad = []
    for (rc, t), end in zip(C.cells, ends):
        if C.first is None:
            break
        if t in SENDS:                         # (played by its mix: the audio stands for it)
            continue
        ln = lane_of(lr["rows"], rc, t)
        pl = [b for b, L in enumerate(ln) if playing(L)]
        if len([b for b in pl if b < end]) < end - C.first - 4 or [b for b in pl if b > end and end < C.nb]:
            bad.append((PADS[rc], SHORT[t], len(pl), pl[-1:] or None))
    if C.first is not None:
        check(f"{name}: every take plays up to its block and no further ({len(C.cells)} cells)", not bad, bad[:4])
    if C.on is not None:
        bad = [(PADS[rc], SHORT[t], d[:4]) for rc, t in C.cells for d in
               [sorted({b for b, L in enumerate(lane_of(lr["rows"], rc, t)) if playing(L)} ^ C.on)] if d]
        check(f"{name}: every take plays in its blocks and no other: the turn onto its own value takes over as any ({len(C.cells)} "
              f"cells, {len(C.on)} blocks)", not bad, bad[:4])
    if C.new:                                  # the take made: the setting up to the turn's place, then what it was turned to
        r0, tn, r1 = C.new
        bad, kv = [], lambda rc, t, b, L: lr["kf"][b][(rc, t)][PADS[rc] in CLASS_B] if t in NOKNOB else KNOB_OF[t](L[1])   # noqa: E731
        for b_, rc, t, v in C.users:
            got = [kv(rc, t, b, L) for b, L in enumerate(lane_of(lr["rows"], rc, t)) if b >= r1 and playing(L)]
            exp = [W_K0[t] if (b - r1) % (r1 - r0) < tn - r0 else v for b in range(r1, C.on and max(C.on) + 1)]
            if got != exp:
                bad.append((PADS[rc], SHORT[t], got[:20], exp[:20]))
        check(f"{name}: the turn onto the old take's own value is recorded at its place ({len(C.users)} takes)", not bad, bad[:2])
    objs = lambda r: dict(r, sums=[x for x in r["sums"] if x[1][2] not in   # noqa: E731
                                   ((TB if x[1][0] == "B" else TA)[t] for t in RATES)])
    snd = lambda r: dict(r, sums=[x for x in r["sums"] if x[1][1] in pads and   # noqa: E731
                                  r["act"][x[0]].get(x[1][1], (1, 1))[x[1][0] == "B"]])   # (the cell's object that sounds)
    ma, mh = rate_moves(snd(lr), pads), rate_moves(snd(hd), pads)
    if C.notes:                                # (no note before: a silent pad's turns; from the notes on, the values alone)
        ma, mh = ({k: {v for b, k_, v in snd(r)["sums"] if k_ == k and b >= C.notes} for k in {x[1] for x in snd(r)["sums"]}
                   if k[2] in ((TB if k[0] == "B" else TA)[t] for t in RATES)} for r in (lr, hd))
    check(f"{name}: the rate every sounding voice's / layer's LFO runs at = the unit's whose slot never was LIVE REC",
          ma == mh and ma, next(((k, list(ma.get(k, []))[-4:], list(mh.get(k, []))[-4:]) for k in sorted(set(ma) | set(mh), key=str)
                                 if ma.get(k) != mh.get(k)), len(ma)))
    lr, hd = objs(lr), objs(hd)
    if C.quiet:                                # (a knob's int with no source on its sum any more, 0: stock sums it no more)
        nk = {("B", TB[0x5C])} | {("A", TA[t]) for t in A_NK}
        lr, hd = (dict(r, sums=[x for x in r["sums"] if x[2] or (x[1][0], x[1][2]) not in nk]) for r in (lr, hd))
    if C.cut == 0:                             # (the ints: a Sample pad's Pitch slot as a Slicer's is no VEL's there)
        lr, hd = (dict(r, sums=[x for x in r["sums"] if x[1][1] != (1, 3)]) for r in (lr, hd))
    eq, d = same_sums(lr, hd, pads)
    check(f"{name}: every evaluation's sum = the unit's whose slot never was LIVE REC ({len(lr['sums'])})", eq, d)
    if C.kfs:
        ks = [(b, k) for b in range(C.nb) for k in lr["kf"][b] for o in (0, 1) if lr["kf"][b][k][o] != hd["kf"][b][k][o] and
              (b != C.at and k[1] != 0x04 or lr["act"][b][k[0]][o])]   # (its silent object: from the block after; Level's
        #                                                                     take writes the sounding one alone)
        check(f"{name}: the knob ints of both of each cell's objects = that unit's, every block", not ks,
              [(b, PADS[k[0]], SHORT[k[1]], lr["kf"][b][k], hd["kf"][b][k]) for b, k in ks[:3]])
    if C.cut == 0:
        return
    if C.cut:                                  # a Sample-type pad's voice cut by the mode change: stock reads the knob's own
        d = [np.frombuffer(r["aud"], "<i4")[C.cut * 1024:].astype(np.int64) for r in (lr, hd)]   # float there (which the
        d = (d[0] - d[1] + (1 << 23)) % (1 << 24) - (1 << 23)   # other unit's hand moves, a take leaves), as C:cellmode's note
        note(f"{name}: from the mode change on the audio differs from that unit's by at most {int(np.abs(d).max())} of 2^23")
        lr, hd = (dict(r, aud=r["aud"][:C.cut * 4096]) for r in (lr, hd))
    eq, d = same_audio(lr, hd)
    if lr["hidden"] or hd["hidden"]:
        note(f"{name}: {lr['hidden']} / {hd['hidden']} audio blocks ran inside the GUI calls (not recorded)")
    check(f"{name}: the audio = that unit's, byte for byte ({len(lr['aud'])} bytes)", eq and any(lr["aud"]), d)


def w_heard(name, C, r, none):
    """(the case) the new Source moves the sound: on how many cells its sums differ from the case with Source none"""
    a = [x for x in r["sums"] if x[0] > C.at]
    b = {(x[0], x[1]): x[2] for x in none["sums"]}
    return {(PADS[x[1][1]], x[1][2]) for x in a if b.get((x[0], x[1]), x[2]) != x[2]}


for name in W_CASES:
    if name in W_LR and name in W_HD:
        w_results(name, W_CASES[name], W_LR[name], W_HD[name])
        if name[2:] in W_SRC and "W:none" in W_HD and name != "W:none":
            n = w_heard(name, W_CASES[name], W_HD[name], W_HD["W:none"])
            check(f"{name}: (the case) the new Source moves the sums (on {sorted({k for k, _ in n})}, {len(n)} parameters)",
                  len({k for k, _ in n}) >= 3, sorted(n))
if "C:show" in R and not isinstance(R["C:show"], Exception):
    r = R["C:show"]
    for key, page, pre in (("pos", "the Pos page's rows", {0x8F: "", 0x90: ""}),   # (its Loop rows are below the fold)
                           ("wave", "the Waveform screen's knobs", {0x8F: "Str: ", 0x90: "Len: ", 0x91: "LpStr: ",
                                                                   0x92: "LpEnd: "})):
        ts = sorted(pre)
        bad, vals = [], {t: set() for t in ts}
        for ints, labs in r[key]:
            cyan = {x for x, c in labs if c == 5}
            for t in ts:
                vals[t].add(ints[t])
                if ints[t] not in INTS[t] or pre[t] + str(ints[t]) not in cyan:
                    bad.append((SHORT[t], ints[t], sorted(cyan)[:6]))
        check(f"C:show: {page} draw in cyan the very ints the takes play (the engine's pad), at each of {len(r[key])} draws "
              f"({ {SHORT[t]: len(v) for t, v in vals.items()} } values)", not bad and all(len(v) >= 6 for v in vals.values()),
              bad[:3])
        ints, labs = r[key + "_stopped"][0]
        check(f"C:show: stopped, {page} show the settings (no cyan number)", not [x for x, c in labs if c == 5 and
              any(ch.isdigit() for ch in x)] and any(x.endswith(str(FRS)) for x, c in labs), [x for x in labs if x[1] == 5][:6])
for name in ("C:envmod", "C:envmod-nob2"):
    r = R.get(name)
    if r is None or isinstance(r, Exception):
        continue
    b2 = name == "C:envmod"
    ev = [x for x in r["rec"] if x[0] == r["P"]]
    srcs = {v[0] for v in r["ents"].values()}
    exp = {r["env"], r["lfo"][0], r["lfo"][1]}
    if b2:
        check(f"C:envmod: ENV / LFO 2 / LFO 3 on the Slicer's Slice knob attached to pad + 0xa90 (entries "
              f"{ {j: hex(v[0]) for j, v in r['ents'].items()} })", exp <= srcs, sorted(hex(a) for a in exp - srcs))
        model = [x for x in ev if x[1] == fma_sum(x[3], x[4], x[5])]
        check(f"C:envmod: the Slice sum = stock's float32 sum of knob + Amount x source in every evaluation "
              f"({len(model)}/{len(ev)}, {len({x[1] for x in ev})} values)",
              ev and len(model) == len(ev) and len({x[1] for x in ev}) > 1, ev[:1])
    else:
        check("C:envmod without bank 2: the Slice knob as 2.6 (no ENV / LFO 2 / LFO 3 entry attached)",
              not (exp & srcs), sorted(hex(a) for a in exp & srcs))
    evc = [x for x in r["rec"] if x[0] == r["cut"]]
    check(f"C:envmod{'' if b2 else ' without bank 2'}: LFO 2 on the Filter (2.6's path): its sum = stock's float32 sum "
          f"in every evaluation ({len(evc)})", evc and all(x[1] == fma_sum(x[3], x[4], x[5]) for x in evc))

log(f"{len(FAILS)} failed, {len(NOTES)} notes, {time.time() - T0:.0f} s")
sys.exit(1 if FAILS else 0)
