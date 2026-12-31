"""A Slicer / ChopShop slice's Direction (2.6): the engine side (stretch_dsp.c dir_latch / dir_read / fetch_rev /
fetch_glitch, reached through bank 1's stretch_read for every Slicer read), under Unicorn on the built image.

Real firmware runs for: the clip reader's patched call clip_read_b -> clip_read -> read_any -> stretch_read (bank 1) ->
str_clip (bank 2) -> the Direction code, stock's kernel FUN_080603ec, its reverse FUN_0805fa24, stock's own clip reader
FUN_080662e4 (the reference, called directly), the machine reader (filter_dsp.c), the Cyclic model, stock's settings get.
Stubbed: the sample object (length, stereo, fetch: a synthetic 96,000-frame file, or a VIRTUAL source built here), the
streamer's hint (recorded).
Checked:
  FORWARD (the default, and every slice whose bits are 0): sample for sample, used and frac, the very read stock's own
    reader FUN_080662e4 gives (Stretch Stock, mono and stereo, rates 1 / 0.9187 / 1.26, first / middle / last slice), with
    no Direction words and with every other slice of the pad set to Reversed / Glitch / Random; Cyclic (a marker slice)
    and a machine Fidelity: the same with and without the words.
  REVERSED: the read over the real file equals the read of the same image playing Forward over the slice mirrored in a
    Python-built source (frame v = file frame S + E - 1 - v): Stock (stereo and mono, three rates), Cyclic, a machine.
  GLITCH: equals Forward over the loop built in Python: L = int(360000 / tempo x rate) frames clamped to 192 .. the
    slice, linear fades of min(48, L / 4) frames at each loop point after the first pass (tempo 120 and 97, rates 1 /
    1.26, a 150-frame slice, 166- and 190-frame slices (fades 41 / 47), a machine).
  LATCH: a Direction changed mid-slice changes no sample until the next trigger; the next trigger plays the new one.
  RANDOM: over 3,000 triggers each of Forward / Reversed / Glitch within 1/3 +- 3 %, stock's rand() never called.
    A trigger's roll holds for its whole slice (40 triggers of 30 blocks, each equal to ONE whole reference).
  TWO SEGMENTS of one pad (a retrigger / ratchet / Note Repeat tail): each keeps its own latch.
  MODEL PATHS for Reversed: Cyclic with no marker (Sync off), the last slice (SEG_END set), and stock's fallbacks
    (another model picked mid-slice, a model switched on mid-slice) all play the mirrored slice.
  GLITCH L truncates (110 / 133 BPM).
  EVERY SLICE: Reversed on each of slices 0 .. 7 equals its mirror (a slice ends where the next starts, the last at the
    file's end); Glitch on slices 6 and 7 equals the loop, at 12,000 frames and at 1,000 (L = the slice).
  LIVE EDITS: a pitch turned back to rate 1.0 mid-slice (a fraction left) keeps Reversed / Glitch exact; the sounding
    slice's start marker moved mid-note (Waveform edit, re-chop) keeps its direction (equal to the unedited run, never
    Forward) and the next trigger takes the new start; moved FORWARD onto the head's frame grid (rates 1.0 / 2.0) the
    head reaching it neither restarts, re-rolls nor re-loops the note; stock's re-sync rewriting SEG_SLICE mid-note
    (Sync toggled) keeps the note's direction; slices played in order in one segment still each latch.
  ROUND 4 (the trigger is a spawn's first read: every spawn clears the segment's +0x3c word, patches/filter.py; this
    rig's spawns write it as stock's do): the prover's gaps6 (a slice replayed in the same segment after its start
    moved into the old note's last read window re-latches the new bounds), Sync re-index at rates 0.9187 / 1.26 and
    with the pitch turned mid-note (no flip, no re-roll), a retrigger at a start moved ahead of the head (+40 / +1,000),
    a re-chop mid-note, the fade-in counter folded (voice start) or not, a later read put back on the start (no spawn)
    keeps the latch, a file shortened mid-note (no fetch past its end), Glitch's 192-frame floor (300 BPM x 0.125,
    399 BPM x 0.2), stock's rand() seed word untouched by Random, the two spawns' word stores in the image.
  WITHOUT BANK 2 (payload erased): a slice set to Reversed reads exactly as stock's reader.
  COST (instructions a 128-frame read): Forward within 460 of stock's reader (the base's wrapper alone: 257), its
    trigger read within 1,500; Reversed at rate 1 under 2,000; Glitch at rate 1 under 4,000. Round 4, a 110-entry pad
    store, a later note: Forward with no Direction word within 257 + 15 a read and 257 + 45 a trigger; a Forward slice
    on a pad with 1 / 8 words within 257 + 60 / 257 + 135 a trigger.
  CPU PASS (Reversed / Glitch, bit-identical): bank 2's rev_words equals stock's reverse byte for byte; Reversed at
    rate 1 mean <= 900 / max <= 1,050, at 1.26 <= 9,850 / 10,000; Glitch at rate 1 <= 650 / 2,100, at 1.26 <= 9,450 /
    10,900 (the pass before: 1,402 / 1,563, 10,440 / 10,588, 2,056 / 3,192, 11,299 / 12,442).
  128 SLICES (750-frame slices): Reversed / Glitch on slices 8, 9, 15, 16, 17, 31, 47, 63, 64, 80, 100, 112, 127 (every word 0..7; one word at a time;
    15 / 127 Glitch are negative words) equal the Python-built mirror / loop and differ from Forward, on the first
    read's fast check (dhot 0) and on dir_latch's read (another segment of the pad latched); Random on slice 63 (bit 31
    set) with fixed seeds: every roll is (x >> 8) % 3 of xorshift32 and plays that direction's reference.
NOT run: the card's streaming latency for a reversed slice on blocks not yet loaded (hardware: the hints are counted).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R11, UC_ARM_REG_S0, UC_ARM_REG_SP

from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  {detail}"))
    fails += 0 if cond else 1


H = open("src/chop/slicedir.h").read()
import re
IDS = {k: int(v, 16) for k, v in re.findall(r"#define (P_DIRW\d|P_DIR)\s+(0x[0-9a-f]+)", H)}
WORDS = [IDS.get(f"P_DIRW{k}", 0) for k in range(8)]
check("slicedir.h names P_DIR and 8 words", len(IDS) == 9, IDS)

PAD, SRC, SCR, OUT, SCRD, SCRR, OUTD, OUTR, ARR, VARS, LIST = (0x24060000, 0x24061000, 0x24062000, 0x24062100,
    0x24064000, 0x24066000, 0x24068000, 0x2406A000, 0x24073000, 0x24062200, 0x24074000)
APP_PADS = 0x24020088 + 0x1840
VOICE = PAD + 0x260 + 0x410
MASTER, AREA = 0xC0000000, 0xC0100000
SEG = PAD + 0x30
N = 128
LEN = 96000
O_TEMPO, O_MK, O_DMAGIC, O_RNG, O_DL = 0x1B8, 0x538E8, 0x57668, 0x5766C, 0x57670
Q = 6                                            # row 1, col 2
STORE = APP_PADS + 1 * 0xF0 + 2 * 0x30
RAND = 0x080C89D4

left, right = [], []
for i in range(LEN):
    k = i % 6000
    hit = np.exp(-k / 600.0) * np.sin(2 * np.pi * 180 * k / 48000)
    left.append(0.4 * hit + 0.2 * np.sin(2 * np.pi * 330 * i / 48000) + 1e-6 * i)
    right.append(0.4 * hit + 0.2 * np.sin(2 * np.pi * 440 * i / 48000) - 1e-6 * i)
LA, RA = np.array(left, dtype=np.float32), np.array(right, dtype=np.float32)


class Rig:
    def __init__(self, b2=True):
        e = self.e = Emu(IMG, ELF)
        if not b2:
            e.uc.mem_write(0x08100000, b"\xff" * 0x40000)          # BBEXTRA.BIN never written
        self.virt, self.stereo, self.hints, self.fetches = None, 1, [], 0
        e.stub(0x08063634, self._fetch)
        e.stub(0x08063608, self._fetch2)
        e.stub(0x080636F0, value=LEN)
        e.stub(0x08063790, lambda: e.uc.reg_write(UC_ARM_REG_R0, self.stereo))
        e.stub(0x0806375C, lambda: self.hints.append(e.arg(1)))
        e.uc.mem_map(0x38800000, 0x1000)
        e.uc.mem_map(0x58024000, 0x1000)
        e.uc.mem_map(0xC0000000, 0x200000)
        e.w32(0x580244E0, 1 << 28)                                  # backup SRAM clock on (bank 2 finds the block)
        e.w32(PAD + 0x24, SRC)
        e.w32(PAD + 0x18, 1 << 8 | 2)
        e.uc.mem_write(MASTER, b"\xa5" * 0x94910)
        e.uc.mem_write(AREA, b"\xa5" * 0x80000)
        e.w32(0x38800F70, MASTER)
        e.w32(0x38800F74, MASTER ^ 0x5052534D)
        e.w32(MASTER + 0x94900, AREA)
        e.w32(0x2405FF54, MASTER)                                    # master_alloc's own copy of it, as at every boot (master.c MB_CACHE)
        e.meter_up()
        self.cnt, self.counting, self.rands = 0, False, 0
        e.uc.hook_add(UC_HOOK_CODE, self._count)
        e.uc.hook_add(UC_HOOK_CODE, self._rand, begin=RAND, end=RAND)
        self.slices([i * 12000 for i in range(8)])

    def _count(self, uc, a, s, u):
        if self.counting:
            self.cnt += 1

    def _rand(self, uc, a, s, u):
        self.rands += 1

    def src(self, chan, p):
        a = LA if chan == 0 else RA
        if self.virt is None:
            return float(a[p]) if 0 <= p < LEN else 0.0
        return self.virt(a, p)

    def _fetch(self):
        e = self.e
        dst, n, pos = e.arg(1), e.arg(2), e.arg(3)
        pos = pos - (1 << 32) if pos >> 31 else pos
        self.fetches += 1
        e.uc.mem_write(dst, struct.pack(f"<{n}f", *[self.src(0, p) for p in range(pos, pos + n)]))

    def _fetch2(self):
        e = self.e
        l, r, n, pos = e.arg(1), e.arg(2), e.arg(3), e.r32(e.uc.reg_read(UC_ARM_REG_SP))
        pos = pos - (1 << 32) if pos >> 31 else pos
        self.fetches += 1
        e.uc.mem_write(l, struct.pack(f"<{n}f", *[self.src(0, p) for p in range(pos, pos + n)]))
        e.uc.mem_write(r, struct.pack(f"<{n}f", *[self.src(1, p) for p in range(pos, pos + n)]))

    def slices(self, sl):
        self.sl = sl
        for i, s0 in enumerate(sl):
            self.e.w32(LIST + 4 * i, s0)

    def bounds(self, k):
        return self.sl[k], (self.sl[k + 1] if k + 1 < len(self.sl) else LEN)

    def store(self, model=0, interp=0, words=None):
        ents = [(0x14C, model), (0xF1, interp)] + [(WORDS[k], v) for k, v in sorted((words or {}).items())]
        self.e.uc.mem_write(ARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in ents))
        self.e.w32(STORE + 4, ARR)
        self.e.uc.mem_write(STORE + 10, struct.pack("<H", len(ents)))
        for _ in range(16):
            self.e.call("stretch_tick")

    def pad(self, slicer=1, playthru=0, sync=1):
        e = self.e
        e.uc.mem_write(PAD + 0x1F5, bytes([sync]))
        e.uc.mem_write(PAD + 0x254, bytes([slicer, playthru, 1]))
        e.w32(PAD + 0x24C, LIST)
        e.w32(PAD + 0x250, len(self.sl))
        e.w32(PAD + 0x210, 16)
        e.w32(PAD + 0x220, 0xF0000)

    def read(self, pos, rate, segi, direct=False):
        e = self.e
        fr = SEG + segi * 0x70 + 0x1C
        for buf, d, rr in ((SCR, SCRD, SCRR), (OUT, OUTD, OUTR)):
            e.uc.mem_write(buf, struct.pack("<IIIIBB", 4096, 4096, d, rr, 0, self.stereo))
        for a in (OUTD, OUTR, SCRD, SCRR):
            e.uc.mem_write(a, b"\x5a" * (4 * N))
        e.uc.mem_write(VARS, struct.pack("<iI", 0, 0))
        e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", rate))[0])
        for k, v in enumerate((N, VARS, fr, SCR, OUT, VARS + 4)):
            e.w32(STACK + 4 * k, v)
        e.uc.reg_write(UC_ARM_REG_R11, VOICE)
        self.counting, self.cnt = True, 0
        if direct:
            e.call(0x080662E4, PAD, VOICE + 0x14C, pos, 0, count=50_000_000)
        else:
            e.call("clip_read_b", PAD, 0, pos, 0, count=50_000_000)
        self.counting = False
        ok = e.uc.reg_read(UC_ARM_REG_R0)
        used, res = struct.unpack("<iI", e.uc.mem_read(VARS, 8))
        nfrac = struct.unpack("<f", e.uc.mem_read(fr, 4))[0]
        dl, dr = (OUTD, OUTR) if res == OUT else (SCRD, SCRR)
        out = bytes(e.uc.mem_read(dl, 4 * N)) + (bytes(e.uc.mem_read(dr, 4 * N)) if self.stereo else b"")
        return ok, used, nfrac, out, self.cnt

    def latches_clear(self):
        self.e.w32(AREA + O_DMAGIC, 0)

    def play(self, k, rate, blocks, segi=0, direct=False, mk=None, each=None, start=None):
        """slice k from its trigger: per block (ok, used, frac), the samples, the instruction counts"""
        e = self.e
        for qq in range(16):
            for i in range(4):
                e.uc.mem_write(AREA + O_MK + (qq * 4 + i) * 16 + 12, bytes([0]))
        if mk:
            e.uc.mem_write(AREA + O_MK + (Q * 4 + segi) * 16, struct.pack("<iiiBB", mk[0], mk[1], mk[2], 1, 0))
        s = SEG + segi * 0x70
        pos = self.sl[k] if start is None else start
        e.uc.mem_write(s, bytes([1, 0]))
        e.uc.mem_write(s + 0x3C, bytes(4))                      # the spawn's flag word (patches/filter.py)
        e.uc.mem_write(s + 8, struct.pack("<qq", pos, 0))
        e.uc.mem_write(s + 0x1C, struct.pack("<f", 0.0))
        e.w32(s + 0x34, k)
        uf, data, cost = [], b"", []
        for b in range(blocks):
            if each:
                each(b)
            ok, used, frac, out, c = self.read(pos, rate, segi, direct)
            uf.append((ok, used, frac))
            data += out
            cost.append(c)
            pos += used
            e.uc.mem_write(s + 8, struct.pack("<q", pos))
        return uf, data, cost


def word_of(k, d):
    return {k >> 4: d << ((k & 15) * 2)}


def others(k, d=1):
    """every slice of 0..127 but k set to Reversed / Glitch / Random in turn (d = the first)"""
    w = {}
    for j in range(128):
        if j != k:
            w[j >> 4] = w.get(j >> 4, 0) | ((1 + (j + d) % 3) << ((j & 15) * 2))
    return {i: (v - (1 << 32) if v >> 31 else v) for i, v in w.items()}


def signed(w):
    return {i: (v - (1 << 32) if v >> 31 else v) for i, v in w.items()}


def rev_virtual(S, E):
    def v(a, p):
        q = S + E - 1 - p
        return float(a[q]) if S <= p < min(S + E, LEN) and 0 <= q < LEN else 0.0
    return v


def glitch_len(tempo, rate, S, E):
    t = np.float32(tempo) if 20.0 < tempo < 400.0 else np.float32(120.0)
    L = int(np.float32(np.float32(360000.0) / t) * np.float32(rate))
    L = max(L, 192)
    L = min(L, E - S)
    return max(L, 1)


def glitch_virtual(S, L):
    F = min(48, L // 4)
    inv = np.float32(1.0) / np.float32(F) if F else np.float32(0)

    def v(a, p):
        if p < S:
            return float(a[p]) if 0 <= p < LEN else 0.0
        o = (p - S) % L
        q = S + o
        x = np.float32(a[q]) if 0 <= q < LEN else np.float32(0)
        if F:
            if L - o < F:
                return float(x * (np.float32(L - o) * inv))
            if o < F and p - S >= L:
                return float(x * (np.float32(o) * inv))
        return float(x)
    return v


r = Rig()
r.pad()
e = r.e
check("the Direction code is in bank 2 (str_clip reaches dir_latch / dir_read; chop_dir_set exists)",
      "chop_dir_set" in e.sym and "slicedir_word" in e.sym and e.sym["slicedir_word"] >= 0x08100000,
      sorted(k for k in e.sym if "dir" in k)[:10])
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
RATES = (1.0, 0.9187, 1.26)

# ---- FORWARD: stock's own reader, sample for sample
bad, worst_f, worst_t = [], 0, 0
for stereo in (1, 0):
    r.stereo = stereo
    for rate in RATES:
        for k in (0, 3, 7):
            for words in (None, others(k)):
                r.store(0, 0, words)
                r.latches_clear()
                a = r.play(k, rate, 12)
                b = r.play(k, rate, 12, direct=True)
                if a[0] != b[0] or a[1] != b[1]:
                    bad.append((stereo, rate, k, words is not None))
                worst_t = max(worst_t, a[2][0] - b[2][0])
                worst_f = max(worst_f, max(x - y for x, y in zip(a[2][1:], b[2][1:])))
check(f"Forward, Stretch Stock: stock's reader FUN_080662e4 sample for sample, used and frac (stereo / mono x 3 rates x "
      f"3 slices, without words and with every other slice set: 36 runs of 12 blocks)", not bad, bad)
check(f"cost, Forward: within 460 instructions of stock's reader a read ({worst_f}; the base's own wrapper clip_read -> "
      f"read_any -> stretch_read costs 257), its trigger read within 1,500 ({worst_t}; + 7 a store entry on the unit)",
      worst_f <= 460 and worst_t <= 1500, (worst_f, worst_t))
r.stereo = 1
for model, interp, label in ((3, 0, "Cyclic, a marker slice"), (0, 2, "a machine Fidelity (SP-1200 class)")):
    bad = []
    for rate in (1.0, 1.26):
        S, E = r.bounds(3)
        mk = (S, E - S, int((E - S) / 1.1)) if model == 3 else None
        r.store(model, interp, None)
        r.latches_clear()
        a = r.play(3, rate, 12, mk=mk)
        r.store(model, interp, others(3))
        r.latches_clear()
        b = r.play(3, rate, 12, mk=mk)
        if a[:2] != b[:2]:
            bad.append(rate)
    check(f"Forward, {label}: the same with and without the other slices' Directions", not bad, bad)

# ---- REVERSED: Forward over the mirrored slice
def vs_virtual(label, k, d, rate, blocks, model=0, interp=0, virt=None, stereo=1, tempo=120.0, ref_model=None, latch=None):
    r.stereo = stereo
    e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", tempo))
    S, E = r.bounds(k)
    mk = (S, E - S, int((E - S) / 1.1)) if model == 3 else None
    r.store(model, interp, signed(word_of(k, d)))
    r.latches_clear()
    r.virt = None
    a = r.play(k, rate, blocks, mk=mk)
    if latch:
        latch()
    rm = model if ref_model is None else ref_model
    r.store(rm, interp, None)
    r.latches_clear()
    r.virt = virt
    b = r.play(k, rate, blocks, mk=mk if rm == 3 else None)
    r.virt = None
    same = a[0] == b[0] and a[1] == b[1]
    nz = sum(1 for x in np.frombuffer(a[1], np.float32) if x != 0)
    check(f"{label}: == Forward over the Python-built source ({blocks} blocks, {nz} non-zero samples)", same and nz > 0,
          f"uf same {a[0] == b[0]}")
    return a


for stereo in (1, 0):
    for rate in RATES:
        S, E = r.bounds(3)
        a = vs_virtual(f"Reversed, Stock, {'stereo' if stereo else 'mono'}, rate {rate}", 3, 1, rate, 100,
                       virt=rev_virtual(S, E), stereo=stereo)
S, E = r.bounds(7)
vs_virtual("Reversed, Stock, the last slice (E = the file's end)", 7, 1, 1.0, 100, virt=rev_virtual(S, E))
S, E = r.bounds(3)
vs_virtual("Reversed, Cyclic (marker slice), rate 1", 3, 1, 1.0, 100, model=3, virt=rev_virtual(S, E))
vs_virtual("Reversed, Cyclic (marker slice), rate 0.9187", 3, 1, 0.9187, 100, model=3, virt=rev_virtual(S, E))
vs_virtual("Reversed, machine Fidelity, rate 1", 3, 1, 1.0, 60, interp=2, virt=rev_virtual(S, E))
vs_virtual("Reversed, machine Fidelity, rate 1.26", 3, 1, 1.26, 60, interp=2, virt=rev_virtual(S, E))
r.hints.clear()
r.store(0, 0, signed(word_of(3, 1)))
r.latches_clear()
r.play(3, 1.0, 20)
check(f"Reversed asks the streamer for the slice's end at the trigger and the blocks behind each read "
      f"({len(r.hints)} hints over 20 reads, the first {r.hints[:1]})", len(r.hints) == 21 and r.hints[0] == E - 0x4000 - 8,
      r.hints[:3])

# ---- GLITCH
for tempo, rate in ((120.0, 1.0), (120.0, 1.26), (97.0, 1.0), (1000.0, 1.0)):
    S, E = r.bounds(3)
    L = glitch_len(tempo, rate, S, E)
    def latch(L=L):
        ds = struct.unpack("<iiiiBB", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 18))
        check(f"  latched: Glitch, slice {ds[3]} {ds[0]}..{ds[1]}, L {ds[2]}, fade {ds[5]}",
              ds == (S, E, L, 3, 2, min(48, L // 4)), ds)
    vs_virtual(f"Glitch, Stock, tempo {tempo}, rate {rate} (L {L})", 3, 2, rate, 60, virt=glitch_virtual(S, L),
               tempo=tempo, latch=latch)
S, E = r.bounds(3)
vs_virtual("Glitch, machine Fidelity, rate 1", 3, 2, 1.0, 40, interp=2, virt=glitch_virtual(S, glitch_len(120, 1, S, E)))
vs_virtual("Glitch on Cyclic (marker slice): the model bypassed, stock's kernel over the loop", 3, 2, 1.0, 40, model=3,
           ref_model=0, virt=glitch_virtual(S, glitch_len(120, 1, S, E)))
r.slices([0, 12000, 12150, 24000, 36000])
r.pad()
S, E = r.bounds(1)
vs_virtual("Glitch, a 150-frame slice (L = the slice, fade 37)", 1, 2, 1.0, 10, virt=glitch_virtual(S, glitch_len(120, 1, S, E)))
vs_virtual("Reversed, a 150-frame slice", 1, 1, 1.0, 10, virt=rev_virtual(S, E))
for ln, F in ((166, 41), (190, 47)):                  # the fades where F x (1 / F) != 1.0f: every gain counts
    r.slices([0, 12000, 12000 + ln, 24000, 36000])
    r.pad()
    S, E = r.bounds(1)
    for rate in (1.0, 1.26):
        vs_virtual(f"Glitch, a {ln}-frame slice (fade {F}), rate {rate}", 1, 2, rate, 10,
                   virt=glitch_virtual(S, glitch_len(120, rate, S, E)))
r.slices([i * 12000 for i in range(8)])
r.pad()
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))


# ---- EVERY SLICE: a slice's end is the next slice's start, the file's end only for the last (dir_latch ds->e). Reversed
# on each of slices 0 .. 7 (12,000 frames each, stereo, rate 1, 100 blocks: the whole slice and past it) == Forward over
# that slice mirrored; Glitch on slices 6 and 7, at 12,000 frames and with both shorter than the 32nd note (1,000 frames:
# L = the slice, so a wrong end changes the loop) == Forward over the Python-built loop
def vs_quiet(k, d, rate, blocks, virt):
    r.store(0, 0, signed(word_of(k, d)))
    r.latches_clear()
    r.virt = None
    a = r.play(k, rate, blocks)
    r.store(0, 0, None)
    r.latches_clear()
    r.virt = virt
    b = r.play(k, rate, blocks)
    r.virt = None
    nz = int(np.count_nonzero(np.frombuffer(a[1], np.float32)))
    return a[:2] == b[:2] and nz > 0, nz


r.stereo = 1
bad = []
for k in range(8):
    S, E = r.bounds(k)
    ok, nz = vs_quiet(k, 1, 1.0, 100, rev_virtual(S, E))
    if not ok:
        bad.append((k, S, E, nz))
check("Reversed on every slice 0 .. 7 (8 x 12,000 frames: each one's end the next one's start, the last one's the "
      "file's end) == Forward over that slice mirrored (stereo, rate 1, 100 blocks each)", not bad, bad)
bad = []
for layout, name in (([i * 12000 for i in range(8)], "12,000"),
                     ([i * 12000 for i in range(6)] + [LEN - 2000, LEN - 1000], "1,000")):
    r.slices(layout)
    r.pad()
    for k in (6, 7):
        S, E = r.bounds(k)
        L = glitch_len(120.0, 1.0, S, E)
        ok, nz = vs_quiet(k, 2, 1.0, 40, glitch_virtual(S, L))
        if not ok:
            bad.append((name, k, S, E, L, nz))
check("Glitch on slices 6 and 7 == Forward over the Python-built loop, 12,000-frame slices (L 3,000) and 1,000-frame "
      "ones (L = the slice: 1,000), 40 blocks each", not bad, bad)
r.slices([i * 12000 for i in range(8)])
r.pad()

# ---- LATCH: an edit mid-slice waits for the next trigger
r.store(0, 0, signed(word_of(3, 1)))
r.latches_clear()
ref = r.play(3, 1.0, 30)
r.latches_clear()
got = r.play(3, 1.0, 30, each=lambda b: r.store(0, 0, None) if b == 10 else None)
check("an edit mid-slice (Reversed -> Forward at block 10) changes no sample of the playing slice", got[:2] == ref[:2])
fwd = r.play(3, 1.0, 12)
stk = r.play(3, 1.0, 12, direct=True)
check("... and the next trigger plays the new Direction (Forward: stock's read)", fwd[:2] == stk[:2])
r.store(0, 0, None)
r.latches_clear()
ref = r.play(3, 1.0, 20, direct=True)
r.latches_clear()
got = r.play(3, 1.0, 20, each=lambda b: r.store(0, 0, signed(word_of(3, 2))) if b == 5 else None)
check("Forward -> Glitch mid-slice: the playing slice stays stock's", got[:2] == ref[:2])
mid = r.play(3, 1.0, 4, start=r.sl[3] + 1000)
mids = r.play(3, 1.0, 4, start=r.sl[3] + 1000, direct=True)
check("a first read off the slice's start (joined mid-way) keeps the slot's latch for that slice (Forward, from its "
      "trigger, though the store now says Glitch): stock's read", mid[:2] == mids[:2])

# ---- RANDOM
r.store(0, 0, signed(word_of(3, 3)))
r.latches_clear()
r.rands = 0
cnt = [0, 0, 0]
for t in range(3000):
    s = SEG
    e.uc.mem_write(s, bytes([1, 0]))
    e.uc.mem_write(s + 0x3C, bytes(4))
    e.uc.mem_write(s + 8, struct.pack("<qq", r.sl[3], 0))
    e.uc.mem_write(s + 0x1C, struct.pack("<f", 0.0))
    e.w32(s + 0x34, 3)
    r.read(r.sl[3], 1.0, 0)
    cnt[struct.unpack("<B", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20 + 16, 1))[0]] += 1
check(f"Random: Forward / Reversed / Glitch {cnt} of 3,000 triggers, each 1/3 +- 3 %",
      all(abs(c / 3000 - 1 / 3) <= 0.03 for c in cnt), cnt)
check(f"Random: stock's rand() never called ({r.rands})", r.rands == 0)
seed = e.r32(AREA + O_RNG) & 0xFFFFFFFF
check("Random's generator is seeded (never 0)", seed != 0)

# ---- TWO SEGMENTS of one pad (a retrigger, a ratchet hit, Note Repeat): each keeps its own latch
def seg_start(segi, k):
    s = SEG + segi * 0x70
    e.uc.mem_write(s, bytes([1, 0]))
    e.uc.mem_write(s + 0x3C, bytes(4))
    e.uc.mem_write(s + 8, struct.pack("<qq", r.sl[k], 0))
    e.uc.mem_write(s + 0x1C, struct.pack("<f", 0.0))
    e.w32(s + 0x34, k)
    return r.sl[k]


def solo(k, d, blocks, segi=0):
    r.store(0, 0, signed(word_of(k, d)) if d else None)
    r.latches_clear()
    return r.play(k, 1.0, blocks, segi=segi)[1]


r.stereo = 1
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
ref0, ref1 = solo(3, 1, 15, 0), solo(5, 2, 10, 1)
r.store(0, 0, signed({0: (1 << 6) | (2 << 10)}))
r.latches_clear()
p, got = [seg_start(0, 3), None], [b"", b""]
for blk in range(15):
    if blk == 5:
        p[1] = seg_start(1, 5)
    for sgi in (0, 1):
        if p[sgi] is None:
            continue
        o = r.read(p[sgi], 1.0, sgi)
        got[sgi] += o[3]
        p[sgi] += o[1]
        e.uc.mem_write(SEG + sgi * 0x70 + 8, struct.pack("<q", p[sgi]))
check("two segments of one pad: slice 3 Reversed in segment 0 keeps playing Reversed while slice 5 Glitch starts in "
      "segment 1 (15 blocks, as alone)", got[0] == ref0)
check("... and segment 1 plays slice 5 Glitch exactly as alone (10 blocks)", got[1] == ref1)

# ---- RANDOM: a trigger's roll holds for the whole slice (30 blocks: more than one Glitch loop)
refs = {d: solo(3, d, 30) for d in (0, 1, 2)}
check("the three references differ over 30 blocks (Glitch loops at least once)", len(set(refs.values())) == 3)
r.store(0, 0, signed(word_of(3, 3)))
r.latches_clear()
kinds = []
for t in range(40):
    out = r.play(3, 1.0, 30)[1]
    m = [d for d in (0, 1, 2) if refs[d] == out]
    kinds.append(m[0] if m else -1)
check(f"Random: every trigger plays ONE direction for its whole slice (40 triggers: {kinds.count(0)} F / "
      f"{kinds.count(1)} R / {kinds.count(2)} G, {kinds.count(-1)} mixed)",
      kinds.count(-1) == 0 and min(kinds.count(d) for d in (0, 1, 2)) > 0, kinds)

# ---- REVERSED on a model, the paths the cases above never take
S, E = r.bounds(3)
r.pad(sync=0)
r.store(3, 0, signed(word_of(3, 1)))
r.latches_clear()
a = r.play(3, 1.0, 40)
r.store(0, 0, None)
r.latches_clear()
r.virt = rev_virtual(S, E)
b = r.play(3, 1.0, 40)
r.virt = None
check("Reversed on Cyclic with no marker (Sync off): stock's kernel over the mirrored slice", a[:2] == b[:2])
r.pad(sync=1)

S7, E7 = r.bounds(7)
r.store(3, 0, signed(word_of(7, 1)))
r.latches_clear()
for qq in range(16):
    for i in range(4):
        e.uc.mem_write(AREA + O_MK + (qq * 4 + i) * 16 + 12, bytes([0]))
e.uc.mem_write(AREA + O_MK + (Q * 4) * 16, struct.pack("<iiiBB", S7, E7 - S7, int((E7 - S7) / 1.1), 1, 0))
pos, got7 = seg_start(0, 7), b""
e.uc.mem_write(SEG + 0x10, struct.pack("<q", E7))                  # SEG_END set: the last slice
for blk in range(30):
    o = r.read(pos, 1.0, 0)
    got7 += o[3]
    pos += o[1]
    e.uc.mem_write(SEG + 8, struct.pack("<q", pos))
e.uc.mem_write(SEG + 0x10, struct.pack("<q", 0))
r.store(0, 0, None)
r.latches_clear()
r.virt = rev_virtual(S7, E7)
ref7 = r.play(7, 1.0, 30)[1]
r.virt = None
check("Reversed on Cyclic, the last slice with SEG_END set: the mirrored slice", got7 == ref7)

# the model's fallbacks to stock (another model picked mid-slice; a model switched on mid-slice) keep the Direction
mk = (S, E - S, int((E - S) / 1.1))
r.store(0, 0, None)
r.latches_clear()
r.virt = rev_virtual(S, E)
rv = r.play(3, 1.0, 30)[1]
r.virt = None
fw = r.play(3, 1.0, 30, direct=True)[1]
BB = 2 * 4 * N                                                       # one stereo block
# Cyclic -> Smooth: owner-decided change (25 Dec 2026, "a Stretch model change applies from the next slice", R2): the
# slice plays on through Cyclic to its end (up to the 2.6 base: stock's fallback, the mirrored slice). Stock -> Cyclic
# (joined mid-slice): stock's fallback until the next slice, as before.
r.store(3, 0, signed(word_of(3, 1)))
r.latches_clear()
cyc = r.play(3, 1.0, 30, mk=mk)[1]
r.store(3, 0, signed(word_of(3, 1)))
r.latches_clear()
got = r.play(3, 1.0, 30, mk=mk, each=lambda blk: r.store(1, 0, signed(word_of(3, 1))) if blk == 10 else None)[1]
check("Reversed, model Cyclic -> Smooth at block 10: the slice plays on through Cyclic (blocks 10..29), not stock's "
      "fallback", got == cyc and got[10 * BB:] != rv[10 * BB:])
r.store(0, 0, signed(word_of(3, 1)))
r.latches_clear()
got = r.play(3, 1.0, 30, mk=mk, each=lambda blk: r.store(3, 0, signed(word_of(3, 1))) if blk == 10 else None)[1]
check("Reversed, model Stock -> Cyclic at block 10: stock's fallback plays the mirrored slice (blocks 10..29)",
      got[10 * BB:] == rv[10 * BB:] and got[10 * BB:] != fw[10 * BB:])
# Stretch -> Stock mid-note on a FOLDED record (the slot longer than the slice: stock's silent tail folded into the
# model's hold): str_clip's Stock return still goes through the Direction, so the slice plays on mirrored, not forward,
# up to its source end, and is silent past it
Sf, Ef = r.bounds(3)
mkf = (Sf, Ef - Sf, int((Ef - Sf) * 1.2))
FOLDED = AREA + O_MK + (Q * 4) * 16 + 13


def to_stock_folded(blk):
    if blk <= 1:
        e.uc.mem_write(FOLDED, b"\1")
    if blk == 10:
        r.store(0, 0, signed(word_of(3, 1)))


r.store(3, 0, signed(word_of(3, 1)))
r.latches_clear()
got = r.play(3, 1.0, 30, mk=mkf, each=to_stock_folded)[1]
eb = min(30, (Ef - Sf) // N)                                         # whole blocks before the source end
check(f"Reversed, Cyclic -> Stock at block 10 on a folded note: mirrored up to the source end (blocks 10..{eb - 1}), "
      f"not forward", eb > 11 and got[10 * BB:eb * BB] == rv[10 * BB:eb * BB] and got[10 * BB:eb * BB] != fw[10 * BB:eb * BB],
      (eb, got[10 * BB:eb * BB] == rv[10 * BB:eb * BB]))

# ---- GLITCH L at tempos whose 32nd note is not a whole number of frames
for tempo in (110.0, 133.0):
    e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", tempo))
    r.store(0, 0, signed(word_of(3, 2)))
    r.latches_clear()
    r.play(3, 1.0, 1)
    L = struct.unpack("<i", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20 + 8, 4))[0]
    check(f"Glitch L at {tempo} BPM = int(360000 / tempo), truncated ({L} vs {glitch_len(tempo, 1.0, S, E)})",
          L == glitch_len(tempo, 1.0, S, E))
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
r.store(0, 0, None)
r.latches_clear()

# ---- LIVE EDITS while a Reversed / Glitch slice sounds
def run_edit(k, rates, words, virt=None, each=None):
    """slice k from its start in segment 0, one block per rate; each(blk) runs before block blk"""
    r.store(0, 0, words)
    r.latches_clear()
    r.virt = virt
    pos = r.sl[k]
    e.uc.mem_write(SEG, bytes([1, 0])); e.uc.mem_write(SEG + 0x3C, bytes(4)); e.uc.mem_write(SEG + 8, struct.pack("<qq", pos, 0))
    e.uc.mem_write(SEG + 0x1C, struct.pack("<f", 0.0)); e.w32(SEG + 0x34, k)
    out, fr = [], []
    for blk, rate in enumerate(rates):
        if each: each(blk)
        ok, used, frac, o, c = r.read(pos, rate, 0)
        out.append(o); fr.append(frac)
        pos += used
        e.uc.mem_write(SEG + 8, struct.pack("<q", pos))
    r.virt = None
    return out, fr

r.stereo = 1
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
S, E = r.bounds(3)
# a pitch turned back to 0 semitones mid-slice: rate 1.0 with a fraction left for the rest of the note
prates = [1.26] * 5 + [1.0] * 15
a, fa = run_edit(3, prates, signed(word_of(3, 1)))
b, _ = run_edit(3, prates, None, virt=rev_virtual(S, E))
check(f"Reversed, rate 1.26 -> 1.0 at block 5 (fraction {fa[6]:.5f} left): stock's reader over the mirrored slice",
      a == b and fa[6] != 0.0)
a, fa = run_edit(3, prates, signed(word_of(3, 2)))
b, _ = run_edit(3, prates, None, virt=glitch_virtual(S, glitch_len(120.0, 1.26, S, E)))
check(f"Glitch, rate 1.26 -> 1.0 at block 5 (fraction {fa[6]:.5f} left): stock's reader over the glitch source",
      a == b and fa[6] != 0.0)
# the sounding slice's start marker moved +600 frames at block 10 (a Waveform edit, a re-chop): the note keeps its
# direction, as if nothing was edited, and never turns Forward mid-note
fwd, _ = run_edit(3, [1.0] * 30, None)
for d, name in ((1, "Reversed"), (2, "Glitch")):
    ref, _ = run_edit(3, [1.0] * 30, signed(word_of(3, d)))
    def mv(blk):
        if blk == 10: e.w32(LIST + 4 * 3, S + 600)
    got, _ = run_edit(3, [1.0] * 30, signed(word_of(3, d)), each=mv)
    e.w32(LIST + 4 * 3, S)
    check(f"{name}: slice 3's start moved +600 at block 10 while it sounds -> blocks 0..29 equal the unedited run "
          f"(not Forward)", got == ref and got[10:] != fwd[10:])
    lat = struct.unpack("<ii", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 8))
    check(f"{name}: ... the edited note kept its latched bounds {lat} (the old start {S})", lat == (S, E))
    # the next trigger takes the new start: stock's reader over the slice S + 600 .. E mirrored / looped. Reversed
    # reads back from E either way, so its new start shows only in the latched bounds (where the note ends)
    sl0 = list(r.sl)
    r.slices(sl0[:3] + [S + 600] + sl0[4:])
    nxt, _ = run_edit(3, [1.0] * 30, signed(word_of(3, d)))
    lat = struct.unpack("<ii", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 8))
    vs = rev_virtual(S + 600, E) if d == 1 else glitch_virtual(S + 600, glitch_len(120.0, 1.0, S + 600, E))
    want, _ = run_edit(3, [1.0] * 30, None, virt=vs)
    r.slices(sl0)
    check(f"{name}: the next trigger after the edit latches the new start {lat} and plays that slice",
          nxt == want and lat == (S + 600, E) and (d == 1 or nxt != ref))
# the sounding slice's start moved FORWARD onto the play head's frame grid (rate 1.0: multiples of 128 frames; 2.0:
# of 256): when the head reaches the new start (pos == list[slice], frac 0) the note must not restart (Reversed),
# re-roll (Random) or restart its loop (Glitch). A fixed Random seed: the rng after the run shows a re-roll even when
# it lands on the same direction
def seeded(extra=None):
    def f(blk):
        if blk == 0:
            e.w32(AREA + O_DMAGIC, 0x44495231)
            e.w32(AREA + O_RNG, 0x1234567)
            for i in range(4):
                e.w32(AREA + O_DL + (Q * 4 + i) * 20 + 12, 0xFFFFFFFF)
        if extra: extra(blk)
    return f

for rate in (1.0, 2.0):
    step = int(N * rate)
    for d, name in ((1, "Reversed"), (2, "Glitch"), (3, "Random")):
        ref, _ = run_edit(3, [rate] * 30, signed(word_of(3, d)), each=seeded())
        rng_ref = e.r32(AREA + O_RNG)
        hit = []
        def mv(blk):
            if blk == 5: e.w32(LIST + 4 * 3, S + step * 12)
            if struct.unpack("<q", e.uc.mem_read(SEG + 8, 8))[0] == S + step * 12: hit.append(blk)
        got, fg = run_edit(3, [rate] * 30, signed(word_of(3, d)), each=seeded(mv))
        rng_got = e.r32(AREA + O_RNG)
        e.w32(LIST + 4 * 3, S)
        lat = struct.unpack("<ii", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 8))
        check(f"{name} at rate {rate}: slice 3's start moved to S + {step * 12} at block 5, the head lands on it at "
              f"block {hit} with frac 0 -> blocks 0..29 equal the unedited run, latch {lat} kept, no re-roll",
              hit == [12] and fg[11] == 0.0 and got == ref and lat == (S, E) and rng_got == rng_ref)
# stock's re-sync (FUN_08064e7c: Sync toggled) rewrites SEG_SLICE and leaves SEG_POS while the slice sounds: the note
# keeps its direction (equal to the unedited run, not Forward); slice 5 itself is Forward here
for rate in (1.0, 2.0):
    fwd, _ = run_edit(3, [rate] * 30, None)
    for d, name in ((1, "Reversed"), (2, "Glitch"), (3, "Random")):
        ref, _ = run_edit(3, [rate] * 30, signed(word_of(3, d)), each=seeded())
        rng_ref = e.r32(AREA + O_RNG)
        def rs(blk):
            if blk == 10: e.w32(SEG + 0x34, 5)
        got, _ = run_edit(3, [rate] * 30, signed(word_of(3, d)), each=seeded(rs))
        rng_got = e.r32(AREA + O_RNG)
        check(f"{name} at rate {rate}: SEG_SLICE 3 -> 5 at block 10, SEG_POS kept -> blocks 0..29 equal the unedited "
              f"run, no re-roll", got == ref and rng_got == rng_ref and (d == 3 or got[10:] != fwd[10:]))
# slices played in order in one segment still each latch: slice 4 (Reversed) spawned where slice 3's head lands
# exactly (list[4] = S + 128 x 20, rate 1.0, frac 0), continuing the read: from there it is slice 4 Reversed
sl0 = list(r.sl)
r.slices(sl0[:4] + [S + N * 20] + sl0[5:])
S4, E4 = r.bounds(4)
def nx(blk):
    if blk == 20: e.w32(SEG + 0x34, 4); e.uc.mem_write(SEG + 0x3C, bytes(4))     # the spawn of slice 4
got, _ = run_edit(3, [1.0] * 30, signed(word_of(4, 1)), each=nx)
want, _ = run_edit(4, [1.0] * 10, signed(word_of(4, 1)))
fwd3, _ = run_edit(3, [1.0] * 20, None)
r.slices(sl0)
check(f"slices in order: slice 4 spawned continuously at its start {S4} after 20 blocks of slice 3 -> Reversed slice 4",
      got[20:] == want and got[:20] == fwd3 and got[20:] != fwd3[:10])
r.store(0, 0, None)
r.latches_clear()

# ---- ROUND 4: the trigger is a spawn's first read (stretch.h SEG_MARK: every spawn clears it, the first read sets it)
def spawn_at(k, pos=None, segi=0):
    """stock's spawn of slice k in segment segi (FUN_08065290: active, position, no fraction, slice, the +0x3c word 0)"""
    s = SEG + segi * 0x70
    pos = r.sl[k] if pos is None else pos
    e.uc.mem_write(s, bytes([1, 0])); e.uc.mem_write(s + 0x3C, bytes(4))
    e.uc.mem_write(s + 8, struct.pack("<qq", pos, 0)); e.uc.mem_write(s + 0x1C, struct.pack("<f", 0.0)); e.w32(s + 0x34, k)
    return pos


