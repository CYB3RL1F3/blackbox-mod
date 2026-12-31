"""EXP1, EXP2, PUMP and LINR of a pad on a macro (2.13, macro.c source_value, seqsrc.c seqsrc_pad_shape), and a LIVE
REC take as what a macro goes to. The whole firmware, noise at power-on; the audio task flushes to zero, as on the unit.
Their rows: test_macro_src_ui.py; the takes themselves: test_macro_lrec.py.
- The four shapes of pads 1 .. 16, a shape and a pad at a time: the macro has the shape's value of the same block, at
  every block, at rest and moving; it is the shape pad 1 has had since 2.4, whoever triggers it.
- Three slots and the knob add up, held in 0 .. 1; a negative Amount ducks the knob.
- A pad that uses the same shape of the same pad at the same time: its sound is the same to the bit with the macro's
  slot there, without it, and once it is taken off; both follow the same value.
- The shapes' words, which the audio task writes too, are marked by the GUI inside a critical section only.
- src="mod4p6" is saved and loaded; the slot's own pad and shape after it.
- A take (its lane given by this test): while it plays the macro goes to Amount x its value, a quarter of the way a
  block, the knob left out, the other slots added; it stops or is muted: to the knob; its slot taken off: to the knob,
  and nothing of it runs any more.
- One slot: under 150 instructions a block more, at rest or moving."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import random

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

from macrig import *

PAD = {"loopmode": 1, "loopmodes": 1, "samtrigtype": 1, "midimode": 1, "polymode": 0}
EXP1, EXP2, PUMP, LINR = range(4)
ENGINE_SHAPES = 0xD604, 0xD668, 0xD6CC, 0xD730              # pad 1's four values, in the engine (duck.c)
# seqsrc.c struct dp_state, behind the LFOs' state: the shapes of pads 2 .. 16, 16 a shape
SHAPES_AT, SHAPES, SHAPE_BYTES, SHAPE_VALUE = 0x600, 24, 12, 4
STORE_SLOTS, SLOT_COUNT, SLOT_BYTES = 0x10, 0x14, 12        # of a record of settings (struct store)
ENTER_CRITICAL, EXIT_CRITICAL = 0x08087FD8, 0x08088024      # stock's
CLOSE = 1e-6


def as_float(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def held(value):
    return min(max(value, 0.0), 1.0)


def source(shape, pad):
    """its name in a project (duckpad.h)"""
    return f"mod{4 - shape}" + (f"p{pad + 1}" if pad else "")


def slot(macro, shape, pad, amount=1000, number=0):
    return f"macro{macro + 1}", source(shape, pad), number, amount


def shape_value(shape, pad):
    """pad 1's in the engine, the others' in bank 2's"""
    at = unit.eng() + ENGINE_SHAPES[shape] if pad == 0 else PAD_SHAPES + SHAPE_BYTES * (16 * shape + pad) + SHAPE_VALUE
    return unit.rf(at)


def project(settings, slots, pad_slots=None):
    text = unit.project({pad: (0, PAD, (pad_slots or {}).get(pad, []), pad & 3) for pad in range(16)})
    return fxcell(text, EQ, settings, slots) + " " * 40000


def set_slot_count(count):
    unit.uc.mem_write(row(EQ) + SLOT_COUNT, struct.pack("<H", count))


# ---- 4 shapes x 16 pads
def follow_shapes(first):
    """four (shape, pad) on the four macros, their pads hit, then two of them twice -> which, where a macro was not at
    its shape's value, how many values each had"""
    rnd = random.Random(first)
    pairs = [(shape, (first + 4 * shape) % 16) for shape in range(4)]
    unit.load(project({}, [slot(macro, shape, pad) for macro, (shape, pad) in enumerate(pairs)]))
    unit.steps(6)
    differ, seen = [], [set() for _ in pairs]
    hits = {3: [pad for _, pad in pairs]}
    for block in (95, 104):
        hits[block] = rnd.sample(hits[3], 2)
    for block in range(130):
        for pad in hits.get(block, []):
            unit.note(pad)
        unit.blocks(1)
        for macro, (shape, pad) in enumerate(pairs):
            value = shape_value(shape, pad)
            if unit.heard(macro) != value:
                differ.append((block, shape, pad, unit.heard(macro), value))
            seen[macro].add(value)
    return pairs, differ[:4], [len(values) for values in seen]


def check_shapes():
    pairs, differ, values = zip(*par(follow_shapes, [(first,) for first in range(16)], 3))
    count = len(set(sum(pairs, [])))
    check(f"EXP1 .. LINR of pads 1 .. 16 ({count} of 64): at every one of 130 blocks the macro is at that shape's "
          "value of the same block", count == 64 and not any(differ), [wrong for wrong in differ if wrong][:3])
    check("...and it moves: 40 values and more of each", min(sum(values, [])) >= 40, values)


