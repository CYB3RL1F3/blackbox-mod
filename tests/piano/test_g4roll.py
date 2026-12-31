"""G4 (2.7): the PADS / KEYS / MIDI roll's full pass only when what it shows changed (src/stepmod/stepmod.c roll_sig,
roll_tick, view_tick, stepmod_frame; src/stepmod/stepmod.h struct stepmod g4_prev / g4_cur / g4_req; bank 2 only).

Stock's view tick FUN_080c17e0 asks for the roll's full pass every frame (strb @0x080c183e): the whole screen is cleared,
drawn and converted into the bottom LTDC layer every frame, stopped or playing. With bank 2 live the roll's tick keeps
every other request and adds a full pass only when the signature of the full draw's inputs changed.

Real firmware runs (fwrig.Sim: a real boot, bank 2 live, the GUI task's own frames; test_euclid.py's EU rig, whose DMA2D
runs its fills at register level, so the surfaces are true pictures). The glass: at each FUN_0808f7e8(surface, layer)
(the surface converted into that LTDC layer) the surface's 320 x 240 bytes and the DMA2D's foreground CLUT are hashed;
the LTDC shows, per layer, the last one presented. Held:
 1. glass identity: one session (PADS roll: knobs, taps on the grid, a drag, the Event page, EDIT's menu, the mode list,
    playing with the playhead moving, edits while playing, writes to the roll's state and to a note widget's box that
    raise no redraw flag, theme change, another screen and back, KEYS and MIDI rolls, stop), run twice from the same
    state (fork): A = G4 forced off (g4_cur zeroed before every frame: stock's every-frame full pass), B = G4 on.
    Every frame, both layers' glass equal: every edit shows on the same frame as stock;
 2. A has a full pass every frame (the rig's lockstep); B has none on steady frames, stopped or playing (the playhead
    keeps stock's partial pass on each step change), a full pass on the frame after each edit, and stock's full pass
    every frame while a menu / the Event page is shown;
 3. cost: a steady PADS roll frame <= 40,000 GUI instructions and <= 1/4 of stock's frame (bank 2 erased); the frame
    after an edit <= stock's frame + 12,000 (the signature);
 4. without bank 2: stock's vtables on the view and the roll, a full pass every frame (rule 12).
 5. the ratchet marks' and the slice numbers' inputs (roll_sig's rtui and pianoslice parts): a second session, forked
    the same way: a PADS sequence with a ratchet x2 note (the split cache holds it) whose event word + 0x14 is written
    x2 -> x4 -> x1 with no flag raised, and a KEYS sequence whose Play Pad is a Slicer (param 0x8b = 2, 16 slices)
    whose cell's slice count (+ 0x2c) is written 16 -> 8 -> 16 with no flag raised. Each write changes A's glass (the
    check is not vacuous), B gets a full pass on the frame after it, both layers' glass equal A's every frame, steady
    frames have no full pass and cost <= 40,000 GUI instructions with the cache / the Slicer pad in the signature.
 6. roll_sig's second span (+ 0xae68..0xb457) and the view tick's captured redraw request (g4_req): a third session,
    forked the same way: two span words the full draw reads (+ 0xae78, + 0xb2b4) written +3 and back with no flag
    raised, a word of the first span's first group (+ 0xa040: a span starting at + 0xa048 would miss it) written +1 and
    back, and, on PADS seq2 (its notes shown: seq1 holds none by then), a shown note widget's (vtable 0x080f139c)
    selected byte (+ 0x32) toggled and back and its box y / w / h (+ 0x08 / + 0x0c / + 0x10) written +1 and back, all
    with no flag raised; then roll + 0xa938 raised between frames
    with nothing else written. Each write changes A's glass, B gets a full pass on the frame after each write and each
    request, both layers' glass equal A's every frame, steady frames have no full pass.
 7. the roll not ticked on the last frame (stepmod_frame hands g4_cur, 0 unless the roll's tick stored a signature
    since, to g4_prev): a fourth session, forked the same way. (a) one frame on another screen, then back; (b) a GUI
    frame whose compose does not reach the roll and raises no request: the frame hook stepmod_frame(gui) run alone
    between two frames (on every real path back to the roll, the switch's own requests also ask for the full pass,
    which would hide a missing reset: (b) has none). B gets a full pass on the first roll frame after each, both
    layers' glass equal A's every frame, steady frames have no full pass.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re
import json
import os
import struct
import tempfile

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


HDR = open("src/stepmod/stepmod.h").read()
have = "g4_prev" in HDR and "g4_cur" in HDR and "g4_req" in HDR
check("G4 is in this tree (struct stepmod: g4_prev, g4_cur, g4_req)", have)
if not have:
    sys.exit(1)

src = open("tests/seqs/test_euclid.py").read()
g = {"__name__": "g4_rig", "__file__": __file__}
exec(compile(src[:src.index("# ====================================================================================== 1. the engine")],
             "test_euclid_head", "exec"), g)
exec(compile(src[src.index("# ====================================================================================== the Unit rig"):
                 src.index("# ====================================================================================== 2. bank 2 live")],
             "test_euclid_rig", "exec"), g)
EU, SCRATCH, APP, W, Unit = g["EU"], g["SCRATCH"], g["APP"], g["W"], g["Unit"]
VIEW_VT, ROLL_VT = 0x080F1658, 0x080F13DC
PRESENT, FG_CLUT = 0x0808F7E8, 0x52001400
SM_G4 = 0x1EC                                       # struct stepmod: g4_cur (stepmod.h, after g4_prev at + 0x1e8):
                                                    # zeroed, the frame hook hands 0 to g4_prev: a full pass
UNIT = 960
SETTINGS = APP + 0x8C90


class Rig:
    def __init__(self, b2):
        self.u = u = EU(b2)
        self.uc, self.e = u.uc, u.e
        self.surf = u.gui + 0x274
        self.glass, self.passes, self.force, self.play, self.cnt = [None, None], [], False, None, None
        self.uc.hook_add(UC_HOOK_CODE, self._present, begin=PRESENT, end=PRESENT)
        u.steps = self.frames                       # every frame the rig's actions run (press, open_roll, switch)

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def _present(self, uc, a, sz, d):
        if uc.reg_read(UC_ARM_REG_R0) == self.surf:
            k = uc.reg_read(UC_ARM_REG_R1) & 1
            buf = self.r32(self.surf)
            self.glass[k] = hashlib.sha1(bytes(uc.mem_read(buf, W * 240)) + bytes(uc.mem_read(FG_CLUT, 1024))).hexdigest()[:16]
            self.passes.append("FP"[k])

    def frame(self, count=False):
        u, s = self.u, self.u.s
        self.passes.clear()
        if self.force:
            self.uc.mem_write(u.sm + SM_G4, bytes(4))
        assert s.audio_block() and s.disk_step(), s.b.crashes
        if self.play is not None:                   # the GUI's play-position table (FUN_0804ca14): the shown step
            t = self.r32(0x2400A9C0 + 0x9A74) + 0x126D0
            self.uc.mem_write(t, struct.pack("<i", self.play))
        n = [0]
        h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: n.__setitem__(0, n[0] + 1)) if count else None
        try:
            assert s.gui_frame(), s.b.crashes
        finally:
            if h is not None:
                self.uc.hook_del(h)
        s.steps += 1
        rec = ("".join(self.passes) or "-", self.glass[0], self.glass[1], n[0] if count else None)
        self.log.append(rec)
        return rec

    def frames(self, n=3):
        return [self.frame() for _ in range(n)]

    def notes_setup(self):
        u = self.u
        u.add(0, 0, [])
        for p, steps in ((0, (0, 4, 8, 12)), (3, (2, 6)), (5, (1, 9))):
            for s_ in steps:
                self.uc.mem_write(SCRATCH + 0x640, g["tap"](p, s_, UNIT, 0))
                u.tcall(0x08063B38, u.store(0, 0) + 0x18, SCRATCH + 0x640)
                u.tcall(0x08063C58, u.store(0, 0) + 0x18, APP + 0xE808, 0)
        u.tcall(0x080985A0, APP, u.ref(0, 0), 0)


def cell_xy(r, step, row):
    xs = [struct.unpack("<i", r.uc.mem_read(r.u.roll + 0xA9C8 + 4 * k, 4))[0] for k in (step, step + 1)]
    ys = [struct.unpack("<i", r.uc.mem_read(r.u.roll + 0xA944 + 4 * k, 4))[0] for k in (row, row + 1)]
    return (xs[0] + xs[1]) // 2, (ys[0] + ys[1]) // 2


def tap(r, step, row):
    x, y = cell_xy(r, step, row)
    r.u.touch(4, x, y)
    r.u.touch(6, x, y)


def drag(r, dy):
    x, y0 = cell_xy(r, 6, 3)
    r.u.touch(4, x, y0)
    r.frames(2)
    for k in range(1, 7):
        r.u.touch(5, x, y0 + dy * k // 6)
        r.frame()
    r.u.touch(6, x, y0 + dy)


def first_note(r):
    c = r.r32(r.u.roll + 0x1C)
    while c and r.e.r8(c + 0x30):
        c = r.r32(c + 0x24)
    return c


def nudge_note(r):
    c = first_note(r)
    if c:
        r.uc.mem_write(c + 4, struct.pack("<i", struct.unpack("<i", r.uc.mem_read(c + 4, 4))[0] + 1))


def playing(r, on):
    sq = r.u.seqs[(0, 0)]
    r.uc.mem_write(sq + 0x58, b"\1" if on else b"\0")
    r.play = 0 if on else -1


def advance(r, n, every=2):
    for k in range(n):
        if r.play is not None and r.play >= 0 and k % every == 0:
            r.play = (r.play + 1) % 16
        r.frame()


def session(r):
    """the scripted session: (label, action, frames after it, kind) where kind is 'edit' (a full pass expected on the
    frame after it), 'steady' (no full pass expected on its frames), 'menu' (a full pass every frame) or ''"""
    u = r.u
    return [
        ("enter PADS seq1", lambda: u.open_roll(0, 0), 4, ""),
        ("PADS steady, stopped", None, 12, "steady"),
        ("TL +1 (selection)", lambda: u.knob(0, 400), 4, "edit"),
        ("TR -1", lambda: u.knob(2, -400), 4, "edit"),
        ("TR +1", lambda: u.knob(2, 400), 4, "edit"),
        ("BR +1", lambda: u.knob(3, 400), 4, ""),
        ("BL +1", lambda: u.knob(1, 400), 4, "edit"),
        ("BL -1", lambda: u.knob(1, -400), 4, "edit"),
        ("tap an empty cell (add)", lambda: tap(r, 1, 1), 4, "edit"),
        ("tap it again (delete)", lambda: tap(r, 1, 1), 4, "edit"),
        ("tap a note (select)", lambda: tap(r, 0, 0), 4, "edit"),
        ("drag down", lambda: drag(r, -50), 8, ""),
        ("drag back", lambda: drag(r, 50), 8, ""),
        ("steady after the drags", None, 8, "steady"),
        ("Event page on", lambda: u.press(u.pv + 0xB81C), 4, "menu"),
        ("Event TL", lambda: u.knob(0, 400), 3, "menu"),
        ("Event BR", lambda: u.knob(3, 400), 3, "menu"),
        ("Event page off", lambda: u.press(u.pv + 0xB81C), 4, ""),
        ("EDIT open", lambda: u.press(u.pv + 0xB8BC), 4, "menu"),
        ("EDIT close", lambda: u.press(u.pv + 0xB8BC), 4, ""),
        ("mode list open", lambda: u.press(u.pv + 0xE230), 4, "menu"),
        ("mode list close", lambda: u.press(u.pv + 0xE230), 4, ""),
        ("steady after the menus", None, 6, "steady"),
        ("a note widget's box moved (no flag raised)", lambda: nudge_note(r), 3, "edit"),
        ("the roll's scroll word changed (no flag)", lambda: r.uc.mem_write(u.roll + 0xA93C, struct.pack(
            "<i", struct.unpack("<i", r.uc.mem_read(u.roll + 0xA93C, 4))[0] + 1)), 3, "edit"),
        ("start", lambda: playing(r, True), 2, ""),
        ("playing steady", lambda: advance(r, 16), 2, "steady"),
        ("playing TL +1", lambda: u.knob(0, 400), 3, "edit"),
        ("playing tap add", lambda: tap(r, 3, 2), 3, "edit"),
        ("playing BR +1", lambda: u.knob(3, 400), 3, ""),
        ("playing on", lambda: advance(r, 8), 2, "steady"),
        ("theme 2", lambda: r.u.s.setting(SETTINGS, 0x144, 2), 4, "edit"),
        ("theme 0", lambda: r.u.s.setting(SETTINGS, 0x144, 0), 4, "edit"),
        ("another screen", lambda: (u.tcall(0x0809EAEC, APP, 2, 0, 0), r.frames(3)), 2, ""),
        ("back to the roll", lambda: u.tcall(0x0809EAEC, APP, 0x12, 0, 0), 4, "edit"),
        ("stop", lambda: playing(r, False), 4, ""),
        ("stopped steady", None, 8, "steady"),
        ("KEYS", lambda: u.switch(0, 0, 1), 4, ""),
        ("KEYS steady", None, 8, "steady"),
        ("KEYS TL +1", lambda: u.knob(0, 400), 3, "edit"),
        ("KEYS tap", lambda: tap(r, 2, 2), 3, "edit"),
        ("MIDI", lambda: u.switch(0, 0, 2), 4, ""),
        ("MIDI steady", None, 8, "steady"),
        ("MIDI BR +1", lambda: u.knob(3, 400), 3, "edit"),
        ("PADS again", lambda: u.switch(0, 0, 0), 4, ""),
        ("PADS steady again", None, 8, "steady"),
    ]


def run(r, force):
    r.force = force
    out = []
    for lab, act, n, kind in session(r):
        r.log = []
        if act:
            act()
        k0 = len(r.log)
        r.frames(n)
        out.append(dict(label=lab, kind=kind, act=r.log[:k0], after=r.log[k0:]))
    return out


# ================================================================================ bank 2 live: A (forced off) / B (on)
r = Rig(True)
r.log = []
r.notes_setup()
r.frames(2)
check("bank 2 live: the view's and the roll's vtables are the mod's copies", r.r32(r.u.pv) != VIEW_VT
      and r.r32(r.u.roll) != ROLL_VT, (hex(r.r32(r.u.pv)), hex(r.r32(r.u.roll))))
fd, tmp = tempfile.mkstemp(suffix=".json")
os.close(fd)
pid = os.fork()
if pid == 0:
    try:
        res = run(r, True)
        json.dump(res, open(tmp, "w"))
    finally:
        os._exit(0)
os.waitpid(pid, 0)
A = json.load(open(tmp)) if os.path.getsize(tmp) else None
os.unlink(tmp)
check("A (G4 forced off) ran its session in the forked child", A is not None)
if A is None:
    sys.exit(1)
B = run(r, False)

bad, tot = [], 0
for sa, sb in zip(A, B):
    fa, fb = sa["act"] + sa["after"], sb["act"] + sb["after"]
    if len(fa) != len(fb):
        bad.append((sa["label"], "frame count", len(fa), len(fb)))
        continue
    for i, (x, y) in enumerate(zip(fa, fb)):
        tot += 1
        if (x[1], x[2]) != (y[1], y[2]):
            bad.append((sa["label"], i, x[0], y[0]))
check(f"glass identity: {tot} frames, both LTDC layers (surface + CLUT at each conversion) equal, G4 on vs forced off",
      not bad and tot > 200, bad[:8])
anot = [(sa["label"], "".join(f[0] for f in sa["after"])) for sa in A if sa["label"] != "another screen"
        and not all("F" in f[0] for f in sa["after"])]
check("A: a full pass every frame on the roll (stock's schedule: the rig's lockstep)", not anot, anot[:4])
st = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B if sb["kind"] == "steady"]
check("B: steady frames (stopped, playing, KEYS, MIDI, after drags and menus) have no full pass "
      "(the first frame of a segment may)", all("F" not in p[1:] for _, p in st), st)
pl = [p for lab, p in st if lab.startswith("playing")]
check("B playing: stock's partial pass on the playhead's step changes, still no full pass", pl and all(
    "P" in p and "F" not in p[1:] for p in pl), pl)
ed = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B if sb["kind"] == "edit"]
check("B: every edit (knobs, taps, theme, writes that raise no flag, back from another screen) gets a full pass",
      all("F" in p for _, p in ed), [x for x in ed if "F" not in x[1]])
mn = [(sb["label"], "".join(f[0] for f in sb["after"])) for sb in B if sb["kind"] == "menu"]
check("B: the Event page / EDIT's menu / the mode list shown: stock's full pass every frame", all(
    all("F" in c for c in p.split("-") if c) and "-" not in p for _, p in mn), mn)

# ================================================================================ cost
r.force = False
r.log = []
r.frames(3)
steady = [r.frame(count=True)[3] for _ in range(4)]
r.force = True
forced = [r.frame(count=True)[3] for _ in range(3)]
r.force = False
r.frame()
r.u.knob(0, 400)
ed_on = r.frame(count=True)[3]
r.frames(2)
r.force = True
r.u.knob(0, -400)
ed_off = r.frame(count=True)[3]
r.force = False
print(f"   GUI instructions: steady G4 {steady}, forced off (stock's pass) {forced}, edit frame G4 {ed_on:,} / forced "
      f"off {ed_off:,}")
check(f"cost: a steady PADS roll frame <= 40,000 GUI instructions (max {max(steady):,}); stock's every-frame pass "
      f"> 100,000 (min {min(forced):,})", max(steady) <= 40_000 and min(forced) > 100_000, (steady, forced))

# ================================================================================ without bank 2
q = Rig(False)
q.log = []
q.notes_setup()
q.u.open_roll(0, 0)
q.log = []
q.frames(8)
check("without bank 2: stock's vtables on the view and the roll", q.r32(q.u.pv) == VIEW_VT and q.r32(q.u.roll) == ROLL_VT,
      (hex(q.r32(q.u.pv)), hex(q.r32(q.u.roll))))
check("without bank 2: a full pass every frame on the roll (stock)", all("F" in f[0] for f in q.log),
      [f[0] for f in q.log])
stock = [q.frame(count=True)[3] for _ in range(2)]
check(f"cost: an edit's frame with bank 2 (full pass + signature) <= stock's frame without bank 2 + 12,000 "
      f"({ed_on:,} vs {max(stock):,})", ed_on <= max(stock) + 12_000, (ed_on, stock))
check(f"cost: a steady G4 frame <= 1/4 of stock's frame ({max(steady):,} vs {min(stock):,})",
      max(steady) * 4 <= min(stock), (steady, stock))

# ================================================================================ 5. the ratchet marks' and the slice
# numbers' inputs: roll_sig's rtui part (rt_draw reads each cached event's + 0x14 word) and pianoslice part (slice_keys
# reads the Play Pad cell's mode and slice count), each changed with no flag raised
J3D = {m.group(1): m.group(2) for m in re.finditer(r"#define (J3_\w+) (.+?)(?:/\*|$)", open("src/core/j3.h").read(), re.M)}


def j3v(name):
    x = re.sub(r"(0x[0-9a-fA-F]+|\d+)u\b", r"\1", J3D[name].strip())
    return eval(re.sub(r"\bJ3_\w+\b", lambda m: str(j3v(m.group(0))), x))


RTUI = r.u.j3 + j3v("J3_RTUI")       # struct rtui (stepmod.c): n (u16) @0, list @+0xc, e[] {w, h: u16} @+0x10
CELL_SLICES, P_MODE, MODE_SLICER = 0x2C, 0x8B, 2
RT_SEQ, SL_SEQ, SL_PAD = (0, 1), (0, 2), 0x00   # the ratchet's PADS sequence; the Slicer's KEYS sequence, its Play Pad


def pad_cell(r, pad):
    r.uc.mem_write(SCRATCH + 0x700, struct.pack("<IHH", 0x080EAF38, pad, 0))
    return r.u.tcall(0x08098D0C, APP, SCRATCH + 0x700)


def rt_pool(r):
    lst = r.u.store(*RT_SEQ) + 0x18
    return lst, r.r32(r.r32(lst + 16))


def rt_cache(r):
    """the split cache: [n, its list, [(widget, pool index)...], the first cached event's + 0x14 word]"""
    n = r.e.r16(RTUI)
    ent = [list(struct.unpack("<HH", r.uc.mem_read(RTUI + 0x10 + 4 * i, 4))) for i in range(min(n, 4))]
    w0 = r.r32(rt_pool(r)[1] + 0x18 * ent[0][1] + 0x14) if ent else None
    return [n, r.r32(RTUI + 0xC), ent, w0]


def rt_word(r, w):
    """the cached ratchet event's + 0x14 word written, nothing else (no flag, no refresh, no engine send)"""
    h = rt_cache(r)[2][0][1]
    r.uc.mem_write(rt_pool(r)[1] + 0x18 * h + 0x14, struct.pack("<I", w))


def slices(r, cell, n):
    """the Play Pad cell's slice count written, nothing else (as a load or chop_poll may change it under the roll)"""
    r.uc.mem_write(cell + CELL_SLICES, struct.pack("<i", n))


def setup2(r):
    u = r.u
    lst = rt_pool(r)[0]
    for p, s_, w in ((0, 0, 0), (0, 4, 0), (2, 2, 2), (3, 6, 0)):    # pad 2 step 2: ratchet x2
        ev = bytearray(g["tap"](p, s_, UNIT, 0))
        ev[0x14:0x18] = struct.pack("<I", w)
        r.uc.mem_write(SCRATCH + 0x640, bytes(ev))
        u.tcall(0x08063B38, lst, SCRATCH + 0x640)
        u.tcall(0x08063C58, lst, APP + 0xE808, 0)
    u.tcall(0x080985A0, APP, u.ref(*RT_SEQ), 0)
    u.switch(*SL_SEQ, 1)
    u.add(*SL_SEQ, [(0, UNIT, 40), (2 * UNIT, UNIT, 60)])
    cell = pad_cell(r, SL_PAD)
    u.s.setting(cell, P_MODE, MODE_SLICER)
    slices(r, cell, 16)
    return cell


def session2(r, cell):
    u = r.u
    return [
        ("enter PADS seq2 (a ratchet x2 note: the split cache holds it)", lambda: u.open_roll(*RT_SEQ), 4, ""),
        ("PADS seq2 steady", None, 6, "steady"),
        ("ratchet word x2 -> x4 (no flag raised)", lambda: rt_word(r, 4), 3, "edit"),
        ("steady after x4", None, 4, "steady"),
        ("ratchet word x4 -> x1 (no flag raised)", lambda: rt_word(r, 0), 3, "edit"),
        ("ratchet word x1 -> x2 (no flag raised)", lambda: rt_word(r, 2), 3, "edit"),
        ("enter KEYS seq3 (Play Pad: a Slicer, 16 slices)", lambda: u.open_roll(*SL_SEQ), 4, ""),
        ("KEYS seq3 steady", None, 6, "steady"),
        ("slice count 16 -> 8 (no flag raised)", lambda: slices(r, cell, 8), 3, "edit"),
        ("steady after 8 slices", None, 4, "steady"),
        ("slice count 8 -> 16 (no flag raised)", lambda: slices(r, cell, 16), 3, "edit"),
        ("KEYS seq3 steady again", None, 4, "steady"),
    ]


def run2(r, force, cell):
    r.force = force
    out = []
    for lab, act, n, kind in session2(r, cell):
        r.log = []
        pre = rt_cache(r)
        if act:
            act()
        k0 = len(r.log)
        r.frames(n)
        out.append(dict(label=lab, kind=kind, act=r.log[:k0], after=r.log[k0:], rt=pre,
                        pad=r.e.r16(r.u.pv + 0xB49C), midi=r.e.r8(r.u.pv + 0xF5E1)))
    return out


r.force = False
r.log = []
cell = setup2(r)
r.frames(2)
check("session 2 set up: the Play Pad cell is a Slicer with 16 slices",
      r.u.s.setting(cell, P_MODE) == MODE_SLICER and r.r32(cell + CELL_SLICES) == 16,
      (r.u.s.setting(cell, P_MODE), r.r32(cell + CELL_SLICES)))
fd, tmp = tempfile.mkstemp(suffix=".json")
os.close(fd)
pid = os.fork()
if pid == 0:
    try:
        json.dump(run2(r, True, cell), open(tmp, "w"))
    finally:
        os._exit(0)
os.waitpid(pid, 0)
A2 = json.load(open(tmp)) if os.path.getsize(tmp) else None
os.unlink(tmp)
check("session 2: A (G4 forced off) ran in the forked child", A2 is not None)
if A2 is None:
    sys.exit(1)
B2 = run2(r, False, cell)
seg = {sb["label"]: sb for sb in B2}
pre = seg["ratchet word x2 -> x4 (no flag raised)"]["rt"]
check("session 2: the split cache holds the ratchet x2 note (seq2's layer, its event word 2) when the word is written",
      pre[0] >= 1 and pre[1] == rt_pool(r)[0] and pre[3] == 2, pre)
ks = [(sb["label"], sb["pad"], sb["midi"]) for sb in B2 if "KEYS" in sb["label"] or "slice" in sb["label"]]
check("session 2: the KEYS roll shows the Slicer as its Play Pad (view + 0xb49c), not MIDI",
      all(p == SL_PAD and not mi for _, p, mi in ks), ks)

bad, tot = [], 0
for sa, sb in zip(A2, B2):
    fa, fb = sa["act"] + sa["after"], sb["act"] + sb["after"]
    if len(fa) != len(fb):
        bad.append((sa["label"], "frame count", len(fa), len(fb)))
        continue
    for i, (x, y) in enumerate(zip(fa, fb)):
        tot += 1
        if (x[1], x[2]) != (y[1], y[2]):
            bad.append((sa["label"], i, x[0], y[0]))
check(f"session 2 glass identity: {tot} frames, both LTDC layers equal, G4 on vs forced off (ratchet words, slice "
      f"counts)", not bad and len(A2) == len(B2) and tot > 40, bad[:8])
vac = []
for k in range(1, len(A2)):
    if A2[k]["kind"] == "edit":
        before = (A2[k - 1]["after"] or A2[k - 1]["act"])[-1]
        first = (A2[k]["act"] + A2[k]["after"])[0]
        if (before[1], before[2]) == (first[1], first[2]):
            vac.append(A2[k]["label"])
check("session 2: each write that raises no flag changes A's glass (the ratchet marks, the slice numbers)", not vac, vac)
anot = [(sa["label"], "".join(f[0] for f in sa["after"])) for sa in A2 if not all("F" in f[0] for f in sa["after"])]
check("session 2 A: a full pass every frame on the roll", not anot, anot[:4])
st = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B2 if sb["kind"] == "steady"]
check("session 2 B: steady frames (ratchet cache, Slicer Play Pad) have no full pass", all("F" not in p[1:] for _, p in st),
      st)
