"""MAC1 .. MAC4 (2.12) on the pads' FX 1 .. FX 4 sends: they move a send along its bar from where its fader stands, by the law of an LFO
and of a MOD SEQ. Whole firmware, noise at power-on.
1. test_sendabs.py itself, every check of it, with its MOD SEQ slots put on MAC1 and MAC1 at 100 % (its MOD SEQ's step: the top): the
   gain at each send's mix = the law, every block, on Sample, Slicer and Clip pads, FX 1 .. FX 4, from a fader at 0 and from one that is
   up, with LFO 2 / LFO 3 and LIVE REC slots beside it, Amounts of both signs, a fader moved under it, FX 3 / FX 4 alone; its outputs
   with no slot, with slots that cannot open a send, and without BBEXTRA.BIN = 2.6's to the bit; its cost ceilings. The one check
   turned round: such slots take none of the 32 states a MOD SEQ takes.
2. Moved: a fader at 0 and the macro at 0: the send is not mixed and costs what one without a slot costs; the macro leaves 0: it
   opens at the law, each block's place on the bar at most a quarter of what is left further; at 0 again: shut again."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

src = open("tests/fx/test_sendabs.py").read()


def put(old, new):
    global src
    assert src.count(old) == 1, old
    src = src.replace(old, new)


put('SEQ = "seq1g0" ', 'SEQ = "mod5" ')
put("    return x.encode()\n\n\nclass Rig", """    if mods:
        assert x.count('eqbypass="0"/>') == 1
        x = x.replace('eqbypass="0"/>', 'eqbypass="0" macro1="1000"/>')
    return x.encode()


class Rig""")
put('def check(label, cond, detail=""):\n    global fails\n', '''def check(label, cond, detail=""):
    global fails
    if label.startswith("25 SEQ slots"):
        label, cond = "25 slots on MAC1 on sends: no MOD SEQ state taken", "(0 in use, 0 in J3_SEQX)" in label
''')
put("sys.exit(1 if fails else 0)", "")
ns = {"__name__": "test_sendabs", "__file__": __file__}
exec(compile(src, "test_sendabs.py (on MAC1)", "exec"), ns)

# ---- 2. moved
from macrig import *  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_S0  # noqa: E402

fails.extend(["test_sendabs.py on MAC1"] * bool(ns["fails"]))
u = Mac()
if not u.here:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    done()
place = lambda g: 0.0 if g <= 0 else 1000 * (1 + np.log10(g) / 2)          # a gain -> its place on the bar
import numpy as np  # noqa: E402


def moved(send, slot):
    x = u.project({0: (0, {"loopmode": 1, "loopmodes": 1, "samtrigtype": 1, "fx1send": 0, "fx2send": 0}, [(send, "mod7", 0, 1000)] if slot else [], 1)})
    u.load(x)
    u.steps(30)
    u.note(0)
    u.steps(4)
    # what the send is given in a block: FX 1's and FX 2's at stock's mix (bank 2's fxs_open12 opens them), FX 3's at fxs_mod34's return
    got, opened = [], []
    names = ("fxs_open12", "fxs_mod34", "mac_y", "lfo_gain")
    for n in names:
        u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, n: opened.append(n), n, begin=u.sym[n] & ~1, end=u.sym[n] & ~1)
    out = u.sym["lfo_gain"] & ~1
    ends = []

    def ret(uc, a, sz, _):
        if ends and a == ends[-1]:
            ends.pop()
            got.append(uc.reg_read(UC_ARM_REG_S0))
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, _: ends.append(uc.reg_read(UC_ARM_REG_LR) & ~1) or
                  uc.hook_add(UC_HOOK_CODE, ret, begin=ends[-1], end=ends[-1]) if ends[-1:] != [uc.reg_read(UC_ARM_REG_LR) & ~1] else None, begin=out, end=out)
    u.uc.ctl_flush_tb()

    def run(n):
        g = []
        for _ in range(n):
            got.clear()
            u.steps(1)
            g.append(struct.unpack("<f", struct.pack("<I", got[0]))[0] if got else 0.0)
        return g
    rest = (u.blocks(20), sorted(set(opened)))
    if not slot:
        return rest
    u.mac(2, 1000)
    up = run(45)
    u.mac(2, 0)
    down = run(45)
    opened.clear()
    u.blocks(20)
    return rest, up, down, sorted(set(opened))


NEAR = 1.0                                                                  # per mille of the bar: the sends' own curve (2.6's) is within 0.7 of the law
got = par(moved, [(s, k) for s in ("fx1send", "fx2send", "fx3send", "fx4send") for k in (1, 0)])
for i, s in enumerate(("FX 1", "FX 2", "FX 3", "FX 4")):
    (rest, up, down, shut), none = got[2 * i], got[2 * i + 1]
    check(f"{s}, fader and macro at 0: not one instruction of the send's, the sound as without the slot", rest == none and not rest[1], (rest, none))
    p = [float(place(g)) for g in up]
    q = [float(place(g)) for g in down]
    first = next((k for k, v in enumerate(p) if v), 99)
    check("...the macro to 100 %: it opens within 3 frames, at the law of where the macro is, a quarter of what is left a block at most, up to the top",
          first <= 3 and up[-1] == 1.0 and p == sorted(p) and all((1000 - b) >= (1000 - a) * 0.75 - NEAR for a, b in zip(p[first:], p[first + 1:])) and p[first] <= 250 + NEAR,
          [round(v) for v in p])
    check("...down to 0: the same way, then shut: nothing of it runs", q == sorted(q, reverse=True) and down[-1] == 0.0 and not shut and
          all(b >= a * 0.75 - NEAR for a, b in zip(q[2:], q[3:])), ([round(v) for v in q], shut))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
