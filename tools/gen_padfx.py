"""gen_padfx.py: the loops of a pad's own filter (padfx_kern.inc, for padfx_dsp.c) as scheduled asm: the filter alone (filt_*),
On with the delay (on_*), In the delay (in_*), and the same two in Ping-Pong (pon_*, pin_*); _m one channel, _s two; v: the
coefficients move.

A body does, per frame, the float operations of the C loops they stand in for (padfx_dsp.c filt_c, fuse, ping) on the same operands, in each
value's own order; the frames of a turn (one, two or four) and the independent work in them are only interleaved, by gen_gran.py's
scheduler on the cycle model's issue rules. So the outputs are the C's, bit for bit (test_padfx_kern.py).

  .venv/bin/python tools/gen_padfx.py src/padfx/padfx_kern.inc            writes the file
  .venv/bin/python tools/gen_padfx.py --check src/padfx/padfx_kern.inc    ends with 1 if the file is not the generator's

Deterministic (fixed seeds). STEPS (environment): how far the search goes; the file is made with the default.
Registers: r0 l, r1 r, r2 the line's near point, r3 the far one (Ping-Pong), r4 what goes in, r5 the or of its bits, r6 the end.
"""
import multiprocessing as mp
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gen_gran import _bits, _ends, _goes_in, _goes_in1, tune  # noqa: E402

STEPS = int(os.environ.get("STEPS", "20000"))


class Regs:
    """s-registers by name, in the order they are asked for"""
    made = []

    def __init__(s):
        s.n, s.m = 0, {}
        s.made.append(s)

    def __getitem__(s, k):
        if k not in s.m:
            s.m[k] = f"s{s.n}"; s.n += 1; assert s.n <= 32, "registers"
        return s.m[k]

XR = 1                      # 1: a value of the line has a register of its own; 0: there are not enough, it takes a used one
def svf(R, ch, t, c, y, src, copy=True):
    """one channel's frame: t, c, y temporaries; src: lines that leave x - s2 in t (they may read s2)"""
    s1, s2 = R[ch + "1"], R[ch + "2"]
    L = list(src)
    L += [f"vmul.f32 {y}, {s1}, {R['ks']}", f"vfma.f32 {y}, {t}, {R['kd']}"]
    if copy:
        L += [f"vmov.f32 {c}, {s2}", f"vfma.f32 {y}, {c}, {R['km']}"]
    else:
        L += [f"vfma.f32 {y}, {s2}, {R['km']}"]
    L += [f"vfma.f32 {s2}, {s1}, {R['kb']}", f"vfma.f32 {s1}, {s1}, {R['ka']}", f"vfma.f32 {s2}, {t}, {R['kc']}", f"vfma.f32 {s1}, {t}, {R['kb']}"]
    return L

MOVE = ("ka", "kb", "kc", "kd", "ks")
def ramp(R):
    return [f"vadd.f32 {R[k]}, {R[k]}, {R['v' + k]}" for k in MOVE]

def consts(R, st, delay, ping, move):
    for k in ("ka", "kb", "kc", "kd", "ks", "km"): R[k]
    for k in ("a1", "a2") + (("b1", "b2") if st else ()): R[k]
    if delay:
        for k in ("gs", "gf", "ca") + (("cb",) if ping else ()): R[k]
    if move:
        for k in MOVE: R["v" + k]

def filt(n, st, move=0, copy=True):
    R = Regs(); consts(R, st, 0, 0, move); L = []
    for f in range(n):
        if move: L += ramp(R)
        for ch, r in (("a", "r0"), ("b", "r1"))[:1 + st]:
            t, c, y = (R[f"{v}{ch}{f}"] for v in "tcy")
            L += svf(R, ch, t, c, y, [f"vldr {t}, [{r}, #{4*f}]", f"vsub.f32 {t}, {t}, {R[ch+'2']}"], copy)
            L += [f"vstr {y}, [{r}, #{4*f}]"]
    A, tail = _ends([("r0", 4*n)] + ([("r1", 4*n)] if st else []), "r6")
    return L + A, tail

