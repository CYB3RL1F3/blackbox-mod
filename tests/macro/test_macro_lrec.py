"""LIVE REC on a macro (2.13): liverec_eng.c (macro_lane, the macros' cell), read by macro.c. The whole
firmware, noise at power-on, real touches, encoder turns and MIDI bytes.
- A take by the bar on Mute (MAC1), by the knob (MAC2), by a CC (MAC4): it starts in the block of the REC press and ends
  in the block of the next, its events are the hand's moves in the very blocks they were heard, and it loops over
  exactly that time. Every loop the macro plays, to the bit, what was heard while it was recorded.
- A pad's setting on the macro sounds, to the bit, as with the hand making those moves.
- A move by hand mutes the take until its next start; STOP, PLAY, REC again, Clear, REC while stopped, a long take.
- Saved and loaded: the same take, the same bytes when saved again. Loaded while the song runs, an audio block inside
  the load's GUI frame: the project's macro value is not a hand's move.
- Pads and macros in one take; the 17th lane; one take a macro; a slot given another Source lets its lane go.
- No take on a macro: the pads' lanes, the sound, the saved file and LIVE REC's instructions are 2.12's.
- What a macro's take costs, beside a pad's. Without BBEXTRA.BIN such a project opens and plays as one without takes.
2.12's numbers: this script and lrecrig.py on its tree (python test_macro_lrec.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import re
import struct

import lrecrig
from lrecrig import (CODE_WAITING, EQ, FILTER, FLAG_MUTED, FLAG_PLAYING, FLAG_TOUCHED, FX1_SEND, IDS_M, LANE_BOUND,
                     LANE_FREE, LANE_RESERVED, OWNER_MACRO, OWNER_PAD, PAN, PHASE_ARMED, PHASE_IDLE, PHASE_REC, PITCH,
                     ROW_ARMED, ROW_EMPTY, ROW_LENGTH, ROW_NO_LANE, ROW_REC, Instructions, in_copies, mod_slot, project)
from page2rig import check, done

TAKE = 150                                                  # blocks between the two REC presses
EASED = 32                                                  # the macro's eased way back to a loop's start is over
STARTS_AT = 200                                             # 20 %, the macro as a project opens
SAVED_AT = 610                                              # 61 %, the macro as a take's project is saved ..
OPEN_AT = 900                                               # .. and 90 %, in the project open before that one
WAITING = "lv."

PADS_WITH_TAKES = {0: [mod_slot("dualfilcutoff", WAITING), mod_slot("panpos", WAITING, 1)],
                   2: [mod_slot("fx1send", WAITING)],
                   3: [mod_slot("pitch", WAITING)]}
CYBER212 = {"lanes": "2cf2590d8b0493df", "events": "817576a38c3070fc", "counts": [2, 4, 2, 3],
            "sound": "1d1dce6f4acdd134", "saved": "7ce479d0e361d30d", "engine": [326282, 4647], "frame": 25802,
            "waiting": 7180}

unit = lrecrig.Unit()


def digest(data):
    data = data if isinstance(data, bytes) else repr(data).encode()
    return hashlib.sha256(data).hexdigest()[:16]


def single(value):
    """a number as the firmware's 32-bit float holds it"""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def hand_of(setting):
    """the hand mac_look reads from a macro's setting, 0..1000 (macro.c: (float)v * 0.001f)"""
    return single(setting * single(0.001))


def heard(log):
    return [block.heard for block in log]


def flags(log):
    return {block.flags for block in log}


def hand_changes(log):
    """[(block, the hand)] where it is first seen elsewhere than the block before"""
    before = [None] + [block.hand for block in log]
    return [(number, block.hand) for number, block in enumerate(log) if block.hand != before[number]]


