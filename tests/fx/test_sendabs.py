"""2.7: LFO / SEQ on the FX 1 - FX 4 sends move the send along its bar from where its fader stands, a fader at 0
included (fxsend.c fxs_open12 / fxs_open_mask / fxs_mod34, fx34.c sends() / fx34_mix_b2, seqsrc.c send_ss;
all bank 2).

The law, for each send: x = clamp(fader + Sum Amount_i x v_i, 0, 1000) per mille of the bar (v: LFO -1..1 on a bipolar
wave, SEQ step / 127); gain = 10^(2 (x / 1000 - 1)), stock's own fader curve at x; not mixed at x <= 0. A send with a
LIVE REC slot that holds no take (as here) stays closed at fader 0, its LFO / SEQ slots included; with a take, or while
one is armed or recorded, it is mixed at the take's gain (2.7: test_liverec_snd.py's fader-0 checks).

Run real, the whole firmware under Unicorn (fwrig.Sim: boot, GUI / disk / audio tasks, the real loader), FZ + DN set
before every audio block (stock's reset handler sets them on the unit):
 1. bank 2 live, project P0 (the pads below, no <modsource>): 30 blocks of output = 2.6's (P0_SHA, recorded from the
    2.6 build with this script, as DRY_SHA and NOB2_SHA); the gains at stock's send mix = the fader's, bit for bit;
    the cost: bank-2 code run inside fx34_mix_b2 per block not dearer than 2.6's, inside fx34_frame per GUI frame at
    most 2.6's + 30;
    then project DRY: sends at fader 0 whose slots can never open them (Amount 0; a negative Amount on SEQ or on a
    0..1 LFO wave, LFO 1's Pos Tri / Pos Sine / Pos Square included, also with ENV +500 / VEL +300 / an Amount-0 slot
    on lfoamount; LFO 1 at lfoamount 0; SEQ up on a PADS sequence with notes, on a MOD one with no step, on one whose
    steps are 0; LIVE REC) and a fader-up send pushed down: 30 blocks of output = 2.6's (DRY_SHA), bit for bit (their
    pads keep 2.6's path: no mix buffer of their own), fxs_open12 never called, fxs_mod34 never asked at fader 0;
 2. bank 2 live, project P1 (rows 0-2 Sample pads, row 3 Slicer pads and one Clip pad; the sequence's step stubbed
    at 127, the top; LFO 2 / LFO 3 sines), 48 blocks:
    - the owner's cases, Sample, Slicer and Clip pads, FX 1 and FX 3: fader 0 + SEQ 30 % -> 30 %, + 100 % -> the top,
      + 50 % -> the middle; fader 50 % + 50 % -> the top; every block;
    - a bipolar LFO 2 at fader 0: mixed exactly where Amount x v > 0, at the law;
    - slots add up, negative Amounts: fader 80 % + SEQ -50 % -> 30 %; fader 0 + LFO 2 +50 % + SEQ -30 % -> 50 v - 30;
    - an FX 1-only and an FX 3-only modulated send at fader 0 (their pad reaches fx34_mix_b2 through the open sends
      alone);
    - stock's mix: an opened FX 1 send is mixed by stock's FUN_0804db4c on the bus stock's own FX 1 site uses
      (= FUN_0805f37c(engine + 0x128e0, 0xa)), from the pad's own output-mix buffer, once a block, never through the
      fx_send stub; a send whose fader is up is mixed exactly once a block, only through fx_send;
    - FX 2 and FX 4 at fader 0 + SEQ 40 % -> 40 % (FX 2: stock's mix on FUN_0805f37c(.., 0xb)); a bipolar LFO 3 at
      fader 0 on FX 2;
    - exactly one mix per send per block where one send of a pad is up with a slot and the other at 0 with a slot
      (Sample: FX 1 up / FX 2 at 0; Slicer: both ways round), the fader-up one through fx_send only;
    - LIVE REC: a send carrying an LREC slot with no take (FX 1 and FX 3, with an LFO 2 slot) at fader 0 stays closed,
      lr_send is never called for it (its pad's open FX 2 / FX 4 take its FX 3 through fxs_mod34's LIVE REC rule);
    - 25 SEQ slots on sends all get a state (2.6: 8), states 8.. in J3_SEQX;
    - no hole: a playing pad's FX 1 (50 % + SEQ 50 %) moved to 0 by an app message stays mixed in every block, the
      block of the move included, ~1.0 before, ~0.0998 after;
    - the audio stack's low-water mark at most 2.6's + 64 B; an opened send's bank-2 code under a ceiling; fxs_open12
      called only for sends whose fader is at 0 in that block (a modulated send whose fader is up: no call);
    - project P2, SEQ slots only (no LFO anywhere): the sends at fader 0 open (FX 1 and FX 3);
    - project NEG (faders at 0): which sends can open (fx34.c's open12 bits and pad mask) = those a slot can push up;
      a bipolar LFO 2 / 3 and LFO 1 Saw with Amount < 0 (FX 1, FX 2, FX 3, FX 4; LFO 3 Sine next to LFO 2 Sine+ on one
      pad), LFO 1 Pos Sine with its depth below 0 (ENV on lfoamount), LFO 1 Pos Tri with Amount > 0: at the law every
      block; LFO 2 Sine+ / ExpUp / Sqr+ down, LFO 1 Pos Sine down at depth 1, LFO 1 at lfoamount 0, Amount 0: never
      mixed, never handed to fxs_open12; the frame's look under a ceiling, no store look-up (fw_setting) in it, the
      entries it keeps give fw_setting's values; live edits of LFO 2's Wave, LFO 1's lfoamount / lfowave count within
      the message's two frames;
    - project WAVES (faders at 0): LFO 1 down on each bipolar wave (Saw, Rev Saw, Triangle, Sine, Square, Random),
      LFO 2 / LFO 3 down on each (those and Drift): each can open (fxs_open_mask's bits, fx34.c's pad mask) and is
      mixed at the law where Amount x v > 0; SEQ up counts only on a MOD sequence with a step above 0 (a sequence
      whose four patterns hold steps all at 0 stays closed); LFO 1 Pos Sine
      up at lfoamount 0 with VEL on its depth opens, down does not; Pos Square down at depth 300 - |LFO 3 100| - ENV
      250 opens; the frame's look under a ceiling; live: a step set to 0 and back, a sequence given a step (in pattern 1,
      in pattern 2 alone, in pattern 4 alone), a MOD bit
      off and on, a sequence switched to PADS, a store that loses lfoamount and gains it again at its end (stock's store add), a store whose
      entries moved: which sends can open follows within two frames;
    - project P34, FX 3 / FX 4 slots only: SEQ and LFO 2 (both signs) at fader 0 open at the law;
 3. bank 2 erased, P1: 30 blocks of output = 2.6's (NOB2_SHA); a send at fader 0 is never mixed.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import math
import re
import struct
import subprocess
from collections import defaultdict

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_S0, UC_ARM_REG_SP

import fwrig
from emu import RET

# 2.6 (HEAD 1a1c9c7), this script on its build: the outputs and the costs this build must keep
P0_SHA = "73aec2cc8d9db606"
NOB2_SHA = "4aea6b295a90f667"
DRY_SHA = "c541b8d635ef9bfc"
BASE_MIX34 = 719        # instructions in the audio send code a block (P0; the functions' own bodies)
BASE_FRAME34 = 1449     # instructions in fx34_frame (+ fxs_open_mask) a GUI frame (P0)
BASE_STACK = 11460      # audio stack low-water (bytes below audio_sp), P1
OPEN_MAX = 600          # bank-2 / ITCM instructions a call of fxs_open12 costs, callees included (here: 540 at
                        # most, an opened SEQ send summing 25 send SEQ states)
NEG_FRAME = 1400        # fxs_open_mask + pad_class a GUI frame, project NEG, nothing edited (here: 1263; 2.7 round
                        # 2 also called a store look-up, ~700 each, for each LFO 2 / 3 pushing down, every frame)
WAV_FRAME = 2000        # fxs_open_mask + pad_class + seq_up a GUI frame, project WAVES, nothing edited (here: 1916)

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
TAG_MSG = 0x080CFBA4
MIX = 0x0804DB4C                                   # stock's send mix: bus += src x gain (r0 bus, r1 src, s0 gain)
BUSGET = 0x0805F37C                                # stock's bus table lookup (ctx, k): k 0xa / 0xb = FX 1 / FX 2
SPAWN_B = 0x08065550                               # the class-B (Clip / Slicer) slice spawn: r0 = the engine pad
SITE_B, SITE_B_END = 0x08068C0E, 0x08068C12        # a Clip / Slicer pad's mix into its output bus (fx34_mix_b2)
LFO_STATE = 0x56800                                # lfo.h: master block + LFO_OFFSET
J3_PTR = 0x56800 + 0x3E104                         # j3.h: J3_PTR_OFFSET in the master block
J3_FXS, J3_SEQX, J3_SEQSRC = 0xB30, 0x3050, 0x4210  # j3.h
J3_STEPMOD = 0x4010                                # j3.h: struct stepmod (its MOD mask at + 0)
J3_FX34 = J3_FXS + 0x2E0                           # j3.h: struct fx34 (its pad mask at + 4)
FXS_SEQ = 0x58                                     # struct fxs: seq (FX 1 / FX 2), seq34 at + 4
OWN_SEND, SS_SIZE = 0x200, 24                      # seqsrc.c
SEQ = "seq1g0"                                     # SEQ 1, no glide (the step: stubbed below)
STEP = 127
SLICER_ROW = 3
CLIP_PADS = {(3, 1)}                               # ... (3, 1) a Clip pad (cellmode 1), the same class-B sites
# (row, col): (FX 1 fader, FX 3 fader, [(dest, src, slot, Amount)]); every FX 2 / FX 4 fader at 0
PADS = {(0, 0): (0, 0, [("fx1send", SEQ, 0, 300), ("fx3send", SEQ, 0, 300)]),       # owner: 0 + 30 % -> 30 %
        (0, 1): (0, 0, [("fx1send", SEQ, 0, 1000), ("fx3send", SEQ, 0, 1000)]),     # owner: 0 + 100 % -> the top
        (0, 2): (0, 0, [("fx1send", SEQ, 0, 500), ("fx3send", SEQ, 0, 500)]),       # owner: 0 + 50 % -> the middle
        (0, 3): (500, 500, [("fx1send", SEQ, 0, 500), ("fx3send", SEQ, 0, 500)]),   # 50 + 50 % -> the top; the hole
        (1, 0): (0, 0, [("fx1send", "lfo2", 0, 500), ("fx3send", "lfo2", 0, 500),    # bipolar LFO at 0
                        ("fx2send", "lfo3", 0, 600)]),                               # ... LFO 3 on FX 2
        (1, 1): (800, 800, [("fx1send", SEQ, 0, -500), ("fx3send", SEQ, 0, -500)]),  # 80 - 50 % -> 30 %
        (1, 2): (0, 0, [("fx1send", "lfo2", 0, 500), ("fx1send", SEQ, 1, -300),      # 0 + 50 v - 30 %
                        ("fx3send", "lfo2", 0, 500), ("fx3send", SEQ, 1, -300)]),
        (1, 3): (0, 0, [("fx1send", "lfo2", 0, 500), ("fx1send", "lv", 1, 1000),     # LIVE REC: closed at 0
                        ("fx3send", "lfo2", 0, 500), ("fx3send", "lv", 1, 1000),
                        ("fx2send", SEQ, 0, 400), ("fx4send", SEQ, 0, 400)]),         # FX 2 / FX 4 at 0 -> 40 %
        (2, 0): (300, 0, [("fx3send", SEQ, 0, 600)]),                               # FX 3 only, at 0 -> 60 %
        (2, 1): (1000, 600, []),                                                    # no slot: stock's gains
        (2, 2): (200, 200, [("fx1send", SEQ, 0, 500), ("fx3send", SEQ, 0, 500),     # 20 + 50 % -> 70 %
                            ("fx2send", "lfo3", 0, 400)]),                          # FX 1 up, FX 2 at 0: 40 v
        (2, 3): (0, 0, [("fx1send", SEQ, 0, 700)]),                                 # FX 1 only, at 0 -> 70 %
        (3, 0): (0, 0, [("fx1send", SEQ, 0, 300), ("fx3send", SEQ, 0, 300),         # Slicer: the owner's cases;
                        ("fx2send", "lfo2", 0, 300)]),                              # FX 1 at 0, FX 2 up: 50 + 30 v
        (3, 1): (0, 0, [("fx1send", SEQ, 0, 1000), ("fx3send", SEQ, 0, 1000)]),
        (3, 2): (0, 0, [("fx1send", SEQ, 0, 500), ("fx3send", SEQ, 0, 500)]),       # (FX 2 up, no slot)
        (3, 3): (500, 0, [("fx3send", SEQ, 0, 700), ("fx1send", "lfo2", 0, 300),    # FX 3 at 0 70 %, FX 1 up
                          ("fx2send", "lfo2", 0, 400)])}                            # 50 + 30 v, FX 2 at 0: 40 v
F2 = {(3, 0): 500, (3, 2): 600}                                                     # FX 2 faders (else 0)
LFO_PADS = [rc for rc, (_, _, sl) in PADS.items() if any(s[1] == "lfo2" for s in sl)]
LFO3_PADS = [rc for rc, (_, _, sl) in PADS.items() if any(s[1] == "lfo3" for s in sl)]
# DRY: sends at fader 0 that no slot can open, on pads with no other send up (their pads must keep 2.6's path), and a
# fader-up send pushed down by a 0..1 LFO; the waves set in the project (lfo.c: 3 Tri+, 5 Sine+, 7 Sqr+, 9 ExpDn,
# 10 ExpUp; 4 Sine)
DRY = {(0, 0): (0, 0, [("fx1send", "lfo2", 0, 0), ("fx2send", "seq2g0", 0, 600)]),  # Wavetable pad, Amount 0; SEQ
                                                                                    # 2 up, PADS (with notes)
       (0, 1): (0, 0, [("fx2send", "lfo3", 0, -600), ("fx1send", "lfo1", 0, -400)]),  # Tri+ / LFO 1 Pos Tri down
       (0, 2): (0, 0, [("fx1send", SEQ, 0, -500), ("fx2send", "lfo1", 0, 700)]),    # SEQ down; LFO 1 at depth 0
       (0, 3): (0, 0, [("fx3send", "lfo2", 0, 0), ("fx4send", SEQ, 0, -300),        # FX 3 / FX 4; SEQ 3 up, MOD
                       ("fx1send", "seq3g0", 0, 500)]),                             # with no step
       (1, 0): (0, 0, [("fx1send", "lfo2", 0, -400), ("fx1send", SEQ, 1, -200),     # Sine+ and SEQ, both down;
                       ("fx2send", "lfo1", 0, -600), ("lfoamount", "lfo2", 0, 0)]),  # LFO 1 Pos Tri down, an
                                                                                    # Amount-0 slot on its depth
       (1, 1): (0, 0, [("fx2send", "lfo3", 0, -1000), ("fx3send", "lfo1", 0, -600),  # ExpDn; LFO 1 Pos Square;
                       ("fx4send", "seq4g0", 0, 700)]),                             # SEQ 4 up, MOD, its steps 0
       (1, 2): (0, 0, [("fx3send", "lfo2", 0, -700),                                # Sqr+; LFO 1 Pos Square down,
                       ("fx2send", "lfo1", 0, -400), ("lfoamount", "velocity", 0, 300)]),  # VEL raising its depth
       (1, 3): (500, 0, [("fx1send", "lfo2", 0, -400)]),                            # fader up, Sine+ down: 2.6's law
       (2, 0): (0, 0, [("fx4send", "lfo2", 0, -500),                                # ExpUp; LFO 1 Pos Sine down,
                       ("fx1send", "lfo1", 0, -500), ("lfoamount", "env1", 0, 500)]),  # ENV raising its depth
       (2, 1): (300, 0, []),                                                        # no slot
       (2, 2): (0, 0, [("fx2send", "lfo1", 0, 0), ("fx1send", "lfo1", 0, -500)]),   # LFO 1, Amount 0; Pos Sine down
       (2, 3): (0, 0, [("fx1send", "lfo2", 0, 500), ("fx1send", "lv", 1, 1000),     # LIVE REC: closed at 0
                       ("fx3send", SEQ, 0, -1000)])}
DRY_PRM = {(0, 1): [("lfo3wave", 3)], (1, 0): [("lfo2wave", 5)], (1, 1): [("lfo3wave", 9)], (1, 2): [("lfo2wave", 7)],
           (1, 3): [("lfo2wave", 5)], (2, 0): [("lfo2wave", 10)]}
DRY_PRM = {rc: v + [("lfo2rate", 14), ("lfo3rate", 13)] for rc, v in DRY_PRM.items()}
# LFO 1 (stock's: wave x depth; lfowave 3 Pos Tri, 5 Pos Sine, 7 Pos Square are >= 0, the depth is lfoamount / 1000 plus
# the slots on lfoamount): pushing down it never opens while no slot can take its depth below 0 (none; ENV or VEL with
# Amount > 0; Amount 0); at lfoamount 0 with no slot it is 0 whatever its Amount
for rc, w, a in (((0, 1), 3, 800), ((1, 1), 7, 1000), ((2, 2), 5, 1000), ((0, 2), 4, 0), ((2, 0), 5, 300), ((1, 2), 7, 500),
                 ((1, 0), 3, 800)):
    DRY_PRM[rc] = DRY_PRM.get(rc, []) + [("lfowave", w), ("lfoamount", a), ("lforate", 1000)]
DRY_PRM = {rc: DRY_PRM.get(rc, []) + [("polymode", 2)] for rc in DRY}   # two notes a pad: a pad's own buffer would
                                                                       # sum them before the bus (another rounding)
DRY_WT = {(0, 0): 'wtwave="1" wtdetune="12" '}      # an empty pad made Wavetable (its own-buffer path rounds otherwise)
DRY_SEQS = {1: [(0, STEP)], 2: (0, [(0, 60), (4, 64)]),   # SEQ 2 PADS (its notes' values above 0), SEQ 3 MOD with no
            3: [], 4: [(0, 0), (1, 0)]}                    # step, SEQ 4 MOD with its steps 0
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


def f32(u):
    return struct.unpack("<f", struct.pack("<I", u & 0xFFFFFFFF))[0]


def bits(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def law(x):
    """the bar position x (per mille) -> stock's gain there; None: not mixed"""
    return None if x <= 0 else 10 ** (2 * (min(x, 1000.0) / 1000 - 1))


