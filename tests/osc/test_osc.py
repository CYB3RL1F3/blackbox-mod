"""The Oscillator pad engine (osc_dsp.c): the Mac build (host/libosc.dylib, from host/build.sh or built here when
stale) for the sound, the ARM build in the patched image's bank 2 under Unicorn for what the unit runs.

Checked: bank-2 safety (out/obj/osc_dsp.o: no symbol from outside but wt_decay_ms, no memset / memcpy / libm, no .data
/ .bss); the band limit (every off-harmonic line 60 dB under the fundamental for Saw, Square 50 % and Triangle up to
C7; C8 reported; sync, pulse, sub, FM reported); pitch (< 0.5 cent, C1..C8, sub and unison sides too); levels (each
shape -12 dBFS RMS within 1 dB; the peak held to 0.97 with everything on over a sweep, the clamp engaging only on a
rare sample); pulse width 5..95 %; EVERY Width x Sync pair (Square, no FM: 91 x 71) against the ideal band-limited
pulse (the run_lin rounding fix: a pair whose fall lands on the restart once spiked at -12 dBFS every cycle); sync
(whole ratios are the same shape at R x the note, exactly); FM (0 = none; a sine carrier's sidebands are Bessel's J_k(I);
Carson's cap on the index at FM 100 % x8); the Decay (ends on its sample, 0 after, -3 dB half way, fade-in from 0),
Hold (step 24 only: never ends, holds its level, its clock saturates; 25 and up, a corrupt value too, are 60 s); unison
(spread, sides in their own channel, level kept); mono = the average of the two sides; Noise; LITE (the CPU guard's
form: exactly one plain oscillator); a garbage FM Ratio index is bounded; osc_shape_cycle (the shape view's picture);
determinism and block-length independence; the pitch changing every block against an exact reference; the ARM build
renders what the Mac build does, its instructions a sample a voice (C2 / C4 / C6 / C7), its stack.
NOT run here: the pad mode around it (test_oscvoice.py: the slot, the rows, Hold's end, the CPU guard, the stack of the
whole chain), the unit's real cycle counts (Unicorn counts instructions, not cycles: a VDIV / double op costs more on
the M7 than its one count here).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import ctypes
import os
import random
import struct
import subprocess

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from scipy.signal import hilbert
from scipy.signal.windows import flattop
from scipy.special import jv
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
                               UC_ARM_REG_S0, UC_ARM_REG_SP)

from emu import RET, STACK, Emu

fails = 0
report = []


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if detail and not cond else ""))
    fails += not cond


def db(x):
    return 20 * np.log10(max(float(x), 1e-12))


def bh(n):
    a = [0.35875, 0.48829, 0.14128, 0.01168]
    k = np.arange(n) / n * 2 * np.pi
    return a[0] - a[1] * np.cos(k) + a[2] * np.cos(2 * k) - a[3] * np.cos(3 * k)


class O:
    """the Mac build: notes rendered block by block as wt_voice_read renders them"""
    LIB = "host/libosc.dylib"
    SRCS = ["src/osc/osc_dsp.c", "src/osc/osc.h", "src/wavetable/wt_dsp.c", "src/wavetable/wt.h"]
    SR = 48000
    SAW, SQUARE, TRIANGLE, SINE, NOISE = 1, 2, 3, 4, 5
    SHAPES = {SAW: "Saw", SQUARE: "Square", TRIANGLE: "Triangle", SINE: "Sine", NOISE: "Noise"}
    HOLD = 24
    FM_RATIOS = [0.5, 1, 1.41421356, 2, 3, 3.5, 4, 5, 6, 7, 8]
    NOTES = {"C1": 32.703, "C2": 65.406, "C3": 130.813, "C4": 261.626, "C5": 523.251, "C6": 1046.502, "C7": 2093.005,
             "C8": 4186.009}
    ctypes = ctypes

    class Params(ctypes.Structure):
        _fields_ = [(k, ctypes.c_uint8) for k in ("shape", "width", "sub", "sync", "fm", "fm_ratio", "detune", "r0")] + \
                   [("seed", ctypes.c_uint32)]

    class Voice(ctypes.Structure):
        _fields_ = [("ph", ctypes.c_uint32 * 3), ("mod", ctypes.c_uint32 * 3), ("t", ctypes.c_uint32),
                    ("dur", ctypes.c_uint32), ("rng", ctypes.c_uint32 * 2)] + \
                   [(k, ctypes.c_uint8) for k in ("shape", "width", "sub", "sync", "fm", "fm_ratio", "detune", "flags")]

    _L = None

    @classmethod
    def lib(cls):
        if cls._L is None:
            if not os.path.exists(cls.LIB) or os.path.getmtime(cls.LIB) < max(os.path.getmtime(s) for s in cls.SRCS):
                subprocess.run(["clang", "-O2", "-shared", "-fPIC", "-Isrc", "-Wall", "-Wextra", "-Wno-unknown-pragmas",
                                "-Wno-ignored-pragmas", "-o", cls.LIB, "src/osc/osc_dsp.c", "src/wavetable/wt_dsp.c"], check=True)
            L = ctypes.CDLL(cls.LIB)
            L.osc_note_on.argtypes = [ctypes.POINTER(cls.Voice), ctypes.POINTER(cls.Params), ctypes.c_uint]
            L.osc_set.argtypes = [ctypes.POINTER(cls.Voice), ctypes.POINTER(cls.Params)]
            L.osc_render.argtypes = [ctypes.POINTER(cls.Voice), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                     ctypes.c_float, ctypes.c_int]
            L.osc_render.restype = ctypes.c_int
            L.osc_cost.argtypes = [ctypes.POINTER(cls.Voice), ctypes.c_float, ctypes.c_int]
            L.osc_cost.restype = ctypes.c_uint32
            L.osc_shape_cycle.argtypes = [ctypes.POINTER(cls.Params), ctypes.c_void_p, ctypes.c_int]
            L.osc_shape_cycle.restype = ctypes.c_int
            cls._L = L
        return cls._L

    @classmethod
    def params(cls, shape=1, width=50, sub=0, sync=0, fm=0, fm_ratio=1, detune=0, seed=0):
        return cls.Params(shape, width, sub, sync, fm, fm_ratio, detune, 0, seed)

    @classmethod
    def note(cls, freq, seconds=1.0, decay=24, block=128, stereo=True, mode=0, **kw):
        """(l, r, the sample count after the block the render said ended, or None); freq may be a function of the
        block's start sample"""
        L = cls.lib()
        v = cls.Voice()
        p = cls.params(**kw)
        L.osc_note_on(ctypes.byref(v), ctypes.byref(p), decay)
        n = int(seconds * cls.SR)
        l = np.zeros(n, np.float32)
        r = np.zeros(n, np.float32)
        bl = np.zeros(block, np.float32)
        br = np.zeros(block, np.float32)
        ended = None
        for at in range(0, n, block):
            k = min(block, n - at)
            f = freq(at) if callable(freq) else freq
            e_ = L.osc_render(ctypes.byref(v), bl.ctypes.data, br.ctypes.data if stereo else None, k,
                              ctypes.c_float(f / cls.SR), mode)
            l[at:at + k] = bl[:k]
            r[at:at + k] = br[:k] if stereo else bl[:k]
            if e_ and ended is None:
                ended = at + k
        return l, r, ended


