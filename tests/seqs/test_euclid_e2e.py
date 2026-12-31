"""EUCLID end to end (CYBER2.5): the core (euclid.c) and the renderer (euclid_draw.c) wired together in one
real firmware run (fwrig.Sim: a real boot, bank 2 live, the GUI task's own frames; test_euclid.py's rig).

A PADS sequence with steps is opened on the piano roll, EUCLID is picked from the header's list, then every control
is used the way the unit delivers it: the four knobs (message 0x32 through the view's vtable), a tap on a dot and a tap
on the panel's "Step N" line (the roll's touch slots, the renderer's real eu_hit), EDIT's Circle Off / On, and the
sequence playing (seqfix.c's clock slot). After each one the GUI task runs its own frames and the roll box on the
frame's surface (GUI + 0x274, rows 58..239) must equal, byte for byte, the renderer's Python model (test_euclid_draw.py)
of the scene the core handed to eu_draw; the scene itself must say what the controls did (current pad, cursor, rings
= the layer's events, option, playhead). Costs: GUI instructions of each control's message and of the frame that
redraws, and of idle frames (target: a full redraw at n = 16 <= 250,000; idle frames no roll draw).
What the screen SHOWS is held too, with the transport stopped and running: FUN_0808b2d0's full pass converts the
surface into the bottom LTDC layer and its partial pass into the top one (FUN_0808f7e8(surface, 0 / 1)); the top
layer blends by pixel alpha over the bottom one (L1BFCR / L2BFCR 0x607, both ARGB1555), and EUCLID's box is opaque on
it. The rig keeps both layers' boxes and composes them as the LTDC does: every control must show its new state on the
very next GUI frame (stopped: no partial pass of stock's own; running: stock's view tick asks for one every frame,
FUN_080ba420 -> roll + 0xa939, here set before each frame).
The list and a dot are also used by real touches (stock's touch pass from the GUI's touch read). Sound is test_euclid.py's (a sequence made with these knobs vs the same steps as PADS: audio and note-ons identical).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


have = os.path.exists("src/seqs/euclid.c") and os.path.exists("src/seqs/euclid_draw.c")
check("both parts are in this tree (src/seqs/euclid.c, src/seqs/euclid_draw.c)", have)
if not have:
    sys.exit(1)

# test_euclid.py's rig (it runs test_stepmod.py's Unit) and test_euclid_draw.py's model, as they are
src = open("tests/seqs/test_euclid.py").read()
g = {"__name__": "eu_rig", "__file__": __file__}
head = src[:src.index("# ====================================================================================== 1. the engine")]
exec(compile(head, "test_euclid_head", "exec"), g)
exec(compile(src[src.index("# ====================================================================================== the Unit rig"):
                 src.index("# ====================================================================================== 2. bank 2 live")],
             "test_euclid_rig", "exec"), g)
EU, SCRATCH, APP, W = g["EU"], g["SCRATCH"], g["APP"], g["W"]
dsrc = open("tests/seqs/test_euclid_draw.py").read()
import re  # noqa: E402
SRC = open("src/seqs/euclid_draw.c").read()
m = {"struct": struct, "math": __import__("math"), "W": 320, "H": 240, "BOX0": 58, "BOX1": 239,
     "SIN": [int(v) for v in re.search(r"eu_sin\[1025\] = \{(.*?)\};", SRC, re.S).group(1).split(",") if v.strip()]}
exec(compile(dsrc[dsrc.index("# ======================================================================================= the model"):
                  dsrc.index("# ======================================================================================= the rig")],
             "test_euclid_draw_model", "exec"), m)
model, layout, pos, step_row = m["model"], m["layout"], m["pos"], m["step_row"]

DMA2D, FG_CLUT, BG_CLUT = 0x52001000, 0x52001400, 0x52001800
GL = 0x74100000                                     # rig scratch for the glyph renders (not memory on the unit)
TEXT_CALL = 0x0808F23C
UNIT, P_MODE, P_EU = 960, 0xB7, 0x195

u = EU(True)
e, uc = u.e, u.uc
uc.mem_map(GL, 0x20000)


def r32(a):
    return struct.unpack("<I", uc.mem_read(a, 4))[0]


def clut_load(uc_, acc, addr, size, value, _):      # the DMA2D's CLUT loads (eu_palette reads them back)
    if addr in (DMA2D + 0x1C, DMA2D + 0x24) and value & 0x20:
        fg = addr == DMA2D + 0x1C
        s_, cs = r32(DMA2D + (0x2C if fg else 0x30)), (value >> 8) & 0xFF
        uc_.mem_write(FG_CLUT if fg else BG_CLUT, bytes(uc_.mem_read(s_, 4 * (cs + 1))))


def clut_done(uc_, acc, addr, size, value, _):
    if addr in (DMA2D + 0x1C, DMA2D + 0x24):
        v = r32(addr)
        if v & 0x20:
            uc_.mem_write(addr, struct.pack("<I", v & ~0x20))


uc.hook_add(UC_HOOK_MEM_WRITE, clut_load, begin=DMA2D + 0x1C, end=DMA2D + 0x27)
uc.hook_add(UC_HOOK_MEM_READ, clut_done, begin=DMA2D + 0x1C, end=DMA2D + 0x27)
gcache = {}


def glyphs(t, ytop):
    """the pixels stock's text call puts for t on the panel's rect (x 190, w 130, 8 high, top row ytop)"""
    if (t, ytop) not in gcache:
        tsurf, tbuf, text, rect = GL, GL + 0x100, GL + 0x13000, GL + 0x13100
        uc.mem_write(tsurf, struct.pack("<IHHBB", tbuf, 320, 240, 5, 1))
        uc.mem_write(tbuf, bytes(320 * 240))
        uc.mem_write(text, t + b"\0")
        uc.mem_write(rect, struct.pack("<4i", 190, 232 - ytop, 130, 8))
        ok, _ = u.s.call(TEXT_CALL, text, rect, 1, tsurf)
        assert ok
        b = bytes(uc.mem_read(tbuf, 320 * 240))
        gcache[(t, ytop)] = [i for i, v in enumerate(b) if v]
    return gcache[(t, ytop)]


def as_model(b):
    n, cursor, play, cur, circles, full, rot = struct.unpack_from("<HHhBBB3xh", b, 0)
    rings = []
    for p in range(16):
        o = 16 + 36 * p
        hits = sum(struct.unpack_from("<I", b, o + 4 * k)[0] << (32 * k) for k in range(8))
        rings.append(dict(hits=hits, colour=b[o + 32], shown=b[o + 33], pad=b[o + 34]))
    return dict(n=n, cursor=cursor, play=play, cur=cur, circles=circles, full=full, rot=rot, rings=rings,
                name=b[592:608], type=b[608:632], len=b[632:648])


surf = u.gui + 0x274
BUF = r32(surf)
cnt = [0]
PRESENT = 0x0808F7E8                                 # FUN_0808f7e8(surface, layer): the surface into that LTDC layer
layer_box = [bytes(182 * W), bytes(182 * W)]        # rows 58..239 as each layer last got them
passes = []


def present(uc_, a, sz, d):
    if uc_.reg_read(UC_ARM_REG_R0) == surf:
        k = uc_.reg_read(UC_ARM_REG_R1) & 1
        layer_box[k] = bytes(uc_.mem_read(r32(surf) + 58 * W, 182 * W))
        passes.append(k)


uc.hook_add(UC_HOOK_CODE, present, begin=PRESENT, end=PRESENT)


def screen():
    """the box as the LTDC shows it: the top layer's pixel where its CLUT entry is opaque (ARGB1555's alpha bit = the
    CLUT alpha's top bit), else the bottom layer's"""
    opaque = [r32(FG_CLUT + 4 * i) >> 31 for i in range(256)]
    top, bot = layer_box[1], layer_box[0]
    return bytes(t if opaque[t] else b for t, b in zip(top, bot))


running = [False]


def gui_frame_():
    if running[0]:
        uc.mem_write(u.roll + 0xA939, b"\1")        # stock's view tick, the playhead moved (FUN_080ba420)
    assert u.s.gui_frame(), u.s.b.crashes


def gui_frame():
    gui_frame_()


def counted(fn, *a):
    h = uc.hook_add(UC_HOOK_CODE, lambda uc_, a_, sz, d: cnt.__setitem__(0, cnt[0] + 1))
    cnt[0] = 0
    try:
        fn(*a)
    finally:
        uc.hook_del(h)
    return cnt[0]


costs = []
react = []


def act(label, fn, *a):
    """one control, then the GUI task's frames until the roll is drawn (3 at most): the box == the model"""
    n0 = len(u.scenes)
    ins = counted(fn, *a)
    frames = []
    for _ in range(3):
        frames.append(counted(gui_frame))
        if len(u.scenes) > n0:
            break
    drawn = len(u.scenes) > n0
    sc = as_model(u.scenes[-1]) if drawn else None
    box = bytes(uc.mem_read(BUF + 58 * W, 182 * W))
    ok = drawn and box == bytes(model(sc, glyphs)[58 * W:240 * W])
    detail = ""
    if drawn and not ok:
        exp = bytes(model(sc, glyphs)[58 * W:240 * W])
        bad = [(i % W, 58 + i // W, box[i], exp[i]) for i in range(len(box)) if box[i] != exp[i]]
        detail = f"{len(bad)} px differ, first {bad[:6]}"
    costs.append((label, ins, frames[-1]))
    check(f"{label}: the roll redrawn, the box (rows 58..239 on GUI + 0x274) == the renderer's model of the core's "
          f"scene [control {ins:,} + frame {frames[-1]:,} GUI instructions]", ok, detail or (drawn, len(frames)))
    # what the screen shows: the next GUI frame after the control (a tap's own step included) already shows it
    want = bytes(model(sc, glyphs)[58 * W:240 * W]) if drawn else None
    seen = drawn and len(frames) == 1 and screen() == want
    late = 1
    while drawn and not seen and late < 30 and screen() != want:
        gui_frame()
        late += 1
    react.append((label, 1 if seen else (late if drawn and screen() == want else None), frames[-1]))
    check(f"{label} ({'running' if running[0] else 'stopped'}): the SCREEN (top LTDC layer over the bottom one) shows "
          f"the new state on the next GUI frame", seen,
          f"shown after {late} frames" if drawn and screen() == want else "not shown within 30 frames")
    return sc


def rows(n):
    return u.rows(0, 0, n, UNIT)


# a PADS sequence with steps on pads 1 and 4
u.add(0, 0, [])
for p, steps in ((0, (0, 4, 8, 12)), (3, (2, 6))):
    for s_ in steps:
        uc.mem_write(SCRATCH + 0x640, g["tap"](p, s_, UNIT, 0))
        u.tcall(0x08063B38, u.store(0, 0) + 0x18, SCRATCH + 0x640)
        u.tcall(0x08063C58, u.store(0, 0) + 0x18, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.steps(2)
u.open_roll(0, 0)
before = u.raw(0, 0)
n = u.get(0, 0, 0x86)
u.scenes.clear()
sc = act("EUCLID picked from the list", u.pick, 2)
check("...mode PADS + flag 1, the events as they were; the scene: rings 1 and 4 = the steps, pad 1 current, cursor 1, "
      "option on", u.get(0, 0, P_MODE) == 0 and u.flag(0, 0) == 1 and u.raw(0, 0) == before and sc["n"] == n
      and sc["rings"][0]["hits"] == rows(n).get(0) and sc["rings"][3]["hits"] == rows(n).get(3)
      and sc["cur"] == 0 and sc["cursor"] == 0 and sc["circles"] == 1, (u.flag(0, 0), sc and sc["cur"]))
sc = act("TL +1 (pad 2)", u.knob, 0, 400)
check("...pad 2 current, shown though empty", sc["cur"] == 1 and sc["rings"][1]["shown"] == 1)
sc = act("TR +5 (pad 2's rhythm)", u.knob, 2, 400 * 5)
check("...pad 2's ring = its new events, 5 entries along the list (OFF, E(1,16), E(2,16), E(3,16), CUMBIA, TRESILLO: "
      "test_euclid.py checks the list against the model)", sc["rings"][1]["hits"] == rows(n).get(1)
      and bin(sc["rings"][1]["hits"]).count("1") == 3 and sc["type"].startswith(b"TRESILLO"),
      (hex(sc["rings"][1]["hits"]), sc["type"]))
was = sc["rings"][1]["hits"]
sc = act("BL +1 (rotate pad 2)", u.knob, 1, 400)
check("...pad 2's ring rotated one step later", sc["rings"][1]["hits"] == ((was << 1) | (was >> (n - 1))) & ((1 << n) - 1)
      and sc["rings"][1]["hits"] == rows(n).get(1), hex(sc["rings"][1]["hits"]))
sc = act("BR +3 (the cursor)", u.knob, 3, 400 * 3)
check("...the cursor on step 4", sc["cursor"] == 3)
# a tap on pad 4's dot at step 5 (empty there): the renderer's own geometry gives the point
_, shown, _, _, rad = layout(sc)
x, y = pos(rad[3], 4, n)
sc = act(f"tap on pad 4's step 5 dot ({x}, {y})", lambda: (u.touch(4, x, 239 - y), u.touch(6, x, 239 - y), u.steps(1)))
check("...step 5 of pad 4 on, pad 4 current, the cursor there", rows(n).get(3, 0) >> 4 & 1 and sc["cur"] == 3
      and sc["cursor"] == 4 and sc["rings"][3]["hits"] == rows(n).get(3), (sc["cur"], sc["cursor"]))
yy = step_row(n) + 4
sc = act(f"tap on the panel's \"Step 5\" line (250, {yy})", lambda: (u.touch(4, 250, 239 - yy), u.touch(6, 250, 239 - yy),
                                                                   u.steps(1)))
check("...step 5 of pad 4 off again", not rows(n).get(3, 0) >> 4 & 1 and sc["rings"][3]["hits"] == rows(n).get(3, 0))
sc = act("EDIT: Circle Off", u.notify, 2, 0x7E1)
check("...value 2 saved in the store, the scene without guide circles", u.flag(0, 0) == 2 and sc["circles"] == 0)
sc = act("EDIT: Circle On", u.notify, 2, 0x7E1)
check("...value 1, guide circles back", u.flag(0, 0) == 1 and sc["circles"] == 1)
# playing: seqfix.c's clock slot of the cell, the engine's flags as the player tests them (test_euclid.py's way)
sq = u.seqs[(0, 0)]
pat = sq + 0x320
uc.mem_write(sq + 0x58, b"\1")
uc.mem_write(sq + 0x30, b"\1")
uc.mem_write(sq + 0x60, b"\0")
uc.mem_write(sq + 0xC20, struct.pack("<I", pat))
uc.mem_write(SCRATCH + 0x740, bytes(8))
u.s.call(0x0805CAC0, SCRATCH + 0x740, sq, on="audio")
real = struct.unpack("<q", uc.mem_read(SCRATCH + 0x740, 8))[0]
base = struct.unpack("<q", uc.mem_read(pat + 0x38, 8))[0]


def at(k):
    uc.mem_write(0x38800700, struct.pack("<I", 0x53514332))
    uc.mem_write(0x38800708, struct.pack("<Iiq", sq, 0, base + k * real + real // 2))


for k in (0, 4, 9):
    sc = act(f"playing, the playhead on step {k + 1}", at, k)
    check(f"...the scene's playhead = {k}", sc["play"] == k, sc["play"])
uc.mem_write(sq + 0x58, b"\0")
sc = act("stopped", lambda: None)
check("...no playhead", sc["play"] == -1)
idle = []
n0 = len(u.scenes)
for _ in range(5):
    idle.append(counted(gui_frame))
check(f"5 idle frames: no roll draw, {max(idle):,} GUI instructions a frame at most", len(u.scenes) == n0, idle)
check(f"5 idle stopped frames: no pass drawn, each <= 15,000 GUI instructions (2.5: 14,774)",
      max(idle) <= 15_000, idle)

# --- the transport running: stock's view tick asks for the partial pass every frame (the moving playhead)
running[0] = True
gui_frame()
passes.clear()
rp = []
for _ in range(3):
    rp.append(counted(gui_frame))
check(f"running, nothing changed: the partial pass only, every frame (as before): {rp}", passes == [1, 1, 1], passes)
sc = act("running: TL +1", u.knob, 0, 400)
sc = act("running: TR +1", u.knob, 2, 400)
sc = act("running: BR +1", u.knob, 3, 400)
running[0] = False
gui_frame()

# --- real touches: fingers through the GUI's own touch read (FUN_08042548 answered with the points, as
# test_touchload.py), so stock's touch pass finds the widget by its rect; y counts up from the screen's bottom
fingers = []


def touch_read():
    buf = e.arg(1)
    b_ = struct.pack("<H2x", len(fingers))
    for fid, x_, y_ in fingers:
        b_ += struct.pack("<hhB7x", x_, y_, fid)
    uc.mem_write(buf, b_)
    e.ret(1)


e.stubs[0x08042548] = touch_read


def finger(x_, top):
    fingers[:] = [(0, x_, 239 - top)]
    u.steps(1)
    fingers.clear()
    u.steps(8)


finger(109, 38)                                     # the header's mode button (x 78..150 on EUCLID, rows 20..57)
items = u.popup()
finger(280, 81)                                     # MIDI: column 2, x 242..318, rows 62..101
check("touch: the mode button opens the list, MIDI's button (x 242..318, rows 62..101) by touch: mode MIDI, flag 0",
      [t for t, _ in items] == ["PADS", "KEYS", "EUCLID", "MOD", "MIDI"] and u.get(0, 0, P_MODE) == 2
      and u.flag(0, 0) == 0, (items, u.get(0, 0, P_MODE), u.flag(0, 0)))
finger(109, 38)
finger(158, 169)                                    # EUCLID: column 1, third row (rows 150..189)
check("touch: EUCLID's button (third row) by touch: mode PADS, flag 1", u.get(0, 0, P_MODE) == 0 and u.flag(0, 0) == 1,
      (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.steps(4)
sc = as_model(u.scenes[-1])
_, shown, _, _, rad = layout(sc)
was = rows(n).get(sc["cur"], 0)
x, y = pos(rad[sc["cur"]], 2, n)
u.scenes.clear()
finger(x, y)
sc = as_model(u.scenes[-1]) if u.scenes else None
box = bytes(uc.mem_read(BUF + 58 * W, 182 * W))
check(f"touch: a finger on the current ring's step 3 dot ({x}, {y}): that step toggled, cursor there, the box == the model",
      sc is not None and rows(n).get(sc["cur"], 0) == was ^ 4 and sc["cursor"] == 2
      and box == bytes(model(sc, glyphs)[58 * W:240 * W]), (sc and sc["cursor"], hex(was)))
print("   frames to show (label, frames, that frame's GUI instructions):", react)
worst = max(c[2] for c in costs)
check(f"every redraw frame above within the 250,000 target for a full redraw at n = 16 (worst {worst:,})",
      worst <= 250_000, costs)
print("   costs (control, redraw frame):", "; ".join(f"{a}: {b:,} + {c:,}" for a, b, c in costs))
print("   idle frames:", ", ".join(f"{v:,}" for v in idle))
print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
