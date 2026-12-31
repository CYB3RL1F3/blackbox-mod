"""A MIDI CC slot moves the knob itself (2.7, ccabs.c, bank 2; its call in wavetable_b2.c wt_poll_b2), under Unicorn on
the built image, the whole firmware running (fwrig.Sim: boot, the GUI / disk / audio tasks, MIDI bytes into the MIDI
port's receive ring as the UART does). FZ + DN set before every audio block, as stock's reset sets them on the unit.

 0. THE BYTES IT RELIES ON. Stock's binder FUN_0804e7fc: its target in r6 (ldrh.w r6, [sp, #0x28] @0x0804e808), its
    cell in r5 (mov r5, r3 @0x0804e828), the lookup through vtable + 0x3c (ldr r3, [r3, #0x3c]; blx r3 @0x0804e834,
    returning to 0x0804e839), and it is that lookup's only caller in the image (no other `blx` after a load of + 0x3c of
    the MIDI object's vtable: stock's MIDI vtable 0x080d0128's entry 15 is FUN_0804f534, referenced nowhere else);
    the app's slot command FUN_0804c6d4 (message 0x3a into FUN_08051738's ring). The knobs' ranges equal the registry's
    (lists: 0 .. n - 1). struct cca in D2's last KB, above fx2_room.c's plate lines.
 1. THE KNOBS. A project (loaded through the real loader) with CC slots on every knob ccabs.c moves: pad (0,0) Sample
    (12 slots, the store's capacity: Level, Filter, Pitch, Res twice (two CCs on one knob), Pan with a negative Amount,
    Attack, Decay, Release, LFO Rate, LFO Depth, Grain Speed), pad (0,1) Slicer (Filter, Level, Pitch, channel 2),
    pad (0,2) Wavetable (Level, Filter, Position, Sweep, Detune), pad (1,0) Oscillator (Width, Sub, FM, Pitch),
    sequence (0,0) (Step Len, Step Count; Transpose, which has no setting in the store: its CC reads the -1..1 copy),
    pad (0,3) an FX 1 send CC (fxsend.c's, untouched) and Mod Wheel / pitch bend / MIDI Vol / MIDI Pan slots on its
    MIDI In (channel 4), Start and a reversed Length; and CC slots that keep 2.6's law (the owner, 27 Dec): the Delay
    (Time, Feedback, Cutoff, synced Time), the Reverb (Decay, Damping, Pre-delay), FX3 (Crush, Gain, Bits), FX4 (Rate,
    Feedback), and the Slicer pad's Start and Length (not a Sample pad). For CC 0, 63, 64, 100, 127, 1, 126 and random values every
    knob's setting is exactly the law's value (CC 0 the bottom, 64 the centre: 0 across 0, 0 dB on Level, the middle
    elsewhere; 127 the top; a negative Amount reverses; Pitch in whole semitones; the LFO's synced rate on pad (0,3):
    its list); the last-moved CC wins on a shared
    knob; MIDI Vol (CC 7) and MIDI Pan (CC 10) on the pad's MIDI In move Level and Pan by the same law, Mod Wheel and
    pitch bend never move a knob (they stay modulations); the send fader = round(cc x 1000 / 127) as before; the
    Delay / Reverb / FX3 / FX4 knobs and the Slicer's Start and Length never move and their slots stay bound to the CC
    table (2.6's sum). THE ENGINE: no engine word points at a moved slot's CC entry any more (0..1 or -1..1 copy), the slots' entries
    are ccabs.c's zero source; Transpose's lookup the -1..1 copy; the MIDI object's vtable is the RAM copy, its other 23
    entries stock's.
 2. THE SOUND (a second unit in lockstep, the same project, no CC: every moved knob set by hand, app message 0x6e, to
    the first one's values at the same frame; the CCs that keep 2.6's law sent to both): notes on the Sample and the
    Slicer pad after each CC value, every output block equal byte for byte - the engine plays exactly the knob (no
    double add); pad (0,3) and its next voice hold no MIDI Vol / MIDI Pan source (its setup bound none for them).
 2b. A SLOT GONE WITHOUT A SLOT COMMAND (as a paste or a Clear can leave it, no MOD page): its CC moves no knob, the key
    goes. THE MIDI IN FOLLOWED: pad (0,3) moved to channel 5 (one pad's MIDI In looked at a frame): CC 7 there moves
    Level, channel 4's no more; None: no MIDI Vol key.
 3. TAKEOVER. A hand turn holds until the CC moves (then the knob jumps to it). A load with the controller already
    moved: the knob takes the controller's value at the bind. A load with the controller at 0: the knob stays.
 4. A FULL TABLE: 96 CC slots on 8 pads (88 keys): every slot is either moved (its entry zero) or plays as in 2.6 (its
    entry stock's CC entry, its knob not moved) - none is dead.
 5. WARM RESET + POWER-ON LOAD: D2's block left holding a stale state (an older boot's keys, magic and vtable copy, then
    garbage), ccabs.c held off while a project with CC slots loads and a CC moves (the binds of a load before the swap:
    2.6's sum), then let run: the copy rebuilt, every slot bound again (entries zero, none left on the CC table), the
    knob at the controller's value, no crash.
 6. CPU: ccabs.c's instructions per GUI frame with 0 / 6 / 10 / 30 CC slots (quiet frames, a whole pass over the
    cells) and on a frame with 10 CC moves (ccabs.c, and the whole frame against a quiet one: stock's set path); held to
    ceilings (no key: a few compares and one pad's MIDI In; a quiet key: a load, a convert, two compares). No ccabs.c
    instruction in an audio block without a bind.
 7. Bank 2 erased (no BBEXTRA.BIN): the MIDI object keeps stock's vtable, no ccabs.c instruction runs, the CC slots add
    as in 2.6 (entries on the CC table, the knobs never move).
 8. START, LENGTH, LOOP START, LOOP END (the owner's yes, 27 Dec 07:10), looped Sample pads and a looped Granular pad:
    - the range is the knobs' own: the Waveform screen's four turned by hand to both ends go 0 .. the sample's frames,
      Loop Start stopping at Loop End and Loop End at Loop Start;
    - CC 0 / 1 / 63 / 64 / 65 / 126 / 127 (and all of 0..127 on the map) give the exact frame, on samples of 1, 7,
      48,000 and 6,100,000 frames (a real file), and with 2^31 - 1 frames (no 32-bit overflow); the engine's ints are the
      settings;
    - the loop's points never cross: 60 random CC moves, one or both of the two in a frame, the slots in either order;
      both moved in one frame to a loop that does not cross land exactly;
    - THE SOUND: the CCs moved every 3rd block UNDER HELD, LOOPED NOTES, against a unit whose knobs are set by hand in the
      same frame: every output byte equal (nothing the hand does not make);
    - another sample loaded onto the pad (stock's browser load FUN_080a0ac8) after the CCs moved: each knob at the
      controller's place in the new sample; the sample gone (0 frames): no knob moves, the slots are back on the CC table;
      back in: they are keys again;
    - Pad Mode Sample, Granular, Slicer and back in every order: Slicer: the slots back on the CC table (2.6's sum), no
      knob moved; Sample and Granular: keys, the CCs move the knobs;
    - A GRANULAR PAD with its sample is in all of the above (the owner's yes, 27 Dec): the same law, its held grains byte
      for byte a hand-set unit's, also after its mode went to Sample and to Slicer and back; and each of the four, moved
      alone, is heard on it (a unit whose knob did not follow plays something else): it plays them from the same ints;
    - the other pads (Clip, Slicer, Multisample, Wavetable, Oscillator, a Granular pad without a sample): no
      key, no setting moved, and every output byte what the same build with ccabs.c held off (2.6's sum) plays;
    - cost: a quiet frame within section 6's ceiling, a frame that moves all four at most 2,000 instructions of ccabs.c.
 11. SLICE AND SLICE SEQ of a Slicer pad (the owner's "for all ones"): CC 0 = the first slice, 64 = the middle one, 127 = the
    last (the Waveform screen's Slice knob: 1 .. the pad's slices, 1 without any), a negative Amount reversed, MIDI Vol the
    same; Slice Seq over its list; ChopShop pads too. The settings, the engine's Slice and every output byte those of a unit
    whose knobs a hand sets (hits that play Slice). Slices added or taken away after the CC: Slice goes to the controller's
    place among the new ones, unless a hand turned it since. Pad Mode away and back. Sample, Clip, Granular, Wavetable and
    Oscillator pads: no key, 2.6's; the last two with a sample: no Start / Length / Loop key either (pos_ok). LIVE REC: the
    CC's take, its replay and the sound = a hand's turns. The screens (after 9's): the Waveform screen and the Pos page draw
    what a hand's turn there draws; elsewhere no pass. Cost: section 6's ceilings.
 12. KEYS MOVED DOWN by compact() (a load that drops one pad's slots and keeps another's): the kept knobs jump to their
    controllers at the load, then move with their direction. A SEQUENCE'S ACTIVE LAYER: its slots count, its settings move.
    MIDI Vol / MIDI Pan slots that are no key (MIDI In None; a Multisample's Start) keep stock's source.
 9. THE SCREEN. A moved knob the screen shown does not show costs that screen nothing: with another pad's knob page,
    the pad's own page of other knobs, the MOD page, the pad grid, the FX grid, the Mixer (a knob it has not) or the
    pad's own Waveform screen shown, a CC move draws no pass (stock's message 0x66 made every one of them build itself
    again), the picture is the same, a move costs at most 1,500 instructions above quiet frames, 11 moves in a frame at
    most 12,000 (6,000 / 15,000 on the pad's own pages); and nothing goes stale: the page opened afterwards has every moved value (its knobs' own values, the
    settings), a refresh forced on any screen (one that shows the knob too) changes no pixel, the knob pages' and the Waveform screen's own copy of the
    pad's settings equals them, the project is marked changed. A knob the page shows: the page follows at the next
    frame, one build for all the moves of a frame. A move while a screen is about to open: stock's message left. The
    empty message (id 0) writes nothing in any screen's handler.
 10. MIDI VOL / MIDI PAN SLOTS on a pad of each mode (Clip, Slicer, Granular, Multisample, Wavetable, Oscillator, Sample),
    each on its own MIDI In: two keys a pad, CC 7 / 10 move Level and Pan by the law, and every output byte is what the same
    pads without the slots play with their knobs set by hand (both units get the CCs). Clip and Slicer pads sound only once
    the transport position is past 0: here and in section 8 it runs first, and each pad is heard alone.
 13. A CC, THEN A HAND'S TURN. On every screen that turns one of these knobs (a pad's Main, LFO, Conf and Pos pages, the
    Mixer, the Waveform screen of a looped Sample pad, a Slicer, a Wavetable and an Oscillator, a sequence's screen and its
    step screen, the cell knob page): the CCs move the knobs while it is up, then detents up and down on every encoder and
    row (and a finger's drags on the Main and LFO pages): each knob after each of them is where the same turns take it on
    the screen opened after the CCs (so the turn goes on from the controller's value), and so is the picture before them; five of them with the transport running, at the
    top of the range. Another pad picked on the Mixer, another sequence's screen: the CC's value is not theirs, and is this
    one's when picked. Start, Length, Loop Start, Loop End each moved ALONE on the Waveform screen of a looped pad: drawn.
 14. A EUCLID SEQUENCE'S STEP COUNT: its CC goes over 1 .. 64 (the owner, 25 Dec: 64 steps at most), a PADS' and a MOD's over
    1 .. 256, layers A and C (a layer picked: its own slots, its knobs left where they are): the settings, the engine's patterns,
    the two sequence screens (up, or opened after the CC) and a hand's detents afterwards. The Mode picked in the roll's list after
    the CC: what the hand's knob has then (euclid.c: 64, the longer one kept, back on leaving), no set from the CC until it moves.
    THE SAME PROJECT LOADED AGAIN, the controllers moved: a sequence's knobs take their controllers' values at every load, as a
    pad's (stock's load binds no sequence's slot); a sequence alone sent to the engine turns nothing.
Fails on 2.6 (no ccabs.c).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import re
import struct
import subprocess
import time

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_PC, UC_ARM_REG_SP

import fwrig

t0 = time.time()
APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
MIDI_MGR, MIDI_PTR, MIDI_VT = 0x24002E88, 0x240445D0, 0x080D0128
CCA, CCA_END = 0x30047C00, 0x30048000
FW = open(fwrig.STOCK, "rb").read()
fails = pend = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def pending(label):
    global pend
    print("PENDING " + label)
    pend += 1


def at(a, n):
    return FW[a - 0x08040000:a - 0x08040000 + n]


# ---------------------------------------------------------------- the knobs and the law
# (xml name, id, store kind, lo, hi, semitones)
KNOBS = {"gaindb": (0x04, -96000, 12000), "dualfilcutoff": (0xC8, -1000, 1000), "pitch": (0x5C, -24000, 24000),
         "res": (0x11, 0, 1000), "panpos": (0x62, -1000, 1000), "envattack": (0x3C, 0, 1000),
         "envdecay": (0x3E, 0, 1000), "envrel": (0x40, 0, 1000), "lforate": (0x09, 0, 1000),
         "lfoamount": (0x0B, 0, 1000), "grainreadspeed": (0x5D, 0, 2000), "wtpos": (0x192, 0, 1000),
         "wtsweep": (0x193, -1000, 1000), "wtdetune": (0x165, 0, 50), "oscwidth": (0x13E, 5, 95),
         "oscsub": (0x13F, 0, 1000), "oscfm": (0x141, 0, 1000),
         "notesteplen": (0x85, 0, 14), "notestepcount": (0x86, 1, 256), "lforatebeatsync": (0x0A, 0, 14),
         "samstart": (0x8F, 0, 1000), "samlen": (0x90, 0, 1000), "loopstart": (0x91, 0, 1000), "loopend": (0x92, 0, 1000),
         "actslice": (0x4E, 1, 128), "slicestepmode": (0xA2, 0, 4)}
# (2.9, 2.10: Main+'s five lists, src/padfx/padfx.h; the laws of its nine settings are test_padfx_cc.py's)
MAIN2 = {"pfmode": (0xED, 0, 3), "pfilter": (0xEE, 0, 2), "pddiv": (0x182, 0, 16), "pdtype": (0x17D, 0, 4)}
ROWS = {"reverse": (0x6C, 0, 1)}      # (2.11: POS's Reverse, revmod.h: 0 Off, 1 and up On; its law: test_reverse_ui.py, test_reverse_mod.py)
TIME = {"pdtime": (0x184, 0, 535)}   # (the delay's Time: its row is the function's own, no table's)
GRAIN = {"grainpitchmode": (0x5A, 0, 7)}      # (2.12: Gran+'s SCALE, src/grain/grain.h; its law: test_grain_ui.py)
# (... and a Granular pad's six others, under Res's row as Main+'s: in the registry, not in the table)
GRAIN6 = {n: (i, 0, 1000) for n, i in (("grainfreeze", 0xA9), ("grainscan", 0xAA), ("grainpitchrnd", 0xAF), ("grainlevelrnd", 0x9E), ("grainspacernd", 0xB2), ("grainscanglide", 0x116))}
LISTS = {0x5A: 8, 0x85: 15, 0x0A: 15, 0xA2: 5, 0xED: 4, 0xEE: 3, 0x182: 17, 0x17D: 5, 0x184: 536}
POS4 = {0x8F, 0x90, 0x91, 0x92}      # Start, Length, Loop Start, Loop End: 0 .. the sample's frames (not the registry's)
# the CC slots that keep 2.6's law (the owner, 27 Dec): their ids
KEEP = {"delay": 0x32, "feedback": 0x38, "cutoff": 0x0E, "decay": 0x37, "damping": 0x3A, "predelay": 0x3B,
        "delaymustime": 0x33, "fx3crush": 0x167, "fx3gain": 0x169, "fx3bits": 0x166, "fx4rate": 0x16A,
        "fx4feedback": 0x16C, "samstart": 0x8F, "samlen": 0x90}      # (Start, Length: the Slicer pad's)


def law(pid, cc, neg, frames=48000):
    # (frames: Start .. Loop End: the sample's; Slice: the pad's slices)
    lo, hi = (0, frames) if pid in POS4 else (1, max(1, frames)) if pid == 0x4E else next((lo, hi) for i, lo, hi in KNOBS.values() if i == pid)
    if neg:
        cc = 127 - cc
    c = 0 if lo < 0 < hi else (lo + hi) >> 1
    v = c + ((hi - c) * (cc - 64) + 31) // 63 if cc >= 64 else lo + ((c - lo) * cc + 32) // 64
    if pid == 0x5C:
        v = int((v + 500 if v >= 0 else v - 500) / 1000) * 1000
    return v


def slot(d, src, a, ch=0, cc=0, k=0):
    if src == "midicc":
        return f'<modsource dest="{d}" src="midicc" mchan="{ch}" ccnum="{cc}" slot="{k}" amount="{a}"/>'
    return f'<modsource dest="{d}" src="{src}" slot="{k}" amount="{a}"/>'


WAVS = {"a.wav": fwrig.wav16(48000, seed=1), "b.wav": fwrig.wav16(96000, seed=2), "c.wav": fwrig.wav16(48000, seed=3)}
# (cell, xml name, channel, cc, amount)
PAD00 = [("gaindb", 0, 29, 1000), ("dualfilcutoff", 0, 74, 1000), ("pitch", 0, 20, 1000), ("res", 0, 71, 600),
         ("panpos", 0, 22, -700), ("envattack", 0, 23, 1000), ("envdecay", 0, 24, 400), ("envrel", 0, 25, 1000),
         ("lforate", 0, 26, 1000), ("lfoamount", 0, 27, -1000), ("grainreadspeed", 0, 28, 800)]
RES2 = ("res", 0, 75, 1000)                       # a second CC on Res (slot 1): the last move wins
PAD01 = [("dualfilcutoff", 1, 74, 1000), ("gaindb", 1, 29, 1000), ("pitch", 1, 20, -1000)]
PAD02 = [("gaindb", 0, 40, 1000), ("dualfilcutoff", 0, 41, 1000), ("wtpos", 0, 42, 1000), ("wtsweep", 0, 43, 1000),
         ("wtdetune", 0, 44, 1000)]
PAD10 = [("oscwidth", 0, 46, 1000), ("oscsub", 0, 47, -1000), ("oscfm", 0, 48, 1000), ("pitch", 0, 49, 1000)]
DLY = [("delay", 0, 50, 1000), ("feedback", 0, 51, 1000), ("cutoff", 0, 52, 1000), ("delaymustime", 0, 56, -1000)]
PAD03 = [("lforatebeatsync", 0, 31, 1000)]
POS03 = [("samstart", 0, 80, 1000), ("samlen", 0, 81, -400)]    # (c.wav: 48,000 frames)
POS01 = [("samstart", 0, 68, 1000), ("samlen", 0, 69, -1000)]   # the Slicer's: 2.6's law
REV = [("decay", 0, 53, 1000), ("damping", 0, 54, 1000), ("predelay", 0, 55, 1000)]
SEQ = [("notesteplen", 0, 60, 1000), ("notestepcount", 0, 61, 1000)]
FX3 = [("fx3crush", 0, 63, 1000), ("fx3gain", 0, 64, -1000), ("fx3bits", 0, 67, 1000)]
FX4 = [("fx4rate", 0, 65, 1000), ("fx4feedback", 0, 66, 1000)]
TRANS = ("notetrans", 0, 62, 1000)
SEND = ("fx1send", 0, 30, 1000)
CTRL = [("res", "modwheel", 800), ("pitch", "pitchbend", 1000), ("gaindb", "midivol", 1000), ("panpos", "midipan", 1000)]
MOVED = [((0, 0), PAD00), ((0, 1), PAD01), ((0, 2), PAD02), ((1, 0), PAD10), ((0, 3), PAD03 + POS03), (0x100, SEQ)]
KEPT = [(0x300, DLY), (0x310, REV), (0x330, FX3), (0x340, FX4), ((0, 1), POS01)]
CTLK = [((0, 3), "gaindb", 3, 7), ((0, 3), "panpos", 3, 10)]   # MIDI Vol / Pan keys: CC 7 / 10 on (0,3)'s channel 4


def cslot(t, k=0):
    return slot(t[0], "midicc", t[3], t[1], t[2], k)


def project(booted, pads=None, fx=None, seqs=None):
    """pads: {(r, c): (wav or None, extra params, [slot xml])}; fx: {row: [slot xml]}; seqs: {(r, c): [slot xml]}"""
    x = booted.decode()
    for (r, c), (f, extra, mods) in (pads or {}).items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm, tail = m.group(2), ""
        if extra == "slicer":
            prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="2"', prm)
            prm = re.sub(r' slicersync="[^"]*"', '', prm) + ' slicersync="0"'
            tail = f'{m.group(1)}<slices>' + "".join(f'<slice pos="{i * 12000}"/>' for i in range(8)) + '</slices>\n'
        elif extra:
            prm = extra + prm
        head = (f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\{f}" type="sample">' if f else
                f'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">')
        x = x.replace(m.group(0), f'{head}\n{m.group(1)}<params {prm}/>\n{tail}' + "".join(m.group(1) + s + "\n" for s in mods))
    for r, mods in (fx or {}).items():
        m = re.search(rf'<cell row="{r}" layer="3" type="[a-z0-9]+">\n( *)<params[^\n]*/>\n', x)
        x = x.replace(m.group(0), m.group(0) + "".join(m.group(1) + s + "\n" for s in mods))
    for (r, c), mods in (seqs or {}).items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="1" seqsublayer="0" type="noteseq">\n( *)<params [^\n]*/>\n', x)
        x = x.replace(m.group(0), m.group(0) + "".join(m.group(1) + s + "\n" for s in mods))
    return x.encode()


def main_project(booted):
    return project(booted, {(0, 0): ("a.wav", "", [cslot(t) for t in PAD00] + [cslot(RES2, 1)]),
                            (0, 1): ("b.wav", "slicer", [cslot(t) for t in PAD01 + POS01]),
                            (0, 2): (None, 'wtwave="1" wtdecay="14" ', [cslot(t, 1) for t in PAD02]),
                            (1, 0): (None, 'oscshape="1" wtdecay="14" ', [cslot(t) for t in PAD10]),
                            (0, 3): ("c.wav", "", [cslot(SEND)] + [slot(d, s, a) for d, s, a in CTRL] +
                                     [cslot(t) for t in PAD03 + POS03])},
                   {0: [cslot(t) for t in DLY], 1: [cslot(t) for t in REV], 3: [cslot(t) for t in FX3],
                    4: [cslot(t) for t in FX4]}, {(0, 0): [cslot(t) for t in SEQ] + [cslot(TRANS)]})


class Unit:
    def __init__(self, b2live=True, held=False, pre=None):
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, dict(WAVS))
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        self.sym = s.e.sym
        if pre:
            pre(self)
        if held:
            self.hold(True)
        ran, one, self.booted = s.save_project()
        assert ran and one, "savexml"
        s.settle(3)

    def hold(self, on):
        a = self.sym["cca_frame"] & ~1
        if on:
            self.e.stub(a)                      # ccabs.c held off: its frame returns at once
        else:
            del self.e.stubs[a]

    def step(self, n=1, gui=True):
        uc = self.uc
        for _ in range(n):
            uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            assert self.s.step(gui=gui), self.s.b.crashes

    def load(self, xml, steps=90):
        assert self.s.request_load(xml)[0]
        for k in range(steps):
            self.step(gui=k % 2 == 0)

    def store(self, ref):
        if isinstance(ref, tuple):
            ref = ref[0] << 4 | ref[1]
        if ref >> 8 == 3:                                  # an FX cell's store (row x 0x18)
            return APP + 0x2FC0 + (ref >> 4 & 0xF) * 0x18
        if ref >> 8 == 1:                                  # a sequence's layer 0 (the active one here)
            return APP + 0x1C00 + (ref >> 4 & 3) * 0x370 + (ref & 3) * 0xB0
        self.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", TAG_REF, ref, 0))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x300)[1] & 0xFFFFFFFF

    def setting(self, ref, pid):
        st = self.store(ref)
        v = self.s.call(0x08093E9C, st, pid)[1] & 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v

    def app_set(self, ref, pid, v):
        if isinstance(ref, tuple):
            ref = ref[0] << 4 | ref[1]
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x6E, 0, TAG_MSG, ref, 0, pid, v & 0xFFFFFFFF, 0))
        return self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)

    def midi(self, *msgs):
        e, uc = self.e, self.uc
        for data in msgs:
            head = e.r32(MIDI_MGR + 0x204) & 0xFFFFFFFF
            for k, byte in enumerate(data):
                uc.mem_write(MIDI_MGR + ((head + k) & 0x1FF), bytes([byte]))
            e.w32(MIDI_MGR + 0x204, head + len(data))

    def midi_obj(self):
        return self.e.r32(MIDI_PTR) & 0xFFFFFFFF

    def table(self, ch, bi=False):
        return self.e.r32(self.midi_obj() + (0x2F4 if bi else 0x2B4) + 4 * ch) & 0xFFFFFFFF

    def words(self, values):
        """every aligned word in AXI SRAM / SDRAM equal to one of values -> {value: count}"""
        out = {}
        want = np.array(sorted(values), dtype=np.uint32)
        for base, size in ((0x24000000, 0x80000), (0xC0000000, 0x800000), (0x30000000, 0x48000)):
            m = np.frombuffer(bytes(self.uc.mem_read(base, size)), dtype="<u4")
            for k in np.nonzero(np.isin(m, want))[0]:
                if base == 0x30000000 and CCA <= base + 4 * int(k) < CCA_END:
                    continue
                out[int(m[k])] = out.get(int(m[k]), 0) + 1
        return out


def cc(ch, num, val):
    return bytes([0xB0 | ch, num, val])


def ref_of(cell):
    return cell[0] << 4 | cell[1] if isinstance(cell, tuple) else cell


def lay():
    """struct cca's layout as ccabs.c declares it (offsets from its symbols' sizes: checked below)"""
    o = {"magic": 0, "vt": 4, "zero": 4 + 26 * 4}
    o["hi"] = o["zero"] + 8 + 1
    o["sig"] = o["zero"] + 8 + 8
    o["lidx"] = o["sig"] + 37 * 4
    o["key"] = o["lidx"] + 16
    K = 88
    o["last"], o["info"], o["bseen"], o["bcnt"] = (o["key"] + 4 * K + i * K for i in range(4))
    o["K"] = K
    return o


L = lay()


def keys(u):
    raw = struct.unpack(f"<{L['K']}I", bytes(u.uc.mem_read(CCA + L["key"], 4 * L["K"])))
    return [k for k in raw if k]


def key_of(cell, pid, ch, num, ctl=False):
    if isinstance(cell, tuple):
        s = cell[0] * 4 + cell[1]
    elif cell >> 8 == 3:
        s = 16 + (cell >> 4 & 0xF)
    else:
        s = 21 + (cell >> 4 & 0xF) * 4 + (cell & 0xF)
    return 0x80000000 | ctl << 30 | s << 20 | pid << 11 | ch << 7 | num


# ---------------------------------------------------------------- 0. the bytes it relies on
check("stock's binder: target in r6 (ldrh.w r6, [sp, #0x28] @0x0804e808), cell in r5 (mov r5, r3 @0x0804e828), the "
      "lookup through vtable + 0x3c and blx r3 @0x0804e834/36 (returns to 0x0804e839); the MIDI vtable's entry 15 is "
      "FUN_0804f534; FUN_0804c6d4 builds message 0x3a and sends it through FUN_08051738",
      at(0x0804E808, 4) == bytes.fromhex("bdf82860") and at(0x0804E828, 2) == bytes.fromhex("1d46") and
      at(0x0804E834, 4) == bytes.fromhex("db6b9847") and at(0x080D0128 + 0x3C, 4) == struct.pack("<I", 0x0804F535) and
      at(0x0804C6EA, 2) == bytes.fromhex("3a21") and at(0x0804C70A, 4) == bytes.fromhex("05f015f8"))
lits = [i for i in range(0, len(FW) - 3, 4) if FW[i:i + 4] == struct.pack("<I", 0x0804F535)]
check("FUN_0804f534 is referenced only by the MIDI vtable (one literal in the image)",
      [hex(0x08040000 + i) for i in lits] == [hex(0x080D0128 + 0x3C)], [hex(0x08040000 + i) for i in lits])
nm = subprocess.run(["arm-none-eabi-nm", "-S", fwrig.ELF], capture_output=True, text=True).stdout.split("\n")
syms = {p[3]: (int(p[0], 16), int(p[1], 16)) for p in (x.split() for x in nm) if len(p) == 4}
mt = re.search(r"\n \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/ccabs\.o", open("out/cave.map").read())
CC_RANGES = [(int(mt.group(1), 16), int(mt.group(1), 16) + int(mt.group(2), 16))] if mt else []   # ccabs.o's code
check("ccabs.c is in bank 2 (its functions in 0x08100000..0x081bffff)", "cca_frame" in syms and CC_RANGES and
      all(0x08100000 <= lo < hi <= 0x081C0000 for lo, hi in CC_RANGES), CC_RANGES[:3])
room = open("src/fx/fx2_room.c").read()
check("struct cca at 0x30047c00..0x30048000 (D2's last KB): fx2_room.c's plate lines end there (RVF_D2 0x30027c00 + 4 "
      "x RVF_LINE 0x8000), wt_voice.c's copy at 0x30000000 below them",
      "#define RVF_D2      0x30027c00u" in room and "#define RVF_LINE    0x8000u" in room and
      0x30027C00 + 4 * 0x8000 == CCA and L["bcnt"] + L["K"] <= CCA_END - CCA)

# ---------------------------------------------------------------- 1. the knobs (unit N) and 2. the sound (unit H)
N = Unit(True)
H = Unit(True)
reg = N.e.r32(0x2401F4FC) & 0xFFFFFFFF
bad = []
for name, (pid, lo, hi) in {**KNOBS, **MAIN2, **ROWS, **TIME, **GRAIN, **GRAIN6}.items():
    w = struct.unpack("<7i", bytes(N.uc.mem_read(reg + pid * 0x1C, 0x1C)))
    rlo, rhi = (0, w[3] - 1) if (w[0] >> 16 & 0xFF) == 5 else (0, 1) if (w[0] >> 16 & 0xFF) == 4 else (w[4], w[5])    # (5: a list, 4: On / Off)
    if (w[0] & 0xFFFF) != pid or (rlo, rhi) != (lo, hi) or LISTS.get(pid, w[3]) != w[3]:
        bad.append((name, hex(pid), (lo, hi), (rlo, rhi)))
tg = syms.get("cca_tgts")
tb = bytes(N.uc.mem_read(tg[0], tg[1])) if tg else b""
fwt = {struct.unpack_from("<H", tb, i)[0]: struct.unpack_from("<ii", tb, i + 4) for i in range(0, len(tb), 12)}
check("every knob's range = the registry's (a list: 0 .. n - 1), and ccabs.c's table holds exactly these knobs and "
      "ranges", not bad and fwt == {i: (lo, hi) for i, lo, hi in [*KNOBS.values(), *MAIN2.values(), *ROWS.values(), *GRAIN.values()]}, (bad, fwt))
X = main_project(N.booted)
for u in (N, H):
    u.load(X)
    u.app_set((0, 3), 0x6A, 4)                         # pad (0,3) listens on MIDI channel 4 (its controllers)
    u.step(20)                                         # (one pad's MIDI In looked at a frame: its keys follow)
mo = N.midi_obj()
vt = N.e.r32(mo) & 0xFFFFFFFF
copy = [N.e.r32(vt + 4 * i) & 0xFFFFFFFF for i in range(24)]
stock = list(struct.unpack("<24I", at(MIDI_VT, 96)))
check("the MIDI object's vtable is ccabs.c's RAM copy (D2): its lookup (entry 15) cca_src, the other 23 entries and "
      "the two words before them stock's",
      vt == CCA + L["vt"] + 8 and copy[15] == syms["cca_src"][0] | 1 and copy[:15] + copy[16:] == stock[:15] + stock[16:]
      and bytes(N.uc.mem_read(vt - 8, 8)) == at(MIDI_VT - 8, 8), (hex(vt), [hex(x) for x in copy[14:17]]))
want = set()
for cell, ts in MOVED:
    for t in ts:
        want.add(key_of(cell, KNOBS[t[0]][0], t[1], t[2]))
want.add(key_of((0, 0), 0x11, 0, 75))
for cell, name, ch, num in CTLK:
    want.add(key_of(cell, KNOBS[name][0], ch, num, True))
got = set(keys(N))
check(f"the {len(want)} CC slots on the knobs above are keys (pad (0,0)'s 12 slots, the store's capacity, all of "
      "them), and (0,3)'s MIDI Vol and MIDI Pan slots (CC 7 / 10 on its channel 4); the send, "
      "Transpose, Mod Wheel, pitch bend and the slots that keep 2.6's law (Delay, Reverb, FX3, FX4, the Slicer's Start "
      "and Length) are not",
      got == want,
      (sorted(hex(k) for k in want - got), sorted(hex(k) for k in got - want)))
ZERO = CCA + L["zero"]


def engine_check(label, u, cells):
    """no word points at a moved slot's CC entries any more; the zero source is bound"""
    ents = {}
    for cell, ts in cells:
        for name, ch, num, _ in ts:
            for bi in (False, True):
                ents[u.table(ch, bi) + 8 * num] = (cell, name, bi)
    hit = u.words(set(ents) | {ZERO})
    left = sorted(f"{ents[a][0]} {ents[a][1]}{' bi' if ents[a][2] else ''}" for a in hit if a != ZERO)
    check(label, not left and hit.get(ZERO, 0) >= 10, (left, hit.get(ZERO, 0)))


