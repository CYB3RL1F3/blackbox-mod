"""The grey needle (2.7, ccvis.c, bank 2): a big knob with a slot from a non-MIDI source shows, under its white
needle, a grey one at the value the engine plays now; the Mixer shows a grey Pan marker the same way. Whole firmware
under Unicorn (fwrig.Sim: boot, the GUI / disk / audio tasks), bank 2 live unless said, flush-to-zero + default-NaN on
(stock's reset sets them on the unit, 0x080403e4). Clip / Slicer pads render only once the transport position is past
0 (FUN_08067fa4 @0x080687e4): the boot's own stop is held off until then, then made (test_filtamt.py's method).

Checked:
 1. THE VALUE IS THE ENGINE'S. Every grey knob's sum, as the GUI runs it (stock's FUN_0806fb30 on a copy: its store
    @0x0806fbc6 hooked), is matched by its bytes (entries, order, count, clamp) to the engine's own object of that knob
    and equals, bit for bit, the sum the engine ran for that object in the audio block before: a Sample pad's newest
    voice (Main page: Level LFO 3, Filter ENV, Pitch LFO 1 + Pitch bend + KEY, Res LFO 2 + CC, Attack KEY, Decay VEL,
    Release LFO 2; LFO page: Rate LFO 2, Depth LFO 3), a Clip's and a Slicer's playing layer (Res LFO 2 + CC + ENV,
    Filter ENV, Pitch LFO 1 + LFO 2, Level LFO 3, Attack LFO 2), a Granular pad's Speed (Gran page), the Delay's Time /
    Feedback / Cutoff and the Reverb's Decay / Damping / Pre-delay (MOD SEQ; the FX playing), the Mixer's Pan (a Sample
    voice and a Slicer layer). The knob's grey value is that sum in its units (float32 model below), the white one its
    setting (or the heard value of its MIDI slots, as 2.6).
 2. THE PIXELS. The partial layer of each of those screens, against the same layer drawn with the grey needles off (the
    2.6 picture) and stock's own needle drawn at the grey value (the knob's + 0x98 put there, stock's vtable): outside
    each needle's disc the two pictures are equal; inside, white (15) wherever 2.6 draws white, grey (22) where stock's
    needle at the grey value lies and white does not, 2.6's pixel elsewhere. Mixer: the same with stock's marker at the
    grey Pan (the cell's + 0x184), and the white marker stock's own at the setting + the MIDI sources. A knob with only MIDI slots (CC, Pitch bend) has no grey: its pictures equal the
    no-grey ones and its white needle follows Pitch bend (2.7).
 3. A SILENT PAD shows its last note (LFO 2 moving on, ENV back at 0), and a slot edited while it is silent is shown at
    once: the GUI's object then holds the new Amount, and the next note's voice holds the very entries the GUI used. A
    slot edited while a voice sounds: the GUI keeps that voice's (what the engine plays). The synced LFO Rate too (its
    Amounts x 14). Sync turned off and on on the LFO page: the knob's other id at once, its grey needle gone and back.
 4. REDRAWS: over 120 frames of a slow LFO the knob is marked for a redraw only on frames where a grey pixel moves.
 5. THE CACHE follows every signature change: the Main page's Filter and the LFO page's Rate (the same widget) with the
    same grey and white values (LFO 2 held at +1) still get each its own needle.
 6. PAGES without big knobs (Pos, Conf) and the LFO+ page run no grey work; bank 2 erased: no grey, no ccvis code.
 7. TORN READS: an object rewritten while the GUI copies it keeps last frame's needle, so does a voice another pad took,
    or one that ended, between the GUI's two looks at it; random objects and pointers in the engine's place (the voice's,
    the pad's own copy's, the FX', every one of an object's four entries, used or not) never fault, keep every grey value
    inside its knob's range, and every entry handed to stock's sum is a word in RAM or bank 2.
 8. COST (GUI instructions, DMA2D poll excluded, test_guicost.py's counting): a pad without such slots costs what it
    cost before (+ a few for the per-frame check), quiet frames with 1 and 4 grey knobs and a frame where a grey needle
    moves within ceilings; the GUI task's stack keeps its headroom.
 9. THE FX GRID'S SEND BARS (K3): a pad picked, each bar whose send has an LFO / SEQ / LIVE REC slot gets a grey line
    where stock's fill would end at the position its mix plays now: clamp(fader + y, 0, 1000), y bit for bit the send
    mix's own sum of the block before (fxsend.c lfo_gain's, hooked: FX 1 / FX 2 / FX 3 / FX 4, a Sample pad's per-note
    LFO 1, a Clip's own, LFO 2 / 3, MOD SEQ; a block whose mix still had the last note is counted apart); a fader at 0
    opened by an LFO (the mix runs it), one its slots cannot open and one with a LIVE REC slot (never mixed: no marker);
    a LIVE REC take playing: its gain taken back exactly to the fader that gives it (stock's curve, fx34.c's), a gain of 0
    closed, a touched take the fader; the picture 2.6's with that line, the whole layer untouched; marked for a redraw
    only when a line moves; a pad without such slots: stock's bars; random state never faults; cost and stack bounded;
    bank 2 erased: stock's bars.
10. LIVE REC ON THE GREY NEEDLE (K2): takes loaded with the project (2.6's format) and played by the real engine on
    a Sample pad's Res (+ Pitch bend) and Filter (alone) and a Slicer's Res (+ LFO 2): the knob has a grey needle, every GUI sum the
    engine's object (the lane's entry in it, the knob's own source liverec_eng.c's `zero`), bit for bit its sum, the
    take's values in turn; the white needle and the number stay the setting (and Pitch bend, a MIDI source: cyan); the
    picture 2.6's with stock's needle at the grey value in grey; no rebuild while the take plays (its value is not in a
    big-knob page's signature), the knob marked only when the grey needle moves; the Pos page's Start row keeps 2.6's
    cyan number of its take, every frame; the transport stopped (the take silent): no grey, 2.6's picture. The Mixer: a
    take on Pan (+ MIDI Pan, Pitch bend) moves the grey marker only, the engine's object and sum as above, the white
    marker the setting and Pitch bend, no rebuild; a take on Level: the cyan number the engine's own value.
11. A LIVE REC TAKE AS A NUMBER (K4), with takes recorded here (REC, the knobs turned through the app's set path, REC), the
    settings away from 0, on a Sample, a Clip, a Slicer and a Granular pad: the Mixer's Level, Pan on the Conf page, Start /
    Length / Loop Start / Loop End on the Pos page and on the Waveform screen's corners (its Loop Start knob is ranged to the
    loop, not to the sample). In every frame the text the widget draws, and the text last drawn on the screen, are stock's text of
    the value the engine plays then: its own sum of the parameter (hooked, or stock's sum of the engine's object where it
    sums at a note only) and, for the four of Pos, the int its pad holds; the Pos and the Conf page each opened from stock's
    own rows, the Conf page's list gone to Pan; cyan while it is not the setting. The take
    alone, with Pitch bend on top, while the knob is turned over it (the hand, then the take again), the slots at Amount
    50 % and 0 (the four of Pos play their ints at any Amount), LFO 2 on one of them (no hand: not in the number), stopped
    (the settings). The LIVE REC slots taken off the engine's object while the lane says it plays (nothing but the setting
    in the sum): no fault, 2.6's display. Cost of a frame that draws.
12. A SLICER'S SLICE, AND WHAT 11 LEAVES (K5), takes recorded the same way: on a Slicer and a ChopShop pad the Slice row of the
    Pos page (scrolled to) and the Waveform screen's Slice knob show, in every frame, the slice the engine plays: the one stock
    picks for a note of that very block, else its own pick (FUN_080649e0) asked for then; in cyan while it is not the setting;
    with Pitch bend and Mod Wheel, the knob turned (also drawn before the engine has the turn), the slices made anew under the
    take, stopped (the Waveform knob: the slice picked there, as stock's); 500 settings, slice counts and wheels against
    stock's pick; random objects. A pad with takes on Start and Length alone, their slots at Amount 0: right in every frame (no
    other take asks for its redraw); the take and Mod Wheel past the sample's end: its last frame. The Mixer's Level with
    Saturation on while a take holds still, the knob turned and drawn before the engine has it.
NOT checked here: cycles, caches, DMA2D timing, how it looks on the unit; a LIVE REC take recorded on a send end to end
(the lane's playing state is set here as lr_send leaves it); a take recorded from the screens (test_liverec_snd.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import time

import numpy as np
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_S0, UC_ARM_REG_SP

import fwrig

T0 = time.time()
FAILS = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        FAILS.append(name)


APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
W, H = 320, 240
DMA2D = 0x52001000
RAM = 0x74000000
SURF, DC, BUF = RAM, RAM + 0x100, RAM + 0x1000
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
MIDI_MGR = 0x24002E88
VT_BIG = 0x080F0144
SUM_STORE = 0x0806FBC6                     # FUN_0806fb30: vstr s0, [r0, #0x30]
GC_MAGIC = 0x4B4E4256
FR = 48000 * 2
# the MIDI-only pad's quiet Main-page frame on the 2.6 tree (COST_ONLY=1 there): all GUI instructions, ccvis.c's
MIDI_26, CCV_MIDI_26 = 18274, 219
f32 = lambda u: struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]   # noqa: E731
f32b = lambda v: struct.unpack("<I", struct.pack("<f", v))[0]               # noqa: E731
ms = lambda d, src, a, sl=0: f'<modsource dest="{d}" src="{src}" slot="{sl}" amount="{a}"/>'   # noqa: E731
mc = lambda d, cc, a, sl=1, ch=0: (f'<modsource dest="{d}" src="midicc" mchan="{ch}" ccnum="{cc}" slot="{sl}" '   # noqa: E731
                                  f'amount="{a}"/>')
LFO2 = [("lfo2wave", 4), ("lfo2rate", 8), ("lfo2trig", 0), ("lfo3wave", 4), ("lfo3rate", 6)]
SETS = [("res", 500), ("dualfilcutoff", -300), ("pitch", 2000), ("envattack", 100), ("envdecay", 200),
        ("envrel", 300), ("gaindb", -6000), ("lforate", 600), ("lfoamount", 700), ("lfowave", 4), ("fx1send", 1000),
        ("fx2send", 1000)] + LFO2
B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def _varint(v):
    o = []
    while v >= 0x80:
        o.append((v & 0x7F) | 0x80)
        v >>= 7
    return o + [v]


def lv_name(raw):
    """the bytes and their 16-bit sum in base64, a separator every 448 (liverec_xml.c's name)"""
    raw = raw + [sum(raw) & 0xFF, (sum(raw) >> 8) & 0xFF]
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


def take10(vals, step):
    """a LIVE REC take in 2.6's format (0x10: one loop of the bar clock, 3840 ticks, from 0), vals `step` ticks apart
    (liverec_xml.c's name: base64 of the bytes and their 16-bit sum, test_liverec_snd.py's encoder)"""
    raw, pp, pb = [0x11, 16] + _varint(3840) + _varint(0) + _varint(len(vals)), 0, 0
    for i, h in enumerate(vals):
        b = f32b(h)
        d = (b - pb) & 0xFFFFFFFF
        d = d - (1 << 32) if d >= 1 << 31 else d
        raw += _varint(step * i - pp) + _varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
        pp, pb = step * i, b
    return lv_name(raw)


TAKE_RES = [0.15, 0.65, 0.9, 0.3, 0.75, 0.2, 0.85, 0.4, 0.55, 0.05, 0.95, 0.35, 0.7, 0.25, 0.6, 0.45]
TAKE_POS = [0.1, 0.2, 0.3, 0.05, 0.25, 0.15, 0.35, 0.02, 0.12, 0.22, 0.32, 0.07, 0.27, 0.17, 0.37, 0.04]
TAKE_FIL = [-0.8, -0.4, 0.3, 0.6, -0.2, 0.9, -0.6, 0.45, 0.1, -0.5, 0.7, -0.1, 0.5, -0.7, 0.2, -0.3]
TAKE_PAN = [-0.9, -0.5, 0.4, 0.7, -0.3, 0.95, -0.7, 0.5, 0.2, -0.6, 0.8, -0.2, 0.6, -0.8, 0.3, -0.4]
TAKE_LEV = [0.05, 0.02, 0.08, 0.03, 0.06, 0.01, 0.09, 0.04, 0.07, 0.02, 0.05, 0.03, 0.08, 0.01, 0.06, 0.04]
TAKE_PIT = [-5000, 2500, 10000, -10000, 5000, -2500, 7500, 1000]


def take21(ints):
    """a take of a knob setting (Pitch: 1/1000 semitones) in 2.7's format (0x21: a free take, 96 blocks), a value every
    12 blocks (test_liverec_snd.py's encoder)"""
    raw, pp, pb = [0x21, 16] + _varint(0) + _varint(96) + _varint(len(ints)), 0, 0
    for i, v in enumerate(ints):
        d = (v - pb + (1 << 31)) % (1 << 32) - (1 << 31)
        raw += _varint(12 * i - pp) + _varint(((d << 1) ^ (d >> 31)) & 0xFFFFFFFF)
        pp, pb = 12 * i, v
    return lv_name(raw)


lrk = lambda d, ints, sl=1: f'<modsource dest="{d}" src="{take21(ints)}" slot="{sl}" amount="1000"/>'   # noqa: E731
lrs = lambda d, vals, sl=1: f'<modsource dest="{d}" src="{take10(vals, 240)}" slot="{sl}" amount="1000"/>'   # noqa: E731
# (row, col): (cellmode, settings, slots, file)
PADS = {
    (0, 0): (0, SETS, [ms("res", "lfo2", 600), mc("res", 74, -400), ms("dualfilcutoff", "env1", 500),
                       ms("pitch", "lfo1", 500), ms("pitch", "pitchbend", 300, 1), ms("pitch", "key", 400, 2),
                       ms("gaindb", "lfo3", 300), ms("envattack", "key", 300), ms("envdecay", "velocity", 400),
                       ms("envrel", "lfo2", 200), ms("lforate", "lfo2", 300), ms("lfoamount", "lfo3", -200)], "s.wav"),
    (0, 1): (1, SETS, [ms("res", "lfo2", 600), mc("res", 75, 300), ms("res", "env1", 400, 2),
                       ms("dualfilcutoff", "env1", 500), ms("pitch", "lfo1", 500), ms("pitch", "lfo2", 250, 1),
                       ms("gaindb", "lfo3", 300), ms("envattack", "lfo2", 300), lrs("lforate", TAKE_RES),   # K2: a take
                       ms("lfoamount", "seq3g2", 300, 1)], "s.wav"),
    (0, 2): (2, SETS, [ms("res", "lfo2", 600), mc("res", 76, 300), ms("pitch", "lfo2", 400),
                       ms("panpos", "lfo2", 400), lrs("res", TAKE_RES, 2), lrk("pitch", TAKE_PIT),    # K2: takes
                       ms("lforate", "seq3g2", -250), lrs("lfoamount", TAKE_RES), ms("lforatebeatsync", "seq3g2", 200, 1)],
             "s.wav"),
    (0, 3): (3, SETS + [("grainreadspeed", 1000)], [ms("grainreadspeed", "lfo2", 500), ms("res", "lfo1", 500)], "s.wav"),
    (1, 0): (0, SETS, [mc("res", 77, 500, 0), mc("dualfilcutoff", 78, 300, 0), ms("pitch", "pitchbend", 500, 0)], "s.wav"),
    (1, 1): (0, SETS, [ms("panpos", "lfo2", 500), mc("panpos", 79, 300)], "s.wav"),
    (1, 2): (0, [("dualfilcutoff", 0), ("lforate", 0), ("res", 0), ("lfo2wave", 6), ("lfo2rate", 0), ("lfo2trig", 0)],
             [ms("dualfilcutoff", "lfo2", 500), ms("lforate", "lfo2", 500)], "s.wav"),
    (1, 3): (0, SETS, [ms("res", "lfo2", 600), mc("res", 80, -400), ms("dualfilcutoff", "env1", 500)], "t.wav"),
    (2, 0): (0, [("gaindb", -6000), ("dualfilcutoff", 0), ("res", 200), ("envattack", 100), ("lfo2wave", 6),
                 ("lfo2rate", 0), ("lfo2trig", 0)],
             [ms("gaindb", "lfo2", 300), ms("dualfilcutoff", "lfo2", 300), ms("res", "lfo2", 300),
              ms("envattack", "lfo2", 300)], "s.wav"),
    (2, 1): (0, SETS + [("lfobeatsync", 1), ("lforatebeatsync", 6)], [ms("lforatebeatsync", "lfo2", 500),
                                                                      lrk("pitch", TAKE_PIT)], "s.wav"),   # K2: Pitch's knob
    (2, 2): (0, [("dualfilcutoff", 0), ("res", 0), ("lfo2wave", 6), ("lfo2rate", 0), ("lfo2trig", 0)],
             [ms("dualfilcutoff", "lfo2", 40), ms("res", "lfo2", 60)], "s.wav"),
    # K2: a Sample pad, Res at 50 % with a LIVE REC take (slot 1) and Pitch bend (slot 2, 30 %), Start with a take
    # (slot 1: the Pos page's row), Filter with a take alone (slot 1)
    (2, 3): (0, [("res", 500), ("dualfilcutoff", 0)], [lrs("res", TAKE_RES), ms("res", "pitchbend", 300, 2),
                                                       lrs("samstart", TAKE_POS), lrs("dualfilcutoff", TAKE_FIL)], "s.wav"),
    # stock's default slots (a pad never edited), and on Pan a LIVE REC take (slot 1) and Pitch bend (the Mixer, K2)
    # (and on Pitch, KEY alone)
    (3, 3): (0, [("panpos", 200)], [ms("gaindb", "velocity", 400, 0), ms("gaindb", "midivol", 1000, 1), ms("pitch", "key", 400),
                                    ms("panpos", "midipan", 1000, 0), lrs("panpos", TAKE_PAN), ms("panpos", "pitchbend", 300, 2)],
             "s.wav"),
    # K3, the FX grid's send bars: (3,0) FX 1 at 500 + LFO 2 / LFO 1 / MOD SEQ, FX 2 at 0 + LFO 2 Sine (opens it), FX 3 /
    # FX 4 (rows 3 / 4, set after the load) + LFO 3 / LFO 2; (3,1) a Clip: FX 1 at 600 + its own LFO 1 + LFO 2, FX 2 at 0
    # + LFO 2 + a LIVE REC slot (stays closed); (3,2) FX 1 at 0 + LFO 2 Sine+ pushing down (cannot open), FX 2 at 300 +
    # LFO 2 + a LIVE REC slot, FX 3 + a LIVE REC slot (the slots' sources made LIVE REC codes after the load)
    # (3,0) too: a take on Level (slot 0), for the Mixer (K2)
    (3, 0): (0, [("fx1send", 500), ("fx2send", 0), ("lfowave", 4), ("lforate", 600), ("lfoamount", 700)] + LFO2,
             [ms("fx1send", "lfo2", 300), ms("fx1send", "lfo1", 200, 1), ms("fx1send", "seq3g2", 150, 2),
              ms("fx2send", "lfo2", 400), ms("fx3send", "lfo3", 500), ms("fx4send", "lfo2", -300),
              lrs("gaindb", TAKE_LEV, 0)], "s.wav"),
    (3, 1): (1, SETS + [("fx1send", 600), ("fx2send", 0)],
             [ms("fx1send", "lfo1", 400), ms("fx1send", "lfo2", 200, 1), ms("fx2send", "lfo2", 300),
              ms("fx2send", "velocity", 100, 1)], "s.wav"),
    (3, 2): (0, [("fx1send", 0), ("fx2send", 300), ("lfo2wave", 5), ("lfo2rate", 8), ("lfo2trig", 0)],
             [ms("fx1send", "lfo2", -300), ms("fx2send", "velocity", 100), ms("fx2send", "lfo2", 200, 1),
              ms("fx3send", "velocity", 100)], "s.wav"),
}
FX = {0: [mc("feedback", 41, 300, 0), ms("feedback", "seq3g2", 200, 1), ms("delay", "seq3g2", 300, 1),
          ms("cutoff", "seq3g2", -200, 1)],
      1: [ms("decay", "seq3g2", 200, 1), ms("damping", "seq3g2", 300, 1), ms("predelay", "seq3g2", 400, 1)]}
OFF_A = {0x04: 0x150, 0xC8: 0x2F8, 0x5C: 0x288, 0x11: 0x334, 0x3C: 0x388, 0x3E: 0x3BC, 0x40: 0x3F0, 0x09: 0x47C,
         0x0A: 0x4B0, 0x0B: 0x448, 0x5D: 0x2BC, 0x62: 0x184}
OFF_B = {0x04: 0x2B8, 0xC8: 0x448, 0x5C: 0x2F4, 0x11: 0x484, 0x3C: 0x514, 0x3E: 0x548, 0x40: 0x57C, 0x62: 0x26C,
         0x09: 0x608, 0x0A: 0x63C, 0x0B: 0x5D4}
# the knob's units: (mode, lo, hi) as ccvis.c's tgts (W: s x 1000; L: Level; P: Pitch)
UNITS = {0x04: ("L", -64000, 12000), 0xC8: ("W", -1000, 1000), 0x5C: ("P", -24000, 24000), 0x11: ("W", 0, 1000),
         0x3C: ("W", 0, 1000), 0x3E: ("W", 0, 1000), 0x40: ("W", 0, 1000), 0x09: ("W", 0, 1000), 0x0B: ("W", 0, 1000),
         0x5D: ("W", 0, 2000), 0x62: ("W", -1000, 1000), 0x32: ("W", 0, 1000), 0x38: ("W", 0, 1000),
         0x0E: ("W", 0, 1000), 0x37: ("W", 0, 1000), 0x3A: ("W", 0, 1000), 0x3B: ("W", 0, 1000)}


def units(pid, s_bits, setting):
    """the grey value in the knob's units: float32 operations as ccvis.c grey_units"""
    s = np.float32(f32(s_bits))
    if pid == 0x0A:
        return int(s)
    mode, lo, hi = UNITS[pid]
    if mode == "L":
        if s <= 0:
            return -96000
        h = (s - np.float32(1.0)) * np.float32(64000.0)
    elif mode == "P":
        h = np.float32(s * np.float32(12000.0)) + np.float32(setting)
    else:
        h = s * np.float32(1000.0)
    h = min(max(h, np.float32(lo)), np.float32(hi))
    return int(h - np.float32(0.5)) if h < 0 else int(h + np.float32(0.5))


def ccvis_range():
    """ccvis.o's code, from the link map"""
    m = re.search(r"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/ccvis\.o", open("out/cave.map").read())
    return (int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16) - 1) if m else (1, 0)