# ---------------------------------------------------------------------------------------------- a take, made and played
def begin(macro=0, more_slots=(), pad_slots=None, waits=True):
    """a project whose macro stands at 20 % and waits for its REC press, Mute on the screen, the song running -> the
    macro's lane"""
    values = [0] * 4
    values[macro] = STARTS_AT
    waiting = [mod_slot(f"macro{macro + 1}", WAITING)] if waits else []
    unit.load(project(unit.xml, waiting + list(more_slots), pad_slots, values))
    unit.to()
    unit.play()
    unit.steps(12)
    return unit.macro_lane(macro)


def bar_moves(macro):
    """a finger along the macro's bar, then up"""
    left, foot, width, _ = unit.bar_at(macro)

    def touch(up):
        return lambda: unit.held.update({1: (left + width // 2, foot + up)})

    heights = {24: 40, 36: 60, 48: 75, 60: 98, 72: 70, 96: 30, 120: 52}
    return {**{block: touch(up) for block, up in heights.items()}, 132: lambda: unit.held.pop(1)}


def knob_moves(macro):
    """a tap on the strip (the four knobs turn the macros from there), its knob both ways"""
    unit.tap(*unit.spot(macro, 60))
    unit.steps(4)

    def turn(by):
        return lambda: unit.turn(macro, by)

    turns = (400, 900, 900, -300, -1200, -700, 500, 800, 90, -90)
    return {12 * number + 6: turn(by) for number, by in enumerate(turns)}


def cc_moves(_macro):
    """CC 20 on channel 1"""
    def send(value):
        return lambda: unit.midi(0xB0, 20, value, n=0)

    values = {22: 90, 34: 127, 46: 64, 58: 3, 70: 0, 82: 33, 101: 77, 113: 101, 130: 55}
    return {block: send(value) for block, value in values.items()}


def record(macro, lane, moves, blocks=TAKE):
    """REC, the moves, REC -> the blocks of the take"""
    unit.press_rec()
    log = unit.run(blocks, moves, macro, lane)
    unit.press_rec()
    return log


HANDS = {"bar": bar_moves, "knob": knob_moves, "CC": cc_moves}


def take_by(how, macro):
    """a take on the macro made with this hand, then three loops of it -> what check_take looks at"""
    follows_cc = [mod_slot(f"macro{macro + 1}", "midicc", 1, 1000, ' mchan="0" ccnum="20"')]
    lane = begin(macro, follows_cc if how == "CC" else [])
    seen = {"waits": (unit.lane(lane).bound, unit.take_row(macro), unit.strip_mark(macro), unit.slot_code(macro))}
    moves = HANDS[how](macro)
    unit.press_rec()
    log = unit.run(1, None, macro, lane)
    seen["pressed"] = unit.phase(), unit.take_row(macro), unit.strip_mark(macro)
    log += unit.run(TAKE - 1, {block - 1: move for block, move in moves.items()}, macro, lane)
    seen["recording"] = unit.take_row(macro), [unit.strip_mark(other) for other in range(4)]
    setting = unit.row2()
    unit.press_rec()
    loops = unit.run(3 * TAKE, None, macro, lane)
    made = unit.lane(lane)
    seen["phases"] = {block.phase for block in log}, {block.phase for block in loops}
    seen["made"] = made.take, made.length, unit.take_row(macro), unit.strip_mark(macro)
    seen["events"], seen["moves"] = unit.events(lane), hand_changes(log)
    seen["heard"] = [heard(part) for part in (log, loops[TAKE:2 * TAKE], loops[2 * TAKE:])]
    seen["flags"] = flags(log[60:]), flags(loops)
    seen["setting"] = setting == unit.row2(), len({block.hand for block in loops})
    seen["trouble"] = unit.trouble()
    return seen


def check_take(how, macro, seen):
    name = f"MAC{macro + 1} by its {how}"
    marks = [ROW_REC if other == macro else 0 for other in range(4)]
    check(f"{name}: LIVE REC picked, a lane waits, Empty, no mark; REC: armed in that block; recording once the"
          " hand moves",
          seen["waits"] == (LANE_RESERVED, ROW_EMPTY, 0, CODE_WAITING)
          and seen["pressed"] == (PHASE_REC, ROW_ARMED, ROW_ARMED)
          and seen["recording"] == (ROW_REC, marks), (seen["waits"], seen["pressed"], seen["recording"]))
    events = seen["events"]
    check(f"...the take is the {TAKE} blocks between the presses; its {len(events)} events are the hand's moves, each"
          " in the block it was heard",
          seen["phases"] == ({PHASE_REC}, {PHASE_IDLE}) and seen["made"] == (1, TAKE, ROW_LENGTH, 0)
          and events == seen["moves"] and len(events) >= 7 and events[0] == (0, single(STARTS_AT / 1000)),
          (seen["phases"], seen["made"], events, seen["moves"]))
    recorded, second, third = seen["heard"]
    wrong = [block for block in range(EASED, TAKE) if recorded[block] != second[block]]
    check("...played back to the bit as it was heard, once the jump to the loop's start is eased; each loop the same",
          not wrong and second == third and len(set(second)) > 30
          and seen["flags"] == ({FLAG_TOUCHED}, {FLAG_PLAYING}), (wrong, seen["flags"]))
    check("...the macro's own setting stays where the hand left it",
          seen["setting"] == (True, 1) and not seen["trouble"], (seen["setting"], seen["trouble"]))


# ---------------------------------------------------------------------------------------------- what the macro moves
def filter_sound(by_hand):
    """a Sample's Filter follows MAC1: two loops of the take with notes; by_hand: Clear, the same moves by the hand"""
    lane = begin(pad_slots={0: [mod_slot("dualfilcutoff", "mod5", 0, 900)]})
    record(0, lane, bar_moves(0))
    unit.run(1, None, 0, lane)
    hand_at, sound, played = dict(unit.events(lane)), [], set()
    if by_hand:
        unit.mod_call("lr_clear", unit.slot_code(0))
        unit.put_hand(0, hand_at[0])
    for block in range(1, 2 * TAKE + 1):
        if by_hand and block % TAKE in hand_at:
            unit.put_hand(0, hand_at[block % TAKE])
        if block % 70 == 5:
            unit.note(0)
        played |= flags(unit.run(1, None, 0, lane, sound))
    return digest(b"".join(sound)), len(set(sound)), played


# ---------------------------------------------------------------------------------------------- a take's life
def with_take():
    """a take on MAC1, played for two loops: its start comes next -> its lane, what was heard while it was recorded"""
    lane = begin()
    log = record(0, lane, bar_moves(0))
    unit.run(2 * TAKE, None, 0, lane)
    return lane, heard(log)[EASED:]


def block_of_hand(log, value):
    return next(number for number, block in enumerate(log) if abs(block.hand - value) < 1e-6)


def muted_by_hand():
    lane, recorded = with_take()
    log = unit.run(2 * TAKE, {TAKE // 2: lambda: unit.send_macro(0, 930)}, 0, lane)
    moved = block_of_hand(log, 0.93)
    before, after, next_loop = log[:moved], log[moved:TAKE], log[TAKE:]
    settled = after[-1].heard == after[-1].hand
    return moved - TAKE // 2 <= lrecrig.FRAME_BLOCKS, flags(before), flags(after), settled, flags(next_loop), \
        heard(next_loop)[EASED:] == recorded


def stopped_and_played():
    lane, recorded = with_take()
    unit.run(TAKE // 3, None, 0, lane)
    unit.stop()
    stopped = unit.run(60, None, 0, lane)
    unit.resume()
    played = unit.run(TAKE, None, 0, lane)
    return flags(stopped), stopped[-1].heard == stopped[-1].hand, flags(played), heard(played)[EASED:] == recorded


def recorded_again():
    """130 blocks over the old take, the hand still at first"""
    lane, _ = with_take()
    unit.run(10, None, 0, lane)
    log = record(0, lane, {30: lambda: unit.send_macro(0, 400), 80: lambda: unit.send_macro(0, 610)}, 130)
    moved, moved_again = block_of_hand(log, 0.4), block_of_hand(log, 0.61)
    loops = unit.run(130, None, 0, lane)
    positions = [position for position, _ in unit.events(lane)]
    return flags(log[:moved]), flags(log[moved:]), unit.lane(lane).length, positions == [0, moved, moved_again], \
        heard(loops)[moved + EASED:] == heard(log)[moved + EASED:]


def cleared():
    lane, _ = with_take()
    code = unit.slot_code(0)
    unit.mod_call("lr_clear", code)
    log = unit.run(60, None, 0, lane)
    return unit.take_row(0), unit.lane(lane).take, unit.lane(lane).bound, flags(log), log[-1].heard == log[-1].hand, \
        unit.slot_code(0) == code


def armed_while_stopped():
    """REC with the song stopped, PLAY, a move, STOP"""
    lane = begin()
    unit.stop()
    unit.run(12, None, 0, lane)
    unit.engine_set(lrecrig.REC_HELD_AT, b"\1")
    unit.run(1, None, 0, lane)
    armed = unit.phase(), unit.strip_mark(0)
    unit.engine_set(lrecrig.REC_HELD_AT, b"\0")
    unit.run(12, None, 0, lane)
    unit.resume()
    unit.run(60, {20: lambda: unit.send_macro(0, 100)}, 0, lane)
    recording = unit.phase(), unit.strip_mark(0)
    unit.stop()
    unit.run(12, None, 0, lane)
    return armed, recording, unit.phase(), unit.lane(lane).length, unit.lane(lane).take


def long_take():
    """a move of the hand in every block, past one buffer of events; the macro never rests, so what it had before the
    loop fades over the first 100 blocks"""
    blocks, faded = lrecrig.BUFFER_EVENTS + 137, 100
    lane = begin()
    moves = {block: (lambda place=block * 379 % 997 / 997: unit.put_hand(0, place)) for block in range(1, blocks)}
    log = record(0, lane, moves, blocks)
    loops = heard(unit.run(2 * blocks, None, 0, lane))
    return unit.lane(lane).length == blocks, unit.events(lane) == hand_changes(log), len(unit.events(lane)) == blocks, \
        loops[blocks + faded:] == loops[faded:blocks] == heard(log)[faded:]


# ---------------------------------------------------------------------------------------------- the lanes
def lane_of_a_slot():
    """who gets a lane, and what lets it go"""
    lane = begin(pad_slots={0: [mod_slot("dualfilcutoff", WAITING)]})
    lanes = unit.lanes()

    def reserve(macro, slot):
        return unit.mod_call("lr_soft", OWNER_MACRO, IDS_M[macro], slot, 0)

    waiting = [reserve(0, slot) for slot in range(3)], unit.lanes() == lanes
    another = reserve(3, 1), unit.macro_lane(3) is not None
    unit.mod_call("lr_unsoft", OWNER_MACRO, IDS_M[3], 1)
    unit.run(12)
    left = unit.lanes() == lanes
    record(0, lane, {30: lambda: unit.send_macro(0, 800)}, 60)
    unit.run(12)
    in_use = [reserve(0, slot) for slot in range(3)], unit.lanes() == lanes, unit.lane(lane).take
    source_at = unit.r32(lrecrig.macrig.row(EQ) + 0x10) + 4
    code = unit.uc.mem_read(source_at, 2)
    unit.uc.mem_write(source_at, b"\0\0")                   # (the slot's Source is another now, LIVE REC was not told)
    unit.run((lrecrig.LANES + 1) * lrecrig.FRAME_BLOCKS)
    let_go = unit.lanes() == {(OWNER_PAD, FILTER): lanes[OWNER_PAD, FILTER]}, unit.heard(0) == unit.hand(0), \
        unit.lane(lane).bound, unit.reserved() >> lane & 1
    unit.uc.mem_write(source_at, bytes(code))
    return waiting, another, left, in_use, let_go, unit.take_row(0), unit.trouble()


def seventeenth_lane():
    """16 lanes on eight pads and a macro's slot; then a pad gives one back"""
    both = [mod_slot("dualfilcutoff", WAITING), mod_slot("panpos", WAITING)]
    unit.load(project(unit.xml, [mod_slot("macro1", WAITING)], {pad: both for pad in range(8)}))
    unit.steps(10)
    full = len(unit.lanes()), unit.macro_lane(0), unit.take_row(0), unit.strip_mark(0)
    pad_store = lrecrig.PADS_AT + 0x10
    slots = unit.r32(pad_store)
    records = [slots + 12 * number for number in range(unit.r16(pad_store + 4))]
    pan = next(record_at for record_at in records if unit.r16(record_at + 6) == PAN)
    unit.uc.mem_write(pan + 4, b"\0\0")
    unit.mod_call("lr_unsoft", OWNER_PAD, PAN, unit.r16(pan + 8))
    unit.steps(24)
    lane = unit.macro_lane(0)
    given = len(unit.lanes()), lane is not None, unit.take_row(0)
    unit.play()
    unit.steps(6)
    record(0, lane, {30: lambda: unit.send_macro(0, 700)}, 60)
    unit.run(12, None, 0, lane)
    return full, given, (unit.lane(lane).take, unit.lane(lane).length), unit.heard(0) != unit.hand(0), unit.trouble()


def with_pads(macro_too):
    """a take on a pad's Filter and Pan, one on MAC1 in the same take or none -> the pad's, the macro's, the sound"""
    lane = begin(pad_slots={0: [mod_slot("dualfilcutoff", WAITING), mod_slot("panpos", WAITING)]}, waits=macro_too)
    moves = {20: lambda: unit.turn_pad(0, FILTER, 350), 24: lambda: unit.send_macro(0, 900),
             41: lambda: unit.turn_pad(0, PAN, -600), 60: lambda: unit.turn_pad(0, FILTER, -100),
             66: lambda: unit.send_macro(0, 350)}
    record(0, lane, moves)
    unit.run(TAKE + 6, None, 0, lane)
    lanes, sound = unit.lanes(), []
    pads = [take_of(lanes[OWNER_PAD, setting]) for setting in (FILTER, PAN)]
    notes = {block: lambda: unit.note(0) for block in range(0, TAKE, 50)}
    unit.run(TAKE, notes, sound=sound)
    return pads, take_of(lane) if macro_too else None, digest(b"".join(sound))


def take_of(lane):
    return unit.events(lane), unit.lane(lane).length, unit.lane(lane).flags


# ---------------------------------------------------------------------------------------------- the project's file
def saved_and_loaded():
    """takes on MAC1 and, in its third slot, on MAC3: saved, another project, loaded, saved again, played"""
    lane = begin(more_slots=[mod_slot("macro3", WAITING, 2, -400)])
    moves = {**bar_moves(0), 50: lambda: unit.send_macro(2, 550)}
    recorded = heard(record(0, lane, moves))[EASED:]
    unit.run(TAKE, None, 0, lane)
    takes = [unit.events(unit.macro_lane(macro)) for macro in (0, 2)]
    file = unit.save()
    cell = re.search(rf'<cell row="{EQ}" layer="3".*?</cell>', file, re.S).group(0)
    written = re.findall(r'<modsource dest="(macro\d)" src="lv[^"]{20,}" slot="(\d)" amount="(-?\d+)"', cell)
    unit.load(project(unit.xml))
    unit.steps(20)
    another = unit.lanes(), unit.fxslots(EQ), unit.reserved()
    unit.load(file)
    lanes = [unit.macro_lane(macro) for macro in (0, 2)]
    loaded = [unit.lane(number).bound for number in lanes], [unit.lane(number).length for number in lanes], \
        [unit.events(number) for number in lanes] == takes, unit.take_row(0), unit.take_row(2, 2)
    same_file = unit.save() == file
    unit.stop()
    unit.run(12)
    unit.resume()
    log = unit.run(2 * TAKE, None, 0, lanes[0])
    plays = flags(log), heard(log)[TAKE + EASED:] == recorded
    return [len(events) for events in takes], written, another, loaded, same_file, plays, unit.trouble(), file


def loaded_while_playing():
    """a take's project opened over one whose macro stands at 90 %, the song running: the first blocks the lane plays in
    come before the macro has the new project's value"""
    lane = begin()
    record(0, lane, {24: lambda: unit.send_macro(0, SAVED_AT)}, 60)
    unit.run(1, None, 0, lane)
    file = unit.save()
    unit.load(project(unit.xml, values=[OPEN_AT]))
    unit.steps(20)
    seen = unit.load_interrupted(file, 0)
    return seen[0], unit.hand(0), {lane_flags for _, lane_flags in seen}, unit.trouble()


def waiting_slot():
    """picked, saved before any REC press"""
    unit.load(project(unit.xml, [mod_slot("macro2", WAITING, 1)]))
    return unit.take_row(1, 1), list(unit.lanes()), 'dest="macro2" src="lv." slot="1"' in unit.save()


def without_bank2(xml):
    """BBEXTRA.BIN missing: a unit just booted opens this project, a note -> its sound"""
    global unit
    unit = lrecrig.Unit(b2live=False)
    unit.load(xml)
    unit.play()
    unit.note(0)
    sound = []
    for block in range(TAKE):
        assert unit.s.step(gui=block % lrecrig.FRAME_BLOCKS == 0), unit.s.b.crashes
        sound.append(unit.s.out())
    return digest(b"".join(sound)), len(set(sound)) > TAKE // 2, unit.trouble()


# ---------------------------------------------------------------------------------------------- 2.12, and what it costs
def pads_alone():
    """takes on a Sample's Filter and Pan, a Clip's FX 1 send, a Slicer's Pitch; one turned by hand later; saved"""
    unit.load(project(unit.xml, pad_slots=PADS_WITH_TAKES))
    unit.play()
    unit.steps(12)
    turns = {10: (0, FILTER, -300), 22: (0, FILTER, 250), 40: (0, PAN, 700), 55: (0, FILTER, 100), 60: (3, PITCH, 5000),
             75: (2, FX1_SEND, 700), 90: (3, PITCH, -3000), 260: (0, PAN, -200)}
    counter, counts, sound = Instructions(unit), [], []
    for block in range(320):
        if block in (4, 110):
            unit.press_rec()
        if block in turns:
            unit.turn_pad(*turns[block])
        if block == 0:
            unit.note(2)                                    # (a Clip's second press would stop it)
        if block % 48 == 0:
            unit.note(0)
            unit.note(3, 36)
        counter.take()
        unit.run(1, sound=sound)
        counts.append(counter.take())
    counter.end()
    lanes = sorted(unit.lanes().items())
    read = [(owner, unit.lane(number)._replace(tag=0), unit.events(number)) for owner, number in lanes]
    engine = [engine_audio for _, engine_audio, _ in counts]
    return {"lanes": digest([(owner, tuple(lane)) for owner, lane, _ in read]),
            "events": digest([(owner, events) for owner, _, events in read]),
            "counts": [len(events) for _, _, events in read], "sound": digest(b"".join(sound)),
            "saved": digest(unit.save().encode()), "engine": [sum(engine), max(engine)],
            "frame": sum(engine_gui for _, _, engine_gui in counts)}


def waiting_frames():
    """a pad's slot that waits for its REC press: LIVE REC's instructions in 64 GUI frames"""
    unit.load(project(unit.xml, pad_slots={0: [mod_slot("panpos", WAITING)]}))
    unit.steps(60)
    counter = Instructions(unit)
    unit.steps(64)
    return counter.take()[2]


def cost_of(what):
    """a take on this, or none: (the audio task's instructions a block over a loop, LIVE REC's own in them)"""
    slots = {"none": {}, "macro": {"macro_slots": [mod_slot("macro1", WAITING)]},
             "pad": {"pad_slots": {0: [mod_slot("panpos", WAITING)]}}}[what]
    unit.load(project(unit.xml, values=[STARTS_AT], **slots))
    unit.play()
    unit.steps(12)

    def move(macro, pan):
        unit.send_macro(0, macro)
        unit.turn_pad(0, PAN, pan)

    record(0, None, {20: lambda: move(800, 300), 50: lambda: move(100, -500)}, 128)
    unit.run(128)
    counter = Instructions(unit)
    unit.run(128, frames=False)
    audio, engine_audio, _ = counter.take()
    lanes = [unit.lane(number) for number in unit.lanes().values()]
    playing = [lane.count for lane in lanes if lane.flags == FLAG_PLAYING]
    return audio // 128, engine_audio // 128, playing


def check_life(muted, stopped, again, clear, armed, long):
    check("a move by hand mutes the take within a GUI frame, the hand is heard; at its next start it plays again, as"
          " recorded",
          muted == (True, {FLAG_PLAYING}, {FLAG_MUTED}, True, {FLAG_PLAYING}, True), muted)
    check("STOP: the hand alone; PLAY: the take from its start, in that block",
          stopped == ({0}, True, {FLAG_PLAYING}, True), stopped)
    check("REC again: the old take plays until the hand moves, then the hand; the new one is those 130 blocks, and"
          " plays",
          again == ({FLAG_PLAYING}, {FLAG_TOUCHED}, 130, True, True), again)
    check("Clear: the hand from the next block on; Empty, the slot keeps its lane",
          clear == (ROW_EMPTY, 0, LANE_BOUND, {0}, True, True), clear)
    check("stopped, REC arms (the strip says so); PLAY starts the take, STOP ends it",
          armed == ((PHASE_ARMED, ROW_ARMED), (PHASE_REC, ROW_REC), PHASE_IDLE, 60, 1), armed)
    check("a move in every block, past one buffer: each is there, and each loop plays what was heard",
          long == (True, True, True, True), long)


def check_lanes(slots, seventeenth, both, pads_only):
    waiting, another, left, in_use, let_go, old_code, trouble = slots
    check("one take a macro: the same slot again keeps its lane, another slot of it gets none; another macro has its"
          " own",
          waiting == ([1, 0, 0], True) and another == (1, True) and left and in_use == ([1, 0, 0], True, 1), slots)
    check("its slot given another Source without a word: the lane is free within 17 frames, the hand is heard, the"
          " pads' stay; the old code is nobody's",
          let_go == (True, True, LANE_FREE, 0) and old_code == ROW_NO_LANE and not trouble, slots)
    full, given, take, playing, trouble = seventeenth
    check('16 lanes on pads: a macro\'s is the 17th, "No lane"; a pad gives one back: the macro has it, and records',
          full == (16, None, ROW_NO_LANE, 0) and given == (16, True, ROW_EMPTY) and take == (1, 60) and playing
          and not trouble, seventeenth)
    (pads, macro, sound), (pads_before, _, sound_before) = both, pads_only
    check("pads and a macro in one take: each its own moves; the pads' takes and their sound are those without the"
          " macro's",
          pads == pads_before and sound == sound_before and len(macro[0]) == 3 and macro[1:] == (TAKE, FLAG_PLAYING)
          and all(len(events) > 1 and rest == [TAKE, FLAG_PLAYING] for events, *rest in pads), (both, pads_only))


def check_file(saved, interrupted, waiting, no_bank2):
    counts, written, another, loaded, same_file, plays, trouble, _ = saved
    check("two macros' takes saved in the EQ's cell with their Amounts and slots; another project: nothing left of"
          " them",
          counts[0] >= 7 and counts[1] == 2 and written == [("macro1", "0", "1000"), ("macro3", "2", "-400")]
          and another == ({}, [], 0), saved[:3])
    check("...loaded: the same takes, event for event; saved again: the same bytes; it plays as recorded",
          loaded == ([LANE_BOUND] * 2, [TAKE] * 2, True, ROW_LENGTH, ROW_LENGTH) and same_file
          and plays == ({FLAG_PLAYING}, True) and not trouble, saved[3:7])
    first, hand_after, seen_flags, trouble = interrupted
    check("...loaded while the song runs, an audio block before the macro has the project's value: that value is not"
          " taken for a move by hand, the take plays on",
          first == (hand_of(OPEN_AT), FLAG_PLAYING) and hand_after == hand_of(SAVED_AT)
          and seen_flags == {FLAG_PLAYING} and not trouble, interrupted)
    check("a slot that waits for its REC press is saved and loaded as it is, its lane reserved",
          waiting == (ROW_EMPTY, [(OWNER_MACRO, IDS_M[1])], True), waiting)
    with_takes, without = no_bank2
    check("without BBEXTRA.BIN a project with such takes opens and plays as one without",
          with_takes == without and with_takes[1:] == (True, []), no_bank2)


def check_cost(now, waiting, none, macro, pad):
    same = [name for name in ("lanes", "events", "counts", "sound", "saved") if now[name] == CYBER212[name]]
    check("no take on a macro: the pads' lanes, their events, the sound and the saved project are 2.12's to the bit",
          len(same) == 5, (now, CYBER212))
    check("...and LIVE REC runs not one instruction more in the audio task, in all or in its dearest block",
          all(here <= before for here, before in zip(now["engine"], CYBER212["engine"])),
          (now["engine"], CYBER212["engine"]))
    frames = (now["frame"], waiting), (CYBER212["frame"], CYBER212["waiting"])
    check("...nor in the GUI frames, takes made and played or a slot waiting for its REC press",
          frames[0][0] <= frames[1][0] and frames[0][1] <= frames[1][1], frames)
    print(f"   LIVE REC a block: no lane {none[1]}, a take on a macro {macro[1]}, on a pad's Pan {pad[1]};"
          f" the whole audio task: {none[0]}, +{macro[0] - none[0]}, +{pad[0] - none[0]}")
    check("a macro's take costs LIVE REC no more than a pad's; with macro.c's reading of it 200 instructions a block"
          " more at most", none[1:] == (0, []) and macro[2] == pad[2] == [3] and 0 < macro[1] <= pad[1]
          and macro[0] - pad[0] <= 200, (none, macro, pad))


def main():
    if sys.argv[1:] == ["pin"]:
        pads, waiting = in_copies([(pads_alone,), (waiting_frames,)])
        print("CYBER212 =", {**pads, "waiting": waiting})
        return
    if not unit.records_macros:
        check("this build has LIVE REC on MAC1 .. MAC4 (liverec_eng.c lr_lane_value)", False)
        done()
    hands = [("bar", 0), ("knob", 1), ("CC", 3)]
    jobs = [(take_by, *hand) for hand in hands]
    jobs += [(filter_sound, False), (filter_sound, True)]
    jobs += [(muted_by_hand,), (stopped_and_played,), (recorded_again,)]
    jobs += [(cleared,), (armed_while_stopped,), (long_take,)]
    jobs += [(lane_of_a_slot,), (seventeenth_lane,), (with_pads, True), (with_pads, False)]
    jobs += [(saved_and_loaded,), (loaded_while_playing,), (waiting_slot,)]
    jobs += [(pads_alone,), (waiting_frames,), (cost_of, "none"), (cost_of, "macro"), (cost_of, "pad")]
    answers = in_copies(jobs)
    for hand, seen in zip(hands, answers):
        check_take(*hand, seen)
    take, hand = answers[3:5]
    check("a pad's Filter on the macro: the take sounds, to the bit, as the hand making the same moves",
          take[0] == hand[0] and take[1] > 100 and (take[2], hand[2]) == ({FLAG_PLAYING}, {0}), (take, hand))
    check_life(*answers[5:11])
    check_lanes(*answers[11:15])
    saved, interrupted, waiting = answers[15:18]
    file = saved[-1]
    no_slots = re.sub(r'<modsource dest="macro\d"[^>]*/>\s*', "", file)
    check_file(saved, interrupted, waiting, in_copies([(without_bank2, file), (without_bank2, no_slots)]))
    check_cost(*answers[18:23])
    done()


main()
