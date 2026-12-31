"""The rig of test_macro_lrec.py: macrig.py's unit (the whole firmware, noise at power-on, real touches, encoder turns
and MIDI bytes) with the transport, the REC button, LIVE REC's lanes read out of the pool, and projects whose macros and
pads have LIVE REC slots."""
import re
import struct
from collections import namedtuple

from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE

import fwrig
import macrig
import page2rig
from macrig import APP, EQ, IDS_M, SCRATCH, fxcell
from padfxrig import Unit as PadUnit

# stock's engine (liverec_eng.c E_*) and the functions of its transport
ENGINE_AT = 0x2400A9C0 + 0x9A74
PLAYING_AT, NOTE_RECORDING_AT, REC_HELD_AT = 0x38, 0x143, 0x128D4
PRESS_PLAY, PRESS_REC = 0x08051EB8, 0x080524CC
SONG_STOPS = (0x08069A94, 0x08052010)
SET_PARAM, CELL_REFERENCE = 0x0809FA50, 0x080EAF38
NAME_PROJECT, PROJECT_NAME_AT = 0x08090704, 0x2BC
PADS_AT = APP + 0x1840                                      # the first pad's store

# liverec.h
PHASE_IDLE, PHASE_ARMED, PHASE_REC = range(3)
FLAG_PLAYING, FLAG_MUTED, FLAG_TOUCHED = 1, 2, 4
ROW_EMPTY, ROW_ARMED, ROW_REC, ROW_NO_LANE, ROW_LENGTH = 0, 1, 2, 5, 6
LANE_FREE, LANE_BOUND, LANE_RESERVED = 0, 2, 3
CODE_WAITING = 0x207F
OWNER_MACRO, OWNER_PAD = 0x300, 0x100
LANES, LANE_BYTES, EVENT_BYTES = 16, 128, 8
CHUNKS_A_BUFFER = 48

# the settings
FILTER, PAN, PITCH, FX1_SEND = 0xC8, 0x62, 0x5C, 0xD9
FRAME_BLOCKS = 6                                            # audio blocks a GUI frame, about


def header_value(expression, header="liverec.h"):
    return page2rig.cvalue(expression, header)


STATE_AT = header_value("J3_LREC")
LANES_AT = header_value("offsetof(struct lr_pool, lane)")
BUFFERS_AT = header_value("offsetof(struct lr_pool, ev)")
ARENA_AT = header_value("offsetof(struct lr_pool, _r[4])")
CHUNK_LIST_AT = header_value("offsetof(struct lr_arena, list)")
CHUNKS_AT = header_value("offsetof(struct lr_arena, ch)")
BUFFER_EVENTS = header_value("LR_CAP")
CHUNK_EVENTS = header_value("LR_CHUNK")
HAND_AT = header_value("J3_MAC + offsetof(struct mac, to)", "macro.h")

Block = namedtuple("Block", "phase hand heard flags")
Lane = namedtuple("Lane", "tag value generation bound slot cc_slots owner setting take loops clock flags length start "
                          "buffer count serial")
LANE_FORMAT = "<IfBBBBHHBBBBIIHHI"


