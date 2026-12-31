"""The EUCLID editor's drawing (src/seqs/euclid_draw.c, src/seqs/euclid.h; bank 2) on the whole firmware.

Real firmware runs for (fwrig.Sim: a real boot, bank 2 live): eu_palette, eu_draw and eu_hit called on the GUI task
with a scene in memory, on the frame's own surface (GUI + 0x274); stock's fill FUN_0808ea22 (its DMA2D emulated at
register level: register-to-memory fill, CLUT loads from FGCMAR / BGCMAR into the CLUT at 0x52001400 / 0x52001800),
stock's text call FUN_0808f23c (the reference for the panel's glyphs), stock's CLUT calls FUN_0807af64 / FUN_0807ab8c
/ FUN_0807abc2.
Checked:
 1. eu_palette / eu_draw / eu_hit are bank-2 code, and nothing in bank 1 (cave, DEAD1, DEAD2) names them: without bank
    2 they are never reached (core calls them from bank 2 only), and a boot with bank 2 erased runs its GUI frames;
 2. the shades: after eu_palette both CLUTs hold 0..33 = the live palette, 34..73 = padcolour.c's table (unchanged),
    74..115 = the model's dark / light shades, and every entry above 115 as before; a second call loads nothing; a
    theme's Auto (entry 5) change reloads on the next draw; the only CLUT loads in the image are stock's boot, theme.c
    (0..33), splash.c (0..255, the splash view only), padcolour.c (0..73) and eu_palette (0..115); every screen 1..0x37
    drawn (both passes) uses no index above 73 but the splash's view (screens 1 / 7), after which eu_palette loads the
    shades again;
 3. eu_draw against a Python model of the same drawing (rings, polygons, discs, ticks: the midpoint circle and
    Bresenham, the same sine table and rounding; panel glyphs from stock's own text call), every byte of the box: 5 and
    16 rings, option on / off, n = 1..256 (16, 32, 64, 256 and odd ones), playhead on / off / out of range, cursor at
    0, mid, n - 1, FULL on / off, Auto colour, rings with 0 / 1 / 2 / all steps, current pad not shown, every printable
    character in the panel, and random scenes;
 4. nothing else on screen changes: no write to the surface outside rows 58..239, no write anywhere but the box, the
    stack, the DMA2D's registers, its handle (0x24002054: stock's fill and CLUT calls write it) and the cache-clean
    register;
 5. eu_hit against the model: every dot position and points up to 8 px off it, random points, the "Step N" line's
    edges;
 6. cost: GUI instructions per eu_draw, n = 16 / 32 / 64 / 256 with 5 and 16 rings: n = 16 x 16 rings <= 250,000 and
    every one <= 640,000 (the stock PADS roll's frame); its stack at most 512 bytes below its entry.
NOT run: the glass (colours through the DMA2D's ARGB1555 conversion), real DMA2D timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import os
import random
import re
import struct
import subprocess

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

import fwrig

W, H = 320, 240
GUI_PTR, DMA2D, PALETTE = 0x24002E6C, 0x52001000, 0x24000000
FG_CLUT, BG_CLUT = 0x52001400, 0x52001800
RAM = 0x74000000                                    # rig scratch (not memory on the unit)
SCENE, TSURF, TBUF = RAM, RAM + 0x1000, RAM + 0x2000
TEXT, RECT = RAM + 0x800, RAM + 0x900
CLUT_CFG, TEXT_CALL = 0x0807AF64, 0x0808F23C
BOX0, BOX1 = 58, 239
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   {detail}"))
    if not ok:
        fails += 1


if not os.path.exists("src/seqs/euclid_draw.c"):
    check("src/seqs/euclid_draw.c (the EUCLID editor's drawing) exists", False, "missing")
    sys.exit(1)
SRC = open("src/seqs/euclid_draw.c").read()
SIN = [int(v) for v in re.search(r"eu_sin\[1025\] = \{(.*?)\};", SRC, re.S).group(1).split(",") if v.strip()]
TABLE = open("src/padcolour/padcolour_table.inc").read()
PADCOL = [int(w, 16) for w in re.findall(r"0x(ff[0-9a-f]{6})u", TABLE)]          # idle 20, then playing 20


# ======================================================================================= the model

def sin_q(a):
    k, q = a & 1023, (a >> 10) & 3
    v = SIN[1024 - k] if q & 1 else SIN[k]
    return -v if q & 2 else v


def mulr(r, v):
    return (r * v + 16384) >> 15 if v >= 0 else -((r * -v + 16384) >> 15)


def angle(i, n):
    return (i * 4096 + n // 2) // n


def pos(r, i, n):
    a = angle(i, n)
    return 92 + mulr(r, sin_q(a)), 149 - mulr(r, sin_q(a + 1024))


def shade(argb, light):
    out = 0xFF000000
    for sh in (0, 8, 16):
        v = (argb >> sh) & 255
        v = v + (((255 - v) * 115) >> 8) if light else (v * 90) >> 8
        out |= v << sh
    return out


def shades(pal5):
    return [shade(PADCOL[i % 20], i >= 20) for i in range(40)] + [shade(pal5, 0), shade(pal5, 1)]


def base(g):
    return g["colour"] if 34 <= g["colour"] <= 53 else 5


def layout(sc):
    n = min(max(sc["n"], 1), 256)
    shown = [i for i in range(16) if sc["rings"][i]["shown"]]
    cur = next((i for i in shown if sc["rings"][i]["pad"] == sc["cur"]), -1)
    span = len(shown) - 1
    sp = 14 if span <= 0 or span * 14 <= 74 else 74 // span
    rad = {}
    for j, i in enumerate(shown):
        rad[i] = 87 if span <= 0 else 87 - (span - j) * 14 if span * 14 <= 74 else 13 + (148 * j + span) // (2 * span)
    return n, shown, cur, sp, rad


def level(r, n):
    p = r * 6283
    return 0 if p >= n * 5000 else 1 if p >= n * 3000 else 2


def hit(g, i):
    return (g["hits"] >> i) & 1


class Img:
    def __init__(self):
        self.b = bytearray(W * H)
        for y in range(BOX0, BOX1 + 1):
            self.b[y * W:(y + 1) * W] = bytes([2]) * W

    def put(self, x, y, c, clip=False):
        if clip and not BOX0 <= y <= BOX1:
            return
        assert BOX0 <= y <= BOX1 and 0 <= x < W, (x, y)
        self.b[y * W + x] = c

    def octants(self, cx, cy, r, plot):
        x, y, d = r, 0, 1 - r
        while x >= y:
            plot(cx, cy, x, y)
            y += 1
            if d < 0:
                d += 2 * y + 1
            else:
                x -= 1
                d += 2 * (y - x) + 1

    def ring(self, cx, cy, r, c, clip):
        def plot(cx, cy, x, y):
            for px, py in ((x, y), (-x, y), (x, -y), (-x, -y), (y, x), (-y, x), (y, -x), (-y, -x)):
                self.put(cx + px, cy + py, c, clip)
        self.octants(cx, cy, r, plot)

    def disc(self, cx, cy, r, c):
        def plot(cx, cy, x, y):
            for yy, h in ((cy + y, x), (cy - y, x), (cy + x, y), (cy - x, y)):
                for xx in range(cx - h, cx + h + 1):
                    self.put(xx, yy, c, True)
        self.octants(cx, cy, r, plot)

    def line(self, x0, y0, x1, y1, c):
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.put(x0, y0, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy


def polygon(img, g, r, n, c):
    pts = [pos(r, i, n) for i in range(n) if hit(g, i)]
    for a, b in zip(pts, pts[1:]):
        img.line(*a, *b, c)
    if len(pts) > 2:
        img.line(*pts[-1], *pts[0], c)


def dots(img, g, r, n, sp, play, current):
    b = base(g)
    lv, half = level(r, n), 2 if sp >= 7 else 1
    lit = 115 if b == 5 else b - 34 + 94
    hot = 15 if b == 5 else b - 34 + 54
    for i in range(n):
        a = angle(i, n)
        sn, cs = sin_q(a), sin_q(a + 1024)
        x, y = 92 + mulr(r, sn), 149 - mulr(r, cs)
        if hit(g, i):
            on = i == play
            if lv == 0:
                if current:
                    img.disc(x, y, 3, lit)
                    img.ring(x, y, 3, 15, True)
                else:
                    img.disc(x, y, 2, b)
                if on:
                    img.ring(x, y, 5 if current else 4, hot, True)
            else:
                c = hot if on else lit if current else b
                if lv == 1:
                    for yy in (y - 1, y, y + 1):
                        for xx in (x - 1, x, x + 1):
                            img.put(xx, yy, c, True)
                else:
                    for t in range(-half, half + 1):
                        img.put(92 + mulr(r + t, sn), 149 - mulr(r + t, cs), c)
        elif lv < 2:
            img.put(x, y, 9)


def cstr(b, size):
    b = b[:size]
    return b.split(b"\0")[0]


def pattern_lines(n):
    return 1 if n <= 16 else 2 if n <= 32 else 0


def step_row(n):
    k = pattern_lines(n)
    return 97 + 10 * k if k else 93


def panel(sc, n, cur):
    g = sc["rings"][cur] if cur >= 0 else None
    pc = base(g) if g else 5
    name = cstr(sc["name"], 16)
    t1 = name if sc["name"][:4] == b"Pad " else b"Pad %d: " % (sc["cur"] + 1) + name
    t2 = cstr(sc["type"], 24)
    if t2[:2] == b"E(" and b" " not in t2:
        t2 += b" rot " + (b"-" if sc["rot"] < 0 else b"+") + str(abs(sc["rot"])).encode()
    out = [(65, t1, pc), (79, t2, 3)]
    if g:
        for k in range(pattern_lines(n)):
            s = b""
            for i in range(16 * k, min(n, 16 * k + 16)):
                if i % 8 == 0 and i != 16 * k:
                    s += b" "
                s += b"1" if hit(g, i) else b"0"
            out.append((93 + 10 * k, s, pc))
    y = step_row(n)
    on = g and sc["cursor"] < n and hit(g, sc["cursor"])
    out.append((y, b"Step %d: %s" % (sc["cursor"] + 1, b"on" if on else b"off"), 3))
    out.append((y + 20, cstr(sc["len"], 16), 9))
    for k, t in enumerate((b"TL  pad", b"TR  type", b"BL  rotate", b"BR  step")):
        out.append((y + 40 + 14 * k, t, 9))
    if sc["full"]:
        out.append((y + 102, b"FULL", 6))
    return out


def model(sc, glyphs):
    n, shown, cur, sp, rad = layout(sc)
    rings = sc["rings"]
    play = sc["play"] if 0 <= sc["play"] < n else -1
    img = Img()
    for i in shown:
        if i != cur and sc["circles"]:
            img.ring(92, 149, rad[i], 25, False)
    for i in shown:
        if i != cur:
            b = base(rings[i])
            polygon(img, rings[i], rad[i], n, 114 if b == 5 else b - 34 + 74)
    if cur >= 0:
        img.ring(92, 149, rad[cur], 15, False)
        polygon(img, rings[cur], rad[cur], n, base(rings[cur]))
    for i in shown:
        if i != cur:
            dots(img, rings[i], rad[i], n, sp, play, False)
    if cur >= 0:
        r = rad[cur]
        dots(img, rings[cur], r, n, sp, play, True)
        if sc["cursor"] < n:
            img.ring(*pos(r, sc["cursor"], n), 3 if level(r, n) else 5, 15, True)
    if play >= 0:
        img.line(92, 149, *pos(89, play, n), 15)
    img.disc(92, 149, 2, 15)
    for ytop, t, c in panel(sc, n, cur):
        for at in glyphs(t, ytop):
            img.b[at] = c
    return img.b


def model_hit(sc, x, y):
    n, shown, cur, sp, rad = layout(sc)
    row = step_row(n)
    if 186 <= x < 320 and row - 4 <= y <= row + 11:
        return 2, None, None
    best, bp, bs = 37, -1, -1
    for i in ([cur] if cur >= 0 else []) + [i for i in shown if i != cur]:
        for j in range(n):
            px, py = pos(rad[i], j, n)
            d2 = (px - x) ** 2 + (py - y) ** 2
            if d2 < best:
                best, bp, bs = d2, sc["rings"][i]["pad"], j
    return (1, bp, bs) if bp >= 0 else (0, None, None)


# ======================================================================================= scenes

COLOURS = list(range(34, 54))


def scene(n, hits, cur, cursor=3, play=0, circles=1, full=0, rot=0, colours=None, shown=None,
          name=b"Hook", typ=b"E(5,16)", ln=None):
    rings = []
    for p in range(16):
        h = hits.get(p, 0)
        sh = (1 if (h or p == cur) else 0) if shown is None else shown[p]
        rings.append(dict(hits=h, colour=(colours or {}).get(p, COLOURS[(p * 7) % 20]), shown=sh, pad=p))
    return dict(n=n, cursor=cursor, play=play, cur=cur, circles=circles, full=full, rot=rot, rings=rings,
                name=name, type=typ, len=ln if ln is not None else b"%d steps 1/16" % n)


def pack(sc):
    out = struct.pack("<HHhBBB3xh2x", sc["n"], sc["cursor"], sc["play"], sc["cur"], sc["circles"], sc["full"],
                      sc["rot"])
    for g in sc["rings"]:
        out += struct.pack("<8IBBBB", *[(g["hits"] >> (32 * k)) & 0xFFFFFFFF for k in range(8)], g["colour"],
                           g["shown"], g["pad"], 0)
    out += sc["name"][:16].ljust(16, b"\0") + sc["type"][:24].ljust(24, b"\0") + sc["len"][:16].ljust(16, b"\0")
    assert len(out) == 648
    return out


def euclid(k, n, rot=0):
    """the owner's reference generator (e26/mock/euclid_rings_hdr.py) as a bit mask"""
    return sum(1 << i for i in range(n) if k and (((i - rot) % n) * k) % n < k)


