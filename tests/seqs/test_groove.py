"""Groove (src/seqs/groove.c) under Unicorn.

Real firmware runs for: groove_s2t / groove_t2s and their grid maths, against the patched image.
Stubbed: the settings read (FUN_08093e9c: the chosen Groove), the clock's sample <-> tick converters FUN_0804d708 /
FUN_0804d798 (identity: one sample = one tick, so what is checked is the warp itself), and stock's two swing
functions (recorded, to prove Stock hands every call to them untouched).
Checked: Stock calls stock with the same arguments; where the swung note lands for MPC / Linn/909 / SP-1200 at the
classic settings (their own ticks: 96, 48, 24 PPQN); the window (16ths, or 8ths on the SP-1200); clamping; that the
two directions are inverses on every grid point and the map never runs backwards; negative ticks; the three player
calls and seqfix's call are redirected; "Groove:" registered with four names and on the Tools Clock tab (Main until beta 1).
The kept conversion (2.10: DTCM 0x2001f7d0..0x2001f7ff, backup SRAM before): nothing found there is an answer until this
block has written it (noise, a previous block, a key that happens to match), no backup SRAM or clock register is touched.
Then the whole firmware from a power-on full of noise, two project loads, sixteen sequences, FX 3 / FX 4 and an EQ edited as
it plays: those 48 bytes are read and written by groove_s2t alone, and the output and every note-on are what they are when
the kept answer is taken away before each call.
NOT run: tempo changes on the unit, the swung note-on offset inside a block (stock behaviour, unchanged), how it feels.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import random
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, \
    UC_ARM_REG_SP

import fwrig
from emu import Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
MEMO = 0x2001F7D0                                # groove.c: the kept conversion, {answer, pad, time, clock, its words}; backup
e.uc.mem_map(0x2001F000, 0x1000)                 # SRAM (its home up to 2.9) and its clock are not mapped: reaching them faults
fw = open(IMG, "rb").read()
BLK = 0x2405FF70 + 13                            # duck.c duck_state.blk
CLOCK, OUT, TICKS = 0x24060000, 0x24061000, 0x24061100
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


state = {"groove": 0, "reads": 0, "raw": 0}
log = []


def setting():
    state["reads"] += e.arg(1) == 0x145
    e.uc.reg_write(UC_ARM_REG_R0, state["groove"] if e.arg(1) == 0x145 else 0)


e.stub(0x08093E9C, setting, value=None)


def new_block():                   # what duck_block does at the start of every audio block
    e.uc.mem_write(BLK, b"\x80")


def s2raw():                       # out = sample (identity), args: out, clk, lo, hi
    state["raw"] += 1
    e.uc.mem_write(e.arg(0), struct.pack("<II", e.arg(2), e.arg(3)))


def raw2s():                       # out = *ticks
    e.uc.mem_write(e.arg(0), bytes(e.uc.mem_read(e.arg(2), 8)))


e.stub(0x0804D708, s2raw)
e.stub(0x0804D798, raw2s)


def stock_s2t():
    log.append(("stock_s2t", e.arg(1), e.arg(2), e.arg(3)))
    e.uc.mem_write(e.arg(0), struct.pack("<q", -7))
    e.uc.reg_write(UC_ARM_REG_R0, e.arg(0))


def stock_t2s():
    log.append(("stock_t2s", e.arg(1), struct.unpack("<q", bytes(e.uc.mem_read(e.arg(2), 8)))[0]))
    e.uc.mem_write(e.arg(0), struct.pack("<q", -9))
    e.uc.reg_write(UC_ARM_REG_R0, e.arg(0))


e.stubs[0x08069C94] = lambda: (stock_s2t(), e.ret())
e.stubs[0x08069E84] = lambda: (stock_t2s(), e.ret())


def set_swing(v):
    e.uc.mem_write(CLOCK + 0x148, struct.pack("<f", v / 100.0))


def t2s(t, block=True):
    if block:
        new_block()
    e.uc.mem_write(TICKS, struct.pack("<q", t))
    e.call("groove_t2s", OUT, CLOCK, TICKS)
    return struct.unpack("<q", bytes(e.uc.mem_read(OUT, 8)))[0]


def s2t(s, block=True, clock=CLOCK):
    if block:
        new_block()
    e.call("groove_s2t", OUT, clock, s & 0xFFFFFFFF, (s >> 32) & 0xFFFFFFFF)
    return struct.unpack("<q", bytes(e.uc.mem_read(OUT, 8)))[0]


# --- Stock: untouched
state["groove"] = 0
set_swing(62)
log.clear()
a, b = t2s(1234), s2t(5678)
check("Stock: both calls go to stock's own functions with the same arguments and return theirs",
      log == [("stock_t2s", CLOCK, 1234), ("stock_s2t", CLOCK, 5678, 0)] and (a, b) == (-9, -7), (log, a, b))

# --- where the swung note lands (straight -> real), at the classic settings
cases = [
    # groove, swing number, straight tick, expected real tick, why
    (1, 50, 240, 240, "MPC 50 %: straight"),
    (1, 54, 240, 260, "MPC 54 %: 260 of 480 (54.2 %, its 96 PPQN tick)"),
    (1, 62, 240, 300, "MPC 62 %: 300 of 480 (62.5 %)"),
    (1, 66, 240, 320, "MPC 66 %: 320 = the triplet (66.7 %)"),
    (1, 75, 240, 360, "MPC 75 %: 360 (its maximum)"),
    (1, 99, 240, 360, "MPC: Swing 99 clamps to 75 %"),
    (1, 30, 240, 240, "MPC: Swing below 50 reads as straight"),
    (1, 62, 960 + 240, 960 + 300, "MPC: every pair, not just the first"),
    (1, 62, 480, 480, "MPC: pair starts stay put"),
    (2, 58, 240, 280, "Linn/909 58 %: 280 (two 48 PPQN ticks late)"),
    (2, 62, 240, 300, "Linn/909 62 %: 300 (three ticks)"),
    (2, 71, 240, 340, "Linn/909 71 %: 340 (five ticks)"),
    (3, 54, 480, 520, "SP-1200 54: the second 8th one 24 PPQN tick late"),
    (3, 58, 480, 560, "SP-1200 58: two ticks"),
    (3, 63, 480, 600, "SP-1200 63: three ticks"),
    (3, 67, 480, 640, "SP-1200 67: four ticks"),
    (3, 71, 480, 680, "SP-1200 71: five ticks, its maximum"),
    (3, 75, 480, 680, "SP-1200: Swing 75 clamps to its 71"),
    (3, 63, 240, 300, "SP-1200 63: the 16th between moves in proportion (240 -> 300)"),
    (3, 63, 960, 960, "SP-1200: the beat stays put (window = a quarter)"),
    (1, 62, -240, -180, "MPC: a negative tick (a lead-in) swings the same way"),
]
for g, v, t, want, why in cases:
    state["groove"] = g
    set_swing(v)
    got = t2s(t)
    check(f"{why}", got == want, (got, want))

# --- inverse and order: real -> straight must be the first straight tick that sounds at or after it (that is what
# makes the player's "start < horizon" test fire exactly when the swung time comes), and time never runs backwards
for g, name in ((1, "MPC-60/3K"), (2, "Linn/909"), (3, "SP-1200")):
    state["groove"] = g
    bad, back, grid = [], [], []
    for v in (54, 62, 71):
        set_swing(v)
        fwd = {t: t2s(t) for t in range(-1000, 1961)}
        back += [(v, t) for t in range(-999, 1961) if fwd[t] < fwd[t - 1]]
        for r in range(-960, 1921, 7):
            want = min(t for t in fwd if fwd[t] >= r)
            if s2t(r) != want:
                bad.append((v, r, s2t(r), want))
        grid += [(v, t, s2t(fwd[t])) for t in range(-960, 1921) if (t % 60 == 0 or t % 80 == 0) and not t - 2 <= s2t(fwd[t]) <= t]
    check(f"{name}: real -> straight = the first straight tick sounding at or after it (every 7th tick), "
          "step points (1/64, triplets) come back at most 2 ticks short and never late (stock's own swing rounds both ways "
          "too), time never runs backwards", not bad and not back and not grid,
          (bad[:3], back[:3], grid[:3]))

# --- once per block (2.5): the Groove read at the block's first conversion, kept to its end
state.update(groove=1, reads=0)
set_swing(62)
new_block()
a = t2s(240, False)
state["groove"] = 3                                # changed while the block runs: not read again
b, c = t2s(480, False), s2t(300, False)
reads_in_block = state["reads"]
d = t2s(480)                                       # the next block hears it
check("the Groove is read once per block: three conversions, one read, the whole block on MPC; the next block reads it again (SP-1200)",
      reads_in_block == 1 and (a, b, c) == (300, 480, 240) and d == 600 and state["reads"] == 2, (reads_in_block, a, b, c, d, state["reads"]))
for v, name in ((4, "4"), (7, "7"), (0x101, "0x101 (its low byte is 1)"), (0xFFFFFFFF, "-1")):
    state["groove"] = v
    log.clear()
    got = (t2s(1234), s2t(5678))
    check(f"Groove {name} (out of range) is Stock, as before: both calls to stock's functions", log == [("stock_t2s", CLOCK, 1234), ("stock_s2t", CLOCK, 5678, 0)] and got == (-9, -7), (log, got))

# --- the last conversion kept for the rest of the block
for g, want in ((0, -7), (1, 240)):
    state.update(groove=g, raw=0)
    set_swing(62)
    e.uc.mem_write(CLOCK + 0x200 + 0x148, struct.pack("<f", 0.62))
    log.clear()
    new_block()
    first = s2t(300, False)
    again = [s2t(300, False) for _ in range(3)]
    work = (len(log), state["raw"])
    other = s2t(301, False)
    back = s2t(300, False)
    work2 = (len(log), state["raw"])
    clk2 = s2t(300, False, clock=CLOCK + 0x200)
    work3 = (len(log), state["raw"])
    nxt = s2t(300)
    work4 = (len(log), state["raw"])
    conv = (1, 0) if g == 0 else (0, 1)            # Stock: stock's function; MPC: the raw converter
    check(f"{'Stock' if g == 0 else 'MPC'}: the same clock and time again in a block: the kept answer, nothing converted again; "
          "another time, another clock or a new block converts (once each)",
          first == want and again == [want] * 3 and work == conv and back == want and work2 == tuple(3 * x for x in conv)
          and clk2 == want and work3 == tuple(4 * x for x in conv) and nxt == want and work4 == tuple(5 * x for x in conv),
          (first, again, work, other, back, work2, clk2, work3, nxt, work4))
state.update(groove=1, raw=0)
set_swing(62)
new_block()
x = s2t(1 << 32 | 300, False)
y = s2t(300, False)
check("the kept answer is keyed on the whole 64-bit time (same low word, other high word: converted)", state["raw"] == 2, (x, y, state["raw"]))
state["groove"] = 0
new_block()
log.clear()
for v in (1000, 1000):
    s2t(v, False)
KEY = MEMO + 12
u32 = lambda a: e.r32(a) & 0xFFFFFFFF  # noqa: E731
check("the answer is kept in DTCM, in the last 48 bytes of eqx.h's block (0x2001f7d0: answer, then at + 12 time, clock, Swing and "
      "tempo words)",
      struct.unpack("<q", bytes(e.uc.mem_read(MEMO, 8)))[0] == -7 and [u32(KEY + 4 * k) for k in range(3)] == [1000, 0, CLOCK]
      and u32(KEY + 12) == u32(CLOCK + 0x148)
      and [u32(KEY + 16 + 4 * k) for k in range(5)] == [u32(CLOCK + 8 + 4 * k) for k in range(5)] and len(log) == 1, len(log))

# what a power-on or an earlier block left there is not an answer: the exact key of the next call with a wrong answer, noise,
# zeros, ones; the converters run, and the answer is theirs. In the block that wrote it, a key one bit off is converted again
wrong = []
rnd = random.Random(210)
for g in (0, 1):
    state["groove"] = g
    for what in ("the next call's key", "noise", "zeros", "ones"):
        state["raw"] = 0
        log.clear()
        new_block()
        want = s2t(300, False)
        full = bytes(e.uc.mem_read(MEMO, 48))
        new_block()
        e.uc.mem_write(MEMO, struct.pack("<q", 123456789) + full[8:] if what == "the next call's key" else
                       rnd.randbytes(48) if what == "noise" else bytes(48) if what == "zeros" else b"\xFF" * 48)
        got = s2t(300, False)
        if got != want or len(log) + state["raw"] != 2 or bytes(e.uc.mem_read(MEMO, 8)) != full[:8] or bytes(e.uc.mem_read(KEY, 36)) != full[12:]:
            wrong.append((g, what, got, want))
    for bit in range(9 * 32):
        state["raw"] = 0
        log.clear()
        new_block()
        s2t(300, False)
        w = e.r32(KEY + bit // 32 * 4) & 0xFFFFFFFF
        e.w32(KEY + bit // 32 * 4, w ^ 1 << bit % 32)
        if s2t(300, False) != want or len(log) + state["raw"] != 2:
            wrong.append((g, "bit", bit))
check("at a block's first conversion what the 48 bytes hold is never used: the very key of that call with a wrong answer, noise, "
      "zeros, ones; inside a block any bit of the key changed converts again", not wrong, wrong[:4])
state["groove"] = 0

# --- the kept answer is keyed on the clock words it reads: inside one audio block Note Repeat converts before the engine
# handles its messages, which rewrite the Swing (+0x148) and the tempo base (+8 .. +0x1b); the sequencer then converts the
# same time again and must get the new answer (2.4 recomputes; test_seqrpt.py runs the real case)
for g in (0, 1):
    for off, name in [(0x148, "Swing (+0x148)")] + [(8 + 4 * k, f"tempo word +{8 + 4 * k:#x}") for k in range(5)]:
        state.update(groove=g, raw=0)
        set_swing(62)
        e.uc.mem_write(CLOCK + 8, bytes(20))
        log.clear()
        new_block()
        s2t(300, False)
        old = bytes(e.uc.mem_read(CLOCK + off, 4))
        e.uc.mem_write(CLOCK + off, struct.pack("<I", struct.unpack("<I", old)[0] ^ 0x00010001))
        s2t(300, False)
        work = len(log) + state["raw"]
        s2t(300, False)
        work2 = len(log) + state["raw"]
        e.uc.mem_write(CLOCK + off, old)
        check(f"{'Stock' if g == 0 else 'MPC'}: {name} changed between two conversions of the same time in a block: "
              "converted again, then kept", work == 2 and work2 == 2, (work, work2))
state.update(groove=1, raw=0)
set_swing(62)
e.uc.mem_write(CLOCK + 8, bytes(20))

# --- the hooks and the registration in the image
def bl_target(at):
    h1, h2 = struct.unpack_from("<HH", fw, at - 0x08040000)
    s = (h1 >> 10) & 1
    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
    off = (s << 24) | ((1 - (j1 ^ s)) << 23) | ((1 - (j2 ^ s)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    if s:
        off -= 1 << 25
    return at + 4 + off


sites = {0x0805D238: "groove_s2t", 0x0805DC90: "groove_s2t", 0x0805DE58: "groove_t2s"}
check("the player's three swing calls go to the groove functions",
      all(bl_target(a) == e.sym[n] & ~1 for a, n in sites.items()), {hex(a): hex(bl_target(a)) for a in sites})
main = struct.unpack_from("<14H", fw, 0x080EED18 - 0x08040000)
clock = struct.unpack_from("<6H", fw, 0x080EEDF0 - 0x08040000)
check("Groove on the Clock tab after its four stock rows, not on Main (Main holds 12 rows at most: test_toolstabs.py)",
      list(clock[:6]) == [0xEF, 0xF0, 0x10F, 0x110, 0x145, 0] and 0x145 not in main, ([hex(x) for x in main], [hex(x) for x in clock]))
regs = []
e.stub(0x0808C0D8, lambda: regs.append((e.arg(1), e.cstr(e.arg(2)), [e.cstr(e.r32(e.arg(3) + 4 * i) & 0xFFFFFFFF)
                                                                      for i in range(e.r32(e.uc.reg_read(UC_ARM_REG_SP)))])))
e.call("groove_register", 0x24062000)
check('registered: 0x145 "Groove:" Stock / MPC-60/3K / Linn/909 / SP-1200', regs == [(0x145, "Groove:", ["Stock", "MPC-60/3K", "Linn/909", "SP-1200"])], regs)

# --- the whole firmware: who touches the 48 bytes, and the same sound and note-ons with the kept answer as without it
FN = e.sym["groove_s2t"] & ~1
FN_END = min(v & ~1 for v in e.sym.values() if FN < v & ~1 < 0x08200000)
SETTINGS, CLK = fwrig.APP + 0x8C90, 0x24037038
_boot = fwrig.Boot.boot
XML = [None]


def project(x):                    # sixteen sequences on eight pads, a send to FX 3 or FX 4 each
    for k in range(8):
        r, c = k // 4, k % 4
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>', x)
        prm = re.sub(r'\bpolymode="[^"]*"', 'polymode="2"', m.group(2))
        x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" filename="\\\\Kit\\\\g{k}.wav" type="sample">\n{m.group(1)}<params {prm}/>')
    ev = '<seqevent step="{j}" type="note" strtks="{t}" pitch="{p}" lencount="1" lentks="{n}"/>'
    for k in range(16):
        cell = f'<cell row="{k // 4}" column="{k % 4}" layer="1" seqsublayer="0" type="noteseq">'
        m = re.search(re.escape(cell) + r'(\s*<params [^\n]*/>\s*)<sequence/>', x)
        prm = m.group(1).replace('dispmode="0"', 'dispmode="1"').replace('seqpadmapdest="0"', f'seqpadmapdest="{k % 8}"') \
            .replace('seqplayenable="0"', 'seqplayenable="1"')
        x = x.replace(m.group(0), cell + prm + "<sequence>" + "".join(
            ev.format(j=j, t=j * 240 + 10 * (k % 5), p=48 + (j * 5 + k) % 24, n=120 + 60 * (j % 3)) for j in range(32)) + "</sequence>")
    for row, what, pads in ((3, 'fx3bits="8" fx3drive="300"', (1, 3, 5, 7)), (4, 'fx4depth="600" fx4feedback="500"', (2, 4, 6, 8))):
        old = f'<cell row="{row}" layer="3" type="null">\n            <params/>'
        assert old in x
        x = x.replace(old, old[:-2] + " " + what + " " + " ".join(f'fx34s{q}="400"' for q in pads) + "/>")
    return x


def scene(kept):
    touched, notes, dig, n = set(), [], [], {"in": 0, "conv": 0}

    def boot(b):
        u = b.uc
        u.reg_write(UC_ARM_REG_FPSCR, u.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)

        def who(uu, acc, a, sz, v, _):
            pc = uu.reg_read(UC_ARM_REG_PC)
            if not FN <= pc < FN_END or a < MEMO or a + sz > MEMO + 48:
                touched.add((b.stage, hex(pc), hex(a)))
        u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, who, begin=MEMO, end=MEMO + 47)
        return _boot(b)
    fwrig.Boot.boot = boot
    try:
        s = fwrig.Sim(IMG, True, {f"g{k}.wav": fwrig.wav16(12000, seed=30 + k) for k in range(8)})
    finally:
        fwrig.Boot.boot = _boot
    assert s.ok, s.b.crashes
    ee, uc = s.e, s.uc

    def entry(u, a, sz, _):
        n["in"] += 1
        if not kept:
            u.mem_write(BLK, bytes([ee.r8(BLK) & ~4]))
    uc.hook_add(UC_HOOK_CODE, entry, begin=FN, end=FN)
    for a in (0x08069C94, 0x0804D708):                 # stock's conversion, the raw one, called from groove_s2t
        uc.hook_add(UC_HOOK_CODE, lambda u, _a, _s, _d: n.__setitem__("conv", n["conv"] + (FN <= (u.reg_read(UC_ARM_REG_LR) & ~1) < FN_END)),
                    begin=a, end=a)

    def note(u, a, sz, _):
        sp = u.reg_read(UC_ARM_REG_SP)
        notes.append((s.blocks, u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2), u.reg_read(UC_ARM_REG_R3), ee.r32(sp), ee.r32(sp + 4)))
    uc.hook_add(UC_HOOK_CODE, note, begin=0x0805CEF4, end=0x0805CEF4)
    s.settle(3)
    if XML[0] is None:
        XML[0] = project(s.save_project()[2].decode())
    for load in range(2):                              # the second one over the first, playing
        assert s.request_load(XML[0].encode())[0]
        for _ in range(40):
            assert s.step(gui=True), s.b.crashes
        mem, i, w = bytes(uc.mem_read(0xC0000000, 0x2000000)), 0, struct.pack("<I", 0x080D0744)
        seqs = {}
        while (i := mem.find(w, i)) >= 0:              # the sequences' objects (the last ones are this load's), set playing
            if i % 4 == 0 and struct.unpack_from("<I", mem, i + 0x18)[0] & ~0x303 == 0x10000:
                seqs[struct.unpack_from("<I", mem, i + 0x18)[0] & 0x303] = 0xC0000000 + i
            i += 4
        now = struct.unpack("<q", uc.mem_read(CLK, 8))[0]
        s.call(0x08069C94, 0x24063F00, CLK, now & 0xFFFFFFFF, now >> 32, on="audio")
        t = struct.unpack("<q", uc.mem_read(0x24063F00, 8))[0]
        for k, q in sorted(seqs.items()):
            uc.mem_write(q + 0x58, b"\1"); uc.mem_write(q + 0x30, b"\1"); uc.mem_write(q + 0x60, b"\0")
            uc.mem_write(q + 0xC20, struct.pack("<I", q + 0x320))
            uc.mem_write(q + 0x320 + 0x38, struct.pack("<q", t + 20 + 3 * (k & 3) + 7 * (k >> 8)))
            uc.mem_write(q + 0x320 + 0x14, b"\0\0\0\0")
        for b in range(48):
            if b % 12 == 0:
                s.setting(SETTINGS, 0x145, (b // 12 + load) % 4)
                uc.mem_write(CLK + 0x148, struct.pack("<f", (0.62, 0.5, 0.71, 0.58)[b // 12]))
            assert s.audio_block() and s.disk_step(), s.b.crashes
            dig.append(hashlib.sha256(s.out()).hexdigest())
            if b % 8 == 0:
                assert s.gui_frame(), s.b.crashes
    return touched, notes, dig, n, len(seqs)


A, B = scene(True), scene(False)
print(f"  (whole firmware: {A[4]} sequences, {len(A[1])} note-ons; {A[3]['in']} conversions asked, {A[3]['conv']} made, {B[3]['conv']} without "
      f"the kept answer; output {hashlib.sha256(''.join(A[2]).encode()).hexdigest()[:12]})")
check("whole firmware (RAM noise at power-on, two project loads, 16 sequences, FX 3 / FX 4): the 48 bytes are read and written by "
      "groove_s2t alone, from the reset on", not A[0] and not B[0], sorted(A[0] | B[0])[:5])
check("... the output of every block and every note-on are the same when each conversion is made again", A[1:3] == B[1:3] and len(A[1]) > 100
      and len(set(A[2])) >= 0.8 * len(A[2]), (len(A[1]), len(B[1]), sum(p != q for p, q in zip(A[2], B[2])), len(set(A[2])), len(A[2])))
check("... and the kept answer does save conversions", A[3]["in"] == B[3]["in"] == B[3]["conv"] and A[3]["conv"] <= 0.6 * B[3]["conv"], (A[3], B[3]))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
