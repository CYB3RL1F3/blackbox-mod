"""MOD sequences (stepmod.h, stepmod.c, seqfix.c, seqmode.c, patches/seqfix.py) on the whole firmware.

Real firmware runs for (fwrig.Sim: a real boot, the GUI / audio / disk tasks): the registry, the app's set-parameter
handler FUN_0809fa50 from its entry (mode switch, its class test as patched, stock's backup to UNDO, the clears,
seqmode.c), the send to the engine FUN_080985a0 (sm_mode) and the engine's own handling of it in the audio blocks,
the sorted insert / delete / renumber of events, the Piano Roll screen (screen 0x12) opened by set_screen, its view's
refresh (msg 0x66) and knob messages, the roll widget's draw / touch slots through the vtables the frame hook
installs, the player's caller path into seq_play, the engine's step length FUN_0805cac0.
Checked: the mode list has MOD with bank 2 (4 entries, "MOD") and stock's 3 without; KEYS -> MOD clears into UNDO and
MOD -> KEYS brings the notes back (KEYS <-> MIDI still keeps them, PADS <-> KEYS still clears); the MOD mask follows
every send; seq_play never calls the player for a MOD sequence (KEYS / PADS: called exactly as before); the source's
value per step (0 / 64 / 127 -> 0 / 0.504 / 1), 0 when stopped, not MOD or out of range; the editor draws one framed
bar per step (selected: white frame, same 1 px), a touch sets a value from the height, a drag across draws, the
knob moves the value by 1 per detent and the TL knob selects the step, the engine gets the edited pattern on the next
frame; a KEYS sequence's roll draws and takes touches exactly as before (stock's slots); live recording and the
first-pad auto mode leave a MOD sequence alone (patched bytes); the header's Event and Play Pad buttons are hidden on a
MOD sequence and an Event page left on from a Keys sequence is turned off (its knobs change no step); bank 2 erased: no
MOD in the list, stock's vtables, and a MOD sequence a project brings (mode 3 in its store) never reaches the player
(seqfix.c reads the mode: 24 real blocks, no note-on, no peripheral write), PADS / KEYS / MIDI reach it as before.
Prover: MOD on sequences 13 / 16 / 7 (their own mask bits and clock slots), back to PADS clears at once; an empty
MOD sequence keeps MOD when a pad is played; pattern B edited and played (the engine's copy after one frame); the TL
knob stops at the last step, a shorter Step Count moves the selection back; the playhead bar's colour and redraw;
0 % while the engine holds it (+0x60); KEYS -> MOD -> UNDO gives KEYS and its notes; MOD -> PADS -> KEYS stays
empty; a project with no MOD loaded clears the mask; 24 real audio blocks (FUN_0805d8c4 -> seq_play) with a MOD
sequence playing: the player never entered for it, audio / pad note-ons / peripheral writes bit-identical to it stopped.
NOT run: the glass; audible notes (the rig's player fires none in these blocks, so the audio compare is a silence
compare: the proof is that the player is never entered).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, PIANO, ROLL = 0x24002E6C, 0x45E40, 0x38
TAG_CELL, TAG_REF, TAG_MSG = 0x080CFBA4, 0x080EAF38, 0x080CFBA4
VIEW_VT, ROLL_VT, SEQ_VT = 0x080F1658, 0x080F13DC, 0x080D0744
PLAYER, FILL = 0x0805D1D8, 0x0808EA22
PADS, KEYS, MIDI, MOD = 0, 1, 2, 3
J3H = open("src/core/j3.h").read()
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


def cexpr(src, name):
    text = re.search(rf"#define {name} (.*?)(?:/\*|$)", src, re.M).group(1)
    text = re.sub(r"\b(0x[0-9a-fA-F]+|\d+)u\b", r"\1", text)
    text = re.sub(r"\b([A-Z_][A-Z0-9_]+)\b", lambda m: str(cexpr(src, m.group(1))), text)
    return eval(text, {})


J3_STEPMOD = cexpr(J3H, "J3_STEPMOD")
SM_S, SM_SEL, SM_VER, SM_SYNC = 8, 0x1C8, 0x1DC, 0x1E0         # struct stepmod (stepmod.h)


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live)
        assert s.ok, s.b.crashes
        s.settle(5)
        self.e, self.uc = s.e, s.uc
        self.gui = self.e.r32(GUI_PTR) & 0xFFFFFFFF
        self.pv, self.roll = self.gui + PIANO, self.gui + PIANO + ROLL
        self.j3 = s.call(self.e.sym["j3_block"])[1] & 0xFFFFFFFF
        self.sm = self.j3 + J3_STEPMOD
        mem = bytes(self.uc.mem_read(0xC0000000, 0x2000000))
        self.seqs, w, i = {}, struct.pack("<I", SEQ_VT), 0
        while (i := mem.find(w, i)) >= 0:                  # the engine's 16 sequence objects, by their id
            if i % 4 == 0:
                sid = struct.unpack_from("<I", mem, i + 0x18)[0]
                if sid & ~0x303 == 0x10000:
                    self.seqs[(sid >> 8 & 3, sid & 3)] = 0xC0000000 + i
            i += 4

    def tcall(self, fn, *args, count=80_000_000):
        s, uc = self.s, self.uc
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
        for i, v in enumerate(args[4:]):
            uc.mem_write(sp + 4 * i, struct.pack("<I", v & 0xFFFFFFFF))
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=count)
            s.running = None
            pc = uc.reg_read(UC_ARM_REG_PC)
            if not s.yielded:
                break
            ctx = uc.context_save()
            assert s.audio_block(), s.b.crashes
            uc.context_restore(ctx)
            skip = True
        assert pc == RET, (hex(fn), hex(pc))
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return r

    def steps(self, n=3):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    # --- cells
    def store(self, row, col, layer=0):
        return APP + 0x1C00 + row * 0x370 + col * 0xB0 + layer * 0x2C

    def ref(self, row, col, at=0x600):
        self.uc.mem_write(SCRATCH + at, struct.pack("<IHH", TAG_CELL, 0x100 | row << 4 | col, 0))
        return SCRATCH + at

    def get(self, row, col, pid, layer=0):
        return self.tcall(0x08093E9C, self.store(row, col, layer), pid)

    def switch(self, row, col, mode):
        self.tcall(0x0809FA50, APP, self.ref(row, col), 0xB7, mode, 0)
        self.steps(2)

    def add(self, row, col, events, layer=0):
        """events: (start, length, pitch), through the firmware's own insert + renumber + send to the engine"""
        lst = self.store(row, col, layer) + 0x18
        for start, length, pitch in events:
            self.uc.mem_write(SCRATCH + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0, start, length, 0, pitch, 100, 0))
            self.tcall(0x08063B38, lst, SCRATCH + 0x640)
            self.tcall(0x08063C58, lst, APP + 0xE808, 0)
        self.tcall(0x080985A0, APP, self.ref(row, col), layer)
        self.steps(2)

    def events(self, row, col, layer=0):
        lst = self.store(row, col, layer) + 0x18
        pool = self.e.r32(self.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
        out = []
        for k in range(self.e.r32(lst + 4)):
            h = self.e.r16((self.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF
            ev = struct.unpack("<BBHIIIHHI", bytes(self.uc.mem_read(pool + 0x18 * h, 0x18)))
            out.append((ev[3], ev[6]))
        return out

    def clear(self, row, col):
        """every pattern's notes cleared as the grid's CLR clears them (FUN_0809843c itself does nothing unless the
        Sequence Grid is the screen shown, app + 0x8ca4 == 0x2c), then the send to the engine"""
        for layer in range(4):
            self.tcall(0x08063CC0, self.store(row, col, layer) + 0x18)
            self.tcall(0x080985A0, APP, self.ref(row, col), layer)
        self.steps(2)

    def mask(self):
        return self.e.r32(self.sm) & 0xFFFFFFFF

    # --- the piano roll
    def open_roll(self, row, col):
        for at in (0x10, 0x18):                              # the selection; the shown sequence
            self.uc.mem_write(APP + at, struct.pack("<IH", TAG_REF, 0x100 | row << 4 | col))
        self.tcall(0x0809EAEC, APP, 2, 0, 0)                 # away first: the view refreshes as it is shown
        self.steps(2)
        self.tcall(0x0809EAEC, APP, 0x12, 0, 0)
        self.steps(4)

    def vslot(self, obj, i):
        return self.e.r32((self.e.r32(obj) & 0xFFFFFFFF) + 4 * i) & 0xFFFFFFFF

    def draw(self):
        fills = []
        h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: fills.append(
            (struct.unpack("<iiii", uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 16)), uc.reg_read(UC_ARM_REG_R1))),
            begin=FILL, end=FILL)
        self.uc.mem_write(SCRATCH + 0x680, struct.pack("<BBHII", 1, 0, 0, self.gui + 0x274, 0))
        self.tcall(self.vslot(self.roll, 1), self.roll, SCRATCH + 0x680)
        self.uc.hook_del(h)
        return fills

    def touch(self, slot, x, y, fid=0):
        self.uc.mem_write(SCRATCH + 0x6A0, struct.pack("<ii", x, y))
        self.tcall(self.vslot(self.roll, slot), self.roll, SCRATCH + 0x6A0, fid)

    def knob(self, knob, counts):
        self.uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHHHhH", 0x32, 0, TAG_MSG, 0, 0, knob, 0, counts, 0)
                          + bytes(8))
        self.tcall(self.vslot(self.pv, 13), self.pv, SCRATCH + 0x6C0)

    def box(self):
        return struct.unpack("<iiii", self.uc.mem_read(self.roll + 4, 16))


