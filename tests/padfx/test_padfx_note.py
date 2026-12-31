"""A note's own VEL, KEY, LFO 1 and ENV on a pad's filter and delay settings (padfx.c pdfx_note): the sound part calls it for a pad
once the block's notes have started, before it reads the pad's numbers; here the test does, as each block ends. Whole firmware,
noise at power-on, FZ + DN; Sample, Clip, Slicer and Granular pads.
- a loud, high hit after a soft, low one: its own from its first block (without the call: the old note's, for that block); of two
  held notes the newest one's;
- a pad with no such slot: nothing done; a pad whose part changed since the tick, or whose slots were never bound: left to it;
- what it costs."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from padfxrig import *

CLK = 0x24037038
AT = {"pfcutoff": 900, "pfres": 500, "pdsend": 0, "pfilter": 2, "polymode": 2, "lforate": 900, "lfoamount": 1000, "attack": 0, "samtrigtype": 1}
SLOTS = [("pfcutoff", "velocity", 0, 1000), ("pfres", "key", 0, 1000), ("pdsend", "env1", 0, 1000), ("pdfeedback", "lfo1", 0, 1000),
         ("pfilter", "velocity", 0, 1000)]
KIND = ("Sample", "Clip", "Slicer", "Granular")
BASE_AT, PAR = 4 * N_SET, 4 * N_SET + 8 * N_SET + 4 * 8          # struct pf_pad: val, base, lat, par, mail, nmail, need
NEED = PAR + 0x34 * N_SET + 12 * 8 + 1
u = Unit()
S = u.s
u.load(u.project({**{p: (p, AT, SLOTS, 0) for p in range(4)},
                  4: (0, {"pfcutoff": 500, "lfo2rate": 13}, [(n, "lfo2", 0, 500) for n in XML], 1)}))


def note(p):
    """what the sound part does before it reads pad p's numbers -> them"""
    assert S.call(u.sym["pdfx_note"] | 1, CLK, u.pf(), p, on="audio")[0], S.b.crashes
    return u.vals(p)


def block():
    assert S.audio_block(), S.b.crashes


def hit(p, n, v): S.pad_msg(0x42 if v else 0x43, p >> 2, p & 3, n, v)


def source(p, k):
    return u.rf(u.r32(u.pad(p) + PAR + 0x34 * k + 8) + 4)


for p, name in enumerate(KIND):
    hit(p, 48, 20)
    block()
    soft = note(p)
    for _ in range(20):
        block()
    hit(p, 48, 0)
    for _ in range(4):
        block()
    left = note(p)
    hit(p, 72, 100)
    block()
    loud = note(p)
    env, lfo = source(p, SEND), source(p, FB)
    block()
    after = u.vals(p)                           # (the next block's tick)
    check(f"{name}: a loud, high hit after a soft, low one: its own VEL and KEY from its first block",
          soft[CUT] == left[CUT] < 0.2 and loud[CUT] == 0.9 and soft[RES] == left[RES] < 0.5 < loud[RES] and (soft[FILT], loud[FILT]) == (0, 2) and
          after[:4] == loud[:4], (soft, left, loud, after))
    check("...its own ENV and LFO 1", env > 0 and loud[SEND] == round(min(env, 1), 3) and loud[FB] == round(min(max(0.4 + lfo, 0), 1), 3), (env, lfo, loud))
    for n, v in ((60, 110), (64, 30)):          # held together
        hit(p, n, v)
        block()
        last = note(p)
        block()
    want = 0.9 + (30 - 100) / 100
    check("...two notes held: the newest one's", abs(last[CUT] - want) < 0.02 and u.val(p, CUT) == last[CUT], (last, u.vals(p), want))

base = u.pad(4) + BASE_AT + 4                        # its Cutoff's own number, changed under it: heard if it is summed
old = u.vals(4)
u.uc.mem_write(base, struct.pack("<f", 0.0))
n = u.cost("pdfx_note", CLK, u.pf(), 4)
check("a pad with no such slot (LFO 2 on all nine): nothing done, 10 instructions at most", u.vals(4) == old and n <= 10, (u.vals(4), old, n))
u.uc.mem_write(base, struct.pack("<f", 0.5))
check("...a pad that never had one, the same", note(9) == heard(DEF), u.vals(9))

at = u.pad(0) + NEED
need, old = u.r8(at), u.vals(0)
u.uc.mem_write(u.pad(0) + BASE_AT + 4, struct.pack("<f", 0.0))
u.uc.mem_write(at, bytes([need ^ 0x80]))
check("a pad whose part is not the one its sources are of: left to the next tick", need & 0x7F and note(0) == old, (hex(need), u.vals(0), old))
block()
check("...which reads the part it has now", u.r8(at) == need and note(0)[CUT] < 0.1, (hex(u.r8(at)), hex(need), u.vals(0)))
n = [u.cost("pdfx_note", CLK, u.pf(), p) for p in (0, 1)]
print("   five slots, instructions: Sample", n[0], " Clip", n[1])
check("five slots: 380 instructions at most", max(n) <= 380, n)
check("no crash, no wild read", not S.b.crashes and not S.b.wild, (S.b.crashes, S.b.wild[:3]))
done()