TT = (("r7", "r8"), ("r9", "r10"), ("r11", "r12"), ("lr", "r7"))
def line_on(n, st, move=0, copy=True):
    """Filter On, with the delay (one read point)"""
    R = Regs(); consts(R, st, 1, 0, move); L = []; T1 = ("r7", "r8", "r9", "r10", "r11", "r12", "lr", "r3")
    for f in range(n):
        if move: L += ramp(R)
        us = []
        for i, (ch, r) in enumerate((("a", "r0"), ("b", "r1"))[:1 + st]):
            t, c, y = (R[f"{v}{ch}{f}"] for v in "tcy")
            L += svf(R, ch, t, c, y, [f"vldr {t}, [{r}, #{4*f}]", f"vsub.f32 {t}, {t}, {R[ch+'2']}"], copy)
            # x: t's register after it; u: c's
            x, u = (R[f"x{ch}{f}"] if XR else t), c
            if i == 0: L += [f"vldr {x}, [r2, #{4*f}]", f"vcvt.f32.s16 {x}, {x}, #0"]
            else: L += [f"ldrsh.w {TT[f][1]}, [r2, #{4*f+2}]", f"vmov {x}, {TT[f][1]}", f"vcvt.f32.s32 {x}, {x}"]
            L += [f"vmul.f32 {x}, {x}, {R['ca']}", f"vmul.f32 {u}, {x}, {R['gf']}", f"vadd.f32 {x}, {x}, {y}", f"vstr {x}, [{r}, #{4*f}]",
                  f"vfma.f32 {u}, {y}, {R['gs']}", f"vcvt.s32.f32 {u}, {u}, #26"]
            us.append(u)
        if st: L += GIN(R, "r4", f, TT[f], us)
        elif n == 1: L += _goes_in1("r4", T1[0], us[0])
        elif f % 2:
            L += GIN1(R, "r4", f - 1, T1[f-1], T1[f], prev, us[0])
        prev = us[0]
    A, tail = _ends([("r0", 4*n)] + ([("r1", 4*n)] if st else []) + [("r2", 4*n), ("r4", (8 if st else 4)*n)], "r6")
    return L + A, tail

def GIN(R, o, f, ab, us):
    a, b = ab
    if int(us[1][1:]) == int(us[0][1:]) + 1: return _goes_in(o, 2*f, a, b, us[0], us[1])
    return [f"vmov {a}, {us[0]}", f"vmov {b}, {us[1]}", f"strd {a}, {b}, [{o}, #{8*f}]"] + _bits(a) + _bits(b)
def GIN1(R, o, f, a, b, u, v):
    if int(v[1:]) == int(u[1:]) + 1: return _goes_in(o, f, a, b, u, v)
    return [f"vmov {a}, {u}", f"vmov {b}, {v}", f"strd {a}, {b}, [{o}, #{4*f}]"] + _bits(a) + _bits(b)

def line_in(n, st, move=0, copy=True):
    """the filter In the delay (one read point)"""
    R = Regs(); consts(R, st, 1, 0, move); L = []; T1 = ("r7", "r8", "r9", "r10", "r11", "r12", "lr", "r3")
    for f in range(n):
        if move: L += ramp(R)
        us = []
        for i, (ch, r) in enumerate((("a", "r0"), ("b", "r1"))[:1 + st]):
            t, c, y = (R[f"{v}{ch}{f}"] for v in "tcy")
            v = R[f"v{ch}{f}"]
            if i == 0: S = [f"vldr {v}, [r2, #{4*f}]", f"vcvt.f32.s16 {v}, {v}, #0"]
            else: S = [f"ldrsh.w {TT[f][1]}, [r2, #{4*f+2}]", f"vmov {v}, {TT[f][1]}", f"vcvt.f32.s32 {v}, {v}"]
            S += [f"vmov.f32 {t}, {R[ch+'2']}", f"vfnms.f32 {t}, {v}, {R['ca']}"]
            L += svf(R, ch, t, c, y, S, copy)
            d, u = v, c
            L += [f"vldr {d}, [{r}, #{4*f}]", f"vmul.f32 {u}, {y}, {R['gf']}", f"vadd.f32 {y}, {y}, {d}", f"vfma.f32 {u}, {d}, {R['gs']}",
                  f"vstr {y}, [{r}, #{4*f}]", f"vcvt.s32.f32 {u}, {u}, #26"]
            us.append(u)
        if st: L += GIN(R, "r4", f, TT[f], us)
        elif n == 1: L += _goes_in1("r4", T1[0], us[0])
        elif f % 2: L += GIN1(R, "r4", f - 1, T1[f-1], T1[f], prev, us[0])
        prev = us[0]
    A, tail = _ends([("r0", 4*n)] + ([("r1", 4*n)] if st else []) + [("r2", 4*n), ("r4", (8 if st else 4)*n)], "r6")
    return L + A, tail

