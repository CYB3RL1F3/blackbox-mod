"""Ratchets, the editor (2.6): the top-right knob below one step and the split block on the PADS / KEYS / MIDI rolls
(src/stepmod/stepmod.c, src/seqs/ratchet.h), and the EUCLID marks (src/seqs/euclid.c, src/seqs/euclid_draw.c).

Real firmware runs (fwrig.Sim: a real boot, bank 2 live, the GUI task's own frames; test_euclid.py's EU rig, whose
DMA2D runs its fills at register level, so the frames are true pictures). Held:
- the knob: Step Mode, Event page off, the selected note one step long: TR down gives x2, x4, x8 (clamped; x2, x4 at
  Step Len 1/64, a stored 8 turned up from its x4), TR up x8 -> x4 -> x2 -> x1, then stock's length (2 steps), and down
  again stock's 1 step; partial counts add up to stock's counts per detent (its stepper's, 400); a new selection drops
  leftover counts; the engine's copy and the project's changed flag follow each change; no UNDO snapshot.
  PADS, KEYS and MIDI alike. Step Mode off, the Event page (rotate), MOD: the same events as a unit with stock's knob
  (bank 2 not live) after the same turns.
- the field (+0x14) kept by stock's edits: length, move, pitch, velocity, PLAY, rotate, EDIT Double, UNDO.
- pixels: with no ratchet, the roll drawn through the mod's slot == stock's own draw, byte for byte, PADS / KEYS /
  MIDI (selected and not); with ratchets the only pixels that differ are r - 1 columns of the roll's background (1)
  inside each ratcheted box, at x + k w / r (r halved until each hit keeps 1 px; x8 drawn as x4 at Step Len 1/64).
- EUCLID: the current ring's ratcheted dots get a hole (the box's colour) at their centre, nothing else changes (the
  renderer's model plus the marks, byte for byte); the hit word is in the redraw signature; ratchets survive the type
  change, the rotation and a toggle-on.
- without bank 2: stock's vtables, stock's knob (nothing at the minimum), a ratchet word draws nothing.
- costs: a knob message in the zone, a frame with no ratchet (the mod's slot against stock's draw) and with 8 x8 notes.
Pictures: RT_SHOTS=<dir> writes PNGs of the rolls and EUCLID screens there.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct

from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


# test_euclid.py's rig (it runs test_stepmod.py's Unit) and test_euclid_draw.py's model, as test_euclid_e2e.py takes them
src = open("tests/seqs/test_euclid.py").read()
g = {"__name__": "rt_rig", "__file__": __file__}
exec(compile(src[:src.index("# ====================================================================================== 1. the engine")],
             "test_euclid_head", "exec"), g)
exec(compile(src[src.index("# ====================================================================================== the Unit rig"):
                 src.index("# ====================================================================================== 2. bank 2 live")],
             "test_euclid_rig", "exec"), g)
EU, SCRATCH, APP, W, tap = g["EU"], g["SCRATCH"], g["APP"], g["W"], g["tap"]
g["unwords"] = lambda b: sum(x << (32 * i) for i, x in enumerate(struct.unpack("<8I", b)))   # (test_euclid.py's)
import re  # noqa: E402
dsrc = open("tests/seqs/test_euclid_draw.py").read()
DSRC = open("src/seqs/euclid_draw.c").read()
mdl = {"struct": struct, "math": __import__("math"), "W": 320, "H": 240, "BOX0": 58, "BOX1": 239,
       "SIN": [int(v) for v in re.search(r"eu_sin\[1025\] = \{(.*?)\};", DSRC, re.S).group(1).split(",") if v.strip()]}
exec(compile(dsrc[dsrc.index("# ======================================================================================= the model"):
                  dsrc.index("# ======================================================================================= the rig")],
             "test_euclid_draw_model", "exec"), mdl)

H = 240
ROLL_VT, VIEW_VT = 0x080F13DC, 0x080F1658
R_LIST, R_COUNT, R_SELI, R_LEN, R_GRID = 0xA094, 0xA894, 0xA088, 0xA898, 0xAE80
P_LEN, P_COUNT, P_BEAT, P_MODE, P_LAYER = 0x85, 0x86, 0x88, 0xB7, 0xC0
PADS, KEYS, MIDI, MOD = 0, 1, 2, 3
POLL = 0x0807ABC2
BASE_BODY = 22          # roll_draw's own instructions a frame on a PADS / KEYS / MIDI roll, 2.5 (base), 12-23
SHOTS = os.environ.get("RT_SHOTS")
J3H = open("src/core/j3.h").read()
STEPMOD_SRC = open("src/stepmod/stepmod.c").read()
have = "rt_knob" in STEPMOD_SRC and "RTUI" in J3H
check("the ratchet editor is in this tree (stepmod.c rt_knob / rt_draw, j3.h J3_RTUI)", have)


def ev_list(u, row, col, layer=0):
    """(start, length, pitch, word, id, velocity, cond) of each event, list order"""
    out = []
    for b in u.raw(row, col, layer):
        t, c, sub, start, ln, i, pitch, vel, x = struct.unpack("<BBHIIIHHI", b)
        out.append((start, ln, pitch, x, i, vel, c))
    return out


def handles(u, row, col, layer=0):
    lst = u.store(row, col, layer) + 0x18
    pool = u.e.r32(u.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    return [pool + 0x18 * (u.e.r16((u.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF) for k in range(u.e.r32(lst + 4))]


def engine_list(u, row, col, layer=0):
    """the engine's copy of the layer: (start, length, word, id)"""
    lst = u.seqs[(row, col)] + 0x320 + layer * 0x48 + 0xC
    pool = u.e.r32(u.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
    out = []
    for k in range(u.e.r32(lst + 4)):
        h = u.e.r16((u.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF
        b = bytes(u.uc.mem_read(pool + 0x18 * h, 0x18))
        out.append((struct.unpack_from("<I", b, 4)[0], struct.unpack_from("<I", b, 8)[0],
                    struct.unpack_from("<I", b, 0x14)[0], struct.unpack_from("<I", b, 0xC)[0]))
    return out


def setword(u, row, col, k, w, layer=0):
    """event k's word written as a load / paste would leave it, the engine sent the layer, the views refreshed"""
    u.uc.mem_write(handles(u, row, col, layer)[k] + 0x14, struct.pack("<I", w))
    u.tcall(0x080985A0, APP, u.ref(row, col), layer)
    refresh(u)


def refresh(u):
    u.uc.mem_write(SCRATCH + 0x700, struct.pack("<HHIHHiii", 0x66, 0, 0x080CFBA4, 0x100, 0, 0, 0, 0))
    u.tcall(0x080B5758, APP + 0x30, SCRATCH + 0x700)
    u.steps(3)


def setp(u, row, col, pid, v):
    u.tcall(0x0809FA50, APP, u.ref(row, col), pid, v, 0)
    u.steps(3)


def roll_tap(u, x, y):
    """a tap on an empty place: a note there, selected"""
    u.touch(4, x, y)
    u.touch(6, x, y)
    u.steps(6)


def selected(u):
    """the selected note widget: (widget address, its event id, box, length in steps)"""
    r = u.roll
    i = u.e.r32(r + R_SELI)
    if not 0 <= i < u.e.r32(r + R_COUNT):
        return None
    o = r + (u.e.r32(r + R_LIST + 4 * i) & 0xFFFFFFFF) * 0x50 + 0x34
    return o, u.e.r32(o + 0x48) & 0xFFFFFFFF, struct.unpack("<iiii", u.uc.mem_read(o + 4, 16)), u.e.r32(o + 0x38)


def notes(u):
    """the shown note widgets: (index, id, box, hidden, selected)"""
    r = u.roll
    out = []
    for i in range(u.e.r32(r + R_COUNT)):
        w = u.e.r32(r + R_LIST + 4 * i) & 0xFFFFFFFF
        o = r + w * 0x50 + 0x34
        out.append((w, u.e.r32(o + 0x48) & 0xFFFFFFFF, struct.unpack("<iiii", u.uc.mem_read(o + 4, 16)),
                    u.e.r8(o + 0x30), u.e.r8(o + 0x32)))
    return out


def by_id(u, row, col, i, layer=0):
    return [x for x in ev_list(u, row, col, layer) if x[4] == i][0]


def stock_draw(u, on):
    """the roll's draw slot: stock's FUN_080bc974 (on) or the mod's (off), in the J3 copy of its vtable"""
    vt = u.e.r32(u.roll) & 0xFFFFFFFF
    if vt == ROLL_VT:
        return
    if on:
        stock_draw.saved = u.e.r32(vt + 4) & 0xFFFFFFFF
        u.uc.mem_write(vt + 4, struct.pack("<I", u.e.r32(ROLL_VT + 4) & 0xFFFFFFFF))
    else:
        u.uc.mem_write(vt + 4, struct.pack("<I", stock_draw.saved))


count = {"on": False, "n": 0, "poll": None}


def _blk(uc, a, sz, _):
    C = count
    if not C["on"]:
        return
    if C["poll"] is not None:
        if a != C["poll"]:
            return
        C["poll"] = None
    if a == POLL:
        C["poll"] = uc.reg_read(UC_ARM_REG_LR) & ~1
        return
    k = _cache.get((a, sz))
    if k is None:
        k = _cache[(a, sz)] = len(list(_md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
    C["n"] += k


from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
_md, _cache = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS), {}


own = {"on": False, "n": 0, "ranges": ()}


def _own(uc, a, sz, _):
    if own["on"] and any(lo <= a < hi for lo, hi in own["ranges"]):
        k = _cache.get((a, sz))
        if k is None:
            k = _cache[(a, sz)] = len(list(_md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
        own["n"] += k


def own_count(u, names, fn, *a):
    """instructions executed inside these functions' own bodies (their callees left out)"""
    import subprocess
    if not getattr(u, "_own", False):
        out = subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True).stdout
        u._syms = {f[3]: (int(f[0], 16) & ~1, int(f[1], 16)) for f in (l.split() for l in out.splitlines()) if len(f) == 4}
        u.uc.hook_add(UC_HOOK_BLOCK, _own)
        u.uc.ctl_flush_tb()
        u._own = True
    own.update(on=True, n=0, ranges=tuple((u._syms[n_][0], u._syms[n_][0] + u._syms[n_][1]) for n_ in names
                                          if n_ in u._syms))
    try:
        fn(*a)
    finally:
        own["on"] = False
    return own["n"]


low = {"on": False, "sp": 1 << 32}


def _low(uc, a, sz, _):
    if low["on"]:
        sp_ = uc.reg_read(UC_ARM_REG_SP)
        if sp_ < low["sp"]:
            low["sp"] = sp_


def lowest(u, fn, *a):
    """the lowest SP while fn runs"""
    if not getattr(u, "_low", False):
        u.uc.hook_add(UC_HOOK_BLOCK, _low)
        u.uc.ctl_flush_tb()
        u._low = True
    low.update(on=True, sp=1 << 32)
    try:
        fn(*a)
    finally:
        low["on"] = False
    return low["sp"]


def counted(u, fn, *a):
    """GUI instructions of fn (the DMA2D's busy wait left out, as the profiler counts them)"""
    if not getattr(u, "_counting", False):
        u.uc.hook_add(UC_HOOK_BLOCK, _blk)
        u.uc.ctl_flush_tb()
        u._counting = True
    count.update(on=True, n=0, poll=None)
    try:
        fn(*a)
    finally:
        count["on"] = False
    return count["n"]


def frame(u):
    return u.frame(1, 0)


def png(u, fb, path, crop=None, scale=3, clut=0x24000000):
    """clut: the live palette (stock's 0..73), or the DMA2D's CLUT (0x52001400: EUCLID's shades too)"""
    from PIL import Image
    pal = [u.e.r32(clut + 4 * i) & 0xFFFFFF for i in range(256)]
    im = Image.new("RGB", (W, H))
    px = im.load()
    for y in range(H):
        for x in range(W):
            c = pal[fb[y * W + x]]
            px[x, y] = ((c >> 16) & 255, (c >> 8) & 255, c & 255)
    if crop:
        im = im.crop(crop)
    im.resize((im.width * scale, im.height * scale), Image.NEAREST).save(path)


def expected_splits(u, f64, layer_words):
    """pixel index -> 1 for every separator the boxes of the shown ratcheted notes get; layer_words: id -> word"""
    out = {}
    for w, i, (x, y, bw, bh), hid, sel in notes(u):
        word = layer_words.get(i, 0)
        r = word if word in (2, 4, 8) else 1
        if f64 and r > 4:
            r = 4
        if hid or r < 2 or x < 0 or y < 0 or bw < 1 or bh < 1 or x + bw > W or y + bh > H:
            continue
        while r > 1 and bw < 2 * r - 1:
            r //= 2
        for k in range(1, r):
            cx = x + k * bw // r
            for row in range(H - y - bh, H - y):
                out[row * W + cx] = 1
    return out


if not have:
    sys.exit(1)

u = EU(True)
e, uc = u.e, u.uc

z = EU(False)
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R0  # noqa: E402

TL, BL, TR, BR = 0, 1, 2, 3
DETENT = 400


def word_of(v, rc, i):
    return by_id(v, *rc, i)[3]


def select_note(v, i):
    for _ in range(40):
        s_ = selected(v)
        if s_ and s_[1] == i:
            return True
        v.knob(TL, DETENT)
        v.steps(1)
    return False


def turn(v, knob, d):
    v.knob(knob, DETENT * d)
    v.steps(2)


def event_page(v, on):
    v.tcall(0x080A3E00, v.pv + 0xB81C, on)
    v.tcall(0x080C0480, v.pv, on)
    v.steps(3)


def words_by_id(v, rc, layer=0):
    return {x[4]: x[3] for x in ev_list(v, *rc, layer)}


def shapes(v, rc, layer=0):
    return [x[:3] + x[5:] for x in ev_list(v, *rc, layer)]


def setup(v, rc, mode, n=4, dx=36):
    v.switch(*rc, mode)
    v.open_roll(*rc)
    for k in range(n):
        roll_tap(v, 50 + dx * k, 40 + 23 * (k % 6))


# ======================================================================================= 1. the knob (KEYS)
setup(u, (0, 0), KEYS)
evs = ev_list(u, 0, 0)
stepper = struct.unpack("<qiiiB", bytes(uc.mem_read(u.roll + R_LEN, 0x15)))
check("4 taps on a KEYS roll: 4 notes one step long (960), Step Mode (the roll's grid 1), stock's length stepper at "
      "400 counts a detent", len(evs) == 4 and all(x[1] == 960 and x[3] == 0 for x in evs)
      and e.r32(u.roll + R_GRID) == 1 and stepper[1] == DETENT, (evs, stepper))
snaps = [0]
hs = uc.hook_add(UC_HOOK_CODE, lambda *a: snaps.__setitem__(0, snaps[0] + 1), begin=0x08098254, end=0x08098254)
o, sid, box, ln = selected(u)
others = [x for x in ev_list(u, 0, 0) if x[4] != sid]
got = []
for d in (-1, -1, -1, -1, 1, 1, 1, 1, -1, -1):
    uc.mem_write(APP + 0x8CC4, b"\0")
    turn(u, TR, d)
    x = by_id(u, 0, 0, sid)
    eng = [y for y in engine_list(u, 0, 0) if y[3] == sid]
    got.append((d, x[1], x[3], eng[0][2] if eng else None, e.r8(APP + 0x8CC4)))
want = [(-1, 960, 2), (-1, 960, 4), (-1, 960, 8), (-1, 960, 8), (1, 960, 4), (1, 960, 2), (1, 960, 0), (1, 1920, 0),
        (-1, 960, 0), (-1, 960, 2)]
check("TR down at one step: x2, x4, x8, x8 (clamped); up: x4, x2, x1, then stock's length (2 steps); down: stock's "
      "1 step, then x2 (the event's word 2 / 4 / 8 / 0, length kept)", [g_[:3] for g_ in got] == want, got)
check("...the engine's copy holds the same word after each detent (sent at once, as rotate.c sends a note)",
      all(g_[3] == g_[2] for g_ in got), got)
check("...each ratchet change marks the project changed (app + 0x8cc4)",
      all(g_[4] == 1 for k, g_ in enumerate(got) if k in (0, 1, 2, 4, 5, 6, 9)), got)
check("...no UNDO snapshot (FUN_08098254 never called), as stock's length knob", snaps[0] == 0, snaps[0])
check("...the other notes untouched", [x for x in ev_list(u, 0, 0) if x[4] != sid] == others)

# partial counts, a new selection
seqp = []
for c in (-200, -200, -100):
    u.knob(TR, c)
    u.steps(1)
    seqp.append(word_of(u, (0, 0), sid))
other = [x[4] for x in ev_list(u, 0, 0) if x[4] != sid][-1]
sel_ok = select_note(u, other)
seqo = []
for c in (-300, -100):
    u.knob(TR, c)
    u.steps(1)
    seqo.append(word_of(u, (0, 0), other))
check("partial counts add up to a detent (-200, -200 -> x4; -100 kept); a new selection drops the leftover "
      "(-300 on the next note: x1, -100 more: x2)", seqp == [2, 4, 4] and sel_ok and seqo == [0, 2]
      and word_of(u, (0, 0), sid) == 4, (seqp, sel_ok, seqo))

# Step Len 1/64: x4 at most
len0 = u.get(0, 0, P_LEN)
setp(u, 0, 0, P_LEN, 14)
refresh(u)
plain = [x[4] for x in ev_list(u, 0, 0) if x[3] == 0][0]
select_note(u, plain)
s64 = []
for d in (-1, -1, -1):
    turn(u, TR, d)
    s64.append(word_of(u, (0, 0), plain))
k8 = [k for k, x in enumerate(ev_list(u, 0, 0)) if x[4] != plain][0]
id8 = ev_list(u, 0, 0)[k8][4]
setword(u, 0, 0, k8, 8)
select_note(u, id8)
turn(u, TR, 1)
up8 = word_of(u, (0, 0), id8)
turn(u, TR, -1)
turn(u, TR, -1)
dn8 = word_of(u, (0, 0), id8)
check(f"Step Len 1/64 (was {len0}): down x2, x4, x4 (clamped); a stored 8 (x4 there) up: x2; down again: x4, x4",
      s64 == [2, 4, 4] and up8 == 2 and dn8 == 4, (s64, up8, dn8))
setp(u, 0, 0, P_LEN, len0)
refresh(u)

# PADS and MIDI rolls: the same knob
for rc, mode, nm in (((0, 2), PADS, "PADS"), ((0, 3), MIDI, "MIDI")):
    setup(u, rc, mode, n=2)
    o, i2, _, _ = selected(u)
    sq = []
    for d in (-1, -1, -1, -1, 1, 1, 1, 1):
        turn(u, TR, d)
        x = by_id(u, *rc, i2)
        sq.append((x[1], x[3]))
    check(f"{nm} roll: the same detents give x2, x4, x8, x8, x4, x2, x1, then 2 steps",
          sq == [(960, 2), (960, 4), (960, 8), (960, 8), (960, 4), (960, 2), (960, 0), (1920, 0)], sq)

# cost of a knob message in the zone, against stock's own message at the minimum (bank 2 not live)
setup(z, (0, 0), KEYS)
u.open_roll(0, 0)
select_note(u, plain)
for _ in range(3):
    if word_of(u, (0, 0), plain):
        turn(u, TR, 1)                                                # x1 again
zn = counted(z, z.knob, TR, -DETENT)
z.steps(2)
un = counted(u, u.knob, TR, -DETENT)
u.steps(2)
check(f"a TR detent in the zone: {un:,} GUI instructions, stock's own detent at the minimum {zn:,} (bank 2 not live): "
      f"no slower", un <= zn and word_of(u, (0, 0), plain) == 2, (un, zn, word_of(u, (0, 0), plain)))
for v in (u, z):
    v._gsp = 1 << 32
    v.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d, v=v: setattr(v, "_gsp", min(v._gsp, uc_.reg_read(UC_ARM_REG_SP))),
                  begin=v.vslot(v.pv, 13) & ~1, end=v.vslot(v.pv, 13) & ~1)   # the view's message slot entered
    v.uc.ctl_flush_tb()
dz = -lowest(z, z.knob, TR, -DETENT) + z._gsp
z.steps(2)
du = -lowest(u, u.knob, TR, -DETENT) + u._gsp
u.steps(2)
check(f"...its deepest stack below the message slot's entry: {du} B (stock's own detent at the minimum: {dz} B)",
      0 < du <= dz and word_of(u, (0, 0), plain) == 4, (du, dz))
uc.hook_del(hs)

# ======================================================================================= 2. stock's knob elsewhere
# the same history on both units (bank 2 live / not live: stock's slots); ratchet words on the live one only
for v in (u, z):
    setup(v, (1, 1), KEYS)
for k, w in enumerate((2, 4, 8, 0)):
    setword(u, 1, 1, k, w)
w11 = words_by_id(u, (1, 1))
for v in (u, z):
    setp(v, 1, 1, P_BEAT, 0)
    refresh(v)
    select_note(v, ev_list(v, 1, 1)[2][4])
same, kept = [], []
for knob, d in ((TR, -1), (TR, -1), (TR, 1), (TR, -5), (BL, 1), (BR, 1), (BL, -1)):
    for v in (u, z):
        turn(v, knob, d)
    same.append(shapes(u, (1, 1)) == shapes(z, (1, 1)))
    kept.append(words_by_id(u, (1, 1)) == w11)
check("Step Mode off (one step = 240 ticks, under it stock's lengths): TR / BL / BR detents give the events of stock's "
      "knob (bank 2 not live), the words untouched", all(same) and all(kept) and e.r32(u.roll + R_GRID) != 1,
      (same, kept, shapes(u, (1, 1)), shapes(z, (1, 1))))
for v in (u, z):
    setp(v, 1, 1, P_BEAT, 1)
    refresh(v)
    select_note(v, ev_list(v, 1, 1)[2][4])
    event_page(v, 1)
same, kept = [], []
for knob, d in ((TR, 1), (TR, -1), (TR, -1), (BL, 1), (BR, 1), (TR, 1)):
    for v in (u, z):
        turn(v, knob, d)
    same.append(shapes(u, (1, 1)) == shapes(z, (1, 1)))
    kept.append(words_by_id(u, (1, 1)) == w11)
check("the Event page (TR rotates, BL velocity, BR PLAY), Step Mode on, a ratcheted note one step long selected: the "
      "events of stock's knob, every word kept by its note", all(same) and all(kept), (same, kept))
for v in (u, z):
    event_page(v, 0)
u.switch(1, 2, MOD)                                                   # MOD is bank 2's: its own knob, untouched
u.open_roll(1, 2)
u.touch(4, 120, 150)
u.touch(6, 120, 150)
u.steps(3)
m0 = ev_list(u, 1, 2)
same = []
for knob, d in ((TR, -1), (TR, -1), (TR, 1)):
    turn(u, knob, d)
    same.append(ev_list(u, 1, 2) == m0)
turn(u, BR, 1)
m1 = ev_list(u, 1, 2)
check("a MOD sequence: TR does nothing, BR still sets the value (+1), no word written",
      all(same) and len(m0) == 1 and len(m1) == 1 and m1[0][2] == m0[0][2] + 1 and m1[0][3] == 0, (same, m0, m1))

# ======================================================================================= 3. the word through stock's edits
u.open_roll(1, 1)
w = words_by_id(u, (1, 1))
plain = [i for i, x in w.items() if x == 0][0]
select_note(u, plain)
turn(u, TR, 1)                                                        # stock: 2 steps
k = [j for j, x in enumerate(ev_list(u, 1, 1)) if x[4] == plain][0]
setword(u, 1, 1, k, 8)
select_note(u, plain)
log = []
for label, knob, d in (("length +1", TR, 1), ("length -1", TR, -1), ("length -1 (1 step)", TR, -1),
                       ("x8 at 1 step, down (clamped)", TR, -1), ("move +1", BL, 1), ("move -1", BL, -1),
                       ("pitch +1", BR, 1), ("pitch -1", BR, -1)):
    turn(u, knob, d)
    x = by_id(u, 1, 1, plain)
    log.append((label, x[0], x[1], x[2], x[3]))
check("a note x8: stock's length (3, 2, 1 steps), move (start +/- 1 step), pitch (+/- 1) keep its word",
      [r_[2] for r_ in log[:4]] == [2880, 1920, 960, 960] and all(r_[4] == 8 for r_ in log)
      and log[4][1] == log[3][1] + 960 and log[6][3] == log[5][3] + 1, log)
w = words_by_id(u, (1, 1))
event_page(u, 1)
kept = []
for knob, d in ((BL, 1), (BR, 1), (TR, 1), (TR, -1)):
    turn(u, knob, d)
    kept.append(words_by_id(u, (1, 1)) == w)
event_page(u, 0)
check("the Event page's velocity, PLAY and rotate keep every note's word", all(kept), kept)


def menu(v, item):
    v.uc.mem_write(SCRATCH + 0x720, struct.pack("<HHIHHI", 2, 0, 0, 0, 0, item) + bytes(12))
    v.tcall(v.vslot(v.pv, 12), v.pv, SCRATCH + 0x720)
    for _ in range(6):
        v.steps(1)


before = ev_list(u, 1, 1)
cnt0 = u.get(1, 1, P_COUNT)
menu(u, 0x186)                                                         # EDIT > Double
after = ev_list(u, 1, 1)
cnt1 = u.get(1, 1, P_COUNT)
copies = [(x[0] + cnt0 * 960, x[3]) for x in before]
check(f"EDIT Double ({cnt0} -> {cnt1} steps): every note and its copy one loop later hold the same word",
      cnt1 == 2 * cnt0 and len(after) == 2 * len(before)
      and sorted((x[0], x[3]) for x in after) == sorted([(x[0], x[3]) for x in before] + copies), (before, after))
u.tcall(0x08098254, APP, u.ref(1, 1))                                 # the grid's UNDO buffer: this cell
snapw = words_by_id(u, (1, 1))
select_note(u, plain)
turn(u, TR, 1)
mid = word_of(u, (1, 1), plain)
u.tcall(0x080988D4, APP)                                              # the grid's UNDO
u.steps(4)
check("UNDO: a snapshot, then the knob x8 -> x4, then the grid's UNDO: x8 again (every word as snapshotted)",
      mid == 4 and words_by_id(u, (1, 1)) == snapw, (mid, words_by_id(u, (1, 1)), snapw))

# ======================================================================================= 4. the split block
def set_words(v, rc, ws, layer=0):
    """the layer's events' words (list order), one send to the engine, one refresh"""
    for a, w_ in zip(handles(v, *rc, layer), ws):
        v.uc.mem_write(a + 0x14, struct.pack("<I", w_))
    v.tcall(0x080985A0, APP, v.ref(*rc), layer)
    refresh(v)


def compare(v, rc, label, f64=False):
    """the roll through the mod's slot against stock's draw, the same state: (ok, changed pixels, instr mine, stock)"""
    v.steps(1)
    stock_draw(v, True)
    ns = counted(v, frame, v)
    fs = frame(v)
    stock_draw(v, False)
    nm = counted(v, frame, v)
    fm = frame(v)
    exp = expected_splits(v, f64, words_by_id(v, rc))
    diff = {i: fm[i] for i in range(W * H) if fm[i] != fs[i]}
    ok = diff == exp and all(fs[i] in (4, 5) for i in exp)
    return ok, len(exp), nm, ns, fs, fm


pix = {}
for rc, nm, ws, sel in (((0, 0), "KEYS", (2, 4, 8, 0), 1), ((0, 2), "PADS", (8, 2), 0), ((0, 3), "MIDI", (4, 8), 1)):
    u.open_roll(*rc)
    set_words(u, rc, [0] * len(ev_list(u, *rc)))
    select_note(u, ev_list(u, *rc)[sel][4])
    ok, nexp, nm_, ns_, fs, fm = compare(u, rc, nm)
    body = own_count(u, ("roll_draw", "roll_draw_rt", "rt_draw", "column"), frame, u)
    slot = e.r32((e.r32(u.roll) & 0xFFFFFFFF) + 4) & ~1
    check(f"{nm} roll, no ratchet: the frame through the mod's slot == stock's draw, byte for byte (a note selected); "
          f"the slot is 2.5's roll_draw, its own body {body} instructions a frame (2.5: {BASE_BODY}); GUI "
          f"instructions {nm_:,}", ok and nexp == 0 and fm == fs and body <= BASE_BODY
          and slot == e.sym["roll_draw"] & ~1, (ok, nexp, body, hex(slot)))
    set_words(u, rc, list(ws) + [0] * (len(ev_list(u, *rc)) - len(ws)))
    select_note(u, ev_list(u, *rc)[sel][4])
    ok, nexp, nm_, ns_, fs, fm = compare(u, rc, nm)
    slot = e.r32((e.r32(u.roll) & 0xFFFFFFFF) + 4) & ~1
    check(f"{nm} roll, words {ws} (note {sel + 1} selected): only {nexp} pixels differ from stock's draw, the "
          f"separators in the background (1) at x + k w / r inside the ratcheted boxes, each over stock's note fill "
          f"(4 / 5); the slot roll_draw_rt", ok and nexp > 0 and slot == e.sym["roll_draw_rt"] & ~1, (ok, nexp))
    pix[nm] = (fs, fm)
    if SHOTS:
        bx = struct.unpack("<iiii", uc.mem_read(u.roll + 4, 16))
        crop = (0, H - bx[1] - bx[3], W, H - bx[1])
        png(u, fs, os.path.join(SHOTS, f"{nm.lower()}_stock.png"), crop)
        png(u, fm, os.path.join(SHOTS, f"{nm.lower()}_ratchets.png"), crop)

# Step Len 1/64: x8 draws as x4; 64 steps: narrow boxes, the split halved until each hit keeps 1 px
u.open_roll(0, 0)
set_words(u, (0, 0), (8, 8, 4, 2))
setp(u, 0, 0, P_LEN, 14)                                              # the app's own set: its refresh finds them again
ok, nexp, *_ = compare(u, (0, 0), "1/64", f64=True)
check(f"Step Len 1/64 (set through the app, no refresh of the rig's): x8 drawn as x4 (3 separators), x4, x2: {nexp} "
      f"pixels", ok and nexp > 0, nexp)
setp(u, 0, 0, P_LEN, len0)
for n_ in (32, 64):
    setp(u, 0, 0, P_COUNT, n_)
    refresh(u)
    ok, nexp, _, _, fs, fm = compare(u, (0, 0), f"{n_} steps")
    widths = sorted({b[2] for _, _, b, _, _ in notes(u)})
    check(f"{n_} steps (boxes {widths} px wide): the separators where the halving puts them, every hit >= 1 px, "
          f"{nexp} pixels", ok and nexp > 0, (ok, nexp))
    if SHOTS and n_ == 64:
        bx = struct.unpack("<iiii", uc.mem_read(u.roll + 4, 16))
        png(u, fm, os.path.join(SHOTS, "keys_64steps_ratchets.png"), (0, H - bx[1] - bx[3], W, H - bx[1]))
setp(u, 0, 0, P_COUNT, 16)
refresh(u)

# 8 notes x8: the cost of the separators
setup(u, (1, 3), KEYS, n=8, dx=34)
set_words(u, (1, 3), [0] * 8)
ok0, _, n0m, n0s, _, _ = compare(u, (1, 3), "8 notes")
import fwrig  # noqa: E402
gtcb = [e.r32(h_) & 0xFFFFFFFF for i_, h_ in enumerate(fwrig.THREAD_HANDLES)
        if e.r32(fwrig.THREAD_DEFS + 0x14 * i_ + 4) & 0xFFFFFFFF == fwrig.GUI_TASK][0]
GTOP, GLOW = u.s.b.task_stack(fwrig.GUI_TASK), e.r32(gtcb + 0x30) & 0xFFFFFFFF


def gui_depth(v):
    """the GUI task's own frames (its own stack): how deep the lowest SP goes below the stack's top"""
    def run():
        for _ in range(3):
            v.uc.mem_write(v.roll + 0xA938, b"\1")                # the roll drawn in each
            assert v.s.gui_frame(), v.s.b.crashes
    return GTOP - lowest(v, run)


g0 = gui_depth(u)
set_words(u, (1, 3), [8] * 8)
ok8, nexp, n8m, n8s, fs, fm = compare(u, (1, 3), "8 notes x8")
g8 = gui_depth(u)
check(f"8 notes one step long: no ratchet {n0m:,} GUI instructions a frame (stock's draw in the slot {n0s:,}); "
      f"all x8 {n8m:,} (+{n8m - n0m:,}: 56 separators, {nexp} pixels); ceiling +4,000", ok0 and ok8
      and n8m - n0m <= 4000, (ok0, ok8, n0m - n0s, n8m - n0m))
check(f"...the GUI task's own frames: {g8} B of its {GTOP - GLOW:,} B stack with the separators ({g0} B without: "
      f"roll_draw_rt keeps its 24 B frame across stock's draw, which 2.5's tail call did not); {GTOP - GLOW - g8:,} B "
      f"left, at least 2 KB", g8 <= g0 + 24 and GTOP - GLOW - g8 >= 2048, (g0, g8, GTOP - GLOW))
if SHOTS:
    bx = struct.unpack("<iiii", uc.mem_read(u.roll + 4, 16))
    png(u, fm, os.path.join(SHOTS, "keys_8x8.png"), (0, H - bx[1] - bx[3], W, H - bx[1]))

# a widget that holds another note since the last refresh (its id changed): nothing drawn for it
u.open_roll(0, 0)
set_words(u, (0, 0), (2, 4, 8, 0))
nt = notes(u)
wid = [n_ for n_ in nt if words_by_id(u, (0, 0)).get(n_[1]) == 4][0]
plain_id = [i for i, x in words_by_id(u, (0, 0)).items() if x == 0][0]
wa = u.roll + wid[0] * 0x50 + 0x34 + 0x48
uc.mem_write(wa, struct.pack("<I", plain_id))
ok, nexp, *_ = compare(u, (0, 0), "stale")
uc.mem_write(wa, struct.pack("<I", wid[1]))
ok2, nexp2, *_ = compare(u, (0, 0), "restored")
check(f"a note widget whose id no longer matches the cached event: no separator in it ({nexp} pixels, the others); its "
      f"id back: {nexp2}", ok and ok2 and nexp2 > nexp > 0, (ok, ok2, nexp, nexp2))

# ======================================================================================= 5. without bank 2
z.open_roll(0, 0)
zv = (z.e.r32(z.pv) & 0xFFFFFFFF, z.e.r32(z.roll) & 0xFFFFFFFF)
zs = selected(z)
zb = ev_list(z, 0, 0)
for d in (-1, -1, -1):
    turn(z, TR, d)
za = ev_list(z, 0, 0)
check("bank 2 not live: stock's vtables on the piano view and its roll; TR down at one step does nothing (stock): "
      "length 960, no word", zv == (VIEW_VT, ROLL_VT) and za == zb and all(x[3] == 0 and x[1] == 960 for x in za),
      (hex(zv[0]), hex(zv[1]), zb, za))
f0 = frame(z)
set_words(z, (0, 0), [4, 8, 2, 4])
f1 = frame(z)
check("...a project's words (4, 8, 2, 4) kept in the events and drawn as stock draws them: the frame unchanged",
      f1 == f0 and [x[3] for x in ev_list(z, 0, 0)] == [4, 8, 2, 4])

# ======================================================================================= 6. EUCLID
DMA2D, FG_CLUT, BG_CLUT = 0x52001000, 0x52001400, 0x52001800
RAM = g["RAM"]
SC = RAM + 0x18000


def r32(a):
    return struct.unpack("<I", uc.mem_read(a, 4))[0]


def clut_load(uc_, acc, addr, size, value, _):
    if addr in (DMA2D + 0x1C, DMA2D + 0x24) and value & 0x20:
        fg = addr == DMA2D + 0x1C
        s_, cs = r32(DMA2D + (0x2C if fg else 0x30)), (value >> 8) & 0xFF
        uc_.mem_write(FG_CLUT if fg else BG_CLUT, bytes(uc_.mem_read(s_, 4 * (cs + 1))))


def clut_done(uc_, acc, addr, size, value, _):
    if addr in (DMA2D + 0x1C, DMA2D + 0x24):
        v_ = r32(addr)
        if v_ & 0x20:
            uc_.mem_write(addr, struct.pack("<I", v_ & ~0x20))


uc.hook_add(UC_HOOK_MEM_WRITE, clut_load, begin=DMA2D + 0x1C, end=DMA2D + 0x27)
uc.hook_add(UC_HOOK_MEM_READ, clut_done, begin=DMA2D + 0x1C, end=DMA2D + 0x27)
scenes680 = []
uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: scenes680.append(bytes(uc_.mem_read(uc_.reg_read(UC_ARM_REG_R0), 680))),
            begin=e.sym["eu_draw"] & ~1, end=e.sym["eu_draw"] & ~1)
GSURF = u.gui + 0x274
GBUF = r32(GSURF)


def eu_draw(b):
    uc.mem_write(SC, b)
    ok_, _ = u.s.call(e.sym["eu_draw"], SC)
    assert ok_, u.s.b.crashes
    return bytes(uc.mem_read(GBUF + 58 * W, 182 * W))


def marks(sc, rt):
    """box pixel -> colour the marks change: the hole (2) at each ratcheted hit of the current ring, except where the
    cursor ring, the playhead's hand or the centre dot (drawn after the dots) cover it"""
    n, shown, cur, sp, rad = mdl["layout"](sc)
    if cur < 0:
        return {}
    r = rad[cur]
    lv = mdl["level"](r, n)
    out = {}
    for i in range(n):
        if not (rt >> i & 1) or not mdl["hit"](sc["rings"][cur], i):
            continue
        x, y = mdl["pos"](r, i, n)
        pts = [(x, y)] + ([(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)] if lv == 0 else [])
        for px, py in pts:
            if 58 <= py <= 239:
                out[(py - 58) * W + px] = 2
    img = mdl["Img"]()
    img.b[:] = bytes([0xEE]) * (W * H)
    play = sc["play"] if 0 <= sc["play"] < n else -1
    if sc["cursor"] < n:
        img.ring(*mdl["pos"](r, sc["cursor"], n), 3 if lv else 5, 15, True)
    if play >= 0:
        img.line(92, 149, *mdl["pos"](89, play, n), 15)
    img.disc(92, 149, 2, 15)
    for p in list(out):
        c = img.b[p + 58 * W]
        if c != 0xEE:
            out[p] = c
    return out


def with_rt(b648, rt):
    b = bytearray(b648[:648]) + b"".join(struct.pack("<I", (rt >> (32 * k)) & 0xFFFFFFFF) for k in range(8))
    b[9] = 1 if rt else 0
    return bytes(b)


import random  # noqa: E402
rng = random.Random(26)
bad, lvs, tot = [], set(), 0
for label, sc in (("ref16 n 16 stopped", mdl["ref16"](16, 1, play=-1, cursor=0)),
                  ("ref16 n 16 playing", mdl["ref16"](16, 1, play=4, cursor=3)),
                  ("five n 32", mdl["five"](32, 1, play=9, cursor=5)), ("ref16 n 32", mdl["ref16"](32, 0, play=-1)),
                  ("ref16 n 64", mdl["ref16"](64, 1, play=3, cursor=10)), ("five n 256", mdl["five"](256, 1, play=17)),
                  ("five n 64 cur 0", mdl["five"](64, 1, play=-1, cur=0))):
    n, shown, cur, sp, rad = mdl["layout"](sc)
    lvs.add(mdl["level"](rad[cur], n))
    hits = sc["rings"][cur]["hits"]
    for trial in range(3):
        rt = hits if trial == 0 else sum(1 << i for i in range(n) if hits >> i & 1 and rng.random() < 0.5)
        rt |= (rng.getrandbits(n) & ~hits) if trial == 2 else 0       # bits on empty steps: no mark
        b0 = eu_draw(with_rt(mdl["pack"](sc), 0))
        b1 = eu_draw(with_rt(mdl["pack"](sc), rt))
        exp = marks(sc, rt & hits)
        got = {i: b1[i] for i in range(len(b1)) if b1[i] != b0[i]}
        want = {i: c for i, c in exp.items() if c != b0[i]}
        tot += 1
        if got != want or (rt & hits and not want):
            bad.append((label, trial, len(got), len(want)))
        if SHOTS and trial == 0 and label in ("ref16 n 16 stopped", "five n 32", "ref16 n 64", "five n 256"):
            fb = bytes(58 * W) + b1
            png(u, fb, os.path.join(SHOTS, f"euclid_{label.replace(' ', '_')}.png"), (0, 58, 190, 240), 3, FG_CLUT)
            png(u, bytes(58 * W) + b0, os.path.join(SHOTS, f"euclid_{label.replace(' ', '_')}_plain.png"),
                (0, 58, 190, 240), 3, FG_CLUT)
check(f"eu_draw, {tot} scenes x ratchet masks (dot / 3 x 3 / tick levels {sorted(lvs)}): the only pixels that change are "
      f"the current ring's marks (a plus / centre / tick middle in the box's colour 2, under the cursor, hand and centre "
      f"dot); rt 0 = the 2.5 picture", not bad and lvs == {0, 1, 2}, bad[:4])

# end to end: a PADS sequence, steps with words, EUCLID picked
PROW = (2, 0)
u.add(*PROW, [])
for p, steps in ((0, (0, 4, 8, 12)), (3, (2, 6))):
    for s_ in steps:
        uc.mem_write(SCRATCH + 0x640, tap(p, s_, 960, 0))
        u.tcall(0x08063B38, u.store(*PROW) + 0x18, SCRATCH + 0x640)
        u.tcall(0x08063C58, u.store(*PROW) + 0x18, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(*PROW), 0)
u.steps(2)
u.open_roll(*PROW)
raw = u.raw(*PROW)
ws = [8 if (b[2] == 0 and struct.unpack_from("<I", b, 4)[0] == 0) else
      4 if (b[2] == 0 and struct.unpack_from("<I", b, 4)[0] in (4 * 960, 8 * 960)) else
      2 if (b[2] == 3 and struct.unpack_from("<I", b, 4)[0] == 2 * 960) else 0 for b in raw]
set_words(u, PROW, ws)


def rt_steps(v, rc, pad):
    out = 0
    for b in v.raw(*rc):
        t_, c_, sub, start, ln_, i_, pitch, vel, x = struct.unpack("<BBHIIIHHI", b)
        if t_ == 1 and sub == 0x100 | pad and pitch == 0 and x in (2, 4, 8) and start < 16 * 960:
            out |= 1 << (start // 960)
    return out


def shown_scene(label):
    scenes680.clear()
    for _ in range(3):
        assert u.s.gui_frame(), u.s.b.crashes
    if not scenes680:
        return None
    b = scenes680[-1]
    sc = mdl["as_model"](b) if "as_model" in mdl else None
    return b


scenes680.clear()
u.pick(2)
for _ in range(3):
    assert u.s.gui_frame(), u.s.b.crashes
b = scenes680[-1] if scenes680 else None
sc = g["EU"].scene(u, b) if b else None
mask = struct.unpack("<8I", b[648:680]) if b else None
check("EUCLID picked on a PADS sequence with x8 on pad 1's step 1, x4 on its steps 5 and 9, x2 on pad 4's step 3: the "
      "scene's rt = 1, rt_hit = pad 1's ratcheted steps (the current ring)", b is not None and b[9] == 1
      and sc["cur"] == 0 and mask[0] == rt_steps(u, PROW, 0) == (1 | 1 << 4 | 1 << 8),
      (b and b[9], mask, bin(rt_steps(u, PROW, 0))))
box = bytes(uc.mem_read(GBUF + 58 * W, 182 * W))
b0 = eu_draw(with_rt(b, 0))
scd = {"n": sc["n"], "cursor": sc["cursor"], "play": sc["play"], "cur": sc["cur"],
       "rings": [{"hits": r_[0], "colour": r_[1], "shown": r_[2], "pad": r_[3]} for r_ in sc["rings"]]}
exp = marks(scd, rt_steps(u, PROW, 0))
got = {i: box[i] for i in range(len(box)) if box[i] != b0[i]}
check(f"...the roll box the GUI frame drew = the same scene without marks plus the {len(exp)} mark pixels",
      got == {i: c for i, c in exp.items() if c != b0[i]} and got, (len(got), len(exp)))
if SHOTS:
    png(u, bytes(58 * W) + box, os.path.join(SHOTS, "euclid_e2e.png"), (0, 58, 190, 240), 3, FG_CLUT)


def pad_events(v, rc, pad):
    out = {}
    for b_ in v.raw(*rc):
        t_, c_, sub, start, ln_, i_, pitch, vel, x = struct.unpack("<BBHIIIHHI", b_)
        if t_ == 1 and sub == 0x100 | pad and pitch == 0:
            out[i_] = (start, x)
    return out


def act(label, fn, *a):
    before = pad_events(u, PROW, 0)
    others = {i: x for p in range(1, 16) for i, x in pad_events(u, PROW, p).items()}
    scenes680.clear()
    fn(*a)
    for _ in range(3):
        assert u.s.gui_frame(), u.s.b.crashes
    after = pad_events(u, PROW, 0)
    b_ = scenes680[-1] if scenes680 else None
    m_ = struct.unpack("<8I", b_[648:680])[0] if b_ else None
    return before, after, others, m_


before, after, others, m_ = act("TR", u.knob, TR, DETENT)
kept = {i: after[i] for i in after if i in before}
check(f"EUCLID TR (the type, untouched): pad 1's steps that stay on (step 1 always) keep their events and words "
      f"({sorted(v_[0] // 960 for v_ in kept.values())}), new steps plain, the marks follow (rt_hit {bin(m_ or 0)})",
      before != after and kept and any(v_[1] for v_ in kept.values()) and all(kept[i] == before[i] for i in kept)
      and all(after[i][1] == 0 for i in after
                                                                          if i not in before)
      and m_ == rt_steps(u, PROW, 0) and pad_events(u, PROW, 3) == {i: x for i, x in others.items()
                                                                     if i in pad_events(u, PROW, 3)}, (before, after, m_))
before, after, others, m_ = act("BL", u.knob, BL, DETENT)
check(f"EUCLID BL (rotate): every pad-1 event one step later, its word with it; the marks follow (rt_hit {bin(m_ or 0)})",
      set(after) == set(before) and all(after[i] == ((before[i][0] + 960) % (16 * 960), before[i][1]) for i in before)
      and m_ == rt_steps(u, PROW, 0) and m_, (before, after, m_))
empty = [s_ for s_ in range(16) if not any(v_[0] == s_ * 960 for v_ in pad_events(u, PROW, 0).values())][0]
u.hit = (1, 0, empty)
before, after, others, m_ = act("toggle", lambda: (u.touch(4, 100, 100), u.touch(6, 100, 100)))
u.hit = None
check(f"EUCLID: a dot toggled on (step {empty + 1}): every other event and word kept, the new step plain",
      len(after) == len(before) + 1 and all(after[i] == before[i] for i in before)
      and [after[i] for i in after if i not in before] == [(empty * 960, 0)] and m_ == rt_steps(u, PROW, 0),
      (before, after))
k = [j for j, b_ in enumerate(u.raw(*PROW)) if b_[2] == 0 and struct.unpack_from("<I", b_, 0x14)[0] == 0
     and struct.unpack_from("<I", b_, 4)[0] < 16 * 960][0]
scenes680.clear()
uc.mem_write(handles(u, *PROW)[k] + 0x14, struct.pack("<I", 8))       # only the word: no other change, no refresh
for _ in range(3):
    assert u.s.gui_frame(), u.s.b.crashes
check("a word changed alone (no other event field, no refresh): the redraw signature sees it, the roll is drawn again "
      "with that step marked", bool(scenes680) and struct.unpack("<8I", scenes680[-1][648:680])[0]
      == rt_steps(u, PROW, 0), len(scenes680))

# ======================================================================================= 7. the knob's change at once
# A roll whose layer has no ratchet (just opened), then a TR detent and ONE real GUI frame (no refresh, no other step):
# every surface the roll is drawn on in that frame holds, inside the shown note boxes, exactly the separators the
# words call for (expected_splits): stopped, playing (the engine's flags and seqfix.c's clock slot, as test_euclid.py
# sets them), back at x1 (none), and with the split cache holding another layer's list (found again at the knob).
from unicorn.arm_const import UC_ARM_REG_R1  # noqa: E402
J3D = {m.group(1): m.group(2) for m in re.finditer(r"#define (J3_\w+) (.+?)(?:/\*|$)", J3H, re.M)}


def j3v(name):
    x = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", J3D[name].strip())
    return eval(re.sub(r"\bJ3_\w+\b", lambda m: str(j3v(m.group(0))), x))


drawn_on = []
for nm in ("roll_draw", "roll_draw_rt"):
    uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: drawn_on.append(e.r32(uc_.reg_read(UC_ARM_REG_R1) + 4) & 0xFFFFFFFF),
                begin=e.sym[nm] & ~1, end=e.sym[nm] & ~1)
uc.ctl_flush_tb()


def one_frame(v, rc):
    """one real GUI frame -> (expected separator pixels, [(surface, pixels of colour 1 inside the boxes, equal)])"""
    drawn_on.clear()
    assert v.s.gui_frame(), v.s.b.crashes
    exp = expected_splits(v, False, words_by_id(v, rc))
    res = []
    for sa in sorted(set(drawn_on)):
        buf = e.r32(sa) & 0xFFFFFFFF
        sw, sh = struct.unpack("<HH", uc.mem_read(sa + 4, 4))
        fb = bytes(uc.mem_read(buf, sw * sh))
        got = {}
        for w_, i_, (x, y, bw, bh), hid, sel in notes(v):
            if hid or x < 0 or y < 0 or x + bw > W or y + bh > H:
                continue
            for row in range(H - y - bh, H - y):
                for cx in range(x, x + bw):
                    if fb[row * W + cx] == 1:
                        got[row * W + cx] = 1
        res.append((hex(sa), len(got), got == exp))
    return len(exp), res


def at_once(label, v, rc, d, nexp):
    for _ in range(abs(d)):
        v.knob(TR, DETENT * (1 if d > 0 else -1))
    n_, res = one_frame(v, rc)
    check(f"{label}: the very next GUI frame draws exactly the {nexp} separator pixels the words call for "
          f"(surfaces: {res})", n_ == nexp and res and all(ok for _, _, ok in res), (n_, res))


RC7 = (3, 3)
setup(u, RC7, KEYS)
for _ in range(3):
    assert u.s.gui_frame(), u.s.b.crashes
o7, sid7, box7, ln7 = selected(u)
uc.mem_write(u.roll + 0xA938, b"\1")   # stock's redraw request: G4 (redraw-on-change) skips idle passes (owner-approved 26 Dec)
n0, res0 = one_frame(u, RC7)
check(f"a KEYS roll just opened, no ratchet: no separator ({res0})", n0 == 0 and res0 and all(ok for _, _, ok in res0),
      (n0, res0))
at_once("stopped, TR down one detent (x2, the first ratchet on the roll)", u, RC7, -1, 12)
at_once("stopped, TR down again (x4)", u, RC7, -1, 36)
at_once("stopped, TR up two detents (x1)", u, RC7, 2, 0)
sq7 = u.seqs[RC7]
pat7 = sq7 + 0x320
uc.mem_write(sq7 + 0x58, b"\1")
uc.mem_write(sq7 + 0x30, b"\1")
uc.mem_write(sq7 + 0x60, b"\0")
uc.mem_write(sq7 + 0xC20, struct.pack("<I", pat7))
uc.mem_write(SCRATCH + 0x740, bytes(8))
u.s.call(0x0805CAC0, SCRATCH + 0x740, sq7, on="audio")
real7 = struct.unpack("<q", uc.mem_read(SCRATCH + 0x740, 8))[0]
base7 = struct.unpack("<q", uc.mem_read(pat7 + 0x38, 8))[0]


def at7(k):
    uc.mem_write(0x38800700, struct.pack("<I", 0x53514332))
    uc.mem_write(0x38800708, struct.pack("<Iiq", sq7, 0, base7 + k * real7 + real7 // 2))


at7(2)
for _ in range(2):
    assert u.s.gui_frame(), u.s.b.crashes
at_once("playing, TR down one detent (x2)", u, RC7, -1, 12)
at7(3)
at_once("playing, TR down two detents (x8)", u, RC7, -2, 84)
at7(4)
at_once("playing, TR up three detents (x1)", u, RC7, 3, 0)
# the split cache holding another layer's list (as after a pattern change the cache has not seen): the knob finds the
# shown layer's ratchets again
rtui = u.s.call(e.sym["j3_block"])[1] & 0xFFFFFFFF
rtui += j3v("J3_RTUI")
uc.mem_write(rtui, struct.pack("<H", 0))
uc.mem_write(rtui + 12, struct.pack("<I", u.store(*RC7, 1) + 0x18))
at_once("playing, the cache another layer's: TR down one detent (x2)", u, RC7, -1, 12)
uc.mem_write(sq7 + 0x58, b"\0")
for _ in range(2):
    assert u.s.gui_frame(), u.s.b.crashes

print(f"\n{'all passed' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
