"""2.7: the Wavetable block's set-up worked out once (wt_dsp.c render: wt_ratio.inc from gen_wtratio.py, and the levels
kept, struct wt_lvm in the J3 block at J3_WTMEMO, found through patch RAM's WT_LVM_AT, which wt_voice.c's note start
sets with wt_levels_start), under Unicorn on this build's bank 2 (FZ+DN as on the unit, and off).
 1. TABLES: wt_ratio (the sides' pitch ratios, every Detune 0..50 x (k, j)) and wt_gain (a stereo note's gc / gs, every
    oscillator count x min(Detune, 5)) are bit for bit gen_wtratio.py's model, and every ratio is bit for bit what this
    image's own m_exp (the function render called on 2.6, as m_exp.part.0) gives for that argument, run here.
 2. WHAT A BLOCK USES: at the asm loop's entry (r0 = the block, struct wt_blk), gc / gs and each oscillator's step
    (inc) are the model's for Detune 0..50 x Unison 3 / 5 / 7 at C2 / C4 (the 2.6 expressions, Python, fma where the
    build fuses): checked on this image (the tables) and, as evidence the model is 2.6's, on the base (m_sqrt / m_exp).
 3. IDENTITY, the levels kept on (each note start: wt_levels_start, as wt_voice.c's note_start) against off (WT_LVM_AT
    left from an earlier boot: the J3 block's levels kept zeroed, no key), the same image: random sequences of 8 voices (chords at one t, Unison 3 / 5 / 7, Detune 0..50, every Decay and Hold, Sweep and
    Position incl. the ends, n 1..256, Decay / Detune / Unison / Sweep edits between blocks with wt_live's time rescale,
    note starts, wt_render_xf pairs, table 0, mono): every output float, the answer and the whole voice equal after each
    call; FZ+DN on, off, and the levels kept under one used under the other. Without the key nothing writes the J3
    block's levels kept; lvm_find answers 0 for WT_LVM_AT 0, outside SDRAM's first 63 MB, misaligned or keyless; note_start
    calls wt_levels_start (area - J3_WT + J3_WTMEMO) before wt_note_on.
 4. IDENTITY AGAINST 2.6 (pinned digests from HEAD 1a1c9c7's image): Detune 0..50 x Unison 3 / 5 / 7 x C2 / C4 / C6 /
    A#7 x Sweep 0 / 700 (3 blocks each, levels kept on), mono, crossfades; and explicit Detune alias pairs for every
    Unison (d / d + 32 for d = 0..18: 1 / 33, 12 / 44, 18 / 50 ...), two voices rendered in turn.
 5. COUNTS (levels kept on, a chord of 3 at one time + two notes at their own times, Unison 3 and 7): after each note's
    first block, m_exp runs 0 times a block and m_sin at most once a note time (2.6: m_exp 1 a Unison 3 voice, 3 a
    Unison 7 one; m_sin 2 a voice); a note started again works both its levels out (2 m_sin) in its first block; the same
    note played twice (each from its start) costs the same instructions in its last block (nothing left from the first
    play makes the second cheaper: test_wtd2.py's A/B).
 6. COST: instructions a voice-block (C4, steady, levels kept) under ceilings 2.6 / the base fail: Unison 3 Detune 12
    (the owner's pads), Unison 7, a chord's 2nd note; and no block kind dearer than the base's (pinned): the fade-in
    block, a mixed-level block (non-SAME, C loop), a crossfade pair, Hold, a note's last block, mono; Detune 0 block for
    block against the base, and Detune 12 under a ceiling, with 8 note times in turn, a note starting every block and a
    chord (no number of notes makes every block miss; a note start empties nothing).
 7. STACK / PLACEMENT / WITHOUT BANK 2: lvm_find and wt_levels_start use no stack and call nothing (lvm_find runs
    under wt_render_set's frame, the audio task's deepest point: test_audioblock.py); nothing in the cave or DEAD1 /
    DEAD2 reaches the tables, lvm_find or wt_levels_start (without a paired BBEXTRA.BIN no Wavetable code runs:
    wt_voice_read is bank 2's).
NOT checked here: the unit's cycles (the cycle model's figures are in the round's report).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import random
import struct
import subprocess

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_D0, UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1,
                               UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

import gen_wtratio as G
from emu import RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
ELF = "out/cave.elf"
LVM_AT, LVM_KEY = 0x2405FF58, 0x57575757                         # wt_dsp.c WT_LVM_AT (patch RAM), LVM_KEY
J3 = 0xC0200000
VB, LB, RB, TBL = 0xC0000000, 0xC0001000, 0xC0002000, 0xC0010000  # voices at VB + 64 i (8 of them)
SP0 = STACK - 0x100
TAB = np.random.default_rng(7).integers(-32768, 32767, 81408, dtype=np.int16).tobytes()
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    fails += 0 if ok else 1


def j3def(name):
    """j3.h's offset `name`, worked out from its #defines"""
    defs = {}
    for line in open("src/core/j3.h"):
        p = line.split()
        if len(p) >= 3 and p[0] == "#define" and p[1].startswith("J3_"):
            expr = line.split(None, 2)[2].split("/*")[0].strip().replace("u", "")
            try:
                defs[p[1]] = eval(expr, {}, defs)
            except Exception:
                pass
    return defs.get(name)


