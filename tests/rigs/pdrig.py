"""Rigs of test_paddelay*.py: a pad's own filter and delay (src/padfx/padfx_dsp.c, src/padfx/pdmem.c).

Mod: the stage alone. A pad's mix in L / R goes through bank 1's thunk insert_run_a -> ins_render -> pfx_run, with pfx_tick
and insert_tick before each block, in the audio block's order. Its nine values are written where padfx.c leaves them
(struct pf val). RAM holds noise, FPSCR has FZ and DN.
The delay's Mode is two switches here: `ping`, and `free` (Time in ms, else Sync). `time` is a place in Time's list (place(ms));
sync one in TIMES (T: by name).
Unit: the whole firmware (fwrig.Sim: boot, project loader, the three tasks), one pad of each kind (KINDS), every setting
through the pad's own store."""
import collections
import math
import multiprocessing
import os
import re
import struct
import subprocess
import sys
import tempfile

import numpy as np
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4,
                               UC_ARM_REG_S0, UC_ARM_REG_SP)

import fwrig
from emu import RET, STACK, Emu

CC = ["arm-none-eabi-gcc", "-mcpu=cortex-m7", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv5-d16", "-Isrc", "-S", "-o", "-"]
N, FS = 128, 48000
LP, BP, HP, NOTCH = range(4)
OFF, ON, DELAY = range(3)
TIMES = ["1/64", "1/32", "1/16", "1/8T", "1/16D", "1/8", "1/4T", "1/8D", "1/4", "1/2T", "1/4D", "1/2", "1/2D", "1 bar", "2 bar", "4 bar", "8 bar"]
T = {n: k for k, n in enumerate(TIMES)}
_note = lambda n: 256.0 * int(n[0]) if n.endswith("bar") else 256.0 / int(re.match(r"1/(\d+)", n).group(1)) * {"T": 2 / 3, "D": 1.5}.get(n[-1], 1.0)
UNITS = [_note(n) / 4 for n in TIMES]                                          # in 1/64 notes, from the names
MS = [*range(5, 100), *range(100, 300, 2), *range(300, 1000, 5), *range(1000, 2000, 10), *range(2000, 4001, 20)]          # Time's list
place = lambda ms: min(range(len(MS)), key=lambda i: abs(MS[i] - ms))
NAMES = ("cut", "res", "mode", "filt", "sync", "fb", "send", "ping", "free", "time", "off")
DEFAULT = dict(cut=1.0, res=.5, mode=LP, filt=OFF, sync=T["1/4"], fb=.4, send=0.0, ping=0, free=0, time=place(500), off=0)


def vals(v):
    """struct pf val of the settings v, in PF_*'s order"""
    return [*[float(v[k]) for k in ("cut", "res", "mode", "filt", "sync", "fb", "send")], float(0 if v["off"] else 1 + ((not v["free"]) | v["ping"] << 1)), v["time"] / 535]
CHUNKS = 934
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail != "" else ""), flush=True)
    return ok


def finish():
    print(f"\n{fails} failure(s)")
    sys.exit(1 if fails else 0)


def frames(sync, bpm):
    """the delay's time: 1/64 is 1/16 of a beat; whole and even, 256 at least (stock's FUN_080547e4)"""
    return max(256, int(np.float32(np.float32(UNITS[sync]) * np.float32(60 / 16 * FS)) / np.float32(bpm) + np.float32(.5)) & ~1)


def time_of(v, bpm):
    """the time of the settings v, in frames"""
    return MS[int(v["time"])] * FS // 1000 if v["free"] else frames(v["sync"], bpm)