ed = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B2 if sb["kind"] == "edit"]
check("session 2 B: every write of a ratchet word / a slice count gets a full pass", all("F" in p for _, p in ed),
      [x for x in ed if "F" not in x[1]])
r.force = False
r.frames(3)
c_keys = [r.frame(count=True)[3] for _ in range(3)]
r.log = []
r.u.open_roll(*RT_SEQ)
r.frames(3)
rt_now = rt_cache(r)
c_rt = [r.frame(count=True)[3] for _ in range(3)]
print(f"   GUI instructions, steady G4: KEYS with a Slicer Play Pad {c_keys}, PADS with a cached ratchet {c_rt}")
check(f"cost: a steady frame with the Slicer Play Pad / the ratchet cache in the signature <= 40,000 GUI instructions "
      f"(max {max(c_keys + c_rt):,}; cache n = {rt_now[0]})", rt_now[0] >= 1 and max(c_keys + c_rt) <= 40_000,
      (c_keys, c_rt, rt_now))

# ================================================================================ 6. roll_sig's second span of the roll's
# own state words (+ 0xae68..0xb457, after the touch / fling state) and a redraw request the view's tick captures
# (view_tick: g4_req |= roll + 0xa938, before stock's view tick sets the byte again and roll_tick hands on only the
# captured one): a third session, forked the same way. Two span words the full draw reads (+ 0xae78: the scrollbar's
# offset; + 0xb2b4), each written +3 then back with no flag raised; then roll + 0xa938 raised between frames with nothing
# else written (as a touch, a message or pianofold.c's relayout raises it). Each span write changes A's glass (the check
# is not vacuous), B gets a full pass on the frame after each write and each request, both layers' glass equal A's every
# frame, steady frames have no full pass.
SPAN2 = (0xAE78, 0xB2B4)
R_REDRAW = 0xA938


