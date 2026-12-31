"""The Wavetable tables' memory (wt_voice.c, wavetable.c, wavetable_thunk.S) under Unicorn, on the patched image.

Real firmware runs for: the GUI task's wt_poll -> wt_gui_step -> wt_cache_step -> the drawing and its take(); the
disk task's file_step -> b2_load_poll -> wt_fileop; the permanent allocator FUN_0804436c with its patched crash branch
(-> perm_rescue_thunk -> perm_rescue -> wt_rescue, or on to stock's hang at 0x0808A37C); stock's heap FUN_08044404 /
FUN_08044470; vPortEnterCritical / vPortExitCritical as built (the A-profile core here has no BASEPRI: their
`msr basepri` and `cpsie i` run against stand-in registers, as emu.py does for PRIMASK); the audio task's
wt_voice_read. The heap's state is the unit's: top 0x24000088, bottom 0x2400008C, list head 0x24002E7C.
Stubbed: stock's file command step FUN_08092F5C (recorded with the heap's state at the call; it pops one command, as the
real one does before it dispatches). The audio block count 0x2400A58C is moved by hand.
Two tasks are interleaved as the RTOS time-slices them on the one core: a task is stopped at an instruction, its
registers saved, the other run on its own stack, the first resumed.
Checked: no Wavetable pad takes nothing (nor a Wave past the list; its last takes a block); one takes one 162,816-B
block (+16) and a scratch while drawing, gives the scratch back once the table is whole, and the heap then holds exactly
the table; two pads' tables lie side by side with no hole where the scratch was, and a pad's new table is drawn into the
block its old one leaves; every take inside the critical section, every enter matched by an exit; take refuses below
block + 64 KB (and when the bottom has crossed the top in the middle of a permanent allocation), never calling the
allocator that hangs; the file step waits, for a command that uses the heap, until the blocks are out of the cache, two
audio blocks have passed and they are freed, and runs on an empty heap; each queued command is told by its own ring
slot, across the ring's wrap; light commands and the settings save run at once (the save holds the GUI off, the tables
stay); a GUI in its step defers the disk task; the GUI takes nothing while held and draws the same table again
afterwards; the permanent allocator's crash branch gives the tables back instead of the hang (also blocks already on
their way back, and to the last byte of room), and hangs as stock without them; the audio task reads nothing from a
block once it is out of the cache.
The handshake is also run at its tightest interleavings (a slice ending just after one side has read the other's
flag), and wt_rescue's own window (after its gui_in test) with a GUI step beginning inside it.
The rescue against the other tasks' heap calls (the task running set in FreeRTOS's pxCurrentTCB 0x2401F2A8): `busy`
is set while a command that uses the heap runs; with the disk task stopped inside FUN_08044404 (top moved, block not
linked) or FUN_08044470 (neighbours read, nothing written) the rescue leaves the heap alone and the heap is whole once
the call ends; in the disk task itself it frees. With the GUI stopped inside its drawing step: a task that outranks it
frees the tables drawn whole and nothing the GUI writes into (and the GUI writes nothing freed); the disk task yields
(the GUI run to the end of its step there) and then frees everything; with the GUI in its step outside the drawing,
everything goes and the allocation returns; with a screen reading a table, nothing of the cache's; with the GUI
stopped just after it chose a table drawn whole to reuse, that block goes, the GUI draws nothing into it, and the
tables are drawn again whole.
The GUI's scan of the pads (the places of P_OSC / P_WT kept at WTA_IDX, wt_voice.c osc_wt) with the drawing in parts and
the rescue, on stores of 109 settings: a store rewritten in another layout behind the places while a table is half
drawn (every frame's want stock's search's, the drawing going on from its part); a store copied over the pad mid-frame
(the new table drawn into the old one's block from its design); the GUI stopped in the scan's walk of a stale store and
a permanent allocation crossing in a task that outranks it (every block back, the scratch too; the GUI's step then ends
with stock's want, writing nothing freed; both tables drawn again byte for byte).
NOT run: the real file commands (tinyxml), the RTOS scheduler itself (a yield is modelled: the GUI is resumed there),
the audio task's render around wt_voice_read.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re
import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UcError
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_S0, UC_ARM_REG_SP)

from emu import BASE, RET, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
img = open(IMG, "rb").read()
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):                    # SDRAM: all 64 MB
    uc.mem_map(a, n)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


# ---- the firmware's addresses (src/wavetable/wt_voice.c, src/wavetable/wavetable.c, research 12-20) ----
HEAP_TOP, PERM_LOW, HEAP_HEAD, AUDIO_BLOCKS = 0x24000088, 0x2400008C, 0x24002E7C, 0x2400A58C
HALLOC, HFREE, PERM, HANG, STEP = 0x08044404, 0x08044470, 0x0804436C, 0x0808A37C, 0x08092F5C
CRIT_IN, CRIT_OUT, NESTING = 0x08087FD8, 0x08088024, 0x240000CC
MGR = 0x2401F508                                          # PresetMgr: the ring at +0x20, read index +0x120, write +0x124
TOP0 = 0xC4000000
TABLE, SCRATCH = 162816, (2 * 2048 + 2 * 513) * 4        # wt.h WT_TABLE_BYTES, WT_WORK_FLOATS x 4
TBLK, SBLK, MARGIN = TABLE + 16, ((SCRATCH + 15) & ~15) + 16, 0x10000   # what FUN_08044404 takes for each; take's margin
GUI_SP, DISK_SP, AUDIO_SP = 0x2407EF00, 0x2407C000, 0x2407A000      # each task its own stack

# ---- the RTOS critical section, as built; its BASEPRI writes against a stand-in ----
cpu = {"basepri": 0}


def _msr(a):
    def op():
        cpu["basepri"] = uc.reg_read(UC_ARM_REG_R3) & 0xFF
        uc.reg_write(UC_ARM_REG_PC, (a + 4) | 1)
    return op


def _cpsie(a):
    def op():
        e.primask = 0
        uc.reg_write(UC_ARM_REG_PC, (a + 2) | 1)
    return op


for a in (0x08087FDE, 0x0808800E, 0x08088030, 0x08088048):
    assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)       # msr basepri, r3
    e.stubs[a] = _msr(a)
for a in (0x08087FEA, 0x0808801A, 0x0808803C):
    assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)           # cpsie i
    e.stubs[a] = _cpsie(a)

# ---- what each run did: allocator calls (with the critical section's state), hangs ----
log = []


def _rec(name):
    return lambda _u, _a, _s, _d: log.append((name, uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF, cpu["basepri"], e.r32(NESTING)))


for a, n in ((HALLOC, "halloc"), (HFREE, "hfree"), (PERM, "perm"), (CRIT_IN, "in"), (CRIT_OUT, "out")):
    uc.hook_add(UC_HOOK_CODE, _rec(n), begin=a, end=a)
HANGS = {HANG: "hang", 0x0808801C: "crit-assert", 0x0808803E: "crit-assert"}   # each a `b .`: stop there, say so
for a, n in HANGS.items():
    uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d, n=n: (log.append((n, 0, 0, 0)), uc.emu_stop()), begin=a, end=a)
crit_bad = []                                             # a call that left the critical section unbalanced, or asserted


def named(n):
    return [x for x in log if x[0] == n]


# ---- tasks: run, or stopped at an instruction (a time slice ends there) and resumed later ----
stops = {}


def _stop_hook(a):
    def h(_u, _a, _s, _d):
        if stops.get(a):
            stops[a] = False
            uc.emu_stop()
    uc.hook_add(UC_HOOK_CODE, h, begin=a, end=a)


def _finish(what):
    pc = uc.reg_read(UC_ARM_REG_PC)
    if pc in HANGS:
        if HANGS[pc] != "hang":
            crit_bad.append((what, HANGS[pc]))
        return HANGS[pc]
    if pc == RET:
        if e.r32(NESTING) != 0 or cpu["basepri"] != 0:
            crit_bad.append((what, e.r32(NESTING), cpu["basepri"]))
        return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF
    return uc.context_save()                             # stopped mid-way: its context, to resume


def run(fn, *args, sp, stop=None, stack=(), count=400_000_000):
    """Run a task from fn: its r0 when it returns, "hang" at a `b .`, or its context if it reached `stop`."""
    if stop is not None:
        if stop not in stops:
            _stop_hook(stop)
        stops[stop] = True
    for i, v in enumerate(stack):
        e.w32(sp + 4 * i, v)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    try:
        uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=count)
        r = _finish(fn)
    except UcError as err:                                # a fault (a bad pointer followed): say so, go on
        r = f"fault: {err}"
    if stop is not None:
        stops[stop] = False
    return r


def resume(ctx, count=400_000_000):
    if isinstance(ctx, (int, str)):                       # it never stopped (it returned, or hung): nothing to resume
        return ctx
    uc.context_restore(ctx)
    try:
        uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, RET, count=count)
    except UcError as err:
        return f"fault: {err}"
    return _finish("resume")


gui_bad = []                                              # a GUI frame that hung or did not return


def poll(n=1):
    """n GUI frames: theme.c's compose hook calls wt_poll once a frame."""
    for _ in range(n):
        r = run("wt_poll", sp=GUI_SP)
        if not isinstance(r, int):
            gui_bad.append(r)
            uc.mem_write(HEAP + 1, b"\0")                # it left gui_in set: cleared, or every later pass defers
            return


