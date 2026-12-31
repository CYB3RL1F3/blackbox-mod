"""A macro's own LFO (2.13, macro.c run_lfos, macro.h P_MACL1 ..): the source "LFO" on MAC1 .. MAC4's own page. That
page: test_macro_src_ui.py. The whole firmware, noise at power-on; the audio task flushes to zero, as on the unit.
- Its 12 waves, 15 rates and Offset are the pads' LFO 2's: value, phase and random numbers equal to the bit, block by
  block, at the same settings from the same place, over cycle ends and tempo changes; the macro has that value in the
  same block.
- Trig: Free runs through PLAY; Retrig starts over at PLAY; Once does one cycle from PLAY and holds its end, the next
  PLAY starts it again; a Once that is over goes on when Trig is turned to Free. An LFO picked while it plays starts at
  its beginning.
- Start values Sine+, 1 bar, Free, 0 %; Random and Drift move from their first cycle on, each macro its own way.
- Its settings are one number a macro in the project, saved and loaded; at the start values nothing is saved: a project
  that has none is byte for byte 2.12's, also after they were turned and turned back. What no list has, in a file: the
  start value.
- Not used: not one instruction more in a block than 2.12, a MOD SEQ, a CC and a move of a macro included. In use: under
  250, four under 600.
- Its strip on Mute: the grey line is where the macro is; a LIVE REC take armed: "..." outlined red, recording: red.
The numbers of 2.12: this script on its tree (python test_macro_lfo.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import random

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_S0

from macrig import *

PAD = {"loopmode": 1, "loopmodes": 1, "samtrigtype": 1, "midimode": 1, "polymode": 0}
LFO_IDS = (0x77, 0x7E, 0x81, 0x117)                         # macro.h P_MACL1 ..
# of each setting in its number: shift, mask, start value, last value
PARTS = ((0, 15, 5, 11), (4, 15, 5, 14), (8, 3, 0, 2), (10, 1023, 0, 1000))
STARTS = (5, 5, 0, 0)                                       # Sine+, 1 bar, Free, 0 %
SAW, SQUARE, SQUARE_UP, RANDOM, EXP_DOWN, EXP_UP, DRIFT = 0, 6, 7, 8, 9, 10, 11
FREE, RETRIG, ONCE = range(3)
SIXTEENTH = 12                                              # the Rate 1/16: 47 blocks at 120
LAST_PHASE = 0xFFFFFFFF
OFFSET_STEP = 4294967                                       # one of an Offset's 1000 as phase
PLAYS = 0x38                                                # in the engine: the transport runs
STOP = 0x08052010                                           # stock's
# struct lfo (lfo.h), from its value on
VALUE, PHASE, FROM, WAVE, OVER, OFFSET, LFO_BYTES = 4, 8, 12, 20, 23, 24, 28
SEED, PAD_LFOS = 12, 24                                 # struct lfo_state: the random numbers' seed, LFO 2 of pad 1
SLOT_COUNT = 0x14                                           # of a record of settings (struct store)


def lfo_slot(macro, amount=1000, slot=0):
    return f"macro{macro + 1}", "lfo1", slot, amount


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16], len(data)


def number_of(settings):
    """(Wave, Rate, Trig, Offset) as the one number of the project"""
    return sum((value ^ start) << shift for value, (shift, _, start, _) in zip(settings, PARTS))


def settings_of(number):
    """the four settings of a number, as macro.h has them: what no list has is the start value"""
    found = [(number >> shift & mask) ^ start for shift, mask, start, _ in PARTS]
    return tuple(value if value <= last else start for value, (_, _, start, last) in zip(found, PARTS))


def project(settings, slots, pads=None):
    """the macros' settings and slots, sixteen pads; `pads`: {pad: settings}, their LFO 2 moves their Pan"""
    pads = pads or {}
    text = unit.project({
        pad: (0, {**PAD, **pads.get(pad, {})}, [("panpos", "lfo2", 0, 300)] if pad in pads else [], pad & 3)
        for pad in range(16)})
    return fxcell(text, EQ, settings, slots) + " " * 40000


def settle(blocks=12):
    """the gate shut again, the audio task alone after it"""
    unit.steps(blocks, gui=False)
    for _ in range(3):
        unit.s.gui_frame()
        unit.blocks(2)


