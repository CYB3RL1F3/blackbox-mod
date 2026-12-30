"""gen_gran.py: the granular grain renderer's three loop bodies (src/gran_b2.c: mix4, and rs2's two), the one-channel
resampler's two (src/resample_b2.c: rs1's) and the pad delay's eight (src/padfx_dsp.c: line_* and ping_*) as scheduled asm.

Each body does, per sample, the float operations of stock's loops (FUN_08057db8's mix loop 0x08057ee2, FUN_080603ec's
0x08060408; the pad delay's: of its own loops in C, fuse and ping) with the same operands, in each value's own order; only the interleaving of independent work is chosen here:
gen_wt.py's list scheduler, then a random walk over the orders the register dependencies allow, both on the cycle model's
issue rules (cycles.py). So the outputs are bit for bit stock's (tools/diff_gran.py, test_gran.py, test_granclip.py; test_padfx_loop.py).

  .venv/bin/python tools/gen_gran.py src/gran_b2.c          rewrites the bodies between the file's "gen_gran" marks
                                                            (or src/resample_b2.c, src/padfx_dsp.c)
  .venv/bin/python tools/gen_gran.py --check src/gran_b2.c  ends with 1 if the file's bodies are not the generator's

Both print each body's cost in the model. Deterministic (a fixed seed), about a second. It needs what gen_wt.py needs:
capstone (.venv) and the arm-none-eabi assembler.
"""
import functools
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cycles  # noqa: E402
import gen_wt as G  # noqa: E402

_deps = G.deps_of


def deps_of(lines):
    """gen_wt's, plus the carry between an adds and its adc, which capstone leaves out of adc's reads"""
    R, W, CL = _deps(lines)
    for i, t in enumerate(lines):
        if t.startswith("adc"):
            R[i].add("cpsr")
        if t.startswith("adds"):
            W[i].add("cpsr")
    return R, W, CL


G.deps_of = deps_of


def tune(lines, tail, steps=4000, seed=1):
    """the body's cheapest order: the best of the list scheduler's modes, then single moves inside the dependencies
    (kept when no dearer, now and then when dearer). -> (cycles a pass, the lines in that order)"""
    start = G.best_sched(lines, tail, True)[2]
    n = len(lines)
    R, W, _ = G.deps_of(lines + tail)
    dep = [[bool(W[i] & R[j] or R[i] & W[j] or W[i] & W[j]) for j in range(n)] for i in range(n)]
    insns = list(G.md.disasm(G.assemble(lines + tail), 0x08100000))
    for k, ins in enumerate(insns):
        ins._cls, ins._rw = cycles.classify(ins), (sorted(R[k]), sorted(W[k]))

    def cost(order):
        L = [insns[i] for i in order] + insns[n:]
        return cycles.schedule(G.md, L, cycles.schedule(G.md, L)[1])[0]      # the second pass of the loop

    left = list(range(n))
    cur = [left.pop(next(p for p, i in enumerate(left) if lines[i] == t)) for t in start]
    c = cost(cur)
    best = (c, cur)
    rnd = random.Random(seed)
    for _ in range(steps):
        a = rnd.randrange(n)
        o = cur[:]
        x = o.pop(a)
        lo = hi = a
        while lo > 0 and not dep[o[lo - 1]][x]:
            lo -= 1
        while hi < n - 1 and not dep[x][o[hi]]:
            hi += 1
        o.insert(rnd.randint(lo, hi), x)
        k = cost(o)
        if k <= c or rnd.random() < 0.01:
            cur, c = o, k
            if c < best[0]:
                best = (c, o)
    return best[0], [lines[i] for i in best[1]]


def mix4():
    """four frames of output += input * window * gain, both channels. r0 r1 inputs, r2 r3 outputs, s0 s1 gains; r4 the
    window index's fraction, r5 the window's address / 4 + the index, r6 r7 their steps, r8 passes left"""
    L = []
    for f in range(4):
        w, xl, xr, ol, orr = (f"s{2 + 5 * f + k}" for k in range(5))
        a = "r12" if f % 2 == 0 else "lr"
        L += [f"lsl.w {a}, r5, #2", f"vldr {w}, [{a}]", "adds r4, r4, r6", "adc.w r5, r5, r7",
              f"vldr {xl}, [r0, #{4 * f}]", f"vldr {ol}, [r2, #{4 * f}]",
              f"vmul.f32 {xl}, {xl}, {w}", f"vfma.f32 {ol}, {xl}, s0", f"vstr {ol}, [r2, #{4 * f}]",
              f"vldr {xr}, [r1, #{4 * f}]", f"vldr {orr}, [r3, #{4 * f}]",
              f"vmul.f32 {xr}, {xr}, {w}", f"vfma.f32 {orr}, {xr}, s1", f"vstr {orr}, [r3, #{4 * f}]"]
    return L + [f"add.w r{k}, r{k}, #16" for k in range(4)], ["subs.w r8, r8, #1", "bne.w L0"]


