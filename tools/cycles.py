"""Cycle-approximate mode for the CYBERBOX whole-firmware rig (fwrig.Sim) and emu.py rigs. Scratch tool: no firmware change.

(tools/: kept for gen_wt.py, which uses only the static scoreboard - Static, classify, the branch costs; the Model
below also needs its native cache simulator, cyclib/, which is not kept here.)

    import cycles
    cm = cycles.Model(sim)            # after the project is loaded; installs native hooks, wraps sim.audio_block
    ... sim.audio_block() / sim.step() as usual ...
    cm.blocks[i]                      # per audio block: instr, core cycles, memory events, per-function split
    cycles.cost(cm.blocks[i], P)      # cycles for a set of constants P (default DEFAULT, or a calibrated set)

  CLI:  cycles.py fit <run.json> [more.json ...]   calibrate (mean of the FIRST file = TARGET_MEAN) and report
        cycles.py worst <run.json> [family] [top] [calib.json]   per-function cycles of the costliest blocks
        cycles.py selftest                          cache-model unit checks

How it works (README.md has the detail and the limits):
  * core cycles: every translation block Unicorn runs is costed once with capstone by an in-order dual-issue
    scoreboard of the Cortex-M7 (issue rules, result latencies, multi-cycle LDM/VLDM/DIV, loop-carried latency for
    self-loops), plus branch penalties from the executed order (taken / return / indirect / conditional mispredict).
  * memory: native C hooks (cyclib.c) simulate the 16 KB 4-way D-cache and 16 KB 2-way I-cache with stock's MPU
    attributes (SDRAM write-back NO write-allocate, AXI SRAM WBWA, flash write-through, DTCM / ITCM uncached, device
    regions uncached) and COUNT events per kind. Cycles = core + sum(count * latency): one run can be re-costed for any
    constants, which is how the calibration works.
  * the caches run through every task (GUI and disk evict the audio task's lines, as on the unit); only the audio task
    (stage 'audio in' + 'audio') is counted.
"""
import ctypes
import json
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(HERE, "cyclib", "libcyc.dylib")
SRC = os.path.join(HERE, "cyclib", "cyclib.c")

CLOCK_HZ = 399_360_000          # HSE 6.144 MHz / 3 x 390 / 2 (SystemClock_Config 0x08043e84: PLLM 3, PLLN 0x186, PLLP 2)
FRAMES = 128                    # FUN_0804cb1c @0x0804cee2: lsrs r6, r3, #2 on the half-buffer 0x200 (TDM 4 slots)
BLOCK_CYC = CLOCK_HZ * FRAMES // 48000      # 1,064,960 cycles = 2.667 ms
TARGET_MEAN = 0.65              # the owner's TOOLS mean on their scene (CYBER2.5)
TARGET_PEAK = 1.25              # the owner's TOOLS worst block: the validation, never fitted

EV = ["SD_RD_MISS", "SD_WR_NA", "SD_EVICT", "AXI_MISS", "AXI_EVICT", "FL_DMISS", "IMISS", "DEV_RD", "DEV_WR",
      "D2_MISS", "D2_WR_NA", "SD_RD", "IMISS_RAM", "D_ACC"]
NE = len(EV)
# physical priors, core cycles at 399.36 MHz (README: where each comes from)
DEFAULT = dict(
    k_core=1.0,       # scale on the scoreboard's core cycles
    SD_RD_MISS=48,    # SDRAM line fill: FMC SDCLK = HCLK/2 = 99.84 MHz, 32-bit, CAS 2, tRCD 2, tRP 2 (SDCR1 0x3969,
                      # SDTR1 0x01116371): 8 beats + CAS + activate ~14 SDCLK = 28 cyc + AXI / FMC ~ 20
    SD_WR_NA=3,       # a store missing SDRAM (no write-allocate): store buffer, 1 beat of 4 core cycles, mostly hidden
    SD_EVICT=24,      # dirty SDRAM line written back on a fill (eviction buffer hides about half)
    AXI_MISS=10,      # AXI SRAM line fill at HCLK 199.68 MHz, 64-bit
    AXI_EVICT=4,
    FL_DMISS=14,      # flash data line: FLASH_ACR latency 2 (HAL_RCC_ClockConfig(.., 2) @0x08043f4e), 3 HCLK + AXI
    IMISS=14,         # I-cache line from flash, same path
    DEV_RD=12,        # uncached / device load (MPU regions 4/5, peripherals): AXI or AHB round trip
    DEV_WR=2,         # device store: buffered
    D2_MISS=14, D2_WR_NA=3,
    SD_RD=0, IMISS_RAM=10, D_ACC=0,
    OVH=1500,         # per block: SysTick (2.7 a block), the SAI DMA interrupt, queue receive + context switch, meter
)

