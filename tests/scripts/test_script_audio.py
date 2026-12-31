"""What a script hears (SCRIPT, 2.13; scr_sound.c, its hook in insert_dsp.c) in the whole firmware, scrrig.py.
  values    level, peak, points and samples against what the pad's own mix gives here, one block late; a quiet pad: 0
  parts     one channel, two, the pad's two parts in a block, each set of points: scr_tap on blocks made here
  sound     a script on a pad, on another one: the unit's whole output bit for bit as without, while inserts, inputs,
            filters and delays are switched
  marks     the pads' marks before a script, while it hears them, when it has gone
  cost      what hearing takes in a block, everything included; only what is asked for is worked out
    test_script_audio.py [scene ..]
NOT run: the unit's real time."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import statistics

import insgranrig
import numpy as np
from insgranrig import SET_N, ST_N, Snd
from scrrig import *  # noqa: F401,F403
from scrrig import (ALL, HAS_SCRIPT, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_HOOK_CODE, Scr, check, done, par)
from unicorn.arm_const import UC_ARM_REG_R3

NOTE = dict(samtrigtype=1, loopmode=1)
INSERT, INPUT = insgranrig.IDS[0], insgranrig.IDS[insgranrig.XML.index("insinput")]
PADS = {0: (0, dict(NOTE, pfilter=1, pfcutoff=600), [], 0),
        1: (0, dict(NOTE, pdtype=1, pdsend=600, pdtime=20, insinput=1), [], 1),
        2: (0, dict(NOTE, insfx=1, insinput=3), [], 2),
        3: (0, dict(NOTE, polymode=2, fx1send=400, fx2send=300), [], 3)}
WEIGHTED = """export default (audio, clock) => { const x = audio.%s; let s = 0;
  for (let i = 0; i < %d; i++) s = s * 1.01 + x[i]; return s }"""
SCRIPTS = {"level": "export default (audio, clock) => audio.level",
           "peak": "export default (audio, clock) => audio.peak",
           **{f"points {n}": WEIGHTED % (f"points({n})", n) for n in (8, 16, 32)},
           "samples": WEIGHTED % ("samples()", 128)}
SCENES = {}


def scene(f):
    SCENES[f.__name__] = f
    return f


class Heard(Scr, Snd):
    def watch(self):
        """self.mix {pad: its mix, one channel} of each block, as scr_tap is given it"""
        self.mix = {}

        def tap(uc, *a):
            n = uc.reg_read(UC_ARM_REG_R3)
            left, right = (uc.reg_read(r) for r in (UC_ARM_REG_R1, UC_ARM_REG_R2))
            channels = [np.frombuffer(bytes(uc.mem_read(at, 4 * n)), "<f4") for at in (left, right) if at]
            self.mix[(uc.reg_read(UC_ARM_REG_R0) - self.set_of(0)) // SET_N] = np.mean(channels, 0, dtype="f8")
        at = self.sym["scr_tap"] & ~1
        self.uc.hook_add(UC_HOOK_CODE, tap, begin=at, end=at)
        self.uc.ctl_flush_tb()

    def set_of(self, p):
        """insert.h's struct ins_set of pad p"""
        return self.bank + 8 + p * SET_N

    def marks(self, p):
        """the pad's marks: its state's type and fade, its set's type and model"""
        state = self.set_of(16) + p * ST_N
        return self.r8(state), self.r8(state + 3), self.r8(self.set_of(p)), self.r8(self.set_of(p) + 1)

    def told(self, p):
        return {k: self.value(n, p) for n, k in enumerate(SCRIPTS)}


# ---- the values
def weigh(x):
    s = 0.0
    for v in x:
        s = s * 1.01 + v
    return s


def highest(x, n):
    """the highest of each of n equal pieces"""
    return np.abs(x).reshape(n, -1).max(1)


def expected(*parts):
    """what SCRIPTS give for a block that the pad has sounded in these parts"""
    whole = np.sum(parts, 0)
    points = {f"points {n}": weigh(np.max([highest(x, n) for x in parts], 0)) for n in (8, 16, 32)}
    return {"level": np.sqrt(sum(np.mean(x * x) for x in parts)), "peak": max(np.abs(x).max() for x in parts),
            "samples": weigh(whole), **points}


def off_by(got, want):
    return max(abs(got[k] - want[k]) / (abs(want[k]) + 1e-3) for k in want)


@scene
def values():
    for n, text in enumerate(SCRIPTS.values()):
        u.begin(n, text, [0, 3, ALL])
    u.watch()
    u.blocks(2)
    out = [("a pad that does not sound, or no pad (an FX, a macro): zeros",
            not any(u.told(0).values()) and not any(u.told(ALL).values()), (u.told(0), u.told(ALL)))]
    u.note(0)
    u.note(3)
    u.blocks(3)
    worst, loud, before = 0, 0, dict(u.mix)
    for _ in range(100):
        u.mix.clear()
        u.blocks(1)
        for p in (0, 3):
            got = u.told(p)
            worst, loud = max(worst, off_by(got, expected(before[p]))), max(loud, got["level"])
        before = dict(u.mix)
    out.append(("level, peak, points(8, 16, 32) and samples: the pad's own mix, one block late",
                worst < 1e-4 and loud > 0.05, (worst, loud)))
    for p in (0, 3):
        u.note(p, on=0)
    u.blocks(400)
    out.append(("the pads have ended: zeros again", not any(u.told(3).values()) and u.told(0)["level"] < 1e-4,
                (u.told(0), u.told(3))))
    return out


