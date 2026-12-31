"""The loops of a pad's own filter as scheduled asm (2.11: padfx_kern.inc, tools/gen_padfx.py), under Unicorn with the unit's FPSCR (FZ, DN).

The filter alone, On with the delay and In the delay, one read point and Ping-Pong, one channel and two, the coefficients at rest and on the
move: seventeen loops against the C they stand in for, which is in the image for the blocks they do not take (padfx_dsp.c filt_c, fuse_1* and _2*, ping_1*
and _2*).
- Random blocks: the pad's own sound and the filter's states normal, silent, denormal, huge, infinite, NaN, -0, any words; every place the
  line's two pieces can meet at (Ping-Pong: both points'), any scale; each Mode, Res to its top; on the move the coefficients alone, the Mode
  and Res too, Send and Feedback too. Both channels, what goes into the line, the or of its bits, the whole state, r4-r11, sp, s16-s31, and nothing
  written past the block.
- That the asm is what ran, in all the blocks it is for, each time in fewer instructions than the C, and under a ceiling.
- The file is the generator's, and costs what its cycle model said.
- The comparison itself: two additions of one loop put the other way round, a change of rounding alone, are seen.
NOT run: the unit's cycles (modelled) and its instruction cache.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import multiprocessing as mp
import os
import re
import struct

import numpy as np
from unicorn import UC_HOOK_BLOCK
from unicorn import arm_const as A

import fwrig
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import RET, STACK, Emu
from page2rig import cvalue

N, FS, BLOCKS, fails = 128, 48000, 200, 0
LOOPS = ["filt"] + [f"{p}_{f}{x}" for p in ("fuse", "ping") for f in (1, 2) for x in ("m", "s", "mv", "sv")]
KERN = {"fuse_1": "on", "fuse_2": "in", "ping_1": "pon", "ping_2": "pin"}
NAMES = [f"{k}_{x}" for k in ("filt", *KERN.values()) for x in ("s", "m", "sv", "mv")]
# instructions a block, at most (the wrapper's in it), at rest and on the move
MOST = {"filt": 4000, "fuse_1m": 3280, "fuse_1s": 6050, "fuse_1mv": 4000, "fuse_1sv": 7170, "fuse_2m": 3280, "fuse_2s": 6050, "fuse_2mv": 4000,
        "fuse_2sv": 7170, "ping_1m": 4180, "ping_1s": 6500, "ping_1mv": 4770, "ping_1sv": 7680, "ping_2m": 5250, "ping_2s": 8160, "ping_2mv": 5960,
        "ping_2sv": 8870}
# cycles a frame in the model, at most (the C: 24, 16, 29, 19; 56, 32, 61, 37; 62, 34, 67, 37; 58, 34, 67, 40; 78, 51, 83, 53)
MODEL = {"filt": (18.5, 11.5, 22, 15.5), "on": (32.5, 18, 38, 22), "in": (32, 21, 39, 23.5), "pon": (35, 21.5, 43, 25.5), "pin": (44, 29, 50, 34)}
BASE = 0x24050000
T, S1, S2, L, R_, OUT, LINE = (BASE + o for o in (0, 0x400, 0x440, 0x800, 0xC00, 0x1000, 0x2000))
CORE = [getattr(A, f"UC_ARM_REG_R{k}") for k in range(12)]
S = [getattr(A, f"UC_ARM_REG_S{k}") for k in range(32)]
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
f32 = lambda v: np.asarray(v, "<f4").tobytes()  # noqa: E731


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


def sound(rng, kind, n=N):
    x = rng.uniform(-1, 1, n).astype("<f4")
    if kind == 1:
        x[:] = 0
    elif kind == 2:
        x *= np.float32(1e-39)
    elif kind == 3:
        x *= np.float32(10.0 ** rng.integers(0, 38))
    elif kind == 4:                                               # any words: infinite, NaN, denormal
        x = rng.integers(0, 1 << 32, n, dtype=np.uint32).view("<f4")
    elif kind == 5:
        x[rng.integers(0, n, max(1, n // 14))] = rng.choice(np.array([np.inf, -np.inf, np.nan, 0.0, -0.0, 1.0, -1.0, 1e30, -1e-30], "<f4"))
    elif kind == 6:
        x = (np.sin(np.arange(n) * rng.uniform(0, 3)) * rng.uniform()).astype("<f4")
    elif kind == 7:
        x *= np.float32(10.0 ** -rng.integers(30, 40))
    elif kind == 8:
        x[:] = np.float32(-0.0)
    return x


def coef(cut, res, mode):
    """ka .. km as pfx_coef works them out (here only so that they are such numbers)"""
    x = np.pi / FS * min(20 * 2 ** (10 * cut), .45 * FS)
    g, r = x * (15 - x * x) / (15 - 6 * x * x), 10 / 2 ** (7.5 * res)
    h = 1 / (1 + g * (r + g))
    b, lv = 2 * g * h, np.sqrt(1.3454 * r) if r < .7433 and mode in (0, 2) else 1.0
    bp, hp, lp = r if mode == 1 else 0., 0. if mode in (0, 1) else lv, 0. if mode in (1, 2) else lv
    return np.array([-b * (r + g), b, b * g, h * (hp + bp * g + lp * g * g), h * (bp + lp * g - hp * (r + g)), lp], "<f4")


class Rig:
    def __init__(self, seed):
        self.e, self.rng = Emu(fwrig.IMAGE, "out/cave.elf"), np.random.default_rng(seed)
        self.uc, self.sym = self.e.uc, self.e.sym
        self.n, self.hit, size = 0, 0, {}
        self.asm = {self.sym[k] & ~1 for k in NAMES}

        def block(u, a, z, _):
            if (a, z) not in size:
                size[a, z] = sum(1 for _ in MD.disasm_lite(bytes(u.mem_read(a, z)), a))
            self.n += size[a, z]
            self.hit += a in self.asm
        self.uc.hook_add(UC_HOOK_BLOCK, block)

    def span(self, at, where, kind):
        """a block of the line at `where`, in two pieces that meet after `na` frames; what is around them must not count"""
        rng = self.rng
        na = int(rng.choice([N, 0, rng.integers(1, N + 1), *(2 * rng.integers(1, N // 2 + 1, 3))]))
        v = rng.integers(-32768, 32768, 2 * N, dtype=np.int16)
        if kind == 1:
            v[:] = 0
        elif kind == 2:
            v = rng.choice(np.array([-32768, 32767, -1, 0, 1], "<i2"), 2 * N)
        k = rng.integers(0, 16, 2)
        sc = [0.0 if not i else struct.unpack("<f", struct.pack("<I", (int(i) + 1 - 26 + 127) << 23 | 0x100))[0] for i in k]
        p0, p1 = where + 8, where + 0x400
        self.uc.mem_write(where, rng.integers(0, 256, 0x800, dtype=np.uint8).tobytes())
        self.uc.mem_write(p0, v[:2 * na].astype("<i2").tobytes())
        self.uc.mem_write(p1, v[2 * na:].astype("<i2").tobytes())
        self.uc.mem_write(at, struct.pack("<IIIffII", p0, p1, na, *sc, 0x4000, 0))
        return na

    def run(self, name, args, fl, mem):
        """one call from the memory `mem` -> what it gave: r0 (a loop's), whether the registers are kept, the memory after it"""
        uc = self.uc
        for a, v in mem:
            uc.mem_write(a, v)
        uc.reg_write(A.UC_ARM_REG_FPSCR, 0x3000000)
        keep = [0x1000 + k for k in range(8)]
        for q, v in zip(CORE[4:], keep):
            uc.reg_write(q, v)
        for k in range(16, 32):
            uc.reg_write(S[k], 0x41000000 + k)
        for k, v in enumerate(fl):
            uc.reg_write(S[k], struct.unpack("<I", f32(v))[0])
        for q, v in zip(CORE, args[:4]):
            uc.reg_write(q, v)
        if args[4:]:
            uc.mem_write(STACK, struct.pack(f"<{len(args) - 4}I", *args[4:]))
        uc.reg_write(A.UC_ARM_REG_SP, STACK)
        uc.reg_write(A.UC_ARM_REG_LR, RET | 1)
        self.n = self.hit = 0
        uc.emu_start(self.sym[name] | 1, RET, count=100_000)
        assert uc.reg_read(A.UC_ARM_REG_PC) == RET, name
        kept = [uc.reg_read(q) for q in CORE[4:]] == keep and uc.reg_read(A.UC_ARM_REG_SP) == STACK and \
            [uc.reg_read(q) for q in S[16:]] == [0x41000000 + k for k in range(16, 32)]
        return uc.reg_read(CORE[0]) if fl else 0, kept, [bytes(uc.mem_read(a, len(v))) for a, v in mem]


def loop(job):
    """BLOCKS random blocks of one loop -> (its name, what differs, the places the pieces met at, blocks the asm ran in, those it is for,
    the most instructions of it, the worst of its part of the C's)"""
    name, blocks, spoil = job
    g = Rig(LOOPS.index(name) + 1)
    rng, uc = g.rng, g.uc
    off = {k: cvalue(f"offsetof(struct pfx_state, {k})", "padfx_dsp.h") for k in ("s", "z", "p", "k", "k_to", "gs", "gf", "moves")}
    size = cvalue("sizeof(struct pfx_state)", "padfx_dsp.h")
    if spoil:
        other_way_round(g)
    ping, alone = name.startswith("ping"), name == "filt"
    bad, met, ran, due, most, part = [], set(), 0, 0, 0, 0.0
    for k in range(blocks):
        st, mv = (k & 1, k >> 1 & 1) if alone else ("s" in name[6:], name.endswith("v"))
        w, how = bytearray(rng.integers(0, 256, size, dtype=np.uint8).tobytes()), k // 5 % 3 if mv else 0     # 1: the Mode, Res; 2: the gains
        mode, res = int(rng.integers(0, 4)), float(rng.choice([.5, 1.0, 0.0, rng.uniform()]))
        now = coef(rng.uniform(), res, mode)
        to = now if not mv else coef(rng.uniform(), rng.uniform(), int(rng.integers(0, 4))) if how == 1 else coef(rng.uniform(), res, mode)
        gs, gf = (np.float32(rng.choice([0.0, 1.0, rng.uniform(), rng.uniform()])) for _ in range(2))
        g0, f0 = (gs, gf) if how != 2 else (np.float32(rng.uniform()), np.float32(rng.uniform()))
        for at, v in ((off["k"], now.tobytes()), (off["k_to"], to.tobytes()), (off["gs"], f32(g0)), (off["gf"], f32(f0)), (off["moves"], bytes([int(mv)])),
                      *((off[m], sound(rng, (0, 0, 0, 1, 2, 7, 4, 3)[k % 8], 4).tobytes()) for m in ("s", "z", "p"))):
            w[at:at + len(v)] = v
        edge = b"\x5a" * 16
        l, r = sound(rng, k % 9), sound(rng, k // 9 % 9)  # noqa: E741
        mem = [(T - 16, edge + bytes(w) + edge), (L - 16, edge + f32(l) + edge), (R_ - 16, edge + (f32(r) if st or ping else edge * (N // 4)) + edge),
               (OUT - 16, edge * (N // 2 + 2))]
        odd = 0
        if alone:
            args, fl, c, new = [T, T + off["z"], L, R_ if st else 0], (), "filt_c", "filt"
        else:
            na, nb = g.span(S1, LINE, k % 3), g.span(S2, LINE + 0x1000, k // 3 % 3)
            odd = (na | nb if ping else na) & 1
            met.add((na, nb) if ping else na)
            args, fl, c, new = [T, L, R_ if st or ping else 0, S1] + ([S2, OUT] if ping else [OUT]), (gs, gf), name, name + "_k"
        a = g.run(c, args, fl, mem)
        cost = g.n
        b = g.run(new, args, fl, mem)
        mine = not odd and not (mv and (now[5] != to[5] or (not alone and (gs != g0 or gf != f0))))
        due, ran = due + mine, ran + (g.hit > 0)
        if mine:
            most, part = max(most, g.n), max(part, g.n / cost)
        if a != b or not a[1] or not b[1] or mine != (g.hit > 0):
            bad.append((k, how, mine, g.hit, a[0] == b[0], a[1], b[1], [x == y for x, y in zip(a[2], b[2])]))
    return name, bad, len(met), ran, due, most, part


def other_way_round(g):
    """filt_m with two of its fused additions into the same register, whose operands are there already, the other way round: the
    same sum, rounded otherwise"""
    at = g.sym["filt_m"] & ~1
    code = list(MD.disasm(bytes(g.uc.mem_read(at, 400)), at))
    for i, x in enumerate(code):
        for y in code[i + 1:]:
            if x.mnemonic == y.mnemonic == "vfma.f32" and x.op_str.split(", ")[0] == y.op_str.split(", ")[0]:
                d, mid = x.op_str.split(", ")[0], code[i + 1:code.index(y)]
                used = {*x.op_str.split(", ")[1:], *y.op_str.split(", ")[1:]}
                if not any(d in re.split(r"[, ]+", m.op_str) or m.op_str.split(", ")[0] in used for m in mid) and d not in used:
                    g.uc.mem_write(x.address, bytes(y.bytes))
                    g.uc.mem_write(y.address, bytes(x.bytes))
                    g.uc.ctl_flush_tb()
                    return
    raise AssertionError("no such pair")


def body(c):
    """the generator's text of one loop, and its cost in the model"""
    z = GP.make(c)
    return z[0], z[3], GP.text(z)


if __name__ == "__main__":
    syms = Emu(fwrig.IMAGE, "out/cave.elf").sym
    check("the filter's twenty loops are asm of their own, the C beside them", all(k in syms for k in [*NAMES, "filt_c", *LOOPS[1:]]))
    if fails:
        sys.exit(1)
    sys.path.insert(0, os.path.abspath("tools"))
    import gen_padfx as GP                                        # (the workers have it by the fork)
    with mp.get_context("fork").Pool(4) as pool:
        got = pool.map_async(loop, [(n, BLOCKS * (3 if n == "filt" else 1), 0) for n in LOOPS] + [("filt", 80, 1)], chunksize=1)
        made = pool.map_async(body, GP.CH, chunksize=1)
        got, made = got.get(), made.get()
    *got, spoilt = got
    for name, bad, met, ran, due, most, part in got:
        what = "the filter alone" if name == "filt" else f"{name} ({met} places for the pieces to meet)"
        check(f"{what}: {BLOCKS * (3 if name == 'filt' else 1)} blocks are the C's to the bit, nothing else is touched, the asm in the {due} it is for",
              not bad and ran == due > BLOCKS // 5, bad[:3] or (ran, due))
    print("instructions a block, at most, and the worst part of the C's:", {n: (m, round(p, 2)) for n, _, _, _, _, m, p in got})
    check("their cost: under a ceiling each, and under the C's in every block", all(m <= MOST[n] and p < 1 for n, _, _, _, _, m, p in got),
          [(n, m, MOST[n], p) for n, _, _, _, _, m, p in got if m > MOST[n] or p >= 1])
    check("two additions the other way round, a rounding: seen", spoilt[1], spoilt)
    check("the file is the generator's (tools/gen_padfx.py)", open("src/padfx/padfx_kern.inc").read() == GP.HEAD + "".join(t for _, _, t in made))
    model = {n: c for n, c, _ in made}
    check("...in the cycle model as cheap as it says", all(model[f"{k}_{x}"] <= v for k, row in MODEL.items() for x, v in zip(("s", "m", "sv", "mv"), row)), model)
    print(f"{fails} failure(s)")
    sys.exit(1 if fails else 0)
