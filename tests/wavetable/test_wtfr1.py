"""2.7 FR1: the Wavetable's Sweep 0 frame pairs read from copies in DTCM (wt_dsp.c FR1: fr1_find / fr1_block,
wt_fr1_step, wt_fr1_touch, wt_fr1_boot; the FIXED asm loops take f1 from the struct), this build's bank 2, Unicorn:
 1. BOOT: wt_fr1_boot (the app being built, chopmode_b2.c chop_rows_register) zeroes the arena [0x2000ec00, 0x20014800)
    over stale contents and only then sets the J3 block's word (struct wt_lvm fr1 = 0x31313131); without
    the J3 block (backup SRAM's clock off) it writes nothing; once a boot.
 2. IDENTITY: wt_render_set with FR1 live (the disk task's step after every block) = wt_render (the general C loop,
    test_wtrender.py's reference) bit for bit, the voice left the same, over stateful runs (slots built, kept, read,
    dropped, rebuilt): 8 voices over two tables and wt_voice.c's D2 copy, Detune 0 / Unison 3 / 5 / 7, Positions
    incl. whole frames, Position glides, pitch jumps
    (other levels, oscillators split over two), table switches, notes ending and re-struck, n 1..256, FZ+DN on and off;
    a table rewritten in place (a Wave drawn into the same block, after wt_fr1_touch as draw does) and the D2 copy
    rewritten with another table (after wt_fr1_touch as d2_step does) while notes read their copies. And the check is
    sharp: the same rewrite WITHOUT wt_fr1_touch is seen (renders differ).
 3. USE: renders go through slots, and such a render's loop reads no table memory at all (on the base: none, it reads
    the table).
 4. BUILD: the audio task writes no slot byte (it only looks up and asks); the disk task's step (wt_fr1_step, once an
    audio block from live_scan) copies one slot at most, nothing outside the arena, and every slot it publishes holds
    exactly its key's frame pair; no slot a note read in the last 16 blocks is taken; more keys sounding than slots
    hold: the slots keep their keys and the copies stop.
 5. STALE: no slot made before a wt_fr1_touch is read after it.
 6. WITHOUT IT: the J3 word 0 (no wt_fr1_boot this boot) or no levels kept (WT_LVM_AT): no DTCM read or write at all,
    the same output.
 7. COST: a C4 block, Unison 3 Detune 12 Sweep 0 Position 300, through a slot and missing: instructions under ceilings.
NOT checked here: cycles and the D-cache (FR1's gain is memory: the scene rigs measure it).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_WRITE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_S0, UC_ARM_REG_SP)

from emu import RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
for a_, n_ in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x800000), (0x20000000, 0x20000),
               (0x30000000, 0x48000)):
    uc.mem_map(a_, n_)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    fails += 0 if ok else 1


HAVE = all(k in e.sym for k in ("wt_fr1_boot", "wt_fr1_touch", "wt_fr1_step"))
ARENA, ARENA_END, SLOTS_LO = 0x2000EC00, 0x20014800, 0x2000F000
SLOT_AT = [0x20010800, 0x20012800, 0x2000F800, 0x2000F000]
SLOT_CAP = [0x2000, 0x2000, 0x1000, 0x800]
MB, J3 = 0xC0600000, 0xC0700000
LM = J3 + 0x2FB0                                  # j3.h J3_WTMEMO: struct wt_lvm {key, fr1, ...}
LVM_AT, BLOCKS, KEY = 0x2405FF58, 0x2400A58C, 0x31313131
TBL1, TBL2, D2 = 0xC0010000, 0xC0040000, 0x30000000
TBL_BYTES = 81408 * 2
VS = [0xC0000400 + 0x40 * i for i in range(8)]
L, R, L2, R2 = 0xC0100000, 0xC0101000, 0xC0102000, 0xC0103000
SP0 = STACK - 0x100
FRAME = 10176
LVL_OFF = [0, 2048, 4096, 6144, 8192, 9216, 9728, 9984, 10112]
LVL_BITS = [11, 11, 11, 11, 10, 9, 8, 7, 6]
LVL_H = [512, 256, 128, 64, 32, 16, 8, 4, 2]
FPSCR0 = uc.reg_read(UC_ARM_REG_FPSCR) & ~0x03000000


def fz(on):
    uc.reg_write(UC_ARM_REG_FPSCR, FPSCR0 | (0x03000000 if on else 0))


def call(fn, *args, s0=None, count=20_000_000):
    for i, v in enumerate(args[4:]):
        e.w32(SP0 + 4 * i, v & 0xFFFFFFFF)
    for r_, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r_, v & 0xFFFFFFFF)
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(e.sym[fn] | 1, RET, count=count)
    r_ = uc.reg_read(UC_ARM_REG_R0)
    return r_ - (1 << 32) if r_ >= 1 << 31 else r_


def touch():
    if HAVE:                                      # (the base has no FR1: every check below fails there)
        call("wt_fr1_touch")


def u32(a):
    return e.r32(a) & 0xFFFFFFFF


# ---- memory watch: every DTCM access, the slot bytes written a block, table reads while asked ----
DT = {"r": 0, "w": 0, "out": [], "slotw": 0, "live_w": 0, "poke": None}
SLOT_OF = lambda a: next((q for q in range(4) if SLOT_AT[q] <= a < SLOT_AT[q] + SLOT_CAP[q]), None)  # noqa: E731
TR = {"on": False, "n": 0}


def on_dtcm(u, access, a, size, value, _):
    if access == UC_MEM_WRITE:
        DT["w"] += 1
        if not ARENA <= a and a + size <= ARENA_END:
            DT["out"].append(hex(a))
        if SLOTS_LO <= a < ARENA_END:
            DT["slotw"] += size
            q = SLOT_OF(a)                        # a byte of a published slot written: a half-made copy readable
            if q is not None and struct.unpack("<I", bytes(u.mem_read(ARENA + 52 + 16 * q, 4)))[0]:
                DT["live_w"] += 1
            if DT["poke"] is not None:            # a writer task cutting in during the copy: gen moved
                g = struct.unpack("<I", bytes(u.mem_read(ARENA, 4)))[0]
                u.mem_write(ARENA, struct.pack("<I", (g + 1) & 0xFFFFFFFF))
                DT["poke"] = None
    else:
        DT["r"] += 1


def on_table(u, access, a, size, value, _):
    if TR["on"]:
        TR["n"] += 1


uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, on_dtcm, begin=0x20000000, end=0x2001FFFF)
uc.hook_add(UC_HOOK_MEM_READ, on_table, begin=TBL1, end=TBL2 + TBL_BYTES - 1)
uc.hook_add(UC_HOOK_MEM_READ, on_table, begin=D2, end=D2 + TBL_BYTES - 1)

# instruction count (blocks)
MDC = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
IC = {"on": False, "n": 0, "c": {}}


def on_blk(u, a, size, _):
    if IC["on"]:
        c = IC["c"].get((a, size))
        if c is None:
            c = IC["c"][(a, size)] = sum(1 for _ in MDC.disasm(bytes(u.mem_read(a, size)), a))
        IC["n"] += c


uc.hook_add(UC_HOOK_BLOCK, on_blk)


def boot(j3=True, stale=True, levels=True):
    """a boot: backup SRAM and the J3 block cleared, master.c's block found; DTCM's arena stale (a warm reset);
    wt_fr1_boot as the app is built; a note's start (wt_levels_start) unless `levels` is off"""
    uc.mem_write(0x38800000, bytes(0x1000))
    uc.mem_write(J3, bytes(0x8000))
    e.w32(0x580244E0, (1 << 28) if j3 else 0)
    if j3:
        e.w32(0x38800F70, MB)
        e.w32(0x38800F74, MB ^ 0x5052534D)
        e.w32(MB + 0x56800 + 0x3E104, J3)
    if stale:
        uc.mem_write(ARENA, bytes([0x5A]) * (ARENA_END - ARENA))
    e.w32(LVM_AT, 0)
    DT["w"] = DT["r"] = 0
    DT["out"] = []
    if HAVE:
        call("wt_fr1_boot", count=5_000_000)
    if levels:
        call("wt_levels_start", LM)


