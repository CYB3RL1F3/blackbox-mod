"""2.7 FR0: the Wavetable's Sweep 0 loops that read one frame when the frame's fraction is exactly 0 (a fresh pad's
Position 0; wt_dsp.c WT_FR0 1, wt_fast's choice, wt_kern.inc's wt_kK_fr0 / wt_kK_rfr0 from tools/gen_wt.py), this
build's bank 2, Unicorn:
 1. DISPATCH: Detune 0 / Unison 3 / 5 / 7, FR1 live and not: a Sweep 0 note at Position 0 runs wt_kK_rfr0 (its
    fade-in) and wt_kK_fr0 (after it); at Position 300 (fraction 0.1), or 1 ulp past a whole frame, the FIXED loops.
 2. IDENTITY: wt_render_set = wt_render (the general C loop, test_wtrender.py's reference) bit for bit, the voice and
    the return value too, over stateful runs (the disk task's FR1 step after every block): Sweep 0 at whole frames,
    1 ulp off them, a hair off them (1e-7 .. 1e-4), -0.0, random Positions, slow Sweeps, Detune 0 / Unison 3 / 5 / 7,
    n 1..256, two tables and wt_voice.c's D2 copy, FR1 live and not, FZ+DN on and off; FR0 loops run reading frame 0
    from an FR1 slot (DTCM) and from the table.
 3. USE: a held C4 note (Unison 3, Detune 12, Sweep 0, Position 0) with FR1 live: from its third block on, the FR0 loop
    reads its slot's copy and no table memory at all, and the output is the C loop's.
 4. COST: (a) a steady C4 block at Position 0, Sweep 0 (one frame read): instructions under ceilings the FR0-off build
    fails (Detune 0 3,600; Unison 3 8,700; Unison 5 14,850; Unison 7 19,950); (b) no block dearer than the build before
    FR0 (WT_FR0 0, 27 Dec: its figures pinned below), in instructions and in test_wtasm.py's scoreboard cycles: 56
    configurations (Detune 0 / Unison 3 / 5 / 7 x Position 0 / 300 / 1000 at Sweep 0, Sweeps 1000 / -1000 / 100, FR1
    live and not), each note's first block (the fade-in) and its fourth.
 5. WITHOUT BANK 2: nothing in the cave or DEAD1 / DEAD2 reaches a Wavetable loop or wt_render_set (without a paired
    BBEXTRA.BIN no Wavetable code runs at all: wt_voice_read is reached only from bank 2).
NOT checked here: the real unit's cycles (the scoreboard is a model; instruction counts and outputs are exact).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import random
import struct

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from capstone.arm import ARM_OP_REG
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UC_HOOK_MEM_READ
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


KS = [(3, 0), (3, 12), (5, 12), (7, 12)]          # (oscillators, Detune) -> K 0..3
FR0K = [f"wt_k{k}_{r}fr0" for k in range(4) for r in ("", "r")]
FIXK = [f"wt_k{k}_{r}fixed" for k in range(4) for r in ("", "r")]
HAVE = all(k in e.sym for k in FR0K + FIXK + ["wt_fr1_boot", "wt_fr1_step"])
ARENA, ARENA_END = 0x2000EC00, 0x20014800
MB, J3 = 0xC0600000, 0xC0700000
LM = J3 + 0x2FB0                                  # j3.h J3_WTMEMO: struct wt_lvm {key, fr1, ...}
LVM_AT, BLOCKS = 0x2405FF58, 0x2400A58C
TBL1, TBL2, D2 = 0xC0010000, 0xC0040000, 0x30000000
TBL_BYTES = 81408 * 2
V, L, R, L2, R2 = 0xC0000400, 0xC0100000, 0xC0101000, 0xC0102000, 0xC0103000
SP0 = STACK - 0x100
FPSCR0 = uc.reg_read(UC_ARM_REG_FPSCR) & ~0x03000000
rng0 = np.random.default_rng(27)
uc.mem_write(TBL1, rng0.integers(-20000, 20000, 81408, dtype=np.int16).tobytes())
uc.mem_write(TBL2, np.where(np.random.default_rng(5).random(81408) < 0.5, -32768, 32767).astype(np.int16).tobytes())
uc.mem_write(D2, bytes(uc.mem_read(TBL1, TBL_BYTES)))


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


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def boot(fr1=True):
    """a boot: backup SRAM and the J3 block cleared; FR1 live (master.c's block found, wt_fr1_boot over a stale
    arena) or not (no J3 block: the table path); a note's start (wt_levels_start)"""
    uc.mem_write(0x38800000, bytes(0x1000))
    uc.mem_write(J3, bytes(0x8000))
    e.w32(0x580244E0, (1 << 28) if fr1 else 0)
    if fr1:
        e.w32(0x38800F70, MB)
        e.w32(0x38800F74, MB ^ 0x5052534D)
        e.w32(MB + 0x56800 + 0x3E104, J3)
    uc.mem_write(ARENA, bytes([0x5A]) * (ARENA_END - ARENA))
    e.w32(LVM_AT, 0)
    if HAVE and fr1:
        call("wt_fr1_boot", count=5_000_000)
    call("wt_levels_start", LM)


