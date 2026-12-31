"""Main+'s filter and delay start from nothing (2.10): while no pad uses them the audio task does not look at them (padfx.h PF_GATE) and
the screen's task sleeps (PF_DOZE). Whole firmware, noise at power-on, FZ + DN, sixteen pads of the six kinds. Everything that can make
a pad use them, from that sleep: the sound of every block is the one of the same hands with the gate held open and the screen's task
never asleep, from the first block of the first note; it is also, by the sums below, the one of the build before the gate:
- a knob with a note in the same breath, a frame before, a frame after; turned under a held note; an entry that was not there; Send
  put to 0 under ringing repeats, and up again; Off, asleep, On again; the delay's Mode from Off and back to it, its Send up;
- PASTE of a pad that uses them, CUT, CLEAR (under ringing repeats too), a .clip, a .clipgrp, another project, New, a pad's Mode, another WAV on an
  Oscillator pad (its settings go aside and come back);
- a slot set on a sleeping pad (LFO 2, VEL, MOD SEQ), a CC's (its first move, and a Learn: the slot under a moving CC), LIVE REC takes;
- hundreds of random edits;
- the audio task coming in between two instructions of the screen's functions, at seventy places of them.
python test_padfx_gate.py sums: the sums, on another tree."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import pickle
import random

import numpy as np

from padfxrig import *
from page2rig import cvalue

ENGINE, SETPAR, REC_BTN, SLOT_SET, CRIT_IN, CRIT_OUT = 0x24037038, 0x0809FA50, 0x080524CD, 0x08094A98, 0x08087FD8, 0x08088024
LFO2, VEL, SEQ1, CC22 = 5, 0x0D, 0x4000, 0x8000 | 22      # sources, as a slot holds them
ENV, LFO1, LFO3, KEY, GLIDE, WHEEL, EXP1 = 1, 4, 6, 0x0E, 3 << 5, 0x19, 0x12
LEVEL, RESO, FX1, FX3 = 2, 0x11, 0xD9, 0x14E                 # stock's settings, as targets
HELD = {"pfcutoff": 300, "pfres": 700, "pddiv": 0, "pdfeedback": 600, "pdtype": SYNCED}
KIND = [(0, {}, 0), (1, {}, 1), (2, {}, 2), (3, {}, 3), (0, {"oscshape": 1}, None), (0, {"wtwave": 2}, None)]
ALL = range(16)
CLIPS = 2                                                   # saveload.h SL_K_CLIPS
# (Twelve taken again when the delay's Mode got its Off: "every knob", "a CC, a Learn", "LIVE REC", "live Inputs", "random edits 4" of the
#  slots, "moved 7" to 10 and 12 to 14. Before that each was found the same as the build before, block for block, once what differs by design
#  was put aside: no slot on the Mode, which now runs through five positions; the pad's page open as its Mode is turned, which is no longer
#  always a new entry; and the message a load sends for a Mode on Sync, which was the default and not sent: the load ends a block later)
# (Three taken again in 2.11, the ones that load a .clip or a .clipgrp: the load has one more pass of the disk task, which keeps the old pads
#  for UNDO (saveload.c keep_old), so it ends later. With that pass left out all three were the sums they had been.)
# (Two taken again for 2.12, on CYB2.11: "live Inputs" and "such slots: part". One of their pads was on In 1+2, which is stereo on every pad
#  since (test_input12.py); all four are on In 1 or In 2 now.)
SUMS = {
    "Filter On, the note in the same breath": "1b5d02eb94e8",
    "Filter On, the note a frame later": "4abb145789b7",
    "Filter On a frame after the note": "be9b93bd99d9",
    "Send up, the note in the same breath": "65a37cd7e995",
    "Send up a frame after the note": "7afc30d94e4d",
    "every knob, under held notes": "84d73e05743c",
    "a pad that holds none of them": "0cb4d6c687f8",
    "off, up again, asleep, on again": "3e6ac55188b0",
    "the delay's Mode": "b94aaaf4a232",                     # (new with Off: as it was first right, no build before to be the same as)
    "PASTE": "19cf54cf0fe1",
    "CLEAR": "ceaf49b5b303",
    "CUT": "9b89553226bb",
    "a .clip": "30a11581ca74",
    "a .clipgrp": "e4a4f32aa689",
    "another project": "96353a0b8218",
    "New": "1dcb0c8be3a7",
    "a pad's Mode, another WAV": "34dc43350aaa",
    "slots": "b7a6988e6ce0",
    "a CC, a Learn": "49923c4301d5",
    "LIVE REC": "a35602108968",
    "live Inputs": "ae7b09312f00",
    "slots that switch nothing on, pads off": "5358232c8e06",
    "such slots: note": "7075b36eb3ed",
    "such slots: value": "e2125df2cdd2",
    "such slots: others": "68a904a747bc",
    "such slots: gone": "a48990352b95",
    "such slots: step": "f8f163731d17",
    "such slots: part": "91d04677f2f9",                     # (new in 2.10: the same)
    "such slots, on under a note": "e9e36febb472",
    "such slots, on by every door": "29941f2dcee3",
    "such slots, random edits 4": "e9121af910b0",
    "such slots, random edits 5": "5f8362db5686",
    "such slots, random edits 6": "66fc7dd4b319",
    "such slots put on, taken off, moved 7": "95fb8e9e6ecc",
    "such slots put on, taken off, moved 8": "d9c06d32bb63",
    "such slots put on, taken off, moved 9": "1feed52050fb",
    "such slots put on, taken off, moved 10": "f8fbcb8a9428",
    "such slots put on, taken off, moved 11": "905b2810b468",
    "such slots put on, taken off, moved 12": "128c57e9f7a1",
    "such slots put on, taken off, moved 13": "bc50c1d61dd1",
    "such slots put on, taken off, moved 14": "67aa5b1bad8e",
    "such slots put on, taken off, moved 15": "c789bde2f9b0",
    "such slots put on, taken off, moved 16": "e40008cec696",
    "random edits 1": "0a76793b8f48",
    "random edits 2": "0e2f94a3b546",
    "random edits 3": "d483dd8834ce",
}


def pads(more={}, held=ALL):
    return {p: (KIND[p % 6][0], {"samtrigtype": 1, "polymode": 2, **KIND[p % 6][1], **(HELD if p in held else {}), **more.get(p, {})}, [], KIND[p % 6][2])
            for p in ALL}


class Way(Unit):
    """way "as it is", or "open": the audio task's gate open before every block, a pad with any slot in use (as in 2.9), the screen's task
    never asleep"""
    def __init__(self, way):
        super().__init__()
        s = self.s
        self.way, self.heard, self.extra = way, [], None
        self.e.stubs.pop(self.sym["pfx_tick"] & ~1)
        self.gated = "pf_touch" in self.sym
        if self.gated:
            self.GATE = self.header("J3_FXS") + 15
            self.CALM, self.USED, self.MODP = (cvalue(f"offsetof(struct pf, {n})", "padfx.h") for n in ("calm", "used", "modp"))
        self.e.stubs[self.sym["stepmod_value"] & ~1] = lambda: self.e.ret(self.s.blocks * 3 & 127)     # (a MOD SEQ that moves)
        block, frame = s.audio_block, s.gui_frame

        def audio(count=400_000_000):
            if way == "open" and self.pf() > 2:
                self.uc.mem_write(self.at_j3 + self.GATE, b"\1")
                self.w16(self.pf() + self.USED, self.r16(self.pf() + self.USED) | self.r16(self.pf() + self.MODP))
            ok = block(count)
            self.heard.append(hashlib.sha256(s.out()).digest()[:8])
            return ok

        def gui(count=400_000_000):
            if way == "open" and self.pf() > 2:
                self.w32(self.at_j3 + J3_PF, self.r32(self.at_j3 + J3_PF) & ~1)
                self.uc.mem_write(self.pf() + self.CALM, b"\0")
            n, was = s.blocks, self.extra
            ok = frame(count)
            if was and s.blocks == n:                       # (that place was not come by in this frame: the block after it)
                ok = ok and s.audio_block()
            self.extra = None
            return ok
        self.at_j3 = self.j3()
        s.audio_block, s.gui_frame = audio, gui

    def pf(self):
        w = self.r32(getattr(self, "at_j3", 0) + J3_PF) if hasattr(self, "at_j3") else 0
        return w & ~1 if w > 2 else w

    def asleep(self):
        """nothing in use: the gate shut, the screen's task asleep"""
        return self.r32(self.at_j3 + J3_PF) & 1 == 1 and self.r8(self.at_j3 + self.GATE) != 1 and not self.r16(self.pf() + self.USED)

    def note(self, p, on=1, n=60): self.s.pad_msg(0x42 if on else 0x43, p >> 2, p & 3, n, 100 if on else 0)

    def with_mode(self, p, k, on=1):
        """the delay of a pad that never had one is Off: given Sync first, by hand (the sums below are from before there was an Off)"""
        if k == SEND and on and not self.store(p).get(IDS[HOW]):
            self.turn(p, HOW, SYNCED, steps=0)

    def slot(self, p, k, src, amt, sl=0):
        """a slot set as the MOD page sets it: the page opened on that setting (its title, page2.c), the slot in the same breath"""
        self.with_mode(p, k)
        mod = self.r32(0x24002E6C) + 0x83F58
        was = self.uc.mem_read(mod + 0x9E50, 2)
        self.w16(mod + 0x9E50, IDS[k])
        assert self.s.call(self.sym["p2_mod_title"] | 1, mod)[0]
        self.uc.mem_write(mod + 0x9E50, bytes(was))
        assert self.s.call(SLOT_SET, self.cell(p), self.data(struct.pack("<iHHhH", amt, src, IDS[k], sl, 0)))[0]

    def set_(self, p, k, v):
        """the entry first, then the knob's message (page2.c p2_knob), no frame yet. The Mode counted from Normal"""
        self.with_mode(p, k, v)
        self.turn(p, k, v + (k == HOW), steps=0)