# ---- 1. boot ----
boot(j3=False)
w_noj3 = DT["w"]
boot()
zeroed = not any(bytes(uc.mem_read(ARENA, ARENA_END - ARENA)))
flag = u32(LM + 4) == KEY
w_boot = DT["w"]
uc.mem_write(ARENA + 0x100, b"\x77" * 8)          # a second call this boot changes nothing
if HAVE:
    call("wt_fr1_boot", count=5_000_000)
again = bytes(uc.mem_read(ARENA + 0x100, 8)) == b"\x77" * 8
uc.mem_write(ARENA + 0x100, bytes(8))
check(f"boot: wt_fr1_boot zeroes the arena over stale contents ({w_boot} writes, all inside it), then sets the J3 "
      f"block's word; without the J3 block it writes nothing ({w_noj3}); a second call this boot does nothing",
      HAVE and zeroed and flag and not DT["out"] and w_boot >= (ARENA_END - ARENA) // 8 and w_noj3 == 0 and again,
      (HAVE, zeroed, flag, DT["out"][:3], w_boot, w_noj3, again))

# ---- tables ----
rng0 = np.random.default_rng(27)
T1A = rng0.integers(-20000, 20000, 81408, dtype=np.int16).tobytes()
T1B = rng0.integers(-20000, 20000, 81408, dtype=np.int16).tobytes()
T2 = rng0.integers(-30000, 30000, 81408, dtype=np.int16).tobytes()
uc.mem_write(TBL1, T1A)
uc.mem_write(TBL2, T2)
uc.mem_write(D2, T1A)                             # wt_voice.c's D2 copy of table 1