@scene
def parts():
    pad = 5
    for n, text in enumerate(SCRIPTS.values()):
        u.begin(n, text, [pad])
    u.blocks(2)
    rnd, at = np.random.default_rng(5), u.room(3 * 128 * 4)
    a, b, c = (rnd.uniform(-0.8, 0.8, 128).astype("<f4") for _ in range(3))
    for i, x in enumerate((a, b, c)):
        u.uc.mem_write(at + 128 * 4 * i, x.tobytes())
    left, right, other = at, at + 128 * 4, at + 256 * 4

    def give(*blocks):
        for channels in blocks:
            assert u.s.call(u.sym["scr_tap"] | 1, u.set_of(pad), *channels, 128, on="audio")[0]
        u.blocks(1)
        return u.told(pad)
    a, two, c = a.astype("f8"), (a.astype("f8") + b) / 2, c.astype("f8")
    out = []
    for label, blocks, want in (("one channel: as it is", [(left, 0)], expected(a)),
                                ("two: halved together", [(left, right)], expected(two)),
                                ("the pad's two parts in a block: energies and samples together, the higher peak",
                                 [(left, right), (other, 0)], expected(two, c))):
        got = give(*blocks)
        out.append((label, off_by(got, want) < 1e-5, (got, want)))
    got = give()
    out.append(("... and nothing of them a block later", not any(got.values()), got))
    return out


# ---- the sound
def edit(pad, setting, value):
    return lambda: u.msg(0x6E, pad, setting, value, steps=0)


EDITS = {15: edit(2, INSERT, 0), 25: edit(2, INPUT, 0), 35: edit(2, INSERT, 2), 45: edit(1, INPUT, 3),
         55: edit(0, INSERT, 4), 65: edit(0, INSERT, 0), 75: edit(1, INPUT, 0), 85: edit(2, INPUT, 1),
         95: lambda: u.note(0), 100: lambda: u.note(2, on=0), 105: lambda: u.note(3, 67)}


def play(pads, blocks=130):
    """scripts on these pads -> the unit's whole output, a digest a block; the loudest of what the scripts have read"""
    if pads:
        u.begin(0, SCRIPTS["level"], pads)
        u.begin(1, SCRIPTS["samples"], pads)
    u.line = 0.2
    for p in PADS:
        u.note(p)
    out, loudest = [], dict.fromkeys(pads, 0)
    for b in range(blocks):
        EDITS.get(b, lambda: 0)()
        assert u.s.step(), u.s.b.crashes
        out.append(hashlib.sha256(u.s.out()).hexdigest())
        loudest = {p: max(loudest[p], u.value(0, p)) for p in pads}
    return out, loudest


@scene
def sound():
    plain, *heard = par(play, [([],), ([0, 1, 2, 3],), ([3],), ([1, 2],)])
    assert len(set(plain[0])) == len(plain[0])
    out = []
    for blocks, loudest in heard:
        differ = [i for i, (a, b) in enumerate(zip(plain[0], blocks)) if a != b]
        names = ", ".join(str(p + 1) for p in loudest)
        out.append((f"scripts on pad {names}: every block of the unit's output as without them",
                    not differ and min(loudest.values()) > 0.01, (differ, loudest)))
    return out


@scene
def marks():
    u.blocks(20)
    before = [u.marks(p) for p in PADS]
    u.begin(0, SCRIPTS["level"], list(PADS))
    u.blocks(20)
    during = [u.marks(p) for p in PADS]
    u.look_at_slots()
    u.blocks(20)
    after = [u.marks(p) for p in PADS]
    return [("while a script hears them: a buffer of their own, SCR_FADE",
             all(m[0] & 0x80 and m[1] & 4 for m in during), during),
            ("... the other marks as they were",
             [m[1] & ~4 for m in during] == [m[1] for m in before], (before, during)),
            ("... and none left when it has gone", after == before, (before, after))]


# ---- what it costs
def block_cost(name):
    """-> the audio task's instructions in a block, scr_tap's; four pads sound, script `name` hears the first"""
    if name:
        u.begin(0, SCRIPTS[name], [0])
    for p in PADS:
        u.note(p)
    u.blocks(12)
    u.count("scr_tap")
    whole = []
    for _ in range(31):
        u.n = 0
        u.blocks(1)
        whole.append(u.n)
    return whole, statistics.median(u.fn["scr_tap"] or [0])


@scene
def cost():
    names = list(SCRIPTS)
    without, *costs = par(block_cost, [(None,)] + [(k,) for k in names])
    more = {k: statistics.median(a - b for a, b in zip(whole, without[0])) for k, (whole, _) in zip(names, costs)}
    tap = {k: n for k, (_, n) in zip(names, costs)}
    most = {"level": 1400, "peak": 1600, "points 8": 2400, "points 16": 3200, "points 32": 4900, "samples": 12000}
    return [("what hearing a pad takes in a block, everything included",
             all(0 < more[k] <= most[k] for k in names), (more, tap)),
            ("only what is asked for is worked out", tap["level"] <= 440 and tap["peak"] <= 620 and
             max(tap.values()) <= 1300, tap)]


def run(name):
    return [(label, bool(ok), str(detail)[:500]) for label, ok, detail in SCENES[name]()]


if __name__ == "__main__":
    u = Heard(pfx=False)                                    # (Snd lets the pads' sound run)
    if not (HAS_SCRIPT and u.has):
        check("the firmware has SCRIPT's engine", False, "scr_tap is not there")
        done()
    u.load(u.project(PADS))
    u.stop()
    for name in [k for k in SCENES if not sys.argv[1:] or k in sys.argv[1:]]:
        # (these two start copies of the unit themselves)
        for result in run(name) if name in ("sound", "cost") else par(run, [(name,)])[0]:
            check(*result)
    done()