def two_pads():
    """pads 1 and 9 hit together, a macro on each one's shape -> alike all along, the top"""
    out = []
    for shape in range(4):
        unit.load(project({}, [slot(0, shape, 0), slot(1, shape, 8)]))
        unit.steps(6)
        course = []
        for block in range(120):
            if block in (2, 50, 58):
                unit.note(0)
                unit.note(8)
            unit.blocks(1)
            course.append((unit.heard(0), unit.heard(1)))
        out.append((all(one == nine for one, nine in course), max(one for one, _ in course)))
    return out


def check_two_pads():
    alike = par(two_pads, [()])[0]
    check("pad 9's four shapes are pad 1's to the bit, the two hit together", alike == [(True, 1.0)] * 4, alike)


# ---- slots and the knob together
def together():
    """three macros with a knob and slots -> where one is not their sum, at rest, the lowest of the second, the highest
    of the third, the knobs after it"""
    settings = {"macro1": 300, "macro2": 800, "macro3": 900}
    unit.load(project(settings, [
        slot(0, EXP1, 5, 400, 0), slot(0, PUMP, 5, -200, 1), slot(0, LINR, 0, 100, 2),
        slot(1, EXP1, 5, -1000), slot(2, EXP2, 5, 700)]))
    unit.steps(8)
    wrong, rest = [], [round(unit.heard(macro), 4) for macro in range(3)]
    lowest, highest = 1.0, 0.0
    for block in range(150):
        if block in (2, 90):
            unit.note(5)
            unit.note(0)
        unit.blocks(1)
        exp1, exp2, pump, linr = (shape_value(*at) for at in ((EXP1, 5), (EXP2, 5), (PUMP, 5), (LINR, 0)))
        want = [0.3 + 0.4 * exp1 - 0.2 * pump + 0.1 * linr, 0.8 - exp1, 0.9 + 0.7 * exp2]
        got = [unit.heard(macro) for macro in range(3)]
        if any(abs(value - held(goal)) > CLOSE for value, goal in zip(got, want)):
            wrong.append((block, got, want))
        lowest, highest = min(lowest, got[1]), max(highest, got[2])
    return wrong[:3], rest, lowest, highest, unit.macs()


def check_together():
    wrong, *seen = par(together, [()])[0]
    check("three slots and the knob: their sum, 0 .. 1; at -100 % a hit takes a knob at 80 % to 0; the knobs stay",
          not wrong and seen == [[0.3, 0.8, 0.9], 0.0, 1.0, [300, 800, 900, 0]], (wrong, seen))


# ---- a pad on the same shape
def ducked(macro_on, off_at=None):
    """pad 1's Level on EXP1 of pad 6, a macro on it too, taken off at block `off_at` -> the sound, the shape's values,
    whether the macro is there at block 60, the gate"""
    slots = [slot(0, EXP1, 5)] if macro_on else []
    unit.load(project({}, slots, {0: [("gaindb", source(EXP1, 5), 0, -600)]}))
    unit.steps(6)
    sound, course = hashlib.sha256(), []
    hits = {2: 0, 10: 5, 44: 5, 80: 5}
    for block in range(120):
        if block in hits:
            unit.note(hits[block])
        if block == off_at:
            set_slot_count(0)
            unit.s.gui_frame()
        sound.update(unit.blocks(1).encode())
        course.append((unit.heard(0), shape_value(EXP1, 5)))
    return (sound.hexdigest()[:16], len({value for _, value in course})), course[60][0] == course[60][1], unit.gate()


def check_ducked():
    without, beside, taken_off = par(ducked, [(False,), (True,), (True, 50)])
    check("a pad ducked by EXP1 of pad 6 sounds the same to the bit with a macro on that shape too, and with its slot "
          "taken off on the way", without[0] == beside[0] == taken_off[0] and without[0][1] > 30,
          (without, beside, taken_off))
    check("...the macro follows it as long as its slot is there", beside[1] and beside[2] and not taken_off[2],
          (beside, taken_off))


def gui_writes():
    """the GUI's writes to the shapes' words -> how many, the last of vPortEnterCritical and vPortExitCritical before"""
    last, writes = [0], []

    def section(_uc, address, _size, _data):
        last[0] = address

    def written(*_):
        if unit.s.b.stage != "audio":
            writes.append(last[0])
    for function in (ENTER_CRITICAL, EXIT_CRITICAL):
        unit.uc.hook_add(UC_HOOK_CODE, section, begin=function, end=function)
    end = PAD_SHAPES + SHAPE_BYTES * 64
    unit.uc.hook_add(UC_HOOK_MEM_WRITE, written, begin=PAD_SHAPES - SHAPES, end=end)
    unit.uc.ctl_flush_tb()
    unit.load(project({}, [slot(0, EXP1, 5), slot(1, LINR, 15)]))
    unit.steps(6)
    return len(writes), set(writes)