# Cortex-M7 core model ------------------------------------------------------------------------------------------------
BR_TAKEN = 1.0          # a taken direct branch (BTAC hit): one bubble
BR_RET = 4.0            # bx lr / pop {pc} / ldr pc: refill
BR_IND = 6.0            # blx rN / bx rN / tbb / tbh / mov pc
BR_MISP = 0.08 * 8.0    # every conditional branch: expected mispredict (8 % x 8 cycles)


def _build():
    if not os.path.exists(LIB) or os.path.getmtime(LIB) < os.path.getmtime(SRC):
        subprocess.run(["cc", "-O2", "-shared", "-fPIC", "-o", LIB, SRC], check=True)
    lib = ctypes.CDLL(LIB)
    lib.cyc_log_ptr.restype = ctypes.c_void_p
    lib.cyc_log_len.restype = ctypes.c_size_t
    lib.cyc_setup.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int)
    lib.cyc_access.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_int)
    lib.cyc_fetch.argtypes = (ctypes.c_uint32, ctypes.c_uint32)
    return lib


ENTRY = np.dtype([("addr", "<u4"), ("size", "<u2"), ("flags", "<u2"), ("lr", "<u4"), ("cnt", "<u4", (NE,))])


# ---- the static scoreboard -------------------------------------------------------------------------------------------
_REGMAP = {}


def _keys(md, ids):
    out = []
    for r in ids:
        k = _REGMAP.get(r)
        if k is None:
            n = md.reg_name(r)
            if n in ("pc", "itstate", "fpscr", "fpexc"):
                k = ()
            elif n.startswith("fpscr"):
                k = ("fpscr",)
            elif n in ("cpsr", "apsr", "apsr_nzcv"):
                k = ("cpsr",)
            elif n[0] == "d" and n[1:].isdigit():
                q = int(n[1:])
                k = (f"s{2*q}", f"s{2*q+1}") if q < 16 else (n,)
            else:
                k = (n,)
            _REGMAP[r] = k
        out.extend(k)
    return out


def _reglist(ins):
    """register-list operands of vldm / vstm / vpush / vpop (capstone leaves them out of regs_access)"""
    from capstone.arm import ARM_OP_REG
    return [op.reg for op in ins.operands if op.type == ARM_OP_REG]