def note_of(name):
    return O.NOTES[name]


TOOLS = os.path.expanduser("~/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin/")
TOOLS = TOOLS if os.path.exists(TOOLS + "arm-none-eabi-nm") else ""

# ---- bank-2 safety: the object build.sh compiled with the tree's CFLAGS ----
path = "out/obj/osc_dsp.o"
und = subprocess.run([TOOLS + "arm-none-eabi-nm", "-u", path], capture_output=True, text=True).stdout.split()
und = sorted(set(u for u in und if u != "U"))
check(f"{path}: the only symbol it needs from outside is wt_decay_ms (wt_dsp.c, bank 2)", und == ["wt_decay_ms"], und)
rel = subprocess.run([TOOLS + "arm-none-eabi-objdump", "-r", path], capture_output=True, text=True).stdout
own = set(l.split()[-1] for l in subprocess.run([TOOLS + "arm-none-eabi-nm", "--defined-only", path], capture_output=True,
                                                 text=True).stdout.splitlines())
targets = set()
for line in rel.splitlines():
    f = line.split()
    if len(f) == 3 and f[0][:1] in "0123456789abcdef" and f[1].startswith("R_ARM"):
        targets.add(f[2].split("+")[0].split("-")[0])
bad = sorted(t for t in targets if not t.startswith(".") and t != "wt_decay_ms" and t not in own)
check(f"{path}: every relocation is to itself or wt_decay_ms (no memset / memcpy / libm)", not bad, bad)
sz = subprocess.run([TOOLS + "arm-none-eabi-size", "-A", path], capture_output=True, text=True).stdout
secs = {l.split()[0]: int(l.split()[1]) for l in sz.splitlines() if l.startswith(".")}
check(f"{path}: no .data / .bss (bank 2 holds code and constants only)", secs.get(".data", 0) == 0 and secs.get(".bss", 0) == 0,
      secs)
report.append(f"code size in bank 2: .text {secs.get('.text', 0)} B + .rodata {secs.get('.rodata', 0)} B (4,224 B of it the "
              f"two residual tables) + strings {secs.get('.rodata.str1.1', 0)} B")

# ---- the band limit ----
N = 65536


def spectrum(x):
    X = np.abs(np.fft.rfft(x[:N].astype(np.float64) * bh(N)))
    return X, np.fft.rfftfreq(N, 1 / O.SR)


def worst_alias(f0, grid=1.0, ref="fund", **kw):
    """the strongest line off the note's harmonic grid (multiples of f0 x grid), dB under the fundamental (or under the
    strongest line, ref='top')"""
    l, _, _ = O.note(f0, seconds=(N + 9600) / O.SR, **kw)
    X, fr = spectrum(l[4800:])
    harm = fr < 10
    g = f0 * grid
    for h in range(1, int(24000 / g) + 2):
        harm |= np.abs(fr - h * g) < 8 * O.SR / N
    base = X[np.abs(fr - f0) < 8 * O.SR / N].max() if ref == "fund" else X[harm].max()
    return db(X[~harm].max() / base), fr[~harm][np.argmax(X[~harm])]


rows = []
for sh, kw in ((O.SAW, {}), (O.SQUARE, {"width": 50}), (O.TRIANGLE, {})):
    res = {}
    for nm in ("C5", "C6", "C7", "C8"):
        a, at = worst_alias(note_of(nm), shape=sh, **kw)
        res[nm] = a
    rows.append((O.SHAPES[sh], res))
    up_to_c7 = max(res["C5"], res["C6"], res["C7"])
    check(f"{O.SHAPES[sh]}: every alias 60 dB under the fundamental up to C7 (worst {up_to_c7:.1f} dB)", up_to_c7 <= -60.0,
          res)
report.append("aliasing, worst off-harmonic line vs the fundamental (dB), C5 / C6 / C7 / C8: " + "; ".join(
    f"{n} {r['C5']:.1f} / {r['C6']:.1f} / {r['C7']:.1f} / {r['C8']:.1f}" for n, r in rows))
extra = []
for label, kw in (("Saw sync 2.5x", dict(shape=O.SAW, sync=25)), ("Saw sync 7.3x", dict(shape=O.SAW, sync=73)),
                  ("Square sync 3.7x", dict(shape=O.SQUARE, sync=37)), ("Triangle sync 2.5x", dict(shape=O.TRIANGLE, sync=25)),
                  ("Sine sync 2.5x", dict(shape=O.SINE, sync=25)), ("Pulse 10 %", dict(shape=O.SQUARE, width=10)),
                  ("Saw + Sub 100 %", dict(shape=O.SAW, sub=100))):
    grid = 0.5 if "Sub" in label else 1.0
    a5, _ = worst_alias(note_of("C5"), grid=grid, ref="top", **kw)
    a6, _ = worst_alias(note_of("C6"), grid=grid, ref="top", **kw)
    extra.append(f"{label} {a5:.1f} / {a6:.1f}")
    check(f"{label}: aliases 55 dB under its strongest line at C5 and C6 ({a5:.1f} / {a6:.1f})", max(a5, a6) <= -55, (a5, a6))
report.append("aliasing with sync / pulse / sub, worst off-harmonic line vs the strongest (dB), C5 / C6: " + "; ".join(extra))
fm_rows = []
for sh in (O.SAW, O.SQUARE, O.TRIANGLE, O.SINE):
    parts = []
    for ri, grid in ((1, 1.0), (3, 1.0), (5, 0.5), (10, 1.0)):
        a, _ = worst_alias(note_of("C5"), grid=grid, ref="top", shape=sh, fm=50, fm_ratio=ri)
        parts.append(f"x{O.FM_RATIOS[ri]:g} {a:.1f}")
    fm_rows.append(f"{O.SHAPES[sh]}: " + ", ".join(parts))
