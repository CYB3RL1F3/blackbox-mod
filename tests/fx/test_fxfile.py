"""CYBER2.11, one FX saved / loaded as a .fx1 .. .fx4 file (fxfile.c, saveload.c), from the buttons' calls to the card and back:
the firmware booted, FatFs on an exFAT card in memory, the settings and the engine's messages the build's own (fxfilerig.py).
  file     every setting of the FX and its MOD slots (a CC with its channel and number, the bend, a MOD SEQ), by its name; none of the
           pads' sends that lie in FX 3 / FX 4's cells; what the FX was when SAVE was pressed, not when it was written
  load     each setting and slot back; the other three FX, the master EQ and the sends as they are at that moment; to the engine
           only what differs, the Type last, and nothing at all for a file that is already in
  undo     one per FX, once (no redo): settings and slots as they were at that LOAD, knobs turned after it lost; gone with a project
           load and with New
  memory   the state's block once, nothing more taken or left after 20 loads and saves
Not here: refused files, the card (test_fxfile_bad.py), the sound (test_fxfile_snd.py), the buttons (test_fxfile_ui.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import re
import time

from fxfilerig import *  # noqa: F403

rnd = random.Random(211)
PRESET = "\\Presets\\Boot\\preset.xml"
card = new_card({PRESET: BOOTED})
NAMES = ["Munchi", "Room", "Crusher", "Flanger"]


def mix(a, b):
    """the FX a, with b's sends"""
    return {i: b[0][i] if i in SENDS else v for i, v in a[0].items()}, a[1]


def scramble(delay, reverb):
    """every setting of the four on another value (the two Types as asked), a few slots"""
    for k in range(4):
        for i, v in knobs(k).items():
            _, lo, hi = par(i)
            turn(k, i, rnd.choice([x for x in (lo, hi, rnd.randint(lo, hi), rnd.randint(lo, hi)) if x != v] or [v]))
    turn(0, 0x197, delay), turn(1, 0x198, reverb)
    slot(0, 0x38, 0, 0x8000 | 3 << 7 | 21, rnd.randint(-1000, 1000))      # CC 21, channel 4
    slot(0, 0x38, 1, 0x19, rnd.randint(-1000, 1000))                      # the bend
    slot(1, 0x37, 0, 0x1C, rnd.randint(-1000, 1000))
    slot(2, 0x166, 0, 0x8000 | 74, rnd.randint(1, 1000))
    slot(3, 0x16A, 0, 0x8000 | 9 << 7 | 1, rnd.randint(1, 1000))


# ------------------------------------------------------------------------------------------------ the file
check("never used: no UNDO, nothing taken", not any(map(can, range(4))) and state() == 0)
first = all_now()
scramble(1, 1)                                            # Munchi, Room
A = all_now()
r = [fsave(k, NAMES[k]) for k in range(4)]
tree = card.tree()
files = {p: d for p, d in tree.items() if p.startswith("\\FX\\")}
check("the four saved in \\FX, each under its own ending", [x["status"] for x in r] == [OK] * 4 and [x["name"] for x in r]
      == [f"{n}.fx{k + 1}" for k, n in enumerate(NAMES)] and sorted(files) == sorted(f"\\FX\\{x['name']}" for x in r) and card.check(), (r, list(files)))
bad = []
for k in range(4):
    t = files[f"\\FX\\{NAMES[k]}.fx{k + 1}"].decode("utf-8-sig")
    got = dict(re.findall(r'([a-z0-9]+)="([^"]*)"', re.search(r"<params ([^>]*)>", t).group(1)))
    want = {par(i)[0]: str(v) for i, v in own(k)[0].items()}
    head = re.findall(r"<cell ([^>]*)>", t)
    if got != want or head != [f'row="{ROWS[k]}" layer="3" type="{TYPES[k]}"'] or t.count("<modsource ") != len(A[k][1]) or len(t) > 1500:
        bad.append((k + 1, set(want.items()) ^ set(got.items()), head, t.count("<modsource "), len(t)))
check("each holds one cell: every setting of its FX by its name, once, and its slots; no pad's send", not bad, bad)
check("a CC keeps its channel and number, the bend its name", 'mchan="3" ccnum="21"' in files["\\FX\\Munchi.fx1"].decode("utf-8-sig")
      and 'src="pitchbend"' in files["\\FX\\Munchi.fx1"].decode("utf-8-sig"), files["\\FX\\Munchi.fx1"][-400:])

# ------------------------------------------------------------------------------------------------ the load
scramble(3, 0)
B = all_now()
check("(every setting differs now)", all(sum(A[k][0][i] != B[k][0][i] for i in A[k][0]) > len(A[k][0]) * 0.7 for k in range(4)))
bad, was = [], B
uc.mem_write(APP + 0x8CC4, b"\0")                         # (clipfile.h APP_CHANGED)
for k in range(4):
    with Posts() as p:
        r = fload(k, f"\\FX\\{NAMES[k]}.fx{k + 1}")
    now = all_now()
    want = [mix(A[j], B[j]) if j == k else was[j] for j in range(5)]
    sent = [(i, v) for row, i, v in p.k if row == ROWS[k]]
    differ = {(i, v) for i, v in want[k][0].items() if was[k][0][i] != v}
    if r["status"] != OK or now != want or len(p.k) != len(sent) or set(sent) != differ or len(sent) != len(differ) or \
            (LISTS[k] and sent[-1][0] != LISTS[k]) or not p.m:
        bad.append((k + 1, r, now == want, set(sent) ^ differ, sent, len(p.m)))
    was = now
