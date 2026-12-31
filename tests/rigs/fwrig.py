"""The whole firmware under Unicorn: a real boot, then the three tasks run the way the scheduler would. For the suites that
need the firmware's own state and its own code paths end to end (test_filter.py's stock-filter fallback, test_storecopy.py).

Boot: as test_bootmem.py (same stubs, same order): the reset handler's memory set-up and static constructors, main up to
its `bl osKernelStart`, the GUI task's init. Real FUN_0804436c / FUN_08044404 / FUN_08044470 throughout; the allocators'
crash path 0x0808A37C and Error_Handler stop a run and fail it. Stubbed hardware: SystemClock_Config, the codec / SAI init
and the MIDI UART init return at once; HAL_GetTick counts calls; the ADCs' calibration bit reads as done; peripheral
registers are plain memory, mapped on first touch (Boot.watch_periph records the writes there); `msr` / `mrs basepri` and
`mrs ipsr` run against stand-ins (the A-profile core has neither).
Bank 2: the payload this build links (emu.py), or erased to 0xFF (b2live=False: BBEXTRA.BIN never written).
Memory: noise at power-on, as on the unit, not zeros (Boot.power_on): the SDRAM and all RAM but the backup SRAM, which has a
battery. The firmware's allocators clear nothing, so code that takes a block and expects zeros in it fails here as it does
on the unit. FW_NOISE=0 gives zeros, another number another noise.

Then (Sim): the audio block (FUN_0804caa4 + FUN_0804cb1c, a fresh call each block on the audio task's own stack), the
disk / streamer task's loop FUN_080743b0 (resumed at its loop head 0x080743da) and the GUI task's frame loop (resumed at
0x08043e26), each with its own CPU context. HAL_Delay in the GUI or disk task yields: one audio block runs, then that
task goes on. Files: an in-memory card (FatFs's f_open / f_read / f_write / f_lseek / f_close / f_stat replaced; a file
written is kept). Notes: the engine's own pad message (0x42 on / 0x43 off) posted through FUN_080518dc.
"""
import collections
import os
import random
import struct

from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE, UcError
from unicorn import arm_const
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP

from emu import BASE, RET, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
ELF = "out/cave.elf"

POOL_LO, POOL_HI = 0xC0000000, 0xC4000000
TOP, LOW, HEAD = 0x24000088, 0x2400008C, 0x24002E7C      # heap top (down), permanent bottom (up), live heap list
PERM_ALLOC, HEAP_ALLOC, HEAP_OK = 0x0804436C, 0x08044404, 0x0804444E
HANG = 0x0808A37C                                        # "No more extended memory": `b .`
ERROR_HANDLER = 0x0804409A
HAL_GETTICK, HAL_DELAY = 0x0807794C, 0x08077958
HW_INITS = (0x08043E84, 0x08040BCC, 0x08044DA0)          # SystemClock_Config, the codec / SAI init, the MIDI UART init
ADC_CR = (0x40022008, 0x40022108, 0x58026008)
RESET_MEM, RESET_MAIN = 0x08040441, 0x080404BE
MAIN, MAIN_END = 0x08044189, 0x08044322
MSP = 0x20020000
GUI_TASK, GUI_LOOP = 0x08043DED, 0x08043E26
DISK_TASK, DISK_LOOP = 0x08043E75, 0x080743DA
THREAD_DEFS, THREAD_HANDLES = 0x080CFBB0, (0x24002E78, 0x24002E74, 0x24002E70)
DISK_OBJ = 0x2401F508                                    # the file command object
LOADER = 0x08096AD8                                      # the project loader (path, the disk object's +0x2b0 / +0x2b4 / +0x2bc)
APP, ENGINE = 0x24020088, 0x2400A9C0
GUI_SEM_WAIT, TOUCH_READ = 0x08041B70, 0x08042548
F_OPEN, F_READ, F_WRITE, F_CLOSE, F_LSEEK, F_STAT = 0x08086534, 0x08086866, 0x08086A06, 0x08086D76, 0x08086D96, 0x0808724A
BLOCK_IN, BLOCK, POST = 0x0804CAA4, 0x0804CB1C, 0x080518DC
SCRATCH = 0x70000000                                     # not memory on the unit: paths, messages
AUD_OUT, AUD_OUT2, AUD_IN = 0x71000000, 0x71004000, 0x71008000
B2_LO, B2_HI = 0x08100000, 0x081E0000