# ---- what is there already: 2.12's cost, sound and file
MACROS = {"macro1": 200, "macro3": 700}
SLOTS = [("macro1", "seq1g2", 0, 500), ("macro2", "midicc", 0, 1000), ("macro3", "seq2g0", 1, -300)]
NOTHING, SEQ_AND_CC, MOVES = KEPT = ("nothing", "a MOD SEQ and a CC on macros", "a macro that moves")


def as_before(kept):
    """64 blocks' instructions, a note at the 8th; their sound"""
    unit.load(project(MACROS, SLOTS) if kept == SEQ_AND_CC else project({}, []))
    settle()
    unit.count_on("tick_mac")
    if kept == MOVES:
        unit.mac(0, 800)
        unit.s.gui_frame()
    costs, sound = [], hashlib.sha256()
    for block in range(64):
        if block == 8:
            unit.note(0)
        unit.tot = 0
        sound.update(unit.blocks(1).encode())
        costs.append(unit.tot)
    return costs, sound.hexdigest()[:16]


def saved():
    unit.steps(6)
    ran, whole, data = unit.s.save_project()
    assert ran and whole
    return data


def saved_without():
    """a project with macros, a CC and MOD SEQs on them; an empty one"""
    out = []
    for settings, slots in ((MACROS, SLOTS), ({}, [])):
        unit.load(project(settings, slots))
        out.append(digest(saved()))
    return out


SOUND = "b7bab5d4eccc35f5"
WAS = {
    NOTHING: ([
        55912, 55912, 55912, 56179, 56654, 55912, 55912, 55912, 61879, 58794, 58793, 58542, 59001, 58542, 58542, 58809,
        58821, 58542, 58542, 58958, 58625, 58909, 58921, 58642, 58642, 58642, 58642, 59315, 58991, 58712, 58712, 58712,
        58712, 58979, 58991, 59118, 58782, 58782, 58782, 59049, 59061, 58782, 58782, 59188, 58852, 59119, 59131, 58852,
        58855, 58872, 58872, 59678, 59231, 58952, 58952, 58952, 58952, 59219, 59690, 58952, 58952, 58952, 58952, 59219,
    ], SOUND),
    SEQ_AND_CC: ([
        55665, 55665, 55665, 55953, 56429, 55665, 55665, 55665, 62039, 58975, 58975, 58702, 59161, 58702, 58702, 58990,
        59003, 58702, 58702, 59118, 58785, 59090, 59103, 58802, 58802, 58802, 58802, 59496, 59173, 58872, 58872, 58872,
        58872, 59160, 59173, 59278, 58942, 58942, 58942, 59230, 59243, 58942, 58942, 59348, 59012, 59300, 59313, 59012,
        59015, 59032, 59032, 59859, 59413, 59112, 59112, 59112, 59112, 59400, 59872, 59112, 59112, 59112, 59112, 59400,
    ], SOUND),
    MOVES: ([
        56025, 56025, 56025, 56292, 56767, 56025, 56025, 56025, 61992, 58907, 58906, 58655, 59114, 58655, 58655, 58922,
        58934, 58655, 58655, 59071, 58738, 59022, 59034, 58755, 58755, 58755, 58762, 59315, 58991, 58712, 58712, 58712,
        58712, 58979, 58991, 59118, 58782, 58782, 58782, 59049, 59061, 58782, 58782, 59188, 58852, 59119, 59131, 58852,
        58855, 58872, 58872, 59678, 59231, 58952, 58952, 58952, 58952, 59219, 59690, 58952, 58952, 58952, 58952, 59219,
    ], SOUND),
}
FILES = [("063cfc153abd57ef", 62519), ("a8398c3558cf3ea2", 62249)]


def check_unused():
    for kept, (costs, sound) in zip(KEPT, par(as_before, [(kept,) for kept in KEPT])):
        costs_was, sound_was = WAS[kept]
        most = max(now - was for now, was in zip(costs, costs_was))
        print(f"   {kept}: {sum(costs) / 64:.1f} instructions a block, 2.12 {sum(costs_was) / 64:.1f}")
        check(f"{kept}, no LFO: not one instruction more in any of 64 blocks than 2.12, its sound to the bit",
              most <= 0 and sound == sound_was, (most, sound, sound_was))
    files = par(saved_without, [()])[0]
    check("no LFO: a project with macros, a CC and MOD SEQs on them, and an empty one, are saved byte for byte as by "
          "2.12", files == FILES, (files, FILES))


