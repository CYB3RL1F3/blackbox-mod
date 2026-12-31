"""SCRIPT's reader and interpreters (script.h) out of the built image, for test_script_*.py: files in, values out.
"""
import ctypes
import math
import re
import struct
import subprocess
import sys
import tempfile

import fwrig
from emu import RET, Emu
from unicorn import UC_HOOK_BLOCK
from unicorn.unicorn_py3.unicorn import uclib
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP)

HEADER = open("src/scripts/script.h").read()
ERRORS = ["SC_OK"] + ["SC_E_" + name for name in re.findall(r'^    X\((\w+), "', HEADER, re.M)]
HOSTS = ["playing", "tempo", "beats", "bars", "steps", "block", "seconds", "rate", "level", "peak", "samples",
         "points", "number", "velocity", "gate", "age", "now"]
USES = dict(beats=1, tempo=2, playing=4, level=8, peak=16, points=32, samples=64, note=128, state=256, random=512)


def number_of(name):
    """a number script.h gives a name"""
    return int(re.search(rf"^#define {name}\s+(0x[0-9a-f]+|\d+)", HEADER, re.M).group(1), 0)


TEXT_MAX = number_of("SC_TEXT_MAX")
ROOM_MOST = 0x10000 + 2 * TEXT_MAX                           # SC_ROOM of the longest script
RAM, RAM_SIZE = 0xC0000000, 0x400000
ROOM = RAM + 0x40                                            # the program is made at its start
INSTANCE = RAM + 0x200000
SOUND = RAM + 0x300000
ERROR, WORDS, PATH, VALUE, CARD, ANSWERS = (RAM + 0x380000 + 0x100 * i for i in range(6))
OPEN, READ, WORK = ANSWERS, ANSWERS + 8, ANSWERS + 16        # the caller's three functions
STACK_TOP, STACK_PAINTED, READER_STACK = 0x2407F000, 0x1000, 0x4000
NOISE = bytes((i * 167 + 91) & 255 for i in range(65536))
FIRST_VALUE = 16                                             # struct sc_inst: v[]
fails = []


def check(what, ok, more=""):
    print(("ok   " if ok else "FAIL ") + what + (f"  {more}" if more and not ok else ""), flush=True)
    if not ok:
        fails.append(what)


def done():
    print(f"{len(fails)} failed" if fails else "all passed")
    sys.exit(bool(fails))


def text_at(uc, address, size=128):
    return bytes(uc.mem_read(address, size)).split(b"\0")[0].decode("latin1")


def painted(uc, top, size):
    """how much of the `size` bytes below `top` has been written since paint()"""
    memory = bytes(uc.mem_read(top - size, size))
    return size - next((i for i, byte in enumerate(memory) if byte != 0x5A), size)


class Counter:
    """the instructions of a run, counted by scriptcount.c"""
    def __init__(self, uc):
        self.uc = uc
        with tempfile.TemporaryDirectory() as folder:
            library = f"{folder}/scriptcount.dylib"
            subprocess.run(["clang", "-O2", "-shared", "-o", library, "tests/rigs/scriptcount.c"], check=True)
            self.hook = ctypes.CDLL(library).count_block
        self.memory = ctypes.create_string_buffer(16 + 8 * 0x10000)                    # struct counter
        read_memory = ctypes.cast(uclib.uc_mem_read, ctypes.c_void_p).value
        struct.pack_into("<QQ", self.memory, 0, 0, read_memory)

    @property
    def instructions(self):
        return struct.unpack_from("<Q", self.memory)[0]

    def count(self, function):
        struct.pack_into("<Q", self.memory, 0, 0)
        handle = ctypes.c_size_t()
        uclib.uc_hook_add(self.uc._uch, ctypes.byref(handle), UC_HOOK_BLOCK, self.hook, self.memory,
                          ctypes.c_uint64(1), ctypes.c_uint64(0))
        try:
            function()
        finally:
            uclib.uc_hook_del(self.uc._uch, handle)
        return self.instructions