def note(k, rate, nb, pos=None, segi=0, each=None):
    pos = spawn_at(k, pos, segi)
    out = []
    for blk in range(nb):
        if each: each(blk)
        ok, used, frac, o, c = r.read(pos, rate, segi)
        out.append(o); pos += used
        e.uc.mem_write(SEG + segi * 0x70 + 8, struct.pack("<q", pos))
    return out, pos


def latch(segi=0):
    return struct.unpack("<ii", e.uc.mem_read(AREA + O_DL + (Q * 4 + segi) * 20, 8))


r.stereo = 1
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
sl8 = [i * 12000 for i in range(8)]
# (prover's gaps6) slice 1 plays to its end in a segment; its start then moves onto (or into) that note's last read window
# (a marker deleted, a start moved onto its old end); the next trigger of slice 1 in the same segment re-latches the
# NEW bounds and plays exactly what a fresh latch plays
for case in ("delete", "move"):
    bad = []
    for rate in (1.0, 0.9187, 1.26):
        for dd in (1, 2):
            r.slices(list(sl8)); e.w32(PAD + 0x250, 8)
            r.store(0, 0, signed(word_of(1, dd))); r.latches_clear()
            S1, E1 = r.bounds(1)
            note(1, rate, int(np.ceil((E1 - S1) / (N * rate))))
            if case == "delete":
                r.slices(sl8[:1] + sl8[2:]); e.w32(PAD + 0x250, 7)
            else:
                nl = list(sl8); nl[1] = E1; nl[2] = E1 + 6000; r.slices(nl)
            S1n, E1n = r.bounds(1)
            got, _ = note(1, rate, 20)
            l2 = latch()
            r.latches_clear()
            want, _ = note(1, rate, 20)
            if l2 != (S1n, E1n) or got != want:
                bad.append((rate, dd, l2, (S1n, E1n), sum(g != w for g, w in zip(got, want))))
    check(f"gaps6 ({case}): slice 1 replayed in the same segment after its start moved into the old note's last read "
          f"window re-latches the new bounds and equals a fresh latch (Reversed, Glitch x rates 1 / 0.9187 / 1.26)", not bad, bad)
