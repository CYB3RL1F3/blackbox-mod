"""The empty pad's screen (stock's Record view) with its WT / OSC / CLIP buttons, and empty Oscillator / Wavetable pads
opening their own screen instead of it (src/pads/emptypad.c, bank 2; the bank 1 stubs in src/name/rename_thunk.S).

Run real, the whole firmware under Unicorn (fwrig.Sim: the boot of test_bootmem.py, then the GUI, disk and audio tasks),
once with bank 2 live and once with it erased (BBEXTRA.BIN never written). The screen is opened the way a user opens it:
INFO on the Pads screen (FUN_080a2e60, kind 0xc) with an empty pad selected; buttons are pressed and released through
stock's own button touch handlers (FUN_080a3834 / FUN_080a3898), whose posts go up the real widget chain to the view's
notify and from there to the app; every GUI frame, app message and screen change is stock's code.
Checked, bank 2 live: the header 1x / Multi, WT, OSC, CLIP, LOAD (2.8): the three buttons (labels, ids, font, place in
the header panel) and the two narrowed stock ones; CLIP opens the browser on the .clip files (test_saveload_ui.py has the
rest of it), on its release only and never while recording; stock's Load reads LOAD, and nothing while recording, as
stock's; OSC / WT make the pad Oscillator / Wavetable through the Mode list's own message (a kept table comes back) and
open its Waveform screen (app screen 6, the Waveform view GUI + 0xf4d0) through the Record view's own grid pick (app
0x138), with wtknob.c's knobs bound (Shape / FM, Wave / Pos) and wtwave.c's picture (not the POS page, 0x19, of the
earlier design: that fails here); not while recording; Load and 1x / Multi as without bank 2; an empty
Oscillator / Wavetable pad opens its own screen from INFO and BACK, and Pad Record's note leaves it on the Pads screen,
where an empty Sample pad still gets the Record screen; the same for a pad picked from the grid of screen 6 / the Record
screen (app 0x138). Bank 2 erased: the same flows run once on the image and once with
the five patched words / bl's put back to stock's in emulated flash: every screen, post and byte of the Record view
alike, and the J3 block's button area untouched. The three stubs go straight to stock's function without bank 2.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import time

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwrig
from emu import BASE, RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, REC = 0x24002E6C, 0x3010                    # the GUI holder; the Record view in it (ctor FUN_080beaac)
WAVE, WAVE_VT = 0xF4D0, 0x080F1964                   # the Waveform view in it (ctor FUN_080a5b90); its widget's vtable
REC_VT = 0x080F1558
TAG_REF, TAG_MSG = 0x080EAF38, 0x080CFBA4
P_MODE, P_OSC, P_WT = 0x8B, 0x13D, 0x18B
V_MODE, V_LOAD, V_PANEL, V_REC = 0x82C, 0x97C, 0x34, 0xA24
J3_RECBTN, J3_SL = 0x9F0, 0x08                       # j3.h (J3_SL: the .clip / .seq state's address, CLIP first in it)
SITES = (0x0809F320, 0x0809FA0C, 0x080A3006, 0x080A316C)
WORDS = {0x080F1588: 0x080BEEB9, 0x080F158C: 0x080BF175}
STOCK = open(fwrig.STOCK, "rb").read()
IMG = open(fwrig.IMAGE, "rb").read()
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live)
        assert s.ok, s.b.crashes
        s.settle(5)
        self.e, self.uc = s.e, s.uc
        self.rv = (self.e.r32(GUI_PTR) & 0xFFFFFFFF) + REC
        assert self.e.r32(self.rv) & 0xFFFFFFFF == REC_VT
        self.j3 = s.call(self.e.sym["j3_block"])[1]
        self.app_msgs = []
        s.uc.hook_add(UC_HOOK_CODE, self._app_msg, begin=0x080A1718, end=0x080A1718)
        self.sel(0, 0)
        self.screen_to(2)

    def _app_msg(self, uc, a, sz, d):
        m = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 24))
        kind, pad, x, y = struct.unpack_from("<H6xHxxii", m)
        if kind in (0x6E, 0x12E, 0x138, 0x11, 0x60):
            self.app_msgs.append((hex(kind), hex(pad), hex(x), y))

    def tcall(self, fn, *args, count=60_000_000):
        """fn(args) run as part of the GUI task, below its frame: a HAL_Delay in it yields to one audio block, as the
        scheduler would (the engine's command rings it waits on drain), then it goes on. -> r0"""
        s, uc = self.s, self.uc
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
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

    def screen(self):
        return self.e.r8(APP + 0x8CA4)

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def sel(self, row, col):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, row << 4 | col))

    def screen_to(self, n):
        self.tcall(0x0809EAEC, APP, n, 0, 0)
        self.steps()

    def button(self, kind, screen=None):
        """a hardware button as FUN_080a2e60 gets it: 0xc INFO, 7 BACK (the current screen decides what it does)"""
        if screen is not None:
            self.uc.mem_write(APP + 0x8CA4, bytes([screen]))
        self.uc.mem_write(SCRATCH + 0x700, struct.pack("<H22x", kind))
        self.tcall(0x080A2E60, APP, SCRATCH + 0x700)
        self.steps()
        return self.screen()

    def pad_record(self):
        """FUN_0809f2e8 for the selected pad (Pad Record's note: event 0x2d / 0x67)"""
        self.tcall(0x0809F2E8, APP, APP + 0x10)
        self.steps()
        return self.screen()

    def pick(self, row, col, screen):
        """app 0x138 for a pad on `screen` (FUN_0809f9e2: a pad picked from the grid of the Record view, 0x080bf14e, or
        of the pad view, 0x080b950a): on screen 4 / 6, an empty pad gets the Record screen, any other the pad's 6. The
        Record screen as a user opens it: INFO with an empty Sample pad (0,3) selected"""
        if screen == 4:
            self.open_record(0, 3)
        else:
            self.screen_to(screen)
        if self.screen() != screen:
            return ("not on", screen, self.screen())
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHH12x", 0x138, 0, TAG_MSG, row << 4 | col, 0))
        self.tcall(0x080A1718, APP, SCRATCH + 0x7C0)
        self.steps()
        return self.screen()

    def store(self, row, col):
        self.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", TAG_REF, row << 4 | col))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x780)[1]

    def get(self, row, col, pid):
        v = self.s.setting(self.store(row, col), pid)
        return v - (1 << 32) if v >> 31 else v

    def amsg(self, row, col, pid, value):
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x6E, 0, TAG_MSG, row << 4 | col, 0, pid, value, 0))
        self.tcall(0x080A1718, APP, SCRATCH + 0x7C0)
        self.steps(2)

    def press(self, btn):
        self.app_msgs.clear()
        self.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        self.tcall(0x080A3834, btn, SCRATCH + 0x800, 0)
        self.steps(6)
        self.down = (list(self.app_msgs), self.screen())     # touched, not yet released
        self.tcall(0x080A3898, btn, SCRATCH + 0x800, 0)
        self.steps(6)
        return list(self.app_msgs)

    def rect(self, w):
        return struct.unpack("<iiii", self.uc.mem_read(w + 4, 16))

    def label(self, w):
        return bytes(self.uc.mem_read(w + 0x65, 12)).split(b"\0")[0].decode()

    def open_record(self, row, col):
        self.screen_to(2)
        self.sel(row, col)
        return self.button(0xC)

    def children(self, panel):
        """a panel's child list (FUN_080aec44: first +0x18, next +0x20, parent +0x2c)"""
        out, c = [], self.e.r32(panel + 0x18) & 0xFFFFFFFF
        while c and len(out) < 32:
            out.append((c, self.e.r32(c + 0x2C) & 0xFFFFFFFF == panel))
            c = self.e.r32(c + 0x20) & 0xFFFFFFFF
        return out

    def view(self):
        return bytes(self.uc.mem_read(self.rv, 0xB200))

    def waveform(self, row, col):
        """the app's screen and pad, and the Waveform view (GUI + 0xf4d0): its pad (+0x29c), its bottom knobs (wtknob.c:
        +0x950 / +0xf10, param +0x14, line +0xf4+0x31), its waveform widget (+0x38: vtable, pad +0x38) and what bank 2's
        decider says of the pad (pad_shape_points, SHAPE_OK 2)"""
        e, v, uc = self.e, (self.e.r32(GUI_PTR) & 0xFFFFFFFF) + WAVE, self.uc
        saved = uc.context_save()
        uc.context_restore(self.s.tasks["gui"]["ctx"])
        sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7       # where Sim.call puts the stack: info, the 5th argument, 0
        uc.context_restore(saved)
        uc.mem_write(sp, bytes(8))
        knob = lambda k: (e.r32(k + 0x14), bytes(self.uc.mem_read(k + 0xF4 + 0x31, 0x20)).split(b"\0")[0].decode())
        return dict(screen=self.screen(), app=e.r16(APP + 0x14), view=e.r16(v + 0x29C), bl=knob(v + 0x950),
                    br=knob(v + 0xF10), ours=e.r32(v + 0x38) & 0xFFFFFFFF not in (0, WAVE_VT), widget=e.r16(v + 0x38 + 0x38),
                    shape=self.s.call(e.sym["pad_shape_points"], self.store(row, col), 0, 0, 0, 0)[1])

    def grid_pick(self, row, col):
        """stock's own grid pick on the Record screen (0x080bf14c: app 0x138 {pad}), as a user does it -> its posts"""
        self.open_record(0, 3)
        self.app_msgs.clear()
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHH12x", 0x138, 0, TAG_MSG, row << 4 | col, 0))
        self.tcall(0x080A1718, APP, SCRATCH + 0x7C0)
        self.steps(6)
        return list(self.app_msgs)