class Unit(macrig.Screen):
    """a CYBERBOX with a song running, its REC button and its LIVE REC lanes"""
    _lanes_first = PadUnit._lanes_first

    def __init__(self, b2live=True):
        self.b2live, self.beat = b2live, 0
        super().__init__(b2live=b2live)
        self.state = self.j3 + STATE_AT
        self.records_macros = "lr_lane_value" in self.sym

    @property
    def sym(self):
        """the mod's functions: {name: address}"""
        return self.e.sym

    def load(self, xml):
        waiting = self._lanes_first()
        super().load(xml)
        if waiting:
            self.uc.hook_del(waiting)

    def load_interrupted(self, xml, macro):
        """the project opened while the song runs, an audio block inside every GUI frame: after LIVE REC's look at the
        lanes (lr_frame) and before the macros' at their settings (mac_look), as the audio task interrupts the GUI on
        the unit. The place is fxs_frame's first instruction, between the two (wt_poll_b2).
        -> (the macro's hand, its lane's flags) as each such block ended, from the first that found the lane bound"""
        seen = []

        def interrupt(*_):
            back_from_audio, lane = self.s.skip_yield, self.lane(self.macro_lane(macro))
            if back_from_audio and lane.bound == LANE_BOUND:
                seen.append((self.hand(macro), lane.flags))
            self.s._yield()

        place = self.sym["fxs_frame"] & ~1
        hook = self.uc.hook_add(UC_HOOK_CODE, interrupt, begin=place, end=place)
        self.uc.ctl_flush_tb()
        self.load(xml)
        self.uc.hook_del(hook)
        return seen

    def save(self):
        named, _ = self.s.call(NAME_PROJECT, self.r32(fwrig.DISK_OBJ + PROJECT_NAME_AT), PADS_AT)
        ran, one_file, xml = self.s.save_project()
        assert named and ran and one_file, self.s.b.crashes
        return xml.decode()

    def mod_call(self, name, *arguments):
        """a function of the mod, called as the GUI task does -> what it returns"""
        ran, result = self.s.call(self.sym[name] | 1, *arguments)
        assert ran, self.s.b.crashes
        return result

    # ---- the transport
    def engine(self):
        return self.r32(ENGINE_AT)

    def engine_set(self, offset, data):
        self.uc.mem_write(self.engine() + offset, data)

    def play(self):
        """PLAY, from the start. The rig's boot leaves REC held and stock's note recording on; no sequence plays, so
        stock would stop the song at its end"""
        self.engine_set(REC_HELD_AT, b"\0")
        self.engine_set(NOTE_RECORDING_AT, b"\0\0")
        assert self.s.call(PRESS_PLAY, self.engine(), on="audio")[0]
        for function in SONG_STOPS:
            self.e.stub(function)
        self.uc.ctl_flush_tb()

    def stop(self):
        self.engine_set(PLAYING_AT, b"\0")

    def resume(self):
        self.engine_set(PLAYING_AT, b"\1")

    def press_rec(self):
        for held in (1, 0):
            assert self.s.call(PRESS_REC, self.engine(), held, on="audio")[0]

    # ---- the lanes
    def read_float(self, address):
        return struct.unpack("<f", self.uc.mem_read(address, 4))[0]

    def phase(self):
        return self.r8(self.state + 8)

    def reserved(self):
        """the lanes reserved or in use, a bit each"""
        return self.r32(self.state + 4)

    def lane(self, number):
        """a lane as it is in the pool; None, no lane: all zeros"""
        if number is None:
            return Lane(*[0] * len(Lane._fields))
        address = self.r32(self.state) + LANES_AT + LANE_BYTES * number
        return Lane(*struct.unpack(LANE_FORMAT, self.uc.mem_read(address, struct.calcsize(LANE_FORMAT))))

    def lanes(self):
        """{(owner, setting): lane number} of those bound or reserved"""
        if not self.r32(self.state):
            return {}
        read = [(self.lane(number), number) for number in range(LANES)]
        return {(lane.owner, lane.setting): number for lane, number in read if lane.bound}

    def macro_lane(self, macro):
        return self.lanes().get((OWNER_MACRO, IDS_M[macro]))

    def events(self, number):
        """a take's events: (position, the hand)"""
        pool, lane = self.r32(self.state), self.lane(number)
        arena = self.r32(pool + ARENA_AT)
        buffer = pool + BUFFERS_AT + EVENT_BYTES * lane.buffer * BUFFER_EVENTS
        found = []
        for event in range(lane.count):
            address = buffer + EVENT_BYTES * event
            if event >= BUFFER_EVENTS:
                part, rest = divmod(event - BUFFER_EVENTS, CHUNK_EVENTS)
                chunk = self.r8(arena + CHUNK_LIST_AT + CHUNKS_A_BUFFER * lane.buffer + part)
                address = arena + CHUNKS_AT + EVENT_BYTES * (chunk * CHUNK_EVENTS + rest)
            found.append(struct.unpack("<If", self.uc.mem_read(address, EVENT_BYTES)))
        return found

    # ---- a macro and its slots
    def slot_code(self, macro, slot=0):
        """the Source in a macro's slot, 0 none"""
        found = [source for _, source, setting, place in self.fxslots(EQ) if (setting, place) == (IDS_M[macro], slot)]
        return found[0] if found else 0

    def take_row(self, macro, slot=0):
        """what the Take row of a macro's slot says (ROW_*)"""
        return self.mod_call("lr_ui_state", self.slot_code(macro, slot), OWNER_MACRO, IDS_M[macro], slot)

    def strip_mark(self, macro):
        return self.mod_call("mac_rec_mark", macro)

    def hand(self, macro):
        """where the macro is sent, 0 .. 1"""
        return self.read_float(self.j3 + HAND_AT + 4 * macro)

    def put_hand(self, macro, value):
        """the macro sent there with no GUI frame between"""
        self.uc.mem_write(self.j3 + HAND_AT + 4 * macro, struct.pack("<f", value))

    def send_macro(self, macro, value):
        """the macro moved to 0 .. 1000, as a bar, a knob and a CC end"""
        self.mod_call("mac_set", macro, value)

    def turn_pad(self, pad, setting, value):
        """a pad's knob, as its page's turn sets it"""
        message = SCRATCH + 0x800
        self.uc.mem_write(message, struct.pack("<IHH", CELL_REFERENCE, (pad >> 2) << 4 | pad & 3, 0))
        assert self.s.call(SET_PARAM, APP, message, setting, value & 0xFFFFFFFF)[0], self.s.b.crashes

    def note(self, pad, key=60):
        self.s.pad_msg(0x42, pad >> 2, pad & 3, key, 100)

    # ---- time
    def run(self, blocks, moves=None, macro=0, lane=None, sound=None, frames=True):
        """audio blocks one by one with a GUI frame every FRAME_BLOCKS; moves: {block: called before it}; sound: a list
        that gets each block's output -> a Block each. The hand is read as the block starts: the GUI's own moves come
        after the audio's block and are heard in the next"""
        log = []
        for block in range(blocks):
            if moves and block in moves:
                moves[block]()
            hand = self.hand(macro)
            assert self.s.step(gui=frames and self.beat % FRAME_BLOCKS == 0), self.s.b.crashes
            self.beat += 1
            if sound is not None:
                sound.append(self.s.out())
            flags = 0 if lane is None else self.lane(lane).flags
            log.append(Block(self.phase(), hand, self.heard(macro), flags))
        return log

    def trouble(self):
        return self.s.b.crashes + self.s.b.wild


