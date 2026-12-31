"""The pad delay's usual loop as scheduled asm (2.10, padfx_dsp.c line_* and ping_*), under Unicorn with the unit's FPSCR.

The block of a pad with its Delay on, its Filter off, no knob on the move: fuse_0m / _0s (one channel, two) and, with
Ping-Pong, ping_0m / _0s. The reference is the C they stand for, which is still in the image for a block whose gains move:
fuse_0mv / _0sv, ping_0mv / _0sv, asked for a move of nothing.
- Random blocks: every place the line's two pieces can meet at, 1 to 128 (Ping-Pong: both points'), any scale, silence, the
  loudest samples, gains of 0 to 1 and beyond; the pad's own sound normal, silent, denormal, huge, infinite, NaN. The pad's
  two channels, what goes into the line, the or of its bits, r4-r11, sp, s16-s31; nothing written past the block.
- Their cost: fewer instructions a block than the C, under a ceiling; the bodies are the generator's (tools/gen_gran.py), and
  cost what its cycle model said.
NOT run: the unit's cycles (modelled).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import subprocess

import numpy as np
from unicorn import UC_HOOK_BLOCK
from unicorn import arm_const as A

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import RET, STACK, Emu
from page2rig import cvalue

N, fails = 128, 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


e = Emu(fwrig.IMAGE, "out/cave.elf")
uc, sym = e.uc, e.sym
uc.reg_write(A.UC_ARM_REG_FPSCR, uc.reg_read(A.UC_ARM_REG_FPSCR) | 0x3000000)
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
check("the four loops are asm of their own", all(k in sym for k in ("line_s", "line_m", "ping_s", "ping_m")))
GS, GF = (cvalue(f"offsetof(struct pfx_state, {k})", "padfx_dsp.h") for k in ("gs", "gf"))
STATE = cvalue("sizeof(struct pfx_state)", "padfx_dsp.h")
BASE = 0x24050000
T, S1, S2, L, R_, OUT, LINE = (BASE + o for o in (0, 0x400, 0x440, 0x800, 0xC00, 0x1000, 0x2000))
CORE = [getattr(A, f"UC_ARM_REG_R{k}") for k in range(12)]
S = [getattr(A, f"UC_ARM_REG_S{k}") for k in range(32)]
count, size = [0], {}


def block(u, a, z, _):
    if (a, z) not in size:
        size[a, z] = sum(1 for _ in MD.disasm(bytes(u.mem_read(a, z)), a))
    count[0] += size[a, z]


uc.hook_add(UC_HOOK_BLOCK, block)
rng = np.random.default_rng(20261229)
f32 = lambda v: np.asarray(v, "<f4").tobytes()  # noqa: E731


def sound(kind):
    x = rng.uniform(-1, 1, N).astype("<f4")
    if kind == 1:
        x[:] = 0
    elif kind == 2:
        x *= np.float32(1e-39)
    elif kind == 3:
        x *= np.float32(10.0 ** rng.integers(0, 38))
    elif kind == 4:                                               # any words: infinite, NaN, denormal
        x = rng.integers(0, 1 << 32, N, dtype=np.uint32).view("<f4")
    elif kind == 5:
        x[rng.integers(0, N, 9)] = [np.inf, -np.inf, np.nan, 0.0, -0.0, 1.0, -1.0, 1e30, -1e-30]
    return x


def line(kind):
    v = rng.integers(-32768, 32768, 2 * N, dtype=np.int16)
    if kind == 1:
        v[:] = 0
    elif kind == 2:
        v = rng.choice(np.array([-32768, 32767, -1, 0, 1], "<i2"), 2 * N)
    return v


def scale():
    k = int(rng.integers(0, 16))
    return 0.0 if not k else struct.unpack("<f", struct.pack("<I", (k + 1 - 26 + 127) << 23 | 0x100))[0]


def span(at, where, kind):
    """a block of the line at `where`, in two pieces that meet after `na` frames; what is around them must not count"""
    na = int(rng.choice([N, rng.integers(1, N + 1), 2 * rng.integers(1, N // 2 + 1), 4 * rng.integers(1, N // 4 + 1)]))
    v = line(kind)
    p0, p1 = where + 8, where + 0x400
    uc.mem_write(where, rng.integers(0, 256, 0x800, dtype=np.uint8).tobytes())
    uc.mem_write(p0, v[:2 * na].astype("<i2").tobytes())
    uc.mem_write(p1, v[2 * na:].astype("<i2").tobytes())
    uc.mem_write(at, struct.pack("<IIIffII", p0, p1, na, scale(), scale(), 0x4000, 0))
    return na


def run(name, ping, l, r, one, gs, gf):  # noqa: E741
    uc.mem_write(L - 16, b"\x5a" * 0x230)
    uc.mem_write(R_ - 16, b"\x5a" * 0x230)
    uc.mem_write(OUT - 16, b"\x5a" * 0x430)
    uc.mem_write(L, f32(l))
    if not one or ping:                                           # (one channel with Ping-Pong: the second is written, not read)
        uc.mem_write(R_, f32(r))
    keep = [0x1000 + k for k in range(8)]
    for q, v in zip(CORE[4:], keep):
        uc.reg_write(q, v)
    for k in range(16, 32):
        uc.reg_write(S[k], 0x41000000 + k)
    uc.reg_write(S[0], struct.unpack("<I", f32(gs))[0])
    uc.reg_write(S[1], struct.unpack("<I", f32(gf))[0])
    args = [T, L, R_ if not one or ping else 0, S1] + ([S2, OUT] if ping else [OUT])
    for q, v in zip(CORE, args[:4]):
        uc.reg_write(q, v)
    uc.mem_write(STACK, struct.pack(f"<{len(args) - 4}I", *args[4:]))
    uc.reg_write(A.UC_ARM_REG_SP, STACK)
    uc.reg_write(A.UC_ARM_REG_LR, RET | 1)
    count[0] = 0
    uc.emu_start(sym[name] | 1, RET, count=100_000)
    assert uc.reg_read(A.UC_ARM_REG_PC) == RET
    kept = [uc.reg_read(q) for q in CORE[4:]] == keep and [uc.reg_read(q) for q in S[16:]] == [0x41000000 + k for k in range(16, 32)]
    return (uc.reg_read(CORE[0]), bytes(uc.mem_read(L - 16, 0x230)), bytes(uc.mem_read(R_ - 16, 0x230)), bytes(uc.mem_read(OUT - 16, 0x430)),
            kept, uc.reg_read(A.UC_ARM_REG_SP) == STACK)


cost = {}
for name, ping, one, what in (("fuse_0s", 0, 0, "two channels"), ("fuse_0m", 0, 1, "one channel"), ("ping_0s", 1, 0, "Ping-Pong, two channels"),
                              ("ping_0m", 1, 1, "Ping-Pong on a pad of one channel")):
    bad, met, new, old = [], set(), [], []
    for k in range(600):
        na = span(S1, LINE, k % 3 if k % 7 else 0)
        nb = span(S2, LINE + 0x1000, k // 3 % 3)
        l, r = sound(k % 6), sound(k // 6 % 6)  # noqa: E741
        gs, gf = (np.float32(rng.choice([0.0, 1.0, rng.uniform(0, 1), rng.uniform(0, 1), 3.7])) for _ in range(2))
        st = bytearray(rng.integers(0, 256, STATE, dtype=np.uint8).tobytes())
        st[GS:GS + 4], st[GF:GF + 4] = f32(gs), f32(gf)
        uc.mem_write(T, bytes(st))
        a = run(name, ping, l, r, one, gs, gf)
        new.append(count[0])
        b = run(name + "v", ping, l, r, one, gs, gf)
        old.append(count[0])
        met.add(na)
        if a != b or not a[4] or not a[5] or bytes(uc.mem_read(T, STATE)) != bytes(st):
            bad.append((k, na, nb, [x == y for x, y in zip(a, b)]))
    check(f"{what}: 600 blocks ({len(met)} places for the pieces to meet) are the C's to the bit, and nothing else is touched", not bad, bad[:4])
    cost[name] = (max(new), min(old))
print("instructions a block, the most here / the least in C with moving gains:", cost)
check("fewer instructions than ever a block of the C",
      all(new < c for (new, _), c in zip(cost.values(), (4000, 2100, 4900, 3000))), cost)
g = subprocess.run([sys.executable, "tools/gen_gran.py", "--check", "src/padfx/padfx_dsp.c"], capture_output=True, text=True)
model = dict((k, float(v)) for k, v in re.findall(r"^(\w+): ([\d.]+) cycles a frame", g.stdout, re.M))
check("their bodies are the generator's (tools/gen_gran.py)", g.returncode == 0, (g.stdout + g.stderr)[-300:])
check("...in the cycle model 16.5, 8, 18.5 and 12.5 cycles a frame at most (the C: 41, 24, 44, 26)",
      all(model.get(k, 99) <= v for k, v in (("line_s4", 16.5), ("line_m8", 8), ("ping_s4", 18.5), ("ping_m4", 12.5))), model)
print(f"{fails} failure(s)")
sys.exit(1 if fails else 0)