def hdr():
    """struct fr1_hdr: gen, blk, vcap, rkey, rbits, rgen, spare_[7], s[4]{key, gen, f1, used}"""
    w = struct.unpack("<13I16I", bytes(uc.mem_read(ARENA, 29 * 4)))
    return dict(gen=w[0], rkey=w[3], s=[dict(key=w[13 + 4 * q], gen=w[14 + 4 * q], f1=w[15 + 4 * q], used=w[16 + 4 * q])
                                       for q in range(4)])


def step():
    """the disk task's step (live_scan, once an audio block): bytes it wrote into the slots, and whether every slot
    published under the current gen holds exactly its key's pair"""
    DT["slotw"] = 0
    if HAVE:
        call("wt_fr1_step", count=2_000_000)
    h, ok = hdr(), True
    for q in range(4):
        sl = h["s"][q]
        if sl["key"] and sl["gen"] == h["gen"]:
            half = (sl["f1"] - SLOT_AT[q])
            ok &= 0 < half and 2 * half <= SLOT_CAP[q] and \
                bytes(uc.mem_read(SLOT_AT[q], 2 * half)) == bytes(uc.mem_read(sl["key"], half)) + \
                bytes(uc.mem_read(sl["key"] + 2 * FRAME, half))
    return DT["slotw"], ok


def level_of(cyc):
    for k in range(8):
        if cyc * LVL_H[k] <= 0.47:
            return k
    return 8