def ping_on(n, st, move=0, copy=True):
    """Filter On, the delay in Ping-Pong. r2 the near point (heard on the left), r3 the far one"""
    R = Regs(); consts(R, st, 1, 1, move); L = []; TM = (("r7", "r8"), ("r9", "r10"), ("r11", "r12"), ("lr", "r7")); prev = None
    for f in range(n):
        if move: L += ramp(R)
        a, b = TT[f] if st else TM[f]
        t, c, y = (R[f"{v}a{f}"] for v in "tcy")
        L += svf(R, "a", t, c, y, [f"vldr {t}, [r0, #{4*f}]", f"vsub.f32 {t}, {t}, {R['a2']}"], copy)
        # the far point's right: heard on the right, and back in
        p, q = R[f"p{f}"], (R[f"q{f}"] if XR else c)
        L += [f"ldrsh.w {b}, [r3, #{4*f+2}]", f"vmov {p}, {b}", f"vcvt.f32.s32 {p}, {p}", f"vmul.f32 {p}, {p}, {R['cb']}"]
        if st:
            t2, c2, y2 = (R[f"{v}b{f}"] for v in "tcy")
            L += svf(R, "b", t2, c2, y2, [f"vldr {t2}, [r1, #{4*f}]", f"vsub.f32 {t2}, {t2}, {R['b2']}"], copy)
            u, g = c, c2
            L += [f"vldr {t}, [r3, #{4*f}]", f"vcvt.f32.s16 {t}, {t}, #0", f"vmul.f32 {t}, {t}, {R['cb']}", f"vmul.f32 {u}, {t}, {R['gf']}",
                  f"vfma.f32 {u}, {y}, {R['gs']}", f"vcvt.s32.f32 {u}, {u}, #26",
                  f"vmul.f32 {g}, {p}, {R['gf']}", f"vfma.f32 {g}, {y2}, {R['gs']}", f"vcvt.s32.f32 {g}, {g}, #26",
                  f"vadd.f32 {p}, {p}, {y2}", f"vstr {p}, [r1, #{4*f}]"]
            L += GIN(R, "r4", f, (a, b), (u, g))
            v = t2
        else:
            u = q
            L += [f"vmul.f32 {u}, {p}, {R['gf']}", f"vfma.f32 {u}, {y}, {R['gs']}", f"vcvt.s32.f32 {u}, {u}, #26",
                  f"vadd.f32 {p}, {p}, {y}", f"vstr {p}, [r1, #{4*f}]"]
            if n == 1: L += _goes_in1("r4", a, u)
            elif f % 2: L += GIN1(R, "r4", f - 1, TM[f-1][0], a, prev, u)
            prev = u
            v = t
        L += [f"vldr {v}, [r2, #{4*f}]", f"vcvt.f32.s16 {v}, {v}, #0", f"vfma.f32 {y}, {v}, {R['ca']}", f"vstr {y}, [r0, #{4*f}]"]
    A, tail = _ends([(f"r{k}", 4*n) for k in range(4)] + [("r4", (8 if st else 4)*n)], "r6")
    return L + A, tail