t0 = time.time()
# ---------------- the image ----------------
def decode_bl(img, a):
    h1, h2 = struct.unpack_from("<HH", img, a - BASE)
    s = (h1 >> 10) & 1
    i1, i2 = 1 - (((h2 >> 13) & 1) ^ s), 1 - (((h2 >> 11) & 1) ^ s)
    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return a + 4 + (imm - (1 << 25) if s else imm)


u = Unit(True)
e = u.e
sym = dict.fromkeys((h + b for h in ("rec_notify", "rec_msg", "pad_empty") for b in ("", "_b2")), 0)
sym.update(e.sym)   # (a build without emptypad.c: every check below fails, none crashes)
CAVE_LO, B2LO = 0x080F1E78, 0x08100000
check("the Record view's notify and message handler words point at the bank 1 stubs rec_notify / rec_msg; stock's were "
      "FUN_080beeb8 / FUN_080bf174",
      struct.unpack_from("<II", IMG, 0x080F1588 - BASE) == (sym["rec_notify"] | 1, sym["rec_msg"] | 1)
      and all(struct.unpack_from("<I", STOCK, a - BASE)[0] == v for a, v in WORDS.items()))
check("the four \"no file\" tests (stock: bl FUN_08046070) call the stub pad_empty",
      all(decode_bl(STOCK, a) == 0x08046070 and decode_bl(IMG, a) == sym["pad_empty"] & ~1 for a in SITES))