engine_check("the engine: no word points at a moved slot's CC entry (0..1 or -1..1 copy) - the slots are bound to "
             "ccabs.c's zero source", N, MOVED)
mo = N.midi_obj()
z = N.s.call(N.sym["cca_src_c"], mo, 0x8000 | 62, 0x10000 << 1, 0x87)[1] & 0xFFFFFFFF
z2 = N.s.call(N.sym["cca_src_c"], mo, 0x8000 | 61, 0x10000 << 1, 0x86)[1] & 0xFFFFFFFF
z3 = N.s.call(N.sym["cca_src_c"], mo, 0x8000 | 1 << 7 | 74, (1 | 0x1 << 1), 0xC8)[1] & 0xFFFFFFFF
check("the lookup: Transpose (sequence (0,0), 0x87: no setting, no knob, its CC is the transpose itself) gets the "
      "-1..1 copy (CC 64 = no transpose, 0 = -48, 127 = +47 semitones at Amount +-100 %); Step Count (0x86) and the "
      "Slicer's Filter (-1..1 copy asked) the zero source",
      z == N.table(0, True) + 8 * 62 and z2 == ZERO and z3 == ZERO, (hex(z), hex(z2), hex(z3)))

AUDIO = [((0, 0), [t for t in PAD00] + [RES2]), ((0, 1), PAD01)]
send_ok, ctrl_same, law_bad, snd_bad, nblk = [], [], [], [], 0
ctrl0 = {d: N.setting((0, 3), KNOBS[d][0]) for d, _, _ in CTRL}


def all_ccs(v):
    out = []
    for cell, ts in MOVED:
        out += [cc(t[1], t[2], v) for t in ts]
    return out + [cc(0, 75, v), cc(0, 62, v), cc(0, 30, v)]


def kept_ccs(v):
    """the CCs of the slots that keep 2.6's law: sent to both units (both add them)"""
    return [cc(t[1], t[2], v) for _, ts in KEPT for t in ts]


def ctl_msgs(v):
    """pad (0,3)'s controllers on its channel 4: Mod Wheel, MIDI Vol, MIDI Pan, pitch bend (not in the sound's lockstep:
    stock plays pitch bend and MIDI Vol on every pad that listens there, which the hand-set unit H never gets)"""
    return [cc(3, 1, v), cc(3, 7, v), cc(3, 10, v), bytes([0xE3, 0, v])]


def expect():
    ex = {}
    for cell, ts in MOVED:
        for name, ch, num, amt in ts:
            ex[(cell, KNOBS[name][0])] = (name, ch, num, amt)
    return ex


EX = expect()
vals = [100, 0, 64, 127, 63, 1, 126] + random.Random(5).sample(range(2, 126), 5)
def mirror():
    """H's knobs set by hand to N's, in the order ccabs.c set them (its keys' order), and the send fxsend.c moved"""
    for k in keys(N):
        st, pid = k >> 20 & 0x3F, k >> 11 & 0x1FF
        ref = st >> 2 << 4 | st & 3 if st < 16 else 0x300 | (st - 16) << 4 if st < 21 else 0x100 | (st - 21) >> 2 << 4 | (st - 21) & 3
        a = N.setting(ref, pid)
        if H.setting(ref, pid) != a:
            H.app_set(ref, pid, a)
    a = N.setting((0, 3), 0xD9)
    if H.setting((0, 3), 0xD9) != a:
        H.app_set((0, 3), 0xD9, a)


def burst(v):
    """the CCs at v, 12 messages a block (stock's MIDI input takes a few dozen events a block; a controller sends ~3),
    a GUI frame after each (it moves at most 12 knobs: stock's app-to-engine ring takes 32 before the sender waits a
    millisecond, which here would run an audio block inside N's frame that H does not run), H set by hand at the same
    point"""
    m = all_ccs(v)
    H.midi(*kept_ccs(v))
    N.midi(*kept_ccs(v))
    for i in range(0, len(m), 12):
        N.midi(*m[i:i + 12])
        N.step(gui=False)
        H.step(gui=False)
        N.step()
        H.step()
        mirror()


kept0 = {(cell, n_): N.setting(ref_of(cell), KEEP[n_]) for cell, ts in KEPT for n_, *_ in ts}
for v in vals:
    burst(v)
    N.step(2)
    H.step(2)
    if N.s.blocks != H.s.blocks:
        snd_bad.append(("blocks", v, N.s.blocks, H.s.blocks))
    for (cell, pid), (name, ch, num, amt) in EX.items():
        have = N.setting(ref_of(cell), pid)
        want_v = law(pid, v, amt < 0)
        if have != want_v:
            law_bad.append((v, cell, name, have, want_v))
    send = N.setting((0, 3), 0xD9)
    if send != (v * 1000 + 63) // 127:
        send_ok.append((v, send))
    # the sound: the same notes on both
    for u in (N, H):
        for cell, _ in AUDIO:
            u.s.pad_msg(0x42, *cell, 60, 110)
    for k in range(8):
        N.step()
        H.step()
        nblk += 1
        if N.s.out() != H.s.out():
            snd_bad.append((v, k))
    for u in (N, H):
        for cell, _ in AUDIO:
            u.s.pad_msg(0x43, *cell, 60, 0)
    N.step(3)
    H.step(3)
check(f"every moved knob's setting is the law's value for CC {vals} (bottom / centre / top, a negative Amount "
      "reversed, Pitch in whole semitones; Res: the last-moved of its two CCs)", not law_bad, law_bad[:6])
check("the FX 1 send's CC: the fader at round(cc x 1000 / 127), as fxsend.c moves it (2.6)", not send_ok, send_ok[:4])
ctl_law = []
for v in (100, 0, 127, 64):
    N.midi(*ctl_msgs(v))
    N.step(3)
    now = {d: N.setting((0, 3), KNOBS[d][0]) for d, _, _ in CTRL}
    if (now["res"], now["pitch"]) != (ctrl0["res"], ctrl0["pitch"]):
        ctrl_same.append((v, now))
    if (now["gaindb"], now["panpos"]) != (law(0x04, v, 0), law(0x62, v, 0)):
        ctl_law.append((v, now["gaindb"], now["panpos"]))
check("Mod Wheel and pitch bend slots (pad (0,3), channel 4): no knob moves (modulations, as 2.6)", not ctrl_same,
      ctrl_same[:3])
check("MIDI Vol and MIDI Pan slots (pad (0,3), channel 4): CC 7 / CC 10 move Level / Pan by the law (CC 0 the bottom, "
      "64 the centre: 0 dB, 0; 127 the top)", not ctl_law, ctl_law)
def pads0(u):
    """pad 0's Sample part, by the engine's own stages (ccvis.c engine_pad0)"""
    p = u.e.r32(0x2400A9C0 + 0x9A74) + 0x12810
    for _ in range(4):
        p = (u.e.r32(p) & 0xFFFFFFFF) + 0x10
    return p - 0x10


P03 = pads0(N) + 12 * 0x1390                          # (0,3): column 3, row 0
SRCS03 = {P03 + 0x12C, P03 + 0x134}                    # its MIDI Vol / MIDI Pan sources (the floats at + 0x130 / 0x138)