class Unit:
    def __init__(self, b2live=True, transport=True):
        files = {"s.wav": fwrig.wav16(FR, seed=3), "t.wav": fwrig.wav16(FR // 10, seed=4)}
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, files)
        assert s.ok, s.b.crashes
        e, uc = self.e, self.uc = s.e, s.uc
        _ab = s.audio_block

        def ab(count=400_000_000):
            uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            self.ENG = {}                                  # this block's sums only
            return _ab(count)
        s.audio_block = ab
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x40000)
        ran, one, booted = s.save_project()
        assert ran and one
        s.settle(3)
        x = booted.decode()
        for (r, c), (mode, sets, mods, fn) in PADS.items():
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n'
                          rf'( *)<slices/>', x)
            prm, ind = m.group(2), m.group(1)
            for k, v in list(sets) + [("cellmode", mode)] + ([("deftemplate", 0), ("quantsize", 0)] if mode in (1, 2) else []):
                prm, nn = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
                if not nn:
                    prm = f'{k}="{v}" ' + prm
            sl = ("<slices>" + "".join(f'<slice pos="{k * FR // 16}"/>' for k in range(16)) + "</slices>") if mode == 2 else "<slices/>"
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{fn}" type="sample">\n'
                          f'{ind}<params {"slicersync=" + chr(34) + "0" + chr(34) + " " if mode in (1, 2) else ""}{prm}/>\n'
                          + "".join(f"{ind}{t}\n" for t in mods) + f"{m.group(3)}{sl}")
        for row, mods in FX.items():
            m_ = re.search(rf'<cell row="{row}" layer="3" type="[a-z]+">\n( *)<params [^\n]*/>\n', x)
            x = x.replace(m_.group(0), m_.group(0).replace('dealybeatsync="1"', 'dealybeatsync="0"') +
                          "".join(m_.group(1) + t + "\n" for t in mods))
        x = x.replace('globtempo="120"', 'globtempo="250"')
        assert s.request_load(x.encode())[0]
        smv = e.sym["stepmod_value"] & ~1                  # MOD SEQ 3 at step 100 (seqsrc.c real), no other sequence
        e.stubs[smv] = lambda: e.ret((2 << 8 | 100) if uc.reg_read(UC_ARM_REG_R0) == 3 else 0xFFFFFFFF)
        TS, CLK = 0x08069A94, 0x24037038
        if transport:
            e.stub(TS)
            pos = lambda: struct.unpack("<q", bytes(uc.mem_read(CLK + 0x30, 8)))[0]   # noqa: E731
            k = 0
            while (pos() < 64 or k < 120) and k < 2000:
                assert s.step(gui=k % 4 == 0), s.b.crashes
                k += 1
            del e.stubs[TS]
            assert s.call(TS, CLK, on="audio")[0]
            self.pos = pos()
        else:
            for k in range(60):
                assert s.step(gui=k % 4 == 0), s.b.crashes
        self.gui = self.u32(0x24002E6C)
        for cell in (0x00, 0x01, 0x02, 0x03, 0x10, 0x11, 0x12, 0x13):
            self.app_msg(0x6E, cell, 0x6A, 1)              # MIDI In channel 1: the Pitch bend and CC slots move
        self.steps(4)
        self.ENG, self.GUIS = {}, []
        self.cv = ccvis_range()
        if b2live:
            uc.hook_add(UC_HOOK_CODE, self._sum, begin=SUM_STORE, end=SUM_STORE)

    def _sum(self, u, a, sz, d):
        """FUN_0806fb30 at its store: the engine's sums (audio task), the GUI's (called from ccvis.c)"""
        p, s0 = u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, u.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF
        if self.s.b.stage == "audio":
            self.ENG[p] = s0
        elif self.cv[0] <= (u.reg_read(UC_ARM_REG_LR) & ~1) <= self.cv[1]:
            self.GUIS.append((bytes(u.mem_read(p, 0x30)), s0, dict(self.ENG)))

    def u32(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def steps(self, n, gui=True):
        for _ in range(n):
            assert self.s.step(gui=gui), self.s.b.crashes

    def app_msg(self, kind, cell, a=0, b=0, c=0):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", kind, 0, TAG_MSG, cell, 0, a, b, c))
        return self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)

    def slot_set(self, r, c, target, slot, code, amount):
        m = struct.pack("<B3xIIIIHh", 0x3A, 0, r << 8 | c, target, slot, code, amount) + bytes(8)
        self.uc.mem_write(SCRATCH + 0x900, m)
        assert self.s.call(0x08051738, self.s.bus(), SCRATCH + 0x900)[0]

    def midi(self, *msgs):
        for data in msgs:
            head = self.u32(MIDI_MGR + 0x204)
            for k, byte in enumerate(data):
                self.uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
            self.e.w32(MIDI_MGR + 0x204, head + len(data))

    def screen(self, ref, n, frames=4):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, ref))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        self.s.call(0x0809EAEC, APP, n, 0, 0)
        self.steps(frames)

    def view(self):
        return self.u32(self.gui + 0x2B4)

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 != 3:
            uc.mem_write(DMA2D + 4, struct.pack("<I", 2))
            return
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def draw(self, full=0, partial=1):
        uc = self.uc
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(BUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        self.stage_sums = False
        ok, _ = self.s.call(0x080AB5B8, self.gui + 0x280, DC)
        self.stage_sums = True
        assert ok, self.s.b.crashes
        return np.frombuffer(bytes(uc.mem_read(BUF, W * H)), np.uint8).reshape(H, W)[::-1]   # [y][x], y upward

    # ccvis.c's state: struct ccv in the J3 block (+ 0x20), the cache in master.c's block (lfo.h LFO_GREY_OFFSET)
    def blocks(self):
        if not hasattr(self, "_blk"):
            sym = self.e.sym
            self._blk = (self.s.call(sym["j3_block_b2"] & ~1)[1] & 0xFFFFFFFF,
                         self.s.call(sym["master_block_b2"] & ~1)[1] & 0xFFFFFFFF)
        return self._blk

    def state(self):
        j, mb = self.blocks()
        b = bytes(self.uc.mem_read(j + 0x20, 0x20))
        f = struct.unpack("<IIIBBHBBBBHHHHH", b[:30])
        st = dict(zip(("sig", "view", "store", "pad", "live", "id", "grey", "wdrv", "cls", "layer", "big0", "mgrey",
                       "mwdrv", "mcls", "mlayer"), f))
        gc = mb + 0x56800 + 0xE80                          # lfo.h LFO_GREY_OFFSET
        st["key"] = self.u32(gc)
        st["k"] = []
        for i in range(8):                                   # struct gk: g, w, p[4] (int16), skey, id, show, gi, stat
            g, w, p0, p1, p2, p3, sk, kid, show, gi, stat = struct.unpack("<iihhhhIHBBB", bytes(self.uc.mem_read(gc + 4 + i * 28, 25)))
            st["k"].append(dict(g=g, w=w, p=(p0, p1, p2, p3), id=kid, show=show, stat=stat))
        st["m"] = []
        for p in range(16):
            g, w, show = struct.unpack("<hhB", bytes(self.uc.mem_read(gc + 4 + 8 * 28 + p * 8, 5)))
            st["m"].append(dict(g=g, w=w, show=show))
        st["keyok"] = st["key"] == (st["sig"] ^ GC_MAGIC ^ st["live"])
        return st

    def poke_grey(self, grey=None, mgrey=None):
        j, _ = self.blocks()
        old = (self.e.r8(j + 0x20 + 16), self.e.r16(j + 0x20 + 22) & 0xFFFF)
        if grey is not None:
            self.uc.mem_write(j + 0x20 + 16, bytes([grey]))
        if mgrey is not None:
            self.uc.mem_write(j + 0x20 + 22, struct.pack("<H", mgrey))
        return old

    def pads(self):
        c = self.u32(0x2400A9C0 + 0x9A74) + 0x12810          # the pads, by the engine's own stages (ccvis.c engine_pad0)
        for _ in range(3):
            c = self.u32(c) + 0x10
        c -= 0x10                                            # pad 0's Clip / Slicer part (its + 8: its Sample part)
        return c, self.u32(c + 8)


def big(view, i, big0):
    return view + big0 + i * 0x3D0


def knob_geo(u, k):
    x, y, w, h = (struct.unpack("<i", bytes(u.uc.mem_read(k + o, 4)))[0] for o in (4, 8, 0xC, 0x10))
    small = u.e.r8(k + 0x3C9)
    return x + int(w / 2), y + int(h / 2) + (0 if small else 4)


def disc(cx, cy, r=16):
    yy, xx = np.mgrid[0:H, 0:W]
    return (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r


def pixel_check(u, knobs, label):
    """the partial layer now vs 2.6's (grey off) and stock's needle at each grey value (see the top)"""
    st = u.state()
    img = u.draw()
    old = u.poke_grey(0)
    img0 = u.draw()
    bad, n22, nover = [], 0, 0
    allmask = np.zeros((H, W), bool)
    exp = img0.copy()
    for i in knobs:
        k = big(st["view"], i, st["big0"])
        g = st["k"][i]["g"]
        vt, v = u.u32(k), u.u32(k + 0x98)
        u.e.w32(k, VT_BIG)
        u.e.w32(k + 0x98, g & 0xFFFFFFFF)
        u.uc.mem_write(k + 0x9D, b"\1")
        og = u.draw()
        u.e.w32(k, vt)
        u.e.w32(k + 0x98, v)
        cx, cy = knob_geo(u, k)
        m = disc(cx, cy)
        allmask |= m
        need = m & (og == 15) & (img0 != 15)
        exp[need] = 22
        n22 += int(need.sum())
        nover += int((m & (og == 15) & (img0 == 15)).sum())
    u.poke_grey(old[0])
    diff = np.argwhere(img != exp)
    if len(diff):
        bad = [(int(x), int(y), int(img[y, x]), int(exp[y, x])) for y, x in diff[:6]]
    return img, img0, n22, nover, bad


# ======================================================================================== cost and stack
def cost_section(full=True):
    lo, hi = u.cv
    md = __import__("capstone").Cs(__import__("capstone").CS_ARCH_ARM,
                                   __import__("capstone").CS_MODE_THUMB + __import__("capstone").CS_MODE_MCLASS)
    NC, POLL, CNT = {}, {"ret": 0}, {"n": 0, "on": False, "cv": 0, "sp": 1 << 32}

    def blk(uc_, a, sz, _):
        """test_guicost.py's count: GUI-task instructions, the DMA2D poll's own loop left out; the lowest SP seen"""
        if not CNT["on"] or s.b.stage != "gui":
            return
        if a == 0x0807ABC2 and not POLL["ret"]:
            POLL["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
        if POLL["ret"]:
            if a != POLL["ret"]:
                return
            POLL["ret"] = 0
        n = NC.get((a, sz))
        if n is None:
            n = NC[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(uc_.mem_read(a, sz)), a)) or 1
        CNT["n"] += n
        if lo <= a <= hi:
            CNT["cv"] += n
        sp = uc_.reg_read(UC_ARM_REG_SP)
        if sp < CNT["sp"]:
            CNT["sp"] = sp

    hb = uc.hook_add(UC_HOOK_BLOCK, blk)
    uc.ctl_flush_tb()
    ls = u.s.call(e.sym["master_block_b2"] & ~1)[1] + 0x56800
    lfo2_ = lambda q_: ls + 0x18 + q_ * 2 * 0x1C            # noqa: E731

    def frame_cost(hold=None, ph=0x40000000):
        if hold is not None:
            uc.mem_write(lfo2_(hold) + 8, struct.pack("<I", ph))
        CNT.update(n=0, cv=0, on=True)
        u.steps(1)
        CNT["on"] = False
        return CNT["n"], CNT["cv"]

    def quiet(ref, hold=None, frames=5):
        u.screen(ref, 0x18, 3)
        on = [frame_cost(hold) for _ in range(frames)]
        old = u.poke_grey(0)
        off = [frame_cost(hold) for _ in range(frames)]
        u.poke_grey(old[0])
        frame_cost(hold)
        return on, off

    out = {}
    u.screen(0x10, 0x18, 3)
    out["midi"] = [frame_cost() for _ in range(5)]                          # a pad with MIDI slots only
    if not full:
        uc.hook_del(hb)
        return out
    s.pad_msg(0x42, 1, 2, 60, 100)
    s.pad_msg(0x42, 2, 0, 60, 100)
    u.steps(2)
    out["one"] = quiet(0x12, hold=6)                                        # one grey knob, held: quiet frames
    out["four"] = quiet(0x20, hold=8)                                       # four grey knobs, held
    st4 = u.state()
    u.screen(0x12, 0x18, 3)                                                 # one grey knob moving: LFO 2 +1 -> -1
    frame_cost(6)
    mv = [frame_cost(6, 0xC0000000 if k % 2 else 0x40000000) for k in range(6)]
    out["move"] = mv
    s.pad_msg(0x42, 0, 0, 72, 100)                                          # seven, LFO 2 / 3, ENV... moving
    u.screen(0x00, 0x18, 3)
    CNT["sp"] = 1 << 32
    out["seven"] = [frame_cost() for _ in range(12)]
    out["sp"] = CNT["sp"]
    gst = u.state()
    old = u.poke_grey(0)
    CNT["sp"] = 1 << 32
    for _ in range(12):
        uc.mem_write(gst["view"] + gst["big0"] + 3 * 0x3D0 + 0x9D, b"\1")   # the same redraw passes, no grey
        frame_cost()
    out["sp_off"] = CNT["sp"]
    u.poke_grey(old[0])
    tcb = next(u.u32(hd_) for i, hd_ in enumerate(fwrig.THREAD_HANDLES)
               if u.u32(fwrig.THREAD_DEFS + 0x14 * i + 4) == fwrig.GUI_TASK)
    out["stack_lo"] = u.u32(tcb + 0x30)
    uc.hook_del(hb)
    out["grey4"] = st4["grey"]
    return out


# ======================================================================================== 1 + 2: values and pixels
u = Unit(True)
e, uc, s = u.e, u.uc, u.s
if os.environ.get("COST_ONLY"):                              # the 2.6 tree's figure for MIDI_26
    print("COST_ONLY", cost_section(full=False))
    sys.exit(0)
check(f"loaded; transport stopped past 0 (position {u.pos})", u.pos >= 64)
for r, c in ((0, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 3)):
    s.pad_msg(0x42, r, c, 72, 100)
u.steps(6)
cont, p0 = u.pads()
CONT_RV = u.u32(cont + 0x13908)


def engine_objs(pad_q, cls, ids):
    """{object address: pid} of the knobs on engine pad q: the newest voice (class A) / both layers (class B)"""
    P = p0 + pad_q * 0x1390
    out = {}
    if cls:
        for pid in ids:
            for L in (0, 1):
                if pid in OFF_B:
                    out[P - 0xDC0 + OFF_B[pid] + L * 0x410] = pid
    else:
        v = u.u32(P + 0x2C)
        for pid in ids:
            out[v + OFF_A[pid]] = pid
            out[P + OFF_A[pid] + 4] = pid
    return out


FX_OBJ = {0x32: cont + 0x14824, 0x38: cont + 0x14860, 0x0E: cont + 0x1489C, 0x37: CONT_RV + 0xB0, 0x3A: CONT_RV + 0xEC,
          0x3B: CONT_RV + 0x128}


def stock_sum(a):
    """stock's sum of the engine object at a, run on a copy (the value the engine would sum now)"""
    uc.mem_write(SCRATCH + 0xA00, bytes(uc.mem_read(a, 0x34)))
    if u.u32(SCRATCH + 0xA24) == 0:
        return 0
    assert s.call(0x0806FB30, SCRATCH + 0xA00)[0]
    return u.u32(SCRATCH + 0xA30)


def follow(label, ref, scr, objs, frames=12, notes=()):
    """frames on a screen: every GUI sum matched to its engine object by its bytes; equal, bit for bit, to the
    engine's own sum of that object in the block before when the engine ran it there (every block for Level, Filter,
    Pitch, Res, Speed, the FX; Attack / Decay / Release only at a stage's start), else to stock's sum of the engine's
    object then (what the next stage start takes)"""
    u.screen(ref, scr, 3)
    st = u.state()
    stats, bad, unmatched = {}, [], 0
    for f in range(frames):
        if f in (0, 6):
            for r, c in notes:
                s.pad_msg(0x42, r, c, 72, 100)
        u.GUIS.clear()
        u.steps(1)
        st = u.state()
        for raw, s0, eng_before in u.GUIS:
            hit = [a for a in objs if bytes(uc.mem_read(a, 0x24)) == raw[:0x24] and bytes(uc.mem_read(a + 0x28, 8)) == raw[0x28:0x30]]
            if not hit:
                unmatched += 1
                continue
            a = next((h for h in hit if h in eng_before), hit[0])   # (the same bytes: Pitch's two layers)
            pid = objs[a]
            fresh = a in eng_before
            want = eng_before[a] if fresh else stock_sum(a)
            if not fresh and any(b in eng_before for b, q_ in objs.items() if q_ == pid):
                bad.append((label, hex(pid), f, "not the object the engine summed", hex(a)))
            stats.setdefault(pid, [0, 0, 0])
            stats[pid][0] += 1
            stats[pid][1] += want == s0
            stats[pid][2] += fresh
            if want != s0:
                bad.append((label, hex(pid), f, fresh, hex(want), hex(s0)))
            i = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == pid), None)
            if i is not None:
                k = big(st["view"], i, st["big0"])
                g = units(pid, s0, struct.unpack("<i", bytes(uc.mem_read(k + 0x98, 4)))[0])
                if g != st["k"][i]["g"]:
                    bad.append((label, hex(pid), f, "units", g, st["k"][i]["g"]))
    return st, stats, bad, unmatched


RESULTS = {}
EVERY = {0x04, 0xC8, 0x5C, 0x11, 0x0B, 0x5D, 0x32, 0x38, 0x0E, 0x37, 0x3A, 0x3B}   # summed by the engine while it plays
cases = [("Sample Main", 0x00, 0x18, engine_objs(0, 0, [0x04, 0xC8, 0x5C, 0x11, 0x3C, 0x3E, 0x40]),
          {0x04, 0xC8, 0x5C, 0x11, 0x3C, 0x3E, 0x40}, ()),
         ("Sample LFO", 0x00, 0x1A, engine_objs(0, 0, [0x09, 0x0B]), {0x09, 0x0B}, ()),
         ("Clip Main", 0x01, 0x18, engine_objs(4, 1, [0x04, 0xC8, 0x5C, 0x11, 0x3C]), {0x04, 0xC8, 0x5C, 0x11, 0x3C},
          ((0, 1),)),
         ("Slicer Main", 0x02, 0x18, engine_objs(8, 1, [0x5C, 0x11]), {0x5C, 0x11}, ((0, 2),)),
         ("Clip LFO", 0x01, 0x1A, engine_objs(4, 1, [0x09, 0x0B]), {0x09, 0x0B}, ((0, 1),)),
         ("Slicer LFO", 0x02, 0x1A, engine_objs(8, 1, [0x09, 0x0B]), {0x09, 0x0B}, ((0, 2),)),
         ("Granular Gran", 0x03, 0x1B, engine_objs(12, 0, [0x5D]), {0x5D}, ()),
         ("Delay", 0x300, 0x23, {FX_OBJ[p]: p for p in (0x32, 0x38, 0x0E)}, {0x32, 0x38, 0x0E}, ()),
         ("Reverb", 0x310, 0x23, {FX_OBJ[p]: p for p in (0x37, 0x3A, 0x3B)}, {0x37, 0x3A, 0x3B}, ())]
N22 = 0
for label, ref, scr, objs, want_ids, notes in cases:
    st, stats, bad, unm = follow(label, ref, scr, objs, notes=notes)
    ids = {st["k"][i]["id"] for i in range(8) if st["grey"] >> i & 1}
    exact = {hex(p): v for p, v in stats.items()}
    check(f"{label}: grey on exactly {sorted(map(hex, want_ids))}; every GUI sum is the engine's object and bit for bit "
          f"its sum (n, equal, of them the engine's own sum of the block before: {exact}), in the knob's units",
          ids == want_ids and not bad and set(stats) == want_ids and not unm and
          all(a == b and a > 0 and (c > 0 or p not in EVERY) for p, (a, b, c) in stats.items()),
          (sorted(map(hex, ids)), bad[:4], unm, exact))
    knobs = [i for i in range(8) if st["grey"] >> i & 1]
    img, img0, n22, nover, pbad = pixel_check(u, knobs, label)
    RESULTS[label] = (st, n22)
    N22 += n22
    check(f"{label}: the picture = 2.6's with stock's needle at each grey value drawn in grey under the white one "
          f"({n22} grey pixels, {nover} under white)", not pbad, pbad)
check(f"grey pixels drawn on those screens ({N22})", N22 > 100, N22)
# Level with Saturation on: stock's sum holds 1.0 for the knob, which it plays as the Saturation object's make-up gain
for nm_, ref_, q_, cls_, sat_, note_ in (("a Sample pad (0,0)", 0x00, 0, 0, 0x560 + 0xDC0, (0, 0)),
                                         ("a Clip pad (0,1)", 0x01, 4, 1, 0xB8C, (0, 1))):
    B0 = p0 + q_ * 0x1390 - 0xDC0
    u.app_msg(0x6E, ref_, 0xDB, 300)
    s.pad_msg(0x42, *note_, 72, 100)
    u.screen(ref_, 0x18, 3)
    sat = []
    for f in range(8):
        u.steps(1)
        st = u.state()
        a = u.u32(B0 + 0xDC0 + 0x2C) + 0x150 if not cls_ else B0 + 0x2B8 + 0x410 * (st["layer"] & 1)
        db, on, ka = f32(u.u32(B0 + sat_ + 0x10)), e.r8(B0 + sat_), f32(u.u32(u.u32(a) + 4))
        want = np.float32(np.float32((np.float32(f32(stock_sum(a))) - np.float32(1)) * np.float32(64000)) +
                          np.float32(np.float32(db) * np.float32(1000)))
        want = int(max(min(want, 12000), -64000) + (0.5 if want >= 0 else -0.5))
        ik = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 4), None)
        sat.append((on, round(db, 3), ka, ik is not None and abs(st["k"][ik]["g"] - want) <= 1, want, ik is not None and st["k"][ik]["w"]))
    check(f"Level with Saturation on, {nm_}: the sum holds 1.0 for the knob, the setting is the make-up gain's "
          f"({sat[-1][1]} dB): grey = the setting + the LFO, white the setting ({sat[-1][4]}, {sat[-1][5]}; "
          f"{len({x[4] for x in sat})} values)", all(x[0] and x[1] == -6 and x[2] == 1.0 and x[3] and x[5] == -6000 for x in sat) and
          len({x[4] for x in sat}) >= 3, sat[:3])
    u.app_msg(0x6E, ref_, 0xDB, 0)
    u.steps(2)

# ======================================================================================== the Mixer's grey Pan marker
MXP = {8: (0, 2, 1), 5: (1, 1, 0), 15: (3, 3, 0)}            # engine pad: row, column, Clip / Slicer
mx_cell = lambda view, q: view + 0x3AC + (q & 3) * 0x680 + (q >> 2) * 0x1A0   # noqa: E731
i32 = lambda a: struct.unpack("<i", bytes(uc.mem_read(a, 4)))[0]              # noqa: E731