def rs2():
    """one frame of the four-point resampler, both channels, at a source index not read before. r0 r1 the sources at the
    index, r2 r3 the outputs, s0 the rate, s1 the phase; r4 = how far the index moves"""
    return ["vldr s2, [r0, #8]", "vldr s3, [r0, #12]", "vldr s4, [r0]", "vldr s5, [r0, #4]",
            "vldr s6, [r1, #8]", "vldr s7, [r1, #12]", "vldr s8, [r1]", "vldr s9, [r1, #4]",
            "vsub.f32 s3, s3, s2", "vsub.f32 s2, s2, s4", "vsub.f32 s3, s3, s4", "vsub.f32 s10, s4, s5",
            "vadd.f32 s3, s3, s5", "vsub.f32 s10, s10, s3",
            "vsub.f32 s7, s7, s6", "vsub.f32 s6, s6, s8", "vsub.f32 s7, s7, s8", "vsub.f32 s11, s8, s9",
            "vadd.f32 s7, s7, s9", "vsub.f32 s11, s11, s7"] + rs2_same()[0], ["cmp.w r4, #0", "bne.w L0"]


def rs2_same():
    """the same at the index of the frame before: the terms made of the four samples alone (s2 s3 s10 s5 left, s6 s7 s11
    s9 right) are still there"""
    return ["vmul.f32 s12, s1, s1", "vmul.f32 s13, s3, s1", "vmul.f32 s14, s7, s1",
            "vmul.f32 s15, s10, s12", "vmul.f32 s16, s11, s12",
            "vfma.f32 s15, s12, s13", "vfma.f32 s16, s12, s14", "vfma.f32 s15, s2, s1", "vfma.f32 s16, s6, s1",
            "vadd.f32 s15, s15, s5", "vadd.f32 s16, s16, s9",
            "vadd.f32 s17, s1, s0", "vcvt.s32.f32 s18, s17", "vmov r4, s18", "vcvt.f32.s32 s18, s18",
            "vsub.f32 s1, s17, s18",
            "add.w r0, r0, r4, lsl #2", "add.w r1, r1, r4, lsl #2",
            "vstr s15, [r2]", "vstr s16, [r3]", "add.w r2, r2, #4", "add.w r3, r3, #4"], ["cmp.w r4, #0", "bne.w L0"]


def rs1():
    """rs2 for one channel. r0 the source at the index, r1 the output, s0 the rate, s1 the phase; r4 = how far it moves"""
    return ["vldr s2, [r0, #8]", "vldr s3, [r0, #12]", "vldr s4, [r0]", "vldr s5, [r0, #4]",
            "vsub.f32 s3, s3, s2", "vsub.f32 s2, s2, s4", "vsub.f32 s3, s3, s4", "vsub.f32 s10, s4, s5",
            "vadd.f32 s3, s3, s5", "vsub.f32 s10, s10, s3"] + rs1_same()[0], ["cmp.w r4, #0", "bne.w L0"]


def rs1_same():
    """the same at the index of the frame before (s2 s3 s10 s5 still there)"""
    return ["vmul.f32 s12, s1, s1", "vmul.f32 s13, s3, s1", "vmul.f32 s15, s10, s12", "vfma.f32 s15, s12, s13",
            "vfma.f32 s15, s2, s1", "vadd.f32 s15, s15, s5",
            "vadd.f32 s14, s1, s0", "vcvt.s32.f32 s11, s14", "vmov r4, s11", "vcvt.f32.s32 s11, s11",
            "vsub.f32 s1, s14, s11",
            "add.w r0, r0, r4, lsl #2", "vstr s15, [r1]", "add.w r1, r1, #4"], ["cmp.w r4, #0", "bne.w L0"]


