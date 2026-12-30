"""The rig of the pad filter's and pad delay's settings' tests (test_padfx*.py): the whole firmware (fwrig.Sim, so noise at
power-on), projects whose pads carry the nine settings and slots on them, the app's own messages through its own queue, a MIDI
controller's bytes at the engine's own handler, and struct pf (src/padfx.h) read back as the sound reads it."""
import os
import re
import struct
import sys

sys.path.insert(0, os.getcwd())
import fwrig  # noqa: E402
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
from fwrig import APP, SCRATCH  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

CUT, RES, MODE, FILT, SYNC, FB, SEND, HOW, TIME = range(9)                 # HOW: the delay's Mode
N_SET = 9
IDS = [0x0EB, 0x0EC, 0x0ED, 0x0EE, 0x182, 0x183, 0x194, 0x17D, 0x184]
XML = ["pfcutoff", "pfres", "pfmode", "pfilter", "pddiv", "pdfeedback", "pdsend", "pdtype", "pdtime"]
DEF = [1000, 500, 0, 0, 8, 400, 0, 0, 235]
TOP = [1000, 1000, 3, 2, 16, 1000, 1000, 4, 535]
LIST = [MODE, FILT, SYNC, HOW]
SYNCS = ["1/64", "1/32", "1/16", "1/8T", "1/16D", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D", "1/2", "1/2D", "1 bar", "2 bar", "4 bar", "8 bar"]
HOWS = ["Off", "Normal", "Sync", "PingPong", "PP Sync"]
OFF, NORMAL, SYNCED, PINGPONG, PPSYNC = range(5)
MS = [*range(5, 100), *range(100, 300, 2), *range(300, 1000, 5), *range(1000, 2000, 10), *range(2000, 4001, 20)]          # Time's list
P_MODE = 0x8B
CLR, CUT_, COPY, PASTE, NEW, SET = 0x25, 0x28, 0x29, 0x2A, 0x18, 0x6E      # the app's messages
J3_PF, HEAD, PAD_N = 0x0C, 12, 724                                         # struct pf's head, struct pf_pad
QUEUE = 0x24000DE0                                                         # the app's messages (FUN_080a2258 takes them)
MIDI = 0x24002E88                                                          # the MIDI input's ring
fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:600]}]"), flush=True)
    if not ok:
        fails.append(label)


def done():
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


def heard(v):
    """the settings as val[] holds them (0..1, a list's index)"""
    return [round(x / TOP[k] if k not in LIST else x, 3) for k, x in enumerate(v)]


