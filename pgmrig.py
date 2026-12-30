"""PGM Out's tests' shared rig (test_pgm*.py, src/pgm.c): bigrig.py's unit (the whole firmware: boot, the three tasks; Booted: a
card in memory it is switched on with), the Tools screen turned as its list tells the view, and the three places MIDI leaves by,
each read as what is plugged there would:
  din[0], din[1]  the serial ports (the two jacks): the bytes stock gives their DMA, whole blocks' messages at a time
  usba            the USB-A jack: stock's own consumer of its ring (FUN_08044AC4, the USB class' millisecond) once a block
  computer        the power jack's port: the words usbdev.c puts in its endpoint's FIFO, the port held up and free"""
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn import arm_const
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC

import fwrig
from bigrig import Big, Booted, check, end, forked, together  # noqa: F401

APP, DISK, SCRATCH, ENGINE = fwrig.APP, fwrig.DISK_OBJ, fwrig.SCRATCH, fwrig.ENGINE
P_PGM, P_PGMCH, P_MIDIOUT, P_USBOUT = 0xB1, 0xB3, 0x71, 0x7B
MIDI_ROWS = [0x76, 0xE2, 0x79, 0xD3, 0x71, 0x7B, 0x1F0]
SETTINGS, EQ = APP + 0x8C90, APP + 0x1840 + 0x17B0
CHANGED = APP + 0x8CC4
MIDI, MIDI_END = 0x24002E88, 0x24002E88 + 0x6888
SEND, UART_DMA, CONSUME, PACK, PUMP = 0x08044A0E, 0x08081590, 0x08044AC4, 0x08044896, 0x08044AD8
SHOW, LIST = 0x0809EAEC, 0x1FA58 + 0x218
TOOLS = 0x1FA58
FIFO1, DIEPCTL1, AHB1ENR, USBDEV = 0x40042000, 0x40040920, 0x580244D8, 0x38800680
TICK = 0x0807794C
PGM_XML = r' (pgmout|pgmch)="([^"]*)"'