def holders(u, lo, n, vals):
    m = np.frombuffer(bytes(u.uc.mem_read(lo, n)), dtype="<u4")
    return [hex(lo + 4 * int(k)) for k in np.nonzero(np.isin(m, np.array(sorted(vals), dtype=np.uint32)))[0]]


h_pad = holders(N, P03 - 0xDC0, 0xDC0 + 0x1390, SRCS03)
h_pad_h = holders(H, pads0(H) + 12 * 0x1390 - 0xDC0, 0xDC0 + 0x1390, {a_ - P03 + pads0(H) + 12 * 0x1390 for a_ in SRCS03})
N.s.pad_msg(0x42, 0, 3, 60, 110)
N.step(2, gui=False)
v03 = N.e.r32(P03 + 0x2C) & 0xFFFFFFFF                 # the note's voice
h_voice = holders(N, v03, 0x540, SRCS03) if 0x24000000 <= v03 < 0x24080000 or 0xC0000000 <= v03 < 0xC4000000 else ["no voice"]
N.s.pad_msg(0x43, 0, 3, 60, 0)
N.step(3)
check("the engine: pad (0,3) (both parts) and the voice of its next note hold no MIDI Vol / MIDI Pan source (its setup "
      "bound none for those slots: no double add; Level and Pan are the knobs); unit H too",
      not h_pad and not h_voice and not h_pad_h, (h_pad, h_voice, h_pad_h))
kept_moved = [(cell, n_, N.setting(ref_of(cell), KEEP[n_]), kept0[(cell, n_)]) for cell, ts in KEPT for n_, *_ in ts
              if N.setting(ref_of(cell), KEEP[n_]) != kept0[(cell, n_)]]
kents = {}
for cell, ts in KEPT[:2] + KEPT[4:]:
    for n_, ch, num, _ in ts:
        kents[N.table(ch, False) + 8 * num] = (cell, n_)
khit = N.words(set(kents))
check("the Delay / Reverb / FX3 / FX4 knobs (the owner, 27 Dec) and the Slicer pad's Start / Length keep 2.6's CC law: "
      "after every CC value none of them moved, and the Delay's, the Reverb's and the Slicer's Start / Length slots are "
      "still bound to their CC entries (the engine adds them, as 2.6)",
      not kept_moved and len(khit) == len(kents), (kept_moved[:4], sorted(f"{c} {n}" for a, (c, n) in kents.items()
                                                                      if a not in khit)))
check(f"the sound: notes on the Sample and the Slicer pad after each CC value, {nblk} output blocks equal byte for byte "
      "to a unit whose knobs were set by hand to the same values (no double add)", not snd_bad and nblk >= 90,
      snd_bad[:4])
# two CCs on one knob: the last moved wins
N.midi(cc(0, 71, 10))
N.step(2)
r1 = N.setting((0, 0), 0x11)
N.midi(cc(0, 75, 120))
N.step(2)
r2 = N.setting((0, 0), 0x11)
N.midi(cc(0, 71, 30))
N.step(2)
r3 = N.setting((0, 0), 0x11)
check("Res's two CCs: each move sets the knob, the last moved wins (CC71 10, CC75 120, CC71 30)",
      (r1, r2, r3) == (law(0x11, 10, 0), law(0x11, 120, 0), law(0x11, 30, 0)), (r1, r2, r3))

# ---------------------------------------------------------------- 3. takeover
N.app_set((0, 0), 0xC8, 300)
N.step(3)
h1 = N.setting((0, 0), 0xC8)
N.midi(cc(0, 74, 90))
N.step(2)
h2 = N.setting((0, 0), 0xC8)
check("a hand turn holds until the CC moves, then the knob jumps to the controller", (h1, h2) == (300, law(0xC8, 90, 0)),
      (h1, h2))
N.midi(cc(0, 74, 100), cc(0, 29, 0))
N.step(2)
N.app_set((0, 0), 0xC8, -200)
N.app_set((0, 0), 0x04, -6000)
N.step(2)
N.load(X)
f1, l1 = N.setting((0, 0), 0xC8), N.setting((0, 0), 0x04)
check("a load with the controllers already moved (CC74 at 100, CC29 sent at 0): at the bind Filter takes CC74's value "
      "and Level the bottom (a CC sent at 0: -1 in the -1..1 copy; one never sent leaves the knob as the project has it)",
      f1 == law(0xC8, 100, 0) and l1 == law(0x04, 0, 0), (f1, l1))
engine_check("... and after the load no word points at a moved slot's CC entry", N, MOVED)

# ---------------------------------------------------------------- 2b. a slot gone without a command; MIDI In followed
st00 = N.store((0, 0))
sl00 = N.e.r32(st00 + 0x10) & 0xFFFFFFFF
nsl = struct.unpack("<H", bytes(N.uc.mem_read(st00 + 0x14, 2)))[0]
j = next(i for i in range(nsl) if struct.unpack_from("<iHH", bytes(N.uc.mem_read(sl00 + 12 * i, 8)))[2] == 0x3C)
N.uc.mem_write(sl00 + 12 * j + 4, struct.pack("<H", 5))   # Attack's CC23 slot now says LFO 2, no slot command sent
a0 = N.setting((0, 0), 0x3C)
N.midi(cc(0, 23, 11))
N.step(4)
gone = key_of((0, 0), 0x3C, 0, 23) not in set(keys(N))
check("a CC slot turned into another source without a slot command (a paste, a Clear): its CC moves no knob, its key "
      "goes", N.setting((0, 0), 0x3C) == a0 and gone, (a0, N.setting((0, 0), 0x3C), gone))
N.app_set((0, 3), 0x6A, 5)
N.step(20)
l0 = N.setting((0, 3), 0x04)
N.midi(cc(3, 7, 90))
N.step(3)
l1 = N.setting((0, 3), 0x04)
N.midi(cc(4, 7, 90))
N.step(3)
l2 = N.setting((0, 3), 0x04)
kk5 = set(keys(N))
N.app_set((0, 3), 0x6A, 0)
N.step(20)
kk0 = set(keys(N))
N.midi(cc(4, 7, 20))
N.step(3)
l3 = N.setting((0, 3), 0x04)
check("the MIDI In followed: (0,3) on channel 5 - channel 4's CC 7 moves nothing, channel 5's moves Level; on None its "
      "MIDI Vol / Pan keys go and CC 7 moves nothing",
      l1 == l0 and l2 == law(0x04, 90, 0) and key_of((0, 3), 0x04, 4, 7, True) in kk5 and
      not any(k >> 30 & 1 and k >> 20 & 0x3F == 3 for k in kk0) and l3 == l2, (l0, l1, l2, l3))

# ---------------------------------------------------------------- 6. CPU (unit N)
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
dec = {}
cnt = {"cca": 0, "all": 0}


def hb(uc, a, sz, _):
    k = (a, sz)
    n = dec.get(k)
    if n is None:
        n = dec[k] = sum(1 for _ in md.disasm_lite(bytes(uc.mem_read(a, sz)), a))
    cnt["all"] += n
    if any(lo <= a < hi for lo, hi in CC_RANGES):
        cnt["cca"] += n


def frames(u, n, moves=None):
    """GUI frames: [(ccabs.c instructions, all instructions)]; audio blocks: ccabs.c instructions"""
    h = u.uc.hook_add(UC_HOOK_BLOCK, hb)
    u.uc.ctl_flush_tb()                                # blocks translated before the hook get it too
    out, aud = [], 0
    try:
        for k in range(n):
            if moves:
                u.midi(*moves(k))
            cnt["cca"] = cnt["all"] = 0
            u.uc.reg_write(UC_ARM_REG_FPSCR, u.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            assert u.s.audio_block()
            aud += cnt["cca"]
            assert u.s.disk_step()
            cnt["cca"] = cnt["all"] = 0
            assert u.s.gui_frame(), u.s.b.crashes
            out.append((cnt["cca"], cnt["all"]))
    finally:
        u.uc.hook_del(h)
    return out, aud


def cpu_project(n):
    pads, k = {}, 0
    names = [nm_ for nm_ in ("gaindb", "dualfilcutoff", "pitch", "res", "panpos", "envattack", "envdecay", "envrel",
                             "lforate", "lfoamount")]
    for p in range(16):
        mods = []
        while len(mods) < 10 and k < n:
            mods.append(slot(names[len(mods)], "midicc", 1000, 2, k))
            k += 1
        if mods:
            pads[(p >> 2, p & 3)] = ("a.wav", "", mods)
    return project(N.booted, pads)


cpu = {}
for n in (0, 6, 10, 30):
    N.load(cpu_project(n), 120)
    q, aud = frames(N, 37)
    cpu[n] = (max(c for c, _ in q), sum(c for c, _ in q) // len(q), aud, len(keys(N)))
quiet_all = sum(a for _, a in frames(N, 6)[0]) // 6
mv, aud_mv = frames(N, 4, lambda k: [cc(2, i, 20 + 10 * k) for i in range(10)])
print(f"  CPU ccabs.c per GUI frame (max / mean over a whole pass) by CC slots: "
      + ", ".join(f"{n}: {m} / {a} (keys {kk})" for n, (m, a, _, kk) in cpu.items()))
print(f"  CPU a frame with 10 CC moves: ccabs.c {[c for c, _ in mv]}, the whole frame {[a for _, a in mv]} against "
      f"{quiet_all} quiet (stock's set path and the redraws of a knob turn)")
check("CPU: ccabs.c per quiet GUI frame at most 90 + 30 per key (one pad's MIDI In, then a load, a convert and two "
      "compares a key; no store read on a quiet frame: 32 keys 1,050); its audio-side cost 0 in blocks without a bind",
      all(m <= 90 + 30 * kk for m, _, _, kk in cpu.values()) and all(a == 0 for _, _, a, _ in cpu.values()),
      cpu)
check("CPU: a frame with 10 CC moves: ccabs.c at most 4,000 instructions (10 set paths' calls), the whole frame at "
      "most 400,000 above a quiet one", all(c <= 4000 for c, _ in mv[1:]) and
      all(a - quiet_all <= 400_000 for _, a in mv[1:]), mv)

# ---------------------------------------------------------------- 4. a full table (unit N)
names12 = ["gaindb", "dualfilcutoff", "pitch", "res", "panpos", "envattack", "envdecay", "envrel", "lforate",
           "lfoamount", "grainreadspeed", "res"]
pads, full = {}, []
for p in range(8):
    ms = []
    for i, nm_ in enumerate(names12):
        ch, num = 3 + (p >> 1), (p & 1) * 60 + i
        ms.append(slot(nm_, "midicc", 1000, ch, num, 1 if i == 11 else 0))
        full.append(((p >> 2, p & 3), nm_, ch, num))
    pads[(p >> 2, p & 3)] = ("a.wav", "", ms)
N.load(project(N.booted, pads), 140)
kk = set(keys(N))
before = {(c, nm_): N.setting(c, KNOBS[nm_][0]) for c, nm_, _, _ in full}
m_ = [cc(ch, num, 99) for _, _, ch, num in full]
for i in range(0, len(m_), 12):
    N.midi(*m_[i:i + 12])
    N.step(gui=False)
N.step(3)
dead, dbl, mo = [], [], N.midi_obj()
keyed_knobs = {(c, KNOBS[nm_][0]) for c, nm_, ch, num in full if key_of(c, KNOBS[nm_][0], ch, num) in kk}
for c, nm_, ch, num in full:
    pid = KNOBS[nm_][0]
    k, have = key_of(c, pid, ch, num), N.setting(c, pid)
    if k in kk and have != law(pid, 99, 0):
        dead.append(("key, knob not moved", c, nm_, have))
    if k not in kk and (c, pid) not in keyed_knobs and have != before[(c, nm_)]:
        dbl.append(("not a key, knob moved", c, nm_, have))
lk = []
for c, nm_, ch, num in full:                           # the lookup as the binder asks it (after the knob checks:
    pid = KNOBS[nm_][0]                                # a key's count moves)
    got = N.s.call(N.sym["cca_src_c"], mo, 0x8000 | ch << 7 | num, (c[0] << 8 | c[1]) << 1 | (pid in (0x5C, 0xC8)), pid)[1]
    lk.append((key_of(c, pid, ch, num) in kk, got & 0xFFFFFFFF, N.table(ch, pid in (0x5C, 0xC8)) + 8 * num, (c, nm_)))
bad_lk = [(c, a, hex(g)) for a, g, t, c in lk if g != (ZERO if a else t)]
fullk = {key_of(c, KNOBS[nm_][0], ch, num) for c, nm_, ch, num in full}
others = {k for k in kk if k not in fullk}            # (FX4's: stock's loader leaves row 4's slots, no load empties them)
check(f"a full table: 96 CC slots, {len(kk)} keys (the table's 88; {len(others)} of them FX4's, whose slots no load "
      "empties): a key's knob moves and its lookup is the zero source; every other slot's lookup is stock's CC entry "
      "and its knob stays (none dead, none doubled)",
      len(kk) == 88 and not dead and not dbl and not bad_lk and sum(a for a, *_ in lk) == 88 - len(others),
      (len(kk), len(others), dead[:3], dbl[:3], bad_lk[:3]))
print(f"  unit N: {N.s.b.crashes or 'no crash'}, {time.time() - t0:.0f} s")
crash_n = N.s.b.crashes
del N, H

# ---------------------------------------------------------------- 5. warm reset + power-on load (unit W)
stale = {}


def stale_d2(u):
    img = bytearray(CCA_END - CCA)
    struct.pack_into("<I", img, 0, 0x43434142)
    for i in range(26):
        struct.pack_into("<I", img, 4 + 4 * i, 0x0BADF00D + i)
    struct.pack_into("<B", img, L["hi"], 88)
    for i in range(88):
        struct.pack_into("<I", img, L["key"] + 4 * i, 0x80000000 | i << 11 | 0x4A)
    u.uc.mem_write(CCA, bytes(img))
    stale["img"] = bytes(img)


W = Unit(True, held=True, pre=stale_d2)
mo = W.midi_obj()
check("warm reset, held off: D2 holds the stale state, the MIDI object stock's vtable",
      bytes(W.uc.mem_read(CCA, CCA_END - CCA)) == stale["img"] and W.e.r32(mo) & 0xFFFFFFFF == MIDI_VT)
W.load(main_project(W.booted))
W.midi(cc(0, 74, 100), cc(0, 71, 110))                 # (the first MIDI after the boot's settle is not taken yet)
W.step(3)
ents = {W.table(0, bi) + 8 * num: num for bi in (False, True) for num in (74, 71)}
pre_hit = W.words(set(ents))
f0 = W.setting((0, 0), 0xC8)
check("power-on load before the swap: the slots bound to the CC table (2.6's sum), the knobs not moved",
      len(pre_hit) >= 2 and f0 == 0, (pre_hit, f0))
W.hold(False)
W.step(60)
mo = W.midi_obj()
f1, r1 = W.setting((0, 0), 0xC8), W.setting((0, 0), 0x11)
check("then the swap: the copy rebuilt (the object on it, magic, stock's entries), the stale keys gone, every moved "
      "slot a key", W.e.r32(mo) & 0xFFFFFFFF == CCA + L["vt"] + 8 and
      [W.e.r32(CCA + L["vt"] + 4 * i) & 0xFFFFFFFF for i in range(26)][:15] == list(struct.unpack("<15I", at(MIDI_VT - 8, 60)))
      and set(keys(W)) == {k for k in want if not k >> 30 & 1}, (hex(W.e.r32(mo) & 0xFFFFFFFF), len(keys(W))))
engine_check("... bound again: no word points at a moved slot's CC entry (no double add)", W, MOVED)
check("... the knobs at the controllers' values (Filter CC74 100, Res CC71 110), no crash",
      (f1, r1) == (law(0xC8, 100, 0), law(0x11, 110, 0)) and not W.s.b.crashes, (f1, r1, W.s.b.crashes))
W2 = Unit(True, pre=lambda u: u.uc.mem_write(CCA, b"\xa5" * (CCA_END - CCA)))
W2.step(40)                                            # (past the boot's two looks at every store)
idle, _ = frames(W2, 20)
check(f"CPU: no CC slot on these knobs (a fresh boot): ccabs.c at most 60 instructions a GUI frame "
      f"({max(c for c, _ in idle)}: the MIDI object's vtable, one pad's MIDI In, a few bytes)",
      max(c for c, _ in idle) <= 60 and keys(W2) == [], (idle[:4], keys(W2)))
W2.load(main_project(W2.booted))
W2.midi(cc(0, 74, 100))
W2.step(3)
check("warm reset with garbage in D2's block: rebuilt at the first frame, a CC moves its knob, no crash",
      W2.setting((0, 0), 0xC8) == law(0xC8, 100, 0) and W2.e.r32(W2.midi_obj()) & 0xFFFFFFFF == CCA + L["vt"] + 8 and
      not W2.s.b.crashes, (W2.setting((0, 0), 0xC8), W2.s.b.crashes))
del W, W2

# ---------------------------------------------------------------- 7. bank 2 erased (unit Z)
Z = Unit(False)
ran = []
for lo, hi in CC_RANGES:
    Z.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: ran.append(a), begin=lo, end=hi - 1)
Z.load(main_project(Z.booted))
z_before = [(cell, t[0], Z.setting(ref_of(cell), KNOBS[t[0]][0])) for cell, ts in MOVED for t in ts]
m_ = all_ccs(100)
for i in range(0, len(m_), 12):
    Z.midi(*m_[i:i + 12])
    Z.step(gui=False)
Z.step(3)
mo = Z.midi_obj()
ents = {}
for cell, ts in [m for m in MOVED if m[0] not in ((0, 2), (1, 0), 0x330, 0x340)]:
    for name, ch, num, _ in ts:
        ents[Z.table(ch, KNOBS[name][0] in (0x5C, 0xC8)) + 8 * num] = (cell, name)
hit = Z.words(set(ents))
missing = sorted(f"{c} {n}" for a, (c, n) in ents.items() if a not in hit and c != 0x100)
moved = [(cell, n, v) for cell, n, v in z_before if Z.setting(ref_of(cell), KNOBS[n][0]) != v]
check("bank 2 erased: the MIDI object keeps stock's vtable, no ccabs.c instruction runs, the CC slots are bound to "
      "the CC table (2.6's sum: Filter / Pitch the -1..1 copy), no knob moves",
      Z.e.r32(mo) & 0xFFFFFFFF == MIDI_VT and not ran and not missing and not moved and not Z.s.b.crashes,
      (hex(Z.e.r32(mo) & 0xFFFFFFFF), len(ran), missing[:4], moved[:4]))
crash_z = Z.s.b.crashes
del Z

# ---------------------------------------------------------------- 8. Start, Length, Loop Start, Loop End
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_SP)                                        # noqa: E402
PINT = {0x8F: 0xF8, 0x90: 0x104, 0x91: 0xFC, 0x92: 0x100}   # their ints of the engine's pad (class A; event 0x39)
BIG = 6_100_000                                             # frames: over a minute at 96 kHz
WAVS.update({"one.wav": fwrig.wav16(1, seed=4), "seven.wav": fwrig.wav16(7, seed=5), "big.wav": fwrig.wav16(BIG, ch=1, seed=6),
             "m1.wav": fwrig.wav16(24000, seed=7), "m2.wav": fwrig.wav16(24000, seed=8)})
PNAME = {0x8F: "samstart", 0x90: "samlen", 0x91: "loopstart", 0x92: "loopend"}


def pos_slots(base, amts=(1000, 1000, 1000, 1000), order=(0x8F, 0x90, 0x91, 0x92), ch=5):
    """a CC slot on each of the four: CC base .. base + 3 (Start, Length, Loop Start, Loop End), channel ch + 1"""
    return [cslot((PNAME[t], ch, base + t - 0x8F, amts[t - 0x8F])) for t in order]


def cell_params(xml, cell, **kw):
    """params of a pad's cell replaced (or added)"""
    x = xml.decode()
    m = re.search(rf'<cell row="{cell[0]}" column="{cell[1]}" layer="0"[^\n]*\n *<params ([^\n]*)/>', x)
    prm = m.group(1)
    for k, v in kw.items():
        prm, n = re.subn(rf'(?<![\w]){k}="[^"]*"', f'{k}="{v}"', prm)
        prm = prm if n else f'{k}="{v}" ' + prm
    return x.replace(m.group(0), m.group(0).replace(m.group(1), prm)).encode()


def ints(u, cell):
    p = pads0(u) + (cell[1] * 4 + cell[0]) * 0x1390
    return {t: u.e.r32(p + o) for t, o in PINT.items()}


def four(u, cell):
    return {t: u.setting(cell, t) for t in PINT}