def pan_x(w, v):
    """FUN_080a4ec4's marker x for a pan of v in a bar w wide"""
    return min(max(int(w * v / 2000) + int(w / 2), 0), w - 1)


def mixer_follow(frames, notes=(), lane=None):
    """frames on the Mixer: each GUI sum matched to the engine's Pan object of its pad by its bytes, equal bit for bit to
    the engine's own sum of the block before (else stock's of it then), each grey marker at stock's x for it; the white
    ones seen; lane: how many of (3,3)'s objects hold that lane's entry and `zero` for the knob's"""
    out = dict(stats={}, bad=[], white={q: set() for q in MXP}, grey={q: set() for q in MXP}, lane=0, zero=0)
    for f in range(frames):
        for r_, c_ in notes if f % 20 == 0 else ():
            s.pad_msg(0x42, r_, c_, 72, 100)
        u.GUIS.clear()
        u.steps(1)
        st = u.state()
        view = st["view"]
        objs = {}
        for q, (_, _, cls) in MXP.items():
            objs.update({a: q for a in engine_objs(q, cls, [0x62])})
        for raw, s0, eng_before in u.GUIS:
            hit = [a for a in objs if bytes(uc.mem_read(a, 0x24)) == raw[:0x24] and bytes(uc.mem_read(a + 0x28, 8)) == raw[0x28:0x30]]
            if not hit:
                out["bad"].append(("unmatched", f, raw[:0x24].hex()))
                continue
            a = next((h for h in hit if h in eng_before), hit[0])
            q = objs[a]
            fresh = a in eng_before
            want = eng_before[a] if fresh else stock_sum(a)
            r = out["stats"].setdefault(q, [0, 0, 0])
            r[0] += 1
            r[1] += want == s0
            r[2] += fresh
            w = i32(mx_cell(view, q) + 0xC)
            gx = pan_x(w, units(0x62, s0, 0))
            if want != s0 or st["m"][q]["g"] != gx:
                out["bad"].append((q, f, fresh, hex(want), hex(s0), gx, st["m"][q]))
            if q == 15 and lane is not None:
                srcs = [struct.unpack("<I", raw[8 * j:8 * j + 4])[0] for j in raw[0x20:0x24][:struct.unpack("<I", raw[0x24:0x28])[0]]]
                out["lane"] += lane in srcs
                out["zero"] += ZERO in srcs
        for q in MXP:
            out["white"][q].add(st["m"][q]["w"])
            out["grey"][q].add(st["m"][q]["g"])
    out["st"] = u.state()
    return out


def mixer_pixels(label, st):
    """2.6's picture (markers off) with stock's own marker at the grey x drawn in grey under the pad's own; the pad's own:
    stock's cell (its vtable) with its marker at the white x"""
    view = st["view"]
    img = u.draw()
    old = u.poke_grey(mgrey=0)
    img0 = u.draw()
    exp = img0.copy()
    n22, wbad = 0, []
    for q in MXP:
        cell = mx_cell(view, q)
        x, y, w = (i32(cell + o) for o in (4, 8, 0xC))
        box = np.zeros((H, W), bool)
        box[y:y + 11, x:x + w + 1] = True                    # (stock's marker is two lines: x and x + 1, x up to w - 1)
        keep, vt = u.u32(cell + 0x184), u.u32(cell)
        u.e.w32(cell, 0x080EFFC4)
        u.e.w32(cell + 0x184, st["m"][q]["w"] & 0xFFFFFFFF)
        uc.mem_write(cell + 0x17D, b"\1")
        ow = u.draw()
        u.e.w32(cell, vt)
        if (ow != img0)[box].any():
            wbad.append((q, st["m"][q]["w"], int((ow != img0)[box].sum())))
        if st["m"][q]["show"]:
            u.e.w32(cell, 0x080EFFC4)
            u.e.w32(cell + 0x184, st["m"][q]["g"] & 0xFFFFFFFF)
            uc.mem_write(cell + 0x17D, b"\1")
            og = u.draw()
            u.e.w32(cell, vt)
            mk = og[y + 5, x + st["m"][q]["g"]]
            need = box & (og != img0) & (og == mk) & (img0 != mk)
            exp[need] = 22
            n22 += int(need.sum())
        u.e.w32(cell + 0x184, keep)
    u.poke_grey(mgrey=old[1])
    diff = np.argwhere(img != exp)
    check(f"{label}: the picture = 2.6's with stock's marker at each grey Pan drawn in grey under the pad's own ({n22} grey "
          f"pixels), the pad's own stock's marker at the white Pan ({ {q: st['m'][q]['w'] for q in MXP} })",
          not len(diff) and n22 > 0 and not wbad,
          ([(int(x_), int(y_), int(img[y_, x_]), int(exp[y_, x_])) for y_, x_ in diff[:6]], wbad))


def mixer_check():
    u.screen(0x00, 0x2E, 3)
    for r, c in ((0, 2), (1, 1)):
        s.pad_msg(0x42, r, c, 72, 100)
    o = mixer_follow(10)
    st, stats = o["st"], o["stats"]
    check(f"the Mixer: grey Pan markers on (0,2) Slicer, (1,1) Sample and (3,3) (a LIVE REC slot) only; each GUI sum the "
          f"engine's object, bit for bit its sum ({stats}), the marker at FUN_080a4ec4's x for it",
          st["mgrey"] == (1 << 8 | 1 << 5 | 1 << 15) and not o["bad"] and set(stats) == {8, 5, 15} and
          all(a == b for a, b, _ in stats.values()) and stats[8][2] > 0 and stats[5][2] > 0, (hex(st["mgrey"]), o["bad"][:4], stats))
    mixer_pixels("the Mixer", st)


mixer_check()

# ======================================================================================== MIDI only: white, no grey
u.screen(0x10, 0x18, 3)
st = u.state()
k0 = big(st["view"], 2, st["big0"])                          # Pitch: Pitch bend 50 % (2.7: a MIDI source, white)
u.midi(bytes([0xE0, 0x7F, 0x7F]), bytes([0xB0, 77, 127]))
u.steps(3)
st = u.state()
img = u.draw()
old = u.poke_grey(0)
img0 = u.draw()
u.poke_grey(old[0])
labs = []
hk = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: labs.append((bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0) + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0) + 0x53, 1)[0])), begin=0x080C3D2C, end=0x080C3D2C)
hk2 = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: labs.append((bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0) + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0) + 0x53, 1)[0])), begin=0x080C3FC6, end=0x080C3FC6)
u.draw(1, 0)
u.draw(0, 1)
uc.hook_del(hk)
uc.hook_del(hk2)
pb = struct.unpack("<f", bytes(uc.mem_read(p0 + 1 * 0x1390 + 0x140, 4)))[0]
check(f"a pad with MIDI slots only (CC, Pitch bend): no grey needle, the picture the no-grey one; Pitch bend {pb:.4f} "
      f"moves Pitch's white needle (2.7): its number cyan at +8.00 (+2 st + 50 % x 12) ({[l for l in labs if l[1] == 5]})",
      st["grey"] == 0 and (img == img0).all() and not (img == 22).any() and u.u32(k0) != VT_BIG and
      ("+8.00", 5) in labs, (st["grey"], labs[:12]))

# ======================================================================================== the redraws
u.screen(0x00, 0x18, 3)
st = u.state()
knobs = [i for i in range(8) if st["grey"] >> i & 1]
kaddr = {big(st["view"], i, st["big0"]): i for i in knobs}
drawn = []
hd = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: (uc_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF) in kaddr and uc_.mem_read(uc_.reg_read(fwrig.arm_const.UC_ARM_REG_R1) + 1, 1)[0] and drawn.append(kaddr[uc_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF]), begin=0x080A9900, end=0x080A9900)
moved = passes = quiet = 0
prev = [(st["k"][i]["show"], st["k"][i]["p"] if st["k"][i]["show"] else None) for i in knobs]
mism = []
for f in range(120):
    drawn.clear()
    u.steps(1)
    st = u.state()
    now = [(st["k"][i]["show"], st["k"][i]["p"] if st["k"][i]["show"] else None) for i in knobs]
    ch = now != prev
    prev = now
    moved += ch
    passes += bool(drawn)
    quiet += not ch
    if bool(drawn) != ch:
        mism.append((f, ch, sorted(set(drawn))))
check(f"redraws: over 120 frames of the Main page (LFO 2 / 3, ENV, VEL, KEY moving), a redraw pass exactly on the "
      f"{moved} frames where a grey needle's pixels moved, none on the {quiet} others ({passes} passes)",
      not mism and 0 < moved < 120 and passes == moved, mism[:6])
uc.hook_del(hd)

# ======================================================================================== the cache and its signature
LS = u.s.call(e.sym["master_block_b2"] & ~1)[1] + 0x56800
lfo2 = lambda q_: LS + 0x18 + q_ * 2 * 0x1C                  # noqa: E731   lfo.c l[p][0], p = row * 4 + col
s.pad_msg(0x42, 1, 2, 60, 100)                               # pad (1,2): its LFO 2 in use, then held at +1
u.steps(2)
uc.mem_write(lfo2(6) + 8, struct.pack("<I", 0x40000000))
u.steps(4)
u.screen(0x12, 0x18, 4)
uc.mem_write(lfo2(6) + 8, struct.pack("<I", 0x40000000))
u.steps(2)
stA = u.state()
u.screen(0x12, 0x1A, 2)
uc.mem_write(lfo2(6) + 8, struct.pack("<I", 0x40000000))
u.steps(2)
stB = u.state()
img, img0, n22, nover, pbad = pixel_check(u, [i for i in range(8) if stB["grey"] >> i & 1], "LFO page")
ka, kb = stA["k"][1], stB["k"][1]
check(f"the cache follows the signature: the Main page's Filter and the LFO page's Rate (one widget) both grey 500, "
      f"white 0 (LFO 2 held at +1), each its own needle ({ka['p']} / {kb['p']}); the LFO page's picture is stock's "
      f"needle at 500 in grey ({n22} px)",
      stA["grey"] == 2 and stB["grey"] == 2 and (ka["id"], ka["g"], ka["w"]) == (0xC8, 500, 0) and
      (kb["id"], kb["g"], kb["w"]) == (0x09, 500, 0) and ka["p"] != kb["p"] and not pbad and n22 > 0,
      (stA["grey"], stB["grey"], ka, kb, pbad))

s.pad_msg(0x42, 2, 2, 60, 100)                               # (2,2): grey 40 / 60 units from white: the lines share pixels
u.steps(2)
uc.mem_write(lfo2(10) + 8, struct.pack("<I", 0x40000000))
u.screen(0x22, 0x18, 3)
uc.mem_write(lfo2(10) + 8, struct.pack("<I", 0x40000000))
u.steps(2)
st = u.state()
img, img0, n22, nover, pbad = pixel_check(u, [i for i in range(8) if st["grey"] >> i & 1], "overlap")
check(f"needles that share pixels: white stays on top of grey ({n22} grey pixels, {nover} of the grey needles' under "
      f"the white ones)", st["grey"] == 0b1010 and all(st["k"][i]["show"] for i in (1, 3)) and n22 > 0 and nover > 0
      and not pbad, (bin(st["grey"]), pbad, n22, nover))

# ======================================================================================== a default pad: VEL on Level
P33 = p0 + 15 * 0x1390
s.pad_msg(0x42, 3, 3, 60, 100)
u.screen(0x33, 0x18, 3)
st = u.state()
ilv = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x04), None)
seen = []
for vel in (100, 30, 127):
    s.pad_msg(0x42, 3, 3, 60, vel)
    n_sums = []
    for f in range(6):
        u.GUIS.clear()
        u.steps(1)
        n_sums.append(len([1 for r, s0, eb in u.GUIS if r[0x28:0x30] == bytes(uc.mem_read(P33 + 0x154 + 0x28, 8))]))
    v33 = u.u32(P33 + 0x2C)
    want = units(0x04, stock_sum(v33 + 0x150), 0)
    st = u.state()
    seen.append((vel, n_sums, want, st["k"][ilv]["g"] if ilv is not None else None, st["k"][ilv]["show"] if ilv is not None else None))
check(f"a default pad (stock's VEL and MIDI Vol slots on Level): grey Level at each note's velocity (the engine's sum), "
      f"summed only on the frames after a note, not on quiet ones (vel, sums a frame, engine, grey, shown: {seen})",
      ilv is not None and st["k"][ilv]["stat"] and all(w_ == g_ for _, _, w_, g_, _ in seen) and
      all(ns[0] + ns[1] >= 1 and sum(ns[2:]) == 0 for _, ns, _, _, _ in seen) and seen[1][4] == 1, seen)

ipt = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x5C), None)
s.pad_msg(0x42, 3, 3, 72, 100)
u.steps(3)
pseq = []
for val in (3000, -4500, 0):                                 # Pitch turned: a GUI frame before the engine has it, then after
    u.app_msg(0x6E, 0x33, 0x5C, val)
    uc.mem_write(big(st["view"], ipt or 0, st["big0"]) + 0x98, struct.pack("<i", val))   # (the view's setter)
    assert s.call(e.sym["ccv_frame"] & ~1)[0]
    u.steps(3)
    k = u.state()["k"][ipt or 0]
    pseq.append((val, k["w"], k["g"], units(0x5C, stock_sum(u.u32(P33 + 0x2C) + 0x288), val)))
check(f"a knob whose only grey source is KEY (Pitch, 40 %) follows its own knob: the grey needle at the new setting + KEY "
      f"at once, looked at again when the engine takes the turn (setting, white, grey, expected: {pseq})",
      ipt is not None and all(w_ == v_ and g_ == x_ for v_, w_, g_, x_ in pseq) and pseq[0][2] != pseq[0][0], (ipt, pseq))

# ======================================================================================== a silent pad, slot edits
P13 = p0 + 13 * 0x1390
s.pad_msg(0x42, 1, 3, 72, 100)
u.screen(0x13, 0x18, 2)
v13 = u.u32(P13 + 0x2C)
for _ in range(100):                                         # (1,3)'s 0.2 s note long over, its release too
    u.steps(1)
st = u.state()
ires = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x11), 0)
ifil = next((i for i in range(8) if st["k"][i]["id"] == 0xC8), 1)
gs = []
for _ in range(30):                                          # (LFO 2 can sit in Res's clamp for a few frames)
    u.GUIS.clear()
    u.steps(1)
    gs.append(u.state()["k"][ires]["g"])
raw = [r for r, s0, _ in u.GUIS if r[0x28:0x30] == bytes(uc.mem_read(v13 + 0x334 + 0x28, 8))]
vo = bytes(uc.mem_read(v13 + 0x334, 0x24))
check(f"a silent pad shows its last note: Res grey moving on with LFO 2 ({gs[:8]}...), its object the last voice's entries "
      f"(the voice over and unlinked: {uc.mem_read(v13 + 0x2C, 1)[0] == 0 and u.u32(P13 + 0x2C) == 0}); Filter: ENV "
      f"back at 0, no grey (grey {st['k'][ifil]['g'] if st['grey'] >> ifil & 1 else None})",
      len(set(gs)) > 1 and uc.mem_read(v13 + 0x2C, 1)[0] == 0 and u.u32(P13 + 0x2C) == 0 and raw and raw[-1][:0x24] == vo and
      (not st["grey"] >> ifil & 1 or st["k"][ifil]["show"] == 0), (gs, len(raw)))
u.slot_set(1, 3, 0x11, 0, 5, 300)                            # Res slot 0: LFO 2 at 30 % now (was 60 %)
u.steps(2)
u.GUIS.clear()
u.steps(1)
edit = [r for r, s0, _ in u.GUIS if r[0x28:0x30] == bytes(uc.mem_read(v13 + 0x334 + 0x28, 8))]
amt = struct.unpack("<f", edit[-1][0xC:0x10])[0] if edit else None
s.pad_msg(0x42, 1, 3, 72, 100)
u.steps(1)
vn = u.u32(P13 + 0x2C)
check(f"a slot edited on the silent pad shows at once (its object's LFO 2 Amount {amt}), and the next note's voice holds "
      f"the very entries, order, count and clamp the GUI used",
      amt is not None and abs(amt - 0.3) < 1e-7 and bytes(uc.mem_read(vn + 0x334, 0x24)) == edit[-1][:0x24],
      (amt, bytes(uc.mem_read(vn + 0x334, 0x24)).hex(), edit[-1][:0x24].hex() if edit else None))
u.slot_set(1, 3, 0x11, 0, 5, 900)                            # edited while the voice sounds (stock updates the voice)
u.steps(2)
u.GUIS.clear()
u.steps(1)
now = [(r, s0, eb) for r, s0, eb in u.GUIS if r[0x28:0x30] == bytes(uc.mem_read(vn + 0x334 + 0x28, 8))]
check("a slot edited while the voice sounds: the GUI reads that voice (what the engine plays: Amount 90 % there), bit "
      "for bit the engine's sum", now and uc.mem_read(vn + 0x2C, 1)[0] and
      now[-1][0][:0x24] == bytes(uc.mem_read(vn + 0x334, 0x24)) and
      abs(struct.unpack("<f", now[-1][0][0xC:0x10])[0] - 0.9) < 1e-7 and
      (vn + 0x334 not in now[-1][2] or now[-1][2][vn + 0x334] == now[-1][1]), len(now))

# ======================================================================================== pages without needles
lo, hi = u.cv
fn = {n: (e.sym[n] & ~1) for n in ("grey_frame", "pad_obj", "fx_obj", "needle") if n in e.sym}
cnt = {"grey": 0, "all": 0}
hg = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: cnt.__setitem__("grey", cnt["grey"] + 1), begin=fn["pad_obj"], end=fn["pad_obj"])
for scr, name in ((0x19, "Pos"), (0x1C, "Conf"), (0x1B, "LFO+")):
    u.screen(0x00, scr, 3)
    cnt["grey"] = 0
    u.steps(4)
    st = u.state()
    a = u.draw()
    check(f"the {name} page of a pad with grey slots: no grey needle, no grey work (pad_obj ran {cnt['grey']} times)",
          st["grey"] == 0 and cnt["grey"] == 0 and not (a == 22).any(), (st["grey"], cnt["grey"]))
uc.hook_del(hg)

C = cost_section()
med = lambda xs: sorted(xs)[len(xs) // 2]                    # noqa: E731
qm = med([n for n, _ in C["midi"]])
q1, q1o = med([n for n, _ in C["one"][0]]), med([n for n, _ in C["one"][1]])
q4, q4o = med([n for n, _ in C["four"][0]]), med([n for n, _ in C["four"][1]])
mv = [n for n, _ in C["move"]]
sv = [n for n, _ in C["seven"]]
print(f"     GUI instructions a frame (medians): MIDI-only pad {qm:,} (ccvis {med([c for _, c in C['midi']])}); 1 grey "
      f"knob quiet {q1:,} ({q1 - q1o:+d} on the same frames with the grey off); 4 grey knobs quiet {q4:,} ({q4 - q4o:+d}); "
      f"1 grey needle moving every frame {mv}; 7 grey knobs (one moving each frame) {sv[-4:]}", flush=True)
print(f"     GUI stack: lowest SP {C['sp']:#x} with grey ({C['sp_off']:#x} without: {C['sp_off'] - C['sp']:+d} B), its bottom "
      f"{C['stack_lo']:#x}: {C['sp'] - C['stack_lo']} bytes left", flush=True)
cm = med([c for _, c in C["midi"]])
check(f"cost: a pad without grey slots (CC and Pitch bend, Main page): ccvis.c {cm} a quiet frame (2.6: {CCV_MIDI_26}; "
      f"<= + 28: Pitch bend followed (2.7, ~18) and the per-frame check), the frame {qm:,} (2.6 tree: {MIDI_26:,}); 1 grey "
      f"knob {q1 - q1o:+d} (<= 600), 4 grey knobs {q4 - q4o:+d} (<= 2,000) on the same quiet frames without grey; a frame "
      f"where one grey needle moves {max(mv):,} (<= 140,000)",
      cm <= CCV_MIDI_26 + 28 and q1 - q1o <= 600 and q4 - q4o <= 2000 and max(mv) <= 140000 and C["grey4"] == 0b11011,
      (cm, qm, q1, q1o, q4, q4o, mv, bin(C["grey4"])))
check(f"the GUI task's stack: its lowest point with 7 grey knobs redrawn is no deeper than without "
      f"({C['sp_off'] - C['sp']:+d} B) and keeps >= 1 KB ({C['sp'] - C['stack_lo']} B)",
      C["sp"] - C["stack_lo"] >= 1024 and C["sp_off"] - C["sp"] <= 64, (hex(C["sp"]), hex(C["sp_off"])))

# ======================================================================================== the synced LFO Rate
s.pad_msg(0x42, 2, 1, 72, 100)                               # (2,1): lfobeatsync on, its LFO page's Rate is 0x0a
u.screen(0x21, 0x1A, 4)
st = u.state()
v00 = u.u32(p0 + 6 * 0x1390 + 0x2C)
i0a = [i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x0A]
want = []
for _ in range(4):
    u.steps(1)
    f = f32(stock_sum(v00 + 0x4B0))
    want.append((int(f + 0.5) if f >= 0 else int(f - 0.5), u.state()["k"][i0a[0]]["g"] if i0a else None))
check(f"the LFO page with sync on: the synced Rate (0x0a, voice + 0x4b0, x 14 Amounts) grey at the engine's sum to the "
      f"nearest step (FUN_0806fbd8) {want}", i0a and all(a == b for a, b in want), (i0a, want))

u.app_msg(0x6E, 0x02, 0x0C, 1)                               # the Slicer (0,2): sync on, its Rate the synced list (0x0a)
s.pad_msg(0x42, 0, 2, 72, 100)
u.screen(0x02, 0x1A, 4)
st = u.state()
i8 = [i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x0A]
B8, wantb = p0 + 8 * 0x1390 - 0xDC0, []
for _ in range(4):
    u.steps(1)
    fs = [f32(stock_sum(B8 + 0x63C + L * 0x410)) for L in (0, 1)]
    wantb.append(([int(f + 0.5) for f in fs], u.state()["k"][i8[0]]["g"] if i8 else None))
check(f"the same on a Slicer pad (0x0a, its layers' + 0x63c, MOD SEQ 20 % x 14): grey at the engine's sum to the nearest step "
      f"{wantb}", i8 and all(b in a and a[0] == a[1] for a, b in wantb) and wantb[0][1] not in (0, None) and
      wantb[0][1] != st["k"][i8[0]]["w"], (i8, wantb))
u.app_msg(0x6E, 0x02, 0x0C, 0)
u.screen(0x21, 0x1A, 4)
st = u.state()

P6 = p0 + 6 * 0x1390
klfo = big(st["view"], i0a[0] if i0a else 1, st["big0"])
kid = lambda: e.r16(klfo + 0x94) & 0xFFFF                    # noqa: E731
tog = []
for on in (0, 1, 0, 1):                                      # Sync (0x0c) off / on as its knob's own message sets it
    u.app_msg(0x6E, 0x21, 0x0C, on)
    for f in range(3):
        u.steps(1)
        st = u.state()
        want = int(f32(stock_sum(v00 + 0x4B0)) + 0.5)
        ga = [st["k"][i]["id"] for i in range(8) if st["grey"] >> i & 1]
        k = st["k"][i0a[0]] if i0a else st["k"][1]
        px = int((u.draw() == 22).sum())
        ok = (kid() == 0x0A and ga == [0x0A] and k["g"] == want and k["w"] == 6 and bool(px) == bool(k["show"])) if on else \
             (kid() == 0x09 and ga == [] and px == 0)
        tog.append((on, f, ok, hex(kid()), [hex(x) for x in ga], px))
check(f"the LFO page, Sync turned off and on in place: off, the knob is the free Rate (0x09: no slot of its own), no grey "
      f"needle, no grey pixel, from the first frame; on, the synced Rate again, grey at the engine's step "
      f"({[t[3:] for t in tog if t[1] == 0]})", all(t[2] for t in tog), [t for t in tog if not t[2]][:4])

QS = []                                                      # the objects ccvis.c hands FUN_0806fbd8 (the synced sum)
hq = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: u.cv[0] <= (uc_.reg_read(UC_ARM_REG_LR) & ~1) <= u.cv[1] and
                 QS.append(bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0), 0x30))), begin=0x0806FBD8, end=0x0806FBD8)


