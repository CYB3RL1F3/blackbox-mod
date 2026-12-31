"""The .clip / .seq screens (saveload_ui.c, bank 2): the browser's two modes, SAVE's keyboard, the messages, the
waiting mark, SAVE and LOAD in the pad Mode lists, the roll's SAVE, the Sequence Grid's LOAD.

Run real, the whole firmware under Unicorn (fwrig.Sim), bank 2 live, driven with fingers through the GUI's own touch
read, the browser's knob message and the unit's keys. The card is a tree served to stock's listing as test_touchload.py
does it, less the names the asked pattern does not match. The engine side (saveload.c's sl_save, sl_load, sl_result,
sl_busy, sl_waiting) is answered here, so each of its answers can be given at will; what the screens ask of it is
recorded. The clock (HAL_GetTick) is the test's. What the unit shows is read where stock hands it over (FUN_0808f7e8: the
view's layer and the popups' layer over it), pass by pass.
Checked:
 - CLIP and LOAD open stock's browser on *.clip / *.seq with folders, Play blank and off, no preview ever, File with
   Rename and Delete only; Load on a folder, "^", Delete are stock's; Load on a file is one sl_load for the pad /
   sequence the browser was opened for; while it runs Load, "^", File and taps do nothing, "<-" does;
 - each mode keeps its own folder and entry; a missing \\Clips gives way to the root, without becoming the save folder
   unless something is chosen there; a project with no sample slot left opens both;
 - Rename: the ending kept, the text cut at the last dot, " 2" for a taken name, nothing when unchanged or cancelled;
 - SAVE: the proposed name (the pad's / sequence's, the WAV's without its ending and with blanks for dots, the Shape,
   the table, the number), the folder, once, on Enter only; from the five kinds of sequence;
 - where each load ends, every answer's message, its lines whole, its time, the tap that takes it away, the message a
   change of screen ends; the picture back to the last pixel after it, the view's layer never drawn for it;
 - the waiting mark: drawn when it starts and when it ends, one full redraw each, none between, the picture back after;
 - CLIP's button when the state cannot be taken yet: blank, there with the next message.
WAV and MIDI files, the cost and bank 2 erased: test_saveload_ui2.py. Mutations run on this file are named there.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import fnmatch
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
W, H = 320, 240
DMA2D = 0x52001000
GUI_PTR, BROWSER, KB, GRID, WAVE, PADEDIT, REC = 0x24002E6C, 0x13CB8, 0x19DE8, 0x39F90, 0xF4D0, 0x732D8, 0x3010
GRID_LOAD = GRID + 0x3D5C + 0xD4                          # under SAVE, over UNDO (2.11)
LIST = 0x2401F7F4
F_OPENDIR, F_FINDFIRST, F_FINDNEXT, F_CLOSEDIR = 0x080870F6, 0x0808722E, 0x080871F0, 0x0808718C
TOUCH_READ, LCD_PUT = 0x08042548, 0x0808F7E8
PREVIEW, LOAD_WAV, RENAME, DELETE, SLOTS = 0x080A1560, 0x080A0AC8, 0x080A13C0, 0x08097AB8, 0x08097BD8
OK, WAIT, BUSY, ROOM, CARD, FULL, BAD, NOWAV, ZONES, EXISTS, SOME = range(11)  # saveload.h
CLIP, SEQ, CLIPS, SEQS = range(4)
SAVE, LOAD = 0, 1
ASK, KEEP, REPLACE = range(3)
P_MODE, P_OSC, P_WT, P_SEQMODE, P_EUCLID = 0x8B, 0x13D, 0x18B, 0xB7, 0x18F
WAV = fwrig.wav16(4800)
CARDTREE = {
    "": ["\\Clips", "\\Sequences", "\\Kicks", "loose.clip", "idea.seq", "loop000.wav", "loop001.wav", "My.old.kit.wav",
         "tune.mid"],
    "clips": ["\\Bass", "\\None", "Acid 1.clip", "Acid 2.clip", "Deep Saw.CLIP", "My.old.kit.clip", "vox.wav", "read.txt"],
    "bass": ["Reese.clip", "Sub.clip"], "none": [],
    "sequences": ["\\Euclid", "Bassline.seq", "Hats 5-8.seq", "Seq 3.seq", "x.clip"], "euclid": ["E1.seq"],
    "kicks": ["kick0.wav", "kick1.wav"]}
FILES = {n: WAV for v in CARDTREE.values() for n in v if n.endswith(".wav")}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{str(detail)[:700]}]"))
    fails += not cond


class Unit:
    def __init__(self, b2live=True, engine=True, image=None):
        self.s = s = fwrig.Sim(image or fwrig.IMAGE, b2live, files=dict(FILES))
        assert s.ok, s.b.crashes
        self.e, self.uc = e, uc = s.e, s.uc
        self.tree, self.ms, self.polls = {k: list(v) for k, v in CARDTREE.items()}, 1000, 0
        self.fingers, self.it, self.calls, self.ev = [], {}, [], []
        self.busy, self.done, self.waits, self.ret = 0, [], set(), WAIT
        self.lcd, self.passes, self.n = [bytes(W * H)] * 2, [0, 0], None
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0x3FF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_done, begin=DMA2D, end=DMA2D + 0x3FF)
        e.stubs[fwrig.HAL_GETTICK] = self._tick
        s.settle(5)
        self.gui = e.r32(GUI_PTR) & 0xFFFFFFFF
        self.bv, self.kb = self.gui + BROWSER, self.gui + KB
        e.stubs[F_OPENDIR] = lambda: e.ret(0)
        e.stubs[F_FINDFIRST], e.stubs[F_FINDNEXT], e.stubs[F_CLOSEDIR] = self._first, self._next, lambda: e.ret(0)
        e.stubs[TOUCH_READ] = self._touches
        uc.hook_add(UC_HOOK_CODE, self._lcd, begin=LCD_PUT, end=LCD_PUT)
        for name, at in (("preview", PREVIEW), ("wav", LOAD_WAV), ("rename", RENAME), ("delete", DELETE)):
            uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, name: self._seen(name), name, begin=at, end=at)
        if engine and "sl_save" in e.sym:
            for name, fn in (("sl_save", self._save), ("sl_load", self._load), ("sl_result", self._result),
                             ("sl_busy", lambda: e.ret(int(self.busy))),
                             ("sl_waiting", lambda: e.ret(int((e.arg(0), e.arg(1)) in self.waits)))):
                e.stubs[e.sym[name] & ~1] = fn
        uc.ctl_flush_tb()
        self.steps(4)

    # ---- the engine side, answered here
    def _save(self):
        e = self.e
        self.calls.append(("save", e.arg(0), e.arg(1), self.cstr(e.arg(2)), self.cstr(e.arg(3)),
                           self.r32(self.uc.reg_read(UC_ARM_REG_SP))))      # (how: the fifth, on the stack)
        self.busy = self.ret == WAIT
        e.ret(self.ret)

    def _load(self):
        e = self.e
        self.calls.append(("load", e.arg(0), e.arg(1), self.cstr(e.arg(2))))
        self.busy = self.ret == WAIT
        e.ret(self.ret)

    def _result(self):
        e = self.e
        if not self.done:
            return e.ret(0)
        kind, op, status, ident, more, name = self.done.pop(0)
        self.uc.mem_write(e.arg(0), struct.pack("<BBBBHH", kind, op, status, 0, ident, more) + name.encode() + b"\0")
        self.busy = 0
        e.ret(1)

    def end(self, status, name="", more=0):
        """the last request ends so"""
        op, kind, ident = self.calls[-1][:3]
        self.done.append((kind, LOAD if op == "load" else SAVE, status, ident, more, name))
        self.steps(4)

    # ---- the clock, the drawing hardware, the glass
    def _tick(self):
        self.polls += 1
        if self.polls > 40:                                 # a wait that polls the clock
            self.ms += 1
        self.e.ret(self.ms)

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def r8(self, a):
        return self.uc.mem_read(a, 1)[0]

    def _dma2d_done(self, uc, acc, addr, size, value, _):
        v = self.r32(addr)
        if addr == DMA2D and v & 1 or addr in (DMA2D + 0x1C, DMA2D + 0x24) and v & 0x20:
            uc.mem_write(addr, struct.pack("<I", v & ~(1 if addr == DMA2D else 0x20)))

    def _dma2d(self, uc, acc, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: self.r32(DMA2D + o)
        mode, nlr, omar, oor = (value >> 16) & 7, r(0x44), r(0x3C), r(0x40) & 0xFFFF
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        if mode == 3:
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(r(0x34) & 7, 1)
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
        else:
            src, sor = r(0x0C), r(0x10) & 0xFFFF
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor), bytes(uc.mem_read(src + y * (pl + sor), pl)))
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def _lcd(self, uc, a, sz, d):
        """FUN_0808f7e8(surface, layer): 0 the view, 1 the popups over it"""
        surf, layer = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1) & 1
        self.lcd[layer] = bytes(uc.mem_read(self.r32(surf), W * H))
        self.passes[layer] += 1

    def glass(self):
        """what the LCD shows: the popups' layer where it is not 0, over the view's (y up, as stock draws)"""
        return bytes(b or a for a, b in zip(*self.lcd))

    # ---- the card
    def _put(self, fno, name):
        d = name.startswith("\\")
        self.uc.mem_write(fno, bytes(0x1A) + (name[1:] if d else name).encode() + b"\0")
        self.uc.mem_write(fno + 0xC, bytes([0x10 if d else 0x20]))

    def _first(self):
        e = self.e
        key, pat = self.cstr(e.arg(2)).replace("\\", "/").strip("/").split("/")[-1].lower(), self.cstr(e.arg(3))
        self.it[e.arg(0)] = [x for x in self.tree.get(key, []) if x.startswith("\\") == (pat == "*")
                             and (pat == "*" or fnmatch.fnmatch(x.lower(), pat.lower()))]
        self._next()

    def _next(self):
        l = self.it.get(self.e.arg(0), [])
        if l:
            self._put(self.e.arg(1), l.pop(0))
        else:
            self.uc.mem_write(self.e.arg(1) + 0x1A, b"\0")
        self.e.ret(0)

    def _seen(self, name):
        r = [self.uc.reg_read(x) for x in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)]
        self.ev.append((name, self.cstr(r[1])) + ((self.cstr(r[2]),) if name == "rename" else ()))
        if name in ("rename", "delete"):                    # the card does it
            key, old = ("\\" + self.cstr(r[1]).lower()).split("\\")[-2], self.cstr(r[1]).split("\\")[-1]
            l = [x for x in self.tree[key] if x != old] + ([self.cstr(r[2]).split("\\")[-1]] if name == "rename" else [])
            self.tree[key] = sorted(l, key=lambda x: (x[0] != "\\", x.lower()))

    def take(self):
        ev, self.ev = self.ev, []
        return ev

    # ---- fingers, keys, frames
    def _touches(self):
        b = struct.pack("<H2x", len(self.fingers))
        for fid, x, y in self.fingers:
            b += struct.pack("<hhB7x", x, y, fid)
        self.uc.mem_write(self.e.arg(1), b)
        self.e.ret(1)

    def steps(self, n=4):
        for _ in range(n):
            self.ms += 5
            self.polls = 0
            assert self.s.step(), self.s.b.crashes

    def tap(self, x, y, n=6):
        self.fingers = [(0, x, y)]
        self.steps(1)
        self.fingers = []
        self.steps(n)

    def on(self, w, n=6):
        """a tap on a widget's middle"""
        x, y, ww, h = self.rect(w)
        self.tap(x + ww // 2, y + h // 2, n)

    def tcall(self, fn, *args):
        s, uc = self.s, self.uc
        self.polls = 0
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        pc, skip = fn, False
        for _ in range(200):
            s.running, s.yielded, s.skip_yield = "gui", False, skip
            uc.emu_start(pc | 1, RET, count=60_000_000)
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

    def goto(self, n):
        self.tcall(0x0809EAEC, APP, n, 0, 0)
        self.steps(4)

    def key(self, kind):
        """a key of the unit, as FUN_080a2e60 gets it: 0xc INFO, 7 BACK"""
        self.uc.mem_write(SCRATCH + 0x700, struct.pack("<H22x", kind))
        self.tcall(0x080A2E60, APP, SCRATCH + 0x700)
        self.steps(4)

    def pad(self, row, col):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, row << 4 | col))

    def seq(self, row, col):
        self.uc.mem_write(APP + 0x18, struct.pack("<IH", 0x080EAF38, 0x100 | row << 4 | col))

    def record(self, row, col):
        """INFO on an empty pad: its Record page"""
        self.goto(2)
        self.pad(row, col)
        self.key(0xC)
        return self.screen()

    def screen(self):
        return self.r8(APP + 0x8CA4)

    # ---- what is there
    def cstr(self, a, n=256):
        return bytes(self.uc.mem_read(a, n)).split(b"\0")[0].decode("latin1") if a else ""

    def rect(self, w):
        return struct.unpack("<iiii", self.uc.mem_read(w + 4, 16))

    def label(self, w):
        return self.cstr(w + 0x65, 32)

    def names(self):
        arr = self.r32(LIST + 0xC)
        return [self.cstr(self.r32(arr + 4 * i)) for i in range(self.r32(LIST))]

    def folder(self):
        return self.cstr(self.bv + 0xACA)

    def chosen(self):
        n, i = self.names(), self.r32(self.bv + 0x6E8)
        return n[i] if i < len(n) else None

    def pick(self, name):
        """the knob, until that entry is the one chosen"""
        self.uc.mem_write(SCRATCH + 0x900, struct.pack("<HHIHHIhH4x", 0x32, 0, 0x080CFBA4, 0, 0, 0,
                                                       (self.names().index(name) - self.r32(self.bv + 0x6E8)) * 200, 0))
        self.tcall(0x080AED32, self.bv, SCRATCH + 0x900)
        self.steps(1)
        assert self.chosen() == name, (name, self.chosen())

    def head(self, k, n=8):
        """the browser's header: 0 "<-", 1 "^", 2 File, 3 Play, 4 Load"""
        self.tap(32 + 64 * k, 201, n)

    def state(self):
        j3 = self.s.call(self.e.sym["j3_block"])[1]
        return self.r32(j3 + 8)

    def lines(self):
        """the message on the glass: its lines, or None"""
        st = self.state()
        if not st:
            return None
        ui = st + 0x300
        box = next((k for k in self.kids(self.view()) if ui <= k < ui + 0x400), 0)
        if not box:
            return None
        n, first = self.r8(box - 15), box + 0x34 + 2
        return [self.cstr(first + 53 * i, 53) for i in range(n)]

    def buttons(self):
        """a question's buttons: text -> widget ({}: none is up)"""
        ui = (self.state() or -0x400) + 0x300
        box = next((k for k in self.kids(self.view()) if ui <= k < ui + 0x400), 0)
        return {self.label(k): k for k in self.kids(box)} if box else {}

    def answer(self, text, n=6):
        self.on(self.buttons()[text], n)

    def drawn(self):
        """the message is on the glass: its box whole in the popups' layer (but for its edge's corners), its letters in it"""
        ui = self.state() + 0x300
        box = next((k for k in self.kids(self.view()) if ui <= k < ui + 0x400), 0)
        if not box:
            return False
        x, y, w, h = self.rect(box)
        if x < 0 or y < 0 or x + w > W or y + h > H:           # (stock's fill does not cut what is off the screen)
            return False
        px = [self.lcd[1][r * W + c] for r in range(H - y - h, H - y) for c in range(x, x + w)]
        return sum(p != 0 for p in px) > 0.9 * w * h and sum(p == 15 for p in px) > 8 * sum(map(len, self.lines()))

    def view(self):
        return self.r32(self.gui + 0x2B4)

    def kids(self, w):
        out, c = [], self.r32(w + 0x18)
        while c and len(out) < 64:
            out.append(c)
            c = self.r32(c + 0x20)
        return out

    def store(self, row, col):
        self.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", 0x080EAF38, row << 4 | col))
        return self.s.call(0x08098D0C, APP, SCRATCH + 0x780)[1]

    def seqstore(self, row, col):
        self.uc.mem_write(SCRATCH + 0x780, struct.pack("<IH", 0x080EAF38, 0x100 | row << 4 | col))
        return self.s.call(0x08097CE8, APP, SCRATCH + 0x780, 0)[1]

    def menu(self):
        """File's entries: name -> can be pressed"""
        m = self.bv + 0xDD0
        return {self.label(k): self.r8(k + 0x9C) for k in self.kids(m)} if not self.r8(m + 0x30) else None


