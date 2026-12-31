"""The sample browser's tap to load (src/files/touchload.c, bank 2; installed from padcol_draw.c's once-a-frame hook).

Run real, the whole firmware under Unicorn (fwrig.Sim), once with bank 2 live and once with it erased (BBEXTRA.BIN never
written). A card with folders is served to stock's own listing (FatFs's f_opendir / f_findfirst / f_findnext answered
from a tree here; everything above them is stock's: the disk task's file command, the sorted list at 0x2401f7f4, the
browser's message 0x69). The browser is opened as a user opens it: INFO on an empty pad (the Record screen), then its
Load button. Fingers come in through the GUI's own touch read (FUN_08042548 answered with the points, the struct it
fills), so every touch runs stock's touch pass (FUN_0808b050: target search, down / move / up by widget id) on whole GUI
frames. The knob is the browser's own message 0x32. What a tap does is watched at stock's functions: the view's notify
FUN_080b3194 (Load's message: kind 2, id 0x13), the sample load FUN_080a0ac8 (path, pad) and the folder request
FUN_08097b98 (path).
Checked: the view's vtable is ours with bank 2 live and stock's without; a tap on a folder opens it and on a file loads
it, through Load's own message, with the same calls as the knob and Load; the first and last visible rows after
scrolling, a long name and the tapped row becoming the selection; drags (9 px and more, and a long drag through a
folder of 220 files) never load; a tap of 8 px still does; empty rows (past the last entry, before the first) and the
space below the list do nothing; a second finger on the list cancels; after a folder opens, touch is ignored until every
finger is up; the File menu up: nothing; an unreadable file: the same calls and outcome as Load; knob, Load, Play and BACK
(and Load / Play pressed by touch) as without bank 2. Bank 2 erased: a tap does nothing at all, as stock.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwrig
from emu import RET

APP, SCRATCH = fwrig.APP, fwrig.SCRATCH
GUI_PTR, BROWSER, BROWSER_VT, REC = 0x24002E6C, 0x13CB8, 0x080F0E10, 0x3010
V_LOAD_REC = 0x97C                              # the Record view's Load button
LIST = 0x2401F7F4                               # the browser's file list: count, ..., +0xc the names
NOTIFY, LOAD_SAMPLE, OPEN_DIR, TOUCH_READ = 0x080B3194, 0x080A0AC8, 0x08097B98, 0x08042548
F_OPENDIR, F_FINDFIRST, F_FINDNEXT, F_CLOSEDIR = 0x080870F6, 0x0808722E, 0x080871F0, 0x0808718C
LONG = "a_very_long_sample_name_that_is_cut_short_on_the_screen_0123456789.wav"
TREE = {"": ["\\Big", "\\Kicks", "\\Snares", LONG, "broken.wav"] + [f"loop{i:03d}.wav" for i in range(12)],
        "kicks": [f"kick{i:03d}.wav" for i in range(5)], "snares": [],
        "big": [f"big{i:03d}.wav" for i in range(220)]}
WAV = fwrig.wav16(4800)
FILES = {n: WAV for k, v in TREE.items() for n in v if not n.startswith("\\") and n != "broken.wav"}
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


class Unit:
    def __init__(self, b2live):
        self.s = s = fwrig.Sim(fwrig.IMAGE, b2live, files=dict(FILES))
        assert s.ok, s.b.crashes
        s.settle(5)
        self.e, self.uc = e, uc = s.e, s.uc
        self.gui = e.r32(GUI_PTR) & 0xFFFFFFFF
        self.bv = self.gui + BROWSER
        self.fingers, self.it, self.dirs = [], {}, []
        self.events = []
        e.stubs[F_OPENDIR] = lambda: e.ret(0)                       # a card in the slot
        e.stubs[F_FINDFIRST], e.stubs[F_FINDNEXT], e.stubs[F_CLOSEDIR] = self.first, self.next, lambda: e.ret(0)
        e.stubs[TOUCH_READ] = self.touch_read
        uc.hook_add(UC_HOOK_CODE, self._notify, begin=NOTIFY, end=NOTIFY)
        uc.hook_add(UC_HOOK_CODE, self._load, begin=LOAD_SAMPLE, end=LOAD_SAMPLE)
        uc.hook_add(UC_HOOK_CODE, self._opendir, begin=OPEN_DIR, end=OPEN_DIR)
        self.steps(4)

    # ---- the card's folders, as FatFs would list them ----
    def put(self, fno, name):
        d = name.startswith("\\")
        self.uc.mem_write(fno, bytes(0x1A) + (name[1:] if d else name).encode() + b"\0")
        self.uc.mem_write(fno + 0xC, bytes([0x10 if d else 0x20]))

    def first(self):
        e = self.e
        dp, fno = e.arg(0), e.arg(1)
        path = bytes(self.uc.mem_read(e.arg(2), 256)).split(b"\0")[0].decode()
        pat = bytes(self.uc.mem_read(e.arg(3), 16)).split(b"\0")[0].decode()
        key = path.replace("\\", "/").strip("/").split("/")[-1].lower()
        dirs = pat == "*"
        self.it[dp] = [x for x in TREE.get(key, []) if x.startswith("\\") == dirs and (dirs or x.endswith(".wav"))]
        self.next_(dp, fno)

    def next_(self, dp, fno):
        l = self.it.get(dp, [])
        if l:
            self.put(fno, l.pop(0))
        else:
            self.uc.mem_write(fno + 0x1A, b"\0")
        self.e.ret(0)

    def next(self):
        self.next_(self.e.arg(0), self.e.arg(1))

    # ---- fingers: the struct FUN_08042548 fills (count; per finger x, y at +4 / +6, id at +8, 12 bytes) ----
    def touch_read(self):
        buf = self.e.arg(1)
        b = struct.pack("<H2x", len(self.fingers))
        for fid, x, y in self.fingers:
            b += struct.pack("<hhB7x", x, y, fid)
        self.uc.mem_write(buf, b)
        self.e.ret(1)

    def frame(self, *fingers, n=1):
        self.fingers = list(fingers)
        self.steps(n)

    def tap(self, x, y, fid=0, path=()):
        """down at (x, y), through the points of path, up"""
        self.frame((fid, x, y))
        for px, py in path:
            self.frame((fid, px, py))
        self.frame(n=8)

    # ---- what the firmware did ----
    def _notify(self, uc, a, sz, d):
        m = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 16))
        kind, ident = struct.unpack_from("<H", m)[0], struct.unpack_from("<H", m, 12)[0]
        if kind == 2:
            self.events.append(("notify", hex(ident)))

    def _load(self, uc, a, sz, d):
        path = bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 256)).split(b"\0")[0].decode()
        pad = struct.unpack("<H", uc.mem_read(uc.reg_read(UC_ARM_REG_R2) + 4, 2))[0]
        self.events.append(("load", path, hex(pad)))

    def _opendir(self, uc, a, sz, d):
        self.events.append(("dir", bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 256)).split(b"\0")[0].decode()))

    def take(self):
        ev, self.events = self.events, []
        return ev

    # ---- the GUI task ----
    def tcall(self, fn, *args):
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

    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def screen(self):
        return self.e.r8(APP + 0x8CA4)

    def open_browser(self, row, col):
        """INFO on an empty pad (the Record screen), then its Load button: the browser, listed"""
        self.fingers = []
        self.tcall(0x0809EAEC, APP, 2, 0, 0)
        self.steps()
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, row << 4 | col))
        self.uc.mem_write(SCRATCH + 0x700, struct.pack("<H22x", 0xC))
        self.tcall(0x080A2E60, APP, SCRATCH + 0x700)
        self.steps()
        assert self.screen() == 4, ("not the Record screen", row, col, self.screen())
        btn = self.gui + REC + V_LOAD_REC
        self.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        self.tcall(0x080A3834, btn, SCRATCH + 0x800, 0)
        self.steps(2)
        self.tcall(0x080A3898, btn, SCRATCH + 0x800, 0)
        self.steps(12)
        assert self.screen() == 8, self.screen()
        self.take()

    def path(self):
        return bytes(self.uc.mem_read(self.bv + 0xACA, 256)).split(b"\0")[0].decode()

    def to_root(self):
        """the "^" button (id 0x55, x 64..127 of the header row), by touch, until the browser shows the card's top"""
        for _ in range(4):
            if not self.path():
                break
            self.tap(95, 201)
            self.steps(8)
        self.take()
        return self.path()

    def knob(self, items):
        """the browser's encoder message (0x32; 200 counts an entry), as the GUI posts it to the view"""
        self.uc.mem_write(SCRATCH + 0x900, struct.pack("<HHIHHIhH4x", 0x32, 0, 0x080CFBA4, 0, 0, 0, items * 200, 0))
        self.tcall(0x080AED32, self.bv, SCRATCH + 0x900)
        self.steps(2)

    def back(self):
        self.uc.mem_write(SCRATCH + 0x700, struct.pack("<H22x", 7))
        self.tcall(0x080A2E60, APP, SCRATCH + 0x700)
        self.steps(4)
        return self.screen()

    def sel(self):
        return self.e.r32(self.bv + 0x6E8), self.e.r32(self.bv + 0x6E0)

    def names(self):
        n, arr = self.e.r32(LIST) & 0xFFFFFFFF, self.e.r32(LIST + 0xC) & 0xFFFFFFFF
        return [bytes(self.uc.mem_read(self.e.r32(arr + 4 * i) & 0xFFFFFFFF, 256)).split(b"\0")[0].decode()
                for i in range(n)]

    def rows(self):
        return [bytes(self.uc.mem_read(self.bv + 0x3B4 + r * 0x58 + 0x31, 32)).split(b"\0")[0].decode()
                for r in range(7)]

    def pad(self, row, col):
        """the pad's record (APP + 0x8a88, row * 0x78 + col * 0x18: what FUN_080a0ac8 resets and the engine fills)"""
        return bytes(self.uc.mem_read(APP + 0x8A88 + row * 0x78 + col * 0x18, 0x18))

    def vt(self):
        return self.e.r32(self.bv) & 0xFFFFFFFF