def wait_silent(P, most=900):
    """steps until pad P's note is over and unlinked"""
    for _ in range(most):
        if u.u32(P + 0x2C) == 0:
            return True
        u.steps(1)
    return False


s.pad_msg(0x42, 2, 1, 72, 100)
u.steps(2)
v6 = u.u32(P6 + 0x2C)
sil = wait_silent(P6)
QS.clear()
u.steps(1)
rawq = [r for r in QS if r[0x28:0x30] == bytes(uc.mem_read(v6 + 0x4B0 + 0x28, 8))]
same_v = bool(rawq) and rawq[-1][:0x24] == bytes(uc.mem_read(v6 + 0x4B0, 0x24))
u.slot_set(2, 1, 0x0A, 0, 5, 300)                            # LFO 2 at 30 %: 0.3 x 14 = 4.2 steps
u.steps(2)
QS.clear()
u.steps(1)
rawe = [r for r in QS if r[0x28:0x30] == bytes(uc.mem_read(v6 + 0x4B0 + 0x28, 8))]
amt = struct.unpack("<f", rawe[-1][0xC:0x10])[0] if rawe else None
s.pad_msg(0x42, 2, 1, 72, 100)
u.steps(1)
vn6 = u.u32(P6 + 0x2C)
check(f"a silent pad's synced Rate: its object the last voice's entries (Amounts x 14); a slot edited there shows at once "
      f"(LFO 2 30 %: {amt} steps) and is, byte for byte, what the next note's voice holds",
      sil and same_v and amt is not None and abs(amt - 4.2) < 1e-5 and
      bytes(uc.mem_read(vn6 + 0x4B0, 0x24)) == rawe[-1][:0x24],
      (sil, same_v, amt, bytes(uc.mem_read(vn6 + 0x4B0, 0x24)).hex(), rawe[-1][:0x24].hex() if rawe else None))
uc.hook_del(hq)

# ======================================================================================== torn reads
s.pad_msg(0x42, 0, 0, 72, 100)
u.screen(0x00, 0x18, 4)
st = u.state()
ires = next((i for i in range(8) if st["grey"] >> i & 1 and st["k"][i]["id"] == 0x11), 3)


def mid_res():
    """pad (0,0) sounding, steps until LFO 2 has Res's grey value about its middle (off its clamp) -> its voice's Res"""
    for f_ in range(400):
        if f_ % 40 == 0:
            s.pad_msg(0x42, 0, 0, 72, 100)
        u.steps(1)
        if f_ % 40 > 2 and 400 < u.state()["k"][ires]["g"] < 650:
            break
    return u.u32(p0 + 0x2C) + 0x334


vres = mid_res()
TORN = {"n": 0, "on": False, "hit": 0}


def torn(uc_, acc, a, sz, v, _):
    pc = uc_.reg_read(fwrig.arm_const.UC_ARM_REG_PC)
    if not TORN["on"] or not lo <= pc <= hi:
        return
    TORN["n"] += 1
    if TORN["n"] == 5:                                       # the audio task rewrites the object meanwhile
        uc_.mem_write(vres + 0xC, struct.pack("<f", 0.123))
        TORN["hit"] += 1


ht = uc.hook_add(UC_HOOK_MEM_READ, torn, begin=vres, end=vres + 0x2F)
gseq, kept = [], []
for f in range(6):
    TORN.update(n=0, on=f % 2 == 1)
    keep = bytes(uc.mem_read(vres, 0x30))
    g0 = u.state()["k"][ires]["g"]
    u.steps(1)
    uc.mem_write(vres, keep)
    g1 = u.state()["k"][ires]["g"]
    gseq.append((f % 2, g0, g1))
uc.hook_del(ht)
check(f"torn reads: a voice object rewritten while the GUI copies it keeps last frame's needle (torn frames: "
      f"{[x for x in gseq if x[0]]}), the others move ({[x for x in gseq if not x[0]]})",
      TORN["hit"] == 3 and all(g0 == g1 for t_, g0, g1 in gseq if t_) and any(g0 != g1 for t_, g0, g1 in gseq if not t_),
      (TORN["hit"], gseq))

# a voice another pad took (its id, + 4), or one that ended (+ 0x2c), and rewritten before the GUI's copy: both reads of
# the copy agree, only the second look at the voice tells
TK = {"on": None, "hit": 0}


def taken(uc_, acc, a, sz, v, _):
    if TK["on"] is None or not lo <= uc_.reg_read(fwrig.arm_const.UC_ARM_REG_PC) <= hi:
        return
    if TK["on"] == "pad":
        uc_.mem_write(v0v + 4, struct.pack("<I", u.u32(p0 + 5 * 0x1390 + 0x18)))   # pad (1,1)'s now
    else:
        uc_.mem_write(v0v + 0x2C, bytes(1))
    uc_.mem_write(vres + 4, struct.pack("<f", 0.123))        # (the setting's Amount: another value)
    TK["on"] = None
    TK["hit"] += 1


vres = mid_res()
v0v = vres - 0x334
ht = uc.hook_add(UC_HOOK_MEM_READ, taken, begin=vres, end=vres + 0x2F)
tseq = []
CCV = e.sym["ccv_frame"] & ~1
for how in ("pad", "ended", None, "pad", "ended", None):
    keep = bytes(uc.mem_read(v0v, 0x540))
    g0 = u.state()["k"][ires]["g"]
    if how is None:                                          # (the same rewrite with the voice still the pad's: it shows)
        uc.mem_write(vres + 4, struct.pack("<f", 0.123))
    TK["on"] = how
    assert s.call(CCV)[0], s.b.crashes                       # ccvis.c's frame alone: no audio block in between
    TK["on"] = None
    uc.mem_write(v0v, keep)
    tseq.append((how, g0, u.state()["k"][ires]["g"]))
    assert s.call(CCV)[0]
uc.hook_del(ht)
check(f"a voice taken by another pad, or ended, between the GUI's two looks (its object rewritten): last frame's needle "
      f"({tseq})", TK["hit"] == 4 and all(a_ == b_ for h_, a_, b_ in tseq if h_) and all(a_ != b_ for h_, a_, b_ in tseq if not h_),
      (TK["hit"], tseq))

# random objects and pointers in the engine's place: never a fault, every grey value inside its knob's range
rng = np.random.default_rng(27)
RANGE = {0x04: (-96000, 12000)}
bad, runs = [], 0
HAND = {"n": 0, "bad": []}
OKR = ((0x20000000, 0x20000), (0x24000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000), (0x38800000, 0x1000),
       (0xC0000000, 0x4000000), (0x08100000, u.u32(0x08100008)))


def _handed(uc_, a, sz, _):
    """every object ccvis.c hands stock's two sums: each entry of its order a word in RAM or bank 2's payload"""
    if not u.cv[0] <= (uc_.reg_read(UC_ARM_REG_LR) & ~1) <= u.cv[1]:
        return
    r = bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, 0x30))
    n = struct.unpack("<I", r[0x24:0x28])[0]
    HAND["n"] += 1
    if n > 4 or any(j > 3 for j in r[0x20:0x20 + n]):
        HAND["bad"].append(("order", n, r[0x20:0x24].hex()))
        return
    for j in r[0x20:0x20 + n]:
        p_ = struct.unpack("<I", r[8 * j:8 * j + 4])[0]
        if p_ & 3 or not any(b_ <= p_ and p_ + 8 <= b_ + z_ for b_, z_ in OKR):
            HAND["bad"].append((j, hex(p_)))


hh = [uc.hook_add(UC_HOOK_CODE, _handed, begin=a_, end=a_) for a_ in (0x0806FB30, 0x0806FBD8)]
# the silent pads' own copies (stock's order rebuilt with the voice sources a note attaches): (1,3) Res, (2,1) the synced
# Rate, (1,1) Pan on the Mixer; every entry's pointer in turn, those the engine's order does not name too
P5 = p0 + 5 * 0x1390
quiet_ = [wait_silent(P) for P in (P13, P6, P5)]
sweep = []
for ref, scr, T, pid in ((0x13, 0x18, P13 + 0x334 + 4, 0x11), (0x13, 0x18, P13 + 0x2F8 + 4, 0xC8),
                         (0x21, 0x1A, P6 + 0x4B0 + 4, 0x0A), (0x00, 0x2E, P5 + 0x184 + 4, 0x62)):
    u.screen(ref, scr, 3)
    st = u.state()
    shown = bool(st["mgrey"] >> 5 & 1) if scr == 0x2E else pid in [st["k"][i]["id"] for i in range(8) if st["grey"] >> i & 1]
    for j in range(4):
        for val in (0x60000000, 0x90000000, 0x00200000, 0xA0000000, 0x40000000, 0xC0000002, 0x24000001, 0xC3FFFFFC, 0x08200000):
            keep = bytes(uc.mem_read(T, 0x30))
            uc.mem_write(T + 8 * j, struct.pack("<I", val))
            ncr, HAND["n"] = len(s.b.crashes), 0
            ok1 = s.call(CCV)[0]
            uc.mem_write(T, keep)
            if not ok1 or len(s.b.crashes) != ncr or HAND["bad"]:
                sweep.append((hex(pid), j, hex(val), s.b.crashes[ncr:][:1], HAND["bad"][:2]))
                HAND["bad"].clear()
    HAND["n"] = 0
    assert s.call(CCV)[0]
    if not shown or not HAND["n"]:
        sweep.append((hex(pid), "not reached", shown, HAND["n"]))
check(f"a silent pad's own copy, a bad pointer in each of its four entries (in the engine's order or not; Main page, LFO "
      f"page, the Mixer; pads silent: {quiet_}): no fault, never handed to stock's sum", not sweep and all(quiet_), sweep[:4])
for ref, scr, q, cls in ((0x00, 0x18, 0, 0), (0x01, 0x18, 4, 1), (0x300, 0x23, None, 0), (0x310, 0x23, None, 0),
                         (0x00, 0x2E, None, 0), (0x13, 0x18, 13, 0), (0x21, 0x1A, 6, 0)):
    u.screen(ref, scr, 2)
    for it in range(60):
        P = p0 + (q or 0) * 0x1390
        spots = [P + 0x2C, P + 0x24, P + 0x54C, P + 0x4EC + 4 * int(rng.integers(0, 24)), LS, cont + 0x13908,
                 u.u32(P + 0x2C) + 0x334 + 4 * int(rng.integers(0, 12)), P - 0xDC0 + 0x484 + 4 * int(rng.integers(0, 12)),
                 P - 0xDC0 + 0x260 + 0x258 + 4, FX_OBJ[0x38] + 4 * int(rng.integers(0, 12)),
                 CONT_RV + 0xB0 + 4 * int(rng.integers(0, 12)), p0 + 8 * 0x1390 - 0xDC0 + 0x26C + 4 * int(rng.integers(0, 12))]
        T = {0x13: P13 + 0x334, 0x21: P6 + 0x4B0}.get(ref, (P5 + 0x184) if scr == 0x2E else P + 0x334) + 4   # the pad's own copy
        spots += [T + 4 * int(rng.integers(0, 12)), T + 8 * int(rng.integers(0, 4))]
        a = spots[int(rng.integers(0, len(spots)))] & ~3
        if not (0x24000000 <= a < 0x24080000 or 0xC0000000 <= a < 0xC4000000):
            continue
        keep = bytes(uc.mem_read(a, 4))
        val = int(rng.choice([rng.integers(0, 1 << 32), 0xC0000000 + int(rng.integers(0, 1 << 26)), 0x7FC00000,
                              0x7F800000, 0xFFFFFFFF, 5, 0x60000000, 0x24000000 + int(rng.integers(0, 1 << 19)),
                              0x08100000 + 4 * int(rng.integers(0, 0x30000))]))
        uc.mem_write(a, struct.pack("<I", val & 0xFFFFFFFF))
        ncr = len(s.b.crashes)
        ok1 = s.call(CCV)[0]
        img = u.draw()
        uc.mem_write(a, keep)
        runs += 1
        st = u.state()
        for i in range(8):
            if st["grey"] >> i & 1 and st["k"][i]["g"] != -0x80000000:
                lo_, hi_ = RANGE.get(st["k"][i]["id"], (UNITS.get(st["k"][i]["id"], ("W", 0, 14))[1:]))
                if not lo_ <= st["k"][i]["g"] <= hi_:
                    bad.append((hex(st["k"][i]["id"]), st["k"][i]["g"]))
        if not ok1 or len(s.b.crashes) != ncr:
            bad.append(("fault", hex(a), hex(val), s.b.crashes[ncr:][:1]))
            break
for h_ in hh:
    uc.hook_del(h_)
check(f"random objects and pointers in the engine's place ({runs} runs on 7 screens): no fault, every grey value inside "
      f"its knob's range, every entry handed to stock's sum in RAM or bank 2", not bad and runs > 200 and not HAND["bad"],
      (bad[:4], HAND["bad"][:4]))

# ======================================================================================== K3: the FX grid's send bars
GRIDV, VT_BAR, BAR_H = 0x6BD40, 0x080F16D8, 109
G_BAR = (0x2254, 0x2300)
LANE = lambda pool, ln: pool + 32 + ln * 128                 # noqa: E731   struct lr_pool: 32 bytes, then lane[16]


def gbar(e_):
    """ccvis.c's struct gb e_ (in the grey cache, after its key): h, show, lr[2], hv[2] (position, y)"""
    _, mb = u.blocks()
    a = mb + 0x56800 + 0xE80 + 4 + e_ * 32
    h, show, lr0, lr1, pos, y = struct.unpack("<hBxiiII", bytes(uc.mem_read(a, 20)))
    return dict(h=h, show=show, lr=(lr0, lr1), pos=pos, y=y)


def grid_pick(row, col):
    """a pad tapped on the FX grid (the cell's press through the view's notify, as test_fxsend.py does)"""
    V = u.gui + GRIDV
    uc.mem_write(SCRATCH + 0x7A0, struct.pack("<HHIHHiii", 3, 0, 0, row << 4 | col, 0, 0, 0, 0))
    assert s.call(u.u32(u.u32(V) + 0x30) & ~1, V, SCRATCH + 0x7A0)[0]
    u.steps(2)


def fill_model(v):
    """stock's fill height for value v (FUN_080c2040, 0..1000 on 109 px): float32 operations"""
    return int(np.float32(np.float32(v) - np.float32(0)) / np.float32(1000.0) * np.float32(BAR_H))


# the audio side's y: lfo_gain's sum at its first vmul onto itself (sN = y, before x log2(10) / 500; the compiler picks N),
# keyed by the send (r2 at its entry)
LG = e.sym["lfo_gain"] & ~1
_md = __import__("capstone").Cs(__import__("capstone").CS_ARCH_ARM, __import__("capstone").CS_MODE_THUMB + __import__("capstone").CS_MODE_MCLASS)
LG_MUL, LG_Y = next((i.address, int(i.op_str.split(",")[0][1:])) for i in _md.disasm(bytes(uc.mem_read(LG, 0x200)), LG)
                    if i.mnemonic == "vmul.f32" and len(set(i.op_str.replace(" ", "").split(",")[:2])) == 1)
AY = {"sb": None, "y": {}, "pad": {}, "v": {}}


def _lg_in(uc_, a, sz, _):
    if a == LG:                                              # (the pad, and its newest voice as the mix sees it)
        AY["sb"] = uc_.reg_read(fwrig.arm_const.UC_ARM_REG_R2)
        pad = AY["pad"][AY["sb"]] = uc_.reg_read(fwrig.arm_const.UC_ARM_REG_R3) & 0xFFFFFFFF
        AY["v"][AY["sb"]] = u.u32(pad + 0x2C)
    elif AY["sb"] is not None:
        AY["y"][AY["sb"]] = uc_.reg_read(UC_ARM_REG_S0 + LG_Y) & 0xFFFFFFFF
        AY["sb"] = None


hlg = [uc.hook_add(UC_HOOK_CODE, _lg_in, begin=LG, end=LG), uc.hook_add(UC_HOOK_CODE, _lg_in, begin=LG_MUL, end=LG_MUL)]
for (r, sid, v) in ((3, 0x177, 400), (4, 0x177, 700), (3, 0x179, 300)):
    u.app_msg(0x6E, 0x300 | r << 4, sid, v)                  # rows 3 / 4 (refs 0x330 / 0x340): FX 3 / FX 4 faders
# the LIVE REC slots, on the first three free lanes K3L (the project's own takes, K2, hold the first ten): (3,1) FX 2
# slot 1 -> K3L[0], (3,2) FX 2 slot 0 -> K3L[1], its FX 3 slot 0 -> K3L[2]
POOL = s.call(e.sym["lr_pool"] & ~1, 1)[1] & 0xFFFFFFFF
K3L = [ln for ln in range(16) if e.r8(LANE(POOL, ln) + 9) == 0][:3] if POOL >= 0xC0000000 else [4, 5, 6]
check(f"K3: LIVE REC's pool for the send takes ({POOL:#x}), three free lanes {K3L}", POOL >= 0xC0000000 and len(K3L) == 3,
      (hex(POOL), K3L))


def lrec_slot(row, col, dest, slot, ln):
    cl = APP + 0x1840 + row * 0xF0 + col * 0x30
    sp, n = u.u32(cl + 0x10), e.r16(cl + 0x14)
    for i in range(n):
        amt, src, dst, sl = struct.unpack("<iHHh", bytes(uc.mem_read(sp + 12 * i, 10)))
        if dst == dest and sl == slot:
            gen = e.r8(LANE(POOL, ln) + 8)
            uc.mem_write(sp + 12 * i + 4, struct.pack("<H", 0x2000 | (gen & 0x7F) << 6 | ln))
            return True
    return False


check("K3: the LIVE REC slots in place", all((lrec_slot(3, 1, 0xDA, 1, K3L[0]), lrec_slot(3, 2, 0xDA, 0, K3L[1]),
                                               lrec_slot(3, 2, 0x14E, 0, K3L[2]))))
for r, c in ((3, 0), (3, 1), (3, 2)):
    s.pad_msg(0x42, r, c, 60, 100)
u.screen(0x00, 0x30, 40)                                     # the grid; fxs_frame reads one pad a frame: all of them read
grid_pick(3, 0)
V = u.gui + GRIDV
P30 = p0 + 3 * 0x1390


def follow_bars(label, page2, p, P, frames=12, note=None, sends=(0, 1), closed=()):
    """frames on the grid: each bar's y (the GUI's, fxs_heard) bit for bit the audio's (lfo_gain's) of the block before,
    its position clamp(x + y, 0, 1000), its marker at stock's fill for that position rounded, shown where that is not
    where the bar's own fill ends. A block whose mix still had the pad's last note (a note starting after it: the GUI
    reads the new one's LFO 1, what the next block plays) is left out of the y check and counted. `closed`: sends the
    mix must never run (no sum in any block) and whose bar shows no marker, position 0, on every frame"""
    bad, n_eq, shown, newnote = [], 0, 0, 0
    for f in range(frames):
        if note and f % 6 == 0:
            s.pad_msg(0x42, *note, 60, 100)
        AY["y"].clear()
        u.steps(1)
        for e_ in closed:
            g = gbar(e_)
            if page2 * 32 + p * 2 + e_ in AY["y"] or g["show"] or f32(g["pos"]) != 0.0:
                bad.append((label, f, e_, "closed", AY["y"].get(page2 * 32 + p * 2 + e_), g))
        for e_ in sends:
            sb = page2 * 32 + p * 2 + e_
            g = gbar(e_)
            bar = V + G_BAR[e_]
            x = X0[label][e_]
            ya = AY["y"].get(sb)
            fh = struct.unpack("<i", bytes(uc.mem_read(bar + 0x50, 4)))[0]
            h = fill_model(int(f32(g["pos"]) + 0.5))
            if ya is not None and sb in L1 and AY["v"].get(sb) != u.u32(P + 0x2C):
                newnote += 1
                ok = 0.0 <= f32(g["pos"]) <= 1000.0 and g["h"] == h and g["show"] == (h != fh)
            else:
                want_pos = np.float32(min(max(np.float32(x) + np.float32(f32(ya)), np.float32(0)), np.float32(1000))) if ya is not None else None
                ok = (ya is not None and g["y"] == ya and f32(g["pos"]) == want_pos and g["h"] == h and
                      g["show"] == (h != fh))
                n_eq += ok
            shown += g["show"]
            if not ok:
                bad.append((label, f, e_, ya and hex(ya), hex(g["y"]), f32(g["pos"]), g["h"], h, g["show"], fh))
    return bad, n_eq, shown, newnote


L1 = {24}                                                    # the sends with a Sample pad's (per note) LFO 1 slot


X0 = {"Sample FX 1 / FX 2": (500, 0), "Sample FX 3 / FX 4": (400, 700), "Clip FX 1": (600, 0)}
bad, n_eq, shown, nn = follow_bars("Sample FX 1 / FX 2", 0, 12, P30, note=(3, 0))
st = u.state()
check(f"K3 Sample pad (3,0), FX 1 at 500 (LFO 2, LFO 1, MOD SEQ) and FX 2 at 0 (LFO 2 Sine: opens it): both bars' "
      f"sums bit for bit the send mixes' of the block before ({n_eq} equal, {nn} after a note start), the position "
      f"clamp(x + y, 0, 1000), the marker at stock's fill for it (shown on {shown})",
      not bad and n_eq + nn == 24 and nn <= 2 and shown > 0 and st["live"] == 3 and st["grey"] == 3 and
      all(u.u32(V + b) != VT_BAR for b in G_BAR), (bad[:3], st["live"], st["grey"]))


def fcall(fn, *args, s0=None):
    """fn(args) below the GUI task's frame, s0 set first (a float argument) -> (r0, s0 bits)"""
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, s0)
    uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
    assert s.b.run(fn, fwrig.RET, sp, 2_000_000, "call", args), s.b.crashes
    r = (uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, uc.reg_read(UC_ARM_REG_S0) & 0xFFFFFFFF)
    uc.context_restore(saved)
    return r


