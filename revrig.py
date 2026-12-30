"""The rig of the modulated Reverse's tests (test_reverse_*.py): the whole firmware (fwrig.Sim, so noise at power-on), a project
whose pads play chosen WAVs with modulation slots, notes in the app's own queue, and what each voice reads, block by block: where
it is, which way it goes, its sound before its filter."""
import os
import re
import struct
import sys
import time

sys.path.insert(0, os.getcwd())
import numpy as np  # noqa: E402
import fwrig  # noqa: E402
from fwrig import APP, SCRATCH  # noqa: E402
from page2rig import cvalue  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_FPSCR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_S0, UC_ARM_REG_SP)  # noqa: E402

PADS_VT, STEP, SAMPLE = 0x080D0890, 0x1390, 0xDC0           # the engine's pads: Clip / Slicer part, its Sample part + SAMPLE
MIDI = 0x24002E88
ON, SETTING, REV = 0x42, 0x6E, 0x6C
FLAT = {"gaindb": 0, "dualfilcutoff": 0, "res": 0, "envattack": 0, "envdecay": 0, "envsus": 1000, "envrel": 0, "samtrigtype": 1}
fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:600]}]"), flush=True)
    if not ok:
        fails.append(label)


def done():
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


def wav(x, rate=48000):
    pcm = (np.clip(np.stack([x, x], 1), -1, 1) * 32767).round().astype("<i2").tobytes()
    body = b"WAVE" + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 2, rate, rate * 4, 4, 16) + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(body)) + body


def sine(n, f=441.0, a=0.5):
    return a * np.sin(2 * np.pi * f * np.arange(n) / 48000)


def forked(fn, *a):
    """fn's answer (a repr) from a copy of this process: two plays in one life are never the same to the sample"""
    r, w = os.pipe()
    pid = os.fork()
    if not pid:
        os.close(r)
        try:
            s = repr(fn(*a))
        except BaseException as x:
            s = repr(("CRASH", str(x)[:300]))
        with os.fdopen(w, "w") as f:
            f.write(s)
        os._exit(0)
    os.close(w)
    with os.fdopen(r) as f:
        s = f.read()
    os.waitpid(pid, 0)
    return eval(s, {"nan": float("nan"), "inf": float("inf")})