def step():
    if HAVE:
        call("wt_fr1_step", count=2_000_000)


# ---- the loops' entries: which ran, and where an FR0 loop read frame 0 from (struct wt_blk ak.f0, +88) ----
RAN = {}
F0SRC = {"slot": 0, "table": 0}


def on_entry(u, a, size, name):
    RAN[name] = RAN.get(name, 0) + 1
    if name.endswith("fr0"):
        f0 = struct.unpack("<I", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R0) + 88, 4)))[0]
        F0SRC["slot" if ARENA <= f0 < ARENA_END else "table"] += 1


for k_ in FR0K + FIXK:
    if k_ in e.sym:
        a_ = e.sym[k_] & ~1
        uc.hook_add(UC_HOOK_CODE, on_entry, user_data=k_, begin=a_, end=a_)
TR = {"on": False, "n": 0}


def on_table(u, access, a, size, value, _):
    if TR["on"]:
        TR["n"] += 1


uc.hook_add(UC_HOOK_MEM_READ, on_table, begin=TBL1, end=TBL2 + TBL_BYTES - 1)
uc.hook_add(UC_HOOK_MEM_READ, on_table, begin=D2, end=D2 + TBL_BYTES - 1)


def note(oscs, pm, sw, pos=None):
    uc.mem_write(V, bytes(64))
    call("wt_note_on", V, 24, pm, sw)
    uc.mem_write(V + 44, bytes([oscs]))
    if pos is not None:
        e.w32(V + 20, struct.unpack("<I", struct.pack("<f", pos))[0])


def ran_in(fn):
    RAN.clear()
    fn()
    return dict(RAN)


# ---- 1. dispatch ----
disp_bad = []
for fr1 in (True, False):
    for k, (oscs, det) in enumerate(KS):
        for label, pm, pos, want0, want3 in (("Position 0", 0, None, {f"wt_k{k}_rfr0", f"wt_k{k}_fr0"}, {f"wt_k{k}_fr0"}),
                                             ("Position 300", 300, None, {f"wt_k{k}_rfixed", f"wt_k{k}_fixed"},
                                              {f"wt_k{k}_fixed"}),
                                             ("1 ulp past frame 3", 0, float(np.nextafter(np.float32(3), np.float32(4))),
                                              {f"wt_k{k}_rfixed", f"wt_k{k}_fixed"}, {f"wt_k{k}_fixed"})):
            boot(fr1)
            fz(True)
            note(oscs, pm, 0, pos)
            got = []
            for blk in range(4):
                e.w32(BLOCKS, 100 + blk)
                got.append(set(ran_in(lambda: call("wt_render_set", V, TBL1, L, R, 128, det, s0=261.63 / 48000))))
                step()
            if got[0] != want0 or got[3] != want3:
                disp_bad.append((fr1, oscs, det, label, got[0], got[3]))