# page 2: FX 3 at 400 (LFO 3), FX 4 at 700 (LFO 2 pushing down)
FX34_NEXT = e.sym["fx34_next"] & ~1
fcall(FX34_NEXT, 0x30)
u.steps(2)
bad, n_eq, shown, nn = follow_bars("Sample FX 3 / FX 4", 1, 12, P30, note=(3, 0))
st = u.state()
check(f"K3 the grid's FX 3 / FX 4 page, pad (3,0): FX 3 at 400 (LFO 3) and FX 4 at 700 (LFO 2 -30 %): bit for bit the "
      f"FX 3 / FX 4 send mix's sums ({n_eq} equal), position and marker as above (shown on {shown})",
      not bad and n_eq == 24 and shown > 0 and st["layer"] == 1 and st["grey"] == 3, (bad[:3], st["layer"], st["grey"]))
fcall(FX34_NEXT, 0x30)                                       # back to FX 1 / FX 2 (the screen stays the grid)
u.steps(2)

# a Clip pad: its own LFO 1 (the pad + 0x38c), and FX 2 at 0 with a LIVE REC slot: closed whatever its LFO 2 does
grid_pick(3, 1)
P31 = p0 + 7 * 0x1390
X0["Clip FX 1"] = (600, 0)
bad, n_eq, shown, nn = follow_bars("Clip FX 1", 0, 13, P31, frames=24, note=(3, 1), sends=(0,), closed=(1,))   # p = 3 x 4 + 1
st = u.state()
check(f"K3 a Clip pad (3,1), FX 1 at 600 (its own LFO 1, LFO 2): bit for bit its send mix's sums ({n_eq} equal; the "
      f"mix's pad {AY['pad'].get(26, 0):#x}: the engine pad's Clip / Slicer part, - 0xdc0), marker shown on {shown}; FX 2 "
      f"at 0 with LIVE REC and LFO 2 Sine 30 %: never mixed, no marker, on all 24 frames",
      not bad and n_eq == 24 and st["cls"] == 1 and AY["pad"].get(26) == P31 - 0xDC0, (bad[:3], st["cls"], sorted(AY["y"])))

# (3,2): FX 1 at 0 with LFO 2 Sine+ at -30 % (cannot open it): never mixed, no marker. FX 2 at 300 with LIVE REC (K3L[1])
# and LFO 2 Sine+ 20 %: the take not playing -> the fader; playing -> its gain back to the fader
grid_pick(3, 2)
P32 = p0 + 11 * 0x1390
X0["Sample FX 2 LREC"] = (0, 300)
s.pad_msg(0x42, 3, 2, 60, 100)
bad, n_eq, shown, nn = follow_bars("Sample FX 2 LREC", 0, 14, P32, frames=12, sends=(1,), closed=(0,))
check(f"K3 (3,2): FX 1 at 0 with LFO 2 Sine+ pushing down: never mixed, no marker, on all 12 frames; FX 2 at 300 with a "
      f"LIVE REC slot whose take does not play and LFO 2: the fader + the mix's sum, bit for bit ({n_eq} of 12)",
      not bad and n_eq == 12, bad[:3])

POKE = {}
CCV_FRAME = e.sym["ccv_frame"] & ~1


def _poke(uc_, a, sz, _):
    """the lane's state as a playing take leaves it, written just before ccvis.c reads it (after lr_frame)"""
    for ln, (val, ui, tgt, own) in POKE.items():
        L = LANE(POOL, ln)
        uc_.mem_write(L + 4, struct.pack("<f", val))
        uc_.mem_write(L + 9, bytes([2]))                     # LR_BOUND
        uc_.mem_write(L + 12, struct.pack("<HHB", own, tgt, 1))   # owner, target, take LR_TAKE
        uc_.mem_write(L + 19, bytes([ui]))


hp = uc.hook_add(UC_HOOK_CODE, _poke, begin=CCV_FRAME, end=CCV_FRAME)
keep_l = {ln: bytes(uc.mem_read(LANE(POOL, ln), 128)) for ln in (K3L[1], K3L[2])}


def lrec_frame(ln, val, ui=1, tgt=0xDA, own=0x100 + 14):
    POKE.clear()
    POKE[ln] = (val, ui, tgt, own)
    assert s.gui_frame(), s.b.crashes
    POKE.clear()


y_prev = gbar(1)["y"]
seen = []
for x, (val, ui) in ((250, (None, 1)), (0, (0.0, 1)), (300, (None, 1 | 4)), (1000, (None, 1)), (1, (None, 1))):
    gx = fcall(0x08060930, s0=f32b(np.float32(x) / np.float32(1000.0)))[1] if val is None else f32b(val)
    lrec_frame(K3L[1], f32(gx), ui)
    g = gbar(1)
    seen.append((x, ui, g["lr"][1], f32(g["pos"]), g["y"] == (y_prev if x else 0)))
want = [(250, 1, 250, float(np.float32(min(max(np.float32(250) + np.float32(f32(y_prev)), 0), 1000)))),
        (0, 1, None, 0.0), (300, 5, None, float(np.float32(min(max(np.float32(300) + np.float32(f32(y_prev)), 0), 1000)))),
        (1000, 1, 1000, 1000.0), (1, 1, 1, float(np.float32(min(max(np.float32(1) + np.float32(f32(y_prev)), 0), 1000))))]
okl = all(a[0] == b[0] and (b[2] is None or a[2] == b[2]) and a[3] == b[3] and a[4] for a, b in zip(seen, want))
check(f"K3 LIVE REC on FX 2 (3,2) playing a take: its gain (stock's curve at 250 / 1000 / 1) back to that fader, + LFO 2's "
      f"sum; a gain of 0: closed; a touched take (the hand): the fader ({seen})", okl, (seen, want))
# the curves taken back exactly: random faders, FX 1 / FX 2 (stock's FUN_08060930) and FX 3 / FX 4 (fx34.c's)
rng3 = np.random.default_rng(3)
xs = [1, 2, 999, 1000] + [int(v) for v in rng3.integers(1, 1001, 26)]
miss = []
for x in xs:
    lrec_frame(K3L[1], f32(fcall(0x08060930, s0=f32b(np.float32(x) / np.float32(1000.0)))[1]))
    if gbar(1)["lr"][1] != x:
        miss.append(("FX 2", x, gbar(1)["lr"][1]))
fcall(FX34_NEXT, 0x30)
u.steps(2)
G34 = e.sym["fx34_send_gain"] & ~1
for x in xs:
    lrec_frame(K3L[2], f32(fcall(G34, x)[1]), tgt=0x14E)
    if gbar(0)["lr"][1] != x:
        miss.append(("FX 3", x, gbar(0)["lr"][1]))
fcall(FX34_NEXT, 0x30)
uc.hook_del(hp)
for ln, b_ in keep_l.items():
    uc.mem_write(LANE(POOL, ln), b_)
u.steps(2)
check(f"K3 a take's gain taken back to its fader exactly: {len(xs)} faders on FX 2 (stock's curve) and on FX 3 (fx34.c's "
      f"curve)", not miss, miss[:6])

# the pixels: the partial layer = the one without the markers, a grey line where stock's fill would end; the whole
# layer untouched
grid_pick(3, 0)
s.pad_msg(0x42, 3, 0, 60, 100)
u.steps(3)
st = u.state()
img = u.draw()
imgw = u.draw(1, 0)
old = u.poke_grey(0)
img0 = u.draw()
imgw0 = u.draw(1, 0)
u.poke_grey(old[0])
exp = img0.copy()
n22 = 0
for e_ in range(2):
    g = gbar(e_)
    if not g["show"]:
        continue
    bar = V + G_BAR[e_]
    x_, y_, w_ = (struct.unpack("<i", bytes(uc.mem_read(bar + o, 4)))[0] for o in (4, 8, 0xC))
    row = y_ + max(g["h"], 1) - 1
    exp[row, x_ + 1:x_ + w_ - 1] = 22
    n22 += w_ - 2
diff = np.argwhere(img != exp)
check(f"K3 the grid's picture: 2.6's partial layer with a grey line ({n22} px) across each bar where stock's fill at the "
      f"heard position ends; the whole layer (bars, fills) unchanged",
      n22 > 0 and not len(diff) and (imgw == imgw0).all(),
      [(int(x), int(y), int(img[y, x]), int(exp[y, x])) for y, x in diff[:6]])
fills = [(v, fill_model(v)) for v in range(1001)]
stock_fill = []
barA = V + G_BAR[0]
keepb = bytes(uc.mem_read(barA + 0x44, 16))
for v in range(1001):
    fcall(0x080C2040, barA, v)
    stock_fill.append((v, struct.unpack("<i", bytes(uc.mem_read(barA + 0x50, 4)))[0]))
uc.mem_write(barA + 0x44, keepb)
check("K3 the test's fill model = stock's FUN_080c2040 for every fader 0..1000", fills == stock_fill,
      [a for a, b in zip(fills, stock_fill) if a != b][:4])

# redraws: the bar's partial flag set by ccvis.c exactly on the frames where its marker moved or came / went
lo3, hi3 = u.cv
MARK = {"n": [0, 0]}


def _mark(uc_, acc, a, sz, v, _):
    if lo3 <= uc_.reg_read(fwrig.arm_const.UC_ARM_REG_PC) <= hi3:
        MARK["n"][0 if a == V + G_BAR[0] + 0x41 else 1] += 1


hm = [uc.hook_add(UC_HOOK_MEM_WRITE, _mark, begin=V + b + 0x41, end=V + b + 0x41) for b in G_BAR]
prev = [(gbar(k)["show"], gbar(k)["h"]) for k in range(2)]
mism, moved = [], 0
for f in range(40):
    if f % 20 == 0:
        s.pad_msg(0x42, 3, 0, 60, 100)
    MARK["n"] = [0, 0]
    u.steps(1)
    now = [(gbar(k)["show"], gbar(k)["h"]) for k in range(2)]
    for k in range(2):
        ch = now[k] != prev[k] and (now[k][0] or prev[k][0])
        moved += ch
        if bool(MARK["n"][k]) != ch:
            mism.append((f, k, prev[k], now[k], MARK["n"][k]))
    prev = now
for h_ in hm:
    uc.hook_del(h_)
check(f"K3 redraws: over 40 frames a bar is marked for a redraw exactly when its marker moves, comes or goes ({moved} "
      f"times), never otherwise", not mism and 0 < moved, mism[:6])

# a pad without send slots: no marker, the bars stock's again; a pad not picked: nothing
grid_pick(1, 0)
u.steps(2)
st = u.state()
img = u.draw()
check("K3 a pad whose sends have no LFO / SEQ / LIVE REC slot: no marker, both bars stock's own vtable again, no grey",
      st["grey"] == 0 and all(u.u32(V + b) == VT_BAR for b in G_BAR) and not (img == 22).any(),
      (st["grey"], [hex(u.u32(V + b)) for b in G_BAR]))

# torn / random state: the send summary, the LIVE REC lanes and the pad in fxs_heard's place never fault, the position
# stays inside the bar
grid_pick(3, 2)
u.steps(2)
jj, _ = u.blocks()
FXS = jj + 0x40 + 0x8F0 + 0xC0 + 0x140                       # j3.h J3_FXS (test_fxsend.py's J3_FXS)
rng4 = np.random.default_rng(31)
bad, runs = [], 0
spots = [FXS + o for o in (0, 4, 0x18, 0x1C, 0x58, 0x5C)] + [FXS + 0x60 + 10 * sb + o for sb in (28, 29, 60) for o in (0, 4, 6)] + \
        [LANE(POOL, K3L[1]) + o for o in (4, 8, 12, 16)] + [P32 + 0x2C, P32 + 0x24, P32 - 0xDC0 + 0x38C]
for it in range(80):
    a = spots[int(rng4.integers(0, len(spots)))] & ~3
    keep = bytes(uc.mem_read(a, 4))
    val = int(rng4.choice([rng4.integers(0, 1 << 32), 0xC0000000 + int(rng4.integers(0, 1 << 26)), 0x7FC00000, 0x7F800000,
                           0xFFFFFFFF, 0x24000000 + int(rng4.integers(0, 1 << 19)), 1 << int(rng4.integers(0, 32))]))
    uc.mem_write(a, struct.pack("<I", val & 0xFFFFFFFF))
    ncr = len(s.b.crashes)
    ok1 = s.call(CCV_FRAME)[0]
    img = u.draw()
    uc.mem_write(a, keep)
    runs += 1
    for k in range(2):
        g = gbar(k)
        if u.state()["grey"] >> k & 1 and g["h"] != -1 and not (0.0 <= f32(g["pos"]) <= 1000.0 and 0 <= g["h"] <= BAR_H):
            bad.append((hex(a), hex(val), k, f32(g["pos"]), g["h"]))
    if not ok1 or len(s.b.crashes) != ncr:
        bad.append(("fault", hex(a), hex(val), s.b.crashes[ncr:][:1]))
        break
check(f"K3 random words in the send summary, the LIVE REC lane and the pad ({runs} runs): no fault, every marker inside "
      f"its bar", not bad and runs == 80, bad[:4])

# the voice a bar's LFO 1 reads (fxs_heard: pad (3,0), FX 1): a pointer out of RAM or off its word is never followed
grid_pick(3, 0)
s.pad_msg(0x42, 3, 0, 60, 100)
u.steps(3)
pools = [u.u32(p0 + q * 0x1390 + 0x24) for q in range(16)]
pool, v30 = u.u32(P30 + 0x24), u.u32(P30 + 0x2C)
FOL = []
hf = uc.hook_add(UC_HOOK_MEM_READ, lambda uc_, acc, a, sz, v, _: FOL.append((hex(a), sz)) if s.b.stage != "audio" and (
                 a & 3 and sz == 4 or 0x60000000 <= a < 0x60010000) else None)
bad, g30 = [], gbar(0)
for pv, nv in ((0x60000000, 0x60000540), (0x60000000, 0x60000000), (pool, v30 + 2), (pool | 2, v30 + 2), (pool, v30 + 1),
               (0xC3FFFFF0, 0xC3FFFFF0)):
    keep, keep2 = bytes(uc.mem_read(P30 + 0x24, 0xC)), bytes(uc.mem_read(v30, 0x540))
    uc.mem_write(P30 + 0x24, struct.pack("<I", pv))
    uc.mem_write(P30 + 0x2C, struct.pack("<I", nv))
    if pool <= nv < pool + 32 * 0x540:                       # (what lies there passes for a voice of the pad, sounding)
        uc.mem_write(nv + 4, struct.pack("<I", u.u32(P30 + 0x18)))
        uc.mem_write(nv + 0x2C, b"\2")
        uc.mem_write(nv + 0x524, struct.pack("<f", 0.99))
    FOL.clear()
    ncr = len(s.b.crashes)
    ok1 = s.call(CCV_FRAME)[0]
    uc.mem_write(P30 + 0x24, keep)
    uc.mem_write(v30, keep2)
    if not ok1 or len(s.b.crashes) != ncr or FOL or gbar(0)["pos"] != g30["pos"]:
        bad.append((hex(pv), hex(nv), s.b.crashes[ncr:][:1], FOL[:2], f32(gbar(0)["pos"]), f32(g30["pos"])))
        if not ok1:
            break
uc.hook_del(hf)
check(f"K3 a pool and voice out of RAM, or a voice pointer off its word (pad (3,0), LFO 1 on FX 1): not followed, last frame's "
      f"marker; every pad's pool is there ({sum(0x24000000 <= x < 0xC4000000 and not x & 3 for x in pools)} of 16)",
      not bad and all(0x24000000 <= x < 0xC4000000 and not x & 3 for x in pools), (bad[:3], [hex(x) for x in pools[:4]]))

# cost (test_guicost.py's count) and the GUI task's stack
md3 = __import__("capstone").Cs(__import__("capstone").CS_ARCH_ARM, __import__("capstone").CS_MODE_THUMB + __import__("capstone").CS_MODE_MCLASS)
NC3, POLL3, CNT3 = {}, {"ret": 0}, {"n": 0, "on": False, "cv": 0, "sp": 1 << 32}