def bump(r, off, d):
    """a roll state word changed by d, nothing else (no flag, no refresh)"""
    v = struct.unpack("<i", r.uc.mem_read(r.u.roll + off, 4))[0]
    r.uc.mem_write(r.u.roll + off, struct.pack("<i", v + d))


def request(r):
    """the roll's "redraw me" raised between two frames, nothing else written"""
    r.uc.mem_write(r.u.roll + R_REDRAW, b"\1")


# roll_sig's other inputs a write with no flag can change: a word of the first span's first group of four (+ 0xa038..
# + 0xa047, so a span starting one group late misses it), and a shown note widget's selected byte (+ 0x32) and box
# y / w / h (+ 0x08 / + 0x0c / + 0x10; its x, + 0x04, is session 1's nudge): each one the note's fill reads
SPAN1 = (0xA040,)
NOTE_VT = 0x080F139C
NOTE_BOX = ((0x08, "box y"), (0x0C, "box w"), (0x10, "box h"))
NOTE3 = []


def note3(r):
    """the first shown note widget of the roll (the same one for a write and its undo)"""
    c = first_note(r)
    NOTE3.append((c, r.r32(c) if c else 0))
    return c


def note_word(r, off, d):
    c = note3(r)
    if c:
        v = struct.unpack("<i", r.uc.mem_read(c + off, 4))[0]
        r.uc.mem_write(c + off, struct.pack("<i", v + d))