check(f"dispatch: Sweep 0 at Position 0 runs the one-frame loops (wt_kK_rfr0 in the fade-in, wt_kK_fr0 after it), at "
      f"Position 300 or 1 ulp past a whole frame the FIXED ones; Detune 0 / Unison 3 / 5 / 7, FR1 live and not",
      HAVE and not disp_bad, disp_bad[:3])


# ---- 2. identity against the C loop ----
def nxt(x, k):
    return float(np.nextafter(np.float32(x), np.float32(np.inf if k > 0 else -np.inf)))


rng = random.Random(2707)
id_bad, id_n, id_fr0 = [], 0, 0
F0SRC["slot"] = F0SRC["table"] = 0
for case in range(170):
    fr1 = rng.random() < 0.7
    fzon = case % 2 == 0
    oscs, det = rng.choice([(3, 0), (3, 12), (5, 12), (7, 12), (3, 1), (7, 50), (5, 3), (1, 0), (7, 0)])
    k = rng.randrange(0, 8)
    c = rng.random()
    if c < 0.45:
        pos = float(k)
    elif c < 0.6:
        pos = nxt(k, rng.choice([1, -1])) if k else rng.choice([-0.0, nxt(0, 1)])
    elif c < 0.8:
        pos = k + rng.choice([1e-7, -1e-7, 1e-6, -1e-6, 1e-5, 1e-4, -1e-4, 2 ** -20, -(2 ** -20)])
    else:
        pos = rng.uniform(-0.5, 7.5)
    dpos = 0.0 if rng.random() < 0.85 else rng.choice([1e-9, -1e-9, 2 ** -24, 1e-6, -1e-6, 7 / 48000 / 30])
    hz = rng.choice([30, 55, 110, 261.63, 700, 2093, 5000]) * rng.uniform(0.98, 1.02)
    tab = rng.choice([TBL1, TBL1, TBL2, D2])
    t0 = rng.choice([0, 0, 50, 95, 96, 97, 500])
    ph = [rng.getrandbits(32) for _ in range(7)]
    vb = struct.pack("<5I2f4IB3x", ph[0], ph[1], ph[2], t0, 0xFFFFFFFF if rng.random() < 0.5 else rng.randrange(200, 50000),
                     f32(pos), f32(dpos), *ph[3:], oscs)
    boot(fr1)
    fz(fzon)
    uc.mem_write(V, vb)
    for blk in range(rng.choice([3, 5, 8])):
        n = rng.choice([128, 128, 128, 1, 2, 17, 95, 96, 97, 127, 129, 255, 256])
        e.w32(BLOCKS, 200 + blk)
        vin = bytes(uc.mem_read(V, 48))
        uc.mem_write(L, bytes(4 * n))
        uc.mem_write(R, bytes(4 * n))
        g0 = call("wt_render", V, tab, L, R, n, det, s0=hz / 48000)
        ref = (g0, bytes(uc.mem_read(L, 4 * n)), bytes(uc.mem_read(R, 4 * n)), bytes(uc.mem_read(V, 48)))
        uc.mem_write(V, vin)
        uc.mem_write(L2, b"\x41" * (4 * n + 16))
        uc.mem_write(R2, b"\x42" * (4 * n + 16))
        RAN.clear()
        g1 = call("wt_render_set", V, tab, L2, R2, n, det, s0=hz / 48000)
        id_fr0 += sum(v for k_, v in RAN.items() if k_.endswith("fr0"))
        kk = max(0, g1)
        new = (g1, bytes(uc.mem_read(L2, 4 * n)), bytes(uc.mem_read(R2, 4 * n)), bytes(uc.mem_read(V, 48)))
        tail_ok = bytes(uc.mem_read(L2 + 4 * kk, 4 * (n - kk) + 16)) == b"\x41" * (4 * (n - kk) + 16)
        id_n += 1
        if not (ref[0] == new[0] and ref[3] == new[3] and ref[1][:4 * kk] == new[1][:4 * kk] and
                ref[2][:4 * kk] == new[2][:4 * kk] and tail_ok):
            id_bad.append((case, blk, fr1, fzon, oscs, det, pos, dpos, round(hz, 1), hex(tab), n))
        step()