def tcall(u, fn, *args):
    """fn on the GUI task's own stack below its frame, the other tasks run when it waits (test_liverec_snd.py)"""
    s, uc = u.s, u.uc
    saved = uc.context_save()
    uc.context_restore(s.tasks["gui"]["ctx"])
    for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(reg, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
    uc.reg_write(UC_ARM_REG_LR, fwrig.RET | 1)
    pc, skip = fn, False
    for _ in range(3000):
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
    assert pc == fwrig.RET, (hex(fn), hex(pc), s.b.crashes)
    uc.context_restore(saved)


def poskeys(cell, base, ch=5, order=PINT):
    return {key_of(cell, t, ch, base + t - 0x8F) for t in order}


P, Q = Unit(True), Unit(True)
ORD2 = (0x92, 0x8F, 0x91, 0x90)                            # (1,0)'s slots: Loop End's before Loop Start's
PX = project(P.booted, {(0, 0): ("a.wav", "", pos_slots(20)), (0, 1): ("seven.wav", "", pos_slots(24, (1000, -1000, 300, 1000))),
                        (0, 2): ("big.wav", "", pos_slots(28)), (0, 3): ("one.wav", "", pos_slots(32)),
                        (1, 0): ("b.wav", "", pos_slots(36, (1000, 1000, -1000, -1000), ORD2)),
                        (1, 1): ("b.wav", "", pos_slots(40, (1000, -400, 700, 1000)))})
FRM = {(0, 0): 48000, (0, 1): 7, (0, 2): BIG, (0, 3): 1, (1, 0): 96000, (1, 1): 96000}
GR = (1, 1)                                                # the Granular pad
AMT = {(0, 1): (1, -1, 1, 1), (1, 0): (1, 1, -1, -1), GR: (1, -1, 1, 1)}
BASE = {c: 20 + 4 * i for i, c in enumerate(FRM)}
for c in FRM:
    PX = cell_params(PX, c, loopmode=1, loopmodes=1)       # (loopmodes: the loop on)
PX = cell_params(PX, GR, cellmode=3)
for u in (P, Q):
    u.load(PX, 120)
    u.step(20)
have = {c: P.e.r32(P.store(c) + 0x20) for c in FRM}
check(f"8. the samples in ({list(FRM.values())} frames, looped): a CC slot on Start, Length, Loop Start and Loop End of "
      "each pad (five Sample pads, a Granular one) is a key",
      have == FRM and P.setting(GR, 0x8B) == 3 and all(poskeys(c, BASE[c]) <= set(keys(P)) for c in FRM),
      (have, [c for c in FRM if not poskeys(c, BASE[c]) <= set(keys(P))]))
def pcc(cell, vals):
    """{setting: CC value} -> the messages of cell's CCs"""
    return [cc(5, BASE[cell] + t - 0x8F, v) for t, v in vals.items()]


def plaw(cell, t, v):
    return law(t, v, AMT.get(cell, (1,) * 4)[t - 0x8F] < 0, FRM[cell])


def wantv(cell, v):
    """the four at one CC value: Loop End stops at Loop Start"""
    w = {t: plaw(cell, t, v) for t in PINT}
    w[0x92] = max(w[0x92], w[0x91])
    return w


# the sound: held looped notes, the four moved under them (first: the two units' histories the same, the streams'
# buffers with them)
rnd = random.Random(7)
P.midi(*pcc((0, 0), {0x8F: 10, 0x90: 120, 0x91: 20, 0x92: 110}), *pcc((1, 0), {0x8F: 5, 0x90: 127, 0x91: 110, 0x92: 15}),
       *pcc(GR, {0x8F: 15, 0x90: 9, 0x91: 25, 0x92: 100}))
HELD = ((0, 0), (1, 0), GR)


def follow():
    """Q's knobs by hand to P's, in the same frame (the loop's points in ccabs.c's order)"""
    for c in HELD:
        a, b = four(P, c), four(Q, c)
        up = a[0x92] > b[0x92]
        for t in ((0x8F, 0x90, 0x92, 0x91) if up else (0x8F, 0x90, 0x91, 0x92)):
            if a[t] != b[t]:
                Q.app_set(c, t, a[t])


def lock(n, notes=(), moves=None):
    bad = []
    for k in range(n):
        for typ, c, note in (notes if k == 0 else ()):
            for u in (P, Q):
                u.s.pad_msg(typ, *c, note, 110 if typ == 0x42 else 0)
        if moves and k % 3 == 0:
            P.midi(*moves())
        P.step()
        Q.step()
        follow()
        a, b = P.s.out(), Q.s.out()
        snd["blocks"] += 1
        snd["loud"] += any(a)
        if a != b:
            bad.append(snd["blocks"])
            snd.setdefault("first", (k, [(four(P, c), ints(P, c), ints(Q, c)) for c in HELD]))
    return bad


snd = {"blocks": 0, "loud": 0}
diff = lock(6)
ON = [(0x42, (0, 0), 60), (0x42, (0, 0), 67), (0x42, (1, 0), 55), (0x42, GR, 60)]


def moves():
    c = rnd.choice(HELD)
    t = rnd.sample(sorted(PINT), rnd.choice((1, 2, 4)))
    return pcc(c, {k: rnd.randrange(8, 120) for k in t})


diff += lock(24, ON)
diff += lock(150, moves=moves)                             # under the held notes
for _ in range(4):
    diff += lock(20, ON, moves)                            # notes started from the moved points
diff += lock(20, [(0x43, c, n) for _, c, n in ON], moves)
check(f"the sound: the four moved by CCs every 3rd block under held, looped notes, and notes started meanwhile: "
      f"{snd['blocks']} blocks ({snd['loud']} not silent) byte for byte a unit whose knobs were set by hand in the same "
      "frames", not diff and snd["loud"] > 150, (diff[:6], snd))


# the Granular pad alone: its mode changed on both units, notes and CCs after each; then what each of the four does to it
def mode(v, cell, u):
    """Pad Mode picked in its list: v as stored, 0 Sample, 1 Clip, 2 Slicer, 3 Granular (its place 4: ChopShop is 3)"""
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x6E, 0, TAG_MSG, ref_of(cell), 0, 0x8B, v + (v > 2), 0))
    tcall(u, 0x080A1718, APP, SCRATCH + 0x7C0)
    if v in (0, 3):                                        # (stock's mode change turns the loop off: on again)
        u.app_set(cell, 0x8D, 1)
        u.app_set(cell, 0x8E, 1)


GON, GOFF = [(0x42, GR, 60), (0x42, GR, 67)], [(0x43, GR, 60), (0x43, GR, 67)]
gm, snd = [], {"blocks": 0, "loud": 0}
diff = lock(60, [(0x43, c, n) for _, c, n in ON])
for v in (3, 0, 3, 2, 3, 2, 0, 3):
    for u in (P, Q):
        mode(v, GR, u)
    if v == 2:                                             # (Slicer: 2.6's sum, P's CC alone: test 8's other pads)
        lock(30)
        a_ = four(P, GR)
        P.midi(*pcc(GR, {t: 90 for t in PINT}))
        lock(10)
        gm.append((v, P.setting(GR, 0x8B) == 2 and not poskeys(GR, BASE[GR]) & set(keys(P)) and four(P, GR) == a_))
        continue
    diff += lock(45)
    d0, l0 = len(diff), snd["loud"]
    diff += lock(30, GON, lambda: pcc(GR, {t: rnd.randrange(8, 120) for t in rnd.sample(sorted(PINT), 2)}))
    diff += lock(45, GOFF)
    gm.append((v, P.setting(GR, 0x8B) == v and poskeys(GR, BASE[GR]) <= set(keys(P)) and len(diff) == d0 and snd["loud"] - l0 >= 25))
check(f"the Granular pad alone, its mode Granular / Sample / Slicer in every order (0: Sample, 3: Granular, 2: Slicer): "
      f"{snd['blocks']} blocks ({snd['loud']} not silent) of notes and CCs in the first two byte for byte the hand-set "
      "unit's; Slicer: no key, no knob moved", not diff and all(x[1] for x in gm) and P.setting(GR, 0x8D) == 1, (diff[:6], gm, snd.get("first")))
ear = {}
MID = {0x8F: 20, 0x90: 60, 0x91: 16, 0x92: 24}             # (Amounts +, -, +, +; Loop End 3,000 frames past Start: soon played)
BY = {0x8F: 19, 0x90: -2, 0x91: -12, 0x92: 19}
for t in (None, 0x8F, 0x90, 0x91, 0x92):                   # None: nothing moved (the ear's own check: equal)
    m_ = {**MID, 0x90: 124} if t == 0x90 else MID          # (Length's turn: a short one, the loop off: with it on the
    for u in (P, Q):                                       # notes go round in it and never reach the end)
        u.app_set(GR, 0x8D, int(t != 0x90))
        u.app_set(GR, 0x8E, int(t != 0x90))
    P.midi(*pcc(GR, m_))
    lock(60, GOFF)
    lock(20, GON)                                          # (a note to clear the last one's sound and stream buffers)
    lock(160, GOFF)
    same = lock(20, GON) + lock(60, GOFF)
    if t:
        P.midi(*pcc(GR, {t: m_[t] + BY[t]}))
    P.step(2)
    Q.step(2)                                              # (Q's knob stays where it was)
    n = 0
    for k in range(110):
        for u in (P, Q):
            for typ, c, note in (GON if k == 0 else ()):
                u.s.pad_msg(typ, *c, note, 110)
            u.step()
        n += P.s.out() != Q.s.out()
    ear[t] = (len(same), n, [k for k in PINT if ints(P, GR)[k] != ints(Q, GR)[k]])
check(f"...and it plays all four: each moved alone by its CC changes the sound of its notes (blocks of 110 that differ from the unit "
      f"whose knob stayed (the loop on; off for Length): { {PNAME.get(t, 'none moved'): x[1] for t, x in ear.items()} }; the engine's int moved: that one)",
      all(x[0] == 0 and (x[1] > 5 if t else x[1] == 0) and x[2] == ([t] if t else []) for t, x in ear.items()), ear)
del Q
# the knobs' own range, by hand (unit K, no CC slot; the Waveform screen: its message handler, vtable + 0x34)
K = Unit(True)
K.load(cell_params(project(K.booted, {(0, 0): ("a.wav", "", [])}), (0, 0), loopmode=1))
K.uc.mem_write(APP + 0x10, struct.pack("<IHHHH", TAG_REF, 0, 0, 0, 0)[:6])
K.uc.mem_write(APP + 0x28, struct.pack("<H", 0))
K.s.call(0x0809EAEC, APP, 6, 0, 0)
K.step(4)
gui_ = K.e.r32(0x24002E6C) & 0xFFFFFFFF
vw = K.e.r32(gui_ + 0x2B4) & 0xFFFFFFFF
wave = K.e.r32(vw) & 0xFFFFFFFF
hnd = K.e.r32(wave + 0x34) & 0xFFFFFFFE


def hand(k, sign):
    """knob k (0 Start, 1 Loop Start, 2 Length, 3 Loop End) turned until it stops -> its setting"""
    t, last = (0x8F, 0x91, 0x90, 0x92)[k], None
    for _ in range(40):
        K.uc.mem_write(vw + 0x3740, b"\x01")               # (the corner knobs take the encoders)
        K.uc.mem_write(SCRATCH + 0xA00, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, 0, 0, k, 0, sign * 12000, 0) + bytes(12))
        assert K.s.call(hnd, vw, SCRATCH + 0xA00)[0], K.s.b.crashes
        K.step(1)
        now = K.setting((0, 0), t)
        if now == last:
            return now
        last = now


ends = {}
for k, t in ((0, 0x8F), (2, 0x90), (1, 0x91), (3, 0x92)):  # Loop Start down again before Loop End goes down
    ends[t] = (hand(k, 1), hand(k, -1))
for t, v in ((0x92, 30000), (0x91, 10000)):
    K.app_set((0, 0), t, v)
K.step(3)
stop = (hand(1, 1), hand(1, -1))                           # Loop Start up to Loop End (30000), back to 0
K.app_set((0, 0), 0x91, 10000)
K.step(3)
stop += (hand(3, -1),)                                     # Loop End down to Loop Start (10000)
check(f"the knobs' own range: turned by hand on the Waveform screen to both ends {ends}; Loop Start stops at Loop End, "
      f"Loop End at Loop Start {stop}", wave == 0x080F0004 and all(v == (48000, 0) for v in ends.values()) and
      stop == (30000, 0, 10000), (hex(wave), ends, stop))
del K


pos_bad = []
for v in (64, 0, 1, 63, 64, 65, 126, 127, 0, 127):
    P.midi(*[m for c in FRM for m in pcc(c, {t: v for t in PINT})])
    P.step(3)
    for c in FRM:
        if four(P, c) != ints(P, c) or four(P, c) != wantv(c, v):
            pos_bad.append((v, c, four(P, c), ints(P, c), wantv(c, v)))
check("CC 0 / 1 / 63 / 64 / 65 / 126 / 127: Start, Length, Loop Start and Loop End at the exact frame (0; the middle at "
      "64; the frames at 127; a negative Amount reversed; its size no matter) on 1, 7, 48,000, 96,000 and 6,100,000 "
      "frames and on the Granular pad, the engine's ints the settings", not pos_bad, pos_bad[:3])
edges = {c: [plaw(c, 0x8F, v) for v in (0, 64, 127)] for c in FRM}
check(f"... the ends: Start at CC 0 / 64 / 127 = {edges}", all(e == [0, FRM[c] >> 1, FRM[c]] for c, e in edges.items()), edges)
# the map at its largest: the app's record says 2^31 - 1 frames (0x20: u64), Start and Length moved, then put back
st02 = P.store((0, 2))
P.uc.mem_write(st02 + 0x20, struct.pack("<Q", 0x7FFFFFFF))
P.midi(*pcc((0, 2), {0x8F: 5, 0x90: 5}))                   # (a move each, first)
P.step(2)
top_bad = []
for v in range(128):
    P.midi(*pcc((0, 2), {0x8F: v, 0x90: 127 - v}))
    P.step()
    w = (law(0x8F, v, 0, 0x7FFFFFFF), law(0x90, 127 - v, 0, 0x7FFFFFFF))
    if (P.setting((0, 2), 0x8F), P.setting((0, 2), 0x90)) != w:
        top_bad.append((v, P.setting((0, 2), 0x8F), P.setting((0, 2), 0x90), w))
P.uc.mem_write(st02 + 0x20, struct.pack("<Q", BIG))
P.midi(*pcc((0, 2), {0x8F: 1, 0x90: 126}))
P.step(3)
check("a sample of 2^31 - 1 frames: every CC 0..127 at the exact frame (no 32-bit overflow)", not top_bad, top_bad[:3])
# the loop's two points: random moves, one or both in a frame, never crossed
rnd, cross_bad, joint_bad = random.Random(11), [], []
for i in range(60):
    for c in ((0, 0), (1, 0)):                             # (1,0): both Amounts negative, Loop End's slot first
        old = four(P, c)
        which = rnd.choice(((0x91,), (0x92,), (0x91, 0x92)))
        mv = {t: rnd.randrange(128) for t in which}
        P.midi(*pcc(c, mv))
        P.step(2)
        now, w = four(P, c), {t: plaw(c, t, v) for t, v in mv.items()}
        if now[0x91] > now[0x92] or now != ints(P, c):
            cross_bad.append((i, c, old, mv, now))
        if len(which) == 1:
            t = which[0]
            exp = min(w[t], old[0x92]) if t == 0x91 else max(w[t], old[0x91])
            if now[t] != exp and exp == w[t]:
                joint_bad.append((i, c, old, mv, now, exp))
            if {k: v for k, v in now.items() if k != t} != {k: v for k, v in old.items() if k != t} or \
                    (now[t] != exp and now[t] != old[t]):
                joint_bad.append((i, c, old, mv, now, exp))
        elif w[0x91] <= w[0x92] and (now[0x91], now[0x92]) != (w[0x91], w[0x92]):
            joint_bad.append((i, c, old, mv, now, w))
check("the loop's points never cross (60 random moves on two pads, one or both CCs in a frame, Loop Start's slot first or "
      "Loop End's): Loop Start <= Loop End always, the engine's ints the settings", not cross_bad, cross_bad[:2])
check("... one moved alone: at the controller's frame, or stopped at the other, which stays; both in one frame to a loop "
      "that does not cross: both at their exact frames, whatever they were", not joint_bad, joint_bad[:2])
# another sample onto the pad after the CCs moved; its sample gone; its mode changed: the Sample pad (0,0), the Granular one
def table_hits(base):
    """how many of the four slots' CC entries (0..1 copy) the engine's words point at"""
    w = {P.table(5) + 8 * (base + i) for i in range(4)}
    return len(P.words(w))


for cell, name, f_, fr_new in (((0, 0), "the Sample pad", b"b.wav", 96000), (GR, "the Granular pad", b"a.wav", 48000)):
    base, md_ = BASE[cell], P.setting(cell, 0x8B)
    L_ = lambda v, fr: {t: law(t, v[t] if isinstance(v, dict) else v, AMT.get(cell, (1,) * 4)[t - 0x8F] < 0, fr) for t in PINT}   # noqa: E731
    CCV = {0x8F: 32, 0x90: 100, 0x91: 64, 0x92: 90}
    P.midi(*pcc(cell, CCV))
    P.step(3)
    b0, f_old = four(P, cell), P.e.r32(P.store(cell) + 0x20)
    P.uc.mem_write(SCRATCH + 0x900, b"\\Kit\\" + f_ + b"\0")
    P.uc.mem_write(SCRATCH + 0xA00, struct.pack("<IHH", TAG_REF, ref_of(cell), 0))
    tcall(P, 0x080A0AC8, APP, SCRATCH + 0x900, SCRATCH + 0xA00, 0)   # the browser's Load
    P.step(30)
    P.s.call(0x0809EAEC, APP, 2, 0, 0)                     # (the load opened the Waveform screen: the Pads screen again)
    P.step(4)
    f_new, a0 = P.e.r32(P.store(cell) + 0x20), four(P, cell)
    w0 = L_(CCV, fr_new)
    check(f"{name}: another sample loaded onto it ({f_old} -> {f_new} frames) after the CCs moved: each knob at the "
          f"controller's place in the new one {a0}, the engine's ints too, its mode as it was; the next move over its frames",
          b0 == L_(CCV, FRM[cell]) and f_old == FRM[cell] and f_new == fr_new and a0 == w0 == ints(P, cell) and
          P.setting(cell, 0x8B) == md_ == (3 if cell == GR else 0), (b0, a0, w0, md_, P.setting(cell, 0x8B)))
    st00 = P.store(cell)
    P.step(45)                                             # (quiet: past the looks a bind asks for)
    P.uc.mem_write(st00 + 0x20, struct.pack("<Q", 0))      # the sample gone (its record: 0 frames), no CC, no bind
    P.step(20)                                             # (each pad has its turn every 16 frames)
    gone = (poskeys(cell, base) & set(keys(P)), table_hits(base))
    P.midi(*pcc(cell, {t: 50 for t in PINT}))
    P.step(45)
    gone = (four(P, cell) == a0,) + gone
    P.uc.mem_write(st00 + 0x20, struct.pack("<Q", fr_new))
    P.step(20)
    back = (poskeys(cell, base) <= set(keys(P)), table_hits(base), four(P, cell) == L_(50, fr_new))
    check(f"{name}: the sample gone (0 frames): the CCs move no knob, no key, the four slots on the CC table again (2.6's "
          "sum); back: keys, off the table, the knobs at the controller's values", gone == (True, set(), 4) and
          back == (True, 0, True), (gone, back))
    seen = []
    for k, m_ in enumerate((2, 0, 3, 2, 3, 0, 1, 3, 0)):
        mode(m_, cell, P)
        P.step(40)
        v, a1 = 90 - 7 * k, four(P, cell)
        P.midi(*pcc(cell, {t: v for t in PINT}))
        P.step(24)
        fr3, on = P.e.r32(P.store(cell) + 0x20), poskeys(cell, base) & set(keys(P))
        a2, w2 = four(P, cell), L_(v, fr3)
        w2[0x92] = max(w2[0x92], w2[0x91])
        seen.append((m_, P.setting(cell, 0x8B) == m_ and (
            (on == poskeys(cell, base) and a2 == w2 == ints(P, cell) and table_hits(base) == 0) if m_ in (0, 3) else
            (not on and a2 == a1)), a2, w2, len(on)))
    check(f"{name}: Pad Mode to Slicer, Sample, Granular, Slicer, Granular, Sample, Clip, Granular, Sample: Slicer and Clip: no key, "
          "the CCs move none of the four; Sample and Granular: keys, off the CC table, the CCs move them",
          all(x[1] for x in seen), [x for x in seen if not x[1]][:3])