pairs = {h: struct.unpack("<II", e.uc.mem_read(sym["rn_pairs"] + 8 * k, 8)) for k, h in
         enumerate(("rn_kb_notify", "pn_header", "pn_notify", "pad_info", "seq_title", "seq_title_roll", "seqov_draw",
                    "rn_edit", "rec_notify", "rec_msg", "pad_empty"))}
check("...each stub in bank 1, its pair = the stock function it replaced and its body in bank 2 (emptypad.c)",
      pairs["rec_notify"] == (0x080BEEB9, sym["rec_notify_b2"] | 1) and pairs["rec_msg"] == (0x080BF175, sym["rec_msg_b2"] | 1)
      and pairs["pad_empty"] == (0x08046071, sym["pad_empty_b2"] | 1)
      and all(CAVE_LO <= sym[h] < B2LO <= sym[h + "_b2"] for h in ("rec_notify", "rec_msg", "pad_empty")),
      {h: tuple(map(hex, v)) for h, v in pairs.items()})

# ---------------- bank 2 live ----------------
check("bank 2 live (b2_live) and the J3 block there", u.s.call(sym["b2_live"])[1] == 1 and u.j3, hex(u.j3))
osc, wt = u.j3 + J3_RECBTN, u.j3 + J3_RECBTN + 0xA0
stock_1x, stock_load = u.rect(u.rv + V_MODE), u.rect(u.rv + V_LOAD)
stock_kids = u.children(u.rv + V_PANEL)
check("before the screen first opens: stock's header (1x 76 px, Load 204 px to the right edge), no buttons built",
      stock_1x[2] == 76 and stock_load[0] + stock_load[2] == 320 and stock_load[2] == 204
      and bytes(e.uc.mem_read(osc, 0x140)) == bytes(0x140), (stock_1x, stock_load))