report.append("FM 50 % (I = 2.5 rad) at C5, worst off-grid line vs the strongest (dB): " + "; ".join(fm_rows) +
              " (Sine x8: the FM spectrum's own J6 sideband at 25.6 kHz folding, -43 dB in theory)")

# ---- pitch ----
def freq_sine(x):
    ph = np.unwrap(np.angle(hilbert(x.astype(np.float64))))
    k = np.arange(len(ph))
    cut = len(ph) // 10
    return np.polyfit(k[cut:-cut], ph[cut:-cut], 1)[0] * O.SR / (2 * np.pi)


def freq_peak(x, near):
    n = len(x)
    X = np.abs(np.fft.rfft(x.astype(np.float64) * np.hanning(n), 4 * n))
    fr = np.fft.rfftfreq(4 * n, 1 / O.SR)
    sel = np.abs(fr - near) < max(3.0, near * 0.01)
    i = np.flatnonzero(sel)[np.argmax(X[sel])]
    a, b, c = np.log(X[i - 1:i + 2])
    return fr[i] + 0.5 * (a - c) / (a - 2 * b + c) * (fr[1] - fr[0])


def cents(f, ref):
    return 1200 * np.log2(f / ref)


worst_c = 0
for nm, f in O.NOTES.items():
    l, _, _ = O.note(f, seconds=2.0, shape=O.SINE)
    worst_c = max(worst_c, abs(cents(freq_sine(l[4800:]), f)))
check(f"pitch: a Sine C1..C8 within 0.5 cent (worst {worst_c:.5f})", worst_c < 0.5)
l, _, _ = O.note(440.0, seconds=4.0, shape=O.SAW)
c_saw = cents(freq_peak(l[4800:], 440), 440)
l, _, _ = O.note(261.626, seconds=4.0, shape=O.SINE, sub=100)
c_sub = cents(freq_peak(l[4800:], 130.813), 130.813)
l, r, _ = O.note(261.626, seconds=4.0, shape=O.SINE, detune=20)
side = 261.626 * 2 ** (20 / 1200)
c_hi = cents(freq_peak(r[4800:] - l[4800:], side), side)          # R - L: the side over minus the one under
check(f"pitch: Saw A4 ({c_saw:+.4f}), Sub an octave under ({c_sub:+.4f}), unison side +20 cents ({c_hi:+.4f}): "
      "each within 0.5 cent", max(abs(c_saw), abs(c_sub), abs(c_hi)) < 0.5)
report.append(f"pitch error: Sine C1..C8 worst {worst_c:.5f} cent; Saw A4 {c_saw:+.4f}; Sub {c_sub:+.4f}; "
              f"unison +20 c side {c_hi:+.4f}")

# ---- levels ----
lv = {}
for sh in (O.SAW, O.SQUARE, O.TRIANGLE, O.SINE, O.NOISE):
    for nm in ("C3", "C5"):
        l, _, _ = O.note(note_of(nm), seconds=1.0, shape=sh)
        lv[(O.SHAPES[sh], nm)] = db(np.sqrt(np.mean(l[4800:].astype(np.float64) ** 2)))
off = {k: round(v, 2) for k, v in lv.items() if abs(v + 12) > 1.0}
check("each shape at -12 dBFS RMS within 1 dB (C3, C5)", not off, off)
pw_rms = {}
for w in (5, 10, 25, 50):
    l, _, _ = O.note(note_of("C3"), seconds=1.0, shape=O.SQUARE, width=w)
    pw_rms[w] = round(db(np.sqrt(np.mean(l[4800:].astype(np.float64) ** 2))), 1)
report.append("RMS (dBFS) at C3: " + ", ".join(f"{k[0]} {v:.2f}" for k, v in lv.items() if k[1] == "C3") +
              "; Square by width 5/10/25/50 %: " + " / ".join(f"{pw_rms[w]}" for w in (5, 10, 25, 50)))
random.seed(7)
peaks = []
clamped = 0
notes = list(O.NOTES.values()) + [46.25, 98.0, 155.6, 811.0, 1864.66, 3729.3]
configs = [dict(shape=O.SQUARE, width=w, sub=100, detune=d, sync=s, fm=0) for w in (5, 6, 8, 95) for d in (5, 12, 50)
           for s in (0, 25, 65)]
configs += [dict(shape=O.SAW, sub=100, detune=d, sync=s) for d in (5, 12) for s in (0, 13, 80)]
for _ in range(500):
    configs.append(dict(shape=random.choice([1, 2, 3, 4, 5]), width=random.choice([5, 8, 15, 30, 50, 70, 92, 95]), sub=100,
                        detune=random.choice([0, 5, 7, 12, 25, 50]), sync=random.choice([0, 0, 10, 13, 19, 25, 37, 50, 80]),
                        fm=random.choice([0, 0, 25, 50, 100]), fm_ratio=random.randrange(11), seed=random.randrange(1 << 30)))
for kw in configs:
    f = random.choice(notes) * random.uniform(0.98, 1.02)
    l, r, _ = O.note(f, seconds=0.6, **kw)
    pk = max(np.abs(l).max(), np.abs(r).max())
    clamped += int(np.sum(np.abs(l) >= 0.96999) + np.sum(np.abs(r) >= 0.96999))
    peaks.append((float(pk), round(f, 1), kw))
peaks.sort(key=lambda x: -x[0])
total = sum(int(0.6 * O.SR) * 2 for _ in configs)
check(f"peak <= 0.97 with Sub 100 %, unison, sync, FM over {len(configs)} settings x notes (worst {peaks[0][0]:.3f})",
      peaks[0][0] <= 0.97, peaks[0])
check(f"... the safety clamp at 0.97 engaging on a rare sample only ({clamped} of {total:,})", clamped <= total * 1e-5, clamped)
by_shape = {}
for pk, f, kw in peaks:
    by_shape[O.SHAPES[kw["shape"]]] = max(by_shape.get(O.SHAPES[kw["shape"]], 0), pk)
report.append(f"peak, everything on (Sub 100 %, unison, sync, FM; {len(configs)} settings, C1..C8): worst "
              f"{peaks[0][0]:.3f} ({peaks[0][2]}); by shape " + ", ".join(f"{k} {v:.3f}" for k, v in by_shape.items()))

# ---- pulse width ----
duty = {}
for w in (5, 25, 50, 75, 95):
    l, _, _ = O.note(note_of("C2"), seconds=1.0, shape=O.SQUARE, width=w)
    x = l[4800:4800 + 44040]                                # 60 whole cycles of C2
    duty[w] = float(np.mean(x > 0))