WTMEMO = j3def("J3_WTMEMO")
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)


class Rig:
    def __init__(self, memo):
        self.e = e = Emu(IMG, ELF)
        self.uc = uc = e.uc
        uc.mem_map(0xC0000000, 0x400000)
        uc.mem_write(TBL, TAB)
        self.memo = memo
        e.w32(LVM_AT, J3 + WTMEMO)                                   # off: as left from an earlier boot (no key)
        self.fpscr0 = uc.reg_read(UC_ARM_REG_FPSCR) & ~0x03000000
        self.fz(True)
        self.n = [0, False]
        self.icache = {}
        self.calls = {}
        uc.hook_add(UC_HOOK_BLOCK, self._blk)
        self.mexp = e.sym.get("m_exp", e.sym.get("m_exp.part.0", 1)) & ~1
        self.msin = e.sym["m_sin"] & ~1
        for nm, a in (("m_exp", self.mexp), ("m_sin", self.msin)):
            uc.hook_add(UC_HOOK_CODE, lambda _u, _a, _s, _d, nm=nm: self.calls.__setitem__(nm, self.calls.get(nm, 0) + 1),
                        begin=a, end=a)
        self.memw = []
        if WTMEMO is not None:
            uc.hook_add(UC_HOOK_MEM_WRITE, lambda _u, _a, ad, _s, _v, _d: self.memw.append(ad),
                        begin=J3 + WTMEMO, end=J3 + WTMEMO + 0x9F)

    def _blk(self, u, a, size, _):
        if self.n[1]:
            k = self.icache.get((a, size))
            if k is None:
                k = self.icache[(a, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, size)), a)) or 1
            self.n[0] += k

    def fz(self, on):
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.fpscr0 | (0x03000000 if on else 0))

    def call(self, fn, *args, s0=None, count=False):
        e, uc = self.e, self.uc
        for i, v in enumerate(args[4:]):
            e.w32(SP0 + 4 * i, v & 0xFFFFFFFF)
        for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            uc.reg_write(r, v & 0xFFFFFFFF)
        if s0 is not None:
            uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
        uc.reg_write(UC_ARM_REG_SP, SP0)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        self.n[0], self.n[1] = 0, count
        uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=40_000_000)
        self.n[1] = False
        r = uc.reg_read(UC_ARM_REG_R0)
        return r - (1 << 32) if r >= 1 << 31 else r

    def note_on(self, v, oscs, dec, pos, sw):
        va = VB + 64 * v
        self.uc.mem_write(va, bytes(64))
        if self.memo:
            self.call("wt_levels_start", J3 + WTMEMO)                # wt_voice.c note_start, before wt_note_on
        self.call("wt_note_on", va, dec, pos, sw)
        self.uc.mem_write(va + 44, bytes([oscs]))

    def render(self, fn, v, n, hz, det, stereo=True, xf=None, tbl=TBL, count=False):
        va = VB + 64 * v
        self.uc.mem_write(LB, bytes(4 * 256))
        self.uc.mem_write(RB, bytes(4 * 256))
        args = [va, tbl, LB, RB if stereo else 0, n, det] + ([xf] if xf is not None else [])
        got = self.call(fn, *args, s0=hz / 48000, count=count)
        return (got, bytes(self.uc.mem_read(LB, 4 * n)), bytes(self.uc.mem_read(RB, 4 * n)),
                bytes(self.uc.mem_read(va, 64)))