DRAWING = e.sym["fft"]                                    # wt_dsp.c's iFFT: inside a part of a frame being drawn


def tag():
    """the scratch's first word (wt_dsp.c): 0x57 << 24 | table << 16 | slot << 12 | frame << 8 | the next part"""
    w = hs()["work"]
    return e.r32(w) & 0xFFFFFFFF if w else None


def drawn(t, limit=60):
    """GUI frames until table t is handed out (a table: its block, the scratch, then its parts, ~1 M instructions each:
    40 to 48 GUI frames, test_wtdraw.py); how many it took"""
    n = 0
    while not get(t) and n < limit:
        poll()
        n += 1
    return n


# ---- stock's file command step: recorded, with the heap as the command would find it ----
steps = []
step_pause = {"armed": False, "in": False}


def step():
    if step_pause["in"]:                                  # resumed after a time slice: the command finishes
        step_pause["in"] = False
        e.ret()
        return
    rd = e.r32(MGR + 0x120)
    steps.append(dict(cmd=uc.mem_read(MGR + 0x24 + 16 * (rd & 15), 1)[0], top=e.r32(HEAP_TOP) & 0xFFFFFFFF,
                      head=e.r32(HEAP_HEAD), hold=hs()["hold"], busy=hs()["busy"], blocks=heap_blocks()))
    e.w32(MGR + 0x120, rd + 1)                            # stock pops the command before it dispatches it
    if step_pause["armed"]:                               # the command is running: a time slice for another task
        step_pause["armed"], step_pause["in"] = False, True
        uc.emu_stop()
        return
    e.ret()


e.stubs[STEP] = step


def queue(cmd, flag=0):
    wr = e.r32(MGR + 0x124)
    uc.mem_write(MGR + 0x20 + 16 * (wr & 15), struct.pack("<IBBH", 0, cmd, flag, 0))
    e.w32(MGR + 0x124, wr + 1)


def ring_empty():
    return e.r32(MGR + 0x120) == e.r32(MGR + 0x124)


def fstep(stop=None):
    """One pass of the disk task's loop through file_step: True if stock's step ran."""
    n = len(steps)
    r = run("file_step", MGR, sp=DISK_SP, stop=stop)
    return r if not isinstance(r, int) else len(steps) > n


def audio_block(k=1):
    e.w32(AUDIO_BLOCKS, e.r32(AUDIO_BLOCKS) + k)


# ---- SDRAM: master.c's block, CYBERBOX's (the Wavetable part at +0x40), the heap ----
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
CACHE, HEAP = AREA, AREA + 0x60                           # wt_voice.h WTA_CACHE, WTA_HEAP
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.meter_up()


def reset(free=0xC4000000 - 0xC3F00000):
    """The heap empty with `free` bytes between it and the permanent side; the Wavetable state as j3_alloc leaves it."""
    uc.mem_write(AREA, bytes(0xA0))                       # cache (magic 0: wt_cache_step starts it) and handshake
    e.w32(HEAP_TOP, TOP0)
    e.w32(PERM_LOW, TOP0 - free)
    e.w32(HEAP_HEAD, 0)
    e.w32(AUDIO_BLOCKS, 1000)
    e.w32(MGR + 0x120, 0)
    e.w32(MGR + 0x124, 0)


def cache():
    """wt.h struct wt_cache: table[8] at +8, frames[8] at +16, base[8] at +56."""
    return (list(struct.unpack("<8b", uc.mem_read(CACHE + 8, 8))), list(uc.mem_read(CACHE + 16, 8)),
            list(struct.unpack("<8I", uc.mem_read(CACHE + 56, 32))))


def hs():
    """wt_voice.c struct wt_heap: hold, gui_in, giving, gone_n, rescuing, busy, touch (then a byte of padding), work,
    since."""
    hold, gui_in, giving, gone_n, rescuing, busy, touch, work, since = struct.unpack("<7BxII", uc.mem_read(HEAP, 16))
    return dict(hold=hold, gui_in=gui_in, giving=giving, gone_n=gone_n, rescuing=rescuing, busy=busy, touch=touch,
                work=work, since=since)


def heap_blocks():
    """The heap's live blocks, oldest (highest) first: (header, size) from the list at 0x24002E7C (header: prev, next,
    size, self tag)."""
    out, h = [], e.r32(HEAP_HEAD) & 0xFFFFFFFF
    while h and len(out) < 64:
        if not 0xC0000000 <= h < TOP0:                    # a broken list: say where it went
            out.append((h, "broken"))
            break
        prev, nxt, size, tag = struct.unpack("<4I", uc.mem_read(h, 16))
        out.append((h, size))
        h = nxt
    return out


def heap_empty():
    return e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0 and e.r32(HEAP_HEAD) == 0


def room():
    return (e.r32(HEAP_TOP) - e.r32(PERM_LOW)) & 0xFFFFFFFF


# ---- the pads' settings, in the app's store layout {vt, entries, type, count, cap} ----
APP_PADS, ENTRIES = 0x24020088 + 0x1840, 0x24064000