class Unit:
    def __init__(self, b2live=True, image=None):
        self.s = s = fwrig.Sim(image or fwrig.IMAGE, b2live,
                               {f"g{k}.wav": fwrig.wav16(24000 + 6000 * k, seed=k + 3) for k in range(4)})
        assert s.ok, s.b.crashes
        self.b2live = b2live
        self.e, self.uc, self.sym = s.e, s.uc, s.e.sym
        block = s.audio_block

        def audio(count=400_000_000):                       # the unit's: flush to zero, default NaN
            self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            return block(count)
        s.audio_block = audio
        ran, one, boot = s.save_project()
        assert ran and one, s.b.crashes
        self.boot = boot.decode()
        if "slu_frame" in self.sym:                         # the .clip screens' part: the tests take the results themselves
            self.e.stub(self.sym["slu_frame"] & ~1)
        if "pfx_tick" in self.sym:                          # the sound part, which takes `drop`: this test takes it itself
            self.e.stub(self.sym["pfx_tick"] & ~1)
        self.info = {}
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)

    # ---- memory
    def r32(self, a): return struct.unpack("<I", self.uc.mem_read(a, 4))[0]
    def r16(self, a): return struct.unpack("<H", self.uc.mem_read(a, 2))[0]
    def r8(self, a): return self.uc.mem_read(a, 1)[0]
    def rf(self, a): return struct.unpack("<f", self.uc.mem_read(a, 4))[0]
    def w32(self, a, v): self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
    def w16(self, a, v): self.uc.mem_write(a, struct.pack("<H", v))
    def j3(self): return self.s.call(self.sym["j3_block_b2"] | 1)[1]

    def header(self, name):
        """a number of j3.h's, worked out by the compiler"""
        import subprocess
        r = subprocess.run(["arm-none-eabi-gcc", "-E", "-P", "-Isrc", "-x", "c", "-"], input=f'#include "j3.h"\nVALUE {name}\n',
                           capture_output=True, text=True, check=True).stdout
        return eval(re.sub(r"(?<=[0-9a-fA-F])[uU]\b", "", r[r.index("VALUE") + 5:].strip()))

    # ---- the settings
    def pf(self):                                           # (bit 0 of an address: the GUI sleeps, padfx.h PF_DOZE)
        w = self.r32(self.j3() + J3_PF)
        return w & ~1 if w > 2 else w
    def pad(self, p): return self.pf() + HEAD + p * PAD_N
    def vals(self, p): return [round(self.rf(self.pad(p) + 4 * k), 3) for k in range(N_SET)]
    def val(self, p, k): return round(self.rf(self.pad(p) + 4 * k), 3)

    def drop(self, take=True):
        """the pads whose repeats must go, taken as the audio task takes them"""
        d = self.r16(self.pf() + 6)
        if take:
            self.w16(self.pf() + 6, 0)
        return d

    # ---- the app's cells
    def cell(self, p): return APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30

    def store(self, p):
        a = self.cell(p)
        e = self.r32(a + 4)
        return {self.r16(e + 8 * i): struct.unpack("<i", self.uc.mem_read(e + 8 * i + 4, 4))[0] for i in range(self.count(p))}

    def count(self, p): return self.r16(self.cell(p) + 10)
    def cap(self, p): return self.r16(self.cell(p) + 12)
    def ours(self, p): return {k: v for k, i in enumerate(IDS) for j, v in self.store(p).items() if j == i}

    def slots(self, p):
        a = self.cell(p)
        m = self.r32(a + 0x10)
        return [struct.unpack("<iHHh", self.uc.mem_read(m + 12 * i, 10)) for i in range(self.r16(a + 0x14))]

    # ---- a project: {pad: (cell mode, {setting: value}, [(setting, source, slot, amount)], WAV number or None)}
    def project(self, pads, xml=None):
        x = xml or self.boot
        for p, (mode, at, slots, wav) in pads.items():
            r, c = p >> 2, p & 3
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
            ind, prm = m.group(1), m.group(2)
            for k, v in {"cellmode": mode, **at}.items():
                prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
                prm += "" if n else f' {k}="{v}"'
            ms = "".join(f'{ind}<modsource dest="{d}" src="{src}" slot="{sl}" amount="{a}"/>\n' for d, src, sl, a in slots)
            head = f'filename="\\\\Kit\\\\g{wav}.wav" type="sample"' if wav is not None else 'filename="" type="samtempl"'
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" {head}>\n{ind}<params {prm}/>\n{ms}')
        return x

    def steps(self, n=4, gui=True):
        for _ in range(n):
            assert self.s.step(gui=gui), self.s.b.crashes

    def load(self, x, steps=60):
        """a project from the Projects screen (FUN_0809e218): the app empties its cells, the disk task loads the file"""
        self.s.settle(3)
        self.in_app(0x0809E0D0)
        turn = self._lanes_first()
        assert self.s.request_load(x if isinstance(x, bytes) else x.encode())[0], self.s.b.crashes
        self.steps(steps)
        if turn:
            self.uc.hook_del(turn)

    def _lanes_first(self):
        """LIVE REC's loader waits for the audio task, which frees the old project's lanes (lr_lane_load); the rig switches tasks at
        the RTOS's yields alone: while it waits, it yields (as test_liverec_xml.py)"""
        if not self.b2live or "lr_lane_load" not in self.sym:
            return None
        import subprocess
        size = next(int(f[1], 16) for f in map(str.split, subprocess.run(["arm-none-eabi-nm", "-S", fwrig.ELF], capture_output=True, text=True,
                                                                         check=True).stdout.splitlines()) if len(f) == 4 and f[3] == "lr_lane_load")
        at, st = self.sym["lr_lane_load"] & ~1, self.s.call(self.sym["lr_state"] | 1)[1] & 0xFFFFFFFF
        return self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, _: self.s._yield() if st and self.s.running == "disk" and self.r8(st + 9) == 1
                                else None, begin=at, end=at + size - 1)

    def pick_project(self, x, steps=60, save=0):
        """another project picked on the Projects screen, by its own door FUN_0809e218(app, place, save the old one first): the file
        command for the disk task, then the cells emptied; the list of projects as the screen keeps it (0x2401f834)"""
        self.s.settle(3)
        self.s.card.files["preset.xml"] = x if isinstance(x, bytes) else x.encode()
        names = self.data(b"New\0Next\0")
        self.uc.mem_write(SCRATCH + 0xB20, struct.pack("<II", names, names + 4))
        self.uc.mem_write(0x2401F834, struct.pack("<IIIIB", 2, 2, 0, SCRATCH + 0xB20, 0))
        self.w32(fwrig.DISK_OBJ + 0x32C, 2)
        turn = self._lanes_first()
        self.in_app(0x0809E218, 1, save)
        got = self.drop() if self.pf() > 2 else 0
        self.steps(steps)
        if turn:
            self.uc.hook_del(turn)
        return got

    def new(self, steps=30):
        """New (the first place of the Projects screen's list)"""
        self.w32(fwrig.DISK_OBJ + 0x32C, 1)
        self.in_app(0x0809E218, 0, 1, steps=steps)

    def save(self):
        """the project as it is now (Save: the app's cells to the disk's own, then savexml)"""
        assert self.s.call(0x08090704, self.r32(fwrig.DISK_OBJ + 0x2BC), APP + 0x1840)[0], self.s.b.crashes
        ran, one, x = self.s.save_project()
        assert ran and one, self.s.b.crashes
        return x.decode()

    # ---- the hand
    def msg(self, mid, p, a=0, b=0, c=0, steps=1):
        """an app message for pad p in the app's own queue (as a screen posts it), then `steps` frames"""
        n = self.r32(QUEUE + 0x604)
        self.uc.mem_write(QUEUE + (n & 63) * 24, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, (p >> 2) << 4 | p & 3, 0,
                                                             a & 0xFFFFFFFF, b & 0xFFFFFFFF, c))
        self.w32(QUEUE + 0x604, n + 1)
        self.steps(steps)

    def turn(self, p, k, v, steps=1):
        """setting k of pad p by hand: as page2.c hands it on (the entry first), then the knob's own message"""
        self.s.call(self.sym["pf_ensure"] | 1, self.cell(p), IDS[k])
        self.msg(SET, p, IDS[k], v, steps=steps)

    def screen(self, n, steps=3):
        assert self.s.call(0x0809EAEC, APP, n, 0, 0)[0], self.s.b.crashes
        self.steps(steps)

    def show(self, p):
        """pad p's page (Main) on the screen"""
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, (p >> 2) << 4 | p & 3))
        self.screen(0x18, 5)

    def cc(self, ch, num, v, steps=1):
        """a controller's bytes in the MIDI input's ring (channel 0..15), then `steps` frames"""
        h = self.r32(MIDI + 0x204)
        for k, b in enumerate((0xB0 | ch, num, v)):
            self.uc.mem_write(MIDI + ((h + k) & 0x1FF), bytes([b]))
        self.w32(MIDI + 0x204, h + 3)
        self.steps(steps)

    def data(self, b):
        self.uc.mem_write(SCRATCH + 0xB00, b)
        return SCRATCH + 0xB00

    def text(self, at, v):
        self.uc.mem_write(SCRATCH + at, v.encode() + b"\0")
        return SCRATCH + at

    def in_app(self, fn, *args, steps=1):
        """fn(app, ...) in the GUI task's own frame, where the app takes a message (so it may wait for the audio task)"""
        def take():
            uc = self.uc
            if self.r16(uc.reg_read(UC_ARM_REG_R1)) == 0x7E00:
                for reg, v in zip((UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
                    uc.reg_write(reg, v)
                uc.reg_write(UC_ARM_REG_PC, fn | 1)
        self.e.stubs[0x080A1718] = take
        self.uc.ctl_flush_tb()
        self.msg(0x7E00, 0, steps=1)
        del self.e.stubs[0x080A1718]
        self.steps(steps - 1)

    def pick(self, p, name, multi=0, steps=1):
        """a WAV (multi: a folder) picked in the browser for pad p"""
        self.uc.mem_write(SCRATCH + 0x3C0, struct.pack("<IH", 0x080EAF38, (p >> 2) << 4 | p & 3))
        self.in_app(0x080A0AC8, self.text(0x900, name), SCRATCH + 0x3C0, multi, steps=steps)

    def ended(self, limit=400):
        """frames until the .clip is done -> its status (0: all well)"""
        for _ in range(limit):
            if self.s.call(self.sym["sl_result"] | 1, SCRATCH + 0xE00)[1]:
                return self.r8(SCRATCH + 0xE02)
            self.steps(1)
        return None

    def clip_save(self, p):
        self.s.call(self.sym["sl_save"] | 1, 0, (p >> 2) << 4 | p & 3, self.text(0x900, "0:\\Clips"), self.text(0xA00, "x"), 1)   # SL_KEEP
        assert self.ended() == 0, self.s.b.crashes
        return next(v for k, v in self.s.card.written.items() if k.endswith(b".clip"))

    def clip_load(self, p, data):
        self.s.card.files["x.clip"] = data
        self.s.call(self.sym["sl_load"] | 1, 0, (p >> 2) << 4 | p & 3, self.text(0x900, "0:\\Clips\\x.clip"))
        return self.ended()

    # ---- instructions
    def count_on(self, *names):
        """count the audio task's instructions, and those of the named functions (entry to return): .tot, .fn"""
        self.tot, self.fn, self.at = 0, {n: [] for n in names}, None
        want = {self.sym[n] & ~1: n for n in names}

        def blk(uc, a, sz, _):
            k = self.info.get((a, sz))
            if k is None:
                k = self.info[(a, sz)] = len(list(self.md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
            if self.s.b.stage == "audio":
                self.tot += k
            if self.at:
                if a == self.at[1] and uc.reg_read(UC_ARM_REG_SP) == self.at[2]:
                    self.fn[self.at[0]].append(self.at[3])
                    self.at = None
                else:
                    self.at[3] += k
            if not self.at and a in want:
                self.at = [want[a], uc.reg_read(UC_ARM_REG_LR) & ~1, uc.reg_read(UC_ARM_REG_SP), k]
        self.hook = self.uc.hook_add(UC_HOOK_BLOCK, blk)
        self.uc.ctl_flush_tb()

    def count_off(self):
        self.uc.hook_del(self.hook)

    def cost(self, name, *args, on="audio"):
        """the instructions of one call of the function made here"""
        self.count_on(name)
        assert self.s.call(self.sym[name] | 1, *args, on=on)[0], self.s.b.crashes
        self.count_off()
        return self.fn[name][0] if self.fn[name] else self.at[3]