on, off = Rig(True), Rig(False)
e = on.e
HAVE = all(k in e.sym for k in ("wt_ratio", "wt_gain", "lvm_find", "wt_levels_start")) and WTMEMO is not None

# ---- 1. TABLES ----
f64 = lambda v: struct.pack("<d", v)  # noqa: E731
if HAVE:
    img_r = bytes(on.uc.mem_read(e.sym["wt_ratio"], 4 * 51 * 8))
    img_g = bytes(on.uc.mem_read(e.sym["wt_gain"], 4 * 6 * 2 * 4))
else:
    img_r, img_g = b"", b""
mod_r = b"".join(f64(G.ratio(d, j, k)) for k, j in G.ROWS for d in range(51))
mod_g = b"".join(struct.pack("<ff", *G.gains(k, si)) for k in range(4) for si in range(6))
check("wt_ratio (4 x 51 doubles) and wt_gain (4 x 6 x {gc, gs}) are bit for bit gen_wtratio.py's model",
      HAVE and img_r == mod_r and img_g == mod_g, (HAVE, img_r == mod_r, img_g == mod_g))
bad = []
for row, (k, j) in enumerate(G.ROWS):
    for d in range(51):
        x = G.x_of(d, j, k)
        on.uc.reg_write(UC_ARM_REG_D0, struct.unpack("<Q", f64(x))[0])
        on.uc.reg_write(UC_ARM_REG_SP, SP0)
        on.uc.reg_write(UC_ARM_REG_LR, RET | 1)
        on.uc.emu_start(on.mexp | 1, RET, count=100_000)
        got = struct.pack("<Q", on.uc.reg_read(UC_ARM_REG_D0))
        if got != f64(G.ratio(d, j, k)) or (HAVE and got != img_r[8 * (51 * row + d):8 * (51 * row + d) + 8]):
            bad.append((k, j, d))
check(f"every ratio (Detune 0..50 x (k, j) 4 rows) = this image's own m_exp ({'m_exp' if 'm_exp' in e.sym else 'm_exp.part.0'}"
      f", run here) of d * j / k * (LN2 / 1200), bit for bit, and the table holds it", HAVE and not bad, bad[:5])

# ---- 2. WHAT A BLOCK USES (at the asm loop's entry) ----
KERNS = [f"wt_k{k}_{v}" for k in range(4) for v in ("fixed", "fr0", "up", "down") if f"wt_k{k}_{v}" in e.sym]


def uses(rig, oscs, det, hz):
    """(gc, gs, inc[0..2k]) of the first asm call in the 2nd block of a fresh note (Position 370, Sweep 0)"""
    seen = []
    hs = [rig.uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: seen.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0), 140)))
                          if not seen else None, begin=rig.e.sym[k] & ~1, end=rig.e.sym[k] & ~1) for k in KERNS]
    rig.note_on(0, oscs, 9, 370, 0)
    rig.render("wt_render_set", 0, 128, hz, det)
    seen.clear()
    rig.render("wt_render_set", 0, 128, hz, det)
    for h in hs:
        rig.uc.hook_del(h)
    if not seen:
        return None
    b = seen[0]
    k = 0 if not det else 3 if oscs == 7 else 2 if oscs == 5 else 1
    return struct.unpack("<ff", b[20:28]) + struct.unpack(f"<{2 * k + 1}I", b[56:56 + 4 * (2 * k + 1)])