r.slices(list(sl8)); e.w32(PAD + 0x250, 8)
S, E = r.bounds(3)

# stock's Sync re-index (SEG_SLICE 3 -> 5, SEG_POS kept) at non-integer rates and with the pitch turned mid-note: no
# flip, no re-roll (Random seeded), and Reversed / Glitch still differ from Forward afterwards
for rname, rates in (("0.9187", [0.9187] * 30), ("1.26", [1.26] * 30), ("pitch 1.26 -> 1.0 at 5", [1.26] * 5 + [1.0] * 25),
                     ("pitch 0.9 -> 1.4 at 12", [0.9] * 12 + [1.4] * 18)):
    fwd, _ = run_edit(3, rates, None)
    bad = []
    for dd, name in ((1, "Reversed"), (2, "Glitch"), (3, "Random")):
        ref, _ = run_edit(3, rates, signed(word_of(3, dd)), each=seeded())
        rng_ref = e.r32(AREA + O_RNG)
        def rs(blk):
            if blk == 10: e.w32(SEG + 0x34, 5)
        got, _ = run_edit(3, rates, signed(word_of(3, dd)), each=seeded(rs))
        if got != ref or e.r32(AREA + O_RNG) != rng_ref or (dd != 3 and got[10:] == fwd[10:]):
            bad.append(name)
    check(f"Sync re-index mid-note at rate {rname}: Reversed / Glitch / Random keep the note (no flip, no re-roll)", not bad, bad)

