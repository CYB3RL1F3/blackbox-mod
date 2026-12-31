"""Slice Direction on the Waveform screen (2.6, wtwave.c sd_draw): a Reversed slice drawn mirrored inside its markers,
Glitch "G" / Random "?" marks, Forward slices and every column outside the non-Forward slices pixel-identical, the next
frame after a Direction change (two frames: both surfaces), playing, no-BBEXTRA path, a cost ceiling, slices 16..127
(Direction words 1..7), and the D-cache: every SDRAM line the mirror reads leaves the cache (DCCIMVAC) before the next
DMA2D transfer or the frame's end. All or nothing (owner's choice, 25 Dec): a Reversed slice whose columns on screen
cannot ALL be mirrored (a source past the ready tiles) stays Forward with an "R" mark, never a mix of mirrored and
Forward columns; one that can is mirrored without an "R", to the column at the first ready tile's edge; the state
follows the tiles frame by frame (scroll, zoom, playing). Whole firmware (fwrig.Sim), run from a built tree root.
Fails on 2.6 trees before the change (no mirror, no marks), and on those that mirror the columns they can and leave
the rest Forward (no "R")."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os, re, struct, zlib, json
import fwrig
import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

W, H = 320, 240
DMA2D = 0x52001000
APP = fwrig.APP
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
PAL = list(struct.unpack_from("<34I", STOCK, 0x080F1D80 - 0x08040000))


def perc(frames=48000 * 4, rate=48000, seed=3):
    """16 hits, one every 12000 frames: a sharp attack and an exponential decay, each a different level"""
    rng = np.random.default_rng(seed)
    x = np.zeros(frames)
    lv = [0.95, 0.5, 0.8, 0.35, 0.9, 0.6, 0.75, 0.4, 0.95, 0.55, 0.85, 0.3, 0.7, 0.65, 0.9, 0.45]
    for k in range(16):
        a = k * 12000
        n = 12000
        t = np.arange(n)
        env = np.exp(-t / (900 + 300 * (k % 4)))
        x[a:a + n] = lv[k] * env * (0.6 * rng.standard_normal(n).clip(-1.6, 1.6) / 1.6 + 0.4 * np.sin(t * 0.05 * (1 + k % 3)))
    pcm = (np.clip(np.stack([x, x * 0.9], 1), -1, 1) * 32000).astype("<i2").tobytes()
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, rate, rate * 4, 4, 16)
    body = b"WAVE" + fmt + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


class Rig:
    def __init__(self, slicedir=0, chopshop=False, nsl=16, b2=True):
        files = {"s0.wav": perc()}
        s = self.s = fwrig.Sim(fwrig.IMAGE, b2, files)
        assert s.ok
        e, uc = self.e, self.uc = s.e, s.uc
        try:
            uc.mem_map(DMA2D & ~0xFFF, 0x1000)
        except Exception:
            pass
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0x3FF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 0x3FF)
        self.clk = {"t": 0, "spin": 0}
        self.on_dma2d = None

        def tick():
            lr = uc.reg_read(UC_ARM_REG_LR) & ~1
            if 0x0807ABC2 <= lr < 0x0807AC38:
                self.clk["spin"] += 1
                e.ret(self.clk["t"] + self.clk["spin"])
                return
            self.clk["t"] += 1
            self.clk["spin"] = 0
            e.ret(self.clk["t"])
        e.stubs[fwrig.HAL_GETTICK] = tick
        uc.ctl_flush_tb()
        x = s.save_project()[2].decode()
        m = re.search(r'<cell row="1" column="0" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
        prm = m.group(2)
        for k, v in (("cellmode", 2), ("deftemplate", 0)) + ((("chopshop", 7),) if chopshop else ()):
            prm = re.sub(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
        words = slicedir if isinstance(slicedir, dict) else {0: slicedir}
        extra = "".join(f'slicedir{i}="{v}" ' for i, v in sorted(words.items()) if v)
        SL = "".join(f'<slice pos="{i * (192000 // nsl)}"/>' for i in range(nsl))
        x = x.replace(m.group(0), f'<cell row="1" column="0" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">\n'
                                  f'{m.group(1)}<params {extra}{prm}/>\n{m.group(1)}<slices>{SL}</slices>\n')
        self.loads = []
        uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: self.loads.append(u.reg_read(UC_ARM_REG_R0)), begin=0x080918FA, end=0x080918FA)
        uc.ctl_flush_tb()
        s.settle(5)
        assert s.request_load(x.encode())[0]
        for _ in range(80):
            assert s.step(gui=True), s.b.crashes
        assert self.loads == [1], self.loads
        self.gui = e.r32(0x24002E6C) & 0xFFFFFFFF
        self.surf = self.gui + 0x274
        self.buf, w, h, fmt, orient = struct.unpack("<IHHBB", uc.mem_read(self.surf, 10))
        assert (w, h, fmt) == (W, H, 5), (w, h, fmt, orient)
        self.view = self.gui + 0xF4D0
        self.w = self.view + 0x38
        self.store = APP + 0x1840 + 1 * 0xF0 + 0 * 0x30
        # instruction counter
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
        self.nc, self.cnt, self.poll = {}, {"n": 0, "on": False}, {"ret": 0}
        self.fn_hits = {}
        uc.hook_add(UC_HOOK_BLOCK, self._blk)
        uc.ctl_flush_tb()

    def _blk(self, u, a, sz, _):
        if not self.cnt["on"] or self.s.b.stage != "gui":
            return
        if a == 0x0807ABC2 and not self.poll["ret"]:
            self.poll["ret"] = u.reg_read(UC_ARM_REG_LR) & ~1
        if self.poll["ret"]:
            if a != self.poll["ret"]:
                return
            self.poll["ret"] = 0
        n = self.nc.get((a, sz))
        if n is None:
            n = self.nc[(a, sz)] = sum(1 for _ in self.md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
        self.cnt["n"] += n
        if a in self.fn_hits:
            self.fn_hits[a] += 1

    def r32(self, a):
        return struct.unpack("<I", self.uc.mem_read(a, 4))[0]

    def _dma2d_cr(self, uc, acc, addr, size, value, _):
        if addr in (DMA2D, DMA2D + 0x1C, DMA2D + 0x24):
            v = self.r32(addr)
            if v & (1 if addr == DMA2D else 0x20):
                uc.mem_write(addr, struct.pack("<I", v & ~(1 if addr == DMA2D else 0x20)))

    def _dma2d(self, uc, acc, addr, size, value, _):
        r = lambda o: self.r32(DMA2D + o)
        if addr == DMA2D and value & 1:
            if self.on_dma2d:
                self.on_dma2d()
            mode = (value >> 16) & 7
            nlr, omar, oor = r(0x44), r(0x3C), r(0x40) & 0xFFFF
            pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
            if mode == 3:
                bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(r(0x34) & 7, 1)
                for y in range(nl):
                    uc.mem_write(omar + y * (pl + oor) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
            elif mode in (0, 1):
                fgmar, fgor = r(0x0C), r(0x10) & 0xFFFF
                bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2, 5: 1, 6: 1, 7: 2, 9: 1}[r(0x1C) & 0xF]
                obpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(r(0x34) & 7, 1)
                assert bpp == 1, ("fg format", r(0x1C) & 0xF, mode)
                for y in range(nl):
                    uc.mem_write(omar + y * (pl + oor) * bpp, bytes(uc.mem_read(fgmar + y * (pl + fgor) * bpp, pl * bpp)))
            else:
                raise AssertionError(("dma2d mode", mode))
            uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    def frame(self):
        self.cnt["n"] = 0
        self.cnt["on"] = True
        assert self.s.audio_block(), self.s.b.crashes
        assert self.s.disk_step() and self.s.gui_frame(count=200_000_000), self.s.b.crashes
        self.cnt["on"] = False
        self.s.steps += 1
        return self.cnt["n"]

    def screen(self, sid, sel=0x10):
        self.uc.mem_write(APP + 0x10, struct.pack("<IH", 0x080EAF38, sel))
        self.uc.mem_write(APP + 0x28, struct.pack("<H", sel))
        self.s.call(0x0809EAEC, APP, sid, 0, 0, on="gui")

    def pixels(self):
        self.buf = struct.unpack("<I", self.uc.mem_read(self.surf, 4))[0]
        return bytes(self.uc.mem_read(self.buf, W * H))

    def png(self, path, bufs, scale=2):
        rgb = lambda v: bytes((((v >> s) & 255) for s in (16, 8, 0)))
        lut = [rgb(PAL[c]) if c < 34 else b"\xff\x00\xff" for c in range(256)]
        raw = bytearray()
        for y in range(H):
            line = bytearray()
            for i, b in enumerate(bufs):
                if i:
                    line += b"\x28\x28\x28" * 6 * scale
                for xx in range(W):
                    line += lut[b[y * W + xx]] * scale
            raw += (b"\0" + bytes(line)) * scale
        width = (W * len(bufs) + 6 * (len(bufs) - 1)) * scale

        def chunk(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
        open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, H * scale, 8, 2, 0, 0, 0))
                               + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))

    def wave_state(self):
        e = self.e
        w = self.w
        f = lambda o: struct.unpack("<f", self.uc.mem_read(w + o, 4))[0]
        i = lambda o: struct.unpack("<i", self.uc.mem_read(w + o, 4))[0]
        tiles = []
        for k in range(7):
            t = w + 0x40 + 0x24 * k
            tiles.append(dict(idx=i(t - w + 0xC), x=i(t - w + 0x14), start=i(t - w + 0x18), cd=i(t - w + 0x1C),
                              vis=self.uc.mem_read(t + 0x20, 1)[0], pend=self.uc.mem_read(t + 0x21, 1)[0]))
        return dict(zoom=f(0x168), pzoom=f(0x24c), scroll=i(0x244), x0=i(0x240), play=i(0x23c), st=self.uc.mem_read(w + 0x1E0, 1)[0],
                    r250=i(0x250), rect=[i(4), i(8), i(0xC), i(0x10)], tiles=tiles)


def set_view(r, zoom, centre, hold=1000000):
    w = r.w
    r.uc.mem_write(w + 0x24C, struct.pack("<f", zoom))
    r.uc.mem_write(w + 0x244, struct.pack("<i", centre))
    r.uc.mem_write(w + 0x1E0, bytes([2]))
    r.uc.mem_write(w + 0x180, struct.pack("<i", hold))
    r.uc.mem_write(w + 0x32, bytes([1]))


def dirword(d):
    v = 0
    for k, x in d.items():
        v |= x << (2 * k)
    return v


PAL_WAVE = (7, 8, 0x11)          # the tiles' own indices
TW = 80


def tiles(r):
    out = []
    for k in range(7):
        t = r.w + 0x40 + 0x24 * k
        buf, tw, th, f, o = struct.unpack("<IHHBB", r.uc.mem_read(t, 10))
        x = struct.unpack("<i", r.uc.mem_read(t + 0x14, 4))[0]
        vis, pend = r.uc.mem_read(t + 0x20, 2)
        if vis and not pend and tw == TW and f == 5 and o == 1:
            out.append((x, th, bytes(r.uc.mem_read(buf, tw * th))))
    return out


def tile_px(tl, x, y):
    """the tile pixel at widget column x, row y (y up), or None"""
    for tx, th, b in tl:
        if tx <= x < tx + TW:
            return b[(th - 1 - y) * TW + x - tx]
    return None


def cols(r, d):
    """slice k -> (xa, xb, dir) for the slices whose Direction is not Forward (FUN_080c6310's arithmetic)"""
    f = lambda o: struct.unpack("<f", r.uc.mem_read(r.w + o, 4))[0]
    i = lambda o: struct.unpack("<i", r.uc.mem_read(r.w + o, 4))[0]
    z, c, x0, ln = np.float32(f(0x168)), i(0x244), i(0x240), i(0x158)
    e, n = struct.unpack("<II", r.uc.mem_read(r.w + 0x184, 8))
    st = [r.r32(e + 4 * k) for k in range(n)]
    col = lambda fr: int(np.float32(fr - c) / z) + x0
    return {k: (col(st[k]), col(st[k + 1] if k + 1 < n else ln), v) for k, v in d.items() if k < n}


def model(r, fwd, d):
    """the expected frame: fwd (the same view with every slice Forward) with each Reversed slice whose columns on
    screen (xa+1..xb-1) can ALL be mirrored (the column and its source xa+xb-x in ready tiles, or it is its own source)
    showing column xa+xb-x of the tiles where fwd still holds the tile's own pixel; a Reversed slice that cannot be
    mirrored whole stays Forward with an "R" at its first column on screen; the Glitch / Random glyphs on top.
    Returns (frame, columns mirrored, "R" marks drawn)."""
    tl = tiles(r)
    exp = bytearray(fwd)
    mirrored = rmarks = 0
    font = r.r32(0x240000D0)

    def glyph(ch, a, xb):
        gx, gy = a + 2, 110
        if xb - a < 10 or gx < 0 or gx + 6 > W:
            return 0
        g = bytes(r.uc.mem_read(font + (ord(ch) - 0x20) * 8, 8))
        for row in range(8):
            for c in range(6):
                if g[row] & (0x80 >> c):
                    exp[(H - 1 - (gy + 7 - row)) * W + gx + c] = 15
        return 1
    for k, (xa, xb, v) in cols(r, d).items():
        if xb - xa < 2:
            continue
        if v == 1:
            lo, hi = max(xa + 1, 0), min(xb - 1, W - 1)
            if lo > hi:
                continue
            vis = [x for x in range(lo, hi + 1) if xa + xb - x != x]
            if not all(tile_px(tl, x, 0) is not None and tile_px(tl, xa + xb - x, 0) is not None for x in vis):
                rmarks += glyph("R", lo - 1, xb)
                continue
            for x in vis:
                m = xa + xb - x
                for y in range(150):
                    o = (H - 1 - y) * W + x
                    if fwd[o] == tile_px(tl, x, y):
                        exp[o] = tile_px(tl, m, y)
                mirrored += 1
        else:
            glyph("G?"[v - 2], xa, xb)
    return bytes(exp), mirrored, rmarks


def mixed(r, fwd, got, d):
    """Reversed slices on screen drawn as a mix, found from the pixels alone (no model of the decision): a column
    changed from Forward next to one left Forward although its mirror is not Forward (or its source is in no ready
    tile). Rows 110..117 (the marks') left out. Returns [(slice, columns changed, columns left Forward)]."""
    tl = tiles(r)
    ys = [y for y in range(150) if not 110 <= y <= 117]
    out = []
    for k, (xa, xb, v) in cols(r, d).items():
        if v != 1 or xb - xa < 2:
            continue
        chg = left = 0
        for x in range(max(xa + 1, 0), min(xb - 1, W - 1) + 1):
            m = xa + xb - x
            if m == x:
                continue
            if any(got[(H - 1 - y) * W + x] != fwd[(H - 1 - y) * W + x] for y in ys):
                chg += 1
            elif tile_px(tl, x, 0) is None or tile_px(tl, m, 0) is None or any(
                    fwd[(H - 1 - y) * W + x] == tile_px(tl, x, y) != tile_px(tl, m, y) for y in ys):
                left += 1
        if chg and left:
            out.append((k, chg, left))
    return out


def only_r(r, fwd, got, d):
    """every pixel that is not Forward is in an "R" glyph's 6 x 8 box (rows 110..117) of a Reversed slice"""
    boxes = []
    for k, (xa, xb, v) in cols(r, d).items():
        if v == 1:
            gx = max(xa + 1, 0) + 1
            boxes.append(range(gx, gx + 6))
    return all(any(i % W in b for b in boxes) and 110 <= H - 1 - i // W <= 117
               for i in range(W * H) if fwd[i] != got[i])


def follow(A, B, d, n):
    """n frames on both rigs: each one == the model from that frame's tiles, and no slice a mix. Returns (all good,
    the slice states frame by frame: R = an "R" mark, M = mirrored, - = neither)"""
    good, seq = True, ""
    for _ in range(n):
        A.frame()
        B.frame()
        fa, fb = A.pixels(), B.pixels()
        exp, nm, nr = model(B, fa, d)
        good &= exp == fb and not mixed(B, fa, fb, d)
        seq += "R" if nr else "M" if nm else "-"
    return good, seq


D = {2: 1, 5: 2, 9: 3, 12: 1}
VIEWS = ((600.0, 96000), (64.0, 2 * 12000 + 6000), (16.0, 2 * 12000 + 4000), (128.0, 12 * 12000 + 3000),
         (37.0, 3 * 12000 - 2500))


def frames(r, n=10):
    return [r.frame() for _ in range(n)]


def words(d):
    """slice k -> Direction, as the store's words {word index: value}"""
    out = {}
    for k, v in d.items():
        out[k >> 4] = out.get(k >> 4, 0) | v << (2 * (k & 15))
    return out


DCCIMVAC = 0xE000EF70


def cache_check(r, n=3):
    """n frames with the SDRAM buffers the waveform shares with the DMA2D (the surfaces, the 7 tiles) watched. The MPU
    makes them write-back, no write-allocate: a line enters the D-cache only through a read. Each line bank-2 code reads
    is held as cached until a DCCIMVAC of it (clean + invalidate: a clean alone leaves it cached, an invalidate alone
    loses its stores); a line still cached at a DMA2D start or at a frame's end is a fault. Returns (lines read, faults)."""
    uc = r.uc
    rng = []
    for k in range(7):
        t = r.w + 0x40 + 0x24 * k
        b, tw, th = struct.unpack("<IHH", uc.mem_read(t, 8))
        if b and tw and th:
            rng.append((b, b + tw * th))
    cached, seen, bad = set(), set(), []

    def rd(u, acc, a, sz, v, _):
        if 0x08100000 <= u.reg_read(UC_ARM_REG_PC) < 0x081C0000:
            for ln in range(a & ~31, a + sz, 32):
                cached.add(ln)
                seen.add(ln)

    def op(u, acc, a, sz, v, _):
        cached.discard(v & ~31)

    def at(where):
        if cached:
            bad.append((where, len(cached), hex(min(cached))))
    hooks = [uc.hook_add(UC_HOOK_MEM_WRITE, op, begin=DCCIMVAC, end=DCCIMVAC + 3)]
    r.on_dma2d = lambda: at("dma2d")
    try:
        for _ in range(n):
            bufs = {struct.unpack("<I", uc.mem_read(r.surf, 4))[0], r.buf}
            hs = [uc.hook_add(UC_HOOK_MEM_READ, rd, begin=a, end=b - 1) for a, b in rng]
            hs += [uc.hook_add(UC_HOOK_MEM_READ, rd, begin=sb, end=sb + W * H - 1) for sb in bufs]
            r.frame()
            at("frame end")
            for h in hs:
                uc.hook_del(h)
            r.pixels()
    finally:
        for h in hooks:
            uc.hook_del(h)
        r.on_dma2d = None
    return len(seen), bad


def main():
    ok = True

    def check(c, msg):
        nonlocal ok
        print(("PASS " if c else "FAIL ") + msg)
        ok &= bool(c)

    A, B = Rig(), Rig(slicedir=dirword(D))
    for r in (A, B):
        r.screen(6)
        frames(r, 6)
    tot_m = 0
    for zoom, centre in VIEWS:
        ca, cb = [], []
        for r, c in ((A, ca), (B, cb)):
            set_view(r, zoom, centre)
            c += frames(r, 12)
        fa, fb = A.pixels(), B.pixels()
        exp, nm, nr = model(B, fa, D)
        tot_m += nm
        bad = sum(1 for i in range(W * H) if exp[i] != fb[i])
        outside = all(fa[(H - 1 - y) * W + x] == fb[(H - 1 - y) * W + x] for y in range(150) for x in range(W)
                      if not any(xa < x < xb for xa, xb, v in cols(B, D).values()))
        check(bad == 0, f"zoom {zoom} centre {centre}: frame == model ({nm} columns mirrored, {nr} R, {bad} px off)")
        check(outside, f"zoom {zoom}: every column outside the non-Forward slices == Forward")
        extra = cb[-1] - ca[-1]
        print(f"  GUI instr/frame: Forward {ca[-1]}, with Directions {cb[-1]} (+{extra}, {nm} mirrored columns)")
        # not above the build before the all-or-nothing rule (~1,880..1,950 a mirrored column: a tile lookup a column)
        check(extra <= 6000 + 1850 * nm, f"zoom {zoom}: cost ceiling (+{extra} <= 6000 + 1850 x mirrored columns)")
    # the D-cache: the mirror's reads of the surface and the tiles leave no line cached (zoom 64, and zoom 16 centre
    # 30000: slice 2 mirrored whole; zoom 37 centre 33500 is Forward + R under the all-or-nothing rule); Forward + R
    # (zoom 16 centre 28000) reads none of them. Zoom 240 centre 66400 and zoom 120 centre 47840: slice 2 narrow and
    # partly off the left edge (mirror centre near column 16 / 22), its sources in the off-screen first tile, which is
    # read only as a mirror source and in fewer than 40 columns: each source run's columns (not only its top one) leave
    # the cache. Lines read: at least least, at most most (None: no ceiling). Zoom 120: 1,125 lines with the tiles on an
    # address 16 past a multiple of 32 (2.9), 975 on a multiple of 32 (2.10: the heap starts lower), for the same pixels;
    # 825 and 675 without the first tile's.
    for zoom, centre, least, most in (VIEWS[1] + (1001, None), (16.0, 30000, 1001, None), (16.0, 28000, 0, 0),
                                      (240.0, 66400, 601, None), (120.0, 47840, 901, None)):
        set_view(B, zoom, centre)
        frames(B, 12)
        nl, bad = cache_check(B)
        check(least <= nl and (most is None or nl <= most) and not bad,
              f"zoom {zoom} centre {centre}: D-cache: {nl} SDRAM lines read by the mirror, none still cached at a "
              f"DMA2D start or a frame's end {bad[:3]}")
    # a view with no slice that is not Forward on it (slices 0..1): stock's frame at stock's cost (the words' test only)
    for r in (A, B):
        set_view(r, 16.0, 12000)
    ca, cb = frames(A, 12), frames(B, 12)
    check(A.pixels() == B.pixels() and cb[-1] - ca[-1] <= 415,
          f"no non-Forward slice on screen: Forward's pixels, +{cb[-1] - ca[-1]} instructions (<= 415, the build "
          f"before the all-or-nothing rule)")
    check(tot_m >= 200, f"Reversed slices actually mirrored ({tot_m} columns over the views)")
    # all or nothing (owner's choice, 25 Dec), slice 2 Reversed and alone on screen. Zoom 16 centre 28000: its mirror
    # centre is off screen and most sources are past the ready tiles: the whole slice Forward and one "R", nothing else
    # changed. The others: every source is ready: every column mirrored, no "R".
    for zoom, centre, want_r in ((16.0, 28000, 1), (16.0, 30000, 0), (32.0, 30000, 0), (8.0, 30000, 0),
                                 (64.0, 30000, 0)):
        ca, cb = [], []
        for r, c in ((A, ca), (B, cb)):
            set_view(r, zoom, centre)
            c += frames(r, 12)
        fa, fb = A.pixels(), B.pixels()
        exp, nm, nr = model(B, fa, D)
        xa, xb, _ = cols(B, D)[2]
        vis = sum(1 for x in range(max(xa + 1, 0), min(xb - 1, W - 1) + 1) if xa + xb - x != x)
        mx = mixed(B, fa, fb, D)
        what = f"zoom {zoom} centre {centre} (slice 2 {xa}..{xb}, {vis} columns on screen)"
        if want_r:
            check(exp == fb and nr == 1 and nm == 0 and not mx and only_r(B, fa, fb, D) and fa != fb,
                  f"{what}: sources past the tiles: Forward + R, nothing else changed, no mix {mx[:2]}")
            check(cb[-1] - ca[-1] <= 6000, f"{what}: Forward + R costs +{cb[-1] - ca[-1]} instructions (<= 6000)")
        else:
            check(exp == fb and nr == 0 and nm == vis and not mx,
                  f"{what}: every source ready: {nm} of {vis} columns mirrored, no R, no mix {mx[:2]}")
            extra = cb[-1] - ca[-1]
            check(extra <= 6000 + 1850 * nm, f"{what}: cost ceiling (+{extra} <= 6000 + 1850 x mirrored columns)")
    # the all-or-nothing edge to the column: slice 2 (frame 24000) starts 2 columns left of the first ready tile, so
    # its last column on screen (xb - 1) has its source (xa + 1) one column before that tile: Forward + R; or 1 column
    # left, that source being the tile's first column: mirrored whole. The tiles start at multiples of 80 x zoom
    # frames, so zoom 24000 / (80k - g) puts tile k g columns right of the slice's start; the centre puts that start
    # half a column from a whole one ((24000 - centre) / zoom = -200.5: no rounding edge). The source run that ends on
    # the first tile's first column is cut by that tile's own bound (no earlier tile in the list), and the column
    # after it starts a run of its own at hi, which the check pass must test too.
    for k in (3, 4):
        for g, want_r in ((2, 1), (1, 0)):
            zoom = float(np.float32(24000 / (80 * k - g)))
            centre = int(24000 + 200.5 * zoom)
            for r in (A, B):
                set_view(r, zoom, centre)
                frames(r, 12)
            fa, fb = A.pixels(), B.pixels()
            exp, nm, nr = model(B, fa, D)
            xa, xb, _ = cols(B, D)[2]
            t0 = min(t[0] for t in tiles(B))
            vis = sum(1 for x in range(max(xa + 1, 0), min(xb - 1, W - 1) + 1) if xa + xb - x != x)
            mx = mixed(B, fa, fb, D)
            what = f"zoom {zoom:.5f} centre {centre} (slice 2 {xa}..{xb}, first ready tile at {t0})"
            if want_r:
                check(t0 == xa + 2 and exp == fb and nr == 1 and nm == 0 and not mx and only_r(B, fa, fb, D),
                      f"{what}: last source one column before the tiles: Forward + R, nothing else changed {mx[:2]}")
            else:
                check(t0 == xa + 1 and exp == fb and nr == 0 and nm == vis and not mx,
                      f"{what}: last source the first tile's first column: {nm} of {vis} columns mirrored, no R")
    # the state follows the tiles, frame by frame (both surfaces): a scroll from the off-window view, then a zoom (every
    # tile drawn again): each frame all or nothing, the "R" until the last source tile is ready, then mirrored
    for zoom, centre, frm in ((16.0, 30000, (16.0, 28000)), (32.0, 30000, (16.0, 28000))):
        for r in (A, B):
            set_view(r, *frm)
            frames(r, 12)
            set_view(r, zoom, centre)
        good, seq = follow(A, B, D, 24)
        check(good and re.fullmatch(r"R+M+", seq),
              f"{frm} -> zoom {zoom} centre {centre}: every frame == model, never a mix, R until the tiles are ready, "
              f"then mirrored ({seq})")
    zoom, centre = 64.0, 7 * 12000 + 6000
    for r in (A, B):
        set_view(r, zoom, centre)
        frames(r, 12)
    st = B.store
    fa = [A.pixels()]
    A.frame(); fa.append(A.pixels())
    w0 = B.s.setting(st, 0x114)
    B.s.setting(st, 0x114, w0 | (1 << 14))      # slice 7 Reversed
    got = []
    for _ in range(2):
        B.frame(); got.append(B.pixels())
    exp, nm, _ = model(B, fa[0], {**D, 7: 1})
    check(nm > 50 and got[0] == exp and got[1] == exp, f"slice 7 -> Reversed: shown on the next frame and the one after ({nm} columns)")
    B.s.setting(st, 0x114, w0)
    got = []
    for _ in range(2):
        B.frame(); got.append(B.pixels())
    exp, _, _ = model(B, fa[0], D)
    check(got[0] == exp and got[1] == exp, "slice 7 -> Forward: back to stock's columns on the next frame")
    # playing: a hit on the pad, the mirror held frame after frame (slice 2 Reversed on screen)
    for r in (A, B):
        set_view(r, 64.0, 2 * 12000 + 6000)
        frames(r, 12)
        r.s.pad_msg(0x42, 1, 0, 60, 100)
    good, tot = True, 0
    for _ in range(12):
        A.frame(); B.frame()
        exp, nm, _ = model(B, A.pixels(), D)
        good &= exp == B.pixels()
        tot += nm
    check(good and tot > 0, f"playing: every frame == model ({tot} columns)")
    # playing, the off-window view: Forward + R on every frame, never a mix
    for r in (A, B):
        set_view(r, 16.0, 28000)
        frames(r, 12)
    good, seq = follow(A, B, D, 12)
    check(good and seq == "R" * 12, f"playing, zoom 16 centre 28000: every frame == model, Forward + R, no mix ({seq})")
    del A, B
    # 128 slices: Directions in words 1, 6 and 7 (slices 16 Reversed, 20 Glitch, 100 Random, 120 Reversed)
    D2 = {16: 1, 20: 2, 100: 3, 120: 1}
    A, B = Rig(nsl=128), Rig(slicedir=words(D2), nsl=128)
    for r in (A, B):
        r.screen(6)
        frames(r, 6)
    for zoom, centre, what in ((64.0, 27500, "slices 16 R + 20 G"), (16.0, 24750, "slice 16 R"),
                               (16.0, 150700, "slice 100 ?"), (16.0, 180750, "slice 120 R")):
        for r in (A, B):
            set_view(r, zoom, centre)
            frames(r, 12)
        fa, fb = A.pixels(), B.pixels()
        exp, nm, _ = model(B, fa, D2)
        bad = sum(1 for i in range(W * H) if exp[i] != fb[i])
        diff = sum(1 for i in range(W * H) if fa[i] != fb[i])
        check(bad == 0 and diff > 0, f"128 slices, zoom {zoom} centre {centre} ({what}): frame == model ({nm} columns "
                                     f"mirrored, {diff} px not Forward, {bad} px off)")
    del A, B
    # without bank 2: the widget keeps stock's vtable, and a project with Directions draws as one without
    NA, NB = Rig(b2=False), Rig(slicedir=dirword(D), b2=False)
    for r in (NA, NB):
        r.screen(6)
        frames(r, 6)
    same = True
    for zoom, centre in VIEWS[:3]:
        for r in (NA, NB):
            set_view(r, zoom, centre)
            frames(r, 12)
        same &= NA.pixels() == NB.pixels()
    vt = NB.r32(NB.w)
    check(same and vt == 0x080F1964, f"no BBEXTRA: stock's vtable ({vt:#x}) and stock's pixels with Directions stored")
    print("ALL PASS" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