def check_gui_writes():
    count, after = par(gui_writes, [()])[0]
    check("what the audio task writes too is marked by the GUI inside a critical section, never else",
          count >= 2 and after == {ENTER_CRITICAL}, (count, after))


# ---- the file
def there_and_back():
    """saved, another project, loaded again -> the slots in the file, the gate in between, the blocks out of 40 all
    three macros are at their sources, saved again to the same bytes"""
    unit.load(project({"macro2": 100}, [slot(0, EXP1, 0), slot(1, EXP1, 5, -300, 1), slot(3, LINR, 15, 500, 2)]))
    unit.steps(6)
    first = unit.s.save_project()[2]
    text = first.decode("utf-8-sig")
    slots = re.findall(r'<modsource dest="(macro\d)" src="(\w+)" slot="(\d)" amount="(-?\d+)"', text)
    unit.load(project({}, []))
    unit.steps(6)
    gate = unit.gate()
    unit.load(text)
    unit.steps(6)
    for pad in (5, 15, 0):
        unit.note(pad)
    right = 0
    for _ in range(40):
        unit.blocks(1)
        want = (0, shape_value(EXP1, 0)), (1, held(0.1 - 0.3 * shape_value(EXP1, 5))), (3, 0.5 * shape_value(LINR, 15))
        right += all(abs(unit.heard(macro) - value) < CLOSE for macro, value in want)
    return slots, gate, right, unit.s.save_project()[2] == first


def check_file():
    got = par(there_and_back, [()])[0]
    slots = [("macro1", "mod4", "0", "1000"), ("macro2", "mod4p6", "1", "-300"), ("macro4", "mod1p16", "2", "500")]
    check("saved by its names, loaded: the same pads and shapes; saved again: the same bytes; another project in "
          "between: nothing left", got == (slots, 0, 40, True), got)


# ---- a take
TAKE, EXP1_OF_PAD_1 = 0x2041, 0x12                          # their codes in a slot
STOPPED, PLAYING, MUTED, PLAYING_TOO = 0, 1, 2, 3           # its flags (liverec.h LR_U_PLAYING: bit 0)
LANE_FLAGS, LANE_VALUE = SCRATCH + 0xE00, SCRATCH + 0xE04


def give_lane(asked):
    """lr_lane_value answers with this test's lane; the codes it is asked for"""
    def answer():
        code, flags = (unit.uc.reg_read(register) & 0xFFFFFFFF for register in (UC_ARM_REG_R0, UC_ARM_REG_R1))
        asked.add(code)
        unit.w32(flags, LANE_FLAGS)
        unit.e.ret(LANE_VALUE)
    unit.e.stubs[unit.sym["lr_lane_value"] & ~1] = answer
    unit.uc.ctl_flush_tb()


def lane(flags, value):
    unit.uc.mem_write(LANE_FLAGS, bytes([flags]))
    unit.uc.mem_write(LANE_VALUE, struct.pack("<f", value))


def put(*slots):
    """macro 1's slots in the open project: (Amount, source)"""
    at = unit.r32(row(EQ) + STORE_SLOTS)
    for number, (amount, code) in enumerate(slots):
        unit.uc.mem_write(at + SLOT_BYTES * number, struct.pack("<iHHh", amount, code, IDS_M[0], number))
    set_slot_count(len(slots))


def goes_to(goal, blocks=40):
    """how many of these blocks took macro 1 a quarter nearer to the goal, where it is then"""
    right = 0
    for _ in range(blocks):
        before = unit.rf(EASED)
        unit.blocks(1)
        left = as_float(goal) - before
        want = goal if abs(left) < 0.0005 else before + 0.25 * left
        right += abs(unit.rf(EASED) - want) < CLOSE and abs(unit.heard(0) - held(want)) < CLOSE
    return right, round(unit.heard(0), 5)


def take_plays():
    """a take of macro 1 at Amount 60 %, its knob at 20 %, then at 70 %"""
    asked, seen = set(), {}
    give_lane(asked)
    lane(STOPPED, 0.9)
    unit.load(project({"macro1": 200}, [slot(0, EXP1, 0)]))
    put((600, TAKE))
    unit.steps(4)
    seen["stopped"] = unit.heard(0), unit.gate() != 0, asked
    lane(PLAYING, 0.9)
    seen["plays"] = goes_to(0.54)
    unit.mac(0, 700)
    unit.s.gui_frame()
    seen["the knob turned"] = goes_to(0.54, 5)
    lane(PLAYING, 0.1)
    seen["it moves"] = goes_to(0.06)
    lane(PLAYING_TOO, 0.1)
    seen["flags beside"] = goes_to(0.06, 3)
    lane(MUTED, 0.1)
    seen["muted"] = goes_to(0.7)
    lane(PLAYING, 1.0)
    seen["on again"] = goes_to(0.6)
    return seen