# The pad delay (src/padfx_dsp.c). r0 r1 the pad's two channels, in place; s0 gs, s1 gf; r5 the or of what goes in the line.
# line_*: r2 the line, s2 its scale, r3 what goes in, r4 the end. ping_*: r2 the near point, s2 its scale, r3 the far one, s3
# its scale, r4 what goes in, r6 the end. _s two channels, _m one; the figure is the frames a pass
def _goes_in(o, at, a, b, u, v):
    """two samples as whole numbers: kept at o, their bits or-ed"""
    return [f"vmov {a}, {b}, {u}, {v}", f"strd {a}, {b}, [{o}, #{4 * at}]"] + _bits(a) + _bits(b)


def _goes_in1(o, a, u):
    return [f"vmov {a}, {u}", f"str {a}, [{o}, #0]"] + _bits(a)


def _bits(a):
    return [f"eor.w {a}, {a}, {a}, asr #31", f"orr.w r5, r5, {a}"]


def _ends(steps, end):
    return [f"add.w {r}, {r}, #{n}" for r, n in steps], [f"cmp.w r0, {end}", "bne.w L0"]


def line_s(n):
    L, T = [], (("r6", "r7"), ("r8", "r9"), ("r10", "r11"), ("r12", "lr"))
    for f in range(n):
        a, b = T[f]
        x, y, u, v, dl, dr = (f"s{4 + 6 * f + k}" for k in range(6))
        L += [f"vldr {x}, [r2, #{4 * f}]", f"ldrsh.w {b}, [r2, #{4 * f + 2}]", f"vmov {y}, {b}",
              f"vcvt.f32.s16 {x}, {x}, #0", f"vcvt.f32.s32 {y}, {y}", f"vldr {dl}, [r0, #{4 * f}]", f"vldr {dr}, [r1, #{4 * f}]",
              f"vmul.f32 {x}, {x}, s2", f"vmul.f32 {y}, {y}, s2", f"vmul.f32 {u}, {x}, s1", f"vmul.f32 {v}, {y}, s1",
              f"vfma.f32 {u}, {dl}, s0", f"vfma.f32 {v}, {dr}, s0", f"vadd.f32 {x}, {x}, {dl}", f"vadd.f32 {y}, {y}, {dr}",
              f"vstr {x}, [r0, #{4 * f}]", f"vstr {y}, [r1, #{4 * f}]",
              f"vcvt.s32.f32 {u}, {u}, #26", f"vcvt.s32.f32 {v}, {v}, #26"] + _goes_in("r3", 2 * f, a, b, u, v)
    A, tail = _ends((("r0", 4 * n), ("r1", 4 * n), ("r2", 4 * n), ("r3", 8 * n)), "r4")
    return L + A, tail


def line_m(n):
    L, T = [], ("r6", "r7", "r8", "r9", "r10", "r11", "r12", "lr")
    for f in range(n):
        x, dl, u = f"s{5 + 6 * (f // 2) + f % 2 * 2}", f"s{6 + 6 * (f // 2) + f % 2 * 2}", f"s{3 + 6 * (f // 2) + f % 2}"
        L += [f"vldr {x}, [r2, #{4 * f}]", f"vcvt.f32.s16 {x}, {x}, #0", f"vldr {dl}, [r0, #{4 * f}]",
              f"vmul.f32 {x}, {x}, s2", f"vmul.f32 {u}, {x}, s1", f"vfma.f32 {u}, {dl}, s0", f"vadd.f32 {x}, {x}, {dl}",
              f"vstr {x}, [r0, #{4 * f}]", f"vcvt.s32.f32 {u}, {u}, #26"]
        if f % 2:
            L += _goes_in("r3", f - 1, T[f - 1], T[f], f"s{3 + 6 * (f // 2)}", u)
        elif n == 1:
            L += _goes_in1("r3", T[0], u)
    A, tail = _ends((("r0", 4 * n), ("r2", 4 * n), ("r3", 4 * n)), "r4")
    return L + A, tail