check("pulse width: the high part is 5 / 25 / 50 / 75 / 95 % of the cycle (within 1 %)",
      all(abs(duty[w] - w / 100) < 0.01 for w in duty), duty)
l, _, _ = O.note(note_of("C2"), seconds=1.0, shape=O.SQUARE, width=5)
check("... no DC at 5 % (mean under 0.5 % of the peak)", abs(np.mean(l[4800:4800 + 44040])) < 0.005 * np.abs(l).max(),
      float(np.mean(l[4800:4800 + 44040])))
a, _, _ = O.note(note_of("C2"), seconds=0.5, shape=O.SQUARE, width=1)
b, _, _ = O.note(note_of("C2"), seconds=0.5, shape=O.SQUARE, width=5)
c, _, _ = O.note(note_of("C2"), seconds=0.5, shape=O.SQUARE, width=99)
d, _, _ = O.note(note_of("C2"), seconds=0.5, shape=O.SQUARE, width=95)
check("... width clamped to 5..95", np.array_equal(a, b) and np.array_equal(c, d))
X, fr = spectrum(O.note(note_of("C3"), seconds=2, shape=O.SQUARE)[0][4800:])
f0 = note_of("C3")
even = max(X[np.abs(fr - 2 * h * f0) < 3].max() for h in range(1, 20))
check("... 50 %: no even harmonic within 70 dB of the fundamental", db(even / X[np.abs(fr - f0) < 3].max()) < -70)

# ---- sync ----
f = note_of("C4")
same = []
for kw, k, kw2 in ((dict(shape=O.SAW, sync=20), 2, dict(shape=O.SAW)), (dict(shape=O.SQUARE, sync=30, width=30), 3,
                                                                         dict(shape=O.SQUARE, width=30)),
                   (dict(shape=O.TRIANGLE, sync=40), 4, dict(shape=O.TRIANGLE)), (dict(shape=O.SINE, sync=20), 2,
                                                                                 dict(shape=O.SINE))):
    a, _, _ = O.note(f, seconds=0.5, **kw)
    b, _, _ = O.note(k * f, seconds=0.5, **kw2)
    same.append(float(np.abs(a - b).max()))
check("sync at a whole ratio k is the same shape at k x the note (Saw 2x, Square 30 % 3x, Triangle 4x, Sine 2x)",
      max(same) < 1e-3, same)
cent = []
for s in (10, 15, 25, 40, 60, 80):
    X, fr = spectrum(O.note(note_of("C3"), seconds=2, shape=O.SAW, sync=s)[0][4800:])
    cent.append(float(np.sum(fr * X * X) / np.sum(X * X)))
check("sync brightens as the ratio rises (spectral centroid 1.0x -> 8.0x: " + " ".join(f"{c:.0f}" for c in cent) + " Hz)",
      all(b > a for a, b in zip(cent, cent[1:])))
l, _, _ = O.note(note_of("C8"), seconds=0.3, shape=O.SQUARE, sync=80, sub=100, detune=50)
check("sync 8x at C8 (the ratio held under 19.2 kHz): finite, under the ceiling", np.all(np.isfinite(l)) and
      np.abs(l).max() <= 0.97)

# ---- FM ----
a, _, _ = O.note(f, seconds=0.5, shape=O.SAW, fm=0, fm_ratio=7)
b, _, _ = O.note(f, seconds=0.5, shape=O.SAW)
check("FM 0 % is no FM at all", np.array_equal(a, b))
Nf = 1 << 17
l, _, _ = O.note(f, seconds=(Nf + 9600) / O.SR, shape=O.SINE, fm=50, fm_ratio=5)
x = l[4800:4800 + Nf].astype(np.float64)
w = flattop(Nf)
X = np.abs(np.fft.rfft(x * w)) * 2 / np.sum(w) / 0.355234
fr = np.fft.rfftfreq(Nf, 1 / O.SR)
errs = []
for k in range(-3, 6):
    fk = abs(f * (1 + 3.5 * k))
    got = X[np.abs(fr - fk) < 3].max()
    want = abs(jv(k, 2.5))
    if want > 0.01:
        errs.append(round(db(got) - db(want), 3))
check(f"FM: a Sine carrier at Ratio 3.5, FM 50 % (I = 2.5 rad): sidebands k = -3..5 are |J_k(2.5)| within 0.2 dB {errs}",
      max(abs(e) for e in errs) < 0.2, errs)
for nm in ("C6", "C8"):
    l, r, _ = O.note(note_of(nm), seconds=0.3, shape=O.SAW, fm=100, fm_ratio=10, sync=80, detune=50, sub=100)
    check(f"FM 100 % x8 with sync 8x, unison, sub at {nm} (I and R held): finite, under the ceiling",
          np.all(np.isfinite(l)) and max(np.abs(l).max(), np.abs(r).max()) <= 0.97)
# Carson's rule: at FM 100 % x8 a Sine at C5 would swing I = 4.46 rad (the phase-speed cap alone), its J_k folding
# back from past 24 kHz to -14 dB under the strongest line; held to (I + 1) x the modulator + the note <= 20 kHz
carson, _ = worst_alias(note_of("C5"), grid=1.0, ref="top", shape=O.SINE, fm=100, fm_ratio=10)
check(f"Carson's cap: a Sine at C5, FM 100 % x8: its worst fold-back {carson:.1f} dB under the strongest line (-14 dB "
      f"with the phase-speed cap alone)", carson < -20, carson)
report.append(f"FM 100 % x8, Sine at C5, worst off-grid line vs the strongest: {carson:.1f} dB (Carson's cap)")