def ry(r):
    """the middle of row r (0 = top): the labels are 20 px high from y 130 - 20 r"""
    return 140 - 20 * r


def flows(u):
    """everything a user does here; -> what the firmware did at each step"""
    o = {}
    u.open_browser(0, 3)
    names = u.names()
    o["names"] = names
    o["rows0"] = u.rows()
    o["sel0"] = u.sel()
    # a tap on the row under the selection (entry 1: a folder); empty rows above the first entry
    u.tap(160, ry(0))
    u.tap(160, ry(2))
    o["empty_above"] = (u.take(), u.sel(), u.screen())
    u.tap(160, 5)                                          # under the last row (y 0..9)
    u.tap(160, 170)                                        # the title (y 162..181): no widget takes it
    o["outside"] = (u.take(), u.sel(), u.screen())
    # a drag of 9 px, and of 30 px, starting on a folder
    u.tap(160, ry(4), path=[(160, ry(4) - 9)])
    u.tap(160, ry(4), path=[(160 + 5, ry(4) - 5), (160 + 30, ry(4) - 20)])
    o["drag"] = (u.take(), u.sel(), u.screen())
    # a second finger on the list while the first is down: neither loads
    u.frame((0, 160, ry(4)))
    u.frame((0, 160, ry(4)), (1, 100, ry(5)))
    u.frame((1, 100, ry(5)))
    u.frame(n=8)
    o["two"] = (u.take(), u.sel(), u.screen())
    # the File menu up (File: touch at its button), then a row: nothing; File again closes it
    u.tap(128 + 31, 201)
    menu_up = u.e.r8(u.bv + 0xDD0 + 0x30) == 0
    u.tap(30, ry(4))                                       # left of the menu's buttons (x 72..316), on row 4
    o["menu"] = (menu_up, [x for x in u.take() if x[0] != "notify" or x[1] != "0x127"], u.sel())
    u.tap(128 + 31, 201)
    o["menu_closed"] = u.e.r8(u.bv + 0xDD0 + 0x30) == 1
    u.take()
    # a tap 8 px from where it went down, on row 4 (entry sel + 1: \Kicks), with another finger resting on the title
    i_kicks = names.index("\\Kicks")
    u.knob(i_kicks - 1 - u.sel()[0])
    o["before_kicks"] = (u.sel(), u.rows())
    u.frame((3, 160, 170))                                 # finger 3 rests on the title (nothing takes it)
    u.frame((3, 160, 170), (0, 150, ry(4)))
    u.frame((3, 160, 170), (0, 150 + 8, ry(4)))
    u.frame((3, 160, 170))
    u.steps(12)
    o["kicks"] = (u.take(), u.sel(), u.rows(), u.screen())
    # finger 3 still down: a tap on the new list is ignored until every finger is up
    u.frame((3, 160, 170), (0, 160, ry(3)))
    u.frame((3, 160, 170))
    u.steps(6)
    o["locked"] = (u.take(), u.sel(), u.screen())
    u.frame(n=2)                                           # all up
    # the first and last visible rows after scrolling (knob), then the tapped entry is the selection
    u.tap(160, ry(3))                                      # kick000 (row 3, the selection): loads onto pad (0, 3)
    u.steps(10)
    o["kick0"] = (u.take(), u.screen())
    return o