def ping_s(n):
    L, T = [], (("r7", "r8"), ("r9", "r10"), ("r11", "r12"), ("lr", "r7"))
    for f in range(n):
        a, b = T[f]
        w, y, x, dl, dr, t = (f"s{4 + 6 * f + k}" for k in range(6))
        L += [f"vldr {x}, [r2, #{4 * f}]", f"vldr {w}, [r3, #{4 * f}]", f"ldrsh.w {a}, [r3, #{4 * f + 2}]", f"vmov {y}, {a}",
              f"vcvt.f32.s16 {x}, {x}, #0", f"vcvt.f32.s16 {w}, {w}, #0", f"vcvt.f32.s32 {y}, {y}",
              f"vldr {dl}, [r0, #{4 * f}]", f"vldr {dr}, [r1, #{4 * f}]",
              f"vmul.f32 {w}, {w}, s3", f"vmul.f32 {y}, {y}, s3", f"vadd.f32 {t}, {y}, {dr}", f"vstr {t}, [r1, #{4 * f}]",
              f"vmul.f32 {w}, {w}, s1", f"vmul.f32 {y}, {y}, s1", f"vfma.f32 {w}, {dl}, s0", f"vfma.f32 {y}, {dr}, s0",
              f"vfma.f32 {dl}, {x}, s2", f"vstr {dl}, [r0, #{4 * f}]",
              f"vcvt.s32.f32 {w}, {w}, #26", f"vcvt.s32.f32 {y}, {y}, #26"] + _goes_in("r4", 2 * f, a, b, w, y)
    A, tail = _ends((("r0", 4 * n), ("r1", 4 * n), ("r2", 4 * n), ("r3", 4 * n), ("r4", 8 * n)), "r6")
    return L + A, tail


def ping_m(n):
    L, T = [], ("r7", "r8", "r9", "r10")
    for f in range(n):
        y, x, dl, t = (f"s{4 + 8 * (f // 2) + f % 2 + k}" for k in (0, 2, 4, 6))
        L += [f"vldr {x}, [r2, #{4 * f}]", f"ldrsh.w {T[f]}, [r3, #{4 * f + 2}]", f"vmov {y}, {T[f]}",
              f"vcvt.f32.s16 {x}, {x}, #0", f"vcvt.f32.s32 {y}, {y}", f"vldr {dl}, [r0, #{4 * f}]",
              f"vmul.f32 {y}, {y}, s3", f"vadd.f32 {t}, {y}, {dl}", f"vstr {t}, [r1, #{4 * f}]",
              f"vmul.f32 {y}, {y}, s1", f"vfma.f32 {y}, {dl}, s0", f"vfma.f32 {dl}, {x}, s2", f"vstr {dl}, [r0, #{4 * f}]",
              f"vcvt.s32.f32 {y}, {y}, #26"]
        if f % 2:
            L += _goes_in("r4", f - 1, T[f - 1], T[f], f"s{4 + 8 * (f // 2)}", y)
        elif n == 1:
            L += _goes_in1("r4", T[0], y)
    A, tail = _ends(tuple((f"r{k}", 4 * n) for k in range(5)), "r6")
    return L + A, tail


BODIES = {"gran_b2.c": (("mix4", mix4, 4), ("rs2", rs2, 1), ("rs2_same", rs2_same, 1)),
          "resample_b2.c": (("rs1", rs1, 1), ("rs1_same", rs1_same, 1)),
          "padfx_dsp.c": tuple((f"{f.__name__}{n}", functools.partial(f, n), n) for f, k in ((line_s, 4), (line_m, 8), (ping_s, 4),
                                                                                            (ping_m, 4)) for n in (k, 1))}


def main(path, check):
    text = was = open(path).read()
    for name, make, frames in BODIES[os.path.basename(path)]:
        lines, tail = make()
        c, body = tune(lines, tail)
        print(f"{name}: {c / frames:.2f} cycles a frame in the model, {(len(body) + len(tail)) / frames:.2f} instructions")
        mark = re.compile(rf"(/\* gen_gran {name}:[^\n]*\n).*?( *)(/\* gen_gran end \*/)", re.S)
        assert len(mark.findall(text)) == 1, f"no gen_gran {name} mark in {path}"
        asm = "".join(f'        "{l}\\n"\n' for l in body)
        text = mark.sub(lambda m: m.group(1) + asm + m.group(2) + m.group(3), text)
    if check:
        print("the file's bodies are the generator's" if text == was else f"{path}: its bodies are NOT the generator's")
        return text != was
    open(path, "w").write(text)
    return 0


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if a != "--check"]
    if len(A) != 1:
        sys.exit(__doc__)
    sys.exit(main(A[0], "--check" in sys.argv))
