"""The rig of SCRIPT's screens (test_script_ui*.py): the whole firmware, noise at power-on, with real touches and
encoder turns (macrig.py's Screen), and a real card behind its own FatFs (scrloadrig.py's SlowCard): stock's listing,
its search by name, and the scripts' loader run as they do on the unit. A frame of the GUI, an audio block and a pass
of the disk task's loop take turns, a pass that waits for the card holds nothing else up. The clock is the audio
blocks'."""
import struct

import fwrig
import macrig
import page2rig as P2
import scrloadrig as L
from fwrig import APP, SCRATCH

SOURCES, AMOUNT = (0x53, 0x54), 0x52                         # the rows' settings: a pad's Source, an FX's and a macro's
LIST, ROW_COUNT, ROW_CHOSEN, ROW_ENCODER, ROW_TOP = 0x5B0, 0x9868, 0x986C, 0x9884, 0xC0
ROWS, ROW_BYTES, ROW_ID, ROW_VALUE = 0xE8, 0x328, 0x324, 0x38
VALUE_NOW, VALUE_TEXT, VALUE_COUNT, VALUE_NAMES = 0x38, 0x9C + 0x31, 0x154, 0x158
BROWSER, BROWSER_FOLDER, BROWSER_ENTRY, HIDDEN = 0x13CB8, 0xACA, 0x6E8, 0x30
ENTRIES = 0x2401F7F4                                         # stock's list of the folder: how many, .. + 0xC the names
HEAD_BACK, HEAD_UP, HEAD_FILE, HEAD_PLAY, HEAD_LOAD = range(5)   # the browser's buttons
BROWSER_HEADER, BROWSER_MENU, BROWSER_QUESTION, KEYBOARD, LABEL = 0x34, 0xDD0, 0x20E0, 0x19DE8, 0x65
CELL_TAG, SLOT_GET, MOD_CELL_REF = 0x080EAF38, 0x0809A518, 0x9E48   # stock's: what a setting has on a slot
YELLOW = 20
SIGN = 297, 5, 17, 15                                        # the warning sign, from its row's corner
SCR_PADS, SCR_BROWSER, SCR_MOD, SCR_MOD_FX, SCR_KEYS = 2, 8, 0x13, 0x14, 0x32
SCRIPT, NO_FILE = 0x1100, 0x1110                             # scr.h SCR_SRC, SCR_SRC_NONE