def model_uses(oscs, det, hz):
    d = min(det, 50)
    k = 0 if not d else 3 if oscs == 7 else 2 if oscs == 5 else 1
    gc, gs = G.gains(k, min(d, 5))
    cyc = np.float32(hz / 48000)
    inc = []
    for o in range(2 * k + 1):
        j = o - k if o > k else o
        r = 1.0 if not j else G.ratio(d, j, k)
        c = np.float32(float(cyc) * r) if o > k else np.float32(float(cyc) / r)
        c = np.float32(0) if c < 0 else np.float32(0.49) if c > np.float32(0.49) else c
        inc.append(int(float(c) * 4294967296.0) & 0xFFFFFFFF)
    return (float(gc), float(gs)) + tuple(inc)


bad, n_ok = [], 0
for oscs in (3, 5, 7):
    for det in range(51):
        for hz in (65.41, 261.63):
            got, want = uses(on, oscs, det, hz), model_uses(oscs, det, hz)
            if got is None or tuple(struct.pack("<f", x) if isinstance(x, float) else x for x in got) != \
                    tuple(struct.pack("<f", x) if isinstance(x, float) else x for x in want):
                bad.append((oscs, det, hz, got, want))
            else:
                n_ok += 1
check(f"each block uses the model's gc / gs and steps: Detune 0..50 x Unison 3 / 5 / 7 x C2 / C4 at the asm loop's entry "
      f"({n_ok} of 306)", not bad and KERNS, bad[:3])

# ---- 3. IDENTITY: levels kept on vs off ----
rng = random.Random(1)
HZS = (32.7, 65.41, 130.81, 261.63, 523.25, 1046.5, 2093.0, 3520.0, 7040.0, 14080.0)
DECS = list(range(24)) + [24]


def both(fn, v, n, hz, det, stereo=True, xf=None, tbl=TBL):
    return on.render(fn, v, n, hz, det, stereo, xf, tbl), off.render(fn, v, n, hz, det, stereo, xf, tbl)


def poke(v, off_, fmt, val):
    for r in (on, off):
        r.uc.mem_write(VB + 64 * v + off_, struct.pack(fmt, val))


def peek(v, off_, fmt):
    return struct.unpack(fmt, bytes(on.uc.mem_read(VB + 64 * v + off_, struct.calcsize(fmt))))[0]


calls, mism, kinds = 0, [], {}
for phase in ("fz", "nofz", "cross"):
    for r in (on, off):
        r.fz(phase != "nofz")
    voices = {}
    for step in range(1100):
        if phase == "cross" and step % 50 == 25:
            on.fz(step % 100 == 25)
            off.fz(step % 100 == 25)
        kind = rng.random()
        if kind < 0.10 or not voices:                       # a chord: 1..3 voices started at one time
            dec, pos, sw = rng.choice(DECS), rng.choice((0, 370, 999, 1000, rng.randint(0, 1000))), \
                rng.choice((0, 0, 700, -700, 1000, -1000, rng.randint(-1000, 1000)))
            for v in rng.sample(range(8), rng.randint(1, 3)):
                oscs = rng.choice((3, 3, 5, 7, 0))
                for r in (on, off):
                    r.note_on(v, oscs, dec, pos, sw)
                voices[v] = (rng.choice(HZS) * rng.uniform(0.97, 1.03), rng.choice((0, 3, 12, 12, 25, 33, 44, 50, 60)))
            kinds["start"] = kinds.get("start", 0) + 1
            continue
        v = rng.choice(list(voices))
        hz, det = voices[v]
        if kind < 0.14:                                     # a live edit between blocks
            w = rng.random()
            if w < 0.3:                                     # Decay: wt_live's time rescale
                t, dur = peek(v, 12, "<I"), peek(v, 16, "<I")
                nd = rng.choice((4800, 9600, 48000, 480000, 2880000, 0xFFFFFFFF))
                if dur != 0xFFFFFFFF and nd != 0xFFFFFFFF:
                    poke(v, 12, "<I", min(int(t * nd / dur), nd))
                elif nd != 0xFFFFFFFF:
                    poke(v, 12, "<I", 0)
                poke(v, 16, "<I", nd)
            elif w < 0.5:
                voices[v] = (hz, rng.randint(0, 50))
            elif w < 0.7:
                poke(v, 44, "<B", rng.choice((3, 5, 7)))
            else:
                poke(v, 24, "<f", rng.choice((0.0, 1e-5, -1e-5, 3e-4, -3e-4)))
            kinds["edit"] = kinds.get("edit", 0) + 1
            continue
        n = rng.choice((128, 128, 128, 128, 1, 7, 33, 96, 127, 200, 256))
        if kind < 0.20:
            a = both("wt_render_xf", v, n, hz, det, xf=0)
            b = both("wt_render_xf", v, n, hz, det, xf=1)
            res, k = [a, b], "xf"
        elif kind < 0.23:
            res, k = [both("wt_render_set", v, n, hz, det, stereo=False)], "mono"
        elif kind < 0.25:
            res, k = [both("wt_render_set", v, n, hz, det, tbl=0)], "t0"
        else:
            # every voice of a chord in turn, as an audio block renders them
            res, k = [both("wt_render_set", u, n, voices[u][0], voices[u][1]) for u in sorted(voices)], "set"
        for x, y in res:
            calls += 1
            if x != y:
                mism.append((phase, step, k))
        kinds[k] = kinds.get(k, 0) + 1