def note_sel(r):
    c = note3(r)
    if c:
        r.uc.mem_write(c + 0x32, bytes([r.e.r8(c + 0x32) ^ 1]))


def session3(r):
    u = r.u
    s = [("enter PADS seq1 again", lambda: u.open_roll(0, 0), 4, ""), ("PADS seq1 steady", None, 6, "steady")]
    for off in SPAN2:
        s += [(f"span-2 word + {off:#x} +3 (no flag raised)", lambda o=off: bump(r, o, 3), 3, "edit"),
              (f"steady after + {off:#x} +3", None, 4, "steady"),
              (f"span-2 word + {off:#x} back (no flag raised)", lambda o=off: bump(r, o, -3), 3, "edit"),
              (f"steady after + {off:#x} back", None, 4, "steady")]
    for off in SPAN1:
        s += [(f"span-1 word + {off:#x} +1 (no flag raised)", lambda o=off: bump(r, o, 1), 3, "edit"),
              (f"steady after + {off:#x} +1", None, 4, "steady"),
              (f"span-1 word + {off:#x} back (no flag raised)", lambda o=off: bump(r, o, -1), 3, "edit"),
              (f"steady after + {off:#x} back", None, 4, "steady")]
    s += [("enter PADS seq2 (session 3: its notes shown)", lambda: u.open_roll(*RT_SEQ), 4, ""),
          ("PADS seq2 steady (session 3)", None, 6, "steady"),
          ("a note's selected byte + 0x32 toggled (no flag raised)", lambda: note_sel(r), 3, "edit"),
          ("steady after the note's + 0x32", None, 4, "steady"),
          ("a note's selected byte + 0x32 back (no flag raised)", lambda: note_sel(r), 3, "edit"),
          ("steady after the note's + 0x32 back", None, 4, "steady")]
    for off, what in NOTE_BOX:
        s += [(f"a note's {what} + {off:#x} +1 (no flag raised)", lambda o=off: note_word(r, o, 1), 3, "edit"),
              (f"steady after the note's {what} +1", None, 4, "steady"),
              (f"a note's {what} + {off:#x} back (no flag raised)", lambda o=off: note_word(r, o, -1), 3, "edit"),
              (f"steady after the note's {what} back", None, 4, "steady")]
    return s + [
        ("a redraw request (roll + 0xa938 raised, nothing else written)", lambda: request(r), 3, "req"),
        ("steady after the request", None, 4, "steady"),
        ("a second redraw request", lambda: request(r), 3, "req"),
        ("steady after the second request", None, 4, "steady"),
    ]