# the cost, with the four on one pad
for name, pads_, most, prm_ in (("the four on a Sample pad", {(0, 0): ("a.wav", "", pos_slots(20))}, 4, {}),
                                ("the four on a Granular pad", {(0, 0): ("a.wav", "", pos_slots(20))}, 4, {"cellmode": 3}),
                                ("Start alone", {(0, 0): ("a.wav", "", pos_slots(20)[:1])}, 1, {}),
                                ("the four on a Slicer pad", {(0, 1): ("b.wav", "slicer", pos_slots(20))}, 0, {})):
    P.load(cell_params(project(P.booted, pads_), (0, 0), **prm_), 120)
    q, aud = frames(P, 37)
    mv, _ = frames(P, 6, lambda k: [cc(5, 20 + i, 20 + 10 * k) for i in range(4)])
    nk = len(keys(P))
    print(f"  CPU {name}: ccabs.c {max(c for c, _ in q)} max a quiet frame ({nk} keys), {[c for c, _ in mv]} a frame "
          f"with 4 CC moves, whole frames {[a for _, a in mv]}")
    check(f"CPU, {name}: a quiet frame at most 90 + 30 a key, a frame with 4 moves at most 2,000; nothing in the audio "
          "blocks", nk == most and max(c for c, _ in q) <= 90 + 30 * nk and max(c for c, _ in mv) <= 2000 and aud == 0,
          (nk, max(c for c, _ in q), [c for c, _ in mv], aud))
crash_p = P.s.b.crashes
del P
# the other pads: 2.6's sum (the same build, ccabs.c held off)
MIXP = {(0, 0): ("b.wav", ""), (0, 1): ("b.wav", "slicer"), (0, 2): (None, ""), (0, 3): ("m1.wav", ""),
        (1, 0): (None, 'wtwave="1" wtdecay="14" '), (1, 1): (None, 'oscshape="1" wtdecay="14" ')}
KIND = {(0, 0): "Clip", (0, 1): "Slicer", (0, 2): "Granular, no sample", (0, 3): "Multisample", (1, 0): "Wavetable",
        (1, 1): "Oscillator"}
A6 = (300, -200, 150, -250)
U = [Unit(True), Unit(True, held=True)]
MX = project(U[0].booted, {c: (f, x, pos_slots(20 + 4 * i, A6)) for i, (c, (f, x)) in enumerate(MIXP.items())})
MX = cell_params(cell_params(cell_params(MX, (0, 0), cellmode=1, quantsize=0), (0, 2), cellmode=3, loopmode=1), (0, 3),
                 multisammode=1, loopmode=1)
zones = "".join(f'        <cell row="{i}" filename="\\\\Kit\\\\m{i + 1}.wav" type="asset">\n            <params asssrcrow="0" '
                f'asssrccol="3" rootnote="{48 + 24 * i}"/>\n        </cell>\n' for i in range(2)).replace("\\\\", "\\")
MX = MX.replace(b'        <cell type="song">', zones.encode() + b'        <cell type="song">', 1)


def load_running(u, xml):
    """load xml and let the transport run past position 0, the boot's own stop held off until then (stock renders no Clip
    or Slicer pad before: FUN_08067fa4 @0x080687e4; test_knobvis.py's method), then stop it"""
    ts, clk = 0x08069A94, 0x24037038
    u.e.stub(ts)
    assert u.s.request_load(xml.replace(b'globtempo="120"', b'globtempo="250"'))[0]
    k = 0
    while (struct.unpack("<q", bytes(u.uc.mem_read(clk + 0x30, 8)))[0] < 64 or k < 180) and k < 2000:
        u.step(gui=k % 2 == 0)
        k += 1
    del u.e.stubs[ts]
    assert k < 2000 and u.s.call(ts, clk, on="audio")[0]
    u.step(4)


def heard_alone(u, cell):
    """blocks not silent of a note on this pad alone"""
    u.s.pad_msg(0x42, *cell, 48, 110)
    n = 0
    for _ in range(10):
        u.step()
        n += any(u.s.out())
    u.s.pad_msg(0x43, *cell, 48, 0)
    u.step(60)
    return n


for u in U:
    load_running(u, MX)
aud8 = {KIND[c]: heard_alone(U[0], c) for c in MIXP}
for c in MIXP:
    heard_alone(U[1], c)
s0 = [{c: four(u, c) for c in MIXP} for u in U]
kinds = {c: (U[0].setting(c, 0x8B), U[0].setting(c, 0xEA), U[0].setting(c, 0x18B), U[0].setting(c, 0x13D)) for c in MIXP}
mbad, loud = [], 0
rnd = random.Random(23)
for k in range(150):
    if k % 25 == 0:
        for u in U:
            for c in MIXP:
                u.s.pad_msg(0x42, *c, 48 if k % 50 else 60, 110)
    if k % 25 == 20:
        for u in U:
            for c in MIXP:
                u.s.pad_msg(0x43, *c, 48 if (k // 25) % 2 else 60, 0)
    if k % 3 == 0:
        m = [cc(5, 20 + rnd.randrange(24), rnd.randrange(128)) for _ in range(6)]
        for u in U:
            u.midi(*m)
    for u in U:
        u.step()
    a, b = U[0].s.out(), U[1].s.out()
    loud += any(a)
    if a != b:
        mbad.append(k)
s1 = [{c: four(u, c) for c in MIXP} for u in U]
check(f"the other pads ({', '.join(KIND.values())}: Mode / Multisample / Wave / Shape "
      f"{list(kinds.values())}): no key, no setting moved by 150 blocks of CCs on the four, every output byte what the "
      f"same build with ccabs.c held off (2.6's sum) plays ({loud} blocks not silent)",
      not mbad and loud > 100 and all(n > 0 or k == KIND[(0, 2)] for k, n in aud8.items()) and keys(U[0]) == [] and s0[0] == s1[0] == s0[1] == s1[1] and
      list(kinds.values()) == [(1, 0, 0, 0), (2, 0, 0, 0), (3, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1)],
      (mbad[:6], loud, aud8, [hex(k) for k in keys(U[0])][:4], kinds, s0[0] == s1[0]))
crash_p = crash_p or U[0].s.b.crashes or U[1].s.b.crashes
del U

# ---------------------------------------------------------------- 10. MIDI Vol / MIDI Pan slots on every pad mode
# V: a MIDI Vol slot on Level and a MIDI Pan slot on Pan of a pad of each kind, each on its own MIDI In; G: the same pads
# without the slots, their knobs set by hand to V's. Both get the same CC 7 / 10 (stock's own pad volume takes CC 7 on
# every pad that listens there, slot or not). Equal output = the knob alone is played: no source added on top.
VP = dict(MIXP)
VP[(0, 2)] = VP[(1, 2)] = ("a.wav", "")
KIND9 = dict(KIND)
KIND9[(0, 2)], KIND9[(1, 2)] = "Granular", "Sample"
CH9 = {c: 4 + i for i, c in enumerate(VP)}               # MIDI In 4 .. 10 (channel index 3 .. 9)
V, G = Unit(True), Unit(True)
for u, sl in ((V, [slot("gaindb", "midivol", 700), slot("panpos", "midipan", -1000)]), (G, [])):
    x9 = project(u.booted, {c: (f, x, sl) for c, (f, x) in VP.items()})
    x9 = cell_params(cell_params(cell_params(cell_params(x9, (0, 0), cellmode=1, quantsize=0), (0, 1), quantsize=0), (0, 2),
                                 cellmode=3, loopmode=1), (0, 3), multisammode=1, loopmode=1)
    for c in VP:                                         # (in the file: MIDI In set on an empty pad afterwards gives it
        x9 = cell_params(x9, c, midimode=CH9[c], deftemplate=0)   # stock's default slots, MIDI Vol and MIDI Pan)
    load_running(u, x9.replace(b'        <cell type="song">', zones.encode() + b'        <cell type="song">', 1))
    u.step(30)
snd9 = {KIND9[c]: heard_alone(V, c) for c in VP}
for c in VP:
    heard_alone(G, c)
law9, bad9, loud9 = [], [], {}
for k, v in enumerate((100, 0, 64, 127, 30, 90, 1, 126)):
    for c in VP:
        for u in (V, G):
            u.midi(cc(CH9[c] - 1, 7, v), cc(CH9[c] - 1, 10, v))
        V.step()
        G.step()
        for pid, neg in ((0x04, 0), (0x62, 1)):
            a = V.setting(c, pid)
            if a != law(pid, v, neg):
                law9.append((KIND9[c], v, hex(pid), a, law(pid, v, neg)))
            if G.setting(c, pid) != a:
                G.app_set(c, pid, a)
    for u in (V, G):
        u.step(2)
        for c in VP:
            u.s.pad_msg(0x42, *c, 60 if k % 2 else 48, 110)
    for j in range(12):
        V.step()
        G.step()
        loud9[v] = loud9.get(v, 0) + any(V.s.out())
        if V.s.out() != G.s.out():
            bad9.append((v, j))
    for u in (V, G):
        for c in VP:
            u.s.pad_msg(0x43, *c, 60 if k % 2 else 48, 0)
        u.step(3)
kv = keys(V)
check(f"MIDI Vol and MIDI Pan slots on every pad mode ({', '.join(KIND9.values())}): two keys a pad, CC 7 / 10 move Level "
      "and Pan by the law (a negative Amount reversed)", len(kv) == 2 * len(VP) and all(k >> 30 & 1 for k in kv) and not law9,
      (len(kv), law9[:4]))
check(f"...and what they play is their knobs set by hand, byte for byte (blocks not silent by CC: {loud9}; each pad heard alone: "
      f"{snd9}): no source added on top (CC 0, 1: -96, -94 dB)", not bad9 and all(n >= 10 for v, n in loud9.items() if v > 1) and all(snd9.values()) and keys(G) == [],
      (bad9[:4], loud9, snd9, len(keys(G))))
crash_p = crash_p or V.s.b.crashes or G.s.b.crashes
# ---------------------------------------------------------------- 11. Slice and Slice Seq of a Slicer pad
# J: the CC slots; HJ: the same pads without them, the knobs set by hand to J's. A touch's hit (note 0) plays Slice.
SLCH = 5
S11 = {"Slicer": ((0, 1), 21, 1000), "Slicer, Amount -40 %": ((0, 2), 21, -400), "ChopShop": ((0, 3), 21, 1000),
       "no slices": ((1, 0), 21, 1000), "MIDI Vol": ((1, 1), 7, 1000)}
OFFK = {"Sample": ((2, 0), "", {}), "Clip": ((2, 1), "", {"cellmode": 1, "quantsize": 0}),
        "Granular": ((2, 2), "", {"cellmode": 3, "loopmode": 1}),
        "Wavetable with a sample": ((2, 3), 'wtwave="1" wtdecay="14" ', {}),
        "Oscillator with a sample": ((3, 0), 'oscshape="1" wtdecay="14" ', {})}


def slice_project(u, slots):
    ms = lambda *a: list(a) if slots else []           # noqa: E731
    pads_ = {c: ("b.wav", "slicer", ms(cslot(("actslice", SLCH, num, a)), cslot(("slicestepmode", SLCH, 22, a))) if num != 7
                 else ms(slot("actslice", "midivol", a))) for c, num, a in S11.values()}
    for c, x, _ in OFFK.values():
        pads_[c] = ("b.wav", x, ms(cslot(("actslice", SLCH, 21, 1000)), cslot(("slicestepmode", SLCH, 22, 1000)),
                                   *(pos_slots(30) if "with" in str(x) or x else [])))
    x = cell_params(project(u.booted, pads_), (0, 3), chopshop=1)
    x = cell_params(x, (1, 1), midimode=7, deftemplate=0)
    for c, _, kw in OFFK.values():
        x = cell_params(x, c, deftemplate=0, **kw)
    m = re.search(rb'<cell row="1" column="0" layer="0".*?</cell>', x, re.S).group(0)
    return x.replace(m, re.sub(rb"<slices>.*?</slices>", b"<slices/>", m, flags=re.S))


def nslices(u, cell):
    return u.e.r32(u.store(cell) + 0x2C)


def slaw(u, name, v, n=None):
    c, _, a = S11[name]
    return law(0x4E, v, a < 0, nslices(u, c) if n is None else n)


def slice_float(u, cell):
    """the Slice knob as the engine holds it (class B + 0xa88: its source, read at + 4)"""
    return u.e.r32(pads0(u) - 0xDC0 + (cell[1] * 4 + cell[0]) * 0x1390 + 0xA8C)


def grid(u, cell, n):
    """the Waveform screen's grid button: the pad cut into n slices (the app's message 0x48)"""
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x48, 0, TAG_MSG, ref_of(cell), 0, n, 0, 0))
    tcall(u, 0x080A1718, APP, SCRATCH + 0x7C0)         # (it waits for the engine at times)


J, HJ = Unit(True), Unit(True)
for u, sl in ((J, True), (HJ, False)):
    load_running(u, slice_project(u, sl))
    u.step(40)
CELLS11 = [c for c, _, _ in S11.values()]
want11 = {key_of(c, 0x4E, 6 if num == 7 else SLCH, num, num == 7) for c, num, _ in S11.values()} | \
         {key_of(c, 0xA2, SLCH, 22) for c, num, _ in S11.values() if num != 7}
k11 = set(keys(J))
off0 = {c: [J.setting(c, p) for p in (0x4E, 0xA2, *PINT)] for c, _, _ in OFFK.values()}
frs = {k: J.e.r32(J.store(c) + 0x20) for k, (c, _, _) in OFFK.items()}
check(f"Slice and Slice Seq: a CC slot (and MIDI Vol) on a Slicer pad, a ChopShop pad and one without slices "
      f"({[nslices(J, c) for c in CELLS11]} slices): keys; on Sample, Clip, Granular, Wavetable and Oscillator pads (each "
      "with a sample): none, nor their Start / Length / Loop slots on the last two", k11 == want11 and all(frs.values()) and
      nslices(J, (1, 0)) == 0 and nslices(J, (0, 1)) == 8 and J.setting((0, 3), 0x14D) == 1,
      (sorted(hex(k) for k in k11 ^ want11), frs, [nslices(J, c) for c in CELLS11], J.setting((0, 3), 0x14D)))
hits = {}
for v in (1, 5, 1):                                    # (the test's own ear: a hit plays the slice Slice names)
    for u in (J, HJ):                                  # (both units, so both have read the same parts of the file)
        u.app_set((0, 1), 0x4E, v)
        u.step(1)
        u.s.pad_msg(0x42, 0, 1, 0, 110)
        u.step(1)
        hits[u is J, v] = b"".join((u.step(), u.s.out())[1] for _ in range(6))
        u.s.pad_msg(0x43, 0, 1, 0, 0)
        u.step(60)
bad_l, bad_e, bad_a, loud11 = [], [], [], 0
for v in (1, 0, 63, 64, 65, 126, 127, 30, 100):
    for u in (J, HJ):
        u.midi(cc(SLCH, 21, v), cc(SLCH, 22, v), cc(6, 7, v))
        u.step()
    for name, (c, num, a) in S11.items():
        for pid, w in ((0x4E, slaw(J, name, v)),) + (((0xA2, law(0xA2, v, a < 0)),) if num != 7 else ()):
            have = J.setting(c, pid)
            if have != w:
                bad_l.append((v, name, hex(pid), have, w))
            if HJ.setting(c, pid) != have:
                HJ.app_set(c, pid, have)
    for u in (J, HJ):
        u.step(2)
        for c in CELLS11:
            u.s.pad_msg(0x42, *c, 0, 110)
    for t in range(14):
        J.step()
        HJ.step()
        loud11 += any(J.s.out())
        if J.s.out() != HJ.s.out():
            bad_a.append((v, t))
    bad_e += [(v, c) for c in CELLS11 if slice_float(J, c) != slice_float(HJ, c)]
    for u in (J, HJ):
        for c in CELLS11:
            u.s.pad_msg(0x43, *c, 0, 0)
        u.step(4)
check("CC 0 / 1 / 63 / 64 / 65 / 126 / 127: Slice 1 .. the pad's last slice (8; 1 without slices), 64 the middle one (4), a "
      "negative Amount reversed, its size no matter, MIDI Vol the same; Slice Seq over its list", not bad_l and
      [slaw(J, "Slicer", v) for v in (0, 64, 127)] == [1, 4, 8] == [slaw(J, "Slicer, Amount -40 %", v) for v in (127, 63, 0)],
      bad_l[:4])
check(f"...the engine: the Slice floats and every output byte ({loud11} blocks not silent, hits playing Slice while the "
      "transport stands; Slice 1 and 5 sound different) those of a unit whose knobs a hand sets",
      not bad_a and not bad_e and loud11 > 100 and hits[0, 1] == hits[1, 1] != hits[0, 5] == hits[1, 5] and any(hits[0, 1]), (bad_a[:4], bad_e[:4], loud11))
off1 = {c: [J.setting(c, p) for p in (0x4E, 0xA2, *PINT)] for c, _, _ in OFFK.values()}
J.midi(*[cc(SLCH, 30 + i, 77) for i in range(4)])
J.step(3)
off2 = {c: [J.setting(c, p) for p in (0x4E, 0xA2, *PINT)] for c, _, _ in OFFK.values()}
lk11 = [J.s.call(J.sym["cca_src_c"], J.midi_obj(), 0x8000 | SLCH << 7 | 21, (c[0] << 8 | c[1]) << 1, 0x4E)[1] & 0xFFFFFFFF
        for c, _, _ in OFFK.values()]
check("...no knob of the other pads moved, their slots stock's (the CC table's entry): 2.6's", off0 == off1 == off2 and
      set(lk11) == {J.table(SLCH) + 8 * 21} and not set(keys(J)) - want11, (off0, off2, [hex(x) for x in lk11]))
J.step(40)
# the slices edited after the CC: more, fewer, from none, to one
J.midi(cc(SLCH, 21, 100), cc(6, 7, 100))
J.step(2)
ed = []
for n in (16, 5, 1, 128, 8):
    for c in CELLS11:
        grid(J, c, n)
    J.step(20)                                         # (each pad has its turn every 16 frames)
    ed.append((n, [nslices(J, c) for c in CELLS11], [J.setting(c, 0x4E) for c in CELLS11], [slaw(J, k, 100, n) for k in S11]))
check(f"the slices edited after the CC (100), {[x[0] for x in ed]} of them (one pad had none): each Slice at the "
      "controller's place among the new ones", all(c == [n] * 5 and a == b for n, c, a, b in ed), ed)
J.app_set((0, 1), 0x4E, 3)
grid(J, (0, 1), 12)
J.step(40)
t1 = J.setting((0, 1), 0x4E)
J.midi(cc(SLCH, 21, 101))
J.step(2)
check("Slice turned by hand, then more slices: it stays where the hand put it until the CC moves (then its place among the "
      "12)", (t1, J.setting((0, 1), 0x4E)) == (3, law(0x4E, 101, 0, 12)), (t1, J.setting((0, 1), 0x4E)))


def modes(u, cell, v):
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x6E, 0, TAG_MSG, ref_of(cell), 0, 0x8B, v, 0))
    tcall(u, 0x080A1718, APP, SCRATCH + 0x7C0)


md11 = []
for v in (1, 2, 0, 2):                                 # Clip, Slicer, Sample, Slicer
    modes(J, (0, 1), v)
    J.step(40)
    a_ = J.setting((0, 1), 0x4E)
    J.midi(cc(SLCH, 21, 20 + 30 * len(md11)))
    J.step(24)
    b_ = J.setting((0, 1), 0x4E)
    md11.append((v, key_of((0, 1), 0x4E, SLCH, 21) in keys(J),
                 b_ == (law(0x4E, 20 + 30 * len(md11), 0, nslices(J, (0, 1))) if v == 2 else a_), nslices(J, (0, 1))))
check("Pad Mode to Clip / Sample: Slice's slot no key, its CC moves nothing; back to Slicer: it does", [x[1:3] for x in md11] ==
      [(False, True), (True, True)] * 2, md11)