check(f"the levels kept change nothing: {calls} calls ({kinds}), memo on vs off, every output, answer and voice equal "
      f"(FZ+DN on, off, crossed)", calls > 3000 and not mism, mism[:5])
check(f"...the J3 block's levels kept were used ({len(on.memw)} writes) and, without the key, never written (none)",
      HAVE and len(on.memw) > 1000 and not off.memw, (len(on.memw), len(off.memw)))
ans = []
if HAVE:
    for w in (0, 0x20001000, 0xBFFFFFF0, 0xC3F00000, 0xFFFFFFF0, J3 + WTMEMO + 2, J3 + WTMEMO + 0x400):
        on.e.w32(LVM_AT, w)
        ans.append((hex(w), on.call("lvm_find", 4800, 128, 256)))
    on.e.w32(LVM_AT, J3 + WTMEMO)
    ans.append(("keyed", on.call("lvm_find", 4800, 128, 256) & 3))
dis = subprocess.run(["arm-none-eabi-objdump", "-d", ELF], capture_output=True, text=True).stdout


def body(name):
    out, on_ = [], False
    for line in dis.splitlines():
        if line.endswith(f"<{name}>:"):
            on_ = True
            continue
        if on_:
            if not line.strip() or line.endswith(">:"):
                break
            out.append(line)
    return out


ns = [ln.split("<", 1)[1].rstrip(">") for ln in body("note_start") if "\tbl\t" in ln]
ns = [n.replace("__", "", 1).replace("_veneer", "") if n.startswith("__") else n for n in ns]
order = [n for n in ns if n in ("wt_levels_start", "wt_note_on")]
check(f"lvm_find answers 0 for WT_LVM_AT 0, outside SDRAM's first 63 MB, misaligned or keyless (an earlier boot's), and "
      f"an entry once keyed ({ans}); note_start calls wt_levels_start, then wt_note_on ({order})",
      HAVE and all(a == 0 for _, a in ans[:-1]) and ans[-1][1] == 3 and order == ["wt_levels_start", "wt_note_on"],
      (ans, order))

# ---- 4. IDENTITY AGAINST 2.6: pinned digests (HEAD 1a1c9c7's image, this rig; the round's base W build gives the same) ----
GOLD_SWEEP = "91f6a5a0c50d495e4ded4fca65d5b529"
GOLD_ALIAS = "4acde13f03cd6ae51c75f5bbeb4cf414"
for r in (on, off):
    r.fz(True)
h = hashlib.sha256()
for oscs in (3, 5, 7):
    for det in range(51):
        for hz in (65.41, 261.63, 1046.5, 3729.31):
            for sw in (0, 700):
                on.note_on(0, oscs, 9, 370, sw)
                for _ in range(3):
                    h.update(repr(on.render("wt_render_set", 0, 128, hz, det)).encode())
                on.note_on(1, oscs, 9, 370, sw)
                h.update(repr(on.render("wt_render_set", 1, 128, hz, det, stereo=False)).encode())
                h.update(repr(on.render("wt_render_xf", 1, 128, hz, det, xf=0)).encode())
                h.update(repr(on.render("wt_render_xf", 1, 128, hz, det, xf=1)).encode())