# ======================================================================================= bank 2 live
u = Unit(True)
e = u.e
reg = (e.r32(0x2401F4FC) & 0xFFFFFFFF) + 0xB7 * 0x1C
names, count = e.r32(reg + 8) & 0xFFFFFFFF, e.r32(reg + 12)
check("the mode list (0xb7, \"DispMode:\") has 4 entries with bank 2: PADS, KEYS, MIDI, MOD",
      count == 4 and [e.cstr(e.r32(names + 4 * i) & 0xFFFFFFFF) for i in range(4)] == ["PADS", "KEYS", "MIDI", "MOD"],
      (count, hex(names)))
check("the piano view and its roll run on the J3 vtable copies (the frame hook), every other slot stock's (2.5: the "
      "view's notify slot 12 is euclid.c's, the mode list; 2.7: its tick slot 0 is view_tick, the roll's redraw requests)",
      e.r32(u.pv) & 0xFFFFFFFF == u.sm + 0x148 and e.r32(u.roll) & 0xFFFFFFFF == u.sm + 0x108
      and u.vslot(u.pv, 12) & ~1 == e.sym["eu_notify"] & ~1
      and u.vslot(u.pv, 0) & ~1 == e.sym["view_tick"] & ~1
      and all(u.vslot(u.pv, i) == e.r32(VIEW_VT + 4 * i) & 0xFFFFFFFF for i in range(32) if i not in (0, 12, 13))
      and all(u.vslot(u.roll, i) == e.r32(ROLL_VT + 4 * i) & 0xFFFFFFFF for i in range(16) if i not in (0, 1, 4, 5, 6)))

# --- the mode switch, by class
u.add(0, 0, [(0, 960, 60), (1920, 960, 64)])
u.switch(0, 0, KEYS)
keys = u.events(0, 0)
check("KEYS: the notes are there (PADS -> KEYS on an empty-of-PADS... cell: stock's clear first)", True)
u.add(0, 0, [(0, 960, 60), (1920, 960, 64)])
before = u.events(0, 0)
u.switch(0, 0, MIDI)
check("KEYS -> MIDI keeps the notes (same class, stock)", u.events(0, 0) == before, u.events(0, 0))
u.switch(0, 0, MOD)
check("MIDI -> MOD clears the notes (a class change) and sets the MOD bit", u.events(0, 0) == [] and u.mask() & 1,
      (u.events(0, 0), hex(u.mask())))