SEQ_CELL = '<cell row="{r}" column="{c}" layer="1" seqsublayer="0" type="noteseq">'
SEQ_NOTE = '<seqevent step="{k}" type="note" strtks="{t}" pitch="{v}" lencount="1" lentks="960"/>'
SEQ_PAT = '<cell row="{r}" column="{c}" layer="1" seqsublayer="{l}" type="noteseq">'   # pattern l + 1 of a sequence
MOD1 = {1: [(0, STEP)]}                            # SEQ 1: MOD, a step at the top (the value the stub below plays)


def project(booted, mods, table=None, f2=None, extra=None, wt=None, seqs=None, pats=None):
    """seqs: {n: [(step, value)]}: sequence n made MOD (dispmode 3) with those steps in its first pattern (default, with
    slots: MOD1); {n: (mode, [(step, value)])}: in that mode; pats: {n: {l: [(step, value)]}}: sequence n's pattern
    l + 1 (l 1..3, the XML's seqsublayer) given those steps"""
    table = PADS if table is None else table
    seqs = (MOD1 if mods else {}) if seqs is None else seqs
    f2 = F2 if f2 is None else f2
    x = booted.decode()
    for (r, c), (f1, f3, slots) in table.items():
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n'
                      rf'( *)<slices/>', x)
        prm, ind = m.group(2), m.group(1)
        sets = [("fx1send", f1), ("fx2send", f2.get((r, c), 0))] + \
            ([("cellmode", 1 if (r, c) in CLIP_PADS else 2)] if r == SLICER_ROW else [])
        for k, v in sets + (extra or {}).get((r, c), []):
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
            if n == 0 and k.startswith("lfo"):     # LFO 1's settings: not in an empty pad's cell, given here
                prm, n = f'{k}="{v}" ' + prm, 1
            assert n == 1, k
        ms = "".join(f'{ind}<modsource dest="{d}" src="{s}" slot="{i}" amount="{a}"/>\n' for d, s, i, a in slots) if mods else ""
        sl = "<slices/>" if r != SLICER_ROW or (r, c) in CLIP_PADS else \
            "<slices>" + "".join(f'<slice pos="{k * 6000}"/>' for k in range(16)) + "</slices>"
        if wt and (r, c) in wt:
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n'
                                      f'{ind}<params {wt[(r, c)]}{prm}/>\n{ms}{m.group(3)}{sl}')
            continue
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\s{r}{c}.wav" type="sample">\n'
                                  f'{ind}<params {prm}/>\n{ms}{m.group(3)}{sl}')
    p3 = " ".join(f'fx34s{r * 4 + c + 1}="{f3}"' for (r, c), (_, f3, _) in table.items() if f3)
    old = '<cell row="3" layer="3" type="null">\n            <params/>'
    assert old in x
    x = x.replace(old, f'<cell row="3" layer="3" type="null">\n            <params {p3}/>')
    for n, evs in seqs.items():
        mode, evs = evs if isinstance(evs, tuple) else (3, evs)
        cell = SEQ_CELL.format(r=(n - 1) // 4, c=(n - 1) % 4)
        m = re.search(re.escape(cell) + r'(\s*<params [^\n]*)dispmode="0"([^\n]*/>\s*)<sequence/>', x)
        assert m, n
        seqx = "<sequence>" + "".join(SEQ_NOTE.format(k=k, t=k * 960, v=v) for k, v in evs) + "</sequence>"
        x = x.replace(m.group(0), cell + m.group(1) + f'dispmode="{mode}"' + m.group(2) + seqx)
    for n, ls in (pats or {}).items():
        for l, evs in ls.items():
            cell = SEQ_PAT.format(r=(n - 1) // 4, c=(n - 1) % 4, l=l)
            m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
            assert m and 1 <= l <= 3, (n, l)
            seqx = "<sequence>" + "".join(SEQ_NOTE.format(k=k, t=k * 960, v=v) for k, v in evs) + "</sequence>"
            x = x.replace(m.group(0), cell + m.group(1) + seqx)
    return x.encode()


class Rig:
    def __init__(self, b2live):
        files = {f"s{r}{c}.wav": fwrig.wav16(96000, seed=1 + r * 4 + c) for r in range(4) for c in range(4)}
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, files)
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        ran, one, self.booted = s.save_project()
        assert ran and one
        s.settle(5)
        self.outs, self.rec = [], False
        ab = s.audio_block

        def audio_block(count=400_000_000):          # FZ + DN as on the unit; every block's output kept while recording
            self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            ok = ab(count)
            if self.rec:
                self.outs.append(s.out())
            return ok
        s.audio_block = audio_block

    def steps(self, n, gui=True):
        for _ in range(n):
            assert self.s.step(gui), self.s.b.crashes

    def load(self, xml):
        assert self.s.request_load(xml)[0]
        for k in range(60):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes

    def amsg(self, row, col, pid, value):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, TAG_MSG, row << 4 | col, 0, pid, value, 0))
        assert self.s.call(0x080A1718, APP, SCRATCH + 0x7C0)[0]
        self.steps(2)

    def master(self):
        return self.e.r32(0x38800F70) & 0xFFFFFFFF

    def lfo2(self, p, k=0):
        return f32(self.e.r32(self.master() + LFO_STATE + 24 + (p * 2 + k) * 28 + 4))

    def lfos(self, p):                               # (LFO 2, LFO 3)
        return self.lfo2(p, 0), self.lfo2(p, 1)

    def lfo1(self, pad):
        """a Sample pad's LFO 1 as fxsend.c lfo1_of reads it: its newest voice's (pad + 0x2c) value at + 0x524 while
        it sounds and is this pad's, else 0"""
        e = self.e
        v, pool = e.r32(pad + 0x2C) & 0xFFFFFFFF, e.r32(pad + 0x24) & 0xFFFFFFFF
        ok = pool <= v < pool + 32 * 0x540 and e.r8(v + 0x2C) and e.r32(v + 4) & 0xFFFFFFFF == e.r32(pad + 0x18) & 0xFFFFFFFF
        return f32(e.r32(v + 0x524)) if ok else 0.0

    def pid(self, pad):
        i = self.e.r32(pad + 0x18) & 0xFFFF
        return ((i >> 8) & 3) * 4 + (i & 3)

    def notes(self, table=None, chord=()):
        for (r, c) in (PADS if table is None else table):
            for n in (36 if r == SLICER_ROW else 60,) + chord:
                self.s.pad_msg(0x42, r, c, n, 100)

    def record(self, n):
        self.outs, self.rec = [], True
        self.steps(n)
        self.rec = False
        return hashlib.sha256(b"".join(self.outs)).hexdigest()[:16], len(self.outs)


