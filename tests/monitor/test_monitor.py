"""The title bar's CPU / RAM readout (monitor.c, bank 2; called from wavetable_b2.c wt_poll_b2) under Unicorn.

Real firmware runs for: the GUI holder's status bar (FUN_080ab614: its labels and the progress box at + 0x194), its tick
(FUN_080ab78c -> the app's status FUN_0809bbf8, on the app fields it reads), its draw (FUN_080aeaf8: the children,
FUN_080be620 the box, stock's outline / fill / text / pixel primitives) into an 8-bit layer of 320 x 240; wt_poll with
the real b2_live (bank 2 scanned, or blank: no BBEXTRA) and j3_block_b2; the readout's own update and draw; every audio
block the real duck_block (b2_live -> seqsrc_tick -> mon_block, the readout's look at the block), after the load meter
counted the block before as cpu_wait does (its sum + the load, its count + 1).
Stubbed: the app's settings store / engine position / song-mode query the status reads, the permanent allocator; in
duck_block the engine's control tick and lfo_tick / insert_tick / stretch_tick / repeat_tick (test_seqsrc.py runs its
SEQ call; their own suites run them).
C and R are the worst of the last second (2.6, asked by the owner: "C & R should show the peak values not the avg"):
before, C was the mean of the blocks since the last update and R the room at that moment.
Reference: the stock image's own status bar drawn from the same state; stock's 6 x 8 text (FUN_0808f23c) for the glyphs.
2.6: mon_draw writes the glyph bits itself on stock's 8-bit y-up surface (set-pixel FUN_0808f524 there is exactly "if
(y < h) buf[(h - 1 - y) * w + x] = colour", x unchecked); any other surface, and a glyph that leaves the surface
sideways, keeps set-pixel. Checked: edge boxes give the bytes 2.6 gave before (MON_DIGEST), and the readout's draw
costs at most MON_DRAW_MAX.
NOT checked: the unit's real clock, how it looks on the panel. R reads the two allocator pointers only: the card free
figure stock shows in red (app + 0xe988, the disk task's f_getfree; on a 128 GB card it is past 4 GB) must not touch it.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import struct
import zlib

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0

from emu import BASE, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
STOCK = "firmware/BLACKBOX-3.1.9.bin"
# the readout's part of the box's overlay draw (mon_draw less stock's FUN_080be620), "C38% R63%" at 45 %: 2.6 before the
# glyphs went straight into the surface (repo before the change, dev build), and the ceiling under it
MON_DRAW_BASE, MON_DRAW_MAX = 8_235, 7_000   # after the change: 6,089
img, stock = open(IMG, "rb").read(), open(STOCK, "rb").read()
B2 = open("out/bank2.bin", "rb").read()
W, H = 320, 240
APP = 0x24020088
GUI = 0xC0D00000
SB, BAR = GUI + 0x280 + 0x3C, GUI + 0x450
SURF_BUF, SURF, DC, REF = 0xC0200000, 0xC0300000, 0xC0300100, 0xC0300300
ENGINE, HEAP0, MASTER, J3 = 0xC0600000, 0xC0800000, 0xC0C00000, 0xC0A00000
HEAP_TOP, PERM_LOW, AUDIO_BLOCKS, METER = 0x24000088, 0x2400008C, 0x2400A58C, 0x2405FFD0
DMA2D = 0x52001000
TAG_REF = 0x080EAF38
BAR_VT = 0x080F14D8
J3H = open("src/core/j3.h").read()
sym = Emu(IMG, "out/cave.elf").sym
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def info(text):
    print("INFO " + text)


def j3_off(name):
    import re
    defs = dict(re.findall(r"#define (J3_\w+)\s+(.+?)(?:\s*/\*.*)?$", J3H, re.M))
    def ev(x):
        x = x.strip().rstrip("u")
        if x.startswith("("):
            a, b = x[1:-1].split("+")
            return ev(defs[a.strip()]) + ev(defs[b.strip()])
        return int(x.rstrip("u"), 16) if x.startswith("0x") else ev(defs[x])
    return ev(defs[name])


J3_MON, J3_BYTES = j3_off("J3_MON"), j3_off("J3_BYTES")
MON = J3 + J3_MON
M_BASE, M_INV, M_PK, M_SPAN, M_TEXT = 0, 8, 26, 34, 38     # struct mon (src/monitor/monitor.c)
EVERY, SPANS = 94, 4                                        # blocks a span (250 ms of 2.67 ms blocks); spans kept


class Rig:
    def __init__(self, image=IMG, bank2=True, screen=0x2C, title="Seq 1"):
        e = self.e = Emu(image, "out/cave.elf")
        uc = e.uc
        for a, n in ((0x00000000, 0x10000), (0x20000000, 0x80000), (0x30000000, 0x48000), (0x38000000, 0x10000),
                     (0x38800000, 0x1000), (0x58024000, 0x1000), (0x50003000, 0x1000), (0xC0000000, 0x4000000),
                     (DMA2D, 0x1000)):
            uc.mem_map(a, n)
        if not bank2:
            uc.mem_write(0x08100000, b"\xff" * len(B2))       # no BBEXTRA: an erased bank 2
        uc.mem_write(0x24000000, stock[0x080F1D80 - BASE:0x080F1D80 - BASE + 0xF8])   # .data: palette, font
        e.w32(0x24001FAC + 0xA8, DMA2D)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._dma2d, begin=DMA2D, end=DMA2D + 0xFFF)
        uc.hook_add(UC_HOOK_MEM_READ, self._dma2d_cr, begin=DMA2D, end=DMA2D + 3)
        self.heap = HEAP0
        e.stub(0x0804436C, lambda: uc.reg_write(UC_ARM_REG_R0, self.alloc(e.arg(0))))
        uc.mem_write(0x580244E0, struct.pack("<I", 1 << 28))       # the backup SRAM's clock
        e.w32(0x38800F70, MASTER)
        e.w32(0x38800F74, MASTER ^ 0x5052534D)
        e.w32(MASTER + 0x56800 + 0x3E104, J3)
        uc.mem_write(J3, bytes(J3_BYTES))
        for fn in ("lfo_tick", "insert_tick", "stretch_tick", "repeat_tick"):    # duck_block's other calls
            e.stub(e.sym[fn] & ~1)
        e.stub(0x08053164, value=0)                                # the engine's control tick
        uc.mem_write(0x2405FF70, bytes(0x60))                      # duck.c's state
        e.w32(HEAP_TOP, 0xC4000000 - 0x80000)
        e.w32(PERM_LOW, 0xC4000000 - 0x180000)                     # 1 MB between the allocators
        e.meter_up()
        # the status bar as the GUI holder builds it, and one tick of it
        st = self.alloc(0x30)
        e.call(0x08093E30, st)
        for pid, v in ((0xC0, 0), (0x86, 16)):
            e.call(0x08093EF6, st, pid, v)
        e.stub(0x08097CE8, value=st)
        e.stub(0x08097860, lambda: uc.mem_write(e.arg(0), struct.pack("<iii", 0, 0, -100)))
        e.stub(0x0809B798, value=0)
        e.stub(0x0809AD74, lambda: uc.mem_write(e.arg(2), title.encode() + b"\0"))
        uc.mem_write(GUI, bytes(0x1000))
        e.call(0x080AB614, SB, count=5_000_000)
        uc.mem_write(APP + 0x8CB8, b"\1")
        uc.mem_write(APP + 0x8CA4, bytes([screen]))
        uc.mem_write(APP + 0x10, struct.pack("<IH", TAG_REF, 0x12))
        uc.mem_write(APP + 0x18, struct.pack("<IH", TAG_REF, 0))
        e.w32(0x2400A9C0 + 0x9A74, ENGINE)
        uc.mem_write(ENGINE + 0x28D78, struct.pack("<q", (2 * 4 + 1) * 960 + 480))
        self.free(23 << 20)
        e.call(0x080AB78C, SB, 0, count=5_000_000)
        e.w32(0x24002E6C, GUI)

    def alloc(self, n):
        n = max((n + 15) & ~15, 16)
        a, self.heap = self.heap, self.heap + n
        self.e.uc.mem_write(a, bytes(n))
        return a

    def _dma2d_cr(self, uc, access, addr, size, value, _):
        cr = struct.unpack("<I", uc.mem_read(DMA2D, 4))[0]
        if cr & 1:
            uc.mem_write(DMA2D, struct.pack("<I", cr & ~1))

    def _dma2d(self, uc, access, addr, size, value, _):
        if addr != DMA2D or not value & 1:
            return
        r = lambda o: struct.unpack("<I", uc.mem_read(DMA2D + o, 4))[0]
        nlr, omar, oor = r(0x44), r(0x3C), r(0x40) & 0xFFFF
        pl, nl = (nlr >> 16) & 0x3FFF, nlr & 0xFFFF
        assert (value >> 16) & 7 == 3
        bpp = {0: 4, 1: 3, 2: 2, 3: 2, 4: 2}[r(0x34) & 7]
        for y in range(nl):
            uc.mem_write(omar + y * (pl + oor) * bpp, r(0x38).to_bytes(4, "little")[:bpp] * pl)
        uc.mem_write(DMA2D + 4, struct.pack("<I", 2))

    # ---- the state the readout reads ----
    def free(self, n):
        self.e.uc.mem_write(APP + 0xE988, struct.pack("<q", n))

    def meter(self, s, n, status=1):
        e = self.e
        e.w32(METER + 8, s)
        e.uc.mem_write(METER + 0x14, struct.pack("<H", n))
        e.uc.mem_write(METER + 0x21, bytes([status]))

    def blocks(self, k, load=None, after=None):
        """k audio blocks: the meter counts the block before (load per mille, as cpu_wait: sum + load, count + 1; None:
        the meter does not move), then the engine's duck_block; after(i) runs after block i"""
        e = self.e
        for i in range(k):
            if load is not None:
                e.w32(METER + 8, (e.r32(METER + 8) + load) & 0xFFFFFFFF)
                e.uc.mem_write(METER + 0x14, struct.pack("<H", (e.r16(METER + 0x14) + 1) & 0xFFFF))
            e.call("duck_block", ENGINE, 0, 0)
            if after:
                after(i)

    def poll(self):
        """one GUI frame's wt_poll (theme.c's compose hook): the real b2_live, then wt_poll_b2 -> mon_frame"""
        self.e.call("wt_poll", count=400_000_000)

    def text(self):
        return bytes(self.e.uc.mem_read(MON + M_TEXT, 10)).split(b"\0")[0].decode()

    def dirty(self, clear=True):
        d = self.e.r8(BAR + 0x32)
        if clear:
            self.e.uc.mem_write(BAR + 0x32, b"\0")
        return d

    def value(self, v):
        self.e.call(0x080BE784, BAR, v)

    def draw(self, full, partial):
        e = self.e
        e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
        e.uc.mem_write(SURF_BUF, bytes(W * H))
        e.uc.mem_write(DC, struct.pack("<BBHII", full, partial, 0, SURF, 0))
        e.call(e.r32((e.r32(SB) & 0xFFFFFFFF) + 4) & 0xFFFFFFFF, SB, DC, count=50_000_000)
        return bytes(e.uc.mem_read(SURF_BUF, W * H))

    def ref_text(self, text, x, y, colour=15):
        """stock's 6 x 8 text (FUN_0808f23c) at {x, y}: the reference glyphs"""
        e = self.e
        e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
        e.uc.mem_write(SURF_BUF, bytes(W * H))
        e.uc.mem_write(REF, text.encode() + b"\0")
        e.uc.mem_write(REF + 0x40, struct.pack("<4i", x, y, len(text) * 6, 8))
        e.call(0x0808F23C, REF, REF + 0x40, colour, SURF)
        return bytes(e.uc.mem_read(SURF_BUF, W * H))

    def count(self, fn, lo, hi):
        n = [0]
        h = self.e.uc.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1), begin=lo, end=hi)
        fn()
        self.e.uc.hook_del(h)
        return n[0]