def pads(spec):
    """spec: {pad index 0..15: (wave, mode, multisample)} or {pad: wave}; every other pad a plain Sample pad."""
    for p in range(16):
        w = spec.get(p, 0)
        w, mode, ms = w if isinstance(w, tuple) else (w, 0, 0)
        vals = {0x8B: mode, 0xEA: ms, 0x18B: w, 0x192: 1000, 0x193: 0, 0x163: 23, 0x165: 0}
        ent = ENTRIES + p * 0x100
        uc.mem_write(ent, b"".join(struct.pack("<HHi", i, 0, v) for i, v in vals.items()))
        uc.mem_write(APP_PADS + (p // 4) * 0xF0 + (p % 4) * 0x30, struct.pack("<IIBBHH", 0, ent, 3, 0, len(vals), 104))


def get(table):
    """The audio task's lookup: the table's block if it is whole, else 0."""
    return run("wt_cache_get", CACHE, table, sp=AUDIO_SP)


# ---- the audio task: a voice of pad 0 read for a block (wt_voice_read, as filter.c's reader calls it) ----
PAD, POOL, OUT, FR = 0xC0100000, 0xC0200000, 0xC0300000, 128
e.w32(PAD + 0x18, 0)                                      # pad id: row 0, col 0
e.w32(PAD + 0x24, POOL)                                   # its voice pool; the voice is the pool's first
e.w32(PAD + 0x554, 0)                                     # Root Note: 60
stamp = [100]


def voice(new_note=False, watch=None):
    """One block of the voice: (peak, its return, reads inside `watch` = (lo, hi))."""
    if new_note:
        stamp[0] += 1
    e.w32(POOL + 8, stamp[0])
    e.w32(OUT, FR)
    e.w32(OUT + 4, 0)
    e.w32(OUT + 8, OUT + 0x100)
    e.w32(OUT + 0xC, OUT + 0x100 + 4 * FR)
    uc.mem_write(OUT + 0x100, b"\x55" * 8 * FR)
    uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", 0.125))[0])
    reads = []
    hk = uc.hook_add(UC_HOOK_MEM_READ, lambda _u, _t, addr, _s, _v, _d: reads.append(addr), begin=watch[0], end=watch[1]) \
        if watch else None
    r = run("wt_voice_read", AREA, PAD, POOL, FR, sp=AUDIO_SP, stack=(0, OUT))
    if hk:
        uc.hook_del(hk)
    lr = np.frombuffer(bytes(uc.mem_read(OUT + 0x100, 8 * FR)), np.float32)
    return float(np.max(np.abs(lr))), r, len(reads)


# =============================================================== no Wavetable pad
reset()
pads({})
log.clear()
poll(20)
check("no Wavetable pad: 20 GUI frames take nothing from the heap (top stays 0xC4000000, the allocator never called)",
      heap_empty() and not named("halloc"), (hex(e.r32(HEAP_TOP)), named("halloc")))
pads({0: (2, 1, 0), 1: (3, 0, 1), 2: 0})
log.clear()
poll(4)
check("...nor a pad with a Wave set that is not a Sample pad (Clip), nor one with MultiSample on",
      heap_empty() and not named("halloc"), named("halloc"))
queue(0x22)
check("a project load with no table held: the step runs on the same pass (nothing to give back)",
      fstep() and steps[-1]["cmd"] == 0x22 and ring_empty(), steps[-1:])
fstep()
pads({0: 21})                                             # a Wave past the list
log.clear()
poll(2)
past = heap_empty() and not named("halloc")
reset()
pads({0: 20})                                             # Dream, the list's last
log.clear()
poll()
check("a Wave past the list (21) takes nothing; the list's last (20, Dream) takes its block on the first GUI frame",
      past and [x[1] for x in named("halloc")] == [TABLE], (past, named("halloc")))

# =============================================================== one Wavetable pad: a block, a scratch, the table
reset()
pads({0: 2})                                              # Warm
log.clear()
poll()
b = heap_blocks()
check("one Wavetable pad: the first GUI frame takes one block of 162,816 B (+16: 162,832) right under 0xC4000000",
      b == [(TOP0 - TBLK, TBLK)] and [x[1] for x in named("halloc")] == [TABLE] and cache()[2][0] == TOP0 - TABLE,
      ([(hex(h), s) for h, s in b], named("halloc")))
check("...taken inside the critical section (BASEPRI 0x50, nesting 1 at FUN_08044404), left after it",
      [(x[2], x[3]) for x in named("halloc")] == [(0x50, 1)] and len(named("in")) == len(named("out")) == 1
      and e.r32(NESTING) == 0 and cpu["basepri"] == 0, (named("halloc"), named("in"), named("out")))
poll()
b = heap_blocks()
check("...the next takes the drawing scratch (20,488 B) under it", b == [(TOP0 - TBLK, TBLK), (TOP0 - TBLK - SBLK, SBLK)]
      and hs()["work"] == TOP0 - TBLK - SBLK + 16, [(hex(h), s) for h, s in b])
log.clear()
counts, early = [], []
while cache()[1][0] < 8 and len(counts) < 60:
    early.append(get(1))
    poll()
    counts.append(cache()[1][0])
t, fr, base = cache()
check(f"...its 8 frames drawn over the next {len(counts)} GUI frames, a part of one at most each (the count up one at a "
      f"time), nothing more taken, not handed out before the 8th", fr[0] == 8 and t[0] == 1 and len(counts) <= 48
      and all(b - a in (0, 1) for a, b in zip([0] + counts, counts)) and not named("halloc") and not named("hfree")
      and early == [0] * len(early), (t, counts, named("halloc")))
check("...whole after the 8th: handed out", cache()[1][0] == 8 and get(1) == TOP0 - TABLE, (cache()[1], hex(get(1))))
log.clear()
poll()
b = heap_blocks()
check("...and the next GUI frame gives the scratch back: the heap holds exactly the table's block",
      b == [(TOP0 - TBLK, TBLK)] and e.r32(HEAP_TOP) & 0xFFFFFFFF == TOP0 - TBLK and hs()["work"] == 0
      and [x[1] for x in named("hfree")] == [TOP0 - TBLK - SBLK + 16], ([(hex(h), s) for h, s in b], named("hfree")))
check("...freed inside the critical section (BASEPRI 0x50, nesting 1 at FUN_08044470): no other task's rescue can free "
      "in the middle of it", [(x[2], x[3]) for x in named("hfree")] == [(0x50, 1)], named("hfree"))
log.clear()
poll(5)
check("...and stays so: 5 more GUI frames take and free nothing", heap_blocks() == [(TOP0 - TBLK, TBLK)]
      and not named("halloc") and not named("hfree"))
warm = bytes(uc.mem_read(TOP0 - TABLE, TABLE))
peak, ended, _ = voice(new_note=True)
voice()
peak = max(peak, voice()[0])
check("...and the pad sounds (a voice of it reads the table)", peak > 0.05 and ended == 0, (peak, ended))

# =============================================================== light commands and the settings save
check("file_step with an empty ring: stock's step is not called", not fstep() and hs()["hold"] == 0)
for cmd, flag, what in ((0x12, 0, "a folder listing 0x12"), (0x10, 0, "the project scan 0x10"), (0x20, 0, "Save 0x20 without the .als")):
    before = (cache(), heap_blocks())
    queue(cmd, flag)
    ran = fstep()
    check(f"{what}: the step runs on the same pass, the tables stay, the GUI not held",
          ran and steps[-1]["cmd"] == cmd and (cache(), heap_blocks()) == before and hs()["hold"] == 0, (ran, steps[-1:], hs()))
pads({0: 2, 1: 5})                                        # a second pad wants another table
before = (cache(), heap_blocks())
queue(0x05)
ran = fstep()
check("the settings save 0x05: the step runs on the same pass, the tables NOT given back, the GUI held off",
      ran and steps[-1]["cmd"] == 0x05 and steps[-1]["hold"] == 1 and (cache(), heap_blocks()) == before, (ran, hs()))
log.clear()
poll(3)
check("...held: the GUI takes nothing for the second pad's table", not named("halloc") and heap_blocks() == before[1],
      named("halloc"))
fstep()
poll()
check("...the next pass finds the ring empty and lets the GUI go: it takes the second pad's block",
      hs()["hold"] == 0 and len(heap_blocks()) == 2 and [x[1] for x in named("halloc")] == [TABLE], named("halloc"))
pads({0: 2})                                              # the second pad off again (its block stays, empty)

# =============================================================== a project load while tables are held
held = heap_blocks()
lo, hi = min(h for h, _ in held), TOP0 - 1
queue(0x22)
n0 = len(steps)
ran = fstep()
t, fr, base = cache()
check("project load 0x22 queued with tables held: the step does NOT run, every block is out of the cache",
      not ran and base == [0] * 8 and fr == [0] * 8 and t == [-1] * 8 and hs()["hold"] == 1 and hs()["giving"] == 1, (ran, cache(), hs()))
check("...but not freed yet: the audio block in hand may still read its table", heap_blocks() == held,
      ([(hex(h), s) for h, s in heap_blocks()]))
peak, ended, reads = voice(watch=(lo, hi))
check("...the audio task's next block: silence, the note goes on, nothing read from the blocks",
      peak == 0 and ended == 0 and reads == 0, (peak, ended, reads))
log.clear()
poll(3)
check("...the GUI meanwhile takes nothing, frees nothing (held)", not named("halloc") and not named("hfree"), log)
ran = [fstep()]
audio_block()
ran.append(fstep())
check("...the step still waits after one audio block, and the blocks are still there", ran == [False, False]
      and heap_blocks() == held and len(steps) == n0, ran)
audio_block()
step_pause["armed"] = True
ctx = fstep()
step_pause["armed"] = False
check("...after the second: the blocks freed and the step runs on an EMPTY heap (top 0xC4000000, head 0)",
      len(steps) == n0 + 1 and steps[-1]["cmd"] == 0x22 and steps[-1]["top"] == TOP0 and steps[-1]["head"] == 0
      and steps[-1]["blocks"] == [] and steps[-1]["hold"] == 1, steps[-1:])
log.clear()
poll(3)                                                   # a time slice for the GUI while the load runs
check("...while the load runs the GUI takes nothing (hold)", not named("halloc") and heap_empty(), named("halloc"))
check("...and the load finishes", isinstance(resume(ctx), int) and ring_empty() and not step_pause["in"])
log.clear()
poll(2)
check("...after it, still held until the disk task's next pass", not named("halloc") and heap_empty())
check("...that pass, with the ring empty, does not call the step and lets the GUI go", not fstep() and hs()["hold"] == 0)
peak, ended, reads = voice(watch=(lo, hi))
check("wt_voice_read after the give-back: silence, no crash, the note still running, nothing read from the freed blocks",
      peak == 0 and ended == 0 and reads == 0, (peak, ended, reads))
n = drawn(1)
t, fr, base = cache()
check(f"the GUI draws the table again: one block, whole after {n} GUI frames (block, scratch, its parts) and handed out",
      t[0] == 1 and fr[0] == 8 and get(1) == base[0] and base[0] == TOP0 - TABLE and n <= 50, (t, fr, [hex(x) for x in base]))
poll()
check("...byte for byte the table it drew before, and the heap again holds exactly it (the empty block not retaken)",
      base[0] == TOP0 - TABLE and bytes(uc.mem_read(base[0], TABLE)) == warm and heap_blocks() == [(TOP0 - TBLK, TBLK)],
      heap_blocks())
voice(new_note=True)
check("...and the pad sounds again", voice()[0] > 0.05)

# =============================================================== the other commands that use the heap
for cmd, flag, what in ((0x23, 0, "Pack 0x23"), (0x24, 0, "Clean 0x24"), (0x04, 0, "the settings load 0x04"),
                        (0x21, 1, "Save As 0x21 (.als)"), (0x20, 1, "Save 0x20 with the .als")):
    reset()
    pads({0: 2})
    poll(3)                                               # a block, the scratch, a frame drawn
    held = heap_blocks()
    queue(cmd, flag)
    n0 = len(steps)
    seen = [fstep(), fstep()]
    audio_block()
    seen.append(fstep())
    kept = heap_blocks() == held
    audio_block()
    seen.append(fstep())
    s = steps[-1] if len(steps) > n0 else {}
    poll()
    stayed = heap_empty()
    fstep()
    check(f"{what} with a block and the scratch held: no step until out of the cache + two audio blocks + freed, then "
          f"one on an empty heap; the GUI held until the ring empties",
          len(held) == 2 and seen == [False, False, False, True] and kept and len(steps) == n0 + 1 and s.get("cmd") == cmd
          and s.get("top") == TOP0 and s.get("head") == 0 and stayed and hs()["hold"] == 0 and hs()["giving"] == 0,
          (held, seen, kept, s, stayed, hs()))

# =============================================================== two tables at once; a pad's table changed; a queue
reset()
pads({0: 2, 15: 5})                                       # Warm on the first pad, Glass on the last (row 3, col 3)
log.clear()
drawn(1)                                                  # Warm: block, scratch, its parts;
poll()                                                    # then Glass's block
t, fr, base = cache()
two = [(TOP0 - TBLK, TBLK), (TOP0 - 2 * TBLK, TBLK)]
check("two Wavetable pads (the first and the last): once the first table is whole the second's block goes right under it, "
      "where the scratch was (given back first: no hole left between the tables)",
      t[0] == 1 and fr[0] == 8 and base[:2] == [TOP0 - TABLE, TOP0 - TBLK - TABLE] and heap_blocks() == two
      and hs()["work"] == 0 and [x[1] for x in named("halloc")] == [TABLE, SCRATCH, TABLE],
      (t, fr, [hex(x) for x in base], [(hex(h), n) for h, n in heap_blocks()], [x[1] for x in named("halloc")]))
poll(2)                                                   # Glass: the scratch again, a part of its first frame
pads({0: 2, 15: 7})                                       # the last pad from Glass to PWM
log.clear()
n = 0
while cache()[1][1] < 2 and n < 20:
    poll()
    n += 1
t, fr, base = cache()
check("...the last pad's table changed (Glass, half drawn, to PWM): PWM drawn into Glass's block, no block taken, Glass no "
      "longer handed out", t[:2] == [1, 6] and fr[1] == 2 and base[1] == TOP0 - TBLK - TABLE and not named("halloc")
      and heap_blocks() == two + [(TOP0 - 2 * TBLK - SBLK, SBLK)] and get(4) == 0 and get(1) == TOP0 - TABLE,
      (t, fr, [hex(x) for x in base], [x[1] for x in named("halloc")], [(hex(h), n) for h, n in heap_blocks()]))
held = heap_blocks()
for i in range(16):                                       # the ring as the unit leaves it: old commands in every slot
    uc.mem_write(MGR + 0x20 + 16 * i, struct.pack("<IBBH", 0, 0x12, 0, 0))
e.w32(MGR + 0x120, 0x2E)                                  # the indices run free (each use masks them with 15): 46
e.w32(MGR + 0x124, 0x2E)                                  # commands so far, the next in slot 14
queue(0x12)                                               # slot 14: a folder listing
queue(0x22)                                               # slot 15: a project load
queue(0x23)                                               # slot 0, the ring wrapped: Pack
n0 = len(steps)
ran = [fstep(), fstep(), fstep()]
audio_block(2)
ran += [fstep(), fstep(), fstep()]
s = steps[n0:]
check("three commands queued across the ring's wrap (a listing 0x12 in slot 14, a load 0x22 in 15, Pack 0x23 in 0): each "
      "told by its own slot - the listing runs at once on the tables, the load waits for the give-back and runs on an "
      "empty heap, Pack runs at once after it; the GUI let go once the ring is empty",
      ran == [True, False, False, True, True, False] and [x["cmd"] for x in s] == [0x12, 0x22, 0x23] and s[0]["blocks"] == held
      and all(x["top"] == TOP0 and x["head"] == 0 for x in s[1:]) and hs()["hold"] == 0 and hs()["giving"] == 0,
      (ran, [(hex(x["cmd"]), hex(x["top"])) for x in s], hs()))

# =============================================================== the GUI in its step when the disk task comes
reset()
pads({0: 2})
poll(2)                                                   # the block and the scratch
gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)            # the GUI's time slice ends mid-draw
before = (cache(), heap_blocks())
queue(0x22)
ran = fstep()
check("GUI mid-step (gui_in set, stopped inside the drawing): file_step defers - no step, nothing out of the cache",
      not isinstance(gui, int) and hs()["gui_in"] == 1 and not ran and (cache(), heap_blocks()) == before
      and hs()["hold"] == 1 and hs()["giving"] == 0, (gui, hs(), ran))
check("...the GUI's slice resumes: it finishes its part of the frame (its scratch's tag says how far) and leaves its step",
      isinstance(resume(gui), int) and hs()["gui_in"] == 0 and cache()[1][0] == 0 and tag() >> 24 == 0x57
      and tag() & 0xFF > 0, (hs(), cache()[1], tag()))
log.clear()
t0 = tag()
poll()
check("...and its next frame, seeing hold, does nothing", cache()[1][0] == 0 and tag() == t0 and not named("halloc"))
ran = [fstep()]
check("...the disk task's next pass takes the blocks out", ran == [False] and hs()["giving"] == 1 and cache()[2] == [0] * 8)
audio_block(2)
ran.append(fstep())
check("...and two audio blocks later the load runs on an empty heap", ran == [False, True] and steps[-1]["top"] == TOP0
      and steps[-1]["head"] == 0, steps[-1:])
fstep()

# =============================================================== the handshake at its tightest
# Each side writes its own flag, then reads the other's (wt_gui_step: gui_in, then hold; wt_fileop: hold, then gui_in).
# A time slice that ends just after a side has read the other's flag (0) must still leave one of them out of the heap.
def after_load(fn, off):
    """(the address after fn's first byte load from the Wavetable area + off, True) - hold is at +0x60, gui_in at +0x61 -
    or (fn's entry, False) if it never reads that flag."""
    a = e.sym[fn] & ~1
    ins = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS).disasm(bytes(uc.mem_read(a, 0xC0)), a))
    for i, x in enumerate(ins):
        if x.mnemonic.startswith("ldrb") and x.op_str.endswith(f"#{off:#x}]"):
            return ins[i + 1].address, True
    return a, False