def nm_ranges(names):
    import subprocess
    out = subprocess.run(["arm-none-eabi-nm", "-S", fwrig.ELF], capture_output=True, text=True, check=True).stdout.split("\n")
    at = {f[3]: (int(f[0], 16) & ~1, int(f[1], 16)) for f in map(str.split, out) if len(f) == 4}
    return [at[n] for n in names if n in at]


# ---- the cases: each from a project whose pads hold settings and use none, asleep
def knob(u, dn, k=FILT, v=1):
    for p in range(6):
        if dn < 0:
            u.note(p)
            u.steps(-dn)
        u.set_(p, k, v)
        if dn >= 0:
            u.steps(dn)
            u.note(p)
        u.steps(6)
    u.steps(30)


def under(u):
    for p in range(6):
        u.note(p)
    u.steps(10)
    for k, v in ((FILT, 1), (CUT, 900), (RES, 100), (MODE, 2), (SEND, 800), (HOW, 3), (FILT, 2), (HOW, 0), (TIME, 0), (SYNC, 3), (FB, 900), (FILT, 0), (SEND, 0)):
        for p in range(6):
            u.set_(p, k, v)
        u.steps(7)
    for p in range(6):
        u.note(p, 0)
    u.steps(80)


def fresh_entry(u):
    for p in (12, 13, 14, 15):                              # (they hold none)
        u.set_(p, SEND, 700)
        u.note(p)
        u.steps(3)
        u.set_(p, FILT, 1)
        u.steps(9)
    u.steps(30)


