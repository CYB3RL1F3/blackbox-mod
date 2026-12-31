"""The rig of test_script_file*.py and test_script_pack.py: scrloadrig.py's unit (the whole firmware, FatFs on a card)
driven as the Projects, Pads and Sequence pages do: projects saved, loaded, packed, renamed; pads copied, cut, pasted;
one pad, sequence or FX as a file. What a slot says is read from the project's own cells."""
import re
import struct

from scrloadrig import *  # noqa: F401,F403
from scrloadrig import MANAGER, TEXTS, Rig, fwrig, value_of
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1

APP = fwrig.APP
PROJECT = APP + 0x1840                     # its cells: 16 pads, 16 x 4 patterns, 5 FX
SAVE_THIS, SAVE_AS_THIS, LOAD_THIS = 0x08090A48, 0x08090AD8, 0x08090B78        # stock's: the GUI asks the disk task
RENAME_THIS, NEW_THIS, DELETE_THIS, PACK_THIS, CLEAN_THIS = 0x08090F0C, 0x08090FBC, 0x080910BC, 0x0809113C, 0x080911C0
F_WRITE, F_MKDIR, FREE_BYTES = 0x08086A06, 0x08087558, 0x08042E68
SHOW_SCREEN, PADS_SCREEN, GRID_SCREEN = 0x0809EAEC, 2, 0x2C
GUI_QUEUE, GUI_TAG = 0x24000DE0, 0x080CFBA4
CLEAR, CUT, COPY, PASTE = 0x25, 0x28, 0x29, 0x2A       # messages of the Pads page's buttons
SOURCE, NO_FILE = 0x1100, 0x1110           # scr.h SCR_SRC, SCR_SRC_NONE
CLIP, SEQ, CLIPS, SEQS, FX = range(5)      # saveload.h SL_K_*
SEQUENCE, EFFECT = 0x100, 0x200            # .. ids: a pad's row and column; a sequence's; an FX's number
OK, WAITS, KEEP = 0, 1, 1
RESULT = TEXTS + 0x7000                    # struct sl_res
ESCAPES = (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;"), ("'", "&apos;"))


def escaped(text):
    for letter, words in ESCAPES:
        text = text.replace(letter, words)
    return text


def slot(source, setting="panpos", number=0, amount=400):
    """a <modsource> as a project has it"""
    return f'<modsource dest="{setting}" src="{escaped(source)}" slot="{number}" amount="{amount}"/>\n'


def sources(text):
    """every src of a file, in its order, as they were before they were escaped"""
    found = re.findall(r' src="([^"]*)"', text)
    for letter, words in reversed(ESCAPES):
        found = [x.replace(words, letter) for x in found]
    return found


def preset(name):
    return f"\\Presets\\{name}\\preset.xml"


def with_slots(text, slots):
    """a project's text with these slots: {(layer, row, column, pattern): [<modsource> ..]}"""
    for (layer, row, column, pattern), lines in slots.items():
        place = f'row="{row}" column="{column}" layer="{layer}"' if layer != 3 else f'row="{row}" layer="3"'
        if layer == 1:
            place += f' seqsublayer="{pattern}"'
        at = text.index("<params", text.index(f"<cell {place}"))
        end = re.compile(r"<params[^>]*/>|</params>").search(text, at).end()
        text = text[:end] + "".join(lines) + text[end:]
    return text


def with_sample(text, row, column, path):
    """.. with this sample on an empty pad"""
    cell = f'<cell row="{row}" column="{column}" layer="0" filename="" type="samtempl">'
    assert text.count(cell) == 1, (row, column)
    return text.replace(cell, cell.replace('filename=""', f'filename="{path}"').replace("samtempl", "sample"))


class Unit(Rig):
    """A unit with a card, in a new project of this name"""

    def __init__(self, files=(), project="New", clusters=2048, **more):
        super().__init__(dict(files), clusters=clusters, reads_slots=True, **more)
        self.messages = []
        self._back_from_tell = set()
        self.has_scripts = "scr_disk" in self.S
        self.uc.hook_add(UC_HOOK_CODE, self._tells, begin=self.S["slu_tell"] & ~1, end=self.S["slu_tell"] & ~1)
        self.uc.ctl_flush_tb()
        self.finish()
        self.new(project)

    # ---- the messages that the screens took (slu_tell)
    def _tells(self, uc, at, size, _):
        self._asked = tuple(self.string(uc.reg_read(r)) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1))
        back = uc.reg_read(UC_ARM_REG_LR) & ~1
        if back not in self._back_from_tell:
            self._back_from_tell.add(back)
            uc.hook_add(UC_HOOK_CODE, self._told, begin=back, end=back)
            uc.ctl_flush_tb()

    def _told(self, uc, at, size, _):
        if self._asked and uc.reg_read(UC_ARM_REG_R0):
            self.messages.append(self._asked)
        self._asked = None

    def new_messages(self):
        messages, self.messages = self.messages, []
        return messages

    # ---- the card
    def text(self, path):
        """a file's text; None: it is not there"""
        data = self.card.tree().get(path)
        return None if data is None else data.decode("latin1").removeprefix("\xef\xbb\xbf")

    def files(self, folder):
        return sorted(p for p, data in self.card.tree().items() if p.startswith(folder) and data is not None)

    def put(self, path, data):
        """a file written by the firmware's own FatFs"""
        data = data if isinstance(data, bytes) else data.encode("latin1")
        folders = path.split("\\")[1:-1]
        for n in range(len(folders)):
            self.as_disk(F_MKDIR, "\\" + "\\".join(folders[:n + 1]))
        file, written, buffer = TEXTS + 0x8000, TEXTS + 0x9000, self.r32(MANAGER + 0x2B0)
        self.uc.mem_write(file, bytes(0x58))
        assert self.as_disk(fwrig.F_OPEN, file, path, 10) == 0, path
        for at in range(0, len(data), 0x8000):
            piece = data[at:at + 0x8000]
            self.uc.mem_write(buffer, piece)
            assert self.as_disk(F_WRITE, file, buffer, len(piece), written) == 0
        assert self.as_disk(fwrig.F_CLOSE, file) == 0

    def plenty_of_room(self):
        """stock packs nothing on a card with less than 100 MB free: this one says it has 1 GB"""
        def answer(uc, at, size, _):
            uc.mem_write(uc.reg_read(UC_ARM_REG_R1), struct.pack("<Q", 1 << 30))
            self.e.ret(0)
        self.uc.hook_add(UC_HOOK_CODE, answer, begin=FREE_BYTES, end=FREE_BYTES)
        self.uc.ctl_flush_tb()

    # ---- the projects
    def packs(self):
        """Pack goes on after its command"""
        if not self.has_scripts:
            return False
        there = self.r32(self.j3 + value_of("J3_SCR", "scr.h"))
        offset = value_of("__builtin_offsetof(struct scr_ready, packs)", "scr.h")
        return bool(there and self.r32(self.block() + offset))

    def finish(self, more=6, most=1500):
        """steps, the GUI's frames too, until no command and no answer waits -> how many"""
        for k in range(most):
            waits = self.r32(MANAGER + 0x120) != self.r32(MANAGER + 0x124)
            answers = self.r32(MANAGER + 0x2A8) != self.r32(MANAGER + 0x2AC)
            if not waits and not answers and not self.packs():
                break
            self.step(gui=True)
        else:
            raise AssertionError("the commands never ended")
        self.steps(more, gui=True)
        return k

    def current(self):
        return self.string(self.r32(MANAGER + 0x394))

    def save(self):
        """the project, by its own name -> its text"""
        self.gui(SAVE_THIS, MANAGER, PROJECT, 0)
        self.finish()
        return self.text(preset(self.current()))

    def load(self, name, text=None):
        if text is not None:
            self.put(preset(name), text)
        self.gui(LOAD_THIS, MANAGER, name)
        steps = self.finish()
        assert self.current() == name, self.current()
        return steps

    def save_as(self, name):
        """.. and the unit is in the new one, as the page does"""
        self.gui(SAVE_AS_THIS, MANAGER, name, PROJECT, 0)
        self.gui(LOAD_THIS, MANAGER, name)
        self.finish()

    def new(self, name):
        self.gui(NEW_THIS, MANAGER, name)
        self.gui(LOAD_THIS, MANAGER, name)
        self.finish()

    def rename(self, old, new):
        self.gui(RENAME_THIS, MANAGER, old, new)
        self.finish()

    def pack(self, name):
        """the page: the project that is open is saved before, loaded after"""
        is_open = name == self.current()
        if is_open:
            self.gui(SAVE_THIS, MANAGER, PROJECT, 0)
        self.gui(PACK_THIS, MANAGER, name)
        if is_open:
            self.gui(LOAD_THIS, MANAGER, name)
        return self.finish()

    def clean(self, name):
        self.gui(CLEAN_THIS, MANAGER, name)
        self.finish()

    # ---- the slots
    def cell(self, layer, row, column=0, pattern=0):
        """where the project's cell is"""
        if layer == 0:
            return PROJECT + row * 0xF0 + column * 0x30
        if layer == 1:
            return PROJECT + 0x3C0 + row * 0x370 + column * 0xB0 + pattern * 0x2C
        return PROJECT + 0x1780 + row * 0x18

    def slots(self, *place):
        """a cell's: [(source, amount)]; a script by its path"""
        at = self.cell(*place)
        first, count, found = self.r32(at + 0x10), self.r32(at + 0x14) & 0xFFFF, []
        for n in range(count if first else 0):
            amount, source = struct.unpack("<iH", self.uc.mem_read(first + 12 * n, 6))
            is_script = SOURCE <= source < NO_FILE
            found.append((self.path(source - SOURCE) if is_script else source, amount))
        return found

    def numbers(self, *place):
        """the scripts of a cell"""
        at = self.cell(*place)
        first, count = self.r32(at + 0x10), self.r32(at + 0x14) & 0xFFFF
        found = [struct.unpack("<H", self.uc.mem_read(first + 12 * n + 4, 2))[0] - SOURCE for n in range(count)]
        return [n for n in found if 0 <= n < 16]

    def states(self):
        return [self.state(n) for n in range(16)]

    def ready_all(self, most=4000):
        """steps until no script waits -> how many"""
        for k in range(most):
            if not {WAIT, LOADING} & set(self.states()):
                return k
            self.steps(4, gui=True)
        raise AssertionError(self.states())

    # ---- the Pads page
    def press(self, message, pad):
        """one of its buttons on this pad (row, column)"""
        self.gui(SHOW_SCREEN, APP, PADS_SCREEN, 0, 0)
        self.steps(3, gui=True)
        at = self.r32(GUI_QUEUE + 0x604)
        words = struct.pack("<HHIHHIII", message, 0, GUI_TAG, pad[0] << 4 | pad[1], 0, 0, 0, 0)
        self.uc.mem_write(GUI_QUEUE + (at & 63) * 24, words)
        self.e.w32(GUI_QUEUE + 0x604, at + 1)
        self.steps(5, gui=True)

    # ---- one pad, sequence or FX as a file
    def file_ends(self, most=3000):
        """the screen that asked for it hears how it went, sl_result"""
        for _ in range(most):
            self.step(gui=True)
            if self.gui("sl_result", RESULT):
                kind, asked, status = self.uc.mem_read(RESULT, 3)
                assert status == OK, (kind, asked, status, self.string(RESULT + 8))
                self.steps(10, gui=True)
                return
        raise AssertionError("the file never ended")

    def save_file(self, kind, number, folder, stem):
        """-> its text"""
        ending = {CLIP: "clip", SEQ: "seq", CLIPS: "clipgrp", SEQS: "seqgrp"}.get(kind, f"fx{(number & 3) + 1}")
        r = self.gui("sl_save", kind, number, folder, stem, KEEP)
        assert r in (OK, WAITS), r
        self.file_ends()
        return self.text(f"{folder}\\{stem}.{ending}")

    def load_file(self, kind, number, path):
        r = self.gui("sl_load", kind, number, path)
        assert r in (OK, WAITS), r
        self.file_ends()