def run(seed, nb, fzon, rewrite=True, label=""):
    """the stateful run: returns stats; every render compared with the C loop's"""
    rng = random.Random(seed)
    fz(fzon)
    st = [None] * 8
    tabs = [TBL1, TBL2, D2]

    def strike(i):
        oscs = rng.choice((0, 3, 3, 5, 7))
        det = rng.choice((0, 0, 3, 12, 12, 25, 50))
        pm = rng.choice((0, 1000, 143, 857, 429, 370, 630)) if rng.random() < 0.6 else rng.randrange(1001)
        dec = rng.choice((5, 9, 24, 24, 24))
        sw = 0 if rng.random() < 0.85 else rng.choice((100, -300, 1000))
        call("wt_note_on", VS[i], dec, pm, sw)
        uc.mem_write(VS[i] + 44, bytes([oscs]))
        hz = rng.choice((30, 55, 80, 110, 150, 220, 330, 500, 700, 1000, 1500, 3000)) * rng.uniform(0.97, 1.03)
        st[i] = dict(det=det, cyc=hz / 48000, tab=rng.choice(tabs), pm=pm)

    for i in range(8):
        strike(i)
    S = dict(renders=0, bad=[], hits=0, step_max=0, audio_w=0, pub_bad=0, idle_bad=[], stale_bad=0, d2hits=0, copies=0)
    prev = hdr()
    for blk in range(nb):
        e.w32(BLOCKS, 5000 + seed * 10000 + blk)
        now = 5000 + seed * 10000 + blk
        if rewrite and blk == nb // 3:            # a Wave drawn into table 1's block: touch first, as draw does
            touch()
            uc.mem_write(TBL1, T1B)
        if rewrite and blk == 2 * nb // 3:        # the D2 copy rewritten with table 2 (d2_step: touch first)
            touch()
            uc.mem_write(D2, T2)
        DT["slotw"] = 0
        for i, v in enumerate(VS):
            s = st[i]
            n = 128 if rng.random() < 0.85 else rng.choice((1, 2, 7, 64, 95, 96, 97, 200, 256))
            glide = 0.0
            r_ = rng.random()
            if r_ < 0.03:                         # Position change, glided over this block (wt_live)
                npm = rng.randrange(1001)
                glide = (npm - s["pm"]) * (7 / 1000.0)
                s["pm"] = npm
            elif r_ < 0.05:                       # pitch jump
                s["cyc"] = rng.choice((30, 80, 150, 330, 700, 1500, 3000)) * rng.uniform(0.97, 1.03) / 48000
            elif r_ < 0.06:                       # table switch (to / from the D2 copy too)
                s["tab"] = rng.choice(tabs)
            vin0 = bytes(uc.mem_read(v, 48))
            dpos = struct.unpack("<f", vin0[24:28])[0]
            if glide:
                dp = np.float32(dpos) + np.float32(glide) / np.float32(n)
                e.w32(v + 24, struct.unpack("<I", struct.pack("<f", dp))[0])
            vin = bytes(uc.mem_read(v, 48))
            uc.mem_write(L, bytes(4 * n))
            uc.mem_write(R, bytes(4 * n))
            g0 = call("wt_render", v, s["tab"], L, R, n, s["det"], s0=s["cyc"])
            ref = (bytes(uc.mem_read(L, 4 * n)), bytes(uc.mem_read(R, 4 * n)), bytes(uc.mem_read(v, 48)))
            uc.mem_write(v, vin)
            uc.mem_write(L2, b"\x41" * (4 * n))
            uc.mem_write(R2, b"\x42" * (4 * n))
            g1 = call("wt_render_set", v, s["tab"], L2, R2, n, s["det"], s0=s["cyc"])
            k = max(0, g1)
            new = (bytes(uc.mem_read(L2, 4 * n)), bytes(uc.mem_read(R2, 4 * n)), bytes(uc.mem_read(v, 48)))
            S["renders"] += 1
            if not (g0 == g1 and ref[2] == new[2] and ref[0][:4 * k] == new[0][:4 * k] and
                    ref[1][:4 * k] == new[1][:4 * k]):
                S["bad"].append((label, blk, i, n, s["pm"], round(s["cyc"] * 48000, 1), hex(s["tab"])))
            h = hdr()
            for q in range(4):                    # a slot read this render: its used stamp moved to now
                if h["s"][q]["used"] == now and prev["s"][q]["used"] != now and h["s"][q]["key"] == prev["s"][q]["key"]:
                    S["hits"] += 1
                    S["d2hits"] += D2 <= h["s"][q]["key"] < D2 + TBL_BYTES
                    if h["s"][q]["gen"] != h["gen"]:
                        S["stale_bad"] += 1       # read under an old gen
            prev = h
            if glide:
                e.w32(v + 24, struct.unpack("<I", struct.pack("<f", dpos))[0])
            if g1 < n:
                strike(i)
        S["audio_w"] += DT["slotw"]              # the audio task's renders: no slot byte
        w_, ok_ = step()
        S["step_max"] = max(S["step_max"], w_)
        S["copies"] += w_ > 0
        S["pub_bad"] += not ok_
        h = hdr()
        for q in range(4):                        # a slot read lately never taken by the step
            if prev["s"][q]["key"] and h["s"][q]["key"] != prev["s"][q]["key"] and now - prev["s"][q]["used"] < 16 and \
                    prev["s"][q]["gen"] == h["gen"]:
                S["idle_bad"].append((blk, q, now - prev["s"][q]["used"]))
        prev = h
    return S