# ---- the Decay, Hold ----
for step, secs in ((0, 0.1), (5, 1.0), (23, 60.0), (25, 60.0)):
    dur = int(round(secs * O.SR))
    l, r, ended = O.note(note_of("C4"), seconds=secs + 0.05, decay=step, shape=O.SINE)
    blk_end = ((dur + 127) // 128) * 128
    lev = np.abs(hilbert(l[:dur].astype(np.float64)))
    half = float(np.median(lev[dur // 2 - 200:dur // 2 + 200])) / 0.355234
    check(f"Decay step {step} ({secs:g} s): the render says ended in the block holding sample {dur}, every sample from "
          f"there 0, -3 dB half way ({db(half):.2f} dB)",
          ended == min(blk_end, len(l)) and not np.any(l[dur:]) and not np.any(r[dur:]) and abs(db(half) + 3.01) < 0.1
          and np.any(l[dur - 300:dur]), (ended, blk_end, db(half)))
l, _, _ = O.note(note_of("C4"), seconds=0.01, decay=5, shape=O.SQUARE)
check("fade-in: the note starts from 0, reaches its level at 2 ms", l[0] == 0.0 and abs(l[48]) < 0.6 * 0.26 and
      abs(l[100]) > 0.24, (l[0], l[48], l[100]))
l, _, ended = O.note(note_of("C4"), seconds=70.0, decay=O.HOLD, shape=O.SAW)
r0 = np.sqrt(np.mean(l[4800:52800].astype(np.float64) ** 2))
r1 = np.sqrt(np.mean(l[-48000:].astype(np.float64) ** 2))
check(f"Hold: never ends (70 s, past the longest Decay) and keeps its level ({db(r1 / r0):+.3f} dB)",
      ended is None and abs(db(r1 / r0)) < 0.05)
L = O.lib()
v = O.Voice()
p = O.params(shape=O.SAW)
L.osc_note_on(O.ctypes.byref(v), O.ctypes.byref(p), O.HOLD)
v.t = 0x7FFFFF00
buf = np.zeros(128, np.float32)
e = [L.osc_render(O.ctypes.byref(v), buf.ctypes.data, None, 128, O.ctypes.c_float(0.01), 0) for _ in range(8)]
check("Hold: its clock stops at 2^31 - 1 (a note held a day does not wrap into its fade-in or end)",
      not any(e) and v.t == 0x7FFFFFFF and np.abs(buf).max() > 0.3)
durs = []
for step in (23, 24, 25, 99, 0xFFFFFFFF):
    L.osc_note_on(O.ctypes.byref(v), O.ctypes.byref(p), step)
    durs.append(v.dur)
check(f"only step 24 is Hold: 23 = 60 s, 25 / 99 / a corrupt negative value = 60 s too, never endless ({durs})",
      durs == [2880000, 0xFFFFFFFF, 2880000, 2880000, 2880000], durs)

# ---- unison, mono ----
f0 = note_of("C5")
l, r, _ = O.note(f0, seconds=2.0, shape=O.SAW, detune=50)
ratio = 2 ** (50 / 1200)
XL, fr = spectrum(l[4800:])
XR, _ = spectrum(r[4800:])


def line(X, fq):
    return X[np.abs(fr - fq) < 2].max()


lo_in_r = db(line(XR, f0 / ratio) / line(XR, f0))
hi_in_l = db(line(XL, f0 * ratio) / line(XL, f0))
l, r, _ = O.note(note_of("C3"), seconds=2.0, shape=O.SAW, detune=12)
cc = float(np.corrcoef(l[4800:], r[4800:])[0, 1])
one, _, _ = O.note(note_of("C3"), seconds=2.0, shape=O.SAW)
rms1 = np.sqrt(np.mean(one[4800:].astype(np.float64) ** 2))
lvl = db(np.sqrt(np.mean(((l[4800:] + r[4800:]) / 2).astype(np.float64) ** 2)) / rms1)
lvl_l = db(np.sqrt(np.mean(l[4800:].astype(np.float64) ** 2)) / rms1)
check(f"unison: left and right apart (correlation {cc:.2f} at 12 cents), the side under only on the left, over only "
      f"on the right (the other side's line {lo_in_r:.0f} / {hi_in_l:.0f} dB at 50 cents), each channel's level as one "
      f"oscillator's ({lvl_l:+.2f} dB)", cc < 0.9 and lo_in_r < -60 and hi_in_l < -60 and abs(lvl_l) < 1.5)
report.append(f"unison 12 cents: L/R correlation {cc:.2f}; each channel {lvl_l:+.2f} dB vs one oscillator, "
              f"mid {lvl:+.2f} dB")
a, b, _ = O.note(note_of("C3"), seconds=0.3, shape=O.SAW, detune=0)
check("detune 0: one oscillator, left = right exactly", np.array_equal(a, b))
for kw in (dict(shape=O.SAW, detune=12, sub=60), dict(shape=O.SQUARE, detune=30, fm=40, fm_ratio=3, sync=17),
           dict(shape=O.NOISE, detune=10, sub=50, seed=9)):
    l, r, _ = O.note(note_of("C4"), seconds=0.3, **kw)
    m, _, _ = O.note(note_of("C4"), seconds=0.3, stereo=False, **kw)
    check(f"mono (r = 0) is the average of the two sides: {kw}", np.abs(m - (l + r) / 2).max() < 1e-5,
          float(np.abs(m - (l + r) / 2).max()))
l, r, _ = O.note(440, seconds=1.0, shape=O.NOISE, detune=25, seed=3)
cn = float(np.corrcoef(l[4800:], r[4800:])[0, 1])
l2, r2, _ = O.note(440, seconds=1.0, shape=O.NOISE, detune=0, seed=3)
check(f"Noise: Detune spreads it (correlation {cn:.3f} at 25 cents), 0 = mono, both sides keep the level",
      abs(cn) < 0.05 and np.array_equal(l2, r2) and abs(db(np.std(r[4800:]) / np.std(l[4800:]))) < 0.2)
x = O.note(440, seconds=4.0, shape=O.NOISE, seed=1)[0][4800:4800 + 131072].astype(np.float64)
P = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
frn = np.fft.rfftfreq(len(x), 1 / O.SR)
tilt = 10 * np.log10(P[np.abs(frn - 12000) < 300].mean() / P[np.abs(frn - 1000) < 300].mean())
check(f"Noise: white, softened at the top (-3 dB at 12 kHz: {tilt:.2f} dB)", abs(tilt + 3.0) < 0.6)

# ---- determinism, block length ----
kw = dict(shape=O.SAW, sub=50, detune=12, sync=23, fm=40, fm_ratio=3)
a = O.note(note_of("C4"), seconds=0.5, **kw)
b = O.note(note_of("C4"), seconds=0.5, **kw)
check("deterministic: the same note twice is the same, sample for sample", np.array_equal(a[0], b[0]) and np.array_equal(a[1], b[1]))
n1 = O.note(440, seconds=0.2, shape=O.NOISE, seed=5)[0]
n2 = O.note(440, seconds=0.2, shape=O.NOISE, seed=5)[0]
n3 = O.note(440, seconds=0.2, shape=O.NOISE, seed=6)[0]
check("Noise: the same seed, the same noise; another seed, another", np.array_equal(n1, n2) and not np.array_equal(n1, n3))
random.seed(11)
worst_lin, worst_fm = (0, None), (0, None, 0)
for it in range(300):
    kw = dict(shape=random.choice([1, 2, 3, 4, 5]), width=random.choice([5, 10, 20, 50, 80, 95]), sub=random.choice([0, 100]),
              detune=random.choice([0, 5, 12, 50]), sync=random.choice([0, 10, 13, 19, 25, 37, 50, 80]),
              fm=random.choice([0, 0, 25, 50, 75, 100]), fm_ratio=random.randrange(11), seed=it)
    f = random.choice(notes) * random.uniform(0.97, 1.03)
    a = O.note(f, seconds=0.25, block=128, **kw)
    b = O.note(f, seconds=0.25, block=random.choice([1, 7, 37, 100]), **kw)
    d = max(np.abs(a[0] - b[0]).max(), np.abs(a[1] - b[1]).max())
    if kw["fm"] and kw["shape"] != O.NOISE:
        rms = float(np.sqrt(np.mean((a[0] - b[0]).astype(np.float64) ** 2)))
        if d > worst_fm[0]:
            worst_fm = (float(d), kw, rms)
    elif d > worst_lin[0]:
        worst_lin = (float(d), kw)
check(f"any block length renders the same note: without FM to {worst_lin[0]:.1e}", worst_lin[0] < 2e-5, worst_lin)
check(f"... with FM: no glitch, at most {worst_fm[0]:.3f} on a sample, RMS {worst_fm[2]:.1e} (the modulator's rotation "
      f"restarts each block, so an edge the phase crawls over near a turn moves by float's last bit)",
      worst_fm[0] < 0.03 and worst_fm[2] < 1e-4, worst_fm)

# ---- the pitch changing every block (vibrato): against an exact reference ----
# The reference knows every block's pitch, so each fall sits where the block-stepped phase really crosses; the engine
# places one within 8 samples past a block's end with that block's pitch. Same kernel; the residual from its dense
# running integral (so the table's own interpolation, ~1e-4, is in the no-vibrato line).
class G:                                               # the kernel osc_dsp.c's tables were drawn from (gen_tables.py)
    H, Q, FC, BETA = 8, 32, 0.41612, 4.15


_OS = 4096
_x = np.arange(-G.H * _OS, G.H * _OS + 1) / _OS
_k = 2 * G.FC * np.sinc(2 * G.FC * _x) * np.i0(G.BETA * np.sqrt(np.clip(1 - (_x / G.H) ** 2, 0, 1))) / np.i0(G.BETA)
_S = np.concatenate([[0.0], np.cumsum((_k[1:] + _k[:-1]) * 0.5 / _OS)])
_S /= _S[-1]


def vib_error(f0, depth, rate, secs=1.0, blk=128):
    n = int(secs * O.SR)
    inc = np.array([f0 * 2 ** (depth / 1200 * np.sin(2 * np.pi * rate * b * blk / O.SR)) / O.SR
                    for b in range((n + blk - 1) // blk)], np.float32)
    l, _, _ = O.note(lambda at: float(inc[at // blk]) * O.SR, seconds=secs, block=blk, shape=O.SAW)
    dm = np.round(inc.astype(np.float64) * 2 ** 32).astype(np.int64)
    ph = np.concatenate([[0], np.cumsum(np.repeat(dm, blk)[:n])]) / 2 ** 32
    ref = 2 * (ph[:n] % 1.0) - 1
    for k in np.flatnonzero(np.floor(ph[1:]) > np.floor(ph[:-1])) + 1:
        t = (k - 1) + (np.floor(ph[k]) - ph[k - 1]) / (ph[k] - ph[k - 1])
        ks = np.arange(max(0, int(np.ceil(t)) - G.H), min(n, int(np.ceil(t)) + G.H))
        ref[ks] -= 2 * (np.interp(ks - t, _x, _S) - (ks - t >= 0))
    ref *= 0.435072
    ref[:96] *= np.arange(96) / 96
    d = (l - ref)[200:]
    return float(np.abs(d).max()), db(np.sqrt(np.mean(d ** 2)) / np.sqrt(np.mean(ref[200:] ** 2)))


vib = {}
for f0, depth, rate in ((262.0, 0, 0), (262.0, 50, 6), (1046.5, 50, 6), (262.0, 200, 6), (1046.5, 200, 6)):
    vib[(f0, depth)] = vib_error(f0, depth, rate)
check(f"steady pitch: the Saw is the exact band-limited one ({vib[(262.0, 0)][0]:.1e}, the table's interpolation)",
      vib[(262.0, 0)][0] < 3e-4)
check("vibrato +-50 cents at 6 Hz (pitch stepped each block): within 0.002 of exact at C4 and C6 "
      f"({vib[(262.0, 50)][0]:.4f}, {vib[(1046.5, 50)][0]:.4f})", max(vib[(262.0, 50)][0], vib[(1046.5, 50)][0]) < 0.002)
report.append("pitch changing each block, Saw vs exact (max / RMS under the signal): " + "; ".join(
    f"{f0:g} Hz +-{dp} c: {v[0]:.4f} / {v[1]:.0f} dB" for (f0, dp), v in vib.items()) + " (6 Hz vibrato)")

# ---- every Width x Sync pair (Square, no FM) against the ideal band-limited pulse ----
# The reference: the continuous synced pulse (its edges at u = j and j + d of each master cycle, the restart at u = R,
# all in double from the engine's own float32 R and d), each edge's residual from the kernel's dense running integral
# (_S above), so only the engine's table interpolation (~1e-4) separates the two. The run_lin rounding bug (c + end[k]
# rounded to float before it widened) made 27 pairs spike by 0.24 on every master cycle.
LVL_SQ, PEAK_ONE, IMAX = 0.251189, 0.5084, 1.1707


def resid(x):
    """the band-limited step's residual S(x) - u(x)"""
    return np.interp(x, _x, _S) - (x >= 0)


def ideal_pulse(cyc, width, sync, n):
    dm = int(float(np.float32(cyc)) * 2 ** 32 + 0.5)
    P = 2 ** 32 / dm
    R = float(np.float32(sync) * np.float32(0.1))
    d = float(np.float32(width) * np.float32(0.01))
    dd = float(np.float32(width * 0.01 if width <= 50 else 1 - width * 0.01))
    lvl = LVL_SQ
    pk = 2 * LVL_SQ * (IMAX - dd)
    if pk > PEAK_ONE:
        lvl *= PEAK_ONE / pk
    hi, lo = lvl * 2 * (1 - d), -lvl * 2 * d
    t = np.arange(n, dtype=np.float64)
    cyc_t = np.floor(t / P)
    u = (t - cyc_t * P) / P * R
    y = np.where(u - np.floor(u) < d, hi, lo)
    edges = []
    for k in range(-1, int(n / P) + 2):
        ts = k * P
        j = 0
        while True:
            if j + d < R:
                edges.append((ts + (j + d) * P / R, lo - hi))
            if j + 1 < R:
                edges.append((ts + (j + 1) * P / R, hi - lo))
            else:
                break
            j += 1
        fr = R - np.floor(R)
        before = hi if 0 < fr <= d and not (fr == 0) else lo   # the value just before u = R
        if fr > 0 and fr - d == 0:
            before = hi
        edges.append((ts + P, hi - before))
    for te, jump in edges:
        if jump == 0:
            continue
        j0 = max(0, int(np.ceil(te)) - G.H)
        j1 = min(n, int(np.ceil(te)) + G.H)
        if j0 < j1:
            ks = np.arange(j0, j1)
            y[ks] += jump * resid(ks - te)
    return y


f_ws = 440.0
worst_ws, off = (0.0, None), []
for width in range(5, 96):
    for si in range(1, 72):
        sync = si + 9
        l, _, _ = O.note(f_ws, seconds=2048 / O.SR, stereo=False, shape=O.SQUARE, width=width, sync=sync)
        ref = ideal_pulse(f_ws / O.SR, width, sync, 2048)
        err = float(np.abs(l[256:] - ref[256:]).max())
        if err > worst_ws[0]:
            worst_ws = (err, (width, sync / 10))
        if err > 2e-3:
            off.append((width, sync / 10, round(err, 3)))
check(f"every Width x Sync pair (5..95 % x 1.0..8.0x, Square, no FM: 6,461) is the ideal band-limited synced pulse "
      f"(worst {worst_ws[0]:.1e} at {worst_ws[1]}; none spikes where the pulse's fall meets the restart)", not off, off[:8])
report.append(f"Width x Sync sweep: worst {worst_ws[0]:.1e} against the ideal pulse ({worst_ws[1]})")

# ---- LITE (the CPU guard): exactly the centre oscillator, plain ----
for kw in (dict(shape=O.SQUARE, width=20, sub=100, detune=12, sync=80, fm=100, fm_ratio=10),
           dict(shape=O.SAW, sub=0, detune=50, sync=37, fm=50, fm_ratio=3), dict(shape=O.SINE, sub=50, detune=5, fm=75)):
    lite_l, lite_r, _ = O.note(note_of("C6"), seconds=0.2, mode=1, **kw)
    plain = dict(kw, detune=0, sync=0, fm=0)
    pl, pr, _ = O.note(note_of("C6"), seconds=0.2, **plain)
    check(f"LITE renders the centre oscillator alone with its sub - no unison, sync, FM - at the note's level: "
          f"{O.SHAPES[kw['shape']]}, Detune {kw['detune']}, Sync {kw.get('sync', 0)}, FM {kw['fm']} % = the plain note, sample "
          f"for sample",
          np.array_equal(lite_l, pl) and np.array_equal(lite_r, pr), float(np.abs(lite_l - pl).max()))
full_l, _, _ = O.note(note_of("C4"), seconds=0.5, shape=O.SAW, detune=12)
lite_l, _, _ = O.note(note_of("C4"), seconds=0.5, shape=O.SAW, detune=12, mode=1)
lv_ = db(np.sqrt(np.mean(lite_l[4800:] ** 2)) / np.sqrt(np.mean(full_l[4800:] ** 2)))
check(f"...its level as the full note's within 1 dB ({lv_:+.2f} dB): a guard-lightened note does not drop out", abs(lv_) < 1, lv_)

# ---- a garbage FM Ratio index (a voice never set up) is bounded ----
L = O.lib()
a_, b_ = O.Voice(), O.Voice()
p = O.params(shape=O.SINE, fm=50, fm_ratio=10)
L.osc_note_on(ctypes.byref(a_), ctypes.byref(p), O.HOLD)
L.osc_note_on(ctypes.byref(b_), ctypes.byref(p), O.HOLD)
b_.fm_ratio = 203
ba, bb = np.zeros(128, np.float32), np.zeros(128, np.float32)
same = True
for _ in range(20):
    L.osc_render(ctypes.byref(a_), ba.ctypes.data, None, 128, ctypes.c_float(0.01), 0)
    L.osc_render(ctypes.byref(b_), bb.ctypes.data, None, 128, ctypes.c_float(0.01), 0)
    same &= np.array_equal(ba, bb)
check("a voice whose FM Ratio index is garbage (203) plays the last ratio (x8), reading nothing past the list", same)
random.seed(5)
fin = True
for _ in range(2000):
    v = O.Voice.from_buffer_copy(bytes(random.randrange(256) for _ in range(48)))
    L.osc_render(ctypes.byref(v), ba.ctypes.data, bb.ctypes.data, 128, ctypes.c_float(random.uniform(0, 0.6)), random.randrange(2))
    fin &= bool(np.all(np.isfinite(ba)) and np.all(np.isfinite(bb)) and np.abs(ba).max() <= 0.97)
check("2,000 voices of random bytes render finite and under the ceiling", fin)

# ---- osc_shape_cycle: one cycle for the shape view ----
def cycle(n=64, **kw):
    pts = np.zeros(max(n, 1), np.float32)
    k = L.osc_shape_cycle(ctypes.byref(O.params(**kw)), pts.ctypes.data, n)
    return k, pts


k, saw = cycle(shape=O.SAW)
_, sq = cycle(shape=O.SQUARE, width=25)
_, tri = cycle(shape=O.TRIANGLE)
_, sine = cycle(shape=O.SINE)
_, sync2 = cycle(shape=O.SAW, sync=20)
_, fm = cycle(shape=O.SINE, fm=50, fm_ratio=1)
_, n1 = cycle(shape=O.NOISE, seed=3)
_, n2 = cycle(shape=O.NOISE, seed=3)
k0, _ = cycle(n=1)
ph = np.arange(64) / 64
check("osc_shape_cycle: n points across one note cycle, -1..1: the Saw's ramp, a Square at 25 % high for a quarter, "
      "the Triangle and Sine, Sync 2.0x two cycles, FM bending the Sine, Noise fixed by its seed; n < 2 gives 0",
      k == 64 and np.allclose(saw, 2 * ph - 1, atol=1e-6) and int(np.sum(sq > 0)) == 16 and abs(tri.max() - 1) < 0.01
      and np.allclose(sine, np.sin(2 * np.pi * ph), atol=1e-5) and np.allclose(sync2[:32], sync2[32:], atol=1e-5)
      and not np.allclose(fm, sine, atol=0.05) and np.array_equal(n1, n2) and np.abs(n1).max() <= 1 and k0 == 0,
      (k, int(np.sum(sq > 0)), k0))

# ---- the ARM build in bank 2 (the patched image): same samples, instructions, stack ----
IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
em = Emu(IMG, "out/cave.elf")
uc = em.uc
uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x100000)
VOICE, PRM, LBUF, RBUF, SP0 = 0xC0000000, 0xC0000100, 0xC0001000, 0xC0003000, STACK - 0x100
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
icache, cnt = {}, [0]


def on_block(u, addr, size, _):
    k_ = icache.get(addr)
    if k_ is None:
        k_ = icache[addr] = len(list(md.disasm(bytes(u.mem_read(addr, size)), addr)))
    cnt[0] += k_


uc.hook_add(UC_HOOK_BLOCK, on_block, begin=0x08100000, end=0x081DFFFF)


def arm(fn, *args, s0=None):
    for i, val in enumerate(args[4:]):
        em.w32(SP0 + 4 * i, val)
    for r, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
        uc.reg_write(r, val & 0xFFFFFFFF)
    if s0 is not None:
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", s0))[0])
    uc.reg_write(UC_ARM_REG_SP, SP0)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    cnt[0] = 0
    uc.emu_start(em.sym[fn] | 1, RET, count=100_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return"
    return uc.reg_read(UC_ARM_REG_R0), cnt[0]


def arm_note_on(decay=24, shape=1, width=50, sub=0, sync=0, fm=0, fm_ratio=1, detune=0, seed=0):
    uc.mem_write(VOICE, bytes(48))
    uc.mem_write(PRM, bytes([shape, width, sub, sync, fm, fm_ratio, detune, 0]) + struct.pack("<I", seed))
    arm("osc_note_on", VOICE, PRM, decay)


def arm_render(n, cycles, mode=0):
    ended, c = arm("osc_render", VOICE, LBUF, RBUF, n, mode, s0=cycles)
    return ended, c, (np.frombuffer(bytes(uc.mem_read(LBUF, 4 * n)), np.float32).copy(),
                      np.frombuffer(bytes(uc.mem_read(RBUF, 4 * n)), np.float32).copy())


counts, worst_diff = {}, 0.0
for label, kw in (("Saw", dict(shape=O.SAW)), ("Square 50 %", dict(shape=O.SQUARE)), ("Pulse 10 %", dict(shape=O.SQUARE, width=10)),
                  ("Triangle", dict(shape=O.TRIANGLE)), ("Sine", dict(shape=O.SINE)), ("Noise", dict(shape=O.NOISE)),
                  ("Saw + Sub", dict(shape=O.SAW, sub=100)), ("Saw + unison", dict(shape=O.SAW, detune=12)),
                  ("Saw + sync 2.5x", dict(shape=O.SAW, sync=25)), ("Saw + sync 8x", dict(shape=O.SAW, sync=80)),
                  ("Saw + FM 50 % x1", dict(shape=O.SAW, fm=50, fm_ratio=1)),
                  ("Sine + FM 50 % x3.5", dict(shape=O.SINE, fm=50, fm_ratio=5)),
                  ("Saw + Sub + unison + sync 2.5x + FM 50 % x2", dict(shape=O.SAW, sub=100, detune=12, sync=25, fm=50, fm_ratio=3)),
                  ("Saw + Sub + unison + sync 8x + FM 100 % x8", dict(shape=O.SAW, sub=100, detune=12, sync=80, fm=100, fm_ratio=10)),
                  ("Square + all (8x, 100 % x8)", dict(shape=O.SQUARE, sub=100, detune=12, sync=80, fm=100, fm_ratio=10)),
                  ("Triangle + all", dict(shape=O.TRIANGLE, sub=100, detune=12, sync=80, fm=100, fm_ratio=10)),
                  ("LITE of Square + all", dict(shape=O.SQUARE, sub=100, detune=12, sync=80, fm=100, fm_ratio=10, mode=1))):
    mode = kw.pop("mode", 0)
    row = []
    for nm in ("C2", "C4", "C6", "C7"):
        f = note_of(nm)
        arm_note_on(**kw)
        tot, ls, rs = 0, [], []
        for blk in range(6):
            _, c, (l, r) = arm_render(128, f / O.SR, mode)
            tot += c if blk else 0
            ls.append(l)
            rs.append(r)
        hl, hr, _ = O.note(f, seconds=6 * 128 / O.SR, mode=mode, **kw)
        worst_diff = max(worst_diff, float(np.abs(np.concatenate(ls) - hl).max()), float(np.abs(np.concatenate(rs) - hr).max()))
        row.append(tot / (5 * 128))
    counts[label] = row
check(f"the ARM build (bank 2 of the patched image) renders what the Mac build does (worst {worst_diff:.1e})", worst_diff < 1e-4)
PAINT, LOW = 0xA5A5A5A5, SP0 - 0x2000
deep = 0
for nm in ("C6", "C7"):
    for kw in (dict(shape=O.SQUARE, sub=100, detune=12, sync=80, fm=100, fm_ratio=10),
               dict(shape=O.TRIANGLE, sub=100, detune=50, sync=37, fm=100, fm_ratio=7)):
        arm_note_on(**kw)
        for _ in range(3):
            uc.mem_write(LOW, struct.pack("<I", PAINT) * ((SP0 - LOW) // 4))
            arm_render(128, note_of(nm) / O.SR)
            raw = bytes(uc.mem_read(LOW, SP0 - LOW))
            used = next(SP0 - (LOW + i) for i in range(0, len(raw), 4) if struct.unpack_from("<I", raw, i)[0] != PAINT)
            deep = max(deep, used)
check(f"osc_render's stack, worst case (FM, sync, unison, sub at C6 / C7): {deep} B (under 640)", 0 < deep < 640, deep)
report.append(f"stack (osc_render, the ARM build): {deep} B")
print("\nARM instructions a sample, one voice (Unicorn, 128-sample blocks, after the first):")
print(f"{'':52s} {'C2':>8s} {'C4':>8s} {'C6':>8s} {'C7':>8s}")
for label, r in counts.items():
    print(f"{label:52s} {r[0]:8.1f} {r[1]:8.1f} {r[2]:8.1f} {r[3]:8.1f}")
report.append("instructions a sample a voice (ARM), C2 / C4 / C6 / C7: " + "; ".join(
    f"{k} {v[0]:.0f} / {v[1]:.0f} / {v[2]:.0f} / {v[3]:.0f}" for k, v in counts.items()))

print("\n" + "\n".join(report))
print(f"\n{fails} FAILED" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