def run3(r, force):
    r.force = force
    out = []
    for lab, act, n, kind in session3(r):
        r.log = []
        if act:
            act()
        k0 = len(r.log)
        r.frames(n)
        out.append(dict(label=lab, kind=kind, act=r.log[:k0], after=r.log[k0:]))
    return out


N_EDIT3 = 2 * (len(SPAN2) + len(SPAN1) + 1 + len(NOTE_BOX))
r.force = False
r.log = []
fd, tmp = tempfile.mkstemp(suffix=".json")
os.close(fd)
pid = os.fork()
if pid == 0:
    try:
        json.dump(run3(r, True), open(tmp, "w"))
    finally:
        os._exit(0)
os.waitpid(pid, 0)
A3 = json.load(open(tmp)) if os.path.getsize(tmp) else None
os.unlink(tmp)
check("session 3: A (G4 forced off) ran in the forked child", A3 is not None)
if A3 is None:
    sys.exit(1)
B3 = run3(r, False)
bad, tot = [], 0
for sa, sb in zip(A3, B3):
    fa, fb = sa["act"] + sa["after"], sb["act"] + sb["after"]
    if len(fa) != len(fb):
        bad.append((sa["label"], "frame count", len(fa), len(fb)))
        continue
    for i, (x, y) in enumerate(zip(fa, fb)):
        tot += 1
        if (x[1], x[2]) != (y[1], y[2]):
            bad.append((sa["label"], i, x[0], y[0]))