def ring(u, *p, n=12):
    """repeats that ring, their notes over"""
    for q in p:
        u.set_(q, SEND, 900)
        u.set_(q, FILT, 1)
        u.note(q)
    u.steps(n)
    for q in p:
        u.note(q, 0)
    u.steps(3)


def off_on(u):
    ring(u, 0, 1, 4)
    for p in (0, 1, 4):
        u.set_(p, SEND, 0)
    u.steps(25)
    u.set_(0, SEND, 500)                                    # up again under the repeats
    u.note(0)
    u.steps(25)
    for p in (0, 1, 4):
        u.set_(p, SEND, 0)
        u.set_(p, FILT, 0)
    u.steps(900)                                            # rung out, asleep
    u.back = u.asleep() if u.gated else True
    u.set_(1, FILT, 1)
    u.note(1)
    u.steps(1)
    u.set_(4, SEND, 900)
    u.note(4)
    u.steps(40)


def by_mode(u):
    """the delay's Mode, its Send up all along: Off, asleep; each Mode with the note in the same breath, before it, after it; Off under
    ringing repeats (they ring out), asleep, and again; an LFO 2 on the Mode, a CC, a paste"""
    for p in (0, 1, 2, 3, 4, 5, 12, 14):
        u.turn(p, HOW, OFF, steps=0)
        u.turn(p, SEND, 800, steps=0)
        for k, v in ((FB, 300), (SYNC, 2), (TIME, 20)):    # (repeats that end within the wait below)
            u.turn(p, k, v, steps=0)
        u.note(p)
    u.steps(60)
    quiet = u.asleep() if u.gated else True
    for i, p in enumerate((0, 1, 2, 3, 12)):
        if i & 1:
            u.note(p)
            u.steps(i >> 1)
        u.turn(p, HOW, 1 + i % 4, steps=0)
        if not i & 1:
            u.note(p)
        u.steps(18)
        u.note(p, 0)
        u.steps(7)
        u.turn(p, HOW, OFF, steps=0)
        u.note(p)
        u.steps(11)
    u.steps(900)
    quiet = quiet and (u.asleep() if u.gated else True)
    u.turn(0, HOW, PPSYNC, steps=0)
    u.note(0)
    u.steps(20)
    u.msg(COPY, 0)
    u.msg(PASTE, 5, steps=0)
    u.note(5)
    u.steps(20)
    u.slot(4, HOW, LFO2, 1000)
    u.steps(1)
    u.note(4)
    u.steps(50)
    u.slot(14, HOW, CC22, 1000)
    u.steps(1)
    for v in (90, 0, 127):
        u.cc(0, 22, v, steps=0)
        u.note(14)
        u.steps(15)
    u.back = quiet


def paste(u, what=PASTE):
    u.set_(0, FILT, 1)
    u.set_(0, SEND, 700)
    u.steps(2)
    u.msg(COPY, 0)
    u.set_(0, FILT, 0)
    u.set_(0, SEND, 0)
    u.steps(60)                                             # asleep again, the copy on the clipboard
    u.back = u.asleep() if u.gated else True
    for p in (1, 5, 12):
        u.msg(PASTE, p, steps=0)
        u.steps(1)
        u.note(p)
        u.steps(12)
    u.steps(30)


def gone(u, what):
    ring(u, 0, 1, 2, 3)
    u.msg(what, 1)
    u.steps(4)
    u.msg(what, 2, steps=0)
    u.note(2)
    u.steps(20)
    if what == CUT_:
        u.msg(PASTE, 1, steps=1)
        u.note(1)
        u.steps(20)
    for p in (0, 1, 3):
        u.set_(p, SEND, 0)
        u.set_(p, FILT, 0)
    u.steps(500)
    u.msg(what, 3)
    u.set_(4, FILT, 1)
    u.note(4)
    u.steps(30)


def clip(u):
    for p in (0, 3, 4, 14):
        assert u.clip_load(p, u.clip) == 0
        u.note(p)
        u.steps(14)
    u.steps(20)


def page(u):
    """a .clipgrp: the sixteen pads at once"""
    assert u.grp.count(b'pfcutoff="300"') == 12, u.grp[:900]
    u.s.card.files["x.clipgrp"] = u.grp.replace(b'pfcutoff="300"', b'pfcutoff="350" pfilter="2" pdsend="650"', 9)
    u.s.call(u.sym["sl_load"] | 1, CLIPS, 0, u.text(0x900, "0:\\Clips\\x.clipgrp"))
    for p in range(6):                                      # (while it comes)
        u.note(p)
        u.steps(2)
    assert u.ended() == 0
    for p in range(6):
        u.note(p)
        u.steps(6)
    u.steps(20)


def project(u):
    u.load(u.P_USED, steps=40)
    for p in range(6):
        u.note(p)
        u.steps(5)
    u.steps(30)
    u.load(u.NONE, steps=60)                                # and back to one that uses none, its repeats cut
    u.note(0)
    u.steps(20)
    u.pick_project(u.P_USED, steps=30)
    u.note(1)
    u.steps(20)


def new(u):
    ring(u, 0, 1)
    u.new(30)
    u.pick(0, "\\Kit\\g1.wav", steps=20)
    u.note(0)
    u.steps(8)
    u.set_(0, FILT, 1)
    u.steps(8)
    u.set_(0, SEND, 800)
    u.note(0)
    u.steps(30)