def wav_on(u, row, col, name):
    """the pad gets the sample as a user gives it one: its Record page's Load, the browser"""
    assert u.record(row, col) == 4
    u.on(u.gui + REC + 0x97C, 10)
    for part in name.split("\\"):
        u.pick("\\" + part if not part.endswith(".wav") else part)
        u.head(4, 10)
    assert u.screen() == 6, u.screen()
    u.take()


def clip(u):
    u.on(u.state(), 10)                                       # the Record page's CLIP (SL_BTN, the state's first bytes)


def main():
    t0 = time.time()
    u = Unit()
    e = u.e
    if "slu_frame" not in e.sym:
        check("this build has the .clip / .seq screens", False)
        sys.exit(1)

    # ---- CLIP's button without room for the state, then with it
    j3 = u.s.call(e.sym["j3_block"])[1]
    before = u.state()
    e.stubs[e.sym["sl_state"] & ~1] = lambda: e.ret(u.r32(j3 + 8))   # it cannot be taken now
    u.uc.ctl_flush_tb()
    u.record(3, 3)
    without = (u.state(), [u.label(k) for k in u.kids(u.gui + REC + 0x34)])
    del e.stubs[e.sym["sl_state"] & ~1]
    u.steps(2)
    u.key(0xC)
    u.record(3, 3)
    have = [u.label(k) for k in u.kids(u.gui + REC + 0x34)]
    check("nothing taken before the Record page is opened; while it cannot be the page has WT, OSC and "
          "LOAD and no CLIP, and takes nothing; the next time CLIP is there",
          before == 0 and without[0] == 0 and sorted(x for x in without[1] if x) == ["1x", "LOAD", "OSC", "WT"]
          and u.state() and sorted(x for x in have if x) == ["1x", "CLIP", "LOAD", "OSC", "WT"], (before, without, have))

    # ---- the browser on .clip files
    clip(u)
    play, load = u.bv + 0x984, u.bv + 0xA24
    check("CLIP: the browser on \\Clips, its folders and its .clip files whatever their capitals, nothing else; \"<-\", "
          "\"^\", File and Load as ever, Play blank and off",
          u.screen() == 8 and u.folder() == "\\Clips"
          and u.names() == ["\\Bass", "\\None", "Acid 1.clip", "Acid 2.clip", "Deep Saw.CLIP", "My.old.kit.clip"]
          and [u.label(u.bv + o) for o in (0x7A4, 0x844, 0x8E4, 0x984, 0xA24)] == ["<-", "^", "File", "", "Load"]
          and [u.r8(u.bv + o + 0x9C) for o in (0x844, 0x8E4, 0x984, 0xA24)] == [1, 1, 0, 1],
          (u.screen(), u.folder(), u.names()))
    u.uc.mem_write(play + 0x96, b"\1")                       # (as if the WAV browser's Play had been left on)
    u.pick("Acid 2.clip")
    u.steps(20)
    u.head(3)
    u.uc.mem_write(play + 0x96, b"\0")
    check("nothing is ever played: the knob arms no preview, Play's place does nothing",
          not u.take() and u.r32(u.bv + 0xDCC) == 0xFFFFFFFF and u.label(play) == "", u.r32(u.bv + 0xDCC))
    u.head(2)
    m = u.menu()
    u.head(2)
    u.pick("\\Bass")
    u.head(2)
    mf = u.menu()
    u.head(2)
    check("File: Rename and Delete, stock's four others grey; on a folder no Rename either; File again closes it",
          m == {"Load All": 0, "Save": 0, "Save As": 0, "Trim": 0, "Rename": 1, "Delete": 1}
          and mf == {**m, "Rename": 0} and u.menu() is None, (m, mf))
    u.head(4)
    bass = (u.folder(), u.names())
    u.head(1)
    up = (u.folder(), u.chosen())
    u.pick("\\None")
    u.head(4)
    none = (u.folder(), u.names())
    u.head(1)
    check("Load on a folder opens it, \"^\" goes up (an empty folder chosen by hand stays open)",
          bass == ("\\Clips\\Bass", ["Reese.clip", "Sub.clip"]) and up[0] == "\\Clips" and none == ("\\Clips\\None", [])
          and not u.calls, (bass, up, none, u.calls))
    u.pick("Acid 1.clip")
    u.head(4, 3)
    asked = list(u.calls)
    u.head(4, 3), u.head(1, 3), u.head(2, 3)
    u.tap(160, 60, 3)                                        # a tap on another row
    check("Load on a file: one sl_load for the pad the page was open for; while it runs Load, \"^\", File and a tap on a "
          "name do nothing", asked == [("load", CLIP, 0x33, "\\Clips\\Acid 1.clip")] == u.calls and u.folder() == "\\Clips"
          and u.menu() is None and u.screen() == 8, (u.calls, u.folder()))
    u.ms += 500
    u.steps(2)
    loading = u.lines()
    u.busy, u.waits = 0, {(CLIP, 0x33)}                      # read: the pad fades out, then gets its file
    u.steps(4)
    loading = (loading, u.lines(), u.screen())
    u.waits = set()
    u.end(OK, "Acid 1.clip")
    check("read slowly it says so, on the browser until the pad has its new file; then the pad's Waveform screen, as after a "
          "WAV, and no message", loading == (["Loading..."], ["Loading..."], 8) and u.screen() == 6 and u.lines() is None, (loading, u.screen(), u.lines()))

    # ---- the answers, from the Record page
    seen = []

    def load_ends(status, name="", more=0, ret=WAIT):
        u.record(3, 3)
        clip(u)
        u.pick("Acid 1.clip")
        u.ret = ret
        u.head(4, 3)
        u.ret = WAIT
        if ret == WAIT:
            u.end(status, name, more)
        seen.append(u.drawn())
        return u.screen(), u.lines()

    got = load_ends(NOWAV, "\\Kits\\old\\loop003.wav")
    check("a WAV that is not on the card: back on the empty pad's Record page, with the words asked for",
          got == (4, ["Impossible to load", "loop003.wav file:", "file not found on device"]), got)
    u.steps(4)
    drawn = u.passes[0]
    u.ms += 4800
    u.steps(1)
    still = u.lines()
    u.ms += 300
    u.steps(4)
    check("...for 5 s; the view's layer is not drawn again for it, nor when it goes", still is not None and u.lines() is None
          and u.passes[0] == drawn, (still, u.lines(), u.passes[0] - drawn))
    long20, long40, long99 = "A quite long name.wav", "Another-very-long-sample-name-0123456789.wav", "x" * 90 + "-end.wav"
    texts = [load_ends(NOWAV, "\\K\\" + n, more=k) for n, k in ((long20, 0), (long40, 0), (long99, 7), ("d" * 251 + ".wav", 1))]
    whole = lambda t: "".join(t[1][1:t[1].index("file not found on device")])
    check("...a longer name whole: on two lines, cut at a blank if there is one; past that on as many small ones as it "
          "takes; a Multisample's first one and how many more",
          all(t[0] == 4 for t in texts) and texts[0][1][1:3] == ["A quite long name.wav", "file:"]
          and [whole(t) for t in texts] == [long20 + "file:", long40 + " file:", long99 + " file:", "d" * 251 + ".wav file:"]
          and [t[1][-1] for t in texts[2:]] == ["+ 7 more", "+ 1 more"] and texts[1][1][-1] == "file not found on device", texts)
    want = {BAD: ["Not a valid .clip", "file"], ROOM: ["Not enough free memory"], CARD: ["Not loaded: card error"],
            ZONES: ["Too many Multisample files"], BUSY: ["Busy, try again"]}
    got = {s: load_ends(s, "Acid 1.clip") for s in want}
    check("every other failure: its words, on the browser, for another choice", got == {s: (8, t) for s, t in want.items()}, got)
    got = {s: load_ends(s, ret=s) for s in (BUSY, ROOM, CARD)}
    check("...refused at once: the same", got == {s: (8, want[s]) for s in got}, got)
    check("...each one drawn, on the Record page as on the browser", len(seen) == 13 and all(seen), seen)
    u.ms += 1700
    u.steps(1)
    still = u.lines()
    u.ms += 400
    u.steps(2)
    check("...for 2 s", still is not None and u.lines() is None, (still, u.lines()))

    # ---- a full pad: its Mode lists
    wav_on(u, 0, 0, "My.old.kit.wav")
    u.steps(80)                                              # (stock draws the waveform slice by slice)
    glass = u.glass()
    u.tap(60, 201, 3)                                        # the waveform button: the Mode list
    pop = u.gui + WAVE + 0x23FC
    nine = [(u.label(k), u.rect(k)) for k in u.kids(pop)]
    halves = {n: r for n, r in nine if n in ("SAVE", "LOAD")}
    wt = dict(nine)["Wavetable"]
    check("the Waveform screen's Mode list: the nine modes as they were, SAVE and LOAD, two halves under Wavetable",
          len(nine) == 11 and u.r32(pop + 0x12F4) == 9 and halves == {
              "SAVE": (wt[0], wt[1] - 35, 69, wt[3]), "LOAD": (wt[0] + 71, wt[1] - 35, 69, wt[3])}, nine)
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHH12x", 0x66, 0, 0x080CFBA4, 0, 0))
    u.tcall(0x080AED32, u.gui + WAVE, SCRATCH + 0x700)       # the view refreshed under the list: stock fills it again
    u.on(pop + 0x34 + 10 * 0xA0, 10)
    check("LOAD there, the list just filled again by stock: the browser on .clip files, where it was left",
          u.screen() == 8 and u.folder() == "\\Clips" and u.chosen() == "Acid 1.clip", (u.screen(), u.folder(), u.chosen()))
    u.head(0)
    u.steps(80)
    check("\"<-\": back on the Waveform screen, the list closed, the picture as before it", u.screen() == 6
          and u.r8(pop + 0x30) and u.glass() == glass, u.screen())
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 10 * 0xA0, 10)
    u.head(4, 3)
    u.end(NOWAV, "\\gone.wav")
    miss = (u.screen(), u.lines())
    u.steps(80)
    passes = list(u.passes)
    u.steps(6)
    idle = [a - b for a, b in zip(u.passes, passes)]
    u.tap(20, 20, 2)
    check("a missing WAV from there: that screen, its message; a tap anywhere takes it away, the picture as before to the "
          "last pixel; while it is up the view's layer is not drawn", miss == (6, [
              "Impossible to load", "gone.wav file:", "file not found on device"]) and u.lines() is None
          and u.glass() == glass and idle[0] == 0, (miss, u.lines(), idle))
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 10 * 0xA0, 10)
    u.head(4, 3)
    u.end(OK)
    check("loaded from there: that screen", u.screen() == 6 and u.lines() is None, u.screen())

    # ---- SAVE
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 9 * 0xA0)
    text = lambda: u.cstr(u.kb + 0x31, 40)
    shown = (u.screen(), text())
    n = len(u.calls)
    u.tap(30, 201, 4)                                        # Cancel
    cancelled = (u.screen(), len(u.calls) - n)
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 9 * 0xA0)
    u.tap(285, 201, 3)                                       # Enter
    check("SAVE: the keyboard on the WAV's name, less its ending, blanks for its other dots; Cancel: nothing; Enter: one "
          "sl_save that asks if the name is taken, into the folder last used, back on the screen", shown == (0x10, "My old kit") and cancelled == (6, 0)
          and u.calls[n:] == [("save", CLIP, 0, "\\Clips", "My old kit", ASK)] and u.screen() == 6, (shown, cancelled, u.calls[n:]))
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 9 * 0xA0, 3)
    busy = (u.screen(), u.lines())
    u.end(OK, "My old kit 2.clip")
    saved = u.lines()
    u.ms += 2100
    u.steps(2)
    check("another SAVE meanwhile: \"Busy, try again\"; saved: the name the file got, for 2 s", busy == (6, ["Busy, try again"])
          and saved == ["Saved: My old kit 2.clip"] and u.lines() is None, (busy, saved, u.lines()))

    def save_ends(status, name="", ret=WAIT):
        u.tap(60, 201, 3)
        u.on(pop + 0x34 + 9 * 0xA0)
        u.ret = ret
        u.tap(285, 201, 3)
        u.ret = WAIT
        if ret == WAIT:
            u.end(status, name)
        got = (u.screen(), u.lines())
        u.tap(300, 5, 3)
        return got
    want = {OK: ["Saved: Kick.clip"], ROOM: ["Not enough free memory"], CARD: ["Not saved: card error"],
            FULL: ["Not saved: card full"], BUSY: ["Busy, try again"]}
    got = {s: save_ends(s, "Kick.clip") for s in want}
    now = {s: save_ends(s, ret=s) for s in (ROOM, CARD, BUSY)}
    check("every end of a SAVE: its words, on the screen it was asked from", got == {s: (6, t) for s, t in want.items()}
          and now == {s: (6, want[s]) for s in now}, (got, now))
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 9 * 0xA0)
    n = len(u.calls)
    u.key(7)                                                 # BACK: the Pads screen
    left = u.screen()
    u.record(3, 3), u.on(u.gui + REC + 0x97C, 10)            # the keyboard's next use is not that SAVE's
    u.pick("loop001.wav"), u.take(), u.head(2), u.tap(270, 144)
    u.uc.mem_write(SCRATCH + 0x7C0, b"loop9\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.tap(285, 201, 10)
    after = [x for x in u.take() if x[0] == "rename"]
    u.pad(0, 0)
    wav = u.gui + BROWSER + 0xAC8
    u.uc.mem_write(wav, b"\1")                               # a WAV's Rename left the same way
    u.goto(6)
    u.tap(60, 201, 3)
    u.on(pop + 0x34 + 9 * 0xA0)
    flag = u.r8(wav)
    u.tap(285, 201, 3)
    u.end(OK, "a.clip")
    check("the keyboard left by a key of the unit: no SAVE, then or at a WAV's Rename next; a WAV's Rename left so before it does not take a SAVE's text "
          "for its own", left != 0x10 and after == [("rename", "loop001.wav", "loop9.wav")] and len(u.calls) == n + 1 and flag == 0 and not [x for x in u.take() if x[0] == "rename"],
          (left, after, u.calls[n:], flag))

    # ---- the proposed names
    def proposed(view_pop, on_screen):
        u.goto(on_screen)
        u.tap(60, 201, 3)
        u.on(view_pop + 0x34 + 9 * 0xA0)
        t = text()
        u.tap(30, 201, 4)
        return t, u.screen()
    edit = u.gui + PADEDIT + 0xE3BC
    names = {}
    u.pad(1, 0)
    u.s.setting(u.store(1, 0), P_OSC, 3)
    names["osc"] = proposed(pop, 6)
    u.pad(1, 1)
    u.s.setting(u.store(1, 1), P_WT, 2)
    names["wt"] = proposed(pop, 6)
    u.pad(0, 0)
    names["edit"] = proposed(edit, 0x18)
    u.uc.mem_write(SCRATCH + 0x7F0, b"Fat one\0")
    u.s.call(e.sym["name_set"], u.store(0, 0), SCRATCH + 0x7F0)
    names["named"] = proposed(edit, 0x1A)
    u.uc.mem_write(SCRATCH + 0x7F0, b"\0")
    u.s.call(e.sym["name_set"], u.store(0, 0), SCRATCH + 0x7F0)
    shape = u.cstr(u.s.call(e.sym["chop_rows_label"], u.store(1, 0))[1])
    table = u.cstr(u.s.call(e.sym["chop_rows_label"], u.store(1, 1))[1])
    u.pad(2, 3)
    names["empty"] = proposed(edit, 0x18)
    check("the proposed name: an Oscillator's Shape, a Wavetable's table, the pad's own name before its sample's, else its "
          "number; the pad's editing pages have the same list, and get their screen back",
          names == {"osc": (shape[:31], 6), "wt": (table[:31], 6), "edit": ("My old kit", 0x18), "named": ("Fat one", 0x1A),
                    "empty": ("Pad 12", 0x18)} and shape and table, (names, shape, table))

    # ---- the roll's SAVE, in the five kinds of sequence
    got = []
    ed = u.gui + 0x45E40                                     # (found below: the view that is up)
    for col, (mode, euclid) in enumerate(((0, 0), (1, 0), (0, 1), (3, 0))):
        st = u.seqstore(1, col)
        u.s.setting(st, P_SEQMODE, mode)
        u.s.setting(st, P_EUCLID, euclid)
    st = u.seqstore(2, 0)
    u.s.setting(st, P_SEQMODE, 2)
    for row, col in ((1, 0), (1, 1), (1, 2), (1, 3), (2, 0)):
        u.seq(row, col)
        u.goto(2)
        u.goto(0x12)
        ed = u.view()
        rolls = ed + 0xE2D0
        u.on(ed + 0xE230, 3)
        ks = {u.label(k): u.rect(k) for k in u.kids(rolls)}
        n, modes = len(u.calls), u.r32(rolls + 0x12F4)       # (SAVE is no mode: never the one highlighted)
        u.on(rolls + 0x34 + 5 * 0xA0)
        t = (u.screen(), text(), u.r8(ed + 0xE230 + 0x96), u.r8(rolls + 0x30), modes)
        u.tap(285, 201, 3)
        c = u.calls[n:]
        u.end(OK, "s.seq")
        got.append((list(ks), ks.get("SAVE"), ks.get("MIDI"), t, c, u.screen()))
        u.tap(300, 5, 2)
    ok = all(g[0] == ["PADS", "KEYS", "EUCLID", "MOD", "MIDI", "SAVE"] and g[1] == (g[2][0], g[2][1] - 44, g[2][2], g[2][3])
             and g[3] == (0x10, f"Seq {5 + i}", 0, 1, 5) and g[4] == [("save", SEQ, 0x110 + (i if i < 4 else 16), "\\Sequences",
                                                                   f"Seq {5 + i}", ASK)] and g[5] == 0x12
             for i, g in enumerate(got))
    check("the roll's mode list: SAVE under MIDI; PADS, KEYS, EUCLID, MOD and MIDI sequences are saved from it, into "
          "\\Sequences, and the roll is back", ok, got)

    # ---- the Sequence Grid
    u.goto(0x2C)
    first = [u.label(u.gui + GRID + 0x3D5C + o) for o in (0x214, 0xD4, 0x174, 0x34)]
    u.on(u.gui + GRID + 0x34 + 2 * 0x680 + 1 * 0x1A0)         # a cell chosen
    u.on(u.gui + GRID_LOAD, 10)
    check("the grid's LOAD, from its very first showing: the browser on .seq files, with the .clip files' folder left alone",
          first == ["SAVE", "LOAD", "UNDO", "OFF"] and u.screen() == 8 and u.folder() == "\\Sequences"
          and u.names() == ["\\Euclid", "Bassline.seq", "Hats 5-8.seq", "Seq 3.seq"], (first, u.screen(), u.folder(), u.names()))
    u.pick("Hats 5-8.seq")
    u.head(4, 3)
    u.end(OK)
    u.steps(8)
    glass, there = u.glass(), u.screen()
    u.on(u.gui + GRID_LOAD, 10)
    back = (u.folder(), u.chosen())
    u.head(4, 3)
    c = u.calls[-1]
    u.busy, u.waits = 0, {(SEQ, 0x121)}                      # read; it waits for the loop's start
    u.steps(4)
    p0 = list(u.passes)
    waiting = u.glass()
    u.steps(12)
    p1 = list(u.passes)
    diff = [i for i in range(W * H) if waiting[i] != glass[i]]
    cell = u.rect(u.gui + GRID + 0x34 + 2 * 0x680 + 1 * 0x1A0)
    box = (min(i % W for i in diff), min(i // W for i in diff), max(i % W for i in diff), max(i // W for i in diff)) if diff else 0
    row0 = H - cell[1] - cell[3]                             # the glass's rows run down
    inside = box and cell[0] + 2 < box[0] and box[2] < cell[0] + cell[2] - 3 and (
        (row0 + 2 < box[1] and box[3] < row0 + cell[3] - 2) or (cell[1] + 2 < box[1] and box[3] < cell[1] + cell[3] - 2))
    check("stopped, loaded at once: the grid, no message; LOAD again: where it was left", there == 0x2C
          and back == ("\\Sequences", "Hats 5-8.seq"), (there, back))
    check("a .seq that waits: the Sequence Grid at once, WAITING on its own cell, clear of the cell's edge; nothing is drawn "
          "again while it waits", c == ("load", SEQ, 0x121, "\\Sequences\\Hats 5-8.seq") and u.screen() == 0x2C and inside
          and p0 == p1 and u.lines() is None, (c, u.screen(), box, cell, p0, p1, u.lines()))
    n = len(u.calls)
    u.on(u.gui + GRID_LOAD, 3)
    second = (u.screen(), u.lines(), len(u.calls) - n)
    u.tap(160, 110, 2)                                       # on the message: not on the cells under it
    second += (u.lines(),)
    u.waits = set()
    p0 = list(u.passes)
    u.done.append((SEQ, LOAD, OK, 0x121, 0, "Hats 5-8.seq"))
    u.steps(4)
    gone = [a - b for a, b in zip(u.passes, p0)]
    u.steps(4)
    after = u.glass()
    check("a second LOAD meanwhile: refused on the grid, a tap on the message only takes it away; started: the cell as before to the last pixel, one redraw, no "
          "message", second == (0x2C, ["A sequence already waits"], 0, None) and gone == [1, 1] and u.lines() is None
          and after == glass, (second, gone, u.lines(), sum(a != b for a, b in zip(after, glass))))
    check("...and the overlay's vtable is stock's again", u.r32(u.gui + GRID + 0x1B08 + 2 * 0x610 + 0x184) == 0x080F1698)
    u.on(u.gui + GRID_LOAD, 10)
    u.head(4, 3)
    u.waits = {(SEQ, 0x121)}
    u.busy = 0
    u.steps(4)
    u.waits = set()
    u.done.append((SEQ, LOAD, BUSY, 0x121, 0, ""))           # a project load took it away
    u.steps(4)
    check("a waiting one that a project load takes away: the mark goes, nothing is said", u.lines() is None
          and u.r32(u.gui + GRID + 0x1B08 + 2 * 0x610 + 0x184) == 0x080F1698, u.lines())

    # ---- the folders, the root, Rename, Delete, no slot left
    u.on(u.gui + GRID_LOAD, 10)
    u.pick("Seq 3.seq")
    u.take()
    u.head(2)
    u.tap(270, 144)                                          # Rename (the menu's right column)
    shown = (u.screen(), text())
    u.uc.mem_write(SCRATCH + 0x7C0, b"Bassline\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.tap(285, 201, 10)
    ren = u.take()
    u.head(0)
    check("Rename: the name without its ending; a taken one gets \" 2\", the ending stays; \"<-\" after it still goes to the "
          "screen the browser came from", shown == (0x10, "Seq 3") and ren == [
              ("rename", "\\Sequences\\Seq 3.seq", "\\Sequences\\Bassline 2.seq")] and u.screen() == 0x2C, (shown, ren, u.screen()))
    u.goto(6), u.tap(60, 201, 3)
    u.pad(0, 0)
    u.on(pop + 0x34 + 10 * 0xA0, 10)
    u.pick("My.old.kit.clip")
    u.take()
    ren = []
    for typed, end in ((None, 285), ("My.new", 285), ("other", 30)):
        u.head(2)
        u.tap(270, 144)
        ren.append(text())
        if typed:
            u.uc.mem_write(SCRATCH + 0x7C0, typed.encode() + b"\0")
            u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
        u.tap(end, 201, 10)
        ren.append(u.take())
    check("...cut at the last dot; unchanged or cancelled: nothing; dots typed stay", ren == [
        "My.old.kit", [], "My.old.kit", [("rename", "\\Clips\\My.old.kit.clip", "\\Clips\\My.new.clip")], "My.new", []], ren)
    u.pick("Acid 2.clip")
    u.head(2)
    u.tap(270, 100)                                          # Delete, then the box's yes
    asked, yes = u.take(), u.bv + 0x20E0
    u.on(next(k for k in u.kids(yes) if u.r32(k + 0x14) == 0x125), 10)
    check("Delete: stock's box, then the file whole with its folder", not asked and u.take() == [("delete", "\\Clips\\Acid 2.clip")]
          and u.screen() == 8, (asked, [(u.label(k), hex(u.r32(k + 0x14))) for k in u.kids(yes)]))
    u.head(0)
    keep = u.tree.pop("clips")
    u.tree["clips"] = []
    u.tap(60, 201, 3), u.on(pop + 0x34 + 10 * 0xA0, 14)
    root = (u.folder(), u.names())
    u.head(0)
    u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.tap(285, 201, 3)
    kept = u.calls[-1]
    u.end(OK, "My old kit.clip"), u.tap(300, 5, 2)
    u.tap(60, 201, 3), u.on(pop + 0x34 + 10 * 0xA0, 14)
    u.pick("\\Kicks"), u.head(4), u.head(0)
    u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.tap(285, 201, 3)
    chosen = u.calls[-1]
    u.end(OK, "My old kit.clip"), u.tap(300, 5, 2)
    # every button on an empty list of the root (no card), then the card is back
    tree, u.tree = u.tree, {}
    u.goto(6), u.tap(60, 201, 3), u.on(pop + 0x34 + 10 * 0xA0, 14)      # (\\Kicks, then the root)
    none = (u.folder(), u.names())
    for k in (4, 2, 2, 1):
        u.head(k, 4)
    u.head(0)
    u.tree = tree
    u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.tap(285, 201, 3)
    empty = u.calls[-1]
    u.end(OK, "My old kit.clip"), u.tap(300, 5, 2)
    check("no card: every button on the root's empty list chooses nothing, SAVE goes where the last one went", none == ("", [])
          and empty[:1] + empty[3:4] == ("save", "\\Kicks"), (none, empty))
    u.tree["kicks"], kicks = [], u.tree["kicks"]             # the folder empty, a file of the root renamed
    u.tap(60, 201, 3), u.on(pop + 0x34 + 10 * 0xA0, 14)
    u.pick("loose.clip"), u.take(), u.head(2), u.tap(270, 144)
    u.uc.mem_write(SCRATCH + 0x7C0, b"tight\0")
    u.tcall(0x080C42AC, u.kb, SCRATCH + 0x7C0)
    u.tap(285, 201, 10)
    ren = (u.take(), u.folder(), u.chosen())
    u.head(0)
    u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.tap(285, 201, 3)
    used = u.calls[-1]
    u.end(OK, "My old kit.clip"), u.tap(300, 5, 2)
    u.tree["kicks"] = kicks
    check("... but a file of the root that is used there makes it the folder", ren == ([("rename", "loose.clip", "tight.clip")], "", "tight.clip")
          and used[3] == "", (ren, used))
    u.tree["clips"] = keep
    check("\\Clips gone: the root instead; left like that, SAVE still goes to \\Clips; a folder opened there is the one it "
          "goes to then", root == ("", ["\\Clips", "\\Kicks", "\\Sequences", "loose.clip"]) and kept[3] == "\\Clips"
          and chosen[3] == "\\Kicks", (root, kept, chosen))
    e.stubs[SLOTS] = lambda: e.ret(0)                        # no sample slot left
    u.record(3, 3), clip(u)
    full = (u.r8(u.bv + 0x3B4 + 0x30), u.r8(u.bv + 0x674 + 0x30), u.r8(load + 0x9C))
    u.goto(0x2C), u.on(u.gui + GRID_LOAD, 10)
    full2 = (u.r8(u.bv + 0x3B4 + 0x30), u.r8(u.bv + 0x674 + 0x30), u.r8(load + 0x9C))
    u.record(3, 3), u.on(u.gui + REC + 0x97C, 10)
    wavs = (u.r8(u.bv + 0x3B4 + 0x30), u.r8(u.bv + 0x674 + 0x30), u.r8(load + 0x9C))
    check("no sample slot left: .clip and .seq files are listed all the same, WAVs refused as stock refuses them",
          full == full2 == (0, 1, 1) and wavs == (1, 0, 0), (full, full2, wavs))

    # ---- a message and the screens
    del e.stubs[SLOTS]
    u.uc.ctl_flush_tb()
    u.pad(0, 0), u.goto(6)
    u.tap(60, 201, 3), u.on(pop + 0x34 + 9 * 0xA0), u.tap(285, 201, 3)
    u.fingers = [(0, 300, 5)]                                # a finger already down when the message comes
    u.steps(2)
    u.end(OK, "Held.clip")
    held = u.lines()
    u.fingers = []
    u.steps(2)
    up = u.lines()
    u.goto(2)
    moved = u.lines()
    u.goto(6)
    check("a finger that was down before the message does not take it away; another screen does, for good",
          held == up == ["Saved: Held.clip"] and moved is None and u.lines() is None, (held, up, moved, u.lines()))
    check("no crash or wild access in any of it", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
    print(f"\n{fails} failure(s)  [{time.time() - t0:.0f} s]")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