check(f"session 3 glass identity: {tot} frames, both LTDC layers equal, G4 on vs forced off (span-2 words + "
      f"{', + '.join(f'{o:#x}' for o in SPAN2)}, span-1 word + {SPAN1[0]:#x}, a note's + 0x32 and box y / w / h, "
      f"redraw requests)", not bad and len(A3) == len(B3) and tot > 120, bad[:8])
check("session 3: the note written is one shown note widget (vtable 0x080f139c), the same for every write and undo",
      len(NOTE3) == 2 * (1 + len(NOTE_BOX)) and len(set(NOTE3)) == 1 and NOTE3[0][0] and NOTE3[0][1] == NOTE_VT,
      [(hex(c), hex(v)) for c, v in sorted(set(NOTE3))])
vac = []
for k in range(1, len(A3)):
    if A3[k]["kind"] == "edit":
        before = (A3[k - 1]["after"] or A3[k - 1]["act"])[-1]
        first = (A3[k]["act"] + A3[k]["after"])[0]
        if (before[1], before[2]) == (first[1], first[2]):
            vac.append(A3[k]["label"])
check("session 3: each write that raises no flag (span-2 / span-1 words, a note's + 0x32 and box) changes A's glass "
      "(the full draw reads it)", not vac and sum(a["kind"] == "edit" for a in A3) == N_EDIT3, vac)