# a retrigger at a start moved AHEAD of the head (+40, +1000 frames) re-latches there
bad = []
for ahead in (40, 1000):
    for rate in (1.0, 0.9187):
        for dd in (1, 2):
            r.store(0, 0, signed(word_of(3, dd))); r.latches_clear()
            _, head = note(3, rate, 10)
            ns = head + ahead
            r.slices(sl8[:3] + [ns] + sl8[4:])
            got, _ = note(3, rate, 15)
            l2 = latch()
            r.latches_clear()
            want, _ = note(3, rate, 15)
            if l2 != (ns, E) or got != want:
                bad.append((ahead, rate, dd, l2))
            r.slices(list(sl8))
check("a retrigger at slice 3's start moved ahead of the head (+40 / +1000 frames, rates 1 / 0.9187, Reversed / Glitch) "
      "latches the new start and equals a fresh latch", not bad, bad)

# a re-chop while a Reversed / Glitch note sounds (every marker moves, one fewer slice): the note keeps its latch
bad = []
for dd in (1, 2):
    ref, _ = run_edit(3, [1.0] * 30, signed(word_of(3, dd)))
    def rechop(blk):
        if blk == 10:
            r.slices([i * 9000 + 500 for i in range(7)]); e.w32(PAD + 0x250, 7)
    got, _ = run_edit(3, [1.0] * 30, signed(word_of(3, dd)), each=rechop)
    l2 = latch()
    r.slices(list(sl8)); e.w32(PAD + 0x250, 8)
    if got != ref or l2 != (S, E):
        bad.append((dd, l2))
