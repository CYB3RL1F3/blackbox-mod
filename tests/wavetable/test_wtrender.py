"""The Wavetable render made faster without a bit of its sound changing (wt_dsp.c wt_loop / wt_render_set, build.sh's
-O2 for wt_dsp.c), and j3_xml.c's range check, under Unicorn on this build's bank 2 and bank 1:
- wt_render gives what the engine of 12-21 (round 2: Unison 3 / 5 / 7) gave, bit for bit: one digest over 11,520 renders -
  each Unison count, Detune 0 / 3 / 12 / 50, Sweep 0 / up / down, the last frame, Hold (its clock stopped at 2^31 - 1 too), a note
  ending inside a block, a table still being drawn, five pitches, mono and stereo, into a zeroed buffer and one
  already holding audio - pinned from that engine;
- wt_render_set, what wt_voice_read calls: the samples it answers for (mono: all n) bit for bit what wt_render adds
  into a zeroed buffer, the rest of the buffer untouched (wt_voice_read clears it), the voice left exactly as wt_render leaves it;
- what it costs a sample at Unison 3 / 5 / 7 (Detune 12) and Detune 0, Sweep 0 and on, under pinned ceilings (the
  engine of before: 169 / 296 / 388 and 87, without the buffer clearing it needed on top; CYBERBOX 2.3, Sweep on:
  146 / 231 / 311 and 66, each over its ceiling now);
- j3_xml_default: every id of j3_xml.c's table still answered as before (per cell type), ids around and outside it
  not, and an id outside it (most of what a save asks about) answered in a few instructions instead of a scan.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import re
import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_S0, \
    UC_ARM_REG_SP

from emu import RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.mem_map(0xC0000000, 0x100000)
V, L, R, TBL = 0xC0000000, 0xC0001000, 0xC0002000, 0xC0010000
uc.mem_write(TBL, np.random.default_rng(1).integers(-20000, 20000, 81408, dtype=np.int16).tobytes())
SP0 = STACK - 0x100
N = 128
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
icache, count = {}, [0, False]


def on_block(u, a, size, _):
    if count[1]:
        k = icache.get((a, size))
        if k is None:
            k = icache[(a, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, size)), a)) or 1
        count[0] += k


uc.hook_add(UC_HOOK_BLOCK, on_block)


def call(fn, *args, s0=None, counted=False):
    for i, v in enumerate(args[4:]):
        e.w32(SP0 + 4 * i, v)
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    count[0], count[1] = 0, counted
    uc.emu_start(e.sym[fn] | 1, RET, count=20_000_000)
    count[1] = False
    r = uc.reg_read(UC_ARM_REG_R0)
    return r - (1 << 32) if r >= 1 << 31 else r


PRE = np.random.default_rng(7).standard_normal(2 * N).astype(np.float32).tobytes()
HOLD = 24
# (position, sweep, decay step, the note's clock set to: None = fresh, < 0 = that many samples before its end, else that)
SHAPES = ((0, 0, 9, None), (500, 400, 9, None), (1000, -1000, 9, None), (300, 0, HOLD, None), (700, 1000, HOLD, None),
          (200, 0, 0, -200), (900, -500, 0, -200), (400, 0, HOLD, 0x7FFFFF00),
          (1000, 0, 9, None))                 # the last frame, no Sweep: the frame worked out once a block
NOTES = (65.406, 350.0, 2990.0, 7902.1, 0)          # 0: the table still being drawn


def note_on(oscs, pos, sweep, dec, clock):
    uc.mem_write(V, bytes(64))
    call("wt_note_on", V, dec, pos, sweep)
    uc.mem_write(V + 44, bytes([oscs]))                                   # struct wt_voice oscs
    if clock is not None:
        dur = e.r32(V + 16) & 0xFFFFFFFF
        e.w32(V + 12, (dur + clock if clock < 0 else clock) & 0xFFFFFFFF)  # struct wt_voice t


def render(fn, hz, det, stereo, fill, blocks=4):
    out = []
    for _ in range(blocks):
        uc.mem_write(L, bytes(4 * N) if fill == "zero" else PRE[:4 * N] if fill == "pre" else b"\x41" * (4 * N))
        uc.mem_write(R, bytes(4 * N) if fill == "zero" else PRE[4 * N:] if fill == "pre" else b"\x42" * (4 * N))
        got = call(fn, V, TBL if hz else 0, L, R if stereo else 0, N, det, s0=hz / 48000)
        out.append((got, bytes(uc.mem_read(L, 4 * N)), bytes(uc.mem_read(R, 4 * N)) if stereo else b"",
                    bytes(uc.mem_read(V, 48))))
    return out


# ---- 1. wt_render: the engine of before, bit for bit ----
BASE_DIGEST = "7bae3248dbfd37a4a4cb13eae56d00fde6855ae1c2e62bfcd05e0144c12f83bf"
h, nrend = hashlib.sha256(), 0
set_bad, set_n = [], 0
for oscs in (0, 3, 5, 7):
    for det in (0, 3, 12, 50):
        for shp in SHAPES:
            for hz in NOTES:
                for stereo in (1, 0):
                    for fill in ("zero", "pre"):
                        note_on(oscs, *shp)
                        for got, lb, rb, vb in render("wt_render", hz, det, stereo, fill):
                            h.update(struct.pack("<i", got) + lb + rb + vb)
                            nrend += 1
                    if "wt_render_set" in e.sym:
                        note_on(oscs, *shp)
                        ref = render("wt_render", hz, det, stereo, "zero")
                        note_on(oscs, *shp)
                        new = render("wt_render_set", hz, det, stereo, "sent")
                        set_n += len(new)
                        for (g0, l0, r0, v0), (g1, l1, r1, v1) in zip(ref, new):
                            k = (max(0, g1) if hz else 0) if stereo else N     # mono: all of it
                            if not (g0 == g1 and v0 == v1 and l1[:4 * k] == l0[:4 * k] and r1[:4 * k] == r0[:4 * k] and
                                    l1[4 * k:] == b"\x41" * (4 * (N - k)) and r1[4 * k:] == b"\x42" * (4 * (N - k))):
                                set_bad.append((oscs, det, shp, hz))
dg = h.hexdigest()
if os.environ.get("WTR_DIGEST"):
    print("digest", dg, nrend)
check(f"wt_render is the 12-21 engine's (Unison 3 / 5 / 7) bit for bit: {nrend} renders (each Unison count, Detune "
      f"0 / 3 / 12 / 50, Sweep 0 / up / down, Hold, a note's end, a table not drawn yet, 5 pitches, mono and stereo, "
      f"zeroed and filled buffers) hash to its digest ({dg[:12]})", dg == BASE_DIGEST, dg)
check(f"wt_render_set writes what wt_render adds into a zeroed buffer, bit for bit, and nothing past what it answers "
      f"for in stereo (a note's end, a table not drawn yet), all of it in mono; the voice left the same ({set_n} renders)",
      "wt_render_set" in e.sym and set_n == 5760 and not set_bad, set_bad[:4])

# a Sweep running off either end of the table inside a block, after the fade-in (Decay 0.1 s: ~7 / 4,800 frames a
# sample): wt_render_set's Sweep loops keep the frame's bounds (up to just past 7, down to 0) - what they give is
# wt_render's (worked out every sample), bit for bit, the voice left the same
edge_bad, edge_n = [], 0
for oscs in (0, 3, 7):
    for det in (0, 12):
        for pos, sweep in ((900, 1000), (850, 600), (500, 1000), (640, 1000), (100, -1000), (150, -600), (600, -1000),
                           (1000, 1000), (0, -1000)):
            note_on(oscs, pos, sweep, 0, None)
            ref = render("wt_render", 261.63, det, 1, "zero", blocks=8)
            note_on(oscs, pos, sweep, 0, None)
            new = render("wt_render_set", 261.63, det, 1, "sent", blocks=8)
            for (g0, l0, r0, v0), (g1, l1, r1, v1) in zip(ref, new):
                k = max(0, g1)
                edge_n += 1
                if not (g0 == g1 and v0 == v1 and l1[:4 * k] == l0[:4 * k] and r1[:4 * k] == r0[:4 * k]):
                    edge_bad.append((oscs, det, pos, sweep))
check(f"a Sweep crossing the last frame (up) or the first (down) inside a block: wt_render_set gives wt_render's, bit "
      f"for bit ({edge_n} renders)", edge_n == 432 and not edge_bad, edge_bad[:4])

# ---- 2. its cost: instructions a sample (blocks 2..5 of a note at C4, the table drawn) ----
# measured 38.3 / 46.5, 113.4 / 121.6, 195.0 / 205.2, 276.1 / 282.2 (Sweep 0 / on; CYBERBOX 2.3: 44.3 / 66.2,
# 122.3 / 146.2, 208.9 / 230.8, 288.0 / 310.8, each over its ceiling now: a Sweep's frame worked out once it changes,
# the fade-in's 96 samples apart, the phase's fraction in one fixed-point conversion); with wt_dsp.c at -Os (its
# pragma's O2 only) more again
CEIL = {(1, 0): 40, (1, 400): 48, (3, 0): 116, (3, 400): 124, (5, 0): 199, (5, 400): 209, (7, 0): 280, (7, 400): 286}
meas = {}
for oscs in (3, 5, 7):
    for det in (0, 12):
        if det == 0 and oscs != 3:
            continue
        for sweep in (0, 400):
            note_on(oscs, 300, sweep, 9, None)
            fn = "wt_render_set" if "wt_render_set" in e.sym else "wt_render"
            call(fn, V, TBL, L, R, N, det, s0=261.63 / 48000)
            tot = 0
            for _ in range(4):
                call(fn, V, TBL, L, R, N, det, s0=261.63 / 48000, counted=True)
                tot += count[0]
            meas[(oscs if det else 1, sweep)] = tot / (4 * N)
print("     (instructions a sample:", ", ".join(f"{'Unison %d' % o if o > 1 else 'Detune 0'} Sweep {s}: {c:.1f}"
                                            for (o, s), c in meas.items()) + ")")
for k, c in meas.items():
    lim = CEIL.get(k, 0)
    check(f"{'Unison %d (Detune 12)' % k[0] if k[0] > 1 else 'Detune 0'}, Sweep {k[1]}: {c:.1f} instructions a sample "
          f"(at most {lim})", c <= lim, (c, lim))

# ---- 3. j3_xml_default: the same answers, an id outside the table without the scan ----
defs = [(int(a, 16), int(b)) for a, b in re.findall(r"\{(0x[0-9a-f]+), (-?\d+)\}", open("src/xml/j3_xml.c").read())]
bad = []
for i, (pid, val) in enumerate(defs):
    for typ in (3, 0x4C, 0x47):
        want = 1 if typ != 0x47 or i < 5 else 0
        if call("j3_xml_default", typ, pid, val) != want or call("j3_xml_default", typ, pid, val + 1) != 0:
            bad.append((hex(typ), hex(pid)))
    if call("j3_setting", pid) != 1:
        bad.append(("setting", hex(pid)))
ids = {p for p, _ in defs}
for pid in (0, 0x8B, 0xA0, 0x13C, 0x143, 0x162, 0x166, 0x180, 0x194, 0x198, 0x1B6, 0x1DB, 0x10164, 0xFFFFFFFF):
    if pid not in ids and (call("j3_xml_default", 3, pid, 0) or call("j3_setting", pid)):
        bad.append(("not ours", hex(pid)))
check(f"j3_xml_default / j3_setting: each of the table's {len(defs)} ids (0x13d .. 0x195) answered as before for a pad, "
      f"an empty pad and a pattern layer (the first 5: 2.5 adds 0x195, EUCLID), at its default and not off it; ids "
      f"around and outside it not", len(defs) == 17 and min(ids) >= 0x13D and max(ids) <= 0x195 and not bad, bad)
cost = {}
for pid in (0x8B, 0x1DB, 0x100, 0x198):
    call("j3_xml_default", 3, pid, 0, counted=True)
    cost[hex(pid)] = count[0]
call("j3_xml_default", 3, 0x164, 0, counted=True)
check(f"...an id outside the table answered without the scan: {cost} instructions (at most 8; one of the table's "
      f"{count[0]})", max(cost.values()) <= 8, cost)

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
raise SystemExit(1 if fails else 0)