def fn_ranges(names):
    nm = subprocess.run(["arm-none-eabi-nm", "-S", "--defined-only", fwrig.ELF], capture_output=True, text=True).stdout
    out = {}
    for line in nm.splitlines():
        f = line.split()
        if len(f) == 4 and f[3] in names and f[2] in "tT":
            out[f[3]] = (int(f[0], 16) & ~1, int(f[1], 16))
    return out


class Own:
    """instructions run in the bodies of the named functions (not their callees), per task"""
    def __init__(self, uc, s, names):
        r = fn_ranges(names)
        self.fns = sorted((a, a + n, k) for k, (a, n) in r.items())
        self.s, self.n = s, defaultdict(int)
        self.h = [uc.hook_add(UC_HOOK_CODE, self.hit, begin=a, end=b - 1) for a, b, _ in self.fns]

    def hit(self, u_, a, sz, d):
        self.n["gui" if self.s.running == "gui" else "audio" if self.s.running is None else "other"] += 1


class Span:
    """the bank-2 / ITCM instructions run from a function's entry to its return, its callees included"""
    live = []

    def __init__(self, uc, entry):
        self.uc, self.on, self.cur, self.per, self.rets = uc, False, 0, [], set()
        uc.hook_add(UC_HOOK_CODE, self._in, begin=entry, end=entry)
        Span.live.append(self)

    def _in(self, u, a, sz, d):
        lr = u.reg_read(UC_ARM_REG_LR) & ~1
        if lr not in self.rets:
            self.rets.add(lr)
            u.hook_add(UC_HOOK_CODE, self._out, begin=lr, end=lr)
        self.on, self.cur, self.sp = True, 0, u.reg_read(UC_ARM_REG_SP)

    def _out(self, u, a, sz, d):
        if self.on and u.reg_read(UC_ARM_REG_SP) == self.sp:
            self.on = False
            self.per.append(self.cur)

    @staticmethod
    def count(u, a, sz, d):
        for sp_ in Span.live:
            if sp_.on:
                sp_.cur += 1


def count_hooks(uc):
    return [uc.hook_add(UC_HOOK_CODE, Span.count, begin=0x08100000, end=0x081BFFFF),
            uc.hook_add(UC_HOOK_CODE, Span.count, begin=0x00000400, end=0x0000FFFF)]


# ---------------------------------------------------------------------------------------------------------------------
# 1. bank 2 live, P0: no slot anywhere
u = Rig(True)
s, e, uc = u.s, u.e, u.uc
u.load(project(u.booted, False))
u.notes()
u.steps(4)
fr = fn_ranges({"fx34_mix_b2", "fx34_frame", "fxs_open12", "fx_send"})
# the send code: fx34.c's pad output mix and the send mixes of fxsend.c (audio); fx34.c's frame (sends() inlined) and
# fxs_open_mask (GUI)
own_a = Own(uc, s, {"fx34_mix_b2", "fxs_open12", "fxs_mod34", "fxs_mix", "lfo_gain"})
own_g = Own(uc, s, {"fx34_frame", "fxs_open_mask"})
FXSEND = e.sym["fx_send"] & ~1
p0_send = []                                   # (gain at the fx_send stub, gain at stock's mix)
P0C = {}


def p0_fxsend(u_, a, sz, d):
    P0C["g"] = u_.reg_read(UC_ARM_REG_S0)


def p0_mix(u_, a, sz, d):
    if "g" in P0C:
        p0_send.append((P0C.pop("g"), u_.reg_read(UC_ARM_REG_S0)))


hooks = [uc.hook_add(UC_HOOK_CODE, p0_fxsend, begin=FXSEND, end=FXSEND),
         uc.hook_add(UC_HOOK_CODE, p0_mix, begin=MIX, end=MIX)]
own_a.n.clear()
own_g.n.clear()
b0 = s.blocks
sha0, n0 = u.record(30)
nb0 = s.blocks - b0
for h in hooks + own_a.h + own_g.h:
    uc.hook_del(h)
mix34 = own_a.n["audio"] / max(nb0, 1)
frame34 = own_g.n["gui"] / 30
print(f"P0: output {sha0} ({n0} blocks); the send code {mix34:.1f} instructions a block (fx34_mix_b2, fxs_mix, ...), "
      f"fx34_frame + fxs_open_mask {frame34:.1f} a GUI frame; {len(p0_send)} send mixes")
check(f"P0 (no slot), bank 2 live: 30 blocks of output = 2.6's ({sha0} vs {P0_SHA})", sha0 == P0_SHA, sha0)
check("P0: every send mix gets the fader's gain at stock's mix, bit for bit",
      p0_send and all(a == b for a, b in p0_send), p0_send[:4])
check(f"P0: the audio send code (fx34_mix_b2, fxs_open12, fxs_mod34, fxs_mix, lfo_gain) a block not dearer than 2.6's "
      f"({mix34:.1f} <= {BASE_MIX34})", 0 < mix34 <= BASE_MIX34, mix34)
check(f"P0: fx34_frame (sends() in it) + fxs_open_mask a GUI frame at most 2.6's + 30 ({frame34:.1f} <= {BASE_FRAME34} + 30)",
      0 < frame34 <= BASE_FRAME34 + 30, frame34)

# DRY: slots that can never open their send at fader 0 leave the output 2.6's, bit for bit
u.load(project(u.booted, True, DRY, {}, DRY_PRM, DRY_WT, DRY_SEQS))
u.steps(40)                                   # every pad read by the GUI (one pad a frame)
u.notes(DRY, (67,))
u.steps(4)
DC = {"open": 0, "m34": []}
OPEN0 = e.sym.get("fxs_open12")


def dry_m34(u_, a, sz, d):
    if u_.reg_read(UC_ARM_REG_S0) & 0x7FFFFFFF == 0:
        DC["m34"].append(u_.reg_read(UC_ARM_REG_R1))


hooks = [uc.hook_add(UC_HOOK_CODE, dry_m34, begin=e.sym["fxs_mod34"] & ~1, end=e.sym["fxs_mod34"] & ~1)]
if OPEN0:
    hooks.append(uc.hook_add(UC_HOOK_CODE, lambda u_, a, sz, d: DC.__setitem__("open", DC["open"] + 1),
                             begin=OPEN0 & ~1, end=OPEN0 & ~1))
shad, nd = u.record(30)
for h in hooks:
    uc.hook_del(h)
dmask = e.r32((e.r32(u.master() + J3_PTR) & 0xFFFFFFFF) + J3_FX34 + 4) & 0xFFFFFFFF   # fx34.c's pad mask (own buffers)
print(f"DRY: output {shad} ({nd} blocks); fxs_open12 calls {DC['open']}, fxs_mod34 at fader 0 {len(DC['m34'])}")
check(f"DRY (sends at fader 0 that no slot can open: Amount 0, SEQ / 0..1 LFO waves pushing down, LIVE REC; a fader-up "
      f"send pushed down): 30 blocks of output = 2.6's, bit for bit ({shad} vs {DRY_SHA})", shad == DRY_SHA, shad)
check(f"...those sends never reach fxs_open12 nor fxs_mod34 at fader 0, and no pad asks fx34.c for a mix buffer of "
      f"its own (pad mask {dmask:#x}; their pads keep 2.6's path, their LFOs not marked in use by them)",
      DC["open"] == 0 and not DC["m34"] and dmask == 0, (DC["open"], sorted(set(DC["m34"]))[:6], hex(dmask)))

# ---------------------------------------------------------------------------------------------------------------------
# 2. bank 2 live, P1
SMV = e.sym["stepmod_value"] & ~1
e.stubs[SMV] = lambda: e.ret((1 << 8 | STEP) if uc.reg_read(UC_ARM_REG_R0) == 1 else 0xFFFFFFFF)
u.load(project(u.booted, True))
for (r, c) in LFO_PADS:                       # LFO 2: a sine, fast (a cycle in ~12 blocks)
    u.amsg(r, c, 0x1A9, 4)
    u.amsg(r, c, 0x1AA, 14)
for (r, c) in LFO3_PADS:                      # LFO 3: a sine, a cycle in ~24 blocks
    u.amsg(r, c, 0x1AD, 4)
    u.amsg(r, c, 0x1AE, 13)
