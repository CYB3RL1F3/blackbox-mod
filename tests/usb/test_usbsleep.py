"""The USB host's thread sleeps where stock spins (usbsleep.c, patches/cpu.py): the screen and the card always run.

Stock's host of the USB-A jack is a thread one priority above the GUI and disk tasks. With a device that connects and
then stops answering, or a control transfer that never ends, it stays awake: GUI and disk get no time, the audio plays
on, and stock's supervisor resets the unit after 10 s.
  A. the thread's own pass (its call at 0x08089b78) and all of stock's host code, on the STOCK image and on this build,
     for each way a device can behave: how long the thread keeps the processor, how long it sleeps. A MIDI device up
     and running (class state) never waits: the same passes as stock.
  B. the same with bank 2 missing: stock's behaviour, pass for pass.
  C. the sleep on the kernel lists as stock's boot leaves them: out of the ready list, the right wake tick, the
     scheduler not left suspended, a switch asked for, and stock's tick handler wakes the thread on time.
  E. the walk through what a device says of itself (its configuration, 0x0808A01C) always ends, on a device that plugs in with
     a wrong one too (stock's never does: usbsleep.c cfg_bound), and a right one is read as stock reads it.
  D. start-up never reaches a changed wait (the scheduler does not run yet there): only the thread's own pass does.
NOT run here: a real USB device, the unit's timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import subprocess

from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_WRITE, UC_MODE_THUMB, Uc
from unicorn.arm_const import *

import fwrig
from usbrig import PH as USB, Usb, cfgd

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


new, stock, b2 = (open(p, "rb").read() for p in (fwrig.IMAGE, "firmware/BLACKBOX-3.1.9.bin", "out/BBEXTRA.BIN"))
sym = {p[2]: int(p[0], 16) for p in (l.split() for l in subprocess.run(
    ["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines()) if len(p) == 3}
PH, RET, SP, HND = 0x24009CFC, 0x0807FFF0, 0x2407F000, 0x24050000           # the host's state (gState first), a class handle
SUSPEND, TO_SLEEP, RESUME, HAL_DELAY, POST = 0x08088D10, 0x08088A44, 0x08088E7C, 0x08077958, 0x08087B8E
PROCESS, THREAD_BL = 0x0808953E, 0x08089B78


def device(img, live, urb=0, enable=1, connected=1, cls=0, gui=0, limit_ms=20_000, limit_n=20_000):
    """-> (passes, ms busy, ms asleep, still awake at the end, gState). The port's low level is a stand-in; everything
    above it is the image's own code. gui = how many audio blocks ago the GUI task came round, as the supervisor has it. urb = what a transfer's state reads (0 never done, 2 not ready, 4 error)."""
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.ctl_set_cpu_model(UC_CPU_ARM_MAX)
    for a, n in ((0x08000000, 0x200000), (0x24000000, 0x80000), (0xE000E000, 0x1000), (0x40080000, 0x1000)):
        uc.mem_map(a, n)
    uc.mem_write(0x08040000, img)
    uc.mem_write(0x08100000, b2)
    t = {"q": 0, "busy": 0, "slept": 0}

    def ret(v=0):
        uc.reg_write(UC_ARM_REG_R0, v)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def msg():
        t["q"] = min(t["q"] + 1, 16)

    def post():
        msg()
        ret()

    def spin():
        t["busy"] += uc.reg_read(UC_ARM_REG_R0) + 1
        ret()

    def sleep():
        t["slept"] += uc.reg_read(UC_ARM_REG_R0)
        ret()

    def submit():
        ret()
        if urb:
            msg()

    stand_in = {POST: post, HAL_DELAY: spin, SUSPEND: ret, TO_SLEEP: sleep, RESUME: lambda: ret(1), 0x08046538: submit,
                0x08046572: lambda: ret(urb), 0x08046478: ret, 0x08046492: ret, 0x080464AC: lambda: ret(1),
                0x080464E8: ret, 0x0804651E: ret, 0x080464DC: ret}
    if img is new:
        stand_in[sym["b2_live"]] = lambda: ret(live)
    for a, f in stand_in.items():
        uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, f: f(), f, begin=a, end=a)

    def port_up(_u, _a, _s, _d):                                            # after the port reset's second wait
        if enable:
            uc.mem_write(PH + 0x323, b"\1")
            msg()
    uc.hook_add(UC_HOOK_CODE, port_up, begin=0x08083B98, end=0x08083B98)

    def call(fn, *a):
        for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1), a):
            uc.reg_write(r, v)
        uc.reg_write(UC_ARM_REG_SP, SP)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(fn | 1, RET, count=1_000_000)
        assert uc.reg_read(UC_ARM_REG_PC) == RET, hex(uc.reg_read(UC_ARM_REG_PC))
    call(0x080893B4, PH)
    for a, v in ((PH + 0x598, 0x08046315), (PH + 0x59C, 0x24000100), (PH + 0x594, 0x2400A2A4), (0x2400A2A4, 0x40080000)):
        uc.mem_write(a, struct.pack("<I", v))
    uc.mem_write(0x2400A584, struct.pack("<3I", 5000, 5000 - gui, 5000))
    t["q"] = 0
    if connected:
        call(0x08089BC6, PH)                                                # HAL_HCD_Connect's callback
    if cls:                                                                 # a MIDI device enumerated: stock's class table
        c = HND + 0x1100
        uc.mem_write(c, bytes(uc.mem_read(0x080F1E18, 0x20)))
        uc.mem_write(c + 0x1C, struct.pack("<I", HND))
        uc.mem_write(PH + 0x540, struct.pack("<I", c))
        uc.mem_write(HND, b"\1\2\3")
        uc.mem_write(HND + 0x18, b"\0\4")
        uc.mem_write(PH, b"\x0b")
        t["q"] = 1
    n = 0
    while t["q"] and n < (cls or limit_n) and t["busy"] + t["slept"] < limit_ms:
        t["q"] -= 1
        n += 1
        uc.reg_write(UC_ARM_REG_R4, PH)
        uc.reg_write(UC_ARM_REG_SP, SP)
        uc.emu_start(0x08089B76 | 1, 0x08089B7C, count=1_000_000)           # mov r0, r4; bl USBH_Process
        if cls:
            t["q"] = 1
    return n, t["busy"], t["slept"], t["q"] > 0, uc.mem_read(PH, 1)[0]


# --- A and B
CASES = (("nothing in the jack", dict(connected=0)), ("a device whose port never comes up", dict(enable=0)),
         ("a control transfer that never ends", dict(urb=0)), ("a device that gives no answer (URB error)", dict(urb=4)),
         ("a device that is never ready", dict(urb=2)), ("a MIDI device up and running, 1,000 passes", dict(urb=2, cls=1000)))
for name, kw in CASES:
    o, f, m = device(stock, 0, **kw), device(new, 1, **kw), device(new, 0, **kw)
    print(f"     {name}: stock {o[0]:,} passes, busy {o[1]:,} ms, awake at the end {o[3]}; now {f[0]:,} passes, busy {f[1]:,} ms, "
          f"asleep {f[2]:,} ms")
    if "cls" in kw:
        check(f"A. {name}: no wait of any kind, stock's passes", f == o and f[1:3] == (0, 0), (o, f))
    elif not kw.get("connected", 1):
        check(f"A. {name}: the thread never wakes", f[0] == o[0] == 0, (o, f))
    else:
        check(f"A. {name}: the thread never keeps the processor, and every pass comes after a sleep",
              f[1] == 0 and f[2] >= f[0] and f[4] == o[4], (o, f))
    check(f"B. {name}, bank 2 missing: stock, pass for pass", m == o, (o, m))
for gui, naps in ((37, 0), (38, 500), (3000, 500)):
    f, m = device(new, 1, urb=2, cls=500, gui=gui), device(new, 0, urb=2, cls=500, gui=gui)
    check(f"A. a MIDI device up and running, the GUI task last round {gui} blocks ago: {'a tick of sleep before each pass' if naps else 'no wait'}; "
          "none with bank 2 missing", f == (500, 0, naps, True, 0xb) and m == (500, 0, 0, True, 0xb), (f, m))
o = device(stock, 0, urb=0)
check("the danger is real in stock: a transfer that never ends keeps its thread awake without any sleep",
      o[0] >= 20_000 and o[3] and o[2] == 0, o)

# --- E
CFG = cfgd()
JACK = {n: cfgd(extra=bytes([9, 0x24] + [0] * 7) * n) for n in (55, 80)}     # the audio class's descriptors, 9 bytes each


def plug(which, cfg, live=1):
    """a device plugged in, 1.5 s -> (ended, running, the host's record of the device, times the thread kept the processor)"""
    u = Usb(which, live, seed=3, cfg=cfg)
    u.at(100, u.plug)
    while u.t < 1_500_000:
        n, busy = u.passes, u.busy
        u.run(u.t + 20_000)
        if u.busy - busy >= 19_900 and u.passes - n <= 1 and not u.blocked:
            return False, u.state(), b"", u.busy
        if u.state() == 0xb and u.inpipe:
            break
    return True, u.state(), bytes(u.uc.mem_read(USB + 0x31c, 0x530 - 0x31c)), u.busy


bad = CFG[:18] + b"\0" + CFG[19:]
said = CFG[:2] + struct.pack("<H", len(CFG) + 40) + CFG[4:]
for name, cfg in (("a descriptor of length 0", bad), ("40 bytes more announced than sent", said)):
    o, f = plug("stock", cfg), plug("new", cfg)
    check(f"E. {name}: stock never comes back from its walk (the danger is real), this build does", not o[0] and f[0],
          (o[:2], f[:2]))
check("E. ...and the device that announced too much plays", f[1] == 0xb, f[1])
o, f, m = plug("stock", CFG), plug("new", CFG), plug("new", CFG, 0)
check("E. a right MIDI device: the host's whole record of it (its interfaces and endpoints) as stock's", o[0] and f[0] and
      o[1] == f[1] == 0xb and o[2] == f[2], (o[:2], f[:2]))
check("E. ...and with bank 2 missing", m[:3] == o[:3], (o[:2], m[:2]))
for n, cfg in JACK.items():
    o, f = plug("stock", cfg), plug("new", cfg)
    check(f"E. a long configuration ({len(cfg)} bytes; stock's place for it: 768), {'as stock' if n == 55 else 'which stock gives up on'}: "
          "it plays", f[0] and f[1] == 0xb and (n == 80 or o[1] == 0xb and o[2] == f[2]), (o[:2], f[:2]))

# --- D: every way into the changed waits, from the whole image
img = new


def bl_to(targets):
    out = {}
    for i in range(0, len(img) - 3, 2):
        h1, h2 = struct.unpack_from("<HH", img, i)
        if h1 >> 11 == 0x1E and h2 & 0x9000 == 0x9000:                      # BL and B.W
            s, i1, i2 = h1 >> 10 & 1, 1 - ((h2 >> 13 & 1) ^ (h1 >> 10 & 1)), 1 - ((h2 >> 11 & 1) ^ (h1 >> 10 & 1))
            t = 0x08040000 + i + 4 + ((s << 24 | i1 << 23 | i2 << 22 | (h1 & 0x3FF) << 12 | (h2 & 0x7FF) << 1) - (s << 25))
            if t in targets:
                out.setdefault(t, []).append(0x08040000 + i)
    return out


delay, reset, reset_ll, reset_h = 0x080465BA, 0x080464C2, 0x0807BEBE, 0x08083B60
into = bl_to({delay, reset, reset_ll, reset_h, PROCESS, sym["usbh_wait"], sym["usbh_step"]})
words = set(struct.unpack(f"<{len(img) // 4}I", img[:len(img) // 4 * 4]))
check("D. the four changed waits and the thread's pass are the only sites", into.get(sym["usbh_wait"]) ==
      [0x080465BC, 0x08083B84, 0x08083B94] and into.get(sym["usbh_step"]) == [THREAD_BL], into)
check("D. USBH_Delay and the port reset are reached only from USBH_Process (0x0808953e..0x08089b58), and it only from "
      "the thread's pass", all(PROCESS <= a < 0x08089B58 for a in into[delay] + into[reset]) and into[reset_ll] == [0x080464C8]
      and into[reset_h] == [0x0807BEC2] and PROCESS not in into
      and not words & {a | 1 for a in (delay, reset, reset_ll, reset_h)}, {hex(k): [hex(x) for x in v] for k, v in into.items()})

# --- C: the kernel's own lists after a boot
s = fwrig.Sim(fwrig.IMAGE)
e, uc, R = s.e, s.e.uc, s.e.r32
CUR, TICK, SUSP, READY, TOP = 0x2401F2A8, 0x2401F1A4, 0x2401F180, 0x2401F21C, 0x2401F1A0
usb = R(0x2400A29C) & 0xFFFFFFFF
prio = R(usb + 0x2C)
ready = READY + 20 * prio
at = lambda: R(usb + 0x14) & 0xFFFFFFFF                                     # the list the thread is in
DISK, AUDIO, GUI = 0x24002E70, 0x24002E74, 0x24002E78                       # the tasks' handles
gui, disk, audio = (R(R(a) + 0x2C) for a in (GUI, DISK, AUDIO))
check("C. the USB thread is above the GUI and disk tasks, below the audio", gui == disk < prio < audio, (prio, gui, disk, audio))
if at() != ready:                                                           # awake, as when a message has just come
    if at():
        s.call(0x08087EFA, usb + 4)
    s.call(0x08087EAC, ready, usb + 4)
e.w32(TOP, R(TOP) | 1 << prio)
wr = []
uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, _ad, _s, v, _d: wr.append(v), begin=0xE000ED04, end=0xE000ED07)
uc.ctl_flush_tb()
for ms in (1, 10, 100, 200):
    keep, now = R(CUR), R(TICK)
    e.w32(CUR, usb)
    wr.clear()
    r = s.call(sym["usbh_wait"], ms)
    check(f"C. wait {ms} ms: asleep, wake tick = now + {ms + 1} (never less than stock's), nothing left suspended, a switch asked for",
          at() not in (0, ready) and R(usb + 4) - now == ms + 1 and R(SUSP) == 0 and any(v >> 28 & 1 for v in wr)
          and not R(TOP) >> prio & 1, (hex(at()), R(usb + 4) - now, R(SUSP), wr, r))
    e.w32(CUR, R(GUI))
    n = 0
    while at() != ready and n < 500:
        s.call(0x08088D3C)                                                  # xTaskIncrementTick
        n += 1
    check(f"C. ...and stock's tick handler wakes it after {ms + 1} ticks", n == ms + 1, n)
    e.w32(CUR, keep)
check("C. no crash path", not s.b.crashes, s.b.crashes[:2])
print("ALL PASS" if not fails else f"{fails} FAILED")
raise SystemExit(1 if fails else 0)