def ping_in(n, st, move=0, copy=True):
    """the filter In the delay, Ping-Pong: on the near point (a), the far one's right (b) and, two channels, its left (c)"""
    R = Regs()
    for k in ("ka", "kb", "kc", "kd", "ks", "km", "a1", "a2", "b1", "b2") + (("c1", "c2") if st else ()) + ("gs", "gf", "ca", "cb"): R[k]
    if move:
        for k in MOVE: R["v" + k]
    L = []; TM = (("r7", "r8"), ("r9", "r10"), ("r11", "r12"), ("lr", "r7")); prev = None
    for f in range(n):
        if move: L += ramp(R)
        a, b = TT[f] if st else TM[f]
        Y = {}
        for ch, src in (("a", "r2"), ("b", None), ("c", "r3"))[:2 + st]:
            t, y = R[f"t{ch}{f}"], R[f"y{ch}{f}"]
            c = R[f"c{ch}{f}"] if copy else None
            v = R[f"v{ch}{f}"] if XR or not copy else c
            if src: S = [f"vldr {v}, [{src}, #{4*f}]", f"vcvt.f32.s16 {v}, {v}, #0"]
            else: S = [f"ldrsh.w {b}, [r3, #{4*f+2}]", f"vmov {v}, {b}", f"vcvt.f32.s32 {v}, {v}"]
            S += [f"vmov.f32 {t}, {R[ch+'2']}", f"vfnms.f32 {t}, {v}, {R['ca' if ch == 'a' else 'cb']}"]
            L += svf(R, ch, t, c, y, S, copy)
            Y[ch] = (y, t, v)
        ya, ta, va = Y["a"]; yb, tb, vb = Y["b"]
        if st:
            yc, tc, vc = Y["c"]
            L += [f"vldr {va}, [r0, #{4*f}]", f"vadd.f32 {ya}, {ya}, {va}", f"vstr {ya}, [r0, #{4*f}]",
                  f"vldr {vb}, [r1, #{4*f}]", f"vmul.f32 {tb}, {yb}, {R['gf']}", f"vadd.f32 {yb}, {yb}, {vb}", f"vstr {yb}, [r1, #{4*f}]",
                  f"vmul.f32 {tc}, {yc}, {R['gf']}", f"vfma.f32 {tc}, {va}, {R['gs']}", f"vfma.f32 {tb}, {vb}, {R['gs']}",
                  f"vcvt.s32.f32 {tc}, {tc}, #26", f"vcvt.s32.f32 {tb}, {tb}, #26"]
            L += GIN(R, "r4", f, (a, b), (tc, tb))
        else:
            L += [f"vldr {va}, [r0, #{4*f}]", f"vadd.f32 {ya}, {ya}, {va}", f"vstr {ya}, [r0, #{4*f}]",
                  f"vmul.f32 {tb}, {yb}, {R['gf']}", f"vadd.f32 {yb}, {yb}, {va}", f"vstr {yb}, [r1, #{4*f}]",
                  f"vfma.f32 {tb}, {va}, {R['gs']}", f"vcvt.s32.f32 {tb}, {tb}, #26"]
            if n == 1: L += _goes_in1("r4", a, tb)
            elif f % 2: L += GIN1(R, "r4", f - 1, TM[f-1][0], a, prev, tb)
            prev = tb
    A, tail = _ends([(f"r{k}", 4*n) for k in range(4)] + [("r4", (8 if st else 4)*n)], "r6")
    return L + A, tail

# name, body, frames a turn, two channels, moving, a copy of s2 (else the output waits for it)
CH = [("filt_s", "filt", 2, 1, 0, True), ("filt_m", "filt", 4, 0, 0, True), ("filt_sv", "filt", 1, 1, 1, False), ("filt_mv", "filt", 2, 0, 1, True),
      ("on_s", "line_on", 2, 1, 0, False), ("on_m", "line_on", 2, 0, 0, True), ("on_sv", "line_on", 1, 1, 1, False), ("on_mv", "line_on", 2, 0, 1, False),
      ("in_s", "line_in", 2, 1, 0, False), ("in_m", "line_in", 2, 0, 0, True), ("in_sv", "line_in", 1, 1, 1, False), ("in_mv", "line_in", 2, 0, 1, True),
      ("pon_s", "ping_on", 2, 1, 0, False), ("pon_m", "ping_on", 2, 0, 0, True), ("pon_sv", "ping_on", 1, 1, 1, False), ("pon_mv", "ping_on", 2, 0, 1, False),
      ("pin_s", "ping_in", 1, 1, 0, False), ("pin_m", "ping_in", 2, 0, 0, False), ("pin_sv", "ping_in", 1, 1, 1, False), ("pin_mv", "ping_in", 2, 0, 1, False)]


