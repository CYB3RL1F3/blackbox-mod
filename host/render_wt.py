"""The Wavetable pad engine (src/wavetable/wt_dsp.c) on the Mac: load it, draw tables, play notes, write WAVs.

  python3 host/render_wt.py [out_dir]     -> one pad chord per table, plus all 20 in one file (wavetables_tour.wav)

Each demo is a Cm9 chord (C3 Eb3 G3 Bb3 D4) with Decay 6 s, Sweep +100 %, Detune 12 cents in stereo, and a 0.8 s
attack standing in for the pad's own envelope. Raw oscillator: no filter or effects, which the Blackbox adds on top.
"""
import ctypes
import os
import subprocess
import sys
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "src", "wavetable", "wt_dsp.c")
HDR = os.path.join(HERE, "..", "src", "wavetable", "wt.h")
LIB = os.path.join(HERE, "libwt.dylib")
SR = 48000
NAMES = ["Analog", "Warm", "Strings", "Choir", "Glass", "Organ", "PWM", "Sync", "FM", "Air", "Hollow", "Formant",
         "Bright", "Additive", "Harmonic", "Comb", "Reed", "Brass", "Digital", "Dream"]
TABLES, FRAMES, FRAME_LEN, LEVELS = 20, 8, 10176, 9
WORK_FLOATS = 2 * 2048 + 2 * 513
LVL_OFF = [0, 2048, 4096, 6144, 8192, 9216, 9728, 9984, 10112]
LVL_LEN = [2048, 2048, 2048, 2048, 1024, 512, 256, 128, 64]
SLOTS = 8                                              # src/wavetable/wt.h: the cache
STEP_IDLE, STEP_DREW, STEP_WORK, STEP_BLOCK = 0, 1, 2, 3   # wt_cache_step: STEP_BLOCK + s = slot s wants a block


class Voice(ctypes.Structure):
    _fields_ = [("phase", ctypes.c_uint32 * 3), ("t", ctypes.c_uint32), ("dur", ctypes.c_uint32),
                ("pos", ctypes.c_float), ("dpos", ctypes.c_float), ("inner", ctypes.c_uint32 * 4), ("oscs", ctypes.c_uint8)]


class Cache(ctypes.Structure):
    """struct wt_cache (wt.h). A slot's table lives in the block its caller gives it (base[s]), host memory here."""
    _fields_ = [("magic", ctypes.c_uint32), ("clock", ctypes.c_uint32), ("table", ctypes.c_int8 * SLOTS),
                ("frames", ctypes.c_uint8 * SLOTS), ("used", ctypes.c_uint32 * SLOTS),
                ("base", ctypes.c_void_p * SLOTS)]


def lib():
    newest = max(os.path.getmtime(SRC), os.path.getmtime(HDR))             # wt.h too: the cache's layout lives there
    if not os.path.exists(LIB) or os.path.getmtime(LIB) < newest:
        subprocess.run(["clang", "-O2", "-shared", "-fPIC", "-I" + os.path.join(HERE, "..", "src"), "-Wno-unknown-pragmas", "-Wno-ignored-pragmas", "-o", LIB, SRC],
                       check=True)
    L = ctypes.CDLL(LIB)
    L.wt_generate.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    L.wt_decay_ms.argtypes = [ctypes.c_uint]
    L.wt_decay_ms.restype = ctypes.c_uint32
    L.wt_note_on.argtypes = [ctypes.POINTER(Voice), ctypes.c_uint, ctypes.c_int, ctypes.c_int]
    L.wt_render.argtypes = [ctypes.POINTER(Voice), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                            ctypes.c_float, ctypes.c_uint]
    L.wt_render.restype = ctypes.c_int
    L.wt_generate_frame.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    L.wt_cache_step.argtypes = [ctypes.POINTER(Cache), ctypes.c_void_p, ctypes.c_uint32]     # (cache, work, want)
    L.wt_cache_step.restype = ctypes.c_int
    L.wt_cache_get.argtypes = [ctypes.POINTER(Cache), ctypes.c_int]                          # (cache, table)
    L.wt_cache_get.restype = ctypes.c_void_p
    return L


_L = None
_cache = {}


def L():
    global _L
    if _L is None:
        _L = lib()
    return _L


def table(i):
    """Table i as int16 (FRAMES x FRAME_LEN)."""
    if i not in _cache:
        t = np.zeros(FRAMES * FRAME_LEN, np.int16)
        work = np.zeros(WORK_FLOATS, np.float32)
        L().wt_generate(i, t.ctypes.data, work.ctypes.data)
        _cache[i] = t
    return _cache[i]


def level(tab, frame, k):
    """One frame of a table at band-limit level k, as floats -1..1."""
    o = frame * FRAME_LEN + LVL_OFF[k]
    return tab[o:o + LVL_LEN[k]].astype(np.float64) / 32768.0


def note(i, freq, seconds=None, decay_step=11, position=0, sweep=100, detune=12, stereo=True, block=256, oscs=0):
    """Play one note to its end (or for `seconds`): returns (left, right) float32 arrays and the samples it lasted.
    oscs: the Unison (5 / 7; 0 or 3: three)."""
    tab = table(i)
    v = Voice()
    L().wt_note_on(ctypes.byref(v), decay_step, position * 10, sweep * 10)   # % -> per mille
    v.oscs = oscs
    total = v.dur if seconds is None else int(seconds * SR)
    n_blocks = (total + block - 1) // block
    left = np.zeros(n_blocks * block, np.float32)
    right = np.zeros(n_blocks * block, np.float32) if stereo else None
    made = 0
    for b in range(n_blocks):
        lp = left[b * block:].ctypes.data
        rp = right[b * block:].ctypes.data if stereo else None
        got = L().wt_render(ctypes.byref(v), tab.ctypes.data, lp, rp, block, freq / SR, detune)
        made += got
        if got < block:
            break
    return left[:total], (right[:total] if stereo else None), made


def write_wav(path, left, right):
    st = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(st))) or 1.0
    pcm = (st / peak * 0.89 * 32767).astype(np.int16)        # -1 dBFS
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


CHORD = [130.81, 155.56, 196.00, 233.08, 293.66]       # C3 Eb3 G3 Bb3 D4


def pad(i, decay_step=11, sweep=100, detune=12, attack=0.8):
    mix_l = mix_r = None
    for f in CHORD:
        l, r, _ = note(i, f, decay_step=decay_step, sweep=sweep, detune=detune)
        mix_l = l if mix_l is None else mix_l + l
        mix_r = r if mix_r is None else mix_r + r
    env = np.minimum(1.0, np.arange(len(mix_l)) / (attack * SR)).astype(np.float32)
    return mix_l * env, mix_r * env


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "..", "out", "wavetable_demo")
    os.makedirs(out, exist_ok=True)
    tour_l, tour_r = [], []
    gap = np.zeros(SR // 2, np.float32)
    for i, name in enumerate(NAMES):
        l, r = pad(i)
        write_wav(os.path.join(out, f"{i + 1:02d}_{name}.wav"), l, r)
        pk = max(np.max(np.abs(l)), np.max(np.abs(r)))
        tour_l += [l / pk * 0.8, gap]
        tour_r += [r / pk * 0.8, gap]
        print(f"{i + 1:2d} {name:9s} {len(l) / SR:.1f} s")
    write_wav(os.path.join(out, "wavetables_tour.wav"), np.concatenate(tour_l), np.concatenate(tour_r))
    print("wrote", os.path.abspath(out))
