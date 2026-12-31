"""EUCLID sequences (CYBER2.5: euclid.c, euclid.h, stepmod.c's hand-over, the flag 0x195 in bank 1: name.c,
padcolour.c seq_defaults, j3_xml.c).

Real firmware runs for (fwrig.Sim: a real boot, the GUI / audio / disk tasks; test_stepmod.py's Unit rig): the registry,
the stores' defaults, the Piano Roll screen opened by set_screen, the header's mode button and its list popup pressed and
picked through stock's own button handlers (FUN_080a3834 / FUN_080a3898), the app's set of 0xb7 (class switch, stock's
UNDO backup, seqmode.c), the grid's UNDO FUN_080988d4, the send to the engine FUN_080985a0, the knobs (message 0x32) and
the roll's touch / tick / draw slots through the vtable copies, EDIT's Copy Seq / Paste Seq through the view's notify
slot, the project save (savexml) and load (stock's loader), the GUI holder's draw into an L8 surface (the DMA2D at
register level) for the header's pixels, real audio blocks with 16 sample pads and a sequence playing (note-ons at
FUN_0805cef4, as test_seqcost.py).
Checked:
- the engine (bank 2, called under Unicorn) against the proved model host/euclid_model.py: E(k, n) for every n <= 256
  and k <= n (33,152 pairs), the type list of 71 step counts entry by entry, 3,000 random detections / top-right
  detents (the research's cross checks, cross.py);
- the flag: registered (0..2, "euclid"), in all four layers of every sequence store at 0;
- the list: PADS, KEYS, EUCLID, MOD in 2.5's 4-entry column (rects and pixels, bar the third label) and MIDI on the
  first row to its right with bank 2 (the registry keeps its 4 names for the Seq tab and the header), the highlight
  follows (mode, flag), MIDI picked and highlighted from the fifth button; PADS -> EUCLID -> PADS keeps every event byte; KEYS -> EUCLID clears into UNDO and
  UNDO gives KEYS back; EUCLID -> KEYS / MOD clears the flag after the switch's backup (UNDO gives EUCLID back);
- the header: "EUCLID" whole (every glyph pixel inside its button, none on a gap), Edit's text whole, Event hidden;
  PADS / KEYS / MIDI / MOD headers pixel for pixel the 2.5 build's (digests taken from the base build, this script),
  also after a EUCLID sequence was shown, and after leaving EUCLID for MOD / KEYS / MIDI by the list or by a page
  change into another cell's roll (header band and EDIT's labels); EDIT's Fold Scale reads Circle On / Off and toggles
  the saved value 1 <-> 2; picking EUCLID again on a Circle Off sequence keeps 2;
- the knobs: TR steps through the model's list (events = a roll tap's, byte for byte), TL / BR clamp / wrap, BL n
  detents = no change at all (every byte of the list), the type rewrite keeps a kept step's edited event; the first
  TR / BL detent of a run snapshots the cell: the grid's UNDO gives the ring back (a BL turn after a TR run in the
  same visit: only the BL turn undone); capacity: all or nothing at 511
  events, FULL;
- touch: a dot (eu_hit's answer 1) toggles it and makes its ring current, the "Step N" line (2) toggles the cursor's
  step, nothing else (0, move, up) changes anything;
- the roll draws only on a change: 0 draws in idle frames, 1 when the playhead moves a step; the scene (rings, colours,
  current, cursor, playhead, texts); clipboard (Copy Seq / Paste Seq) carries the flag; save / load round trip
  (euclid="1" / "2", nothing for a non-EUCLID sequence), the loaded sequences open as EUCLID with their Circle
  value, also on a fresh boot;
- SOUND: a sequence made with the EUCLID knobs and the same events as a plain PADS sequence give byte-identical audio
  out and note-ons over 48 real blocks, with bank 2 and without it;
- bank 2 erased: stock's 3-entry list, stock's vtables, the flag still loads and saves;
- costs: an idle EUCLID frame's GUI instructions, a full scene build at n = 16 with 16 rings, a TR detent.
NOT run here: the glass; the renderer's pixels (test_euclid_draw.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_SP)

import fwrig
from emu import Emu

sys.path.insert(0, "host")
import euclid_model as M  # noqa: E402

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
P_EU, P_MODE = 0x195, 0xB7
PADS, KEYS, MIDI, MOD = 0, 1, 2, 3
# the header band (y 20..57 top-down: the buttons) of the Piano Roll screen in the 2.5 build (base), this script's
# scenes; sha1 of the 320 x 38 bytes of the full pass
BASE_HDR = {"PADS": "cc3ece72e99e8f13", "PADS-KEYS-PADS": "9cd2ca42aa4c6c8a", "KEYS": "0dcf0dfdd2b719a1",
            "MIDI": "902dde1454ec8695", "MOD": "583ca6beaeb44496", "PADS after": "539595e516f17f63",   # 2.5 (base), 12-23
            # leaving EUCLID (2.5: leaving PADS) for MOD / KEYS / MIDI by the list (->) and by a page change (|): the
            # header band, and EDIT's labels (sha1 of "|".join: Fold Scale, not Circle On); 2.5 (base), 12-23
            "EUCLID->MOD": "c26928c3e39e709b", "EUCLID->MOD EDIT": "ea03dc678251fbd0",
            "EUCLID->KEYS": "84e3d9f0f7d64ed8", "EUCLID->KEYS EDIT": "ea03dc678251fbd0",
            "EUCLID->MIDI": "2a7c577f243610fb", "EUCLID->MIDI EDIT": "ea03dc678251fbd0",
            "EUCLID|MOD": "2f229f59d0a04af2", "EUCLID|MOD EDIT": "ea03dc678251fbd0",
            "EUCLID|KEYS": "7a2454ae98008632", "EUCLID|KEYS EDIT": "ea03dc678251fbd0",
            "EUCLID|MIDI": "8045720564beb78e", "EUCLID|MIDI EDIT": "ea03dc678251fbd0"}
# the open list (PADS, KEYS, MIDI, MOD there) in the same scene on the 2.5 build, rows 58..239 with the MIDI button's area
# and the third row masked (popmask); its rects there: x 78 w 160, rows h 40 at y 138 / 94 / 50 / 6 (base, 12-23)
BASE_POP = "409b87b8338f2e71"
DIGESTS = os.environ.get("EU_DIGESTS") == "1"        # print this build's header digests and stop (run on the base)

# ====================================================================================== 1. the engine against the model
e = Emu(IMG, "out/cave.elf")
if DIGESTS:
    e.sym = {}
have_engine = "eu_euclid" in e.sym
check("the engine is in this build (bank 2: eu_euclid, eu_list_build, eu_entry, eu_turn)", have_engine)
OUT, LST, ROW, ENT = 0x24070000, 0x24070100, 0x24070200, 0x24070300


def words(v):
    return struct.pack("<8I", *[(v >> (32 * i)) & 0xFFFFFFFF for i in range(8)])


def unwords(b):
    return sum(x << (32 * i) for i, x in enumerate(struct.unpack("<8I", b)))


if have_engine:
    bad = []
    for n in range(1, 257):
        for k in range(0, n + 1):
            e.call("eu_euclid", k, n, OUT, count=5_000_000)
            if unwords(e.uc.mem_read(OUT, 32)) != M.euclid(k, n):
                bad.append((k, n))
    check("E(k, n) == the model for every n <= 256, k <= n (33,152 pairs)", not bad, bad[:5])
    names = [label for label, _ in M.NAMED]
    bad = []
    for n in list(range(1, 65)) + [72, 96, 128, 144, 192, 240, 256]:
        e.call("eu_list_build", n, LST, count=20_000_000)
        cnt = e.r16(LST + 2) if hasattr(e, "r16") else struct.unpack("<H", e.uc.mem_read(LST + 2, 2))[0]
        want = M.type_list(n)
        got = []
        for i in range(cnt):
            e.call("eu_entry", LST, i, ENT, count=5_000_000)
            k, named, label = struct.unpack("<Hhh", e.uc.mem_read(ENT, 6))
            got.append((k, named, label, unwords(e.uc.mem_read(ENT + 8, 32))))
        exp = []
        for label, k, b in want:
            if label == "OFF":
                exp.append((0, -1, -1, 0))
            elif label.startswith("E("):
                nm = label.split(" ", 1)[1].split("/")[0] if " " in label else None
                exp.append((k, -1, names.index(nm) if nm else -1, b))
            else:
                exp.append((k, names.index(label), -1, b))
        if got != exp:
            bad.append(n)
    check("the type list of 71 step counts, entry by entry (hits, name, merged name, pattern) == the model", not bad, bad)
    rng = random.Random(7)
    bad, cases = [], 0
    for t in range(3000):
        n = rng.choice([1, 2, 3, 5, 8, 12, 16, 24, 32, 48, 64, 100, 128, 256])
        tl = M.type_list(n)
        if rng.random() < 0.6:
            i = rng.randrange(len(tl))
            row = M.rot(tl[i][2], n, rng.randrange(n))
        else:
            row = sum(1 << s for s in range(n) if rng.random() < rng.random())
        hint = rng.choice([-1, rng.randrange(n)])
        d = rng.choice([1, -1])
        e.call("eu_list_build", n, LST, count=20_000_000)
        e.uc.mem_write(ROW, words(row))
        # eu_turn(L, row, d, hint, out, idx, rot): args 5..7 on the stack
        from emu import STACK
        e.uc.mem_write(STACK, struct.pack("<III", OUT, OUT + 0x40, OUT + 0x44))
        e.call("eu_turn", LST, ROW, d & 0xFFFFFFFF, hint & 0xFFFFFFFF, count=50_000_000)
        b, ti, tr = M.turn_type(row, n, d, None if hint < 0 else hint, tl)
        got = (unwords(e.uc.mem_read(OUT, 32)),) + struct.unpack("<II", e.uc.mem_read(OUT + 0x40, 8))
        cases += 1
        if got != (b, ti, tr):
            bad.append((n, d, hint, hex(row)))
    check(f"{cases} random top-right detents (detection, CUSTOM snap, clamp; hints) == the model", not bad, bad[:3])

# ====================================================================================== the Unit rig (test_stepmod.py's)
src = open("tests/stepmod/test_stepmod.py").read()
src = src[:src.index("# ======================================================================================= bank 2 live")]
g = {"__name__": "test_euclid_rig", "__file__": __file__}
exec(compile(src, "test_stepmod_head", "exec"), g)
Unit, APP, SCRATCH, TAG_REF, TAG_MSG = g["Unit"], g["APP"], g["SCRATCH"], g["TAG_REF"], g["TAG_MSG"]
W, H, DMA2D, RAM = 320, 240, 0x52001000, 0x74000000
SURF, DC, BUF = RAM, RAM + 0x100, RAM + 0x1000
SCENE = struct.Struct("<HHhBBB3xh")   # n, cursor, play, cur, circles, full, rot (then 16 rings of 36 bytes at + 16)


class EU(Unit):
    def __init__(self, b2live):
        super().__init__(b2live)
        uc = self.uc
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        uc.mem_map(RAM, 0x20000)
        self.scenes, self.hit = [], None
        if "eu_draw" in self.e.sym:
            uc.hook_add(UC_HOOK_CODE, self._draw_hook, begin=self.e.sym["eu_draw"] & ~1, end=self.e.sym["eu_draw"] & ~1)
            uc.hook_add(UC_HOOK_CODE, self._hit_hook, begin=self.e.sym["eu_hit"] & ~1, end=self.e.sym["eu_hit"] & ~1)
        if b2live:
            self.order(0)

    def order(self, top):
        """2.8's Tools > Main "Clips Order" (0x196): the header's icon shows the cell's place in it. This script runs in
        Bottom to top, 2.5's screens (its digests); Top to bottom has its check below. Nothing on a build without it"""
        if "gord_change" in self.e.sym:
            self.tcall(0x08093ECC, APP + 0x8C90, 0x196, top)
            self.steps(2)

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]  # noqa: E731
        if (value >> 16) & 7 == 3:
            nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
            pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def _draw_hook(self, uc, a, sz, d):
        self.scenes.append(bytes(uc.mem_read(uc.reg_read(UC_ARM_REG_R0), 648)))

    def _hit_hook(self, uc, a, sz, d):
        if self.hit is None:
            return
        r, pad, step = self.hit                              # eu_hit(scene, x, y, int *pad, int *step): r3, [sp]
        pp = uc.reg_read(UC_ARM_REG_R3)
        ps = struct.unpack("<I", uc.mem_read(uc.reg_read(UC_ARM_REG_SP), 4))[0]
        uc.mem_write(pp, struct.pack("<i", pad))
        uc.mem_write(ps, struct.pack("<i", step))
        uc.reg_write(UC_ARM_REG_R0, r)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR) | 1)

    def frame(self, full=1, partial=0):
        uc = self.uc
        uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, 5, 1, 1))
        uc.mem_write(BUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        assert self.s.call(0x080AB5B8, self.gui + 0x280, DC)[0], self.s.b.crashes
        return bytes(uc.mem_read(BUF, W * H))

    def hdr(self):
        return hashlib.sha1(self.frame()[20 * W:58 * W]).hexdigest()[:16]

    def press(self, btn):
        self.uc.mem_write(SCRATCH + 0x800, bytes(0x40))
        self.tcall(0x080A3834, btn, SCRATCH + 0x800, 0)
        self.steps(2)
        self.tcall(0x080A3898, btn, SCRATCH + 0x800, 0)
        self.steps(2)

    def popup(self):
        p = self.pv + 0xE2D0
        return [(self.e.cstr(p + 0x34 + i * 0xA0 + 0x65), self.e.r8(p + 0x34 + i * 0xA0 + 0x96))
                for i in range(self.e.r32(p + 0x12F4))]

    def pick(self, i, shot=False):
        self.press(self.pv + 0xE230)
        items = self.popup()
        if shot:                                  # the open list as drawn (both passes), and its buttons' rects
            self.steps(3)
            p = self.pv + 0xE2D0
            self.shot = (self.frame(1, 1), [struct.unpack("<iiii", self.uc.mem_read(p + 0x34 + k * 0xA0 + 4, 16))
                                            for k in range(len(items))])
        self.press(self.pv + 0xE2D0 + 0x34 + i * 0xA0)
        self.steps(4)
        return items

    def pick_name(self, name):
        """the header list's entry by its label (the same scene on the 2.5 build, whose list has no EUCLID)"""
        self.press(self.pv + 0xE230)
        names = [t_ for t_, _ in self.popup()]
        self.press(self.pv + 0xE2D0 + 0x34 + names.index(name) * 0xA0)
        self.steps(4)
        return names

    def edit_labels(self):
        """EDIT's menu opened, its buttons' labels, closed again"""
        self.press(self.pv + 0xB8BC)
        m = self.pv + 0xBC10
        labs = [self.e.cstr(m + 0x34 + i * 0xA0 + 0x65) for i in range(self.e.r32(m + 0x12F4))]
        self.press(self.pv + 0xB8BC)
        return labs

    def flag(self, row, col):
        return self.get(row, col, P_EU)

    def setflag(self, row, col, v):
        """the flag written into the store, then the cell sent to the engine, as a load / paste / UNDO does"""
        self.s.setting(self.store(row, col), P_EU, v)
        self.tcall(0x080985A0, APP, self.ref(row, col), 0)
        self.steps(1)

    def raw(self, row, col, layer=0):
        lst = self.store(row, col, layer) + 0x18
        pool = self.e.r32(self.e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
        return [bytes(self.uc.mem_read(pool + 0x18 * (self.e.r16((self.e.r32(lst) & 0xFFFFFFFF) + 2 * k) & 0x3FFF), 0x18))
                for k in range(self.e.r32(lst + 4))]

    def rows(self, row, col, n, unit, layer=0):
        """pad -> bitmap of steps, as the PADS roll reads events (type 1, byte 3 bit 0, pitch 0, pad = byte 2)"""
        out = {}
        for ev in self.raw(row, col, layer):
            t, c, sub, start, ln, i, pitch, vel, x = struct.unpack("<BBHIIIHHI", ev)
            if t == 1 and sub & 0x100 and pitch == 0 and start < n * unit:
                out[sub & 0xFF] = out.get(sub & 0xFF, 0) | 1 << (start // unit)
        return out

    def notify(self, typ, ident):
        self.uc.mem_write(SCRATCH + 0x6C0, struct.pack("<HHIHHII", typ, 0, TAG_MSG, 0, 0, ident, 0) + bytes(8))
        self.tcall(self.vslot(self.pv, 12), self.pv, SCRATCH + 0x6C0)
        self.steps(2)

    def scene(self, b):
        n, cursor, play, cur, circles, full, rot = SCENE.unpack_from(b, 0)
        rings = []
        for p in range(16):
            o = 16 + 36 * p
            hit = unwords(b[o:o + 32])
            colour, shown, pad = b[o + 32], b[o + 33], b[o + 34]
            rings.append((hit, colour, shown, pad))
        txt = lambda o, n_: b[o:o + n_].split(b"\0")[0].decode()  # noqa: E731
        return dict(n=n, cursor=cursor, play=play, cur=cur, circles=circles, full=full, rot=rot, rings=rings,
                    name=txt(592, 16), type=txt(608, 24), len=txt(632, 16))


def popmask(img):
    b = bytearray(img[58 * W:240 * W])
    for y in range(58, 240):
        for x in range(320):
            if "gord_change" in e.sym and 242 <= x <= 318 and 106 <= y <= 145:
                b[(y - 58) * W + x] = 2          # 2.8's SAVE, checked on its own: the background BASE_POP has there
            if (242 <= x <= 318 and 62 <= y <= 101) or (78 <= x <= 237 and 150 <= y <= 189):
                b[(y - 58) * W + x] = 0
    return hashlib.sha1(bytes(b)).hexdigest()[:16]


def tap(pad, step, unit, ident):
    return struct.pack("<BBHIIIHHI", 1, 0, 0x100 | pad, step * unit, unit, ident, 0, 0, 0)


# ====================================================================================== 2. bank 2 live
u = EU(True)
e = u.e
reg = (e.r32(0x2401F4FC) & 0xFFFFFFFF) + P_EU * 0x1C
xml_name = None
for off in range(0, 0x1C, 4):
    p = e.r32(reg + off) & 0xFFFFFFFF
    if 0x08000000 <= p < 0x08200000 and e.cstr(p) == "euclid":
        xml_name = off
check("setting 0x195's registry entry carries the xml name \"euclid\"", e.r16(reg) == P_EU and xml_name is not None,
      (hex(e.r16(reg)), xml_name))
check("every sequence store (16 cells x 4 layers) holds 0x195 = 0 (seq_defaults)",
      all(u.get(r, c, P_EU, l) == 0 for r in range(4) for c in range(4) for l in range(4))
      and e.r32(u.store(0, 0) + 4) and P_EU in [e.r16((e.r32(u.store(0, 0) + 4) & 0xFFFFFFFF) + 8 * i)
                                                for i in range(e.r16(u.store(0, 0) + 0xA))])
regm = (e.r32(0x2401F4FC) & 0xFFFFFFFF) + P_MODE * 0x1C

# --- the list, PADS <-> EUCLID
UNIT = 960
u.add(0, 0, [])
for p, steps in ((0, (0, 4, 8, 12)), (3, (2, 6))):
    for s in steps:
        u.uc.mem_write(SCRATCH + 0x640, tap(p, s, UNIT, 0))
        u.tcall(0x08063B38, u.store(0, 0) + 0x18, SCRATCH + 0x640)
        u.tcall(0x08063C58, u.store(0, 0) + 0x18, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.steps(2)
before = u.raw(0, 0)
# the header scenes, in the same order on the base build (EU_DIGESTS=1) and here
u.open_roll(0, 0)
HD, TOP = {}, {}


def header(unit, name):
    """a scene's header, and (2.8) the same scene's in Clips Order = Top to bottom"""
    HD[name] = unit.hdr()
    unit.order(1)
    TOP[name] = unit.hdr()
    unit.order(0)


header(u, "PADS")
u.pick(1, shot=True)                                          # the open list, as the base shows it in the same scene
POP = u.shot
u.pick(0)
header(u, "PADS-KEYS-PADS")
for name, (r, c, mode) in (("KEYS", (1, 0, KEYS)), ("MIDI", (1, 1, MIDI)), ("MOD", (1, 2, MOD))):
    u.switch(r, c, mode)
    u.open_roll(r, c)
    header(u, name)
u.setflag(2, 3, 1)                                            # EUCLID here; nothing on the base (no such setting)
u.open_roll(2, 3)
u.open_roll(1, 3)
header(u, "PADS after")
# leaving EUCLID for MOD / KEYS / MIDI: by the list on the same cell, and by a page change straight into another cell's
# roll; the header band and EDIT's labels (2.5: the same scenes from PADS, which has no EUCLID entry). On a unit of its
# own, so the scenes above and below keep their state.
lab_h = lambda labs: hashlib.sha1("|".join(labs).encode()).hexdigest()[:16]  # noqa: E731
w = EU(True)
for r, c, mode in ((1, 0, KEYS), (1, 1, MIDI), (1, 2, MOD)):
    w.switch(r, c, mode)
for tgt in ("MOD", "KEYS", "MIDI"):
    w.open_roll(2, 2)
    if "EUCLID" in w.pick_name("PADS"):
        w.pick_name("EUCLID")
    w.pick_name(tgt)
    header(w, f"EUCLID->{tgt}")
    HD[f"EUCLID->{tgt} EDIT"] = lab_h(w.edit_labels())
    w.pick_name("PADS")
for tgt, (r, c) in (("MOD", (1, 2)), ("KEYS", (1, 0)), ("MIDI", (1, 1))):
    w.open_roll(2, 2)
    eu_here = "EUCLID" in w.pick_name("PADS")
    if eu_here:
        w.pick_name("EUCLID")
    w.open_roll(r, c)
    header(w, f"EUCLID|{tgt}")
    HD[f"EUCLID|{tgt} EDIT"] = lab_h(w.edit_labels())
    if eu_here:
        w.open_roll(2, 2)
        w.pick_name("PADS")
del w
if DIGESTS:
    print(",".join(f'"{k}": "{v}"' for k, v in HD.items()), "POPUP", popmask(POP[0]), POP[1])
    sys.exit(0)
for k, v in HD.items():
    check(f"{k}: the Piano Roll header's pixels == 2.5's ({BASE_HDR[k]})", v == BASE_HDR[k], v)
# 2.8, Clips Order = Top to bottom: the header's icon shows the place the cell has on the grid then, nothing else moves.
# The MOD cells (1, 2) and (2, 2) are each other's mirror: their two headers (2.5's digests above) change places, no more
check("Clips Order = Top to bottom, the same scenes: the MOD cells (1, 2) and (2, 2) show each other's 2.5 header (the "
      "icon turned, every other pixel the same); each other scene's icon moves too",
      TOP["MOD"] == BASE_HDR["EUCLID->MOD"] and TOP["EUCLID->MOD"] == BASE_HDR["MOD"] and all(TOP[k] != HD[k] for k in TOP), TOP)
u.switch(0, 0, PADS)
u.clear(0, 0)
for p, steps in ((0, (0, 4, 8, 12)), (3, (2, 6))):
    for s_ in steps:
        u.uc.mem_write(SCRATCH + 0x640, tap(p, s_, UNIT, 0))
        u.tcall(0x08063B38, u.store(0, 0) + 0x18, SCRATCH + 0x640)
        u.tcall(0x08063C58, u.store(0, 0) + 0x18, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.steps(2)
before = u.raw(0, 0)
u.open_roll(0, 0)
items = u.pick(2)
check("the header's list (owner's order): PADS, KEYS, EUCLID, MOD, MIDI; PADS highlighted on a PADS sequence",
      items == [("PADS", 1), ("KEYS", 0), ("EUCLID", 0), ("MOD", 0), ("MIDI", 0)], items)
# 2.5's 4-entry list (PADS, KEYS, MIDI, MOD), measured on the base build: x 78 w 160, rows h 40 at y 138 / 94 / 50 / 6
# (popup coordinates, y up; screen rows 62..101 / 106..145 / 150..189 / 194..233)
pop_img, rects = POP
if os.environ.get("EU_SHOT"):                                 # the open list, raw L8 (for a look)
    open(os.environ["EU_SHOT"], "wb").write(pop_img)
check("the list's layout: column 1 = 2.5's 4-entry rects exactly; MIDI on row 1 right of it with stock's 4 px gap, "
      "x 242..318, as tall as row 1", rects == [(78, 138, 160, 40), (78, 94, 160, 40), (78, 50, 160, 40), (78, 6, 160, 40),
                                               (242, 138, 77, 40)], rects)



# the open list's pixels (rows 58..239), same scene, on the 2.5 build with the MIDI button's area and the third row
# masked: BASE_POP (EU_DIGESTS=1 on the base); the base's pixels in the MIDI area are all background (2)
check("the open list's pixels == 2.5's 4-entry list except the MIDI button and the third row's label (EUCLID for MIDI)",
      popmask(pop_img) == BASE_POP, popmask(pop_img))
check("the MIDI button is drawn (its box is not background only)",
      len({pop_img[y * W + x] for y in range(62, 102) for x in range(242, 319)}) > 1)
if "gord_change" in e.sym:                                    # 2.8
    p_ = u.pv + 0xE2D0 + 0x34 + 5 * 0xA0
    row = lambda y0, y1: {pop_img[y * W + x] for y in range(y0, y1) for x in range(242, 319)}
    check("SAVE under MIDI (2.8): the same size, one row lower, drawn in MIDI's colours, and not one of the list's modes",
          e.cstr(p_ + 0x65) == "SAVE" and struct.unpack("<iiii", u.uc.mem_read(p_ + 4, 16)) == (242, 94, 77, 40)
          and len(row(106, 146)) > 1 and row(106, 146) <= row(62, 102) | {2} and len(items) == 5,
          (e.cstr(p_ + 0x65), struct.unpack("<iiii", u.uc.mem_read(p_ + 4, 16)), row(106, 146), row(62, 102)))
check("the registry keeps 4 names (the Seq tab and the header read it by value): PADS, KEYS, MIDI, MOD",
      e.r32(regm + 12) == 4 and [e.cstr(e.r32((e.r32(regm + 8) & 0xFFFFFFFF) + 4 * i) & 0xFFFFFFFF) for i in range(4)]
      == ["PADS", "KEYS", "MIDI", "MOD"])
check("EUCLID picked on a PADS sequence: mode 0 (PADS) + flag 1, every event byte kept (no clear, no UNDO backup)",
      u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1 and u.raw(0, 0) == before, (u.get(0, 0, P_MODE), u.flag(0, 0)))
box = lambda off: struct.unpack("<iiii", u.uc.mem_read(u.pv + off + 4, 16))  # noqa: E731
lab = lambda off: e.cstr(u.pv + off + 0x65)  # noqa: E731
check("EUCLID header: \"EUCLID\" on the mode button (78, w 73), Edit at 152 w 51 (right edge 202 kept), Event hidden",
      lab(0xE230) == "EUCLID" and box(0xE230)[0::2] == (78, 73) and box(0xB8BC)[0::2] == (152, 51)
      and lab(0xB8BC) == "Edit" and e.r8(u.pv + 0xB81C + 0x30) == 1, (lab(0xE230), box(0xE230), box(0xB8BC)))
img = u.frame()


def ink(img, x0, x1):
    return sum(1 for y in range(20, 58) for x in range(x0, x1 + 1) if img[y * W + x] in (3, 15))   # text (15: picked)


glyphs, edit_ink = ink(img, 78, 150), ink(img, 152, 202)
check("\"EUCLID\" whole: its 344 glyph pixels inside 78..150 (as in a 120 px button), none on the gaps 77 / 151; "
      "Edit's 220 inside 152..202", glyphs == 344 and ink(img, 77, 77) == 0 and ink(img, 151, 151) == 0 and edit_ink == 220,
      (glyphs, ink(img, 77, 77), ink(img, 151, 151), edit_ink))
items = u.pick(0)
check("the list highlights EUCLID on a EUCLID sequence", items[2] == ("EUCLID", 1) and items[0][1] == 0, items)
check("PADS picked on EUCLID: flag 0, every event byte kept, header back: PADS, (78, 62), Edit (141, 62), Event shown",
      u.flag(0, 0) == 0 and u.get(0, 0, P_MODE) == PADS and u.raw(0, 0) == before and lab(0xE230) == "PADS"
      and box(0xE230)[0::2] == (78, 62) and box(0xB8BC)[0::2] == (141, 62) and e.r8(u.pv + 0xB81C + 0x30) == 0,
      (u.flag(0, 0), lab(0xE230), box(0xE230), box(0xB8BC)))
hdr_after_eu = u.hdr()
check("PADS -> EUCLID -> PADS: the header pixels == PADS -> KEYS -> PADS's (nothing of EUCLID's header left)",
      hdr_after_eu == HD["PADS-KEYS-PADS"], (hdr_after_eu, HD["PADS-KEYS-PADS"]))
u.setflag(0, 0, 1)

# --- class switches, UNDO
u.switch(2, 0, KEYS)
u.add(2, 0, [(0, 960, 60), (1920, 960, 64)])
keys = u.raw(2, 0)
u.open_roll(2, 0)
u.pick(2)
check("KEYS -> EUCLID: stock's class switch clears the notes, then the flag (1), mode PADS",
      u.raw(2, 0) == [] and u.get(2, 0, P_MODE) == PADS and u.flag(2, 0) == 1, (u.get(2, 0, P_MODE), u.flag(2, 0)))
u.tcall(0x080988D4, APP)
u.steps(4)
check("...the grid's UNDO: KEYS with its notes, flag 0 (the backup was taken before the flag)",
      u.get(2, 0, P_MODE) == KEYS and u.raw(2, 0) == keys and u.flag(2, 0) == 0, (u.get(2, 0, P_MODE), u.flag(2, 0)))
u.open_roll(0, 0)
eu_ev = u.raw(0, 0)
u.pick(1)
check("EUCLID -> KEYS: the PADS events cleared (stock), the flag cleared after the backup",
      u.get(0, 0, P_MODE) == KEYS and u.flag(0, 0) == 0 and u.raw(0, 0) == [], (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.tcall(0x080988D4, APP)
u.steps(4)
check("...UNDO: EUCLID again (mode 0, flag 1) with every event byte",
      u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1 and u.raw(0, 0) == eu_ev, (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.open_roll(0, 0)
u.pick(3)
check("EUCLID -> MOD: mode 3, flag 0, the MOD bit set", u.get(0, 0, P_MODE) == MOD and u.flag(0, 0) == 0
      and u.mask() & 1, (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.pick(2)
check("MOD -> EUCLID: mode 0, flag 1, MOD bit cleared, the EUCLID steps back (seqmode.c, as MOD -> PADS)",
      u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1 and not u.mask() & 1 and u.raw(0, 0) == eu_ev,
      (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.tcall(0x080988D4, APP)
u.steps(4)
u.open_roll(0, 0)
check("...UNDO: EUCLID with its steps (the buffer still holds what EUCLID -> MOD cleared, as PADS -> MOD -> PADS)",
      u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1 and u.raw(0, 0) == eu_ev)
u.open_roll(0, 0)
u.pick(4)
check("EUCLID -> MIDI (the fifth button, column 2): mode 2, flag 0", u.get(0, 0, P_MODE) == MIDI and u.flag(0, 0) == 0,
      (u.get(0, 0, P_MODE), u.flag(0, 0)))
items = u.pick(2)
check("the list highlights MIDI (the fifth button) on a MIDI sequence, nothing else",
      [h for _, h in items] == [0, 0, 0, 0, 1] and items[4][0] == "MIDI", items)
check("MIDI -> EUCLID: mode 0, flag 1", u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1,
      (u.get(0, 0, P_MODE), u.flag(0, 0)))
u.tcall(0x08093ECC, u.store(0, 0), P_MODE, PADS)
u.tcall(0x08093ECC, u.store(0, 0), P_EU, 1)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
for lay in range(4):
    u.tcall(0x08063CC0, u.store(0, 0, lay) + 0x18)
    u.tcall(0x080985A0, APP, u.ref(0, 0), lay)
u.steps(2)
u.open_roll(0, 0)
check("a cell set up EUCLID and empty", u.get(0, 0, P_MODE) == PADS and u.flag(0, 0) == 1 and u.raw(0, 0) == [])

# --- knobs: TR through the model's list for n = 16, events = a roll tap's
n = u.get(0, 0, 0x86)
tl = M.type_list(n)
u.scenes.clear()
seq, ok, row = [], True, 0
for i in range(8):
    u.knob(2, 400)
    want, wi, wr = M.turn_type(row, n, 1, None if i == 0 else 0, tl)
    got = u.rows(0, 0, n, UNIT).get(0, 0)
    ok &= got == want
    row = want
    seq.append((tl[wi][0], M.show(got, n)))
evs = u.raw(0, 0)
shape = all(struct.unpack("<BBHIIIHHI", x)[:5] == (1, 0, 0x100, struct.unpack("<I", x[4:8])[0], UNIT)
            and struct.unpack("<HHI", x[16:24]) == (0, 0, 0) for x in evs)
check(f"TR x 8 on pad 1 (n = {n}) steps through the model's list: " + ", ".join(f"{a}" for a, _ in seq), ok, seq)
check("...every event a roll tap's (type 1, cond 0, 0x100 | pad, one step long, pitch 0, velocity 0, x14 0)", shape,
      [x.hex() for x in evs[:3]])
u.knob(2, -400)
check("TR back one detent: the previous entry", u.rows(0, 0, n, UNIT).get(0, 0) == M.turn_type(row, n, -1, 0, tl)[0])
u.knob(0, 400 * 3)
u.knob(2, 400 * 5)
r3 = u.rows(0, 0, n, UNIT).get(3, 0)
check("TL +3 (pad 4), TR x 5: pad 4's ring E(4,16) at the model's entry 5; pad 1's untouched",
      r3 == tl[5][2] and u.rows(0, 0, n, UNIT).get(0, 0) == M.turn_type(row, n, -1, 0, tl)[0], M.show(r3 or 0, n))
u.knob(0, 400 * 40)
u.knob(0, -400 * 40)
u.knob(0, 400 * 3)
before = u.raw(0, 0)
for _ in range(n):
    u.knob(1, 400)
check(f"BL x {n} (pad 4): every byte of the list as before", u.raw(0, 0) == before)
u.knob(1, 400)
rot1 = u.rows(0, 0, n, UNIT).get(3, 0)
u.knob(1, -400)
check("BL +1: pad 4's dots one step later (wrapping); -1: every byte back",
      rot1 == M.rot(r3, n, 1) and u.raw(0, 0) == before, M.show(rot1 or 0, n))
# a kept step's event keeps its fields through a type rewrite
lst = u.store(0, 0) + 0x18
pool = e.r32(e.r32(lst + 16) & 0xFFFFFFFF) & 0xFFFFFFFF
mine = [k for k in range(e.r32(lst + 4)) if struct.unpack("<H", u.raw(0, 0)[k][2:4])[0] == 0x103
        and struct.unpack("<I", u.raw(0, 0)[k][4:8])[0] == 0]
h0 = e.r16((e.r32(lst) & 0xFFFFFFFF) + 2 * mine[0]) & 0x3FFF
u.uc.mem_write(pool + 0x18 * h0 + 1, b"\x32")                              # cond 50
u.uc.mem_write(pool + 0x18 * h0 + 0x12, struct.pack("<H", 99))              # velocity 99
kept = bytes(u.uc.mem_read(pool + 0x18 * h0, 0x18))
u.knob(2, 400)
check("TR on a ring whose step 1 has an edited event (cond 50, velocity 99): step 1 stays, its event byte for byte",
      kept in u.raw(0, 0), kept.hex())
u.knob(3, -400)
sc = u.scenes[-1] if u.scenes else None
u.steps(2)
sc = u.scene(u.scenes[-1]) if u.scenes else None
check("BR -1 from step 1: the cursor wraps to the last step", sc and sc["cursor"] == n - 1, sc and sc["cursor"])

# --- UNDO of a run of TR detents
ring_before = u.raw(0, 0)
u.knob(0, -400 * 3)
u.knob(2, 400)
u.knob(2, 400)
u.knob(2, 400)
after3 = u.raw(0, 0)
u.tcall(0x080988D4, APP)
u.steps(4)
check("3 TR detents on pad 1, then the grid's UNDO: the layer as before the first detent (one snapshot per run)",
      after3 != ring_before and u.raw(0, 0) == ring_before and u.flag(0, 0) == 1)
u.open_roll(0, 0)

# --- touch, through eu_hit's answer
u.steps(2)
before = u.raw(0, 0)
u.hit = (1, 6, 5)
u.touch(4, 100, 100)
r6 = u.rows(0, 0, n, UNIT).get(6, 0)
u.touch(5, 120, 90)
u.touch(6, 120, 90)
check("a tap on a dot (pad 7, step 6): that step on, nothing else; move / up change nothing",
      r6 == 1 << 5 and [x for x in u.raw(0, 0) if x not in before] == [x for x in u.raw(0, 0) if x not in before][:1]
      and len(u.raw(0, 0)) == len(before) + 1, (r6, len(u.raw(0, 0)), len(before)))
u.steps(2)
sc = u.scene(u.scenes[-1])
check("...pad 7 is the current ring, the cursor on step 6", sc["cur"] == 6 and sc["cursor"] == 5, (sc["cur"], sc["cursor"]))
u.hit = (2, 0, 0)
u.touch(4, 250, 30)
u.touch(6, 250, 30)
check("a tap on the \"Step N\" line: the cursor's step (pad 7, step 6) off again", u.raw(0, 0) == before)
u.hit = (0, 3, 3)
u.touch(4, 10, 10)
u.touch(6, 10, 10)
u.hit = None
check("a tap on nothing (0): nothing", u.raw(0, 0) == before)

# --- Circle On / Off (EDIT's Fold Scale on this screen)
item = None
for i in range(e.r32(u.pv + 0xBC10 + 0x12F4)):
    b = u.pv + 0xBC10 + 0x34 + i * 0xA0
    if e.r32(b + 0x14) == 0x7E1:
        item = b
check("EDIT: Fold Scale's button reads \"Circle On\" on a EUCLID sequence (value 1)",
      item and e.cstr(item + 0x65) == "Circle On", item and e.cstr(item + 0x65))
check("...both labels no longer than \"Fold Scale\" (10 characters: they fit its button as it does)",
      max(len("Circle On"), len("Circle Off")) <= len("Fold Scale") and e.cstr(item + 0x65) != "Circles On")
u.notify(2, 0x7E1)
check("...pressed: value 2 (saved with the sequence), \"Circle Off\", the menu closed",
      u.flag(0, 0) == 2 and e.cstr(item + 0x65) == "Circle Off" and e.r8(u.pv + 0xBC10 + 0x30) == 1)
u.steps(2)
check("...the scene draws without the guide circles (circles 0)", u.scene(u.scenes[-1])["circles"] == 0)
ev_off = u.raw(0, 0)
u.pick(2)
check("...EUCLID picked again on this Circle Off sequence: still value 2, \"Circle Off\", every event byte kept",
      u.flag(0, 0) == 2 and e.cstr(item + 0x65) == "Circle Off" and u.raw(0, 0) == ev_off,
      (u.flag(0, 0), e.cstr(item + 0x65)))
u.notify(2, 0x7E1)
check("...again: value 1, \"Circle On\"", u.flag(0, 0) == 1 and e.cstr(item + 0x65) == "Circle On")
u.open_roll(1, 3)
check("a PADS sequence: \"Fold Scale\" again", e.cstr(item + 0x65) == "Fold Scale")
u.open_roll(0, 0)

# --- the roll draws only on a change; the scene
u.steps(3)
u.scenes.clear()
gui_ins = []
cnt = [0]
hc = u.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: cnt.__setitem__(0, cnt[0] + 1))
for _ in range(5):
    cnt[0] = 0
    assert u.s.gui_frame(), u.s.b.crashes
    gui_ins.append(cnt[0])
u.uc.hook_del(hc)
check(f"5 idle frames: the roll never drawn (stock draws it whole every frame); GUI {max(gui_ins):,} instructions a "
      "frame, under 150,000", not u.scenes and max(gui_ins) < 150_000, (len(u.scenes), gui_ins))
u.knob(3, 400)
u.steps(1)
check("one BR detent: drawn in the next frame, once for each LTDC layer (the full pass's bottom one, the partial "
      "pass's top one: test_euclid_e2e.py), the same scene twice", len(u.scenes) == 2 and u.scenes[0] == u.scenes[1],
      len(u.scenes))
sc = u.scene(u.scenes[-1])
rows = u.rows(0, 0, n, UNIT)
check("the scene: n, every ring's hits = the layer's steps, shown = has steps or current, pads 0..15, colour Auto's 5",
      sc["n"] == n and all(sc["rings"][p][0] == rows.get(p, 0) and sc["rings"][p][3] == p and sc["rings"][p][1] == 5
                           and sc["rings"][p][2] == (1 if rows.get(p) or p == sc["cur"] else 0) for p in range(16)),
      [(p, hex(sc["rings"][p][0]), hex(rows.get(p, 0))) for p in range(16) if sc["rings"][p][0] != rows.get(p, 0)])
check(f"the panel's texts: \"{sc['name']}\", \"{sc['type']}\", \"{sc['len']}\"",
      sc["name"].startswith("Pad ") and sc["len"].startswith(f"{n} steps") and sc["type"] != "", sc)
# the playhead: seqfix.c's clock slot of the cell, the engine's flags as the player tests them
sq = u.seqs[(0, 0)]
pat = sq + 0x320
u.uc.mem_write(sq + 0x58, b"\1")
u.uc.mem_write(sq + 0x30, b"\1")
u.uc.mem_write(sq + 0x60, b"\0")
u.uc.mem_write(sq + 0xC20, struct.pack("<I", pat))
u.uc.mem_write(SCRATCH + 0x740, bytes(8))
u.s.call(0x0805CAC0, SCRATCH + 0x740, sq, on="audio")
real = struct.unpack("<q", u.uc.mem_read(SCRATCH + 0x740, 8))[0]
base = struct.unpack("<q", u.uc.mem_read(pat + 0x38, 8))[0]


def at(k):
    u.uc.mem_write(0x38800700, struct.pack("<I", 0x53514332))
    u.uc.mem_write(0x38800708, struct.pack("<Iiq", sq, 0, base + k * real + real // 2))


at(5)
u.scenes.clear()
assert u.s.gui_frame()
d1 = len(u.scenes)
assert u.s.gui_frame()
d2 = len(u.scenes)
at(6)
assert u.s.gui_frame()
d3 = len(u.scenes)
sc = u.scene(u.scenes[-1]) if u.scenes else {}
check("playing: drawn when the playhead reaches step 6 and 7 (once for each LTDC layer), not between; the scene's "
      "playhead = the step", (d1, d2, d3) == (2, 2, 4) and u.scenes[0] == u.scenes[1] and u.scenes[2] == u.scenes[3]
      and sc.get("play") == 6, (d1, d2, d3, sc.get("play")))
u.uc.mem_write(sq + 0x58, b"\0")
assert u.s.gui_frame()
check("stopped: drawn once more, playhead -1", u.scene(u.scenes[-1])["play"] == -1)

# --- capacity
u.knob(0, 400 * 2)                                            # pad 3
cnt0 = e.r32(lst + 4)
fill = 511 - cnt0 - 3
for k in range(fill):
    u.uc.mem_write(SCRATCH + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0x10F, 16 * UNIT + k, 1, 0x7000 + k, 0, 0, 0))
    u.tcall(0x08063B38, lst, SCRATCH + 0x640)
before = u.raw(0, 0)
u.scenes.clear()
for _ in range(6):
    u.knob(2, 400)
u.steps(1)
after = u.raw(0, 0)
sc = u.scene(u.scenes[-1])
check(f"capacity: {len(before)} events, TR x 6 on pad 3: the entries that fit are written, the one that would pass 511 "
      "is refused whole (FULL shown)", len(after) <= 511 and sc["full"] == 1
      and bin(u.rows(0, 0, n, UNIT).get(2, 0)).count("1") <= 3, (len(after), sc["full"]))
for lay in range(1):
    u.tcall(0x08063CC0, lst)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.knob(0, -400)
u.steps(2)

# --- UNDO of a BL turn after a TR run, in one roll visit (decision 7: the BL run takes its own snapshot)
for s_ in (2, 6):                                             # pad 4 has steps before the visit
    u.uc.mem_write(SCRATCH + 0x640, tap(3, s_, UNIT, 0))
    u.tcall(0x08063B38, lst, SCRATCH + 0x640)
    u.tcall(0x08063C58, lst, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.steps(2)
u.open_roll(1, 3)
u.open_roll(0, 0)
u.steps(2)
u.knob(0, -400 * 20)                                          # pad 1
s_open = u.raw(0, 0)
u.knob(2, 400)                                                # TR +1 on pad 1
x_tr = u.raw(0, 0)
u.knob(0, 400 * 3)                                            # pad 4
u.knob(1, 400)                                                # BL +1
y_bl = u.raw(0, 0)
u.tcall(0x080988D4, APP)
u.steps(4)
check("TR +1 on pad 1, then pad 4 and BL +1 in the same visit, then the grid's UNDO: only the BL turn undone (the layer "
      "as after the TR run)", s_open != x_tr != y_bl and u.raw(0, 0) == x_tr,
      "S_open" if u.raw(0, 0) == s_open else "BL kept" if u.raw(0, 0) == y_bl else "other")
u.tcall(0x08063CC0, lst)                                      # the layer empty again, as the capacity check left it
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.open_roll(0, 0)
u.steps(2)

# --- clipboard: EDIT's Copy Seq / Paste Seq carry the flag
u.knob(0, -400 * 20)
u.knob(2, 400 * 4)
src_ev = u.raw(0, 0)
u.notify(2, 0x29)                                             # Copy Seq
u.open_roll(3, 3)
u.notify(2, 0x2A)                                             # Paste Seq
u.steps(4)
check("EDIT's Copy Seq on a EUCLID sequence, Paste Seq on a PADS one: the steps there, the target's own settings kept "
      "(stock pastes notes: still PADS, flag 0)", u.flag(3, 3) == 0 and u.rows(3, 3, n, UNIT) == u.rows(0, 0, n, UNIT)
      and u.get(3, 3, P_MODE) == PADS, (u.flag(3, 3), len(u.raw(3, 3))))
for lay in range(4):                                          # the grid's COPY / PSTE (seqclip_b2.c): whole stores
    u.tcall(0x08094BB2, u.store(3, 2, lay), u.store(0, 0, lay))
check("a whole-store copy (FUN_08094bb2: the grid clipboard's paste, UNDO's backup / restore): the flag goes with it",
      u.flag(3, 2) == 1 and u.raw(3, 2) == src_ev, u.flag(3, 2))
u.setflag(2, 3, 0)                                            # (the header scenes' EUCLID sequence)

# --- save / load
u.setflag(3, 2, 0)
u.setflag(3, 3, 2)
u.s.call(0x08090704, e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)   # Save: the live project to the disk
ok, one, xml = u.s.save_project()
cells = re.findall(rb'<cell row="(\d)" column="(\d)" layer="1" seqsublayer="(\d)" type="noteseq">\s*<params ([^\n]*)/>', xml)
eu_attr = {(int(r), int(c), int(s)): re.search(rb'euclid="(\d)"', p).group(1) for r, c, s, p in cells if b"euclid=" in p}
check("saved: euclid=\"1\" on sequence 1's layer 0, \"2\" on sequence 16's, nowhere else",
      ok and eu_attr == {(0, 0, 0): b"1", (3, 3, 0): b"2"}, eu_attr)
u.setflag(0, 0, 0)
u.setflag(3, 3, 0)
u.s.request_load(xml)
for _ in range(60):
    assert u.s.disk_step(), u.s.b.crashes
u.steps(4)
check("loaded back: 1 and 2, every other sequence 0",
      u.flag(0, 0) == 1 and u.flag(3, 3) == 2 and sum(u.flag(r, c) for r in range(4) for c in range(4)) == 3)


def opens_eu(v, r, c, circles):
    v.scenes.clear()
    v.open_roll(r, c)
    v.steps(2)
    sc_ = v.scene(v.scenes[-1]) if v.scenes else None
    lab_ = v.e.cstr(v.pv + 0xE230 + 0x65)
    return bool(sc_) and sc_["circles"] == circles and lab_ == "EUCLID", (len(v.scenes), sc_ and sc_["circles"], lab_)


ok1, d1 = opens_eu(u, 3, 3, 0)
ok0, d0 = opens_eu(u, 0, 0, 1)
check("...opened: sequence 16 as EUCLID without the guide circles (2), sequence 1 with them (1), header EUCLID",
      ok1 and ok0, (d1, d0))
v = EU(True)
v.s.request_load(xml)
for _ in range(60):
    assert v.s.disk_step(), v.s.b.crashes
v.steps(4)
ok1, d1 = opens_eu(v, 3, 3, 0)
ok0, d0 = opens_eu(v, 0, 0, 1)
check("a fresh boot, the project loaded: sequence 16 opens as EUCLID (Circle Off), sequence 1 as EUCLID (Circle On)",
      ok1 and ok0 and v.flag(3, 3) == 2 and v.flag(0, 0) == 1, (d1, d0))
del v
u.open_roll(0, 0)
print(f"   costs: idle frame {max(gui_ins):,} GUI instructions")

# --- costs: a full scene (16 rings at n = 16) and one TR detent
u.open_roll(0, 0)
for p in range(16):
    for s in range(0, n, 3):
        u.uc.mem_write(SCRATCH + 0x640, tap(p, (s + p) % n, UNIT, 0))
        u.tcall(0x08063B38, lst, SCRATCH + 0x640)
        u.tcall(0x08063C58, lst, APP + 0xE808, 0)
u.tcall(0x080985A0, APP, u.ref(0, 0), 0)
u.steps(2)
u.uc.mem_write(SCRATCH + 0x680, struct.pack("<BBHII", 1, 0, 0, u.gui + 0x274, 0))
cnt, gui_only = [0], [True]
_ab = u.s.audio_block


def _audio(*a, **k):                                          # an audio block run inside the call is not the GUI's
    gui_only[0] = False
    try:
        return _ab(*a, **k)
    finally:
        gui_only[0] = True


u.s.audio_block = _audio
DRAW = e.sym["eu_draw"] & ~1
dr = {"ret": None, "n": 0}


def _count(uc_, a, sz, d):                                    # all GUI instructions, and those inside eu_draw
    cnt[0] += gui_only[0]
    if a == DRAW and dr["ret"] is None:
        dr["ret"] = uc_.reg_read(UC_ARM_REG_LR) & ~1
    elif a == dr["ret"]:
        dr["ret"] = None
    if dr["ret"] is not None:
        dr["n"] += gui_only[0]


hc = u.uc.hook_add(UC_HOOK_CODE, _count)
u.tcall(u.vslot(u.roll, 1), u.roll, SCRATCH + 0x680)
draw_ins, rend_ins = cnt[0], dr["n"]
cnt[0] = 0
u.knob(2, 400)
tr_ins = cnt[0]
u.uc.hook_del(hc)
u.s.audio_block = _ab
check(f"a full EUCLID roll at n = {n} with 16 rings: {draw_ins - rend_ins:,} instructions for the scene (core, "
      "eu_draw's own left out), under 60,000", rend_ins > 0 and draw_ins - rend_ins < 60_000, (draw_ins, rend_ins))
check(f"...the whole roll draw with the renderer's eu_draw ({rend_ins:,}): {draw_ins:,} GUI instructions, within the "
      "owner's 250,000 target for a full redraw at n = 16 with 16 rings", 0 < draw_ins <= 250_000, draw_ins)
check(f"one TR detent (detect, rewrite, resend, {len(u.raw(0, 0))} events): {tr_ins:,} instructions, under 600,000",
      tr_ins < 600_000, tr_ins)


# ====================================================================================== 3. SOUND
def sound(b2live, flagged, events=None):
    files = {f"h{k}.wav": fwrig.wav16(12000, seed=10 + k) for k in range(16)}
    s = fwrig.Sim(fwrig.IMAGE, b2live, files)
    assert s.ok
    s.settle(5)
    x = s.save_project()[2].decode()
    for k in range(16):
        r, c = k // 4, k % 4
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ', x)
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\h{k}.wav" '
                                  f'type="sample">\n{m.group(1)}<params ')
    cell = '<cell row="0" column="0" layer="1" seqsublayer="0" type="noteseq">'
    m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>)', x)
    x = x.replace(m.group(0), cell + m.group(1).replace('seqplayenable="0"', 'seqplayenable="1"'))
    x = re.sub(r'globtempo="\d+"', 'globtempo="2400"', x)    # 240 BPM: several steps in the blocks below
    assert s.request_load(x.encode())[0]
    for _ in range(80):
        assert s.step(gui=True), s.b.crashes
    v = EU.__new__(EU)
    v.s, v.e, v.uc = s, s.e, s.uc
    v.gui = v.e.r32(0x24002E6C) & 0xFFFFFFFF
    v.pv, v.roll = v.gui + 0x45E40, v.gui + 0x45E40 + 0x38
    v.scenes, v.hit = [], None
    st = v.store(0, 0)
    if events is None:                                        # made with the EUCLID knobs; both runs the same steps
        v.open_roll(0, 0)
        v.press(v.pv + 0xE230)
        v.press(v.pv + 0xE2D0 + 0x34 + 2 * 0xA0)            # EUCLID (display index 2)
        v.steps(4)
        v.knob(2, 400 * 6)                                    # pad 1
        v.knob(0, 400)
        v.knob(2, 400 * 4)                                    # pad 2
        v.knob(1, 400 * 3)
        v.knob(0, 400 * 2)
        v.knob(2, 400 * 9)                                    # pad 4
        v.steps(2)
        v.press(v.pv + 0xE230)                                # then EUCLID kept, or PADS picked: nothing else changes
        v.press(v.pv + 0xE2D0 + 0x34 + (2 if flagged else 0) * 0xA0)
        v.steps(4)
    else:
        for ev in events:
            v.uc.mem_write(SCRATCH + 0x640, ev)
            v.tcall(0x08063B38, st + 0x18, SCRATCH + 0x640)
        v.tcall(0x08093ECC, st, P_EU, 1 if flagged else 0)
        v.tcall(0x080985A0, APP, v.ref(0, 0), 0)
        v.steps(2)
    raw = v.raw(0, 0)
    flag = v.get(0, 0, P_EU)
    mem = bytes(v.uc.mem_read(0xC0000000, 0x2000000))
    q, i, w = None, 0, struct.pack("<I", 0x080D0744)
    while (i := mem.find(w, i)) >= 0:
        if i % 4 == 0 and struct.unpack_from("<I", mem, i + 0x18)[0] == 0x10000:
            q = 0xC0000000 + i
        i += 4
    v.uc.mem_write(q + 0x58, b"\1")
    v.uc.mem_write(q + 0x30, b"\1")
    v.uc.mem_write(q + 0x60, b"\0")
    v.uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
    ENGINE = 0x24037038
    assert s.audio_block()
    now = struct.unpack("<q", v.uc.mem_read(ENGINE, 8))[0]
    s.call(0x08069C94, 0x24063F00, ENGINE, now & 0xFFFFFFFF, now >> 32, on="audio")
    t = struct.unpack("<q", v.uc.mem_read(0x24063F00, 8))[0]
    v.uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", t - 10))   # the pattern starts now
    v.uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")
    log = []

    def on_note(uc_, a, sz, d):
        sp = uc_.reg_read(UC_ARM_REG_SP)
        log.append((uc_.reg_read(UC_ARM_REG_R1), uc_.reg_read(UC_ARM_REG_R2), uc_.reg_read(UC_ARM_REG_R3),
                    v.e.r32(sp) & 0xFFFFFFFF, v.e.r32(sp + 4) & 0xFFFFFFFF))
    v.uc.hook_add(UC_HOOK_CODE, on_note, begin=0x0805CEF4, end=0x0805CEF4)
    v.uc.hook_add(UC_HOOK_CODE, lambda uc_, a, sz, d: log.append(("pad", uc_.reg_read(UC_ARM_REG_R1),
                  uc_.reg_read(UC_ARM_REG_R2), uc_.reg_read(UC_ARM_REG_R3))), begin=0x0805F460, end=0x0805F460)
    h = hashlib.sha1()
    for b in range(96):
        assert s.audio_block(), s.b.crashes
        h.update(s.out())
        assert s.disk_step()
        if b % 4 == 0:
            assert s.gui_frame()
    return raw, flag, h.hexdigest(), log


raw_e, flag_e, out_e, log_e = sound(True, True)
raw_p, flag_p, out_p, log_p = sound(True, False)
check(f"SOUND: the EUCLID knobs made {len(raw_e)} events on 3 pads; the same session ending on EUCLID (flag {flag_e}) "
      f"or picking PADS (flag {flag_p}): every event byte the same", raw_e == raw_p and flag_e == 1 and flag_p == 0
      and len(raw_e) > 10, (len(raw_e), flag_e, flag_p))
check(f"SOUND: 96 real blocks, {len(log_e)} note-ons: audio out ({out_e[:12]}) and every note-on (velocity, offset, "
      "pitch, ...) byte-identical, EUCLID vs PADS", out_e == out_p and log_e == log_p and len(log_e) >= 6,
      (out_e, out_p, len(log_e), len(log_p)))
raw_z, flag_z, out_z, log_z = sound(False, True, raw_e)
raw_y, flag_y, out_y, log_y = sound(False, False, raw_e)
check(f"SOUND, bank 2 erased: those events with the flag 1 in the store and with 0: {len(log_z)} note-ons, audio out "
      "and every note-on byte-identical; the events as the editor wrote them",
      flag_z == 1 and flag_y == 0 and raw_z == raw_e and out_z == out_y and log_z == log_y and len(log_z) >= 6,
      (flag_z, out_z, out_y, len(log_z), len(log_y)))

# ====================================================================================== 4. bank 2 erased
z = EU(False)
regz = (z.e.r32(0x2401F4FC) & 0xFFFFFFFF) + P_MODE * 0x1C
z.add(0, 0, [])
z.open_roll(0, 0)
items = z.pick(0)
check("bank 2 erased: the header's list is stock's 3 (PADS, KEYS, MIDI), the vtables stock's",
      [t for t, _ in items] == ["PADS", "KEYS", "MIDI"] and z.e.r32(z.pv) & 0xFFFFFFFF == 0x080F1658, items)
z.s.setting(z.store(0, 0), P_EU, 1)
z.open_roll(0, 0)
z.s.call(0x08090704, z.e.r32(fwrig.DISK_OBJ + 0x2BC) & 0xFFFFFFFF, APP + 0x1840)
check("bank 2 erased: a EUCLID sequence opens as PADS (header PADS, stock's rects)",
      z.e.cstr(z.pv + 0xE230 + 0x65) == "PADS" and struct.unpack("<i", z.uc.mem_read(z.pv + 0xE230 + 12, 4))[0] == 62)
ok, one, xml = z.s.save_project()
check("bank 2 erased: the flag still saves (euclid=\"1\")", ok and b'euclid="1"' in xml)
z.s.setting(z.store(0, 0), P_EU, 0)
z.s.request_load(xml)
for _ in range(60):
    assert z.s.disk_step(), z.s.b.crashes
z.steps(4)
check("bank 2 erased: ... and loads back (1)", z.flag(0, 0) == 1)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
