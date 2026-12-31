"""Tools > Main "Clips Order:" (2.8, gridorder.c, gridorder.h, master.c): the setting, power-on, without bank 2.

Real firmware runs for: the app's registration and global defaults, the Tools screen (its page builder, its list, a row
turned as the list tells the view, stock's set and settings save), stock's settings.tml writer and reader, the app's whole
start-up (countdown, mount, settings.tml asked for, the Pads opened) with the disk task beside it, a project load and save.
The card: test files in memory; "a slow card" is a disk task that does not get its turn for that long.
Checked: the row on Tools Main, after Monitoring, registered as its siblings are and saved in settings.tml as "clipsorder";
Top to bottom on a fresh card, from a settings.tml without the attribute and for any value but 0; a turn saves 0 / 1 as
the siblings do; Bottom survives a restart and a project load; a project holds nothing of it;
power-on: in both settings the first grid drawn is already in its final order, the Pads open in the same pass of the app
as before, the wait at most 50 ms once, never on the start-up screen; a card slower than that: the default until the
answer, then the order asked for; no card: the screens in the default's order;
without bank 2: stock's order, no row, nothing registered, no attribute saved, one in the file ignored.
The screens themselves: test_gridorder.py. NOT checked: real card timing (the unit).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct

from unicorn import UC_HOOK_CODE

import fwrig
from emu import Emu
from test_gridorder import APP, GORD_IDX, GRIDS, P_GORD, SCRATCH, SET, Unit, turn16

DISK = fwrig.DISK_OBJ
P_MON, P_LIVE, P_THEME = 0x16E, 0x1F0, 0x144
TOOLS, LST = 0x1FA58, 0x1FA58 + 0x218                   # the Tools view, its list widget (test_monmode.py)
L_COUNT, L_ROW, L_SEL, ROW, ROW_ID, ROW_VAL = 0x9868, 0x986C, 0x9884, 0x328, 0x40C, 0xE8 + 0x70
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + ("" if cond else f"  [{detail}]"), flush=True)
    fails += not cond


def rows(u):
    a = u.gui + LST
    return [(u.r16(a + i * ROW + ROW_ID), u.r32(a + i * ROW + ROW_VAL)) for i in range(u.r32(a + L_COUNT))]


def tools(u, tab=0):
    u.goto(0x2C)
    u.uc.mem_write(u.gui + TOOLS + 0xA5E0, bytes([tab]))
    u.goto(0x25)
    return rows(u)


def turn(u, pid, value):
    """the row of pid set to value as the list tells the view (test_monmode.py's turn)"""
    row = [r for r, _ in rows(u)].index(pid)
    for o in (L_ROW, L_SEL):
        u.uc.mem_write(u.gui + LST + o, struct.pack("<I", row))
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", 0x3C, 0, 0x080CFBA4, 0, 0, value, pid, 0))
    u.tcall(u.r32(u.r32(u.gui + TOOLS) + 0x30), u.gui + TOOLS, SCRATCH + 0x7C0)
    u.steps(5)
    return u.s.card.written.pop(b"settings.tml", None)


def reg(u, pid):
    rec = bytes(u.uc.mem_read(u.r32(0x2401F4FC) + 0x1C * pid, 0x1C))
    if not any(rec):
        return None
    _, typ, label, tab, k = struct.unpack_from("<HBxIII", rec)
    return typ, u.e.cstr(label), [u.e.cstr(u.r32(tab + 4 * i)) for i in range(k)], u.e.cstr(struct.unpack_from("<I", rec, 24)[0])


def read_settings(u, data):
    u.s.card.files["settings.tml"] = data
    u.uc.mem_write(SCRATCH + 0x300, b"settings.tml\0")
    assert u.s.call(0x08090DD4, DISK, SCRATCH + 0x300)[0]
    u.steps(4)


def pads(u):                                            # 1 = 1 at the top left, 0 = stock's, None = neither
    a, rs, cs = GRIDS["Pads"]
    r = [u.rect(a + i // 4 * rs + i % 4 * cs) for i in range(16)]
    st = [(1 + 64 * c, 1 + 55 * k, 63, 54) for k in range(4) for c in range(4)]
    return 0 if r == st else 1 if r == turn16(st) else None


sym = Emu(fwrig.IMAGE, "out/cave.elf").sym
check("gridorder.c links in bank 2", all(0x08100000 <= sym.get(n, 0) < 0x081C0000 for n in ("gord_change", "gord_row")))
if fails:
    print(f"{fails} failed")
    sys.exit(1)

# ---- the row and its save
u = Unit()
stock_ids = {int(v, 16) for v in open("research/stock_param_ids.txt").read().split() if v.startswith("0x")}
gord, live = reg(u, P_GORD), reg(u, P_LIVE)
check(f"id 0x196 is one stock never registers; registered as its siblings are ({gord})", P_GORD not in stock_ids and gord and
      gord[0] == live[0] and gord[1:] == ("Clips Order:", ["Bottom to top", "Top to bottom"], "clipsorder"), (gord, live))
used, cap = u.r16(SET + 0xA), u.r16(SET + 0xC)
check(f"a fresh card: 1 in the global store, last of its {used} entries (room for {cap}), the screens Top to bottom",
      u.s.setting(SET, P_GORD) == 1 and used <= cap and u.r16(u.r32(SET + 4) + 8 * GORD_IDX) == P_GORD and pads(u) == 1,
      (used, cap, pads(u)))
r = tools(u)
check("Tools Main: Theme, Monitoring, Clips Order (Top to bottom) at its end; the other tabs without it", [v for v, _ in r[-3:]] ==
      [P_THEME, P_MON, P_GORD] and r[-1][1] == 1 and all(P_GORD not in [v for v, _ in tools(u, t)] for t in (1, 2, 3)), r[-3:])
tools(u)
f0 = turn(u, P_GORD, 0)
check("turned to Bottom to top: the setting 0, the row 0, the screens in stock's order, settings.tml saved with "
      "clipsorder=\"0\"", u.s.setting(SET, P_GORD) == 0 and rows(u)[-1] == (P_GORD, 0) and pads(u) == 0 and f0 is not None and
      f0.count(b'clipsorder="0"') == 1, (u.s.setting(SET, P_GORD), rows(u)[-1], pads(u), f0 is not None))
ft = turn(u, P_THEME, 2)
turn(u, P_THEME, 0)
check("Theme turned the same way saves the same file, clipsorder as it is", ft is not None and b'theme="2"' in ft and
      b'clipsorder="0"' in ft)
x = u.load()                                            # a project loaded: the setting is not its
u.goto(2)
check("a project load (samples on 5 pads): still Bottom to top, setting and screens; the project's file has no clipsorder",
      u.s.setting(SET, P_GORD) == 0 and pads(u) == 0 and "clipsorder" not in x and
      b"clipsorder" not in u.s.save_project()[2], (u.s.setting(SET, P_GORD), pads(u)))
tools(u)
f1 = turn(u, P_GORD, 1)
check("turned back: clipsorder=\"1\" saved, the screens Top to bottom", f1 is not None and b'clipsorder="1"' in f1 and pads(u) == 1)
gone = f0.replace(b' clipsorder="0"', b"")
assert gone != f0
for what, data, want in (('clipsorder="0"', f0, 0), ("no attribute (a file from before 2.8)", gone, 1),
                         ('clipsorder="7"', f0.replace(b'clipsorder="0"', b'clipsorder="7"'), 1), ('"0" again', f0, 0),
                         ('clipsorder="-1"', f0.replace(b'clipsorder="0"', b'clipsorder="-1"'), 1)):
    read_settings(u, data)
    got = pads(u), tools(u)[-1]
    check(f"settings.tml read with {what}: {'Top to bottom' if want else 'Bottom to top'}, the screens and the row",
          got == (want, (P_GORD, want)), got)


# ---- power-on, the whole of it: the countdown, the mount, settings.tml, the Pads
def power_on(data, late=0, card=True, b2live=True):
    """-> (what each frame drew: (its number, the screen, the Pads' order), the passes of the app, ms waited, the unit). The
    disk task gets a turn before each GUI frame and in each of the GUI's waits, `late` turns of them passed over once
    settings.tml has been asked for"""
    v = Unit(b2live, {"settings.tml": data} if data else {}, settle=False)
    s, uc = v.s, v.uc
    if card:
        v.e.stub(0x08042C1C, value=1)                   # "the root opened" (FUN_08042c90's probe)
    asked, waits, drew, skipped, opened = [], [], [], [0], []
    hooks = {0x08090DD4: lambda: asked.append(s.steps), 0x0809EAEC: lambda: opened.append((s.steps, uc.reg_read(
             fwrig.UC_ARM_REG_R1))), 0x080AB5B8: lambda: drew.append((s.steps, v.screen(), pads(v)))}
    for a, fn in hooks.items():
        uc.hook_add(UC_HOOK_CODE, lambda uc_, a_, sz, d, fn=fn: fn(), begin=a, end=a)
    delay = v.e.stubs[fwrig.HAL_DELAY]

    def waited():
        if uc.reg_read(fwrig.UC_ARM_REG_LR) >> 20 == 0x081 and not s.skip_yield:
            waits.append(s.steps)                       # a wait bank 2 made (stock's own do not count)
        delay()
    v.e.stubs[fwrig.HAL_DELAY] = waited
    uc.ctl_flush_tb()

    def disk():
        if asked and skipped[0] < late:
            skipped[0] += 1
            return
        assert s.disk_step(), s.b.crashes

    for _ in range(170):
        assert s.audio_block(), s.b.crashes
        disk()
        r_ = s._resume("gui", 400_000_000)
        while r_ == "yield":
            assert s.audio_block(), s.b.crashes
            disk()
            r_ = s._resume("gui", 400_000_000)
        assert r_ == "done", s.b.crashes
        s.steps += 1
        if asked and s.steps > asked[0] + 40:
            break
    return drew, asked, opened, waits, v


for what, data, want in (("Bottom to top", f0, 0), ("Top to bottom", f1, 1), ("no attribute", gone, 1), ("no settings.tml", None, 1)):
    drew, asked, opened, waits, v = power_on(data)
    grid = [d for d in drew if d[1] == 2]
    first = opened[0] if opened else None
    check(f"power-on with {what}: every grid drawn from the first is {'Top to bottom' if want else 'Bottom to top'}; the Pads "
          "open and are drawn in the frame that asked for settings.tml", grid and {d[2] for d in grid} == {want} and
          len(asked) == 1 and first == (asked[0], 2) and grid[0][0] == asked[0] and v.s.setting(SET, P_GORD) == want,
          (grid[:3], asked, opened[:2]))
    check(f"... nothing turned on the start-up screen; it waited {len(waits)} time(s), in that frame only",
          {d[2] for d in drew if d[1] == 1} == {0} and 1 <= len(waits) <= 3 and set(waits) == {asked[0]}, (waits, asked))
drew, asked, opened, waits, v = power_on(f0, late=30)
grid = [d for d in drew if d[1] == 2]
order = [d[2] for d in grid]
check(f"a card slower than 50 ms (Bottom to top set): the wait ends ({len(waits)} waits of 1 ms, one frame), the Pads are drawn in "
      "the default's order, then in the order asked for once it is read", set(waits) == {asked[0]} and 5 <= len(waits) <= 50 and
      order[0] == 1 and order[-1] == 0 and order == sorted(order, reverse=True), (len(waits), order))
drew, asked, opened, waits, v = power_on(None, card=False)
shown = {d[1] for d in drew}
v.goto(2)
check("no card: no wait, the start-up screen stays; a grid opened then is Top to bottom", not asked and not waits and
      shown == {1} and pads(v) == 1, (asked, waits, shown, pads(v)))

# ---- without bank 2
drew, asked, opened, waits, v = power_on(f1, b2live=False)
check("no bank 2, clipsorder=\"1\" in the file: every grid in stock's order, no wait",
      {d[2] for d in drew} == {0} and not waits and any(d[1] == 2 for d in drew), ({d[2] for d in drew}, waits))
r = tools(v)
v.uc.mem_write(SCRATCH + 0x300, b"settings.tml\0")
v.s.call(0x08090CBC, DISK, SCRATCH + 0x300, SET)
v.steps(3)
fn = v.s.card.written.pop(b"settings.tml", None)
check("no bank 2: no row on Tools Main (Theme last), nothing registered on 0x196, no attribute saved", r[-1][0] == P_THEME and
      reg(v, P_GORD) is None and fn is not None and b"clipsorder" not in fn and b"midilivemode" in fn, (r[-1:], reg(v, P_GORD)))
check("no crash", not u.s.b.crashes and not v.s.b.crashes, (u.s.b.crashes[:2], v.s.b.crashes[:2]))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