def flows_more(u):
    o = {}
    # knob, Play and Load (by touch) and BACK first, from the card's top: both runs are in the same state here
    u.open_browser(0, 2)
    o["root"] = u.to_root()
    names = u.names()
    u.knob(8 - u.sel()[0])                                 # entry 8 selected: rows show 5..11
    o["rows8"] = (u.sel(), u.rows())
    u.knob(3)
    o["knob"] = (u.sel(), u.rows())
    u.tap(192 + 31, 201)                                   # Play
    u.steps(4)
    o["play"] = (u.take(), u.screen())
    u.tap(192 + 31, 201)                                   # Play again: off
    u.steps(4)
    o["play_off"] = (u.take(), u.screen())
    u.tap(256 + 31, 201)                                   # Load
    u.steps(10)
    o["load_btn"] = (u.take(), u.screen(), names[11])
    u.open_browser(2, 0)
    o["back"] = (u.back(), u.take())
    # the first and last visible rows after scrolling
    u.open_browser(0, 1)
    u.knob(8 - u.sel()[0])
    u.tap(160, ry(0))                                      # the first visible row: entry 5
    u.steps(10)
    o["first_row"] = (u.take(), u.screen(), names[5])
    o["first_sel"] = (u.sel()[0], u.e.r32(u.bv + 0x6DC))     # the selection, and the knob's position (FUN_080b074c)
    u.open_browser(1, 0)
    u.knob(8 - u.sel()[0])
    u.tap(160, ry(6))                                      # the last visible row: entry 11
    u.steps(10)
    o["last_row"] = (u.take(), u.screen(), names[11])
    o["pads"] = (u.pad(0, 2), u.pad(1, 0))                 # names[11] by Load (0, 2) and by a tap (1, 0)
    u.open_browser(1, 1)
    u.knob(names.index(LONG) - u.sel()[0])
    o["long_rows"] = u.rows()
    u.tap(160, ry(3))
    u.steps(10)
    o["long"] = (u.take(), u.screen())
    # an unreadable file: a tap, then (another pad) the knob and Load
    u.open_browser(1, 2)
    u.knob(names.index("broken.wav") - u.sel()[0])
    sel_b = u.sel()
    u.tap(160, ry(3))
    u.steps(20)
    o["broken_tap"] = (u.take(), u.screen(), sel_b)
    u.open_browser(1, 3)
    u.knob(names.index("broken.wav") - u.sel()[0])
    sel_b = u.sel()
    u.tap(256 + 31, 201)                                   # Load, by touch
    u.steps(20)
    o["broken_load"] = (u.take(), u.screen(), sel_b)
    # the end of the list: rows past the last entry do nothing
    u.open_browser(2, 1)
    u.knob(len(names))
    o["end"] = u.sel()
    u.tap(160, ry(4))
    u.tap(160, ry(6))
    o["past_end"] = (u.take(), u.sel(), u.screen())
    # a folder of 220 files: drags through it never load
    u.knob(names.index("\\Big") - u.sel()[0])
    u.tap(160, ry(3))
    u.steps(12)
    o["big_open"] = (u.take(), u.sel())
    for k in range(12):
        x0, y0 = 40 + 20 * k, ry(k % 7)
        path = [(x0, y0 - d) for d in range(3, 120, 6)] if k % 2 else [(x0 + d, y0) for d in range(3, 200, 9)]
        path = [(x, max(0, min(239, y))) for x, y in path]
        u.tap(x0, y0, fid=k % 3, path=path)
        u.knob(17 if k % 3 else -5)
    o["big_drag"] = ([x for x in u.take() if x[0] != "dir"], u.screen())
    # the list scrolls (knob) under a finger that does not move: its lift loads nothing
    u.frame((0, 160, ry(3)))
    u.knob(4)
    u.frame(n=8)
    u.steps(10)
    o["scroll_under"] = ([x for x in u.take() if x[0] != "dir"], u.screen())
    return o