def blk3(uc_, a, sz, _):
    if not CNT3["on"] or s.b.stage != "gui":
        return
    if a == 0x0807ABC2 and not POLL3["ret"]:
        POLL3["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
    if POLL3["ret"]:
        if a != POLL3["ret"]:
            return
        POLL3["ret"] = 0
    n = NC3.get((a, sz))
    if n is None:
        n = NC3[(a, sz)] = sum(1 for _ in md3.disasm_lite(bytes(uc_.mem_read(a, sz)), a)) or 1
    CNT3["n"] += n
    if lo3 <= a <= hi3:
        CNT3["cv"] += n
    sp = uc_.reg_read(UC_ARM_REG_SP)
    if sp < CNT3["sp"]:
        CNT3["sp"] = sp


LS3 = u.blocks()[1] + 0x56800
hb3 = uc.hook_add(UC_HOOK_BLOCK, blk3)
uc.ctl_flush_tb()


def fcost(ph=None):
    if ph is not None:
        uc.mem_write(LS3 + 0x18 + 12 * 2 * 0x1C + 8, struct.pack("<I", ph))   # pad (3,0)'s LFO 2 held
    CNT3.update(n=0, cv=0, on=True)
    u.steps(1)
    CNT3["on"] = False
    return CNT3["n"], CNT3["cv"]


grid_pick(1, 0)
none = [fcost() for _ in range(5)]
grid_pick(3, 0)
s.pad_msg(0x43, 3, 0, 60, 0)                                 # its note off: LFO 1 (per note) back to 0 once it is over
for _ in range(400):
    fcost(0x40000000)
    v30 = u.u32(P30 + 0x2C)
    if not v30 or not uc.mem_read(v30 + 0x2C, 1)[0]:
        break
for _ in range(4):
    fcost(0x40000000)
on3 = [fcost(0x40000000) for _ in range(5)]
oldg = u.poke_grey(0)
off3 = [fcost(0x40000000) for _ in range(5)]
u.poke_grey(oldg[0])
fcost(0x40000000)
CNT3["sp"] = 1 << 32
mv3 = [fcost(0xC0000000 if k % 2 else 0x40000000) for k in range(6)]
sp_on = CNT3["sp"]
oldg = u.poke_grey(0)
CNT3["sp"] = 1 << 32
pass3 = []
for k in range(6):
    for b in G_BAR:
        uc.mem_write(V + b + 0x41, b"\1")                    # the same redraw passes, no marker
    pass3.append(fcost(0xC0000000 if k % 2 else 0x40000000))
sp_off = CNT3["sp"]
u.poke_grey(oldg[0])
uc.hook_del(hb3)
med3 = lambda xs: sorted(xs)[len(xs) // 2]                   # noqa: E731
q0, q1, q0o = med3([c for _, c in none]), med3([n for n, _ in on3]), med3([n for n, _ in off3])
mvx, pmx = max(n for n, _ in mv3[1:]), max(n for n, _ in pass3[1:])
print(f"     K3 GUI instructions a frame (grid): a pad without send slots {med3([n for n, _ in none]):,} (ccvis.c {q0}); 2 "
      f"markers quiet {q1:,} ({q1 - q0o:+d} against the same frames without them); a marker moving every frame "
      f"{[n for n, _ in mv3[1:]]} (the same partial passes without markers {[n for n, _ in pass3[1:]]}); stack "
      f"{sp_off - sp_on:+d} B", flush=True)
check(f"K3 cost: a picked pad without send slots: ccvis.c {q0} a frame (<= 80); two markers, quiet: {q1 - q0o:+d} (<= 1,000); "
      f"a frame where a marker moves {mvx:,}, {mvx - pmx:+d} on the same redraw pass without markers (<= 1,500); the GUI "
      f"stack no deeper than those passes ({sp_off - sp_on:+d} B, <= 64)",
      q0 <= 80 and q1 - q0o <= 1000 and mvx - pmx <= 1500 and sp_off - sp_on <= 64, (none, on3, off3, mv3, pass3))
for h_ in hlg:
    uc.hook_del(h_)

# ======================================================================================== K2: LIVE REC on the grey needle
print(f"     {time.time() - T0:.0f} s", flush=True)
CLK = 0x24037038
P23, P02 = p0 + 14 * 0x1390, p0 + 8 * 0x1390                # (2,3), (0,2): engine pads col * 4 + row


def lr_zero():
    """liverec_eng.c's `zero` (the hand's entries' source while a take plays): the `zero` in its .rodata"""
    m = re.search(r"\n \.rodata\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/liverec_eng\.o", open("out/cave.map").read())
    lo, n = (int(m.group(1), 16), int(m.group(2), 16)) if m else (0, 0)
    nm = __import__("subprocess").run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True).stdout
    return next((int(l.split()[0], 16) for l in nm.splitlines() if l.endswith(" zero") and
                 lo <= int(l.split()[0], 16) < lo + n), 0)


ZERO = lr_zero()
WANT_LN = {"clip rate": (0x101, 0x09), "slicer depth": (0x102, 0x0B), "slicer res": (0x102, 0x11), "res": (0x10B, 0x11), "start": (0x10B, 0x8F), "filter": (0x10B, 0xC8),
           "slicer pitch": (0x102, 0x5C), "pitch": (0x109, 0x5C), "level": (0x10C, 0x04), "pan": (0x10F, 0x62)}     # the takes by owner (0x100 + row * 4 + col) and target
lanes = [(e.r8(LANE(POOL, ln) + 9), e.r16(LANE(POOL, ln) + 12) & 0xFFFF, e.r16(LANE(POOL, ln) + 14) & 0xFFFF)
         for ln in range(10)]
LN = {k: lanes.index((2,) + ot) for k, ot in WANT_LN.items() if (2,) + ot in lanes}
check(f"K2: the project's takes bound: (0,1)'s LFO Rate, (0,2)'s Res, Pitch and LFO Depth, (2,1)'s Pitch, (2,3)'s Res, Start and Filter, (3,0)'s "
      f"Level, (3,3)'s Pan ({LN})", len(LN) == 10, lanes)
u.app_msg(0x6E, 0x23, 0x6A, 1)                               # MIDI In channel 1: Pitch bend reaches (2,3)
TS2 = 0x08069A94                                             # stock's transport stop: held off while the takes play
e.stub(TS2)                                                  # (FUN_08052010's stop-all reaches it; test_liverec_snd.py)
uc.ctl_flush_tb()
uc.mem_write(CLK + 0x38, b"\1")                              # PLAY: the takes play (on the bar clock)
LABS = []


def _lab(uc_, a, sz, _):
    r0 = uc_.reg_read(UC_ARM_REG_R0)
    LABS.append((bytes(uc_.mem_read(r0 + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc_.mem_read(r0 + 0x53, 1)[0]))


def labels():
    """the labels both passes draw (stock's label draws, as the MIDI-only check above)"""
    LABS.clear()
    hk = [uc.hook_add(UC_HOOK_CODE, _lab, begin=0x080C3D2C, end=0x080C3D2C),
          uc.hook_add(UC_HOOK_CODE, _lab, begin=0x080C3FC6, end=0x080C3FC6)]
    u.draw(1, 0)
    u.draw(0, 1)
    for h_ in hk:
        uc.hook_del(h_)
    return list(LABS)


_md2 = __import__("capstone").Cs(__import__("capstone").CS_ARCH_ARM,
                                 __import__("capstone").CS_MODE_THUMB + __import__("capstone").CS_MODE_MCLASS)
KC = {"n": 0, "cv": 0, "draw": 0, "on": False, "ret": 0, "nc": {}}


def _kblk(uc_, a, sz, _):
    """GUI-task instructions, the DMA2D poll's own loop left out (test_guicost.py's count, as cost_section's); ccvis.c's
    own; whether a pass drew a big knob (stock's FUN_080a9900)"""
    if not KC["on"] or s.b.stage != "gui":
        return
    KC["draw"] |= a == 0x080A9900
    if a == 0x0807ABC2 and not KC["ret"]:
        KC["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
    if KC["ret"]:
        if a != KC["ret"]:
            return
        KC["ret"] = 0
    n = KC["nc"].get((a, sz))
    if n is None:
        n = KC["nc"][(a, sz)] = sum(1 for _ in _md2.disasm_lite(bytes(uc_.mem_read(a, sz)), a)) or 1
    KC["n"] += n
    if u.cv[0] <= a <= u.cv[1]:
        KC["cv"] += n


GB = e.sym["grey_build"] & ~1
NB = [0]
hgb = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: NB.__setitem__(0, NB[0] + 1), begin=GB, end=GB)


def k2_follow(ref, q, cls, lane, frames, note=None, pid=0x11, scr=0x18):
    """frames on pad ref's Main page (scr) while its Res (pid) take plays: Res's grey value from every GUI sum, each matched to the
    engine's object of Res (newest voice / pad copy; class B: its layers) by its bytes and equal, bit for bit, to the
    engine's own sum of the block before (else stock's sum of it then); the object holds the lane (+ 0 of the lane: the
    take's entry) and, while the take plays, `zero` for the knob's entry; ccvis.c marking the knob (+ 0x9d) only on the
    frames where the grey needle's pixels moved"""
    u.screen(ref, scr, 3)
    st = u.state()
    ir = next((i for i in range(8) if st["k"][i]["id"] == pid and st["grey"] >> i & 1), None)
    ok = ir is not None
    ir = ir if ok else 3
    kr = big(st["view"], ir, st["big0"])
    marks = []
    hm = uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc_, acc, a, sz, v, _: u.cv[0] <= uc_.reg_read(fwrig.arm_const.UC_ARM_REG_PC)
                     <= u.cv[1] and v & 0xFF and marks.append(1), begin=kr + 0x9D, end=kr + 0x9D)
    objs = engine_objs(q, cls, [0x11, 0x5C, 0x04, 0xC8, 0x3C, 0x3E, 0x40, 0x09, 0x0B] if cls else [0x11, 0xC8])
    L = LANE(POOL, lane)
    out = dict(ok=ok, ir=ir, seen=[], white=set(), bad=[], n_eq=0, lane=0, zero=0, moved=0, mism=[], cost=[])
    hk = uc.hook_add(UC_HOOK_BLOCK, _kblk)
    uc.ctl_flush_tb()
    prev = (st["k"][ir]["show"], st["k"][ir]["p"])
    NB[0] = 0
    for f in range(frames):
        if note and f % 30 == 0:
            s.pad_msg(0x42, *note, 72, 100)
        u.GUIS.clear()
        marks.clear()
        KC.update(n=0, cv=0, draw=0, on=True)
        u.steps(1)
        KC["on"] = False
        st = u.state()
        k = st["k"][ir]
        for raw, s0, eng_before in u.GUIS:
            hit = [a for a in objs if bytes(uc.mem_read(a, 0x24)) == raw[:0x24] and
                   bytes(uc.mem_read(a + 0x28, 8)) == raw[0x28:0x30]]
            if not hit:
                out["bad"].append((f, "unmatched", raw[:0x24].hex()))
                continue
            a = next((h for h in hit if h in eng_before), hit[0])
            want = eng_before[a] if a in eng_before else stock_sum(a)
            if objs[a] != pid:                               # (another grey knob of the pad: its sum the engine's)
                if want != s0:
                    out["bad"].append((f, hex(objs[a]), hex(want), hex(s0)))
                continue
            out["n_eq"] += want == s0
            srcs = [struct.unpack("<I", raw[8 * j:8 * j + 4])[0] for j in raw[0x20:0x24][:struct.unpack("<I", raw[0x24:0x28])[0]]]
            out["lane"] += L in srcs
            out["zero"] += ZERO in srcs
            if want != s0 or units(pid, s0, 0) != k["g"]:
                out["bad"].append((f, hex(want), hex(s0), units(pid, s0, 0), k["g"]))
        out["seen"].append(k["g"])
        out["white"].add(k["w"])
        now = (k["show"], k["p"])
        ch = now != prev
        prev = now
        out["moved"] += ch
        out["cost"].append((KC["n"], KC["cv"], ch, KC["draw"]))
        if bool(marks) != ch:
            out["mism"].append((f, ch, len(marks)))
    uc.hook_del(hm)
    uc.hook_del(hk)
    out["rebuilds"] = NB[0]
    out["st"] = st
    return out


TV = {int(np.float32(h) * np.float32(1000.0) + np.float32(0.5)) for h in TAKE_RES}
s.pad_msg(0x42, 2, 3, 60, 100)
u.steps(4)
A = k2_follow(0x23, 14, 0, LN["res"], 70)
check(f"K2 a Sample pad (2,3), a LIVE REC take on Res: a grey needle at the engine's sum, bit for bit ({A['n_eq']} sums; "
      f"the take's lane in {A['lane']}, liverec's zero for the knob in {A['zero']}), the take's values in turn "
      f"({sorted(set(A['seen']))}); the white value the setting ({sorted(A['white'])})",
      A["ok"] and not A["bad"] and A["n_eq"] >= 70 and A["lane"] == A["n_eq"] and A["zero"] == A["n_eq"] and ZERO and
      set(A["seen"]) <= TV and len(set(A["seen"])) >= 3 and A["white"] == {500} and A["st"]["wdrv"] >> A["ir"] & 1,
      (A["ok"], A["bad"][:4], A["n_eq"], A["lane"], A["zero"], sorted(set(A["seen"])), A["white"]))
cq = sorted(n for n, _, ch, d in A["cost"][1:] if not d) or [0]
cm = [n for n, _, ch, d in A["cost"][1:] if ch]
cvq = sorted(c for _, c, ch, d in A["cost"][1:] if not d) or [0]
cvm = max(c for _, c, ch, d in A["cost"][1:])
print(f"     K2 GUI instructions a frame, (2,3)'s Main page, 2 takes playing (Res, Filter): no knob drawn: median "
      f"{cq[len(cq) // 2]:,} (ccvis.c {cvq[len(cvq) // 2]}, max {cvq[-1]}); frames where a grey needle moved {cm}; ccvis.c "
      f"at most {cvm} (a pass, whatever made it: the knobs' draws)", flush=True)
check(f"K2: no rebuild while the take plays (grey_build ran {A['rebuilds']} times in 70 frames: the lane's value is not "
      f"in a big-knob page's signature); the knob marked for a redraw exactly on the {A['moved']} frames where the grey "
      f"needle moved; ccvis.c a frame (two grey knobs, one also Pitch bend's): {cvq[-1]} with no knob drawn (<= 1,800), "
      f"{cvm} with a pass (<= 6,000)",
      A["ok"] and A["rebuilds"] == 0 and not A["mism"] and A["moved"] >= 2 and cvq[-1] <= 1800 and cvm <= 6000,
      (A["rebuilds"], A["mism"][:6], cvq[-3:], cvm))
img, img0, n22, nover, pbad = pixel_check(u, [i for i in range(8) if A["st"]["grey"] >> i & 1] if A["ok"] else [], "K2")
pct = [x for x in labels() if "%" in x[0]]
check(f"K2: Res's number stays the setting's '50.0%' in white (3), no cyan number; the picture 2.6's with stock's needle "
      f"at each grey value (Res, Filter) drawn in grey under the white one ({n22} grey pixels)",
      A["ok"] and ("50.0%", 3) in pct and not any(c == 5 for _, c in pct) and not pbad and n22 > 0, (pct[:10], pbad[:4], n22))

# Pitch bend (a MIDI source: the hand) moves the white needle and the number; the grey one adds it to the take
u.midi(bytes([0xE0, 0x7F, 0x7F]))
u.steps(3)
pbv = np.float32(f32(u.u32(P23 + 0x140)))
wpb = int(np.float32(500) + np.float32(1000) * np.float32(np.float32(300) * np.float32(0.001) * pbv) + np.float32(0.5))
B_ = k2_follow(0x23, 14, 0, LN["res"], 30)
pct = [x for x in labels() if "%" in x[0]]
check(f"K2: Pitch bend at its top ({float(pbv):.4f}) moves Res's white needle and number (50 % + 30 %: cyan "
      f"'{wpb / 10:.1f}%'); the grey needle the engine's sum of the take and Pitch bend, bit for bit ({B_['n_eq']} sums: "
      f"{sorted(set(B_['seen']))})",
      B_["ok"] and (f"{wpb / 10:.1f}%", 5) in pct and B_["white"] == {wpb} and not B_["bad"] and B_["n_eq"] >= 30 and
      B_["lane"] == B_["n_eq"] and set(B_["seen"]) - {wpb}, (pct[:10], B_["white"], B_["bad"][:4], sorted(set(B_["seen"]))))
u.midi(bytes([0xE0, 0x00, 0x40]))
u.steps(3)

# a take alone on a knob (Filter): grey, and no hand (its white needle not followed: the knob's own draw untouched)
TF = {int(np.float32(h) * np.float32(1000.0) + (np.float32(-0.5) if h < 0 else np.float32(0.5))) for h in TAKE_FIL}
F_ = k2_follow(0x23, 14, 0, LN["filter"], 40, pid=0xC8)
pct = [x for x in labels() if "%" in x[0]]
check(f"K2: a take alone on Filter: a grey needle at the engine's sum, bit for bit ({F_['n_eq']} sums, the take's "
      f"values {sorted(set(F_['seen']))}); no hand on it (not followed for its white needle: wdrv "
      f"{F_['st']['wdrv'] >> F_['ir'] & 1}), white the setting ({sorted(F_['white'])}), no cyan number",
      F_["ok"] and not F_["bad"] and F_["n_eq"] >= 40 and F_["lane"] == F_["n_eq"] and set(F_["seen"]) <= TF and
      len(set(F_["seen"])) >= 2 and not F_["st"]["wdrv"] >> F_["ir"] & 1 and F_["white"] == {0} and
      not any(c == 5 for _, c in pct), (F_["ok"], F_["bad"][:4], sorted(set(F_["seen"])), F_["st"]["wdrv"], pct[:8]))

# a Slicer (class B, as the owner's preset): the layer that plays
C_ = k2_follow(0x02, 8, 1, LN["slicer res"], 70, note=(0, 2))
check(f"K2 a Slicer pad (0,2), a take on Res (+ LFO 2 600, CC 76): a grey needle at the playing layer's sum, bit for bit "
      f"({C_['n_eq']} sums; the take's lane in {C_['lane']}, zero for the knob in {C_['zero']}); white the setting "
      f"({sorted(C_['white'])}); no rebuild ({C_['rebuilds']}), marked only when the grey needle moved ({C_['moved']})",
      C_["ok"] and not C_["bad"] and C_["n_eq"] >= 70 and C_["lane"] == C_["n_eq"] and C_["zero"] == C_["n_eq"] and
      C_["white"] == {500} and C_["rebuilds"] == 0 and not C_["mism"] and C_["moved"] >= 2,
      (C_["ok"], C_["bad"][:4], C_["n_eq"], C_["lane"], C_["zero"], C_["white"], C_["rebuilds"], C_["mism"][:4]))

for nm_, ref_, q_, ln_, pid_, white_, rc_ in (("a Clip pad (0,1), a take on its LFO Rate", 0x01, 4, "clip rate", 0x09, 600, (0, 1)),
                                              ("a Slicer pad (0,2), a take on its LFO Depth", 0x02, 8, "slicer depth", 0x0B, 700,
                                               (0, 2))):
    r_ = k2_follow(ref_, q_, 1, LN[ln_], 70, note=rc_, pid=pid_, scr=0x1A) if ln_ in LN else {}
    check(f"K2 {nm_} (the LFO page): the needle grey at the playing layer's sum, bit for bit ({r_.get('n_eq')} sums; the take's "
          f"lane in {r_.get('lane')}, zero for the knob in {r_.get('zero')}, {len(set(r_.get('seen', [])) & TV)} of its values); "
          f"white the setting ({sorted(r_.get('white', []))}); no rebuild ({r_.get('rebuilds')}), marked only when it moved "
          f"({r_.get('moved')})", bool(r_) and r_["ok"] and not r_["bad"] and r_["n_eq"] >= 70 and r_["lane"] == r_["n_eq"] and
          r_["zero"] == r_["n_eq"] and r_["white"] == {white_} and set(r_["seen"]) <= TV and len(set(r_["seen"])) >= 2 and
          r_["rebuilds"] == 0 and not r_["mism"], {k_: v_ for k_, v_ in r_.items() if k_ not in ("st", "cost", "seen")})

# the Pos page: the Start row keeps 2.6's display of its take (the lane's value, a cyan number), followed every frame
u.screen(0x23, 0x19, 3)
st = u.state()
vw = st["view"]
rk = next((vw + 0xE70 + i * 0x328 for i in range(16) if u.u32(vw + 0xE70 + i * 0x328 + 0x14) == 0x8F), None)
fr = struct.unpack("<i", bytes(uc.mem_read(rk + 0x150, 4)))[0] if rk else 0
rows, NB[0] = [], 0
for f in range(50):
    u.steps(1)
    rows.append((np.float32(f32(u.u32(LANE(POOL, LN["start"]) + 4))), e.r8(LANE(POOL, LN["start"]) + 19), [x for x in labels() if x[1] == 5][:1]))
want_rows = []
for v, ui, _ in rows:
    sm = np.float32(np.float32(1000) * np.float32(0.001)) * v
    pp = int(np.float32(fr) * min(max(sm, np.float32(-1)), np.float32(1)))
    want_rows.append([(str(min(max(pp, 0), fr - 1)), 5)] if ui & 1 and pp != 0 else [])
okr = [a[2] == b for a, b in zip(rows, want_rows)]
check(f"K2: the Pos page's Start row (no needle) keeps 2.6's display of its take: the setting + the lane's value x {fr} "
      f"frames as a cyan number, every frame ({sum(okr)} of {len(okr)}, {len({float(r[0]) for r in rows})} values), "
      f"followed through the signature ({NB[0]} rebuilds)",
      rk and all(okr) and len({float(r[0]) for r in rows}) >= 2 and NB[0] >= 1,
      [(float(a[0]), a[1], a[2], b) for a, b in zip(rows, want_rows) if a[2] != b][:4])

# a take of Pitch's knob itself (0x21): it plays by writing the engine's int, its entry in the sum at Amount 0
for label, ref, q, cls, ln, note in (("a Sample pad (2,1)", 0x21, 6, 0, "pitch", (2, 1)),
                                     ("a Slicer pad (0,2), + LFO 2", 0x02, 8, 1, "slicer pitch", (0, 2))):
    s.pad_msg(0x42, *note, 72, 100)
    u.screen(ref, 0x18, 3)
    ip = next((i for i in range(8) if u.state()["k"][i]["id"] == 0x5C and u.state()["grey"] >> i & 1), None)
    IPA = p0 + q * 0x1390 + ((0xA80 - 0xDC0) if cls else 0x120)
    seen, bad = [], []
    for f in range(60):
        if f % 30 == 29:
            s.pad_msg(0x42, *note, 72, 100)
        u.GUIS.clear()
        u.steps(1)
        st = u.state()
        objs = engine_objs(q, cls, [0x5C])
        gs_ = [s0 for raw, s0, _ in u.GUIS for a in objs if bytes(uc.mem_read(a, 0x24)) == raw[:0x24] and
               bytes(uc.mem_read(a + 0x28, 8)) == raw[0x28:0x30]]
        k = st["k"][ip or 0]
        want = units(0x5C, gs_[-1], i32(IPA)) if gs_ else None
        seen.append(i32(IPA))
        if want != k["g"] or k["w"] != 2000:
            bad.append((f, want, k["g"], k["w"], i32(IPA)))
    img, img0, n22, nover, pbad = pixel_check(u, [i for i in range(8) if st["grey"] >> i & 1], "pitch")
    labs = labels()
    check(f"K2 a LIVE REC take of the Pitch knob itself, {label}: the grey needle at the int the engine's pad plays + its "
          f"sum, every frame ({len(set(seen))} of the take's values), the white one and the number the setting (+2.00, "
          f"white); the picture as above ({n22} grey pixels)",
          ip is not None and ln in LN and not bad and set(seen) <= set(TAKE_PIT) and len(set(seen)) >= 4 and not pbad and
          n22 > 0 and ("+2.00", 3) in labs and not any(c == 5 for _, c in labs),
          (ip, bad[:3], sorted(set(seen)), pbad[:3], n22, labs[:6]))

# the Mixer: a take on Pan is the grey marker's, the white one the setting and the MIDI sources; on Level a hand, as in 2.6
u.app_msg(0x6E, 0x33, 0x6A, 1)                               # MIDI In channel 1: Pitch bend reaches (3,3)
s.pad_msg(0x42, 3, 3, 72, 100)
u.screen(0x00, 0x2E, 3)


def level_text(v):
    """the Mixer's text of a Level of v mdB: FUN_080b5b0c's formats, the cell's four characters (FUN_080a4e4c)"""
    return f"{'-' if v < 0 else '+'}{abs(v) // 1000}.{abs(v) % 1000 // 100}"[:4]


def drawn(k, n):
    """(offset, text, colour) of the labels widget k (n bytes) draws now, both passes, by its own draw; a corner knob's line
    (wavelabel.c draws copies of it on the stack, its black edge left out here) as its + 0xf4"""
    out = []

    def lab(uc_, a, sz, _):
        r0 = uc_.reg_read(UC_ARM_REG_R0)
        x = bytes(uc_.mem_read(r0 + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc_.mem_read(r0 + 0x53, 1)[0]
        if x[0] and (k <= r0 < k + n or (r0 < 0x40000000 and x[1] != 14)):
            out.append((r0 - k if k <= r0 < k + n else 0xF4,) + x)
    hk = [uc.hook_add(UC_HOOK_CODE, lab, begin=a, end=a) for a in (0x080C3D2C, 0x080C3FC6)]
    for full, part in ((1, 0), (0, 1)):
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(DC, struct.pack("<BBHII", full, part, 0, SURF, 0))
        assert s.call(u.u32(u.u32(k) + 4) & ~1, k, DC)[0], s.b.crashes
    for h_ in hk:
        uc.hook_del(h_)
    return out


lev = []
for f in range(40):
    if f % 20 == 0:
        s.pad_msg(0x42, 3, 0, 72, 100)
    u.steps(1)
    v_ = u.u32(p0 + 3 * 0x1390 + 0x2C)                       # the engine's Level object: (3,0)'s newest voice's, else its own
    o_ = v_ + 0x150 if v_ else p0 + 3 * 0x1390 + 0x154
    lv_ = units(0x04, u.ENG[o_] if o_ in u.ENG else stock_sum(o_), 0)
    lev.append((level_text(lv_), sorted({x[1:] for x in drawn(mx_cell(u.state()["view"], 3), 0x1A0)
                                             if x[0] in (0xC8, 0x120)}), lv_, o_ in u.ENG))
check(f"K2 the Mixer's Level of a pad whose Level a take plays ((3,0), the setting 0 dB): the cyan number is the value the "
      f"engine plays, every frame ({len({l_[0] for l_ in lev})} values: {sorted({l_[0] for l_ in lev})[:5]}, "
      f"{sum(l_[3] for l_ in lev)} from the engine's own sums), not the setting + the take",
      all(l_[1] == [(l_[0], 5)] for l_ in lev) and len({l_[0] for l_ in lev}) >= 2 and all(l_[2] < -50000 for l_ in lev) and
      sum(l_[3] for l_ in lev) >= 20, [l_ for l_ in lev if l_[1] != [(l_[0], 5)]][:3])
MR = e.sym["mixer_rebuild"] & ~1
NR = [0]
hmr = uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: NR.__setitem__(0, NR[0] + 1), begin=MR, end=MR)
MW = i32(mx_cell(u.state()["view"], 15) + 0xC)
SRC30 = APP + 0x1840 + 3 * 0xF0                              # pad (3,0)'s slots: its Level take off (no hand: no rebuild)
sp30 = next(u.u32(SRC30 + 0x10) + 12 * i for i in range(e.r16(SRC30 + 0x14))
            if e.r16(u.u32(SRC30 + 0x10) + 12 * i + 6) == 0x04)
uc.mem_write(sp30 + 4, bytes(2))
u.steps(40)                                                  # (its lane freed, the slots read again)
NR[0] = 0
M1 = mixer_follow(70, notes=((3, 3), (1, 1), (0, 2)), lane=LANE(POOL, LN["pan"]))
rb = NR[0]
TP = {pan_x(MW, int(np.float32(h) * np.float32(1000.0) + (np.float32(-0.5) if h < 0 else np.float32(0.5)))) for h in TAKE_PAN}
r15 = M1["stats"].get(15, [0, 0, 0])
check(f"K2 the Mixer, a LIVE REC take on (3,3)'s Pan (setting +20 %): the grey marker at the engine's sum, bit for bit "
      f"({r15[1]} sums, {r15[2]} the engine's own of the block before; the take's lane in {M1['lane']}, zero for the knob "
      f"in {M1['zero']}), the take's values in turn (x {sorted(M1['grey'][15])}); the white marker the setting's (x "
      f"{sorted(M1['white'][15])}), never the take's; no rebuild while it plays ({rb})",
      not M1["bad"] and M1["st"]["mgrey"] == (1 << 8 | 1 << 5 | 1 << 15) and r15[0] >= 70 and r15[1] == r15[0] and
      r15[2] > 0 and M1["lane"] == r15[0] and M1["zero"] == r15[0] and M1["grey"][15] <= TP and len(M1["grey"][15]) >= 3 and
      M1["white"][15] == {pan_x(MW, 200)} and rb == 0,
      (M1["bad"][:3], hex(M1["st"]["mgrey"]), r15, M1["lane"], M1["zero"], sorted(M1["grey"][15]), sorted(TP), M1["white"][15], rb))
for _ in range(40):                                          # (a frame where the take is off the setting)
    if u.state()["m"][15]["show"]:
        break
    u.steps(1)
mixer_pixels("K2 the Mixer, the take playing", u.state())
u.midi(bytes([0xE0, 0x7F, 0x7F]))
u.steps(3)
pbv = np.float32(f32(u.u32(p0 + 15 * 0x1390 + 0x140)))
wpb = int(np.float32(200) + np.float32(2000) * np.float32(np.float32(300) * np.float32(0.001) * pbv) + np.float32(0.5))
M2 = mixer_follow(20, notes=((3, 3), (1, 1), (0, 2)), lane=LANE(POOL, LN["pan"]))
check(f"K2 the Mixer, Pitch bend at its top on the same Pan ({float(pbv):.4f}): the white marker at the setting + 30 % x 2 "
      f"(x {sorted(M2['white'][15])}), the grey one at the engine's sum of the take and Pitch bend (x "
      f"{sorted(M2['grey'][15])})", not M2["bad"] and pbv > 0.9 and M2["white"][15] == {pan_x(MW, wpb)} and
      M2["lane"] == M2["stats"][15][0] >= 20 and M2["grey"][15] - M2["white"][15],
      (M2["bad"][:3], float(pbv), M2["white"][15], pan_x(MW, wpb), M2["grey"][15]))
mixer_pixels("K2 the Mixer, the take and Pitch bend", u.state())
u.midi(bytes([0xE0, 0x00, 0x40]))
uc.hook_del(hmr)

# the transport stopped (stock's stop): the take silent, the knob alone: the grey needle meets the white one, 2.6's picture
del e.stubs[TS2]
uc.ctl_flush_tb()
assert s.call(TS2, CLK, on="audio")[0]
u.screen(0x23, 0x18, 6)
st = u.state()
img = u.draw()
old = u.poke_grey(0)
img0 = u.draw()
u.poke_grey(old[0])
k = st["k"][A["ir"]]
check(f"K2: the transport stopped (the take silent): Res's grey needle meets the white one (grey {k['g']}, white "
      f"{k['w']}), the picture 2.6's", A["ok"] and k["show"] == 0 and k["g"] == k["w"] == 500 and (img == img0).all(),
      (k, int((img != img0).sum())))
uc.hook_del(hgb)

# ======================================================================================== bank 2 erased
print(f"     {time.time() - T0:.0f} s", flush=True)
v2 = Unit(False, transport=False)
cv = [0]
v2.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, _: cv.__setitem__(0, cv[0] + 1), begin=v2.cv[0], end=v2.cv[1])
v2.s.pad_msg(0x42, 0, 0, 72, 100)
v2.screen(0x00, 0x18, 6)
vw = v2.view()
img = v2.draw(1, 0)
img2 = v2.draw(0, 1)
check(f"bank 2 erased: the Main page of a pad with grey slots keeps stock's knobs, no grey pixel, no ccvis.c "
      f"instruction ({cv[0]})", cv[0] == 0 and not (img == 22).any() and not (img2 == 22).any() and
      all(v2.u32(vw + 0xA628 + i * 0x3D0) == VT_BIG for i in range(8)), cv[0])
v2.screen(0x00, 0x30, 4)                                     # the FX grid, pad (3,0) picked: stock's bars
V2 = v2.gui + GRIDV
v2.uc.mem_write(SCRATCH + 0x7A0, struct.pack("<HHIHHiii", 3, 0, 0, 0x30, 0, 0, 0, 0))
assert v2.s.call(v2.u32(v2.u32(V2) + 0x30) & ~1, V2, SCRATCH + 0x7A0)[0]
v2.s.pad_msg(0x42, 3, 0, 60, 100)
v2.steps(4)
img, img2 = v2.draw(1, 0), v2.draw(0, 1)
check(f"bank 2 erased: the FX grid with pad (3,0) picked (its sends modulated): stock's bars, no grey pixel, no ccvis.c "
      f"instruction ({cv[0]})", cv[0] == 0 and v2.e.r8(V2 + 0x28E0) == 1 and not (img == 22).any() and
      not (img2 == 22).any() and all(v2.u32(V2 + b) == VT_BAR for b in G_BAR), (cv[0], [hex(v2.u32(V2 + b)) for b in G_BAR]))
del v2

# ======================================================================================== K4: a LIVE REC take as a number
print(f"     {time.time() - T0:.0f} s", flush=True)
lre_ = lambda d, sl=1: f'<modsource dest="{d}" src="lv" slot="{sl}" amount="1000"/>'   # noqa: E731   LIVE REC, no take
K4S = [("gaindb", -6000), ("panpos", 200)]
K4P = K4S + [("samstart", 1000), ("samlen", 60000), ("loopstart", 5000), ("loopend", 50000), ("samtrigtype", 1), ("polymode", 5)]
K4M = [lre_("gaindb"), ms("gaindb", "pitchbend", 100, 2), lre_("panpos"), ms("panpos", "pitchbend", 100, 2)]
K4Q = [lre_("samstart"), lre_("samlen"), lre_("loopstart"), lre_("loopend"), ms("samstart", "pitchbend", 50, 2),
       ms("loopstart", "pitchbend", -40, 2)]
PADS.clear()
PADS.update({(0, 0): (0, K4P, K4M + K4Q, "s.wav"), (0, 1): (1, K4S + LFO2, K4M + [ms("gaindb", "lfo2", 200, 0)], "s.wav"),
             (0, 2): (2, K4S, K4M, "s.wav"), (0, 3): (3, K4P, K4M + K4Q, "s.wav")})
FX.clear()
u = Unit()
s, e, uc = u.s, u.e, u.uc
e.stub(TS2)
uc.ctl_flush_tb()
p0 = u.pads()[1]
POS4 = [0x8F, 0x90, 0x91, 0x92]
K4O = {0x04: 0x150, 0x62: 0x184, 0x8F: 0x1B8, 0x90: 0x1EC, 0x91: 0x220, 0x92: 0x254}
K4I = {0x8F: 0xF8, 0x90: 0x104, 0x91: 0xFC, 0x92: 0x100}
K4T = {0x04: [-20000, -3000, 5000, -50000, -9000, 2000], 0x62: [-900, -300, 700, 1000, -1000, 400],
       0x8F: [2000, 7001, 12003, 500, 9007, 3011], 0x90: [50000, 41001, 30003, 70001, 25007, 61003],
       0x91: [6000, 9001, 15003, 21001, 7007, 11003], 0x92: [52000, 47001, 39003, 33001, 45007, 56003]}
K4H = {0x04: -30000, 0x62: -500, 0x8F: 4001, 0x90: 33333, 0x91: 6006, 0x92: 44444}
K40 = {0x04: -6000, 0x62: 200, 0x8F: 1000, 0x90: 60000, 0x91: 5000, 0x92: 50000}
KIND = ["Sample", "Clip", "Slicer", "Granular"]
LFO2S = u.blocks()[1] + 0x56800                              # lfo.c's state: LFO 2 / 3's sources
K4SCR = {}                                                   # the text last drawn on the screen, by label (a corner: its name)


def _k4lab(uc_, a, sz, _):
    if s.b.stage == "gui":
        r0 = uc_.reg_read(UC_ARM_REG_R0)
        x = bytes(uc_.mem_read(r0 + 0x31, 0x20)).split(b"\0")[0].decode("latin-1"), uc_.mem_read(r0 + 0x53, 1)[0]
        K4SCR[r0] = x
        if ": " in x[0] and x[1] != 14:
            K4SCR[x[0].split(":")[0]] = x


for a_ in (0x080C3D2C, 0x080C3FC6):
    uc.hook_add(UC_HOOK_CODE, _k4lab, begin=a_, end=a_)
uc.hook_add(UC_HOOK_BLOCK, _kblk)
uc.ctl_flush_tb()
k4st = lambda c: APP + 0x1840 + c * 0x30                     # noqa: E731   pad (0,c)'s store
k4set = lambda c, pid: (s.setting(k4st(c), pid) + (1 << 31)) % (1 << 32) - (1 << 31)   # noqa: E731


def k4_plays(c, pid):
    """(the value the engine plays for pad (0,c)'s pid now, 1 if by its own sum of this block): its newest voice's object
    (a Clip / Slicer: the first layer's; no voice: the pad's own), LFO 2's entry left out, and the pad's int"""
    P = p0 + c * 4 * 0x1390
    v = u.u32(P + 0x2C)
    a = P - 0xDC0 + {0x04: 0x2B8, 0x62: 0x26C}[pid] if c in (1, 2) else v + K4O[pid] if v else P + K4O[pid] + 4
    lfo = [j for j in range(4) if LFO2S <= u.u32(a + 8 * j) < LFO2S + 0x600]
    s0 = None if lfo else u.ENG.get(a)
    own_ = s0 is not None
    if not own_:
        uc.mem_write(SCRATCH + 0xA40, bytes(uc.mem_read(a, 0x34)))
        for j in lfo:
            uc.mem_write(SCRATCH + 0xA44 + 8 * j, bytes(4))
        s0 = stock_sum(SCRATCH + 0xA40)
    if pid in (0x04, 0x62):
        return units(pid, s0, 0), own_
    return min(max(i32(P + K4I[pid]) + int(np.float32(FR) * np.float32(f32(s0))), 0), FR - (pid != 0x90)), own_


def k4_text(k, v):
    """stock's texts of value v on row knob k (its own setter, on a copy)"""
    uc.mem_write(RAM + 0x30000, bytes(uc.mem_read(k, 0x328)))
    assert s.call(0x080B0790, RAM + 0x30000, v & 0xFFFFFFFF)[0]
    return {bytes(uc.mem_read(RAM + 0x30000 + o + 0x31, 32)).split(b"\0")[0].decode("latin-1") for o in (0x9C, 0xF4)}


K4N = [60, 60, 60, 60]                                       # the notes of the four pads (0: a touch, what the knob says)
K4C = (("Mixer", 0x2E, 0, [0x04]), ("Conf", 0x1C, 0, [0x62]), ("Conf", 0x1C, 1, [0x62]), ("Conf", 0x1C, 2, [0x62]),
       ("Conf", 0x1C, 3, [0x62]), ("Pos", 0x19, 0, POS4), ("Pos", 0x19, 3, POS4), ("Waveform", 0x06, 0, POS4), ("Waveform", 0x06, 3, POS4))


def k4_look(frames, act=None, keys=None, cases=K4C):
    """{(screen, kind, pid): [frames, drawn right, on the screen, of them right, values, cyan, the engine's own sums]}, the
    misses, the cost of the frames (ccvis.c's instructions, whether a text was drawn)"""
    res, bad, cost = {}, [], []
    for name, scr, c, pids in cases:
        if keys and (name, c) not in keys:
            continue
        K4SCR.clear()
        if scr in (0x19, 0x1C):                # each list page from stock's own rows, as a unit just started goes there:
            u.screen(c, 0x18, 0)               # the pages share their row widgets, one hooked on another page stays hooked
            for k in (u.view() + 0xE70 + i * 0x328 for i in range(48)):
                if 0x08100000 <= u.u32(k) < 0x081C0000:
                    u.e.w32(k, 0x080F0C88)
        u.screen(c, scr, 3)
        vw = u.view()
        turn = 0x32, 0, TAG_MSG, 1, 0, 0, 0
        if scr == 0x19 and pids == [0x4E]:     # K5: the Slice row, below the page's first ones: the encoder down to it
            for _ in range(8):
                uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHHHhH", *turn, 400, 0) + bytes(12))
                assert s.call(0x080B91CC, vw, SCRATCH + 0xA00)[0], s.b.crashes
                u.steps(1)
        if scr == 0x1C:                        # the Pan row picked, so seen (a Granular pad's too is below the page's first ones, 2.12);
            to = next(i for i in range(48) if u.u32(vw + 0xE70 + i * 0x328 + 0x14) == 0x62)
            for _ in range(8):                 # as many frames wherever the row is: the takes at the same place in their loop
                at = u.u32(vw + 0xD50 + 0x986C)
                if at != to:
                    uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHHHhH", *turn, 400 if at < to else -400, 0) + bytes(12))
                    assert s.call(0x080B91CC, vw, SCRATCH + 0xA00)[0], s.b.crashes
                u.steps(1)
            assert u.u32(vw + 0xD50 + 0x986C) == to
        if scr == 0x2E:
            ks = {(c2, 0x04): mx_cell(vw, 4 * c2) for c2 in range(4)}
        else:
            at = [vw + 0x670 + i * 0x2E0 for i in range(4)] if scr == 6 else \
                [vw + 0xE70 + i * 0x328 for i in range(min(u.u32(vw + 0xD50 + 0x9868), 48))]
            ks = {(c, u.u32(k + 0x14)): k for k in at if u.u32(k + 0x14) in pids}
        for f in range(frames):
            if f % 12 == 0:
                for c2 in range(4):
                    s.pad_msg(0x42, 0, c2, K4N[c2], 100)
            if act:
                act(f, ks)
            KC.update(n=0, cv=0, on=True, draw=0)
            u.steps(1)
            KC["on"] = False
            cost.append((KC["cv"], name))
            for (c2, pid), k in ks.items():
                v, own_ = k4_plays(c2, pid)
                col = v != k4set(c2, pid)
                want = {level_text(v)} if scr == 0x2E else k4_text(k, v)
                if scr == 6 and pid == 0x4E and not col and KIND[c2].endswith("MIDI only"):
                    want = k4_text(k, u.u32(vw + 0x47E4))   # (a controller at rest, no take: stock's, the slice picked there)
                got = [x[1:] for x in drawn(k, 0x1A0 if scr == 0x2E else 0x328 if scr != 6 else 0x2E0) if x[0] in
                       ((0xC8, 0x120) if scr == 0x2E else (0x9C, 0xF4))]
                on = [K4SCR.get(k + o) for o in ((0xC8, 0x120) if scr == 0x2E else (0x9C, 0xF4))] if scr != 6 else \
                    [K4SCR.get(next(iter(sorted(want, key=len)[1:])).split(":")[0])]
                on = [x for x in on if x and x[0]]
                r = res.setdefault((name, KIND[c2], pid), [0, 0, 0, 0, set(), 0, 0])
                good = lambda xs: bool(xs) and all(x[0] in want and (x[1] == 5) == col for x in xs)   # noqa: E731
                r[0] += 1
                r[1] += good(got)
                r[2] += bool(on)
                r[3] += good(on)
                r[4].add(v)
                r[5] += col
                r[6] += own_
                if not good(got) or (on and not good(on)):
                    bad.append((name, KIND[c2], hex(pid), f, sorted(want), col, got[:2], on[:2]))
    return res, bad, cost


def k4_sum(res):
    """"screen parameter: frames right / frames", the kinds together"""
    out = {}
    for (name, _, pid), r in res.items():
        a = out.setdefault((name, {0x04: "Level", 0x62: "Pan", 0x8F: "Start", 0x90: "Length", 0x91: "Loop Start", 0x92: "Loop End",
                                    0x4E: "Slice"}[pid]), [0, 0, 0, 0])
        for i in range(4):
            a[i] += r[i]
    return "; ".join(f"{n_} {p_} {a[1]}/{a[0]}" for (n_, p_), a in out.items())


k4_good = lambda res, bad, n: not bad and len(res) == 24 and all(r[0] == r[1] and r[2] == r[3] and len(r[4]) >= n for r in res.values()) and \
    all(any(r[2] for k_, r in res.items() if k_[0] == nm) for nm in ("Mixer", "Conf", "Pos", "Waveform"))   # noqa: E731


def k4_rec():
    assert s.call(0x080524CC, CLK, 1, on="audio")[0] and s.call(0x080524CC, CLK, 0, on="audio")[0]


for c in range(4):
    u.app_msg(0x6E, c, 0x6A, 1)                              # MIDI In channel 1: Pitch bend
for c in (0, 3):
    u.app_msg(0x6E, c, 0x8E, 1)                              # Loop Mode Forward: the Waveform screen's Loop knobs
uc.mem_write(CLK + 0x38, b"\1")                              # PLAY
u.steps(2)
if e.r8(CLK + 0x143):                                        # (the boot's transport records: off first)
    k4_rec()
    u.steps(2)
R0 = k4_look(3)
check(f"K4 no take yet: every number the engine's value, the setting, white ({k4_sum(R0[0])})",
      k4_good(*R0[:2], 1) and not any(r[5] for r in R0[0].values()), R0[1][:4])
k4_rec()
u.steps(3)
for i in range(6):
    for c in range(4):
        for t_ in K4O if c in (0, 3) else (0x04, 0x62):
            u.app_msg(0x6E, c, t_, K4T[t_][i])
    u.steps(6)
for c in range(4):
    for t_ in K4O if c in (0, 3) else (0x04, 0x62):
        u.app_msg(0x6E, c, t_, K40[t_])
u.steps(3)
k4_rec()
u.steps(2)
K4L = {}
for ln in range(16):
    L_ = u.u32(s.call(e.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF) + 32 + 128 * ln
    if e.r8(L_ + 9) == 2:
        K4L[((e.r16(L_ + 12) & 0xF), e.r16(L_ + 14))] = L_
check(f"K4 REC, the knobs of sixteen parameters turned through the app, REC: sixteen free takes play (Level and Pan of the "
      f"sum, 3; Start, Length, Loop Start, Loop End of the knob's int, 4)", len(K4L) == 16 and
      all(e.r8(L_ + 16) == 1 and e.r8(L_ + 19) & 1 and e.r8(L_ + 17) == (4 if t_ in POS4 else 3) for (_, t_), L_ in K4L.items()),
      {k_: (e.r8(L_ + 16), e.r8(L_ + 17), e.r8(L_ + 19)) for k_, L_ in K4L.items()})
R1 = k4_look(10)
check(f"K4 THE TAKES PLAY: every number, in every frame, is the value the engine plays, in cyan (frames right / frames: "
      f"{k4_sum(R1[0])}; {sum(r[6] for r in R1[0].values())} by the engine's own sums of the block)",
      k4_good(*R1[:2], 2) and sum(r[6] for r in R1[0].values()) >= 100, R1[1][:5])
cvm = max(R1[2])
check(f"K4 the cost: ccvis.c runs at most {cvm[0]} instructions a frame there ({cvm[1]}, four Levels playing: <= 24,000; "
      f"26,000 and more before it left out what a pass does not draw)", cvm[0] <= 24000, cvm)
u.midi(bytes([0xE0, 0x7F, 0x6F]))
u.steps(3)
R2 = k4_look(4)
check(f"K4 Pitch bend on top (Level, Pan, Start, Loop Start): the engine's sum of the take and Pitch bend ({k4_sum(R2[0])})",
      k4_good(*R2[:2], 1), R2[1][:5])


def k4_hand(f, ks):
    if f in (3, 4, 5):
        for c2, pid in ks:
            u.app_msg(0x6E, c2, pid, K4H[pid] + f * 100)


K4K = {("Mixer", 0), ("Conf", 1), ("Pos", 0), ("Waveform", 3)}
R3 = k4_look(46, k4_hand, K4K)
check(f"K4 the knobs turned while their takes play: the hand from that frame on, the take again from its next start, "
      f"always what the engine plays ({k4_sum(R3[0])})", not R3[1] and len(R3[0]) == 13 and
      all(r[1] == r[0] and r[2] == r[3] and 0 < r[5] and len(r[4]) >= 4 for r in R3[0].values()), R3[1][:5])
u.midi(bytes([0xE0, 0x00, 0x40]))
u.steps(3)


def k4_amount(a):
    """the LIVE REC slots' Amount: the store's records, their slot setups sent as stock's slot write sends them"""
    for (c, t_), L_ in K4L.items():
        ent = u.u32(k4st(c) + 0x10)
        for i in range(e.r16(k4st(c) + 0x14)):
            q = ent + 12 * i
            if e.r16(q + 6) & 0xFFFF == t_ and e.r16(q + 4) & 0xE000 == 0x2000:
                uc.mem_write(q, struct.pack("<i", a))
                u.slot_set(0, c, t_, e.r16(q + 8), e.r16(q + 4) & 0xFFFF, a)
    u.steps(3)


k4_amount(500)
R4 = k4_look(6, None, K4K)
k4_amount(0)
R5 = k4_look(14, None, K4K)
k4_amount(1000)
check(f"K4 the slots at Amount 50 % ({k4_sum(R4[0])}) and 0 ({k4_sum(R5[0])}): what the engine plays - Start, Length and "
      f"the Loop points their takes' ints at any Amount - on the screen in every frame", all(not r_[1] and len(r_[0]) == 13 and
      all(r[1] == r[0] and r[2] == r[3] for r in r_[0].values()) for r_ in (R4, R5)) and
      all(len(r[4]) >= 2 for k_, r in R5[0].items() if k_[2] in POS4), (R4[1][:3], R5[1][:3]))
uc.mem_write(CLK + 0x38, b"\0")                              # STOP, PLAY: the takes from their start, where a hand still
u.steps(3)                                                   # settling does not stop them (liverec.h LR_GRACE, 128 ms)
uc.mem_write(CLK + 0x38, b"\1")


def k4_grace(f, ks):
    if f in (2, 5, 8, 11, 14):
        for c2, pid in ks:
            u.app_msg(0x6E, c2, pid, K4H[pid] + 1111 * f)


R5 = k4_look(30, k4_grace, {("Pos", 0)})
check(f"K4 Start, Length and the Loop points turned as their takes start (PLAY; the takes play on over the hand a block later): "
      f"what the engine plays, in every frame ({k4_sum(R5[0])})", not R5[1] and len(R5[0]) == 4 and
      all(r[0] == r[1] == 30 and r[2] == r[3] and len(r[4]) >= 4 for r in R5[0].values()), R5[1][:5])
# the lane says it plays, the engine's object does not hold it: the setting and the lane's value, as a MIDI slot (2.6's)
u.screen(0, 0x2E, 3)
L_ = K4L[(0, 0x04)]
PO = p0 + 0x154
keep = bytes(uc.mem_read(PO, 0x34))
uc.mem_write(L_ + 4, struct.pack("<f", 0.03125))
u.e.w32(PO + 16, 0)
fell = {x[1:] for x in drawn(mx_cell(u.view(), 0), 0x1A0) if x[0] in (0xC8, 0x120)}
rng = np.random.default_rng(7)                               # random objects in its place, the take's own entry left in: no fault
nf, ng = 0, 0
for i in range(120):
    raw = bytearray(rng.integers(0, 256, 0x34, np.uint8).tobytes())
    raw[16:20] = struct.pack("<I", L_)
    if i % 3:                                                # (a likely order; its other sources null, odd, unmapped or in RAM)
        raw[0x20:0x28] = bytes(int(x) for x in rng.integers(0, 5, 4)) + struct.pack("<I", int(rng.integers(0, 6)))
        for j in (0, 1, 3):
            raw[8 * j:8 * j + 4] = struct.pack("<I", int(rng.choice([0, 1, 0x24000001, 0x3984F17D, 0xC4000000, 0x08200000, L_, ZERO])))
    uc.mem_write(PO, bytes(raw))
    try:
        ng += bool(drawn(mx_cell(u.view(), 0), 0x1A0))
    except AssertionError:
        nf += 1
uc.mem_write(PO, keep)
check(f"K4 a hundred and twenty random objects where the engine keeps the Level the take plays, drawn: no fault ({ng} drawn)",
      nf == 0 and ng == 120, (nf, ng, s.b.crashes[:2]))
want = level_text(k4set(0, 0x04) + 2000)
check(f"K4 the lane playing but not in the engine's object: the setting + its value, as before 2.7 ({fell})", fell == {(want, 5)}, want)
del e.stubs[TS2]
uc.ctl_flush_tb()
assert s.call(TS2, CLK, on="audio")[0]
u.steps(3)
R6 = k4_look(3)
check(f"K4 stopped: the settings, white ({k4_sum(R6[0])})", k4_good(*R6[:2], 1) and not any(r[5] for r in R6[0].values()), R6[1][:4])

# ======================================================================================== K5: a Slicer's Slice; what K4 left
print(f"     {time.time() - T0:.0f} s", flush=True)
KIND = ["Slicer", "ChopShop", "Slicer, MIDI only", "Sample"]
K4N[:3] = [0, 0, 0]
lrz = lambda d, sl: f'<modsource dest="{d}" src="lv" slot="{sl}" amount="0"/>'   # noqa: E731
PADS.clear()
PADS.update({(0, 0): (2, [("actslice", 14)], [lre_("actslice")], "s.wav"),
             (0, 1): (2, [("chopshop", 8), ("actslice", 3)] + LFO2,
                      [ms("actslice", "lfo2", 400), lre_("actslice"), ms("actslice", "pitchbend", 300, 2)], "s.wav"),
             (0, 2): (2, [("actslice", 4)], [ms("actslice", "modwheel", 500), ms("actslice", "pitchbend", -400, 1)], "s.wav"),
             (0, 3): (0, [("samstart", 1000), ("samlen", 60000), ("samtrigtype", 1), ("polymode", 5)],
                      [lrz("samstart", 1), lrz("samlen", 0), ms("samstart", "modwheel", 1000, 2)], "s.wav"),
             (1, 0): (0, [("gaindb", -6000)], [lre_("gaindb")], "s.wav"),
             (1, 1): (1, [("gaindb", -6000)], [lre_("gaindb")], "s.wav")})
u = Unit()
s, e, uc = u.s, u.e, u.uc
e.stub(TS2)
uc.ctl_flush_tb()
p0 = u.pads()[1]
LFO2S = u.blocks()[1] + 0x56800
for a_ in (0x080C3D2C, 0x080C3FC6):
    uc.hook_add(UC_HOOK_CODE, _k4lab, begin=a_, end=a_)
uc.hook_add(UC_HOOK_BLOCK, _kblk)
SLB = lambda c: p0 + c * 4 * 0x1390 - 0xDC0                  # noqa: E731   pad (0,c)'s Clip / Slicer part
SLO, SLICE_PICK = 0xA90, 0x080649E0                          # its Slice sum; stock's pick for a note: the slice's index
PICK = {}                                                    # the slice stock picked last for a note: part -> (block, number)
for a_, r_ in ((0x08065E26, fwrig.arm_const.UC_ARM_REG_R4), (0x08066B74, fwrig.arm_const.UC_ARM_REG_R6),
               (0x08066FCC, fwrig.arm_const.UC_ARM_REG_R6)):
    uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, r: s.b.stage == "audio" and PICK.__setitem__(
        uc_.reg_read(r) & 0xFFFFFFFF, (s.blocks + 1, uc_.reg_read(UC_ARM_REG_R0) + 1)), begin=a_, end=a_, user_data=r_)
uc.ctl_flush_tb()
k4_plays0 = k4_plays


def k4_plays(c, pid):
    """K4's; for Slice the slice the engine plays: the one it picked for a note of this very block (1; pad (0,0): a take
    moves before the block's notes, a wheel after them), else its own pick, asked now, LFO 2's entry silent"""
    if pid != 0x4E:
        return k4_plays0(c, pid)
    B = SLB(c)
    if c == 0 and PICK.get(B, (0, 0))[0] == s.blocks:
        return PICK[B][1], True
    lfo = [j for j in range(4) if LFO2S <= u.u32(B + SLO + 8 * j) < LFO2S + 0x600]
    am = [u.u32(B + SLO + 4 + 8 * j) for j in lfo]
    for j in lfo:
        u.e.w32(B + SLO + 4 + 8 * j, 0)
    ok_, n_ = s.call(SLICE_PICK, B, on="audio")
    for j, x_ in zip(lfo, am):
        u.e.w32(B + SLO + 4 + 8 * j, x_)
    assert ok_, s.b.crashes
    return n_ + 1, False


def corner(c):
    """the Waveform screen's Slice knob of pad (0,c): its text and colour, stock's text of the slice picked on that screen"""
    K4SCR.clear()
    u.screen(c, 0x06, 3)
    return K4SCR.get("Slice"), f"Slice: {u.u32(u.view() + 0x47E4)}"


def k5_ok(r_, n, frames, cyan=1):
    """every frame right, the text on the screen each time, n values at least, some in cyan (cyan 0: none)"""
    return not r_[1] and all(r[0] == r[1] == r[2] == r[3] == frames and len(r[4]) >= n and bool(r[5]) == bool(cyan)
                             for r in r_[0].values())


for c in (0x00, 0x01, 0x02, 0x03, 0x10, 0x11):
    u.app_msg(0x6E, c, 0x6A, 1)
uc.mem_write(CLK + 0x38, b"\1")
u.steps(2)
if e.r8(CLK + 0x143):
    k4_rec()
    u.steps(2)
SLP = tuple(("Pos", 0x19, c, [0x4E]) for c in (0, 1, 2))
SLW = tuple(("Waveform", 0x06, c, [0x4E]) for c in (0, 1, 2))
R0 = k4_look(3, None, None, SLP)
CR = [corner(0), corner(2)]                                  # (pad (0,2): Mod Wheel and Pitch bend on Slice, both at rest)
check(f"K5 no take yet: the Slice rows are the settings, white ({k4_sum(R0[0])}); the Waveform screen's Slice knob is the slice "
      f"picked there, as stock's ({CR})", k5_ok(R0, 1, 3, 0) and all(t_ and t_[0] == w_ and t_[1] != 5 for t_, w_ in CR) and
      CR[0][1] != "Slice: 14" and CR[1][1] != "Slice: 4", (R0[0], R0[1][:4], CR))
k4_rec()
u.steps(3)
for i in range(6):
    u.app_msg(0x6E, 0, 0x4E, (2, 5, 8, 11, 16, 1)[i])
    u.app_msg(0x6E, 1, 0x4E, (9, 6, 4, 13, 7, 10)[i])
    u.app_msg(0x6E, 3, 0x8F, 3000 + 9000 * i)
    u.app_msg(0x6E, 3, 0x90, 50000 - 3000 * i)
    u.steps(6)
for c, t_, v_ in ((0, 0x4E, 14), (1, 0x4E, 3), (3, 0x8F, 1000), (3, 0x90, 60000)):
    u.app_msg(0x6E, c, t_, v_)
u.steps(3)
k4_rec()
u.steps(2)


def k5_lanes():
    out = {}
    for ln in range(16):
        L_ = u.u32(s.call(e.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF) + 32 + 128 * ln
        if e.r8(L_ + 9) == 2 and e.r8(L_ + 16) == 1 and e.r8(L_ + 19) & 1:
            out[(e.r16(L_ + 12) & 0x1F, e.r16(L_ + 14))] = L_
    return out


K5L = k5_lanes()
R1 = k4_look(40, None, None, SLP[:2] + SLW[:2])
check(f"K5 A TAKE ON SLICE PLAYS, a Slicer and a ChopShop pad: its row on Pos and the Waveform screen's Slice knob are the slice "
      f"the engine plays, on the screen in every frame, in cyan where it is not the setting ({k4_sum(R1[0])}; "
      f"{sorted(R1[0][('Pos', 'Slicer', 0x4E)][4])}, {sorted(R1[0][('Pos', 'ChopShop', 0x4E)][4])}; "
      f"{sum(r[6] for r in R1[0].values())} the slice of a note of that very block; LFO 2 not in the number)",
      {(0, 0x4E), (1, 0x4E)} <= set(K5L) and k5_ok(R1, 5, 40) and sum(r[6] for r in R1[0].values()) >= 3,
      (sorted(K5L), R1[0], R1[1][:5]))
cvm = max(R1[2])
check(f"K5 the cost: ccvis.c runs at most {cvm[0]} instructions a frame there ({cvm[1]}; <= 5,600)", cvm[0] <= 5600, cvm)


def k5_corner(v_):
    """the Waveform screen's own Slice knob turned to v_: stock's message to its handler"""
    uc.mem_write(SCRATCH + 0x7E0, struct.pack("<HHIIiiI", 0x3D, 0, TAG_MSG, 0, v_, 0x4E, 0))
    assert s.call(0x080A66DC, u.view(), SCRATCH + 0x7E0)[0], s.b.crashes


def k5_hand(f, ks):
    if f in (3, 4, 5):
        for c2, pid in ks:
            if u.u32(u.view()) == 0x080F0004:
                k5_corner(3 + f * 2)
            else:
                u.app_msg(0x6E, c2, pid, 3 + f * 2)


R2 = k4_look(46, k5_hand, None, SLP[:2] + SLW[:1])
check(f"K5 Slice turned while its take plays: the hand from that frame on, the take again from its next start, always the slice "
      f"the engine plays ({k4_sum(R2[0])})", k5_ok(R2, 5, 46), (R2[0], R2[1][:5]))
u.midi(bytes([0xE0, 0x7F, 0x7F]))
u.steps(3)
R2 = k4_look(12, None, None, SLP[1:2] + SLW[1:2])


def k5_wheel(f, ks):
    if f % 3 == 0:
        u.midi(bytes([0xB0, 1, (f * 23 + 40) & 127]))
    if f == 20:
        u.midi(bytes([0xE0, 0x00, 0x40]))


R3 = k4_look(40, k5_wheel, None, SLP[2:] + SLW[2:])
check(f"K5 Pitch bend on top of the take, and Mod Wheel and Pitch bend alone (no take): the slice the engine plays "
      f"({k4_sum(R2[0])}; {k4_sum(R3[0])}, {sorted(R3[0][('Pos', KIND[2], 0x4E)][4])})", k5_ok(R2, 2, 12) and k5_ok(R3, 6, 40),
      (R2[0], R2[1][:4], R3[0], R3[1][:4]))
# a turn drawn before the engine has it (the GUI's frame first): the number of the turn, and it stays right
late = []
for i, v_ in enumerate((9, 2, 12, 6)):
    u.midi(bytes([0xB0, 1, 30 + 20 * i]))
    u.screen(2, 0x06, 3)
    u.app_msg(0x6E, 2, 0x4E, v_)
    assert s.gui_frame(), s.b.crashes
    for f in range(3):
        late.append((K4SCR.get("Slice"), k4_plays(2, 0x4E)[0]) if f else (K4SCR.get("Slice"), None))
        u.steps(1)
check(f"K5 Slice turned with Mod Wheel on it, drawn before the engine has the turn: the number it plays with it from that frame on "
      f"({[x[0] for x in late[::3]]})", all(a and a[1] == 5 and a[0] == f"Slice: {late[i // 3 * 3 + 1][1]}"
                                           for i, (a, _) in enumerate(late)), late)
# more / fewer slices under the take (the Waveform screen's grid button: the app's message 0x48)
CNT = set()


def tcall(fn, *args):
    """fn on the GUI task's own stack below its frame, the other tasks run when it waits (test_ccabs.py's)"""
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, x in zip((UC_ARM_REG_R0, fwrig.arm_const.UC_ARM_REG_R1, fwrig.arm_const.UC_ARM_REG_R2), args):
        uc.reg_write(reg, x & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
    uc.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
    pc, skip = fn, False
    for _ in range(200):
        s.running, s.yielded, s.skip_yield = "gui", False, skip
        uc.emu_start(pc | 1, fwrig.RET, count=80_000_000)
        s.running = None
        pc = uc.reg_read(fwrig.arm_const.UC_ARM_REG_PC)
        if not s.yielded:
            break
        ctx = uc.context_save()
        assert s.audio_block() and s.disk_step(), s.b.crashes
        uc.context_restore(ctx)
        skip = True
    assert pc == fwrig.RET, (hex(fn), hex(pc), s.b.crashes)
    uc.context_restore(saved)


def k5_grid(f, ks):
    if f % 12 == 4 and f < 48:
        for c2, _ in ks:
            uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x48, 0, TAG_MSG, c2, 0, (4, 32, 7, 16)[f // 12], 0, 0))
            tcall(0x080A1718, APP, SCRATCH + 0x7C0)
    CNT.update(u.u32(k4st(c2) + 0x2C) for c2, _ in ks)


u.screen(0, 0x06, 3)
k5_corner(3)                                                 # (the count turns the knob's place in the sum: the take waits
u.steps(3)                                                   # for its next start, the knob at 3 meanwhile)
R4 = k4_look(54, k5_grid, None, SLP[:2] + SLW[:1])
check(f"K5 the slices made anew under the take ({sorted(CNT)} of them): the slice the engine plays, in every frame "
      f"({k4_sum(R4[0])})", k5_ok(R4, 2, 54) and CNT == {4, 7, 16, 32}, (R4[0], R4[1][:6], CNT))
print(f"     {time.time() - T0:.0f} s", flush=True)
# the numbers against stock's own pick, for any setting, number of slices and wheels (the pad's words written as its events do)
B2_ = SLB(2)
KB = bytes(uc.mem_read(B2_ + 0xA80, 0x44)), u.u32(B2_ + 0x250), u.u32(k4st(2) + 0x2C)
WH = [u.u32(B2_ + SLO + 8 * j) for j in (1, 2)]              # Mod Wheel's and Pitch bend's sources in the sum
rng = np.random.default_rng(27)
nx, ex5 = 0, []
for i in range(500):
    n_ = int(rng.choice([1, 2, 3, 7, 16, 16, 16, 61, 128]))
    v_ = int(rng.integers(1, n_ + 1)) if i % 5 else int(rng.integers(1, 129))
    x_ = (v_ - 1) / (n_ - 1) if n_ > 1 else 0.0
    u.e.w32(B2_ + 0x250, n_)
    u.e.w32(k4st(2) + 0x2C, n_)
    uc.mem_write(B2_ + 0xA84, struct.pack("<I", v_ - 1))
    uc.mem_write(B2_ + 0xA8C, struct.pack("<f", np.float32(v_ - 1) / np.float32(n_ - 1) if n_ > 1 else 0.0))
    uc.mem_write(B2_ + SLO + 0x28, struct.pack("<ff", 0.0, float(n_ - 1)))
    for a_, w_ in zip(WH, (rng.choice([0, 1, 0.5, rng.integers(0, 128) / 127]), rng.choice([0, 0, 1, -1, rng.uniform(-1, 1)]))):
        uc.mem_write(a_ + 4, struct.pack("<f", float(w_)))
    want = fcall(SLICE_PICK, B2_)[0] + 1
    uc.mem_write(SCRATCH + 0x900, bytes(4))
    got = fcall(e.sym["ccv_heard"] & ~1, k4st(2), 8 << 16 | 0x4E, v_, SCRATCH + 0x900)[0]
    h_ = u.u32(SCRATCH + 0x900)
    nx += 1
    if got != 1 or h_ != want:
        ex5.append((n_, v_, [f32(u.u32(a_ + 4)) for a_ in WH], "engine", want, "shown", got, h_))
uc.mem_write(B2_ + 0xA80, KB[0])
u.e.w32(B2_ + 0x250, KB[1])
u.e.w32(k4st(2) + 0x2C, KB[2])
check(f"K5 {nx} settings, slice counts (1 .. 128) and wheel positions: the number is stock's own pick (FUN_080649e0)", not ex5,
      (len(ex5), ex5[:4]))
# the lane says it plays, the engine's object does not hold it; anything in the object's place
u.screen(0, 0x19, 3)
SK = next(k for k in (u.view() + 0xE70 + i * 0x328 for i in range(48)) if u.u32(k + 0x14) == 0x4E)
for _ in range(120):                                         # (the slices made anew silenced it: from its next start on)
    if (0, 0x4E) in k5_lanes():
        break
    u.steps(1)
L_, SO = k5_lanes()[(0, 0x4E)], SLB(0) + SLO
keep = bytes(uc.mem_read(SO, 0x34))
u.e.w32(SO + 16, 0)
fell = {x[1:] for x in drawn(SK, 0x328) if x[0] in (0x9C, 0xF4)}
nf, ng = 0, 0
for i in range(120):
    raw = bytearray(rng.integers(0, 256, 0x34, np.uint8).tobytes())
    raw[16:20] = struct.pack("<I", L_)
    if i % 3:                                                # (a likely order; its other sources null, odd, unmapped or in RAM)
        raw[0x20:0x28] = bytes(int(x) for x in rng.integers(0, 5, 4)) + struct.pack("<I", int(rng.integers(0, 6)))
        for j in (0, 1, 3):
            raw[8 * j:8 * j + 4] = struct.pack("<I", int(rng.choice([0, 1, 0x24000001, 0x3984F17D, 0xC4000000, 0x08200000, L_, ZERO])))
    uc.mem_write(SO, bytes(raw))
    u.e.w32(k4st(0) + 0x2C, int(rng.choice([0, 1, 16, 128, 0x7FFFFFFF, 0xFFFFFFFF])))
    try:
        t_ = [x[1] for x in drawn(SK, 0x328) if x[0] == 0x9C]
        ng += bool(t_) and all(x.isdigit() and 1 <= int(x) for x in t_)
    except AssertionError:
        nf += 1
uc.mem_write(SO, keep)
u.e.w32(k4st(0) + 0x2C, 16)
check(f"K5 a hundred and twenty random objects where the engine keeps the Slice the take plays, drawn: no fault, a number ({ng})",
      nf == 0 and ng == 120, (nf, ng, s.b.crashes[:2]))
check(f"K5 the lane playing but not in the engine's object: the setting, white ({fell})",
      {x[0] for x in fell} == k4_text(SK, k4set(0, 0x4E)) & {x[0] for x in fell} != set() and all(x[1] != 5 for x in fell), fell)
print(f"     {time.time() - T0:.0f} s", flush=True)
# takes of Start and Length alone on their pad, the slots at Amount 0: nothing else there asks for the redraw
u.midi(bytes([0xB0, 1, 0]))
u.steps(3)
SL4 = [0x8F, 0x90]
R5 = k4_look(40, None, None, (("Pos", 0x19, 3, SL4), ("Waveform", 0x06, 3, SL4)))
check(f"K5 a pad with takes on Start and Length only, their slots at Amount 0: what the engine plays, in every frame "
      f"({k4_sum(R5[0])})", {(3, 0x8F), (3, 0x90)} <= set(K5L) and k5_ok(R5, 5, 40), (sorted(K5L), R5[0], R5[1][:5]))
u.midi(bytes([0xB0, 1, 127]))                                # Mod Wheel on top, to the sample's end and past it
u.steps(3)
R5 = k4_look(12, None, None, (("Pos", 0x19, 3, SL4[:1]), ("Waveform", 0x06, 3, SL4[:1])))
check(f"K5 the take and Mod Wheel past the sample's end: the last frame the engine starts at, {FR - 1} ({k4_sum(R5[0])}, "
      f"{[sorted(r[4]) for r in R5[0].values()]})", k5_ok(R5, 1, 12) and all(r[4] == {FR - 1} for r in R5[0].values()),
      (R5[0], R5[1][:4]))
u.midi(bytes([0xB0, 1, 0]))
# Level with Saturation on: the knob, or the take, is its make-up gain, on top of the sum; a turn drawn before the engine has it,
# on takes that hold still
k4_rec()
u.steps(2)
for c in (0x10, 0x11):
    u.app_msg(0x6E, c, 0x04, -12000)
u.steps(70)
k4_rec()
u.steps(3)
for c in (0x10, 0x11):
    u.app_msg(0x6E, c, 0xDB, 300)
u.steps(4)
u.screen(0x10, 0x2E, 4)
K5S = k5_lanes()


def k5_level(c):
    """what the engine plays of pad (1,c)'s Level: stock's sum of its voice's / layer's object, the make-up gain on it"""
    P = p0 + (c * 4 + 1) * 0x1390
    v = u.u32(P + 0x2C)
    a = P - 0xDC0 + 0x2B8 if c & 1 else v + 0x150 if v else P + 0x154
    sat = P - 0xDC0 + 0xB8C if c & 1 else P + 0x560
    f = f32(u.ENG[a] if a in u.ENG else stock_sum(a))
    m = (f - 1) * 64000 + (f32(u.u32(sat + 0x10)) * 1000 if e.r8(sat) else 0)
    return e.r8(sat), min(max(int(m + (0.5 if m >= 0 else -0.5)), -64000), 12000)


uc.mem_write(CLK + 0x38, b"\0")                              # STOP, PLAY: the takes from their start, where a hand still
u.steps(3)                                                   # settling does not stop them (liverec.h LR_GRACE, 128 ms)
uc.mem_write(CLK + 0x38, b"\1")
u.steps(3)
sb, ns = [], 0
for i, v_ in enumerate((-3000, -9000, 1000, -6000, -2000, -7000)):
    if i % 2 == 0:
        for c in (0, 1):
            s.pad_msg(0x42, 1, c, 60, 100)
    for c in (0x10, 0x11):
        u.app_msg(0x6E, c, 0x04, v_)
    assert s.gui_frame(), s.b.crashes
    for f in range(9):
        u.steps(1)
        for c in (0, 1):
            k = mx_cell(u.view(), 4 * c + 1)
            on_ = [x for x in (K4SCR.get(k + 0xC8), K4SCR.get(k + 0x120)) if x and x[0]]
            sat_, lv_ = k5_level(c)
            ns += 1
            if not sat_ or not on_ or any(x[0] != level_text(lv_) for x in on_):
                sb.append((i, f, c, sat_, lv_, on_))
    if i == 2:
        u.steps(60)                                          # (past it: the hand wins)
check(f"K5 the Mixer's Level while a take holds still, Saturation on (a Sample and a Clip pad), the knob turned as the takes start and later and drawn before "
      f"the engine has it: the value the engine plays from then on ({ns} looks)",
      {(4, 4), (5, 4)} <= set(K5S) and ns == 108 and not sb, (sorted(K5S), len(sb), sb[:4]))
del e.stubs[TS2]
uc.ctl_flush_tb()
assert s.call(TS2, CLK, on="audio")[0]
u.steps(3)
R6 = k4_look(3, None, None, SLP)
CR = [corner(0)]
check(f"K5 stopped: the Slice rows are the settings, white ({k4_sum(R6[0])}); the Waveform screen's knob the slice picked there "
      f"({CR})", k5_ok(R6, 1, 3, 0) and all(t_ and t_[0] == w_ and t_[1] != 5 for t_, w_ in CR), (R6[0], R6[1][:4], CR))
print(f"     {time.time() - T0:.0f} s", flush=True)
sys.exit(1 if FAILS else 0)