reset()
pads({0: 2})
poll(2)
at, found = after_load("wt_gui_step", 0x60)
gui = run("wt_poll", sp=GUI_SP, stop=at)                  # the GUI has read hold (0)
before = (cache(), heap_blocks())
queue(0x22)
ran = fstep()
check("the GUI's slice ending just after it read hold (0): the disk task's pass sees gui_in and takes nothing out",
      found and not isinstance(gui, int) and not ran and (cache(), heap_blocks()) == before and hs()["giving"] == 0,
      (found, gui, ran, hs()))
r = resume(gui) if not isinstance(gui, int) else gui
ran = [fstep()]
audio_block(2)
ran.append(fstep())
check("...the GUI finishes its frame; then the blocks go back and the load runs on an empty heap",
      isinstance(r, int) and cache()[1][0] == 0 and ran == [False, True] and steps[-1]["top"] == TOP0 and steps[-1]["head"] == 0,
      (r, ran, steps[-1:]))
fstep()

reset()
pads({0: 2})
poll(2)
queue(0x22)
at, found = after_load("wt_fileop", 0x61)
disk = run("file_step", MGR, sp=DISK_SP, stop=at)         # the disk task has read gui_in (0)
fr0 = cache()[1][0]
log.clear()
r = run("wt_poll", sp=GUI_SP, stop=DRAWING)
check("the disk task's slice ending just after it read gui_in (0): the GUI's step, seeing hold, draws and takes nothing",
      found and not isinstance(disk, int) and isinstance(r, int) and cache()[1][0] == fr0 and not named("halloc"),
      (found, disk, r, cache()[1]))