# ---- 2-5. the stateful runs ----
DT["out"] = []
runs = [run(1, 360, True, label="fz"), run(2, 300, False, label="ieee")]
tot = sum(r["renders"] for r in runs)
bad = [b for r in runs for b in r["bad"]]
hits = sum(r["hits"] for r in runs)
d2h = sum(r["d2hits"] for r in runs)
check(f"identity: wt_render_set with FR1 live = wt_render (the C loop) bit for bit, the voice left the same: {tot} "
      f"renders over two stateful runs (FZ+DN on, then off), slots read {hits} times ({d2h} from the D2 copy), a "
      f"table rewritten in place and the D2 copy rewritten with another table under them (each after wt_fr1_touch)",
      HAVE and tot > 5000 and not bad and hits > 300, (len(bad), bad[:4], hits))
aw = sum(r["audio_w"] for r in runs)
sm = max(r["step_max"] for r in runs)
cp = sum(r["copies"] for r in runs)
pb = sum(r["pub_bad"] for r in runs)
ib = [x for r in runs for x in r["idle_bad"]]
check(f"build: the audio task wrote no slot byte ({aw}); the disk task's step copied {cp} times, one slot at most "
      f"(worst {sm} bytes a step), nothing outside the arena, every slot it published holding exactly its key's pair "
      f"({pb} not); no slot a note read in the last 16 blocks taken",
      HAVE and aw == 0 and 0 < sm <= 8192 and cp > 20 and not DT["out"] and pb == 0 and not ib,
      (aw, sm, cp, DT["out"][:3], pb, ib[:4]))
sb = sum(r["stale_bad"] for r in runs)
check(f"stale: no slot made before a wt_fr1_touch read after it (two touches a run)", HAVE and sb == 0, sb)


def held(v, pm=300, oscs=3):
    call("wt_note_on", v, 24, pm, 0)
    uc.mem_write(v + 44, bytes([oscs]))


def ref_vs_set(v, tab, det, cyc):
    """one block: the C loop's render and wt_render_set's from the same voice; True when they agree"""
    vin = bytes(uc.mem_read(v, 48))
    uc.mem_write(L, bytes(512))
    uc.mem_write(R, bytes(512))
    call("wt_render", v, tab, L, R, 128, det, s0=cyc)
    ref = bytes(uc.mem_read(L, 512)) + bytes(uc.mem_read(R, 512)) + bytes(uc.mem_read(v, 48))
    uc.mem_write(v, vin)
    call("wt_render_set", v, tab, L2, R2, 128, det, s0=cyc)
    return ref == bytes(uc.mem_read(L2, 512)) + bytes(uc.mem_read(R2, 512)) + bytes(uc.mem_read(v, 48))


boot()
fz(True)
uc.mem_write(TBL1, T1A)
held(VS[0])
for blk in range(4):                              # its copy made and read
    e.w32(BLOCKS, 60000 + blk)
    ref_vs_set(VS[0], TBL1, 12, 261.63 / 48000)
    step()
