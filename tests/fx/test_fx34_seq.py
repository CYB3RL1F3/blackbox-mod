"""MOD SEQ on the knobs of FX 3 and FX 4 (2.13; seqsrc.c seqsrc_fx_value, fx34.c mods): the whole firmware
(scrdestrig.py), noise at power-on. Before 2.13 the slot could be picked and moved nothing. What is checked is what the
effect is given in every block: its four knobs.
  numbers   each of the eight knobs is its setting + its range x Amount x the step, held inside its range; no sequence:
            the setting
  glide     the slot's Glide: a straight line, as long as it says
  together  two MOD SEQs, a macro and a negative Amount on one knob: the sum
  life      a slot taken off, given another source, saved and loaded again, another project
  needle    the knob's page: the grey needle where the effect plays it, as a macro's
  unused    without such a slot none of its code runs
(The sound, beside a script with the same values: tests/scripts/test_script_dest_fx.py.)
    test_fx34_seq.py [scene ..]"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import math
import struct

import page2rig
from scrdestrig import APP, FX3, FX4, FX_CELL, MOD_SEQ, NOTE, UC_HOOK_CODE, Glass, fxcell, par, run_scenes, scene
from unicorn.arm_const import UC_ARM_REG_R1

STEPS_A_GLIDE = 24000                                       # Glide 0.50 s, in samples
HALF_A_SECOND = 10 << 5                                     # .. in a MOD SEQ's code (stepmod.h)
GREY = 22                                                   # the grey needle's colour
FX_KNOB_SCREEN = 0x23
MAC1 = 0x13
# {knob: (effect, its place, lowest, highest, its setting here)}
KNOBS = {"fx3bits": (FX3, 0, 1, 16, 4), "fx3crush": (FX3, 1, 0, 1000, 200), "fx3drive": (FX3, 2, 0, 1000, 700),
         "fx3gain": (FX3, 3, -24000, 12000, -3000), "fx4rate": (FX4, 0, 0, 69, 30), "fx4depth": (FX4, 1, 0, 1000, 200),
         "fx4feedback": (FX4, 2, -950, 950, -100), "fx4delay": (FX4, 3, 0, 53, 36)}
STATES = page2rig.cvalue("J3_SEQSRC", "j3.h")


def watch_knobs():
    """u.given: the four knobs each effect was last given"""
    u.given = {}
    for row, name in ((FX3, "crusher_run"), (FX4, "flanger_run")):
        at = u.sym[name] & ~1

        def given(uc, *_, row=row):
            u.given[row] = struct.unpack("<4i", uc.mem_read(uc.reg_read(UC_ARM_REG_R1), 16))
        u.uc.hook_add(UC_HOOK_CODE, given, begin=at, end=at)
    u.uc.ctl_flush_tb()


def project():
    """a pad that sends to FX 3 and FX 4, whose knobs are at KNOBS' settings"""
    x = u.project({0: (0, {**NOTE, "envrel": 0}, [], 1)})
    for row in (FX3, FX4):
        settings = {name: knob[4] for name, knob in KNOBS.items() if knob[0] == row}
        x = fxcell(x, row, {"fx34s1": 900, **settings})     # (fx34s1: pad 1's send)
    return x


def step(sequence, value, number=[0]):
    """this sequence is on a new step, of this value; None: it does not play"""
    number[0] += 1
    u.sequence.pop(sequence, 0)
    if value is not None:
        u.sequence[sequence] = value | (number[0] & 0x7F) << 8


def played(name, blocks=2):
    """what the effect is given for this knob, some blocks from now"""
    u.blocks(blocks)
    row, place = KNOBS[name][:2]
    return u.given[row][place]


def right(name, moved):
    """.. and what it should be, moved by this part of its range"""
    _, _, low, high, setting = KNOBS[name]
    at = setting + (high - low) * moved
    return max(low, min(high, int(math.copysign(math.floor(abs(at) + 0.5), at))))


def in_use():
    """how many slots have a MOD SEQ state"""
    return bin(u.r32(u.j3() + STATES)).count("1")


# ---- the scenes
def numbers_of(name):
    out = []
    for amount in (700, -300):
        u.put(FX_CELL + KNOBS[name][0], name, MOD_SEQ | 1, amount, steps=4)
        for value in (127, 64, 1, 0, None, 100):
            step(1, value)
            out.append((amount, value, played(name), right(name, amount / 1000 * (value or 0) / 127)))
    return out


@scene
def numbers():
    got = dict(zip(KNOBS, par(numbers_of, [(name,) for name in KNOBS])))
    bad = {name: [g for g in rows if abs(g[2] - g[3]) > (name == "fx3gain")] for name, rows in got.items()}
    moved = all(len({g[2] for g in rows}) > 3 for rows in got.values())
    return [("each of the eight knobs: its setting + its range x Amount x the step, inside its range; no sequence: its "
             "setting", moved and not any(bad.values()), bad)]