check("a re-chop while slice 3 sounds Reversed / Glitch: no restart, no flip (equal to the unedited run, latch kept)",
      not bad, bad)

# the first read is the trigger whatever stock's fade-in counter holds: 0 (a voice start folds it into the hold,
# 0x08065436) or 256 (a re-pick / loop restart); a later read never is, even on the start with no fraction
bad = []
for fin in (0, 256):
    r.store(0, 0, signed(word_of(3, 1))); r.latches_clear()
    e.w32(SEG + 0x24, fin)
    got, _ = note(3, 1.0, 12)
    r.store(0, 0, None); r.latches_clear(); r.virt = rev_virtual(S, E)
    want, _ = note(3, 1.0, 12)
    r.virt = None
    if got != want:
        bad.append(fin)
e.w32(SEG + 0x24, 0)
check("Reversed latches at the spawn's first read with the fade-in counter folded to 0 (voice start) or at 256", not bad, bad)
r.store(0, 0, signed(word_of(3, 1))); r.latches_clear()
note(3, 1.0, 3)
e.uc.mem_write(SEG + 8, struct.pack("<q", S)); e.uc.mem_write(SEG + 0x1C, struct.pack("<f", 0.0))
r.store(0, 0, signed(word_of(3, 2)))
ok, used, frac, o, c = r.read(S, 1.0, 0)
dl3 = struct.unpack("<iiiiBB", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 18))
check("a later read put back on the slice's start with no fraction (no spawn) keeps the latch (Reversed, not the store's "
      "new Glitch)", dl3[4] == 1, dl3)