live = Unit(True)
ours_vt = live.e.sym.get("touchload_vt")
check("bank 2 live: the browser's vtable is touchload.c's (installed by the GUI frame), stock's ctor put 0x080f0e10",
      ours_vt is not None and live.vt() == ours_vt, (hex(live.vt()), ours_vt and hex(ours_vt)))
L = flows(live)
names = L["names"]
check("the card is listed by stock (folders first, '\\' marked; no up row)",
      names[:3] == ["\\Big", "\\Kicks", "\\Snares"] and len(names) == len(TREE[""]) and not any(".." in n for n in names),
      names)
check("the middle row is the selection (entry 0), rows above it empty", L["rows0"][:4] == ["", "", "", "\\Big"]
      and L["sel0"] == (0, len(names)), (L["rows0"], L["sel0"]))
check("empty rows above the first entry: nothing", L["empty_above"] == ([], (0, len(names)), 8), L["empty_above"])
check("under the last row and the header's gaps: nothing", L["outside"] == ([], (0, len(names)), 8), L["outside"])
check("drags of 9 px and of 30 px from a folder: nothing", L["drag"] == ([], (0, len(names)), 8), L["drag"])
check("a second finger on the list: neither loads", L["two"] == ([], (0, len(names)), 8), L["two"])
check("the File menu up: a row does nothing (and File closes it again)", L["menu"][0] and L["menu"][1] == []
      and L["menu"][2] == (0, len(names)) and L["menu_closed"], L["menu"])