def glide_of(name):
    step(1, 0)
    u.put(FX_CELL + KNOBS[name][0], name, MOD_SEQ | HALF_A_SECOND | 1, 700, steps=4)
    step(1, 127)
    blocks = STEPS_A_GLIDE // 128 + 4
    return [(played(name, 1), right(name, 0.7 * min(1.0, n * 128 / STEPS_A_GLIDE))) for n in range(1, blocks + 1)]


@scene
def glide():
    rows = par(glide_of, [("fx3crush",), ("fx4depth",)])
    return [("Glide 0.50 s: a straight line to the step, there after 0.50 s",
             all(abs(a - b) <= 1 for row in rows for a, b in row) and all(row[-1][0] == 900 for row in rows),
             [row[::40] for row in rows])]


def sum_of(name):
    cell = FX_CELL + KNOBS[name][0]
    u.put(cell, name, MOD_SEQ | 1, 500)
    u.put(cell, name, MOD_SEQ | 2, -300, slot=1)
    u.put(cell, name, u.source("mod5"), 200, slot=2)
    u.mac(0, 500)
    step(1, 100)
    step(2, 50)
    u.steps(40)
    return played(name), right(name, 0.5 * 100 / 127 - 0.3 * 50 / 127 + 0.2 * 0.5)


@scene
def together():
    got = par(sum_of, [("fx3crush",), ("fx4feedback",)])
    return [("two MOD SEQs and a macro on one knob: their sum", all(a == b for a, b in got), got)]


def ends(name):
    """a slot, then the same one without a source, then a slot that becomes a macro's"""
    cell, out = FX_CELL + KNOBS[name][0], [in_use()]
    step(1, 127)
    for code in (MOD_SEQ | 1, 0, MOD_SEQ | 1, u.source("mod5")):
        u.put(cell, name, code, 500, steps=4)
        out += [played(name), in_use()]
    return out


def loaded(name):
    """a slot saved with the project, the project loaded; then one without it"""
    x = project()
    u.put(FX_CELL + KNOBS[name][0], name, MOD_SEQ | HALF_A_SECOND | 1, 500, steps=4)
    kept = u.save()
    out = []
    for x in (kept, x, kept):
        u.load(x)
        step(1, 127)
        u.note(0)
        out.append(played(name, 200))
    return out


@scene
def life():
    out = []
    for name, off, on in zip(("fx3crush", "fx4depth"), par(ends, [("fx3crush",), ("fx4depth",)]),
                             par(loaded, [("fx3crush",), ("fx4depth",)])):
        out.append((f"{name}: a slot taken off, or given a macro: the setting again, no state left",
                    off == [0, 700, 1, 200, 0, 700, 1, 200, 0], off))
        out.append((f"{name}: saved and loaded, it moves the knob again; a project without it: the setting",
                    on == [700, 200, 700], on))
    return out


def needle_of(name):
    """the knob's page with the slot on MAC1 at 60 %, on a MOD SEQ at the same value, on its next step (0)"""
    row = KNOBS[name][0]
    u.uc.mem_write(APP + 0x28, struct.pack("<H", 0x300 + 0x10 * row))
    u.screen(FX_KNOB_SCREEN, 10)
    below_title = 20 * page2rig.W                           # (the title bar's CPU and RAM move)
    pictures = [u.pic()[below_title:]]
    u.put(FX_CELL + row, name, MAC1, 900)
    u.mac(0, 600)
    u.steps(40)
    pictures.append(u.pic()[below_title:])
    u.put(FX_CELL + row, name, MOD_SEQ | 1, 540)
    for value in (127, 0):
        step(1, value)
        u.steps(6)
        pictures.append(u.pic()[below_title:])
    none, macro, sequence, at_rest = pictures
    return macro == sequence != none, sequence.count(GREY) - none.count(GREY), at_rest == none


@scene
def needle():
    names = ("fx3crush", "fx3gain", "fx4rate", "fx4depth")
    got = dict(zip(names, par(needle_of, [(name,) for name in names])))
    return [("a knob's page: the grey needle where the effect plays it, the picture a macro's at the same value; none "
             "on a step of 0", all(same and grey > 2 and rest for same, grey, rest in got.values()), got)]


def runs_without():
    """how often the new code runs in 60 blocks and frames: no slot, a CC's, a macro's; then a MOD SEQ's"""
    at, ran = u.sym["seqsrc_fx_value"] & ~1, [0]
    u.uc.hook_add(UC_HOOK_CODE, lambda *_: ran.__setitem__(0, ran[0] + 1), begin=at, end=at)
    u.uc.ctl_flush_tb()
    out = []
    for code in (0, 0x8014, MAC1, MOD_SEQ | 1):
        u.put(FX_CELL + FX3, "fx3crush", code, 500, steps=4)
        ran[0] = 0
        u.blocks(60)
        out.append(ran[0])
    return out


@scene
def unused():
    got = par(runs_without, [()])[0] if "seqsrc_fx_value" in u.sym else None
    return [("no such slot (none, a CC, a macro): none of its code runs", got == [0, 0, 0, 60], got)]


if __name__ == "__main__":
    u = Glass()
    watch_knobs()
    u.load(project())
    u.note(0)
    u.steps(4)
    run_scenes()