# pad (0,1): an empty Sample pad
check("INFO on the Pads screen with an empty Sample pad selected opens the Record screen (4), as stock",
      u.open_record(0, 1) == 4, u.screen())
y, h = stock_1x[1], stock_1x[3]
clip = e.r32(u.j3 + J3_SL) & 0xFFFFFFFF
want = {"1x": (stock_1x[0], y, 64, h), "WT": (stock_1x[0] + 65, y, 53, h), "OSC": (stock_1x[0] + 119, y, 53, h),
        "CLIP": (stock_1x[0] + 173, y, 53, h), "LOAD": (stock_1x[0] + 227, y, 320 - stock_1x[0] - 227, h)}
got = {"1x": u.rect(u.rv + V_MODE), "LOAD": u.rect(u.rv + V_LOAD), "OSC": u.rect(osc), "WT": u.rect(wt),
       "CLIP": clip and u.rect(clip)}
check("...the screen's header: 1x / Multi 64 px, then WT, OSC and CLIP, 53 px each, and LOAD to the right edge, 1 px apart, "
      "on stock's row", got == want and want["LOAD"][2] == 54, got)
btn = lambda w: (u.label(w), e.r32(w + 0x14), e.r32(w), e.r8(w + 0x8D))
check("...OSC (id 0x7e4), WT (id 0x7e5) and CLIP (id 0x7e8) are stock buttons (class of Load's, font 5), labelled, and "
      "children of the header panel; Load reads LOAD, with its own id",
      clip and [btn(w) for w in (osc, wt, clip, u.rv + V_LOAD)] == [(n, i, e.r32(u.rv + V_LOAD), 5) for n, i in (
          ("OSC", 0x7E4), ("WT", 0x7E5), ("CLIP", 0x7E8), ("LOAD", 0x5E))]
      and sorted(u.children(u.rv + V_PANEL)) == sorted(stock_kids + [(osc, True), (wt, True), (clip, True)])
      and (u.rv + V_LOAD, True) in stock_kids,
      ([btn(w) for w in (osc, wt, u.rv + V_LOAD)], [hex(c) for c, _ in u.children(u.rv + V_PANEL)]))
def remap(opened, col):
    """the baseline's Record screen was on pad 0,3 (an empty Sample pad): the pad it names becomes the pressed one"""
    return [(k, hex(col) if p == "0x3" else p, x, y) for k, p, x, y in opened]


msgs = u.press(osc)
down = u.down
wf1 = u.waveform(0, 1)
osc1 = (u.get(0, 1, P_MODE), u.get(0, 1, P_OSC))
opened = u.grid_pick(0, 1)
check("Osc released: the Mode list's own message (app 0x6e {pad, 0x8b, 7}), then the Record view's own grid pick of the "
      "pad (app 0x138 {pad}, 0x080bf14c); after it exactly what stock posts when a pad is picked there",
      msgs[0] == ("0x6e", "0x1", "0x8b", 7) and opened[:1] == [("0x138", "0x1", "0x0", 0)] and msgs[1:] == remap(opened, 1),
      (msgs, opened))
check("...on its release only, as Load: touched and not yet released, Osc posts nothing and the screen stays",
      down == ([], 4), down)
check("...the pad is an Oscillator (Sample pad, Shape Saw) and its WAVEFORM screen is up for it (app screen 6, pad 0,1; "
      "the Waveform view on pad 0,1), not the POS page (0x19)", osc1 == (0, 1) and (wf1["screen"], wf1["app"], wf1["view"])
      == (6, 0x01, 0x01), (osc1, wf1))