# the cost: a quiet frame with the two on one pad
J.load(project(J.booted, {(0, 1): ("b.wav", "slicer", [cslot(("actslice", SLCH, 21, 1000)), cslot(("slicestepmode", SLCH, 22, 1000))])}), 120)
q, aud = frames(J, 37)
mv, _ = frames(J, 6, lambda k: [cc(SLCH, 21, 20 + 10 * k), cc(SLCH, 22, 10 + 20 * k)])
print(f"  CPU Slice and Slice Seq on a Slicer pad: ccabs.c {max(c for c, _ in q)} max a quiet frame ({len(keys(J))} keys), "
      f"{[c for c, _ in mv]} a frame with both moved")
check("CPU, Slice and Slice Seq: a quiet frame at most 90 + 30 a key, a frame with both moved at most 2,000; nothing in "
      "the audio blocks", len(keys(J)) == 2 and max(c for c, _ in q) <= 150 and max(c for c, _ in mv) <= 2000 and aud == 0,
      (len(keys(J)), [c for c, _ in q], [c for c, _ in mv], aud))
crash_p = crash_p or J.s.b.crashes or HJ.s.b.crashes
del J, HJ

# LIVE REC on Slice: the CC's take is the hand's take, block for block (RJ gets the CCs, RH the knob turns)
CLK_, STOP_, REC_ = 0x24037038, 0x08069A94, 0x080524CD
LRH = open("src/liverec/liverec.h").read()
LANES_ = int(re.search(r"#define LR_LANES +(\d+)u", LRH).group(1))
CAP_ = int(re.search(r"#define LR_CAP +(\d+)u", LRH).group(1))


def lane(u):
    """the LIVE REC lane on Slice: (its value's bits, state, take, length, events)"""
    e, pool = u.e, u.e.r32(LRST[u]) & 0xFFFFFFFF
    for k in range(LANES_ if pool else 0):
        a = pool + 32 + k * 128
        if e.r8(a + 9) and e.r16(a + 14) & 0xFFFF == 0x4E:
            n, buf = e.r16(a + 30) & 0xFFFF, e.r16(a + 28) & 0xFFFF
            ev = bytes(u.uc.mem_read(pool + 32 + LANES_ * 128 + buf * CAP_ * 8, 8 * n)) if 0 < n <= CAP_ else b""
            return e.r32(a + 4) & 0xFFFFFFFF, e.r8(a + 19), e.r8(a + 16), e.r32(a + 20), ev
    return None


def rec_(u):
    u.s.call(REC_, CLK_, 1, on="audio")
    u.s.call(REC_, CLK_, 0, on="audio")