d_sweep = h.hexdigest()[:32]
check(f"Detune 0..50 x Unison 3 / 5 / 7 x C2 / C4 / C6 / A#7 x Sweep 0 / 700 (3 blocks, levels kept), mono and "
      f"crossfades: the digest 2.6 gives ({d_sweep})", d_sweep == GOLD_SWEEP, d_sweep)
PAIRS = sorted({(1, 33), (18, 50), (12, 44), (0, 32)} | {(d, d + 32) for d in range(19)})
h = hashlib.sha256()
for d1, d2 in PAIRS:
    for oscs in (3, 5, 7):
        on.note_on(0, oscs, 9, 370, 0)
        on.note_on(1, oscs, 9, 370, 0)
        for _ in range(6):
            for v, d in ((0, d1), (1, d2)):
                h.update(repr(on.render("wt_render_set", v, 128, 261.63, d)).encode())
d_alias = h.hexdigest()[:32]
check(f"Detune alias pairs d / d + 32 ({len(PAIRS)} pairs: 1 / 33, 12 / 44, 18 / 50 ...) x Unison 3 / 5 / 7, two voices "
      f"in turn: the digest 2.6 gives ({d_alias})", d_alias == GOLD_ALIAS, d_alias)

# ---- 5. COUNTS ----
on.fz(True)


def block_counts(plan, blocks):
    """plan: {voice: (oscs, det, hz, start block)}; per block: (m_exp calls, m_sin calls, note times sounding)"""
    out = []
    started = set()
    for b in range(blocks):
        for v, (oscs, det, hz, b0) in plan.items():
            if b == b0:
                on.note_on(v, oscs, 20, 0, 0)
                started.add(v)
        on.calls.clear()
        times = set()
        for v in sorted(started):
            oscs, det, hz, b0 = plan[v]
            times.add((peek(v, 12, "<I"), peek(v, 16, "<I")))
            on.render("wt_render_set", v, 128, hz, det)
        out.append((on.calls.get("m_exp", 0), on.calls.get("m_sin", 0), len(times), b))
    return out


PLAN = {0: (3, 12, 261.63, 0), 1: (3, 12, 329.63, 0), 2: (3, 12, 392.0, 0), 3: (3, 12, 220.0, 5), 4: (7, 25, 174.6, 9)}
cnt = block_counts(PLAN, 30)
steady = [c for c in cnt if c[3] > 9]
check(f"steady state (a chord of 3 at one time + a Unison 3 and a Unison 7 note at their own): m_exp 0 calls a block "
      f"and m_sin at most 1 a note time ({[(a, b) for a, b, _, _ in steady[:4]]} for {steady[0][2]} note times; 2.6: "
      f"m_exp 1 a Unison 3 voice + 3 a Unison 7 one, m_sin 2 a voice)",
      all(a == 0 and b <= t for a, b, t, _ in steady) and all(c[0] == 0 for c in cnt), cnt[:12])
on.note_on(3, 3, 20, 0, 0)
on.calls.clear()
on.render("wt_render_set", 3, 128, 220.0, 12)
fresh = on.calls.get("m_sin", 0)
on.calls.clear()
on.render("wt_render_set", 3, 128, 220.0, 12)
nxt = on.calls.get("m_sin", 0)
check(f"a note started again works both its levels out in its first block (m_sin {fresh}), then one a block ({nxt})",
      fresh == 2 and nxt == 1, (fresh, nxt))


def play(oscs, det, hz, blocks):
    on.note_on(5, oscs, 23, 517, 300)
    for b in range(blocks):
        got = on.render("wt_render_set", 5, 128, hz, det, count=b == blocks - 1)
    return on.n[0], got


ab = [play(3, 12, 440.0, 40), play(3, 12, 440.0, 40), play(7, 37, 130.81, 30), play(7, 37, 130.81, 30)]
check(f"the same note played twice from its start costs the same in its last block ({[a for a, _ in ab]} instructions): "
      f"nothing the first play kept makes the second cheaper", ab[0] == ab[1] and ab[2] == ab[3], ab)