check("a tap that moved 8 px on \\Kicks (row 4), a finger resting elsewhere: Load's message, the folder opens, "
      "and the list is Kicks with its first entry selected",
      L["kicks"][0][:2] == [("notify", "0x13"), ("dir", "\\Kicks")] and L["kicks"][1] == (0, 5)
      and L["kicks"][2][3:] == ["kick000.wav", "kick001.wav", "kick002.wav", "kick003.wav"] and L["kicks"][3] == 8,
      L["kicks"])
check("after the folder opened, a tap while a finger is still down is ignored",
      L["locked"] == ([], (0, 5), 8), L["locked"])
check("every finger up, a tap on a file: Load's message, the file onto pad (0, 3), the Waveform screen",
      L["kick0"] == ([("notify", "0x13"), ("load", "\\Kicks\\kick000.wav", "0x3")], 6), L["kick0"])

M = flows_more(live)
check("knob to entry 8: rows show 5..11", M["root"] == "" and M["rows8"][0][0] == 8 and M["rows8"][1] == names[5:12],
      (M["root"], M["rows8"]))
check("the first visible row after scrolling loads its own file",
      M["first_row"][:2] == ([("notify", "0x13"), ("load", names[5], "0x1")], 6), M["first_row"])
check("the last visible row after scrolling loads its own file",
      M["last_row"][:2] == ([("notify", "0x13"), ("load", names[11], "0x10")], 6), M["last_row"])