def wav16(frames, ch=2, rate=48000, seed=1):
    """A deterministic 16-bit PCM WAV: a decaying chirp in L, another chirp and a little noise in R, a hit every 0.25 s."""
    import numpy as np
    t = np.arange(frames) / rate
    rng = np.random.default_rng(seed)
    l = 0.5 * np.sin(2 * np.pi * (110 + 400 * t) * t) * np.exp(-t * 0.7)
    r = 0.4 * np.sin(2 * np.pi * (220 + 900 * t) * t) + 0.05 * rng.standard_normal(frames)
    for k in range(int(frames / (rate / 4))):
        a = int(k * rate / 4)
        n = min(2000, frames - a)
        env = np.exp(-np.arange(n) / 300.0)
        l[a:a + n] += 0.4 * env * np.sign(np.sin(np.arange(n) * 0.3))
        r[a:a + n] += 0.4 * env * np.sign(np.sin(np.arange(n) * 0.21))
    pcm = (np.clip(np.stack([l, r], 1)[:, :ch], -1, 1) * 32000).astype("<i2").tobytes()
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, ch, rate, rate * 2 * ch, 2 * ch, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


class Boot:
    def __init__(self, image, b2live=True):
        e = self.e = Emu(image, ELF)
        uc = self.uc = e.uc
        for a, n in ((0x20000000, 0x20000), (0x30000000, 0x48000), (0x38000000, 0x10000),   # (ITCM: emu.py maps it)
                     (0x38800000, 0x1000), (POOL_LO, POOL_HI - POOL_LO), (SCRATCH, 0x1000), (0x40022000, 0x1000),
                     (0x58026000, 0x1000), (AUD_OUT, 0x10000)):
            uc.mem_map(a, n)
        self.power_on(int(os.environ.get("FW_NOISE", "1")))
        uc.mem_write(0x00000000, bytes(0x10000))   # ITCM empty, as at power-on: the boot's pairing copies bank 2's fast code in
        if not b2live:
            uc.mem_write(B2_LO, b"\xff" * (B2_HI - B2_LO))
        e.w32(0x2405FFD0, 0)                    # the load meter's state is not up at reset (Emu sets it up)
        self.stage = "reset"
        self.crashes, self.wild, self.periph = [], [], []
        self.ticks = 0
        self._special_ops(image)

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

        def hang():
            self.crashes.append((self.stage, "crash path 0x0808A37C", f"called from {uc.reg_read(UC_ARM_REG_LR) - 5:#x}"))
            uc.emu_stop()
        e.stubs[HANG] = hang

        def error_handler():
            self.crashes.append((self.stage, "Error_Handler", f"called from {uc.reg_read(UC_ARM_REG_LR) - 5:#x}"))
            uc.emu_stop()
        e.stubs[ERROR_HANDLER] = error_handler

    def power_on(self, seed):
        """What RAM holds before the reset handler runs: noise, the same every run (seed 0: zeros)."""
        if not seed:
            return
        block = random.Random(seed).randbytes(0x100000)
        for a, n in ((0x20000000, 0x20000), (0x24000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                     (POOL_LO, POOL_HI - POOL_LO)):
            for at in range(0, n, 0x100000):
                k = 4 * (at >> 20)                  # no two megabytes alike
                self.uc.mem_write(a + at, (block[k:] + block[:k])[:min(n - at, 0x100000)])

    def watch_periph(self, lo=0x40000000, hi=0x60000000):
        """Record every write the firmware makes in [lo, hi) from now on: (stage, address, pc)."""
        def w(uc, acc, addr, size, val, u):
            self.periph.append((self.stage, addr, uc.reg_read(UC_ARM_REG_PC)))
        self.uc.hook_add(UC_HOOK_MEM_WRITE, w, begin=lo, end=hi - 1)

    def _special_ops(self, image):
        """`msr basepri(_max), rn`, `mrs rd, basepri` (FreeRTOS's critical sections) and `mrs rd, ipsr` are invalid to the
        A-profile core: each runs against a stand-in (basepri a register, ipsr thread mode = 0), keyed by address."""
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
            elif h0 == 0xF3EF and h1 & 0xF0FF == 0x8005 and (h1 >> 8) & 0xF < 13:
                def op(a=a, rd=regs[(h1 >> 8) & 0xF]):
                    self.uc.reg_write(rd, 0)
                    self.uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1)
            else:
                continue
            e.stubs[a] = op

    def top(self):
        return self.e.r32(TOP) & 0xFFFFFFFF

    def bottom(self):
        return self.e.r32(LOW) & 0xFFFFFFFF

    def free(self):
        return self.top() - self.bottom()

    def run(self, start, until, sp, count, stage, args=()):
        """Run from start until the pc is `until`; False (and why, in self.crashes) if it does not get there."""
        uc = self.uc
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(reg, v & 0xFFFFFFFF)
        for i, v in enumerate(args[4:]):                     # the rest of them on the stack
            uc.mem_write(sp + 4 * i, (v & 0xFFFFFFFF).to_bytes(4, "little"))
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
        """The top of a task's own stack as the scheduler starts it (its TCB's pxTopOfStack + the 17-word frame)."""
        for i, handle in enumerate(THREAD_HANDLES):
            if self.e.r32(THREAD_DEFS + 0x14 * i + 4) & 0xFFFFFFFF == entry:
                tcb = self.e.r32(handle) & 0xFFFFFFFF
                return ((self.e.r32(tcb) & 0xFFFFFFFF) + 0x44) & ~7
        raise AssertionError(f"no task with entry {entry:#x}")

    def boot(self):
        """reset -> main -> the GUI task's init; True if every part got to its end."""
        ok = self.run(RESET_MEM, RESET_MAIN, MSP, 200_000_000, "reset handler")
        ok = ok and self.run(MAIN, MAIN_END, MSP, 3_000_000_000, "main")
        if ok:
            self.e.meter_up()                   # the audio task's first wake (priority 3, before the GUI task)
            ok = self.run(GUI_TASK, GUI_LOOP, self.task_stack(GUI_TASK), 2_000_000_000, "GUI task init")
        return ok