# a latch whose file got shorter while it sounds (its end past the new file end): no fetch past the file's end
S7, E7 = r.bounds(7)
reach = []
f1, f2 = e.stubs[0x08063634], e.stubs[0x08063608]
def track(f, two):
    def g():
        n_, pos_ = e.arg(3) if two else e.arg(2), e.r32(e.uc.reg_read(UC_ARM_REG_SP)) if two else e.arg(3)
        pos_ = pos_ - (1 << 32) if pos_ >> 31 else pos_
        reach.append(pos_ + n_)
        f()
    return g
e.stubs[0x08063634], e.stubs[0x08063608] = track(f1, False), track(f2, True)
bad = []
for dd in (1, 2):
    for rate in (1.0, 1.26):
        r.store(0, 0, signed(word_of(7, dd))); r.latches_clear()
        def shrink(blk):
            if blk == 4:
                e.stub(0x080636F0, value=LEN - 6000)
                reach.clear()
        note(7, rate, 20, each=shrink)
        e.stub(0x080636F0, value=LEN)
        if not reach or max(reach) > LEN - 6000:
            bad.append((dd, rate, max(reach) if reach else None))
e.stubs[0x08063634], e.stubs[0x08063608] = f1, f2
check("a Reversed / Glitch latch whose file got 6,000 frames shorter mid-note fetches nothing past the new end", not bad, bad)

