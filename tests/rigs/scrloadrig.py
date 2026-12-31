"""The rig of test_script_load*.py: the firmware booted (fwrig.py) with noise in its RAM, a real card behind its own
FatFs (cardrig.py) that can be slow, dead or gone, and SCRIPT's loader (scr_load.h) called as the GUI does, its
disk pass run by the disk task's own loop."""
import functools
import re
import struct
import subprocess
import sys
import time

import cardrig
import fwrig
import paths
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP

STARTED, FAILED = time.time(), []
NONE, WAIT, LOADING, READY, ERROR = range(5)
CURRENT_TASK, DISK_TASK, AUDIO_BLOCKS = 0x2401F2A8, 0x24002E70, 0x2400A58C
HEAP_END, HEAP_FIRST = 0xC4000000, fwrig.HEAD
MANAGER = fwrig.DISK_OBJ
SAVE, LOAD, PACK, CLEAN = 0x20, 0x22, 0x23, 0x24     # the file commands
LOOP_LOOKS = 0x080743E8, 0x08074442        # where the disk task's loop looks for requests: streams first
PROJECT_LOADER = 0x08096AD8
TEXTS = 0x73000000                         # where the arguments' texts are put
RETURN = b"\x70\x47"                      # bx lr
FIVE_SECONDS = 1875                        # audio blocks
SECOND = 375
ALL = 16                                   # scr.h SCR_ALL
TEXT_MAX = 0x7D000                         # script.h SC_TEXT_MAX

# Scripts, in the language as it is. (The words in capitals are for a stand-in of the reader)
LIGHT = "export default (audio, clock) => clock.beats % 1;\n"
HEAVY = """import { shape } from "./shapes";
// HEAVY
export default (audio, clock) => {
  let sum = 0;
  for (let i = 0; i < 40; i++) sum += shape(clock.beats + i);
  return sum / 40;
};
"""
SHAPES = "export const shape = (x: number): number => Math.sin(x * 2 * Math.PI);\n"
UNKNOWN = "\n\nexport default (audio, clock) => clock.beats * spede;\n"
OBJECTS = """class Wave { phase = 0; next() { this.phase = (this.phase + 0.01) % 1; return this.phase; } }
const wave = new Wave();
export default (audio) => wave.next() * audio.level;
"""
PER_PAD = "let env = 0;\nexport default (audio) => { env += (audio.level - env) * 0.1; return env; };\n"
THROWS = "// THROWS\nthrow new Error('oh no');\nexport default () => 0;\n"
THROWS_LATER = """let calls = 0;
export default () => { // LATER
  calls++;
  if (calls > 20) throw new Error('oh no');
  return 0;
};
"""
ENDLESS = "// FOREVER\nlet n = 0;\nwhile (true) { n++; }\nexport default () => n;\n"


def text_of(size, script=LIGHT):
    """a script of that many bytes: comments, then the function"""
    line = "// a line of words, as long as lines are: strange-lfo, shapes, beats\n"
    lines = (size - len(script)) // len(line)
    rest = size - len(script) - lines * len(line)
    return line * lines + " " * rest + script


@functools.lru_cache(None)
def value_of(expression, *headers):
    """a number of the C sources, from the compiler"""
    source = "#include <stdint.h>\n" + "".join(f'#include "{paths.source(h)}"\n'
                                               for h in headers) + f"char x[(unsigned)({expression})];\n"
    out = subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-d16",
                          "-I.", "-Isrc",
                          "-w", "-fcommon", "-S", "-o", "-", "-x", "c", "-"], input=source, capture_output=True,
                          text=True, check=True).stdout
    return int(re.search(r"\.comm\s+x,(\d+)", out)[1])


def places(name):
    """the places in an object file: {name: offset}"""
    out = subprocess.run(["arm-none-eabi-nm", f"out/obj/{name}.o"], capture_output=True, text=True, check=True).stdout
    return {x.split()[-1]: int(x.split()[0], 16) & ~1 for x in out.splitlines() if len(x.split()) == 3}


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or got is None else f"   got {got}"), flush=True)
    if not ok:
        FAILED.append(name)


def end():
    print(f"-- {time.time() - STARTED:.0f} s")
    print(f"{len(FAILED)} FAIL" if FAILED else "all pass")
    sys.exit(bool(FAILED))