class Card:
    """The SD card: name -> bytes. Reads by base name (case-insensitive) or full path; a file opened for writing is
    kept under its full path when it is closed."""

    def __init__(self, e, files=None):
        self.e, self.uc = e, e.uc
        self.files = {k.lower(): v for k, v in (files or {}).items()}
        self.fil, self.opens, self.written = {}, [], {}
        s = e.stubs
        s[F_OPEN], s[F_READ], s[F_WRITE], s[F_LSEEK], s[F_CLOSE], s[F_STAT] = (
            self.f_open, self.f_read, self.f_write, self.f_lseek, self.f_close, self.f_stat)
        for a, rv in ((0x080864E8, 0), (0x08086C28, 0), (0x080870F6, 5), (0x0808718C, 0), (0x080871A0, 5),
                      (0x080871F0, 5), (0x0808722E, 5), (0x080873C8, 0), (0x0808748E, 0), (0x08087558, 0),
                      (0x080876C8, 0)):
            e.stub(a, value=rv)         # f_mount, f_sync, the directory calls (a card with no folders to list), ...
        s[0x08087290] = self.f_getfree

    def f_getfree(self):                # plenty of room
        self.e.w32(self.e.arg(1), 1_000_000)
        self.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        self.e.w32(self.e.arg(2), SCRATCH + 0x800)
        self.e.ret(0)

    def lookup(self, path):
        p = path.decode("latin1").replace("\\", "/").lower()
        return self.files.get(p, self.files.get(p.rsplit("/", 1)[-1]))

    def f_open(self):
        e, uc = self.e, self.uc
        fp, path, mode = e.arg(0), bytes(uc.mem_read(e.arg(1), 256)).split(b"\0")[0], e.arg(2)
        self.opens.append((path, mode))
        if mode & 0x1A:                                  # FA_WRITE / FA_CREATE_ALWAYS / FA_OPEN_ALWAYS
            self.fil[fp] = [bytearray(), 0, path]
            data = b""
        else:
            data = self.lookup(path)
            if data is None:
                e.ret(4)                                 # FR_NO_FILE
                return
            self.fil[fp] = [data, 0, None]
        uc.mem_write(fp + 0x10, struct.pack("<Q", len(data)))     # obj.objsize
        uc.mem_write(fp + 0x38, struct.pack("<Q", 0))             # fptr
        uc.mem_write(fp + 0x30, bytes([mode & 0xFF, 0]))           # flag, err
        e.ret(0)

    def f_read(self):
        e = self.e
        fp, buf, n, br = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        st = self.fil.get(fp)
        if st is None:
            e.w32(br, 0)
            e.ret(9)                                     # FR_INVALID_OBJECT
            return
        k = max(0, min(n, len(st[0]) - st[1]))
        if k:
            self.uc.mem_write(buf, bytes(st[0][st[1]:st[1] + k]))
        st[1] += k
        self.uc.mem_write(fp + 0x38, struct.pack("<Q", st[1]))
        e.w32(br, k)
        e.ret(0)

    def f_write(self):
        e = self.e
        fp, buf, n, bw = e.arg(0), e.arg(1), e.arg(2), e.arg(3)
        st = self.fil.get(fp)
        if st is not None and st[2] is not None:
            st[0] += bytes(self.uc.mem_read(buf, n))
        e.w32(bw, n)
        e.ret(0)

    def f_lseek(self):
        e = self.e
        st = self.fil.get(e.arg(0))
        if st is None:
            e.ret(9)
            return
        st[1] = min(e.arg(2) | (e.arg(3) << 32), len(st[0]))
        self.uc.mem_write(e.arg(0) + 0x38, struct.pack("<Q", st[1]))
        e.ret(0)

    def f_close(self):
        st = self.fil.pop(self.e.arg(0), None)
        if st is not None and st[2] is not None:
            self.written[st[2]] = bytes(st[0])
        self.e.ret(0)

    def f_stat(self):
        path = bytes(self.uc.mem_read(self.e.arg(0), 256)).split(b"\0")[0]
        self.e.ret(0 if self.lookup(path) is not None else 4)