anot = [(sa["label"], "".join(f[0] for f in sa["after"])) for sa in A3 if not all("F" in f[0] for f in sa["after"])]
check("session 3 A: a full pass every frame on the roll", not anot, anot[:4])
st = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B3 if sb["kind"] == "steady"]
check("session 3 B: steady frames have no full pass", all("F" not in p[1:] for _, p in st), st)
ed = [(sb["label"], [f[0] for f in sb["act"] + sb["after"]]) for sb in B3 if sb["kind"] == "edit"]
check("session 3 B: every write with no flag raised (span-2 / span-1 words, a note's + 0x32 and box y / w / h) gets "
      "a full pass on the frame after it", len(ed) == N_EDIT3 and all(p and "F" in p[0] for _, p in ed),
      [(lab, p) for lab, p in ed if not (p and "F" in p[0])] or len(ed))
rq = [(sb["label"], [f[0] for f in sb["act"] + sb["after"]]) for sb in B3 if sb["kind"] == "req"]
check("session 3 B: a redraw request raised between frames (captured by the view tick) gets a full pass on the frame "
      "after it, as stock", len(rq) == 2 and all(p and "F" in p[0] for _, p in rq), rq)

# ================================================================================ 7. the roll not ticked on the last frame:
# stepmod_frame hands g4_cur (0 unless the roll's tick stored a signature since) to g4_prev, so the first roll frame
# after a frame without the roll's tick is a full pass whatever the signature. Every real way back to the roll (a screen
# switch) also raises the roll's request (+ 0xa938), the GUI holder's (+ 0x38 / + 0x39) and the note widgets' own, which
# would hide a missing reset; a GUI frame whose compose does not reach the roll and raises nothing is modelled by the
# frame hook alone (stepmod_frame(gui), as padcol_clut_b2 calls it once a GUI frame) between two frames.
STEPMOD_FRAME = r.e.sym["stepmod_frame"]


