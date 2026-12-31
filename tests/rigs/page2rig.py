"""The rig of the pad view's second pages' tests (test_page2*.py): the whole firmware (fwrig.Sim), a project with one pad of each of
the nine kinds, real taps (the touch driver's answer), encoder turns in the firmware's own event ring, the buttons as the app's
message, MIDI bytes in the input's ring, and what the LCD's two layers show."""
import os
import re
import struct
import sys

import fwrig  # noqa: E402
import paths  # noqa: E402
from fwrig import APP, SCRATCH  # noqa: E402
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1  # noqa: E402

W, H, DMA2D, FRAMES = 320, 240, 0x52001000, 48000
PV, MV = 0x732D8, 0x83F58                       # the pad view and the MOD page's, from the GUI object
BIG, KNOB = 0xA5E8, 0x3D0                       # the eight-knob page; a knob from its + 0x40 on
RING, MIDI = 0x2400A9C0, 0x24002E88             # the events' ring; the MIDI input's
SAVED = [("gaindb", -6000), ("dualfilcutoff", 0), ("res", 200), ("pitch", 0), ("lfowave", 4), ("lforate", 600), ("lfoamount", 300)]
# name: row, column, cell mode, more settings, has a WAV
KINDS = {"sample": (0, 0, 0, (), 1), "multi": (0, 1, 0, (("multisammode", 1),), 1), "clip": (0, 2, 1, (), 1), "slicer": (0, 3, 2, (), 1),
         "chopshop": (1, 0, 2, (("chopshop", 1),), 1), "granular": (1, 1, 3, (), 1), "osc": (1, 2, 0, (("oscshape", 1),), 0),
         "wavetable": (1, 3, 0, (("wtwave", 1),), 0), "empty": (2, 0, 0, (), 0)}