check("...wtknob.c's knobs are bound there: bottom-left Shape (0x13d) 'Shape: Saw', bottom-right FM (0x141) 'FM:'",
      wf1["bl"] == (0x13D, "Shape: Saw") and wf1["br"][0] == 0x141 and wf1["br"][1].startswith("FM:"), wf1)
check("...and the picture is the shape: the waveform widget has wtwave.c's draw, on pad 0,1, whose shape bank 2 has "
      "(pad_shape_points: SHAPE_OK)", wf1["ours"] and wf1["widget"] == 0x01 and wf1["shape"] == 2, wf1)
START = (0xA0, 0x165, 0x3C)        # Poly Mode, Detune, Attack (chopmode_b2.c: the starting values)
check("...its first time as either mode: Poly Mode Poly 4 through stock's set; an Oscillator gets no Detune / Attack",
      tuple(u.get(0, 1, p) for p in START) == (2, 0, 0), tuple(u.get(0, 1, p) for p in START))
# pad (0,2): Wavetable, with a kept table
u.amsg(0, 2, P_MODE, 8)
u.amsg(0, 2, P_WT, 5)
u.amsg(0, 2, P_MODE, 0)
check("(pad 0,2 was a Wavetable pad on table 5 and went back to Sample through the Mode list: table kept as -5)",
      (u.get(0, 2, P_WT), u.get(0, 2, P_OSC)) == (-5, 0), u.get(0, 2, P_WT))
start2 = tuple(u.get(0, 2, p) for p in START)
for p in START:
    u.amsg(0, 2, p, 0)             # the user's own: Mono, Detune 0, Attack 0
rec2 = u.open_record(0, 2)
msgs = u.press(wt)
kept2 = tuple(u.get(0, 2, p) for p in START)
wt2 = (u.get(0, 2, P_MODE), u.get(0, 2, P_WT))
u.steps(40)                        # GUI frames: wt_gui_step draws table 5 into the pad's block, a part a frame
wf2 = u.waveform(0, 2)
opened = u.grid_pick(0, 2)
check("Wavetable released on it: 0x6e {pad, 0x8b, 8} then 0x138 {pad}, then what stock's grid pick posts; the pad is a "
      "Wavetable pad on its kept table 5 (the Mode list's path, chop_mode_b2), its Waveform screen up for it (6, not 0x19)",
      msgs[0] == ("0x6e", "0x2", "0x8b", 8) and opened[:1] == [("0x138", "0x2", "0x0", 0)] and msgs[1:] == remap(opened, 2)
      and wt2 == (0, 5) and (wf2["screen"], wf2["app"], wf2["view"]) == (6, 0x02, 0x02), (msgs, opened, wt2, wf2))
check("...wtknob.c's knobs: bottom-left Wave (0x18b) on table 5, bottom-right Position (0x192) 'Pos:'; the picture is "
      "the table (wtwave.c's draw, pad 0,2, SHAPE_OK once drawn)",
      wf2["bl"][0] == 0x18B and wf2["bl"][1].startswith("Wave: ") and wf2["br"][0] == 0x192
      and wf2["br"][1].startswith("Pos:") and wf2["ours"] and wf2["widget"] == 0x02 and wf2["shape"] == 2, wf2)
check("...an empty Sample pad with a kept table still opens the Record screen; its first time as Wavetable (the Mode "
      "list) gave it Poly 4, Detune 12, Attack 800 ms, and the button, the table kept, never again: the user's Mono, "
      "Detune 0 and Attack 0 stay", rec2 == 4 and start2 == (2, 12, 800) and kept2 == (0, 0, 0), (rec2, start2, kept2))
u.open_record(0, 3)
e.uc.mem_write(u.rv + V_REC, b"\1")
msgs = u.press(osc)
check("while the screen is recording (view + 0xa24, Load's own test) Osc does nothing: no message, the pad stays an "
      "empty Sample pad, the screen stays", msgs == [] and (u.get(0, 3, P_OSC), u.screen()) == (0, 4), (msgs, u.screen()))