built = bool(hdr()["s"][0]["key"] or hdr()["s"][1]["key"])
e.w32(BLOCKS, 60012)
uc.mem_write(TBL1, T1B)                           # rewritten WITHOUT the touch: the old copy read
quiet = ref_vs_set(VS[0], TBL1, 12, 261.63 / 48000)
touch()                                           # ... and with it: the table again
e.w32(BLOCKS, 60013)
fixed = ref_vs_set(VS[0], TBL1, 12, 261.63 / 48000)
uc.mem_write(TBL1, T1A)
check(f"...and the identity check is sharp: a held note's copy built ({built}); its table rewritten WITHOUT "
      f"wt_fr1_touch, the next block differs from the C loop's (agrees: {quiet}); after wt_fr1_touch it agrees "
      f"again ({fixed})", HAVE and built and not quiet and fixed, (built, quiet, fixed))


# ---- the writers move gen: a frame drawn (wt_cache_step's draw), a D2 copy step (wt_gui_step's d2_step), the blocks
# taken out (wt_rescue's take_out) ----
AREA = J3 + 0x40                                  # j3.h J3_WT: wt_voice.h WTA_CACHE 0, WTA_HEAP 0x60
LIVE_ = J3 + 0x32D0                               # j3.h J3_WTLIVE: struct wt_live (keep +8, d2 +44, mt, ms, mj)
for a_ in (0x08087FD8, 0x08088024, 0x08044470):   # vPortEnter / ExitCritical, the heap's free: nothing to do here
    e.stubs[a_] = lambda: e.ret(0)


def drawn():
    c, blk_, work = 0xC0400000, 0xC0410000, 0xC0440000
    uc.mem_write(c, bytes(88))
    uc.mem_write(work, bytes(16))
    r1 = call("wt_cache_step", c, 0, 1 << 3, count=50_000_000)        # a block wanted for table 3
    e.w32(c + 56 + 4 * (r1 - 3), blk_)
    r2 = call("wt_cache_step", c, 0, 1 << 3, count=50_000_000)        # the scratch wanted
    g0 = hdr()["gen"]
    r3 = call("wt_cache_step", c, work, 1 << 3, count=50_000_000)     # a part of frame 0 drawn
    return (r1, r2, r3) == (3, 2, 1) and hdr()["gen"] != g0


def cache_whole():
    uc.mem_write(AREA, struct.pack("<II8b8B8I8I", 0x43545733, 0, 1, *([-1] * 7), 8, *([0] * 7), *([0] * 8), TBL1,
                                   *([0] * 7)))
    uc.mem_write(AREA + 0x60, bytes(0x38))


def d2_copied():
    cache_whole()
    uc.mem_write(LIVE_, bytes(0x40))
    e.w32(LIVE_ + 8, 1 << 1)                      # keep: table 1
    uc.mem_write(LIVE_ + 44, bytes([1, 2, 0, 1]))  # D2_OK, table 1 + 1 from slot 0, the copy's first step next
    uc.mem_write(D2, bytes(16))
    call("wt_gui_step", AREA, count=50_000_000)
    return bytes(uc.mem_read(D2, 16)) == T1A[:16]


def taken_out():
    cache_whole()
    call("wt_rescue", AREA, count=5_000_000)
    return u32(AREA + 56) == 0


boot()
uc.mem_write(TBL1, T1A)
w_ok = [False, False, False]
if HAVE:
    w_ok[0] = drawn()
    g0_ = hdr()["gen"]
    w_ok[1] = d2_copied() and hdr()["gen"] != g0_
    g0_ = hdr()["gen"]
    w_ok[2] = taken_out() and hdr()["gen"] != g0_
check(f"the writers move gen first: a frame drawn (wt_cache_step) {w_ok[0]}, a D2 copy step (wt_gui_step) {w_ok[1]}, "
      f"the blocks taken out (wt_rescue) {w_ok[2]}", HAVE and all(w_ok), w_ok)
