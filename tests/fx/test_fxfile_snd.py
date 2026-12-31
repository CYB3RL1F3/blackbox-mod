"""CYBER2.11, an FX file loaded while a note plays into the four FX (fxfile.c): the whole firmware (cliprig.py: noise in RAM,
FZ + DN), a sine on a pad, the FX on Out 2 and the pad on Out 1, the eight buses block by block.
  dry     Out 1 bit for bit as with no load, in the load and after it
  knobs   the file is the same as its settings turned by hand in that block, bit for bit on every bus: so it clicks, fades and rings
          as the knobs do, and no more. Every FX, a Type change of FX 1 and of FX 2, the OUT page's settings, a MOD slot
  same    a file whose settings are the FX's own: nothing changes at all
  UNDO    the same as the knobs turned back; a MOD slot of the file is gone from the engine too, and Cutoff at the setting shown (stock's
          delay leaves it where the slot had it, until Cutoff is sent again)
  tails   the FX play on through a load that keeps their Type (never silent)
Not here: what is loaded (test_fxfile.py). What the knobs themselves do to the sound is 2.10's: the return from Munchi, Relapse or
Confetti to Delay has a click there, by hand as by a file."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import re
import struct

import numpy as np

import cliprig as K
from clipgrprig import *  # noqa: F401,F403

if "fx_undo" not in K.e.sym:
    print("FAIL this build loads no FX file (fx_undo)")
    sys.exit(1)
MIDI = 0x24002E88                                           # the MIDI input's ring
FX, ROW, XML = 4, (0, 1, 3, 4), ("delay", "reverb", "null", "null")
AT, CC, BACK, N, LONGER = 12, 20, 34, 64, 104              # blocks after the fork: the load, a CC, the UNDO, the end (of an UNDO's run)
s.card.files.update({"a.wav": K.sine(LONG, 150)})          # noqa: F405


def sine_pad(x):
    x = K.cellsub(x, (0, 0), lambda c: K.setp(re.sub(r"<modsource [^>]*/>\s*", "", c), outputbus=0, fx1send=600, fx2send=600, res=0,
                                              dualfilcutoff=0, envattack=0, envsus=1000, envrel=0, samtrigtype=0, gaindb=-6000, loopmode=1,
                                              samlen=LONG, loopend=LONG))      # noqa: F405
    return x.replace("s.wav", "a.wav", 1).encode()


def knob(k, i, v):
    uc.mem_write(SCR + 0x800, struct.pack("<IHH", TAG_REF, 0x300 | ROW[k] << 4, 0))                   # noqa: F405
    tcall(SET_PARAM, fwrig.APP, SCR + 0x800, i, v)                                                    # noqa: F405


def slot(k, dest, n, src, amount):
    """a MOD slot as the MOD page sets it: the FX's own, then the engine's"""
    uc.mem_write(SCR + 0x7C0, struct.pack("<iHHh", amount, src, dest, n))                             # noqa: F405
    tcall(0x08094A98, fwrig.APP + 0x2FC0 + 0x18 * ROW[k], SCR + 0x7C0)                                # noqa: F405
    tcall(0x0804C6D4, ENG, 0x30000 | ROW[k] << 8, dest, n, src, amount, 0)                            # noqa: F405


def by_hand(moves):
    for m in moves:
        (slot if len(m) == 5 else knob)(*m)


def midi(*d):
    """these bytes at the MIDI input"""
    k = w32(MIDI + 0x204)                                                                             # noqa: F405
    for i, b in enumerate(d):
        uc.mem_write(MIDI + (k + i & 0x1FF), bytes([b]))                                              # noqa: F405
    uc.mem_write(MIDI + 0x204, struct.pack("<I", k + len(d)))                                         # noqa: F405


def run(file=None, undo=False, hand=(), back=(), n=N):
    """n blocks from here: a file (FX, its text) asked for at AT, its UNDO at BACK; or knobs turned, and turned back"""
    ROWS.clear()                                                                                      # noqa: F405
    got = None
    while len(ROWS) < n:                                                                              # noqa: F405
        k = len(ROWS)                                                                                 # noqa: F405
        if file and k == AT:
            s.card.files["x.fx"] = file[1]
            r = tcall(sym("sl_load"), FX, 0x200 | file[0], K._str(0x900, "0:\\FX\\x.fx"))              # noqa: F405
            assert r == WAIT, r                                                                       # noqa: F405
        if hand and k == AT + 1:                           # (the file is in one block after it was asked for)
            by_hand(hand)
        if k == CC:                                        # CC 21 on channel 4, full: for the MOD slot's case
            midi(0xB3, 21, 127)
        if undo and k == BACK:
            assert tcall(sym("fx_undo"), file[0]) == 1                                                # noqa: F405
        if back and k == BACK:
            by_hand(back)
        step()                                                                                        # noqa: F405
        got = got or (K.result() if file and k >= AT else None)
    return list(ROWS), got and got["status"], list(s.b.crashes)                                       # noqa: F405


def forks(jobs):
    """each of these runs in a child of this process, from the state here, four at a time -> what they returned"""
    out = []
    for i in range(0, len(jobs), 4):
        pipes = []
        for kw in jobs[i:i + 4]:
            r, w = os.pipe()
            p = os.fork()
            if not p:
                os.close(r)
                try:
                    d = run(**kw)
                except BaseException as x:  # noqa: BLE001
                    d = ("DIED", repr(x))
                with os.fdopen(w, "wb") as f:
                    f.write(pickle.dumps(d))
                os._exit(0)
            os.close(w)
            pipes.append((p, r))
        for p, r in pipes:
            with os.fdopen(r, "rb") as f:
                out.append(pickle.loads(f.read()))
            os.waitpid(p, 0)
    return out


import pickle  # noqa: E402
load(sine_pad(project(BOOTED, [], 0x20, cc=False).decode()))                                          # noqa: F405
s.settle(20)                                                                                          # noqa: F405
for k_ in range(4):
    knob(k_, 0x148, 1), knob(k_, 0x149, 0)                 # each FX to Out 2, at 0 dB
knob(0, 0x33, 1)                                           # a short Delay: its first echo comes back in a run
tcall(sym("fx34_send_set"), 0, 0, 500), tcall(sym("fx34_send_set"), 0, 1, 500)                        # noqa: F405
step(10), note((0, 0)), step(220)                                                                     # noqa: F405


def text(k, mods="", **p):
    p = {**dict(fxoutdest=1, fxoutlevel=0), **({"delaymustime": 1} if k == 0 else {}), **p}
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<document><session version="2"><cell row="%d" layer="3" type="%s"><params %s/>%s</cell>'
            '</session></document>' % (ROW[k], XML[k], " ".join(f'{a}="{b}"' for a, b in p.items()), mods)).encode()


CUTOFF = K.store_dump(fwrig.APP + 0x2FC0)[1][0x0E]
CASES = [  # name, the FX, its file, the same by hand, back by hand
    ("FX 1: Feedback, Cutoff", 0, dict(feedback=700, cutoff=500), [(0, 0x38, 700), (0, 0x0E, 500)], None),
    ("FX 1: Level, Low Cut", 0, dict(fxoutlevel=6000, fxoutlowcut=4), [(0, 0x149, 6000), (0, 0x14A, 4)], None),
    ("FX 1: Output to Out 1", 0, dict(fxoutdest=0), [(0, 0x148, 0)], None),
    ("FX 1: Delay to Munchi", 0, dict(fx1algo=1), [(0, 0x197, 1)], [(0, 0x197, 0)]),
    ("FX 1: Delay to Motion", 0, dict(fx1algo=2), [(0, 0x197, 2)], None),
    ("FX 2: Decay, Damping", 1, dict(decay=900, damping=100), [(1, 0x37, 900), (1, 0x3A, 100)], None),
    ("FX 2: Plate to Room", 1, dict(fx2algo=1), [(1, 0x198, 1)], [(1, 0x198, 0)]),
    ("FX 3: Bits", 2, dict(fx3bits=5), [(2, 0x166, 5)], None),
    ("FX 4: Rate, Depth", 3, dict(fx4rate=50, fx4depth=900), [(3, 0x16A, 50), (3, 0x16B, 900)], None),
    ("FX 1: a CC on Cutoff", 0, dict(mods='<modsource dest="cutoff" src="midicc" slot="0" amount="900" mchan="3" ccnum="21"/>'),
     [(0, 0x0E, 0, 0x8000 | 3 << 7 | 21, 900)], [(0, 0x0E, 0, 0, 0), (0, 0x0E, CUTOFF)]),
]
jobs = [dict(n=LONGER), {}] + [dict(file=(k, text(k))) for k in range(4)]
for _, k, p, hand, back in CASES:
    f = (k, text(k, **p))
    jobs += [dict(file=f), dict(hand=hand)] + ([dict(file=f, undo=True, n=LONGER), dict(hand=hand, back=back, n=LONGER)] if back else [])
res = forks(jobs)
died = [r for r in res if r[0] == "DIED" or r[2]]
check("every run ends, no crash", not died, died[:2])                                                 # noqa: F405
if died:
    K.finish_file("test_fxfile_snd.py")


def bus(r, q):
    return K.bus_f(r[0], q).reshape(-1).astype(np.float64)


def same(a, b, q=range(8)):
    """the same on these buses, as far as the shorter of the two goes"""
    n = 128 * min(len(a[0]), len(b[0]))
    return all(np.array_equal(bus(a, i)[:n], bus(b, i)[:n]) for i in q)


ref, res = res[0], res[1:]
peak = [float(np.abs(bus(ref, q)).max()) for q in range(8)]
check("(the note is on Out 1, the FX on Out 2; the same run twice is the same)", min(peak[2:6]) > 0.02 and same(ref, res[0]), peak)   # noqa: F405
own, res = res[1:5], res[5:]
check("a file with the settings the FX has: nothing changes on any bus", all(r[1] == OK and same(r, ref) for r in own),               # noqa: F405
      [(r[1], same(r, ref)) for r in own])
dry, hands, undone, tails, heard = [], [], [], [], []
for name, k, p, hand, back in CASES:
    f, h, res = res[0], res[1], res[2:]
    if f[1] != OK or not (same(f, ref, (2, 3)) or "Out 1" in name):                                   # noqa: F405
        dry.append((name, f[1]))
    if not same(f, h):
        hands.append((name, [q for q in range(8) if not same(f, h, (q,))]))
    if same(f, ref):
        heard.append(name)
    wet = np.abs(bus(f, 4)).reshape(-1, 128).max(axis=1)[AT:]
    if wet.min() < 0.2 * peak[4]:
        tails.append((name, round(float(wet.min()), 4)))
    if back:
        u, b, res = res[0], res[1], res[2:]
        late = np.abs(bus(u, 4) - bus(ref, 4))[-12 * 128:].max(), np.abs(bus(u, 4))[(BACK + 2) * 128:].reshape(-1, 128).max(axis=1)
        if not same(u, b) or not same(u, ref, (2, 3)) or late[1][-12:].min() < 0.2 * peak[4]:
            undone.append((name, same(u, b), same(u, ref, (2, 3)), float(late[0]), float(late[1][-12:].min())))
check("Out 1 bit for bit as with no load, whatever is loaded (but the FX sent to Out 1)", not dry, dry)                              # noqa: F405
check("(each file is heard)", not heard, heard)                                                       # noqa: F405
check("each file = its settings turned by hand, bit for bit on every bus", not hands, hands)          # noqa: F405
check("UNDO of a Type change = the knob turned back, bit for bit; of a CC slot (its CC at 127): the slot taken away and the knob's "
      "setting sent again", not undone, undone)                                                       # noqa: F405
check("the FX are never silent in a load", not tails, tails)                                          # noqa: F405
K.finish_file("test_fxfile_snd.py")