msgs = u.press(clip) if clip else 0
check("...nor CLIP", msgs == [] and u.screen() == 4, (msgs, u.screen()))
e.uc.mem_write(u.rv + V_REC, b"\0")


def rec_says(kind, on):
    """the GUI's message to the view, with its recording flag -> Load's text"""
    e.uc.mem_write(u.rv + V_REC, bytes([on]))
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHH12x", kind, 0, TAG_MSG, 3, 0))
    u.tcall(0x080AED32, u.rv, SCRATCH + 0x700)
    return u.label(u.rv + V_LOAD)


said = (u.label(u.rv + V_LOAD), rec_says(0x155, 1), rec_says(0x67, 1), rec_says(0x157, 0), rec_says(0x67, 0))
check("...Load's text: LOAD, blank from the recording's start (0x155) to its end (0x157), as stock blanks it, LOAD after",
      said == ("LOAD", "", "", "LOAD", "LOAD"), said)
u.open_record(0, 3)
live_load = (u.press(u.rv + V_LOAD), u.screen())
u.open_record(0, 3)
msgs = u.press(clip) if clip else 0
check("CLIP released: the browser (screen 8) on the .clip files, for the pad on screen, the app getting what Load sends "
      "less its own 0x11; nothing on its press",
      msgs == live_load[0][1:] and live_load[0][0] == ("0x11", "0x3", "0x0", 0) and u.down == ([], 4) and u.screen() == 8
      and bytes(u.uc.mem_read(APP + 0xE990, 7)) == b"*.clip\0" and u.get(0, 3, P_OSC) == 0, (msgs, live_load, u.screen()))
u.open_record(0, 3)
live_mode = (u.press(u.rv + V_MODE), u.label(u.rv + V_MODE), u.screen())
# decision 2
u.screen_to(2)
u.sel(0, 1)
paths = {"INFO": u.button(0xC, 2), "BACK": (u.screen_to(0x19), u.button(7))[1], "Pad Record": u.pad_record(),
         "Grid 6": u.pick(0, 1, 6), "Grid 4": u.pick(0, 1, 4)}
check("an empty Oscillator pad opens its own screen: INFO on the Pads screen -> 6, BACK on its editing pages -> 6, Pad "
      "Record's note -> the Pads screen (2), picked from the grid of its screen 6 or of the Record screen -> 6, as for a pad "
      "with a sample (stock: the Record screen, 4, each time)",
      paths == {"INFO": 6, "BACK": 6, "Pad Record": 2, "Grid 6": 6, "Grid 4": 6}, paths)
u.sel(0, 2)
paths = {"INFO": u.button(0xC, 2), "BACK": (u.screen_to(0x19), u.button(7))[1], "Pad Record": u.pad_record(),
         "Grid 6": u.pick(0, 2, 6), "Grid 4": u.pick(0, 2, 4)}
check("...and an empty Wavetable pad", paths == {"INFO": 6, "BACK": 6, "Pad Record": 2, "Grid 6": 6, "Grid 4": 6}, paths)
u.sel(0, 3)
paths = {"INFO": u.button(0xC, 2), "BACK": (u.screen_to(0x19), u.button(7))[1], "Pad Record": u.pad_record(),
         "Grid 6": u.pick(0, 3, 6), "Grid 4": u.pick(0, 3, 4)}
check("...an empty Sample pad still gets the Record screen (4) from all four", paths == {"INFO": 4, "BACK": 4,
                                                                                        "Pad Record": 4, "Grid 6": 4,
                                                                                        "Grid 4": 4}, paths)