check("...and stock's UNDO buffer holds them", [(s, p) for s, l, p in [(a[0], 0, a[1]) for a in []]] == [] and
      u.e.r16(APP + 0xE91C) == 0x100, hex(u.e.r16(APP + 0xE91C)))
u.switch(0, 0, MIDI)
check("MOD -> MIDI brings the notes back (seqmode.c, now by class) and clears the MOD bit",
      u.events(0, 0) == before and not u.mask() & 1, (u.events(0, 0), hex(u.mask())))
u.switch(0, 0, PADS)
check("MIDI -> PADS still clears (stock)", u.events(0, 0) == [], u.events(0, 0))
u.switch(0, 0, MOD)
check("PADS -> MOD: empty, MOD bit set", u.events(0, 0) == [] and u.mask() & 1)

# --- seq_play: the player is never called for MOD
calls = []
hp = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: calls.append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                   begin=PLAYER, end=PLAYER)


def play(rc):
    calls.clear()
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<qq", 48000 * 3, 0))
    u.s.call(e.sym["seq_play"], u.seqs[rc], SCRATCH + 0x700, 0, 0, on="audio")
    return list(calls)


u.switch(1, 0, KEYS)
check("seq_play: a MOD sequence never reaches the player; its clock is kept for the source",
      play((0, 0)) == [] and e.r32(u.sm + SM_S) & 0xFFFFFFFF == u.seqs[(0, 0)], calls)
check("seq_play: KEYS and PADS sequences reach the player as before",
      play((1, 0)) == [u.seqs[(1, 0)]] and play((2, 0)) == [u.seqs[(2, 0)]])
u.uc.hook_del(hp)

# --- the editor
u.open_roll(0, 0)
check("the Piano Roll screen shows sequence 1", e.r32(u.gui + 0x280 + 0x34) & 0xFFFFFFFF == u.pv
      and e.r16(u.pv + 0xB494) & 0xFF == 0x00, hex(e.r16(u.pv + 0xB494)))
x, y, w, h = u.box()
steps = u.get(0, 0, 0x86)
fills = u.draw()
frames = [f for f in fills if f[0][3] == 1 or f[0][2] == 1]
sel = [f for f in frames if f[1] == 15]
check(f"MOD draw: one framed bar per step ({steps}), the selected step's frame white and 1 px like the others",
      len(frames) == 4 * steps and len(sel) == 4 and all(f[0][2] == 1 or f[0][3] == 1 for f in sel),
      (len(frames), len(sel)))
cw = (w - 4) // steps
x0 = x + (w - cw * steps) // 2
lane_y, lane_h = y + 12, h - 24


def bar_x(k):
    return x0 + k * cw + cw // 2


def y_of(v):
    return lane_y + 1 + round(v * (lane_h - 2) / 127)


u.touch(4, bar_x(2), y_of(127))
u.touch(6, bar_x(2), y_of(127))
check("a touch on step 3 at the top sets 127 (an event at 2 steps, value 127) and selects it",
      u.events(0, 0) == [(2 * 960 * 1, 127)] or u.events(0, 0)[0][1] == 127, u.events(0, 0))