class Rig:
    def __init__(self):
        self.emu = emu = Emu(fwrig.IMAGE, "out/cave.elf")
        self.uc = uc = emu.uc
        uc.mem_map(RAM, RAM_SIZE)
        uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)      # as every task on the unit
        self.counter, self.worked = None, []
        self.noise()
        for address, answer in ((OPEN, self._open), (READ, self._read), (WORK, self._work)):
            emu.stubs[address] = answer

    def noise(self):
        """what memory holds at power-on"""
        for address in range(RAM, RAM + RAM_SIZE, len(NOISE)):
            self.uc.mem_write(address, NOISE)
        for address in (OPEN, READ, WORK):
            self.uc.mem_write(address, b"\x70\x47")          # bx lr
        self.uc.mem_write(CARD, struct.pack("<IIII", 0, OPEN | 1, READ | 1, WORK | 1))

    # ---- the card's three functions
    def _open(self):
        path = text_at(self.uc, self.uc.reg_read(UC_ARM_REG_R1)).lower()
        self.asked.append(path)
        self.open_file, self.read_to = self.files.get(path), 0
        found = self.open_file is not None
        self.uc.reg_write(UC_ARM_REG_R0, 0 if found else ERRORS.index("SC_E_NOFILE"))

    def _read(self):
        to, size = self.uc.reg_read(UC_ARM_REG_R1), self.uc.reg_read(UC_ARM_REG_R2)
        self.pieces += 1
        if self.pieces == self.fail_at:
            self.uc.reg_write(UC_ARM_REG_R0, 0x100000000 - ERRORS.index("SC_E_CARD"))
            return
        piece = self.open_file[self.read_to:self.read_to + size]
        self.read_to += len(piece)
        self.uc.mem_write(to, piece)
        self.uc.reg_write(UC_ARM_REG_R0, len(piece))

    def _work(self):
        self.works += 1
        self.worked.append(self.counter.instructions if self.counter else 0)
        stops = self.stop_at and self.works >= self.stop_at
        self.uc.reg_write(UC_ARM_REG_R0, ERRORS.index("SC_E_CANCEL") if stops else 0)

    # ---- the reader
    def compile(self, files, main=None, room=ROOM_MOST, paint=False, stop_at=0, fail_at=0):
        """files: a text, or {name: text}, the first one (or `main`) read; -> SC_OK or the error's name; self.text says
        it in words. stop_at: at which call of card->work the caller says "stop"; fail_at: which piece of a file the
        card can't read; paint: self.stack and self.task_stack, how deep they went"""
        uc = self.uc
        files = {"s.ts": files} if isinstance(files, (str, bytes)) else files
        self.files = {("\\scripts\\" + name.replace("/", "\\")).lower(): text if isinstance(text, bytes)
                      else text.encode()
                      for name, text in files.items()}
        self.asked, self.works, self.stop_at, self.pieces, self.fail_at = [], 0, stop_at, 0, fail_at
        uc.mem_write(PATH, ("\\Scripts\\" + (main or list(files)[0]).replace("/", "\\")).encode() + b"\0")
        if paint:
            uc.mem_write(ROOM + room - READER_STACK, b"\x5a" * READER_STACK)
        result = self.run("sc_compile", ROOM, room, PATH, CARD, ERROR, paint=paint)
        if paint:
            self.stack = painted(uc, ROOM + room, READER_STACK)
        self.text = self._error_text()
        assert uc.mem_read(ERROR, 1)[0] == result, (self.text, result)
        self._read_program()
        return ERRORS[result]

    def _read_program(self):
        self.size, self.inst, self.uses, self.most, self.points, self.level = struct.unpack(
            "<IIHHHB", self.uc.mem_read(ROOM + 4, 15))

    def _error_text(self):
        length = self.run("sc_error_text", ERROR, WORDS)
        text = text_at(self.uc, WORDS)
        assert len(text) == length <= 52, (text, length)
        return text

    def run(self, name, *arguments, paint=False):
        """calls it as the firmware would -> its result; the arguments after the fourth go on the stack"""
        uc = self.uc
        top = STACK_TOP - 16
        for register, value in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), arguments):
            uc.reg_write(register, value)
        uc.mem_write(top, struct.pack(f"<{len(arguments[4:])}I", *arguments[4:]))
        if paint:
            uc.mem_write(top - STACK_PAINTED, b"\x5a" * STACK_PAINTED)
        uc.reg_write(UC_ARM_REG_SP, top)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(self.emu.sym[name] | 1, RET, count=4000000000)
        assert uc.reg_read(UC_ARM_REG_PC) == RET and uc.reg_read(UC_ARM_REG_SP) == top, name
        if paint:
            self.task_stack = painted(uc, top, STACK_PAINTED)
        result = uc.reg_read(UC_ARM_REG_R0)
        return result - (result >> 31 << 32)

    # ---- the interpreters
    def init(self, seed=1, limit=None, paint=False):
        limit = limit or number_of("SC_INIT_STEPS")
        return ERRORS[self.run("sc_init", ROOM, INSTANCE, seed, limit, CARD, paint=paint)]

    def set(self, **given):
        """what the engine gives: beats=1.5, samples=[..]"""
        for name, value in given.items():
            place = INSTANCE + FIRST_VALUE + 8 * HOSTS.index(name)
            if name in ("samples", "points"):
                at = SOUND + (4096 if name == "points" else 0)
                self.uc.mem_write(at, struct.pack(f"<{len(value)}d", *value))
                self.uc.mem_write(place, struct.pack("<II", len(value), at - INSTANCE - FIRST_VALUE))
            else:
                self.uc.mem_write(place, struct.pack("<d", value))

    def call(self, limit=None, paint=False, **given):
        """-> the value, or the error's name; self.used: the steps it counted"""
        self.set(**given)
        result = self.run("sc_call", ROOM, INSTANCE, limit or number_of("SC_CALL_STEPS"), VALUE, paint=paint)
        self.used, = struct.unpack("<I", self.uc.mem_read(INSTANCE + 4, 4))
        return ERRORS[result] if result else struct.unpack("<f", self.uc.mem_read(VALUE, 4))[0]

    def where(self, result):
        """a stopped run's file, line and words"""
        self.run("sc_where", ROOM, INSTANCE, ERRORS.index(result), ERROR)
        return self._error_text()

    def load(self, files, main=None, seed=1):
        """compile + init -> "" or what went wrong, in words"""
        if self.compile(files, main) != "SC_OK":
            return self.text
        result = self.init(seed)
        return "" if result == "SC_OK" else self.where(result)

    def cost(self, function):
        """the instructions `function` takes; self.worked: how many there had been at each call of card->work"""
        self.counter = self.counter or Counter(self.uc)
        self.worked = []
        self.uc.ctl_flush_tb()
        try:
            return self.counter.count(function)
        finally:
            self.uc.ctl_flush_tb()

    def longest_pause(self, function):
        """the most instructions between two calls of card->work while `function` runs"""
        total = self.cost(function)
        times = [0, *self.worked, total]
        return max(after - before for before, after in zip(times, times[1:]))


