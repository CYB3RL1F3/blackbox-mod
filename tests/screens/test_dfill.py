"""Small rectangle fills on the CPU (dfill.c, the hook in rename_thunk.S, patches/padcolour.py) under Unicorn,
on the built image, booted (fwrig.Sim), with the DMA2D modelled at register level (register to memory, as
test_ccvis.py) so stock's fills put their pixels down.
Checked: the image's bl @0x0808f95e goes to the hook (stock: FUN_08041c68), the hook's pair is {stock, dfill_b2};
400 seeded rectangles (every x alignment, 1..60 px wide, 1..24 tall, a random colour, over random pixels) and every
rect with no whole word in a row (w 1..6, every alignment, 1..240 tall: the CPU takes them all) give the
same bytes from dfill_b2 as from stock's fill, the surface around them untouched, in fewer instructions and with no
DMA2D transfer when small, larger ones stock's own fill called unchanged (HAL Init, both ConfigLayer calls, the same
transfer) for at most OVER instructions more; an L8 surface whose rows are not whole words, a non-L8 surface and a rect over
the top are stock's own call (the same bytes, the DMA2D programmed); through the dispatcher, bank 2 paired takes
dfill_b2 and unpaired stock's fill (HAL Init runs).
NOT run here: whole screens (rig frames.py: every screen frame by frame against the base, the surface and the audio
bytes equal); the unit's own timing.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random, struct
import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE

fails = 0
def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1

STOCK, OBJ, DMA2D, RAM = 0x08041C68, 0x24001FAC, 0x52001000, 0x90000000
SURF, RECT, BUF = RAM, RAM + 0x20, RAM + 0x100
img = open(fwrig.IMAGE, "rb").read()
def bl_target(at):
    h1, h2 = struct.unpack_from("<HH", img, at - 0x08040000)
    s_ = (h1 >> 10) & 1; i1 = 1 - (((h2 >> 13) & 1) ^ s_); i2 = 1 - (((h2 >> 11) & 1) ^ s_)
    imm = (s_ << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return at + 4 + (imm - (1 << 25) if s_ else imm)

s = fwrig.Sim(fwrig.IMAGE, True); assert s.ok, s.b.crashes
e, uc = s.e, s.uc
if "dfill" not in e.sym:
    check("the image has the hook (dfill)", False, "no dfill symbol: the image without this change")
    print(f"{fails} failed"); sys.exit(1)
check("bl @0x0808f95e (FUN_0808f920, orientation 1) goes to the hook", bl_target(0x0808F95E) == e.sym["dfill"] & ~1,
      hex(bl_target(0x0808F95E)))
pair = struct.unpack("<II", bytes(uc.mem_read(e.sym["rn_pairs"] + 8 * 26, 8)))
check("its pair (rn_pairs' last) is {stock's fill, dfill_b2}", pair == (STOCK | 1, e.sym["dfill_b2"] | 1), [hex(p) for p in pair])
check("dfill_b2 is in bank 2", 0x08100000 <= e.sym["dfill_b2"] < 0x081C0000)

try: uc.mem_map(RAM, 0x40000)
except Exception: pass
try: uc.mem_map(DMA2D & ~0xFFF, 0x1000)
except Exception: pass
ST = {"starts": 0, "init": 0, "layer": 0}
def d_cr(u, acc, a, sz, v, _):
    cr = struct.unpack("<I", u.mem_read(DMA2D, 4))[0]
    if cr & 1: u.mem_write(DMA2D, struct.pack("<I", cr & ~1))
def d_w(u, acc, a, sz, v, _):
    if a != DMA2D or not v & 1: return
    ST["starts"] += 1
    r = lambda o: struct.unpack("<I", u.mem_read(DMA2D + o, 4))[0]
    if (v >> 16) & 7 == 3:
        nlr, omar, oor, opf, col = r(0x44), r(0x3C), r(0x40) & 0xFFFF, r(0x34) & 7, r(0x38)
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}.get(opf, 1)
        for y in range(nl): u.mem_write(omar + y * (pl + oor) * bpp, col.to_bytes(4, "little")[:bpp] * pl)
    u.mem_write(DMA2D + 4, struct.pack("<I", 2))
uc.hook_add(UC_HOOK_MEM_WRITE, d_w, begin=DMA2D, end=DMA2D + 0xFFF)
uc.hook_add(UC_HOOK_MEM_READ, d_cr, begin=DMA2D, end=DMA2D + 3)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: ST.__setitem__("init", ST["init"] + 1), begin=0x0807AAD4, end=0x0807AAD4)
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: ST.__setitem__("layer", ST["layer"] + 1), begin=0x0807AE54, end=0x0807AE54)
POLL = {"ret": 0}
from unicorn.arm_const import UC_ARM_REG_LR as _LR
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS); nc = {}; CNT = {"n": 0}
def blk(u, a, sz, _):
    if a == 0x0807ABC2 and not POLL["ret"]:      # the DMA2D poll, whole (its wait and its clock): the time of a
        POLL["ret"] = u.reg_read(_LR) & ~1   # transfer, which the emulator does not model (as gprof)
    if POLL["ret"]:
        if a != POLL["ret"]: return
        POLL["ret"] = 0
    n = nc.get((a, sz))
    if n is None: n = nc[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    CNT["n"] += n
uc.hook_add(UC_HOOK_BLOCK, blk, begin=0x08000000, end=0x081FFFFF); uc.ctl_flush_tb()

def fill(fn, w, h, x, y, c, noise, W=320, H=240, fmt=5, bpp=1):
    uc.mem_write(SURF, struct.pack("<IHHBBH", BUF, W, H, fmt, 1, bpp))
    uc.mem_write(RECT, struct.pack("<6H", 0, 0, w, h, x, y))
    uc.mem_write(BUF, noise)
    CNT["n"] = 0; ST["starts"] = 0; ST["init"] = 0; ST["layer"] = 0; POLL["ret"] = 0   # (a tail call to the poll returns to the harness)
    ok, _ = s.call(fn, OBJ, c * 0x01010101, RECT, SURF)
    assert ok, s.b.crashes
    return bytes(uc.mem_read(BUF, len(noise))), CNT["n"], ST["starts"], ST["init"], ST["layer"]

M = 0x2405FFD0
uc.mem_write(M, struct.pack("<I", 0x43505534)); b2chk = uc.mem_read(M + 35, 1)[0]
uc.mem_write(M + 35, bytes([(b2chk & ~3) | 1]))       # bank 2 paired: the hook (dfill, the dispatcher) takes dfill_b2
OURS = e.sym["dfill"]
OVER = 80     # a larger rect: the dispatcher (b2_live) and dfill_b2's checks before stock's own fill (74 measured)
def cpu_path(w, h, x):
    head = min((4 - (x & 3)) & 3, w); words = (w - head) >> 2
    return not words or h * (16 + 6 * words) <= 256
rnd = random.Random(25)
noise = bytes(rnd.randrange(256) for _ in range(320 * 240))
same, cheaper, nodma, small, worst, large = 0, 0, 0, 0, [], []
N = 400
for k in range(N):
    w, h = rnd.randint(1, 60), rnd.randint(1, 24)
    x, y, c = rnd.randint(0, 320 - w), rnd.randint(0, 240 - h), rnd.randrange(256)
    a = fill(STOCK, w, h, x, y, c, noise)
    b = fill(OURS, w, h, x, y, c, noise)
    same += a[0] == b[0]
    if cpu_path(w, h, x):
        small += 1; cheaper += b[1] < a[1]; nodma += b[2] == 0 and b[3] == 0
        worst.append((b[1] - a[1], w, h))
    else:
        large.append(b[1] - a[1])
        cheaper += b[1] <= a[1] + OVER and b[2] == a[2] and b[3] == a[3] == 1 and b[4] == a[4] == 2   # stock's own fill
check(f"{N} rects (x every alignment, 1..60 x 1..24, random colour over random pixels): the same bytes from dfill_b2 "
      "as from stock's DMA2D fill", same == N, f"{same}/{N}")
check(f"through the hook: the {small} small ones (no whole word in a row, or rows x (16 + 6 x words) <= 256) in fewer instructions (worst saving {max(worst)[0]} instructions) and with no "
      f"DMA2D set-up; the {N - small} larger ones stock's own fill unchanged (HAL Init, both layer set-ups, the same "
      f"transfers), at most {max(large, default=0)} instructions more", cheaper == N and nodma == small,
      (cheaper, nodma, max(worst), max(large, default=0)))
edge = []
for w, h, x in ((1, 240, 0), (1, 240, 3), (2, 128, 1), (3, 85, 2), (6, 240, 1), (4, 11, 0), (4, 12, 0), (4, 64, 0),
                (4, 64, 1), (5, 51, 3), (7, 36, 1), (8, 9, 0), (8, 10, 0), (8, 32, 0), (16, 3, 0), (16, 4, 2),
                (16, 16, 2), (40, 1, 0), (44, 1, 0), (64, 4, 1), (128, 2, 3), (256, 1, 0), (255, 1, 1), (320, 240, 0),
                (320, 150, 0), (13, 7, 3), (3, 185, 1), (3, 200, 1), (3, 240, 1), (6, 240, 1), (5, 240, 2), (4, 240, 3)):
    a, b = fill(STOCK, w, h, x, 0, 77, noise), fill(OURS, w, h, x, 0, 77, noise)
    edge.append((w, h, x, a[0] == b[0], a[1], b[1], cpu_path(w, h, x), b[2] == a[2] and b[3] == a[3] and b[4] == a[4]))
es, el = [t for t in edge if t[6]], [t for t in edge if not t[6]]
check("the shapes at the limit (1 x 240 to 256 x 1, every alignment): the same bytes; the CPU's each in fewer "
      f"instructions than stock (closest: {min(t[4] - t[5] for t in es)} fewer), the {len(el)} larger ones stock's own "
      f"fill (the same DMA2D calls, at most {max(t[5] - t[4] for t in el)} instructions more)",
      all(t[3] for t in edge) and all(t[5] < t[4] for t in es) and all(t[7] and t[5] <= t[4] + OVER for t in el), edge)
# every rect with no whole word in a row (w 1..6, every x alignment, 1..240 rows): the CPU takes them all at any height,
# so each must cost fewer instructions than stock's own fill (which writes those bytes in its own byte loop after its
# DMA2D set-up) - the tall narrow ones are where a slow byte loop would lose
nw, nw_bytes, nw_dma, nw_worst = 0, 0, 0, []
for w in range(1, 7):
    for x in range(4):
        head = min((4 - (x & 3)) & 3, w)
        if (w - head) >> 2:
            continue
        for h in range(1, 241):
            a, b = fill(STOCK, w, h, x + 8, 0, 77, noise), fill(OURS, w, h, x + 8, 0, 77, noise)
            nw += 1; nw_bytes += a[0] == b[0]; nw_dma += b[2] == 0 and b[3] == 0
            nw_worst.append((b[1] - a[1], w, h, x, a[1], b[1]))
check(f"all {nw} no-word rects (w 1..6, x every alignment, h 1..240): the same bytes, no DMA2D, each in fewer "
      f"instructions than stock (closest: {-max(nw_worst)[0]} fewer, {max(nw_worst)[1:]})",
      nw == 4320 and nw_bytes == nw and nw_dma == nw and max(nw_worst)[0] < 0, (nw, nw_bytes, nw_dma, max(nw_worst)))
a, b = fill(STOCK, 8, 8, 4, 4, 9, noise), fill(OURS, 8, 8, 4, 4, 9, noise)
check(f"an 8 x 8 cell: stock {a[1]} instructions + {a[2]} DMA2D transfer (and its wait), here {b[1]} and none",
      b[1] < a[1] and b[2] == 0, (a[1:], b[1:]))
for name, kw in (("a surface whose rows are not whole words (318 wide)", dict(W=318)),
                 ("a non-L8 surface (format 2)", dict(fmt=2)),
                 ("a surface of 2 bytes a pixel field", dict(bpp=2))):
    a = fill(STOCK, 6, 5, 7, 9, 33, noise[:318 * 240], **kw)
    b = fill(e.sym["dfill_b2"], 6, 5, 7, 9, 33, noise[:318 * 240], **kw)
    check(f"{name}: stock's own call (the same bytes, HAL Init ran)", a[0] == b[0] and b[3] == 1, (a[1:], b[1:]))
a, b = fill(STOCK, 6, 30, 7, 220, 33, noise), fill(e.sym["dfill_b2"], 6, 30, 7, 220, 33, noise)
check("a rect over the top (y + h > height): stock's own call (its error path, nothing drawn)", a[0] == b[0] == noise and b[3] == a[3], (a[1:], b[1:]))
a, b = fill(STOCK, 0, 5, 7, 9, 33, noise), fill(e.sym["dfill_b2"], 0, 5, 7, 9, 33, noise)
check("a rect 0 wide: nothing drawn, nothing set (stock's first test); the dispatcher costs it under 40 instructions",
      a[0] == b[0] == noise and b[3] == 0 and b[1] < a[1] + 40, (a[1:], b[1:]))

p = fill(e.sym["dfill"], 8, 8, 4, 4, 9, noise)
check("through the dispatcher, bank 2 paired: dfill_b2 (no DMA2D set-up), stock's bytes", p[0] == a[0] if False else
      (p[0] == fill(STOCK, 8, 8, 4, 4, 9, noise)[0] and p[3] == 0), p[1:])
uc.mem_write(M + 35, bytes([(b2chk & ~3) | 2]))
q = fill(e.sym["dfill"], 8, 8, 4, 4, 9, noise)
check("... unpaired: stock's fill (HAL Init ran, a DMA2D transfer), the same bytes", q[3] == 1 and q[2] == 1 and q[0] == p[0], q[1:])
uc.mem_write(M + 35, bytes([b2chk]))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