def take_beside():
    """a take at -50 % with EXP1 of pad 1 at 40 % beside it, the knob at 70 %; the take taken off, then the other"""
    seen = {}
    give_lane(set())
    lane(PLAYING, 1.0)
    unit.load(project({"macro1": 700}, [slot(0, EXP1, 0), slot(0, EXP1, 0, 1, 1)]))
    put((-500, TAKE), (400, EXP1_OF_PAD_1))
    unit.steps(40)
    unit.note(0)
    sums = []
    for _ in range(30):
        unit.blocks(1)
        sums.append(abs(unit.heard(0) - held(-0.5 + 0.4 * shape_value(EXP1, 0))) < CLOSE)
    seen["both"] = all(sums), round(unit.rf(EASED), 4)
    put((400, EXP1_OF_PAD_1))
    unit.steps(60)
    seen["the other"] = round(unit.heard(0) - 0.4 * shape_value(EXP1, 0), 5), unit.gate() != 0
    put()
    unit.steps(40)
    seen["none"] = round(unit.heard(0), 5), unit.gate()
    return seen


def check_take():
    seen = par(take_plays, [()])[0]
    check("a take that does not play: the knob's value; its lane asked for by its code",
          seen["stopped"] == (as_float(0.2), True, {TAKE}), seen["stopped"])
    check("it plays: the macro goes to Amount x its value, a quarter of the way a block, whatever the knob does",
          seen["plays"] == (40, 0.54) and seen["the knob turned"] == (5, 0.54) and seen["it moves"] == (40, 0.06) and
          seen["flags beside"] == (3, 0.06), seen)
    check("...muted or stopped: to the knob, where it is now; on again: to the take",
          seen["muted"] == (40, 0.7) and seen["on again"] == (40, 0.6), seen)
    seen = par(take_beside, [()])[0]
    check("...another slot is added to it; its Amount may be negative", seen["both"] == (True, -0.5), seen)
    check("...its slot taken off: the knob's value and what is left; the last one off: the knob's, and nothing of it "
          "runs", seen["the other"] == (0.7, True) and seen["none"] == (0.7, 0), seen)


# ---- the cost
def cost(slots, pads):
    """instructions a block, of the 8 before the pads are hit and of all 64"""
    unit.load(project({}, slots))
    unit.steps(12, gui=False)
    for _ in range(3):
        unit.s.gui_frame()
        unit.blocks(2)
    unit.count_on("tick_mac")
    counts = []
    for block in range(64):
        for pad in pads if block == 8 else ():
            unit.note(pad)
        unit.tot = 0
        unit.blocks(1)
        counts.append(unit.tot)
    return sum(counts[:8]) / 8, sum(counts) / 64


def check_cost():
    of_one, of_six = [slot(0, EXP1, 0)], [slot(0, EXP1, 5)]
    none, one, six, none_both, six_both = par(cost, [([], (0,)), (of_one, (0,)), (of_six, (0,)),
                                                     ([], (0, 5)), (of_six, (0, 5))])
    more = [round(cost_with - cost_without, 1) for cost_with, cost_without in (
        (one[0], none[0]), (one[1], none[1]), (six[1], none[1]), (six_both[1], none_both[1]))]
    print("   instructions a block more: EXP1 of pad 1 at rest {}, moving {}; of pad 6 at rest {}, moving, its "
          "envelope with it {}".format(*more))
    check("one slot: 150 instructions a block at most, at rest or moving; pad 6's, moving, its envelope with it 300",
          max(more[:3]) <= 150 and more[3] <= 300, more)


unit = Mac()
if "seqsrc_pad_shape" not in unit.sym:
    check("this build has EXP1 .. LINR on the macros (macro.c)", False)
    done()
EASED = unit.j3() + P2.cvalue("J3_MAC", "j3.h") + P2.cvalue("offsetof(struct mac, cur)", "macro.h")
PAD_SHAPES = (unit.s.call(unit.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF) + P2.cvalue("LFO_OFFSET", "lfo.h")
PAD_SHAPES += SHAPES_AT + SHAPES
check_shapes()
check_two_pads()
check_together()
check_ducked()
check_gui_writes()
check_file()
check_take()
check_cost()
board = unit.s.b
check("no crash, no wild read", not board.crashes and not board.wild, (board.crashes, board.wild[:3]))
done()