u.steps(40)                                   # every pad read by the GUI (one pad a frame)
ENG = e.r32(0x2400A9C0 + 0x9A74) & 0xFFFFFFFF
BUS = {0: s.call(BUSGET, ENG + 0x128E0, 0xA)[1] & 0xFFFFFFFF, 1: s.call(BUSGET, ENG + 0x128E0, 0xB)[1] & 0xFFFFFFFF}
spawned = set()
hs = uc.hook_add(UC_HOOK_CODE, lambda u_, a, sz, d: spawned.add(u_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                 begin=SPAWN_B, end=SPAWN_B)
LOW = {"sp": s.audio_sp}


def h_stk(u_, access, addr, size, value, d):
    if s.running is None and addr < LOW["sp"]:
        LOW["sp"] = addr


hstk = uc.hook_add(UC_HOOK_MEM_WRITE, h_stk, begin=s.audio_sp - 0x4000, end=s.audio_sp)   # (the notes' starts too)
u.notes()
u.steps(4)
uc.hook_del(hs)
PADB = {rc: next((a for a in spawned if e.r32(a + 0x18) & 0xFFFF == (rc[0] << 8 | rc[1])), None)
        for rc in PADS if rc[0] == SLICER_ROW}
check("P1: the Slicer and Clip pads' engine objects found (class B)", all(PADB.values()), PADB)

ST = {"key": None, "cur": None, "open": None, "ctx": None}
mixes = defaultdict(list)       # (block key, p, e) -> [(path, gain, bus, src ok)]
asks = defaultdict(list)        # fx_send calls: (key, p, e) -> [gain]
m34 = defaultdict(list)         # fxs_mod34: (key, p, e) -> [gain out]
vat = {}                        # (key, p) -> (LFO 2, LFO 3)'s values in that block
vat1 = {}                       # (key, p) -> a Sample pad's LFO 1 in that block (at its output mix)
stock_src, ctx_src = {}, {}     # the src of stock's send mix (key, p, e) / of the pad's output mix (key, p)
lrs, opens = [], []
OPEN = e.sym.get("fxs_open12")


def key():
    return ST["key"] if ST["key"] is not None else s.blocks


def h_send(u_, a, sz, d):
    pad, r3 = u_.reg_read(UC_ARM_REG_R4) & 0xFFFFFFFF, u_.reg_read(UC_ARM_REG_R3) & 0xFFFFFFFF
    p = u.pid(pad)
    k = (key(), p, 1 if r3 - pad in (0x55C, 0xB88) else 0)
    ST["cur"] = k
    asks[k].append(f32(u_.reg_read(UC_ARM_REG_S0)))
    vat.setdefault((k[0], p), u.lfos(p))


def h_mix(u_, a, sz, d):
    bus, src, g = u_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, u_.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF, f32(u_.reg_read(UC_ARM_REG_S0))
    if ST["open"]:
        pad, osrc = ST["open"]
        ctx = ST["ctx"]
        ok = src == osrc and ctx is not None and ctx == (pad, src)
        mixes[(key(), u.pid(pad), 0 if bus == BUS[0] else 1 if bus == BUS[1] else 9)].append(("open", g, bus, ok))
    elif ST["cur"]:
        mixes[ST["cur"]].append(("stock", g, bus, True))
        stock_src[ST["cur"]] = src
        ST["cur"] = None


def h_ctx(u_, a, sz, d):                       # fx34_mix_b2: a pad's mix into its output bus (r1 src, r2 the pad)
    tag = u_.reg_read(UC_ARM_REG_R2) & 0xFFFFFFFF
    if tag >= 0x20000000:
        ST["ctx"] = (tag, u_.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF)
        p = u.pid(tag)
        ctx_src[(key(), p)] = ST["ctx"][1]
        vat.setdefault((key(), p), u.lfos(p))
        if isinstance(key(), int):
            vat1.setdefault((key(), p), u.lfo1(tag))


RETS = set()


def ret_hook(lr, fn):
    if (lr, fn) not in RETS:
        RETS.add((lr, fn))
        uc.hook_add(UC_HOOK_CODE, fn, begin=lr, end=lr)


opens_z = []                    # fxs_open12 calls: (key, p, z, the pad's FX 1 / FX 2 gains then)


def h_open(u_, a, sz, d):
    pad = u_.reg_read(UC_ARM_REG_R1) & 0xFFFFFFFF
    ST["open"] = (pad, u_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF)
    ST["osp"] = u_.reg_read(UC_ARM_REG_SP)
    opens.append((key(), u.pid(pad)))
    go = 0xB84 if u_.reg_read(UC_ARM_REG_R2) else 0x558
    opens_z.append((key(), u.pid(pad), u_.reg_read(UC_ARM_REG_R3), f32(e.r32(pad + go)), f32(e.r32(pad + go + 4))))
    ret_hook(u_.reg_read(UC_ARM_REG_LR) & ~1, h_open_ret)


def h_open_ret(u_, a, sz, d):
    if ST["open"] and u_.reg_read(UC_ARM_REG_SP) == ST["osp"]:
        ST["open"] = None


def h_m34(u_, a, sz, d):
    pad, b = u_.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, u_.reg_read(UC_ARM_REG_R1)
    p = u.pid(pad)
    ST["m34"] = (key(), p, b & 1)
    vat.setdefault((key(), p), u.lfos(p))
    ret_hook(u_.reg_read(UC_ARM_REG_LR) & ~1, h_m34_ret)


def h_m34_ret(u_, a, sz, d):
    if ST.get("m34"):
        m34[ST["m34"]].append(f32(u_.reg_read(UC_ARM_REG_S0)))
        ST["m34"] = None


def h_lr(u_, a, sz, d):
    lrs.append((key(), u_.reg_read(UC_ARM_REG_R2)))


hooks = [hstk, uc.hook_add(UC_HOOK_CODE, h_send, begin=FXSEND, end=FXSEND),
         uc.hook_add(UC_HOOK_CODE, h_mix, begin=MIX, end=MIX),
         uc.hook_add(UC_HOOK_CODE, h_ctx, begin=fr["fx34_mix_b2"][0], end=fr["fx34_mix_b2"][0]),
         uc.hook_add(UC_HOOK_CODE, h_m34, begin=e.sym["fxs_mod34"] & ~1, end=e.sym["fxs_mod34"] & ~1),
         uc.hook_add(UC_HOOK_CODE, h_lr, begin=e.sym["lr_send"] & ~1, end=e.sym["lr_send"] & ~1)]
sp_open = None
if OPEN:
    hooks.append(uc.hook_add(UC_HOOK_CODE, h_open, begin=OPEN & ~1, end=OPEN & ~1))
    sp_open = Span(uc, OPEN & ~1)
    hooks += count_hooks(uc)
BUF, SRCB, DSTB = SCRATCH + 0xA00, SCRATCH + 0x900, SCRATCH + 0x940
uc.mem_write(BUF, struct.pack("<64f", *([0.25] * 64)))


def class_b_step(k):
    """a Clip / Slicer pad never renders under fwrig: each step, its stock sites as its render runs them, on the real
    engine pad objects: FX 2 @0x08068bb0 and FX 1 @0x08068c04 (the fx_send stub; stock skips each for a gain of 0:
    0x080688d4 / 0x080688c2) and its mix into its output bus @0x08068c0e (fx34_mix_b2: class B by its return address)"""
    ST["key"] = ("b", k)
    for rc, pad in PADB.items():
        for off in (0xB88, 0xB84):            # FX 2 @0x08068bb0, then FX 1 @0x08068c04, as stock's render runs them
            g = f32(e.r32(pad + off))
            if g != 0.0:
                e.stubs[MIX] = lambda: e.ret(0)
                uc.reg_write(UC_ARM_REG_R4, pad)
                uc.reg_write(UC_ARM_REG_S0, bits(g))
                assert s.b.run(FXSEND, RET, s.audio_sp - 0x40, 2_000_000, "audio", (SRCB, DSTB, 0, pad + off)), s.b.crashes
                del e.stubs[MIX]
                ST["cur"] = None
        uc.mem_write(SRCB, struct.pack("<IIIIBBH", 32, 32, BUF, BUF, 0, 0, 0))
        uc.mem_write(DSTB, struct.pack("<IIIIBBH", 32, 32, BUF + 0x100, BUF + 0x100, 0, 0, 0))
        uc.reg_write(UC_ARM_REG_R4, pad)
        vat[(ST["key"], u.pid(pad))] = u.lfos(u.pid(pad))
        assert s.b.run(SITE_B, SITE_B_END, s.audio_sp - 0x40, 2_000_000, "audio", (DSTB, SRCB)), s.b.crashes
    ST["key"] = None


B0 = s.blocks
NSTEP = 48
for k in range(NSTEP):
    assert s.step(), s.b.crashes
    for (r, c) in LFO_PADS + LFO3_PADS:        # a block with no call for the pad: the LFOs' values as it left them
        vat.setdefault((s.blocks - 1, r * 4 + c), u.lfos(r * 4 + c))
    class_b_step(k)
B1 = s.blocks
lowater = s.audio_sp - LOW["sp"]
print(f"P1: {B1 - B0} blocks, {NSTEP} steps; audio stack low-water {lowater} B below audio_sp; FX 1 bus {BUS[0]:#x}")


def fader(rc, dest):
    return {"fx1send": PADS[rc][0], "fx3send": PADS[rc][1], "fx2send": F2.get(rc, 0)}.get(dest, 0)


def expect_x(rc, dest, v):
    slots = PADS[rc][2]
    x = fader(rc, dest)
    for d, src, _, a in slots:
        if d == dest:
            x += a * (STEP / 127 if src == SEQ else v[0] if src == "lfo2" else v[1] if src == "lfo3" else 0.0)
    return x


def judge(rc, dest, keys):
    """per block key: the send's gain(s) used against the law -> (bad list, open count, closed count)"""
    p = rc[0] * 4 + rc[1]
    f1, f3, slots = PADS[rc]
    lrec = any(d == dest and src == "lv" for d, src, _, _ in slots)
    bad, nopen, nclosed = [], 0, 0
    for k in keys:
        v = vat.get((k, p))
        if v is None and any(sl[1] in ("lfo2", "lfo3") for sl in slots):
            bad.append((k, "no LFO value"))
            continue
        x = expect_x(rc, dest, v)
        if lrec and fader(rc, dest) <= 0:
            x = 0.0                                                   # LIVE REC at fader 0: closed
        want = law(x)
        if dest in ("fx1send", "fx2send"):
            got = mixes.get((k, p, dest == "fx2send"), [])
            gs = [g for _, g, _, _ in got]
        else:
            got = m34.get((k, p, dest == "fx4send"), [])              # fxs_mod34's answers (> 0: mixed at it)
            gs = [g for g in got if g > 0.0]
        if len(got) > 1:
            bad.append((k, "twice in a block", gs))
        elif want is None or (0 < x < 2):
            if gs and not (0 < x < 2):
                bad.append((k, "mixed, expected closed", round(x, 1), gs))
            nclosed += not gs
            nopen += bool(gs)
        elif not gs:
            bad.append((k, "closed, expected", round(x, 1), round(want, 5)))
        elif abs(gs[0] - want) > 0.004 * want + 1e-7:
            bad.append((k, "gain", round(x, 1), round(want, 5), round(gs[0], 5)))
        else:
            nopen += 1
    return bad, nopen, nclosed


KS = list(range(B0, B1))
KB = [("b", k) for k in range(NSTEP)]


def keys_of(rc):
    return KB if rc[0] == SLICER_ROW else KS


def law_check(label, cases, need_closed=False):
    allbad, info = [], []
    for rc, dest in cases:
        bad, no, nc = judge(rc, dest, keys_of(rc))
        allbad += [(rc, dest) + b for b in bad[:3]]
        info.append(f"{rc} {dest[:3].upper()}: {no} open / {nc} closed")
        if need_closed and (no == 0 or nc == 0):
            allbad.append((rc, dest, "the LFO never opened or never closed it", no, nc))
        if not need_closed and no != len(keys_of(rc)):
            allbad.append((rc, dest, "not open every block", no, len(keys_of(rc))))
    check(f"{label} ({'; '.join(info)})", not allbad, allbad[:6])


def owner_line(rc, dest):
    p = rc[0] * 4 + rc[1]
    ks = keys_of(rc)
    if dest == "fx1send":
        gs = [m[1] for k in ks for m in mixes.get((k, p, 0), [])]
    else:
        gs = [g for k in ks for g in m34.get((k, p, 0), [])]
    g = gs[-1] if gs else None
    return f"{rc} {dest[:3].upper()} {'closed' if not g else '%.1f %%' % ((1000 + 500 * math.log10(g)) / 10)}"


OWN = [((0, 0), "fx1send"), ((0, 0), "fx3send"), ((0, 1), "fx1send"), ((0, 1), "fx3send"), ((0, 2), "fx1send"),
       ((0, 2), "fx3send"), ((0, 3), "fx1send"), ((0, 3), "fx3send")]
print("  the owner's cases, Sample:", ", ".join(owner_line(rc, d) for rc, d in OWN))
law_check("Sample pads, the owner's cases at every block: FX 1 and FX 3 at fader 0 + SEQ 30 % -> 30 % (0.0398), "
          "+ 100 % -> the top (1.0), + 50 % -> the middle (0.1); fader 50 % + SEQ 50 % -> the top", OWN)
top = [m[1] for k in KS for m in mixes.get((k, 1, 0), [])] + [g for k in KS for g in m34.get((k, 1, 0), [])]
check("...0 + 100 % reaches the top exactly: gain 1.0 (FX 1 and FX 3)", top and all(g == 1.0 for g in top),
      sorted(set(top))[:4])
OWNB = [((3, 0), "fx1send"), ((3, 0), "fx3send"), ((3, 1), "fx1send"), ((3, 1), "fx3send"), ((3, 2), "fx1send"),
        ((3, 2), "fx3send"), ((3, 3), "fx3send")]
print("  the owner's cases, Slicer / Clip:", ", ".join(owner_line(rc, d) for rc, d in OWNB))
law_check("Slicer pads and a Clip pad ((3,1), cellmode 1; class B sites), the same at every step: FX 1 and FX 3 at 0 + "
          "30 % / 100 % (Clip) / 50 %; FX 3 at 0 + SEQ 70 % -> 70 %", OWNB)
law_check("a bipolar LFO 2 at fader 0, Amount 50 %: FX 1 and FX 3 mixed exactly where 500 v > 0, at "
          "10^(2 (0.5 v - 1)), closed elsewhere", [((1, 0), "fx1send"), ((1, 0), "fx3send")], need_closed=True)
law_check("slots add up, a negative Amount pushes down: fader 80 % + SEQ -50 % -> 30 % (FX 1 and FX 3)",
          [((1, 1), "fx1send"), ((1, 1), "fx3send")])
law_check("...fader 0 + LFO 2 +50 % + SEQ -30 % -> 50 v - 30 % (open only where v > 0.6)",
          [((1, 2), "fx1send"), ((1, 2), "fx3send")], need_closed=True)
law_check("an FX 1-only send at 0 + SEQ 70 % and an FX 3-only one at 0 + SEQ 60 % (their pads reach fx34_mix_b2 "
          "through the open send alone); fader 20 % + SEQ 50 % -> 70 %",
          [((2, 3), "fx1send"), ((2, 0), "fx3send"), ((2, 2), "fx1send"), ((2, 2), "fx3send")])
law_check("FX 2 and FX 4 too: (1,3)'s at fader 0 + SEQ 40 % -> 40 % (0.0631)", [((1, 3), "fx2send"), ((1, 3), "fx4send")])
law_check("a bipolar LFO 3 at fader 0, Amount 60 %: (1,0)'s FX 2 mixed exactly where 600 v > 0, closed elsewhere",
          [((1, 0), "fx2send")], need_closed=True)
law_check("one send of a pad up with a slot, the other at 0 with a slot: each mixed once a block at its law: Sample "
          "(2,2) FX 1 20 % + SEQ 50 % -> 70 %; Slicer (3,3) FX 1 50 % + LFO 2 30 %, (3,0) FX 1 0 + SEQ 30 % and FX 2 "
          "50 % + LFO 2 30 %", [((2, 2), "fx1send"), ((3, 3), "fx1send"), ((3, 0), "fx1send"), ((3, 0), "fx2send")])
law_check("...and their sends at 0: Sample (2,2) FX 2 0 + LFO 3 40 %, Slicer (3,3) FX 2 0 + LFO 2 40 %: mixed once a "
          "block exactly where Amount x v > 0", [((2, 2), "fx2send"), ((3, 3), "fx2send")], need_closed=True)

# stock's mix: bus, src, once a block; fader-up sends through fx_send only
UPS = [rc for rc, (f1, _, _) in PADS.items() if f1 > 0]
UPS2 = [(rc, 0) for rc in UPS] + [(rc, 1) for rc in F2]                              # (pad, send): FX 1 / FX 2 up
stock_bus = {m[2] for (k, p, e_), ms in mixes.items() for m in ms if m[0] == "stock" and e_ == 0 and isinstance(k, int)}
open_ms = [(k, p, e_, m) for (k, p, e_), ms in mixes.items() for m in ms if m[0] == "open"]
check(f"stock's own FX 1 site mixes into one bus, stock's FUN_0805f37c(engine + 0x128e0, 0xa) ({BUS[0]:#x})",
      stock_bus == {BUS[0]}, [hex(b) for b in stock_bus])
check(f"every opened send is stock's FUN_0804db4c on that same bus (FX 2: FUN_0805f37c(.., 0xb), {BUS[1]:#x}), from the "
      f"pad's own output-mix buffer (the src of its fx34_mix_b2 call, the same pad) ({len(open_ms)} mixes, "
      f"{len([1 for x in open_ms if x[2] == 1])} FX 2)",
      open_ms and all(e_ in (0, 1) and m[2] == BUS[e_] and m[3] for k, p, e_, m in open_ms)
      and any(e_ == 1 for k, p, e_, m in open_ms),
      [(k, p, e_, hex(m[2]), m[3]) for k, p, e_, m in open_ms if not (e_ in (0, 1) and m[2] == BUS[e_] and m[3])][:4])
same = [(k, p) for (k, p, e_), a in stock_src.items() if isinstance(k, int) and e_ == 0 and (k, p) in ctx_src
        and a == ctx_src[(k, p)]]
diff = [(k, p) for (k, p, e_), a in stock_src.items() if isinstance(k, int) and e_ == 0 and (k, p) in ctx_src
        and a != ctx_src[(k, p)]]
check(f"...the buffer stock's own FX 1 site mixes is the one the pad's output mix hands fx34_mix_b2 in the same block "
      f"({len(same)} pad-blocks of fader-up sends compared)", len(same) >= 3 * len(KS) and not diff, diff[:4])
pz = {(rc[0] * 4 + rc[1], e_) for rc in PADS for e_ in (0, 1) if fader(rc, ("fx1send", "fx2send")[e_]) == 0}
check("no fx_send call for a send whose fader is 0 (stock skips it; it opens from the pad's output mix)",
      not [k for k in asks if (k[1], k[2]) in pz], [k for k in asks if (k[1], k[2]) in pz][:4])
bad_up = []
for rc, e_ in UPS2:
    p = rc[0] * 4 + rc[1]
    for k in keys_of(rc):
        ms = mixes.get((k, p, e_), [])
        if len(ms) != 1 or ms[0][0] != "stock" or len(asks.get((k, p, e_), [])) != 1:
            bad_up.append((k, rc, e_, [m[0] for m in ms], len(asks.get((k, p, e_), []))))
check(f"a send whose fader is up is mixed exactly once a block, through fx_send only ({len(UPS2)} sends, FX 1 and "
      f"FX 2, {len(KS)} blocks / {NSTEP} Slicer steps)", not bad_up, bad_up[:4])
bad_ref = [(k, rc, e_) for rc, e_ in (((2, 0), 0), ((2, 1), 0), ((3, 2), 1)) for k in keys_of(rc)
           if [m[1] for m in mixes.get((k, rc[0] * 4 + rc[1], e_), [])] != asks.get((k, rc[0] * 4 + rc[1], e_))]
check("...a send with no slot: stock's gain at stock's mix, bit for bit ((2,0) FX 1 30 %, (2,1) FX 1 100 %, Slicer "
      "(3,2) FX 2 60 %)", not bad_ref, bad_ref[:4])
p34 = {k[1] for k in m34 if k[2] == 0}
p44 = {k[1] for k in m34 if k[2] == 1}
check("FX 3 of (2,1) (600, no slot) and the FX 4 sends with no slot never go to fxs_mod34",
      9 not in p34 and p44 <= {7}, (sorted(p34), sorted(p44)))

# LIVE REC
J3 = e.r32(u.master() + J3_PTR) & 0xFFFFFFFF
seq12, seq34 = e.r32(J3 + J3_FXS + FXS_SEQ) & 0xFFFFFFFF, e.r32(J3 + J3_FXS + FXS_SEQ + 4) & 0xFFFFFFFF
P13 = 1 * 4 + 3
lr13 = [x for x in lrs if x[1] in (P13 * 2, 32 + P13 * 2)]
c13 = [k for k in KS if mixes.get((k, P13, 0))] + [k for k in KS if any(g > 0 for g in m34.get((k, P13, 0), []))]
n13 = len([k for k in KS if m34.get((k, P13, 0))])
n14 = len([k for k in KS if m34.get((k, P13, 1))])
check(f"LIVE REC: (1,3)'s FX 1 and FX 3 (an LREC slot read as such: seq masks {seq12 >> (2 * P13) & 1}/"
      f"{seq34 >> (2 * P13) & 1}, + an LFO 2 slot) at fader 0 stay closed: never mixed, lr_send never called for them, "
      f"fxs_mod34 never asked for its FX 3 ({n13} blocks; 2.6's path) while its open FX 4 is ({n14} of {len(KS)})",
      seq12 >> (2 * P13) & 1 and seq34 >> (2 * P13) & 1 and not c13 and not lr13 and n13 == 0 and n14 == len(KS),
      (c13[:4], lr13[:4], n13, n14))

# SEQ states (part B)
want_states = {(OWN_SEND + (32 if d in ("fx3send", "fx4send") else 0) + (r * 4 + c) * 2 + (d in ("fx2send", "fx4send")), i)
               for (r, c), (_, _, sl) in PADS.items() for d, src, i, _ in sl if src == SEQ}   # fxsend.c's s[] index
used = e.r32(J3 + J3_SEQSRC + 4) & 0xFFFFFFFF
got_states, in_seqx = set(), 0
for k in range(32):
    if used >> k & 1:
        a = J3 + J3_SEQSRC + 12 + (32 + k) * SS_SIZE if k < 8 else J3 + J3_SEQX + (k - 8) * SS_SIZE
        own, slot = e.r16(a), e.r8(a + 22)          # struct ss: owner @0, slot @22
        got_states.add((own, slot))
        in_seqx += k >= 8
check(f"{len(want_states)} SEQ slots on sends each have a state (2.6: 8 at most), states 8.. in J3_SEQX "
      f"({bin(used).count('1')} in use, {in_seqx} in J3_SEQX)", got_states == want_states and in_seqx == len(want_states) - 8,
      (len(got_states), sorted(want_states - got_states)[:4]))

# cost / stack
per_open = [n for n in (sp_open.per if sp_open else [])]
print("  fxs_open12 calls by cost:", sorted(defaultdict(int, {n: per_open.count(n) for n in set(per_open)}).items()))
check(f"an FX 1 send fxs_open12 works on costs at most {OPEN_MAX} bank-2 instructions (callees included; "
      f"dearest {max(per_open, default=0)}, {len(per_open)} calls)", per_open and max(per_open) <= OPEN_MAX,
      max(per_open, default=0))
check(f"the audio stack's low-water mark with opened sends at most 2.6's + 64 B ({lowater} <= {BASE_STACK} + 64)",
      lowater <= BASE_STACK + 64, lowater)
badz = [x for x in opens_z if not (x[2] in (1, 2, 3) and all(x[3 + k] == 0.0 for k in (0, 1) if x[2] >> k & 1))]
upz = {(rc[0] * 4 + rc[1], 0) for rc in UPS} | {(rc[0] * 4 + rc[1], 1) for rc in F2}
check(f"cost: fxs_open12 is called only for sends whose fader is at 0 this block (each send it is handed at gain 0; a "
      f"modulated send whose fader is up costs fx34_mix_b2 its two gains, no call) ({len(opens_z)} calls, none for "
      f"{len(upz)} fader-up sends)", opens_z and not badz and not [x for x in opens_z if any((x[1], k) in upz and
      x[2] >> k & 1 for k in (0, 1))], badz[:4])

# no hole: (0,3)'s FX 1 (50 % + SEQ 50 %) moved to 0 while it plays
for h in hooks:
    uc.hook_del(h)
Span.live.clear()
hooks = [uc.hook_add(UC_HOOK_CODE, h_send, begin=FXSEND, end=FXSEND),
         uc.hook_add(UC_HOOK_CODE, h_mix, begin=MIX, end=MIX),
         uc.hook_add(UC_HOOK_CODE, h_ctx, begin=fr["fx34_mix_b2"][0], end=fr["fx34_mix_b2"][0])]
if OPEN:
    hooks.append(uc.hook_add(UC_HOOK_CODE, h_open, begin=OPEN & ~1, end=OPEN & ~1))
mixes.clear()
h0 = s.blocks
u.steps(3)
hm = s.blocks
u.amsg(0, 3, 0xD9, 0)
u.steps(5)
h1 = s.blocks
for h in hooks:
    uc.hook_del(h)
per = [(k, [(m[0], round(m[1], 4)) for m in mixes.get((k, 3, 0), [])]) for k in range(h0, h1)]
w100, w50 = law(1000), law(500)
okh = all(len(ms) == 1 for _, ms in per) and per[0][1][0][0] == "stock" and per[-1][1][0][0] == "open" \
    and all(abs(ms[0][1] - (w100 if ms[0][0] == "stock" else w50)) <= 0.004 for _, ms in per) \
    and [ms[0][0] for _, ms in per] == sorted((ms[0][0] for _, ms in per), key=lambda t: t == "open")
print("  (0,3) FX 1 per block across the move (the message before block", hm, "):", per)
check("no hole: (0,3)'s FX 1 (50 % + SEQ 50 %) moved to 0 while it plays is mixed once in every block, the block of "
      "the move included: ~1.0 by stock's call before, ~0.0998 (the middle) opened after", okh, per)

# P2: SEQ slots only, no LFO slot anywhere (the frame's quick look at the four masks must see the SEQ ones)
P2 = {rc: (f1, f3, [sl for sl in slots if sl[1] == SEQ]) for rc, (f1, f3, slots) in PADS.items() if rc[0] != SLICER_ROW}
u.load(project(u.booted, True, P2, {}))
u.steps(40)
u.notes(P2)
u.steps(4)
mixes.clear()
m34.clear()
ST.update(key=None, cur=None, open=None, ctx=None)
hooks = [uc.hook_add(UC_HOOK_CODE, h_send, begin=FXSEND, end=FXSEND),
         uc.hook_add(UC_HOOK_CODE, h_mix, begin=MIX, end=MIX),
         uc.hook_add(UC_HOOK_CODE, h_ctx, begin=fr["fx34_mix_b2"][0], end=fr["fx34_mix_b2"][0]),
         uc.hook_add(UC_HOOK_CODE, h_m34, begin=e.sym["fxs_mod34"] & ~1, end=e.sym["fxs_mod34"] & ~1)]
if OPEN:
    hooks.append(uc.hook_add(UC_HOOK_CODE, h_open, begin=OPEN & ~1, end=OPEN & ~1))
p0b = s.blocks
u.steps(6)
p1b = s.blocks
for h in hooks:
    uc.hook_del(h)
lfom = [e.r32(J3 + J3_FXS + o) & 0xFFFFFFFF for o in (0x0, 0x10)]   # struct fxs: lfo, lfo34
bad2 = []
for (rc, dest, want) in (((0, 0), "fx1send", law(300)), ((0, 0), "fx3send", law(300)), ((2, 3), "fx1send", law(700)),
                         ((2, 0), "fx3send", law(600))):
    p = rc[0] * 4 + rc[1]
    for k in range(p0b, p1b):
        gs = [m[1] for m in mixes.get((k, p, 0), [])] if dest == "fx1send" else [g for g in m34.get((k, p, 0), []) if g > 0]
        if len(gs) != 1 or abs(gs[0] - want) > 0.004 * want:
            bad2.append((k, rc, dest, gs))
check(f"P2, SEQ slots only (LFO masks {lfom[0]:#x} / {lfom[1]:#x}): FX 1 and FX 3 at fader 0 + SEQ open at their law "
      f"every block ((0,0) 30 %, (2,3) FX 1 70 %, (2,0) FX 3 60 %)", lfom == [0, 0] and not bad2, bad2[:4])

# NEG: Amounts below 0 and LFO 1 at fader 0 (rows 0-2 Sample pads); every FX fader at 0. LFO 2 / 3 Sine unless said.
NEG = {(0, 0): (0, 0, [("fx1send", "lfo2", 0, -500)]),                               # bipolar, down: opens at v < 0
       (0, 1): (0, 0, [("fx3send", "lfo2", 0, -600)]),                               # ... FX 3
       (0, 2): (0, 0, [("fx1send", "lfo2", 0, -500), ("fx2send", "lfo3", 0, -500)]),  # LFO 2 Sine+ (never), LFO 3 Sine
       (0, 3): (0, 0, [("fx4send", "lfo3", 0, -500)]),                               # ... FX 4
       (1, 0): (0, 0, [("fx1send", "lfo1", 0, -500), ("lfoamount", "env1", 0, -1000)]),  # LFO 1 Pos Sine, its depth
                                                                                    # 0.3 - ENV: below 0, so it opens
       (1, 1): (0, 0, [("fx1send", "lfo1", 0, -500)]),                               # LFO 1 Pos Sine, depth 1: never
       (1, 2): (0, 0, [("fx1send", "lfo1", 0, -500)]),                               # LFO 1 Saw: opens where < 0
       (1, 3): (0, 0, [("fx1send", "lfo1", 0, 500)]),                                # LFO 1 at lfoamount 0: never
       (2, 0): (0, 0, [("fx1send", "lfo1", 0, 500)]),                                # LFO 1 Pos Tri, up: opens > 0
       (2, 1): (0, 0, [("fx2send", "lfo2", 0, -400), ("fx3send", "lfo3", 0, -400)]),  # ExpUp / Sqr+ down: never
       (2, 2): (0, 0, [("fx1send", "lfo3", 0, 0)]),                                  # Amount 0: never
       (2, 3): (0, 0, [])}
NEG_PRM = {(0, 2): [("lfo2wave", 5)], (2, 1): [("lfo2wave", 10), ("lfo3wave", 7)],
           (1, 0): [("lfowave", 5), ("lfoamount", 300)], (1, 1): [("lfowave", 5), ("lfoamount", 1000)],
           (1, 2): [("lfowave", 0), ("lfoamount", 1000)], (1, 3): [("lfowave", 4), ("lfoamount", 0)],
           (2, 0): [("lfowave", 3), ("lfoamount", 600)]}
NEG_PRM = {rc: [("lfo2wave", 4), ("lfo3wave", 4)] + NEG_PRM.get(rc, []) + [("lfo2rate", 14), ("lfo3rate", 13),
                                                                          ("lforate", 1000)] for rc in NEG}
NEG_OPEN12 = {(0, 0): 1, (0, 2): 2, (1, 0): 1, (1, 2): 1, (2, 0): 1}                 # fxs_open_mask's FX 1 / FX 2 bits
NEG_OPEN34 = {(0, 1): 1, (0, 3): 2}                                                  # ... FX 3 / FX 4 (fx34.c's mask)
FX34_OPEN12 = 172                                                                    # struct fx34: open12 (fx34.c)
WC = 0x56800 + 0xC00                                                                 # fxsend.c struct fxs_wc
WC_P, WC_PSZ, WC_NEEDP, WC_O34 = 140, 28, 100, 96                                    # its p[], a pad's size, needp, o34


def neg_x(table, rc, dest, k):
    """the bar position per mille from the values recorded in block k (fader + Sum Amount x value), None: none"""
    p = rc[0] * 4 + rc[1]
    v, v1 = vat.get((k, p)), vat1.get((k, p))
    f1, f3, slots = table[rc]
    x = {"fx1send": f1, "fx3send": f3}.get(dest, 0)
    for d, src, _, a in slots:
        if d != dest:
            continue
        if src == SEQ:
            x += a * STEP / 127
        elif src in ("lfo2", "lfo3"):
            if v is None:
                return None
            x += a * v[src == "lfo3"]
        elif src == "lfo1":
            if v1 is None:
                return None
            x += a * v1
    return x


def neg_judge(table, cases, keys, label, need_closed):
    """each case's gain(s) per block against the law: FX 1 / FX 2 at stock's mix (opened), FX 3 / FX 4 fxs_mod34's"""
    allbad, info = [], []
    for rc, dest in cases:
        p = rc[0] * 4 + rc[1]
        no = nc = 0
        for k in keys:
            x = neg_x(table, rc, dest, k)
            if dest in ("fx1send", "fx2send"):
                gs = [m[1] for m in mixes.get((k, p, dest == "fx2send"), [])]
            else:
                gs = [g for g in m34.get((k, p, dest == "fx4send"), []) if g > 0.0]
            if x is None:
                allbad.append((rc, dest, k, "no value"))
            elif len(gs) > 1:
                allbad.append((rc, dest, k, "twice", gs))
            elif x <= 0 or x < 2:
                if gs and x <= 0:
                    allbad.append((rc, dest, k, "mixed, expected closed", round(x, 2), gs))
                nc += not gs
                no += bool(gs)
            elif not gs:
                allbad.append((rc, dest, k, "closed, expected", round(x, 1)))
            elif abs(gs[0] - law(x)) > 0.004 * law(x) + 1e-7:
                allbad.append((rc, dest, k, "gain", round(x, 1), round(law(x), 5), round(gs[0], 5)))
            else:
                no += 1
        info.append(f"{rc} {dest[:3].upper()}: {no} open / {nc} closed")
        if no == 0 or (need_closed and nc == 0):
            allbad.append((rc, dest, "never opened" if no == 0 else "never closed", no, nc))
    check(f"{label} ({'; '.join(info)})", not allbad, allbad[:6])


def neg_hooks():
    hs = [uc.hook_add(UC_HOOK_CODE, h_send, begin=FXSEND, end=FXSEND),
          uc.hook_add(UC_HOOK_CODE, h_mix, begin=MIX, end=MIX),
          uc.hook_add(UC_HOOK_CODE, h_ctx, begin=fr["fx34_mix_b2"][0], end=fr["fx34_mix_b2"][0]),
          uc.hook_add(UC_HOOK_CODE, h_m34, begin=e.sym["fxs_mod34"] & ~1, end=e.sym["fxs_mod34"] & ~1)]
    if OPEN:
        hs.append(uc.hook_add(UC_HOOK_CODE, h_open, begin=OPEN & ~1, end=OPEN & ~1))
    return hs


def open_bits():
    j3 = e.r32(u.master() + J3_PTR) & 0xFFFFFFFF
    return e.r32(j3 + J3_FX34 + FX34_OPEN12) & 0xFFFFFFFF, e.r32(j3 + J3_FX34 + 4) & 0xFFFFFFFF


u.load(project(u.booted, True, NEG, {}, NEG_PRM))
u.steps(40)
u.notes(NEG)
u.steps(4)
for d_ in (mixes, m34, vat, vat1, asks):
    d_.clear()
opens_z.clear()
ST.update(key=None, cur=None, open=None, ctx=None)
want12 = sum(v << (2 * (r * 4 + c)) for (r, c), v in NEG_OPEN12.items())
want_mask = sum(1 << (r * 4 + c) for (r, c) in NEG_OPEN12) | \
    sum(1 << ((v >> 1) * 16 + r * 4 + c) for (r, c), v in NEG_OPEN34.items())
o12, nmask = open_bits()
check(f"NEG (Amounts below 0, LFO 1; faders at 0): the sends that can open are those whose slots can push them up: "
      f"bipolar LFO 2 / 3 down, LFO 1 Saw down, LFO 1 Pos Sine down with ENV on its depth, LFO 1 Pos Tri up; not LFO 2 "
      f"Sine+ / ExpUp / Sqr+ down, LFO 1 Pos Sine down at depth 1, LFO 1 at lfoamount 0, Amount 0 (FX 1 / FX 2 bits "
      f"{o12:#x}, want {want12:#x}; pad mask {nmask:#x}, want {want_mask:#x})", o12 == want12 and nmask == want_mask,
      (hex(o12), hex(nmask)))
hooks = neg_hooks()
own_n = Own(uc, s, {"fxs_open_mask", "pad_class"})
SETTING = 0x08093E9C                                   # stock's store lookup (fw_setting)
mr = fn_ranges({"fxs_open_mask", "pad_class"})
looks = []


def h_setting(u_, a, sz, d):
    lr = u_.reg_read(UC_ARM_REG_LR) & ~1
    if any(lo <= lr < lo + n for lo, n in mr.values()):
        looks.append(lr)


hooks.append(uc.hook_add(UC_HOOK_CODE, h_setting, begin=SETTING, end=SETTING))
own_n.n.clear()
n0b = s.blocks
u.steps(48)
n1b = s.blocks
for h in hooks + own_n.h:
    uc.hook_del(h)
gmask = own_n.n["gui"] / 48
print(f"NEG: {n1b - n0b} blocks; fxs_open_mask + pad_class {gmask:.1f} instructions a GUI frame, {len(looks)} store "
      f"look-ups from them; fxs_open12 calls {len(opens_z)}")
KN = list(range(n0b, n1b))
neg_judge(NEG, [((0, 0), "fx1send"), ((0, 1), "fx3send"), ((0, 2), "fx2send"), ((0, 3), "fx4send"), ((1, 2), "fx1send")],
          KN, "NEG: a bipolar LFO 2 / 3 or LFO 1 (Saw) with Amount below 0 at fader 0 (FX 1, FX 2, FX 3, FX 4): mixed "
          "exactly where Amount x v > 0, at the law; LFO 3 Sine on FX 2 next to LFO 2 Sine+ on FX 1 of the same pad",
          True)
neg_judge(NEG, [((1, 0), "fx1send"), ((2, 0), "fx1send")], KN,
          "NEG: LFO 1 Pos Sine with its depth below 0 (lfoamount 300 + ENV -1000) and Amount -500, LFO 1 Pos Tri "
          "(depth 0.6) with Amount +500: mixed exactly where Amount x v > 0, at the law", False)
never = [(0, 2, 0), (1, 1, 0), (1, 3, 0), (2, 1, 1), (2, 2, 0)]
nev = [(k, p) for (k, p, e_), ms in mixes.items() if (p // 4, p % 4, e_) in never and ms]
nev += [(k, p) for (k, p, e_), gs in m34.items() if (p, e_) == (9, 0) and any(g > 0 for g in gs)]
nz = [x for x in opens_z if (x[1] // 4, x[1] % 4) in ((1, 1), (1, 3), (2, 1), (2, 2)) or (x[1] == 2 and x[2] & 1)]
check("NEG: the sends that can never open stay closed and are never handed to fxs_open12 (LFO 2 Sine+ down, LFO 1 Pos "
      "Sine down at depth 1, LFO 1 at lfoamount 0, ExpUp / Sqr+ down, Amount 0)", not nev and not nz, (nev[:4], nz[:4]))
check(f"cost: the frame's look at the slots reads the pads' settings through the entries it found them at: no store "
      f"look-up (fw_setting) from fxs_open_mask in 48 steady frames, its code (+ pad_class) at most {NEG_FRAME} "
      f"instructions a frame ({gmask:.1f})", not looks and 0 < gmask <= NEG_FRAME, (len(looks), gmask))
# the store look-ups kept: each pad's entry gives what fw_setting gives (and a store holds each id once)
WCA = u.master() + WC
bad_wc, seen_wc = [], 0
for p in range(16):
    st = APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30
    ents, cnt = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA)
    ids = [e.r16(ents + 8 * i) for i in range(cnt)]
    for j, pid_ in enumerate((8, 0xB, 0x1A9, 0x1AD)):
        if ids.count(pid_) > 1:
            bad_wc.append((p, pid_, "twice in the store"))
    c = WCA + WC_P + p * WC_PSZ
    if not (e.r16(WCA + WC_NEEDP) >> p & 1) or e.r32(c) & 0xFFFFFFFF != ents:
        continue                                       # (only the pads whose ranges the last answer used)
    seen_wc += 1
    for j, pid_ in enumerate((8, 0xB, 0x1A9, 0x1AD)):
        at = e.r16(c + 12 + 2 * j)
        mine = 0 if at == 0xFFFF else e.r32(ents + at + 4) & 0xFFFFFFFF
        if mine != s.setting(st, pid_) & 0xFFFFFFFF:
            bad_wc.append((p, pid_, mine))
check(f"the settings fxs_open_mask keeps the entries of are fw_setting's own values ({seen_wc} pads' stores, 4 ids "
      f"each), and no store holds one of them twice", seen_wc >= 6 and not bad_wc, bad_wc[:4])
# live: an edit of LFO 2's Wave / LFO 1's settings counts at the next frame
live = []
for (r, c), pid_, val, want in (((0, 2), 0x1A9, 4, 3), ((0, 2), 0x1A9, 5, 2), ((1, 3), 0xB, 500, 1),
                                ((1, 3), 0xB, 0, 0), ((1, 1), 8, 0, 1), ((1, 1), 8, 7, 0)):
    u.amsg(r, c, pid_, val)
    got = open_bits()[0] >> (2 * (r * 4 + c)) & 3
    live.append(((r, c), hex(pid_), val, got, want))
check("live: LFO 2's Wave Sine+ -> Sine -> Sine+ on (0,2), LFO 1's lfoamount 0 -> 500 -> 0 on (1,3), its lfowave Pos "
      "Sine -> Saw -> Pos Square on (1,1): which sends can open follows within the message's two frames",
      all(g == w for *_, g, w in live), live)


def slot_set(rc, dest, src, off, fmt, value):
    """a pad's modulation slot (dest, src) changed in its cell (the slots the GUI reads; 12 bytes: amount, src, dest)"""
    st = APP + 0x1840 + rc[0] * 0xF0 + rc[1] * 0x30
    lst, n = e.r32(st + 0x10) & 0xFFFFFFFF, e.r16(st + 0x14)
    hit = [lst + 12 * i for i in range(n) if e.r16(lst + 12 * i + 6) == dest and e.r16(lst + 12 * i + 4) == src]
    assert len(hit) == 1, (rc, dest, src)
    uc.mem_write(hit[0] + off, struct.pack(fmt, value))
    u.steps(20)                                # every pad's slots read again by the GUI (one pad a frame)


live = []
for rc, dest, src, off, fmt, val, want in (((2, 2), 0xD9, 6, 0, "<i", -500, 1), ((2, 2), 0xD9, 6, 0, "<i", 0, 0),
                                           ((1, 0), 0xB, 1, 6, "<H", 0x9, 0), ((1, 0), 0x9, 1, 6, "<H", 0xB, 1)):
    slot_set(rc, dest, src, off, fmt, val)
    live.append((rc, hex(dest), val, open_bits()[0] >> (2 * (rc[0] * 4 + rc[1])) & 3, want))
check("live: a slot's Amount 0 -> -500 -> 0 (LFO 3 Sine on (2,2)'s FX 1), the ENV slot on (1,0)'s lfoamount moved away "
      "and back (its LFO 1 Pos Sine then 0..1): which sends can open follows once the GUI has read the slots",
      all(g == w for *_, g, w in live), live)

# WAVES (faders at 0): every bipolar wave pushing down opens (LFO 1 Saw, Rev Saw, Triangle, Sine, Square, Random; LFO 2 /
# LFO 3 those and Drift); SEQ slots count only while their sequence is MOD with a step above 0; LFO 1 Pos waves by
# the lowest / highest depth the slots on lfoamount allow; the store look-ups kept follow a store that moved or grew
L1W = (0, 1, 2, 4, 6, 8)                                # stock's lfowave: Saw, Rev Saw, Triangle, Sine, Square, Random
L23W = (0, 1, 2, 4, 6, 8, 11)                           # lfo.c: Saw, RevSaw, Tri, Sine, Square, Random, Drift
WAV_RC = ((0, 0), (0, 1), (0, 2), (0, 3), (1, 1), (1, 2), (1, 3))   # (not (1,0): NEG's ENV on its LFO 1 depth stays in
WAV, WAV_PRM = {}, {}                                               # the engine's pad list, as 2.6 leaves it on a load)
for i, rc in enumerate(WAV_RC):
    WAV[rc] = (0, 0, [("fx1send", "lfo1", 0, -500), ("fx2send", "lfo2", 0, -500), ("fx3send", "lfo3", 0, -500)])
    WAV_PRM[rc] = [("lfowave", L1W[i % 6]), ("lfoamount", 1000), ("lfo2wave", L23W[i]), ("lfo3wave", L23W[(i + 3) % 7])]
WAV.update({(1, 0): (0, 0, [("fx1send", "seq5g0", 0, 500), ("fx2send", "seq7g0", 0, 500)]),   # SEQ 5: a step 100;
                                                                                    # SEQ 7: MOD, its steps 0
            (2, 0): (0, 0, [("fx1send", "seq6g0", 0, 500), ("fx2send", "seq7g0", 0, 500)]), # SEQ 6: PADS
            (2, 1): (0, 0, [("fx1send", "lfo1", 0, 500), ("fx2send", "lfo1", 0, -500),      # Pos Sine, lfoamount 0,
                            ("lfoamount", "velocity", 0, 500)]),                             # VEL +500: 0 .. 0.5 x VEL
            (2, 2): (0, 0, [("fx1send", "lfo1", 0, 500)]),                                   # Pos Sine, lfoamount 0
            (2, 3): (0, 0, [("fx1send", "lfo1", 0, -500), ("lfoamount", "lfo3", 0, -100),   # Pos Square, depth 300
                            ("lfoamount", "env1", 1, -250)])})                               # - |100| - 250 < 0
WAV_PRM.update({(2, 1): [("lfowave", 5), ("lfoamount", 0)], (2, 2): [("lfowave", 5), ("lfoamount", 0)],
                (2, 3): [("lfowave", 7), ("lfoamount", 300)]})
WAV_PRM = {rc: WAV_PRM.get(rc, []) + [("lforate", 1000), ("lfo2rate", 14), ("lfo3rate", 13)] for rc in WAV}
WAV_PRM[(2, 3)] += [("lfo3wave", 4)]
WAV_SEQS = {1: [(0, STEP)], 5: [(0, 0), (1, 100)], 7: [(0, 0), (2, 0)]}
WAV_PATS = {7: {1: [(3, 0)], 2: [(4, 0)], 3: [(5, 0)]}}    # SEQ 7: steps in all four patterns, all 0
WAV_OPEN12 = {rc: 3 for rc in WAV_RC}
WAV_OPEN12.update({(1, 0): 1, (2, 1): 1, (2, 3): 1})
WAV_OPEN34 = {rc: 1 for rc in WAV_RC}
u.load(project(u.booted, True, WAV, {}, WAV_PRM, None, WAV_SEQS, WAV_PATS))
u.steps(40)


def pat_vals(n):
    """sequence n's four patterns as the app holds them (pattern l's event list at + 0x2c x l): their step values"""
    out = []
    for l in range(4):
        lst = APP + 0x1C00 + ((n - 1) // 4) * 0x370 + ((n - 1) % 4) * 0xB0 + 0x18 + 0x2C * l
        h, cnt, pp = (e.r32(lst + o) & 0xFFFFFFFF for o in (0, 4, 16))
        pool = e.r32(pp) & 0xFFFFFFFF if pp else 0
        out.append(sorted(e.r16(pool + 0x18 * (e.r16(h + 2 * i) & 0x3FFF) + 0x10) for i in range(cnt))
                   if cnt and h and pool else [])
    return out


pv7 = pat_vals(7)
check(f"WAVES: SEQ 7 (MOD) holds the steps the project gave in each of its four patterns, all 0 ({pv7})",
      pv7 == [[0, 0], [0], [0], [0]], pv7)
u.notes(WAV)
s.pad_msg(0x42, 2, 1, 62, bits(0.787))                  # (2,1): its newest note with a velocity (the engine reads a float
u.steps(4)                                              # there: the notes above give VEL 0)
for d_ in (mixes, m34, vat, vat1, asks):
    d_.clear()
opens_z.clear()
ST.update(key=None, cur=None, open=None, ctx=None)
want12 = sum(v << (2 * (r * 4 + c)) for (r, c), v in WAV_OPEN12.items())
want_mask = sum(1 << (r * 4 + c) for (r, c) in WAV_OPEN12) | sum(1 << ((v >> 1) * 16 + r * 4 + c) for (r, c), v in WAV_OPEN34.items())
o12, nmask = open_bits()
o34 = e.r32(u.master() + WC + WC_O34) & 0xFFFFFFFF   # fxs_open_mask's FX 3 / FX 4 answer (fx34.c's pad mask below)
want34 = sum(v << (2 * (r * 4 + c)) for (r, c), v in WAV_OPEN34.items())
check(f"WAVES (faders at 0): LFO 1 down on Saw / Rev Saw / Triangle / Sine / Square / Random, LFO 2 and LFO 3 down on "
      f"Saw / RevSaw / Tri / Sine / Square / Random / Drift each can open; SEQ up on a MOD sequence with a step above 0 "
      f"can, on one whose steps are 0 (SEQ 7: in all four patterns, on (1,0)'s and (2,0)'s FX 2) or that is not MOD "
      f"cannot; LFO 1 Pos Sine at lfoamount 0: up with VEL on its depth "
      f"can, down cannot, with no slot neither; Pos Square down at depth 300 - |LFO 3 100| - ENV 250 can (FX 1 / FX 2 "
      f"{o12:#x}, want {want12:#x}; FX 3 / FX 4 {o34:#x}, want {want34:#x}; pad mask {nmask:#x}, want {want_mask:#x})",
      o12 == want12 and o34 == want34 and nmask == want_mask, (hex(o12), hex(o34), hex(nmask)))
hooks = neg_hooks()
own_w = Own(uc, s, {"fxs_open_mask", "pad_class", "seq_up"})
own_w.n.clear()
n0b = s.blocks
u.steps(96)
n1b = s.blocks
for h in hooks + own_w.h:
    uc.hook_del(h)
wmask = own_w.n["gui"] / 96
KW = list(range(n0b, n1b))
neg_judge(WAV, [(rc, "fx1send") for rc in WAV_RC], KW,
          "WAVES: LFO 1 down on each bipolar wave (Saw, Rev Saw, Triangle, Sine, Square, Random) at fader 0: mixed exactly "
          "where Amount x v > 0, at the law", False)
neg_judge(WAV, [(rc, "fx2send") for rc in WAV_RC] + [(rc, "fx3send") for rc in WAV_RC], KW,
          "WAVES: LFO 2 (FX 2) and LFO 3 (FX 3) down on each bipolar wave (Saw, RevSaw, Tri, Sine, Square, Random, "
          "Drift) at fader 0: mixed exactly where Amount x v > 0, at the law", False)
neg_judge(WAV, [((2, 1), "fx1send"), ((2, 3), "fx1send")], KW,
          "WAVES: LFO 1 Pos Sine up at lfoamount 0 with VEL +500 on its depth, Pos Square down at depth 300 with LFO 3 "
          "-100 and ENV -250 on it: mixed exactly where Amount x v > 0, at the law", False)
wnev = [(k, p, e_) for (k, p, e_), ms in mixes.items() if ms and ((p, e_) in ((4, 1), (8, 0), (8, 1), (9, 1), (10, 0)))]
wnz = [x for x in opens_z if x[1] in (8, 10) or (x[1] == 9 and x[2] & 2) or (x[1] == 4 and x[2] & 2)]
check("WAVES: the sends that can never open stay closed, never handed to fxs_open12 (SEQ 7 MOD with steps 0 in all "
      "four patterns on (1,0)'s and (2,0)'s FX 2, (2,0) wholly closed; SEQ 6 PADS, LFO 1 Pos Sine down from lfoamount 0 + VEL, Pos Sine at lfoamount 0)", not wnev and not wnz, (wnev[:4], wnz[:4]))
check(f"cost: fxs_open_mask + pad_class + seq_up a GUI frame, project WAVES (10 pads' ranges, 3 sequences looked at "
      f"every frame), nothing edited: at most {WAV_FRAME} instructions ({wmask:.1f})", 0 < wmask <= WAV_FRAME, wmask)


def seq_event(n, k, value, l=0):
    """sequence n's pattern l + 1 (first by default): step k's event value (the app's cell, as stepmod.c's editor
    writes it)"""
    lst = APP + 0x1C00 + ((n - 1) // 4) * 0x370 + ((n - 1) % 4) * 0xB0 + 0x18 + 0x2C * l
    pool = e.r32(e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    hit = [pool + 0x18 * (e.r16((e.r32(lst) & 0xFFFFFFFF) + 2 * i) & 0x3FFF) for i in range(e.r32(lst + 4))]
    hit = [a for a in hit if e.r32(a + 4) == k * 960]
    assert len(hit) == 1, (n, k)
    uc.mem_write(hit[0] + 0x10, struct.pack("<H", value))
    u.steps(2)


def seq_mode(n, mode):
    """sequence n's mode (0xb7) through the app's set message, as the sequence page sends it"""
    uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, TAG_MSG, 0x100 | ((n - 1) // 4) << 4 | (n - 1) % 4, 0,
                                              0xB7, mode, 0))
    assert s.call(0x080A1718, APP, SCRATCH + 0x7C0)[0]
    u.steps(2)


def seq_bit(n, on):
    """struct stepmod's MOD bit of sequence n as bank 1's sm_mode writes it (here alone: the cell's notes kept)"""
    a = (e.r32(u.master() + J3_PTR) & 0xFFFFFFFF) + J3_STEPMOD
    m = e.r32(a) & 0xFFFFFFFF
    uc.mem_write(a, struct.pack("<I", m | 1 << (n - 1) if on else m & ~(1 << (n - 1))))
    u.steps(2)


live = []
for what, fn, args, rc, want in (("SEQ 5 step 100 -> 0", seq_event, (5, 1, 0), (1, 0), 0),
                                 ("SEQ 5 step 0 -> 100", seq_event, (5, 1, 100), (1, 0), 1),
                                 ("SEQ 7 step 0 -> 60", seq_event, (7, 2, 60), (1, 0), 3),
                                 ("SEQ 7 step 60 -> 0", seq_event, (7, 2, 0), (1, 0), 1),
                                 ("SEQ 5's MOD bit off, its steps kept", seq_bit, (5, 0), (1, 0), 0),
                                 ("SEQ 5's MOD bit on", seq_bit, (5, 1), (1, 0), 1),
                                 ("SEQ 5 MOD -> PADS", seq_mode, (5, 0), (1, 0), 0)):
    fn(*args)
    live.append((what, open_bits()[0] >> (2 * (rc[0] * 4 + rc[1])) & 3, want))
J3W = e.r32(u.master() + J3_PTR) & 0xFFFFFFFF
check(f"live: a SEQ send follows its sequence within two frames: a step set to 0 and back, a sequence whose steps were "
      f"0 given one and back, its MOD bit off and on, a sequence switched to PADS (MOD mask {e.r32(J3W + J3_STEPMOD) & 0xFFFFFFFF:#x})",
      all(g == w for _, g, w in live), live)
# a step above 0 in pattern 2 alone, then in pattern 4 alone, of SEQ 7 (its steps 0 in all four patterns): the FX 2
# sends at fader 0 that follow it, (1,0)'s and (2,0)'s (their FX 1: SEQ 5, PADS by now, and SEQ 6, PADS), open
live = []
for what, args, want in (("SEQ 7 pattern 2's step 0 -> 60 (its only step above 0)", (7, 3, 60, 1), (2, 2)),
                         ("SEQ 7 pattern 2's step 60 -> 0", (7, 3, 0, 1), (0, 0)),
                         ("SEQ 7 pattern 4's step 0 -> 60 (its only step above 0)", (7, 5, 60, 3), (2, 2)),
                         ("SEQ 7 pattern 4's step 60 -> 0", (7, 5, 0, 3), (0, 0))):
    seq_event(*args)
    o = open_bits()[0]
    live.append((what, (o >> 8 & 3, o >> 16 & 3), want))
check("live: a SEQ send at fader 0 follows a step in any of its sequence's four patterns within two frames: SEQ 7 (MOD, "
      "steps 0 in all four) given a step above 0 in pattern 2 alone, then in pattern 4 alone, opens (1,0)'s and (2,0)'s "
      "FX 2; back to 0 closes them", all(g == w for _, g, w in live), live)
# the store look-ups kept: a store that gains lfoamount, a store whose entries moved
P22 = APP + 0x1840 + 2 * 0xF0 + 2 * 0x30
ents0, cnt0, cap0 = e.r32(P22 + 4) & 0xFFFFFFFF, e.r16(P22 + 0xA), e.r16(P22 + 0xC)
at_a = [i for i in range(cnt0) if e.r16(ents0 + 8 * i) == 0xB]
assert len(at_a) == 1 and cnt0 < cap0, (at_a, cnt0, cap0)
live = []
uc.mem_write(ents0 + 8 * at_a[0], struct.pack("<H", 0x7FFF))   # (2,2)'s lfoamount entry gone (another id)
u.steps(2)
live.append(("lfoamount gone", open_bits()[0] >> 20 & 3, 0))
assert s.call(0x08093EF6, P22, 0xB, 600)[0]                    # stock's store add: lfoamount 600, at the end
u.steps(2)
live.append((f"lfoamount added (count {cnt0} -> {e.r16(P22 + 0xA)})", open_bits()[0] >> 20 & 3, 1))
MOVED = next(a for a in range(0x7F000000, 0x60000000, -0x100000)   # a page nothing maps (the copy's home)
             if all(not (lo <= a + 0xFFF and a <= hi) for lo, hi, _ in uc.mem_regions()))
uc.mem_map(MOVED, 0x1000)
n22 = e.r16(P22 + 0xA)
uc.mem_write(MOVED, bytes(uc.mem_read(ents0, 8 * n22)))
uc.mem_write(MOVED + 8 * (n22 - 1) + 4, struct.pack("<i", 0))  # in the moved copy lfoamount is 0
uc.mem_write(P22 + 4, struct.pack("<I", MOVED))
u.steps(2)
live.append(("entries moved, lfoamount 0 there", open_bits()[0] >> 20 & 3, 0))
uc.mem_write(P22 + 4, struct.pack("<I", ents0))
u.steps(2)
live.append(("entries back (600)", open_bits()[0] >> 20 & 3, 1))
check("live: the entries fxs_open_mask keeps follow the store: (2,2)'s lfoamount gone (0: LFO 1 Pos Sine up never "
      "opens), added again by stock's store add at the end (600: it can), its entries moved to a copy holding 0, and "
      "back", all(g == w for _, g, w in live), live)

# P34: FX 3 / FX 4 slots only (no LFO / SEQ slot on any FX 1 / FX 2 send): the frame's quick look sees them
P34 = {(0, 0): (0, 0, [("fx3send", SEQ, 0, 500)]), (0, 1): (0, 0, [("fx4send", "lfo2", 0, 600)]),
       (1, 0): (0, 0, [("fx3send", "lfo2", 0, -500)])}
P34_PRM = {rc: [("lfo2wave", 4), ("lfo2rate", 14)] for rc in P34}
u.load(project(u.booted, True, P34, {}, P34_PRM))
u.steps(40)
u.notes(P34)
u.steps(4)
for d_ in (mixes, m34, vat, vat1, asks):
    d_.clear()
ST.update(key=None, cur=None, open=None, ctx=None)
hooks = neg_hooks()
p0b = s.blocks
u.steps(40)
p1b = s.blocks
for h in hooks:
    uc.hook_del(h)
lfom = [e.r32(J3 + J3_FXS + o) & 0xFFFFFFFF for o in (0x0, FXS_SEQ)]   # struct fxs: lfo, seq (FX 1 / FX 2)
check(f"P34: FX 3 / FX 4 slots only (FX 1 / FX 2 masks {lfom[0]:#x} / {lfom[1]:#x})", lfom == [0, 0], lfom)
neg_judge(P34, [((0, 0), "fx3send")], list(range(p0b, p1b)), "P34: FX 3 at fader 0 + SEQ 50 % open every block", False)
neg_judge(P34, [((0, 1), "fx4send"), ((1, 0), "fx3send")], list(range(p0b, p1b)),
          "P34: FX 4 at 0 + LFO 2 +60 %, FX 3 at 0 + LFO 2 -50 %: mixed exactly where Amount x v > 0", True)

# ---------------------------------------------------------------------------------------------------------------------
# 3. bank 2 erased, P1
del u, s, e, uc
u = Rig(False)
s, e, uc = u.s, u.e, u.uc
u.load(project(u.booted, True))
for (r, c) in LFO_PADS:
    u.amsg(r, c, 0x1A9, 4)
    u.amsg(r, c, 0x1AA, 14)
for (r, c) in LFO3_PADS:
    u.amsg(r, c, 0x1AD, 4)
    u.amsg(r, c, 0x1AE, 13)
u.steps(40)
u.notes()
u.steps(4)
asked = set()


def h_send2(u_, a, sz, d):
    pad, r3 = u_.reg_read(UC_ARM_REG_R4) & 0xFFFFFFFF, u_.reg_read(UC_ARM_REG_R3) & 0xFFFFFFFF
    asked.add((u.pid(pad), 1 if r3 - pad in (0x55C, 0xB88) else 0))


hooks = [uc.hook_add(UC_HOOK_CODE, h_send2, begin=FXSEND, end=FXSEND)]
sha2, n2 = u.record(30)
for h in hooks:
    uc.hook_del(h)
want_up = {(rc[0] * 4 + rc[1], 0) for rc in UPS if rc[0] != SLICER_ROW}   # (Slicer pads do not render here)
print(f"bank 2 erased, P1: output {sha2} ({n2} blocks); sends asked {sorted(asked)}")
check(f"bank 2 erased, P1: 30 blocks of output = 2.6's ({sha2} vs {NOB2_SHA})", sha2 == NOB2_SHA, sha2)
check("...only the sends whose fader is up are mixed (stock's), a fader at 0 stays closed whatever its slots",
      asked == want_up, sorted(asked ^ want_up))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