class U:
    """pads: {pad (0..15): (WAV's name or None, {setting: value}, [(setting, source, slot, amount)])}; a source is a name of the file's,
    or ("cc", channel, number)"""

    def __init__(self, files, pads, b2=True, image=None, more=""):
        s = self.s = fwrig.Sim(image or fwrig.IMAGE, b2, files)
        assert s.ok, s.b.crashes
        self.e, self.uc, self.sym = s.e, s.uc, s.e.sym
        ran, one, boot = s.save_project()
        assert ran and one, s.b.crashes
        self.boot = boot.decode()
        self.load(self.project(pads))
        self.cap = None

    def project(self, pads):
        x = self.boot
        for p, (fn, at, slots) in pads.items():
            r, c = p >> 2, p & 3
            m = re.search(rf'<cell row="{r}" column="{c}" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n( *)<slices/>', x)
            ind, prm = m.group(1), m.group(2)
            at = dict(at)
            cuts = at.pop("slices", None)
            for k, v in {**FLAT, **at}.items():
                prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', prm)
                prm += "" if n else f' {k}="{v}"'
            ms = ""
            for d, src, sl, a in slots:
                cc = f' mchan="{src[1]}" ccnum="{src[2]}"' if isinstance(src, tuple) else ""
                ms += f'{ind}<modsource dest="{d}" src="{"midicc" if cc else src}" slot="{sl}" amount="{a}"{cc}/>\n'
            t = f'filename="\\\\Kit\\\\{fn}" type="sample"' if fn else 'filename="" type="samtempl"'
            sl = "<slices>" + "".join(f'<slice pos="{k}"/>' for k in cuts) + "</slices>" if cuts else "<slices/>"
            x = x.replace(m.group(0), f'<cell row="{r}" column="{c}" layer="0" {t}>\n{ind}<params {prm}/>\n{ms}{m.group(3)}{sl}')
        return x

    def load(self, x):
        self.s.settle(3)
        assert self.s.request_load(x.encode())[0]
        for k in range(80):
            assert self.s.step(gui=k % 3 == 0), self.s.b.crashes
        self.steps(30)

    def steps(self, n=1):
        for _ in range(n):
            self.fz()
            assert self.s.step(), self.s.b.crashes

    def fz(self):
        self.uc.reg_write(UC_ARM_REG_FPSCR, self.uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)

    # ---- memory
    def r32(self, a): return struct.unpack("<I", self.uc.mem_read(a, 4))[0]
    def i32(self, a): return struct.unpack("<i", self.uc.mem_read(a, 4))[0]
    def r16(self, a): return struct.unpack("<H", self.uc.mem_read(a, 2))[0]
    def r8(self, a): return self.uc.mem_read(a, 1)[0]
    def rf(self, a): return struct.unpack("<f", self.uc.mem_read(a, 4))[0]
    def w32(self, a, v): self.uc.mem_write(a, struct.pack("<I", v & 0xFFFFFFFF))
    def w8(self, a, v): self.uc.mem_write(a, bytes([v]))

    def part(self, p):
        """pad p's Clip / Slicer part"""
        if not hasattr(self, "P0"):
            m, k = bytes(self.uc.mem_read(0xC0000000, 0x4000000)), struct.pack("<I", PADS_VT)
            i = m.find(k)
            while i % 4 or not all(m[i + j * STEP:i + j * STEP + 4] == k for j in range(16)):
                i = m.find(k, i + 1)
            self.P0 = 0xC0000000 + i
        return self.P0 + ((p & 3) * 4 + (p >> 2)) * STEP

    def A(self, p=0): return self.part(p) + SAMPLE
    def byte(self, p=0): return self.r8(self.A(p) + 0x10C)

    def voices(self, p=0):
        a = self.A(p)
        return [v for v in (self.r32(a + 0x2C + 4 * i) for i in range(min(self.r32(a + 0x6C), 16))) if self.r8(v)]

    def way(self, v):
        """1: the voice plays backwards"""
        return self.r8(v + 0x24) ^ 1

    def pos(self, v): return self.i32(v + 0x10)

    # ---- the state
    def j3(self): return self.s.call(self.sym["j3_block_b2"] | 1)[1]
    def pf(self):
        w = self.r32(self.j3() + cvalue("J3_PF", "padfx.h"))
        return w & ~1 if w > 2 else w
    def gate(self): return self.r8(self.j3() + cvalue("J3_FXS", "j3.h") + 15)
    def rv(self, field): return self.pf() + cvalue(f"offsetof(struct pf, rv.{field})", "padfx.h")

    # ---- the hand
    def post(self, mid, p, *a):
        assert self.s.pad_msg(mid, p >> 2, p & 3, *a)[0], self.s.b.crashes

    def note(self, note=60, vel=127, p=0, on=1): self.post(ON if on else ON + 1, p, note, vel)

    def set(self, p, param, value):
        """a setting by hand: the app's own set (the store, then stock's post to the engine)"""
        self.uc.mem_write(SCRATCH + 0x3E0, struct.pack("<IHH", 0x080EAF38, (p >> 2) << 4 | p & 3, 0))
        assert self.s.call(0x0809FA50, APP, SCRATCH + 0x3E0, param, value, 0)[0], self.s.b.crashes

    def midi(self, *d):
        k = self.r32(MIDI + 0x204)
        for i, b in enumerate(d):
            self.uc.mem_write(MIDI + ((k + i) & 0x1FF), bytes([b]))
        self.w32(MIDI + 0x204, k + len(d))

    # ---- blocks
    def block(self, disk=True):
        """one audio block (and the disk task): the bytes it put out"""
        self.fz()
        assert self.s.audio_block(), self.s.b.crashes
        o = bytes(np.asarray(self.s.out()).tobytes())
        if disk:
            assert self.s.disk_step(), self.s.b.crashes
        return o

    def capture(self):
        """every voice's sound as it was read (before its filter): self.cap = [(voice, left)] of the blocks since"""
        self.cap = []

        def h(u, a, sz, _):
            b, v = u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R0) - 0xA8
            n, n2, l, _r, z, _st = struct.unpack("<iiIIBB", u.mem_read(b, 18))
            n = n2 or n
            self.cap.append((v, np.zeros(n, "f4") if z else np.frombuffer(bytes(u.mem_read(l, 4 * n)), "<f4").copy()))
        self.uc.hook_add(UC_HOOK_CODE, h, begin=0x08055C60, end=0x08055C60)
        self.uc.ctl_flush_tb()

    def count(self, *names):
        """count instructions: self.n of whole audio blocks; self.fn {name: [each call's]}"""
        from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
        from unicorn import UC_HOOK_BLOCK
        from unicorn.arm_const import UC_ARM_REG_LR
        md, size = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}
        self.n, self.fn, at = 0, {k: [] for k in names}, [None]
        want = {self.sym[k] & ~1: k for k in names}

        def blk(uc, a, sz, _):
            k = size.get((a, sz))
            if k is None:
                k = size[(a, sz)] = len(list(md.disasm_lite(bytes(uc.mem_read(a, sz)), a))) or 1
            if self.s.b.stage == "audio":
                self.n += k
            w = at[0]
            if w:
                if a == w[1] and uc.reg_read(UC_ARM_REG_SP) == w[2]:
                    self.fn[w[0]].append(w[3])
                    at[0] = None
                else:
                    w[3] += k
            if not at[0] and a in want:
                at[0] = [want[a], uc.reg_read(UC_ARM_REG_LR) & ~1, uc.reg_read(UC_ARM_REG_SP), k]
        self.uc.hook_add(UC_HOOK_BLOCK, blk)
        self.uc.ctl_flush_tb()

    def latency(self, blocks):
        """every card read of the streamer takes blocks() blocks of audio before its data is there"""
        real, self.reads, hold = self.s.card.f_read, 0, [0]

        def slow():
            real()
            self.reads += 1
            if self.s.running == "disk":
                k = blocks()
                if k > 0:
                    hold[0] = k
                    self.s.yielded = True
                    self.uc.emu_stop()
        self.e.stubs[fwrig.F_READ] = slow

        def disk_step(count=400_000_000):
            if hold[0] > 1:
                hold[0] -= 1
                return True
            hold[0] = 0
            r = self.s._resume("disk", count)
            assert r in ("yield", "done"), self.s.b.crashes
            return True
        self.s.disk_step = disk_step


