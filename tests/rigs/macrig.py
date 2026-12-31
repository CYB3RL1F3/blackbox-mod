"""The rig of MAC1 .. MAC4's tests (test_macro*.py; macro.c): padfxrig.py's Unit (the whole firmware, noise at power-on) with the
macros' settings, the engine's four sources they are, projects with slots on them on the pads and on the four effects, and plays in
copies of the process (two plays in one life are never the same to the sample)."""
import hashlib
import os  # noqa: F401

from padfxrig import *  # noqa: F401,F403
from padfxrig import APP, SCRATCH, Unit, fails, re, struct

IDS_M = (0xC5, 0xC6, 0xC7, 0xDE)                            # macro.h; saved as macro1 .. macro4
CODES = (0x13, 0x14, 0x15, 0x16)                            # the engine's mod5 .. mod8
PF_GATE = 15                                                # padfx.h PF_GATE: struct fxs' spare byte
DELAY, REVERB, EQ, FX3, FX4 = range(5)                      # the project's FX rows
GET = 0x08093E9C


def row(r):
    return APP + 0x2FC0 + 0x18 * r


def fxcell(x, r, params=None, slots=()):
    """the project's FX row r with these settings and slots [(setting, source, slot, amount)]"""
    m = re.search(rf'<cell row="{r}" layer="3".*?</cell>', x, re.S).group(0)
    n = m
    for k, v in (params or {}).items():
        p = re.search(r"<params[^>]*/>", n).group(0)
        q, c = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', p)
        n = n.replace(p, q if c else p[:-2] + f' {k}="{v}"/>')
    return x.replace(m, n.replace("</cell>", "".join(f'<modsource dest="{d}" src="{s}" slot="{i}" amount="{a}"/>' for d, s, i, a in slots) + "</cell>"))


class Mac(Unit):
    def __init__(self, *a, pfx=True, **k):
        super().__init__(*a, **k)
        self.here = "mac_set" in self.sym
        if pfx and "pfx_tick" in self.sym:                  # (padfxrig.py takes the pads' cut repeats itself: here the sound does)
            del self.e.stubs[self.sym["pfx_tick"] & ~1]
            self.uc.ctl_flush_tb()

    def eng(self):
        return self.r32(0x2400A9C0 + 0x9A74)

    def src(self, k):
        """where the engine's own source k (mod5 + k) keeps its value"""
        return self.eng() + 0xD71C - 0x64 * k

    def heard(self, k):
        return self.rf(self.src(k))

    def poke(self, k, v):
        """the source itself, no macro"""
        self.uc.mem_write(self.src(k), struct.pack("<f", v))

    def fx(self, r):
        e = self.r32(row(r) + 4)
        return {self.r16(e + 8 * i): struct.unpack("<i", self.uc.mem_read(e + 8 * i + 4, 4))[0] for i in range(self.r16(row(r) + 10))}

    def macs(self):
        f = self.fx(EQ)
        return [f.get(i, 0) for i in IDS_M]

    def mac(self, k, v, steps=0):
        """macro k (0 .. 3) moved, as a bar's drag, a knob and a CC move it"""
        assert self.s.call(self.sym["mac_set"] | 1, k, v)[0]
        self.steps(steps)

    def gate(self):
        return self.r8(self.j3() + self.header("J3_FXS") + PF_GATE) if "j3_block_b2" in self.sym else 0

    def blocks(self, n):
        """n blocks of the audio task alone -> their digest"""
        h = hashlib.sha256()
        for _ in range(n):
            assert self.s.audio_block(), self.s.b.crashes
            h.update(self.s.out())
        return h.hexdigest()[:16]

    def play(self):
        """the transport on, its stop held off (a Clip and a Slicer sound only then)"""
        self.uc.mem_write(self.eng() + 0x128D4, b"\0")
        assert self.s.call(0x08051EB8, self.eng(), on="audio")[0]
        self.e.stub(0x08069A94)
        self.uc.ctl_flush_tb()

    def note(self, p, n=60, on=1):
        self.s.pad_msg(0x42 if on else 0x43, p >> 2, p & 3, n, 100 if on else 0)


def par(fn, jobs, wide=int(os.environ.get("MACRIG_WIDE", 2))):
    """fn(*job) for each job in a copy of this process, `wide` at a time -> the answers (reprs)"""
    out, left, run = [None] * len(jobs), list(enumerate(jobs)), []
    while left or run:
        while left and len(run) < wide:
            i, job = left.pop(0)
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                os.close(r)
                try:
                    a = repr(fn(*job))
                except BaseException as x:                  # noqa: B902
                    a = repr(("CRASH", type(x).__name__, str(x)[:300]))
                with os.fdopen(w, "w") as f:
                    f.write(a)
                os._exit(0)
            os.close(w)
            run.append((i, pid, r))
        i, pid, r = run.pop(0)
        with os.fdopen(r) as f:
            out[i] = eval(f.read())
        os.waitpid(pid, 0)
        if isinstance(out[i], tuple) and out[i][:1] == ("CRASH",):
            raise RuntimeError(out[i])
    return out


