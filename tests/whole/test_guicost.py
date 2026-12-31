"""The GUI's instructions per frame, whole firmware, against the proven 2.6 before the slices' Directions (2.6).

Real firmware runs for: boot (bank 2 live), a project load (a Wavetable pad, two Slicer pads with 16 slices, a Clip pad,
a KEYS sequence of 48 notes), the audio, disk and screen tasks. The screen task's tick (HAL_GetTick) counts one a call,
DMA2D fills are done at once, and the DMA2D poll's own loop is not counted (the prover's frames3 rig, trimmed).
Screens: 2 (the pads), 0x12 on pad 0x10 (a pad's view), TOOLS tabs 0 and 2. On each: the switch's first full frame,
two steady frames, a note on, the frame after, a note off.
Both loads must really load: stock's loader (FUN_08096ad8, its return read at 0x080918FA) returns 1 for each, and the
project saved at the end holds the samples, ChopShop 7, the 48 notes and the mod slots. Before 2.6's harness fix, pad
(1,1) got chopshop="7" through `extra` while its defaults already held chopshop="0": the attribute twice, the loader
returned 0, stock made 'New Preset' and loaded it again from the same failing preset.xml, an endless loop. Every 3rd
frame of that loop (FinalizeBankLoading FUN_0809cb4c and FUN_0809e160, 0.7 to 2.0 M instructions) was what this test
called "the periodic heavy frame"; a loaded project has none, and the old BASE / BASE2 measured an empty project.
Then the project again with used mod slots on pad (1,0) (Res: LFO2 and a MIDI CC; Cutoff: SEQ): the MOD page and screen
0x14 on that pad, its knob page and the Mixer's two pages, where LIVE REC's code runs with no LREC in use (BASE2: the
proven 2.6 before LIVE REC, f26/tree3).
Checked: every frame costs at most what it cost on the proven 2.6 tree without the slices' Directions (BASE below,
taken with this same script, harness fixed, from that tree's dev build, then lowered to the final 2.6 tree's own
cost: a ratchet). A later change that makes any of these frames
dearer fails here: if the owner accepts the cost, add it below with its reason (as test_seqcost.py does), never raise
BASE.
And: both loads returned 1 and the saved project holds what was loaded; no crash.
Run it on the dev build (what check.sh and pcheck build): a RELEASE build's TOOLS text costs about 2,300 more on the
screen's first frame.
NOT run: cycles, caches, DMA2D timing (the emulator counts instructions); pixels (test_padcolour.py, test_pixels.py and
the provers' rigs compare them)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct
import time

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


SCR = ["2", "0x12@0x10", "0x25#0", "0x25#2"]
TAGS = ["full", "steady", "steady", "note on", "after", "note off"]
# GUI instructions per frame, dev build, this script with the project really loaded (2.6's harness fix; the values
# before it measured the failing-load loop on an empty project). First taken on f26/tree (2.6 without the slices'
# Directions); lowered (ratchet, never raised) to the final 2.6 tree's own measurement (MEASURE=1), after the screen
# trims that left about 2,143 instructions of slack on every frame (3,640 to 3,690 on a switch's first frame)
BASE = {
    "2": [122353, 12105, 12105, 26226, 12105, 22441],
    "0x12@0x10": [271883, 161130, 161130, 162903, 161130, 161405],
    "0x25#0": [211136, 13854, 13854, 14457, 15453, 14052],
    "0x25#2": [189605, 13891, 13891, 14494, 13891, 14052],
}
ACCEPTED = {}          # (screen, frame index) -> (instructions, reason): costs the owner accepted, none so far
# LIVE REC (2.6): the screens its code runs on with no LREC in use, the project reloaded with used mod slots on pad (1,0)
# (Res: LFO2, a MIDI CC; Cutoff: SEQ 3), measured with this script on f26/tree3 (the proven 2.6 before LIVE REC), dev
# build: the MOD page and screen 0x14 on pad (1,0), the pad's knob page (0x18), the Mixer's two pages. The same rule:
# no frame dearer than this, never raise it. Taken again with the harness fix (f26/tree gives the same, 0x18's full and
# note-on frames 1 more), then lowered (ratchet) to the final 2.6 tree's own measurement, as BASE above
SCR2 = ["0x13@0x10", "0x14@0x10", "0x18@0x10", "0x2e", "0x2f"]
BASE2 = {
    "0x13@0x10": [124128, 14667, 14667, 90148, 14667, 14886],
    "0x14@0x10": [127574, 13753, 13753, 89234, 13753, 13972],
    "0x18@0x10": [379431, 19138, 19180, 355067, 19180, 19339],
    "0x2e": [203867, 17665, 14043, 126880, 14043, 17827],
    "0x2f": [199963, 17665, 14043, 124244, 14001, 17785],
}

t0 = time.time()
files = {f"s{k}.wav": fwrig.wav16(48000 * 4, seed=k + 1) for k in range(3)}
s = fwrig.Sim(fwrig.IMAGE, True, files)
assert s.ok
e, uc = s.e, s.uc
APP = fwrig.APP
DMA2D = 0x52001000
try:
    uc.mem_map(DMA2D & ~0xFFF, 0x1000)
except Exception:
    pass


def d_cr(uc, acc, a, sz, v, _):
    cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
    if cr & 1:
        uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))


def d_w(uc, acc, a, sz, v, _):
    if a != DMA2D or not v & 1:
        return
    r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]
    if (v >> 16) & 7 == 3:
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
    uc.mem_write(DMA2D + 4, struct.pack("<I", 2))


uc.hook_add(UC_HOOK_MEM_WRITE, d_w, begin=DMA2D, end=DMA2D + 0xFFF)
uc.hook_add(UC_HOOK_MEM_READ, d_cr, begin=DMA2D, end=DMA2D + 3)
CLK = {"t": 0, "spin": 0}


def tick():
    lr = uc.reg_read(UC_ARM_REG_LR) & ~1
    if 0x0807ABC2 <= lr < 0x0807AC38:
        CLK["spin"] += 1
        e.ret(CLK["t"] + CLK["spin"])
        return
    CLK["t"] += 1
    CLK["spin"] = 0
    e.ret(CLK["t"])


e.stubs[fwrig.HAL_GETTICK] = tick
uc.ctl_flush_tb()
x = s.save_project()[2].decode()


def pad(r, c, fname=None, kind="samtempl", extra="", sets=()):
    global x
    m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
    prm = m.group(2)
    for k, v in sets:
        prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
    fn = f"\\\\Kit\\\\{fname}" if fname else ""
    x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="{fn}" type="{kind}">\n'
                              f'{m.group(1)}<params {extra}{prm}/>\n')


pad(0, 0, extra='wtwave="2" ', sets=(("polymode", 2),))
pad(1, 0, "s0.wav", "sample", sets=(("cellmode", 2), ("deftemplate", 0)))
pad(1, 1, "s1.wav", "sample", sets=(("cellmode", 2), ("deftemplate", 0), ("chopshop", 7)))
pad(1, 2, "s2.wav", "sample", sets=(("cellmode", 1), ("deftemplate", 0)))
SL = "".join(f'<slice pos="{i * 12000}"/>' for i in range(16))
for c in (0, 1):
    m = re.search(rf'(<cell row="1" column="{c}" layer="0" filename="[^"]*" type="sample">\n( *)<params [^\n]*/>\n)', x)
    x = x.replace(m.group(1), m.group(1) + f"{m.group(2)}<slices>{SL}</slices>\n")


def rep(m):
    ind = m[2]
    ev = "".join(f'{ind}    <seqevent step="{i % 64}" type="note" strtks="0" pitch="{48 + i % 24}" lencount="1" '
                 f'lentks="960"/>\n' for i in range(48))
    return f"{m[1]}{ind}<sequence>\n{ev}{ind}</sequence>"


x, nseq = re.subn(r'(type="noteseq">\n[^\n]*\n)( *)<sequence/>', rep, x, count=1)
LOADS = []                              # stock's loader FUN_08096ad8 returns here (1 = loaded, 0 = failed)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: LOADS.append(u.reg_read(UC_ARM_REG_R0)), begin=0x080918FA, end=0x080918FA)
uc.ctl_flush_tb()
s.settle(5)
assert s.request_load(x.encode())[0]
for _ in range(80):
    assert s.step(gui=True), s.b.crashes
GUI = e.r32(0x24002E6C) & 0xFFFFFFFF
for _ in range(10):
    assert s.step(gui=True), s.b.crashes
load1 = list(LOADS)
print(f"     booted, loaded and warmed in {time.time() - t0:.0f} s (loader returned {load1})", flush=True)

POLL = {"ret": 0}
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
nc = {}
CNT = {"n": 0, "on": False}


def blk(u, a, sz, _):
    if not CNT["on"] or s.b.stage != "gui":
        return
    if a == 0x0807ABC2 and not POLL["ret"]:
        POLL["ret"] = u.reg_read(UC_ARM_REG_LR) & ~1
    if POLL["ret"]:
        if a != POLL["ret"]:
            return
        POLL["ret"] = 0
    n = nc.get((a, sz))
    if n is None:
        n = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    CNT["n"] += n


hblk = uc.hook_add(UC_HOOK_BLOCK, blk)
uc.ctl_flush_tb()


def frame():
    CNT["n"] = 0
    CNT["on"] = True
    assert s.audio_block(), s.b.crashes
    assert s.disk_step() and s.gui_frame(count=60_000_000), s.b.crashes
    CNT["on"] = False
    s.steps += 1
    return CNT["n"]


got = {}
for it in SCR:
    sid, _, tab = it.partition("#")
    sid, _, sel = sid.partition("@")
    if sel:
        uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, int(sel, 0)))
        uc.mem_write(APP + 0x28, struct.pack("<H", int(sel, 0)))
    if tab:
        uc.mem_write(GUI + 0x1FA58 + 0xA5E0, bytes([int(tab)]))
    s.call(0x0809EAEC, APP, int(sid, 0), 0, 0, on="gui")
    fr = [frame() for _ in range(3)]
    s.pad_msg(0x42, 1, 0, 60, 100)
    fr += [frame(), frame()]
    s.pad_msg(0x43, 1, 0, 60, 0)
    fr += [frame()]
    got[it] = fr
    print(f"     {it:>10}: {fr}  (base {BASE[it]})", flush=True)

# the project again, with used mod slots on pad (1,0)
m = re.search(r'(<cell row="1" column="0" layer="0" filename="[^"]*" type="sample">\n( *)<params [^\n]*/>\n)', x)
x2 = x.replace(m.group(1), m.group(1) + f'{m.group(2)}<modsource dest="res" src="lfo2" slot="0" amount="600"/>\n'
               f'{m.group(2)}<modsource dest="res" src="midicc" mchan="0" ccnum="74" slot="1" amount="-400"/>\n'
               f'{m.group(2)}<modsource dest="dualfilcutoff" src="seq3g2" slot="0" amount="500"/>\n')
uc.hook_del(hblk)                       # the load and its warm-up uncounted (and fast): the counter back after it
uc.ctl_flush_tb()
LOADS.clear()
assert s.request_load(x2.encode())[0]
for _ in range(90):
    assert s.step(gui=True), s.b.crashes
load2 = list(LOADS)
hblk = uc.hook_add(UC_HOOK_BLOCK, blk)
uc.ctl_flush_tb()
got2 = {}
for it in SCR2:
    sid, _, sel = it.partition("@")
    if sel:
        uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, int(sel, 0)))
        uc.mem_write(APP + 0x28, struct.pack("<H", int(sel, 0)))
    s.call(0x0809EAEC, APP, int(sid, 0), 0, 0, on="gui")
    fr = [frame() for _ in range(3)]
    s.pad_msg(0x42, 1, 0, 60, 100)
    fr += [frame(), frame()]
    s.pad_msg(0x43, 1, 0, 60, 0)
    fr += [frame()]
    got2[it] = fr
    print(f"     {it:>10}: {fr}  (base {BASE2.get(it)})", flush=True)
if os.environ.get("MEASURE"):
    print("BASE = {\n" + "".join(f'    "{k}": {v},\n' for k, v in got.items()) + "}")
    print("BASE2 = {\n" + "".join(f'    "{k}": {v},\n' for k, v in got2.items()) + "}")

check("no crash in boot, the two loads and the 54 frames", not s.b.crashes, s.b.crashes[:2])
check("both projects really loaded: stock's loader returned 1, once each (no 'New Preset' loop)",
      load1 == [1] and load2 == [1], (load1, load2))
over = []
for it in SCR:
    for k, (n, b) in enumerate(zip(got[it], BASE[it])):
        lim = b + ACCEPTED.get((it, k), (0, ""))[0]
        if n > lim:
            over.append((it, TAGS[k], n, lim, n - b))
check("every frame of the 4 screens at most the proven 2.6 tree's instructions (BASE; + ACCEPTED: none)", not over,
      over[:6])
over2 = [(it, TAGS[k], n, b, n - b) for it in SCR2 for k, (n, b) in enumerate(zip(got2[it], BASE2.get(it, [0] * 6)))
         if n > b]
check("LIVE REC's screens with used mod slots and no LREC (MOD page, screen 0x14, knob page, Mixer 1 / 2): every frame "
      "at most the proven 2.6 tree's before LIVE REC (BASE2)", len(BASE2) == len(SCR2) and not over2, over2[:6])
uc.hook_del(hblk)
x3 = s.save_project()[2].decode()
m3 = re.search(r'<cell row="1" column="1" layer="0" filename="[^"]*s1\.wav" type="sample">\n *<params [^\n]*/>', x3)
check("the saved project holds what was loaded: s0 / s1 / s2.wav, pad (1,1) ChopShop 7, 48 notes, the 3 mod slots",
      all(f"s{k}.wav" in x3 for k in range(3)) and m3 is not None and 'chopshop="7"' in m3.group(0)
      and x3.count("<seqevent") >= 48 and x3.count("<modsource") >= 3, (len(x3), x3.count("<seqevent"),
                                                                         x3.count("<modsource"), bool(m3)))
for it in SCR:
    print(f"     {it:>10}: {[n - b for n, b in zip(got[it], BASE[it])]} against base")
for it in SCR2:
    print(f"     {it:>10}: {[n - b for n, b in zip(got2[it], BASE2.get(it, [0] * 6))]} against base2")
print(f"     {time.time() - t0:.0f} s")
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