class SlowCard(cardrig.RealCard):
    """wait: audio blocks a read takes (20 ms: 8). dead: no answer, until there is one or the driver gives up"""
    wait, dead, gives_up, left, reads = 0, False, FIVE_SECONDS + 5, None, 0

    def read(self):
        if (self.wait or self.dead) and self.s.running == "disk" and self._waits():
            return
        self.reads += 1
        super().read()

    def _waits(self):
        """the task stands still in the driver -> True: it is asked again when it goes on (the program counter stays
        here)"""
        self.s.skip_yield = False
        if self.left is None:
            self.left = self.gives_up if self.dead else self.wait
        if self.left and (self.dead or self.left <= self.wait):
            self.left -= 1
            self.s.yielded = True
            self.uc.emu_stop()
            return True
        self.left = None
        if self.dead:
            self.e.ret(1)
        return self.dead


class Meter:
    """the instructions that run, counted by the blocks they stand in"""

    def __init__(self, uc):
        self.count, self.sizes = 0, {}
        uc.hook_add(UC_HOOK_BLOCK, self._block)
        uc.ctl_flush_tb()

    def _block(self, uc, at, size, _):
        if (at, size) not in self.sizes:
            code, i, n = bytes(uc.mem_read(at, size)), 0, 0
            while i < size:
                i += 4 if code[i + 1] >> 3 in (29, 30, 31) else 2
                n += 1
            self.sizes[at, size] = n
        self.count += self.sizes[at, size]


class Watch:
    """steps: the instructions between two halts of a job. waits: how often it went on with no look at the streams'
    requests"""

    def __init__(self, u):
        self.u, self.steps, self.served, self.waits, self.opened, self.closed = u, [], 0, 0, 0, 0
        self.began, self.served_at = None, 0
        u.hook(u.static("scr_file", "scr_job_run", "switch_stack"), self._switch)
        for at in LOOP_LOOKS:
            u.hook(at, self._serve)
        u.hook(fwrig.F_OPEN, lambda: self._count("opened"))
        u.hook(fwrig.F_CLOSE, lambda: self._count("closed"))

    def _count(self, what):
        setattr(self, what, getattr(self, what) + 1)

    def _serve(self):
        self.served += 1

    def _switch(self):
        if self.began is None:
            self.began = self.u.meter.count
            self.waits += self.served == self.served_at
            self.served_at = self.served
        else:
            self.steps.append(self.u.meter.count - self.began)
            self.began = None