def make(c):
    """-> (name, moving, floats in, cycles a frame, body, what it is, two channels)"""
    global XR
    name, fn, n, st, mv, cp = c
    fn_, regs = globals()[fn], []
    for XR in (1, 0):
        try:
            Regs.made = regs
            L, tail = fn_(n, st, mv, cp)
            break
        except AssertionError:                  # not enough registers
            pass
    R = regs[-1]
    c, body = min((tune(L, tail, STEPS, seed) for seed in (1, 2, 3)), key=lambda z: z[0])
    M = 6 + (4 if fn == "ping_in" else 2) + 2 * st + (0 if fn == "filt" else 4 if fn.startswith("ping") else 3) + 5 * mv
    assert R.m["ka"] == "s0" and M <= R.n
    return name, mv, M, c / n, body, fn, st


def text(z):
    """a kernel, naked: (l, r, near, far, o, frames, p); p: its floats, s0 up in the order of consts() - coefficients, states, gains, scales, the coefficients' steps -, the
    states (moving: all of them) put back"""
    name, mv, M, c, body, fn, st = z
    hi = max(int(x) for l in body for x in re.findall(r"(?<![.\w])s(\d+)", l)) // 2 + 1
    sz = 36 + 8 * max(0, hi - 8)
    k = 6 + (6 if fn == "ping_in" and st else 4 if fn == "ping_in" or st else 2)
    A = ["push {r4-r11, lr}"] + ([f"vpush {{d8-d{hi - 1}}}"] if hi > 8 else [])
    A += [f"ldrd r4, r6, [sp, #{sz}]", f"ldr r7, [sp, #{sz + 8}]", f"vldmia r7, {{s0-s{M - 1}}}", "push {r7}", "movs r5, #0",
          "add.w r6, r0, r6, lsl #2", ".balign 8", "1:"] + body + ["cmp.w r0, r6", "bne.w 1b", "pop {r7}"]
    A += [f"vstmia r7, {{s0-s{M - 1}}}"] if mv else ["adds r7, #24", f"vstmia r7, {{s6-s{k - 1}}}"]
    A += ["mov r0, r5"] + ([f"vpop {{d8-d{hi - 1}}}"] if hi > 8 else []) + ["pop {r4-r11, pc}"]
    return "\n".join([f"/* {name}: {c:.2f} cycles a frame in the model */", f"__attribute__((naked, noinline)) static uint32_t {name}(KARGS)", "{",
                      "    __asm__ volatile("] + [f'        "{t}\\n"' for t in A]) + ");\n}\n"


HEAD = """/* Generated by tools/gen_padfx.py: the pad filter's loops, included by padfx_dsp.c. Do not edit */
#define KARGS float *l __attribute__((unused)), float *r __attribute__((unused)), const int16_t *a __attribute__((unused)), \\
    const int16_t *b __attribute__((unused)), int32_t *o __attribute__((unused)), unsigned n __attribute__((unused)), \\
    float *p __attribute__((unused))
typedef uint32_t (*kern_fn)(KARGS);
"""


def main(path, check):
    with mp.get_context("fork").Pool(2) as pool:
        Z = pool.map(make, CH, chunksize=1)
    for z in Z:
        print(f"{z[0]}: {z[3]:.2f} cycles a frame in the model")
    new = HEAD + "".join(map(text, Z))
    if check:
        same = open(path).read() == new
        print("the file is the generator's" if same else f"{path} is NOT the generator's")
        return not same
    open(path, "w").write(new)
    return 0


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if a != "--check"]
    if len(A) != 1:
        sys.exit(__doc__)
    sys.exit(main(A[0], "--check" in sys.argv))
