"""The rig of the USB-A jack's tests (test_usbsleep.py): stock's whole USB host above the port's low level (the image's own
code), its thread interrupted at random instructions by the port's own callbacks, and a MIDI device with real descriptors,
answer times and refusals, plugged and unplugged. The clock is a model (3 ns an instruction): not the unit's timing."""
import heapq
import random
import struct
import subprocess

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
from unicorn.arm_const import *  # noqa: F403

import fwrig

IMGS = {"stock": ("firmware/BLACKBOX-3.1.9.bin", None), "new": (fwrig.IMAGE, "out")}
PH, RET, SP0, ISP = 0x24009CFC, 0x0807FFF0, 0x2407F000, 0x2407A000
REGS = [globals()[f"UC_ARM_REG_R{i}"] for i in range(13)] + [UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR]
DEVD = struct.pack("<BBHBBBBHHHBBBB", 18, 1, 0x110, 0, 0, 0, 64, 0x1234, 0x5678, 0x100, 1, 2, 3, 1)
def cfgd(extra=b"", selfpw=0x80):
    itf = bytes([9,4,0,0,0,1,1,0,0, 9,0x24,1,0,1,9,0,1,1]) + bytes([9,4,1,0,2,1,3,0,0]) + bytes([7,0x24,1,0,1,0x41,0]) + \
        bytes([6,0x24,2,1,1,0, 6,0x24,2,2,2,0, 9,0x24,3,1,3,1,2,1,0, 9,0x24,3,2,4,1,1,1,0]) + \
        bytes([9,5,1,2,64,0,0,0,0, 5,0x25,1,1,1, 9,5,0x81,2,64,0,0,0,0, 5,0x25,1,1,3]) + extra
    return struct.pack("<BBHBBBBB", 9, 2, 9 + len(itf), 2, 1, 0, selfpw, 50) + itf
STR = lambda s: bytes([2 + 2 * len(s), 3]) + s.encode("utf-16le")