check(f"identity: wt_render_set = wt_render (the C loop) bit for bit, the voice and the return value too: {id_n} "
      f"renders over 170 stateful runs (Sweep 0 at whole frames, 1 ulp and 1e-7 .. 1e-4 off them, -0.0, random "
      f"Positions, slow Sweeps; FR1 live and not, FZ+DN on and off); the one-frame loops ran {id_fr0} times, reading "
      f"frame 0 from an FR1 slot {F0SRC['slot']} times and from the table {F0SRC['table']} times",
      HAVE and id_n > 800 and not id_bad and id_fr0 > 300 and F0SRC["slot"] > 100 and F0SRC["table"] > 100,
      (len(id_bad), id_bad[:4], id_fr0, F0SRC))

# ---- 3. use: a held Position-0 note reads its slot, no table memory ----
boot(True)
fz(True)
note(3, 0, 0)
use = []
for blk in range(6):
    e.w32(BLOCKS, 300 + blk)
    vin = bytes(uc.mem_read(V, 48))
    uc.mem_write(L, bytes(512))
    uc.mem_write(R, bytes(512))
    call("wt_render", V, TBL1, L, R, 128, 12, s0=261.63 / 48000)
    ref = bytes(uc.mem_read(L, 512)) + bytes(uc.mem_read(R, 512)) + bytes(uc.mem_read(V, 48))
    uc.mem_write(V, vin)
    F0SRC["slot"] = F0SRC["table"] = 0
    RAN.clear()
    TR["n"], TR["on"] = 0, True
    call("wt_render_set", V, TBL1, L2, R2, 128, 12, s0=261.63 / 48000)
    TR["on"] = False
    same = ref == bytes(uc.mem_read(L2, 512)) + bytes(uc.mem_read(R2, 512)) + bytes(uc.mem_read(V, 48))
    use.append((TR["n"], F0SRC["slot"], sorted(RAN), same))
    step()
check(f"use: a held C4 note (Unison 3, Detune 12, Sweep 0, Position 0, FR1 live): from its third block on the "
      f"one-frame loop reads its slot's copy and no table memory at all, the C loop's output every block "
      f"({[(u[0], u[1]) for u in use]})",
      HAVE and all(u[3] for u in use) and use[0][0] > 0 and
      all(u[0] == 0 and u[1] == 1 and u[2] == ["wt_k1_fr0"] for u in use[2:]), use)

# ---- 4. cost ----
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
MD.detail = True


def _keys(ids):
    out = []
    for r in ids:
        n = MD.reg_name(r)
        if n in ("pc", "itstate", "fpexc"):
            continue
        if n.startswith("fpscr"):
            out.append("fpscr")
        elif n in ("cpsr", "apsr", "apsr_nzcv"):
            out.append("cpsr")
        elif n[0] == "d" and n[1:].isdigit() and int(n[1:]) < 16:
            out += [f"s{2 * int(n[1:])}", f"s{2 * int(n[1:]) + 1}"]
        else:
            out.append(n)
    return out