class ScriptScreen(macrig.Screen):
    """files: what the card has, {path: text}"""

    def __init__(self, files, clusters=1024, **rest):
        self.card = None
        super().__init__(**rest)
        files = dict(files)
        files.setdefault("\\Kit\\s.wav", fwrig.wav16(P2.FRAMES, seed=3))
        self.card = L.SlowCard(self.s, {k: v if isinstance(v, bytes) else v.encode("latin1") for k, v in files.items()},
                               clusters=clusters)
        self.s.disk_step = self._disk
        self.e.stubs[fwrig.HAL_GETTICK] = self._tick
        self.polls = 0
        self.uc.ctl_flush_tb()
        self.view, self.browser = self.gui + P2.MV, self.gui + BROWSER
        self.list = self.view + LIST
        self.screen(SCR_PADS)

    def _tick(self):
        """the audio blocks', and one more for whoever waits for it"""
        self.polls += 1
        self.e.ret(self.clock())

    def clock(self):
        """the milliseconds stock counts"""
        return self.s.blocks * 8 // 3 + self.polls // 50

    def _disk(self, count=400_000_000):
        """one pass of the disk task's loop, or what it does until it waits for the card"""
        s = self.s
        if "disk" not in s.tasks:
            return fwrig.Sim.disk_step(s, count)
        self.w32(L.CURRENT_TASK, self.r32(L.DISK_TASK))
        ended = s._resume("disk", count)
        self.w32(L.CURRENT_TASK, 0x24000000)
        return ended != "crash"

    def call(self, name, *args):
        """a function of the build, from the GUI's task -> a signed number"""
        words = []
        for i, x in enumerate(args):
            if isinstance(x, str):
                at = SCRATCH + 0x900 + 0x100 * i
                self.uc.mem_write(at, x.encode("latin1") + b"\0")
                x = at
            words.append(x)
        ok, got = self.s.call(self.e.sym[name] | 1, *words)
        assert ok, self.s.b.crashes
        return got - (1 << 32) if got >> 31 else got

    def until(self, true, most=3000):
        """frames until it is so -> how many"""
        for k in range(most):
            if true():
                return k
            self.steps(1)
        raise AssertionError(("never", self.scr(), self.message()))

    # ---- the card
    def rewrite(self, path, text):
        """a file of the card changed in a computer: other words, no more bytes than it had"""
        size = len(self.card.tree()[path])
        old, new = self.card.tree()[path], text.encode("latin1").ljust(size)
        card = bytes(self.card.img.d)
        assert len(new) == size and card.count(old) == 1, "another file has the same words"
        at = card.index(old)
        self.card.img.d[at:at + size] = new

    def file_command(self, kind, name):
        """a project saved or asked for, as stock queues it"""
        at = self.r32(L.MANAGER + 0x124)
        place = L.MANAGER + 0x20 + (at & 15) * 16
        self.uc.mem_write(place, bytes([0, 0, 0, 0, kind, 0, 0, 0]))
        self.uc.mem_write(SCRATCH + 0x900, name.encode() + b"\0")
        assert self.s.call(0x0804607C, place + 8, SCRATCH + 0x900)[0]
        self.uc.mem_write(SCRATCH + 0x900, b"\0")
        assert self.s.call(0x0804607C, place + 12, SCRATCH + 0x900)[0]
        self.w32(L.MANAGER + 0x124, at + 1)

    def commands_done(self):
        return self.r32(L.MANAGER + 0x120) == self.r32(L.MANAGER + 0x124)

    # ---- a MOD page
    def open_mod(self, cell, setting, screen=SCR_MOD):
        """the MOD page of this cell's setting, as its "..." opens it"""
        self.uc.mem_write(APP + (0x24 if screen == SCR_MOD_FX else 0x10), struct.pack("<IH", CELL_TAG, cell))
        assert self.s.call(0x0809EAEC, APP, screen, 0, 0)[0], self.s.b.crashes
        self.steps(4)
        # stock takes the setting of the knob that is selected: here it is said
        self.uc.mem_write(self.view + MOD_CELL_REF, struct.pack("<IHHH", CELL_TAG, cell, 0, setting))
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x66, 0, 0x080CFBA4, 0, 0, 0, 0, 0))
        told = self.r32(self.r32(self.view) + 0x34)
        assert self.s.call(told, self.view, SCRATCH + 0x7C0)[0], self.s.b.crashes
        self.steps(4)

    def row_at(self, n):
        return self.list + ROWS + ROW_BYTES * n

    def value_at(self, n):
        return self.row_at(n) + ROW_VALUE

    def rows(self):
        """(setting, value, text)"""
        return [(self.r16(self.row_at(n) + ROW_ID), self.r32(self.value_at(n) + VALUE_NOW),
                 self.cstr(self.value_at(n) + VALUE_TEXT)) for n in range(self.r32(self.list + ROW_COUNT))]

    def names_of(self, n):
        """the list row n's encoder goes through"""
        names = self.r32(self.value_at(n) + VALUE_NAMES)
        return [self.cstr(self.r32(names + 4 * i)) for i in range(self.r32(self.value_at(n) + VALUE_COUNT))]

    def source_row(self, slot):
        return [n for n, row in enumerate(self.rows()) if row[0] in SOURCES][slot]

    def chosen(self):
        return self.r32(self.list + ROW_CHOSEN)

    def scrolled(self):
        return self.r32(self.list + ROW_TOP)

    def choose(self, n):
        for _ in range(60):
            if self.chosen() == n:
                return
            self.enc(0, 440 if self.chosen() < n else -440)
        raise AssertionError((self.chosen(), n))

    def pick_source(self, slot, name):
        """this source on a slot, by its encoder"""
        row = self.source_row(slot)
        self.choose(row)
        names = self.names_of(row)
        for _ in range(80):
            at = self.r32(self.value_at(row) + VALUE_NOW)
            if names[at] == name:
                self.steps(4)
                return
            self.enc(1, 440 if at < names.index(name) else -440)
        raise AssertionError((name, self.rows()))

    def press_row(self, n, frames=8):
        x, y, w, h = self.rect(self.row_at(n))
        self.tap(x + w // 3, y + h // 2, frames)

    def slot_on_page(self, slot):
        """(Amount, source) that the page's setting has on this slot"""
        out = SCRATCH + 0xB00
        self.uc.mem_write(out, bytes(16))
        target = self.r16(self.view + 0x9E50)
        assert self.s.call(SLOT_GET, APP, self.view + MOD_CELL_REF, target, slot, out)[0], self.s.b.crashes
        amount, source = struct.unpack("<iH", self.uc.mem_read(out, 6))
        return amount, source

    def path_of(self, number):
        return self.cstr(self.call("scr_path", number) & 0xFFFFFFFF, 256)

    def sign_place(self, n):
        """where the warning sign of row n goes"""
        x, y = self.rect(self.row_at(n))[:2]
        return x + SIGN[0], y + SIGN[1], SIGN[2], SIGN[3]

    def sign_there(self, n):
        """its yellow pixels"""
        return self.crop(self.sign_place(n)).count(YELLOW)

    # ---- the browser
    def entries(self):
        """what the browser lists"""
        names = self.r32(ENTRIES + 0xC)
        return [self.cstr(self.r32(names + 4 * i), 256) for i in range(self.r32(ENTRIES))]

    def folder(self):
        return self.cstr(self.browser + BROWSER_FOLDER, 256)

    def entry(self):
        """the one chosen"""
        names, at = self.entries(), self.r32(self.browser + BROWSER_ENTRY)
        return names[at] if at < len(names) else None

    def pick(self, name):
        """the browser's encoder, until that entry is the one chosen"""
        for _ in range(80):
            away = self.entries().index(name) - self.r32(self.browser + BROWSER_ENTRY)
            if not away:
                return
            self.enc(0, 200 if away > 0 else -200)
        raise AssertionError((name, self.entry()))

    def head(self, which, frames=8):
        """a button of the browser's header"""
        self.tap(32 + 64 * which, 201, frames)

    def take_file(self, name, frames=0):
        """Load on this entry"""
        self.pick(name)
        self.head(HEAD_LOAD, frames)

    def button_is(self, which):
        """the words on a button of its header"""
        middle = 32 + 64 * which
        for child in self.children(self.browser + BROWSER_HEADER):
            left, _, width, _ = self.rect(child)
            if left <= middle < left + width:
                return self.cstr(child + LABEL)
        return None

    def file_menu(self):
        """what can be pressed in File's menu, or None: it is not up"""
        menu = self.browser + BROWSER_MENU
        if self.r8(menu + HIDDEN):
            return None
        return [self.cstr(child + LABEL) for child in self.children(menu) if self.r8(child + 0x9C)]

    def rename_to(self, name):
        """File is up: Rename, the text typed, Enter"""
        self.tap(270, 144)
        self.uc.mem_write(SCRATCH + 0x7C0, name.encode() + b"\0")
        assert self.s.call(0x080C42AC, self.gui + KEYBOARD, SCRATCH + 0x7C0)[0], self.s.b.crashes
        self.tap(285, 201, 12)

    def delete(self):
        """File is up: Delete -> the question's widget"""
        self.tap(270, 100)
        return self.browser + BROWSER_QUESTION

    def answer(self, question, frames=12, yes=0x125):
        self.on(next(child for child in self.children(question) if self.r32(child + 0x14) == yes), frames)

    # ---- the messages
    def cstr(self, at, most=32):
        return bytes(self.uc.mem_read(at, most)).split(b"\0")[0].decode("latin1") if at else ""

    def children(self, widget):
        out, child = [], self.r32(widget + 0x18)
        while child and len(out) < 64:
            out.append(child)
            child = self.r32(child + 0x20)
        return out

    def message(self):
        """the lines of the box that is up, or None"""
        state = self.r32(self.j3 + 8) if self.j3 else 0
        if not state:
            return None
        ui = state + 0x300
        for child in self.children(self.r32(self.gui + 0x2B4)):
            if ui <= child < ui + 0x400:
                return [self.cstr(child + 0x36 + 53 * i, 53) for i in range(self.r8(child - 15))]
        return None