T16 = [(3, 0), (2, 4), (5, 0), (7, 0), (5, 0), (4, 2), (3, 0), (7, 2), (5, 3), (6, 0), (3, 2), (4, 1), (2, 4), (5, 1),
       (9, 0), (3, 5)]


def ref16(n, circles, play=0, cursor=3, full=0):
    m = n // 16 if n >= 16 else 1
    return scene(n, {p: euclid(k * m, n, r * m) for p, (k, r) in enumerate(T16)}, 4, cursor=cursor, play=play,
                 circles=circles, full=full, typ=b"E(%d,%d)" % (5 * m, n))


def five(n, circles=1, play=0, cursor=0, cur=4):
    m = n // 16 if n >= 16 else 1
    return scene(n, {0: euclid(4 * m, n), 1: euclid(2 * m, n, 4 * m), 2: euclid(7 * m, n), 4: euclid(3 * m, n),
                     5: euclid(5 * m, n, m)}, cur, cursor=cursor, play=play, circles=circles)


# ======================================================================================= the rig

class Rig:
    def __init__(self, b2live=True):
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2live)
        assert s.ok, s.b.crashes
        s.settle(3)
        self.e, self.uc = s.e, s.uc
        uc = self.uc
        uc.mem_map(RAM, 0x20000)
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        self.loads = []
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0x3FF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_read, begin=DMA2D, end=DMA2D + 0x3FF)
        self.gui = self.e.r32(GUI_PTR) & 0xFFFFFFFF
        self.surf = self.gui + 0x274
        self.buf, w, h, fmt, orient = struct.unpack("<IHHBB", uc.mem_read(self.surf, 10))
        assert (w, h, fmt, orient) == (W, H, 5, 1), (w, h, fmt, orient)
        self.glyph_cache = {}

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    # the DMA2D at register level: CR start (register-to-memory fill), FG / BG PFCCR start (CLUT load), done at once
    def _dma2d(self, uc, access, addr, size, value, _):
        if addr == DMA2D and value & 1 and (value >> 16) & 7 == 3:
            nlr, omar, oor, col = self.r32(DMA2D + 0x44), self.r32(DMA2D + 0x3C), self.r32(DMA2D + 0x40) & 0xFFFF, \
                self.r32(DMA2D + 0x38)
            pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
            bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(self.r32(DMA2D + 0x34) & 7, 1)
            for y in range(nl):
                uc.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
            uc.mem_write(DMA2D + 4, struct.pack("<I", 2))
        elif addr in (DMA2D + 0x1C, DMA2D + 0x24) and value & 0x20:
            fg = addr == DMA2D + 0x1C
            src, cs = self.r32(DMA2D + (0x2C if fg else 0x30)), (value >> 8) & 0xFF
            uc.mem_write(FG_CLUT if fg else BG_CLUT, bytes(uc.mem_read(src, 4 * (cs + 1))))
            self.loads.append(("FG" if fg else "BG", cs + 1))

    def _dma2d_read(self, uc, access, addr, size, value, _):
        if addr in (DMA2D, DMA2D + 0x1C, DMA2D + 0x24):
            v = self.r32(addr)
            if v & (1 if addr == DMA2D else 0x20):
                uc.mem_write(addr, struct.pack("<I", v & ~(1 if addr == DMA2D else 0x20)))

    def call(self, name, *args, count=None):
        cnt = [0]
        h = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: cnt.__setitem__(0, cnt[0] + 1)) if count else None
        ok, r = self.s.call(self.e.sym[name], *args)
        if h:
            self.uc.hook_del(h)
        assert ok, (name, self.s.b.crashes)
        return r, cnt[0]

    def glyphs(self, t, ytop):
        """the pixels stock's text call puts for `t` on the panel's rect (x 190, w 130, 8 high, top row ytop)"""
        key = (t, ytop)
        if key not in self.glyph_cache:
            uc = self.uc
            uc.mem_write(TSURF, struct.pack("<IHHBB", TBUF, W, H, 5, 1))
            uc.mem_write(TBUF, bytes(W * H))
            uc.mem_write(TEXT, t + b"\0")
            uc.mem_write(RECT, struct.pack("<4i", 190, 232 - ytop, 130, 8))
            ok, _ = self.s.call(TEXT_CALL, TEXT, RECT, 1, TSURF)
            assert ok
            b = bytes(uc.mem_read(TBUF, W * H))
            self.glyph_cache[key] = [i for i, v in enumerate(b) if v]
        return self.glyph_cache[key]

    def draw(self, sc, count=False, watch=False):
        uc = self.uc
        uc.mem_write(SCENE, pack(sc))
        uc.mem_write(self.buf, bytes([0xEE]) * (W * H))         # a fill eu_draw must cover in the box, keep elsewhere
        writes = []
        hs = []
        if watch:
            # every write but those to the stack window the check below lets through (the GUI task's stack, SP's page
            # +- 8 KB): a write hook over that stack makes Unicorn skip instructions at some code addresses (seen: the
            # ldrb at layout_of's loop head, when bank 2's layout put it at 0x08137bec; the pixels then differ only in
            # the hooked run), so it is not watched - what the check sees is unchanged
            page = uc.reg_read(UC_ARM_REG_SP) & ~0xFFF
            rec = lambda uc, acc, a, sz, v, d: writes.append((a, sz))
            hs = [uc.hook_add(UC_HOOK_MEM_WRITE, rec, None, 0, page - 0x2000),
                  uc.hook_add(UC_HOOK_MEM_WRITE, rec, None, page + 0x2000, 0xFFFFFFFF)]
        sp = None
        _, n = self.call("eu_draw", SCENE, count=count)
        for h in hs:
            uc.hook_del(h)
        return bytes(uc.mem_read(self.buf, W * H)), n, writes

    def hit(self, sc, x, y):
        """eu_hit(scene, x, y, &pad, &step): the fifth argument on the stack, as the AAPCS passes it"""
        uc, s = self.uc, self.s
        uc.mem_write(SCENE, pack(sc))
        uc.mem_write(RAM + 0xA00, struct.pack("<ii", -7, -7))
        saved = uc.context_save()
        uc.context_restore(s.tasks["gui"]["ctx"])
        sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7
        uc.mem_write(sp, struct.pack("<I", RAM + 0xA04))
        ok = s.b.run(self.e.sym["eu_hit"], fwrig.RET, sp, 10_000_000, "eu_hit",
                     (SCENE, x & 0xFFFFFFFF, y & 0xFFFFFFFF, RAM + 0xA00))
        r = uc.reg_read(UC_ARM_REG_R0)
        uc.context_restore(saved)
        assert ok, s.b.crashes
        if r == 1:
            p, s_ = struct.unpack("<ii", self.uc.mem_read(RAM + 0xA00, 8))
            return 1, p, s_
        return r, None, None

    def clut(self, base_):
        return list(struct.unpack("<256I", self.uc.mem_read(base_, 1024)))