class Usb:
    def __init__(self, which, live=1, seed=0, lat=(10, 60), nak=0, stall_str=False, cfg=None, ns_per_ins=3.0, jitter=True):
        p, tree = IMGS[which]
        self.new = tree is not None and live
        uc = self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB); uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
        for a, n in ((0x08000000, 0x200000), (0x24000000, 0x80000), (0xE000E000, 0x1000), (0x40080000, 0x1000)): uc.mem_map(a, n)
        uc.mem_write(0x08040000, open(p, "rb").read())
        uc.mem_write(0x24000000, random.Random(5).randbytes(0x80000)); uc.mem_write(PH, bytes(0x5B0))   # .bss: zeroed at reset
        if tree:
            uc.mem_write(0x08100000, open("out/BBEXTRA.BIN", "rb").read())
            self.sym = {q[2]: int(q[0], 16) for q in (l.split() for l in subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True).stdout.splitlines()) if len(q) == 3}
        self.rng = random.Random(seed); self.t = 0.0; self.busy = 0.0; self.ev = []; self.k = 0; self.q = []; self.lat, self.nak, self.stall = lat, nak, stall_str
        self.cfg = cfg or cfgd(); self.ns = ns_per_ins / 1000; self.jit = jitter
        self.plugged = self.port_on = False; self.gen = 0; self.addr = 0; self.setup = None; self.urb = {}; self.xfer = {}
        self.pipe = {}; self.rx = []; self.log = []; self.drops = 0; self.posts = 0; self.maxq = 0; self.rxq = []; self.inpipe = None; self.passes = 0; self.minsp = SP0; self.naps = 0
        self.isr = False; self.block = None
        s = self.h = {}
        s[0x08087B8E] = self.put; s[0x08087BE8] = self.get
        s[0x08077958] = lambda: self.delay(self.a(0) + 1, True)
        s[0x08088D10] = self.ret; s[0x08088A44] = lambda: self.delay(self.a(0), False); s[0x08088E7C] = lambda: self.ret(1)
        s[0x08046538] = self.submit; s[0x08046572] = lambda: self.ret(self.urb.get(self.a(1), 0))
        s[0x08046478] = self.start; s[0x08046492] = self.ret; s[0x080464AC] = lambda: self.ret(1)
        s[0x080464E8] = self.openp; s[0x0804651E] = self.ret; s[0x080464DC] = lambda: self.ret(self.xfer.get(self.a(1), 0))
        s[0x080446DA] = self.midi_in; s[0x08044AC4] = self.ret
        if tree: s[self.sym["b2_live"]] = lambda: self.ret(live)
        for a, f in s.items(): uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, f: f(), f, begin=a, end=a)
        uc.hook_add(UC_HOOK_CODE, lambda *_: setattr(self, "passes", self.passes + 1), begin=0x0808953E, end=0x0808953E)
        uc.hook_add(UC_HOOK_MEM_WRITE, self.stk, begin=SP0 - 0x1000, end=SP0)
        # reset PRST falling edge -> port enabled 1..5 ms later
        uc.hook_add(UC_HOOK_MEM_WRITE, self.hprt, begin=0x40080440, end=0x40080443)
        # init as stock: USBH_Init's own state reset + fields, then the MIDI class registered (its table lives at 0x24000100+)
        self.call(0x080893B4, PH)
        for o in (0x320, 0x321, 0x322, 0x323): uc.mem_write(PH + o, b"\0")
        C = self.C = 0x24050000; uc.mem_write(C, bytes(uc.mem_read(0x080F1E18, 0x20)))
        for o, v in ((0x598, 0x08046315), (0x59C, 0x24000100), (0x594, 0x2400A2A4), (0x540, 0), (0x544, 1), (0x538, C), (0x53C, 0)): uc.mem_write(PH + o, struct.pack("<I", v))
        uc.mem_write(0x2400A2A4, struct.pack("<I", 0x40080000)); uc.mem_write(0x40080000, bytes(0x1000)); uc.mem_write(0x2400A2A4 + 0x2C0, struct.pack("<I", PH))
        self.q = []
        self.at(1000, self.sof)
        for r, v in ((UC_ARM_REG_SP, SP0), (UC_ARM_REG_LR, RET | 1), (UC_ARM_REG_R0, PH), (UC_ARM_REG_PC, 0x08089B58 | 1)): uc.reg_write(r, v)
        self.ctx = [uc.reg_read(r) for r in REGS]; self.blocked = None
    def stk(self, uc, acc, addr, size, val, u):
        if not self.isr: self.minsp = min(self.minsp, addr)
    def a(self, i): return self.uc.reg_read(REGS[i])
    def ret(self, v=0):
        self.uc.reg_write(UC_ARM_REG_R0, v); self.uc.reg_write(UC_ARM_REG_PC, self.uc.reg_read(UC_ARM_REG_LR))
    def at(self, dt, f): self.k += 1; heapq.heappush(self.ev, (self.t + dt, self.k, f))
    def call(self, fn, *a):
        uc = self.uc
        for r, v in zip(REGS, a): uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, ISP); uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(fn | 1, RET, count=200000)
        assert uc.reg_read(UC_ARM_REG_PC) == RET, hex(uc.reg_read(UC_ARM_REG_PC))
    def interrupt(self, fn, *a):
        self.isr = True; keep = [self.uc.reg_read(r) for r in REGS]; self.call(fn, *a)
        for r, v in zip(REGS, keep): self.uc.reg_write(r, v | 1 if r == UC_ARM_REG_PC else v)
        self.isr = False
    # the queue (16)
    def put(self):
        self.posts += 1
        if len(self.q) < 16: self.q.append(self.a(1)); self.maxq = max(self.maxq, len(self.q)); self.ret(0)
        elif self.isr: self.drops += 1; self.ret(255)
        else: self.drops += 1; self.blocked = ("full", self.t + 1000); self.uc.emu_stop()       # the thread waits a tick for room
    def get(self):
        if self.q: self.give()
        else: self.blocked = ("empty", None); self.uc.emu_stop()
    def give(self):
        m = self.q.pop(0); e = self.a(0); self.uc.mem_write(e, struct.pack("<III", 16, m, 0)); self.ret(e)
    def delay(self, ticks, spin):
        if self.isr: raise AssertionError("a wait in an interrupt")
        end = (int(self.t / 1000) + ticks) * 1000.0
        self.naps += not spin; self.blocked = ("spin" if spin else "nap", end); self.uc.emu_stop()
    # the port and the device
    def hprt(self, uc, acc, addr, size, val, u):
        was = struct.unpack("<I", uc.mem_read(0x40080440, 4))[0]
        if was & 0x100 and not val & 0x100 and self.plugged:
            g = self.gen; self.addr = 0
            self.at(self.rng.uniform(1000, 5000), lambda: self.plugged and g == self.gen and self.enable())
    def enable(self): self.port_on = True; self.interrupt(0x08089BA6, PH)
    def start(self): self.ret(0)
    def openp(self): self.pipe[self.a(1)] = self.a(2); self.ret(0)
    def sof(self):
        if self.port_on: self.interrupt(0x08089B84, PH)
        self.at(1000, self.sof)
    def plug(self): self.plugged = True; self.gen += 1; self.log.append((self.t, "plug")); self.interrupt(0x08089BC6, PH)
    def unplug(self):
        self.plugged = self.port_on = False; self.gen += 1; self.log.append((self.t, "unplug")); self.urb = {}; self.xfer = {}
        self.interrupt(0x08089BBE, PH); self.interrupt(0x08089BEA, PH)
    def submit(self):
        uc = self.uc; pipe, d, ty, tok = self.a(1), self.a(2), self.a(3), struct.unpack("<IIII", uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 16))
        token, buf, ln = tok[0] & 0xFF, tok[1], tok[2] & 0xFFFF
        self.urb[pipe] = 0; self.xfer[pipe] = 0
        g = self.gen; self.ret(0)
        if not self.port_on: return                                              # nobody there: no answer, the core reports errors
        if ty == 2 and d: self.inpipe = (pipe, buf, ln); self.feed(); return     # MIDI in: NAK until there is something
        data = b""
        if token == 0: self.setup = bytes(uc.mem_read(buf, 8)); st = 1
        elif d == 0: st = 1
        else:
            data, st = self.answer(ln)
            if st == 1: uc.mem_write(buf, data)
        naks = self.rng.randrange(self.nak + 1) if self.nak and token else 0
        t = self.rng.uniform(*self.lat)
        def nak(n):
            if g != self.gen: return
            if n:
                self.urb[pipe] = 2
                self.interrupt(0x08089C26, PH)
                if d: self.at(self.rng.uniform(8, 20), lambda: nak(n - 1))       # the core polls an IN again by itself
                return                                                            # an OUT is sent again by the thread
            self.urb[pipe] = st; self.xfer[pipe] = len(data); self.interrupt(0x08089C26, PH)
        self.at(t, lambda: nak(naks if d else (1 if naks and self.rng.random() < 0.3 else 0)))
    def answer(self, ln):
        s = self.setup
        if not s: return b"", 1
        rt, rq, val, idx, wl = struct.unpack("<BBHHH", s)
        if rq == 6 and rt == 0x80:
            k = val >> 8
            if k == 1: d = DEVD
            elif k == 2: d = self.cfg
            elif k == 3:
                if self.stall: return b"", 5
                d = STR({0: "\u0409", 1: "Maker", 2: "Midi thing", 3: "0001"}.get(val & 255, "x"))
            else: return b"", 5
            return d[:min(ln, wl)], 1
        return b"", 1
    def feed(self):
        if self.inpipe and self.rxq and self.port_on:
            pipe, buf, ln = self.inpipe; d = self.rxq.pop(0); self.inpipe = None; g = self.gen
            def done():
                if g != self.gen: return
                self.uc.mem_write(buf, d); self.urb[pipe] = 1; self.xfer[pipe] = len(d); self.interrupt(0x08089C26, PH)
            self.at(20, done)
    def midi(self, d): self.rxq.append(d); self.feed()
    def midi_in(self):
        b = bytes(self.uc.mem_read(self.a(1), 4)); self.rx.append((self.t, b)); self.ret(0)
    def state(self): return self.uc.mem_read(PH, 1)[0]
    def run(self, until):
        uc = self.uc
        while self.t < until:
            while self.ev and self.ev[0][0] <= self.t: heapq.heappop(self.ev)[2]()
            if self.blocked:
                k, end = self.blocked
                nxt = self.ev[0][0] if self.ev else until
                if k == "empty":
                    if self.q: self.blocked = None; self.give(); continue
                    self.t = min(max(nxt, self.t), until) if nxt > self.t else self.t; 
                    if nxt >= until: self.t = until; break
                    continue
                if k == "full" and len(self.q) < 16: self.q.append(self.a(1)); self.blocked = None; self.ret(0); continue
                go = min(end, nxt, until)
                if k == "spin": self.busy += go - self.t
                self.t = max(go, self.t)
                if self.t >= end:
                    self.blocked = None; self.ret(255 if k == "full" else 0)
                elif self.t >= until: break
                continue
            n = self.rng.randrange(1, 120) if self.jit else 100
            pc = uc.reg_read(UC_ARM_REG_PC)
            uc.emu_start(pc | 1, 0, count=n)
            self.t += n * self.ns; self.busy += n * self.ns