class Out:
    """what leaves the unit; mixed into Big and Booted"""

    def listen(self):
        s, uc, e = self.s, self.uc, self.e
        self.din, self.usba, self.computer, self.sends = [[], []], [], [], []
        self.plugged = True
        uarts = {}
        self.primask_ops()
        one = e.stubs[TICK]
        mine = range(*(self.S.get(n, 0) & ~1 for n in ("pgm_register", "pgm_look"))) if "pgm_look" in self.S else ()

        def tick():                                      # HAL_GetTick, one a call in fwrig.py: for pgm.c by the audio blocks (128 / 48 ms)
            at = uc.reg_read(UC_ARM_REG_LR)
            if at in mine or mine and 0 <= at - mine.stop < 0x100:
                return e.ret(int(s.blocks * 8 / 3))
            one()
        e.stubs[TICK] = tick
        if not any(a <= FIFO1 <= b for a, b, _ in uc.mem_regions()):
            uc.mem_map(0x40040000, 0x10000)                                  # the power jack's USB controller

        def dma():
            port = uarts.setdefault(e.arg(0), len(uarts))
            self.din[port].append((s.blocks, bytes(uc.mem_read(e.arg(1), e.arg(2) & 0xFFFF))))
            e.ret(0)
        e.stubs[UART_DMA] = dma
        block = s.audio_block

        def audio(*a, **k):
            if self.plugged:                                                 # the computer's port up, its endpoint free
                uc.mem_write(AHB1ENR, struct.pack("<I", e.r32(AHB1ENR) & 0xFFFFFFFF | 1 << 25))
                uc.mem_write(USBDEV + 10, b"\3\1")                           # RUNNING, configured
                uc.mem_write(DIEPCTL1, bytes(4))
            ok = block(*a, **k)
            if self.plugged:
                at = SCRATCH + 0x7F0
                uc.mem_write(at, bytes(8))
                assert s.call(CONSUME, at, at + 4, on="audio")[0]
                p, n = struct.unpack("<IH", uc.mem_read(at, 6))
                if n:
                    self.usba.append((s.blocks, bytes(uc.mem_read(p, n))))
            return ok
        s.audio_block = audio
        uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, acc, a, sz, v, d: self.computer.append((s.blocks, struct.pack("<I", v & 0xFFFFFFFF))),
                    begin=FIFO1, end=FIFO1 + 3)
        uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: self.sends.append((s.blocks, s.running, bytes(uc.mem_read(e.arg(1), 5)), e.arg(2), e.arg(3))),
                    begin=SEND, end=SEND)
        uc.ctl_flush_tb()
        return self

    def primask_ops(self):
        """emu.py's stand-in for PRIMASK (the core here has none), for pgm.c's in bank 2 as well: the same `primask`"""
        e, uc = self.e, self.uc
        lo = self.S.get("pgm_look", 0) & ~1
        code = bytes(uc.mem_read(lo, 0x200)) if lo else b""
        regs = [getattr(arm_const, f"UC_ARM_REG_R{n}") for n in range(13)]

        def on(at, size, f):
            def op():
                f()
                uc.reg_write(UC_ARM_REG_PC, at + size | 1)
            e.stubs[at] = op
        for o in range(0, len(code) - 3, 2):
            h0, h1 = struct.unpack_from("<HH", code, o)
            if h0 == 0xF3EF and h1 & 0xF0FF == 0x8010:
                on(lo + o, 4, lambda rd=regs[h1 >> 8 & 15]: uc.reg_write(rd, e.primask))
            elif h0 & 0xFFF0 == 0xF380 and h1 == 0x8810:
                on(lo + o, 4, lambda rn=regs[h0 & 15]: setattr(e, "primask", uc.reg_read(rn) & 1))
            elif h0 == 0xB672:
                on(lo + o, 2, lambda: setattr(e, "primask", 1))

    def quiet(self):
        for x in (*self.din, self.usba, self.computer, self.sends):
            x.clear()

    def went(self):
        """-> the bytes each serial port, the USB-A jack and the computer got"""
        return tuple(b"".join(b for _, b in x) for x in (*self.din, self.usba, self.computer))

    def programs(self):
        """the Program Changes given to stock's send: [(channel, program)] as a musician counts them"""
        return [((m[0] & 15) + 1, m[1] + 1) for _, _, m, _, _ in self.sends if m[0] & 0xF0 == 0xC0]

    # ---- the Tools screen (test_monmode.py)
    def tools(self, tab=2):
        self.gui(SHOW, APP, 0x2C, 0, 0)
        self.step(3, 1)
        g = self.r32(0x24002E6C)
        self.uc.mem_write(g + TOOLS + 0xA5E0, bytes([tab]))
        self.gui(SHOW, APP, 0x25, 0, 0)
        self.step(3, 1)
        return self.rows()

    def rows(self):
        at = self.r32(0x24002E6C) + LIST
        return [(i, self.r32(at + k * 0x328 + (0x154 if i == P_PGMCH else 0x158))) for k in range(self.r32(at + 0x9868))      # (a
                for i in (self.e.r16(at + k * 0x328 + 0x40C),)]                                                 # number, a list)

    def two(self):
        """what PGM Out's row and PGM Ch's read"""
        return [v for i, v in self.tools() if i in (P_PGM, P_PGMCH)]

    def turn(self, pid, value, wait=0):
        """the row of that id turned to `value`, as the list tells the view (notify 0x3c) -> what the row reads next"""
        g = self.r32(0x24002E6C)
        row = [i for i, _ in self.rows()].index(pid)
        for o in (0x986C, 0x9884):
            self.uc.mem_write(g + LIST + o, struct.pack("<I", row))
        self.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x3C, 0, 0x080CFBA4, 0, 0, value, pid, 0))
        self.gui(self.r32(self.r32(g + TOOLS) + 0x30) & ~1, g + TOOLS, SCRATCH + 0x7C0)
        self.step(1, 1)
        self.wait(wait)
        return dict(self.rows()).get(pid)

    def wait(self, ms):
        """that long, a GUI frame every sixth block (62 a second)"""
        for n in range(int(ms * 3 / 8 + 0.999)):
            self.step(1, 1 if n % 6 == 5 else 0)
        self.step(1, 1)

    # ---- the project
    def eq(self):
        return self.entries(EQ)

    def entries(self, store):
        at, n = self.r32(store + 4), self.e.r16(store + 0xA)
        return [(self.e.r16(at + 8 * i), self.r32(at + 8 * i + 4)) for i in range(n)]

    def saved(self):
        """the project as Save writes it: the app's records to the disk task's own, then savexml"""
        assert self.s.call(0x08090704, self.r32(DISK + 0x2BC), APP + 0x1840)[0]
        ran, one, x = self.s.save_project()
        assert ran and one, self.s.b.crashes
        return x

    def reg(self, pid):
        rec = bytes(self.uc.mem_read(self.r32(0x2401F4FC) + 0x1C * pid, 0x1C))
        return rec if any(rec) else None

    def gets(self, xml, name=b"Boot"):
        """a project loaded as the Projects screen asks for it"""
        assert self.s.request_load(xml, name)[0]
        self.step(20, 1)

    def new(self, name=b"Fresh"):
        """New, as the Projects screen makes one of that name"""
        self.uc.mem_write(SCRATCH + 0x700, name + b"\0")
        self.gui(0x0809E160, APP, SCRATCH + 0x700)
        self.step(40, 1)


class Unit(Out, Big):
    pass


class On(Out, Booted):
    """switched on with that card; `listen` first, so nothing sent on the way up is missed"""

    def __init__(self, files):
        super().__init__(files)
        self.listen()


def said(xml):
    """the two attributes in a saved project: {name: value}"""
    return dict(re.findall(PGM_XML, xml.decode("utf-8")))


def with_pgm(xml, pgm=None, ch=None):
    """the project with those two attributes in its EQ record's <params>, as savexml writes them (without them: as an older one)"""
    x = xml.decode("utf-8")
    m = re.search(r'<cell [^>]*type="eq"[^>]*>\s*<params [^>]*?(?=\s*/>|>)', x)
    assert m, "no EQ record"
    a = re.sub(PGM_XML, "", m.group(0))
    a += "".join(f' {k}="{v}"' for k, v in (("pgmout", pgm), ("pgmch", ch)) if v is not None)
    return (x[:m.start()] + a + x[m.end():]).encode()


__all__ = [n for n in dir() if not n.startswith("__")]