def hook_alone(r):
    """a GUI frame without the roll's tick and without any request: the frame hook alone"""
    r.u.tcall(STEPMOD_FRAME, r.u.gui)


def session4(r):
    u = r.u
    s = [("enter PADS seq1 (session 4)", lambda: u.open_roll(0, 0), 4, ""), ("PADS seq1 steady (session 4)", None, 6,
                                                                              "steady")]
    for k in range(2):
        s += [(f"another screen, one frame ({k + 1})", lambda: u.tcall(0x0809EAEC, APP, 2, 0, 0), 1, ""),
              (f"back to the roll ({k + 1})", lambda: u.tcall(0x0809EAEC, APP, 0x12, 0, 0), 4, "back"),
              (f"steady after the return ({k + 1})", None, 4, "steady"),
              (f"a frame without the roll's tick, no request ({k + 1})", lambda: hook_alone(r), 4, "alone"),
              (f"steady after it ({k + 1})", None, 4, "steady")]
    return s


def run4(r, force):
    r.force = force
    out = []
    for lab, act, n, kind in session4(r):
        r.log = []
        if act:
            act()
        k0 = len(r.log)
        r.frames(n)
        out.append(dict(label=lab, kind=kind, act=r.log[:k0], after=r.log[k0:]))
    return out


r.force = False
r.log = []
fd, tmp = tempfile.mkstemp(suffix=".json")
os.close(fd)
pid = os.fork()
if pid == 0:
    try:
        json.dump(run4(r, True), open(tmp, "w"))
    finally:
        os._exit(0)
os.waitpid(pid, 0)
A4 = json.load(open(tmp)) if os.path.getsize(tmp) else None
os.unlink(tmp)
check("session 4: A (G4 forced off) ran in the forked child", A4 is not None)
if A4 is None:
    sys.exit(1)
B4 = run4(r, False)
bad, tot = [], 0
for sa, sb in zip(A4, B4):
    fa, fb = sa["act"] + sa["after"], sb["act"] + sb["after"]
    if len(fa) != len(fb):
        bad.append((sa["label"], "frame count", len(fa), len(fb)))
        continue
    for i, (x, y) in enumerate(zip(fa, fb)):
        tot += 1
        if (x[1], x[2]) != (y[1], y[2]):
            bad.append((sa["label"], i, x[0], y[0]))
check(f"session 4 glass identity: {tot} frames, both LTDC layers equal, G4 on vs forced off (one frame on another "
      f"screen and back; the frame hook alone)", not bad and len(A4) == len(B4) and tot > 40, bad[:8])
vac = []
for k in range(1, len(A4)):
    if A4[k]["kind"] == "back":
        before = (A4[k - 1]["after"] or A4[k - 1]["act"])[-1]
        first = (A4[k]["act"] + A4[k]["after"])[0]
        if before[1] == first[1] or "F" not in first[0]:
            vac.append((A4[k]["label"], before[0], first[0]))
check("session 4: each return to the roll changes A's layer 0 with a full pass (the other screen was shown)", not vac, vac)
anot = [(sa["label"], "".join(f[0] for f in sa["after"])) for sa in A4 if not sa["label"].startswith("another")
        and not all("F" in f[0] for f in sa["after"])]
check("session 4 A: a full pass every frame on the roll", not anot, anot[:4])
st = [(sb["label"], "".join(f[0] for f in sb["act"] + sb["after"])) for sb in B4 if sb["kind"] == "steady"]
check("session 4 B: steady frames have no full pass", all("F" not in p[1:] for _, p in st), st)
for kind, what in (("back", "back from another screen"), ("alone", "after a frame without the roll's tick and "
                                                                     "without any request")):
    bk = [(sb["label"], [f[0] for f in sb["act"] + sb["after"]]) for sb in B4 if sb["kind"] == kind]
    check(f"session 4 B: the first roll frame {what} is a full pass", len(bk) == 2 and all(p and "F" in p[0]
                                                                                           for _, p in bk), bk)

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