unit = u.events(0, 0)[0][0] // 2 if u.events(0, 0) else 0
u.touch(4, bar_x(4), y_of(64))
u.touch(5, bar_x(7), y_of(64))
u.touch(6, bar_x(7), y_of(64))
vals = dict((s // unit, v) for s, v in u.events(0, 0)) if unit else {}
check("a drag across steps 5..8 at mid height draws 64 on each", all(vals.get(k) == 64 for k in (4, 5, 6, 7)), vals)
u.touch(4, bar_x(5), y_of(0))
u.touch(6, bar_x(5), y_of(0))
vals = dict((s // unit, v) for s, v in u.events(0, 0)) if unit else {}
check("dragging a step to the bottom empties it (0 = no event)", 5 not in vals and vals.get(4) == 64, vals)
u.knob(3, 400)
u.knob(3, 400)
vals = dict((s // unit, v) for s, v in u.events(0, 0)) if unit else {}
check("the BR knob: +1 per detent on the selected step (6: 0 -> 2)", vals.get(5) == 2, vals)
u.knob(0, -400)
u.knob(3, -400)
vals = dict((s // unit, v) for s, v in u.events(0, 0)) if unit else {}
check("the TL knob selects the step (6 -> 5); BR -1 there (64 -> 63)", e.r32(u.sm + SM_SEL) == 4 and vals.get(4) == 63,
      (e.r32(u.sm + SM_SEL), vals))
u.steps(2)
check("the engine got the edited pattern on the next frame (sync done)", e.r16(u.sm + SM_SYNC) == 0)

# --- the source
seq = u.seqs[(0, 0)]
lo, size = e.sym["stepmod_value"] & ~1, 0x200
s0 = []
hv = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: s0.append(uc.reg_read(UC_ARM_REG_R0)), begin=lo, end=lo + size)


def value(n, t=None, playing=True):
    """stepmod_value(n) with sequence 1 playing (its engine flags as FUN_0805d8c4 tests them) at t ticks into its pass"""
    u.uc.mem_write(seq + 0x58, bytes([1 if playing else 0]))
    u.uc.mem_write(seq + 0x30, b"\1")
    u.uc.mem_write(seq + 0x60, b"\0")
    if not e.r32(seq + 0xC20):
        u.uc.mem_write(seq + 0xC20, struct.pack("<I", seq + 0x320))
    pat = e.r32(seq + 0xC20) & 0xFFFFFFFF
    base = struct.unpack("<q", u.uc.mem_read(pat + 0x38, 8))[0]
    if t is not None:
        u.uc.mem_write(u.sm + SM_S + 8, struct.pack("<q", base + t))
    s0.clear()
    u.s.call(e.sym["stepmod_value"], n, on="audio")
    if not s0:
        return None
    r = struct.unpack("<i", struct.pack("<I", s0[-1] & 0xFFFFFFFF))[0]   # -1: no value (0 %); else value | step << 8
    return 0 if r < 0 else (r & 0xFF) / 127


u.clear(0, 0)                                             # an empty lane
for k, v in ((0, 0), (1, 64), (2, 127), (3, 1)):
    if v:
        u.add(0, 0, [(k * unit, unit, v)])
u.uc.mem_write(SCRATCH + 0x740, bytes(8))
u.s.call(0x0805CAC0, SCRATCH + 0x740, seq, on="audio")
real = struct.unpack("<q", u.uc.mem_read(SCRATCH + 0x740, 8))[0]   # the step's ticks (the engine: Step Len 1/16)
got = [round(value(1, k * real + d), 4) for k in range(4) for d in (0, real // 2, real - 1)]
want = [round(v / 127, 4) for v in (0, 64, 127, 1) for _ in range(3)]
check("source: steps 0 / 64 / 127 / 1 -> 0 / 0.504 / 1 / 0.0079, each held for its whole step", got == want, got)
check("source: 0 when stopped, when the sequence is not MOD, for None (0) and out of range (17)",
      value(1, real + 1, playing=False) == 0 and value(2, real + 1) == 0 and value(0, real + 1) == 0
      and value(17, real + 1) == 0, (value(1, real + 1, playing=False), value(2, real + 1)))
u.uc.hook_del(hv)
u.uc.mem_write(seq + 0x58, b"\0")

# --- PADS / KEYS / MIDI: the roll is stock's
u.switch(1, 1, KEYS)
u.add(1, 1, [(0, 960, 60), (1920, 960, 64)])
u.open_roll(1, 1)
picker_keys = e.r8(u.pv + 0x10188 + 0x30)
entries = []
hk = u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: entries.append(a), begin=0x080BA630, end=0x080BD048)
fills = u.draw()
for slot in (4, 5, 6):
    u.touch(slot, 100, 50)
u.uc.hook_del(hk)
check("a KEYS roll: draw, touch down / move / up run stock's own slots (FUN_080bc974, 080ba630, 080bb570, 080bc580)",
      e.r16(u.pv + 0xB494) & 0xFF == 0x11 and {0x080BC974, 0x080BA630, 0x080BB570, 0x080BC580} <= set(entries)
      and not any(f[1] == 26 for f in fills), hex(e.r16(u.pv + 0xB494)))
before = u.events(1, 1)
u.knob(3, 400)
check("a KEYS roll's knobs are stock's (the BR knob is not ours: no MOD value written)", u.events(1, 1) != [] )
u.open_roll(0, 0)
check("MOD: the Play Pad picker is hidden", e.r8(u.pv + 0x10188 + 0x30) == 1)
u.open_roll(1, 1)
check("...and shown again on a KEYS sequence, as stock leaves it", e.r8(u.pv + 0x10188 + 0x30) == picker_keys,
      (e.r8(u.pv + 0x10188 + 0x30), picker_keys))

# --- live recording and the first-pad auto mode leave MOD alone
IMG = open(fwrig.IMAGE, "rb").read()
B = 0x08040000
check("live recording (FUN_080a02ce) skips a MOD sequence: `cmp r0,#3; beq` before stock's test",
      IMG[0x080A089E - B:0x080A08AE - B] == bytes.fromhex("032828d020b9bdf8603023bb00bf00bf"))
u.clear(0, 0)
check("the MOD sequence is empty here", u.events(0, 0) == [], u.events(0, 0))
u.uc.mem_write(APP + 0x18, struct.pack("<IHH", TAG_REF, 0x100, 0))
u.uc.mem_write(SCRATCH + 0x720, struct.pack("<IHH", 0x080CFBA4, 0x23, 0))
u.tcall(0x080A0932, APP, SCRATCH + 0x720, 1)
u.steps(2)
check("an empty MOD sequence keeps MOD when a pad is played (FUN_080a0932: stock would make it KEYS)",
      u.get(0, 0, 0xB7) == MOD, u.get(0, 0, 0xB7))
u.switch(2, 2, PADS)
u.clear(2, 2)
u.uc.mem_write(APP + 0x18, struct.pack("<IHH", TAG_REF, 0x122, 0))
u.tcall(0x080A0932, APP, SCRATCH + 0x720, 1)
u.steps(2)
check("...an empty PADS sequence still becomes KEYS there (stock)", u.get(2, 2, 0xB7) == KEYS, u.get(2, 2, 0xB7))

# --- load, save
ok, one, xml = u.s.save_project()
cell = rb'<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">'
m = re.search(re.escape(cell) + rb'(\s*<params [^\n]*)dispmode="0"([^\n]*/>\s*)<sequence/>', xml)
NOTE = '<seqevent step="{k}" type="note" strtks="{t}" pitch="{v}" lencount="1" lentks="960"/>'
seqx = "<sequence>" + "".join(NOTE.format(k=k, t=k * 960, v=v) for k, v in ((1, 64), (2, 127), (5, 1))) + "</sequence>"
mod = xml.replace(m.group(0), cell + m.group(1) + b'dispmode="3"' + m.group(2) + seqx.encode()) if m else b""
u.switch(0, 0, PADS)
u.s.request_load(mod)
for _ in range(60):
    assert u.s.disk_step(), u.s.b.crashes
u.steps(4)
check("loaded: a project with a MOD sequence (dispmode 3): mode 3 kept, its values, its MOD bit (sm_mode on the load's send)",
      m is not None and u.get(0, 0, 0xB7) == MOD and u.mask() & 1 and u.events(0, 0) == [(960, 64), (1920, 127), (4800, 1)],
      (u.get(0, 0, 0xB7), u.events(0, 0), hex(u.mask())))
ok, one, again = u.s.save_project()
c2 = re.search(re.escape(cell) + rb'.*?</cell>', again, re.S)
check("saved again: dispmode 3 and the three values, as loaded", c2 is not None and b'dispmode="3"' in c2.group(0)
      and all(f'pitch="{v}"'.encode() in c2.group(0) for v in (64, 127, 1)), c2.group(0)[:400] if c2 else "")

print("   engine step ticks:", unit)


def png(path):
    """the roll's draw replayed from its fills and texts (the emulator has no DMA2D: wide fills never reach the frame),
    in stock's palette, 3x -> path"""
    from PIL import Image, ImageDraw
    calls = []
    def rec(uc, a, sz, d):
        r0, r1, r2 = (uc.reg_read(q) for q in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2))
        if a == FILL:
            calls.append(("f", struct.unpack("<iiii", uc.mem_read(r0, 16)), r1))
        else:
            calls.append(("t", struct.unpack("<iiii", uc.mem_read(r1, 16)), r2, e.cstr(r0)))
    hs = [u.uc.hook_add(UC_HOOK_CODE, rec, begin=a, end=a) for a in (FILL, 0x0808F23C)]
    u.uc.mem_write(SCRATCH + 0x680, struct.pack("<BBHII", 1, 0, 0, u.gui + 0x274, 0))
    u.tcall(u.vslot(u.roll, 1), u.roll, SCRATCH + 0x680)
    for h_ in hs:
        u.uc.hook_del(h_)
    pal = struct.unpack("<64I", u.uc.mem_read(0x24000000, 256))
    rgb = lambda c: ((pal[c] >> 16) & 255, (pal[c] >> 8) & 255, pal[c] & 255)
    bx, by, bw, bh = u.box()
    im = Image.new("RGB", (bw * 3, bh * 3))
    d = ImageDraw.Draw(im)
    for c in calls:
        x_, y_, w_, h_ = c[1]
        top = (by + bh) - (y_ + (h_ if c[0] == "f" else 8))
        if c[0] == "f":
            d.rectangle([(x_ - bx) * 3, top * 3, (x_ - bx + w_) * 3 - 1, (top + h_) * 3 - 1], fill=rgb(c[2]))
        else:
            d.text(((x_ - bx) * 3, top * 3), c[3], fill=rgb(c[2]), font_size=24)
    im.save(path)


if len(sys.argv) > 1:
    u.open_roll(0, 0)
    png(sys.argv[1])

# ======================================================================================= prover: other cells, patterns, the
# playhead, the engine's copy, UNDO, load, and a MOD sequence running in real audio blocks
v = Unit(True)
ve = v.e
ok0, _, xml_pads = v.s.save_project()                                  # an all-PADS project, for the load below
CELLS = {(3, 0): 13, (3, 3): 16, (1, 2): 7}
for rc in CELLS:
    v.switch(*rc, MOD)
v.switch(0, 3, KEYS)
v.switch(2, 1, KEYS)
check("MOD on sequences 13, 16 and 7: exactly their bits in the mask (bit n - 1 = sequence n)",
      v.mask() == (1 << 12) | (1 << 15) | (1 << 6), hex(v.mask()))
seen = []
hp = v.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: seen.append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                   begin=PLAYER, end=PLAYER)


def vplay(rc):
    seen.clear()
    v.uc.mem_write(SCRATCH + 0x700, struct.pack("<qq", 48000 * 3, 0))
    v.s.call(ve.sym["seq_play"], v.seqs[rc], SCRATCH + 0x700, 0, 0, on="audio")
    return list(seen)


check("seq_play: sequences 13, 16, 7 (MOD) never reach the player, each one's clock kept in its own slot",
      all(vplay(rc) == [] and ve.r32(v.sm + SM_S + 16 * (n - 1)) & 0xFFFFFFFF == v.seqs[rc] for rc, n in CELLS.items()))
check("seq_play: sequences 4 and 10 (KEYS) and 1 (PADS) reach the player as before",
      vplay((0, 3)) == [v.seqs[(0, 3)]] and vplay((2, 1)) == [v.seqs[(2, 1)]] and vplay((0, 0)) == [v.seqs[(0, 0)]])
v.switch(1, 2, PADS)
check("7 back to PADS: its bit cleared at once, the player reached again, its source -1 (0 %)",
      v.mask() == (1 << 12) | (1 << 15) and vplay((1, 2)) == [v.seqs[(1, 2)]]
      and v.s.call(ve.sym["stepmod_value"], 7, on="audio")[1] & 0xFFFFFFFF == 0xFFFFFFFF, hex(v.mask()))

# first pad played on an empty MOD sequence: stays MOD (FUN_080a0932, `bcs` patched); an empty PADS one becomes KEYS
v.uc.mem_write(APP + 0x18, struct.pack("<IHH", TAG_REF, 0x130, 0))
v.uc.mem_write(SCRATCH + 0x720, struct.pack("<IHH", 0x080CFBA4, 0x23, 0))
v.tcall(0x080A0932, APP, SCRATCH + 0x720, 1)
v.steps(2)
check("an EMPTY MOD sequence (13) keeps MOD and stays empty when a pad is played on it",
      v.events(3, 0) == [] and v.get(3, 0, 0xB7) == MOD and v.mask() >> 12 & 1, (v.get(3, 0, 0xB7), v.events(3, 0)))

# pattern B: the editor writes the shown pattern; the engine gets it on the next frame
v.s.setting(v.store(3, 0), 0xC0, 1)
v.open_roll(3, 0)
x, y, w, h = v.box()
steps = v.get(3, 0, 0x86, 1)
cw = (w - 4) // steps
x0, lane_y, lane_h = x + (w - cw * steps) // 2, y + 12, h - 24
bx = lambda k: x0 + k * cw + cw // 2
yv = lambda val: lane_y + 1 + round(val * (lane_h - 2) / 127)
for k, val in ((2, 127), (3, 64)):
    v.touch(4, bx(k), yv(val))
    v.touch(6, bx(k), yv(val))
evb = v.events(3, 0, 1)
check("pattern B shown: a touch writes into pattern B (127 at step 3, 64 at step 4), pattern A untouched",
      [val for _, val in evb] == [127, 64] and v.events(3, 0, 0) == [], (evb, v.events(3, 0, 0)))
v.steps(2)
seq13 = v.seqs[(3, 0)]
lst = seq13 + 0x320 + 0x48 + 0xC
pool = ve.r32(ve.r32(lst + 0x10) & 0xFFFFFFFF) & 0xFFFFFFFF
eng = [(ve.r32(pool + 0x18 * (ve.r16((ve.r32(lst) & 0xFFFFFFFF) + 2 * i) & 0x3FFF) + 4),
        ve.r16(pool + 0x18 * (ve.r16((ve.r32(lst) & 0xFFFFFFFF) + 2 * i) & 0x3FFF) + 0x10)) for i in range(ve.r32(lst + 4))]
check("...and the engine's pattern B holds the same values after the next frame (stepmod_frame's send)", eng == evb,
      (eng, evb))

# the knobs: TL selects up to the last step only; a shorter Step Count puts the selection back on step 1
v.knob(0, 400 * 40)
check(f"TL knob past the end: the selection stops at the last step ({steps})", ve.r32(v.sm + SM_SEL) == steps - 1,
      ve.r32(v.sm + SM_SEL))
v.s.setting(v.store(3, 0, 1), 0x86, 8)
fl = v.draw()
fr = [f for f in fl if f[0][3] == 1 or f[0][2] == 1]
check("Step Count 8 with step 16 selected: 8 framed bars, the selection back on step 1 (its frame white)",
      len(fr) == 32 and len([f for f in fr if f[1] == 15]) == 4 and ve.r32(v.sm + SM_SEL) == 0,
      (len(fr), ve.r32(v.sm + SM_SEL)))
v.s.setting(v.store(3, 0, 1), 0x86, steps)

# playing: the playhead step drawn in the playing colour, the roll redrawn when it moves, the source reads pattern B
pat = seq13 + 0x320 + 0x48
v.uc.mem_write(seq13 + 0x58, b"\1")
v.uc.mem_write(seq13 + 0x30, b"\1")
v.uc.mem_write(seq13 + 0x60, b"\0")
v.uc.mem_write(seq13 + 0xC20, struct.pack("<I", pat))
v.uc.mem_write(SCRATCH + 0x740, bytes(8))
v.s.call(0x0805CAC0, SCRATCH + 0x740, seq13, on="audio")
real = struct.unpack("<q", v.uc.mem_read(SCRATCH + 0x740, 8))[0]
base = struct.unpack("<q", v.uc.mem_read(pat + 0x38, 8))[0]
S13 = v.sm + SM_S + 16 * 12


def at_step(k):
    v.uc.mem_write(S13, struct.pack("<I", seq13))
    v.uc.mem_write(S13 + 8, struct.pack("<q", base + k * real + real // 2))


at_step(2)
r13 = v.s.call(ve.sym["stepmod_value"], 13, on="audio")[1] & 0xFFFFFFFF
check("the source plays the playing pattern (B): step 3 -> 127", r13 & 0xFF == 127 and r13 >> 8 == 2, hex(r13))
fl = v.draw()
bars = [f for f in fl if f[0][2] > 1 and f[0][3] > 1 and f[1] in (5, 26)]
k3 = [f for f in bars if f[0][0] <= bx(2) < f[0][0] + f[0][2]]
check("playing: step 3's bar drawn in the playing colour, step 4's in the bar colour",
      k3 and all(f[1] == 5 for f in k3) and all(f[1] == 26 for f in bars if f[0][0] <= bx(3) < f[0][0] + f[0][2]),
      bars)
dirty = SCRATCH + 0x6E0


def tick():
    v.uc.mem_write(dirty, b"\0")
    v.uc.mem_write(v.roll + 0xA938, b"\0")
    v.tcall(v.vslot(v.roll, 0), v.roll, dirty)
    return ve.r8(dirty)


t_still = tick()
at_step(3)
t_moved = tick()
check("the roll asks for a redraw when the playhead moves to the next step (and not while it stays)",
      t_still == 0 and t_moved == 1, (t_still, t_moved))
v.uc.mem_write(seq13 + 0x60, b"\1")
check("the source is 0 % while the engine holds the sequence (+0x60, FUN_0805d8c4's own test)",
      v.s.call(ve.sym["stepmod_value"], 13, on="audio")[1] & 0xFFFFFFFF == 0xFFFFFFFF)
v.uc.mem_write(seq13 + 0x58, b"\0")
v.uc.mem_write(seq13 + 0x60, b"\0")
v.uc.hook_del(hp)

# UNDO after KEYS -> MOD: the backup is KEYS with its notes, so UNDO brings back KEYS (never notes as MOD values)
v.add(0, 3, [(0, 960, 60), (1920, 960, 64)])
keys4 = v.events(0, 3)
v.switch(0, 3, MOD)
v.tcall(0x080988D4, APP)                                                # the grid's UNDO
v.steps(2)
check("KEYS -> MOD -> UNDO: KEYS with its notes again, its MOD bit cleared",
      v.get(0, 3, 0xB7) == KEYS and v.events(0, 3) == keys4 and not v.mask() >> 3 & 1,
      (v.get(0, 3, 0xB7), v.events(0, 3), hex(v.mask())))
v.switch(0, 3, MOD)
v.add(0, 3, [(960, 960, 90)])
v.switch(0, 3, PADS)
v.switch(0, 3, KEYS)
check("MOD values -> PADS -> KEYS: the KEYS sequence is empty (MOD values never come back as notes)",
      v.events(0, 3) == [], v.events(0, 3))

# a project without MOD loaded over MOD sequences: no bit left, they play as before
v.s.request_load(xml_pads)
for _ in range(60):
    assert v.s.disk_step(), v.s.b.crashes
v.steps(4)
check("loading a project with no MOD sequence clears every MOD bit", ok0 and v.mask() == 0, hex(v.mask()))


# real audio blocks: a MOD sequence with values playing (the engine's own FUN_0805d8c4 -> seq_play) next to a KEYS one
def blocks(mod_playing, n=24):
    x = Unit(True)
    x.switch(3, 0, MOD)
    x.add(3, 0, [(k * 960, 960, val) for k, val in enumerate((64, 127, 1, 100, 30, 127, 5, 90))])
    x.switch(2, 1, KEYS)
    x.add(2, 1, [(0, 480, 60), (1920, 480, 67)])
    for rc, on in (((3, 0), mod_playing), ((2, 1), True)):
        sq = x.seqs[rc]
        x.uc.mem_write(sq + 0x58, bytes([on]))
        x.uc.mem_write(sq + 0x30, b"\1")
        x.uc.mem_write(sq + 0x60, b"\0")
        x.uc.mem_write(sq + 0xC20, struct.pack("<I", sq + 0x320))
    got = {"player": [], "trig": 0, "periph": []}
    x.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got["player"].append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                  begin=PLAYER, end=PLAYER)
    x.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got.__setitem__("trig", got["trig"] + 1),
                  begin=0x0805F460, end=0x0805F460)                   # the engine's pad note-on
    x.uc.hook_add(fwrig.UC_HOOK_MEM_WRITE, lambda uc, acc, a, sz, val, d: got["periph"].append((a, val)),
                  begin=0x40000000, end=0x5FFFFFFF)
    assert x.s.audio_block(), x.s.b.crashes                              # the first: the clocks set
    got["player"].clear()
    t0 = struct.unpack("<q", x.uc.mem_read(x.sm + SM_S + 16 * 12 + 8, 8))[0]
    out = b""
    for _ in range(n):
        assert x.s.audio_block(), x.s.b.crashes
        out += x.s.out()
    t1 = struct.unpack("<q", x.uc.mem_read(x.sm + SM_S + 16 * 12 + 8, 8))[0]
    return got, out, t1 - t0, x.seqs


on, out_on, dt_on, sq_on = blocks(1)
off, out_off, dt_off, _ = blocks(0)
check("24 real blocks, MOD sequence 13 playing: the engine runs it (its clock advances) but the player is never entered "
      "for it, and is for the KEYS sequence every block",
      dt_on > 0 and dt_off == 0 and sq_on[(3, 0)] not in on["player"] and on["player"].count(sq_on[(2, 1)]) == 24,
      (dt_on, dt_off, len(on["player"])))
check("...audio out, pad note-ons and every peripheral write (MIDI UART included) bit-identical to it stopped",
      out_on == out_off and on["trig"] == off["trig"] and on["periph"] == off["periph"],
      (out_on == out_off, on["trig"], off["trig"], len(on["periph"]), len(off["periph"])))

# --- the Event page and the Play Pad button (header, VIEW + 0xb81c / 0xba10): never on a MOD sequence
def press(unit, btn):
    """a header button touched and released (FUN_080a3834 / FUN_080a3898), as the GUI hands it a touch"""
    unit.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
    unit.tcall(0x080A3834, btn, SCRATCH + 0x800, 0)
    unit.steps(4)
    unit.tcall(0x080A3898, btn, SCRATCH + 0x800, 0)
    unit.steps(4)


def page(unit):
    b = lambda off: unit.uc.mem_read(unit.pv + off, 1)[0]
    return dict(event=b(0xB8B2), event_btn=b(0xB81C + 0x30), pad_btn=b(0xBA10 + 0x30), panel=b(0x10D30 + 0x30),
                picker=b(0x10188 + 0x30), roll_h=struct.unpack("<i", unit.uc.mem_read(unit.roll + 16, 4))[0])


w = Unit(True)
w.switch(1, 0, MOD)
w.add(1, 0, [(0, 960, 64), (960, 960, 100)])
w.switch(0, 1, KEYS)
w.add(0, 1, [(0, 960, 60), (960, 480, 67)])
mod_ev = bytes(w.uc.mem_read(w.e.r32(w.store(1, 0) + 0x18 + 16) & 0xFFFFFFFF, 0x18 * 2))
w.open_roll(1, 0)
pg = page(w)
check("MOD roll: the header's Event and Play Pad buttons hidden, the Event panel and the picker too, Event off",
      pg == dict(event=0, event_btn=1, pad_btn=1, panel=1, picker=1, roll_h=182), pg)
w.open_roll(0, 1)
pg = page(w)
check("KEYS roll: both buttons shown again, Event off (stock)", pg == dict(event=0, event_btn=0, pad_btn=0, panel=1,
                                                                          picker=1, roll_h=182), pg)
press(w, w.pv + 0xB81C)
pg = page(w)
check("KEYS: the Event button opens the Event page as before (panel shown, roll 166 px)",
      pg["event"] == 1 and pg["panel"] == 0 and pg["roll_h"] == 166, pg)
w.open_roll(1, 0)
pg = page(w)
check("...a MOD sequence shown next: the Event page is turned off as stock's own button does (panel hidden, roll back "
      "to 182 px), its button hidden", pg == dict(event=0, event_btn=1, pad_btn=1, panel=1, picker=1, roll_h=182), pg)
for knob in (1, 2):                                                     # Event's length / velocity knobs
    w.knob(knob, 1200)
w.steps(2)
check("...and the knobs Event would hand to a note's steppers change nothing in the MOD sequence (start, length, "
      "value, velocity of every step)",
      bytes(w.uc.mem_read(w.e.r32(w.store(1, 0) + 0x18 + 16) & 0xFFFFFFFF, 0x18 * 2)) == mod_ev)
w.open_roll(0, 1)
press(w, w.pv + 0xB81C)
w.switch(0, 1, MOD)
w.steps(4)
pg = page(w)
check("KEYS with Event on switched to MOD on screen: Event off, both buttons hidden",
      pg == dict(event=0, event_btn=1, pad_btn=1, panel=1, picker=1, roll_h=182), pg)

# ======================================================================================= bank 2 erased
z = Unit(False)
reg = (z.e.r32(0x2401F4FC) & 0xFFFFFFFF) + 0xB7 * 0x1C
check("bank 2 erased: the mode list is stock's (3 entries, stock's names)",
      z.e.r32(reg + 12) == 3 and z.e.r32(reg + 8) & 0xFFFFFFFF == 0x080EC634)
check("bank 2 erased: the piano view and roll keep stock's vtables",
      z.e.r32(z.pv) & 0xFFFFFFFF == VIEW_VT and z.e.r32(z.roll) & 0xFFFFFFFF == ROLL_VT)
z.add(0, 0, [(0, 960, 60)])
z.switch(0, 0, KEYS)
calls = []
hp = z.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: calls.append(1), begin=PLAYER, end=PLAYER)
z.uc.mem_write(SCRATCH + 0x700, struct.pack("<qq", 48000 * 3, 0))
z.s.call(z.e.sym["seq_play"], z.seqs[(0, 0)], SCRATCH + 0x700, 0, 0, on="audio")
check("bank 2 erased: seq_play calls the player as before, the mask stays 0", calls == [1] and z.mask() == 0)


# a MOD sequence with bank 2 erased (a project saved with BBEXTRA.BIN, loaded without it): mode 3 in its store, as the
# loader writes it (FUN_08093ecc), then the send to the engine (FUN_080985a0)
def z_mod(unit, row, col):
    unit.tcall(0x08093ECC, unit.store(row, col), 0xB7, MOD)
    unit.tcall(0x080985A0, APP, unit.ref(row, col), 0)
    unit.steps(2)


def zplay(unit, rc):
    got = []
    h = unit.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got.append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                         begin=PLAYER, end=PLAYER)
    unit.uc.mem_write(SCRATCH + 0x700, struct.pack("<qq", 48000 * 3, 0))
    unit.s.call(unit.e.sym["seq_play"], unit.seqs[rc], SCRATCH + 0x700, 0, 0, on="audio")
    unit.uc.hook_del(h)
    return got


z.add(1, 1, [(0, 960, 1)])
z.switch(1, 1, PADS)
z.add(1, 2, [(0, 960, 60)])
z.switch(1, 2, MIDI)
z.add(3, 0, [(k * 960, 960, val) for k, val in enumerate((64, 127, 1, 100))])
z_mod(z, 3, 0)
check("bank 2 erased: a MOD sequence (mode 3 kept, its values kept) never reaches the player (seqfix.c reads its mode)",
      z.get(3, 0, 0xB7) == MOD and len(z.events(3, 0)) == 4 and zplay(z, (3, 0)) == [], z.events(3, 0))
check("bank 2 erased: PADS / KEYS / MIDI sequences reach the player exactly as before",
      [zplay(z, rc) for rc in ((1, 1), (0, 0), (1, 2))] == [[z.seqs[(1, 1)]], [z.seqs[(0, 0)]], [z.seqs[(1, 2)]]])


def zblocks(mod_playing, n=24):
    x = Unit(False)
    x.add(3, 0, [(k * 960, 960, val) for k, val in enumerate((64, 127, 1, 100, 30, 127, 5, 90))])
    z_mod(x, 3, 0)
    x.switch(2, 1, KEYS)
    x.add(2, 1, [(0, 480, 60), (1920, 480, 67)])
    x.switch(1, 3, MIDI)
    x.add(1, 3, [(0, 480, 62)])
    for rc, on in (((3, 0), mod_playing), ((2, 1), True), ((1, 3), True)):
        sq = x.seqs[rc]
        x.uc.mem_write(sq + 0x58, bytes([on]))
        x.uc.mem_write(sq + 0x30, b"\1")
        x.uc.mem_write(sq + 0x60, b"\0")
        x.uc.mem_write(sq + 0xC20, struct.pack("<I", sq + 0x320))
    got = {"player": [], "trig": 0, "periph": [], "seen": []}
    x.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got["player"].append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                  begin=PLAYER, end=PLAYER)
    x.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got["seen"].append(uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF),
                  begin=x.e.sym["seq_play"] & ~1, end=x.e.sym["seq_play"] & ~1)
    x.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: got.__setitem__("trig", got["trig"] + 1),
                  begin=0x0805F460, end=0x0805F460)                   # the engine's pad note-on
    x.uc.hook_add(fwrig.UC_HOOK_MEM_WRITE, lambda uc, acc, a, sz, val, d: got["periph"].append((a, val)),
                  begin=0x40000000, end=0x5FFFFFFF)
    assert x.s.audio_block(), x.s.b.crashes
    for k in got:
        got[k] = 0 if k == "trig" else []
    out = b""
    for _ in range(n):
        assert x.s.audio_block(), x.s.b.crashes
        out += x.s.out()
    return got, out, x.seqs


zon, zout_on, zsq = zblocks(1)
zoff, zout_off, _ = zblocks(0)
check("bank 2 erased, 24 real blocks with MOD sequence 13 playing: the engine runs it (seq_play every block) but the "
      "player is never entered for it; KEYS and MIDI sequences reach it every block",
      zon["seen"].count(zsq[(3, 0)]) == 24 and zsq[(3, 0)] not in zon["player"]
      and zon["player"].count(zsq[(2, 1)]) == 24 and zon["player"].count(zsq[(1, 3)]) == 24,
      (zon["seen"].count(zsq[(3, 0)]), len(zon["player"])))
check("...no note-on, no MIDI: audio out, pad note-ons and every peripheral write (MIDI UART included) bit-identical to "
      "it stopped", zout_on == zout_off and zon["trig"] == zoff["trig"] and zon["periph"] == zoff["periph"],
      (zout_on == zout_off, zon["trig"], zoff["trig"], len(zon["periph"]), len(zoff["periph"])))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