# a spawn's first read OFF the slice's start (a note joined mid-way: Sync's offset, a re-index before the first read) or
# with a fraction plays Forward, though the slice is Reversed / Glitch: stock's read sample for sample
bad = []
for dd in (1, 2):
    for start, fr0 in ((S + 1000, 0.0), (S + 1, 0.0), (S, 0.5)):
        r.store(0, 0, signed(word_of(3, dd))); r.latches_clear()
        a = []
        for direct in (False, True):
            pos = spawn_at(3, start)
            e.uc.mem_write(SEG + 0x1C, struct.pack("<f", fr0))
            out = []
            for blk in range(6):
                ok, used, frac, o, c = r.read(pos, 1.0, 0, direct=direct)
                out.append((used, frac, o)); pos += used
                e.uc.mem_write(SEG + 8, struct.pack("<q", pos))
            a.append(out)
        if a[0] != a[1]:
            bad.append((dd, start - S, fr0))
check("a first read off the slice's start (+1000, +1 frames) or with a fraction (0.5) plays stock's read (Reversed / "
      "Glitch slice)", not bad, bad)

# Glitch's floor: L = int(360000 / tempo x rate) below 192 frames is 192
for tempo, rate in ((300.0, 0.125), (399.0, 0.2)):
    L = glitch_len(tempo, rate, S, E)
    def lt(L=L, tempo=tempo, rate=rate):
        ds = struct.unpack("<iiiiBB", e.uc.mem_read(AREA + O_DL + (Q * 4) * 20, 18))
        check(f"  latched: Glitch at {tempo} BPM, rate {rate}: L {ds[2]} (int {int(360000 / tempo * rate)} < 192 -> 192), "
              f"fade {ds[5]}", ds[2] == L == 192 and ds[5] == 48, ds)
    vs_virtual(f"Glitch at {tempo} BPM, rate {rate}: the 192-frame floor", 3, 2, rate, 30, virt=glitch_virtual(S, L),
               tempo=tempo, latch=lt)
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))

# Random's generator is its own: stock's rand() state (0x240000dc, FUN_080c89d4's seed word) untouched by 3,000 rolls
r.store(0, 0, signed(word_of(3, 3))); r.latches_clear()
seed0 = e.r32(0x240000DC)
r.rands = 0
for t in range(300):
    spawn_at(3)
    r.read(r.sl[3], 1.0, 0)
check(f"Random: stock's rand() seed word unchanged over 300 triggers ({seed0:#x}) and rand() never called ({r.rands})",
      e.r32(0x240000DC) == seed0 and r.rands == 0)

# the spawns' word store (patches/filter.py): FUN_08065290's and FUN_08065550's +0x3c flag cleared as a word
img = open(IMG, "rb").read()
check("the two spawns store the +0x3c flag as a word (str.w, a zero register): +0x3d .. +0x3f cleared at every spawn",
      img[0x25318:0x2531C] == bytes.fromhex("c2f86cc0") and img[0x256D4:0x256D8] == bytes.fromhex("c1f86c30"))

# COST, Forward on Stretch Stock (a realistic pad store: 110 entries), over stock's own reader, a later note's trigger
# (the latches' one-time set-up done). The base (p26) costs 257 over it, trigger and steady alike; the limits are 2.10's own counts
# (266 / 277 / 354, steady 240, the block found by master_alloc's copy of its address) and the margins 2.9 had over its
FILL = [i for i in range(0x20, 0x200) if i not in (0x14C, 0xF1) and i not in WORDS][:108]
def store110(words=None):
    ents = [(i, 0) for i in FILL[:54]] + [(0x14C, 0), (0xF1, 0)] + [(i, 0) for i in FILL[54:]]
    ents += [(WORDS[k], v) for k, v in sorted((words or {}).items())]
    e.uc.mem_write(ARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in ents))
    e.w32(STORE + 4, ARR)
    e.uc.mem_write(STORE + 10, struct.pack("<H", len(ents)))
    for _ in range(16):
        e.call("stretch_tick")
res = {}
for label, words, lim_t, lim_s in (("no Direction word", None, 273, 243),
                                   ("1 word, slice 3 Forward", {0: 0x4}, 288, 243),
                                   ("8 words, slice 3 Forward", signed({k: 0x55555555 if k else 0x55555515 for k in range(8)}),
                                    363, 243)):
    store110(words)
    r.latches_clear()
    r.play(3, 1.0, 2)
    a = r.play(3, 1.0, 12)
    b = r.play(3, 1.0, 12, direct=True)
    t, st = a[2][0] - b[2][0], max(x - y for x, y in zip(a[2][1:], b[2][1:]))
    check(f"cost, Forward, {label}: trigger {t} (<= {lim_t}), steady {st} (<= {lim_s}) over stock's reader; stock's read "
          f"sample for sample", t <= lim_t and st <= lim_s and a[:2] == b[:2], (t, st))
r.store(0, 0, None)
r.latches_clear()