# ---- an LFO's own state
def memory(address, size):
    return bytes(unit.uc.mem_read(address, size))


def lfo_of(macro):
    return MACRO["lfo"] + LFO_BYTES * macro


def pad_lfo(pad, lfo=0):
    """LFO 2 (or 3) of a pad"""
    return PAD_STATE + PAD_LFOS + LFO_BYTES * (2 * pad + lfo)


def settings_at(lfo):
    return (*memory(lfo + WAVE, 3), unit.r32(lfo + OFFSET) // OFFSET_STEP)


def place(macro=0):
    """its phase, whether its cycle is over"""
    return unit.r32(lfo_of(macro) + PHASE), unit.r8(lfo_of(macro) + OVER)


def set_lfo(macro, settings):
    assert unit.s.call(unit.sym["mac_lfo_set"] | 1, macro, number_of(settings))[0]


# ---- the pads' LFO 2, bit for bit
def follow_tempo(tempo):
    """lfo.c gets tempo[0] from now on"""
    entry = unit.sym["lfo_tempo"] & ~1

    def answer(uc, *_):
        uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", tempo[0]))[0])
    unit.uc.hook_add(UC_HOOK_CODE, answer, begin=entry, end=entry)
    unit.uc.ctl_flush_tb()


def both_from(phase, rnd, macro):
    """macro and pad `macro` at one place of the cycle, between two random numbers"""
    state = struct.pack("<Iff", phase, rnd.uniform(-1, 1), rnd.uniform(-1, 1))
    unit.uc.mem_write(lfo_of(macro) + PHASE, state)
    unit.uc.mem_write(pad_lfo(macro) + PHASE, state)


def beside_pads(cases, seed):
    """macros and pads 1 .. 4 at the same (Wave, Rate, Offset), put at the same place of the cycle; the tempo moves ->
    the settings are theirs, what differs, each one's values, cycle ends, blocks the macro had another value"""
    rnd, tempo = random.Random(seed), [120.0]
    macros = {f"macro{k + 1}lfo": number_of((wave, rate, FREE, offset)) for k, (wave, rate, offset) in enumerate(cases)}
    pads = {k: {"lfo2wave": wave, "lfo2rate": rate, "lfo2trig": FREE, "lfo2offset": offset,
                "lfo3wave": SAW, "lfo3rate": 0, "lfo3trig": FREE} for k, (wave, rate, offset) in enumerate(cases)}
    unit.load(project(macros, [lfo_slot(k) for k in range(4)], pads))
    unit.steps(12)
    follow_tempo(tempo)
    unit.blocks(17)                                         # (lfo.c looks at one pad's settings a block)
    theirs = all(settings_at(lfo_of(k)) == settings_at(pad_lfo(k)) == (wave, rate, FREE, offset)
                 for k, (wave, rate, offset) in enumerate(cases))
    for pad in range(4):
        unit.w32(pad_lfo(pad, 1) + PHASE, 0)                # (LFO 3, 32 bars: no random number of its own in here)
    unit.w32(MACRO["random"], unit.r32(PAD_STATE + SEED))
    differ, values, ends, late = [], [set() for _ in cases], [0] * 4, 0
    for block in range(150):
        for k in range(4):
            if block == 0:                                  # near the cycle's end, at 32 bars too
                both_from(0xFFF00000 + rnd.getrandbits(20), rnd, k)
            elif block == 75:
                both_from(rnd.getrandbits(32), rnd, k)
        if block % 25 == 24:
            tempo[0] = rnd.choice((40.0, 87.3, 133.7, 240.0))
        before = [place(k)[0] for k in range(4)]
        unit.blocks(1)
        for k in range(4):
            ours, pads_one = memory(lfo_of(k) + VALUE, 16), memory(pad_lfo(k) + VALUE, 16)
            if ours != pads_one:
                differ.append((block, k, ours.hex(), pads_one.hex()))
            value = unit.rf(lfo_of(k) + VALUE)
            values[k].add(value)
            ends[k] += place(k)[0] < before[k]
            late += unit.heard(k) != min(max(value, 0.0), 1.0)
    return theirs, differ[:3], [len(seen) for seen in values], ends, late


def check_beside_pads():
    offsets = (0, 1, 250, 999, 1000, 324)
    cases = [(i % 12, i % 15, offsets[i % 6]) for i in range(16)]
    got = par(beside_pads, [(cases[i:i + 4], i) for i in range(0, 16, 4)])
    theirs, differ, values, ends, late = zip(*got)
    check("the macros' LFO has the settings of its number, as the pads' LFO 2 has the same", all(theirs), theirs)
    check("12 waves, 15 rates, Offsets, over cycle ends and six tempo changes: value, phase and random numbers of 150 "
          "blocks are LFO 2's to the bit", not any(differ) and all(min(e) for e in ends), (differ, ends))
    seen = sum(values, [])
    least = [1 if wave in (SQUARE, SQUARE_UP, RANDOM) else 20 for wave, _, _ in cases]
    check("...they move (Square and Sqr+: two values)",
          all(n > low for n, low, (_, rate, _) in zip(seen, least, cases) if rate > 6), values)
    check("...the macro is at it in the same block, 0 .. 1", not any(late), late)


# ---- Trig
def stop():
    assert unit.s.call(STOP, unit.eng(), on="audio")[0]
    unit.blocks(3)
    assert not unit.r8(unit.eng() + PLAYS)


def course(blocks, step=None):
    """(phase, over, the macro) after each of these blocks"""
    out = []
    for _ in range(blocks):
        (step or unit.blocks)(1)
        out.append((*place(), unit.heard(0)))
    return out


def through_play(trig):
    """ExpUp, 1/16: its course stopped, from PLAY on, stopped, from the second PLAY on"""
    unit.load(project({"macro1lfo": number_of((EXP_UP, SIXTEENTH, trig, 0))}, [lfo_slot(0)]))
    unit.steps(12)
    stop()
    runs = [course(20)]
    unit.play()
    runs.append(course(130))
    assert unit.r8(unit.eng() + PLAYS)
    for plays, blocks in ((0, 20), (1, 60)):
        unit.uc.mem_write(unit.eng() + PLAYS, bytes([plays]))
        runs.append(course(blocks))
    return runs


def steady(run):
    """the same step a block all along"""
    steps = {(b[0] - a[0]) & LAST_PHASE for a, b in zip(run, run[1:])}
    return len(steps) == 1 and 0 not in steps


def start_in(run):
    """the block at which the cycle begins"""
    return next((i for i, at in enumerate(run) if at[0] == 0), -1)


def check_trig():
    free, retrig, once = par(through_play, [(FREE,), (RETRIG,), (ONCE,)])
    check("Free: PLAY and STOP change nothing, one course", steady(sum(free, [])), free[1][:4])
    _, first, stopped, second = retrig
    start = start_in(first)
    check("Retrig: at its beginning within a block of PLAY, on from there over its cycle's end, STOP included; the "
          "second PLAY: again",
          start in (0, 1) and steady(first[start:] + stopped) and start_in(second) == 0 and steady(second),
          (first[:4], second[:3]))
    _, first, stopped, second = once
    start, held = start_in(first), (LAST_PHASE, 1, 1.0)
    cycle = next(i for i, at in enumerate(first[start:]) if at[1])
    after = first[start + cycle:] + stopped
    check("Once: one cycle from PLAY (47 blocks), then its last value, held through STOP; the second PLAY: one more",
          start in (0, 1) and cycle in (46, 47) and steady(first[start:start + cycle]) and set(after) == {held} and
          start_in(second) == 0 and steady(second[:cycle]) and second[-1] == held,
          (start, cycle, after[:2], second[:3], second[-1]))


def taken_off():
    """a Once that is over -> Free; an LFO taken off a playing macro and picked again"""
    unit.load(project({"macro1lfo": number_of((EXP_UP, SIXTEENTH, ONCE, 0))}, [lfo_slot(0)]))
    unit.steps(12)
    stop()
    unit.play()
    unit.steps(60)
    over = place()
    set_lfo(0, (EXP_UP, SIXTEENTH, FREE, 0))
    unit.steps(2)
    freed = course(4, unit.steps)
    set_lfo(0, (EXP_UP, 5, ONCE, 0))
    unit.uc.mem_write(row(EQ) + SLOT_COUNT, b"\0\0")
    unit.steps(30)
    off = place(), unit.gate(), unit.heard(0)
    unit.steps(9)
    later = place()
    unit.uc.mem_write(row(EQ) + SLOT_COUNT, b"\1\0")
    unit.steps(1)
    return over, freed, off, later, course(3, unit.steps)


def check_taken_off():
    over, freed, off, later, again = par(taken_off, [()])[0]
    check("a Once that is over, Trig turned to Free: it goes on",
          over == (LAST_PHASE, 1) and steady(freed) and not any(at[1] for at in freed), (over, freed))
    check("its slot taken off: it stands still, nothing of it runs, the macro at its knob; picked again while it "
          "plays: from its beginning", off == (later, 0, 0.0) and again[0][0] < 1 << 24 and steady(again),
          (off, later, again))


# ---- its start values, its numbers
def fresh():
    """four LFOs just picked: their settings and numbers, what the project has of them; then all on Random, on Drift"""
    unit.load(project({}, [lfo_slot(k) for k in range(4)]))
    unit.steps(3)
    settings = [settings_at(lfo_of(k)) for k in range(4)]
    numbers = [unit.s.call(unit.sym["mac_lfo_get"] | 1, k)[1] for k in range(4)]
    entries = [i for i in LFO_IDS if i in unit.fx(EQ)]
    drawn = []
    for wave in (RANDOM, DRIFT):
        for k in range(4):
            set_lfo(k, (wave, 5, FREE, 0))
        unit.steps(3)
        states = [lfo_of(k) for k in range(4)]
        drawn.append([(*struct.unpack("<ff", memory(at + FROM, 8)), unit.rf(at + VALUE)) for at in states])
    return settings, numbers, entries, *drawn


def check_fresh():
    settings, numbers, entries, on_random, on_drift = par(fresh, [()])[0]
    check("an LFO just picked: Sine+, 1 bar, Free, 0 %, nothing of it in the project",
          settings == [STARTS] * 4 and numbers == [0] * 4 and entries == [], (settings, numbers, entries))
    drawn = [number for ends in on_random for number in ends[:2]]
    check("Random and Drift: a number from the first cycle on, each macro its own",
          len(set(drawn)) == 8 and all(0 < abs(number) <= 1 for number in drawn) and
          all(value == first for first, _, value in on_random) and all(value != 0 for _, _, value in on_drift),
          (on_random, on_drift))


def any_number():
    """any number written: kept clean, and what the sound reads of it -> what is wrong"""
    rnd, wrong = random.Random(3), []
    unit.load(project({}, [lfo_slot(0)]))
    block = unit.j3()
    for i in range(80):
        number, macro = rnd.choice((rnd.getrandbits(20), rnd.getrandbits(32), rnd.getrandbits(20) & ~0xFF)), i & 3
        unit.s.call(unit.sym["mac_lfo_set"] | 1, macro, number)
        unit.s.call(unit.sym["mac_look"] | 1, block)
        want = settings_of(number)
        got = unit.fx(EQ).get(LFO_IDS[macro], 0), settings_at(lfo_of(macro))
        if got != (number_of(want), want):
            wrong.append((hex(number), got))
    return wrong


def check_any_number():
    wrong = par(any_number, [()])[0]
    check("80 numbers, most of them no list's: the project has one that is, the sound its settings",
          not wrong, wrong[:3])


# ---- the file
FOUR = [(RANDOM, 0, ONCE, 1000), (SAW, 14, RETRIG, 1), STARTS, (DRIFT, 5, FREE, 500)]
ODD = [                                                     # four a project; what they are read as
    ((-5, 99999999, "abc", 1 << 20), [(5, 10, FREE, 0), (EXP_UP, 10, FREE, 376), STARTS, STARTS]),
    ((9 | 10 << 4 | 3 << 8 | 1001 << 10, 1023 << 10, 15, 10 << 4), [STARTS, STARTS, (EXP_UP, 5, FREE, 0), STARTS]),
]


def lfo_entries():
    return [unit.fx(EQ).get(i) for i in LFO_IDS]


def there_and_back():
    """a project with three of them saved, another one, the first again"""
    settings = {"macro1": 200, **{f"macro{k + 1}lfo": number_of(four) for k, four in enumerate(FOUR) if four != STARTS}}
    unit.load(project(settings, [lfo_slot(0, 700), lfo_slot(1, -400, 2), lfo_slot(3)]))
    unit.steps(6)
    loaded, first = lfo_entries(), saved()
    text = first.decode("utf-8-sig")
    unit.load(project({}, []))
    empty = digest(saved()), lfo_entries(), unit.gate(), [settings_at(lfo_of(k)) for k in range(4)]
    unit.load(text)
    again = saved() == first, lfo_entries() == loaded
    return loaded, text, empty, again


def turned_back():
    """the four turned and turned back, in a project that had none"""
    unit.load(project(MACROS, SLOTS))
    for settings in ((3, 9, RETRIG, 77), STARTS):
        for k in range(4):
            set_lfo(k, settings)
        unit.steps(3)
    return digest(saved())


def odd_file(numbers):
    """what the project and the sound have of these in a file"""
    settings = {f"macro{k + 1}lfo": number for k, number in enumerate(numbers)}
    unit.load(project(settings, [lfo_slot(k) for k in range(4)]))
    unit.steps(3)
    return [entry or 0 for entry in lfo_entries()], [settings_at(lfo_of(k)) for k in range(4)]


def check_file():
    loaded, text, empty, again = par(there_and_back, [()])[0]
    numbers = [number_of(four) or None for four in FOUR]
    check("loaded: each macro's number, none where the file has none", loaded == numbers, loaded)
    cell = re.search(r'<cell row="2" layer="3".*?</cell>', text, re.S).group(0)
    settings = re.findall(r' (macro\dlfo)="(\d+)"', cell)
    slots = re.findall(r'<modsource dest="(macro\d)" src="(\w+)" slot="(\d)" amount="(-?\d+)"', cell)
    want_settings = [(f"macro{k + 1}lfo", str(number)) for k, number in enumerate(numbers) if number]
    want_slots = [("macro1", "lfo1", "0", "700"), ("macro2", "lfo1", "2", "-400"), ("macro4", "lfo1", "0", "1000")]
    check("saved: macro1lfo .. macro4lfo in the EQ's cell, one at its start values left out; the slots as src=lfo1; "
          "nowhere else", settings == want_settings and slots == want_slots and text.count("lfo1") == 3,
          (settings, slots, text.count("lfo1")))
    check("another project after it: none of them left, no gate open; that file again: the same numbers, saved to the "
          "same bytes", empty == (FILES[1], [None] * 4, 0, [STARTS] * 4) and again == (True, True), (empty, again))
    back = par(turned_back, [()])[0]
    check("the four LFOs turned and turned back: saved byte for byte as by 2.12", back == FILES[0], back)
    got = par(odd_file, [(numbers,) for numbers, _ in ODD])
    want = [([number_of(four) for four in read], read) for _, read in ODD]
    check("numbers no list has, a word: the start value of each setting that is wrong", got == want, (got, want))


# ---- its cost
def cost(lfos, wave):
    """instructions a block over 64, a note at the 8th; the most of tick_mac"""
    numbers = {f"macro{k + 1}lfo": number_of((wave, 8, FREE, 0)) for k in range(lfos)}
    unit.load(project(numbers, [lfo_slot(k) for k in range(lfos)]))
    settle()
    unit.count_on("tick_mac")
    total = 0
    for block in range(64):
        if block == 8:
            unit.note(0)
        unit.tot = 0
        unit.blocks(1)
        total += unit.tot
    return total / 64, max(unit.fn["tick_mac"], default=0)


def check_cost():
    none, *used = par(cost, [(0, 5), (1, 5), (1, EXP_DOWN), (4, 5), (4, DRIFT)])
    more = [round(blocks - none[0], 1) for blocks, _ in used]
    print("   instructions a block more: one LFO {} (ExpDn {}), four {} (Drift {})".format(*more))
    check("no LFO: nothing of it; one: 250 instructions a block at most (0.02 % of it), four 600",
          none[1] == 0 and more[0] <= 250 and more[1] <= 270 and max(more[2:]) <= 600, (none, more))


# ---- its strip on Mute: macro 1's, at the left below the "..."
STRIP_DOTS, STRIP = (1, 111, 30, 22), (1, 111, 30, 109)
LINE = 22                                                   # the grey line's colour
BLACK, WORD, RED = 1, 3, 6
LIVE_REC = 0x207F                                           # the source LIVE REC, no take yet
QUIET, ARMED, RECORDS = range(3)


def line_rows():
    """the bar's rows the grey line is on, from its foot"""
    return [up for up in range(1, 85) if unit.crop((3, 111 + 23 + up, 1, 1))[0] == LINE]


def edge_and_inside(dots):
    """the colours on the outline of the "...", and within"""
    width, height = STRIP_DOTS[2:]
    edge, inside = set(), set()
    for at, colour in enumerate(dots):
        on_edge = at // width in (0, height - 1) or at % width in (0, width - 1)
        (edge if on_edge else inside).add(colour)
    return edge, inside


def strip():
    """the rows of the grey line, where it was wrong; then the "..." with a take quiet, armed, recording, quiet: its
    colours, what was drawn, whether a full redraw gives the same"""
    take = [QUIET]
    unit.e.stubs[unit.e.sym["mac_rec_mark"] & ~1] = lambda: unit.e.ret(take[0])
    unit.uc.ctl_flush_tb()
    settings = {"macro1": 100, "macro1lfo": number_of((3, SIXTEENTH, FREE, 0))}
    unit.load(fxcell(unit.xml, EQ, settings, [lfo_slot(0, 800)]))
    for pad in range(16):                                   # (no needle that moves)
        unit.uc.mem_write(APP + 0x1840 + (pad >> 2) * 0xF0 + (pad & 3) * 0x30 + SLOT_COUNT, b"\0\0")
    unit.to()
    seen, wrong = set(), []
    for _ in range(30):
        values = [unit.heard(0)]
        unit.steps(1)
        values.append(unit.heard(0))
        rows = line_rows()                                  # (as it was before or after the frame's own block)
        if len(rows) != 2 or min(abs(rows[0] - value * 84) for value in values) > 1.01:
            wrong.append((values, rows))
        seen.add(tuple(rows))
    unit.uc.mem_write(unit.r32(row(EQ) + 0x10) + 4, struct.pack("<H", LIVE_REC))
    unit.steps(30)
    looks = []
    for now in (QUIET, ARMED, RECORDS, QUIET):
        take[0] = now
        unit.parts.clear()
        unit.steps(3)
        looks.append((edge_and_inside(unit.crop(STRIP_DOTS)), sorted(set(unit.parts)), unit.pic() == unit.redrawn()))
    return len(seen), wrong[:3], looks


def check_strip():
    rows, wrong, looks = par(strip, [()])[0]
    check("Mute: the grey line of its strip goes with the LFO", rows > 8 and not wrong, (rows, wrong))
    quiet, armed, records = ({BLACK}, {BLACK, WORD}), ({RED}, {BLACK, WORD}), ({RED}, {RED, WORD})
    want = [(quiet, [], True), (armed, [STRIP], True), (records, [STRIP], True), (quiet, [STRIP], True)]
    check("a take armed: the \"...\" outlined red; recording: red; over: as before; that strip alone drawn, as a full "
          "redraw draws it", looks == want, looks)


def check_health(where):
    board = unit.s.b
    check(f"no crash, no wild read{where}", not board.crashes and not board.wild, (board.crashes, board.wild[:3]))


unit = Mac()
if sys.argv[1:] == ["pin"]:
    print("WAS =", dict(zip(KEPT, par(as_before, [(kept,) for kept in KEPT]))))
    print("FILES =", par(saved_without, [()])[0])
    sys.exit()
if "mac_lfo_set" not in unit.sym:
    check("this build has the macros' LFOs (macro.c)", False)
    done()
BLOCK = unit.j3() + P2.cvalue("J3_MAC", "j3.h")
MACRO = {name: BLOCK + P2.cvalue(f"offsetof(struct mac, {name})", "macro.h") for name in ("lfo", "random")}
PAD_STATE = (unit.s.call(unit.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF) + P2.cvalue("LFO_OFFSET", "lfo.h")
check_unused()
check_beside_pads()
check_trig()
check_taken_off()
check_fresh()
check_any_number()
check_file()
check_cost()
check_health("")
unit = Screen()
check_strip()
check_health(" there")
done()
