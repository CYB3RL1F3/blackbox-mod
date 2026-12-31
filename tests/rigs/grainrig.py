"""A Granular pad's grains, for test_grain*.py (2.12, grain.c): revrig.py's unit booted once, a copy of the process for each play."""
import hashlib
import sys

import fwrig
from macrig import par
from revrig import *                                         # noqa: F401,F403
from revrig import U, cvalue, forked, sine, wav              # noqa: F401
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_FPSCR, UC_ARM_REG_SP  # noqa: F401
import numpy as np

STORE = 0x24020088 + 0x1840                                  # the pads' stores: row x 0xf0 + column x 0x30
GP = dict(cellmode=3, polymode=2, graincount=8, grainsizeperc=500, graindensity=500, grainscat=0, grainreadspeed=1000, grainpanrnd=0,
          gainssrcwin=0)
STOCKS = ["grainsizeperc", "graindensity", "grainscat", "gainssrcwin", "grainpanrnd"]
OURS = ["grainfreeze", "grainscan", "grainpitchrnd", "grainlevelrnd", "grainspacernd", "grainscanglide", "grainpitchmode"]
TWELVE = STOCKS + OURS
ID = dict(zip(TWELVE + ["grainreadspeed"], (0x17C, 0x180, 0x17E, 0x5B, 0x17F, 0xA9, 0xAA, 0xAF, 0x9E, 0xB2, 0x116, 0x5A, 0x5D)))
OWN = [ID[n] for n in OURS]
LFO2 = dict(lfo2trig=1, lfo2offset=0, lfo2rate=8)            # a turn a beat
MARK = 0x40000000                                            # grain.c THE MARK, in the pad's grain size


def noise(n, seed=1):
    return 0.5 * (2 * np.random.default_rng(seed).random(n) - 1)


class V(U):
    """booted once, no project yet: start(cells) loads one, each(jobs) plays many"""
    def __init__(self, files, image=None):
        s = self.s = fwrig.Sim(image or fwrig.IMAGE, True, files)
        assert s.ok, s.b.crashes
        self.e, self.uc, self.sym = s.e, s.uc, s.e.sym
        ran, one, boot = s.save_project()
        assert ran and one
        self.boot, self.cap = boot.decode(), None

    def start(self, cells, macros=None):
        """a project loaded here: cells = one (WAV, settings, slots) a pad from pad 0 on; MAC1 .. MAC4's values"""
        x = self.project({p: c for p, c in enumerate(cells)})
        if macros:
            assert x.count('eqbypass="0"/>') == 1
            x = x.replace('eqbypass="0"/>', 'eqbypass="0" ' + " ".join(f'macro{k + 1}="{m}"' for k, m in enumerate(macros)) + "/>")
        self.load(x)

    def each(self, jobs, macros=None):
        """jobs: ([its pads' cells], fn, arguments ..) -> fn(self, [its pads], ..) of each, played alone in a copy of the process.
        A load takes longer than what is played: one project holds as many jobs as it has pads; two run at a time"""
        n, groups = sum(len(j[0]) for j in jobs), [[]]
        for j in jobs:
            if groups[-1] and sum(len(k[0]) for k in groups[-1]) + len(j[0]) > min(16, max(-(-n // 2), 4)):
                groups.append([])
            groups[-1].append(j)

        def group(jobs):
            self.start([c for j in jobs for c in j[0]], macros)
            out, at = [], 0
            for cells, fn, *a in jobs:
                r = forked(fn, self, list(range(at, at + len(cells))), *a)
                if isinstance(r, tuple) and r[:1] == ("CRASH",):
                    raise RuntimeError(r)
                out.append(r)
                at += len(cells)
            return out
        return [r for g in par(group, [(g,) for g in groups]) for r in g]

    def alone(self, p):
        """no slot, and nothing of ours, on any other pad"""
        for k in range(16):
            if k != p:
                at = STORE + (k >> 2) * 0xF0 + (k & 3) * 0x30
                self.uc.mem_write(at + 0x14, b"\0\0")
                self.s.call(self.sym["pf_touch"] | 1, at)
        self.steps(40)

    def meter(self):
        """instructions of the audio task (NOPs left out: a loop that starts on 8 bytes has none or one before it); its lowest stack"""
        md, size, m = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, [0, 1 << 32]

        def blk(uc, a, sz, _):
            if self.s.b.stage != "audio":
                return
            k = size.get((a, sz))
            if k is None:
                k = size[a, sz] = sum(1 for i in md.disasm_lite(bytes(uc.mem_read(a, sz)), a) if not i[2].startswith("nop")) or 1
            m[0] += k
            sp = uc.reg_read(UC_ARM_REG_SP)
            if sp < m[1]:
                m[1] = sp
        self.uc.hook_add(UC_HOOK_BLOCK, blk)
        self.uc.ctl_flush_tb()
        return m

    def gui(self):
        assert self.s.gui_frame(), self.s.b.crashes

    def hand(self, p, name, x):
        """a knob turned"""
        self.s.call(self.sym["pf_ensure"] | 1, STORE + (p >> 2) * 0xF0 + (p & 3) * 0x30, ID[name])
        self.set(p, ID[name], x)

    def grains(self, p=0):
        """pad p's first voice's eight: (sounds or waits, place, left gain, right gain, rate, frames to wait, frames left, length)"""
        v = self.voices(p)
        if not v:
            return []
        g = self.r32(v[0] + 0x13C)
        out = []
        for k in range(8):
            a = g + 0x40 * k
            out.append((self.r8(a), self.i32(a + 8), self.rf(a + 0x10), self.rf(a + 0x14), self.rf(a + 0x24), abs(self.i32(a + 0x28)),
                        self.i32(a + 0x2C), self.r32(a + 0x34) & 0xFFFFF))
        return out

    def heard(self, p, name):
        """a grain setting with a source, as the engine reads it, in thousandths (None: it has none)"""
        at = fwrig.SCRATCH + 0x7E0
        r = self.s.call(self.sym["gr_heard"] | 1, self.pf(), p, TWELVE.index(name), at)[1]
        return self.i32(at) if r & 0xFFFFFFFF else None


def view(u):
    """a V's eyes on another rig's unit"""
    v = V.__new__(V)
    v.s, v.e, v.uc, v.sym = u.s, u.s.e, u.s.uc, u.s.e.sym
    return v


def sha(x):
    return hashlib.sha256(x).hexdigest()[:12]