# ---- WITHOUT BANK 2
r2 = Rig(b2=False)
r2.pad()
r2.store(0, 0, signed(word_of(3, 1)))
bad = []
for stereo in (1, 0):
    r2.stereo = stereo
    for rate in RATES:
        a = r2.play(3, rate, 12)
        b = r2.play(3, rate, 12, direct=True)
        if a[:2] != b[:2]:
            bad.append((stereo, rate))
check("without bank 2: a slice set to Reversed plays stock's read (6 runs)", not bad, bad)

# ---- COST
r.stereo = 1
r.store(0, 0, signed(word_of(3, 1)))
r.latches_clear()
cr = r.play(3, 1.0, 20)[2]
r.store(0, 0, signed(word_of(3, 2)))
r.latches_clear()
cg = r.play(3, 1.0, 60)[2]
check(f"cost, Reversed at rate 1: mean {sum(cr) / len(cr):.0f}, max {max(cr)} (< 2,000)", max(cr[1:]) < 2000, max(cr))
check(f"cost, Glitch at rate 1: mean {sum(cg) / len(cg):.0f}, max {max(cg)} (< 4,000)", max(cg[1:]) < 4000, max(cg))

# ---- 2.6 CPU pass on Reversed / Glitch (bit-identical): stock's in-place reverse replaced by bank 2's rev_words, Glitch's
# fades computed only inside their windows. rev_words = stock's FUN_0805fa24, byte for byte, over random words (NaN /
# denormal patterns included) and every length 0 .. 300; then the ceilings (the pass before: Reversed 1,402 / 1,563,
# Glitch 2,056 / 3,192 at rate 1; 10,440 / 10,588 and 11,299 / 12,442 at rate 1.26)
import random as _rnd
_R = _rnd.Random(5)
RVB = 0xC00A0000                                   # unused SDRAM of the rig (below the area)
bad = []
if "rev_words" not in e.sym:
    bad.append("no rev_words")
else:
    for n in list(range(0, 301)) + [_R.randrange(301, 1200) for _ in range(8)]:
        words = struct.pack(f"<{n}I", *[_R.getrandbits(32) for _ in range(n)])
        e.uc.mem_write(RVB, words)
        e.call(0x0805FA24, RVB, n)
        ref = bytes(e.uc.mem_read(RVB, 4 * n + 8))
        e.uc.mem_write(RVB, words)
        e.call("rev_words", RVB, n)
        if bytes(e.uc.mem_read(RVB, 4 * n + 8)) != ref:
            bad.append(n)
check("rev_words: stock's reverse FUN_0805fa24 byte for byte, lengths 0 .. 300 and 8 longer, nothing past the end touched",
      not bad, bad[:8])
r.store(0, 0, signed(word_of(3, 1)))
r.latches_clear()
cr2 = r.play(3, 1.26, 20)[2]
r.store(0, 0, signed(word_of(3, 2)))
r.latches_clear()
cg2 = r.play(3, 1.26, 40)[2]
mr, mg, mr2, mg2 = (sum(c) / len(c) for c in (cr, cg, cr2, cg2))
check(f"cost pass, Reversed: rate 1 mean {mr:.0f} (<= 900), max {max(cr)} (<= 1,050); rate 1.26 mean {mr2:.0f} "
      f"(<= 9,850), max {max(cr2)} (<= 10,000)", mr <= 900 and max(cr) <= 1050 and mr2 <= 9850 and max(cr2) <= 10000,
      (mr, max(cr), mr2, max(cr2)))
check(f"cost pass, Glitch: rate 1 mean {mg:.0f} (<= 650), max {max(cg)} (<= 2,100); rate 1.26 mean {mg2:.0f} "
      f"(<= 9,450), max {max(cg2)} (<= 10,900)", mg <= 650 and max(cg) <= 2100 and mg2 <= 9450 and max(cg2) <= 10900,
      (mg, max(cg), mg2, max(cg2)))

# ---- 128 SLICES: slice k's bits are word k >> 4, bits (k & 15) x 2, on both ways in: the first read's fast check (the
# pad's dhot 0) and dir_latch's own read (dhot != 0: segment 1 of the pad already plays slice 0 Reversed). 750-frame
# slices (128 x 750 = the file): every slice, the last one included, is 750 frames, so Glitch (L = 750) wraps within 7
# blocks. One Direction word set at a time on the fast way; the latched way adds slice 0's bits (word 0) for segment 1
O_DHOT = O_DL + 16 * 4 * 20                          # stretch.h: dhot[16] follows dl[16][4] (20 B each)
HB = 7
r.stereo = 1
e.uc.mem_write(AREA + O_TEMPO, struct.pack("<f", 120.0))
r.slices([i * 750 for i in range(128)])
r.pad()


def hi_prime(words, hot):
    """the store set, the latches cleared; hot: segment 1 of the pad triggers slice 0 Reversed and reads one block"""
    w = dict(words)
    if hot:
        w[0] = w.get(0, 0) | 1
    r.store(0, 0, signed(w))
    r.latches_clear()
    e.uc.mem_write(AREA + O_DHOT, bytes(16))
    if hot:
        spawn_at(0, segi=1)
        r.read(r.sl[0], 1.0, 1)
    return e.uc.mem_read(AREA + O_DHOT + Q, 1)[0]


def hi_ref(k, d):
    r.store(0, 0, None)
    r.latches_clear()
    S, E = r.bounds(k)
    r.virt = None if d == 0 else rev_virtual(S, E) if d == 1 else glitch_virtual(S, glitch_len(120.0, 1.0, S, E))
    out = r.play(k, 1.0, HB)
    r.virt = None
    return out[:2]


HI = (8, 9, 15, 16, 17, 31, 47, 63, 64, 80, 100, 112, 127)
hrefs = {(k, d): hi_ref(k, d) for k in HI for d in (0, 1, 2)}
bad, paths = [], set()
for k in HI:
    for d in (1, 2):
        for hot in (False, True):
            h0 = hi_prime(word_of(k, d), hot)
            got = r.play(k, 1.0, HB)[:2]
            paths.add((hot, h0 != 0))
            if got != hrefs[(k, d)] or got[1] == hrefs[(k, 0)][1] or (h0 != 0) != hot:
                bad.append((k, "RG"[d - 1], "latched" if hot else "fast", h0))
check(f"128 slices: Reversed / Glitch on slices {', '.join(map(str, HI))} (words 0 .. 7, bit pairs 0, 1, 4, 8, 9, 15; slices 15 / 127 "
      f"Glitch: a negative word) == Forward over the Python-built mirror / loop and != Forward, on the fast way (dhot 0) "
      f"and the latched way (dhot != 0): 40 runs of {HB} blocks", not bad and paths == {(False, False), (True, True)},
      (bad, paths))


def xs32(x):
    x ^= (x << 13) & 0xFFFFFFFF
    x ^= x >> 17
    x ^= (x << 5) & 0xFFFFFFFF
    return x


# Random on slice 63 (word 3 = 0xc0000000: bit 31 set): a fixed seed's rolls are (x >> 8) % 3 of stock-free xorshift32,
# trigger after trigger, each playing that direction's whole reference; both ways in
bad, seen = [], set()
for hot in (False, True):
    for seed in (0x1234567, 0x9E3779B9):
        h0 = hi_prime(word_of(63, 3), hot)
        e.w32(AREA + O_DMAGIC, 0x44495231)
        e.w32(AREA + O_RNG, seed)
        x = seed
        for t in range(4):
            if not hot:
                e.uc.mem_write(AREA + O_DHOT, bytes(16))     # every trigger on the fast way
            x = xs32(x)
            want = (x >> 8) % 3
            seen.add(want)
            got = r.play(63, 1.0, HB)[:2]
            if got != hrefs[(63, want)] or e.r32(AREA + O_RNG) & 0xFFFFFFFF != x or (h0 != 0) != hot:
                bad.append((hot, hex(seed), t, want, [dd for dd in (0, 1, 2) if hrefs[(63, dd)] == got]))
check(f"Random on slice 63 (a negative word): seeds 0x1234567 / 0x9e3779b9, 4 triggers each, every roll (x >> 8) % 3 of "
      f"xorshift32 and its whole reference, fast and latched ways (rolls seen {sorted(seen)})",
      not bad and seen == {0, 1, 2}, bad)
r.slices([i * 12000 for i in range(8)])
r.pad()

print(f"{fails} failed")
sys.exit(1 if fails else 0)
