"""SDRAM at boot: the regression test for CYBERBOX's boot hang (research 12-20: 381,520 B over the 64 MiB pool).

The firmware has one 64 MiB SDRAM pool (0xC0000000..0xC4000000) and two allocators on it: the permanent one
FUN_0804436c (bump up from 0xC0000000, bottom at 0x2400008C, never freed) and the heap FUN_08044404 / FUN_08044470
(down from 0xC4000000, top at 0x24000088, only tinyxml and the file reader use it, only in the disk task). Neither
returns 0: crossing the other is `b .` at 0x0808A37C, then the watchdog restarts the unit, and again.

What runs real, in one emulator per image (stock 3.1.9 and this build), from the reset handler on:
  - the reset handler's memory set-up (.data, .bss, newlib's arena) and the 35 static constructors (init_array)
  - main from its first instruction to its `bl osKernelStart` (0x08044322), on main's own stack with main's own
    arguments: HAL_Init, MPU / caches, the SDRAM controller, the peripheral inits, the display init FUN_08041a12 (four
    154,112-B frame buffers), the pots / ADC object, the engine init FUN_0804c1a4 (with JOEBOX's boot hooks in it:
    master.c, stretch.c, j3.c), the string pool, the GUI object and its constructor FUN_0808be4c, its vtable[0], the
    rest of main (the three task creations included)
  - then the GUI task from its entry 0x08043dec, on its own FreeRTOS stack, to the head of its frame loop: the GUI init
    FUN_0808b604 (vtable[1]) runs on the object the constructor built
  - the REAL FUN_0804436c / FUN_08044404 / FUN_08044470 throughout (observed, never replaced); the crash path
    0x0808A37C (the allocators' `b .`) and Error_Handler 0x0804409A stop the run and fail it
  - on this build, after the boot (bank 2 live): the booted project saved by savexml, given four samples and a note
    on each of its 80 note sequences (the shape of the 66,604-B JOEBOX 2 project the research loaded, one sample
    more), loaded through the real loader FUN_08096ad8 with the disk object's own arguments on the disk task's own
    stack; then saved again by savexml and that file loaded too (a JOEBOX 2-sized preset.xml: savexml leaves JOEBOX
    3's own settings out at their defaults, so it writes what JOEBOX 2 would for this project, research 12-20)
Stubbed or modelled (hardware the emulator does not have):
  - SystemClock_Config 0x08043e84 (PLL / voltage-scaling waits with no time-out), the audio codec / SAI init
    0x08040bcc and the MIDI UART init 0x08044da0 (HAL time-outs that end in Error_Handler): they return at once.
    Checked here: in this build those three are stock's own bytes (no JOEBOX hook in them); the research found no
    path from any of them to an SDRAM allocator (F11: only the parts run here allocate)
  - HAL_GetTick advances by one on every call, so HAL's time-outs and HAL_Delay end; the ADCs' calibration bit
    (ADCAL, CR bit 31) reads as done; other peripheral registers are plain memory, mapped on first touch (any other
    unmapped access stops the run)
  - `msr` / `mrs basepri` (FreeRTOS's critical sections): a stand-in register (the A-profile core has none)
  - the scheduler is not started. The audio task's first wake is modelled before the GUI task runs (it has the higher
    priority): the load meter's state is set up, so bank 2 is live from the GUI init on, as on the unit
  - f_open / f_read / f_write / f_close: one in-memory preset.xml (any other path: FR_NO_FILE)
  - for one extra save only (the loaded project's): j3_xml_default answers 0, so savexml writes every setting; that
    file, with CYBERBOX's own settings taken out as text, must be savexml's real one
NOT run: the audio and disk tasks' own start-up, the GUI's frames after its init, any file command but the two loads
(and the saves), the Wavetable's tables (none is taken while no pad plays one).
Checked: stock boots and leaves the free SDRAM the research measured (so the harness runs every boot allocation);
this build boots without the crash path and takes no heap doing so; its permanent use over stock stays within JOEBOX
2's plus CYBERBOX's own 16 KiB; at least 1,000,000 B stay free; the J3 block is taken once (j3_alloc) and is the one
j3_block() hands out; a JOEBOX 2-sized preset.xml then loads on the booted state, twice, and each load leaves the heap
empty and the permanent side where it was; savexml's file for that project is JOEBOX 2's (CYBERBOX's own settings,
all at their defaults, left out, and nothing else).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import re
import struct
import subprocess
import time

from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_UNMAPPED, UcError
from unicorn import arm_const
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

from emu import Emu, BASE, RET

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
ELF = "out/cave.elf"

POOL_LO, POOL_HI = 0xC0000000, 0xC4000000
TOP, LOW, HEAD = 0x24000088, 0x2400008C, 0x24002E7C      # heap top (down), permanent bottom (up), live heap list
PERM_ALLOC, SMALL_ALLOC, HEAP_ALLOC, HEAP_OK = 0x0804436C, 0x080443A8, 0x08044404, 0x0804444E
PERM_CRASH = 0x08044390                                  # FUN_0804436c's branch once the bottom passed the top
HANG = 0x0808A37C                                        # "No more extended memory": `b .`
ERROR_HANDLER = 0x0804409A                               # HAL init failure: `b .`
HAL_GETTICK = 0x0807794C
HW_INITS = {0x08043E84: "SystemClock_Config", 0x08040BCC: "audio codec / SAI init", 0x08044DA0: "MIDI UART init"}
ADC_CR = (0x40022008, 0x40022108, 0x58026008)            # ADC1, ADC2, ADC3 control registers
RESET_MEM, RESET_MAIN = 0x08040441, 0x080404BE           # the reset handler's memory set-up .. its `blx main`
MAIN, MAIN_END = 0x08044189, 0x08044322                  # main .. its `bl osKernelStart`
MSP = 0x20020000                                         # main's stack (the reset handler's second `mov sp`)
GUI_TASK, GUI_LOOP = 0x08043DED, 0x08043E26              # defaultTask: vtable[1] (GUI init), then its frame loop
DISK_TASK = 0x08043E75                                   # pcmStreamer
THREAD_DEFS, THREAD_HANDLES = 0x080CFBB0, (0x24002E78, 0x24002E74, 0x24002E70)   # main's 3 osThreadDef / handles
DISK_OBJ, FIL_PTR = 0x2401F508, 0x24020084               # the file command object; the FIL its commands use
F_OPEN, F_READ, F_WRITE, F_CLOSE = 0x08086534, 0x08086866, 0x08086A06, 0x08086D76
LOADER = 0x08096AD8
SCRATCH = 0x70000000                                     # not memory on the unit: the path string only
PRESET = b"0:/Projects/Boot/preset.xml"

STOCK_FREE = 2_146_304          # research 12-20 (fullboot.py): stock takes 64,962,560 B by the end of the GUI init
JB2_OVER_STOCK = 1_081_104      # JOEBOX 2: 66,043,664 B taken, 1,065,200 free
J3_BUDGET = 30_416              # V2.5: + 4,240 B in the J3 block (the Waveform screen's kept layers 0x1090, wtwave.c). V2.3: 24,576 + 1,600 B in the J3 block (MOD sequences 0x200 stepmod.h, SEQ source states
                                # 0x3d0 seqsrc.c, MOD page rows 0x70 seqpage.c). CYBERBOX's own: the 69 stores a pad's settings reach at 110, not 96 (+7,728 B) + the
                                # J3 block (16,400 B: 0x4010, with the FX sends' 0x2e0 and FX3 / FX4's buses, state and
                                # flanger line, 0x3200: fx34.c) = 24,128 B. Until the RAM fix (12-21) every cell store was
                                # 110 (+48,720 B; the other 366 went back to 96: patches/duck.py), and this was 53,248
FREE_MIN = 1_000_000
JB2_PROJECT = 66_604            # the JOEBOX 2 preset.xml the research loaded (301,408 B of heap at its peak)
NOTE = '<seqevent step="0" type="note" strtks="0" pitch="60" lencount="1" lentks="960"/>'
# CYBERBOX's own settings in preset.xml (the names its registrations give them: padcolour.c, name.c, chopmode.c), on
# every cell that has them; j3_xml.c leaves these out at their defaults. LFO 1 is stock's (a Sample pad's), and an
# empty pad has none, as in stock and JOEBOX 2 (only an empty Oscillator / Wavetable pad gets it: none here).
J3_ATTRS = ("color", "name1", "name2", "name3", "wtwave", "wtpos", "wtsweep", "wtdecay", "wtdetune", "oscshape",
            "oscwidth", "oscsub", "oscsync", "oscfm", "oscfmratio", "wtunison", "euclid")   # euclid: 2.5

# where main is, for the report: the stage that starts at each address
MAIN_MARKS = {0x08044188: "main: HAL / clocks / MPU / caches / peripherals", 0x08044232: "display init FUN_08041a12",
              0x08044238: "main locals, pots / ADC", 0x08044260: "engine init FUN_0804c1a4",
              0x08044264: "MIDI UART, string pool", 0x0804426E: "GUI object (0x90e78 B)",
              0x0804427A: "GUI ctor FUN_0808be4c", 0x08044280: "GUI vtable[0]", 0x08044288: "rest of main"}

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


class Boot:
    def __init__(self, image):
        e = self.e = Emu(image, ELF)
        uc = self.uc = e.uc
        for a, n in ((0x00000000, 0x10000), (0x20000000, 0x20000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                     (0x38800000, 0x1000), (POOL_LO, POOL_HI - POOL_LO), (SCRATCH, 0x1000), (0x40022000, 0x1000),
                     (0x58026000, 0x1000)):
            uc.mem_map(a, n)                    # ITCM, DTCM, SRAM1-3, SRAM4, backup SRAM, SDRAM, ADC1/2, ADC3
        e.w32(0x2405FFD0, 0)                    # the load meter's state is not up at reset (Emu sets it up)
        self.stage = "reset"
        self.perm, self.heap, self.crashes, self.wild = [], [], [], []
        self.ticks, self.mintop = 0, POOL_HI
        self.file, self.pos, self.written, self.opens = b"", 0, [], []
        self._basepri_ops(image)
        self._files()

        def gettick():
            self.ticks += 1
            e.ret(self.ticks)
        e.stubs[HAL_GETTICK] = gettick
        for a in HW_INITS:
            e.stub(a, value=0)

        def adc_calibrated(uc, acc, addr, size, val, u):
            v = struct.unpack("<I", uc.mem_read(addr & ~3, 4))[0]
            if v & 0x80000000:
                uc.mem_write(addr & ~3, struct.pack("<I", v & 0x7FFFFFFF))
        for a in ADC_CR:
            uc.hook_add(UC_HOOK_MEM_READ, adc_calibrated, begin=a, end=a + 3)

        def unmapped(uc, acc, addr, size, val, u):
            if 0x40000000 <= addr < 0x60000000:  # peripherals: plain memory
                uc.mem_map(addr & ~0xFFF, 0x1000)
                return True
            self.wild.append((self.stage, hex(addr), hex(uc.reg_read(UC_ARM_REG_PC))))
            return False
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, unmapped)

        def perm():                             # observed only: the real allocator runs (it returns the old bottom)
            self.perm.append((self.stage, (uc.reg_read(UC_ARM_REG_LR) & ~1) - 4, (e.arg(0) + 15) & ~15,
                              self.bottom()))
        e.stubs[PERM_ALLOC] = perm

        def heap():
            self.heap.append((self.stage, (uc.reg_read(UC_ARM_REG_LR) & ~1) - 4, e.arg(0)))
        e.stubs[HEAP_ALLOC] = heap

        def heap_ok():
            self.mintop = min(self.mintop, self.top())
        e.stubs[HEAP_OK] = heap_ok

        def perm_crash():
            last = f"its request {self.perm[-1][2]:,} B from {self.perm[-1][1]:#x}" if self.perm else ""
            self.crashes.append((self.stage, "the permanent allocator passed the heap's top", last))
        e.stubs[PERM_CRASH] = perm_crash

        def hang():
            self.crashes.append((self.stage, "crash path 0x0808A37C",
                                 f"called from {uc.reg_read(UC_ARM_REG_LR) - 5:#x}"))
            uc.emu_stop()
        e.stubs[HANG] = hang

        def error_handler():
            self.crashes.append((self.stage, "Error_Handler", f"called from {uc.reg_read(UC_ARM_REG_LR) - 5:#x}"))
            uc.emu_stop()
        e.stubs[ERROR_HANDLER] = error_handler

        for a, label in MAIN_MARKS.items():
            e.stubs[a] = (lambda label=label: setattr(self, "stage", label))

    def _basepri_ops(self, image):
        """`msr basepri, rn` / `msr basepri_max, rn` / `mrs rd, basepri` (FreeRTOS's critical sections) are invalid
        to the A-profile core: each runs against a stand-in register, keyed by address (emu.py does PRIMASK so)."""
        e, regs, self.basepri = self.e, [getattr(arm_const, f"UC_ARM_REG_R{n}") for n in range(13)], 0
        img = open(image, "rb").read()
        for off in range(0, len(img) - 3, 2):
            a = BASE + off
            h0, h1 = struct.unpack_from("<HH", img, off)
            if h0 & 0xFFF0 == 0xF380 and h1 in (0x8811, 0x8812) and h0 & 0xF < 13:
                def op(a=a, rn=regs[h0 & 0xF]):
                    self.basepri = self.uc.reg_read(rn) & 0xFF
                    self.uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1)
            elif h0 == 0xF3EF and h1 & 0xF0FF == 0x8011 and (h1 >> 8) & 0xF < 13:
                def op(a=a, rd=regs[(h1 >> 8) & 0xF]):
                    self.uc.reg_write(rd, self.basepri)
                    self.uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1)
            else:
                continue
            e.stubs[a] = op

    def _files(self):
        e = self.e

        def f_open():
            path = bytes(e.uc.mem_read(e.arg(1), 256)).split(b"\0")[0]
            self.opens.append(path)
            if path != PRESET:
                e.ret(4)                                    # FR_NO_FILE
                return
            self.pos = 0
            e.w32(e.arg(0) + 0x10, len(self.file))          # obj.objsize, as the reader takes it
            e.ret(0)
        e.stubs[F_OPEN] = f_open

        def f_read():
            n = min(e.arg(2), len(self.file) - self.pos)
            e.uc.mem_write(e.arg(1), self.file[self.pos:self.pos + n])
            self.pos += n
            e.w32(e.arg(3), n)
            e.ret(0)
        e.stubs[F_READ] = f_read

        def f_write():
            self.written.append(bytes(e.uc.mem_read(e.arg(1), e.arg(2))))
            e.w32(e.arg(3), e.arg(2))
            e.ret(0)
        e.stubs[F_WRITE] = f_write
        e.stubs[F_CLOSE] = lambda: e.ret(0)

    def top(self):
        return self.e.r32(TOP) & 0xFFFFFFFF

    def bottom(self):
        return self.e.r32(LOW) & 0xFFFFFFFF

    def used(self):
        return self.bottom() - POOL_LO

    def free(self):
        return self.top() - self.bottom()

    def run(self, start, until, sp, count, stage, args=()):
        """Run from start until the pc is `until`; False (and why, in self.crashes) if it does not get there."""
        uc = self.uc
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        uc.reg_write(UC_ARM_REG_SP, sp)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        self.stage = stage
        n = len(self.crashes)
        try:
            uc.emu_start(start | 1, until, count=count)
        except UcError as ex:
            self.crashes.append((self.stage, f"emulation stopped: {ex}", f"pc {uc.reg_read(UC_ARM_REG_PC):#x}"))
        if uc.reg_read(UC_ARM_REG_PC) != until and len(self.crashes) == n:
            self.crashes.append((self.stage, "did not get to its end",
                                 f"pc {uc.reg_read(UC_ARM_REG_PC):#x} after {count:,} instructions"))
        return len(self.crashes) == n

    def task_stack(self, entry):
        """The top of a task's own stack as the scheduler starts it: its TCB's pxTopOfStack plus the 17-word frame
        pxPortInitialiseStack put there (main's thread definitions are 5 words each; main kept each handle)."""
        for i, handle in enumerate(THREAD_HANDLES):
            if self.e.r32(THREAD_DEFS + 0x14 * i + 4) & 0xFFFFFFFF == entry:
                tcb = self.e.r32(handle) & 0xFFFFFFFF
                return ((self.e.r32(tcb) & 0xFFFFFFFF) + 0x44) & ~7
        raise AssertionError(f"no task with entry {entry:#x}")

    def boot(self):
        """reset -> main -> the GUI task's init; True if every part got to its end."""
        ok = self.run(RESET_MEM, RESET_MAIN, MSP, 200_000_000, "reset handler: .data / .bss / init_array")
        ok = ok and self.run(MAIN, MAIN_END, MSP, 3_000_000_000, "main")
        if ok:
            self.e.meter_up()                   # the audio task's first wake (priority 3, before the GUI task)
            ok = self.run(GUI_TASK, GUI_LOOP, self.task_stack(GUI_TASK), 2_000_000_000, "GUI task: init FUN_0808b604")
        return ok

    def by_stage(self):
        out = collections.OrderedDict()
        for stage, _, n, _ in self.perm:
            out[stage] = out.get(stage, 0) + n
        return out

    def by_site(self):
        out = collections.Counter()
        for _, site, n, _ in self.perm:
            out[site] += n
        return out


def bls(img, lo, hi):
    """(address, target) of every Thumb BL / BLX decoded in [lo, hi) of an image loaded at BASE."""
    out = []
    for at in range(lo, min(hi, BASE + len(img)) - 2, 2):
        h1, h2 = struct.unpack_from("<HH", img, at - BASE)
        if h1 >> 11 != 0x1E or h2 >> 14 != 3:
            continue
        s = (h1 >> 10) & 1
        imm = (s << 24) | ((1 - ((h2 >> 13) & 1 ^ s)) << 23) | ((1 - ((h2 >> 11) & 1 ^ s)) << 22) \
            | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        out.append((at, at + 4 + imm - ((1 << 25) if s else 0)))
    return out


def span(img, f):
    """A function's bytes: from its start to the next BL target in the image (a function only reached through a
    pointer is counted in with the one before it, which only makes the span longer)."""
    starts = sorted({t for _, t in bls(img, BASE, BASE + len(img)) if f < t < BASE + len(img)})
    return f, starts[0] if starts else f + 0x100


def worked_on(xml):
    """The booted project after a little work, the shape of the research's 66,604-B JOEBOX 2 project and one sample
    more: four pads with a sample, one note on each of the 80 note sequences. Text edits of savexml's own output."""
    s, pads = xml.decode("utf-8"), 0
    for n, (row, col) in enumerate(((0, 0), (2, 0), (1, 2), (3, 4))):
        old = f'<cell row="{row}" column="{col}" layer="0" filename="" type="samtempl">'
        pads += old in s
        s = s.replace(old, f'<cell row="{row}" column="{col}" layer="0" filename="\\\\Kit\\\\s{n}.wav" type="sample">')
    s, notes = re.subn(r'(type="noteseq">\n[^\n]*\n)( *)<sequence/>',
                       lambda m: f"{m[1]}{m[2]}<sequence>\n{m[2]}    {NOTE}\n{m[2]}</sequence>", s)
    return s.encode("utf-8"), pads, notes


def without_j3(xml):
    """preset.xml with CYBERBOX's own settings taken out of every cell's <params> (J3_ATTRS): what JOEBOX 2 writes for
    the same project. -> (that text, attributes taken out)"""
    out, gone = [], 0
    for line in xml.decode("utf-8").split("\n"):
        if "<params " in line:
            line, n = re.subn(r' (%s)="[^"]*"' % "|".join(J3_ATTRS), "", line)
            gone += n
        out.append(line)
    return "\n".join(out).encode("utf-8"), gone


def sym_range(name):
    """[start, end) of a function in out/cave.elf (nm -S)"""
    for line in subprocess.run(["arm-none-eabi-nm", "-S", ELF], capture_output=True, text=True,
                               check=True).stdout.splitlines():
        f = line.split()
        if len(f) == 4 and f[3] == name:
            return int(f[0], 16) & ~1, (int(f[0], 16) & ~1) + int(f[1], 16)
    raise AssertionError(f"no {name} in {ELF}")


# ------------------------------------------------------------------------------------------------------- the boots
t0 = time.time()
boots = {}
for name, image in (("stock", STOCK), ("CYBERBOX", IMAGE)):
    b = Boot(image)
    ok = b.boot()
    boots[name] = (b, ok)
    print(f"--- {name}: {b.used():,} B taken in {len(b.perm):,} permanent allocations, free after boot "
          f"{b.free():,} B ({b.free() / 1048576:.3f} MiB)  [{time.time() - t0:.0f} s]")
    for stage, n in b.by_stage().items():
        print(f"      {stage:50s} {n:>12,}")
    for c in b.crashes:
        print("   !!", *c)
    for w in b.wild[:5]:
        print("   !! unmapped access", *w)

stock, stock_ok = boots["stock"]
jb3, jb3_ok = boots["CYBERBOX"]
stock_img, jb3_img = open(STOCK, "rb").read(), open(IMAGE, "rb").read()
spans = [span(stock_img, f) for f in HW_INITS]
changed = [hex(a) for lo, hi in spans for a in range(lo, hi) if stock_img[a - BASE] != jb3_img[a - BASE]]
allocs = [(hex(at), hex(t)) for lo, hi in spans for at, t in bls(jb3_img, lo, hi)
          if t in (PERM_ALLOC, SMALL_ALLOC, HEAP_ALLOC)]
stubbed = ", ".join(f"{n} {lo:#x}..{hi:#x}" for n, (lo, hi) in zip(HW_INITS.values(), spans))
check(f"the hardware inits stubbed here ({stubbed}) are stock's own bytes in this build: no JOEBOX hook in them, no "
      f"SDRAM allocation", not changed and not allocs, (changed[:8], allocs[:8]))
check("stock boots to the GUI task's frame loop (reset, main, GUI init) with nothing stopping it, and takes no heap",
      stock_ok and not stock.heap, (stock.crashes, stock.wild[:3], stock.heap[:3]))
check(f"stock: free SDRAM after boot {stock.free():,} B is the {STOCK_FREE:,} B the research measured (the harness "
      f"runs every boot allocation)", stock_ok and stock.free() == STOCK_FREE, stock.free())
check("CYBERBOX boots to the GUI task's frame loop (reset, main, GUI init) without the crash path 0x0808A37C",
      jb3_ok, (jb3.crashes, jb3.wild[:3]))
check("CYBERBOX: nothing takes heap during the boot (the Wavetable's tables are taken only while a pad plays one)",
      not jb3.heap, jb3.heap[:5])
over = jb3.used() - stock.used()
check(f"CYBERBOX's permanent SDRAM over stock {over:,} B <= JOEBOX 2's {JB2_OVER_STOCK:,} + CYBERBOX's own "
      f"{J3_BUDGET:,} ({over - JB2_OVER_STOCK:+,} B against JOEBOX 2)", jb3_ok and over <= JB2_OVER_STOCK + J3_BUDGET,
      over)
check(f"CYBERBOX: free SDRAM after boot {jb3.free():,} B ({jb3.free() / 1048576:.3f} MiB) >= {FREE_MIN:,} "
      f"(stock {stock.free():,})", jb3_ok and jb3.free() >= FREE_MIN, jb3.free())
diff = jb3.by_site()
diff.subtract(stock.by_site())
print("   CYBERBOX's permanent allocations against stock's, by call site:",
      ", ".join(f"{a:#x} {n:+,}" for a, n in sorted(diff.items(), key=lambda x: -abs(x[1])) if n))
# j3.c: the J3 block is ONE permanent allocation per boot, from j3_alloc, and j3_block() then hands out that one
j3_lo, j3_hi = sym_range("j3_alloc")
j3_takes = [(hex(site), n, hex(at)) for _, site, n, at in jb3.perm if j3_lo <= site < j3_hi]
j3_at = None
if jb3_ok and jb3.run(jb3.e.sym["j3_block"], RET, jb3.task_stack(GUI_TASK), 10_000_000, "j3_block"):
    j3_at = jb3.e.uc.reg_read(UC_ARM_REG_R0)
check(f"CYBERBOX takes its J3 block once at boot: one permanent allocation from j3_alloc "
      f"({', '.join(f'{n:,} B at {at}' for _, n, at in j3_takes)}), the block j3_block() returns",
      len(j3_takes) == 1 and j3_at == int(j3_takes[0][2], 16), (j3_takes, j3_at and hex(j3_at)))
# FUN_08070bf4's sample-stream buffers: 615 x 2 x 32 KB from the permanent allocator (bl @0x08070c26 / @0x08070c3c),
# after the J3 block. That allocator rounds to 16 bytes, so the J3 block's size decides their phase: stock and 2.4 had
# them on 32-byte boundaries, 2.5's J3 (0x5700) at 16 mod 32; j3.h keeps J3_BYTES at 16 mod 32
for name in ("stock", "CYBERBOX"):
    bt = boots[name][0]
    bufs = [at for _, site, n, at in bt.perm if site in (0x08070C26, 0x08070C3C) and n == 0x8000]
    mods = collections.Counter(at % 32 for at in bufs)
    check(f"{name}: the 1,230 sample-stream buffers (FUN_08070bf4) all start on a 32-byte boundary "
          f"({bufs and hex(bufs[0])} .. {bufs and hex(bufs[-1])}; address mod 32: {dict(mods)})",
          len(bufs) == 1230 and set(mods) == {0}, (len(bufs), dict(mods)))

# ----------------------------------------------------------------------------------- project loads after the boot
if jb3_ok:
    e = jb3.e
    a1, a2, a3 = (e.r32(DISK_OBJ + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
    path = SCRATCH + 0x100
    e.uc.mem_write(path, PRESET + b"\0")
    disk_sp = jb3.task_stack(DISK_TASK)
    live = jb3.run(e.sym["b2_live"], RET, disk_sp, 10_000_000, "b2_live") and e.uc.reg_read(UC_ARM_REG_R0) == 1
    print(f"   disk object: buffer {a1:#x} ({a2:#x} B), project data {a3:#x}; FIL {e.r32(FIL_PTR) & 0xFFFFFFFF:#x}; "
          f"bank 2 live: {bool(live)}")

    def save(label):
        jb3.written = []
        ok = jb3.run(e.sym["savexml"], RET, disk_sp, 2_000_000_000, label, (path, a1, a2, a3)) \
            and e.uc.reg_read(UC_ARM_REG_R0) == 1
        return ok, b"".join(jb3.written)

    def load(xml, label):
        """-> (returned 1 with nothing stopping it, heap peak, heap empty after, permanent bytes taken, opens)"""
        jb3.file, jb3.opens = xml, []
        top0, low0 = jb3.top(), jb3.bottom()
        jb3.mintop = top0
        ok = jb3.run(LOADER, RET, disk_sp, 3_000_000_000, label, (path, a1, a2, a3)) \
            and e.uc.reg_read(UC_ARM_REG_R0) == 1
        empty = jb3.top() == POOL_HI and e.r32(HEAD) == 0
        return ok, top0 - jb3.mintop, empty, jb3.bottom() - low0, list(jb3.opens)

    saved, booted_xml = save("savexml: the booted project")
    xml, pads, notes = worked_on(booted_xml)
    free0 = jb3.free()
    ok, peak, empty, taken, opens = load(xml, "project load FUN_08096ad8")
    print(f"   the booted project as savexml writes it: {len(booted_xml):,} B; the loader opened "
          f"{sorted({o.decode() for o in opens})}")
    check(f"the booted project given {pads} samples and {notes} notes ({len(xml):,} B of preset.xml) loads through "
          f"FUN_08096ad8 on the booted CYBERBOX (bank 2 live): returns 1, no crash path (heap peak {peak:,} B = "
          f"{peak / len(xml):.2f} x the file, of {free0:,} free); the heap is empty after it and the permanent side "
          f"where it was ({taken:+,} B)",
          live and saved and pads == 4 and notes == 80 and ok and empty and taken == 0,
          (live, saved, pads, notes, ok, jb3.crashes, empty, hex(jb3.top()), hex(e.r32(HEAD) & 0xFFFFFFFF), taken))

    saved2, xml2 = save("savexml: the loaded project")
    j3x = e.sym["j3_xml_default"]
    e.stubs[j3x] = lambda: e.ret(0)             # every setting written: savexml as it is without bank 2
    saved_all, xml_all = save("savexml: the loaded project, j3_xml_default answering 0")
    del e.stubs[j3x]
    jb2_xml, gone = without_j3(xml_all)
    at = next((i for i, (a, b) in enumerate(zip(jb2_xml, xml2)) if a != b), min(len(jb2_xml), len(xml2)))
    ok2, peak2, empty2, taken2, _ = load(xml2, "project load FUN_08096ad8, again")
    check(f"savexml writes that project as a JOEBOX 2-sized preset.xml ({len(xml2):,} B >= {JB2_PROJECT:,}), and it "
          f"loads: returns 1, no crash path (heap peak {peak2:,} B); the heap is empty after it and the permanent "
          f"side where it was ({taken2:+,} B)",
          saved2 and len(xml2) >= JB2_PROJECT and ok2 and empty2 and taken2 == 0,
          (saved2, len(xml2), ok2, jb3.crashes, empty2, hex(jb3.top()), hex(e.r32(HEAD) & 0xFFFFFFFF), taken2))
    check(f"savexml's preset.xml for that project is the one JOEBOX 2 writes: it leaves out CYBERBOX's own settings "
          f"(all at their defaults here) and nothing else. With j3_xml_default answering 0 it writes "
          f"{len(xml_all):,} B ({len(xml_all) - len(xml2):+,}); taking {gone} attributes ({'/'.join(J3_ATTRS)} on "
          f"every cell) out of that gives savexml's file byte for byte",
          saved2 and saved_all and xml_all != xml2 and jb2_xml == xml2,
          (saved_all, len(xml_all), len(xml2), len(jb2_xml), xml2[max(0, at - 80):at + 80],
           jb2_xml[max(0, at - 80):at + 80]))
    print(f"   free SDRAM after the loads: {jb3.free():,} B")
else:
    check("a JOEBOX 2-sized preset.xml loads on the booted CYBERBOX (not run: the boot did not finish)", False)

print(f"{time.time() - t0:.0f} s")
sys.exit(fails)