uc.mem_write(D2, T1A)


# ---- a copy cut into: published only whole, and not at all if gen moved meanwhile ----
boot()
fz(True)
held(VS[0])
e.w32(BLOCKS, 61000)
call("wt_render_set", VS[0], TBL1, L2, R2, 128, 12, s0=261.63 / 48000)     # its first block: asked for
asked = hdr()["rkey"] != 0
DT["poke"] = True                                 # gen moved at the copy's first word
w_, _ = step()
cut = hdr()
nothing = asked and w_ > 0 and not any(sl["key"] for sl in cut["s"]) and cut["rkey"] == 0
e.w32(BLOCKS, 61001)
call("wt_render_set", VS[0], TBL1, L2, R2, 128, 12, s0=261.63 / 48000)     # asked again, under the new gen
w2_, ok2 = step()
again_ = sum(1 for sl in hdr()["s"] if sl["key"]) == 1 and ok2
check(f"a copy cut into by a writer (gen moved at its first word): not published ({nothing}), the request cleared; "
      f"asked again, it is ({again_})", HAVE and nothing and again_, (asked, w_, cut, again_))


# ---- more keys than slots ----
def hold_run(keys, nb=80):
    """len(keys) voices held (Sweep 0, Detune 0), each on its own level / frame: the slots fill, then stay"""
    boot()
    fz(True)
    for i, (pm, hz, tab) in enumerate(keys):
        call("wt_note_on", VS[i], 24, pm, 0)
        uc.mem_write(VS[i] + 44, bytes([3]))
    keyseq, writes = [], []
    for blk in range(nb):
        e.w32(BLOCKS, 90000 + blk)
        DT["slotw"] = 0
        for i, (pm, hz, tab) in enumerate(keys):
            call("wt_render_set", VS[i], tab, L2, R2, 128, 12, s0=hz / 48000)
        aw_ = DT["slotw"]
        w_, ok_ = step()
        keyseq.append(tuple(s["key"] for s in hdr()["s"]))
        writes.append(w_ + 100000 * (aw_ > 0) + 200000 * (not ok_))
    return keyseq, writes


many = [(370, 60, TBL1), (630, 70, TBL2), (143, 80, TBL1), (857, 90, TBL2), (0, 55, TBL2), (1000, 65, TBL1),
        (429, 75, TBL1), (571, 85, TBL2)]         # eight 2,048-point keys (levels 0-3): two slots fit them
ks, ws = hold_run(many)
filled = next((b for b in range(len(ks)) if sum(1 for k in ks[b][:2] if k) == 2), None)
stay = filled is not None and all(ks[b][:2] == ks[filled][:2] for b in range(filled, len(ks)))
check(f"more keys than slots: 8 voices on 8 keys a big slot each: the two big slots fill (block {filled}) and keep "
      f"their keys to the end, no byte written into the slots after "
      f"({sum(ws[filled + 1:]) if filled is not None else '-'}); "
      f"one slot a step at most ({max(ws)} bytes)",
      HAVE and stay and sum(ws[filled + 1:]) == 0 and max(ws) <= 8192, (filled, ks[-1], ws[:40]))

# ---- 3. use: a slot's render reads no table memory ----
boot()
fz(True)
call("wt_note_on", VS[0], 24, 300, 0)
uc.mem_write(VS[0] + 44, bytes([3]))
reads = []
for blk in range(6):
    e.w32(BLOCKS, 70000 + blk)
    TR["n"], TR["on"] = 0, True
    call("wt_render_set", VS[0], TBL1, L2, R2, 128, 12, s0=261.63 / 48000)
    TR["on"] = False
    reads.append(TR["n"])
    step()
check(f"use: a held C4 note (Unison 3, Detune 12, Sweep 0, Position 300): its table reads a block {reads} - its "
      f"first block (the fade-in, then a miss: asked for) reads the table, the disk task's step copies the pair, and "
      f"from the next block on it reads no table memory at all", HAVE and reads[0] > 500 and not any(reads[1:]), reads)