check("each loaded: its settings and slots are the file's, the other three, the master EQ and the pads' sends as they were; the engine "
      "gets what differs, once, the Type last", not bad, bad)
L = was
with Posts() as p:
    r = fload(0, "\\FX\\Munchi.fx1")
check("the same file again: no setting sent to the engine", r["status"] == OK and not p.k and all_now() == L, (r, p.k))
check("the unit knows the project has changed", e.r8(APP + 0x8CC4) == 1)

# ------------------------------------------------------------------------------------------------ UNDO
fload(0, "\\FX\\Munchi.fx1")                              # (two loads: the UNDO is of the last one, so nothing to see)
check("UNDO after two loads: what was there before the last one", undo(0) == 1 and all_now() == L)
scramble(4, 0)
C = all_now()
for k in range(4):
    fload(k, f"\\FX\\{NAMES[k]}.fx{k + 1}")
turn(1, 0x37, 123)
slot(2, 0x166, 0, 0x8000 | 5, 77)                         # knobs and slots after the load: lost with it
bad = []
for k in (2, 0, 3, 1):
    was = all_now()
    ok_ = can(k) and undo(k) == 1 and not can(k)
    want = [mix(C[j], was[j]) if j == k else was[j] for j in range(5)]
    if not ok_ or all_now() != want or undo(k) != 0 or all_now() != want:
        bad.append((k + 1, ok_, all_now() == want))
check("UNDO of one FX alone, in any order: as it was at its LOAD, the others untouched; a second press: nothing", not bad, bad)
turn(3, 0x16A, 5)
fload(3, "\\FX\\Flanger.fx4")
for i in sorted(SENDS)[:3]:
    turn(3, i, 654)
undo(3)
check("a send turned between the LOAD and its UNDO stays", all(knobs(3)[i] == 654 for i in sorted(SENDS)[:3]) and knobs(3)[0x16A] == 5)

# ---- the UNDO of another project
fload(0, "\\FX\\Munchi.fx1"), fload(2, "\\FX\\Crusher.fx3")
had = [can(k) for k in range(4)]
task(0x0809CB4C, APP)                         # New's end: the 16 sequences to the engine in one go
frame()
check("New: no UNDO left", had == [1, 0, 1, 0] and not any(map(can, range(4))), (had, [can(k) for k in range(4)]))
fload(1, "\\FX\\Room.fx2")
had = can(1)
request_project()
for _ in range(80):
    disk(), frame(), s.audio_block()
want = [({i: v for i, v in first[k][0].items() if i not in SENDS}, first[k][1]) for k in range(4)]
check("a project load: its own FX, no UNDO left", had and not any(map(can, range(4))) and [own(k) for k in range(4)] == want,
      (had, [can(k) for k in range(4)], [(k, set(own(k)[0].items()) ^ set(want[k][0].items()), own(k)[1], want[k][1]) for k in range(4)]))

MODSLOT = b'<modsource dest="fx4rate" src="midivol" slot="0" amount="400"/>'
with_slot = re.sub(rb'(<cell row="4"[^>]*layer="3"[^>]*>\s*<params[^>]*/>)', lambda m: m.group(1) + MODSLOT, BOOTED)
got = []
for x in (with_slot, BOOTED):
    card = new_card({PRESET: x})
    request_project()
    for _ in range(80):
        disk(), frame(), s.audio_block()
    got.append(slots(3))
check("a project with a slot on FX 4, then one without: it is gone (2.10 kept it: stock resets the first four FX cells only)",
      got == [[(0x16A, 0, 0x1C, 400)], []], got)

# ------------------------------------------------------------------------------------------------ the moment, the memory
turn(1, 0x37, 111)
assert save(FX, FXK | 1, "\\FX", "Moment", KEEP) == WAIT
turn(1, 0x37, 999)
r = finish()
check("a knob turned after SAVE was pressed is not in the file", r["status"] == OK and b'decay="111"' in card.tree()["\\FX\\Moment.fx2"],
      card.tree().get("\\FX\\Moment.fx2"))
mem0 = heap()
for n in range(20):
    fsave(n % 4, f"m{n % 4}", how=REPLACE), fload(n % 4, f"\\FX\\m{n % 4}.fx{n % 4 + 1}"), undo(n % 4)
check("20 saves, loads and UNDOs: no memory taken, the card whole", heap() == mem0 and card.check() and not card.bad, (mem0, heap()))
check("no crash, no wild access", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
print(f"\n{'%d FAIL' % len(FAILS) if FAILS else 'all pass'}  [{time.time() - T0:.0f} s]")
sys.exit(bool(FAILS))