class Rig:
    def __init__(self, files, clusters=512, b2live=True, needs_scripts=True, reads_slots=False):
        """reads_slots: scr_slots tells in each frame which scripts the slots name; else the test does, with scr_keep"""
        self.s = fwrig.Sim(fwrig.IMAGE, b2live, {})
        assert self.s.ok, self.s.b.crashes
        self.e, self.uc, self.S = self.s.e, self.s.uc, self.s.e.sym
        if needs_scripts and "scr_disk" not in self.S:
            check("this build has SCRIPT's loader", False)
            end()
        self.card = SlowCard(self.s, {k: v if isinstance(v, bytes) else v.encode() for k, v in files.items()},
                             clusters=clusters)
        self.uc.mem_map(TEXTS, 0x10000)
        self.s.settle(3)
        self.meter = Meter(self.uc)
        if not reads_slots and "scr_slots" in self.S:
            self.uc.mem_write(self.S["scr_slots"] & ~1, RETURN)
            self.uc.ctl_flush_tb()

    def r32(self, at):
        return self.e.r32(at) & 0xFFFFFFFF

    # ---- calls
    def _call(self, task, fn, args):
        self.e.w32(CURRENT_TASK, self.r32(DISK_TASK) if task == "disk" else 0x24000000)
        words = []
        for i, x in enumerate(args):
            if isinstance(x, str):
                self.uc.mem_write(TEXTS + 0x400 * i, x.encode("latin1") + b"\0")
                x = TEXTS + 0x400 * i
            words.append(x)
        ok, r = self.s.call(self.S[fn] if isinstance(fn, str) else fn, *words, on=task)
        assert ok, self.s.b.crashes
        return r & 0xFFFFFFFF

    def gui(self, fn, *args):
        return self._call("gui", fn, args)

    def as_disk(self, fn, *args):
        return self._call("disk", fn, args)

    def string(self, at):
        return bytes(self.uc.mem_read(at, 160)).split(b"\0")[0].decode("latin1")

    def use(self, path, task="gui"):
        """scr_use -> the number, or -1"""
        n = self._call(task, "scr_use", (path,))
        return n - (1 << 32) if n >> 31 else n

    def told(self):
        n = self.gui("scr_told")
        return n - (1 << 32) if n >> 31 else n

    def state(self, n):
        return self.gui("scr_state", n)

    def error(self, n):
        return self.string(self.gui("scr_error", n))

    def name(self, n):
        return self.string(self.gui("scr_name", n))

    def path(self, n):
        return self.string(self.gui("scr_path", n))

    # ---- time
    def disk(self):
        """one pass of the disk task's loop; False: it stands still in the card's driver"""
        self.e.w32(CURRENT_TASK, self.r32(DISK_TASK))
        r = self.s._resume("disk", 400_000_000) if "disk" in self.s.tasks else self.s.disk_step()
        assert r != "crash", self.s.b.crashes
        self.e.w32(CURRENT_TASK, 0x24000000)
        return r != "yield"

    def step(self, gui=False):
        """an audio block, a pass of the disk task's loop, a frame of the GUI's"""
        assert self.s.audio_block(), self.s.b.crashes
        self.disk()
        if gui:
            assert self.s.gui_frame(), self.s.b.crashes

    def steps(self, n, gui=False):
        for _ in range(n):
            self.step(gui)

    def until(self, n, states=(READY, ERROR), most=4000, gui=False):
        """steps until script n is in one of these states -> how many"""
        for k in range(most):
            if self.state(n) in states:
                return k
            self.step(gui)
        raise AssertionError(f"script {n} stays {self.state(n)} {self.error(n)}")

    def later(self, blocks):
        """so much time goes by for whoever looks at the audio task's count"""
        self.e.w32(AUDIO_BLOCKS, self.blocks + blocks)

    blocks = property(lambda self: self.r32(AUDIO_BLOCKS))

    # ---- memory
    free = property(lambda self: self.r32(fwrig.TOP) - self.r32(fwrig.LOW))
    j3 = property(lambda self: self.s.call(self.S["j3_block"])[1] & 0xFFFFFFFF)

    def heap(self):
        """the heap's list from the top: [(address, bytes)], and it holds together"""
        out, at, above, last = [], self.r32(HEAP_FIRST), 0, HEAP_END
        while at:
            up, below, size, user = struct.unpack("<IIII", self.uc.mem_read(at, 16))
            assert up == above and user == at + 16 and at + size <= last and not at & 15, (hex(at), hex(up), size,
                                                                                           hex(user))
            out.append((at, size))
            last, above, at = at, at, below
        assert self.r32(fwrig.TOP) == (out[-1][0] if out else HEAP_END)
        return out

    def block(self):
        """where the loader's part of SCRIPT's block is"""
        return self.r32(self.j3 + value_of("J3_SCR", "scr.h")) + value_of("SCR_ENG_BYTES", "scr.h")

    def ready(self, n):
        """struct scr_ready: (the program, {pad: its instance})"""
        at = self.block()
        inst = [self.r32(at + 64 + (n * 17 + q) * 4) for q in range(17)]
        return self.r32(at + 4 * n), {q: a for q, a in enumerate(inst) if a}

    def forget(self):
        """nobody names any script any more, and what they had has gone back"""
        self.gui("scr_keep", 0xFFFF)
        self.gui("scr_keep", 0)
        self.steps(5)

    # ---- the firmware's file commands
    def command(self, kind, flag=0, one="", two=""):
        """a file command, as stock queues them"""
        at = self.r32(MANAGER + 0x124)
        slot = MANAGER + 0x20 + (at & 15) * 16
        self.uc.mem_write(slot, bytes([0, 0, 0, 0, kind, flag, 0, 0]))
        for place, text in ((8, one), (12, two)):
            self.gui(0x0804607C, slot + place, text)
        self.e.w32(MANAGER + 0x124, at + 1)

    def run_command(self, *args):
        """a file command, and steps until it has run -> how many"""
        self.command(*args)
        for k in range(200):
            if self.r32(MANAGER + 0x120) == self.r32(MANAGER + 0x124):
                return k
            self.step()
        raise AssertionError("the command never ran")

    def hook(self, at, fn):
        self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, size, d: fn(), begin=at & ~1, end=at & ~1)
        self.uc.ctl_flush_tb()

    def static(self, name, shown, hidden):
        """where a static function of src/<name>.c is, from one the whole firmware knows"""
        at = places(name)
        return (self.S[shown] & ~1) - at[shown] + at[hidden]

    def sane(self, what):
        """nothing wild on the way"""
        b = self.s.b
        check(f"{what}: no crash, no access outside, no buffer that the card's DMA could spoil",
              not b.crashes and not b.wild and not self.card.bad, (b.crashes, b.wild, self.card.bad[:3]))