check("the tapped row became the selection, and the knob goes on from it", M["first_sel"] == (5, 5), M["first_sel"])
check("the same file by a tap and by Load: the same calls, screen and pad record (but its first word: the sample slot "
      "each load takes, the next free one)", M["last_row"][0][1][1] == names[11] and M["load_btn"][0][1][1] == names[11]
      and M["last_row"][1] == M["load_btn"][1] == 6 and M["pads"][0][4:] == M["pads"][1][4:]
      and M["pads"][0][:4] != b"\xff\xff\0\0" != M["pads"][1][:4], (M["last_row"], M["load_btn"], M["pads"]))
check("a long name, cut short on the screen, loads under its whole name",
      len(M["long_rows"][3]) < len(LONG) and M["long"] == ([("notify", "0x13"), ("load", LONG, "0x11")], 6),
      (M["long_rows"][3], M["long"]))
check("an unreadable file: the tap makes the same calls as Load and ends the same way",
      M["broken_tap"][0] == [("notify", "0x13"), ("load", "broken.wav", "0x12")]
      and M["broken_load"][0] == [("notify", "0x13"), ("load", "broken.wav", "0x13")] and M["broken_tap"][2] == M["broken_load"][2]
      and M["broken_tap"][1] == M["broken_load"][1], (M["broken_tap"], M["broken_load"]))
check("past the last entry: nothing", M["end"][0] == M["end"][1] - 1
      and M["past_end"] == ([], M["end"], 8), (M["end"], M["past_end"]))
check("a folder of 220 files opens; long drags through it, the knob between, never load",
      M["big_open"][0][:2] == [("notify", "0x13"), ("dir", "\\Big")] and M["big_open"][1] == (0, 220)
      and M["big_drag"] == ([], 8), (M["big_open"], M["big_drag"]))
check("the list scrolled by the knob under a still finger: its lift loads nothing", M["scroll_under"] == ([], 8),
      M["scroll_under"])
check("no crash, bank 2 live", live.s.b.crashes == [] and live.s.b.wild == [], (live.s.b.crashes, live.s.b.wild))

# ---------------- bank 2 erased: stock ----------------
dead = Unit(False)
check("bank 2 erased: the browser keeps stock's vtable", dead.vt() == BROWSER_VT, hex(dead.vt()))
D = flows(dead)
check("...the same listing", D["names"] == names and D["rows0"] == L["rows0"], D["names"])
check("...a tap on \\Kicks or on a file does nothing (stock: no row takes a touch)",
      D["kicks"][0] == [] and D["kicks"][3] == 8 and D["kick0"] == ([], 8) and D["kicks"][1] == D["before_kicks"][0],
      (D["kicks"], D["kick0"]))
check("...empty rows, drags, two fingers, the menu: nothing, as with bank 2",
      all(D[k] == L[k] for k in ("empty_above", "outside", "drag", "two", "menu", "menu_closed")),
      [(k, D[k], L[k]) for k in ("empty_above", "outside", "drag", "two", "menu") if D[k] != L[k]])
DM = flows_more(dead)
KEEP = ("root", "rows8", "knob", "play", "play_off", "load_btn", "back", "broken_load", "end")
check("...knob, Load and Play by touch, BACK: what bank 2 live does (rows, messages, loads, screens)",
      all(DM[k] == M[k] for k in KEEP), [(k, DM[k], M[k]) for k in KEEP if DM[k] != M[k]])
check("...the Load button's own touch with bank 2 live loads as without it (same file, Waveform screen)",
      M["load_btn"] == ([("notify", "0x13"), ("load", names[11], "0x2")], 6, names[11]), M["load_btn"])
check("...taps that load with bank 2 live do nothing without it",
      DM["first_row"][0] == [] and DM["last_row"][0] == [] and DM["long"][0] == [] and DM["broken_tap"][0] == [],
      (DM["first_row"], DM["last_row"], DM["long"], DM["broken_tap"]))
check("no crash, bank 2 erased", dead.s.b.crashes == [] and dead.s.b.wild == [], (dead.s.b.crashes, dead.s.b.wild))

print("ALL PASS" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