def expect(cpu, ram):
    return f"C{cpu}% R{ram}%"


def ram_of(base, room):
    """R: the room between the allocators in use against the most of it seen (base)"""
    bk, uk = base >> 10, (base - room) >> 10
    return min((uk * 100 + bk // 2) // bk, 99) if bk else 99


def base_of(rig):
    return rig.e.r32(MON + M_BASE) & 0xFFFFFFFF


# ---- the image ----
B2LO = 0x08100000
check("mon_frame, mon_draw, mon_vt and mon_block link in bank 2; nothing of the readout in bank 1",
      all(s in sym and B2LO <= sym[s] < B2LO + len(B2) for s in ("mon_frame", "mon_draw", "mon_vt", "mon_block")))
if "mon_block" not in sym:
    print(f"{fails} failed")
    sys.exit(1)
vt = struct.unpack_from("<16I", B2, sym["mon_vt"] - B2LO)
st_vt = struct.unpack_from("<16I", stock, BAR_VT - BASE)
check("mon_vt: stock's progress box vtable 0x080f14d8 (fourteen entries and the two words after) with [1], the draw, ours",
      vt[0] == st_vt[0] and vt[2:] == st_vt[2:] and vt[1] == sym["mon_draw"] | 1 and st_vt[1] == 0x080BE621,
      ([hex(v) for v in vt], [hex(v) for v in st_vt]))
check(f"the J3 block has the readout's 0x30 bytes ({J3_MON:#x}; {J3_BYTES:#x} in all: 16 mod 32, so the allocations "
      f"after it keep stock's 32-byte phase)", J3_MON == 0x4650 and j3_off("J3_MON_BYTES") == 0x30
      and J3_BYTES == 0x5D70 and J3_BYTES % 32 == 16, (hex(J3_MON), hex(J3_BYTES)))

sb = lambda a, n: stock[a - BASE:a - BASE + n]
check("stock's red MB figure is the SD card's free space, not memory: the status tick formats '%dMB' (literal 0x080ab874) "
      "from the app snapshot's + 0x28, which FUN_0809bbf8 copies from app + 0xe988 (movw #0xe990; ldrd [r3, #-8]); "
      "only message 0xf of the disk task writes it, from FUN_08091b68: FUN_08042e68 -> f_getfree's clusters x sectors "
      "x 512", sb(0x080AB874, 4) == struct.pack("<I", 0x080CF2A0) and sb(0x080CF2A0, 5) == b"%dMB\0"
      and sb(0x0809BFBE, 4) == bytes.fromhex("4ef69013") and sb(0x0809BFC4, 4) == bytes.fromhex("53e90223")
      and sb(0x08045BE2, 4) == bytes.fromhex("41f055fb") and sb(0x08045BF2, 2) == bytes.fromhex("5b02"))

# ---- without BBEXTRA: stock ----
s0 = Rig(STOCK)
s0.value(450)
stock_px = (s0.draw(1, 0), s0.draw(0, 1))
n0 = Rig(bank2=False)
n0.meter(380 * 100, 100)
for _ in range(3):
    n0.poll()
    n0.blocks(EVERY, 380)
check("no bank 2: wt_poll leaves the box stock's (vtable 0x080f14d8, not marked for a redraw), duck_block's blocks "
      "and the frames leave the readout's J3 bytes untouched",
      n0.e.r32(BAR) == BAR_VT and n0.dirty() == 0 and bytes(n0.e.uc.mem_read(MON, 0x30)) == bytes(0x30),
      (hex(n0.e.r32(BAR)), n0.dirty(False)))
n0.value(450)
check("no bank 2: the title bar, both passes, pixel for pixel the stock image's",
      (n0.draw(1, 0), n0.draw(0, 1)) == stock_px)

# ---- with bank 2 ----
r = Rig()
r.value(450)
before = (r.draw(1, 0), r.draw(0, 1))
r.poll()
check("bank 2 live: the first frame puts mon_vt on the box, shows what it has (no meter report yet: C--) and asks "
      "for a redraw",
      r.e.r32(BAR) == sym["mon_vt"] and r.dirty() == 1 and r.text() == "C--% R0%" and base_of(r) == 0x100000,
      (hex(r.e.r32(BAR)), r.text()))
CARD = 0x1A_0000_0000                               # a 128 GB card with 104 GB free: the high word set
for card, what in ((-1, "-1 (the disk task has not reported: no MB figure on screen)"),
                   (CARD, "104 GB (a 128 GB exFAT card: past 4 GB, stock shows no MB figure)"),
                   (200 << 20, "200 MB (stock's red 200MB on screen)"), (0, "0 (stock's FULL)")):
    r.free(card)
    r.blocks(EVERY)
    r.poll()
    check(f"the card's free figure (app + 0xe988) at {what}: R still reads the allocators (R0%), never R--",
          r.text() == "C--% R0%", r.text())
r.free(23 << 20)
r.meter(1000, 10)
r.blocks(EVERY)
r.poll()
check("the meter's first report with no block counted since: C stays -- (no reading in the last second)",
      r.text().startswith("C--%"), r.text())


# C: the worst single block of the last four spans, per block, not a mean
loads = [384] * EVERY
loads[37] = 1250
r.dirty()
writes = []
hw = r.e.uc.hook_add(UC_HOOK_MEM_WRITE, lambda uc, acc, addr, size, value, _: writes.append(hex(addr)),
                     begin=METER, end=METER + 0x23)
for ld in loads:
    r.blocks(1, ld)
r.e.uc.hook_del(hw)
meter_before = bytes(r.e.uc.mem_read(METER, 0x24))
r.poll()
want = expect(125, 0)
check(f"C = the worst single block since (one block of 1,250 per mille among 384s -> 125 %, where the mean would read "
      f"39 %): {want!r}", r.text() == want and r.dirty() == 1, r.text())
check("the readout only reads the meter: no instruction of its blocks writes any of it (its sums, peak, late count "
      "and shown pair are cpu_wait's and Tools' own: Tools unchanged)", writes == []
      and bytes(r.e.uc.mem_read(METER, 0x24)) == meter_before, writes[:6])
shown = []
for k in range(6):
    r.blocks(EVERY - 1, 384)
    r.poll()
    t93 = (r.text(), r.dirty())
    r.blocks(1, 384)
    r.poll()
    shown.append((t93, r.text(), r.dirty()))
check("93 blocks after an update (248 ms) nothing is worked out (no redraw asked); at 94 (250 ms: 4 updates a second "
      "at most) the new figure, a redraw asked only when it changed",
      all(t93 == ((want if k == 0 else shown[k - 1][1]), 0) and d == (t != t93[0]) for k, (t93, t, d) in enumerate(shown)),
      shown)
check("the 1,250 block stays the figure for the second (here, a frame right at each span's end: the next three "
      "updates too; a frame after the next span's first block finds its slot emptied), then 384 -> 38 %",
      [t for _, t, _ in shown] == [want] * 3 + [expect(38, 0)] * 3, [t for _, t, _ in shown])
r.dirty()
r.blocks(EVERY, 384)
t = r.text()
r.poll()
check("the same figure again: not marked for a redraw (the overlay is not asked to redraw for nothing)",
      r.text() == t and r.dirty() == 0, r.text())


def flush(load, after=None):
    """four spans at one load: every slot holds it"""
    r.blocks(SPANS * EVERY, load, after)
    r.poll()


def align(load):
    """to the start of a span (the audio side's own count of blocks into it, struct mon .cnt)"""
    r.blocks((EVERY - r.e.r8(MON + M_SPAN + 1)) % EVERY, load)
    r.poll()


flush(384)
S, N = r.e.r32(METER + 8) & 0xFFFFFFFF, r.e.r16(METER + 0x14)
r.meter(300, 3)                                     # Tools drew: sum and count back to (nearly) zero
r.blocks(EVERY, 384)
r.poll()
check("Tools reset the sums (the count fell): that block is no reading, the next ones are (38 %, nothing higher)",
      r.text() == expect(38, 0), r.text())
S, N = r.e.r32(METER + 8) & 0xFFFFFFFF, r.e.r16(METER + 0x14)
r.blocks(5, 384)
r.meter(0 + 384, r.e.r16(METER + 0x14) + 1)         # torn: Tools' sum = 0 landed, its count = 0 not yet, a block added
r.blocks(1)
r.meter(384 + 384, 1)                               # then its count = 0, and the next block
r.blocks(1)
r.blocks(EVERY, 384)
r.poll()
check("a Tools reset torn by a block (sum zeroed, count not yet): no reading above the blocks' own (38 %)",
      r.text() == expect(38, 0), r.text())
r.meter(60000 * 384 % (1 << 32), 60000)
r.blocks(1)
r.meter((60000 * 384 % (1 << 32) >> 1) + 9000, 30001)  # cpu_wait past 60,000 blocks: both halved, then one block of 900 %
r.blocks(1)
r.blocks(EVERY, 384)
r.poll()
check("the 5-minute halving (the count fell to half) is no reading either", r.text() == expect(38, 0), r.text())
r.blocks(3, 384)
r.meter((r.e.r32(METER + 8) & 0xFFFFFFFF) + 2 * 9000, r.e.r16(METER + 0x14) + 2)   # two blocks counted at once
r.blocks(1)
r.blocks(EVERY, 384)
r.poll()
check("a count grown by two (a block not seen) is no reading: never a two-block sum", r.text() == expect(38, 0),
      r.text())
r.blocks(10, 384)
r.blocks(1, 1234)
r.blocks(EVERY, 384)
r.poll()
check("over 100 % shows as it is (123 %)", r.text().startswith("C123%"), r.text())
r.blocks(1, 9990)
r.blocks(EVERY, 384)
r.poll()
check("and clamps at 999 %: 10 characters at most", r.text().startswith("C999%") and len(r.text()) <= 10, r.text())
flush(385)
check("rounded to the nearest per cent: a worst block of 385 per mille reads 39 %", r.text().startswith("C39%"),
      r.text())
r.meter(0, 0, status=2)
r.blocks(EVERY)
r.poll()
check("a stopped cycle counter (Tools' --%) reads C--", r.text().startswith("C--%"), r.text())
r.meter(0, 0)
r.blocks(SPANS * EVERY)
r.poll()
check("no reading in the last four spans: C--", r.text().startswith("C--%"), r.text())
# RAM: the room between the allocators in use, against the most of it seen (1 MB here: the rig's boot)
r.meter(0, 0)
for top, low, base, what in (
        (0xC4000000 - 0x80000, 0xC4000000 - 0x180000, 1 << 20, "nothing taken since boot"),
        (0xC4000000 - 0x80000 - 0x40000, 0xC4000000 - 0x180000, 1 << 20, "256 KB of heap (an XML load)"),
        (0xC4000000 - 0x80000, 0xC4000000 - 0x180000 + 0xCCCCC, 1 << 20, "800 KB more permanent (tables)"),
        (0xC4000000 - 0x80000 - 0x20000, 0xC4000000 - 0x180000 + 0xD8000, 1 << 20, "both, nearly out"),
        (0xC3E00000, 0xC3E00000, 1 << 20, "out of room (the allocators would hang)"),
        (0xC3E00000, 0xC3E80000, 1 << 20, "crossed"),
        (0xC4000000, 0xC3E80000, 0x180000, "the heap given back past the first look: 0 % against the larger room"),
        (0xC4000000 - 0xC0000, 0xC3E80000, 0x180000, "then half of that taken")):
    r.e.w32(HEAP_TOP, top)
    r.e.w32(PERM_LOW, low)
    flush(None)                                     # four spans: no earlier room left in the window
    for card in (23 << 20, CARD, -1):
        r.free(card)
        r.blocks(EVERY)
        r.poll()
        room = max(top - low, 0)
        want_r = ram_of(base, room)
        check(f"R: {what}: {room >> 10} KB between the allocators of {base >> 10} KB -> {want_r} % (card free "
              f"{card})", r.text().endswith(f"R{want_r}%") and base_of(r) == base, (r.text(), hex(base_of(r))))
# rooms that are not a whole number of KB, against 2.5's real room after boot (1,509,824 B, test_bootmem.py): the used
# KB are rounded down, as ram_of says (rounded up, 7,169 B used would read R1%)
r.e.w32(MON + M_BASE, 1_509_824)
for room, want in ((858_496, 43), (1_502_655, 0), (1_509_824 - 1_023, 0), (1_509_824 - 15_400, 1)):
    r.free(23 << 20)
    r.e.w32(PERM_LOW, 0xC3E00000)
    r.e.w32(HEAP_TOP, 0xC3E00000 + room)
    flush(None)
    check(f"R: {1_509_824 - room:,} B used of 1,509,824 B -> R{want}% (the used KB rounded down)",
          want == ram_of(1_509_824, room) and r.text().endswith(f"R{want}%") and base_of(r) == 1_509_824,
          (r.text(), ram_of(1_509_824, room), base_of(r)))
r.e.w32(MON + M_BASE, 0x180000)
r.e.w32(HEAP_TOP, 0xC4000000)
r.e.w32(PERM_LOW, 0xC4000000 - 0x180000)
r.free(23 << 20)
flush(384)
check("(back to C38% R0%)", r.text() == expect(38, 0), r.text())
# R: the fullest the room got in the window, looked at every block - a heap taken and given back between two frames
TOP0, LOW0 = 0xC4000000, 0xC4000000 - 0x180000


def dip(i):                                         # 256 KB of heap (an XML load) over blocks 40..44 of the span
    r.e.w32(HEAP_TOP, TOP0 - 0x40000 if 40 <= i < 45 else TOP0)


align(384)
r.dirty()
r.blocks(EVERY, 384, dip)
seen_dip = []
for k in range(5):
    r.poll()
    seen_dip.append(r.text())
    r.blocks(EVERY, 384)
want_dip = ram_of(0x180000, 0x180000 - 0x40000)
check(f"R: 256 KB of heap taken for five blocks and given back before the frame: R{want_dip}% at the next update and "
      f"the next three, then R0% (the heap pointers at every frame read R0%)",
      seen_dip == [expect(38, want_dip)] * 4 + [expect(38, 0)] and base_of(r) == 0x180000, seen_dip)
r.e.w32(HEAP_TOP, TOP0 - 0x20000)
r.blocks(EVERY - 1, 384)
r.poll()
r.e.w32(HEAP_TOP, TOP0)
check("R: the room now counts too (128 KB taken in the frame's own block: R8% at once)",
      r.text() == expect(38, ram_of(0x180000, 0x180000 - 0x20000)), r.text())
r.blocks(1, 384)
flush(384)
vt = r.e.r32(BAR)
r.e.w32(BAR, 0x080F1558)                            # another widget's vtable where the box was
r.blocks(EVERY)
r.poll()
check("a box that is not stock's progress widget (another vtable) is left alone", r.e.r32(BAR) == 0x080F1558, hex(r.e.r32(BAR)))
r.e.w32(BAR, vt)

# ---- the draw ----
flush(384)
txt = r.text()
box = struct.unpack("<4i", r.e.uc.mem_read(BAR + 4, 16))
check("the box is stock's {256, 224, 63, 12}", box == (256, 224, 63, 12), box)


def overlay_check(v, label):
    r.value(v)
    full, part = r.draw(1, 0), r.draw(0, 1)
    sv = r.e.r32(BAR)
    r.e.w32(BAR, BAR_VT)
    base_full, base_part = r.draw(1, 0), r.draw(0, 1)
    r.e.w32(BAR, sv)
    n = len(txt)
    x0, y0 = 256 + (63 - (n * 6 - 1)) // 2, 224 + 2
    ref = r.ref_text(txt, x0, y0)
    fill = 256 + (min(63 * v // 1000, 63) if 0 <= v <= 1099 else 0)
    want = bytearray(base_part)
    for i, p in enumerate(ref):
        if p:
            want[i] = 14 if i % W < fill else 15
    lit = [i for i, p in enumerate(ref) if p]
    inside = all(x0 <= i % W < x0 + n * 6 - 1 and H - 1 - (y0 + 7) <= i // W <= H - 1 - y0 for i in lit)
    check(f"{label}: the full pass is stock's; the overlay is stock's box plus {txt!r} in stock's 6 x 8 glyphs, centred "
          f"(x {x0}, rows 2..9 of the box), white, black over the fill (x < {fill})",
          full == base_full and part == bytes(want) and inside and len(lit) > 40,
          (full == base_full, sum(a != b for a, b in zip(part, want)), inside))
    return full, part


playing = overlay_check(450, "playing at 45 %")
overlay_check(0, "at the loop's start (no fill)")
overlay_check(1000, "at its end (all fill)")
stopped = overlay_check(-100, "stopped (stock draws no box)")
# every column where the fill's edge can meet the text: lit pixels left of it black, from it on white
ref = r.ref_text(txt, 256 + (63 - (len(txt) * 6 - 1)) // 2, 224 + 2)
lit = [i for i, p in enumerate(ref) if p]
edge_bad = []
for f in range(256 + (63 - (len(txt) * 6 - 1)) // 2, 256 + 63):
    v = -(-(f - 256) * 1000 // 63)                  # the smallest value whose fill ends at x = f
    r.value(v)
    part = r.draw(0, 1)
    if any(part[i] != (14 if i % W < f else 15) for i in lit):
        edge_bad.append(f)
check("the fill's edge at every column of the text: black left of it, white from it on", not edge_bad, edge_bad[:5])

# ---- a figure above 80 %: red, each on its own ----
RED, RED_FILL, PALETTE = 6, 12, 0x24000000
stock_cols = set(stock_px[1]) - {0, 3, 5}          # the overlay pass: the title (3), the box (5) and the MB figure
check("stock's free-memory figure (\"23MB\") is drawn in palette 6 (#ff0000), the red the readout uses; 12 is stock's "
      "#bb2222", stock_cols == {RED} and stock[0x080F1D80 - BASE + 4 * RED:][:4] == struct.pack("<I", 0xFFFF0000)
      and stock[0x080F1D80 - BASE + 4 * RED_FILL:][:4] == struct.pack("<I", 0xFFBB2222), stock_cols)


def set_figs(rig, cpu, ram):
    """drive the real meter, blocks and room to C cpu (None: a stopped counter, --) and R ram (None: no free figure):
    four spans of it, so nothing earlier is left in the window"""
    rig.meter(0, 0, status=2 if cpu is None else 1)
    base = base_of(rig)
    rig.free(-1)                                    # no card figure: R does not need one
    rig.e.w32(HEAP_TOP, TOP0)
    rig.e.w32(PERM_LOW, TOP0 - next(base - u for u in range(0, base, 1 << 10) if ram_of(base, base - u) == ram))
    rig.blocks(SPANS * EVERY, None if cpu is None else cpu * 10)
    rig.dirty()
    rig.poll()
    return rig.text()


def red_check(cpu, ram, v, red_fill=RED_FILL, label=""):
    t = set_figs(r, cpu, ram)
    want_t = ("C--%" if cpu is None else f"C{cpu}%") + " " + f"R{ram}%"
    r.value(v)
    part = r.draw(0, 1)
    sv = r.e.r32(BAR)
    r.e.w32(BAR, BAR_VT)
    want = bytearray(r.draw(0, 1))
    r.e.w32(BAR, sv)
    x0 = 256 + (63 - (len(t) * 6 - 1)) // 2
    fill = 256 + (min(63 * v // 1000, 63) if 0 <= v <= 1099 else 0)
    sp = t.index(" ")
    for k, (tok, fig, tx) in enumerate(((t[:sp], cpu, x0), (t[sp + 1:], ram, x0 + (sp + 1) * 6))):
        hot = fig is not None and fig > 80
        for i, p in enumerate(r.ref_text(tok, tx, 224 + 2)):
            if p:
                want[i] = (red_fill if hot else 14) if i % W < fill else (RED if hot else 15)
    bad = sum(a != b for a, b in zip(part, want))
    hot = [n for n, f in (("C", cpu), ("R", ram)) if f is not None and f > 80]
    check(f"{t!r} at {v}{label}: {'+'.join(hot) or 'no figure'} red (6 on the background, {red_fill} over the fill), "
          f"the rest white / black over the fill", t == want_t and bad == 0, (t, bad))


for cpu, ram in ((80, 80), (81, 63), (63, 81), (81, 81), (80, 92), (85, 80), (None, 92), (999, 0), (None, 5),
                 (100, 98), (None, 99)):
    for v in (-100, 450, 1000):
        red_check(cpu, ram, v)
# the fill's edge inside a red figure: dark red left of it, red from it on
set_figs(r, 85, 92)
edge_bad = []
for f in range(261, 256 + 63, 3):
    red_check_v = -(-(f - 256) * 1000 // 63)
    r.value(red_check_v)
    part = r.draw(0, 1)
    ref = r.ref_text(r.text(), 261, 226)
    if any(part[i] != ((RED_FILL if i % W < f else RED)) for i, p in enumerate(ref) if p):
        edge_bad.append(f)
check("C85% R92%: the fill's edge at every third column: dark red (12) left of it, red (6) from it on", not edge_bad,
      edge_bad[:5])
# a theme gives 12 another colour: over the fill the hot figure keeps black, on the background it stays red
r.e.w32(PALETTE + 4 * RED_FILL, 0xFFFF5A1F)
for v in (-100, 450, 1000):
    red_check(85, 92, v, red_fill=14, label=" with a theme's palette 12 (#ff5a1f)")
r.e.w32(PALETTE + 4 * RED_FILL, 0xFFBB2222)
# the colour changes only with the text: crossing 80 is a new text (a redraw), the same hot figure again is not
set_figs(r, 80, 63)
set_figs(r, 81, 63)
r.dirty()
flush(810)
check("C81% again (red, same text): the box is not marked for a redraw", r.text().startswith("C81%") and r.dirty() == 0,
      r.text())
flush(800)
check("C81% -> C80% (red -> white): a new text, marked for a redraw", r.text().startswith("C80%") and r.dirty() == 1,
      r.text())
set_figs(r, 38, 63)
r.value(450)

# ---- 2.6: the glyph bits written straight into the 8-bit y-up surface: stock's set-pixel's bytes, edges included ----
# Boxes whose text rows leave the surface (above, below: set-pixel skips the row), whose glyphs leave it sideways
# (stock's arithmetic writes into the row beside: set-pixel kept there), another orientation or format (set-pixel
# kept), a smaller surface; each with the fill under the text and stopped. The bytes around the surface too.
# MON_DIGEST: the same cases on 2.6 before the change (every glyph pixel through stock's FUN_0808f524), this script.
MON_DIGEST = "294d21568f3d6b5d"
GUARD = 0x1000
EDGE = [((256, 224, 63, 12), (W, H, 5, 1)), ((256, 232, 63, 12), (W, H, 5, 1)), ((256, 236, 63, 12), (W, H, 5, 1)),
        ((100, -6, 63, 12), (W, H, 5, 1)), ((280, 100, 63, 12), (W, H, 5, 1)), ((-20, 100, 63, 12), (W, H, 5, 1)),
        ((256, 2, 63, 12), (W, H, 5, 1)), ((256, 224, 63, 12), (W, H, 5, 2)), ((256, 224, 63, 12), (W, H, 5, 0)),
        ((150, 90, 63, 12), (200, 100, 5, 1)), ((150, 40, 63, 12), (163, 60, 5, 1))]
box0 = bytes(r.e.uc.mem_read(BAR + 4, 16))
hm, lit_e = hashlib.sha256(), 0
for rect, (sw, sh, fmt, ori) in EDGE:
    for v in (450, -100):
        r.e.uc.mem_write(BAR + 4, struct.pack("<4i", *rect))
        r.value(v)
        r.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF + GUARD, sw, sh, fmt, ori, 1))
        r.e.uc.mem_write(SURF_BUF, bytes(2 * GUARD + W * H))
        r.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
        r.e.call(sym["mon_draw"], BAR, DC, count=50_000_000)
        img = bytes(r.e.uc.mem_read(SURF_BUF, 2 * GUARD + W * H))
        hm.update(img)
        lit_e += sum(1 for b in img if b in (14, 15))
r.e.uc.mem_write(BAR + 4, box0)
r.value(450)
dm = hm.hexdigest()[:16]
info(f"edge cases: digest {dm}, {lit_e} text pixels in all")
check(f"{len(EDGE)} boxes x 2 (rows off the surface, glyphs off it sideways, orientations 2 / 0, smaller surfaces): "
      f"the same bytes as 2.6 before (every glyph pixel through stock's set-pixel; MON_DIGEST)",
      dm == MON_DIGEST and lit_e > 1000, (dm, lit_e))

# ---- cost ----
lo, hi = sym["mon_frame"], sym["mon_frame"] + 0x1A0
r.blocks(5)
idle = r.count(lambda: r.e.call("mon_frame", J3), lo, hi)
r.blocks(EVERY)
upd = r.count(lambda: r.e.call("mon_frame", J3), B2LO, B2LO + len(B2))
# the audio side: mon_block's instructions in one block (nm -S gives its size), every path through it
import subprocess
mb_size = next(int(f[1], 16) for f in (l.split() for l in subprocess.run(
    ["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines())
    if len(f) == 4 and f[3] == "mon_block")
mb_lo = sym["mon_block"] & ~1
align(384)
mb_cost = {}


def cost(what, run):
    mb_cost[what] = r.count(run, mb_lo, mb_lo + mb_size)


cost("a span's first block (its slot emptied)", lambda: r.blocks(1, 384))
cost("a reading, the span's worst", lambda: r.blocks(1, 2000))
cost("a reading below it", lambda: r.blocks(1, 384))
cost("no reading (the meter did not count one)", lambda: r.blocks(1))
r.e.w32(HEAP_TOP, TOP0 - 0x1000)
cost("the room at its least yet", lambda: r.blocks(1, 384))
r.e.w32(HEAP_TOP, TOP0)
r.blocks(EVERY - 6, 384)
cost("the span's last block (the next span begins)", lambda: r.blocks(1, 384))
info(f"cost on the audio task: mon_block ({mb_size} B) a block: {mb_cost}; seqsrc_tick's call to it 3 more")
check("the audio side costs at most 48 instructions a block (mon_block, every path) and runs once a block",
      all(0 < n <= 48 for n in mb_cost.values()) and r.e.r8(MON + M_SPAN + 1) == 0, (mb_cost, r.e.r8(MON + M_SPAN + 1)))
r.value(450)
r.e.uc.mem_write(SURF, struct.pack("<IHHBBH", SURF_BUF, W, H, 5, 1, 1))
r.e.uc.mem_write(DC, struct.pack("<BBHII", 0, 1, 0, SURF, 0))
dr_all = r.count(lambda: r.e.call(sym["mon_draw"], BAR, DC), 0x08000000, 0x08200000)
r.e.w32(BAR, BAR_VT)
dr_stock = r.count(lambda: r.e.call(0x080BE620, BAR, DC), 0x08000000, 0x08200000)
info(f"cost (instructions): a GUI frame without an update {idle}; with one (every {EVERY} blocks) {upd}; "
     f"the box's overlay draw {dr_stock} stock -> {dr_all} with the readout (+{dr_all - dr_stock}, only on overlay passes)")
check("a GUI frame between updates costs under 30 instructions in mon_frame", 0 < idle < 30, idle)
check(f"the readout's part of the overlay draw costs at most {MON_DRAW_MAX:,} (2.6 before: {MON_DRAW_BASE:,}; the glyphs "
      f"written straight into the 8-bit surface, not a set-pixel call each)", dr_all - dr_stock <= MON_DRAW_MAX,
      dr_all - dr_stock)

# ---- picture: two screens' title bars, 3x (CYBERBOX), with stock's above each ----
def rgb(word):
    return tuple((((word >> s) & 0xFF) >> 3 << 3) | (((word >> s) & 0xFF) >> 5) for s in (16, 8, 0))


pal = [struct.unpack_from("<I", stock, 0x080F1D80 - BASE + 4 * i)[0] for i in range(34)]


def bar_rows(passes):
    full, part = passes
    out = []
    for y in range(20):
        row = []
        for x in range(W):
            c = part[y * W + x] or full[y * W + x]
            row.append(rgb(pal[c]) if c else rgb(pal[2]))
        out.append(row)
    return out


r2 = Rig(screen=0x12, title="Kick 808")
r2.meter(0, 0)
r2.poll()
r2.free(9 << 20)
r2.e.call(0x080AB78C, SB, 0, count=5_000_000)
r2.blocks(EVERY, 715)
r2.poll()
r2.value(820)
pics = [bar_rows(stock_px), bar_rows(playing), bar_rows((r2.draw(1, 0), r2.draw(0, 1)))]
s2 = Rig(STOCK, screen=0x12, title="Kick 808")
s2.free(9 << 20)
s2.e.call(0x080AB78C, SB, 0, count=5_000_000)
s2.value(820)
pics.insert(2, bar_rows((s2.draw(1, 0), s2.draw(0, 1))))
info(f"screen 2 (Waveform) reads {r2.text()!r}")
def write_png(out, pics):
    S, gap = 3, 4
    rows = []
    for k, p in enumerate(pics):
        rows += p + ([[(0, 0, 0)] * W] * gap if k < len(pics) - 1 else [])
    raw = bytearray()
    for row in rows:
        line = b"".join(bytes(c) * S for c in row)
        for _ in range(S):
            raw += b"\0" + line
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(out, "wb").write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W * S, len(rows) * S, 8, 2, 0, 0, 0))
                          + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))
    info(f"wrote {out}")


if os.environ.get("MON_PNG"):
    write_png(os.environ["MON_PNG"], pics)
if os.environ.get("MON_RED_PNG"):                   # C85% R63% and C40% R92%, each with the fill under it and stopped
    red_pics = []
    for cpu, ram, v in ((85, 63, 450), (85, 63, -100), (40, 92, 820), (40, 92, -100)):
        set_figs(r, cpu, ram)
        r.value(v)
        red_pics.append(bar_rows((r.draw(1, 0), r.draw(0, 1))))
    write_png(os.environ["MON_RED_PNG"], red_pics)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