# ---- 6. COST ----
CEIL = {"u3": 13100, "u7": 28600, "chord3": 13000}   # the base: 13,255 / 29,125 / 13,285
BASE = {"fadein": 13747, "mixed": 17230, "xf": 37674, "hold": 12947, "last": 6961, "mono": 19367}   # the base (the repo's W build
#   without the levels kept, 26 Dec 21:00; this rig): what no block kind may exceed. xf: the crossfade pair runs the code
#   it had before 2.7 (= 2.6's, 37,674): with the tables it took 37,396 instructions but 0.37 % more model cycles


def steady_cost(oscs, det, hz, chord=1):
    for v in range(chord):
        on.note_on(v, oscs, 20, 370, 0)
    for b in range(4):
        for v in range(chord):
            on.render("wt_render_set", v, 128, hz * (1 + 0.25 * v), det, count=True)
            last = on.n[0]
    return last


c_u3, c_u7, c_ch = steady_cost(3, 12, 261.63), steady_cost(7, 12, 261.63), steady_cost(3, 12, 261.63, chord=3)
check(f"cost: a steady voice-block at C4, levels kept: Unison 3 Detune 12 {c_u3} <= {CEIL['u3']}, Unison 7 {c_u7} <= "
      f"{CEIL['u7']}, a chord's 3rd note {c_ch} <= {CEIL['chord3']} instructions (the base: 13,255 / 29,125 / 13,285; 2.6: "
      f"14,518 / 34,576 / 14,548)", c_u3 <= CEIL["u3"] and c_u7 <= CEIL["u7"] and c_ch <= CEIL["chord3"], (c_u3, c_u7, c_ch))


def kind_cost(rig):
    r = {}
    rig.note_on(0, 3, 20, 370, 0)
    rig.render("wt_render_set", 0, 128, 261.63, 12, count=True)
    r["fadein"] = rig.n[0]
    rig.note_on(0, 3, 20, 370, 0)
    rig.render("wt_render_set", 0, 128, 5640.0, 50)
    rig.render("wt_render_set", 0, 128, 5640.0, 50, count=True)
    r["mixed"] = rig.n[0]
    rig.render("wt_render_xf", 0, 128, 261.63, 12, xf=0, count=True)
    x0 = rig.n[0]
    rig.render("wt_render_xf", 0, 128, 261.63, 12, xf=1, count=True)
    r["xf"] = x0 + rig.n[0]
    rig.note_on(0, 3, 24, 370, 0)
    rig.render("wt_render_set", 0, 128, 261.63, 12)
    rig.render("wt_render_set", 0, 128, 261.63, 12, count=True)
    r["hold"] = rig.n[0]
    rig.note_on(0, 3, 0, 370, 0)
    for b in range(40):
        got = rig.render("wt_render_set", 0, 128, 261.63, 12, count=True)
        if got[0] < 128:
            break
    r["last"] = rig.n[0]
    rig.note_on(0, 3, 20, 370, 0)
    rig.render("wt_render_set", 0, 128, 261.63, 12, stereo=False)
    rig.render("wt_render_set", 0, 128, 261.63, 12, stereo=False, count=True)
    r["mono"] = rig.n[0]
    return r


kc = kind_cost(on)
print("     block kinds (instructions, levels kept):", kc)
check(f"cost: no block kind dearer than the base's ({ {k: (kc[k], BASE[k]) for k in BASE} })",
      all(kc[k] <= BASE[k] for k in BASE), kc)

# however the notes fall: 8 notes of one Decay started one block apart (more note times than slots), a note starting
# every block beside a sounding one, a chord of 3. Detune 0 (which never asks for the levels kept) block for block
# against the base (pinned, this rig: the repo's W build without the levels kept); Detune 12: every steady block finds
# its levels kept (both from the note one block ahead, or a0 from its own block before: a note start empties nothing)
NOM0 = {**{f"thrash_first_v{u}": 5464 if u < 3 else 5474 for u in range(8)},
        **{f"thrash_v{u}": 5068 if u < 3 else 5078 for u in range(8)},
        "start_first": 5484, "start": 5078, "chord_first_v0": 5474, "chord_first_v1": 5474, "chord_first_v2": 5484,
        "chord_v0": 5078, "chord_v1": 5078, "chord_v2": 5088}