r = resume(disk) if not isinstance(disk, int) else disk
audio_block(2)
check("...the disk task goes on: the blocks out, two audio blocks, the load on an empty heap",
      isinstance(r, int) and fstep() and steps[-1]["top"] == TOP0 and steps[-1]["head"] == 0 and len(steps[-1]["blocks"]) == 0, (r, steps[-1:]))
fstep()

# =============================================================== take's limits
for short in (1, 16):
    reset(free=TBLK + MARGIN - short)
    pads({0: 2})
    log.clear()
    poll(12)
    peak = max(voice(new_note=True)[0], voice()[0])
    check(f"room {short} B short of block + 64 KB: take refuses, FUN_08044404 never called (it hangs), the heap untouched, "
          f"the pad silent", not named("halloc") and not named("hang") and heap_empty() and get(1) == 0 and peak == 0,
          (named("halloc"), peak))
reset(free=TBLK + MARGIN)
pads({0: 2})
log.clear()
poll(12)
peak = max(voice(new_note=True)[0], voice()[0])
check("room exactly block + 64 KB: no block taken (a block is taken only with room for its drawing scratch too, or it "
      "would sit there silent): FUN_08044404 never called, the heap untouched, the pad silent, no hang",
      not named("halloc") and heap_empty() and not named("hang") and peak == 0, (named("halloc"), room(), peak))
reset(free=TBLK + SBLK + MARGIN)
pads({0: 2})
log.clear()
drawn(1)
poll()
check("room exactly block + scratch + 64 KB: the block, then the scratch; the table drawn whole, the scratch given back, "
      "the 64 KB margin never cut into", [x[1] for x in named("halloc")] == [TABLE, SCRATCH] and not named("hang")
      and heap_blocks() == [(TOP0 - TBLK, TBLK)] and room() >= MARGIN, (named("halloc"), room()))

# the disk task in the middle of a permanent allocation that crosses the heap: the bottom is moved BEFORE the test
# (FUN_0804436c 0x08044384), so the GUI can see bottom > top for a moment
reset(free=0x2000)
pads({0: 2})
disk = run(PERM, 0x3000, 1, sp=DISK_SP, stop=0x08044386)
log.clear()
poll()
check("bottom past the top (a permanent allocation half way, the GUI's slice in between): take refuses, no hang",
      (e.r32(PERM_LOW) - e.r32(HEAP_TOP)) & 0xFFFFFFFF < 0x80000000 and not named("halloc") and not named("hang"),
      (hex(e.r32(PERM_LOW)), named("halloc")))
r = resume(disk)
check("...(and that allocation, with no table held, ends in stock's hang)", r == "hang", r)

# =============================================================== the permanent allocator runs into the heap
reset(free=0x100000)
pads({0: 2})
drawn(1)                                                  # the table whole,
poll()                                                    # the scratch given back
held = heap_blocks()
voice(new_note=True)
playing = voice()[0]
lo = min(h for h, _ in held)
e.w32(PERM_LOW, lo - 0x1000)                              # 4 KB of room left
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
r = run(PERM, 0x2000, 1, sp=DISK_SP)
check("FUN_0804436c asked for more than the room, tables held: returns the old bottom, no hang",
      held == [(TOP0 - TBLK, TBLK)] and r == old and not named("hang") and e.r32(PERM_LOW) & 0xFFFFFFFF == old + 0x2000,
      (r, hex(old), named("hang")))
check("...every table given back: the cache empty, the heap empty (top 0xC4000000, head 0)",
      cache()[2] == [0] * 8 and cache()[1] == [0] * 8 and heap_empty() and [x[1] for x in named("hfree")] == [TOP0 - TABLE],
      (cache(), hex(e.r32(HEAP_TOP)), named("hfree")))
peak, ended, reads = voice(watch=(lo, TOP0 - 1))
check("...the pad, sounding before, now silent: no crash, nothing read from the freed block",
      playing > 0.05 and peak == 0 and ended == 0 and reads == 0, (playing, peak, reads))

reset(free=0x1000)
pads({})
log.clear()
r = run(PERM, 0x2000, 1, sp=DISK_SP)
check("...with no table held: the hang at 0x0808A37C, as stock", r == "hang" and heap_empty(), (r, log[-3:]))

reset(free=0x100000)
pads({0: 2})
poll(2)
gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)             # the GUI mid-draw
held = heap_blocks()
e.w32(PERM_LOW, min(h for h, _ in held) - 0x1000)
r = run(PERM, 0x2000, 1, sp=DISK_SP)
check("...with the GUI inside its drawing step and not let finish (its yields run nothing here: as for a task that "
      "outranks it): no table drawn whole to give back, and the scratch it writes into is the lowest block - nothing "
      "given back, the hang as stock", not isinstance(gui, int) and r == "hang" and heap_blocks() == held
      and cache()[2][0] != 0, (r, heap_blocks()))
resume(gui)