check("no crash or wild access in any of it", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
print(f"  [bank 2 live: {time.time() - t0:.0f} s]")

# ---------------- bank 2 erased: the image against stock's five words ----------------
u = Unit(False)
e = u.e
check("bank 2 erased: b2_live() says no", u.s.call(e.sym["b2_live"])[1] == 0)
for row, col in ((0, 1), (0, 2)):
    st = u.store(row, col)
    u.s.setting(st, P_OSC if col == 1 else P_WT, 1)      # as a project saved with bank 2 leaves them
snap = [(a, bytes(u.uc.mem_read(a, z - a + 1))) for a, z, _ in u.uc.mem_regions() if not 0x08000000 <= a < 0x08200000]
tasks = {k: dict(v) for k, v in u.s.tasks.items()}


def flows():
    out = {}
    out["open"] = u.open_record(0, 3)
    out["view"] = u.view()
    out["j3"] = bytes(u.uc.mem_read(u.j3 + J3_RECBTN, 0x140))
    out["load"] = (u.press(u.rv + V_LOAD), u.screen())
    u.open_record(0, 3)
    out["mode"] = (u.press(u.rv + V_MODE), u.label(u.rv + V_MODE), u.screen(), u.view())
    for col in (1, 2, 3):
        u.screen_to(2)
        u.sel(0, col)
        out[col] = (u.button(0xC, 2), (u.screen_to(0x19), u.button(7))[1], u.pad_record(), u.pick(0, col, 6),
                    u.pick(0, col, 4), u.view())
    out["crash"] = (list(u.s.b.crashes), list(u.s.b.wild))
    return out


ours = flows()
for a, d in snap:
    u.uc.mem_write(a, d)
u.s.tasks = tasks
for a, v in WORDS.items():
    u.uc.mem_write(a, struct.pack("<I", v))
for a in SITES:
    u.uc.mem_write(a, STOCK[a - BASE:a - BASE + 4])
stock = flows()
check("...the Record view opens as stock's and its J3 button area is never written", ours["open"] == stock["open"] == 4
      and ours["view"] == stock["view"] and ours["j3"] == bytes(0x140))
check("...Load (the file browser, screen 8) and 1x / Multi as with stock's words, every byte of the view alike",
      ours["load"] == stock["load"] and ours["load"][1] == 8 and ours["mode"] == stock["mode"],
      (ours["load"], stock["load"], ours["mode"][:3], stock["mode"][:3]))
check("...a pad with the Oscillator / Wavetable setting but no bank 2 opens the Record screen from INFO, BACK, Pad "
      "Record and the grid (screens 6 and 4), as stock (and as an empty Sample pad)",
      all(ours[c] == stock[c] and ours[c][:5] == (4, 4, 4, 4, 4) for c in (1, 2, 3)), [ours[c][:5] for c in (1, 2, 3)])
check("...no crash", ours["crash"] == stock["crash"] == ([], []), ours["crash"])
check("bank 2 erased, with bank 2 live in the same image: the live run's Load / 1x behaviour is the same as here",
      live_load[1] == ours["load"][1] and live_mode[1:3] == ours["mode"][1:3], (live_load, live_mode[1:3]))

# ---------------- the stubs themselves, bank 2 erased ----------------
seen = []
for stock_fn in (0x080BEEB8, 0x080BF174, 0x08046070):
    e.stubs[stock_fn] = (lambda f=stock_fn: (seen.append((f, tuple(e.uc.reg_read(r) for r in (
        UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR)))), e.ret(0x5A5A)))
ok = []
for name, fn in (("rec_notify", 0x080BEEB8), ("rec_msg", 0x080BF174), ("pad_empty", 0x08046070)):
    seen.clear()
    if not sym[name]:
        ok.append(False)
        continue
    e.uc.reg_write(UC_ARM_REG_R0, 0x24071600)
    e.uc.reg_write(UC_ARM_REG_R1, 0x24071700)
    e.uc.reg_write(UC_ARM_REG_SP, 0x2407E000)
    e.uc.reg_write(UC_ARM_REG_LR, 0x0807FFF1)
    e.uc.emu_start(sym[name] | 1, 0x0807FFF0, count=2_000_000)
    ok.append(seen == [(fn, (0x24071600, 0x24071700, 0x2407E000, 0x0807FFF1))] and e.uc.reg_read(UC_ARM_REG_R0) == 0x5A5A)
check("each of the three stubs goes straight to the stock function it replaced, r0 / r1 / sp / lr as the caller left "
      "them, and returns its answer", all(ok), ok)
print(f"\n{fails} failure(s)  [{time.time() - t0:.0f} s]")
sys.exit(1 if fails else 0)