def _cls(ins):
    """-> (pipe, occupancy, latency, solo, branch kind): test_wtasm.py's (test_granclip.py's) scoreboard"""
    n, base = ins.insn_name(), ins.mnemonic.split(".")[0]
    if n in ("b", "bl", "blx", "bx", "cbz", "cbnz", "tbb", "tbh"):
        return "br", 1, 1, False, ("cond" if n in ("cbz", "cbnz") or (n == "b" and base != "b") else
                                   "ret" if n == "bx" and ins.op_str == "lr" else "jmp")
    if n in ("pop", "push", "ldm", "ldmia") or n.startswith("stm"):
        occ = max(1, (len(ins.operands) - (0 if n in ("pop", "push") else 1) + 1) // 2)
        return "ls", occ, occ + 1, True, ("ret" if n in ("pop", "ldm", "ldmia") and "pc" in ins.op_str else None)
    if base in ("vpush", "vpop") or base.startswith("vldm") or base.startswith("vstm"):
        regs = [op.reg for op in ins.operands if op.type == ARM_OP_REG][(0 if base in ("vpush", "vpop") else 1):]
        nd = sum(2 if ins.reg_name(r)[0] == "d" else 1 for r in regs)
        return "ls", max(1, (nd + 1) // 2), max(1, (nd + 1) // 2) + 1, True, None
    if n.startswith("ldr") or n == "vldr":
        return "ls", 1, 2, False, ("ret" if ins.op_str.startswith("pc,") else None)
    if n.startswith("str") or n == "vstr":
        return "ls", 1, 2, False, None
    if n == "fmstat" or base == "vmrs":
        return "fp", 1, 1, False, None
    if base == "vmov":
        first = ins.op_str.split(",")[0].strip()
        return "fp", 1, (2 if first[0] == "r" or first in ("ip", "lr", "sb", "sl", "fp") else 1), False, None
    if base.startswith("v"):
        if base in ("vcmp", "vcmpe"):
            return "fp", 1, 2, False, None
        if base in ("vfma", "vfms", "vfnma", "vfnms"):
            return "fp", 1, 4, False, None
        return "fp", 1, 3, False, None
    return "alu", 1, 1, False, None


DEC = {}


def decoded(a):
    d = DEC.get(a)
    if d is None:
        ins = next(MD.disasm(bytes(uc.mem_read(a, 4)), a))
        r, w = ins.regs_access()
        rk, wk = _keys(r), _keys(w)
        base = ins.mnemonic.split(".")[0]
        lst = [op.reg for op in ins.operands if op.type == ARM_OP_REG]
        if base.startswith("vstm") or base == "vpush":
            rk += _keys(lst[1:] if base.startswith("vstm") else lst)
        if base.startswith("vldm") or base == "vpop":
            wk += _keys(lst[1:] if base.startswith("vldm") else lst)
        if "fpscr" in rk and ins.insn_name() not in ("fmstat", "vmrs"):
            rk = [x for x in rk if x != "fpscr"]
        if "fpscr" in wk and not ins.insn_name().startswith("vcmp"):
            wk = [x for x in wk if x != "fpscr"]
        d = DEC[a] = (_cls(ins), rk, wk, ins.size)
    return d


def model_cycles(trace):
    ready, cyc, slots, pipes, closed, extra = {}, 0, 0, [], False, 0.0
    for j, a in enumerate(trace):
        (pipe, occ, lat, solo, bk), rk, wk, size = decoded(a)
        e_ = max((ready.get(k, 0) for k in rk), default=0)
        t = max(cyc, e_)
        if t == cyc and slots and (closed or solo or slots >= 2 or (pipe != "alu" and pipe in pipes)):
            t = cyc + 1
        if t > cyc:
            cyc, slots, pipes, closed = t, 0, [], False
        slots += 1
        pipes.append(pipe)
        closed = closed or solo
        for k in wk:
            ready[k] = cyc + lat
        if occ > 1:
            cyc += occ - 1
            closed = True
        if pipe == "br" or bk == "ret":
            taken = j + 1 < len(trace) and trace[j + 1] != a + size
            extra += (1.0 if taken else 0.0) + (0.64 if bk == "cond" else 0.0) + (3.0 if bk == "ret" else 0.0)
    return cyc + 1 + extra


TRACE = []


def on_code(u, a, size, _):
    TRACE.append(a)


def measured(fn):
    """instructions and scoreboard cycles of one call"""
    TRACE.clear()
    h = uc.hook_add(UC_HOOK_CODE, on_code)
    fn()
    uc.hook_del(h)
    return len(TRACE), model_cycles(list(TRACE))


# the build before FR0 (WT_FR0 0, the repo of 27 Dec ~02:00): "fr1,oscs,detune,position,sweep": (block 0's
# instructions, its scoreboard cycles, block 3's instructions, its cycles); C4, 128 samples, FZ+DN
PIN = {
    "1,3,0,0,0": (5220, 4339.44, 4834, 4236.6), "1,3,0,300,0": (5220, 4339.44, 4834, 4236.6),
    "1,3,0,1000,0": (5222, 4341.44, 4835, 4237.6), "1,3,0,0,1000": (5916, 4296.04, 5409, 4263.56),
    "1,3,0,300,-1000": (5910, 4292.76, 5406, 4261.92), "1,3,0,300,100": (5916, 4296.04, 5409, 4263.56),
    "1,3,0,0,-1000": (5758, 4923.32, 5278, 4721.2), "1,3,12,0,0": (13318, 8520.92, 12836, 7458.08),
    "1,3,12,300,0": (13318, 8520.92, 12836, 7458.08), "1,3,12,1000,0": (13320, 8522.92, 12837, 7459.08),
    "1,3,12,0,1000": (13821, 8637.52, 13409, 7740.04), "1,3,12,300,-1000": (13815, 8634.24, 13406, 7738.4),
    "1,3,12,300,100": (13821, 8637.52, 13409, 7740.04), "1,3,12,0,-1000": (13854, 9103.8, 13280, 7942.68),
    "1,5,12,0,0": (21044, 12856.44, 20657, 11888.6), "1,5,12,300,0": (21044, 12856.44, 20657, 11888.6),
    "1,5,12,1000,0": (21046, 12858.44, 20658, 11889.6), "1,5,12,0,1000": (21643, 12845.04, 21230, 12043.56),
    "1,5,12,300,-1000": (21637, 12841.76, 21227, 12041.92), "1,5,12,300,100": (21643, 12845.04, 21230, 12043.56),
    "1,5,12,0,-1000": (21580, 13435.32, 21101, 12373.2), "1,7,12,0,0": (28440, 16757.4, 28053, 15887.56),
    "1,7,12,300,0": (28440, 16757.4, 28053, 15887.56), "1,7,12,1000,0": (28442, 16759.4, 28054, 15888.56),
    "1,7,12,0,1000": (29039, 16746.0, 28626, 16042.52), "1,7,12,300,-1000": (29033, 16742.72, 28623, 16040.88),
    "1,7,12,300,100": (29039, 16746.0, 28626, 16042.52), "1,7,12,0,-1000": (28977, 17338.28, 28497, 16372.16),
    "0,3,0,0,0": (5135, 4233.2, 4751, 4129.28), "0,3,0,300,0": (5135, 4233.2, 4751, 4129.28),
    "0,3,0,1000,0": (5137, 4235.2, 4752, 4130.28), "0,3,0,0,1000": (5916, 4296.04, 5409, 4263.56),
    "0,3,0,300,-1000": (5910, 4292.76, 5406, 4261.92), "0,3,0,300,100": (5916, 4296.04, 5409, 4263.56),
    "0,3,0,0,-1000": (5758, 4923.32, 5278, 4721.2), "0,3,12,0,0": (13233, 8414.68, 12753, 7350.76),
    "0,3,12,300,0": (13233, 8414.68, 12753, 7350.76), "0,3,12,1000,0": (13235, 8416.68, 12754, 7351.76),
    "0,3,12,0,1000": (13821, 8637.52, 13409, 7740.04), "0,3,12,300,-1000": (13815, 8634.24, 13406, 7738.4),
    "0,3,12,300,100": (13821, 8637.52, 13409, 7740.04), "0,3,12,0,-1000": (13854, 9103.8, 13280, 7942.68),
    "0,5,12,0,0": (20959, 12750.2, 20574, 11781.28), "0,5,12,300,0": (20959, 12750.2, 20574, 11781.28),
    "0,5,12,1000,0": (20961, 12752.2, 20575, 11782.28), "0,5,12,0,1000": (21643, 12845.04, 21230, 12043.56),
    "0,5,12,300,-1000": (21637, 12841.76, 21227, 12041.92), "0,5,12,300,100": (21643, 12845.04, 21230, 12043.56),
    "0,5,12,0,-1000": (21580, 13435.32, 21101, 12373.2), "0,7,12,0,0": (28355, 16651.16, 27970, 15780.24),
    "0,7,12,300,0": (28355, 16651.16, 27970, 15780.24), "0,7,12,1000,0": (28357, 16653.16, 27971, 15781.24),
    "0,7,12,0,1000": (29039, 16746.0, 28626, 16042.52), "0,7,12,300,-1000": (29033, 16742.72, 28623, 16040.88),
    "0,7,12,300,100": (29039, 16746.0, 28626, 16042.52), "0,7,12,0,-1000": (28977, 17338.28, 28497, 16372.16),
}
CEIL0 = {(3, 0): 3600, (3, 12): 8700, (5, 12): 14850, (7, 12): 19950}   # 4a: a steady block at Position 0, Sweep 0
dearer, steady, base_note = [], {}, []
for key, pin in PIN.items():
    fr1, oscs, det, pm, sw = (int(x) for x in key.split(","))
    boot(bool(fr1))
    fz(True)
    note(oscs, pm, sw)
    got = []
    for blk in range(4):
        e.w32(BLOCKS, 400 + blk)
        if blk in (0, 3):
            got += list(measured(lambda: call("wt_render_set", V, TBL1, L, R, 128, det, s0=261.63 / 48000)))
        else:
            call("wt_render_set", V, TBL1, L, R, 128, det, s0=261.63 / 48000)
        step()
    if got[0] > pin[0] or got[1] > pin[1] + 1e-6 or got[2] > pin[2] or got[3] > pin[3] + 1e-6:
        dearer.append((key, pin, tuple(round(x, 2) for x in got)))
    if pm == 0 and sw == 0:
        steady[(fr1, oscs, det)] = got[2]
over = {k: v for k, v in steady.items() if v > CEIL0[(k[1], k[2])]}
check(f"cost (a): a steady C4 block at Position 0, Sweep 0 (one frame read), instructions FR1 off / live: " +
      ", ".join(f"{o}/{d} {steady.get((0, o, d))} / {steady.get((1, o, d))} (<= {c})" for (o, d), c in CEIL0.items()) +
      " (the FR0-off build: 4,751 / 12,753 / 20,574 / 27,970)", HAVE and len(steady) == 8 and not over, over)
check(f"cost (b): no block dearer than the build before FR0, in instructions and scoreboard cycles: {len(PIN)} "
      f"configurations x 2 blocks ({len(dearer)} dearer)", HAVE and not dearer, dearer[:4])

# ---- 5. without bank 2 ----
img = open(IMG, "rb").read()
names = FR0K + FIXK + ["wt_render_set"]
targets = set()
for k_ in names:
    if k_ in e.sym:
        targets |= {e.sym[k_] & ~1, (e.sym[k_] & ~1) | 1}
refs = []
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
md.detail = True
for nm_, lo_, hi_ in (("cave", 0x080F1E78, 0x080F1E78 + 0xDE7B), ("dead1", 0x08095328, 0x08095328 + 1512),
                      ("dead2", 0x08096754, 0x08096754 + 896)):
    blob = img[lo_ - 0x08040000:hi_ - 0x08040000]
    for off in range(0, len(blob) - 3, 4):
        if struct.unpack_from("<I", blob, off)[0] in targets:
            refs.append((nm_, hex(lo_ + off), "word"))
    for ins in md.disasm(blob, lo_):
        if ins.insn_name() in ("bl", "b", "blx") and ins.operands and ins.operands[-1].type == 2 and \
                (ins.operands[-1].imm & ~1) in targets:
            refs.append((nm_, hex(ins.address), ins.mnemonic))
placed = all(0x08100000 <= (e.sym[k_] & ~1) < 0x081C0000 or 0x400 <= (e.sym[k_] & ~1) < 0x10000
             for k_ in names if k_ in e.sym)
check(f"without bank 2: the one-frame loops sit in bank 2 (or ITCM) and nothing in the cave / DEAD1 / DEAD2 reaches "
      f"them, the FIXED loops or wt_render_set ({len(refs)} references)", HAVE and placed and not refs, refs[:4])

print(f"{'ALL PASS' if not fails else f'{fails} FAILED'}")
raise SystemExit(1 if fails else 0)