# the permanent allocator crosses while a load's blocks wait for the audio task (out of the cache, not freed yet)
reset(free=0x100000)
pads({0: 2})
poll()                                                    # the table's block
held = heap_blocks()
queue(0x22)
waiting = fstep() is False and hs()["giving"] == 1 and heap_blocks() == held
e.w32(PERM_LOW, min(h for h, _ in held) - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
r = run(PERM, 0x2000, 1, sp=GUI_SP)                       # any task's permanent allocation: the GUI's here
check("FUN_0804436c crossing while a load's blocks wait for the audio task: those blocks freed at once, it returns the old "
      "bottom, no hang, the heap empty", waiting and r == old and heap_empty() and hs()["giving"] == 0 and hs()["gone_n"] == 0
      and [x[1] for x in named("hfree")] == [TOP0 - TABLE], (waiting, r, hex(old), named("hfree"), hs()))
log.clear()
audio_block(2)
ran = fstep()
check("...the disk task's next pass frees nothing twice and runs the load on the empty heap", ran and not named("hfree")
      and steps[-1]["cmd"] == 0x22 and steps[-1]["top"] == TOP0 and steps[-1]["head"] == 0, (ran, steps[-1:], named("hfree")))
fstep()
reset(free=0x100000)
pads({0: 2})
poll()                                                    # the table's block
e.w32(PERM_LOW, TOP0 - TBLK - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
r = run(PERM, TOP0 - old, 1, sp=DISK_SP)
check("...and one that needs the room to its last byte once the table is back returns too (stock's own test: the bottom "
      "past the top)", r == old and e.r32(PERM_LOW) & 0xFFFFFFFF == TOP0 and heap_empty(), (r, hex(old), hex(e.r32(PERM_LOW))))

# The rescue's own window: wt_rescue (in the task whose permanent allocation crossed the heap) tests gui_in, then
# takes the blocks out and frees them. A GUI step that BEGINS in between (its slice, at the same priority) finds hold and
# giving clear, and goes on drawing into a block the rescue then hands to the permanent allocation. Unless that window
# is closed (the GUI held off, or no task switch possible: a critical section), the GUI writes into memory it no longer
# owns.
reset(free=0x100000)
pads({0: 2})
poll(2)                                                   # mid-drawing: the table's block and the scratch
held = heap_blocks()
lo = min(h for h, _ in held)
e.w32(PERM_LOW, lo - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
at, _ = after_load("wt_rescue", 0x61)                     # (no gui_in test at all: its entry)
disk = run(PERM, 0x1000 + SBLK + 0x8000, 1, sp=DISK_SP, stop=at)   # it has read gui_in (0)
masked = cpu["basepri"] != 0                              # inside a critical section no slice can end here
writes = []
if not isinstance(disk, int) and not masked:
    gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)        # the GUI's slice: its step begins
    r = resume(disk)                                      # the rescue finishes, the allocation returns
    new = e.r32(PERM_LOW) & 0xFFFFFFFF
    if not isinstance(gui, int):
        hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: writes.append(a), begin=old, end=new - 1)
        resume(gui)
        uc.hook_del(hk)
else:
    r = resume(disk) if not isinstance(disk, int) else disk
check("a GUI step beginning inside wt_rescue's window (after its gui_in test, before the blocks are out) never writes "
      "into the blocks the rescue gives to the permanent allocation", r == old and not writes,
      (hex(r) if isinstance(r, int) else r, f"{len(writes)} GUI writes into the new permanent block [{old:#x}, +{0x1000 + SBLK + 0x8000:#x})"))

# =============================================================== the rescue and the other tasks' heap calls
# wt_rescue runs in whatever task's permanent allocation crossed the heap. Stock's heap takes no lock: FUN_08044404
# moves the top (0x08044426) before it links the block (0x08044448 / 0x0804444a), FUN_08044470 reads a block's
# neighbours (0x0804447c / 0x08044480) before it writes them. A task stopped in between, the rescue must not free.
CUR_TCB, DISK_HANDLE = 0x2401F2A8, 0x24002E70             # FreeRTOS pxCurrentTCB; the disk task's handle (main's third)
GUI_TCB, DISK_TCB, AUDIO_TCB = 0x24019500, 0x2401DE00, 0x2401BD00   # stand-ins: the rescue only compares them
e.w32(DISK_HANDLE, DISK_TCB)
YIELD = e.sym.get("yield")                                # wt_voice.c: the rescue lets a task of its priority run
OSC_WT = e.sym.get("osc_wt") or e.sym["wt_pad_table"]    # wt_voice.c: the GUI's scan reads each pad's P_OSC / P_WT here
OSC_WT_END = min(a for a in e.sym.values() if a > OSC_WT)


def task(tcb):
    """the task the RTOS has running (pxCurrentTCB)"""
    e.w32(CUR_TCB, tcb)


def one_table():
    reset(free=0x100000)
    pads({0: 2})
    drawn(1)
    poll()                                                # the table whole, the scratch given back
    return heap_blocks()


held = one_table()
queue(0x12)
fstep()
light = steps[-1]["busy"]
queue(0x05)
save = (fstep(), steps[-1]["busy"], hs()["busy"])
after = (fstep(), hs()["busy"])
queue(0x22)
ran = [fstep()]
audio_block(2)
ran.append(fstep())
load = steps[-1]["busy"]
fstep()
check("busy (the disk task in a file command that uses the heap) is set from the pass that lets such a command run to "
      "the next pass: the settings save 0x05 (run on the tables), a load 0x22 (after the give-back); never a listing 0x12",
      light == 0 and save == (True, 1, 1) and after == (False, 0) and ran == [False, True] and load == 1
      and hs()["busy"] == 0, (light, save, after, ran, load, hs()))

held = one_table()
queue(0x05)
fstep()                                                   # the save runs on the tables: its tinyxml takes from the heap
task(DISK_TCB)
disk = run(HALLOC, 0x200, sp=DISK_SP, stop=0x08044430)    # FUN_08044404: the top moved and tested, the block not linked
mid = e.r32(HEAP_TOP) & 0xFFFFFFFF
task(GUI_TCB)
e.w32(PERM_LOW, mid - 0x1000)
log.clear()
r = run(PERM, 0x2000, 1, sp=GUI_SP)                       # a permanent allocation in the GUI task crosses the heap
freed, kept = named("hfree"), (e.r32(HEAP_TOP) & 0xFFFFFFFF, cache()[2][0])
task(DISK_TCB)
blk = resume(disk)
check("the settings save's tinyxml stopped inside FUN_08044404 (the top moved, its block not linked yet) and a permanent "
      "allocation in the GUI task crossing the heap: the rescue leaves the heap alone (no FUN_08044470, the table kept: "
      "the hang, as stock); the save's block is then linked under the table and the top is on it",
      not isinstance(disk, int) and r == "hang" and not freed and kept == (mid, TOP0 - TABLE) and blk == mid + 16
      and heap_blocks() == held + [(mid, 0x210)] and e.r32(HEAP_TOP) & 0xFFFFFFFF == mid,
      (disk, r, freed, [hex(x) for x in kept], hex(blk) if isinstance(blk, int) else blk,
       [(hex(h), n) for h, n in heap_blocks()], hex(e.r32(HEAP_TOP) & 0xFFFFFFFF)))

held = one_table()
queue(0x05)
fstep()
task(DISK_TCB)
x = run(HALLOC, 0x200, sp=DISK_SP)                        # a tinyxml block of the save, under the table
disk = run(HFREE, x, sp=DISK_SP, stop=0x08044486)         # FUN_08044470 freeing it: neighbours read, nothing written
task(GUI_TCB)
e.w32(PERM_LOW, x - 16 - 0x1000)
log.clear()
r = run(PERM, 0x2000, 1, sp=GUI_SP)
freed = named("hfree")
task(DISK_TCB)
resume(disk)
check("...stopped inside FUN_08044470 (the save freeing its own block: its neighbours read, nothing written yet): the "
      "rescue leaves the heap alone, and the freeing ends with the heap holding the table alone, the top on it",
      not isinstance(disk, int) and r == "hang" and not freed and heap_blocks() == held
      and e.r32(HEAP_TOP) & 0xFFFFFFFF == held[-1][0], (disk, r, freed, [(hex(h), n) for h, n in heap_blocks()]))

held = one_table()
queue(0x05)
fstep()
task(DISK_TCB)                                            # the save's own permanent allocation: in no heap call
e.w32(PERM_LOW, held[-1][0] - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
r = run(PERM, 0x2000, 1, sp=DISK_SP)
check("...the save's own permanent allocation (the disk task itself, in no heap call then) crossing the heap: the table "
      "goes back and it returns, as before busy", r == old and heap_empty() and [x[1] for x in named("hfree")] == [TOP0 - TABLE],
      (r, hex(old), named("hfree")))
fstep()


def two_tables():
    """Warm whole in slot 0; Glass being drawn in slot 1 (its block under Warm's, the scratch under it)"""
    reset(free=0x100000)
    pads({0: 2, 1: 5})
    drawn(1)
    poll(3)                                               # Glass's block, the scratch, a part of its first frame


two_tables()
gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)             # the GUI inside its step, drawing Glass
held = heap_blocks()
task(AUDIO_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
log.clear()
r = run(PERM, 0x2000, 1, sp=AUDIO_SP)                     # in a task that outranks the GUI: it cannot let it finish
freed = [x[1] for x in named("hfree")]
t, fr, base = cache()
writes = []
hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: writes.append(a), begin=held[0][0], end=TOP0 - 1)
g = resume(gui)
uc.hook_del(hk)
check("the GUI inside its drawing step (Glass, slot 1) and a permanent allocation crossing in a task that outranks it "
      "(the audio task: it cannot let the GUI finish): Warm, drawn whole, goes back; Glass's block and the scratch, "
      "which the GUI writes into, stay (the scratch is the lowest block: still no room, the hang as stock)",
      not isinstance(gui, int) and r == "hang" and freed == [TOP0 - TABLE] and t[:2] == [-1, 4] and base[0] == 0
      and base[1] == held[1][0] + 16 and hs()["work"] == held[2][0] + 16 and heap_blocks() == held[1:],
      (gui, r, freed, t, [hex(b) for b in base], [(hex(h), n) for h, n in heap_blocks()]))
check("...and the GUI's step then ends writing nothing into Warm's freed block", isinstance(g, int) and not writes,
      (g, len(writes)))

two_tables()
gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)
held = heap_blocks()
task(DISK_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
disk = run(PERM, 0x2000, 1, sp=DISK_SP, stop=YIELD)      # the disk task, the GUI's priority: the rescue yields to it
g = resume(gui) if YIELD and not isinstance(disk, (int, str)) else gui
r = resume(disk)
check("...the same with the disk task's permanent allocation (the GUI's priority): the rescue yields, the GUI finishes "
      "its step (a part of a frame: ~1 M instructions at most), then every block goes back - Warm, Glass, the scratch - "
      "and the allocation returns, no hang", isinstance(g, int) and r == old and heap_empty() and cache()[2] == [0] * 8
      and hs()["work"] == 0 and sorted(x[1] for x in named("hfree")) == sorted(h + 16 for h, _ in held),
      (disk if isinstance(disk, (int, str)) else "stopped", g, r, hex(old), named("hfree")))

two_tables()                                              # the same, the GUI given only a short slice at each yield
gui = run("wt_poll", sp=GUI_SP, stop=DRAWING)
held = heap_blocks()
task(DISK_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
disk = run(PERM, 0x2000, 1, sp=DISK_SP, stop=YIELD)
g, n_y = gui, 0
while YIELD and not isinstance(disk, (int, str)) and n_y < 500:
    n_y += 1
    task(GUI_TCB)
    g = resume(g, count=50_000)                           # a slice of the GUI's step, its end not reached yet
    task(DISK_TCB)
    disk = resume(disk, count=1)                          # past the yield it stopped at
    stops[YIELD] = True
    disk = resume(disk)                                   # the rescue goes on: another yield, or past its wait
stops[YIELD] = False
check(f"...and when the GUI needs many slices to finish its step ({n_y} yields of 50,000 instructions each), the rescue "
      "keeps yielding until it has: then every block goes back and the allocation returns, no hang",
      isinstance(g, int) and n_y > 1 and disk == old and heap_empty() and hs()["work"] == 0,
      (n_y, g if isinstance(g, (int, str)) else "stopped", disk if isinstance(disk, (int, str)) else "stopped"))

two_tables()
gui = run("wt_poll", sp=GUI_SP, stop=OSC_WT)             # in its step, still working out what the pads want (its read of
held = heap_blocks()                                      # pad 0's P_OSC / P_WT, wt_voice.c osc_wt)
touch_then = hs()["touch"]
task(AUDIO_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
r = run(PERM, 0x2000, 1, sp=AUDIO_SP)
writes = []
hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: writes.append(a), begin=old, end=old + 0x2000 - 1)
g = resume(gui)
uc.hook_del(hk)
check("the GUI in its step but not drawing (working out which tables its pads want) and a permanent allocation crossing "
      "in a task that outranks it: every block goes back, the scratch too (the GUI writes none before it looks at the "
      "cache again), and the allocation returns, no hang", not isinstance(gui, int) and touch_then == 0 and r == old
      and sorted(x[1] for x in named("hfree")) == sorted(h + 16 for h, _ in held), (gui, touch_then, r, named("hfree")))
check("...and the GUI's step then ends writing nothing into the memory the allocation was given (it takes a new block "
      "for its tables, from the top)", isinstance(g, int) and not writes and hs()["gui_in"] == 0, (g, len(writes)))

two_tables()
p = run("wt_table_in", AREA, 1, sp=GUI_SP)                # a screen reading Warm: its data in hand until wt_table_out
held = heap_blocks()
task(AUDIO_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
log.clear()
r = run(PERM, 0x2000, 1, sp=AUDIO_SP)
check("a screen reading a drawn table (between wt_table_in and wt_table_out) and a permanent allocation crossing in a "
      "task that outranks the GUI: none of the cache's blocks go back (the hang, as stock)",
      p == TOP0 - TABLE and hs()["touch"] == 2 and r == "hang" and not named("hfree") and heap_blocks() == held
      and get(1) == TOP0 - TABLE, (hex(p), hs(), r, named("hfree")))
run("wt_table_out", AREA, sp=GUI_SP)
check("...wt_table_out lets go of both (touch, then gui_in)", hs()["touch"] == 0 and hs()["gui_in"] == 0, hs())


def victim_setup():
    """Warm and Glass whole in slots 0 and 1, the scratch still held (no idle step yet); pad 0 from Warm to Comb: the
    next step gives Comb Warm's block (drawn whole, wanted by no pad) and draws into it at once"""
    reset(free=0x100000)
    pads({0: 2, 1: 5})
    drawn(1)
    drawn(4)
    pads({0: 16, 1: 5})


victim_setup()
first = []
hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: first.append(uc.reg_read(UC_ARM_REG_PC)) if not first
                 else None, begin=CACHE + 16, end=CACHE + 16)            # frames[0]: the victim's count, set to 0 first
poll()
uc.hook_del(hk)
at = first[0] if first else None
victim_setup()
work0, held = hs()["work"], heap_blocks()
gui = run("wt_poll", sp=GUI_SP, stop=at) if at else None  # the victim chosen, its count not yet 0
task(AUDIO_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
log.clear()
r = run(PERM, 0x2000, 1, sp=AUDIO_SP)
freed = sorted(x[1] for x in named("hfree"))
writes = []
hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: writes.append(a), begin=held[1][0], end=TOP0 - 1)
g = resume(gui) if gui is not None else None
uc.hook_del(hk)
t, fr, base = cache()
check("the GUI stopped where it gives Comb a block drawn whole (Warm's: chosen, its count not yet 0) and a permanent "
      "allocation crossing in a task that outranks it: Warm and Glass, both drawn whole, go back, the scratch stays; "
      "the GUI then finds Warm's slot without its block: it gives it no table, draws nothing, and its step ends",
      at and work0 and not isinstance(gui, int) and r == "hang" and freed == sorted([TOP0 - TABLE, held[1][0] + 16])
      and isinstance(g, int) and not writes and base[:2] == [0, 0] and t[:2] == [-1, -1] and fr[:2] == [0, 0]
      and hs()["work"] == work0, (hex(at) if at else at, r, freed, g, len(writes), t, fr, [hex(b) for b in base]))
e.w32(PERM_LOW, 0xC3F00000)                               # (that allocation hung in its task: room again, to go on)
n = 0
while not (get(15) and get(4)) and n < 120:
    poll()
    n += 1
check("...Comb and Glass are then drawn again, each into a block of its own, both whole and byte for byte",
      get(15) and get(4) and get(15) != get(4) and hashlib.sha256(bytes(uc.mem_read(get(15), TABLE))).hexdigest()[:16]
      == "f33db4ab178a2bcf" and hashlib.sha256(bytes(uc.mem_read(get(4), TABLE))).hexdigest()[:16] == "67ac86c6a99b93eb",
      (n, hex(get(15)), hex(get(4))))

# =============================================================== the scan's kept places, the drawing in parts, the rescue
# The three meet in one GUI step: its scan reads each pad's P_OSC / P_WT at the places kept at WTA_IDX (wt_voice.c
# osc_wt), the drawing goes on a part of a frame a step from the state in its scratch (wt_dsp.c draw), and a rescue may
# take the blocks between them. Stores of 109 settings (ours where stock's sit), changed behind the kept places while a
# table is half drawn.
_idx = re.search(r"#define WTA_IDX\s+(0x[0-9a-fA-F]+)u", open("src/wavetable/wt_voice.h").read())
IDX = AREA + (int(_idx.group(1), 16) if _idx else 0x9C)          # (a build without the places: the word there)
SHA = {1: "7944788c0e79c04bde7355ce2392d043", 4: "67ac86c6a99b93eb083ec6add38a5ab2",   # test_wtdraw.py BASE_SHA: Warm,
       15: "f33db4ab178a2bcf02fd2d98eecdb704"}                                         # Glass, Comb
P_MODE, P_MULTISAM, P_WT, P_OSC = 0x8B, 0xEA, 0x18B, 0x13D
LAYOUT = list(range(0x200, 0x200 + 109))                  # one Sample pad layout for all (stock builds every store of a
for k_, pid_ in ((8, P_MODE), (32, P_MULTISAM), (94, P_WT), (99, P_OSC)):   # kind from the same defaults)
    LAYOUT[k_] = pid_
ST_AT = 0xC0600000                                        # the stores' arrays (SDRAM nothing else here uses)


def store_of(p):
    return APP_PADS + (p // 4) * 0xF0 + (p % 4) * 0x30


def put(p, vals, order=LAYOUT, at=None):
    """pad p's store written raw, as stock's memcpy of a store, a load or an undo leave it: `order`'s ids with vals'
    values (0 for the rest), its array its own (or `at`), type 3, the count with it"""
    at = at or ST_AT + p * 0x1000
    uc.mem_write(at, b"".join(struct.pack("<HHi", i, 0, vals.get(i, 0)) for i in order))
    uc.mem_write(store_of(p), struct.pack("<IIBBHH", 0, at, 3, 0, len(order), 110))


def want_ref():
    """stock's search (FUN_08093e9c: the first entry with the id, else 0) of every store as it is: a table for a plain
    Sample pad (P_MODE 0, P_MULTISAM 0) with P_OSC 0 and P_WT 1..20"""
    w = 0
    for p in range(16):
        en, _, _, n = struct.unpack("<IBBH", uc.mem_read(store_of(p) + 4, 8))
        f = {}
        for k in range(n):
            i, v = struct.unpack("<Hxxi", uc.mem_read(en + 8 * k, 8))
            f.setdefault(i, v)
        if not f.get(P_MODE, 0) and not f.get(P_MULTISAM, 0) and not f.get(P_OSC, 0) and 1 <= f.get(P_WT, 0) <= 20:
            w |= 1 << (f[P_WT] - 1)
    return w


wants, want_bad = [], []
uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d: wants.append(uc.reg_read(UC_ARM_REG_R2) & 0xFFFFFFFF),
            begin=e.sym["wt_cache_step"], end=e.sym["wt_cache_step"])


def frame():
    """a GUI frame: the want it hands wt_cache_step against stock's search of the stores (the disk task holds none off)"""
    ref, n = want_ref(), len(wants)
    poll()
    if len(wants) != n + 1 or wants[-1] != ref:
        want_bad.append((len(wants) - n, hex(wants[-1]) if wants else None, hex(ref)))


def part():
    """the frame being drawn: (table, slot, frame, next part) from the scratch's tag, or None (no frame half drawn)"""
    w = tag()
    return (w >> 16 & 0xFF, w >> 12 & 0xF, w >> 8 & 0xF, w & 0xFF) if w and w >> 24 == 0x57 else None


reset(free=0x100000)
for p_ in range(16):
    put(p_, {P_WT: 2} if p_ == 0 else {})                 # pad 0 Warm, the other 15 plain Sample pads
n_ = 0
while not (part() and part()[3]) and n_ < 10:             # Warm's first frame half drawn
    frame()
    n_ += 1
before = part()
put(0, {P_WT: 2}, order=LAYOUT[::-1])                     # the same values, another layout: pad 0's kept places stale
frame()
after_ = part()
check("a table half drawn (Warm, a part of its first frame done) and its pad's store rewritten in another layout behind "
      "the kept places (the same values): the frame's want is still stock's search's, and the drawing goes on from "
      "its part (not started again)", before and before[:2] == (1, 0) and not want_bad
      and (after_ is None and cache()[1][0] == before[2] + 1 or after_ and after_[:3] == before[:3]
           and after_[3] > before[3]), (before, after_, want_bad, cache()[1]))

L3 = LAYOUT[30:] + LAYOUT[:30]                            # P_MODE at 87, P_MULTISAM at 2, P_WT at 64, P_OSC at 69
put(0, {P_WT: 5}, order=L3)                               # another store copied over pad 0 (a paste: Glass, its layout)
n_ = 0
while not (cache()[0][0] == 4 and cache()[1][0] >= 2 and part() and part()[3]) and n_ < 40:
    frame()
    n_ += 1
mid = (cache(), part())
check("...Warm left half drawn when a store copied over its pad (another layout) makes the pad Glass: every frame's want "
      f"stock's search's (Glass alone), Glass drawn into Warm's block from its design ({n_} frames: 2 frames whole and "
      "a part of the third)", not want_bad and mid[0][0][0] == 4 and mid[0][2][0] == TOP0 - TABLE and mid[1]
      and mid[1][:2] == (4, 0), (want_bad, mid))

L4, L5 = LAYOUT[50:] + LAYOUT[:50], LAYOUT[::-1]          # P_WT / P_OSC at 44 / 49 and at 14 / 9 (kept: 94 / 99 or L3's)
put(0, {P_WT: 5}, order=L4, at=ST_AT + 0x20000)           # pad 0's entries moved to another array, another layout
put(1, {P_WT: 16}, order=L5)                              # pad 1 Comb, its layout another again
kept = bytes(uc.mem_read(IDX, 4))
held = heap_blocks()
ref = want_ref()
cnt_ = {"n": 0}


def _walk_stop(u, _a, _s, _d):
    cnt_["n"] += 1
    if cnt_["n"] == 60:                                   # 60 instructions into pad 0's read: past the kept places'
        u.emu_stop()                                      # test, in its walk of the store


hk = uc.hook_add(UC_HOOK_CODE, _walk_stop, begin=OSC_WT, end=OSC_WT_END - 1)
nw = len(wants)
gui = run("wt_poll", sp=GUI_SP)
uc.hook_del(hk)
at_stop = (uc.reg_read(UC_ARM_REG_PC), hs()["gui_in"], hs()["touch"], bytes(uc.mem_read(IDX, 4)) == kept)
task(AUDIO_TCB)
e.w32(PERM_LOW, held[-1][0] - 0x1000)
old = e.r32(PERM_LOW) & 0xFFFFFFFF
log.clear()
r = run(PERM, 0x2000, 1, sp=AUDIO_SP)
freed = sorted(x[1] for x in named("hfree"))
writes = []
hk = uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _t, a, _s, _v, _d: writes.append(a), begin=old, end=TOP0 - 1)
g = resume(gui)
uc.hook_del(hk)
check("...the GUI stopped in its scan's walk of pad 0's store (its kept places stale, not rewritten yet; Glass half "
      "drawn, the scratch held) and a permanent allocation crossing in a task that outranks it: every block goes back "
      "- Glass's and the scratch - and the allocation returns",
      not isinstance(gui, int) and OSC_WT <= at_stop[0] < OSC_WT_END and at_stop[1:] == (1, 0, True) and r == old
      and freed == sorted(h + 16 for h, _ in held) and heap_empty() and cache()[2] == [0] * 8 and hs()["work"] == 0,
      ([hex(at_stop[0]), at_stop[1:]], r, hex(old), freed, [(hex(h), n) for h, n in held]))
check("...the GUI's step then ends: its want stock's search's (Glass and Comb), nothing written into the freed blocks or "
      "the allocation (no room for a table: nothing taken)",
      isinstance(g, int) and len(wants) == nw + 1 and wants[-1] == ref == (1 << 4 | 1 << 15) and not writes
      and hs()["gui_in"] == 0 and heap_empty(), (g, [hex(w) for w in wants[nw:]], hex(ref), len(writes)))
e.w32(PERM_LOW, 0xC3F00000)                               # (room again)
n_ = 0
while not (get(4) and get(15)) and n_ < 120:
    frame()
    n_ += 1
check(f"...then Glass and Comb drawn again whole ({n_} GUI frames), byte for byte the tables CYBERBOX drew before its "
      "drawing was sliced, every frame's want stock's search's",
      get(4) and get(15) and not want_bad
      and hashlib.sha256(bytes(uc.mem_read(get(4), TABLE))).hexdigest()[:32] == SHA[4]
      and hashlib.sha256(bytes(uc.mem_read(get(15), TABLE))).hexdigest()[:32] == SHA[15], (n_, want_bad[:3]))

check("no GUI frame hung or failed to return", not gui_bad, gui_bad)
check("the critical section left as entered after every call (nesting 0, BASEPRI 0), never asserting", not crit_bad,
      crit_bad)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