RJ, RH = Unit(True), Unit(True)
LRST = {}
for u in (RJ, RH):
    LRST[u] = u.s.call(u.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF
    u.e.stub(STOP_)
    x = project(u.booted, {(0, 1): ("b.wav", "slicer", [cslot(("actslice", SLCH, 21, 1000), 2), slot("actslice", "lv", 1000, k=1)])})
    u.load(x.replace(b'globtempo="120"', b'globtempo="250"'), 80)
    u.uc.mem_write(CLK_ + 0x38, b"\x01")
    u.step(200)
    if u.e.r8(CLK_ + 0x143):                           # (recording since the boot's transport: off first)
        rec_(u)
        u.step(2)
l0 = lane(RJ)
CCS = [10, 100, 64, 0, 127, 40, 90, 20]
drec, lrec_v, played = [], [], []
for b in range(300):
    for u in (RJ, RH):
        if b in (0, 130):
            rec_(u)
        if b % 10 == 0:
            u.s.pad_msg(0x42, 0, 1, 0, 110)
        if b % 10 == 7:
            u.s.pad_msg(0x43, 0, 1, 0, 0)
    mv_ = b < 130 and (b - 6) % 14 == 0 and (b - 6) // 14 < 8
    if mv_:
        RJ.midi(cc(SLCH, 21, CCS[(b - 6) // 14]))
    for u in (RJ, RH):
        u.step(gui=b % 2 == 0)
    if mv_:
        RH.app_set((0, 1), 0x4E, law(0x4E, CCS[(b - 6) // 14], 0, 8))
    a_, b_ = lane(RJ), lane(RH)
    if RJ.s.out() != RH.s.out() or a_ != b_ or RJ.setting((0, 1), 0x4E) != RH.setting((0, 1), 0x4E):
        drec.append((b, RJ.s.out() != RH.s.out(), a_ != b_))
    (lrec_v if b < 130 else played).append((a_ or (0,))[0])
    if b == 130:
        end_set = RJ.setting((0, 1), 0x4E)
take = lane(RJ) or (0, 0, 0, 0, b"")
ev_ = struct.unpack(f"<{len(take[4]) // 4}I", take[4])
steps_ = {round(struct.unpack("<f", struct.pack("<I", v))[0], 4) for v in ev_[1::2]}
check(f"LIVE REC on Slice ({take[3]} ticks, {len(ev_) // 2} events, values {sorted(steps_)}): the CC's take, its replay and "
      "every output byte of the 300 blocks are a hand's knob turns; the replay goes through the recorded values, the knob "
      "stays where it was", l0 is not None and not drec and take[2] and len(steps_) >= 6 and len(set(played) & set(ev_[1::2])) >= 6
      and RJ.setting((0, 1), 0x4E) == end_set == law(0x4E, 20, 0, 8), (l0, drec[:4], take[:4], sorted(steps_), len(set(played))))
crash_p = crash_p or RJ.s.b.crashes or RH.s.b.crashes
del RJ, RH

# ---------------------------------------------------------------- 12. keys moved, layers, slots that are no key
# a load that drops one pad's keys and binds the kept ones of another in the same frame: compact() moves them down
C_ = Unit(True)
SL01 = [cslot(("gaindb", 5, 40, 1000)), cslot(("panpos", 5, 41, -1000))]
PA = {(0, 0): ("a.wav", "", [cslot(t) for t in PAD00[:10]]), (0, 1): ("b.wav", "", SL01)}
PB = {(0, 0): ("a.wav", "", []), (0, 1): ("b.wav", "", SL01), (0, 2): ("c.wav", "", [cslot(("dualfilcutoff", 5, 42, 1000))])}
C_.load(project(C_.booted, PA))
C_.midi(cc(5, 40, 90), cc(5, 41, 100), cc(5, 42, 20))
C_.step(5)
cp = []
for every in (1, 2, 7):                                # GUI frames as busy as they come: one each / 2nd / 7th block
    for tag, pr in (("A", PA), ("B", PB)):
        assert C_.s.request_load(project(C_.booted, pr))[0]
        for k in range(110):
            C_.step(gui=k % every == 0)
        C_.step(45)
        cp.append((every, tag, C_.setting((0, 1), 0x04), C_.setting((0, 1), 0x62), C_.setting((0, 2), 0xC8)))
wA, wB = (law(0x04, 90, 0), law(0x62, 100, 1), 0), (law(0x04, 90, 0), law(0x62, 100, 1), law(0xC8, 20, 0))
check("two projects loaded in turn (the first's 10 slots on pad (0,0) gone in the second, the two on (0,1) kept): after each "
      "load every knob with a slot is at its controller's value", [x[2:] for x in cp] == [wA, wB] * 3, cp)
C_.midi(cc(5, 40, 30), cc(5, 41, 9), cc(5, 42, 111))
C_.step(3)
cp2 = (C_.setting((0, 1), 0x04), C_.setting((0, 1), 0x62), C_.setting((0, 2), 0xC8))
check("...and the keys moved down keep their knob and direction: the next CCs move Level, Pan (reversed) and Filter",
      cp2 == (law(0x04, 30, 0), law(0x62, 9, 1), law(0xC8, 111, 0)) and len(keys(C_)) == 3, (cp2, [hex(k) for k in keys(C_)]))
# a sequence's active layer: its slots are the ones that count, its settings the ones that move
x = project(C_.booted, {}, seqs={(0, 0): [cslot(("notestepcount", 5, 61, 1000))]}).decode()
m = re.search(r'<cell row="0" column="0" layer="1" seqsublayer="2" type="noteseq">\n( *)<params ([^\n]*)/>\n', x)
x = x.replace(m.group(0), m.group(0) + m.group(1) + cslot(("notesteplen", 5, 60, 1000)) + "\n" +
              m.group(1) + cslot(("notestepcount", 5, 62, -1000)) + "\n")
C_.load(x.encode())


def layer_get(ly, pid):
    v = C_.s.call(0x08093E9C, APP + 0x1C00 + ly * 0x2C, pid)[1] & 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def layer_pick(ly):
    """the sequence screen's layer button: the setting 0xc0"""
    C_.app_set(0x100, 0xC0, ly)
    C_.step(40)


ly_ = []
for ly, v in ((2, 100), (0, 30), (2, 77)):
    layer_pick(ly)
    b0 = [(layer_get(q_, 0x85), layer_get(q_, 0x86)) for q_ in range(4)]
    C_.midi(cc(5, 60, v), cc(5, 61, v), cc(5, 62, v))
    C_.step(3)
    b1 = [(layer_get(q_, 0x85), layer_get(q_, 0x86)) for q_ in range(4)]
    w_ = list(b0)
    w_[ly] = (law(0x85, v, 0), law(0x86, v, 1)) if ly == 2 else (b0[0][0], law(0x86, v, 0))
    ly_.append((ly, b1 == w_, b0, b1, w_))
check("a sequence's active layer (C, then A, then C): the CC slots of that layer move that layer's Step Len and Step Count, the "
      "other three layers' stay", all(q_[1] for q_ in ly_), [q_ for q_ in ly_ if not q_[1]][:2])
# MIDI Vol / MIDI Pan slots that are no key keep stock's source: MIDI In None, a Multisample's Start (no knob is played)
VS = [slot("gaindb", "midivol", 700, k=2), slot("panpos", "midipan", -1000, k=2)]   # (where an empty pad has them: stock's
#                                          load leaves the engine a slot of the project before that the new one does not name)
x = project(C_.booted, {(0, 0): ("b.wav", "", VS), (0, 3): ("m1.wav", "", [slot("samstart", "midivol", 500)]),
                        (1, 0): ("b.wav", "", VS)})
x = cell_params(cell_params(cell_params(x, (0, 0), midimode=0, deftemplate=0), (0, 3), midimode=9, multisammode=1, deftemplate=0),
                (1, 0), midimode=5, deftemplate=0)
C_.load(x.replace(b'        <cell type="song">', zones.encode() + b'        <cell type="song">', 1), 120)


def vol_src(cell):
    """the words of the pad's two parts that point at its MIDI Vol / MIDI Pan sources (section 2's P03), from its Sample part"""
    p = pads0(C_) + (cell[1] * 4 + cell[0]) * 0x1390
    return {int(a, 16) - p for a in holders(C_, p - 0xDC0, 0x1390, {p + 0x12C, p + 0x134})}


vs = {c: vol_src(c) for c in ((0, 0), (0, 3), (1, 0))}
check("MIDI Vol / MIDI Pan slots that move no knob (MIDI In None; a Multisample's Start) keep stock's source in the engine; the "
      "same two on a pad with a MIDI In (keys): none", set(keys(C_)) == {key_of((1, 0), 0x04, 4, 7, True), key_of((1, 0), 0x62, 4, 10, True)}
      and vs[(0, 0)] == {0x154 + 8 * 3, 0x188 + 8 * 3} and 0x1BC + 8 in vs[(0, 3)] and not vs[(1, 0)], (vs, [hex(k) for k in keys(C_)]))
crash_p = crash_p or C_.s.b.crashes
del C_

# ---------------------------------------------------------------- 9. the screen (unit S)
W_, H_ = 320, 240
DMA2D, RAM = 0x52001000, 0x74000000
SET_SCREEN, DRAW, POST_VIEW = 0x0809EAEC, 0x080AB5B8, 0x080B5758
V_KNOBS, V_WAVE = 0x732D8, 0xF4D0                      # the knob pages' view, the Waveform screen's (in the GUI object)


class Screens(Unit):
    """a unit whose screen can be drawn into memory (its DMA2D's fills done here), its passes counted"""

    def __init__(self):
        super().__init__(True)
        uc, e = self.uc, self.e
        self.gui = e.r32(0x24002E6C) & 0xFFFFFFFF
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:                              # noqa: BLE001   (mapped by the boot already)
            pass
        uc.mem_map(RAM, 0x20000)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))
        uc.hook_add(UC_HOOK_MEM_WRITE, self.fill, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self.done, begin=DMA2D, end=DMA2D + 3)
        self.drawn = 0
        uc.hook_add(UC_HOOK_CODE, lambda *_: setattr(self, "drawn", self.drawn + 1), begin=DRAW, end=DRAW)

    def done(self, uc, *_):
        cr = self.e.r32(DMA2D)
        if cr & 1:
            self.e.w32(DMA2D, cr & ~1)

    def fill(self, uc, acc, addr, size, v, _):
        if addr != DMA2D or not v & 1:
            return
        r = lambda o: self.e.r32(DMA2D + o) & 0xFFFFFFFF  # noqa: E731
        if (v >> 16) & 7 == 3:
            n, to, off, fmt = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7
            pl, bpp = n >> 16 & 0x3FFF, {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(fmt, 1)
            for y in range(n & 0xFFFF):
                uc.mem_write(to + y * (pl + off) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def picture(self):
        out, n = [], self.drawn
        for full, part in ((1, 0), (0, 1)):
            self.uc.mem_write(RAM, struct.pack("<IHHBBH", RAM + 0x1000, W_, H_, 5, 1, 1))
            self.uc.mem_write(RAM + 0x1000, bytes(W_ * H_))
            self.uc.mem_write(RAM + 0x100, struct.pack("<BBHII", full, part, 0, RAM, 0))
            assert self.s.call(DRAW, self.gui + 0x280, RAM + 0x100)[0], self.s.b.crashes
            out.append(bytes(self.uc.mem_read(RAM + 0x1000, W_ * H_)))
        self.drawn = n
        return out

    def view(self):
        return self.e.r32(self.gui + 0x2B4) & 0xFFFFFFFF

    def open(self, sid, cell=(0, 0), seq=0x100, target=0, steps=5):
        ref = ref_of(cell)
        for at_, r in ((0x10, ref), (0x18, seq)):
            self.uc.mem_write(APP + at_, struct.pack("<IH", TAG_REF, r))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", ref))
        assert self.s.call(SET_SCREEN, APP, sid, target, 0, 0)[0], self.s.b.crashes
        self.step(steps)

    def refresh(self, cell):
        """stock's own message to the screen: this cell changed"""
        self.uc.mem_write(SCRATCH + 0x300, struct.pack("<HHIHHiii", 0x66, 0, TAG_MSG, ref_of(cell), 0, 0, 0, 0))
        assert self.s.call(POST_VIEW, APP + 0x30, SCRATCH + 0x300)[0]

    def knobs(self):
        """the knob page shown: {id: the value its widget holds}, its eight big knobs then its rows"""
        v, e = self.view(), self.e
        out = {e.r16(v + 0xA628 + i * 0x3D0 + 0x94) & 0xFFFF: e.r32(v + 0xA628 + i * 0x3D0 + 0x98) for i in range(8)}
        rows = {e.r16(v + 0xE38 + k * 0x328 + 0x324) & 0xFFFF: e.r32(v + 0xE70 + k * 0x328 + 0x34)
                for k in range(e.r32(v + 0xD50 + 0x9868))}
        return out, rows

    def copy_ok(self, cell, off):
        """the view's own copy of the pad's settings = the pad's"""
        st, v = self.store(cell), self.view() + off
        n = self.e.r16(st + 0xA)
        a, b = (bytes(self.uc.mem_read(self.e.r32(x + 4) & 0xFFFFFFFF, 8 * n)) for x in (st, v))
        return self.e.r16(v + 0xA) == n and a == b


S = Screens()
S.load(main_project(S.booted))
S.step(40)
S.drawn = 0
by = {}                                                # id -> (channel, CC): pad (0,0)'s knobs, sequence (0,0)'s, (0,3)'s
owner = {}                                             # id -> its cell
for cell, ts in (((0, 0), PAD00), (0x100, SEQ), ((0, 3), [t for t in POS03 if ((0, 3), 0x8F) in EX])):
    for name, ch, num, amt in ts:
        by[name], owner[name] = (ch, num), cell
val = [20]


def move(*names):
    """the CCs of those knobs to a new value -> (passes drawn, instructions) of the move's frame and the three after it, above
    the four quiet frames before them (four: a screen that draws itself every frame or every other frame evens out)"""
    S.drawn = 0
    q = sum(a for _, a in frames(S, 4)[0])
    dq, S.drawn = S.drawn, 0
    val[0] = (val[0] + 37) % 128
    f = sum(a for _, a in frames(S, 4, lambda k: [cc(*by[n_], val[0]) for n_ in names] if k == 0 else [])[0])
    return S.drawn - dq, f - q


VIEWS = [("another pad's page", 0x18, (3, 3), "panpos", 0), ("another pad's page (it shows the same knob)", 0x18, (0, 2), "dualfilcutoff", 0),
         ("the pad's own page, a knob of another page", 0x18, (0, 0), "panpos", 0), ("the pad's MOD page", 0x13, (0, 0), "panpos", 0x62),
         ("another pad's MOD page", 0x13, (3, 3), "panpos", 0x62), ("the pad grid", 2, (0, 0), "gaindb", 0),
         ("the FX grid", 0x30, (0, 0), "panpos", 0), ("the Mixer, a knob it has not", 0x2E, (0, 0), "dualfilcutoff", 0),
         ("the pad's Waveform screen, a knob it has not", 6, (0, 0), "dualfilcutoff", 0),
         ("another pad's Waveform screen", 6, (0, 1), "dualfilcutoff", 0), ("a sequence's page", 0x1F, (0, 0), "gaindb", 0)]
cost, draws, same, stale = {}, {}, [], []
for label, sid, cell, name, tgt in VIEWS:
    S.open(sid, cell, target=tgt, steps=60 if sid == 6 else 5)   # (the Waveform screen draws its wave for a while)
    ref_ = S.picture()
    S.uc.mem_write(APP + 0x8CC4, b"\0")
    d1, c1 = move(name)
    pic1 = S.picture()
    changed = S.e.r8(APP + 0x8CC4)
    got_v = S.setting((0, 0), KNOBS[name][0]) == law(KNOBS[name][0], val[0], name == "panpos")
    d10, c10 = move(*[t[0] for t in PAD00 if t[0] not in (("gaindb", "panpos") if sid == 0x2E else
                                                            ("samstart", "samlen") if sid == 6 else
                                                            [k for k in KNOBS if cell == (0, 0) and sid == 0x18 and
                                                             k not in ("panpos", "lforate", "lfoamount")])])
    pic2 = S.picture()
    off = {V_KNOBS: 0x7D8, V_WAVE: 0x2370}.get(S.view() - S.gui)
    kept = not off or S.copy_ok(cell, off)
    S.refresh((0, 0))
    S.step(2)
    pic3 = S.picture()
    cost[label], draws[label] = (c1, c10), (d1, d10)
    if pic1 != ref_ or pic2 != ref_ or changed != 1 or not got_v:
        same.append((label, pic1 == ref_, pic2 == ref_, changed, got_v))
    if pic3 != pic2 or not kept:
        stale.append((label, pic3 == pic2, kept))
print("  a CC move the screen does not show: instructions above quiet frames, one move / all the pad's hidden knobs in one "
      "frame: " + ", ".join(f"{k}: {a:,} / {b:,}" for k, (a, b) in cost.items()))
check("a moved knob the screen shown does not show: no pass drawn (" + ", ".join(cost) + "), one move or all in a frame",
      not any(a or b for a, b in draws.values()), draws)
OWN = ("the pad's own page, a knob of another page", "the pad's Waveform screen, a knob it has not")
check("... at most 1,500 instructions above quiet frames for a move, 12,000 for a frame with up to 11 of them (on the "
      "pad's own knob page and Waveform screen 6,000 / 15,000: their copy of its settings kept up, ccvis.c's look at "
      "its slots)",
      all(a <= (6000 if k in OWN else 1500) and b <= (15000 if k in OWN else 12000) for k, (a, b) in cost.items()), cost)
check("... the picture the same, the setting the law's value, the project marked changed", not same, same)
check("... nothing stale: stock's refresh forced afterwards changes no pixel, the view's own copy of the pad's settings "
      "is the pad's", not stale, stale)
# the pages opened afterwards: every knob of theirs has the moved value
S.open(2)
opened, seen_ids = [], set()
move(*[t[0] for t in PAD00], *[t[0] for t in SEQ])
S.step(2)
for sid in (0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1D):
    S.open(sid, (0, 0))
    big, rows = S.knobs()
    for name, *_ in PAD00:
        pid = KNOBS[name][0]
        for w in (big if sid in (0x18, 0x1A, 0x1B) else {}, rows):
            if pid in w:
                seen_ids.add(name)
                room_ = max(10, (KNOBS[name][2] - KNOBS[name][1]) // 100) if w is rows else 0   # (a row: + a turn's step)
                have = S.setting((0, 0), pid)
                if abs(w[pid] - have) > room_ or have != law(pid, val[0], dict((t[0], t[3]) for t in PAD00)[name] < 0):
                    opened.append((hex(sid), name, w[pid], S.setting((0, 0), pid)))
    a_ = S.picture()
    S.refresh((0, 0))
    S.step(2)
    if a_ != S.picture():
        opened.append((hex(sid), "a refresh changes the page"))
check(f"moved while the grid was shown, then each of the pad's pages opened: {len(seen_ids)} knobs hold the moved values, "
      "a refresh changes no pixel", not opened and len(seen_ids) >= 9 and not any(b for a, b in draws.values()),
      (opened[:4], sorted(seen_ids), draws))
# a knob the page shows: it follows; all the moves of a frame, one build
S.open(0x18, (0, 0))
d1, c1 = move("dualfilcutoff")
v1, w1 = S.knobs()[0].get(0xC8), law(0xC8, val[0], 0)
S.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiIi", 0x6E, 0, TAG_MSG, 0, 0, 0xC8, 77, 0))
q_ = sum(a for _, a in frames(S, 4)[0])
S.s.call(0x080A1718, APP, SCRATCH + 0x7C0)             # a hand turn's message to the app: the reference
hand = sum(a for _, a in frames(S, 4)[0]) - q_
d4, c4 = move("dualfilcutoff", "res", "envattack", "envdecay")
kn = S.knobs()[0]
ok4 = all(kn.get(KNOBS[n_][0]) == law(KNOBS[n_][0], val[0], 0) for n_ in ("dualfilcutoff", "res", "envattack", "envdecay"))
print(f"  a CC move of a knob shown (the pad's Main page): {c1:,} instructions above quiet frames, a hand turn's message "
      f"{hand:,}; four knobs of the page moved in one frame {c4:,}")
check("a knob the page shows: it has the moved value, one frame's passes, at most a hand turn's cost + 10,000; four of "
      "them moved in a frame: one build (at most a move + 25,000), each at its value",
      v1 == w1 and d1 > 0 and c1 <= hand + 10_000 and d4 == d1 and c4 <= c1 + 25_000 and ok4,
      (v1, w1, d1, c1, hand, d4, c4, ok4))
# the screens that show a knob: the move reaches them (the picture moves, a refresh forced afterwards changes no pixel)
SHOWN = [("the Mixer", 0x2E, (0, 0), ("gaindb",), 0), ("the Mixer's Pan", 0x2E, (0, 0), ("panpos",), 0),
         ("the LFO page", 0x1A, (0, 0), ("lforate", "lfoamount"), 0), ("the Conf page", 0x1C, (0, 0), ("panpos",), 0),
         ("a sequence's screen", 0x1F, (0, 0), ("notesteplen", "notestepcount"), 0),
         ("its step screen", 0x1E, (0, 0), ("notesteplen", "notestepcount"), 0),
         ("the piano roll", 0x12, (0, 0), ("notestepcount",), 0),
         ("the sequences' overview", 0x2C, (0, 0), ("notestepcount",), 0)]
if "samstart" in by:
    SHOWN += [("the Pos page (Start, Length)", 0x19, (0, 3), ("samstart", "samlen"), 0),
              ("the Waveform screen (Start)", 6, (0, 3), ("samstart",), 0)]
late, moved_px = [], []
S.open(0x18, (0, 2))                                   # moves of three pads in one frame, the shown pad's last
p0 = S.picture()
S.midi(*[cc(0, t[2], 88) for t in PAD00[4:6]], *[cc(t[1], t[2], 88) for t in PAD01], *[cc(0, t[2], 88) for t in PAD02[:2]])
S.step(3)
p1, kn = S.picture(), S.knobs()[0]
S.refresh((0, 2))
S.step(2)
check("moves on three pads in one frame, the last pad's page shown: that page has its two (Level, Filter), a refresh "
      "changes no pixel", p1 != p0 and p1 == S.picture() and (kn.get(0x04), kn.get(0xC8)) == (law(0x04, 88, 0), law(0xC8, 88, 0)),
      (p1 != p0, kn.get(0x04), kn.get(0xC8)))
for label, sid, cell, names, _ in SHOWN:
    S.open(sid, cell, steps=60 if sid == 6 else 5)
    p0 = S.picture()
    move(*names)
    p1 = S.picture()
    S.refresh(owner[names[0]])
    S.step(2)
    if S.picture() != p1:
        late.append(label)
    if p1 != p0:
        moved_px.append(label)
check("a knob another screen shows (" + ", ".join(x[0] for x in SHOWN) + "): stock's refresh forced after the move "
      "changes no pixel; the Mixer's two, the LFO page, the sequence's screens and Start's drew the new value (the Conf page's Pan "
      "row is further down its list)",
      not late and {x[0] for x in SHOWN[:6] + SHOWN[8:]} - {"the Conf page"} <= set(moved_px), (late, moved_px))
# a screen about to open when the move comes: stock's message stays in the ring
S.open(2)
S.midi(cc(*by["dualfilcutoff"], 3))
S.uc.reg_write(UC_ARM_REG_FPSCR, S.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
assert S.s.audio_block()
for at_ in (0x10,):
    S.uc.mem_write(APP + at_, struct.pack("<IH", TAG_REF, 0))
S.s.call(SET_SCREEN, APP, 0x18, 0, 0, 0)
S.s.call(S.sym["cca_frame"], on="gui")
w_ = S.e.r32(APP + 0x30 + 0xC04)
left = S.e.r16(APP + 0x30 + ((w_ - 1) & 127) * 24)
S.step(4)
check("a move while a screen is about to open (its message waits): stock's refresh is left, the page opens with the "
      "moved value", left == 0x66 and S.knobs()[0].get(0xC8) == law(0xC8, 3, 0) == S.setting((0, 0), 0xC8),
      (hex(left), S.knobs()[0].get(0xC8)))
# the empty message in every screen's handler
wrote, seen_v = [], {}


def wr(uc, acc, a, sz, v, _):
    sp = uc.reg_read(UC_ARM_REG_SP)
    if not sp - 0x100 <= a < sp + 0x1000:
        wrote.append((hex(a), hex(uc.reg_read(UC_ARM_REG_PC))))


for sid in (1, 2, 4, 6, 8, 9, 0x10, 0x12, 0x13, 0x17, 0x18, 0x1F, 0x23, 0x25, 0x2B, 0x2C, 0x2D, 0x2E, 0x30, 0x31, 0x34, 0x36, 0x37):
    S.open(sid, 0x300 if sid == 0x23 else (0, 0), steps=2)
    v_ = S.view()
    fn = S.e.r32((S.e.r32(v_) & 0xFFFFFFFF) + 0x34) & 0xFFFFFFFF
    S.uc.mem_write(SCRATCH + 0x300, struct.pack("<HHIHHIii", 0, 0, TAG_MSG, 0, 0, 0x59545045, 0, 0))
    h_ = S.uc.hook_add(UC_HOOK_MEM_WRITE, wr)
    assert S.s.call(fn, v_, SCRATCH + 0x300)[0], S.s.b.crashes
    S.uc.hook_del(h_)
    seen_v[v_] = fn
check(f"the empty message (id 0) in the handlers of {len(seen_v)} views: no word written outside the stack", not wrote and
      len(seen_v) >= 20, (wrote[:4], len(seen_v)))
crash_s = S.s.b.crashes
# ---- the screen of a Slicer pad: Slice moved by a CC (T) as by a hand (TH: the Waveform screen's own knob, the Pos page's)
T, TH = Screens(), Screens()                          # (both new: a screen keeps its zoom and its picked row)
XS = lambda u: project(u.booted, {(0, 1): ("b.wav", "slicer", [cslot(("actslice", 5, 21, 1000)), cslot(("slicestepmode", 5, 22, 1000))]),  # noqa: E731
                                  (0, 0): ("a.wav", "", []), (0, 2): ("b.wav", "slicer", [])})
for u in (T, TH):
    u.load(XS(u))
    u.step(40)
    u.drawn = 0


def wave_msg(u, pid, v):
    """a knob of the Waveform screen turned: its message to the view (stock's FUN_080a66dc)"""
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiI", 0x3D, 0, 0, 0, 0, v, pid) + bytes(8))
    assert u.s.call(0x080A66DC, u.view(), SCRATCH + 0x7C0)[0], u.s.b.crashes


wv = []
for u in (T, TH):
    u.open(6, (0, 1), steps=60)
for zoom, v in ((None, 64), (None, 127), (14, 0), (14, 100), (14, 30), (0, 90)):   # (level 14: 32 frames a pixel: slices off the screen)
    if zoom is not None:
        for u in (T, TH):
            wave_msg(u, 0x3E2, zoom)
            u.step(30)
    want_ = law(0x4E, v, 0, 8)
    T.midi(cc(5, 21, v))
    T.step(1)
    TH.step(1)
    wave_msg(TH, 0x4E, want_)
    for u in (T, TH):
        u.step(60)
    a_, b_ = T.picture(), TH.picture()
    st_ = [(u.e.r32(u.view() + 0x47E4), u.e.r32(u.view() + 0x38 + 0x244), u.setting((0, 1), 0x4E)) for u in (T, TH)]
    T.refresh((0, 1))
    T.step(2)
    wv.append((zoom, v, a_ == b_, st_[0] == st_[1], st_[0][0] == st_[0][2] == want_, T.picture() == a_, st_))
check("the Waveform screen of the pad: Slice by CC draws what the hand's turn of its Slice knob draws (the number, the slice "
      "marked, Start / End, the wave scrolled to a slice off the screen), a refresh changes no pixel",
      all(all(x[2:6]) for x in wv) and len({x[6][0][1] for x in wv}) >= 3, [x for x in wv if not all(x[2:6])][:3] or wv)
q_ = sum(a for _, a in frames(T, 4)[0])
c_cc = sum(a for _, a in frames(T, 4, lambda k: [cc(5, 21, 10)] if k == 0 else [])[0]) - q_
q_ = sum(a for _, a in frames(TH, 4)[0])
wave_msg(TH, 0x4E, 3)
c_hand = sum(a for _, a in frames(TH, 4)[0]) - q_
for u in (T, TH):
    u.open(0x19, (0, 1))                               # the Pos page: Slice, its Direction row, Slice Seq
ps = []
for v in (100, 0, 64):
    T.midi(cc(5, 21, v), cc(5, 22, v))
    T.step(3)
    TH.step(1)
    TH.app_set((0, 1), 0x4E, law(0x4E, v, 0, 8))
    TH.app_set((0, 1), 0xA2, law(0xA2, v, 0))
    TH.step(2)
    ps.append((v, T.picture() == TH.picture(), {k: w for k, w in T.knobs()[1].items() if k in (0x4E, 0xA2)}))
q_ = sum(a for _, a in frames(T, 4)[0])
p_cc = sum(a for _, a in frames(T, 4, lambda k: [cc(5, 21, 20)] if k == 0 else [])[0]) - q_
TH.app_set((0, 1), 0x4E, 7)
TH.step(4)
q_ = sum(a for _, a in frames(TH, 4)[0])
TH.app_set((0, 1), 0x4E, law(0x4E, 20, 0, 8))
p_hand = sum(a for _, a in frames(TH, 4)[0]) - q_
print(f"  Slice by CC, instructions above quiet frames: the Waveform screen {c_cc:,} (a hand's turn {c_hand:,}), the Pos page {p_cc:,} "
      f"(a hand's {p_hand:,})")
check("the Pos page: Slice, the Direction of that slice and Slice Seq as after the hand's turns, pixel for pixel; both pages "
      "cost at most a hand's turn + 10,000", all(x[1] for x in ps) and c_cc <= c_hand + 10_000 and p_cc <= p_hand + 10_000,
      (ps, c_cc, c_hand, p_cc, p_hand))
hid = []
for label, sid, cell, tgt in (("another pad's page", 0x18, (0, 0), 0), ("another Slicer's Pos page", 0x19, (0, 2), 0),
                              ("the pad's Main page", 0x18, (0, 1), 0), ("another pad's MOD page", 0x13, (0, 0), 0x62),
                              ("the pad grid", 2, (0, 1), 0), ("the FX grid", 0x30, (0, 1), 0), ("the Mixer", 0x2E, (0, 1), 0),
                              ("another Slicer's Waveform screen", 6, (0, 2), 0), ("a sequence's screen", 0x1F, (0, 1), 0),
                              ("a step screen", 0x1E, (0, 1), 0), ("the piano roll", 0x12, (0, 1), 0),
                              ("the keys", 0x2B, (0, 1), 0)):
    T.open(sid, cell, target=tgt, steps=60 if sid == 6 else 5)
    a_ = T.picture()
    T.drawn = 0
    frames(T, 4)
    d_, T.drawn = T.drawn, 0
    v = 5 + 9 * len(hid)
    frames(T, 4, lambda k: [cc(5, 21, v), cc(5, 22, v)] if k == 0 else [])
    d_ = T.drawn - d_
    b_ = T.picture()
    ok_ = T.setting((0, 1), 0x4E) == law(0x4E, v, 0, 8) and T.setting((0, 1), 0xA2) == law(0xA2, v, 0)
    kept = T.view() - T.gui != V_KNOBS or T.copy_ok(cell, 0x7D8)
    T.refresh((0, 1))
    T.step(2)
    hid.append((label, d_, a_ == b_, T.picture() == b_, ok_, kept))
check("Slice and Slice Seq moved while the screen shows neither (" + ", ".join(x[0] for x in hid) + "): no pass drawn, the same "
      "picture, nothing stale", all(x[1:] == (0, True, True, True, True) for x in hid), [x for x in hid if x[1:] != (0, True, True, True, True)])
crash_s = crash_s or T.s.b.crashes or TH.s.b.crashes
check("no crash (units S, T and TH)", not crash_s, crash_s)

# ---------------------------------------------------------------- 13. a CC, then a hand's turn (unit S)
P4 = [("samstart", 7, 80, 1000), ("samlen", 7, 81, -400), ("loopstart", 7, 82, 1000), ("loopend", 7, 83, 1000)]
SLC = [("actslice", 5, 21, 1000)]
AT13 = {(0, 0): PAD00, (0, 1): SLC + [("gaindb", 5, 23, 1000)], (0, 2): PAD02, (1, 0): PAD10, (0, 3): P4, 0x100: SEQ}
X13 = cell_params(project(S.booted, {(0, 0): ("a.wav", "", [cslot(t) for t in PAD00]), (0, 1): ("b.wav", "slicer", [cslot(t) for t in AT13[0, 1]]),
                                     (0, 2): (None, 'wtwave="1" wtdecay="14" ', [cslot(t, 1) for t in PAD02]),
                                     (1, 0): (None, 'oscshape="1" wtdecay="14" ', [cslot(t) for t in PAD10]),
                                     (0, 3): ("c.wav", "", [cslot(t) for t in P4])}, None, {(0, 0): [cslot(t) for t in SEQ]}),
                  (0, 3), loopmode=1, loopmodes=1)                      # (Loop on: the Waveform screen draws its points)
ST13 = {}
FR13 = {"samstart": 48000, "samlen": 48000, "loopstart": 48000, "loopend": 48000, "actslice": 8}


def cell_sets(ref):
    """every setting of a cell's store, read at once: {id: value}"""
    st = ST13.setdefault(ref, 0) or ST13.update({ref: S.store(ref)}) or ST13[ref]
    n = S.e.r16(st + 0xA)
    w = struct.unpack("<" + "Ii" * n, bytes(S.uc.mem_read(S.e.r32(st + 4) & 0xFFFFFFFF, 8 * n)))
    return {i & 0xFFFF: v for i, v in zip(w[::2], w[1::2])}


def view_msg(typ, ref=0, x=0, a=0):
    """a message to the screen shown, as the GUI task hands it over, and the frame after it"""
    S.uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHHHhH", typ, 0, TAG_MSG, ref, 0, x, 0, a, 0) + bytes(8))
    v = S.view()
    assert S.s.call(S.e.r32((S.e.r32(v) & 0xFFFFFFFF) + 0x34) & 0xFFFFFFFF, v, SCRATCH + 0x6C0)[0], S.s.b.crashes
    assert S.s.gui_frame(), S.s.b.crashes


def detent(i, d, a=400):
    view_msg(0x32, x=i, a=a * d)


def ccs13(cell, u, drop=()):
    """the cell's CCs, all in one frame, to value u (Loop Start a third of it: below Loop End)"""
    S.midi(*[cc(t[1], t[2], u // 3 if t[0] == "loopstart" else u) for t in AT13[cell] if t[0] not in drop])
    S.step(3)


CORNERS = [(i, d) for i in range(4) for d in (1, -1, -1)]
ROWS = [(0, -1)] * 14 + [q for _ in range(14) for q in ((1, 1), (1, -1), (1, -1), (0, 1))] + [(0, -1)] * 28   # (a list: from its top, row by row)
TURNED = [("the Main page", 0x18, (0, 0), CORNERS, "gaindb dualfilcutoff pitch res"), ("the LFO page", 0x1A, (0, 0), CORNERS, "lforate lfoamount"),
          ("the Conf page", 0x1C, (0, 0), ROWS, "panpos"), ("the Pos page", 0x19, (0, 3), ROWS, "samstart samlen loopstart loopend"),
          ("the Mixer", 0x2E, (0, 0), CORNERS, "gaindb panpos"), ("the Waveform screen", 6, (0, 3), CORNERS, "samstart samlen loopstart loopend"),
          ("a Wavetable's shape screen", 6, (0, 2), CORNERS, "wtpos wtsweep"),
          ("an Oscillator's shape screen", 6, (1, 0), CORNERS, "oscwidth oscsub oscfm"),
          ("a sequence's screen", 0x1F, 0x100, CORNERS, "notesteplen notestepcount"),
          ("its step screen", 0x17, 0x100, ROWS, "notesteplen notestepcount"),
          ("the cell knob page on a pad", 0x23, (0, 0), CORNERS, "gaindb dualfilcutoff pitch res")]


finger = []


def touch_read():
    S.uc.mem_write(S.e.arg(1), struct.pack("<H2x", len(finger)) + b"".join(struct.pack("<hhB7x", x, y, f) for f, x, y in finger))
    S.e.ret(1)


S.e.stubs[0x08042548] = touch_read                         # (stock's touch controller read)
DRAGS = {0x18: [(40, 170), (40, 60), (120, 170), (120, 60)], 0x1A: [(120, 170)]}      # (Level, Filter, Pitch, Res; LFO Depth)


def turned13(sid, cell, ops, u, while_up, pic=False):
    """the screen up when the CCs move (or opened after them), then the hand's detents: [every setting of the cell, ..], glass"""
    st, n = S.store(cell), S.e.r16(S.store(cell) + 0xA)
    was = bytes(S.uc.mem_read(S.e.r32(st + 4) & 0xFFFFFFFF, 8 * n))
    S.open(2, steps=1)
    ccs13(cell, 40)
    w = 5 if sid != 6 else 8
    if while_up:
        S.open(sid, cell, steps=w)
        ccs13(cell, u)
    else:
        ccs13(cell, u)
        S.open(sid, cell, steps=w + 3)
    if pic:
        return S.picture()
    out, drags = [cell_sets(cell)], DRAGS.get(sid, ())
    for k, (i, d) in enumerate(ops):
        if k % 8 == 7:
            S.step()                                       # (an audio block: the engine takes the commands of the turns)
        detent(i, d, 200 if ops is ROWS and not i else 400)    # (a list's scroll: a row at a time)
        out.append(cell_sets(cell))
    for f in drags:
        for k in range(4):                                 # a finger down on the knob, drawn up, off
            finger[:] = [(0, f[0] + 3 * k, f[1] + 4 * k)]
            S.step()
        finger.clear()
        S.step(2)
        out.append(cell_sets(cell))
    S.uc.mem_write(S.e.r32(st + 4) & 0xFFFFFFFF, was)      # (the other knobs the detents turned: both runs start alike)
    return out


def run13(rows, u):
    jump, vac, off = [], [], []
    for label, sid, cell, ops, names in rows:
        u = 90 if sid == 6 and u == 127 else u             # (Start at the sample's end leaves Length no room)
        a, b = (turned13(sid, cell, ops, u, w) for w in (False, True))
        neg = {t[0]: t[3] < 0 for t in AT13[cell]}
        for n in names.split():
            pid = KNOBS[n][0]
            L_ = law(pid, u // 3 if n == "loopstart" else u, neg[n], FR13.get(n, 48000))
            va, vb = ([q[pid] for q in l] for l in (a, b))
            if vb[0] != L_:
                off.append((label, n, vb[0], L_))
            if len(set(va)) < 2 or (DRAGS.get(sid) and u != 127 and n != "lforate" and len(set(va[len(ops):])) < 2):
                vac.append((label, n))                     # (its encoder did not turn it: nothing checked)
            if va != vb:
                k = next(k for k in range(len(va)) if va[k] != vb[k])
                jump.append((label, n, f"at {vb[0]}, turn {k} {ops[k - 1:k]}: {vb[k - 1]} -> {vb[k]}, the screen opened after the CC {va[k]}"))
    return jump, vac, off


S.load(X13)
S.step(20)
pic13 = []
for label, sid, cell, _, _ in TURNED:
    if sid != 6:                                           # (the Waveform screen draws its wave for a while: its picture below)
        a, b = (turned13(sid, cell, (), 100, w, True) for w in (False, True))
        if a != b:
            pic13.append((label, sum(x != y for p, q in zip(a, b) for x, y in zip(p, q))))
check("the CCs of a cell move the knobs of the screen shown: the picture is the one of the screen opened after them", not pic13, pic13)
jump, vac, off = run13(TURNED, 100)
check(f"a CC moves the knobs of the screen shown (all of the cell's in one frame), then a hand's detents, up then down, on every "
      f"encoder and row, and a finger's drags on the Main and LFO pages ({', '.join(r_[0] for r_ in TURNED)}): each turn goes on from the controller's value, as on the "
      "screen opened after the CC; the settings the CCs set are the law's", not jump and not vac and not off, (jump[:8], vac, off))
# another pad picked on the Mixer, another sequence's screen: the CC's knob is not theirs; then this one's
LV, CNT, seen13 = 0x04, 0x86, []
S.open(2, steps=1)
ccs13((0, 0), 40)
S.app_set((0, 1), LV, -20000)
S.step(2)
S.open(0x2E, (0, 0))
view_msg(0x63, ref_of((0, 1)))                             # pad (0,1) picked
ccs13((0, 0), 90)
detent(0, 1)
seen13.append((S.setting((0, 0), LV), S.setting((0, 1), LV)))
view_msg(0x63, ref_of((0, 0)))                             # (0,0) picked
detent(0, 1)
seen13.append((S.setting((0, 0), LV), S.setting((0, 1), LV)))
L9 = law(LV, 90, 0)
S.open(0x1F, 0x101, seq=0x101)
own = S.setting(0x101, CNT)
ccs13(0x100, 90)
detent(1, 1)
seen13.append((S.setting(0x100, CNT), S.setting(0x101, CNT) - own))
S.open(0x1F, 0x100)
detent(1, 1)
seen13.append((S.setting(0x100, CNT), S.setting(0x101, CNT) - own))
N9 = law(CNT, 90, 0)
want13 = [(L9, -19500), (L9 // 100 * 100 + 500, -19500), (N9, 1), (N9 + 1, 1)]
S.open(2, steps=1)
S.midi(cc(5, 21, 10))
S.step(3)
S.open(6, (0, 1), steps=60)                                # a Slicer's Waveform screen: its Slice knob
S.midi(cc(5, 21, 100))
S.step(4)
sl13 = [S.setting((0, 1), 0x4E)]
for d in (1, -1, -1):
    detent(0, d)
    sl13.append(S.setting((0, 1), 0x4E))
check("Slice moved by its CC on a Slicer's Waveform screen: the detents go on from it", sl13 == [law(0x4E, 100, 0, 8) + k for k in (0, 1, 0, -1)],
      sl13)
check("another pad picked on the Mixer (another sequence's screen up) when the CC moves: a detent turns that one from its own value; "
      "this one picked (opened): from the controller's", seen13 == want13, (seen13, want13))
# Start, Length, Loop Start, Loop End, each moved ALONE on the Waveform screen of a looped pad
alone = []
S.open(2, steps=1)
S.midi(cc(7, 82, 20), cc(7, 83, 120), cc(7, 80, 10), cc(7, 81, 30))
S.step(3)
S.open(6, (0, 3), steps=60)
for t in P4:
    p0 = S.picture()
    S.midi(cc(t[1], t[2], 70))
    S.step(4)
    p1 = S.picture()
    S.refresh((0, 3))
    S.step(2)
    alone.append((t[0], p1 != p0, S.picture() == p1))
check("Start, Length, Loop Start and Loop End of a looped pad each moved ALONE by its CC, the Waveform screen up: it draws the move, "
      "stock's refresh forced afterwards changes no pixel", all(x[1:] == (True, True) for x in alone), alone)
# the same with the transport running
ts_, clk_ = 0x08069A94, 0x24037038
S.e.stub(ts_)                                              # (stock's stop clears the clock's playing byte: held off, and set)
S.uc.mem_write(clk_ + 0x38, b"\1")
S.step(4)
c0_ = bytes(S.uc.mem_read(clk_ + 0x30, 8))
S.step(4)
runs_ = bytes(S.uc.mem_read(clk_ + 0x30, 8)) != c0_
RUN13 = [r_ for r_ in TURNED if r_[0] in ("the Main page", "the Mixer", "a sequence's screen", "its step screen", "the Waveform screen")]
jump, vac, off = run13(RUN13, 127)
check(f"a CC moves a knob of the screen shown, the transport running, then a hand's detents ({', '.join(r_[0] for r_ in RUN13)}; the "
      "top of the range): each turn goes on from the controller's value, as on the screen opened after the CC",
      runs_ and not jump and not vac and not off, (runs_, jump[:6], vac, off))
del S.e.stubs[ts_]
assert S.s.call(ts_, clk_, on="audio")[0]
S.step(8)
crash_s = crash_s or S.s.b.crashes
check("no crash (unit S, section 13)", not crash_s, crash_s)

# ---------------------------------------------------------------- 14. a EUCLID sequence's Step Count; a project loaded again (unit S)
EU14, PA14, MO14 = 0x100, 0x101, 0x102                     # sequences (0,0) EUCLID, (0,1) PADS, (0,2) MOD; channel 6, layer A
S14 = {(EU14, 0): (61, 1000), (EU14, 2): (62, -700), (PA14, 0): (63, 1000), (PA14, 2): (64, -1000), (MO14, 0): (65, 500),   # and C:
       (MO14, 2): (66, -1000)}                             # {(sequence, layer): (its Step Count's CC, Amount)}
LEN14 = ("notesteplen", 6, 60, 1000)                       # Step Len of the EUCLID one's layer A


def project14(b_, pads=True, act=0):
    x = project(b_, {(0, 0): ("a.wav", "", [cslot(t) for t in PAD00])} if pads else {}).decode()
    for (c, ly), (n, a) in S14.items():
        m = re.search(rf'<cell row="0" column="{c & 3}" layer="1" seqsublayer="{ly}" type="noteseq">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        if not ly and c == EU14:
            prm = 'euclid="1" ' + prm
        if not ly and c == PA14 and act:                   # (its active layer: C)
            assert 'activeseqlayer="0"' in prm, prm
            prm = prm.replace('activeseqlayer="0"', f'activeseqlayer="{act}"')
        if not ly and c == MO14:
            prm = re.sub(r'dispmode="\d"', 'dispmode="3"', prm)
        sl = [cslot(("notestepcount", 6, n, a))] + ([cslot(LEN14)] if (c, ly) == (EU14, 0) else [])
        x = x.replace(m.group(0), m.group(0).replace(m.group(2), prm) + "".join(m.group(1) + q + "\n" for q in sl))
    return x.encode()


def cnt14(c, ly, pid=0x86):
    v = S.s.call(0x08093E9C, APP + 0x1C00 + (c >> 4 & 3) * 0x370 + (c & 3) * 0xB0 + ly * 0x2C, pid)[1] & 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def eng14(c, ly):
    """the engine's Step Count of that layer (its pattern's int + 4, as the player reads it @0x0805dd08)"""
    return S.e.r32(Q14[0x10000 | (c >> 4 & 3) << 8 | c & 3] + 0x320 + 0x48 * ly + 4)


def law14(u, a, top):
    """1 .. top: CC 0 = 1, 64 = the middle (32 of 64, 128 of 256), 127 = top"""
    u, m = 127 - u if a < 0 else u, (1 + top) >> 1
    return m + ((top - m) * (u - 64) + 31) // 63 if u >= 64 else 1 + ((m - 1) * u + 32) // 64


def pick14(c, i):
    """the piano roll's Mode list, as a finger picks it: 0 PADS, 1 KEYS, 2 EUCLID, 3 MOD"""
    S.open(0x12, c, seq=c)
    pv = S.gui + 0x45E40
    for b in (pv + 0xE230, pv + 0xE2D0 + 0x34 + i * 0xA0):
        S.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        for f in (0x080A3834, 0x080A3898):
            assert S.s.call(f, b, SCRATCH + 0x800, 0)[0], S.s.b.crashes
            S.step(2)
    S.step(4)


X14 = project14(S.booted)
S.open(2, steps=1)
S.load(X14, 110)
S.step(45)
mem = bytes(S.uc.mem_read(0xC0000000, 0x2000000))
Q14, i_ = {}, -1
while (i_ := mem.find(struct.pack("<I", 0x080D0744), i_ + 1)) >= 0:
    q_ = struct.unpack_from("<I", mem, i_ + 0x18)[0] if i_ % 4 == 0 else 0
    if q_ & ~0x303 == 0x10000:
        Q14[q_] = 0xC0000000 + i_
del mem
FLAG14 = [cnt14(c, 0, 0x195) & 0xFF for c in (EU14, PA14, MO14)], [cnt14(c, 0, 0xB7) for c in (EU14, PA14, MO14)]
saved14 = [cnt14(c, ly) for c, ly in S14]
law_, eng_, oth_, scr_, hand_ = [], [], [], [], []
for ly in (0, 2, 0):
    for c in (EU14, PA14, MO14):
        S.app_set(c, 0xC0, ly)                             # the sequence screen's layer button
    S.step(40)
    for u in (100, 0, 1, 32, 63, 64, 65, 127, 126) if not ly else (127, 0, 64, 63, 90):
        idle = {c: cnt14(c, 2 - ly) for c in (EU14, PA14, MO14)}
        S.midi(*[cc(6, S14[c, ly][0], u) for c in (EU14, PA14, MO14)])   # (the slots of the layer shown, no other)
        S.step(5)
        for c in (EU14, PA14, MO14):
            w = law14(u, S14[c, ly][1], 64 if c == EU14 else 256)
            if cnt14(c, ly) != w:
                law_.append((hex(c), "AC"[ly > 0], u, cnt14(c, ly), w))
            if eng14(c, ly) != w:
                eng_.append((hex(c), "AC"[ly > 0], u, eng14(c, ly), w))
            if cnt14(c, 2 - ly) != idle[c]:
                oth_.append((hex(c), "AC"[ly > 0], u))
    # the screens: the CC while it is up, against the screen opened after it; then the hand's detents
    for sid, at_ in ((0x1F, 0xA08), (0x17, 0xE90)):
        for c in (EU14, PA14, MO14):
            n, a = S14[c, ly]
            for u in (20, 127, 0):
                w, top = law14(u, a, 64 if c == EU14 else 256), 64 if c == EU14 else 256
                S.open(sid, c, seq=c)
                S.midi(cc(6, n, 50))
                S.step(3)
                S.midi(cc(6, n, u))
                S.step(4)
                kn, p_ = (S.e.r16(S.view() + at_ + 0x14), S.e.r32(S.view() + at_ + 0x34), S.e.r32(S.view() + at_ + 0x150)), S.picture()
                S.open(sid, c, seq=c, steps=7)
                # (stock's sequence screen opens with layer A's Step Count, whichever layer is active: no picture there on C)
                same_ = S.picture() == p_ or bool(sid == 0x1F and ly and c != EU14)
                if kn != (0x86, w, top) or not same_:
                    scr_.append((hex(sid), hex(c), "AC"[ly > 0], u, kn, (0x86, w, top), same_))
                if sid == 0x1F:
                    S.midi(cc(6, n, 50))
                    S.step(3)
                    S.midi(cc(6, n, u))
                    S.step(4)
                    got_, x_ = [], [w]
                    for d in (1, 1, -1, -1, -1) if w == 1 else (-1, -1, 1, 1, 1):
                        detent(1, d)
                        S.step()
                        got_.append((cnt14(c, ly), eng14(c, ly)))
                        x_.append(min(top, max(1, x_[-1] + d)))
                    if got_ != [(k, k) for k in x_[1:]]:
                        hand_.append((hex(c), "AC"[ly > 0], u, got_, x_[1:]))
S.open(2, steps=2)
check("Step Count's CC on a EUCLID, a PADS and a MOD sequence (layers A and C, a reversed Amount): 1 .. 64 on the EUCLID one (CC 0 = "
      "1, 64 = 32, 127 = 64), 1 .. 256 on the others (0 = 1, 64 = 128, 127 = 256); the other layer's stays",
      FLAG14 == ([1, 0, 0], [0, 0, 3]) and not law_ and not oth_, (FLAG14, law_[:6], oth_[:3]))
check("... the engine's pattern has the same Step Count, always", len(Q14) == 16 and not eng_, (len(Q14), eng_[:6]))
check("... the sequence's screen and its step screen, up while the CC moves: the knob holds the value, its top is 64 / 256, the "
      "picture is the one of the screen opened after it", not scr_, scr_[:5])
check("... then a hand's detents: each goes on from the controller's value, one step a detent, stopping at the top (64 / 256) and at "
      "1; the engine too", not hand_, hand_[:4])
# a layer picked (the first loop above: its own CC, sent alone, moves it): its knobs stay as they are, a hand's turn too
S.midi(*[cc(6, n, 100) for n, _ in S14.values()])
S.step(5)
S.app_set(PA14, 0x86, 33)                                  # layer A by hand
S.step(3)
pick_ = []
for ly in (2, 0, 2, 0):
    S.app_set(PA14, 0xC0, ly)
    S.step(40)
    if ly and not pick_:
        S.app_set(PA14, 0x86, 77)                          # layer C by hand
        S.step(3)
    pick_.append((cnt14(PA14, 0), cnt14(PA14, 2)))
S.midi(cc(6, 63, 101))
S.step(5)
pick_.append(cnt14(PA14, 0))
check("another layer picked and back: the Step Counts a hand has set stay (no controller has moved); the next CC moves it",
      pick_ == [(33, 77)] * 4 + [law14(101, 1, 256)], pick_)
# the Mode changed after the CC: what the hand's knob has then (euclid.c steps_fit), nothing from the CC until it moves
sets14 = []
h14 = S.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: sets14.append(uc.reg_read(fwrig.arm_const.UC_ARM_REG_R2)), begin=0x0809FA50, end=0x0809FA50)
S.uc.ctl_flush_tb()


def mode14(i, wait=45):
    sets14.clear()
    pick14(PA14, i)
    S.step(wait)
    return cnt14(PA14, 0), eng14(PA14, 0), sum(k in (0x85, 0x86) for k in sets14)


def cc14(u):
    S.midi(cc(6, 63, u))
    S.step(4)
    return cnt14(PA14, 0)


got14 = [cc14(100), mode14(2), cnt14(PA14, 0, 0x195), cc14(101), mode14(0), cc14(102), mode14(2), cc14(127), mode14(0),
         cc14(126), mode14(1), cc14(127), mode14(0)]
w14 = [law14(100, 1, 256), (64, 64, 0), 1 | law14(100, 1, 256) << 8, law14(101, 1, 64), (law14(101, 1, 64),) * 2 + (0,),
       law14(102, 1, 256), (64, 64, 0), 64, (law14(102, 1, 256),) * 2 + (0,), law14(126, 1, 256), (law14(126, 1, 256),) * 2 + (0,),
       256, (256, 256, 0)]
S.uc.hook_del(h14)
check("the Mode picked in the roll's list after the CC: PADS (CC 100: 201) -> EUCLID: 64, the 201 kept in its flag's setting, no set "
      "path run by the CC in the next half second; the next CC over 1 .. 64; back to PADS: that value stays (64: the kept one comes "
      "back), as after a hand's turn; KEYS: 1 .. 256", got14 == w14, (got14, w14))
# the same project loaded again and again, the controllers moved: the same result as the pads', at every load
S.open(2, steps=2)
ALL14 = [cc(6, n, 90) for n, _ in S14.values()] + [cc(6, 60, 90)] + [cc(t[1], t[2], 90) for t in PAD00]
P14 = [(KNOBS[t[0]][0], law(KNOBS[t[0]][0], 90, t[3] < 0)) for t in PAD00]
wS = [law14(90, S14[c, 0][1], 64 if c == EU14 else 256) for c in (EU14, PA14, MO14)] + [law(0x85, 90, 0)]


def load14(x, wait=45):
    S.load(x, 110)
    S.step(wait)
    return [cnt14(c, 0) for c in (EU14, PA14, MO14)] + [cnt14(EU14, 0, 0x85)], [cnt14(c, 2) for c in (EU14, PA14, MO14)]


def turn14():
    """a hand's turns, the controllers still"""
    for c, v in ((EU14, 7), (PA14, 33), (MO14, 200)):
        S.app_set(c, 0x86, v)
    S.app_set(EU14, 0x85, 2)
    S.app_set((0, 0), 0x04, -500)
    S.step(3)


S.midi(*ALL14)
S.step(3)
again14, wC = [], saved14[1::2]                            # (layer C not the active one: as saved)
NOPAD, EMPTY, LAYC = project14(S.booted, False), project(S.booted), project14(S.booted, act=2)
wL = [wS[0], saved14[2], *wS[2:]], [wC[0], law14(90, S14[PA14, 2][1], 256), wC[2]]
for nm_, x_ in (("the project", X14), ("again", X14), ("again", X14), ("only its sequences have slots", NOPAD), ("again", NOPAD),
                ("no slot at all", EMPTY), ("only its sequences have slots", NOPAD), ("the project", X14), ("sequence (0,1) on layer C", LAYC),
                ("the project", X14)):
    a_ = load14(x_)
    pads_ = [(p_, S.setting((0, 0), p_)) for p_, _ in P14]
    if x_ is EMPTY:
        ok_ = a_[0] == [16, 16, 16, 10] and not keys(S)
    else:
        ok_ = a_ == (wL if x_ is LAYC else (wS, wC)) and (x_ is NOPAD or pads_ == P14)
    if not ok_:
        again14.append((nm_, a_, pads_[:2]))
    turn14()
check("the same project loaded three times, one with slots on its sequences only, one without a slot, one with another layer active, the controllers moved before and "
      "the knobs turned by hand between: at every load a sequence's Step Len and Step Count take their controllers' values as a "
      "pad's knobs do (1 .. 64 on the EUCLID one)", saved14 == [16] * 6 and not again14, (saved14, again14[:3], (wS, wC)))
sole = []
load14(X14)
turn14()
for c in (0x100, 0x133, 0x100, 0x133):                     # a sequence alone sent to the engine (stock's send, its four layers), the
    for ly in range(4):                                    # first and the last of a load's 16, some frames apart
        S.uc.mem_write(SCRATCH + 0x300, struct.pack("<IHH", TAG_REF, c, 0))
        assert S.s.call(0x080985A0, APP, SCRATCH + 0x300, ly)[0], S.s.b.crashes
    S.step(3)
    sole.append([cnt14(q_, 0) for q_ in (EU14, PA14, MO14)] + [cnt14(EU14, 0, 0x85)])
check("a sequence alone sent to the engine (an edit, a Mode, a paste, UNDO), the first and the last of the 16 in turn: no knob turned "
      "by hand goes back to its controller", sole == [[7, 33, 200, 2]] * 4, sole)
check("no crash (unit S, section 14)", not S.s.b.crashes, S.s.b.crashes)

check("no crash (units N, H, W, Z, P, Q, K, the held pair, V, G, J, HJ, RJ, RH and C_)", not crash_n and not crash_z and not crash_p,
      (crash_n, crash_z, crash_p))

print(f"{time.time() - t0:.0f} s, {pend} pending (step 2)")
print("FAILED" if fails else "OK")
sys.exit(1 if fails else 0)