def mode(u):
    u.msg(SET, 0, P_MODE, 3)                                # asleep: Sample to Granular, its settings with it
    u.set_(0, FILT, 1)
    u.note(0)
    u.steps(12)
    for p, m in ((0, 0), (0, 1), (2, 3), (1, 0)):           # and in use
        u.set_(p, SEND, 600)
        u.msg(SET, p, P_MODE, m)
        u.note(p)
        u.steps(12)
    u.pick(4, "\\Kit\\g2.wav", steps=15)                    # a WAV on an Oscillator pad: aside, and back
    u.set_(4, FILT, 1)
    u.note(4)
    u.steps(12)
    u.pick(10, "\\Kit\\g2.wav", steps=1)
    u.note(10)
    u.steps(20)


def slots(u):
    for p, k, src, amt in ((0, SEND, LFO2, 700), (1, CUT, VEL, 500), (4, SEND, SEQ1, 900), (5, FILT, LFO2, 1000), (12, SEND, LFO2, 600)):
        u.slot(p, k, src, amt)
        u.steps(1)
        u.note(p)
        u.steps(12)
        u.set_(p, FILT, 1)
        u.steps(6)
    for p in (0, 4):
        u.w16(u.cell(p) + 0x14, 0)                          # taken off
    u.steps(40)
    u.note(0)
    u.steps(20)


def cc(u):
    u.load(u.CCS)
    u.steps(60)
    u.note(0)
    u.note(1)
    u.steps(2)
    for v in (64, 100, 127, 90, 40, 0):
        u.cc(0, 20, v, steps=5)
        u.cc(0, 21, v, steps=5)
    u.steps(200)
    u.cc(0, 21, 127, steps=0)
    u.note(1)
    u.steps(20)
    u.slot(4, SEND, CC22, 1000)                      # Learn: the slot, then the CC's next move
    u.steps(1)
    u.cc(0, 22, 90, steps=0)
    u.note(4)
    u.steps(30)