# ---- Clip and Slicer pads: they play with the transport, from stock's segments; what the reader gives for each
CLIP = {"cellmode": 1, "loopmode": 1, "beatcount": 0, "quantsize": 7, "synctype": 5, "stretch": 0, "interpqual": 0, "polymode": 0,
        "pitch": 0, "envattack": 0, "envrel": 0}
CREV = 0x186                                                 # a Clip's own Reverse


class Clips(U):
    gui = False                                              # run(): the screen's task too (a CC moves a row there)

    def play(self):
        """the transport on, its stop held off"""
        eng = self.r32(0x2400A9C0 + 0x9A74)
        self.uc.mem_write(eng + 0x128D4, b"\0")
        assert self.s.call(0x08051EB8, eng, on="audio")[0]
        self.e.stub(0x08069A94)
        self.tap()

    def tap(self):
        """self.got: every read of a pad's segment since:
        (block, pad, segment, its place in the file as stock has it, frames, fraction, frames a sample, left, right)"""
        self.got, self.bk, st = [], 0, {}
        ids, ent = {self.part(p): p for p in range(16)}, self.sym["str_read_b2"] & ~1

        def asked(u, a, sz, _):
            pad, sp = u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_SP)
            fp, pos = self.r32(sp), u.reg_read(UC_ARM_REG_R1)
            st.clear()
            st.update(p=ids.get(pad), pos=pos - (pos >> 31 << 32), n=u.reg_read(UC_ARM_REG_R2), seg=(fp - 0x4C - pad) // 0x70, frac=self.rf(fp),
                      rate=struct.unpack("<f", struct.pack("<I", u.reg_read(UC_ARM_REG_S0)))[0], res=self.r32(sp + 8))

        def given(u, a, sz, _):
            if st:
                n, l = st["n"], np.zeros(st["n"], "f4")
                r = l
                if u.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF == 1:
                    o = self.r32(st["res"])
                    l, r = self.r32(o + 8), self.r32(o + 12) if self.r8(o + 17) else 0
                    l = np.frombuffer(bytes(u.mem_read(l, 4 * n)), "<f4").copy()
                    r = np.frombuffer(bytes(u.mem_read(r, 4 * n)), "<f4").copy() if r else l
                self.got.append((self.bk, st["p"], st["seg"], st["pos"], n, st["frac"], st["rate"], l, r))
                st.clear()
        self.uc.hook_add(UC_HOOK_CODE, asked, begin=ent, end=ent)
        self.uc.hook_add(UC_HOOK_CODE, given, begin=0x08066626, end=0x08066626)
        self.uc.ctl_flush_tb()

    def run(self, n, at={}):
        """n blocks, at[k]() before block k; -> what each put out. self.got is of these blocks, counted from 0"""
        self.got.clear()
        o = []
        for self.bk in range(n):
            if self.bk in at:
                at[self.bk]()
            if self.gui:
                self.steps(1)
            else:
                o.append(self.block())
        return o

    def slip(self):
        """the reader's gate: a bit a pad (stretch.h aud.slip)"""
        m = self.s.call(self.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF
        return self.r16(self.r32(m + cvalue("STR_PTR_OFFSET", "stretch.h")) + cvalue("offsetof(struct str_bank, aud.slip)", "stretch.h"))

    def go(self, p, n, at={}, note=60, vel=100):
        """a note on pad p, n blocks: its curves (streams)"""
        self.run(n, {**at, 0: lambda: (at.get(0, lambda: 0)(), self.note(note, vel, p=p))})
        return streams(self.got, p)

    def wheel(self, p, v):
        """pad p's Mod Wheel, as stock's MIDI input writes it for the pad (its Clip / Slicer part's)"""
        self.uc.mem_write(self.part(p) + 0xB4C, struct.pack("<f", v))


def streams(got, p):
    """pad p's reads, a curve a slice: t0 its first frame of the output, v the place in the file stock gives each of its frames"""
    o, live = [], {}
    for b, q, s, pos, n, frac, rate, l, r in got:
        if q != p:
            continue
        c = live.get(s)
        if not c or c["bn"] != b or c["next"] != pos:
            c = live[s] = {"seg": s, "t0": b * 128 + 128 - n, "pos0": pos, "x": [], "r": [], "v": []}
            o.append(c)
        c["x"].append(l)
        c["r"].append(r)
        c["v"].append(pos + frac + rate * np.arange(n))
        c["next"], c["bn"] = pos + int(frac + n * np.float32(rate)), b + 1
    for c in o:
        for k in "xrv":
            c[k] = np.concatenate(c[k])
    return o


UP = lambda n: ((np.arange(n) * 7) % 60001 - 30000) / 32768.0          # a file whose every frame has its own number (up to 60001) ..
UPWAV = lambda n: wav(np.round(UP(n) * 32768) / 32767)
FRAME = {k * 7 % 60001 - 30000: k for k in range(60001)}


def frames(x): return [FRAME.get(round(float(v) * 32768)) for v in x]                  # .. and says which it is


def ways(st):
    """[(frame of the output, 1 backwards / 0 forwards)] every 32 frames, by the file's own numbers; a fade is left out"""
    o = []
    for s in st:
        for i in range(0, len(s["x"]) - 24, 32):
            f = frames(s["x"][i:i + 24])
            d = {b - a for a, b in zip(f, f[1:])} if None not in f else {0}
            if d in ({1}, {-1}):
                o.append((s["t0"] + i, int(d == {-1})))
    return sorted(o)


def step(x): return float(np.abs(np.diff(x)).max()) if len(x) > 1 else 0.0


def like(st, turns, left, right=None, S=0, E=24000, F=256, D=128):
    """the frames of pad's reads (streams) that are not what they should be, and how many were looked at. turns: [(block, side)], the
    first the note's own. S .. E: the clip in the file (left, right). Left out: a fade's frames (F), the clip's smoothed ends (D),
    what is past its end"""
    right = left if right is None else right
    at = {}                                                  # the place in the file, frame by frame of the output, of the clip as it would be
    for s in st:
        for k, v in zip(s["t0"] + np.arange(len(s["x"])), s["v"]):
            at[int(k)] = int(v)                              # (the newest slice's)
    t0, L = min(at), E - S
    c, side = 2 * at[t0] - 1, turns[0][1]
    legs = [(t0, side, c)]
    for b, w in turns[1:]:
        c = 2 * at[b * 128] - 1 if w and not side else c
        side = w
        legs.append((b * 128, side, c))
    bad = seen = 0
    for i, (a, side, c) in enumerate(legs):
        end = legs[i + 1][0] if i + 1 < len(legs) else 1 << 30
        for s in st:
            k, v = s["t0"] + np.arange(len(s["x"])), s["v"].astype(int)
            m = (k >= a + (F if i else 0)) & (k < end) & (v < E)
            o = (c - v - S) % L if side else v - S
            if side:
                m &= (L - 1 - o >= D) | (k < t0 + F)
            m &= (o >= 0) & (o < L)
            bad += int((np.abs(s["x"][m] - left[S + o[m]]) > 1e-7).sum() + (np.abs(s["r"][m] - right[S + o[m]]) > 1e-7).sum())
            seen += int(m.sum())
    return bad, seen


def starts(st, left, **kw):
    """which way a note starts, by its first 40 blocks: F, R (backwards), ? (neither)"""
    st = [s for s in st if s["t0"] < min(t["t0"] for t in st) + 40 * 128]
    return {(1, 0): "F", (0, 1): "R"}.get(tuple(int(like(st, [(0, w)], left, **kw)[0] == 0) for w in (0, 1)), "?")


# ---- LFO 2 / 3 and LFO 1 as the panel names them, worked out here on their own, and the side a note is to start on and keep
BEATS = (128, 64, 32, 16, 8, 4, 2, 4 / 3, 1, 2 / 3, 1 / 2, 1 / 3, 1 / 4, 1 / 6, 1 / 8)
LFO23 = 0x1A9                                                # + 4 x (LFO - 2): Wave, Rate, Trig, Offset
SMALL = 0.9 / 127                                            # one step of a CC: a sum inside it says nothing, the row does


def lfo_step(rate, bpm=120.0):
    """its phase a block"""
    f = np.float32
    return int(f(f(f(f(bpm) * f(4294967296.0 / (60.0 * 48000.0))) / f(BEATS[rate])) * f(128)))


def lfo_wave(w, phase, a=0.0, b=0.0):
    """Saw RevSaw Tri Tri+ Sine Sine+ Square Sqr+ Random ExpDn ExpUp Drift at `phase` (of 2^32); a, b: this cycle's draw, the next"""
    x = np.asarray(phase, float) / 4294967296.0
    sine = np.where(x < .5, 8 * x * (1 - 2 * x), -8 * (x - .5) * (2 - 2 * x))
    return (2 * x - 1, 1 - 2 * x, 1 - np.abs(4 * x - 2), 1 - np.abs(2 * x - 1), sine, .5 + .5 * sine, np.where(x < .5, 1., -1.), np.where(x < .5, 1., 0.),
            a + 0 * x, 2 ** (-7.2 * x), 2 ** (-7.2 * (1 - x)), a + (b - a) * x * x * (3 - 2 * x))[w]


def sides(sums, row, n):
    """the sum the slots make at each look at a note (from the one that decides on), the row -> its side at each of n looks: the first that is
    past a step says it for all before, the ones after as they are; none: the row"""
    past = np.nonzero(np.abs(sums) > SMALL)[0]
    if not len(past):
        return [row] * n
    k = int(past[0])
    return [int(sums[k] > 0)] * min(k, n) + [int(x > SMALL) if abs(x) > SMALL else row for x in sums[k:n]]


class Starts:
    """a note on each of the 16 pads at once, whose LFO 2 / 3 (lfo(p): 2 or 3; 1: LFO 1) is on Reverse by amt(p), a tenth of a percent, the row
    row(p), a one-shot of `long` frames or a loop; the side of each in every block, against what its wave says"""
    def __init__(self, u, lfo, amt, row, loop, long, blocks=46):
        self.u, self.lfo, self.amt, self.row, self.loop, self.long, self.n = u, lfo, amt, row, loop, long, blocks
        self.over, self.at = [], {}
        u.uc.hook_add(UC_HOOK_CODE, lambda *a: self.over.append(1), begin=u.sym["start_over"] & ~1, end=u.sym["start_over"] & ~1)
        u.uc.ctl_flush_tb()
        bank = (u.s.call(u.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF) + cvalue("LFO_OFFSET + offsetof(struct lfo_state, l)", "lfo.h")
        one = cvalue("sizeof(struct lfo)", "lfo.h")
        self.L = lambda p: bank + (p * 2 + self.lfo(p) - 2) * one                    # its state: value + 4, phase, from, to, wave, rate, trig, done

    def put(self, p, conf):
        """pad p's Wave, Rate, Trig, Offset, in its store, where lfo.c looks for them"""
        u, a = self.u, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30
        if p not in self.at:
            e = u.r32(a + 4)
            self.at[p] = {u.r16(e + 8 * i): e + 8 * i + 4 for i in range(u.r16(a + 10))}
        for i, v in enumerate(conf):
            u.w32(self.at[p][LFO23 + 4 * (self.lfo(p) - 2) + i], v)

    def expected(self, p, conf, was, a, b):
        """the note's side in each block. was: the LFO as the note began (phase, the draw it goes to, done, the one it comes from); a, b: Random's and Drift's
        draws since. Its first look is block 2's; an LFO that starts again is at 0 there. The side is the one from block 3 on"""
        w, rate, trig, off = conf
        st, amt, row = lfo_step(rate), self.amt(p) / 1000, self.row(p)
        look = np.arange(1, 1 + max(self.n, (1 << 32) // st + 1), dtype=np.int64) * st
        if trig == 0:                                        # Free: as it goes, no other way
            ph = was[0] + (0 if was[2] else 1) * np.arange(1, self.n + 1, dtype=np.int64) * st
            x = lfo_wave(w, (ph + off * 4294967) & 0xFFFFFFFF, was[3], was[1]) * amt
            k = [int(v > 0) if abs(v) > SMALL else row for v in x]
            return [k[1]] * 2 + k[1:self.n - 1], self.n if w not in (8, 11) or was[2] else int((ph >> 32 == 0).sum())     # (then a new draw)
        if trig == 2 or w in (8, 11):
            look = np.where(look >> 32 != 0, 0xFFFFFFFF, look)
        x = lfo_wave(w, (look + off * 4294967) & 0xFFFFFFFF, a, b) * amt
        k = sides(x, row, self.n) if w not in (6, 7, 8) or abs(x[0]) > SMALL else [int(v > 0) if abs(v) > SMALL else row for v in x[:self.n]]
        k = [k[0]] * 3 + k
        if w == 11:                                          # Drift: where it goes is drawn in the note's first block
            k[0] = k[1] = row if abs(was[1] * amt) <= SMALL else int(was[1] * amt > 0)
        return k[:self.n], (1 << 32) // st + 2 if w in (8, 11) else self.n

    def heard(self, side, loop):
        """the side it plays on in each block it is there for: a one-shot ends at either end; a loop on its very end, come round from its start,
        goes forwards a block later"""
        at, o = self.long if side[0] else 0, []
        for k, s in enumerate(side):
            if k == 2 and side[1] != side[2]:                # (begun again from the other end)
                at = self.long if s else 0
            if loop and o and o[-1] and not s and at >= self.long:
                s = 1
            at += -128 if s else 128
            if not 0 < at < self.long:
                if not loop:
                    return o
                at += self.long if s else -self.long
            o.append(s)
        return o

    def play(self, do={}):
        """the notes; -> {pad: its side, block by block}, and the draws (from, to) after their first look. do {block: f()}"""
        u, tr, ab = self.u, {p: [] for p in range(16)}, {}
        for p in range(16):
            u.note(60, 100, p=p)
        for b in range(self.n):
            do.get(b, lambda: 0)()
            u.block()
            if b == 1:
                ab = {p: (u.rf(self.L(p) + 12), u.rf(self.L(p) + 16)) for p in range(16)}
            for p in range(16):
                v = u.voices(p)
                if v:
                    tr[p].append(u.way(v[0]))
        for p in range(16):
            u.note(60, 0, p=p, on=0)
        return tr, ab

    def round(self, confs, zero=()):
        """-> the pads whose note was not as it should be, and the notes started over, but Drift's. zero: pads whose next draw is 0"""
        u, bad = self.u, []
        for p in range(16):
            self.put(p, confs[p])
        for _ in range(18):                                  # (one pad's settings a block; the notes before are over)
            u.block()
        for p in zero:
            u.w32(self.L(p) + 16, 0)
        was, k = [(u.r32(self.L(p) + 8), u.rf(self.L(p) + 16), u.r8(self.L(p) + 23), u.rf(self.L(p) + 12)) for p in range(16)], len(self.over)
        tr, ab = self.play()
        for p in range(16):
            side, upto = self.expected(p, confs[p], was[p], *ab[p])
            side, got = self.heard(side, self.loop(p)), tr[p]
            n = min(len(got), upto, len(side))
            if got[:n] != side[:n] or (upto >= self.n and abs(len(got) - len(side)) > 1):
                bad.append((p, confs[p], (len(got), len(side)), "".join(map(str, got)), "".join(map(str, side))))
        return bad, len(self.over) - k if all(c[0] != 11 for c in confs) else 0
