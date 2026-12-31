"""Where the firmware's raw store copies land: every one must fit the store it is copied into (GAP2-1, 12-21), and the
per-kind store capacity (RAM, 12-21) that rests on it.

A settings store is {vtable, entries @+4, type @+8, count @+0xA, capacity @+0xC}; its entries are 8 bytes each. Stock
copies one store into another in sixteen places with a plain memcpy of count x 8 bytes - the destination's capacity is
never looked at. CYBERBOX gives 144 entries to the 69 cell stores a pad's settings can reach (the 60 pad slots of the 3
data blocks, the pad getter's dummy app+0x8cf8, the pad clipboard app+0x8d78, the mode-change snapshot app+0x8da8, the
3 views; and the 3 song cells, FUN_08093f20's own site kept at 144 as a fail-safe) and 96, JOEBOX 2's, to the other 366
(layers, sections, FX, seqmod, the UNDO / scratch / clipboard layers and sections: patches/duck.py, FUN_080949e4's two
entries); the three global stores are 96 too (0x08094822: app + 0x8c90, the disk object's + 0x2c4 and + 0x2d8). That is
safe only while no copy goes from a 144-entry store into a smaller one: a Sample pad holds 110 entries (up to 137 with a Slicer's slice Directions, a pad's filter and delay, a Granular pad's seven and a Clip's speed and texture), a copy of one
into a 96-entry store writes past its buffer into the permanent SDRAM beside it, on every unit.

Run real, in one emulator, from the reset handler (fwrig.py: the same boot as test_bootmem.py, bank 2 live): every
store the firmware creates is recorded (the store allocator FUN_08093e6a, at its `str r0, [r4, #4]`), and every memcpy
(0x080c8d0c) is checked
  - at the sixteen store-copy sites: the destination and source stores are worked out from the caller's own registers
    (per site, from its disassembly), their entries pointers must be memcpy's r0 / r1 (so the working-out is right),
    n must be the source's count x 8, and the source's count must fit the destination's capacity
  - anywhere: a memcpy into a store's buffer must end inside that buffer
over the flows that make these copies: a project loaded by the real loader and its completion copy, the pads' COPY /
CUT / PASTE / CLEAR across Sample, ChopShop, Wavetable, Oscillator and Multisample pads (asset copies included), every
switch between two of the nine pad modes, the pad and waveform screens, the sequence messages, the remaining callers
of FUN_08094bb2 / FUN_0809a830, the Sequence Grid's CUT / COPY / PSTE (CYBERBOX: seqclip_b2.c), the settings save
and load, and the app's project save / load requests.
The flows also take invalid cells (rows 4..7, columns 5..15: the getters' dummies) through pads, sequences, mode
changes and the grid, section insert / delete / copy / paste, and a crafted project (a Sample pad's settings on a
pattern layer cell, a pad cell in another layer: those cells keep 96 of the pad's settings, as on JOEBOX 2).
Checked: the census (69 stores at 144, each one a pad slot, a pad-reachable app store, a view or a song; 366 + the 3
globals at 96; the 2,304 asset stores at 10), every site exercised and nothing past a capacity or a buffer, THE
INVARIANT (a 96-entry global store is only ever copied to or from another of the three), THE KIND INVARIANT (no raw
copy from a 144-entry store into a 96-entry one, at any of the sixteen sites), no setting dropped by a 96-entry store
(but in the crafted project's mismatched cells), and the stores first created after the boot (only the Sequence Grid
clipboard's 4, at 96). NOB2=1 runs it all with bank 2 not live (the Sequence Grid clipboard's checks are then skipped).
Without running anything: every reference to the eight functions holding the sixteen sites, in the image and in bank
2, is one of stock's own call sites with stock's argument set-up in front of it, or in code of ours a flow ran it from.
Stubbed: the GUI's touch read and semaphore wait; HAL_Delay (no audio task here: the engine's command rings it waits on
are emptied); FatFs (fwrig.Card).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import bisect
import collections
import os
import struct
import subprocess
import time

from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6,
                               UC_ARM_REG_R7, UC_ARM_REG_R8, UC_ARM_REG_R9, UC_ARM_REG_SP)
from unicorn import arm_const

import fwrig
from emu import RET

APP, DISK = fwrig.APP, fwrig.DISK_OBJ
MEMCPY, STORE_NEW = 0x080C8D0C, 0x08093E96
GLOBALS = {APP + 0x8C90: "app+0x8c90", DISK + 0x2C4: "disk+0x2c4", DISK + 0x2D8: "disk+0x2d8"}
REG = dict(r4=UC_ARM_REG_R4, r5=UC_ARM_REG_R5, r6=UC_ARM_REG_R6, r7=UC_ARM_REG_R7, r8=UC_ARM_REG_R8, sb=UC_ARM_REG_R9)
# site (the bl to memcpy): name, destination store, source store; (reg, offset) = reg + offset, ("sp", slot, offset) =
# *(sp + slot) + offset
SITES = {
    0x08090754: ("FUN_08090704 pads", ("r4", -0x18), ("r5", -0x18)),
    0x080907EE: ("FUN_08090704 layers", ("r5", -0x18), ("sb", -0x18)),
    0x080908A6: ("FUN_08090704 sections", ("r4", -0x18), ("r5", -0x18)),
    0x08090910: ("FUN_08090704 fx", ("r8", -0x18), ("r4", -0x18)),
    0x08090968: ("FUN_08090704 song", ("r4", 0x7F8), ("r5", 0x7F8)),
    0x0809098A: ("FUN_08090704 seqmod", ("r4", 0x808), ("r5", 0x808)),
    0x080909F0: ("FUN_08090704 assets", ("r5", -0x10), ("r4", -0x10)),
    0x08090CD0: ("FUN_08090cbc disk+0x2d8 <- app+0x8c90", ("r4", 0x2D8), ("r5", 0)),
    0x08090E66: ("FUN_08090e54 app+0x8c90 <- disk+0x2c4", ("r5", 0), ("r4", 0x2C4)),
    0x08094BC0: ("FUN_08094bb2", ("r5", 0), ("r4", 0)),
    0x08099AA0: ("FUN_08099a08 clipboard <- pad", ("r6", 0xD78), ("r5", 0)),
    0x08099BBE: ("FUN_08099a08 clipboard asset <- asset", ("r6", 0x8E08), ("r5", -0x10)),
    0x0809A858: ("FUN_0809a830 view <- pad", ("r4", 0), ("r5", 0)),
    0x0809D324: ("FUN_0809d308 app+0x8da8 <- pad", ("r4", 0xDA8), ("r5", 0)),
    0x080A1EB0: ("FUN_080a1e38 pad <- clipboard", ("r4", 0), ("r5", 0xD78)),
    0x080A2012: ("FUN_080a1e38 asset <- clipboard asset", ("sp", 0xC, 0x3078), ("r7", -0x10)),
}

fails = 0
kind_bad, kinds, late, bb2_sites = [], collections.Counter(), [], collections.Counter()


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"))
    fails += not cond


t0 = time.time()
NOB2 = os.environ.get("NOB2") == "1"
b = fwrig.Boot(fwrig.IMAGE, b2live=not NOB2)
e, uc = b.e, b.uc
card = fwrig.Card(e)

# ---------------------------------------------------------------- the stores, and every memcpy
stores, bufs, bad, stats, pairs = {}, [], [], collections.defaultdict(lambda: [0, 0, 1 << 30]), collections.Counter()


def store_new():
    st, buf, cap = uc.reg_read(UC_ARM_REG_R4), uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R5)
    if b.stage not in ('reset handler', 'main', 'GUI task init'):
        late.append((hex(st), cap, b.stage, hex((e.r32(uc.reg_read(UC_ARM_REG_SP) + 12) & ~1) - 4)))
    stores[st] = (buf, cap, (e.r32(uc.reg_read(UC_ARM_REG_SP) + 12) & ~1) - 4)     # push {r3, r4, r5, lr}
    bisect.insort(bufs, (buf, st))


def owner(a):
    i = bisect.bisect_right(bufs, (a, 0xFFFFFFFF)) - 1
    if i >= 0:
        buf, st = bufs[i]
        if buf <= a < buf + stores[st][1] * 8:
            return st
    return None


def name(st):
    if st in GLOBALS:
        return GLOBALS[st]
    if APP <= st < APP + 0x91000:
        return f"app+{st - APP:#x}"
    if DISK <= st < DISK + 0x400:
        return f"disk+{st - DISK:#x}"
    return f"{st:#x} (cap {stores[st][1]})" if st in stores else f"{st:#x}"


def crossings(record):
    """the copies in a {(destination, source): n} record between a global store and any other"""
    return {p: n for p, n in record.items() if (p[0] in GLOBALS.values()) != (p[1] in GLOBALS.values())}


def reg_or_slot(x):
    if x[0] == "sp":
        return (e.r32(uc.reg_read(UC_ARM_REG_SP) + x[1]) + x[2]) & 0xFFFFFFFF
    return (uc.reg_read(REG[x[0]]) + x[1]) & 0xFFFFFFFF


def memcpy():
    dst, src, n = e.arg(0), e.arg(1), e.arg(2)
    site = (uc.reg_read(UC_ARM_REG_LR) & ~1) - 4
    d = owner(dst)
    if d is not None and dst + n > stores[d][0] + stores[d][1] * 8:
        bad.append(("past the end of a store's buffer", hex(site), name(d), n, b.stage))
    if site not in SITES:
        if d is not None and (d in GLOBALS or owner(src) in GLOBALS):
            pairs[(name(d), name(owner(src)) if owner(src) else hex(src))] += 1
        return
    ds, ss = reg_or_slot(SITES[site][1]), reg_or_slot(SITES[site][2])
    d_ent, d_cap = e.r32(ds + 4) & 0xFFFFFFFF, e.r16(ds + 0xC)
    s_ent, s_cnt, s_cap = e.r32(ss + 4) & 0xFFFFFFFF, e.r16(ss + 0xA), e.r16(ss + 0xC)
    st = stats[site]
    st[0] += 1
    st[1] = max(st[1], s_cnt)
    st[2] = min(st[2], d_cap)
    pairs[(name(ds), name(ss))] += 1
    if d_ent != dst or s_ent != src or s_cnt * 8 != n:
        bad.append(("the stores worked out are not memcpy's", hex(site), name(ds), name(ss), hex(dst), hex(src), n, s_cnt))
    if n and not d_ent:
        bad.append(("into a store with no entries", hex(site), name(ds)))
    if s_cap > d_cap:
        kind_bad.append(("A 144-ENTRY STORE COPIED INTO A SMALLER ONE", hex(site), name(ds), d_cap, name(ss), s_cnt, s_cap, b.stage))
    kinds[(hex(site), s_cap, d_cap)] += 1
    if s_cnt > d_cap or s_cnt > s_cap:
        bad.append(("COUNT PAST A CAPACITY", hex(site), name(ds), d_cap, name(ss), s_cnt, s_cap, b.stage))


e.stubs[STORE_NEW] = store_new
drops = collections.Counter()


def store_add_hook():
    """store_add 0x08093EF6 drops an add at count >= capacity: count those, by (capacity, flow)"""
    st = uc.reg_read(arm_const.UC_ARM_REG_R0)
    if e.r16(st + 0xA) >= e.r16(st + 0xC) and st in stores:
        drops[(stores[st][1], b.stage.split(" cell")[0][:40])] += 1


def stores_type(st):
    return bytes(uc.mem_read(st + 8, 1))[0]


def bb2_hit():
    bb2_sites[hex((uc.reg_read(UC_ARM_REG_LR) & ~1) - 4)] += 1


e.stubs[0x08093EF6] = store_add_hook
e.stubs[MEMCPY] = memcpy
# who calls the eight functions holding the sixteen sites, as it happens (the call site: LR less a bl's 4 bytes)
e.stubs[0x08094BCE] = bb2_hit
HOLDERS = {0x08090704, 0x08090CBC, 0x08090E54, 0x08094BB2, 0x08099A08, 0x0809A830, 0x0809D308, 0x080A1E38}
callers_run = set()
for _h in HOLDERS:
    e.stubs[_h] = lambda: callers_run.add((uc.reg_read(UC_ARM_REG_LR) & ~1) - 4)
e.stubs[0x08094BB2] = lambda: (callers_run.add((uc.reg_read(UC_ARM_REG_LR) & ~1) - 4), bb2_hit())
view_stores = {}
e.stubs[0x080949E4] = lambda: view_stores.__setitem__((uc.reg_read(UC_ARM_REG_LR) & ~1) - 4, e.arg(0))   # cell store create
ok = b.boot()
print(f"     boot {ok} [{time.time() - t0:.0f} s]")
check(f"the build boots (reset, main, the GUI task's init) with bank 2 {'NOT ' if NOB2 else ''}live",
      ok and not b.crashes, b.crashes[:3])

caps = collections.Counter(c for _, c, _ in stores.values())
blocks = sorted({st - 0x17F8 for st, (_, c, _) in stores.items() if c != 10 and stores_type(st) == 0x1F})
VIEWS = {view_stores[k] for k in (0x080A6674, 0x080AE2E8, 0x080B908A) if k in view_stores}


def role(st):
    """what a store is: a pad slot of a data block (block+0..0x3c0), its song (block+0x17f8), another store of the block,
    a view's, one of the three app stores a pad's settings are copied into or out of, or anything else"""
    for bb in blocks:
        if bb <= st < bb + 0x3C0:
            return "pad"
        if st == bb + 0x17F8:
            return "song"
        if bb <= st < bb + 0x7240:
            return "blk"
    if st in VIEWS:
        return "view"
    if st in (APP + 0x8CF8, APP + 0x8D78, APP + 0x8DA8):
        return "app-pad"
    return "other"


roles144 = collections.Counter(role(st) for st, (_, c, _) in stores.items() if c == 144)
roles96 = collections.Counter(role(st) for st, (_, c, _) in stores.items() if c == 96)
print("     144:", dict(roles144), " 96:", dict(roles96), " blocks", [hex(x) for x in blocks], "views", [hex(v) for v in VIEWS])
check(f"the census: {len(stores):,} stores - {caps[144]} at 144 (every pad slot of the 3 blocks, the pad getter's dummy, "
      f"the pad clipboard, the mode snapshot, the 3 views; the 3 songs), {caps[96]} at 96 (the 366 other cell stores, "
      f"the 3 globals), {caps[10]:,} asset stores at 10",
      set(caps) == {144, 96, 10} and roles144 == {"pad": 60, "app-pad": 3, "view": 3, "song": 3} and caps[144] == 69
      and caps[96] == 366 + 3 and caps[10] == 2304 and not {"pad", "view", "app-pad", "song"} & set(roles96)
      and len(blocks) == 3 and len(VIEWS) == 3, (dict(caps), dict(roles144), dict(roles96)))
# ---------------------------------------------------------------- the GUI task, without the audio task
armed = {"on": False}


def at_loop():
    if armed["on"]:
        uc.emu_stop()
    armed["on"] = True


def hal_delay():
    caller = (uc.reg_read(UC_ARM_REG_LR) & ~1) - 4
    if caller in (0x08051774, 0x080517F6):         # an engine command ring full: what the audio task would take, gone
        r4 = uc.reg_read(UC_ARM_REG_R4)
        rd, wr = (0xDE0, 0xDE4) if caller == 0x08051774 else (0x9E8, 0x9EC)
        e.w32(r4 + rd, e.r32(r4 + wr))
    e.ret()


e.stubs[fwrig.GUI_LOOP] = at_loop
e.stubs[fwrig.HAL_DELAY] = hal_delay
e.stubs[fwrig.GUI_SEM_WAIT] = lambda: e.ret(1)
e.stubs[fwrig.TOUCH_READ] = lambda: e.ret(0)


def frames(n):
    for _ in range(n):
        armed["on"] = False
        b.stage = "GUI frame"
        try:
            uc.emu_start(fwrig.GUI_LOOP | 1, 0, count=60_000_000)
        except Exception as ex:
            b.crashes.append(("GUI frame", str(ex), hex(uc.reg_read(UC_ARM_REG_PC))))
            return False
        if uc.reg_read(UC_ARM_REG_PC) != fwrig.GUI_LOOP:
            b.crashes.append(("GUI frame", "did not get back to its loop", hex(uc.reg_read(UC_ARM_REG_PC))))
            return False
    return True


frames(2)
gui_sp = uc.reg_read(UC_ARM_REG_SP)
disk_sp = b.task_stack(fwrig.DISK_TASK)
REGS = [getattr(arm_const, f"UC_ARM_REG_R{i}") for i in range(13)] + [UC_ARM_REG_SP]


def call(fn, *args, sp, stage):
    saved = [uc.reg_read(x) for x in REGS]
    done = b.run(fn, RET, sp - 0x400, 300_000_000, stage, args)
    r = uc.reg_read(UC_ARM_REG_R0)
    for x, v in zip(REGS, saved):
        uc.reg_write(x, v)
    return done, r


def gcall(fn, *args, stage="GUI call"):
    return call(fn, *args, sp=gui_sp, stage=stage)


def dcall(fn, *args, stage="disk call"):
    return call(fn, *args, sp=disk_sp + 0x400, stage=stage)


MSG, PATH, TAG = fwrig.SCRATCH + 0xA00, fwrig.SCRATCH + 0x100, 0x080CFBA4


def msg(mid, cell, a=0, bb=0, c=0):
    """a GUI message to the app (FUN_080a1718), as a button or a list pick sends it"""
    uc.mem_write(MSG, struct.pack("<HHIHHIII", mid, 0, TAG, cell, 0, a & 0xFFFFFFFF, bb & 0xFFFFFFFF, c & 0xFFFFFFFF))
    return gcall(0x080A1718, APP, MSG, stage=f"message {mid:#x} cell {cell:#x}")


def pad(row, col):
    return row << 4 | col


def store_of(cell):
    return APP + 0x1840 + ((cell & 0xFF) >> 4) * 0xF0 + (cell & 0xF) * 0x30


def setting(st, pid, v):
    gcall(0x08093ECC, st, pid, v)


step_fn = 0x08092F5C


def disk_steps(limit=16):
    n = 0
    while e.r32(DISK + 0x124) != e.r32(DISK + 0x120) and n < limit:
        dcall(step_fn, DISK, stage="disk command")
        n += 1
    return n


sections = collections.OrderedDict()


def section(s):
    sections[s] = sum(v[0] for v in stats.values())
    print(f"     {s}  [{time.time() - t0:.0f} s]")


# ---------------------------------------------------------------- a project: every pad a Sample pad, full settings
def project_xml():
    o = ['<?xml version="1.0" encoding="UTF-8"?>', "<document>", '<session version="2">']
    for col in range(5):
        for row in range(4):
            k = col * 4 + row
            o.append(f'<cell row="{row}" column="{col}" layer="0" filename="\\\\Kit\\\\pad{k:02d}.wav" type="sample">')
            o.append(f'<params gaindb="{k * 37 - 300}" pitch="{-k}" samtrigtype="{k % 3}" outputbus="{k % 6}"/>')
            for m, dest in enumerate(("gaindb", "panpos", "pitch", "dualfilcutoff", "res", "samstart")):
                o.append(f'<modsource dest="{dest}" src="lfo{m % 3 + 1}" slot="{m % 4}" amount="{(m - 3) * 77}"/>')
            o.append("<slices>" + "".join(f'<slice pos="{i * 4567 + k}"/>' for i in range(8)) + "</slices></cell>")
    for col in range(5):
        for row in range(4):
            for sub in range(4):
                ev = "".join(f'<seqevent step="{i * 3}" type="note" strtks="{i * 2880}" pitch="{60 + i}" lencount="1" '
                             f'lentks="960"/>' for i in range(4))
                o.append(f'<cell row="{row}" column="{col}" layer="1" seqsublayer="{sub}" type="noteseq"><params/>'
                         f'<sequence>{ev}</sequence></cell>')
    for i, t in enumerate(("delay", "reverb", "eq", "null", "null")):
        o.append(f'<cell row="{i}" layer="3" type="{t}"><params/></cell>')
    for i in range(40):
        o.append(f'<cell row="{i}" filename="\\\\Multi\\\\m{i:03d}.wav" type="asset"><params/></cell>')
    o.append('<cell type="song"><params globtempo="1234"/></cell>')
    o += ["</session>", "</document>"]
    return "\n".join(o).encode()


section("project load")
a1, a2, a3 = (e.r32(DISK + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
PRESET = b"0:/Projects/Boot/preset.xml"
uc.mem_write(PATH, PRESET + b"\0")
card.files["preset.xml"] = project_xml()
loaded = dcall(fwrig.LOADER, PATH, a1, a2, a3, stage="project loader")
done = gcall(0x08090C9C, DISK, APP + 0x1840, stage="the loaded block -> the live one")[0]
frames(2)
counts = sorted({e.r16(store_of(pad(r, c)) + 0xA) for r in range(4) for c in range(5)})
check(f"a project with 20 Sample pads loads through FUN_08096ad8 and its completion copy FUN_08090c9c (pad stores hold "
      f"{counts} settings each)", loaded == (True, 1) and done and max(counts) > 96, (loaded, done, counts, b.crashes[-2:]))

# the check sees the copy it is there for: what a later change would do if it raw-copied a pad's store into one of the
# global stores (FUN_08094bb2: dst, src; run up to the end of its memcpy). That does write past the global store's
# buffer, so what it overwrote is put back after it, and what it found is taken out of the record again.
glob_st = DISK + 0x2D8
glob_buf = stores[glob_st][0]
keep = bytes(uc.mem_read(glob_st, 16)), bytes(uc.mem_read(glob_buf, 8 * 128))
record = list(bad), collections.Counter(pairs), {k: list(v) for k, v in stats.items()}
kb_keep = list(kind_bad), collections.Counter(kinds)
bad.clear()
pairs.clear()
n_pad = e.r16(store_of(pad(0, 0)) + 0xA)
regs = [uc.reg_read(x) for x in REGS]
b.run(0x08094BB2, 0x08094BC4, gui_sp - 0x400, 1_000_000, "a planted copy", (glob_st, store_of(pad(0, 0))))
for x, v in zip(REGS, regs):
    uc.reg_write(x, v)
planted = list(bad), dict(pairs)
planted_kind = list(kind_bad[len(kb_keep[0]):])
kind_bad[:] = kb_keep[0]
kinds.clear()
kinds.update(kb_keep[1])
uc.mem_write(glob_st, keep[0])
uc.mem_write(glob_buf, keep[1])
bad[:] = record[0]
pairs.clear()
pairs.update(record[1])
stats.clear()
stats.update(record[2])
check(f"(the check itself: a planted raw copy of a Sample pad's store, {n_pad} settings, into the disk object's + 0x2d8 "
      f"is caught - count past the capacity, past the buffer's end, a crossing)", n_pad > 96 and {x[0] for x in planted[0]}
      >= {"COUNT PAST A CAPACITY", "past the end of a store's buffer"} and ("disk+0x2d8", "app+0x1840") in planted[1]
      and crossings(planted[1]) == {("disk+0x2d8", "app+0x1840"): 1}, planted)
check("(... and the kind check catches it too: a 144-entry store raw-copied into a 96-entry one)",
      len(planted_kind) == 1 and planted_kind[0][2:4] == ("disk+0x2d8", 96), planted_kind)

# ---------------------------------------------------------------- pads: COPY / CUT / PASTE / CLEAR
section("pads clipboard")
gcall(0x0809EAEC, APP, 2, 0, 0, stage="the Pads screen")
frames(2)
MODES = 9                                       # Sample Clip Slicer ChopShop Granular LineIn Multi Oscillator Wavetable


def mode(cell, pos):
    return msg(0x6E, cell, 0x8B, pos, 0)


def multisample(cell):
    setting(store_of(cell), 0xEA, 1)
    setting(store_of(cell), 0x8B, 0)
    uc.mem_write(fwrig.SCRATCH + 0x600, b"\\Multi\\x.wav\0")
    for k in range(10):                         # ten of the block's asset stores pointing at it
        a = APP + 0x1840 + 0x1838 + k * 0x28
        gcall(0x0804607C, a + 0x10, fwrig.SCRATCH + 0x600)
        setting(a, 0xE8, cell >> 4)
        setting(a, 0xE9, cell & 0xF)


mode(pad(1, 1), 3)                              # ChopShop
mode(pad(2, 2), 8)                              # Wavetable
mode(pad(3, 3), 7)                              # Oscillator
multisample(pad(0, 3))
cells = [pad(0, 0), pad(1, 1), pad(2, 2), pad(3, 3), pad(0, 3), pad(0, 4), pad(3, 4), pad(1, 0)]
for src in cells:
    for dst in cells:
        if src != dst:
            if src == pad(0, 3):
                multisample(src)
            msg(0x29, src)                      # COPY
            msg(0x2A, dst)                      # PASTE
    msg(0x28, src)                              # CUT
    msg(0x2A, src)                              # PASTE back
    msg(0x25, src)                              # CLEAR
    msg(0x2A, src)                              # PASTE again
    frames(1)

# ---------------------------------------------------------------- every switch between two pad modes
section("mode switches")
msg(0x25, pad(1, 2))                            # an emptied pad too
for cell in (pad(0, 1), pad(1, 2)):
    for x in range(MODES):
        for y in range(MODES):
            if x != y:
                mode(cell, x)
                mode(cell, y)
        frames(1)

# ---------------------------------------------------------------- the pad and waveform screens
section("pad / waveform screens")
for cell in (pad(0, 0), pad(1, 1), pad(2, 2), pad(3, 3), pad(1, 2)):
    uc.mem_write(APP + 0x28, struct.pack("<H", cell))
    for scr in (0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x1D, 0x12):
        gcall(0x0809EAEC, APP, scr, 0, 0, stage=f"screen {scr:#x}")
        frames(1)

# ---------------------------------------------------------------- sequences, song sections
section("sequences")
for mid in (0xDC, 0x186, 0x26, 0x11E, 0x11F, 0x29, 0x2A, 0x28):
    msg(mid, 0x100 | pad(1, 1))
    msg(mid, 0x100 | pad(2, 3))
for mid in (0x10D, 0x10E, 0x10F, 0x110, 0x111, 0x112, 0x114):
    for a in (0, 1, 3):
        msg(mid, 0x200, a, 1)
frames(2)

# ---------------------------------------------------------------- CYBERBOX's own copier: the Sequence Grid's clipboard
# seqclip_b2.c's COPY / CUT / PSTE copy a sequence's four layer stores into the clipboard's and back with the same store
# copy (FUN_08094bb2): the button release, as the grid view's patched child notify sc_child takes it, on a view built
# by stock's constructor FUN_080b4f34 (the cell from its selection, the app on the Sequence Grid).
section("sequence clipboard")
GRID_VIEW, GRID_HOLDER, GRID_MSG = 0x72000000, 0x72010000, 0x72010400
uc.mem_map(GRID_VIEW, 0x11000)
e.w32(GRID_HOLDER, GRID_HOLDER + 0x100)
e.w32(GRID_HOLDER + 0x100 + 0x30, 0x080AB4A9)        # the GUI holder's notify FUN_080ab4a8, all the view's parent needs
gcall(0x0809EAEC, APP, 0x2C, 0, 0, stage="the Sequence Grid")
frames(1)
gcall(0x080B4F34, GRID_VIEW, stage="a Sequence Grid view")
e.w32(GRID_VIEW + 0x2C, GRID_HOLDER)
grid_ops = collections.Counter()


def grid(cell, op):
    """press and release the clipboard button op (0x1f5 CUT, 0x1f6 COPY, 0x1f7 PSTE) with sequence cell `cell` selected"""
    uc.mem_write(GRID_VIEW + 0x1A90, struct.pack("<H", 0x100 | cell))
    n = stats[0x08094BC0][0]
    for kind in (1, 2):
        uc.mem_write(GRID_MSG, struct.pack("<HHIHHIII", kind, 0, TAG, 0, 0, op, 0, 0))
        gcall(e.sym["sc_child"] & ~1, GRID_VIEW, GRID_MSG, stage=f"grid button {op:#x}, cell {cell:#x}")
    grid_ops[op] += stats[0x08094BC0][0] - n


for src, dst in ((pad(1, 1), pad(2, 3)), (pad(2, 3), pad(0, 0)), (pad(3, 4), pad(1, 1))):
    grid(src, 0x1F6)
    grid(dst, 0x1F7)
grid(pad(0, 2), 0x1F5)
grid(pad(0, 2), 0x1F7)
frames(2)
if not NOB2:                                        # seqclip_b2.c is bank 2's
    check(f"the Sequence Grid's COPY / CUT / PSTE ran: four layer stores copied by each COPY, and by each PSTE and CUT "
          f"four more for the UNDO snapshot ({ {hex(k): v for k, v in grid_ops.items()} })",
          grid_ops == {0x1F6: 3 * 4, 0x1F7: 4 * 8, 0x1F5: 8}, dict(grid_ops))

# ---------------------------------------------------------------- the remaining callers, with the booted state
section("the other callers of FUN_08094bb2 / FUN_0809a830")
REF = fwrig.SCRATCH + 0x700
for flag in (0, 1):
    gcall(0x08097948, APP, APP + 0x1840 + 0x3C0 + 0xB0 + 0x370, flag)
uc.mem_write(APP + 0xEA90, struct.pack("<IHH", 0x080EAF38, 0x111, 0))
gcall(0x08098944, APP)
uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, 0x11, 0))
for flag in (0, 1):
    gcall(0x08098728, APP, REF, flag)
v233, wf = view_stores.get(0x080AE2E8), view_stores.get(0x080A6674)
if v233:
    gcall(0x080AD978, v233 - 0x4520)
    uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, 0x00, 0))
    gcall(0x0809A830, APP, REF, v233)
if wf:
    gcall(0x0809A830, APP, REF, wf)

# ---------------------------------------------------------------- the global settings: save, load; project requests
section("settings save / load, project save / load")
uc.mem_write(PATH, b"0:/settings.tml\0")
gcall(0x08090CBC, DISK, PATH, APP + 0x8C90)     # app + 0x8c90 -> disk + 0x2d8, then the save command (5)
disk_steps()
saved = card.written.get(b"0:/settings.tml", b"")
card.files["0:/settings.tml"] = saved
settings_load = dcall(0x08091A74, DISK, PATH, stage="settings load (command 4)")
gcall(0x08090E54, DISK, APP + 0x8C90)           # disk + 0x2c4 -> app + 0x8c90
uc.mem_write(APP + 0x8CB8, b"\x01")
uc.mem_write(PATH, b"0:/Projects/H/preset.xml\0")
for fn in (0x0809E1B0, 0x0809E160):             # the app's save project / load project requests
    gcall(fn, APP, PATH)
    disk_steps()
    frames(1)
section("invalid cells and a crafted project")
for cell in (0x5F, 0x4A, 0x0F, 0x35, 0x7F):          # rows 4..7 / columns 5..15: the getters' dummies
    for mid in (0x29, 0x2A, 0x28, 0x25):
        msg(mid, cell)
    mode(cell, 0); mode(cell, 8); mode(cell, 7)
    for mid in (0xDC, 0x186, 0x26, 0x11E, 0x11F, 0x29, 0x2A, 0x28):
        msg(mid, 0x100 | cell)
setting(APP + 0x3038, 0xC1, 6)                       # six song sections: insert / delete shift them (0x0809ca40 / 0x0809c928)
for k in (1, 2, 0):
    for mid in (0x10E, 0x112, 0x10F, 0x111, 0x10D, 0x111):
        msg(mid, 0x200, k, 1)
for src_, dst in ((0x5F, pad(1, 1)), (pad(0, 0), 0x5F)):
    grid(src_, 0x1F6); grid(dst, 0x1F7)
frames(2)
def crafted():
    o = ['<?xml version="1.0" encoding="UTF-8"?>', "<document>", '<session version="2">']
    o.append('<cell row="1" column="2" layer="1" seqsublayer="0" filename="\\\\Kit\\\\x.wav" type="sample"><params gaindb="-6"/></cell>')
    o.append('<cell row="2" column="1" layer="0" filename="\\\\Kit\\\\x.wav" type="sample"><params gaindb="-6"/></cell>')
    o += ["</session>", "</document>"]
    return "\n".join(o).encode()
card.files["preset.xml"] = crafted()
uc.mem_write(PATH, PRESET + b"\0")
a1, a2, a3 = (e.r32(DISK + o) & 0xFFFFFFFF for o in (0x2B0, 0x2B4, 0x2BC))
crafted_load = dcall(fwrig.LOADER, PATH, a1, a2, a3, stage="crafted project loader")
gcall(0x08090C9C, DISK, APP + 0x1840, stage="crafted -> live")
blk_types = collections.Counter((role(st), stores_type(st), e.r16(st + 0xA)) for st, (_, c, _) in stores.items() if c == 96 and role(st) == "blk")
print("     crafted load", crafted_load, "96-entry block stores by (type, count):", sorted(((hex(t), n), k) for (_, t, n), k in blk_types.items() if t in (3, 0x4c)))
frames(2)
for src_ in (pad(0, 0), pad(1, 1)):
    for mid in (0x29, 0x2A):
        msg(mid, src_)
    for mid in (0x186, 0x11E, 0x29, 0x2A):
        msg(mid, 0x100 | src_)
grid(pad(1, 1), 0x1F6); grid(pad(2, 2), 0x1F7)
frames(2)
section("end")

# ---------------------------------------------------------------- what was seen
marks = list(sections.items())
print(f"     {sum(v[0] for v in stats.values()):,} copies at the sixteen sites, by flow: "
      + ", ".join(f"{k} {n2 - n1:,}" for (k, n1), (_, n2) in zip(marks, marks[1:])))
for site, (nm, _, _) in sorted(SITES.items()):
    n, mx, mn = stats[site]
    print(f"       {site:#010x} {nm:42s} {n:6,} copies, the largest {mx:3} settings, the smallest capacity copied into "
          f"{mn if n else '-'}")
print("     ALL STOPS:", b.crashes, b.wild)
check(f"no flow stopped: nothing faulted or ran off ({len(b.crashes)} stops)", not b.crashes and not b.wild,
      (b.crashes[:3], b.wild[:3]))
check(f"the settings file went out and came back ({len(saved):,} B)", len(saved) > 500 and settings_load[0], (len(saved), settings_load))
check("all sixteen store-copy sites were exercised", all(stats[s][0] for s in SITES),
      [hex(s) for s in SITES if not stats[s][0]])
check("EVERY raw store copy fits: the source's count is within the destination's capacity, the stores worked out from "
      "the registers are memcpy's own, and no memcpy into a store's buffer runs past its end", not bad, bad[:6])
crossing = crossings(pairs)
glob = {p: n for p, n in pairs.items() if p[0] in GLOBALS.values() or p[1] in GLOBALS.values()}
check(f"THE INVARIANT: the three 96-entry global stores are copied only among themselves ({glob}); no copy between one of "
      f"them and a cell store", glob and not crossing, crossing)

# ---------------------------------------------------------------- the callers: stock's held to stock, ours all run
# The flows reach most callers of the eight functions that hold the sixteen sites, but not all: FUN_08090cbc from
# FUN_0809e218 / FUN_0809e784 / FUN_0809fa50 and FUN_08090e54 from FUN_080a2258 run here only through direct calls with
# the arguments they pass. So, without running anything, every reference to one of the eight - a bl / b.w, or a pointer
# word (our code calls stock through one: seqclip_b2.c's fw_store_copy) - in the image (cave and DEAD1 / DEAD2
# included) and in bank 2 is either one of stock's own call sites with stock's argument set-up in front of it (16 B,
# where a hook's bl is not an argument), or in a function of ours that one of the flows above did call them from. A new
# caller, or an old one given other stores, fails here until a flow runs it.
stock_img = open(fwrig.STOCK, "rb").read()
this_img = open(fwrig.IMAGE, "rb").read()


def branch_to(blob, o, base):
    """the target of the bl / b.w (T4) at blob[o], or None"""
    h1, h2 = struct.unpack_from("<HH", blob, o)
    if h1 >> 11 != 0b11110 or h2 & 0xD000 not in (0xD000, 0x9000):
        return None
    s = (h1 >> 10) & 1
    imm = (s << 24) | ((1 - (((h2 >> 13) & 1) ^ s)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s)) << 22) \
        | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return (base + o + 4 + imm - ((1 << 25) if s else 0)) & ~1


def holder_refs(blob, base):
    return ({base + o for o in range(0, len(blob) - 3, 2) if branch_to(blob, o, base) in HOLDERS}
            | {base + o for o in range(0, len(blob) - 3, 4) if struct.unpack_from("<I", blob, o)[0] - 1 in HOLDERS})


ours = sorted((int(p[0], 16) & ~1, int(p[1], 16), p[3]) for p in (line.split() for line in subprocess.run(
    ["arm-none-eabi-nm", "-S", "-n", fwrig.ELF], capture_output=True, text=True, check=True).stdout.splitlines())
    if len(p) == 4 and p[2] in "tTwW")


def ours_at(a):
    k = bisect.bisect_right(ours, (a, 1 << 32)) - 1
    return ours[k][2] if k >= 0 and ours[k][0] <= a < ours[k][0] + ours[k][1] else None


stock_refs = holder_refs(stock_img, fwrig.BASE)
this_b2 = open("out/bank2.bin", "rb").read()
ran = {ours_at(c) for c in callers_run} - {None}


def unheld(img, b2):
    """-> (stock call sites whose argument set-up is not stock's, {reference: our function} for each new reference in a
    function of ours no flow ran)"""
    refs = holder_refs(img, fwrig.BASE) | holder_refs(b2, fwrig.B2_LO)
    changed = []
    for a in sorted(stock_refs & refs):
        o = a - fwrig.BASE
        k = o - 16
        while k < o + 4:
            if stock_img[k:k + 2] == img[k:k + 2]:
                k += 2
            elif branch_to(stock_img, k, fwrig.BASE) is not None and branch_to(img, k, fwrig.BASE) is not None and k + 4 <= o:
                k += 4                              # a hook: a stock bl sent to one of ours, not an argument
            else:
                changed.append(hex(a))
                break
    return changed, {hex(a): ours_at(a) for a in sorted(refs - stock_refs)
                     if ours_at(a) not in ran and not (NOB2 and a >= fwrig.B2_LO)}   # NOB2: bank 2 cannot run


new = sorted({ours_at(a) for a in (holder_refs(this_img, fwrig.BASE) | holder_refs(this_b2, fwrig.B2_LO)) - stock_refs})
changed, unrun = unheld(this_img, this_b2)
# (the check itself: an image with FUN_08090e54's one caller handed a pad's store as its destination - movw r1, #0x1840
# at 0x080a2b62, where stock has #0x8c90 - and a pointer to FUN_08094bb2 in the first cave function no flow ran)
bent = bytearray(this_img)
bent[0x080A2B62 - fwrig.BASE:0x080A2B66 - fwrig.BASE] = bytes.fromhex("41f64001")
victim = next(f for f in ours if 0x080F1E78 <= f[0] < fwrig.B2_LO and f[1] >= 8 and f[2] not in ran)
at = (victim[0] + 3) & ~3
bent[at - fwrig.BASE:at + 4 - fwrig.BASE] = struct.pack("<I", 0x08094BB3)
bent_changed, bent_unrun = unheld(bytes(bent), this_b2)
check(f"(the check itself: a stock caller given another store, and a reference in code no flow runs, are both caught: "
      f"{bent_changed}, {bent_unrun})", bent_changed == ["0x80a2b6a"] and bent_unrun == {hex(at): victim[2]},
      (bent_changed, bent_unrun))
check(f"every reference to the eight functions holding the sixteen sites is one of stock's {len(stock_refs)} call sites with "
      f"stock's argument set-up in front of it (a hook's bl aside), or in code of ours a flow above ran it from ({new}): "
      f"nothing copies stores that no flow here runs", len(stock_refs) > 20 and not changed and not unrun,
      (changed, unrun, sorted(ran)))
check(f"THE KIND INVARIANT: no raw copy from a 144-entry store into a 96-entry one, at any of the sixteen sites "
      f"({ {k: v for k, v in kinds.items()} })", not kind_bad, kind_bad[:6])
print("     FUN_08094bb2 / FUN_08094bce call sites run:", dict(bb2_sites))
print("     settings dropped (store_add at capacity), by (capacity, stage):", dict(drops))
check("no setting dropped by a 96-entry store outside the crafted project's mismatched cells",
      not [k for k in drops if k[0] == 96 and not k[1].startswith("crafted")], dict(drops))
print("     stores created after boot:", late[:12], len(late))
check("the only stores first created after the boot are the Sequence Grid clipboard's 4 (seqclip_b2.c), at 96",
      [c for _, c, _, _ in late] == ([] if NOB2 else [96] * 4), late)
print(f"\n{fails} failure(s)  [{time.time() - t0:.0f} s]")
sys.exit(1 if fails else 0)