def rec(u):
    u.load(u.TAKES, steps=0)                                # (no take in the project before it: nothing to wait for. The rig's turns in
    u.steps(60)                                             # lr_lane_load are one an instruction of it: another tree's load would be longer)
    u.uc.mem_write(ENGINE + 0x38, b"\1")
    u.e.stub(0x08069A94)
    u.uc.ctl_flush_tb()
    u.steps(40)

    def press():
        for down in (1, 0):
            assert u.s.call(REC_BTN, ENGINE, down, on="audio")[0]
    press()
    for b in range(60):
        if b % 9 == 3:
            for p, k, v in ((0, SEND, 100 * (b // 9) + 200), (1, FILT, b // 9 % 3)):
                u.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, (p >> 2) << 4 | p & 3, 0))
                assert u.s.call(SETPAR, APP, SCRATCH + 0x800, IDS[k], v)[0]
                u.s.call(u.sym["pf_now"] | 1, p)
        if b % 20 == 0:
            u.note(0)
            u.note(1)
        u.steps(1)
    press()
    for b in range(150):
        if b % 25 == 0:
            u.note(0)
            u.note(1)
        u.steps(1)


def anything(u, seed):
    """random hands, half of them back to where nothing is used"""
    r = random.Random(seed)
    for _ in range(160):
        p, w = r.randrange(16), r.random()
        if w < .45:
            u.note(p, r.random() < .6, r.randrange(48, 72))
        elif w < .85:
            k = r.choice((CUT, RES, MODE, FILT, FILT, FILT, SYNC, FB, SEND, SEND, SEND, HOW, TIME))
            u.set_(p, k, r.choice((0, 0, r.randrange(TOP[k] + 1))) if k in (FILT, SEND) else r.randrange(TOP[k] + (k != HOW)))
        elif w < .92:
            u.msg(r.choice((COPY, PASTE, CUT_, CLR)), p, steps=0)
        elif w < .96:
            u.msg(SET, p, P_MODE, r.randrange(4), steps=0)
        else:
            for q in ALL:
                u.set_(q, FILT, 0)
                u.set_(q, SEND, 0)
            u.steps(r.choice((40, 60, 120)))
        u.steps(r.choice((0, 0, 1, 1, 2, 5)))
    u.steps(60)


def others(u):
    """slots on the settings that switch nothing on, every kind of source (VEL, KEY and a take keep a pad in use), pads that are off; then
    the project is let alone"""
    for p, k, src, amt, sl in ((0, CUT, LFO2, 700, 0), (0, RES, LFO3, 400, 0), (1, CUT, LFO3, 800, 0), (1, FB, ENV, 300, 0), (2, CUT, SEQ1 | 2, 600, 0),
                               (2, RES, LFO1, -500, 0), (3, CUT, LFO2, -300, 0), (3, CUT, LFO3, 600, 1), (3, TIME, LFO2, 200, 0), (4, CUT, SEQ1 | GLIDE | 1, 500, 0),
                               (4, MODE, LFO3, 900, 0), (5, CUT, LFO1, 600, 0), (5, SYNC, LFO2, 700, 0), (6, CUT, LFO1, 700, 0), (6, FB, SEQ1 | 3, 300, 1),
                               (7, CUT, WHEEL, 500, 0), (7, HOW, LFO3, 900, 0), (8, CUT, EXP1, 500, 0), (8, RES, SEQ1 | 1, 700, 2), (9, CUT, CC22, 900, 0)):
        u.slot(p, k, src, amt, sl)
    for p, w2, r2, t2, w3 in ((0, 4, 5, 0, 8), (3, 11, 8, 0, 10), (5, 2, 14, 1, 11), (7, 0, 9, 2, 3)):     # LFO 2's Wave, Rate, Trig; LFO 3's Wave
        for i, v in ((0x1A9, w2), (0x1AA, r2), (0x1AB, t2), (0x1AD, w3)):
            u.s.setting(u.cell(p), i, v)
    u.steps(90)
    return u.asleep() if u.gated else True


def lfos(u):
    """LFO 2 / 3 of the sixteen pads as they stand (lfo.h struct lfo_state: phase, Random's two, the settings, where its draws and its turn
    are), but the values: a pad off has none. With the blocks' sums: a phase one step off is heard much later"""
    at = u.s.call(u.sym["master_block"] | 1)[1] + cvalue("LFO_OFFSET", "lfo.h")
    x = bytes(u.uc.mem_read(at, 24 + 32 * 28))
    assert x[:4] == b"sOFL", x[:4]
    u.heard.append(hashlib.sha256(x[12:20] + b"".join(x[24 + 28 * i + 8:24 + 28 * i + 28] for i in range(32))).digest()[:8])


def told(u, p, k, src, amt, sl=0):
    """a slot on one of stock's settings, as from the pad's MOD page: the cell, the engine's message"""
    assert u.s.call(SLOT_SET, u.cell(p), u.data(struct.pack("<iHHhH", amt, src, k, sl, 0)))[0]
    u.uc.mem_write(SCRATCH + 0x900, struct.pack("<B3xIIIIHh", 0x3A, 0, (p >> 2) << 8 | p & 3, k, sl, src, amt) + bytes(8))
    assert u.s.call(0x08051738, u.s.bus(), SCRATCH + 0x900)[0]


def tempo(u, bpm): u.uc.mem_write(ENGINE + 0x18, struct.pack("<f", bpm))


def off_slots(u):
    """notes and turns while they are off, then on, by a knob, before a note and under one"""
    u.back = others(u)
    for b in range(150):                                    # off: notes over notes, LFO 2 / 3 turned, another tempo
        if b % 7 == 0:
            u.note(b // 7 % 10, 1, 55 + b % 11)
        if b % 7 == 4:
            u.note(b // 7 % 10, b % 3 == 0, 55 + b % 5)
        if b == 60:
            tempo(u, 143.5)
        if b % 40 == 30:
            u.s.setting(u.cell(b // 40), 0x1AA, 3 * (b // 40) + 4)
        u.steps(1)
    u.note(6, 1, 50)                                        # (the newest note over, the one before it sounds)
    u.steps(5)
    u.s.pad_msg(0x42, 1, 2, 72, 30)
    u.steps(3)
    u.note(6, 0, 72)
    u.steps(6)
    for p in range(10):                                     # on under a held note, on before one, by the Send
        if p & 1:
            u.note(p)
        u.set_(p, FILT if p % 3 else SEND, 1 if p % 3 else 700)
        u.steps(1)
        if not p & 1:
            u.note(p)
        u.steps(9)
    u.steps(30)
    for p in range(10):
        u.set_(p, FILT, 0)
        u.set_(p, SEND, 0)
    u.steps(120)
    for p in (0, 3, 5):
        u.note(p)
        u.steps(20)
        u.set_(p, FILT, 1)
        u.steps(20)
    lfos(u)


def off_sources(u):
    """each source's own course, heard from the first block: from the sleep, on under a note that sounds: MOD SEQ, LFO 2, LFO 1. The slots
    are put on while others are there: an LFO 2 starts at its own rate at once"""
    others(u)
    u.slot(4, CUT, SEQ1 | 1, 700)                           # (sequence 1, no Glide)
    u.slot(15, CUT, LFO2, 900)                              # (Granular)
    u.slot(12, CUT, LFO1, 800)
    u.steps(120)
    u.back = u.asleep() if u.gated else True
    for p, n in ((4, 57), (15, 60), (12, 50), (4, 60), (15, 50)):
        u.note(p, 1, n)
        u.steps(5)
        u.set_(p, FILT, 1)
        u.steps(6)
        u.set_(p, FILT, 0)
        u.note(p, 0, n)
        u.steps(100)
    lfos(u)


def off_doors(u):
    """the same pads on by a slot, a paste, a CC, a .clip over one, an LFO 2 on Pan of another pad meanwhile"""
    u.back = others(u)
    u.steps(33)
    u.slot(0, FILT, VEL, 1000)
    u.note(0)
    u.steps(15)
    assert u.s.call(SLOT_SET, u.cell(11), u.data(struct.pack("<iHHhH", 600, LFO2, 3, 0, 0)))[0]          # (3: Pan)
    u.note(11)
    u.steps(40)
    u.set_(3, SEND, 800)
    u.note(3)
    u.steps(25)
    u.set_(13, FILT, 1)
    u.set_(13, SEND, 500)
    u.steps(2)
    u.msg(COPY, 5)
    u.msg(PASTE, 14)
    u.note(14)
    u.steps(8)
    u.set_(14, FILT, 1)
    u.steps(20)
    u.msg(COPY, 13)
    u.msg(PASTE, 7)
    u.note(7)
    u.steps(20)
    assert u.clip_load(1, u.clip) == 0
    u.note(1)
    u.steps(20)
    u.slot(4, SEND, SEQ1 | GLIDE, 900)
    u.note(4)
    u.steps(30)
    u.w16(u.cell(2) + 0x14, 0)                              # (a slot taken off while off, the other settings on after)
    u.steps(18)
    u.set_(2, FILT, 1)
    u.note(2)
    u.steps(20)
    lfos(u)


def jacks(u):
    """something on the live inputs (the engine's input bus: test_padfx_zero.py)"""
    noise = [x.tobytes() for x in np.random.default_rng(1).uniform(-.3, .3, (32, 2, 128)).astype(np.float32)]

    def line_in(uc, *_):
        l, r = struct.unpack("<2I", uc.mem_read(0x2405F154 + 8, 8))
        uc.mem_write(l, noise[u.s.blocks & 31][:512])
        uc.mem_write(r, noise[u.s.blocks & 31][512:])
        uc.mem_write(0x2405F154 + 16, b"\0\1")
    at = u.sym["insert_process"] & ~1
    u.uc.hook_add(UC_HOOK_CODE, line_in, begin=at, end=at)
    u.uc.ctl_flush_tb()


def off_part(u):
    """a pad with a live Input goes from one of its two parts to the other (its mode) while its slots wait, then its Filter is on with no
    note since: VEL, KEY and LFO 1 are the ones of its last note, which the part before played"""
    jacks(u)
    u.load(u.INPUTS, steps=110)
    now = ((1, ENV, 0, VEL), (2, LFO1, 0, 0), (0, ENV, 1, KEY), (3, LFO1, 1, VEL))          # (pad, its slot, its next mode, the slot then)
    for p, src, _, _ in now:
        u.slot(p, CUT, src, 700)
    u.steps(60)
    u.back = u.asleep() if u.gated else True
    for p, *_ in now:
        u.s.pad_msg(0x42, 0, p, 66 + p, 30 + 9 * p)
    u.steps(17)
    for p, _, m, _ in now:
        u.msg(SET, p, P_MODE, m)
    u.steps(8)
    u.msg(SET, 3, P_MODE, 0)                                # (and one on to a third)
    for p, _, _, src in now:
        u.show(p)
        if src:
            u.slot(p, CUT, src, -800)
        u.set_(p, FILT, 1)
        u.steps(12)


def inputs(u):
    """pads that take a live Input in (a Clip's and a Slicer's go through two parts, once each block), theirs on, off and on"""
    jacks(u)
    u.load(u.INPUTS, steps=110)
    u.back = u.asleep() if u.gated else True
    for p in (1, 2, 0, 3):
        u.set_(p, FILT, 1)
        u.steps(6)
        u.note(p)
        u.steps(8)
        u.set_(p, SEND, 700)
        u.steps(8)
    def edit(p, v):                                         # the pad's Input, by its knob: Off fades the block after it out
        u.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, (p >> 2) << 4 | p & 3, 0))
        assert u.s.call(SETPAR, APP, SCRATCH + 0x800, 0x1C7, v)[0]
    for v in (0, 2, 0):
        for p in (0, 1, 2):
            edit(p, v)
            u.steps(3)
    for p in (0, 1, 2):
        edit(p, 1)
    u.steps(4)
    for p in (1, 2, 0, 3):
        u.set_(p, FILT, 0)
        u.set_(p, SEND, 0)
        u.steps(5)
    u.steps(30)
    u.set_(1, FILT, 1)
    u.steps(10)


def off_any(u, seed):
    u.back = others(u)
    anything(u, seed)
    lfos(u)


def off_wait(u, what):
    """what a source that waits leaves to others, or keeps for later"""
    if what == "note":                                      # VEL put on once the newest note is over: still that note's
        u.slot(0, CUT, ENV, 900)
        u.slot(12, RES, ENV, 900)
        u.steps(60)
        for p in (0, 12):
            u.s.pad_msg(0x42, p >> 2, p & 3, 48, 120)
            u.steps(4)
            u.s.pad_msg(0x42, p >> 2, p & 3, 84, 20)        # (four times as fast, or more: at its end first)
            u.steps(70)
            u.show(p)
            u.slot(p, CUT, VEL, -900)
            u.set_(p, FILT, 1)
            u.steps(25)
    elif what == "value":                                   # LFO 2 taken off while off, put on again with the Filter on
        for p in range(6):
            u.slot(p, CUT, LFO2, 900)
            u.s.setting(u.cell(p), 0x1AA, 10)
        u.steps(77)
        for p in range(6):
            u.slot(p, CUT, 0, 0)
            u.steps(2)
        u.steps(50)
        for p in range(6):
            u.show(p)
            u.set_(p, CUT, 400)
            u.set_(p, FILT, 1)
            u.note(p)
            u.steps(6)
            u.slot(p, CUT, LFO2, 900)
            u.steps(6)
    elif what == "others":                                  # LFO 2 on stock's settings and the sends of the same pads: from their first block
        for p in range(12):
            u.slot(p, CUT, LFO2, 900)
        u.steps(77)
        for p in range(12):
            u.note(p)
            u.steps(p % 3)
            told(u, p, (LEVEL, RESO, FX1, FX3)[p % 4], LFO2, 900)
            u.steps(5)
            u.note(p)
            u.steps(4)
        for p in range(12):
            told(u, p, (LEVEL, RESO, FX1, FX3)[p % 4], 0, 0)
            u.steps(2)
    elif what == "gone":                                    # CLEAR, CUT, a paste over one, asleep: the LFO stops there
        for p in range(8):
            u.slot(p, CUT, LFO2 if p & 1 else LFO3, 900)
        u.steps(77)
        for p, m in ((1, CLR), (2, CUT_), (4, CLR), (7, CUT_)):
            u.msg(m, p, steps=70)
        u.msg(COPY, 9)
        u.msg(PASTE, 3, steps=70)
        for p in (1, 2, 4, 7):
            u.msg(COPY, 5, steps=0)
            u.msg(PASTE, p, steps=11)
            u.show(p)
            u.set_(p, FILT, 1)
            u.note(p)
            u.steps(8)
    else:                                                   # a MOD SEQ slot on one pad, another's Filter on, in the same frame
        u.slot(4, CUT, SEQ1 | 1, 900)
        u.slot(5, RES, SEQ1 | 2, 900)
        u.steps(90)
        for p in (4, 5):
            u.note(p)
            u.steps(8)
            u.slot(p - 4, CUT, SEQ1 | 3, 500)
            u.set_(p, FILT, 1)
            u.steps(10)
    u.steps(20)
    lfos(u)


def off_moves(u, seed):
    """random hands on slots that switch nothing on - put on, taken off, another source, another setting, another Amount, LFO 2 / 3's own
    settings, the tempo - with notes, everything off; then Filter or Send of some pads on under them, and off again: each on its pad's
    own page, as on the unit (the pad on screen is read in every frame, the others in turn). From seed 11 on also slots on stock's
    settings of the same pads, with the same LFOs, and CLEAR, CUT"""
    r = random.Random(seed)
    if seed > 10:
        note = u.note

        def more(p, on=1, n=60):
            w = r.random()
            if w < .3:
                told(u, r.randrange(16), r.choice((2, 0x11, 0x5C, FX1, FX3)), r.choice((LFO2, LFO3, LFO1, ENV, SEQ1 | 1, SEQ1 | 2, 0)),
                     r.randrange(-900, 901), r.randrange(3))
            elif w < .36:
                u.msg(r.choice((CLR, CUT_)), r.randrange(16), steps=0)
            note(p, on, n)
        u.note = more
    u.back = others(u)
    held = [(k, s_) for k in (CUT, RES, MODE, FB, TIME, HOW, SYNC) for s_ in range(3)]
    for turn in range(5):
        for _ in range(22):
            p, w = r.randrange(16), r.random()
            if w < .4:
                k, sl = r.choice(held)
                src = r.choice((LFO2, LFO2, LFO3, VEL, KEY, ENV, LFO1, WHEEL, EXP1, SEQ1 | 1, SEQ1 | 2, SEQ1 | GLIDE | 3))
                u.slot(p, k, src, r.randrange(-1000, 1001), sl)
            elif w < .55:                                   # the last one off, or all
                at = u.cell(p) + 0x14
                u.w16(at, max(u.r16(at) - 1, 0) if r.random() < .7 else 0)
            elif w < .62:
                q = r.randrange(16)
                u.msg(COPY, p, steps=0)
                u.msg(PASTE, q, steps=0)
            elif w < .7:
                u.s.setting(u.cell(p), 0x1A9 + r.randrange(8), r.randrange(12))
            elif w < .74:
                tempo(u, r.randrange(700, 1900) / 10)
            else:
                u.note(p, r.random() < .8, r.randrange(40, 80))
            u.steps(r.choice((0, 1, 1, 2, 3)))
        u.steps(r.choice((2, 50, 70)))
        pads_ = r.sample(range(16), 6)
        for p in pads_:
            if r.random() < .7:
                u.note(p, 1, r.randrange(44, 70))
                u.steps(r.choice((1, 4, 9)))
            u.show(p)
            u.set_(p, *r.choice(((FILT, 1), (FILT, 1), (SEND, 700), (SEND, 1000))))
            u.steps(r.choice((1, 3, 7)))
        u.steps(20)
        for p in pads_:
            u.show(p)
            u.set_(p, FILT, 0)
            u.set_(p, SEND, 0)
            u.steps(1)
        u.steps(r.choice((3, 40, 90)))
    lfos(u)


FNS = ("pf_frame", "look", "read_pad", "gate", "sleep", "shed", "pf_stirs", "pf_moved", "wt_poll_b2")


def between(u, seed):
    """the audio task comes in once a frame, between two instructions of the screen's functions"""
    r = random.Random(seed)
    places, crit, one = [], [0], []
    for a, n in nm_ranges(FNS):
        skip = 0
        for i in u.md.disasm(bytes(u.uc.mem_read(a, n)), a):
            if not skip:
                places.append(i.address)
            skip = len(i.mnemonic) - 1 if i.mnemonic[:2] == "it" and set(i.mnemonic[1:]) <= {"t", "e"} else max(skip - 1, 0)
    s = u.s

    def hit(uc, a, sz, _):
        if one and a == one[0]:                             # (gone on from here)
            one.clear()
            s.skip_yield = False
        elif a == u.extra and s.running == "gui" and not crit[0]:
            u.extra = None
            one.append(a)
            s.yielded = True
            uc.emu_stop()
    for a, n in nm_ranges(FNS):
        u.uc.hook_add(UC_HOOK_CODE, hit, begin=a, end=a + n - 1)
    for a, d in ((CRIT_IN, 1), (CRIT_OUT, -1)):
        u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: crit.__setitem__(0, max(crit[0] + d, 0)), d, begin=a, end=a)
    u.uc.ctl_flush_tb()
    for p in range(6):
        for on in (1, 0):
            u.set_(p, FILT if p & 1 else SEND, 600 * on if not p & 1 else on)
            u.note(p, on)
            for _ in range(3):
                u.extra = r.choice(places)
                u.steps(1)
        u.steps(10)
        for _ in range(45):
            u.extra = r.choice(places)
            u.steps(1)
    u.set_(3, FILT, 1)
    u.note(3)
    u.steps(10)


CASES = {
    "Filter On, the note in the same breath": lambda u: knob(u, 0), "Filter On, the note a frame later": lambda u: knob(u, 1),
    "Filter On a frame after the note": lambda u: knob(u, -1), "Send up, the note in the same breath": lambda u: knob(u, 0, SEND, 800),
    "Send up a frame after the note": lambda u: knob(u, -1, SEND, 800), "every knob, under held notes": under,
    "a pad that holds none of them": fresh_entry, "off, up again, asleep, on again": off_on, "the delay's Mode": by_mode, "PASTE": paste, "CLEAR": lambda u: gone(u, CLR),
    "CUT": lambda u: gone(u, CUT_), "a .clip": clip, "a .clipgrp": page, "another project": project, "New": new, "a pad's Mode, another WAV": mode, "slots": slots,
    "a CC, a Learn": cc, "LIVE REC": rec, "live Inputs": inputs, "slots that switch nothing on, pads off": off_slots, "such slots, on under a note": off_sources, "such slots, on by every door": off_doors, "such slots: part": off_part,
    **{f"such slots: {n}": (lambda n: lambda u: off_wait(u, n))(n) for n in ("note", "value", "others", "gone", "step")},
    **{f"such slots, random edits {n}": (lambda n: lambda u: off_any(u, n))(n) for n in (4, 5, 6)},
    **{f"such slots put on, taken off, moved {n}": (lambda n: lambda u: off_moves(u, n))(n) for n in range(7, 17)}, **{f"random edits {n}": (lambda n: lambda u: anything(u, n))(n) for n in (1, 2, 3)},
    **{f"between two instructions {n}": (lambda n: lambda u: between(u, n))(n) for n in (1, 2)}}


def lives(way, names, wide):
    """one boot, one process a case -> {case: (blocks' sums, was it asleep, did it use them, what the case says)}"""
    u = Way(way)
    u.NONE = u.project(pads(held=range(12)))
    u.P_USED = u.project(pads({p: {"pfilter": 1 + p % 2, "pdsend": 600} for p in range(5)}))
    c = lambda n: f'midicc" mchan="0" ccnum="{n}'
    x = pads()
    x[0] = (*x[0][:2], [("pfilter", c(20), 0, 1000)], x[0][3])
    x[1] = (*x[1][:2], [("pdsend", c(21), 0, 1000)], x[1][3])
    u.CCS = u.project(x)
    x[0] = (*x[0][:2], [("pdsend", "lv", 0, 1000)], x[0][3])
    x[1] = (*x[1][:2], [("pfilter", "lv", 0, 1000)], x[1][3])
    u.INPUTS = u.project(pads({p: {"insinput": 1 + p % 2, **({"insfx": 3} if p == 2 else {})} for p in range(4)}))
    u.TAKES = u.project(x).replace('globtempo="120"', 'globtempo="250"')
    u.load(u.NONE)
    u.screen(2)
    u.clip = u.clip_save(0).replace(b'pfcutoff="300"', b'pfcutoff="350" pfilter="2" pdsend="650"')
    assert u.clip.count(b"pdsend") == 1, u.clip[:900]
    u.s.call(u.sym["sl_save"] | 1, CLIPS, 0, u.text(0x900, "0:\\Clips"), u.text(0xA00, "g"), 1)
    assert u.ended() == 0, u.s.b.crashes
    u.grp = next(v for k, v in u.s.card.written.items() if k.endswith(b".clipgrp"))
    u.steps(120)
    out, left = {}, list(names)
    while left:
        now, left, run = left[:wide], left[wide:], []
        for name in now:
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                try:
                    u.heard.clear()
                    was, u.back, used = u.asleep() if u.gated else True, True, [0]
                    if u.gated:
                        look, u.s.audio_block = u.s.audio_block, lambda c=400_000_000: (used.__setitem__(0, used[0] | (u.r16(u.pf() + u.USED) if u.pf() > 2 else 0)), look(c))[1]
                    CASES[name](u)
                    got = (list(u.heard), was, used[0], u.back, u.s.b.crashes, u.s.b.wild[:3])
                except BaseException as ex:  # noqa: BLE001
                    import traceback
                    got = ([], False, 0, traceback.format_exc()[-250:], u.s.b.crashes, [])
                with os.fdopen(w, "wb") as o:
                    o.write(pickle.dumps(got))
                os._exit(0)
            os.close(w)
            run.append((name, pid, r))
        for name, pid, r in run:
            with os.fdopen(r, "rb") as f:
                out[name] = pickle.loads(f.read())
            os.waitpid(pid, 0)
    return out


def both(names):
    """the two ways at the same time, two cases each"""
    run = []
    for way in ("as it is", "open"):
        r, w = os.pipe()
        pid = os.fork()
        if not pid:
            os.close(r)
            with os.fdopen(w, "wb") as o:
                o.write(pickle.dumps(lives(way, names, 2)))
            os._exit(0)
        os.close(w)
        run.append((pid, r))
    out = []
    for pid, r in run:
        with os.fdopen(r, "rb") as f:
            out.append(pickle.loads(f.read()))
        os.waitpid(pid, 0)
    return out


short = lambda v: hashlib.sha256(b"".join(v)).hexdigest()[:12]
if __name__ == "__main__":
    names = [n for n in CASES if not n.startswith("between")]
    if sys.argv[1:2] == ["sums"]:
        for n, g in lives("as it is", sys.argv[2:] or names, 4).items():
            print(f'    "{n}": "{short(g[0])}",', "" if g[3] is True and not g[4] and not g[5] else g[3:])
        sys.exit()
    names = sys.argv[1:] or list(CASES)
    a, b = both(names)
    for n in names:
        x, y = a[n], b[n]
        d = next((i for i, (v, w) in enumerate(zip(x[0], y[0])) if v != w), None)
        ok = x[0] == y[0] != [] and x[3] is True and y[3] is not None and not any(x[4:] + y[4:])
        check(f"{n}: every block's sound as with the gate held open", ok, (d, len(x[0]), len(y[0]), x[3:], y[3:]))
        same = x[2] == y[2] or ("slots" in n and not x[2] & ~y[2])       # (the other way has the pads with a slot of any kind in use)
        use = x[2] == 0 if n == "such slots: others" else x[2] != 0                 # (that one's Filters and Sends stay off: no pad comes in use)
        check("...asleep before it, and they were in use" + " (none: all stay off)" * (n == "such slots: others"),
              x[1] and not y[1] and same and use, (x[1], y[1], hex(x[2]), hex(y[2])))
        if not n.startswith("between"):
            check("...and as before there was a gate", short(x[0]) == SUMS.get(n), short(x[0]))
    done()