# ======================================================================================= 1. where the code is

e = None
syms = subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout
sym = {l.split()[2]: int(l.split()[0], 16) for l in syms.splitlines() if len(l.split()) == 3}
names = ("eu_palette", "eu_draw", "eu_hit")
check("eu_palette, eu_draw and eu_hit exist", all(n_ in sym for n_ in names), [n_ for n_ in names if n_ not in sym])
if fails:
    sys.exit(1)
check("all three are bank-2 code (0x08100000 .. 0x081C0000, sectors 0-5)",
      all(0x08100000 <= sym[n_] < 0x081C0000 for n_ in names), {n_: hex(sym[n_]) for n_ in names})
cave = open("out/cave.bin", "rb").read() + open("out/dead1.bin", "rb").read() + open("out/dead2.bin", "rb").read()
refs = [n_ for n_ in names if struct.pack("<I", sym[n_] | 1) in cave or struct.pack("<I", sym[n_]) in cave]
check("nothing in bank 1 (cave, DEAD1, DEAD2) holds their addresses: without bank 2 they are never reached", not refs,
      refs)
src = open("src/seqs/euclid_draw.c").read()
check("euclid_draw is in BANK2_SRCS", re.search(r'BANK2_SRCS="\$BANK2_SRCS euclid_draw"', open("build.sh").read())
      is not None)