# ---- 7. cost ----
vh = bytes(uc.mem_read(VS[0], 48))


def instr(blocks_at, twice=True):
    """instructions of one render from the held voice; twice: a second voice's in the same block (the block's first
    lookup, fr1_block, already done)"""
    e.w32(BLOCKS, blocks_at)
    if twice:
        uc.mem_write(VS[0], vh)
        call("wt_render_set", VS[0], TBL1, L2, R2, 128, 12, s0=261.63 / 48000)
    uc.mem_write(VS[0], vh)
    IC["n"], IC["on"] = 0, True
    call("wt_render_set", VS[0], TBL1, L2, R2, 128, 12, s0=261.63 / 48000)
    IC["on"] = False
    return IC["n"]


i_hit, i_first = instr(70006), instr(70007, twice=False)
uc.mem_write(LM + 4, bytes(4))                    # the J3 word off: the table path (no DTCM read)
i_off = instr(70008)
uc.mem_write(LM + 4, struct.pack("<I", KEY))
touch()                                           # every slot stale: a miss
i_miss = instr(70009)
# measured (27 Dec): FR1 off 12,757; through a slot 12,784 (+27); missing 12,787 (+30, the request included); a block's
# first lookup +58 more (fr1_block, once a block for all the voices)
check(f"cost: a C4 block, Unison 3, Detune 12, Sweep 0, Position 300: FR1 off {i_off} instructions; through a slot "
      f"{i_hit} (+{i_hit - i_off}), missing {i_miss} (+{i_miss - i_off}), the block's first lookup +{i_first - i_hit} "
      f"more: under 12,900, +48 a voice, +80 a block", HAVE and max(i_hit, i_miss, i_off) <= 12900 and
      i_hit - i_off <= 48 and i_miss - i_off <= 48 and i_first - i_hit <= 80, (i_off, i_hit, i_miss, i_first))

# ---- 6. without it ----
for label, kw in (("no wt_fr1_boot this boot (the J3 word 0)", dict(j3=False)), ("no levels kept (WT_LVM_AT 0)",
                                                                                  dict(levels=False))):
    boot(**kw)
    fz(True)
    DT["r"] = DT["w"] = 0
    diff = 0
    for i in range(4):
        call("wt_note_on", VS[i], 24, (0, 370, 630, 1000)[i], 0)
        uc.mem_write(VS[i] + 44, bytes([(0, 3, 5, 7)[i]]))
    for blk in range(24):
        e.w32(BLOCKS, 80000 + blk)
        for i in range(4):
            vin = bytes(uc.mem_read(VS[i], 48))
            uc.mem_write(L, bytes(512))
            uc.mem_write(R, bytes(512))
            call("wt_render", VS[i], TBL1, L, R, 128, (0, 12, 12, 12)[i], s0=(60, 110, 220, 440)[i] / 48000)
            ref = bytes(uc.mem_read(L, 512)) + bytes(uc.mem_read(R, 512)) + bytes(uc.mem_read(VS[i], 48))
            uc.mem_write(VS[i], vin)
            call("wt_render_set", VS[i], TBL1, L2, R2, 128, (0, 12, 12, 12)[i], s0=(60, 110, 220, 440)[i] / 48000)
            diff += ref != bytes(uc.mem_read(L2, 512)) + bytes(uc.mem_read(R2, 512)) + bytes(uc.mem_read(VS[i], 48))
    check(f"without it, {label}: 96 renders, no DTCM read or write at all ({DT['r']} / {DT['w']}), the same output",
          HAVE and DT["r"] == 0 and DT["w"] == 0 and diff == 0, (DT["r"], DT["w"], diff))

check(f"across every copy of this suite no byte of a slot was written while it was published (a half-made copy never "
      f"readable): {DT['live_w']}", HAVE and DT["live_w"] == 0, DT["live_w"])
print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
raise SystemExit(1 if fails else 0)
