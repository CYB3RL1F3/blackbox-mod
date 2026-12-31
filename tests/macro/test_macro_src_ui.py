"""The sources of a macro on the screen (2.13; src/seqs/seqpage.c's own list, maclfo.c): the MOD page of MAC1 .. MAC4 and
the page of its LFO. The whole firmware, noise at power-on, real touches and encoder turns, what the glass shows. (What
an LFO and a take do: test_macro_lfo.py, test_macro_lrec.py.)
- Its Source list, on each of its three slots: none, CC, LFO, MOD SEQ, LIVE REC, SCRIPT, EXP1, EXP2, PUMP, LINR, in this order;
  a row chosen by the encoder or by a tap, each source picked by its encoder, up, down and past both ends: the slot's
  code, the row's name, the rows under it: Seq and Glide, Take, Pad 1 .. 16. The Amount stays; LIVE REC makes 100 % of
  0, and gives the 0 back when it is left.
- The source a slot has, picked again, changes nothing: its Seq and Glide, its Pad, its take. Another of EXP1 .. LINR
  keeps the Pad.
- "..." stands at the end of a row that says LFO and of no other, scrolls with it, by encoder and by finger, and is
  never on the header. Let go on it, the page of that macro's LFO; the rest of the row chooses the row; slid off, a
  second finger: nothing. A page longer than the screen stays where it was scrolled to.
- The LFO's page: Wave, Rate, Trig, Offset: knob, needle and text pixel for pixel a pad's LFO+ page's at every value of
  their lists, the same turns the same steps; each writes its part of the macro's one number and no other; a number
  changed elsewhere, or a project loaded with the page up, is on the glass, which is what a full redraw draws.
- LFO, lit, and BACK go to the MOD page, its row, its picture; the last button to the next macro's LFO, 1, 2, 3, 4, 1;
  any other key and screen leave it as the MOD page is left, a finger still on a knob too; a Learn that waited is off,
  and works after it. A pad's MOD page: the same pixels, the same instructions a frame, before and after.
- Its memory: 12,848 bytes, zeroed, once, at the first opening only, with 64 KB left after it: less, and the three
  squares are grey and open nothing until there is room again.
- Costs: its opening no dearer than the MOD page's (the first since power-on 1.5 of it), a knob turned a third of a
  pad's LFO+ page's, at rest less than there."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from unicorn import UC_HOOK_CODE

from macrig import *

# the MOD view (seqpage.c), its list widget, a row of it, a row's value
VIEW_LEARN, VIEW_LAST, VIEW_LIST = 0x9E54, 0x3AC, 0x5B0
LIST_COUNT, LIST_ROW, LIST_CHOSEN = 0x9868, 0x986C, 0x9884
ROWS, ROW_BYTES, ROW_ID, ROW_VALUE = 0xE8, 0x328, 0x324, 0x38
VALUE_NOW, VALUE_TEXT, VALUE_COUNT, VALUE_NAMES = 0x38, 0x9C + 0x31, 0x154, 0x158
BUTTON_TEXT, BUTTON_LIT, HIDDEN = 0x65, 0x96, 0x30
SOURCE, AMOUNT, SEQ, GLIDE = 0x54, 0x52, 0x1F2, 0x1F3        # the rows' settings
MSG_PICKED, MSG_TAG = 0x3C, 0x080CFBA4
# stock's page of eight knobs
KNOB_FIRST, KNOB_BYTES, KNOB_VALUE, KNOB_TEXT, KNOB_NAME, KNOB_CHOSEN = 0x40, 0x3D0, 0x98, 0xD1, 0x229, 0x3160
KNOBS_NEW, PAGE_BYTES = 0x080A8428, 0x3230
PERMANENT, HEAP, ROOM_LEFT = 0x2400008C, 0x24000088, 0x10000

NAMES = ["none", "CC", "LFO", "MOD SEQ", "LIVE REC", "SCRIPT", "EXP1", "EXP2", "PUMP", "LINR"]
CODES = [0, 0x8000, 4, 0x4000, 0x207F, 0x1110, 0x12, 0x11, 0x10, 0xF]
CC, LFO, MOD_SEQ, LIVE_REC, SCRIPT, EXP1, EXP2 = range(1, 8)
TAKE_FROM_ZERO, NO_LANE = 0x20BF, 0x203F                     # LIVE REC picked at Amount 0; a slot that gets no take
LFO_IDS = (0x77, 0x7E, 0x81, 0x117)                          # macro.h P_MACL1 ..
PAD_LFO2 = range(0x1A9, 0x1AD)                               # lfo.c: Wave, Rate, Trig, Offset
LFO_CODE, START = 4, (5, 5, 0, 0)                            # Sine+, 1 bar, Free, 0 %
DOTS = (296, 165)                                            # the "..." of the first row
BLACK, GREY, INK, FAINT = 14, 1, 3, 17
SCR_MOD, SCR_MUTE = 0x13, 0x2F
TITLE_BAR = 20 * W                                           # its CPU and RAM move by themselves


def seq_code(number, glide):
    return 0x4000 | glide << 5 | number


def exp_code(shape, pad):
    """shape 0 .. 3, EXP1 .. LINR, of pad 1 .. 16"""
    return 0x1000 | shape << 4 | pad - 1 if pad > 1 else 0x12 - shape


def lfo_number(wave, rate, trig, offset):
    return (wave ^ 5) | (rate ^ 5) << 4 | trig << 8 | offset << 10


def lfo_parts(number):
    return [(number & 15) ^ 5, (number >> 4 & 15) ^ 5, number >> 8 & 3, number >> 10]


class Pages(Screen):
    """the unit, with what the tests here do and read on a macro's MOD page and on its LFO's page"""

    def __init__(self):
        super().__init__()
        self.built = "mac_page_open" in self.e.sym
        if not self.built:
            return
        self.view = self.gui + P2.MV
        self.list = self.view + VIEW_LIST
        self.page_pointer = self.j3 + P2.cvalue("J3_MAC + offsetof(struct mac, page)", "macro.h")
        self.seq_mask = self.j3 + P2.cvalue("J3_STEPMOD", "j3.h")

    # ---- the project's EQ record
    def store_slots(self, slots):
        """the macros' slots [(amount, code, macro, slot)], as a load leaves them"""
        packed = [struct.pack("<iHHhH", amount, code, IDS_M[macro], index, 0) for amount, code, macro, index in slots]
        self.uc.mem_write(self.r32(row(EQ) + 0x10), b"".join(packed))
        self.uc.mem_write(row(EQ) + 0x14, struct.pack("<H", len(slots)))

    def slot(self, macro, index):
        """(Amount, code)"""
        for amount, code, setting, n in self.fxslots(EQ):
            if (setting, n) == (IDS_M[macro], index):
                return amount, code
        return 0, 0

    def number(self, macro):
        """the macro's LFO, as the record holds it"""
        entries = self.r32(row(EQ) + 4)
        for n in range(self.r16(row(EQ) + 10)):
            if self.r16(entries + 8 * n) == LFO_IDS[macro]:
                return self.r32(entries + 8 * n + 4)
        return 0

    def store_number(self, macro, number):
        assert self.s.call(self.e.sym["mac_lfo_set"] | 1, macro, number)[0]

    # ---- its MOD page
    def row_at(self, n):
        return self.list + ROWS + ROW_BYTES * n

    def rows(self):
        """the page's rows: (setting, value, text)"""
        out = []
        for n in range(self.r32(self.list + LIST_COUNT)):
            value = self.row_at(n) + ROW_VALUE
            out.append((self.r16(self.row_at(n) + ROW_ID), self.r32(value + VALUE_NOW), self.cstr(value + VALUE_TEXT)))
        return out

    def source_lists(self):
        """each Source row's own list: what its encoder goes through"""
        out = []
        for n, (setting, _, _) in enumerate(self.rows()):
            value = self.row_at(n) + ROW_VALUE
            if setting == SOURCE:
                names = self.r32(value + VALUE_NAMES)
                out.append([self.cstr(self.r32(names + 4 * i)) for i in range(self.r32(value + VALUE_COUNT))])
        return out

    def chosen(self):
        return self.r32(self.list + LIST_ROW)

    def source_row(self, index):
        return [n for n, line in enumerate(self.rows()) if line[0] == SOURCE][index]

    def row_rect(self, n):
        return self.rect(self.row_at(n))

    def hidden(self, n):
        return self.r8(self.row_at(n) + HIDDEN)

    def open_mod(self, macro, solo=0):
        self.to(solo)
        self.dots(macro)
        assert self.title() == f"MOD: MAC{macro + 1}", self.title()

    def choose(self, n):
        """row n, by the first encoder"""
        for _ in range(40):
            if self.chosen() == n:
                return
            self.enc(0, 440 if self.chosen() < n else -440)
        raise AssertionError((self.chosen(), n))

    def tap_dots(self, n):
        """the "..." of row n"""
        self.tap(DOTS[0], self.row_rect(n)[1] + 14, 6)

    def pick_again(self, index, picked):
        """a row of the list picked on a slot's Source, whatever it says now: the row's own message to the page"""
        n = self.source_row(index)
        self.w32(self.list + LIST_ROW, n)
        self.w32(self.list + LIST_CHOSEN, n)
        message = struct.pack("<HHIHHiii", MSG_PICKED, 0, MSG_TAG, 0, 0, picked, SOURCE, 0)
        self.uc.mem_write(SCRATCH + 0x7C0, message)
        told = self.r32(self.r32(self.view) + 0x30)
        assert self.s.call(told, self.view, SCRATCH + 0x7C0)[0], self.s.b.crashes
        self.steps(4)

    # ---- its LFO's page
    def open_lfo(self, macro, solo=0):
        self.store_slots([(1000, LFO_CODE, macro, 0)])
        self.open_mod(macro, solo)
        self.tap(*DOTS, 6)
        assert self.title() == f"MAC{macro + 1} LFO", self.title()

    def lfo_knob(self, i):
        return self.r32(self.page_pointer) + KNOB_FIRST + KNOB_BYTES * i

    def lfo_values(self):
        return [self.r32(self.lfo_knob(i) + KNOB_VALUE) for i in range(4)]

    def lfo_texts(self):
        return [self.cstr(self.lfo_knob(i) + KNOB_TEXT) for i in range(4)]

    def lfo_names(self):
        """the names of the knobs that are there"""
        there = [i for i in range(8) if not self.r8(self.lfo_knob(i) + HIDDEN)]
        return [self.cstr(self.lfo_knob(i) + KNOB_NAME) for i in there]

    def lfo_chosen(self):
        return self.r32(self.r32(self.page_pointer) + KNOB_CHOSEN)

    def dial(self, knob):
        """a knob's dial, needle and text on the glass, about its middle"""
        x, y, width, height = self.rect(knob)
        return self.crop((x + 4, y + height // 2 - 20, width - 8, 41))

    def open_pad_lfo(self, parts):
        """the LFO+ page of the sample pad, its LFO 2 at these settings"""
        self.show("sample", 2, 0)
        store = self.store()
        for n in range(self.r16(store + 0xA)):
            entry = self.r32(store + 4) + 8 * n
            if self.r16(entry) in PAD_LFO2:
                self.uc.mem_write(entry + 4, struct.pack("<i", parts[self.r16(entry) - PAD_LFO2[0]]))
        self.show("sample", 2, 1)
        assert self.vals()[:4] == list(parts), self.vals()

    # ---- the glass
    def whole(self):
        """what is on the glass is what a full redraw draws"""
        seen = self.pic()[TITLE_BAR:]
        return self.redrawn()[TITLE_BAR:] == seen

    def header(self):
        """the header's pixels; its whites are one: Learn off, on, once lit"""
        return self.pic()[TITLE_BAR:58 * W].replace(b"\x0f", b"\3").replace(b"\x11", b"\3")

    def buttons(self):
        """the header's two buttons, and Learn's place lit"""
        texts = [self.cstr(self.view + at + BUTTON_TEXT) for at in (VIEW_LEARN, VIEW_LAST)]
        return texts, self.r8(self.view + VIEW_LEARN + BUTTON_LIT)

    def bad(self):
        return self.s.b.crashes + self.s.b.wild


u = Pages()
if not u.built:
    check("this build has a macro's own sources on its MOD page (maclfo.c)", False)
    done()


# ---- the list
def names_of(macro):
    u.open_mod(macro)
    return u.source_lists()


def rows_under(index):
    """the rows between a slot's Source and its Amount; a Pad row by its name"""
    lines, first = u.rows(), u.source_row(index) + 1
    count = [line[0] for line in lines[first:]].index(AMOUNT)
    return lines[first:first + count]


def right_under(picked, under):
    """the rows under a source just picked are its own"""
    if picked == MOD_SEQ:
        return under == [(SEQ, 0, "None")]
    if picked == LIVE_REC:
        return len(under) == 1 and under[0][2] not in ("", "No lane")
    if picked == SCRIPT:
        return len(under) == 1 and under[0][1:] == (0, "none")
    if picked >= EXP1:
        return len(under) == 1 and under[0][1:] == (0, "1")
    return under == []


def pick_all(macro, index, amount, by_finger):
    """a slot's Source turned a row at a time to the last, past it, back, past none; -> what was wrong"""
    beside = (300, CODES[CC] | 7, macro, (index + 1) % 3)
    u.store_slots(([(amount, 0, macro, index)] if amount else []) + [beside])
    u.open_mod(macro)
    source = u.source_row(index)
    if by_finger:
        u.tap(100, u.row_rect(source)[1] + 14)
    else:
        u.choose(source)
    wrong = []

    def look(picked, way):
        want = (amount, CODES[picked])
        if picked == LIVE_REC and not amount:
            want = (1000, TAKE_FROM_ZERO)
        line, under = u.rows()[u.source_row(index)], rows_under(index)
        now = u.slot(macro, index)
        right = (now == want or picked == 0 and now[1] == 0) and line == (SOURCE, picked, NAMES[picked])
        right = right and right_under(picked, under) and u.chosen() == u.source_row(index)
        if not right or u.source_lists() != [NAMES] * 3 or u.slot(macro, beside[3]) != beside[:2]:
            wrong.append((way, NAMES[picked], now, line, under, u.chosen()))

    look(0, "first")
    for picked in range(1, len(NAMES)):
        u.enc(1, 440, 3)
        look(picked, "up")
    u.enc(1, 9000, 3)
    look(len(NAMES) - 1, "past the last")
    for picked in range(len(NAMES) - 2, -1, -1):
        for _ in range(9):                                   # (from an end stock's list wants more than one row's turn)
            if u.rows()[source][1] != picked + 1:
                break
            u.enc(1, -150)
        look(picked, "down")
    u.enc(1, -9000, 3)
    look(0, "past none")
    return wrong + u.bad()


def check_list():
    lists = par(names_of, [(macro,) for macro in range(4)])
    check("the Source list of each macro's three slots: " + ", ".join(NAMES), lists == [[NAMES] * 3] * 4, lists)
    jobs = [(0, 0, 0, 0), (1, 1, 500, 1), (2, 2, -700, 0), (3, 0, 40, 1), (3, 1, 0, 1), (0, 2, 0, 0)]
    wrong = {job: found[:3] for job, found in zip(jobs, par(pick_all, jobs)) if found}
    check("each source picked on each slot, up, down, past both ends, its row chosen by the encoder and by a tap: the "
          "slot's code, the row's name, its rows under it; the Amount stays, and the slot beside it; from 0 %, LIVE "
          "REC makes 100 % and gives the 0 back", not wrong, wrong)


# ---- what stays
def press_rec():
    """PLAY, then REC pressed and let go, as the buttons do"""
    engine = u.r32(0x2400A9C0 + 0x9A74)
    u.uc.mem_write(engine + 0x128D4, b"\0")                  # (the rig's boot leaves REC held and note recording on)
    u.uc.mem_write(engine + 0x143, b"\0\0")
    assert u.s.call(0x08051EB8, engine, on="audio")[0]
    u.e.stub(0x08069A94)
    u.uc.ctl_flush_tb()
    u.steps(4)
    for down in (1, 0):
        assert u.s.call(0x080524CC, engine, down, on="audio")[0]
    u.steps(6)


def turn_rows(by, times):
    for _ in range(times):
        u.enc(1, by, 3)


def keep_all():
    """MAC2 with MOD SEQ 7, EXP2 of pad 9 and its LFO; sequences 2 and 7 are in MOD"""
    out = {}
    u.uc.mem_write(u.seq_mask, struct.pack("<I", 1 << 1 | 1 << 6))
    u.store_slots([(500, seq_code(7, 3), 1, 0), (-200, exp_code(1, 9), 1, 1), (100, LFO_CODE, 1, 2)])
    u.open_mod(1)
    before, slots = u.rows(), u.fxslots(EQ)
    for index, picked in enumerate((MOD_SEQ, EXP2, LFO)):
        u.pick_again(index, picked)
    out["rows"] = [line[2] for line in before]
    out["the same"] = u.fxslots(EQ) == slots and u.rows() == before
    u.choose(u.source_row(1) + 1)                            # its Pad
    out["pads"] = []
    for by, times in ((9000, 1), (-9000, 1), (440, 4)):
        turn_rows(by, times)
        out["pads"].append((u.slot(1, 1)[1], u.rows()[u.chosen()][1:]))
    u.choose(u.source_row(1))
    out["shapes"] = []
    for by in (-440, 440, 440, 440, -440):
        turn_rows(by, 1)
        out["shapes"].append((u.slot(1, 1), u.rows()[u.chosen()][2], rows_under(1)[0][1]))
    turn_rows(-440, 5)                                       # to MOD SEQ, and up again to EXP1
    turn_rows(440, 3)
    out["gone"] = u.slot(1, 1)
    u.choose(u.source_row(0) + 2)
    turn_rows(440, 1)
    u.choose(u.source_row(0) + 1)
    turn_rows(-440, 1)
    out["seq"] = u.slot(1, 0)[1], [line[2] for line in u.rows()[:2]]
    u.choose(u.source_row(2))                                # LIVE REC, and a lane of its own
    turn_rows(440, 2)
    press_rec()
    take, lines = u.slot(1, 2), u.rows()
    u.pick_again(2, LIVE_REC)
    out["take"] = take, u.slot(1, 2) == take and u.rows() == lines, rows_under(2)[0][2]
    return out, u.bad()


def check_kept():
    out, bad = par(keep_all, [()])[0]
    check("the source a slot has, picked again, changes nothing: MOD SEQ 7 and its Glide, EXP2 of pad 9, the LFO",
          out["the same"] and out["rows"] == ["MOD SEQ", "7", "0.15 s", "50.0%", "EXP2", "9", "-20.0%", "LFO", "10.0%"],
          out)
    (amount, code), same, says = out["take"]
    lane = code & 0xE000 == 0x2000 and code not in (CODES[LIVE_REC], TAKE_FROM_ZERO, NO_LANE)
    check("...a take: its lane, its state", amount == 100 and lane and same and says in ("Armed", "Rec"), out["take"])
    pads = [(exp_code(1, pad), (pad - 1, str(pad))) for pad in (16, 1, 5)]
    shapes = [((-200, exp_code(shape, 5)), NAMES[EXP1 + shape], 4) for shape in (0, 1, 2, 3, 2)]
    check("Pad 1 .. 16; another of EXP1 .. LINR keeps it, any other source does not",
          out["pads"] == pads and out["shapes"] == shapes and out["gone"] == (-200, exp_code(0, 1)), out)
    check("Seq and Glide turned on a macro as on a pad", out["seq"] == (seq_code(2, 4), ["MOD SEQ", "2"]) and not bad,
          (out["seq"], bad))


# ---- the "..."
def box(n, ink):
    """the "..." of row n as it should be, {place on the glass: colour}, as far as it is in the list"""
    x, y, _, height = u.row_rect(n)
    pieces = [(274, 2, 44, height - 4, BLACK), (275, 3, 42, height - 6, GREY)]
    pieces += [(285 + 9 * i, height // 2 - 1, 3, 3, ink) for i in range(3)]
    out = {}
    for left, bottom, width, tall, colour in pieces:
        low, high = max(0, y + bottom), min(180, y + bottom + tall)
        if high - low < 2:                                   # (stock's clip: a piece one pixel high is none)
            continue
        for up in range(low, high):
            for across in range(left, left + width):
                out[(H - 1 - up) * W + x + across] = colour
    return out


def boxes(ink=INK):
    """on the glass: the rows with their "..." whole and right, those with something else there"""
    glass, right, wrong = u.pic(), [], []
    for n in range(len(u.rows())):
        want = {} if u.hidden(n) else box(n, ink)
        if want and all(glass[place] == colour for place, colour in want.items()):
            right.append(n)
        elif any(glass[place] == BLACK for place, colour in want.items() if colour == BLACK):
            wrong.append(n)
    return right, wrong


def nine_rows():
    """MAC1 with MOD SEQ, EXP1 and LFO: the LFO's row is the eighth of nine"""
    u.uc.mem_write(u.seq_mask, struct.pack("<I", 1 << 1))
    u.store_slots([(500, seq_code(2, 0), 0, 0), (500, exp_code(0, 1), 0, 1), (500, LFO_CODE, 0, 2)])
    u.open_mod(0)
    return u.source_row(2)


def scroll_by_encoder():
    out = {}
    u.open_mod(0)
    header = u.header()
    out["no LFO"] = boxes()
    lfo = nine_rows()
    out["not in sight"] = len(u.rows()), lfo, u.hidden(lfo), boxes()
    u.tap(DOTS[0], 15, 6)                                    # the end of the last row in sight, no LFO's
    out["another row"] = u.title(), u.chosen()
    out["seen"] = []
    for n in range(u.chosen(), 9):
        u.choose(n)
        u.steps(2)
        want = [] if u.hidden(lfo) else [lfo]
        out["seen"].append(boxes() == (want, []) and u.whole() and u.header() == header)
    u.tap(200, u.row_rect(lfo)[1] + 14, 6)
    out["its row"] = u.title(), u.chosen()
    places = [u.row_rect(n) for n in range(9)]
    u.pick_again(2, LFO)
    u.tap_dots(lfo)
    u.key(7)
    same = [u.row_rect(n) for n in range(9)] == places
    out["it stays"] = same, u.chosen(), u.hidden(8), u.title(), u.whole()
    return out, u.bad()


def hit():
    """the corners of the "...", a finger slid off it, back on it, a second one"""
    lfo = nine_rows()
    u.choose(8)
    corners = []
    for x, up in ((268, 0), (268, 27), (319, 14), DOTS[:1] + (14,)):
        u.tap(x, u.row_rect(lfo)[1] + up, 6)
        corners.append(u.title())
        u.key(7)
        corners.append(u.title())
    u.tap(267, u.row_rect(lfo)[1] + 14, 6)
    corners.append(u.title())
    slid = []
    middle = u.row_rect(lfo)[1] + 14
    u.finger(1, (DOTS[0], middle), 2)
    u.finger(1, (150, 40), 2)
    u.finger(1, None, 6)
    slid.append(u.title())
    u.finger(1, (DOTS[0], middle), 2)
    u.finger(2, (DOTS[0], middle - 6), 2)
    u.finger(2, None, 5)
    slid.append(u.title())
    u.finger(1, (150, 40), 2)
    u.finger(1, (300, middle - 4), 2)
    u.finger(1, None, 6)
    slid.append(u.title())
    return corners, slid, u.bad()


def scroll_by_finger():
    """seven rows, an LFO's first and sixth: the list drawn up and down a pixel at a time"""
    out = {}
    u.store_slots([(500, LFO_CODE, 0, 0), (500, exp_code(0, 1), 0, 1), (500, LFO_CODE, 0, 2)])
    u.open_mod(0)
    header, heights, wrong = u.header(), set(), []
    u.finger(1, (100, 20), 2)
    for by in [*range(3, 34), *range(33, 17, -1)]:
        u.finger(1, (100, 20 + by), 2)
        heights.add(u.row_rect(0)[1])
        want = [n for n in (0, u.source_row(2)) if not u.hidden(n) and box(n, INK)]
        if boxes() != (want, []) or u.header() != header:
            wrong.append((by, u.row_rect(0), boxes(), want))
    u.finger(1, None, 6)
    out["drawn"] = wrong[:3], len(heights)
    out["under the header"] = 157 < u.row_rect(0)[1] < 185
    u.tap(DOTS[0], 185, 8)                                   # the last button's lower edge, the first row under it
    out["the header's"] = u.title()
    u.key(7)
    out["back"] = u.title(), boxes()[1], u.header() == header, u.whole()
    u.enc(0, -9000)
    u.choose(0)
    out["turned"] = []
    for by in (-440, 440, 440):
        turn_rows(by, 1)
        out["turned"].append((u.rows()[0][2], 0 in boxes()[0], boxes()[1], u.whole()))
    return out, u.bad()


def check_dots():
    out, bad = par(scroll_by_encoder, [()])[0]
    check('no LFO, no "..."; the rest of the row, another row\'s end only choose a row', out["no LFO"] == ([], []) and
          out["not in sight"] == (9, 7, 1, ([], [])) and out["another row"][0] == "MOD: MAC1" and
          out["its row"] == ("MOD: MAC1", 7) and not bad, (out, bad))
    check('"..." on the row that says LFO, whole, as the list is scrolled by the encoder; the header\'s pixels stay, '
          "each picture a full redraw's", all(out["seen"]) and len(out["seen"]) > 3, out["seen"])
    check("nine rows: a source picked, the LFO's page and BACK: the list stays where it was scrolled to, the row in "
          "hand in sight", out["it stays"] == (True, 7, 0, "MOD: MAC1", True), out["it stays"])
    corners, slid, bad = par(hit, [()])[0]
    check("...hit where it stands, its corners, on that macro; BACK", corners == ["MAC1 LFO", "MOD: MAC1"] * 4 +
          ["MOD: MAC1"] and not bad, (corners, bad))
    check("...slid off: nothing; slid back on: the page; a second finger on it is nobody's",
          slid == ["MOD: MAC1", "MOD: MAC1", "MAC1 LFO"], slid)
    out, bad = par(scroll_by_finger, [()])[0]
    check("...scrolled by a finger, a pixel at a time: it goes with its row and is cut at the list's edge, nothing of "
          "it on the header", out["drawn"][0] == [] and out["drawn"][1] > 20, out["drawn"])
    check("...a finger on the header there is the header's", out["under the header"] and
          out["the header's"] == "MAC1 moves" and out["back"] == ("MOD: MAC1", [], True, True), out)
    check("...a source turned: there with LFO, gone with the next", out["turned"] ==
          [("CC", False, [], True), ("LFO", True, [], True), ("MOD SEQ", False, [], True)] and not bad, (out, bad))


# ---- the knobs of the LFO's page
OFFSETS = (0, 1000, 1, 999, 500, 73, 250, 640, 875, 333, 10, 90, 420, 777, 60)
SETTINGS = [(n % 12, n, n % 3, offset) for n, offset in enumerate(OFFSETS)]     # each value of each list
TURNS = [(0, 440), (0, 440), (1, -440), (2, 440), (3, 40), (3, 40), (3, 400), (0, -1200), (1, 900), (2, 440), (2, 9000),
         (3, -30), *[(0, 9000)] * 2, *[(1, 9000)] * 2, *[(3, 9000)] * 3, (3, 440), *[(3, 9000)] * 3, (0, -440),
         (1, -440), (2, -440), (3, -440), *[(0, -9000)] * 2, *[(1, -9000)] * 2, (2, -9000), *[(3, -9000)] * 6,
         (0, 100), (0, 150), (0, 200)]


def pad_knobs():
    out = []
    for parts in SETTINGS:
        u.open_pad_lfo(parts)
        out.append(([u.dial(u.knob(i)) for i in range(4)], u.texts()[:4], u.vals()[:4]))
    return out


def macro_knobs():
    out = []
    u.open_lfo(2)
    for parts in SETTINGS:
        u.store_number(2, lfo_number(*parts))
        u.steps(3)
        out.append(([u.dial(u.lfo_knob(i)) for i in range(4)], u.lfo_texts(), u.lfo_values()))
    return out, u.lfo_names(), u.whole()


def pad_turns():
    u.open_pad_lfo(START)
    out = []
    for encoder, by in TURNS:
        u.enc(encoder, by, 3)
        out.append(u.vals()[:4])
    return out


def macro_turns():
    """the same turns on MAC4's; MAC2 has an LFO of its own"""
    u.store_number(1, lfo_number(3, 9, 2, 222))
    u.open_lfo(3)
    u.steps(100)
    pads = [u.padval(pad, setting) for pad in range(16) for setting in PAD_LFO2]
    out = []
    for encoder, by in TURNS:
        u.enc(encoder, by, 3)
        out.append((u.lfo_values(), lfo_parts(u.number(3))))
    same = pads == [u.padval(pad, setting) for pad in range(16) for setting in PAD_LFO2]
    return out, same, [u.number(macro) for macro in range(4)], u.fxslots(EQ), u.whole(), u.bad()


def check_knobs():
    pad = par(pad_knobs, [()])[0]
    macro, names, whole = par(macro_knobs, [()])[0]
    differ = [n for n, (a, b) in enumerate(zip(pad, macro)) if a != b]
    check("the page's knobs: Wave (12), Rate (15), Trig (3), Offset (0 .. 100 %): dial, needle and text, pixel for "
          "pixel, a pad's LFO+ page's", not differ and
          [seen[2] for seen in macro] == [list(parts) for parts in SETTINGS],
          [(n, pad[n][1:], macro[n][1:]) for n in differ[:3]])
    check("...their names, four and no more; the glass is what a full redraw draws",
          names == ["WAVE", "RATE", "TRIG", "OFFSET"] and whole, (names, whole))
    pad = par(pad_turns, [()])[0]
    turned, pads_same, numbers, slots, whole, bad = par(macro_turns, [()])[0]
    ends = [{parts[i] for parts in pad} for i in range(4)]
    check("the four encoders: the same turns, the same steps as a pad's LFO+ page, all ends held; each knob writes its "
          "own part of the number and no other", [seen for seen, _ in turned] == pad and
          all(a == b for a, b in turned) and
          all({0, top} <= seen for seen, top in zip(ends, (11, 14, 2, 1000))), (pad, turned))
    check("...that macro's number alone: no other macro's, no slot, no pad's setting; the glass a full redraw's",
          pads_same and numbers == [0, lfo_number(3, 9, 2, 222), 0, lfo_number(*pad[-1])] and
          slots == [(1000, LFO_CODE, IDS_M[3], 0)] and whole and not bad, (pads_same, numbers, slots, whole, bad))


def touch_page():
    out = {}
    u.open_lfo(0)
    out["taps"] = []
    for i in (3, 1, 2, 0):
        u.on(u.lfo_knob(i))
        out["taps"].append((u.lfo_chosen(), u.whole()))
    before = u.pic()[TITLE_BAR:], u.number(0)
    for x, y in ((200, 140), (300, 60), (160, 20), (30, 20)):    # beside the four, below them
        u.tap(x, y)
    out["beside"] = (u.pic()[TITLE_BAR:], u.number(0)) == before
    u.on(u.lfo_knob(3))
    for _ in range(2):                                       # (the first turn after a tap is lost, on a pad's page too)
        u.enc(3, 400, 3)
    out["turned"] = lfo_parts(u.number(0))[3], u.lfo_chosen()
    u.store_number(0, lfo_number(1, 2, 1, 345))
    u.steps(2)
    out["elsewhere"] = u.lfo_values(), u.lfo_texts(), u.whole()
    record = re.search(r'<cell row="2" layer="3".*?</cell>', u.xml, re.S).group(0)
    with_lfo = re.sub(r"(<params[^>]*)/>", rf'\1 macro1lfo="{lfo_number(9, 14, 2, 1000)}"/>', record, count=1)
    u.load(u.xml.replace(record, with_lfo))
    out["loaded"] = u.title(), u.scr(), u.lfo_values(), u.whole()
    u.key(7)
    out["then BACK"] = u.title(), u.scr(), u.rows()[0][2]
    return out, u.bad()


def check_touches():
    out, bad = par(touch_page, [()])[0]
    check("a tap chooses a knob; beside them it does nothing", out["taps"] == [(i, True) for i in (3, 1, 2, 0)] and
          out["beside"] and out["turned"][0] > 0 and out["turned"][1] == 3, out)
    values, texts, whole = out["elsewhere"]
    check("a number changed elsewhere is on the glass, and a project's that is loaded with the page up; BACK then: its "
          "MOD page", values == [1, 2, 1, 345] and [texts[0], *texts[2:]] == ["RevSaw", "Retrig", "34.5%"] and whole and
          out["loaded"] == ("MAC1 LFO", SCR_MOD, [9, 14, 2, 1000], True) and
          out["then BACK"] == ("MOD: MAC1", SCR_MOD, "none") and not bad, (out, bad))


# ---- the ways out
def go_back(solo):
    """from MAC1's page by its lit button and by BACK, then through the next macros"""
    out = {}
    u.store_slots([(400, CODES[CC] | 5, 0, 0), (500, LFO_CODE, 0, 1), (300, LFO_CODE, 1, 0)])
    u.open_mod(0, solo)
    lfo = u.source_row(1)
    u.on(u.row_at(lfo - 1))
    before = u.pic(), u.chosen(), u.r8(APP + 0x8CA5)

    def is_back():
        same = (u.pic(), u.chosen(), u.r8(APP + 0x8CA5)) == before
        return same and u.title() == "MOD: MAC1" and u.whole() and u.buttons() == (["Learn", "List"], 0)

    u.tap_dots(lfo)
    out["up"] = u.title(), u.scr(), u.buttons()
    page = u.pic()
    u.on(u.view + VIEW_LEARN, 8)
    out["LFO"] = is_back()
    u.tap_dots(lfo)
    out["the same page"] = u.pic() == page
    u.key(7)
    out["BACK"] = is_back()
    u.tap_dots(lfo)
    for macro in range(4):
        u.store_number(macro, lfo_number(macro, macro + 1, macro % 3, 100 * macro))
    out["next"] = []
    for _ in range(5):
        u.on(u.view + VIEW_LAST, 8)
        out["next"].append((u.title(), u.lfo_values(), u.buttons()[0][1]))
    u.enc(0, 440, 3)
    out["waves"] = [lfo_parts(u.number(macro))[0] for macro in range(4)]
    u.key(7)
    out["its MOD page"] = u.title(), u.rows()[0][2]
    u.key(7)
    out["home"] = u.scr(), u.r8(u.mix + MUTE), u.r8(SOLO)
    return out


def check_back():
    next_ones = [(f"MAC{macro + 1} LFO", [macro, macro + 1, macro % 3, 100 * macro], f"MAC{(macro + 1) % 4 + 1}")
                 for macro in (1, 2, 3, 0, 1)]
    for solo, out in enumerate(par(go_back, [(0,), (1,)])):
        check(f"{('Mute', 'Solo')[solo]}: LFO, lit, and BACK: the MOD page, its row, its picture; opened again: the "
              "same page", out["up"] == ("MAC1 LFO", SCR_MOD, (["LFO", "MAC2"], 1)) and out["LFO"] and out["BACK"] and
              out["the same page"], out)
        check("...the last button: the next macro's LFO, 4 then 1, each its own number; BACK there: its MOD page, and "
              "home", out["next"] == next_ones and out["waves"] == [0, 2, 2, 3] and
              out["its MOD page"] == ("MOD: MAC2", "LFO") and out["home"] == (SCR_MUTE, 1, solo), out)


def pad_page():
    """a pad's MOD page: the glass, what a frame of it costs. (Learn's white is another one once it has been lit)"""
    seen = []
    u.screen(2)
    u.pick("sample")
    u.uc.mem_write(APP + 0x8CC6, b"\1")
    u.screen(0x18)
    u.key(0xC)
    u.choose(0)
    for by in (0, 440, -440):
        if by:
            turn_rows(by, 1)
        u.steps(4)
        seen.append((u.title(), u.pic()[TITLE_BAR:], u.whole()))
    u.choose(2)
    seen.append((u.pic()[TITLE_BAR:], u.r32(u.list)))
    u.steps(20)
    seen.append(sorted(u.frames(12))[:8])                    # (the title bar's CPU and RAM are drawn in one or two)
    u.key(7)
    return seen


LEAVE = {"PADS": lambda: u.key(0xF9, 1), "MIX": lambda: u.key(*MIX), "another screen": lambda: u.screen(0x2C),
         "BACK twice": lambda: (u.key(7, 0, 1), u.key(7))}


def leave(way, finger):
    """MAC2's page left, a finger still on a knob of it or not"""
    out = {}
    u.store_slots([(1000, LFO_CODE, 1, 0)])
    pad_page()                                               # (the first time ever: Learn has not been lit yet)
    before = pad_page()
    u.open_lfo(1)
    u.on(u.lfo_knob(2))
    number = u.number(1)
    x, y, width, height = u.rect(u.lfo_knob(1))
    middle = x + width // 2, y + height // 2
    if finger:
        u.finger(1, middle, 2)
    LEAVE[way]()
    out["left"] = u.scr() != SCR_MOD
    if finger:
        u.finger(1, (middle[0] + 30, middle[1] + 30), 2)
        u.finger(1, None, 4)
    out["its number"] = u.number(1) == number
    after = pad_page()
    out["a pad's"] = [a == b for a, b in zip(before, after)], before[-1], after[-1]
    u.open_mod(1)
    out["its MOD page"] = u.rows()[0][2], boxes(), u.whole()
    u.tap(*DOTS, 6)
    out["again"] = u.title(), u.lfo_values(), u.whole()
    return out, u.bad()


def wait_for_cc():
    """Learn waits on MAC3's page as its LFO's comes up"""
    u.store_slots([(1000, LFO_CODE, 2, 0)])
    u.open_mod(2)
    u.on(u.view + VIEW_LEARN)
    waits = u.buttons()[1]
    u.tap(*DOTS, 6)
    u.midi(0xB0, 33, 90)
    up = u.fxslots(EQ), u.title()
    u.key(7)
    u.midi(0xB0, 33, 40)
    off = u.fxslots(EQ), u.buttons()[1]
    u.on(u.view + VIEW_LEARN)
    u.midi(0xB0, 33, 40)
    return waits, up, off, [code for _, code, setting, _ in u.fxslots(EQ) if setting == IDS_M[2]]


def check_left():
    jobs = [(way, 0) for way in LEAVE] + [("PADS", 1), ("BACK twice", 1)]
    for (way, finger), (out, bad) in zip(jobs, par(leave, jobs)):
        check(f"left by {way}{', a finger on a knob' * finger}: a pad's MOD page after it is what it was, pixels and "
              "instructions a frame; the macro's: its list, its \"...\", its page", out["left"] and
              out["its number"] and all(out["a pad's"][0]) and out["its MOD page"] == ("LFO", ([0], []), True) and
              out["again"] == ("MAC2 LFO", list(START), True) and not bad, (out, bad))
    waits, up, off, learnt = par(wait_for_cc, [()])[0]
    one = [(1000, LFO_CODE, IDS_M[2], 0)]
    check("a Learn that waits is off once the page is up; Learn works after it", waits == 1 and
          up == (one, "MAC3 LFO") and off == (one, 0) and CODES[CC] | 33 in learnt, (waits, up, off, learnt))


# ---- its memory
def take_memory():
    out, zeroed = {}, []
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, *_: zeroed.append(not any(uc.mem_read(u.e.arg(0) & 0xFFFFFFFF, PAGE_BYTES))),
                  begin=KNOBS_NEW, end=KNOBS_NEW)
    u.uc.ctl_flush_tb()
    u.store_slots([(1000, LFO_CODE, 0, 0)])
    u.open_mod(0)
    free, top = u.r32(PERMANENT), u.r32(HEAP)
    out["before"] = u.r32(u.page_pointer), boxes()
    full = top - PAGE_BYTES - ROOM_LEFT - 8                  # a little less than it takes
    u.w32(PERMANENT, full)
    u.steps(3)
    out["no room"] = boxes(FAINT), u.whole()
    glass = u.pic()[TITLE_BAR:]
    u.tap(*DOTS, 8)
    out["opens nothing"] = u.title(), u.pic()[TITLE_BAR:] == glass, u.r32(PERMANENT) - full, u.r32(u.page_pointer)
    turn_rows(440, 1)
    out["the row"] = u.rows()[0][2]
    turn_rows(-440, 1)
    u.w32(PERMANENT, free)
    u.steps(3)
    out["room again"] = boxes(), u.whole()
    u.tap(*DOTS, 6)
    out["opened"] = u.title(), u.r32(PERMANENT) - free
    u.key(7)
    u.w32(PERMANENT, top - 0x8000)                           # had once, it needs no more
    u.steps(3)
    out["had"] = boxes()
    for macro in range(4):
        u.open_lfo(macro, macro & 1)
        u.key(0xF9, 1)
    out["never more"] = u.r32(PERMANENT) - (top - 0x8000)
    return out, zeroed, u.bad()


def check_memory():
    out, zeroed, bad = par(take_memory, [()])[0]
    title, taken = out["opened"]
    check("nothing is taken before the first opening; 12,848 bytes then, zeroed, and never more",
          out["before"] == (0, ([0], [])) and title == "MAC1 LFO" and PAGE_BYTES <= taken <= PAGE_BYTES + 16 and
          zeroed == [True] and out["had"] == ([0], []) and out["never more"] == 0 and not bad, (out, zeroed, bad))
    check("less than 64 KB left after it: three grey squares, nothing opens, nothing is taken, the row is a row; white "
          "again with room", out["no room"] == (([0], []), True) and
          out["opens nothing"] == ("MOD: MAC1", True, 0, 0) and out["the row"] == "MOD SEQ" and
          out["room again"] == (([0], []), True), out)


# ---- what it costs
def let_go(x, y):
    """a tap: the dearest frame from its release on"""
    u.fingers = [(x, y)]
    u.steps(3)
    u.fingers = []
    return max(u.frames(14))


def middle_of(widget):
    x, y, width, height = u.rect(widget)
    return x + width // 2, y + height // 2


def turn_frames(encoder):
    """the dearest frame as a knob is turned"""
    dearest = 0
    for by in (440, -440, 440, -440):
        u.turn(encoder, by)
        dearest = max(dearest, *u.frames(2))
    return dearest


def rest():
    u.steps(20)
    return max(u.frames(30))


def costs():
    out = {}
    u.open_pad_lfo(START)
    out["LFO+ rest"] = rest()
    out["LFO+ knobs"] = [turn_frames(encoder) for encoder in range(4)]
    u.press(2)
    out["LFO+ opened"] = let_go(*middle_of(u.tab(u.bar()[0], 2)))
    assert u.up()
    u.store_slots([(1000, LFO_CODE, 0, 0)])
    u.to()
    out["MOD opened"] = let_go(*u.spot(0, 10))
    out["MOD rest"] = rest()
    out["first"] = let_go(*DOTS)
    out["rest"] = rest()
    out["knobs"] = [turn_frames(encoder) for encoder in range(4)]
    out["next"] = let_go(*middle_of(u.view + VIEW_LAST))
    u.key(7, 0, 1)
    u.steps(20)
    out["again"] = let_go(*DOTS)
    return out


def check_costs():
    out = par(costs, [()])[0]
    print(f"   a frame, at most: the page opened {out['again']} (the first time {out['first']}), the next macro's "
          f"{out['next']}; the MOD page opened {out['MOD opened']}, a pad's LFO+ {out['LFO+ opened']}; at rest "
          f"{out['rest']} ({out['MOD rest']}, {out['LFO+ rest']}); a knob turned {out['knobs']} (a pad's LFO+ "
          f"{out['LFO+ knobs']})")
    check("no frame of its opening, or of the next macro's, dearer than the MOD page's opening; the first since "
          "power-on, which sets it up, 1.5 of them, a pad's LFO+ page opened more", max(out["again"], out["next"]) <=
          out["MOD opened"] and out["first"] <= min(1.5 * out["MOD opened"], out["LFO+ opened"]), out)
    check("...a knob turned a third of a pad's LFO+ page's at most, at rest less than there",
          all(3 * a <= b for a, b in zip(out["knobs"], out["LFO+ knobs"])) and out["rest"] <= out["LFO+ rest"], out)


for each in (check_list, check_kept, check_dots, check_knobs, check_touches, check_back, check_left, check_memory,
             check_costs):
    each()
check("no crash, no wild read", not u.bad(), u.bad()[:3])
done()