class Instructions:
    """counts what the audio task runs, and LIVE REC's engine (liverec_eng.c) in the audio and the GUI tasks"""

    def __init__(self, unit):
        self.unit, self.sizes = unit, {}
        self.low, self.high = self.engine_code()
        self.audio = self.engine_audio = self.engine_gui = 0
        self.hook = unit.uc.hook_add(UC_HOOK_BLOCK, self.count)
        unit.uc.ctl_flush_tb()

    @staticmethod
    def engine_code():
        """where the linker put liverec_eng.o"""
        with open("out/cave.map") as listing:
            words = [line.split() for line in listing if line.rstrip().endswith("out/obj/liverec_eng.o")]
        _, start, size = next(line[:3] for line in words if line[0] == ".text")
        return int(start, 16), int(start, 16) + int(size, 16)

    def length(self, address, size):
        """the instructions of a block of code"""
        if (address, size) not in self.sizes:
            code = bytes(self.unit.uc.mem_read(address, size))
            self.sizes[address, size] = sum(1 for _ in self.unit.dis.disasm_lite(code, address)) or 1
        return self.sizes[address, size]

    def count(self, _uc, address, size, _data):
        stage, own = self.unit.s.b.stage, self.low <= address < self.high
        if stage == "audio":
            length = self.length(address, size)
            self.audio += length
            self.engine_audio += length if own else 0
        elif stage == "gui" and own:
            self.engine_gui += self.length(address, size)

    def take(self):
        """(the audio task's, the engine's in it, the engine's in the GUI task) since the last call"""
        counted = self.audio, self.engine_audio, self.engine_gui
        self.audio = self.engine_audio = self.engine_gui = 0
        return counted

    def end(self):
        self.unit.uc.hook_del(self.hook)


def mod_slot(setting, source, slot=0, amount=1000, more=""):
    """a slot's line of preset.xml; "lv.": LIVE REC picked, waiting for its REC press"""
    return f'<modsource dest="{setting}" src="{source}" slot="{slot}" amount="{amount}"{more}/>\n'


def project(xml, macro_slots=(), pad_slots=None, values=()):
    """the rig's nine pads with these slots ({pad: lines}) and the macros at these values"""
    xml = fxcell(xml, EQ, {f"macro{macro + 1}": value for macro, value in enumerate(values) if value})
    cell = re.search(rf'<cell row="{EQ}" layer="3".*?</cell>', xml, re.S).group(0)
    xml = xml.replace(cell, cell.replace("</cell>", "".join(macro_slots) + "</cell>"))
    for pad, lines in (pad_slots or {}).items():
        place = rf'<cell row="{pad >> 2}" column="{pad & 3}" layer="0".*?(?=<slices)'
        cell = re.search(place, xml, re.S).group(0)
        xml = xml.replace(cell, cell + "".join(lines))
    return xml


def in_copies(jobs, wide=3):
    """[(function, its arguments ..)] each in a copy of this process -> their answers"""
    return macrig.par(lambda function, *arguments: function(*arguments), jobs, wide)