def same(value, reference):
    """value: what came out (32 bits); reference: a JavaScript engine's"""
    if reference != reference:
        return value != value
    if math.isinf(reference) or abs(reference) > 3e38:
        return value == math.copysign(math.inf, reference)
    return isinstance(value, float) and abs(value - reference) <= 2e-6 * max(1.0, abs(reference))


def world(k):
    """what the function is given at the k-th of the test calls"""
    beats = k * 0.537 - 1
    return dict(playing=k % 2, tempo=120 + k, beats=beats, bars=beats / 4, steps=beats * 4, block=0.005,
                seconds=beats / 2, now=100 + k, level=abs(math.sin(k)), peak=0.9, number=60 + k, velocity=k / 12,
                gate=1 if k % 3 else 0, age=k * 0.1, samples=[math.sin(i * .1 + k) * .5 for i in range(128)],
                points=[math.sin(i * .4 + k) * .5 for i in range(16)])


def quarter(k):
    """.. at the k-th of calls a quarter of a beat apart (an eighth of a second): what level 2's timers go by"""
    beats = k * 0.25
    return dict(playing=1, tempo=120, beats=beats, bars=beats / 4, steps=beats * 4, block=0.25, seconds=beats / 2,
                now=100 + beats / 2, level=0.5, peak=0.75, samples=[((i * 37) % 128 - 64) / 64 for i in range(128)],
                points=[((i * 5) % 16 - 8) / 8 for i in range(16)])


def body(text):
    """a script's text: all of it, or what goes between the function's brackets"""
    if "export default" in text:
        return text
    return "export default function (audio, clock, note) {\n" + text + "\n}\n"
