"""CYBER2.11: FX 1's TYPE back to Delay from Munchi, Relapse or Confetti, with FILTER on (munchi.cpp clear_chunk). The delay's own
filter kept the last sound's value under the other Type and let it out as a click when the Delay came back (2.10, and stock's code: it
empties the filter only when FILTER is switched). Whole firmware (cliprig.py: noise in RAM, FZ + DN), a 150 Hz sine on a pad sent to FX 1,
FX 1 alone on Out 2, the knob turned by hand, block by block.
  click   from the return on, the emptied delay is silent until its first echo (2.10: a step of 0.0416 when it starts, 15 times the
          sine's own at the note's start)
  same    a delay nobody touches, and Motion there and back: 2.10's bytes on all eight buses (python test_fxclick.py pin, on its tree)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import os
import pickle
import re
import struct

import numpy as np

import cliprig as K
from clipgrprig import *  # noqa: F401,F403
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0

AWAY, BACK, N = 21, 45, 110                                 # blocks after the fork: the Type turned, turned back (a clear of the lines follows)
SAME = {"nobody": "51367586cbfad450", "Motion": "dcb589f66f46794b"}
s.card.files.update({"a.wav": K.sine(LONG, 150)})           # noqa: F405


def sine_pad(x):
    x = K.cellsub(x, (0, 0), lambda c: K.setp(re.sub(r"<modsource [^>]*/>\s*", "", c), outputbus=0, fx1send=600, fx2send=0, res=0,
                                              dualfilcutoff=0, envattack=0, envsus=1000, envrel=0, samtrigtype=0, gaindb=-6000, loopmode=1,
                                              samlen=LONG, loopend=LONG))       # noqa: F405
    return x.replace("s.wav", "a.wav", 1).encode()


def knob(i, v):
    uc.mem_write(SCR + 0x800, struct.pack("<IHH", TAG_REF, 0x300, 0))           # noqa: F405
    tcall(SET_PARAM, fwrig.APP, SCR + 0x800, i, v)                             # noqa: F405


def run(typ):
    ROWS.clear()                                                                # noqa: F405
    while len(ROWS) < N:                                                        # noqa: F405
        if typ is not None and len(ROWS) == AWAY:                               # noqa: F405
            knob(0x197, typ)
        if typ is not None and len(ROWS) == BACK:                               # noqa: F405
            knob(0x197, 0)
        step()                                                                  # noqa: F405
    return list(ROWS), list(s.b.crashes)                                        # noqa: F405


def forks(types):
    """each from the state here, at the same time"""
    pipes = []
    for t in types:
        r, w = os.pipe()
        p = os.fork()
        if not p:
            os.close(r)
            with os.fdopen(w, "wb") as f:
                f.write(pickle.dumps(run(t)))
            os._exit(0)
        os.close(w)
        pipes.append((p, r))
    out = []
    for p, r in pipes:
        with os.fdopen(r, "rb") as f:
            out.append(pickle.loads(f.read()))
        os.waitpid(p, 0)
    return out


load(sine_pad(project(BOOTED, [], 0x20, cc=False).decode()))                    # noqa: F405
s.settle(20)                                                                    # noqa: F405
knob(0x148, 1), knob(0x149, 0)                                                  # Out 2, 0 dB
obj = []
h = uc.hook_add(UC_HOOK_CODE, lambda u, *_: obj.append(u.reg_read(UC_ARM_REG_R0)), begin=0x080548C8, end=0x080548C8)    # noqa: F405
step(10), note((0, 0)), step(240)                                               # noqa: F405
uc.hook_del(h)                                                                  # noqa: F405
NAMES = {"nobody": None, "Motion": 2, "Munchi": 1, "Relapse": 3, "Confetti": 4}
got = dict(zip(NAMES, forks(NAMES.values())))
sha = lambda n: hashlib.sha256(b"".join(got[n][0])).hexdigest()[:16]            # noqa: E731
if sys.argv[1:] == ["pin"]:
    print({n: sha(n) for n in SAME})
    sys.exit()
check("the delay's FILTER is on, and no crash", obj and uc.mem_read(obj[-1] + 0x21C, 1)[0] == 1 and not any(c for _, c in got.values()),     # noqa: F405
      [c for _, c in got.values()])


def step4(n, a):
    """the largest 4th difference of FX 1's return from block a on, both sides, and its peak"""
    z = [K.bus_f(got[n][0], q).reshape(-1)[a * 128:] for q in (4, 5)]
    return max(float(np.abs(np.diff(x, 4)).max()) for x in z), max(float(np.abs(x).max()) for x in z)


base, loud = step4("nobody", 0)
check("the untouched delay is heard", loud > 0.03, loud)                        # noqa: F405
for n in ("Munchi", "Relapse", "Confetti"):                 # (its first echo comes after the end: nothing is due yet)
    d, p = step4(n, BACK)
    check(f"{n} -> Delay: the emptied delay is silent until its first echo (peak {p:.6f}, 2.10: 0.012; step {d:.6f}, 2.10: 0.0416)", d < 1e-5 and p < 1e-4, (d, p))    # noqa: F405
for n, want in SAME.items():
    check(f"{'a delay nobody touches' if n == 'nobody' else 'Motion there and back'}: 2.10's bytes", sha(n) == want, (sha(n), want))      # noqa: F405
K.finish_file("test_fxclick")
