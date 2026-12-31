"""gen_wt.py: wt_dsp.c's stereo SET loops (wt_loop SET=1, SAME or K=0; RAMP 0, and RAMP 1 for a note's first 96 samples)
as generated asm -> src/wavetable/wt_kern.inc.

Each loop does, per sample, the float operations the C loop does, with the same operands, in each value's own order;
only the interleaving of independent work changes (a list scheduler on the cycle model's issue rules). So the outputs
are bit for bit the C loop's (test_wtrender.py / test_wtasm.py check it). Each loop's prologue (the struct's loads,
32 - bits and 1 << (32 - bits) worked out from bits[0]) is list-scheduled with its first sample's work, and its last
sample's work with the epilogue (the return, a load of pc, kept last).

  .venv/bin/python tools/gen_wt.py wt_kern.inc     writes the file (a few minutes) and prints each loop's model cost

Deterministic: the same file every run (the option search and the schedules break ties by their order). It needs
capstone (.venv), the arm-none-eabi assembler (PATH, or ARM_PREFIX) for the encodings it costs, and cycles.py (next
to it: only its static scoreboard, Static / classify, is used here).
"""
import os, re, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.environ.get("CYCDIR", os.path.dirname(os.path.abspath(__file__))))   # the cycle model (cycles.py)
import cycles  # noqa: E402
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
AS = os.environ.get("ARM_PREFIX") or (
    "arm-none-eabi-" if shutil.which("arm-none-eabi-as") else
    os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin/arm-none-eabi-"))

# struct wt_ak (wt_dsp.c): byte offsets
O = dict(pos=4, dpos=8, amp=12, da=16, gc=20, gs=24, p=28, inc=56, bits0=84, f0=88, ol=92, orr=96, end=100, fr=120,
         bound=124, f1=124, zero=128, ret=132)     # bits0: the level's bits (bits[0]); 32 - bits and 1 << (32 - bits)
                                                    # are worked out from it in the prologue
FRAME = 20352                      # WT_FRAME_LEN * 2: the next frame, same level
# the asm's own frame (sp-relative, after the pushes)
F_END, F_ZERO, F_INC, F_P = O['end'], O['zero'], O['inc'], O['p']   # all through A (r0): no stack at all

md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
md.detail = True


def assemble(lines):
    src = ".syntax unified\n.thumb\n.cpu cortex-m7\n.fpu fpv5-d16\n.text\nL0:\n" + "\n".join(lines) + "\n"
    d = tempfile.mkdtemp()
    open(f"{d}/a.s", "w").write(src)
    subprocess.run([AS + "as", "-o", f"{d}/a.o", f"{d}/a.s"], check=True)
    subprocess.run([AS + "objcopy", "-O", "binary", "-j", ".text", f"{d}/a.o", f"{d}/a.bin"], check=True)
    return open(f"{d}/a.bin", "rb").read()


class _U:
    def __init__(self, b, base):
        self.b, self.base = b, base

    def mem_read(self, a, n):
        return self.b[a - self.base:a - self.base + n]


def cost_loop(lines, base=0x08100000):
    b = assemble(lines)
    st = cycles.Static(_U(b, base))
    c, n, ek, calls, end, selfloop = st.get(base, len(b))
    assert selfloop, "not a self loop"
    pen = cycles.BR_TAKEN + (cycles.BR_MISP if ek == "cond" else 0.0)
    return c + pen, n, len(b)


# ---- a canonical program in virtual registers -------------------------------------------------------------------
class Prog:
    def __init__(self):
        self.ins = []          # (text, defs, uses) ; virtuals written %name (GPR) / $name (single FP) / &name (FP pair)

    def add(self, text):
        toks = re.findall(r"[%$&][A-Za-z0-9_]+", text)
        self.ins.append(text)

    def __iadd__(self, t):
        self.add(t)
        return self


def virt_rw(text):
    """virtual defs / uses of one instruction (the first register operand is written, except stores / compares)"""
    m = text.split()[0]
    toks = re.findall(r"[%$&][A-Za-z0-9_]+(?:\.[01])?", text)
    if m.startswith(("vstr", "str", "cmp", "vcmp")):
        return [], toks
    if m.startswith("vmov") and len(toks) == 4 and toks[0].startswith("&"):   # vmov s, s+1, r, r
        return [toks[0]], toks[2:]
    if not toks:
        return [], []
    if m.startswith(("vfma", "vfms")):
        return [toks[0]], toks
    if m.startswith("vcvt"):
        return [toks[0]], toks[1:]
    if not toks:
        return [], []
    return [toks[0]], toks[1:]


def base_name(t):
    return t.split(".")[0]


def allocate(lines, gpool, fpool_pairs, fixed):
    """LRU linear allocation over the canonical order. gpool: GPR names; fpool_pairs: even S indices. -> texts"""
    n = len(lines)
    last = {}
    first = {}
    for i, t in enumerate(lines):
        d, u = virt_rw(t)
        for v in d + u:
            v = base_name(v)
            last[v] = i
            first.setdefault(v, i)
    gfree, ffree = list(gpool), list(fpool_pairs)
    phys = dict(fixed)
    out = []
    for i, t in enumerate(lines):
        d, u = virt_rw(t)
        for v in [base_name(x) for x in d]:
            if v in phys:
                continue
            if first[v] != i:
                raise RuntimeError(f"use before def {v} in {t}")
            if v[0] == "%":
                if not gfree:
                    raise RuntimeError("out of GPRs at " + t)
                phys[v] = gfree.pop(0)
            else:
                if not ffree:
                    raise RuntimeError("out of FP pairs at " + t)
                phys[v] = ffree.pop(0)
        def sub(mo):
            v = mo.group(0)
            b = base_name(v)
            p = phys[b]
            if v[0] == "%":
                return p
            k = int(p)
            if v[0] == "$":
                return f"s{k}"
            if v.endswith(".1"):
                return f"s{k + 1}"
            return f"s{k}"
        txt = re.sub(r"[%$&][A-Za-z0-9_]+(?:\.[01])?", sub, t)
        out.append(txt)
        # frees after this instruction (values whose last use / def is here; not the fixed ones)
        for v in sorted(set(base_name(x) for x in d + u)):
            if last[v] == i and v not in fixed:
                p = phys[v]
                (gfree if v[0] == "%" else ffree).append(p)
    return out


# ---- scheduling (the model's issue rules, deps from capstone) ---------------------------------------------------
def deps_of(lines):
    b = assemble(lines)
    insns = list(md.disasm(b, 0x08100000))
    assert len(insns) == len(lines), (len(insns), len(lines))
    R, W, CL = [], [], []
    for ins, t in zip(insns, lines):
        cl = cycles.classify(ins)
        r, w = ins.regs_access()
        bn = ins.mnemonic.split(".")[0]
        if bn.startswith("vstm"):
            r = list(r) + cycles._reglist(ins)[1:]
        if bn.startswith("vldm"):
            w = list(w) + cycles._reglist(ins)[1:]
        rk, wk = cycles._keys(md, r), cycles._keys(md, w)
        nm = ins.insn_name()
        if "fpscr" in rk and nm not in ("fmstat", "vmrs"):
            rk = [x for x in rk if x != "fpscr"]
        if "fpscr" in wk and not nm.startswith("vcmp"):
            wk = [x for x in wk if x != "fpscr"]
        # memory: stack slots by offset (loads after stores of the same slot and the other way round)
        m = re.search(r"\[r0(?:, #(\d+))?\]", t)
        if m:
            key = "mem" + (m.group(1) or "0")
            if t.split()[0].startswith(("str", "vstr")):
                wk = list(wk) + [key]
            else:
                rk = list(rk) + [key]
        R.append(set(rk)); W.append(set(wk)); CL.append(cl)
    return R, W, CL


def lsched(lines, mode=0):
    n = len(lines)
    R, W, CL = deps_of(lines)
    pred = [set() for _ in range(n)]
    lastw, reads = {}, {}
    for i in range(n):
        for x in R[i]:
            if x in lastw:
                pred[i].add(lastw[x])
        for x in W[i]:
            if x in lastw:
                pred[i].add(lastw[x])
            for j in reads.get(x, []):
                if j != i:
                    pred[i].add(j)
        for x in R[i]:
            reads.setdefault(x, []).append(i)
        for x in W[i]:
            lastw[x] = i
            reads[x] = []
    lat = [c[2] for c in CL]
    succ = [[] for _ in range(n)]
    for i in range(n):
        for j in pred[i]:
            succ[j].append(i)
    crit = [0] * n
    for i in range(n - 1, -1, -1):
        crit[i] = lat[i] + max([crit[j] for j in succ[i]] + [0])
    done = [None] * n
    left = set(range(n))
    out, cyc, slots, pipes, closed = [], 0, 0, [], False
    ready = {}
    while left:
        best = None
        for i in left:
            if any(done[j] is None for j in pred[i]):
                continue
            e = max([ready.get(x, 0) for x in R[i]] + [0])
            for j in pred[i]:
                e = max(e, done[j])
            tt = max(cyc, e)
            p, occ, la, solo, _ = CL[i]
            if tt == cyc and slots and (closed or solo or slots >= 2 or (p != "alu" and p in pipes)):
                tt = cyc + 1
            key = (tt, -crit[i], i) if mode == 0 else (tt, i) if mode == 1 else (tt, -crit[i] + (i / 4 if mode == 2 else i / 2), i)
            if best is None or key < best[0]:
                best = (key, i, tt)
        _, i, tt = best
        if tt > cyc:
            cyc, slots, pipes, closed = tt, 0, [], False
        p, occ, la, solo, _ = CL[i]
        slots += 1
        pipes.append(p)
        if solo:
            closed = True
        for x in W[i]:
            ready[x] = cyc + lat[i]
        if occ > 1:
            cyc += occ - 1
            closed = True
        done[i] = cyc
        left.discard(i)
        out.append(lines[i])
    return out


# ---- the loops ----------------------------------------------------------------------------------------------
# Two stages a pass (software pipelined): the pass that reads sample i+1's oscillators also writes sample i (its two
# output multiply-adds, its stores, amp += da), so the in-order core has the oscillators' work to issue while the
# previous sample's chain completes. Head: sample 0's oscillators; tail: the last sample's outputs.
def bvar(var):
    """the variant without its fade-in mark: RFIXED -> FIXED, ..."""
    return var[1:] if var[0] == "R" else var


def osc_part(K, var, opt):
    """-> (A, B): A = sample i+1's integer work, its oscillators' float work but the deferred one's; B = the deferred
    oscillator's float work and the combination (prepended to the outputs, so they run in the next pass)"""
    fr0 = bvar(var) == "FR0"
    dirv = bvar(var) in ("UP", "DOWN")
    pst = opt["p_stack"]
    dfr = opt.get("defer", False)
    A, B = [], []
    FR = "FRN" if dirv else "FRC"
    if dirv:
        A.append("vsub.f32 FRN, POS, FFI")              # fr = pos - (float)fi (the frame of before)
        A.append("vadd.f32 POS, POS, DPOS")             # pos += dpos
    order = [0] + [x for j in range(1, K + 1) for x in (j, j + K)]
    res = {}
    for o in order:
        last = dfr and o == order[-1]
        a = A.append
        P = f"%p{o}" if pst else f"P{o}"
        AP, BP, XV = (("&QA", "&QB", "$QX") if last else (f"&A{o}", f"&B{o}", f"$x{o}"))
        if dfr and K == 1 and o == 1:
            AP = "&QL"                                  # (its result waits for the next pass in a fixed pair)
        if pst:
            a(f"ldr {P}, [A, #{F_P + 4 * o}]")
        a(f"lsr %i{o}, {P}, SH")                        # i = ph >> (32 - bits)
        a(f"add %j{o}, {P}, ONE")
        a(f"lsr %j{o}, %j{o}, SH")                      # j = (i + 1) & mask, as (ph + 2^(32 - bits)) >> (32 - bits)
        a(f"ldrsh %a{o}, [F0, %i{o}, lsl #1]")
        a(f"ldrsh %d{o}, [F0, %j{o}, lsl #1]")
        a(f"sub %d{o}, %d{o}, %a{o}")
        a(f"vmov {AP}.0, {AP}.1, %a{o}, %d{o}")
        if not fr0:
            a(f"ldrsh %b{o}, [F1, %i{o}, lsl #1]")
            a(f"ldrsh %e{o}, [F1, %j{o}, lsl #1]")
            a(f"sub %e{o}, %e{o}, %b{o}")
            a(f"vmov {BP}.0, {BP}.1, %b{o}, %e{o}")
        a(f"lsl %x{o}, {P}, BT")
        a(f"lsr %x{o}, %x{o}, #8")
        a(f"vmov {XV}, %x{o}")
        if opt.get("inc_reg"):
            a(f"add {P}, {P}, INC{o}")                  # ph += inc
        else:
            a(f"ldr %n{o}, [A, #{F_INC + 4 * o}]")
            a(f"add {P}, {P}, %n{o}")                   # ph += inc
        if pst:
            a(f"str {P}, [A, #{F_P + 4 * o}]")
        a = B.append if last else A.append
        a(f"vcvt.f32.u32 {XV}, {XV}, #24")              # x = frac24((ph << bits) >> 8)
        a(f"vcvt.f32.s32 {AP}.0, {AP}.0")
        a(f"vcvt.f32.s32 {AP}.1, {AP}.1")
        if not fr0:
            a(f"vcvt.f32.s32 {BP}.0, {BP}.0")
            a(f"vcvt.f32.s32 {BP}.1, {BP}.1")
        a(f"vfma.f32 {AP}.0, {AP}.1, {XV}")             # a = f0[i] + (f0[j] - f0[i]) * x
        if not fr0:
            a(f"vfma.f32 {BP}.0, {BP}.1, {XV}")         # b = f1[i] + (f1[j] - f1[i]) * x
            a(f"vsub.f32 {BP}.0, {BP}.0, {AP}.0")       # b - a
            a(f"vfma.f32 {AP}.0, {BP}.0, {FR}")         # a + (b - a) * fr
        r = f"{AP}.0"
        if o == 0:
            a(f"vmul.f32 CL, {r}, GC")                  # c = rd0 * gc
        elif K == 1:
            res[o] = r
        else:
            side = "LS" if o <= K else "HS"
            j = o if o <= K else o - K
            if j == 1:
                a(f"vadd.f32 {side}, {r}, ZS")          # 0 + rd (each sum starts at 0)
            else:
                a(f"vadd.f32 {side}, {side}, {r}")
    b = B.append if dfr else A.append
    if K:
        L1 = res[1] if K == 1 else "LS"
        H1 = res[2] if K == 1 else "HS"
        b(f"vmul.f32 $hh, {H1}, GS")                    # hi = sum * gs (rounded)
        b("vadd.f32 CH, CL, $hh")                       # c + hi
        b(f"vfma.f32 CL, {L1}, GS")                     # c + lo sum * gs (fused, as compiled)
    if dirv:
        A.append("vcmpe.f32 POS, BOUND")                # the next sample still in the frame?
        A.append("vmrs APSR_nzcv, fpscr")
    if not opt.get("end_reg"):
        A.append(f"ldr %E, [A, #{F_END}]")             # (the end, less one sample)
    return A, B


def out_part(K, opt, ramp=False):
    L = []
    a = L.append
    z = (lambda v: a(f"vldr {v}, [A, #{F_ZERO}]")) if opt["zero_ld"] else (lambda v: a(f"vmov.f32 {v}, ZS"))
    E = "E"
    if ramp:                                            # the fade-in: e *= t * (1 / 96), t < 96 (the caller's split)
        a("vmul.f32 $tm, TF, C96")                      # (float)t * (1 / 96), t kept as a float (exact: t < 2^24)
        a("vmul.f32 $er, $tm, E")                       # e = that * amp (as compiled: the product rounded once)
        E = "$er"
    if K == 0:
        z("$y")
        a(f"vfma.f32 $y, CL, {E}")                      # 0 + e c
        a("vstr $y, [OL]")
        a("vstr $y, [OR]")
    else:
        z("$yl")
        a(f"vfma.f32 $yl, CL, {E}")                     # 0 + e (c + lo)
        z("$yr")
        a(f"vfma.f32 $yr, CH, {E}")                     # 0 + e (c + hi)
        a("vstr $yl, [OL]")
        if opt.get("or_mem"):
            a(f"ldr %or, [A, #{O['orr']}]")
            a("vstr $yr, [%or]")
            a("add %or, %or, #4")
            a(f"str %or, [A, #{O['orr']}]")
        else:
            a("vstr $yr, [OR]")
    a("vadd.f32 E, E, DA")                              # amp += da
    if ramp:
        a("vadd.f32 TF, TF, ONEF")                      # t++
    a("add OL, OL, #4")
    if K == 0 or not opt.get("or_mem"):
        a("add OR, OR, #4")
    return L


def check(var, target, cond_go, E="%E"):
    """after the scheduled part: go to target while another sample follows (and, Sweep on, pos stays in the frame)"""
    if bvar(var) in ("UP", "DOWN"):
        ex = "ge" if bvar(var) == "UP" else "lt"
        return [f"it {ex}", f"mov{ex} {E}, OL", f"cmp OL, {E}", f"{cond_go} {target}"]
    return [f"cmp OL, {E}", f"{cond_go} {target}"]


FPCONST = dict(GC=31, GS=30, E=29, DA=28, FRC=27, FRN=27, POS=26, DPOS=25, FFI=24, BOUND=23, ZS=22, CL=21, CH=20, LS=19, HS=18,
               TF=17, C96=16, ONEF=15)


def setup(K, var, opt, texts):
    fr0 = bvar(var) == "FR0"
    allt = [t for L in texts for t in L]
    used_fc = [k for k in FPCONST if any(re.search(rf"(?<![%$&\w]){k}\b", t) for t in allt)]
    gfix = ["A", "F0", "SH", "BT", "ONE", "OL"] + ([] if K and opt.get("or_mem") else ["OR"]) + ([] if fr0 else ["F1"]) + ([] if opt["p_stack"] else [f"P{o}" for o in range(2 * K + 1)])
    gfix += ([f"INC{o}" for o in range(2 * K + 1)] if opt.get("inc_reg") else []) + (["ENDR"] if opt.get("end_reg") else [])
    if len(gfix) > 11 or (K == 0 and opt.get("or_mem")):
        raise RuntimeError("fixed GPRs")
    allg = ["r0", "r1", "r2", "r3", "r4", "r5", "r6", "r7", "r8", "r9", "r10", "r11", "r12", "lr"]
    gmap = dict(zip(gfix, allg))
    gpool = allg[len(gfix):]
    fc = {k: f"s{FPCONST[k]}" for k in used_fc}
    lowest = min([FPCONST[k] for k in used_fc] + [32])
    fixedv = {}
    if any("&QA" in t for t in allt):
        q = (lowest // 2) * 2
        fixedv = {"&QA": str(q - 2), "&QB": str(q - 4), "$QX": str(q - 6)}
        lowest = q - 6
        if any("&QL" in t for t in allt):
            fixedv["&QL"] = str(q - 8)
            lowest = q - 8
    fpairs = [str(2 * q) for q in range(lowest // 2)]
    def phys(L):
        out = []
        for t in L:
            for k, v in list(gmap.items()) + list(fc.items()):
                t = re.sub(rf"(?<![%$&\w]){k}\b", v, t)
            out.append(t)
        return out
    return gmap, gpool, fc, fpairs, phys, fixedv


def best_sched(lines, tail, loop):
    best = None
    for mode in (0, 1, 2, 3):
        s = lsched(lines, mode)
        if loop:
            c, n, sz = cost_loop(s + tail)
        else:
            c, n, sz = cost_loop(s + tail + ["b L0"]) if False else (0, len(s), 0)
        if best is None or c < best[0]:
            best = (c, n, s, mode)
        if not loop:
            break
    return best


def cost_straight(lines):
    """the scoreboard's cycles for straight-line code (a block entered once)"""
    b = assemble(lines + ["2:"])
    c, n, ek, calls, end, selfloop = cycles.Static(_U(b, 0x08100000)).get(0x08100000, len(b))
    return c


def best_straight(lines, fixed_tail):
    """lines list-scheduled (each mode; the first cheapest), then fixed_tail as given (the head's check, the return)"""
    best = None
    for mode in (0, 1, 2, 3):
        s = lsched(lines, mode) + fixed_tail
        c = cost_straight(s)
        if best is None or c < best[0]:
            best = (c, s)
    return best[1]


def build(K, var, opt):
    (op, ob), ou = osc_part(K, var, opt), out_part(K, opt, var[0] == "R")
    ou = ob + ou
    E = "ENDR" if opt.get("end_reg") else "%E"
    ck_loop, ck_head = check(var, "L0", "bne", E), check(var, "2f", "beq", E)
    gmap, gpool, fc, fpairs, phys, fx = setup(K, var, opt, [op, ou, ck_loop])
    # the loop: sample i's deferred work and outputs, then sample i+1's oscillators, then the check
    lp = allocate(phys(ou + op + ck_loop), gpool, fpairs, fx)
    nb = len(ou) + len(op)
    c, n, s, mode = best_sched(lp[:nb], lp[nb:], True)
    loop = s + lp[nb:]
    # head (sample 0's oscillators + the check) and tail (the last sample's deferred work + outputs): on their own
    hd = allocate(phys(op + ck_head), gpool, fpairs, fx)
    tl = allocate(phys(ou), gpool, fpairs, fx)
    return c, n, (hd[:len(op)], hd[len(op):]), loop, tl, dict(gmap, _pool=gpool), fc, mode


def prologue_epilogue(K, var, opt, gmap, fc):
    """called with r0 = the struct wt_blk (A) by an inline asm that clobbers every other register: nothing to save, no
    stack used; the return address kept in the struct, the return a load of pc"""
    dirv = bvar(var) in ("UP", "DOWN")
    g = {k: v for k, v in gmap.items() if k != "_pool"}
    assert g["A"] == "r0" and g["F0"] == "r1"
    pro = [f"str lr, [r0, #{O['ret']}]"]
    if var[0] == "R":                                   # the fade-in: t (struct offset 0) as a float, 1 / 96, 1.0
        pro += ["ldr r1, [r0, #0]", f"vmov {fc['TF']}, r1", f"vcvt.f32.u32 {fc['TF']}, {fc['TF']}",
                "movw r1, #0xaaab", "movt r1, #0x3c2a", f"vmov {fc['C96']}, r1", f"vmov.f32 {fc['ONEF']}, #1.0"]
    off = dict(GC="gc", GS="gs", E="amp", DA="da", FRC="fr", FFI="fr", POS="pos", DPOS="dpos", BOUND="bound", ZS="zero")
    for k, v in fc.items():
        if k in off:
            pro.append(f"vldr {v}, [r0, #{O[off[k]]}]")
    src = dict(F0="f0", BT="bits0", OL="ol", OR="orr")
    for k, r in g.items():
        if k in src:
            pro.append(f"ldr {r}, [r0, #{O[src[k]]}]")
        elif k in ("SH", "ONE"):
            continue                                    # (worked out from BT below)
        elif k.startswith("P"):
            pro.append(f"ldr {r}, [r0, #{O['p'] + 4 * int(k[1:])}]")
        elif k.startswith("INC"):
            pro.append(f"ldr {r}, [r0, #{O['inc'] + 4 * int(k[3:])}]")
        elif k == "ENDR":
            pro.append(f"ldr {r}, [r0, #{O['end']}]")
    pro += [f"rsb {g['SH']}, {g['BT']}, #32", f"mov {g['ONE']}, #1", f"lsl {g['ONE']}, {g['ONE']}, {g['SH']}"]
    if "F1" in g:
        if var == "FIXED":                              # FR1: the second frame's level from the struct (a slot's or the table's)
            pro.append(f"ldr {g['F1']}, [r0, #{O['f1']}]")
        else:
            pro.append(f"add {g['F1']}, {g['F0']}, #{FRAME}")
    epi = [f"str {g['OL']}, [r0, #{O['ol']}]", f"vstr {fc['E']}, [r0, #{O['amp']}]"]
    if "OR" in g:
        epi.append(f"str {g['OR']}, [r0, #{O['orr']}]")
    if dirv:
        epi.append(f"vstr {fc['POS']}, [r0, #{O['pos']}]")
    for o in range(2 * K + 1):
        if not opt["p_stack"]:
            epi.append(f"str {g[f'P{o}']}, [r0, #{O['p'] + 4 * o}]")
    if var[0] == "R":                                   # t moved on (an integer: exact back)
        epi += [f"vcvt.u32.f32 {fc['TF']}, {fc['TF']}", f"vstr {fc['TF']}, [r0, #0]"]
    epi.append(f"ldr pc, [r0, #{O['ret']}]")
    return pro, epi


VARS = ("FIXED", "FR0", "UP", "DOWN", "RFIXED", "RFR0", "RUP", "RDOWN")


def gen_all(verbose=True, only=None):
    out = []
    for K in range(4):
        for var in VARS:
            if only and (K, var) not in only:
                continue
            best = None
            for p_stack in ((False, True) if K <= 1 else (True,)):
              for defer in (False, True):
               for regs in ((False, False), (True, False), (False, True), (True, True)):
                for zero_ld in (True, False):
                 for or_mem in (False, True):
                    opt = dict(p_stack=p_stack, zero_ld=zero_ld, defer=defer, inc_reg=regs[0], end_reg=regs[1], or_mem=or_mem)
                    try:
                        r = build(K, var, opt)
                    except RuntimeError as ex:
                        if verbose:
                            print(f"  K{K} {var} {opt}: {ex}")
                        continue
                    if best is None or (round(r[0], 2), r[1]) < (round(best[0][0], 2), best[0][1]):
                        best = (r, opt)
            (c, n, (hops, hck), loop, tl, gmap, fc, mode), opt = best
            pro, epi = prologue_epilogue(K, var, opt, gmap, fc)
            head = best_straight(pro + hops, hck)
            tail = best_straight(tl + epi[:-1], epi[-1:])
            pro, epi = [], []
            name = f"wt_k{K}_{var.lower()}"
            if verbose:
                print(f"{name:14s} model {c:6.1f} cycles a sample, {n:3d} instructions, {opt} mode {mode}")
            out.append((name, c, n, pro, head, loop, tail, epi))
    return out


def emit(path):
    loops = gen_all()
    hdr = ["/* GENERATED by tools/gen_wt.py (the cycle model's list scheduler): wt_dsp.c's stereo SET loops in asm. Do not edit by",
           "   hand. Per sample, each loop does the float operations of wt_loop (SET 1, SAME or K 0) with the same operands,",
           "   each value's in its own order; only the interleaving of independent work differs, so the outputs are the C",
           "   loop's bit for bit (test_wtasm.py, test_wtrender.py). wt_kK_<var>: FIXED (Sweep 0), FR0 (Sweep 0 and the",
           "   frame's fraction +0: a + (b - a) * +0 is a, the second frame not read; with WT_FR0), UP / DOWN (Sweep on: up to",
           "   the block's last sample or until pos leaves the frame); the R variants are the same for a note's first 96",
           "   samples (RAMP 1: e *= t * (1 / 96), t carried as a float from the struct's t and written back moved on). Two",
           "   stages a pass: a pass writes sample i and reads sample i+1's oscillators. Called by wt_fast's inline asm with",
           "   r0 = the struct wt_blk (its asm view, ak), every other register given up by the caller: no register saved,",
           "   no stack used (the return address in the struct, the return a load of pc). The prologue (32 - bits and",
           "   1 << (32 - bits) worked out from bits[0]) is scheduled with the first sample, the last one with the epilogue.",
           "   Each loop in its own section .text.<name>; no call, no literal pool. */"]
    out = list(hdr)
    for grp, cond in ((False, None), (True, "WT_FR0")):
        sel = [x for x in loops if x[0].endswith("fr0") == grp]
        if cond:
            out.append(f"#if {cond}")
        out += ["__asm__(", '    ".syntax unified\\n\\t.thumb\\n"']
        for name, c, n, pro, head, loop, tail, epi in sel:
            out.append(f'    /* {name}: model {c:.1f} cycles a sample, {n} instructions a pass */')
            out.append(f'    ".pushsection .text.{name},\\"ax\\",%progbits\\n\\t.thumb\\n\\t"')
            out.append(f'    ".align 2\\n\\t.type {name}, %function\\n\\t.thumb_func\\n"')
            out.append(f'    "{name}:\\n\\t"')
            for t in pro + head:
                out.append(f'    "{t}\\n\\t"')
            out.append('    ".align 2\\n"')
            out.append('    "1:\\n\\t"')
            for t in loop:
                out.append(f'    "{t.replace("L0", "1b")}\\n\\t"')
            out.append('    "2:\\n\\t"')
            for t in tail + epi:
                out.append(f'    "{t}\\n\\t"')
            out.append(f'    ".size {name}, .-{name}\\n\\t.popsection\\n"')
        out.append(");")
        for name, *_ in sel:
            out.append(f"void {name}(struct wt_blk *b);")
        if cond:
            out.append("#endif")
    open(path, "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        emit(sys.argv[1])
    else:
        gen_all()