MAIN2 = ["CUTOFF", "MODE", "RES", "FILTER", "SYNC", "SEND", "FEEDBACK", "MODE"]
IDS2 = [0x0EB, 0x0ED, 0x0EC, 0x0EE, 0x182, 0x194, 0x183, 0x17D]
DEF2 = [1000, 0, 500, 0, 8, 0, 400, 0]
TOP2 = [1000, 3, 1000, 2, 16, 1000, 1000, 4]
# the delay's Mode Off, Normal or PingPong: Time, not Sync, is on the fifth
AT_TIME, TIME_ID, TIME_DEF, TIME_TOP = 4, 0x184, 235, 535
MAIN3 = MAIN2[:4] + ["TIME"] + MAIN2[5:]
IDS3 = IDS2[:4] + [TIME_ID] + IDS2[5:]
DEF3 = DEF2[:4] + [TIME_DEF] + DEF2[5:]         # a pad that holds none of them: the delay's Mode is Off
LFO2 = ["2 WAVE", "2 RATE", "2 TRIG", "2 OFFSET", "3 WAVE", "3 RATE", "3 TRIG", "3 OFFSET"]
SYNC = ["1/64", "1/32", "1/16", "1/8T", "1/16D", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D", "1/2", "1/2D", "1 bar", "2 bar", "4 bar", "8 bar"]
LISTS = {1: ["Low", "Band", "High", "Notch"], 3: ["Off", "On", "Delay"], 4: SYNC, 7: ["Off", "Normal", "Sync", "PingPong", "PP Sync"]}
MS = [*range(5, 100), *range(100, 300, 2), *range(300, 1000, 5), *range(1000, 2000, 10), *range(2000, 4001, 20)]          # Time's list


def is_free(mode):
    """the delay's Mode has its time in ms: Off, Normal, PingPong"""
    return mode in (0, 1, 3)


def says(i, v, free=0):
    """Main+'s knob i at v, as its text says it; free: the delay's Mode is Off, Normal or PingPong"""
    if free and i == AT_TIME:
        return f"{MS[v]} ms"
    return LISTS[i][v] if i in LISTS else f"{v / 10:.1f}%"


fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        fails.append(label)


def done():
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


class Unit:
    def __init__(self, b2live=True, mods=()):
        """mods: (setting's name in preset.xml, source, slot, amount) on every pad"""
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live, {"s.wav": fwrig.wav16(FRAMES, seed=3)})
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        block = s.audio_block

        def audio(count=400_000_000):
            self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
            return block(count)
        s.audio_block = audio
        try:
            self.uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0x3FF)
        self.uc.hook_add(UC_HOOK_MEM_READ, self._idle, begin=DMA2D, end=DMA2D + 0x3FF)
        self.lcd, self.shown, self.fingers = [bytes(W * H)] * 2, [0, 0], []
        self.e.stubs[0x08042548] = self._touches
        self.e.stubs[0x0807C4D8] = lambda: self.e.ret(1)    # an I2C read (HAL): no chip answers here, so its 3 s time-out at once
        self.uc.hook_add(UC_HOOK_CODE, self._lcd, begin=0x0808F7E8, end=0x0808F7E8)
        ran, one, boot = s.save_project()
        assert ran and one
        s.settle(3)
        x = boot.decode()
        for r, c, mode, sets, wav in list(KINDS.values())[:-1]:
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
            ind, prm = m.group(1), m.group(2)
            for k, v in SAVED + list(sets) + [("cellmode", mode)]:
                prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
                prm = prm if n else f'{k}="{v}" ' + prm
            sl = "<slices>" + "".join(f'<slice pos="{k * FRAMES // 16}"/>' for k in range(16)) + "</slices>" if mode == 2 else "<slices/>"
            ms = "".join(f'{ind}<modsource dest="{d}" src="{src}" slot="{k}" amount="{a}"/>\n' for d, src, k, a in mods)
            t = 'filename="\\\\Kit\\\\s.wav" type="sample"' if wav else 'filename="" type="samtempl"'
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" {t}>\n{ind}<params {prm}/>\n{ms}{m.group(3)}{sl}')
        self.xml = x
        self.load(x)
        self.gui = self.r32(0x24002E6C)
        self.pv = self.gui + PV
        self.dis, self.size, self.cnt, self.poll = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, None, 0
        self.j3 = 0
        if b2live and "p2_built" in self.e.sym:
            self.j3 = s.call(self.e.sym["j3_block_b2"] | 1)[1]

    def load(self, x):
        assert self.s.request_load(x.encode())[0]
        for k in range(80):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes
        self.steps(20)

    # ---- memory
    def r32(self, a): return struct.unpack("<I", self.uc.mem_read(a, 4))[0]
    def r16(self, a): return struct.unpack("<H", self.uc.mem_read(a, 2))[0]
    def r8(self, a): return self.uc.mem_read(a, 1)[0]
    def w32(self, a, v): self.uc.mem_write(a, struct.pack("<I", v))
    def cstr(self, a): return bytes(self.uc.mem_read(a, 32)).split(b"\0")[0].decode("latin1")

    # ---- the board
    def _touches(self):
        b = struct.pack("<H2x", len(self.fingers))
        for x, y in self.fingers:
            b += struct.pack("<hhB7x", x, y, 0)
        self.uc.mem_write(self.e.arg(1), b)
        self.e.ret(1)

    def _idle(self, uc, acc, addr, size, value, _):          # the start bit and the interrupt flag's clear: at once
        v = self.r32(addr)
        if addr == DMA2D and v & 1 or addr in (DMA2D + 0x1C, DMA2D + 0x24) and v & 0x20:
            self.w32(addr, v & ~(1 if addr == DMA2D else 0x20))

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
        self.w32(DMA2D + 4, 2)

    def _lcd(self, uc, a, sz, d):
        surf, layer = uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1) & 1
        self.lcd[layer] = bytes(uc.mem_read(self.r32(surf), W * H))
        self.shown[layer] += 1

    # ---- the hand
    def steps(self, n=4):
        for _ in range(n):
            assert self.s.step(), self.s.b.crashes

    def tap(self, x, y, n=5, down=1):
        self.fingers = [(x, y)]
        self.steps(down)
        self.fingers = []
        self.steps(n)

    def rect(self, w): return struct.unpack("<4i", self.uc.mem_read(w + 4, 16))
    def on(self, w, n=5):
        x, y, ww, h = self.rect(w)
        self.tap(x + ww // 2, y + h // 2, n)

    def turn(self, i, d):
        """encoder i (0..3) turned by d, as the driver puts it in the ring"""
        k = self.r32(RING + 0xA67C)
        self.uc.mem_write(RING + 0x9A78 + (k & 0x7F) * 0x18, struct.pack("<HHIHHhHhH4x", 0x32, 0, 0x080CFBA4, 0, 0, i, 0, d, 0))
        self.w32(RING + 0xA67C, k + 1)

    def enc(self, i, d, n=2):
        self.turn(i, d)
        self.steps(n)

    def key(self, code, arg=0, n=5):
        """a button's message to the app (FUN_080a2e60): 7 BACK, 0xc INFO, 0xf9 the screens' buttons"""
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", code, 0, 0x080CFBA4, 0, 0, arg, 0, 0))
        assert self.s.call(0x080A2E60, APP, SCRATCH + 0x7C0)[0], self.s.b.crashes
        self.steps(n)

    def midi(self, *d, n=4):
        k = self.r32(MIDI + 0x204)
        for i, b in enumerate(d):
            self.uc.mem_write(MIDI + ((k + i) & 0x1FF), bytes([b]))
        self.w32(MIDI + 0x204, k + len(d))
        self.steps(n)

    def pick(self, kind):
        r, c = KINDS[kind][:2]
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, r << 4 | c))

    def screen(self, n, frames=5):
        assert self.s.call(0x0809EAEC, APP, n, 0, 0)[0], self.s.b.crashes
        self.steps(frames)

    def show(self, kind, page=0, up=0):
        """the pad's page `page` (0 Main .. 4 Conf), its second one up or not, by real taps on the tabs"""
        self.pick(kind)
        self.screen(0x18 + page)
        if self.j3 and page in (0, 2) and (self.up() == page + 1) != bool(up):     # (another page's second one can still be up)
            self.press(page)

    # ---- what is there
    def scr(self): return self.r8(APP + 0x8CA4)
    def page(self): return self.r32(self.pv + 0xF6CC)
    def tab(self, b, k): return self.pv + 0x10138 + 0x3C0 * b + 0xA0 * k
    def bar(self):
        """the tab bar shown: its number, its labels, the lit ones"""
        for b in range(3):
            if not self.r8(self.pv + 0xF6D0 + 0x378 * b + 0x30):
                t = [k for k in range(5) if self.r32(self.tab(b, k) + 0x2C)]
                return b, [self.cstr(self.tab(b, k) + 0x65) for k in t], [self.cstr(self.tab(b, k) + 0x65) for k in t if self.r8(self.tab(b, k) + 0x96)]
        return None, [], []
    def press(self, k, n=5): self.on(self.tab(self.bar()[0], k), n)
    def knob(self, i): return self.pv + BIG + 0x40 + i * KNOB
    def names(self): return [self.cstr(self.knob(i) + 0x1F8 + 0x31) for i in range(8)]
    def texts(self): return [self.cstr(self.knob(i) + 0xA0 + 0x31) for i in range(8)]
    def vals(self): return [self.r32(self.knob(i) + 0x98) for i in range(8)]
    def ids(self): return [self.r16(self.knob(i) + 0x94) for i in range(8)]
    def live(self, i): return not self.r8(self.knob(i) + 0x30)
    def sel(self): return self.r32(self.pv + BIG + 0x3160)
    def block(self): return self.r32(self.pv + BIG + 0x3C)
    def cell(self): return self.r16(self.pv + 0xD814)
    def store(self): return self.s.call(0x08098D0C, APP, self.pv + 0xD810)[1]
    def entries(self):
        st = self.store()
        return [struct.unpack("<HHi", self.uc.mem_read(self.r32(st + 4) + 8 * i, 8))[::2] for i in range(self.r16(st + 0xA))]
    def slots(self):
        """the pad's modulation slots: {(setting, slot): (source, amount)}"""
        st = self.store()
        a, o = self.r32(st + 0x10), {}
        for i in range(self.r16(st + 0x14)):
            amt, src, dest, k = struct.unpack("<iHHh", self.uc.mem_read(a + 12 * i, 10))
            o[dest, k] = src, amt
        return o
    def boxes(self):
        """the lit "..." boxes of the eight knobs: (knob, slot)"""
        return [(i, k) for i in range(8) for k in range(3) if self.r32(self.pv + BIG + 0x2A80 + 0xDC * i + 0x38 * (2 - k) + 0x68) == 10]
    def title(self): return self.cstr(self.gui + MV + 0x510 + 0x65)
    def p2(self): return tuple(self.uc.mem_read(self.j3 + self.P2, 4)) if self.j3 else (0, 0, 0, 0)
    def up(self): return self.p2()[0]
    P2 = 0

    # ---- pictures
    def pic(self): return bytes(b or a for a, b in zip(*self.lcd))
    def redrawn(self):
        """every pixel drawn again: the root's two whole-redraw flags, as a new screen leaves them"""
        self.uc.mem_write(self.gui + 0x2B8, b"\1\1")
        self.steps(2)
        return self.pic()
    def image(self):
        from PIL import Image
        im = Image.frombytes("P", (W, H), self.pic())
        pal = [0] * 768
        a = self.e.sym.get("padcol_argb", 0) & ~1
        for i in range(74):
            v = self.r32(0x24000000 + 4 * i if i < 34 else a + 4 * (i - 34)) if i < 34 or a else 0
            pal[3 * i:3 * i + 3] = [v >> 16 & 255, v >> 8 & 255, v & 255]
        im.putpalette(pal)
        return im.convert("RGB")

    # ---- GUI instructions a frame, the DMA2D polls left out (as test_guiframe.py counts them)
    def _blk(self, u, a, sz, _):
        if self.cnt is None or self.s.b.stage != "gui":
            return
        if a == 0x0807ABC2 and not self.poll:
            self.poll = u.reg_read(UC_ARM_REG_LR) & ~1
        if self.poll:
            if a != self.poll:
                return
            self.poll = 0
        n = self.size.get((a, sz))
        if n is None:
            n = self.size[(a, sz)] = sum(1 for _ in self.dis.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        self.cnt += n
    def frames(self, n):
        h = self.uc.hook_add(UC_HOOK_BLOCK, self._blk)
        self.uc.ctl_flush_tb()
        out = []
        for _ in range(n):
            self.cnt = 0
            self.steps(1)
            out.append(self.cnt)
        self.cnt = None
        self.uc.hook_del(h)
        return out


def cvalue(expr, header):
    """a constant of the sources, from the compiler; 0 when the header has it not (2.8)"""
    import subprocess
    r = subprocess.run(["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-S", "-o", "-", "-I.", "-Isrc", "-x", "c", "-"], capture_output=True, text=True,
                       input=f'#include <stddef.h>\n#include "{paths.source(header)}"\nunsigned value = {expr};\n')
    m = re.search(r"value:\n\s*\.(?:word|space)\s+(\d+)", r.stdout)
    return 0 if r.returncode else 0 if ".space" in m.group(0) else int(m.group(1))


Unit.P2 = cvalue("J3_PAGE2", "j3.h")


class Captions(Unit):
    """The words under Main+'s knobs, FILTER and the warning DELAY MEM FULL: when they are drawn, what is on the screen there, and
    struct pf's `full` as the test says it (`want`; None: left alone)"""
    FILTER, WARNING = ((5, 46, 84, 9), "FILTER"), ((166, 46, 84, 9), "DELAY MEM FULL")
    WHITE = 15
    J3_PF, FULL = cvalue("J3_PF", "padfx.h"), cvalue("offsetof(struct pf, full)", "padfx.h")

    def __init__(self, **k):
        super().__init__(**k)
        self.drew, self.want = [], None                     # drew: every text drawn under the knobs, the whole width
        self.uc.hook_add(UC_HOOK_CODE, self._text, begin=0x0808F23C, end=0x0808F23C)
        for f in ("p2_frame", "p2_draw"):
            if f in self.e.sym:
                self.uc.hook_add(UC_HOOK_CODE, self._full, begin=self.e.sym[f] & ~1, end=self.e.sym[f] & ~1)
        self.uc.ctl_flush_tb()
        self.line = (H - 1 - 47) * W + 242                  # where the delay's Mode's outline, when it is selected, crosses the warning
        font = bytes(self.uc.mem_read(self.r32(0x240000D0), 0x60 * 8))      # stock's 6 x 8 font: the words' pixels, worked out here
        self.px = [{(H - 1 - y - 7 + row) * W + x + 6 * n + c for n, ch in enumerate(text) for row in range(8) for c in range(6)
                    if font[(ord(ch) - 0x20) * 8 + row] & 0x80 >> c} for (x, y, w, h), text in (self.FILTER, self.WARNING)]

    def _text(self, *_):
        r = struct.unpack("<4i", self.uc.mem_read(self.e.arg(1), 16))
        if 40 <= r[1] and r[1] + r[3] <= 58 and self.r32(self.gui + 0x2B4) == self.pv:
            self.drew.append((r, self.cstr(self.e.arg(0))))

    def _full(self, *_):
        p = self.r32(self.j3 + self.J3_PF) & ~1             # (bit 0: the GUI sleeps, padfx.h PF_DOZE)
        if p > 2 and self.want is not None:
            self.uc.mem_write(p + self.FULL, struct.pack("<H", self.want))

    def under(self, p=None):
        """the white pixels under the knobs (y 40 to 57, the whole width)"""
        p = p or self.pic()
        return {k for k in range((H - 58) * W, (H - 40) * W) if p[k] == self.WHITE}

    def says(self, p=None):
        """what is under the knobs: False FILTER alone, True FILTER and DELAY MEM FULL, None anything else"""
        at, both = self.under(p), self.px[0] | self.px[1]
        return False if at == self.px[0] else True if at == both - ({self.line} if self.sel() == 7 else set()) else None

    def step(self, label, act, warned, once=None, n=6):
        """act, then FILTER is there, the warning or not (warned), and the picture is a whole redraw's. once: how many times the words are
        drawn (None: once if the warning came or went, else not at all; 1: with a knob turned, stock draws the view; False: not
        looked at)"""
        self.redrawn()
        was = self.says()
        self.drew.clear()
        act()
        self.steps(n)
        drew = list(self.drew)
        p = self.pic()
        ok = p == self.redrawn()
        words = [self.FILTER, self.WARNING][:1 + warned]
        once = int(warned is not was) if once is None else once
        check(label, self.says(p) is warned and ok and (once is False or drew == words * once), (was, self.says(p), drew, ok))

    def bit(self, kind):
        r, c = KINDS[kind][:2]
        return 1 << (4 * r + c)

    def filter(self, v, touch=True):
        """the knob Filter to v, by its encoder"""
        if touch:
            self.on(self.knob(3))
        for _ in range(9):
            if self.vals()[3] == v:
                return
            self.enc(3, 300 if self.vals()[3] < v else -300)