tbl = [int(v, 16) for v in re.findall(r"0x([0-9a-f]{8})u", re.search(r"eu_shade\[40\] = \{(.*?)\};", SRC, re.S).group(1))]
check("eu_shade (74..113) = the formula on padcolour_table.inc's idle shades", tbl == shades(0)[:40], tbl)
check("the sine table is sin(k pi / 2048) x 32768 to the unit", len(SIN) == 1025 and
      all(abs(v - 32768 * math.sin(k * math.pi / 2048)) <= 0.5 for k, v in enumerate(SIN)))

# the CLUT loads in the image: every bl to FUN_0807af64 (stock and bank 1 in the patched image, bank 2 in bank2.bin)
img = open(fwrig.IMAGE, "rb").read()
b2 = open("out/bank2.bin", "rb").read()


def bl_sites(blob, at0, target):
    out = []
    for o in range(0, len(blob) - 4, 2):
        h1, h2 = struct.unpack_from("<HH", blob, o)
        if h1 >> 11 != 0b11110 or h2 >> 14 != 0b11 or not (h2 >> 12) & 1:
            continue
        s_ = (h1 >> 10) & 1
        i1, i2 = 1 - (((h2 >> 13) & 1) ^ s_), 1 - (((h2 >> 11) & 1) ^ s_)
        off = (s_ << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        if at0 + o + 4 + off - ((1 << 25) if s_ else 0) == target:
            out.append(at0 + o)
    return out


def owner(a):
    best = None
    for k, v in sym.items():
        if v <= a and (best is None or v > sym[best]) and not k.startswith(("$", ".")):
            best = k
    return best


# stock reaches it by bl; the mod by a pointer (its address + 1 as a literal word): both searched, every bank
sites = bl_sites(img, 0x08040000, CLUT_CFG) + bl_sites(b2, 0x08100000, CLUT_CFG)
lit = struct.pack("<I", CLUT_CFG | 1)
for blob, at0 in ((open("out/cave.bin", "rb").read(), 0x080F1E78), (b2, 0x08100000),
                  (open("out/dead1.bin", "rb").read(), sym.get("__dead1_start", 0x08095328)),
                  (open("out/dead2.bin", "rb").read(), 0x08096754), (img[:0x080F1E78 - 0x08040000], 0x08040000)):
    o = blob.find(lit)
    while o >= 0:
        sites.append(at0 + o)
        o = blob.find(lit, o + 1)
who = sorted(set((owner(a) if a >= 0x080F1E78 else hex(a)) for a in sites))
known = {"clut_reload", "graphic", "padcol_clut_b2", "eu_palette", "eu_draw", "theme_compose", "splash_draw"}
stock = [w for w in who if w.startswith("0x")]
check("CLUT loads: stock's boot (FUN_080418c8) and theme.c / splash.c / padcolour.c / eu_palette only",
      all(w in known for w in who if not w.startswith("0x")) and all(0x080418C8 <= int(w, 16) < 0x08041990
                                                                     for w in stock)
      and {"padcol_clut_b2", "eu_palette"} <= set(who) and len(who) >= 5, who)
print("    CLUT load sites:", who)

# ======================================================================================= 2. the shades

r = Rig(True)
uc = r.uc
pal = list(struct.unpack("<34I", uc.mem_read(PALETTE, 34 * 4)))
for c in (FG_CLUT, BG_CLUT):                                    # the CLUT as the boot leaves it: padcolour's 0..73,
    uc.mem_write(c, struct.pack("<34I", *pal) + struct.pack("<40I", *PADCOL)            # the splash's leftovers above
                 + bytes((7 * k + 3) & 255 for k in range(4 * (256 - 74))))
before = r.clut(FG_CLUT), r.clut(BG_CLUT)
r.loads.clear()
r.call("eu_palette")
want = shades(pal[5])
after = r.clut(FG_CLUT), r.clut(BG_CLUT)
check("eu_palette loads both layers' CLUTs once, 116 entries", sorted(r.loads) == [("BG", 116), ("FG", 116)], r.loads)
check("74..115 = the dark / light shades (x 90 / 256, + (255 - v) x 115 / 256; Auto's from entry 5)",
      all(a[74:116] == want for a in after), [hex(v) for v in after[0][74:116]])
check("0..73 as they were (the live palette, padcolour.c's 40 shades)", all(a[:74] == b_[:74] for a, b_ in
                                                                              zip(after, before)))
check("116..255 untouched", all(a[116:] == b_[116:] for a, b_ in zip(after, before)))
r.loads.clear()
r.call("eu_palette")
check("a second eu_palette loads nothing (both CLUTs read back)", r.loads == [], r.loads)
print("    shades:", " ".join("%06x" % (v & 0xFFFFFF) for v in want))

# a theme's Auto: entry 5 changed -> the next draw reloads 114 / 115
uc.mem_write(PALETTE + 20, struct.pack("<I", 0xFF8F7BFF))
r.loads.clear()
r.draw(ref16(16, 1))
cl = r.clut(FG_CLUT)
check("Auto's shades follow entry 5 (a theme): the next eu_draw reloads them",
      len(r.loads) == 2 and cl[114:116] == shades(0xFF8F7BFF)[40:] and cl[5] == 0xFF8F7BFF, (r.loads, cl[114:116]))
uc.mem_write(PALETTE + 20, struct.pack("<I", pal[5]))
r.call("eu_palette")

# ======================================================================================= 3/4. eu_draw against the model

box = slice(BOX0 * W, (BOX1 + 1) * W)


def compare(label, sc, watch=False):
    got, n, writes = r.draw(sc, count=True, watch=watch)
    exp = model(sc, r.glyphs)
    ok = got[box] == bytes(exp[box]) and got[:BOX0 * W] == bytes([0xEE]) * (BOX0 * W)
    detail = ""
    if not ok:
        bad = [(i % W, i // W, got[i], exp[i]) for i in range(W * H) if (BOX0 <= i // W <= BOX1 and got[i] != exp[i])
               or (i // W < BOX0 and got[i] != 0xEE)]
        detail = f"{len(bad)} px differ, first {bad[:8]}"
    return ok, n, writes, detail


costs = {}
cases = []
for circ in (1, 0):
    for n in (16, 32, 64, 256):
        cases.append((f"16 rings, n {n}, option {'on' if circ else 'off'}, playing", ref16(n, circ, play=n // 16)))
        cases.append((f"5 rings, n {n}, option {'on' if circ else 'off'}, playing", five(n, circ, play=n // 4 + 1,
                                                                                         cursor=n // 2)))
for n in (16, 32, 64, 256):
    cases.append((f"16 rings, n {n}, stopped, cursor n - 1, FULL", ref16(n, 1, play=-1, cursor=n - 1, full=1)))
    cases.append((f"5 rings, n {n}, stopped, cursor 0", five(n, 1, play=-1, cursor=0)))
cases += [
    ("the owner's reference (n 16, pad 5, cursor 4, playhead 1), v5", ref16(16, 1, play=0, cursor=3)),
    ("the owner's reference, v7", ref16(16, 0, play=0, cursor=3)),
    ("n 1, one ring, step 1 on, playing", scene(1, {0: 1}, 0, cursor=0, play=0)),
    ("n 2 / 3 / 7 / 12 / 24 / 100 / 255", None),
    ("only the current pad (empty), n 16", scene(16, {}, 6, cursor=5, play=2)),
    ("current pad not shown", scene(16, {0: 0x1111, 3: 0x0101}, 9, shown=[1, 0, 0, 1] + [0] * 12)),
    ("1 / 2 / all hits, Auto colours, playhead out of range", scene(16, {0: 1 << 5, 1: (1 << 3) | (1 << 11),
                                                                     2: 0xFFFF, 7: 0x8001}, 2, play=40,
                                                                    colours={0: 5, 2: 5, 7: 0})),
    ("6 rings (14 px apart) and 7 (12.3), n 32", scene(32, {p: euclid(p + 2, 32, p) for p in range(6)}, 3, play=9)),
    ("7 rings, n 48, cursor beyond n", scene(48, {p: euclid(2 * p + 3, 48, p) for p in range(7)}, 6, cursor=50,
                                              play=47)),
    ("every printable character in the panel", None),
    ("named type, rotation shown / not, negative rot", scene(16, {4: 0x0925}, 4, typ=b"E(5,16) BOSSANOVA", rot=-3,
                                                             name=b"Pad 5: Hook")),
]
expanded = []
for label, sc in cases:
    if label.startswith("n 2 /"):
        for n in (2, 3, 7, 12, 24, 100, 255):
            expanded.append((f"n {n}", scene(n, {p: euclid(min(n, p + 1), n, p) for p in range(0, 16, 3)}, 3,
                                             cursor=n - 1, play=n // 2, rot=-1)))
    elif label.startswith("every printable"):
        chars = bytes(range(0x20, 0x7F))
        for k in range(0, len(chars), 12):
            expanded.append((f"panel chars {chars[k:k + 12]!r}", scene(16, {4: 0x00FF}, 4, name=chars[k:k + 12],
                                                                       typ=chars[::-1][k:k + 21], ln=chars[k:k + 15])))
    else:
        expanded.append((label, sc))
random.seed(26)
for k in range(24):
    n = random.choice((4, 8, 12, 16, 20, 24, 32, 48, 64, 96, 128, 200, 256))
    pads = random.sample(range(16), random.randint(1, 16))
    sc = scene(n, {p: random.getrandbits(n) for p in pads}, random.randrange(16), cursor=random.randrange(n),
               play=random.choice((-1, random.randrange(n))), circles=random.randint(0, 1), full=random.randint(0, 1),
               rot=random.randint(-n + 1, n - 1), colours={p: random.choice(COLOURS + [5]) for p in range(16)},
               name=bytes(random.choice(b"abcdefghijklmnopqrstuvwxyz ABC0123") for _ in range(random.randint(0, 16))))
    expanded.append((f"random {k}: n {n}, {len(pads)} pads", sc))

bad = []
outside = set()
for label, sc in expanded:
    ok, n_, writes, detail = compare(label, sc, watch=True)
    if not ok:
        bad.append((label, detail))
    buf_lo, buf_hi = r.buf, r.buf + W * H
    for a, sz in writes:
        if buf_lo <= a < buf_hi:
            if not BOX0 <= (a - r.buf) // W <= BOX1:
                outside.add(("surface row", (a - r.buf) // W))
        elif 0x52001000 <= a < 0x52002000 or a == 0xE000EF68:
            pass                                                # DMA2D registers, cache clean by address
        elif 0x24002054 <= a < 0x24002054 + 0x6C:
            pass                                                # the DMA2D handle (stock's fill and CLUT calls)
        elif r.e.r32(GUI_PTR) and abs(a - (uc.reg_read(UC_ARM_REG_SP) & ~0xFFF)) < 0x2000:
            pass                                                # the GUI task's stack
        else:
            outside.add(("elsewhere", hex(a)))
    costs[label] = n_
check(f"eu_draw = the model, every byte of the box, {len(expanded)} scenes (rows 0..57 never written)", not bad,
      bad[:3])
check("no write outside the box: none to surface rows 0..57, none but the stack, the DMA2D and its handle",
      not outside, sorted(outside)[:10])

# ======================================================================================= 5. eu_hit

hb = []
nh = 0
for label, sc in (("ref16 n 16", ref16(16, 1)), ("five n 32", five(32)), ("ref16 n 64", ref16(64, 1)),
                  ("five n 256", five(256)), ("n 7", scene(7, {0: 5, 2: 3}, 2)),
                  ("nothing shown", scene(16, {}, 3, shown=[0] * 16))):
    n_, shown, cur, sp, rad = layout(sc)
    pts = set()
    for i in shown:
        for j in range(0, n_, max(1, n_ // 32)):
            x, y = pos(rad[i], j, n_)
            for dx, dy in ((0, 0), (1, 0), (0, -1), (3, 2), (-4, 4), (6, 0), (0, 7), (-5, -5), (8, 1)):
                pts.add((x + dx, y + dy))
    random.seed(len(pts))
    for _ in range(120):
        pts.add((random.randrange(0, 320), random.randrange(58, 240)))
    row = step_row(n_)
    for x in (185, 186, 250, 319, 320):
        for y in (row - 5, row - 4, row, row + 11, row + 12):
            pts.add((x, y))
    for x, y in sorted(pts):
        nh += 1
        g_, m_ = r.hit(sc, x, y), model_hit(sc, x, y)
        if g_ != m_:
            hb.append((label, x, y, g_, m_))
check(f"eu_hit = the model at {nh} points (dots, 0..8 px off them, random, the Step line's edges)", not hb, hb[:5])
sc = ref16(16, 1)
check("a tap on the reference's step 4 dot of pad 5 (current, cursor) and on its Step line",
      r.hit(sc, *pos(layout(sc)[4][4], 3, 16)) == (1, 4, 3) and r.hit(sc, 200, step_row(16) + 3)[0] == 2)

# ======================================================================================= 6. cost

table = {}
for n in (16, 32, 64, 256):
    for label, sc in ((f"16 rings n {n}", ref16(n, 1, play=n // 16)), (f"5 rings n {n}", five(n, 1, play=n // 4))):
        _, c, _ = r.draw(sc, count=True)
        table[label] = c
print("    GUI instructions per eu_draw:", ", ".join(f"{k}: {v:,}" for k, v in table.items()))
check("n 16 x 16 rings <= 250,000 GUI instructions", table["16 rings n 16"] <= 250_000, table["16 rings n 16"])
check("every n <= 256, 5 or 16 rings, <= 640,000 (the stock PADS roll's frame)", max(table.values()) <= 640_000,
      max(table.values()))
# stack: eu_draw's deepest point below its entry (a CLUT load included), on the GUI task's 8 KB stack
uc.mem_write(FG_CLUT + 74 * 4, bytes(8))                       # the shades lost: this draw loads them too
uc.mem_write(SCENE, pack(ref16(256, 1, play=3)))
low = [1 << 32]
hk = uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: low.__setitem__(0, min(low[0], u.reg_read(UC_ARM_REG_SP))))
ctx = uc.context_save()
uc.context_restore(r.s.tasks["gui"]["ctx"])
entry_sp = (uc.reg_read(UC_ARM_REG_SP) - 0x400) & ~7                # where Sim.call starts it
uc.context_restore(ctx)
r.call("eu_draw", SCENE)
uc.hook_del(hk)
check("eu_draw's stack: at most 512 bytes below its entry (CLUT load and stock's fill / text calls included)",
      entry_sp - low[0] <= 512, entry_sp - low[0])
print(f"    eu_draw stack depth: {entry_sp - low[0]} B (GUI task stack 8,184 B)")
worst = max(costs.items(), key=lambda kv: kv[1])
check("every scene drawn above <= 640,000", worst[1] <= 640_000, worst)
print(f"    worst scene above: {worst[0]}: {worst[1]:,}")

# ======================================================================================= 2b. no screen uses 74..115

# every screen set_screen opens (1..0x37), both passes drawn by the GUI holder (FUN_080ab5b8) on a scratch surface:
# the indices each one writes. Only the boot splash's view (vtable 0x080f19a4: screens 1 and 7) goes past 33 (its
# graphic, 34..255, with its own 256-entry CLUT load); then the next eu_draw puts the shades back.
DC = RAM + 0x980
over, splash_vt, n_screens = {}, 0x080F19A4, 0
for scr in range(1, 0x38):
    r.s.call(0x0809EAEC, fwrig.APP, scr, 0, 0, count=20_000_000)
    for _ in range(3):
        r.s.step()
    view = r.e.r32(r.gui + 0x2B4) & 0xFFFFFFFF
    vt = r.e.r32(view) & 0xFFFFFFFF if view else 0
    used = set()
    for full, part in ((1, 0), (0, 1)):
        uc.mem_write(TSURF, struct.pack("<IHHBB", TBUF, W, H, 5, 1))
        uc.mem_write(TBUF, bytes(W * H))
        uc.mem_write(DC, struct.pack("<BBHII", full, part, 0, TSURF, 0))
        r.s.call(0x080AB5B8, r.gui + 0x280, DC, count=50_000_000)
        used |= set(bytes(uc.mem_read(TBUF, W * H)))
    n_screens += 1
    if max(used) > 73:
        over[hex(scr)] = (hex(vt), min(v for v in used if v > 73), max(used))
check(f"no screen but the boot splash's view draws an index above 73 ({n_screens} screens, both passes)",
      over and all(v[0] == hex(splash_vt) for v in over.values()), over)
r.loads.clear()
r.call("eu_palette")
cl = r.clut(FG_CLUT), r.clut(BG_CLUT)
check("after the splash's own CLUT load the shades are put back (both CLUTs, one load each)",
      len(r.loads) == 2 and all(c[74:116] == shades(pal[5]) for c in cl), r.loads)

# ======================================================================================= without bank 2

r0 = Rig(False)
check("bank 2 erased: eu_draw's bytes are erased flash, and the GUI keeps running its frames",
      bytes(r0.uc.mem_read(sym["eu_draw"], 4)) == b"\xff" * 4 and all(r0.s.step() for _ in range(3)))

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