# ---- the screens: page2rig.py's unit (real touches, encoders, keys, MIDI bytes, both layers of the glass), on Mute and Solo
import page2rig as P2  # noqa: E402

MIXER, STRIP, MUTE = 0x3E258, 0x29C8, 0x1E40                # the Mixer's view from the GUI object; its strips, its Mute flag
SOLO = 0x2405FF60 + 4                                       # solo.c struct solo_state
CELLS = lambda r, c: 0x3AC + r * 0x680 + c * 0x1A0          # noqa: E731
MIX = (0xF9, 5)
W, H = P2.W, P2.H
FULL = (0, 0, W, H)


class Screen(P2.Unit):
    """page2rig.py's project; more pads and slots: another(x)"""
    def __init__(self, *a, **k):
        self.parts, self.held = [], {}
        super().__init__(*a, **k)
        self.uc.hook_add(P2.UC_HOOK_CODE, self._part, begin=0x08041EC0, end=0x08041EC0)
        self.uc.ctl_flush_tb()
        self.mix, self.here = self.gui + MIXER, "mac_set" in self.e.sym
        self.steps(30)

    def _part(self, uc, a, sz, _):
        """FUN_08041ec0: a piece of the 8-bit surface put into the buffer of the view's layer that is up"""
        surf, rect, buf = (uc.reg_read(x) for x in (UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3))
        x, y, w, h, dx, dy = struct.unpack("<6H", uc.mem_read(rect, 12))
        if (x, y, w, h) == FULL:
            return
        px, glass = self.r32(surf), bytearray(self.lcd[0])
        up = 0x24001FAC + (0x138 if self.r32(0x24001FAC + 0x11C) & 1 else 0x144)
        assert (dx, dy, buf) == (x, y, up), (hex(buf), hex(up), x, y, dx, dy)
        for r in range(h):
            o = (H - 1 - (y + r)) * W + x
            glass[o:o + w] = uc.mem_read(px + o, w)
        self.lcd[0] = bytes(glass)
        self.parts.append((x, y, w, h))

    def _touches(self):
        b = struct.pack("<H2x", len(self.fingers) + len(self.held))
        for x, y, n in [(*f, 0) for f in self.fingers] + [(*f, n) for n, f in self.held.items()]:
            b += struct.pack("<hhB7x", x, y, n)
        self.uc.mem_write(self.e.arg(1), b)
        self.e.ret(1)

    def finger(self, n, at, frames=1):
        """finger n (1 ..) down or moved there; None: up"""
        if at is None:
            self.held.pop(n)
        else:
            self.held[n] = at
        self.steps(frames)

    # ---- Mute and Solo
    def mixer(self, times=1):
        """the MIX key: the Mixer, Mute, Solo, the Mixer .."""
        for _ in range(times):
            self.key(*MIX)
        return (self.scr(), self.r8(self.mix + MUTE), self.r8(SOLO))

    def to(self, solo=0):
        """Mute (or Solo), from the Pads page"""
        self.screen(2)
        return self.mixer(2 + solo)

    def bar_at(self, k):
        """macro k's strip (0 .. 3)"""
        return self.rect(self.mix + STRIP + 0xA0 * k)

    def spot(self, k, up):
        """a place on strip k, `up` pixels above its foot"""
        x, y, w, h = self.bar_at(k)
        return x + w // 2, y + up

    def dots(self, k, n=6):
        self.tap(*self.spot(k, 10), n)

    def knob_turn(self, k, d, n=3):
        self.enc(k, d, n)

    # ---- the macros
    def row2(self):
        e = self.r32(row(EQ) + 4)
        f = {self.r16(e + 8 * i): struct.unpack("<i", self.uc.mem_read(e + 8 * i + 4, 4))[0] for i in range(self.r16(row(EQ) + 10))}
        return [f.get(i, 0) for i in IDS_M]

    def fxslots(self, r):
        a = self.r32(row(r) + 0x10)
        return [struct.unpack("<iHHh", self.uc.mem_read(a + 12 * i, 10)) for i in range(self.r16(row(r) + 0x14))]

    def heard(self, k):
        return struct.unpack("<f", self.uc.mem_read(self.r32(0x2400A9C0 + 0x9A74) + 0xD71C - 0x64 * k, 4))[0]

    def padval(self, p, i):
        v = self.s.call(GET, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, i)[1] & 0xFFFFFFFF
        return v - (1 << 32) if v >> 31 else v

    def bright(self):
        return self.r8(self.j3 + P2.cvalue("J3_MAC + offsetof(struct mac, bright)", "macro.h"))

    def crop(self, box, pic=None):
        """the pixels of a rect (y up) of the glass"""
        x, y, w, h = box
        p = pic or self.pic()
        return b"".join(p[(H - 1 - (y + r)) * W + x:(H - 1 - (y + r)) * W + x + w] for r in range(h - 1, -1, -1))
