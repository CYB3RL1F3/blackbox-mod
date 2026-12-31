"""LIVE REC takes in a project that Pack or Clean reads (liverec_xml.c). The whole firmware runs with FatFs on a
card (scrfilerig.py), noise in its RAM; the commands are asked for as the Projects page does, stock's code packs the
samples, scr_pack.c the scripts. Projects of 16 takes: a few events, some hundred, over a thousand (written past
the printer, in the arena's chunks), of a loop and of real time.
 - the open one packed, with a sample, a script, both: its preset.xml is the same but for the names of what was moved,
   each take byte for byte, and it has all its takes when it is loaded again after it
 - another one packed while 16 takes play: every block has the same values, the pool's bytes and the sound of a unit
   that packs nothing; no lane is taken, no memory kept
 - with little memory: every take, or the file as it was and "Not enough free memory"
 - a slot that waits for its take, one without one; Clean; a unit that has never had a take"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import base64
import hashlib
import random

from lrecrig import (ENGINE_AT, LANE_BOUND, LANE_BYTES, LANES, LANES_AT, NOTE_RECORDING_AT, PLAYING_AT, PRESS_PLAY,
                     REC_HELD_AT, SONG_STOPS, STATE_AT)
from macrig import par
from scrfilerig import *  # noqa: F401,F403
from scrfilerig import MANAGER, PACK_THIS, Unit, check, end, fwrig, preset, slot, sources, value_of, \
    with_sample, with_slots

SCRIPT, KICK = "\\Scripts\\a.ts", "\\Samples\\kick.wav"
FILES = {SCRIPT: "export default (audio, clock) => clock.beats % 1;\n", KICK: fwrig.wav16(3000)}
TAKE_SETTING, SCRIPT_SETTING = "panpos", "res"
LOOP_TAKE, FREE_TAKE = 0x11, 0x20          # a take's first byte: one loop of the bar; real time
BAR, NO_SEQUENCE, BAR_TICKS = 16, 0xFF, 3840
LETTERS_A_RUN, PRINTED = 448, 4096         # liverec.h LR_SEP_EVERY, LR_XBUF: a longer take has no "'"
LOWEST_ON_HEAP, PERMANENT_END = fwrig.TOP, fwrig.LOW
OWNER_AND_TAKE = slice(8, 40)             # of a lane's bytes
NO_ROOM = ("Project not loaded", "Not enough free memory")
POOL_BYTES = value_of("__builtin_offsetof(struct lr_pool, xbuf)", "liverec.h")
USED_AT = STATE_AT + value_of("__builtin_offsetof(struct lr_state, used)", "liverec.h")
LOAD_AT = STATE_AT + value_of("__builtin_offsetof(struct lr_state, load)", "liverec.h")
LOAD_ASKED = value_of("LR_L_REQ", "liverec.h")
KEPT_AT = STATE_AT + value_of("__builtin_offsetof(struct lr_state, xml)", "liverec.h")

unit = None                                # each scene has it in a process of its own


# --------------------------------------------------------------------------------------------------- takes and projects
def varint(value):
    out = b""
    while value >= 0x80:
        out += bytes([value & 0x7F | 0x80])
        value >>= 7
    return out + bytes([value])


def zigzag(difference):
    difference = (difference + 0x80000000) % 0x100000000 - 0x80000000
    return ((difference << 1) ^ (difference >> 31)) & 0xFFFFFFFF


def take(seed, events):
    """a slot's source with a take in it, as the firmware writes it"""
    rng, first = random.Random(seed), LOOP_TAKE if events < 10 else FREE_TAKE
    places = sorted(rng.sample(range(1, BAR_TICKS), events - 1))
    if first == LOOP_TAKE:
        data = bytes([first, BAR]) + varint(BAR_TICKS) + varint(0) + varint(events)
    else:
        data = bytes([first, NO_SEQUENCE]) + varint(0) + varint(BAR_TICKS) + varint(events)
    place, bits = 0, 0
    for at in [0] + places:
        value = struct.unpack("<I", struct.pack("<f", rng.random()))[0]
        data += varint(at - place) + varint(zigzag(value - bits))
        place, bits = at, value
    data += struct.pack("<H", sum(data) & 0xFFFF)
    letters = base64.urlsafe_b64encode(data).rstrip(b"=").decode()
    if len(letters) + len(letters) // LETTERS_A_RUN + 3 < PRINTED:
        letters = "'".join(letters[at:at + LETTERS_A_RUN] for at in range(0, len(letters), LETTERS_A_RUN))
    return "lv" + letters


def takes(count=LANES, events=(4, 300, 4, 1200), seed=0):
    return [take(seed + n, events[n % len(events)]) for n in range(count)]