class Sim:
    """A booted image and its three tasks. Sim(image, b2live, files); then settle(), request_load(xml), pad(...),
    step() / audio_block()."""

    def __init__(self, image, b2live=True, files=None):
        self.b = b = Boot(image, b2live)
        self.e, self.uc = e, uc = b.e, b.uc
        self.card = Card(e, files)
        self.ok = b.boot()
        self.tasks = {"gui": dict(ctx=uc.context_save(), pc=GUI_LOOP, loop=GUI_LOOP)}
        self.running, self.yielded, self.skip_yield, self.stop_at, self.armed = None, False, False, None, False
        self.yields = collections.Counter()
        e.stubs[HAL_DELAY] = self._yield
        e.stubs[GUI_SEM_WAIT] = lambda: e.ret(1)
        e.stubs[TOUCH_READ] = lambda: e.ret(0)
        for a in (GUI_LOOP, DISK_LOOP):
            e.stubs[a] = (lambda a=a: self._loophead(a))
        self.audio_sp = b.task_stack(0x08043E65)
        self.disk_sp = b.task_stack(DISK_TASK)
        self.blocks = self.steps = 0

    def _loophead(self, a):
        if self.stop_at == a:
            if self.armed:
                self.uc.emu_stop()
            self.armed = True

    def _yield(self):
        if self.running in ("gui", "disk"):
            if self.skip_yield:
                self.skip_yield = False
                return
            self.yielded = True
            self.uc.emu_stop()

    def _resume(self, name, count):
        uc, b = self.uc, self.b
        t = self.tasks[name]
        uc.context_restore(t["ctx"])
        mid = t["pc"] != t["loop"]
        self.stop_at, self.armed = t["loop"], mid
        self.running, self.yielded, self.skip_yield = name, False, mid
        b.stage = name
        n = len(b.crashes)
        try:
            uc.emu_start(t["pc"] | 1, 0, count=count)
        except UcError as ex:
            b.crashes.append((name, f"emulation stopped: {ex}", f"pc {uc.reg_read(UC_ARM_REG_PC):#x}"))
        got = uc.reg_read(UC_ARM_REG_PC)
        self.stop_at, self.running = None, None
        t["ctx"], t["pc"] = uc.context_save(), got
        if len(b.crashes) != n:
            return "crash"
        if self.yielded:
            self.yields[name] += 1
            return "yield"
        if got == t["loop"]:
            return "done"
        b.crashes.append((name, "did not get back to its loop head", f"pc {got:#x}"))
        return "crash"

    def gui_frame(self, count=400_000_000):
        r = self._resume("gui", count)
        while r == "yield":
            if not self.audio_block():
                return False
            r = self._resume("gui", count)
        return r == "done"

    def disk_step(self, count=400_000_000):
        uc = self.uc
        if "disk" not in self.tasks:                     # first run: from the task's entry to its loop head
            uc.reg_write(UC_ARM_REG_SP, self.disk_sp)
            uc.reg_write(UC_ARM_REG_LR, RET | 1)
            self.stop_at, self.armed = DISK_LOOP, True
            self.b.stage = "disk start"
            uc.emu_start(DISK_TASK, 0, count=count)
            assert uc.reg_read(UC_ARM_REG_PC) == DISK_LOOP, hex(uc.reg_read(UC_ARM_REG_PC))
            self.tasks["disk"] = dict(ctx=uc.context_save(), pc=DISK_LOOP, loop=DISK_LOOP)
            self.stop_at = None
        r = self._resume("disk", count)
        while r == "yield":
            if not self.audio_block():
                return False
            r = self._resume("disk", count)
        return r == "done"

    def call(self, fn, *args, on="gui", count=300_000_000, stage="call"):
        """A fresh call below a task's own frame (that task's own context is kept) -> (ran to its end, r0)."""
        uc = self.uc
        saved = uc.context_save()
        if on == "gui":
            uc.context_restore(self.tasks["gui"]["ctx"])
            sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
        elif on == "audio":
            sp = self.audio_sp - 0x40
        else:
            sp = self.disk_sp - 0x800 if "disk" in self.tasks else self.disk_sp
        ok = self.b.run(fn, RET, sp, count, stage, args)
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        return ok, r

    def audio_block(self, count=400_000_000):
        uc = self.uc
        uc.mem_write(AUD_IN, bytes(0x400))
        uc.mem_write(AUD_OUT, bytes(0x800))
        uc.mem_write(AUD_OUT2, bytes(0x800))
        ok = self.b.run(BLOCK_IN, RET, self.audio_sp - 0x40, count, "audio in", (ENGINE, AUD_IN, 0x100))
        ok = ok and self.b.run(BLOCK, RET, self.audio_sp - 0x40, count, "audio", (ENGINE, AUD_OUT, AUD_OUT2, 0x200))
        self.blocks += 1
        return ok

    def out(self):
        return bytes(self.uc.mem_read(AUD_OUT, 0x800)) + bytes(self.uc.mem_read(AUD_OUT2, 0x800))

    def step(self, gui=True):
        """One audio block, one pass of the disk task's loop, and (gui) one GUI frame."""
        ok = self.audio_block() and self.disk_step() and (not gui or self.gui_frame())
        self.steps += 1
        return ok

    def settle(self, extra=30):
        """The app's start-up countdown (APP + 0x8cb4, one count a GUI frame) run out, then `extra` more steps. Every
        step here has a GUI frame (on the unit the GUI runs several frames per audio block's worth of nothing)."""
        n = 0
        while self.e.r32(APP + 0x8CB4) > 0 and n < 1000:
            assert self.step(), self.b.crashes
            n += 1
        for _ in range(extra):
            assert self.step(), self.b.crashes
        return n

    def save_project(self, label="savexml"):
        """The current project as this build's savexml writes it (the disk task's stack, the disk object's arguments).
        -> (ran, returned 1, the bytes)"""
        e = self.e
        a1, a2, a3 = (e.r32(DISK_OBJ + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
        path = b"0:/Projects/Boot/preset.xml"
        self.uc.mem_write(SCRATCH + 0x100, path + b"\0")
        ok, r = self.call(e.sym["savexml"], SCRATCH + 0x100, a1, a2, a3, on="disk", count=2_000_000_000, stage=label)
        return ok, r == 1, self.card.written.pop(path, b"")

    def request_load(self, xml, name=b"Boot"):
        """Ask for a project as the Projects screen does (FUN_08090b78: the file command for the disk task)."""
        self.card.files["preset.xml"] = xml
        self.uc.mem_write(SCRATCH + 0x400, name + b"\0")
        return self.call(0x08090B78, DISK_OBJ, SCRATCH + 0x400, on="gui")

    def bus(self):
        return self.e.r32(ENGINE + 0x9A74) & 0xFFFFFFFF

    def pad_msg(self, typ, row, col, note, vel, keyed=1, layer=0):
        """The engine's pad note message (as the Keys screen's FUN_0804c61c posts it): 0x42 on, 0x43 off."""
        m = struct.pack("<B7xIIIHH", typ, col | row << 8 | layer << 16, note, vel, keyed, 0)
        self.uc.mem_write(SCRATCH + 0x600, m)
        return self.call(POST, self.bus(), SCRATCH + 0x600, on="gui")

    def setting(self, store, pid, value=None):
        """Read (or first set, through stock's store set FUN_08093ecc) a setting in a store."""
        if value is not None:
            self.call(0x08093ECC, store, pid, value & 0xFFFFFFFF, on="gui")
        return self.call(0x08093E9C, store, pid, on="gui")[1]