CEIL12 = 13050   # Detune 12 steady blocks: the base 13,225 / 13,255; a block that misses its levels costs ~13,140


def scen(det):
    out = {}

    def rs(key, v, hz):
        on.render("wt_render_set", v, 128, hz, det, count=True)
        out.setdefault(key, []).append(on.n[0])
    for v in range(8):
        on.note_on(v, 3, 12, 370, 0)
        for u in range(v + 1):
            rs(f"thrash_first_v{u}" if u == v else f"thrash_v{u}", u, 130.81 * (1 + u / 7))
    for b in range(6):
        for u in range(8):
            rs(f"thrash_v{u}", u, 130.81 * (1 + u / 7))
    on.note_on(0, 3, 14, 370, 0)
    on.render("wt_render_set", 0, 128, 261.63, det)
    for b in range(8):
        on.note_on(1, 3, 3 + b % 5, 370, 0)
        rs("start_first", 1, 392.0)
        rs("start", 0, 261.63)
    for v in range(3):
        on.note_on(v, 3, 10, 0, 0)
    for b in range(4):
        for v in range(3):
            rs(("chord_first" if b == 0 else "chord") + f"_v{v}", v, 261.63 * (1 + v / 5))
    return out


s0, s12 = scen(0), scen(12)
bad0 = [(k, x, NOM0.get(k)) for k, xs in s0.items() for x in xs if k not in NOM0 or x > NOM0[k]]
check(f"cost: Detune 0 never dearer than the base, block for block ({sum(map(len, s0.values()))} blocks: 8 notes one "
      f"block apart, a note starting every block, a chord; worst {max(max(xs) - NOM0.get(k, 0) for k, xs in s0.items()):+d})",
      not bad0 and set(s0) == set(NOM0), bad0[:4])
hot = {k: max(xs) for k, xs in s12.items() if k.startswith("thrash_v") or k in ("start", "chord_v0", "chord_v1", "chord_v2")}
check(f"cost: Detune 12, the same notes: every steady block <= {CEIL12} (worst {max(hot.values())}: 8 note times in "
      f"turn, a note starting every block, a chord)", max(hot.values()) <= CEIL12, hot)

# ---- 7. STACK / PLACEMENT / WITHOUT BANK 2 ----
st_ok = []
for fn in ("lvm_find", "wt_levels_start"):
    b = body(fn)
    stk = [ln for ln in b if "sp" in ln.split("\t")[-1] or "push" in ln or "stmdb" in ln]
    calls_ = [ln for ln in b if "\tbl\t" in ln or "\tblx\t" in ln]
    st_ok.append((fn, len(b), stk[:2], calls_[:2]))
check(f"lvm_find and wt_levels_start use no stack and call nothing ({[(f, n) for f, n, _, _ in st_ok]} instructions)",
      all(n > 0 and not stk and not cl for _, n, stk, cl in st_ok), st_ok)
img = open(IMG, "rb").read()
words = set()
for lo, hi in ((0x080F1E78, 0x08040000 + len(img)), (0x08095328, 0x08095328 + 0x5E8), (0x08096754, 0x08096754 + 0x380)):
    for o in range((lo - 0x08040000 + 3) & ~3, hi - 0x08040000 - 3, 4):        # literal words (4-aligned)
        words.add(struct.unpack_from("<I", img, o)[0])
targets = {e.sym[k] & ~1 for k in ("wt_ratio", "wt_gain", "lvm_find", "wt_levels_start") if k in e.sym}
check("nothing in the cave or DEAD1 / DEAD2 names the tables, lvm_find or wt_levels_start (bank 1 never reaches them)",
      HAVE and not any((t | o) in words for t in targets for o in (0, 1)), [hex(t) for t in targets])

print(f"{fails} failed")
sys.exit(1 if fails else 0)