def song(sources_of_pads, script=False, sample=False):
    """a project with one of these on each pad, in the order of its file: column by column"""
    slots = {(0, n % 4, n // 4, 0): [slot(source, TAKE_SETTING)] for n, source in enumerate(sources_of_pads)}
    if script:
        slots.setdefault((0, 3, 3, 0), []).append(slot("js:" + SCRIPT, SCRIPT_SETTING))
    text = with_slots(unit.blank, slots)
    return with_sample(text, 3, 2, KICK) if sample else text


def takes_of(text):
    return [source for source in sources(text) if source.startswith("lv")]


def without_names(text):
    """a project's text but for what Pack changes: where its samples and scripts are"""
    return re.sub(r'(filename|src)="(js:)?[^"]*(\.wav|\.ts)"', r'\1="\2"', text)


# ------------------------------------------------------------------------------------------------------- the unit's own
def memory_of(at, bytes_there):
    return bytes(unit.uc.mem_read(at, bytes_there))


def pool():
    return unit.r32(unit.j3 + STATE_AT)


def lanes_in_use():
    return unit.r32(unit.j3 + USED_AT)


def lanes_with_takes():
    """how many lanes are a slot's, and have a take"""
    lanes = [memory_of(pool() + LANES_AT + LANE_BYTES * n, 17) for n in range(LANES)] if pool() else []
    return sum(lane[9] == LANE_BOUND and lane[16] == 1 for lane in lanes)


def lanes_and_events():
    """whose every lane is, its take, and all the events; not what moves while it plays: its value, its place"""
    lanes = [memory_of(pool() + LANES_AT + LANE_BYTES * n, LANE_BYTES)[OWNER_AND_TAKE] for n in range(LANES)]
    events_at = LANES_AT + LANE_BYTES * LANES
    return lanes, memory_of(pool() + events_at, POOL_BYTES - events_at)


def audio_answers():
    """a load's first take waits until the audio task has let go of the old project's lanes (lr_lane_load). On the unit
    that task interrupts it; here an audio block has to be let in"""
    asked = unit.j3 + LOAD_AT

    def let_in():
        if memory_of(asked, 1)[0] == LOAD_ASKED or unit.s.skip_yield:
            unit.s._yield()

    if "lr_lane_load" in unit.S:
        unit.hook(unit.S["lr_lane_load"], let_in)


def saved_song(*what, **more):
    """such a project on the card as the firmware itself has saved it, and open -> its text"""
    unit.load("Song", song(*what, **more))
    return unit.save()


# --------------------------------------------------------------------------------------------------------------- scenes
def packed(script, sample):
    """the open project -> its file is the same but for the names; those; the takes in it before and after; the lanes
    once it is loaded again; the takes saved from there; nothing is left on the heap"""
    want = takes()
    before = saved_song(want, script=script, sample=sample)
    heap = unit.r32(LOWEST_ON_HEAP)
    unit.pack("Song")
    after = unit.text(preset("Song"))
    again = unit.save()
    moved = [name for name in re.findall(r'"((?:js:)?\.\\[^"]+)"', after)]
    whole = [takes_of(text) == want for text in (before, after)]
    again = takes_of(again) == want
    unit.steps(20, gui=True)
    given_back = unit.r32(LOWEST_ON_HEAP) >= heap and not unit.r32(unit.j3 + KEPT_AT)
    return without_names(before) == without_names(after), sorted(moved), whole, lanes_with_takes(), again, given_back


def play():
    """PLAY; no sequence plays, so stock would stop the song at its end"""
    engine = unit.r32(ENGINE_AT)
    unit.uc.mem_write(engine + REC_HELD_AT, b"\0")
    unit.uc.mem_write(engine + NOTE_RECORDING_AT, b"\0\0")
    unit.gui(PRESS_PLAY, engine)
    for function in SONG_STOPS:
        unit.e.stub(function)
    unit.uc.ctl_flush_tb()
    unit.steps(10, gui=True)


def played(packs):
    """16 takes play, another project with 16 takes, a sample and a script is packed or not -> what each block left"""
    before = saved_song(takes(), script=True, sample=True)
    unit.load("Mine", song(takes(seed=100)))
    play()
    if packs:
        unit.gui(PACK_THIS, MANAGER, "Song")
    log, values = [], set()
    for _ in range(260):
        unit.step(gui=True)
        lanes = memory_of(pool() + LANES_AT, LANE_BYTES * LANES)
        values.add(tuple(lanes[LANE_BYTES * n + 4:LANE_BYTES * n + 8] for n in range(LANES)))
        block = memory_of(pool(), POOL_BYTES) + memory_of(unit.j3 + USED_AT, 4) + unit.s.out()
        log.append(hashlib.sha1(block).hexdigest())
    playing = all(lanes[LANE_BYTES * n + 19] & 1 for n in range(LANES))
    is_running = memory_of(unit.r32(ENGINE_AT) + PLAYING_AT, 1) == b"\1"
    after = unit.text(preset("Song"))
    return log, len(values), playing and is_running, takes_of(after) == takes(), after != before


def with_room(room):
    """a project whose takes are most of its file, packed with that much memory free -> "all", its takes are whole;
    "as it was", with what is told"""
    want = takes(events=(1500,))
    before = saved_song(want, sample=True)
    unit.load("New")
    unit.new_messages()
    end_of_permanent = unit.r32(PERMANENT_END)
    unit.e.w32(PERMANENT_END, unit.r32(LOWEST_ON_HEAP) - room)
    heap = unit.r32(LOWEST_ON_HEAP)
    unit.pack("Song")
    unit.steps(20, gui=True)
    unit.e.w32(PERMANENT_END, end_of_permanent)
    after, messages = unit.text(preset("Song")), unit.new_messages()
    result = "all" if takes_of(after) == want and after != before else "as it was" if after == before else "lost"
    return result, messages, unit.r32(LOWEST_ON_HEAP) >= heap and not unit.r32(unit.j3 + KEPT_AT), len(before)


def without_takes():
    """slots that wait for their take, one that has none; on a unit that has never had a take"""
    odd = ["lv.", "lv", "lv.", take(1, 4)]
    unit.put(preset("Song"), song(odd, sample=True))
    permanent = unit.r32(PERMANENT_END)
    unit.pack("Song")
    text = unit.text(preset("Song"))
    return takes_of(text) == odd, ".\\kick.wav" in text, pool(), unit.r32(PERMANENT_END) == permanent


def cleaned():
    """Clean, with 16 takes open and with none -> its file is the same, no lane is taken"""
    before = saved_song(takes(), sample=True)
    unit.load("Mine", song(takes(seed=100)))
    lanes = lanes_and_events()
    unit.clean("Song")
    same_lanes = lanes_and_events() == lanes
    unit.load("New")
    unit.clean("Song")
    return unit.text(preset("Song")) == before, same_lanes, lanes_in_use()


def packed_often():
    """no project with a take is open: Pack again and again takes no lane, no memory"""
    saved_song(takes())
    unit.load("New")
    free = unit.free
    for _ in range(3):
        unit.pack("Song")
    unit.steps(20, gui=True)
    return lanes_in_use(), unit.free == free, takes_of(unit.text(preset("Song"))) == takes()


# --------------------------------------------------------------------------------------------------------------- checks
def check_packed():
    moved = {(False, True): [".\\kick.wav"], (True, False): ["js:." + SCRIPT],
             (True, True): [".\\kick.wav", "js:." + SCRIPT]}
    for (script, sample), seen in zip(moved, par(packed, list(moved), 2)):
        with_what = " and ".join(["a script"] * script + ["a sample"] * sample)
        same, names, whole, lanes, again, given_back = seen
        check(f"16 takes and {with_what} packed: the file is the same but for the names, take for take",
              same and names == moved[script, sample] and whole == [True, True], seen)
        check("...loaded again after it: the 16 takes are there, and saved as they were; the memory is back",
              lanes == LANES and again and given_back, seen)


def check_played():
    quiet, busy = par(played, [(False,), (True,)], 2)
    log, values, playing, whole, written = busy
    first = next((n for n, (one, other) in enumerate(zip(quiet[0], log)) if one != other), None)
    check("16 takes play while another project is packed: each block has the lanes and the sound of a unit that packs"
          " nothing", first is None and values > 20 and playing and quiet[1:3] == (values, True), (first, busy[1:]))
    check("...and that project has its 16 takes, its sample and its script", whole and written, busy[1:])


def check_room():
    rooms = [900_000, 500_000, 350_000, 200_000]
    seen = par(with_room, [(room,) for room in rooms], 2)
    ends = [result for result, *_ in seen]
    check(f"with less and less memory, a file of {seen[0][3]:,} bytes: all of it or as it was, never less",
          set(ends) == {"all", "as it was"} and ends == sorted(ends), ends)
    check("...and that is told", all(messages == ([] if result == "all" else [NO_ROOM])
                                     for result, messages, *_ in seen), [x[:2] for x in seen])
    check("...the memory is back each time", all(given_back for *_, given_back, _ in seen), seen)


def main():
    global unit
    unit = Unit(FILES, needs_scripts=False)
    unit.plenty_of_room()
    audio_answers()
    unit.blank = unit.save()
    check_packed()
    check_played()
    check_room()
    odd, clean, often = (par(scene, [()])[0] for scene in (without_takes, cleaned, packed_often))
    check("slots that wait for their take, one without one, on a unit that has had none: as they were, no memory is"
          " taken for lanes", odd == (True, True, 0, True), odd)
    check("Clean writes nothing and takes no lane", clean == (True, True, 0), clean)
    check("Pack again and again: no lane, no memory is kept, the takes are whole", often == (0, True, True), often)
    end()


if __name__ == "__main__":
    main()