def consts(**want):
    """C constant expressions -> their values, from this tree's headers"""
    src = '#include "padfx/padfx.h"\n#include "padfx/pdmem.h"\n#include "insert/insert.h"\n' + "".join(f"const unsigned c_{k} = {v};\n" for k, v in want.items())
    with tempfile.TemporaryDirectory() as d:
        open(d + "/a.c", "w").write(src)
        s = subprocess.run(CC + [d + "/a.c"], capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout
    return {m.group(1): 0 if m.group(2) == "space" else int(m.group(3)) & 0xFFFFFFFF
            for m in re.finditer(r"^c_(\w+):\s*\n\s*\.(word|space)\s+(-?\d+)", s, re.M)}


_off = lambda t, m: f"__builtin_offsetof(struct {t}, {m})"
O = consts(pf_bytes="sizeof(struct pf)", pad="sizeof(struct pf_pad)", val=_off("pf", "p[0].val"), used=_off("pf", "used"),
           drop=_off("pf", "drop"), dirty=_off("pf", "dirty"), full=_off("pf", "full"), pool=_off("pf", "snd.pool"), have=_off("pf", "snd.have"), st=_off("pf", "snd.st"),
           st_bytes="sizeof(struct pfx_state)", gap=_off("pfx_state", "gap"), gap2=_off("pfx_state", "gap2"), go=_off("pfx_state", "go"), pp=_off("pfx_state", "pp"),
           live=_off("pfx_state", "live"), stamp=_off("pfx_state", "stamp"), line=_off("pd_pool", "line"), line_bytes="sizeof(struct pd_line)",
           chunk=_off("pd_pool", "c"), chunk_bytes="sizeof(struct pd_chunk)", nfree=_off("pd_pool", "nfree"),
           tails=_off("pd_pool", "tails"), cut=_off("pd_pool", "cut"), holes=_off("pd_pool", "holes"), lost=_off("pd_line", "lost"), idle=_off("pd_line", "idle"),
           held=_off("pd_line", "held"), head=_off("pd_line", "head"), line_frames=_off("pd_line", "frames"),
           ins_set="sizeof(struct ins_set)", ins_state="sizeof(struct ins_state)", j3pf="J3_PF", j3ptr="J3_PTR_OFFSET", j3="J3_BYTES")


class State:
    """struct pf at self.PF, read through self.uc / self.e"""

    def _h(self, a):
        return struct.unpack("<H", bytes(self.uc.mem_read(a, 2)))[0]

    def _w(self, a):
        return self.e.r32(a) & 0xFFFFFFFF

    def st(self, q, name, size=1):
        a = self.PF + O["st"] + q * O["st_bytes"] + O[name]
        return self._w(a) if size == 4 else self.uc.mem_read(a, 1)[0]

    @property
    def have(self):
        return self._w(self.PF + O["have"])

    @property
    def full(self):
        return self._h(self.PF + O["full"])

    @property
    def pool(self):
        return self._w(self.PF + O["pool"])

    def pd(self, name):
        return self._h(self.pool + O[name]) if self.pool else dict(nfree=CHUNKS).get(name, 0)

    def line(self, q):
        """(chunks held, the line's time, blocks since its last new sound)"""
        if not self.pool:
            return 0, 0, 0
        a = self.pool + O["line"] + q * O["line_bytes"]
        return self._h(a + O["held"]), self._w(a + O["line_frames"]), self._w(a + O["idle"])

    def marks(self, q):
        a = self.INS + 8 + q * O["ins_set"]
        return bytes(self.uc.mem_read(a, 3)) + bytes(self.uc.mem_read(self.INS + 8 + 16 * O["ins_set"] + q * O["ins_state"] + 3, 1))


class Mod(State):
    BLOCK, PF, J3 = 0xC0000000, 0xC0100000, 0xC0300000
    PAD, BUF, L, R = 0x24068000, 0x24069000, 0x20010000, 0x20011000            # the pads' mixes are in DTCM on the unit too
    ENG = 0x24037038
    APP_PADS, ARR = 0x24020088 + 0x1840, 0x24072000

    def __init__(self, seed=3):
        e = self.e = Emu(fwrig.IMAGE, fwrig.ELF)
        u = self.uc = e.uc
        for a, n in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x4000000), (0x20010000, 0x4000)):
            try:
                u.mem_map(a, n)
            except Exception:
                pass
        rng = np.random.default_rng(seed)
        u.mem_write(0xC0000000, rng.bytes(0x1000000))
        self.INS = self.BLOCK + 0x56800 + 0xB000
        e.w32(0x38800F70, self.BLOCK)
        e.w32(0x38800F74, self.BLOCK ^ 0x5052534D)
        e.w32(0x580244E0, 1 << 28)
        u.mem_write(0x2405FFD0, struct.pack("<I", 0x43505534))
        u.mem_write(0x2405FFD0 + 35, b"\x01")
        for q in range(16):
            self.insert(q)
        self.clock = 1000
        e.w32(0x2400A58C, self.clock)
        self.call("insert_tick")
        u.mem_write(self.PF, bytes(O["pf_bytes"]))
        u.mem_write(self.J3, bytes(O["j3"]))
        e.w32(self.BLOCK + O["j3ptr"], self.J3)
        e.w32(self.J3 + O["j3pf"], self.PF)
        self.v, self.told = [dict(DEFAULT) for _ in range(16)], [None] * 16
        self.bpm = 120.0
        rack = self.RACK = self._w(0x0806CD34)                                  # stock's two Repeaters and their lines
        try:
            u.mem_map(rack & ~0xFFF, 0x2000)
        except Exception:
            pass
        u.mem_write(rack, bytes(0x700))
        for k, base in ((0, 0xC0800000), (1, 0xC0C00000)):
            o = rack + 0xD8 * k
            e.w32(o + 0x38, 384000)
            e.w32(o + 0x48, 96000)
            for a, d in ((0x3C, 0), (0x40, 1536000), (0x4C, 3072000), (0x50, 3456000)):
                e.w32(o + a, base + d)
        u.mem_write(0xC0C00000, rng.bytes(3840000))
        e.w32(0x2400A9C0 + 0x9A74, self.ENG)
        self.BUF = (self.ENG + 0x128E0 + 0x14 + e.r32(0x0805F3B4)) & 0xFFFFFFFF  # the engine's mix scratch 1 (FUN_0805f3a4)

    def fz(self):
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)

    def call(self, fn, *a):
        self.fz()
        self.e.call(fn, *a)
        return self.uc.reg_read(UC_ARM_REG_R0)

    def insert(self, q, **kw):
        ids = {"ins": 0x1B6, "ph": 0x1B7, "fl": 0x1B8, "rate": 0x1B9, "depth": 0x1BA, "manual": 0x1BB, "fb": 0x1BC, "spread": 0x1BD, "mix": 0x1BE,
               "input": 0x1C7}
        v = {0x4: 500, 0xDB: 0}
        v.update({ids[k]: x for k, x in kw.items()})
        rows, at = sorted(v.items()), self.ARR + q * 0x100
        self.uc.mem_write(at, b"".join(struct.pack("<HHi", i, 0, x) for i, x in rows))
        s = self.APP_PADS + (q // 4) * 0xF0 + (q % 4) * 0x30
        self.e.w32(s + 4, at)
        self.uc.mem_write(s + 10, struct.pack("<H", len(rows)))

    def set(self, q, **kw):
        assert not set(kw) - set(NAMES), kw
        self.v[q].update(kw)
        return self

    def drop(self, mask):
        self.uc.mem_write(self.PF + O["drop"], struct.pack("<H", mask))

    def tick(self):
        """a new audio block: the clock, the values, pfx_tick, insert_tick"""
        self.clock += 1
        self.e.w32(0x2400A58C, self.clock)
        used = told = 0
        for q in range(16):
            used |= (self.v[q] != DEFAULT) << q
            told |= (self.v[q] != self.told[q]) << q                             # (as padfx.c read_pad says which pads it wrote to)
            self.told[q] = dict(self.v[q])
            self.uc.mem_write(self.PF + O["val"] + q * O["pad"], struct.pack("<9f", *vals(self.v[q])))
        self.uc.mem_write(self.PF + O["used"], struct.pack("<H", used))
        self.uc.mem_write(self.PF + O["dirty"], struct.pack("<H", told | self._h(self.PF + O["dirty"])))
        self.uc.mem_write(self.ENG + 0x18, struct.pack("<f", self.bpm))
        self.call("pfx_tick", self.ENG, self.PF)
        self.call("insert_tick")

    def pad(self, q):
        self.uc.mem_write(self.PAD, bytes(0xC00))
        self.e.w32(self.PAD + 0x18, (q % 4) | (q // 4) << 8)

    def live(self, q):
        """does the pad render with no voice sounding?"""
        self.pad(q)
        return bool(self.call("insert_live", self.PAD))

    def own(self, q):
        """does the pad run the stage (its own mix buffer)?"""
        self.live(q)
        return bool(self.call("insert_on", self.PAD))

    def run(self, q, l, r=None):
        """one block of pad q's mix; r None: stock's mix of one channel (its second buffer holds noise). -> the two sides heard"""
        e, u, n = self.e, self.uc, len(l)
        self.pad(q)
        u.mem_write(self.L, np.asarray(l, np.float32).tobytes())
        if r is not None:
            u.mem_write(self.R, np.asarray(r, np.float32).tobytes())
        u.mem_write(self.BUF, struct.pack("<IIIIBB", n, n, self.L, self.R, 0, r is not None))
        sp = STACK - 0x100
        e.w32(sp + 0x18, self.BUF)
        e.w32(sp + 0x1C, 1)
        u.reg_write(UC_ARM_REG_R4, self.PAD)
        u.reg_write(UC_ARM_REG_SP, sp)
        u.reg_write(UC_ARM_REG_LR, RET | 1)
        self.fz()
        u.emu_start(e.sym["insert_run_a"] | 1, RET, count=50_000_000)
        assert u.reg_read(UC_ARM_REG_PC) == RET
        a = np.frombuffer(bytes(u.mem_read(self.L, 4 * n)), np.float32).copy()
        self.two = u.mem_read(self.BUF + 17, 1)[0]
        return np.stack([a, np.frombuffer(bytes(u.mem_read(self.R, 4 * n)), np.float32).copy() if self.two else a])

    def block(self, q, l, r=None):
        """tick, then the pad's block if it runs the stage (else its mix goes on as it is)"""
        self.tick()
        return self.run(q, l, r) if self.own(q) else np.stack([l, l if r is None else r]).astype(np.float32)

    def count(self):
        """count instructions from now on: self.n"""
        from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
        md, seen = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}
        self.n = 0

        def onb(u, a, sz, _):
            k = seen.get((a, sz))
            if k is None:
                k = seen[(a, sz)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
            self.n += k
        self.uc.hook_add(UC_HOOK_BLOCK, onb)
        self.uc.ctl_flush_tb()


# ---- the sound it has to make, in double precision -------------------------------------------------------------------
def glide(buf, w, gap, to):
    """128 frames read `gap` behind w, the read point on its way to `to` at stock's speed (0x0806ab70)"""
    if gap == to:
        return buf[:, w - gap:w - gap + N].copy(), gap
    sp = min(2.0, max(.5, (gap - to + N) / N))
    i = np.arange(N) * sp
    k = i.astype(int)
    r = w - gap
    return buf[:, r + k] + (buf[:, r + k + 1] - buf[:, r + k]) * (i - k), gap - int(round(N * sp)) + N


def svf(cut, res, mode):
    """the filter as one block's difference equations"""
    g, r = math.tan(math.pi * min(20 * 2 ** (10 * cut), .45 * FS) / FS), 10 / 2 ** (7.5 * res)
    lv = math.sqrt(1.3454 * r) if mode in (LP, HP) and r < .7433 else 1.0
    hp, bp, lp = {LP: (0, 0, lv), BP: (0, r, 0), HP: (lv, 0, 0), NOTCH: (1, 0, 1)}[mode]
    h = 1 / (1 + g * (r + g))

    def run(x, s):
        y = np.empty_like(x)
        for i, v in enumerate(x):
            hi = (v - (r + g) * s[0] - s[1]) * h
            b = g * hi + s[0]
            s[0] = g * hi + b
            lo = g * b + s[1]
            s[1] = g * b + lo
            y[i] = hp * hi + bp * b + lp * lo
        return y
    return run


def comp(cut, res, mode):
    """the loop's gain is Feedback over the filter's peak"""
    r = 10 / 2 ** (7.5 * res)
    if mode not in (LP, HP) or r >= math.sqrt(2):
        return 1.0
    return r * math.sqrt(1 - r * r / 4) / (math.sqrt(1.3454 * r) if r < .7433 else 1.0)


law = lambda s: 0.0 if s <= 0 else 10 ** (2 * (s - 1))                          # stock's send


def model(x, sets, filt=None, dry=None):
    """x: 2 x frames in; sets(block) -> (time in frames, send gain, feedback gain, Ping-Pong). Without filt: stock's loop. filt / dry:
    svf()s in the loop, on the whole sound"""
    n = x.shape[1] // N
    buf = np.zeros((2, (2 << 20) + n * N))
    w, out, g1, g2, gs, gf = 2 << 20, np.zeros_like(x), None, None, None, None
    fs, ds = [[[0.0, 0.0] for _ in range(4)] for _ in range(2)]
    for b in range(n):
        d, s, f, ping = sets(b)
        d2 = 2 * d if ping else d
        if g1 is None:
            g1, g2 = d, d2
        a, g1 = glide(buf, w, g1, d)
        c, g2 = glide(buf, w, g2, d2)
        v = x[:, b * N:b * N + N].copy()
        if dry:
            v = np.stack([dry(v[i], ds[i]) for i in (0, 1)])
        if filt:
            a, c = np.stack([filt(a[0], fs[0]), a[1]]), np.stack([filt(c[0], fs[1]), filt(c[1], fs[2])])
        gs, gf = s if gs is None else gs, f if gf is None else gf
        u = (np.arange(N) + 1) / N
        out[:, b * N:b * N + N] = v + np.stack([a[0], c[1]])
        buf[:, w:w + N] = v * (gs + (s - gs) * u) + c * (gf + (f - gf) * u)
        w += N
        gs, gf = s, f
    return out


def under(d, ref):
    """rms of d in dB under ref's"""
    return 20 * math.log10(max(1e-12, float(np.sqrt(np.mean(np.square(d)))) / max(1e-30, float(np.sqrt(np.mean(np.square(ref)))))))


# ---- the whole firmware ----------------------------------------------------------------------------------------------
KINDS = ["Wavetable", "OSC", "Granular", "Sample", "Slicer", "ChopShop", "Clip, stretched", "Clip"]
REAL = ("cut", "res", "mode", "filt", "sync", "fb", "send", "how", "time")       # the settings themselves: how = the delay's Mode
IDS = dict(zip(REAL, (0x0EB, 0x0EC, 0x0ED, 0x0EE, 0x182, 0x183, 0x194, 0x17D, 0x184)))
XML = dict(zip(REAL, ("pfcutoff", "pfres", "pfmode", "pfilter", "pddiv", "pdfeedback", "pdsend", "pdtype", "pdtime")))
PER = dict(zip(REAL, (1000, 1000, 1, 1, 1, 1000, 1000, 1, 1)))


def real(v, kw):
    """what kw changes in the settings v (which take it), as the settings themselves"""
    v.update(kw)
    o = {k: x for k, x in kw.items() if k not in ("ping", "free", "off")}
    return {**o, "how": 0 if v["off"] else 1 + ((not v["free"]) | v["ping"] << 1)} if set(kw) & {"ping", "free", "off", "send"} else o


CLK, TS = 0x24037038, 0x08069A94
FX34_BUS, FX34_STEP = 0x2001C800, 256
_boot = fwrig.Boot.boot


def _fz_boot(self):
    self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)
    return _boot(self)


class Unit(State):
    """boot, the project (one pad of each kind on pads 1..8), its load. sends: FX 1..4 of every pad. own: {pad: settings in the file}"""

    def __init__(self, image=fwrig.IMAGE, sends=(600, 500, 700, 650), own={}, secs=2, sets=(), hits=None, xml=None):
        fwrig.Boot.boot = _fz_boot
        self.v = collections.defaultdict(lambda: dict(DEFAULT))
        w = fwrig.wav16
        self.s = s = fwrig.Sim(image, True, {"a.wav": w(FS * secs, seed=5), "h.wav": hits or w(12000, seed=6)})
        assert s.ok, s.b.crashes
        self.e, self.uc = s.e, s.uc
        s.settle(5)
        self.x = xml or self.project(s.save_project()[2].decode(), sends, own, sets)
        self.load()

    def project(self, x, sends, own, sets):
        cut = [k * 6000 for k in range(16)]
        base = [("fx1send", sends[0]), ("fx2send", sends[1])] + list(sets)
        clip = [("samtrigtype", 1), ("quantsize", 0)]
        pads = [(None, "samtempl", [("polymode", 2)], 'wtwave="2" ', None), (None, "samtempl", [("polymode", 2)], 'oscshape="3" ', None),
                ("a.wav", "sample", [("cellmode", 3), ("polymode", 2)], "", None), ("h.wav", "sample", [("cellmode", 0), ("polymode", 2)], "", None),
                ("a.wav", "sample", [("cellmode", 2)] + clip, "", cut), ("a.wav", "sample", [("cellmode", 2), ("chopshop", 1)] + clip, "", cut),
                ("a.wav", "sample", [("cellmode", 1), ("stretch", 2), ("beatcount", 16)] + clip, "", None),
                ("a.wav", "sample", [("cellmode", 1), ("beatcount", 16)] + clip, "", None)]
        for q, (f, kind, st, extra, slc) in enumerate(pads):
            extra += "".join(f'{XML[k]}="{round(v * PER[k])}" ' for k, v in real(self.v[q], own.get(q, {})).items())
            m = re.search(rf'<cell row="{q // 4}" column="{q % 4}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
            prm = m.group(2)
            for k, v in st + base:
                prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
                prm = prm if n else f'{k}="{v}" ' + prm
            sl = "<slices>" + "".join(f'<slice pos="{p}"/>' for p in slc) + "</slices>" if slc else "<slices/>"
            x = x.replace(m.group(0), f'<cell row="{q // 4}" column="{q % 4}" layer="0" filename="{chr(92) * 2 + "Kit" + chr(92) * 2 + f if f else ""}" '
                                      f'type="{kind}">\n{m.group(1)}<params {extra}{prm}/>\n{m.group(3)}{sl}')
        for row, k in ((3, 2), (4, 3)):
            a = f'<cell row="{row}" layer="3" type="null">\n            <params/>'
            assert a in x
            x = x.replace(a, a[:-2] + " " + " ".join(f'fx34s{q + 1}="{sends[k]}"' for q in range(8)) + "/>")
        return x

    def load(self, xml=None, steps=110):
        assert self.s.request_load((xml or self.x).encode())[0]
        for _ in range(steps):
            assert self.s.step(gui=True), self.s.b.crashes
        self.INS = self._w(0x38800F70) + 0x56800 + 0xB000
        if "j3_block" in self.e.sym:
            self.J3 = self.s.call(self.e.sym["j3_block"])[1]

    @property
    def PF(self):
        a = self._w(self.J3 + O["j3pf"])
        return a if a > 2 else 0

    def store(self, q):
        return fwrig.APP + 0x1840 + (q // 4) * 0xF0 + (q % 4) * 0x30

    def set(self, q, **kw):
        """as an edit on the page: into the pad's store, read at once"""
        for k, v in real(self.v[q], kw).items():
            self.s.call(self.e.sym["pf_ensure"], self.store(q), IDS[k])
            self.s.setting(self.store(q), IDS[k], round(v * PER[k]))
        self.s.call(self.e.sym["pf_now"], q)
        return self

    def block(self, gui=False):
        assert self.s.audio_block() and self.s.disk_step() and (not gui or self.s.gui_frame()), self.s.b.crashes

    def on(self, q):
        self.s.pad_msg(0x42, q // 4, q % 4, 38 if q in (4, 5) else 60, 100)

    def off(self, q):
        self.s.pad_msg(0x43, q // 4, q % 4, 38 if q in (4, 5) else 60, 0)

    def hush(self):
        """stock's stop-all: every voice ends (what a stage of its own still rings goes on)"""
        self.s.call(0x0804C714, fwrig.ENGINE)

    def play(self):
        self.e.stubs.pop(TS, None)
        self.uc.ctl_flush_tb()
        self.s.call(0x08052010, CLK, on="audio")
        self.block()
        self.uc.mem_write(CLK + 0x128D4, b"\0")
        self.e.stub(TS)
        self.uc.ctl_flush_tb()
        self.s.call(0x08051EB8, CLK, on="audio")
        self.block()
        assert self.e.r8(CLK + 0x38) == 1

    def f32(self, a, n=N):
        return np.frombuffer(bytes(self.uc.mem_read(a, 4 * n)), np.float32).copy()

    def obj(self, o):
        """stock's buffer object: {capacity, frames, L, R, silent, stereo}"""
        cap, ln, l, r = struct.unpack("<4I", bytes(self.uc.mem_read(o, 16)))
        silent, two = bytes(self.uc.mem_read(o + 16, 2))
        n = ln or cap
        if silent:
            return np.zeros((2, n), np.float32)
        a = self.f32(l, n)
        return np.stack([a, self.f32(r, n) if two else a])

    def hook(self, at, fn):
        for a in at if isinstance(at, (tuple, list)) else (at,):
            self.uc.hook_add(UC_HOOK_CODE, fn, begin=a & ~1, end=a & ~1)
        self.uc.ctl_flush_tb()

    def reg(self, r):
        return self.uc.reg_read(r)


SENDS = {"FX 1": (0x0805AA42, 0x08068C04), "FX 2": (0x0805AA2A, 0x08068BB0), "bus": (0x0805AA12, 0x08068C0E)}   # each pad's buffer on its way there


def pad_of(R, ln):
    ix = R._w(ln + 0x18)
    return (ix & 3) + 4 * (ix >> 8 & 3)


def one(a):
    name, fn = a
    try:
        return fn()
    except Exception as ex:
        import traceback
        return [(f"{name}: {type(ex).__name__} {ex}", False, traceback.format_exc()[-700:])]


def cases(fns):
    """{name: function} (all, or those named on the command line), two at a time; each gives (label, right, note) lines"""
    with multiprocessing.get_context("spawn").Pool(2) as pool:
        for r in pool.imap(one, [(n, f) for n, f in fns.items() if not sys.argv[1:] or n in sys.argv[1:]]):
            for x in r:
                check(*x)
    finish()
