"""Stock's rectangle outline, line and doubled-glyph draws without a set-pixel call per pixel (pixels.c, bank 2;
src/screens/pixels_thunk.S; patches/pixels.py).

Real firmware runs for: stock's FUN_0808e994 / FUN_0808ea7e / FUN_0808ed4c and their set-pixel FUN_0808f524 (the
reference), the image's hooks px_rect / px_line / px_text through rename_thunk.S's dispatcher and b2_live, and pixels.c
in bank 2. Each case paints a surface over a random background - with guard bytes around it that the surface's buffer
does not own, since stock's set-pixel does not check x and a shape off the side writes into the next row or beyond -
once with stock's function and once through the hook, and every byte of the two must match.

 1. every `bl` of the three in the image goes to its hook (none is left on stock's), and the hooks' pairs are
    {stock's function, its pixels.c body};
 2. with bank 2: thousands of random outlines, lines and glyphs - inside the surface, across each edge, off it, with
    negative and zero sizes, every line direction - write exactly stock's bytes; any other surface (16-bit, the other
    orientations) goes to stock's own function;
 3. without bank 2 (erased): every call runs stock's own function and no bank 2 instruction;
 4. cost: the shapes the screens draw cost fewer instructions through the hook than stock's (whole calls, with the
    dispatcher and b2_live).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE

from emu import STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
RECT, LINE, TEXT = 0x0808E994, 0x0808EA7E, 0x0808ED4C
MEM, SURF, BUF, GUARD = 0xC0000000, 0xC00A0000, 0xC0010000, 0x10000
W, H = 320, 240
FONT, BITS, PTS = 0xC0080000, 0xC0080100, 0xC0090000
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def bl_target(img, at):
    h1, h2 = struct.unpack_from("<HH", img, at - 0x08040000)
    if h1 >> 11 != 0b11110 or h2 >> 14 != 0b11 or not (h2 >> 12) & 1:
        return None
    s = (h1 >> 10) & 1
    i1, i2 = 1 - (((h2 >> 13) & 1) ^ s), 1 - (((h2 >> 11) & 1) ^ s)
    off = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return at + 4 + off - ((1 << 25) if s else 0)


class Rig:
    def __init__(self, b2):
        e = self.e = Emu(IMAGE, "out/cave.elf")
        uc = self.uc = e.uc
        if not b2:
            uc.mem_write(0x08100000, b"\xff" * 0xE0000)
        uc.mem_map(MEM, 0x100000)
        uc.mem_map(0x38800000, 0x1000)               # backup SRAM + the RCC page: b2_live's pairing check
        uc.mem_map(0x58024000, 0x1000)
        self.n, self.b2_ran = 0, 0
        self.counting = False
        uc.hook_add(UC_HOOK_BLOCK, self._count)
        uc.hook_add(UC_HOOK_CODE, self._b2, begin=0x08100000, end=0x081DFFFF)
        self.stock_hits = {RECT: 0, LINE: 0, TEXT: 0}
        for a in self.stock_hits:
            uc.hook_add(UC_HOOK_CODE, self._stock, begin=a, end=a)
        from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
        self.md, self.nc = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}

    def _count(self, u, a, sz, _):
        if self.counting:
            k = self.nc.get((a, sz))
            if k is None:
                k = self.nc[(a, sz)] = sum(1 for _ in self.md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
            self.n += k

    def _b2(self, u, a, sz, _):
        self.b2_ran += 1

    def _stock(self, u, a, sz, _):
        self.stock_hits[a] += 1

    def surface(self, bg, w=W, h=H, fmt=5, orient=1):
        self.uc.mem_write(SURF, struct.pack("<IHHBB", BUF, w, h, fmt, orient))
        self.uc.mem_write(BUF - GUARD, bg)

    def snap(self):
        return bytes(self.uc.mem_read(BUF - GUARD, len(BG)))

    def run(self, fn, *args, stack=()):
        if stack:
            self.uc.mem_write(STACK, struct.pack(f"<{len(stack)}I", *stack))
        self.n, self.counting = 0, True
        self.e.call(fn, *args, count=40_000_000)
        self.counting = False
        return self.n


rnd = random.Random(1234)
BG = bytes(rnd.getrandbits(8) for _ in range(GUARD * 2 + W * H * 2))


def rect_case(r):
    x = rnd.choice([rnd.randint(0, W - 1), rnd.randint(-40, W + 40), 0, W - 1, rnd.randint(-70000, 70000)])
    y = rnd.choice([rnd.randint(0, H - 1), rnd.randint(-40, H + 40), 0, H - 1, rnd.randint(-70000, 70000)])
    w = rnd.choice([rnd.randint(1, W), rnd.randint(-5, 40), 1, 0, W - max(0, min(x, W - 1)), W + 3])
    h = rnd.choice([rnd.randint(1, H), rnd.randint(-5, 40), 1, 0, H + 3])
    return (x, y, w, h)


def line_case():
    def c(lim):
        return rnd.choice([rnd.randint(0, lim - 1), rnd.randint(-30, lim + 30), 0, lim - 1, rnd.randint(-20000, 20000),
                           rnd.randint(-70000, 70000)])
    x0, y0 = c(W), c(H)
    k = rnd.randrange(5)
    if k == 0:
        return (x0, y0, x0, c(H))
    if k == 1:
        return (x0, y0, c(W), y0)
    if k == 2:
        return (x0, y0, x0, y0)
    if k == 3:
        d = rnd.randint(-60, 60)
        return (x0, y0, x0 + d, y0 + rnd.choice([d, -d, d // 3 or 1]))
    return (x0, y0, c(W), c(H))


def text_case():
    fw = rnd.choice([rnd.randint(1, 24), 5, 6, 8, 12, 16, rnd.randint(25, 30), 0])
    fh = rnd.choice([rnd.randint(1, 16), 8, 11, 0])
    x = rnd.choice([rnd.randint(0, W - 2 * max(fw, 1)), rnd.randint(-30, W + 10), 0, W - 2 * max(fw, 1),
                    rnd.randint(-70000, 70000)])
    y = rnd.choice([rnd.randint(0, H), rnd.randint(-30, H + 30), rnd.randint(-70000, 70000)])
    ch = rnd.choice([rnd.randint(0x20, 0x7F), rnd.randint(0, 0xFF), 0x20, 0x7F, 0x80, 0x1F, 0x100 + 0x41])
    return fw, fh, x, y, ch


def put_font(rig, fw, fh):
    rig.uc.mem_write(FONT, struct.pack("<IHH", BITS, fw, fh))
    bpr = (fw + 7) >> 3
    rig.uc.mem_write(BITS, bytes(rnd.getrandbits(8) if rnd.random() < 0.8 else 0 for _ in range(min(0x60 * bpr * fh, 0xF000))))


def compare(rig, label, cases, call):
    """each case painted by stock and by the hook over the same background -> mismatches, (stock, hook) instructions"""
    bad, cost = [], [0, 0]
    for case in cases:
        for which in (0, 1):
            rig.surface(BG, *case.get("surf", ()))
            n = call(rig, case, which)
            cost[which] += n
            got = rig.snap()
            if which == 0:
                ref = got
            elif got != ref:
                bad.append(case)
    return bad, cost


def call_rect(rig, case, which):
    rig.uc.mem_write(PTS, struct.pack("<4i", *case["r"]))
    return rig.run(RECT if which == 0 else rig.e.sym["px_rect"], PTS, case["c"], SURF)


def call_line(rig, case, which):
    rig.uc.mem_write(PTS, struct.pack("<4i", *case["l"]))
    return rig.run(LINE if which == 0 else rig.e.sym["px_line"], PTS, PTS + 8, case["c"], SURF)


def call_text(rig, case, which):
    if which == 0:
        put_font(rig, case["fw"], case["fh"]) if case.get("new") else None
    x, y, ch = case["x"], case["y"], case["ch"]
    return rig.run(TEXT if which == 0 else rig.e.sym["px_text"], x, y, FONT, ch, stack=(case["c"], SURF))


# ---------------------------------------------------------------- 1. the sites
img = open(IMAGE, "rb").read()
stock = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
sys.path.insert(0, "patches")
rig = Rig(True)
sym = rig.e.sym
if not all(k in sym for k in ("px_rect", "px_line", "px_text", "px_pairs")):
    check("the image has the outline / line / glyph hooks (px_rect, px_line, px_text)", False, "not in out/cave.elf")
    sys.exit(1)
left, moved = [], {RECT: 0, LINE: 0, TEXT: 0}
hook = {RECT: sym["px_rect"], LINE: sym["px_line"], TEXT: sym["px_text"]}
ROLL = (0x080BCB12, 0x080BCBB8, 0x080BCDF4)    # the piano roll's grid lines: roll_line's spans (test_rollline.py)
roll = 0
for at in range(0x08040000, 0x08040000 + len(stock) - 4, 2):
    t = bl_target(stock, at)
    if t in moved:
        got = bl_target(img, at)
        if got == hook[t] & ~1:
            moved[t] += 1
        elif t == LINE and at in ROLL and "roll_line" in sym and got == sym["roll_line"] & ~1:
            roll += 1
        else:
            left.append(hex(at))
check(f"every bl of the outline / line / glyph draw goes to its hook ({moved[RECT]} / {moved[LINE]} / {moved[TEXT]} "
      f"sites, + {roll} piano roll lines on roll_line; none left on stock's)",
      not left and moved == {RECT: 40, LINE: 38, TEXT: 1} and roll == 3, (left, moved, roll))
pairs = struct.unpack("<6I", rig.uc.mem_read(sym["px_pairs"], 24))
check("the hooks' pairs: {stock's function, its pixels.c body}",
      pairs == (RECT | 1, sym["px_rect_b2"] | 1, LINE | 1, sym["px_line_b2"] | 1, TEXT | 1, sym["px_text_b2"] | 1),
      [hex(p) for p in pairs])

# ---------------------------------------------------------------- 2. with bank 2: stock's bytes
N = int(sys.argv[1]) if len(sys.argv) > 1 else 400
rects = [dict(r=rect_case(None), c=rnd.getrandbits(32)) for _ in range(N)]
lines = [dict(l=line_case(), c=rnd.getrandbits(32)) for _ in range(N)]
texts = []
for k in range(N):
    fw, fh, x, y, ch = text_case()
    texts.append(dict(fw=fw, fh=fh, x=x, y=y, ch=ch, c=rnd.getrandbits(32), new=True))
rig.b2_ran = 0
h0 = dict(rig.stock_hits)
bad_r, _ = compare(rig, "rect", rects, call_rect)
bad_l, _ = compare(rig, "line", lines, call_line)
bad_t, _ = compare(rig, "text", texts, call_text)
own = {a: 2 * N - (rig.stock_hits[a] - h0[a]) for a in h0}        # N direct stock calls + the hook calls handed on
print(f"     drawn by pixels.c itself (not handed to stock's): {own[RECT]}/{N} outlines, {own[LINE]}/{N} lines, "
      f"{own[TEXT]}/{N} glyphs (the rest: off the surface's sides, a zero-width font, ... - stock's own function)")
check(f"with bank 2: {N} outlines, {N} lines and {N} glyphs (inside, across every edge, off the surface, negative and "
      "zero sizes) write exactly stock's bytes, the guard bytes around the buffer included; most drawn by pixels.c",
      not bad_r and not bad_l and not bad_t and all(own[a] > N // 3 for a in (RECT, LINE, TEXT)),
      (bad_r[:3], bad_l[:3], bad_t[:3], own))
other = ((W, H, 5, 2), (W, H, 5, 3), (W, H // 2, 3, 1), (W, H, 5, 0))    # orientations 2 / 3 / 0, 16-bit
inr = [dict(r=(rnd.randint(0, 99), rnd.randint(0, 99), rnd.randint(1, 100), rnd.randint(1, 100)), c=9) for _ in range(40)]
inl = [dict(l=(rnd.randint(0, 199), rnd.randint(0, 99), rnd.randint(0, 199), rnd.randint(0, 99)), c=9) for _ in range(40)]
inl += [dict(l=(50, rnd.randint(0, 99), 50, rnd.randint(0, 99)), c=9) for _ in range(10)]
int_ = [dict(fw=6, fh=8, x=rnd.randint(0, 99), y=rnd.randint(0, 99), ch=rnd.randint(0x21, 0x7E), c=9, new=True) for _ in range(40)]
hits0, bad_o, n_o = dict(rig.stock_hits), [], 0
for k, sf in enumerate(other):
    for lst, fn in ((inr, call_rect), (inl, call_line), (int_, call_text)):
        for c in lst:
            b, _ = compare(rig, "other", [dict(c, surf=sf)], fn)
            bad_o += b
            n_o += 1
want = {RECT: 2 * len(inr) * len(other), LINE: 2 * len(inl) * len(other), TEXT: 2 * len(int_) * len(other)}
check(f"any other surface (orientations 0 / 2 / 3, 16-bit): all {n_o} calls through the hooks run stock's own function, "
      "and write its bytes", not bad_o and {a: rig.stock_hits[a] - hits0[a] for a in want} == want,
      (bad_o[:3], {hex(a): rig.stock_hits[a] - hits0[a] for a in want}, want))

# ---------------------------------------------------------------- 4. cost (bank 2 live)
rig.surface(BG)
SH = [("outline 300 x 18 (a list row's frame)", call_rect, dict(r=(10, 40, 300, 18), c=7)),
      ("outline 60 x 60", call_rect, dict(r=(100, 100, 60, 60), c=7)),
      ("outline 8 x 8", call_rect, dict(r=(4, 4, 8, 8), c=7)),
      ("vertical line 100 px", call_line, dict(l=(50, 20, 50, 119), c=3)),
      ("vertical line 4 px", call_line, dict(l=(50, 20, 50, 23), c=3)),
      ("vertical line 2 px", call_line, dict(l=(50, 20, 50, 21), c=3)),
      ("horizontal line 200 px", call_line, dict(l=(10, 30, 209, 30), c=3)),
      ("horizontal line 2 px", call_line, dict(l=(10, 30, 11, 30), c=3)),
      ("diagonal line 40 px", call_line, dict(l=(10, 30, 50, 60), c=3)),
      ("diagonal line 2 px", call_line, dict(l=(10, 30, 11, 31), c=3))]
rig.uc.mem_write(FONT, struct.pack("<IHH", BITS, 6, 8))
GLYPH_A = bytes([0x70, 0x88, 0x88, 0xF8, 0x88, 0x88, 0x88, 0x00]) * 0x60    # 6 x 8, one byte a row (pad 2)
rig.uc.mem_write(BITS, GLYPH_A)
SH += [("glyph 6 x 8 ('A' shape, 17 bits)", call_text, dict(x=40, y=40, ch=0x41, c=5)),
       ("glyph 6 x 8, a space", call_text, dict(x=40, y=40, ch=0x20, c=5))]
rig.uc.mem_write(BITS + 0x41 * 0, bytes(8))
slower = []
for name, fn, case in SH:
    a = fn(rig, case, 0) if fn is not call_text else rig.run(TEXT, case["x"], case["y"], FONT, case["ch"], stack=(case["c"], SURF))
    b = fn(rig, case, 1) if fn is not call_text else rig.run(sym["px_text"], case["x"], case["y"], FONT, case["ch"],
                                                              stack=(case["c"], SURF))
    print(f"     {name:40} stock {a:6}  hook {b:6}")
    if b > a and "2 px" not in name and "space" not in name:
        slower.append(name)
check("the shapes the screens draw cost fewer instructions through the hook (dispatcher and b2_live included) than "
      "stock's", not slower, slower)

# ---------------------------------------------------------------- 3. without bank 2: stock's function, every call
rig0 = Rig(False)
for c in rects + lines + texts:
    c.pop("surf", None)
bad0 = []
for lst, fn in ((rects[:120], call_rect), (lines[:120], call_line), (texts[:120], call_text)):
    for c in lst:
        b, _ = compare(rig0, "nob2", [c], fn)
        bad0 += b
check("without bank 2: every call through the hooks runs stock's own function (its bytes) and no bank 2 instruction",
      not bad0 and rig0.b2_ran == 0 and all(rig0.stock_hits[a] >= 2 * min(120, N) for a in (RECT, LINE)), (bad0[:3], rig0.b2_ran,
                                                                                               rig0.stock_hits))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