def classify(ins):
    """-> (pipe, occupancy, latency, solo, endkind). pipe: alu ls fp mul br sys"""
    m = ins.mnemonic
    n = ins.insn_name()
    base = m.split(".")[0]
    f64 = ".f64" in m and not m.startswith("vcvt")
    ops = len(ins.operands)
    if n in ("b", "bl", "blx", "bx", "cbz", "cbnz", "tbb", "tbh", "blxns", "bxns"):
        if n == "bl":
            ek = "call"
        elif n in ("blx", "blxns"):
            ek = "call" if ins.operands and ins.operands[0].type == 2 else "ind"   # 2 = IMM
        elif n in ("bx", "bxns"):
            ek = "ret" if ins.op_str.strip() == "lr" else "ind"
        elif n in ("tbb", "tbh"):
            ek = "ind"
        elif n in ("cbz", "cbnz") or (n == "b" and base != "b"):
            ek = "cond"
        else:
            ek = "jmp"
        return "br", 1, 1, False, ek
    if n in ("pop", "ldm", "ldmdb", "ldmia") or (n == "push") or n.startswith("stm"):
        regs = max(1, ops - (0 if n in ("pop", "push") else 1))
        occ = max(1, (regs + 1) // 2)
        ek = "ret" if (n in ("pop", "ldm", "ldmdb", "ldmia") and "pc" in ins.op_str) else None
        return "ls", occ, occ + 1, True, ek
    if base in ("vpush", "vpop") or base.startswith("vldm") or base.startswith("vstm") or n in ("vpush", "vpop"):
        rl = _reglist(ins)
        lst = rl if base in ("vpush", "vpop") else rl[1:]
        nd = sum(2 for r in lst if ins.reg_name(r)[0] == "d") + sum(1 for r in lst if ins.reg_name(r)[0] == "s")
        occ = max(1, (nd + 1) // 2)
        return "ls", occ, occ + 1, True, None
    if n.startswith("ldr") or n.startswith("ldrex") or n == "vldr" or n == "pld" or n == "pli":
        ek = "ind" if ins.op_str.startswith("pc,") else None
        if ek and "[sp]" in ins.op_str:
            ek = "ret"
        return "ls", 1, 2, False, ek
    if n.startswith("str") or n == "vstr":
        return "ls", 1, 2, False, None
    if n in ("vdiv", "vsqrt"):
        return "fdiv", 1, (29 if f64 else 14), False, None
    if n in ("sdiv", "udiv"):
        return "mul", 6, 8, True, None
    if n in ("mul", "muls", "mla", "mls", "smmul", "smmla", "smmls", "smulbb", "smulbt", "smultb", "smultt", "smulwb",
             "smulwt", "smlabb", "smlabt", "smlatb", "smlatt", "smlawb", "smlawt", "smlad", "smladx", "smlsd", "smuad",
             "smusd", "usad8", "usada8", "smmulr", "smmlar"):
        return "mul", 1, 2, False, None
    if n in ("smull", "umull", "smlal", "umlal", "umaal", "smlalbb", "smlald", "smlsld"):
        return "mul", 1, 3, False, None
    if n in ("dsb", "dmb", "isb"):
        return "sys", 4, 1, True, None
    if n in ("mrs", "msr", "cpsid", "cpsie", "svc", "wfi", "wfe", "bkpt", "vmsr"):
        return "sys", 2, 2, True, None
    if n == "fmstat" or base == "vmrs":
        return "fp", 1, 1, False, None
    if base == "vmov" or n.startswith("fconst") or n == "vmov":
        # core <-> fp transfers and fp moves
        o = ins.op_str
        first = o.split(",")[0].strip()
        if first.startswith("r") or first in ("ip", "lr", "sb", "sl", "fp", "sp"):
            return "fp", 1, 2, False, None          # fp -> core
        return "fp", 1, 1, False, None
    if base.startswith("v"):
        if base in ("vneg", "vabs"):
            return "fp", 1, 1, False, None
        if base in ("vcmp", "vcmpe"):
            return "fp", 1, 2, False, None
        if base in ("vmla", "vmls", "vnmla", "vnmls"):
            return "fp", 2 if f64 else 1, 8 if f64 else 6, False, None
        if base in ("vfma", "vfms", "vfnma", "vfnms"):
            return "fp", 2 if f64 else 1, 6 if f64 else 4, False, None
        if base in ("vmul", "vnmul"):
            return "fp", 2 if f64 else 1, 5 if f64 else 3, False, None
        return "fp", 1, 4 if f64 else 3, False, None    # vadd vsub vcvt vrint vsel vmaxnm ...
    if n == "it":
        return "alu", 1, 1, False, None
    if n == "mov" and ins.op_str.startswith("pc,"):
        return "br", 1, 1, False, ("ret" if "lr" in ins.op_str else "ind")
    return "alu", 1, 1, False, None


def schedule(md, insns, carry=None):
    """one pass of the in-order dual-issue scoreboard -> (cycles, ready times relative to the end)"""
    ready = dict(carry or {})
    cyc, slots, pipes, closed, fdiv_free = 0, 0, [], False, 0
    for ins in insns:
        pipe, occ, lat, solo, _ = ins._cls
        rd, wr = ins._rw
        e = 0
        for k in rd:
            v = ready.get(k, 0)
            if v > e:
                e = v
        if pipe == "fdiv" and fdiv_free > e:
            e = fdiv_free
        t = max(cyc, e)
        if t == cyc and slots:
            if closed or solo or slots >= 2 or (pipe != "alu" and pipe in pipes) or (pipe == "fdiv" and "fp" in pipes) \
                    or (pipe == "fp" and "fdiv" in pipes):
                t = cyc + 1
        if t > cyc:
            cyc, slots, pipes, closed = t, 0, [], False
        slots += 1
        pipes.append(pipe)
        if solo:
            closed = True
        for k in wr:
            ready[k] = cyc + lat
        if pipe == "fdiv":
            fdiv_free = cyc + lat - 2
        if occ > 1:
            cyc += occ - 1
            closed = True
    end = cyc + 1
    return end, {k: v - end for k, v in ready.items() if v - end > 0}


class Static:
    """per translation block: (core cycles, instructions, end kind, ends with bl/blx, end address)"""

    def __init__(self, uc):
        from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
        self.uc = uc
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
        self.md.detail = True
        self.cache = {}

    def get(self, a, sz):
        k = (a, sz)
        v = self.cache.get(k)
        if v is None:
            v = self.cache[k] = self._cost(a, sz)
        return v

    def _cost(self, a, sz):
        md = self.md
        try:
            insns = list(md.disasm(bytes(self.uc.mem_read(a, sz)), a))
        except Exception:
            insns = []
        if not insns:
            return (1.0, 1, None, False, a + sz, False)
        for ins in insns:
            ins._cls = classify(ins)
            try:
                r, w = ins.regs_access()
            except Exception:
                r, w = [], []
            b = ins.mnemonic.split(".")[0]
            if b in ("vpop",) or b.startswith("vldm"):
                lst = _reglist(ins)
                w = list(w) + (lst if b == "vpop" else lst[1:])
            if b in ("vpush",) or b.startswith("vstm"):
                lst = _reglist(ins)
                r = list(r) + (lst if b == "vpush" else lst[1:])
            rk, wk = _keys(md, r), _keys(md, w)
            nm = ins.insn_name()
            if "fpscr" in rk and nm not in ("fmstat", "vmrs"):
                rk = [x for x in rk if x != "fpscr"]
            if "fpscr" in wk and not nm.startswith("vcmp"):
                wk = [x for x in wk if x != "fpscr"]
            ins._rw = (rk, wk)
        last = insns[-1]
        ek = last._cls[4]
        c1, carry = schedule(md, insns)
        selfloop = False
        if ek in ("cond", "jmp") and last.operands and last.operands[-1].type == 2 and last.operands[-1].imm == a:
            selfloop = True
            c2, _ = schedule(md, insns, carry)
            c1 = c2
        calls = last.insn_name() in ("bl", "blx")
        return (float(c1), len(insns), ek, calls, a + sz, selfloop)


# ---- the model attached to a running Sim ------------------------------------------------------------------------------
class Model:
    def __init__(self, sim, pollute=1, random_repl=0, funcs=True, keep_funcs=40, names=None):
        self.sim, self.uc = sim, sim.uc
        self.lib = lib = _build()
        assert lib.cyc_ne() == NE and lib.cyc_entry_size() == ENTRY.itemsize
        from unicorn.unicorn_py3.unicorn import uclib
        # pollute: 1 = every task updates the caches (default); 0 = only the audio task does (warm, optimistic);
        # 2 = both caches flushed at every audio block start (cold, pessimistic)
        self.cold = pollute == 2
        lib.cyc_setup(ctypes.cast(uclib.uc_reg_read, ctypes.c_void_p).value, ctypes.cast(uclib.uc_reg_write, ctypes.c_void_p).value,
                      random_repl, 0 if pollute == 0 else 1)
        lib.cyc_flush(1, 1)
        self._hooks = []
        want = os.environ.get("CYC_HOOKS", "mem,blk").split(",")
        for htype, fn in [(t, f) for t, f, nm in ((1024 | 2048, lib.mem_hook, "mem"), (8, lib.blk_hook, "blk")) if nm in want]:
            h = ctypes.c_size_t()
            fp = ctypes.cast(fn, ctypes.c_void_p)
            st = uclib.uc_hook_add(self.uc._uch, ctypes.byref(h), htype, fp, None, ctypes.c_uint64(1), ctypes.c_uint64(0))
            assert st == 0, st
            self._hooks.append(h)
        self.uc.ctl_flush_tb()
        self.static = Static(self.uc)
        self.funcs = funcs
        e = sim.e
        syms = sorted((v & ~1, k) for k, v in e.sym.items() if 0x08000000 <= v < 0x081E0000)
        self.names = dict((a, k) for a, k in syms)
        if names:
            self.names.update(names)
        self.blocks = []
        self.fn_tot = {}                # name -> np array [instr, core, ev...] summed over all blocks
        self.keep_funcs = keep_funcs
        self.tags = None                # callable -> dict merged into each block record (events of the rig)
        self._orig = sim.audio_block
        sim.audio_block = self.audio_block
        self.cnt0 = np.zeros(NE, np.uint64)

    def counters(self):
        out = (ctypes.c_uint64 * NE)()
        self.lib.cyc_counters(out)
        return np.array(out, dtype=np.uint64)

    def audio_block(self, count=400_000_000):
        lib = self.lib
        lib.cyc_log_reset()
        if self.cold:
            lib.cyc_flush(1, 1)
        c0 = self.counters()
        lib.cyc_on(1)
        try:
            ok = self._orig(count)
        finally:
            lib.cyc_on(0)
        c1 = self.counters()
        self._account(c0, c1)
        return ok

    def _account(self, c0, c1):
        n = self.lib.cyc_log_len()
        if n == 0:
            return
        buf = (ctypes.c_char * (n * ENTRY.itemsize)).from_address(self.lib.cyc_log_ptr())
        L = np.frombuffer(bytes(buf), dtype=ENTRY)
        addr, size = L["addr"].astype(np.int64), L["size"].astype(np.int64)
        st = self.static
        key = (addr << 16) | size
        uk, inv = np.unique(key, return_inverse=True)
        info = [st.get(int(k >> 16), int(k & 0xFFFF)) for k in uk]
        core_u = np.array([i[0] for i in info])
        ins_u = np.array([i[1] for i in info])
        ek_u = [i[2] for i in info]
        core = core_u[inv].copy()
        ninst = ins_u[inv]
        # branch penalties from the executed order
        nxt = np.empty_like(addr)
        nxt[:-1] = addr[1:]
        nxt[-1] = -1
        taken = nxt != (addr + size)
        pen_taken = np.array([{"jmp": BR_TAKEN, "cond": BR_TAKEN, "call": BR_TAKEN, "ret": BR_RET, "ind": BR_IND}.get(k, 0.0)
                              for k in ek_u])
        cond_u = np.array([BR_MISP if k == "cond" else 0.0 for k in ek_u])
        core += np.where(taken, pen_taken[inv], 0.0) + cond_u[inv]
        cum = L["cnt"].astype(np.int64)
        ev = np.empty_like(cum)
        ev[:-1] = cum[1:] - cum[:-1]
        ev[-1] = c1.astype(np.int64) - cum[-1]
        rec = dict(i=len(self.blocks), instr=int(ninst.sum()), core=float(core.sum()),
                   ev=[int(x) for x in (c1.astype(np.int64) - c0.astype(np.int64))], entries=int(n))
        if self.funcs:
            fid = self._attribute(L, info, inv)
            nf = len(self._fnames)
            M = np.zeros((nf, 2 + NE))
            M[:, 0] = np.bincount(fid, weights=ninst, minlength=nf)
            M[:, 1] = np.bincount(fid, weights=core, minlength=nf)
            for j in range(NE):
                M[:, 2 + j] = np.bincount(fid, weights=ev[:, j], minlength=nf)
            used = np.nonzero(M[:, 0])[0]
            fm = {self._fnames[u]: M[u] for u in used}
            for k, v in fm.items():
                t = self.fn_tot.get(k)
                self.fn_tot[k] = v.copy() if t is None else t + v
            rec["_funcs"] = fm
        if self.tags:
            rec.update(self.tags())
        self.blocks.append(rec)
        # keep the per-function split only for the costliest blocks (default constants)
        if self.funcs and len(self.blocks) > self.keep_funcs:
            withf = [b for b in self.blocks if "_funcs" in b]
            if len(withf) > self.keep_funcs:
                lo = min(withf, key=lambda b: cost(b, DEFAULT))
                del lo["_funcs"]

    _fnames = ["root"]
    _fidx = {"root": 0}

    def _fid(self, a):
        nm = self.names.get(a) or f"FUN_{a:08x}"
        i = self._fidx.get(nm)
        if i is None:
            i = self._fidx[nm] = len(self._fnames)
            self._fnames.append(nm)
        return i

    def _attribute(self, L, info, inv):
        """the shadow call stack of scene.py / peak.py: a block reached right after a bl / blx whose LR is the return
        address pushes a frame; reaching a return address on the stack pops to it."""
        addr = L["addr"].tolist()
        lr = (L["lr"] & ~np.uint32(1)).tolist()
        calls = [info[i][3] for i in range(len(info))]
        ends = [info[i][4] for i in range(len(info))]
        invl = inv.tolist()
        stack = []           # (fid, return address)
        out = [0] * len(addr)
        pcall, pend = False, None
        fid = self._fid
        for j, a in enumerate(addr):
            if pcall and lr[j] == pend:
                stack.append((fid(a), pend))
            else:
                for q in range(len(stack) - 1, -1, -1):
                    if stack[q][1] == a:
                        del stack[q:]
                        break
            u = invl[j]
            pcall, pend = calls[u], ends[u]
            out[j] = stack[-1][0] if stack else 0
        return np.array(out, dtype=np.int64)

    def dump(self, path, extra=None):
        bl = []
        for b in self.blocks:
            d = {k: v for k, v in b.items() if k != "_funcs"}
            if "_funcs" in b:
                d["funcs"] = {k: [round(float(x), 1) for x in v] for k, v in b["_funcs"].items()}
            bl.append(d)
        out = dict(ev_names=EV, block_cyc=BLOCK_CYC, clock=CLOCK_HZ, frames=FRAMES, blocks=bl,
                   fn_tot={k: [round(float(x), 1) for x in v] for k, v in self.fn_tot.items()})
        if extra:
            out.update(extra)
        json.dump(out, open(path, "w"))


# ---- costing and calibration ------------------------------------------------------------------------------------------
def cost(b, P=DEFAULT):
    ev = b["ev"]
    c = b["core"] * P["k_core"] + P["OVH"]
    for j, nm in enumerate(EV):
        c += ev[j] * P[nm]
    return c


def fn_cost(v, P=DEFAULT):
    """v = [instr, core, ev...] -> cycles (no per-block overhead)"""
    return v[1] * P["k_core"] + sum(v[2 + j] * P[nm] for j, nm in enumerate(EV))


def calibrate(blocks, which, target=TARGET_MEAN * BLOCK_CYC, P0=DEFAULT):
    """fit ONE constant so the mean block costs `target` cycles; the cost is linear in every constant."""
    P = dict(P0)
    groups = {
        "sdram": {"SD_RD_MISS": 1.0, "SD_EVICT": 0.5},         # the SDRAM line fill (evict tied at half)
        "core": {"k_core": 1.0},
        "mem": {k: P0[k] for k in EV if P0[k]},                  # every memory latency scaled together
    }[which]
    base = dict(P)
    for k in groups:
        base[k] = 0.0
    m0 = np.mean([cost(b, base) for b in blocks])
    unit = dict({k: 0.0 for k in P}, OVH=0.0)
    for k, w in groups.items():
        unit[k] = w
    m1 = np.mean([cost(b, unit) for b in blocks])
    x = (target - m0) / m1 if m1 else float("nan")
    for k, w in groups.items():
        P[k] = w * x
    return P, x


def summarize(blocks, P):
    c = np.array([cost(b, P) for b in blocks])
    return dict(mean=c.mean() / BLOCK_CYC, p99=np.percentile(c, 99) / BLOCK_CYC, max=c.max() / BLOCK_CYC,
                argmax=int(c.argmax()), cyc=c)


def report(paths):
    runs = [json.load(open(p)) for p in paths]
    B = runs[0]["blocks"]
    I = np.array([b["instr"] for b in B])
    print(f"{paths[0]}: {len(B)} audio blocks; instr mean {I.mean():,.0f} max {I.max():,} (x{I.max()/I.mean():.2f}); "
          f"block = {FRAMES} frames = {BLOCK_CYC:,} cycles at {CLOCK_HZ/1e6:.2f} MHz")
    ev = np.array([b["ev"] for b in B])
    print("  events / block (mean, max):", ", ".join(f"{EV[j]} {ev[:, j].mean():,.0f}/{ev[:, j].max():,}" for j in range(NE)
                                                   if ev[:, j].any()))
    s0 = summarize(B, DEFAULT)
    print(f"  priors (no fit): mean {s0['mean']*100:.1f} % max {s0['max']*100:.1f} % (blk {s0['argmax']}) "
          f"max/mean {s0['max']/s0['mean']:.2f}; CPI {np.mean(s0['cyc'])/I.mean():.2f}")
    fits = {}
    for w in ("sdram", "mem", "core"):
        P, x = calibrate(B, w)
        s = summarize(B, P)
        fits[w] = (P, x, s)
        print(f"  fit {w:5s}: x = {x:.3f} -> mean {s['mean']*100:.1f} % p99 {s['p99']*100:.1f} % max {s['max']*100:.1f} % "
              f"(blk {s['argmax']}); predicted peak error vs owner 125 %: {(s['max']-TARGET_PEAK)*100:+.1f} points")
        for r, run in zip(paths[1:], runs[1:]):
            s2 = summarize(run["blocks"], P)
            print(f"      {os.path.basename(r)}: mean {s2['mean']*100:.1f} % p99 {s2['p99']*100:.1f} % max {s2['max']*100:.1f} %")
    return fits


def worst(path, family="mem", top=5, nfun=12, skip=3, calib=None):
    """per-function cycles in the costliest blocks: core (issue + branches) vs memory stalls, after the fit."""
    run = json.load(open(path))
    B = run["blocks"]
    lo, hi = (int(v) for v in os.environ.get("WIN", f"{skip}:{len(B)}").split(":"))
    fitB = json.load(open(calib))["blocks"] if calib else B[lo:hi]
    P, x = calibrate(fitB, family)
    skip = lo
    c = np.array([cost(b, P) for b in B])
    c[:lo] = 0
    c[hi:] = 0
    order = [i for i in np.argsort(-c) if "funcs" in B[i]]
    print(f"{path}: fit '{family}' x={x:.3f} on {calib or path} (blocks {skip}..): mean {c[skip:].mean()/BLOCK_CYC*100:.1f} % "
          f"max {c.max()/BLOCK_CYC*100:.1f} % (blk {int(c.argmax())}); max excluding the first {skip} blocks "
          f"{c[skip:].max()/BLOCK_CYC*100:.1f} % (blk {skip + int(c[skip:].argmax())}); window {lo}:{hi} mean {c[lo:hi].mean()/BLOCK_CYC*100:.1f} %")
    def mem(v):
        return sum(v[2 + j] * P[nm] for j, nm in enumerate(EV))
    def show(title, F, n_blocks=1):
        rows = sorted(F.items(), key=lambda kv: -fn_cost(kv[1], P))[:nfun]
        print(title)
        print(f"    {'function':28s} {'instr':>8s} {'cycles':>9s} {'%blk':>6s} {'core':>8s} {'mem':>8s} {'mem%':>5s} "
              f"{'SDmiss':>6s} {'SDwr':>6s} {'Imiss':>6s} {'AXImiss':>7s}")
        for k, v in rows:
            v = np.array(v) / n_blocks
            cc, mm = v[1] * P["k_core"], mem(v)
            print(f"    {k[:28]:28s} {v[0]:8,.0f} {cc+mm:9,.0f} {(cc+mm)/BLOCK_CYC*100:6.1f} {cc:8,.0f} {mm:8,.0f} "
                  f"{mm/(cc+mm+1e-9)*100:5.0f} {v[2+0]:6,.0f} {v[2+1]:6,.0f} {v[2+6]:6,.0f} {v[2+3]:7,.0f}")
    show(f"  MEAN BLOCK ({len(B)} blocks), per function:", run["fn_tot"], len(B))
    for i in order[:top]:
        b = B[i]
        tg = {k: v for k, v in b.get("ev_tags", {}).items() if k not in ("seqsrc_tick", "dly_time_set", "dly_glide_line")}
        ev = b["ev"]
        mm = sum(ev[j] * P[nm] for j, nm in enumerate(EV))
        show(f"  BLOCK {i}: {c[i]/BLOCK_CYC*100:.1f} % ({c[i]:,.0f} cyc, instr {b['instr']:,}, memory {mm/c[i]*100:.0f} %) "
             f"steps {b.get('steps')} tags {tg}", b["funcs"])
    return P


def selftest():
    lib = _build()
    lib.cyc_setup(None, None, 0, 1)
    lib.cyc_flush(1, 1)
    lib.cyc_on(1)
    out = (ctypes.c_uint64 * NE)()

    def c():
        lib.cyc_counters(out)
        return list(out)
    z = c()
    lib.cyc_access(0xC0000000, 4, 0)
    lib.cyc_access(0xC0000004, 4, 0)            # same line: hit
    a = c()
    assert a[0] - z[0] == 1, "one SDRAM fill"
    lib.cyc_access(0xC0001000, 4, 1)            # write miss to SDRAM: no allocate
    b = c()
    assert b[1] - a[1] == 1 and b[0] == a[0]
    lib.cyc_access(0xC0001000, 4, 0)            # so the read still misses
    assert c()[0] - b[0] == 1
    # 5 lines in one set (stride 128 * 32 = 4096): the first is evicted under LRU
    lib.cyc_flush(1, 1)
    z = c()
    for k in range(5):
        lib.cyc_access(0x24000000 + k * 4096, 4, 1)   # AXI: write-allocate, dirty
    lib.cyc_access(0x24000000, 4, 0)
    d = c()
    assert d[3] - z[3] == 6 and d[4] - z[4] == 2, (d[3] - z[3], d[4] - z[4])
    lib.cyc_access(0x20000100, 4, 0)            # DTCM: nothing
    lib.cyc_access(0x24060000, 4, 0)            # MPU device region
    e = c()
    assert e[7] - d[7] == 1 and e[3] == d[3]
    lib.cyc_fetch(0x08040000, 64)               # 2 I-lines
    lib.cyc_fetch(0x08040000, 64)
    f = c()
    assert f[6] - e[6] == 2
    lib.cyc_on(0)
    print("selftest OK")


if __name__ == "__main__":
    if sys.argv[1] == "fit":
        report(sys.argv[2:])
    elif sys.argv[1] == "worst":
        a = sys.argv[2:]
        worst(a[0], a[1] if len(a) > 1 else "mem", int(a[2]) if len(a) > 2 else 5, calib=a[3] if len(a) > 3 else None)
    elif sys.argv[1] == "selftest":
        selftest()
