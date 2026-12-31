"""Rename pads and sequences (rename.c in bank 2, its hooks rename_thunk.S in bank 1, the EDIT entry in
src/piano/pianofold.c, the SDRAM block in src/core/j3.c) under Unicorn.

Real firmware runs for: stock's snprintf (the status bar titles), the hooks themselves from the patched image, through
their bank 1 stubs (b2_live() for real) into bank 2 (out/bank2.bin, as the card loader writes it).
Stubbed: stock's keyboard notify (it returns to a chosen screen, as its 0xd1 handling does), the keyboard's text load,
the message to the parent view, the menu, the label setter, the cell info, the settings store (a dict), the step-dot
overlay draw and the fill / text primitives (recorded).
Checked, bank 2 live: the piano roll's EDIT menu, built as main builds it (the meter not up yet, so b2_present()
decides), gains Rename after Fold Notes / Fold Scale (stock's own "Rename" string, 5 a column); choosing it closes the
menu and opens the keyboard on the sequence's current name, from the roll, through message 0xd0; OK back on the roll
stores the name (12 characters at most) and marks the project changed; Cancel, a keyboard closed to another screen, or
one still open, store nothing; a stock flow that never opened from here is untouched; the pad editing view's header
shows the name and carries the id a tap is recognised by; a tap renames that pad; other messages reach stock; the Pads
screen's cell info takes the name, and the seven other sites that show a pad's sample name reach the same stub (the
Waveform screen's header takes it at its label copies, wave_name: its cell info stays stock's); the status bar titles
take it (with the layer letter on the roll) only for the
sequence they count; the Sequence Grid draws the name strip on the full pass only, in the sequence's colour; with no
SDRAM block there is no rename at all (and nothing crashes); every hook in place, each a bank 1 stub whose pair is the
stock call the stock image makes at that site and its body in bank 2.
Checked, bank 2 erased (a unit given BLACKBOX.bin alone): the EDIT menu is JOEBOX 2's (no Rename); each of the eight hook
entries reaches the stock function the stock image calls there with r0-r3, sp, lr and the stack words exactly as the
caller left them, every byte of RAM above the caller's stack as it was, and nothing of ours run before or after it (no
store looked up, no setting read or written, no label id, no SDRAM state): JOEBOX 2's behaviour, which hooks none of
the seven sites and gives stock's view notify every id that is not its own; Rename's id on the roll is stock's. The
same for bank 2 there but failing its scan (b2_present() 1, the ECC flags set: b2_live() 0). Bank 2 back: the names again.
NOT run: the glass (fonts, how many characters show), the keyboard screen itself, the round trip on the unit; JOEBOX 2's
own build (12-21, outside the suite: the Pads screen, the Sequence Grid, the status bar's titles, the pad view and its
header tap, the open EDIT menu and its clicks, drawn whole by the firmware on JOEBOX 2's build and on this one without
bank 2, matched pixel for pixel and post for post, and this one with bank 2 matched the build before the move).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn.arm_const import UC_ARM_REG_R0

from emu import Emu

BASE = 0x08040000
IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
img = open(IMG, "rb").read()
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


def decode_bl(image, addr):
    h1, h2 = struct.unpack_from("<HH", image, addr - BASE)
    if h1 >> 11 != 0b11110 or (h2 >> 14) != 0b11:
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    i1, i2 = 1 - (j1 ^ s_), 1 - (j2 ^ s_)
    imm = (s_ << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 25) if s_ else imm)


APP = 0x24020088
SCREEN, PREV, DIRTY, SEQ = APP + 0x8CA4, APP + 0x8CA5, APP + 0x8CC4, APP + 0x1C
GUI = 0x24030000
NV = GUI + 0x19DE8
NAMES = (0x185, 0x187, 0x18A)

# ---- SDRAM: master.c's block, and ours behind it ----
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x400000)
MASTER, J3 = 0xC0000000, 0xC0200000
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.w32(0x24002E6C, GUI)

# ---- the store, one dict a cell ----
PAD_STORE, SEQ_STORE = 0x24060000, 0x24061000
values = {PAD_STORE: {}, SEQ_STORE: {}}
refs = []
e.stub(0x08098D0C, lambda: refs.append(("pad", e.r16(e.arg(1) + 4))), value=PAD_STORE)
e.stub(0x08097CE8, lambda: refs.append(("seq", e.r16(e.arg(1) + 4), e.arg(2))), value=SEQ_STORE)
e.stub(0x08093E9C, lambda: e.uc.reg_write(UC_ARM_REG_R0, values.get(e.arg(0), {}).get(e.arg(1), 0)), value=None)
e.stub(0x08093ECC, lambda: values.setdefault(e.arg(0), {}).__setitem__(e.arg(1), e.arg(2) & 0xFFFFFFFF))


# The same settings are also kept in memory as real stores ({vt, entries, type, -, count, cap}; entries {u16 id, -, i32}):
# bank 2 reads a store itself in places (padcol_draw.c's colour lookup, wt_voice.c's cached reads behind chop_rows_label),
# so every run of firmware code below sees the dicts above as stock's search does.
def mirror():
    for st, ent, typ in ((PAD_STORE, 0x24062000, 3), (SEQ_STORE, 0x24063000, 0)):
        items = list(values.get(st, {}).items())
        e.uc.mem_write(ent, b"".join(struct.pack("<HHI", k & 0xFFFF, 0, v & 0xFFFFFFFF) for k, v in items))
        e.uc.mem_write(st, struct.pack("<IIBBHH", 0, ent, typ, 0, len(items), 110))


_call = e.call
e.call = lambda *a, **kw: (mirror(), _call(*a, **kw))[1]


def name_words(text):
    b = text.encode()[:12].ljust(12, b"\0")
    return {i: struct.unpack_from("<I", b, 4 * k)[0] for k, i in enumerate(NAMES)}


log = []
e.stub(0x080C42AC, lambda: log.append(("kb_text", e.arg(0), e.cstr(e.arg(1)))))
e.stub(0x080AED14, lambda: log.append(("up", e.arg(0), e.r16(e.arg(1)), e.r32(e.arg(1) + 4) & 0xFFFFFFFF)), value=0)
e.stub(0x080BD24C, lambda: log.append(("menu_hide", e.arg(1))))
e.stub(0x080A3E00, lambda: log.append(("edit_button", e.arg(1))))
menu = []
e.stub(0x080BD5B8, lambda: menu.append((e.cstr(e.arg(1)), e.arg(2))))

# ---- the piano roll's EDIT menu ----
MENU = 0x24070000
e.uc.mem_write(MENU, bytes(0x1400))
e.uc.mem_write(0x24071000, b"Clear Sel\0")
e.uc.mem_write(0x2405FFD0, bytes(36))           # as main builds the menu (the roll's constructor, from the GUI's): the
e.call("pf_menu_add", MENU, 0x24071000, 0x22, 0xF)   # meter is not up yet, so b2_live() can only say "not yet"
e.meter_up()
check("EDIT menu, built as main builds it (the meter not up): stock's Clear Sel, then Fold Notes, Fold Scale, Rename "
      "(stock's own string), 5 a column - bank 2's payload decides (b2_present), not the scan that has not run yet",
      menu == [("Clear Sel", 0x22), ("Fold Notes", 0x7E0), ("Fold Scale", 0x7E1), ("Rename", 0x7E2)] and e.r32(MENU + 0x1308) == 5, menu)

ROLL = 0x24074000
MSG = 0x24072000


def roll_msg(kind, ident):
    e.uc.mem_write(MSG, struct.pack("<7H", kind, 0, 0, 0, 0, 0, ident) + bytes(16))
    return e.call("pf_view_msg", ROLL, MSG)


e.uc.mem_write(SCREEN, b"\x12")
e.uc.mem_write(SEQ, struct.pack("<H", 0x121))                # row 2, col 1: Seq 10
values[SEQ_STORE] = name_words("Verse")
log.clear()
roll_msg(2, 0x7E2)
check("Rename chosen: the menu closes, EDIT goes up, the keyboard opens on the sequence's name from the roll (msg 0xd0)",
      log == [("menu_hide", 1), ("edit_button", 0), ("kb_text", NV, "Verse"), ("up", ROLL, 0xD0, 0x080CFBA4)], log)
st = struct.unpack("<IHBB", e.uc.mem_read(J3, 8))
check("...and the rename waits: sequence 0x121, opened from screen 0x12", st == (0x4E4E5233, 0x121, 0x12, 1), st)
log.clear()
roll_msg(1, 0x7E2)
check("a press (type 1) on the entry does nothing on its own", log == [])

# ---- the keyboard closing ----
returns_to = {"screen": 0x12}


def kb_notify():
    e.uc.mem_write(SCREEN, bytes([returns_to["screen"]]))   # stock's 0xd1: set_screen(app, app[0x8ca5])


e.stub(0x080C4304, kb_notify, value=0)


def close(text, ok, back=0x12, origin_prev=0x12):
    e.uc.mem_write(SCREEN, b"\x10")
    e.uc.mem_write(PREV, bytes([origin_prev]))
    returns_to["screen"] = back
    e.uc.mem_write(NV + 0x31, text.encode() + b"\0")
    e.uc.mem_write(NV + 0x1814, bytes([ok]))
    e.uc.mem_write(DIRTY, b"\0")
    e.call("rn_kb_notify", NV, MSG)


def pending():
    return e.r8(J3 + 7)


def arm(ident=0x121, origin=0x12):
    e.uc.mem_write(J3, struct.pack("<IHBB", 0x4E4E5233, ident, origin, 1))


arm()
values[SEQ_STORE] = name_words("Verse")
close("Chorus Big Lead", 1)
check("OK back on the roll: the name stored (cut at 12), the project marked changed, nothing waits any more",
      values[SEQ_STORE] == name_words("Chorus Big L") and e.r8(DIRTY) == 1 and pending() == 0,
      (values[SEQ_STORE], e.r8(DIRTY), pending()))
arm()
values[SEQ_STORE] = name_words("Verse")
close("Nope", 0)
check("Cancel: the name stays, nothing marked, nothing waits", values[SEQ_STORE] == name_words("Verse") and e.r8(DIRTY) == 0 and pending() == 0)
arm()
close("Elsewhere", 1, back=0x07, origin_prev=0x07)
check("a keyboard that returns to another screen (another flow): nothing stored, the stale wait cleared",
      values[SEQ_STORE] == name_words("Verse") and pending() == 0)
arm()
e.uc.mem_write(SCREEN, b"\x10")
e.uc.mem_write(PREV, b"\x12")
returns_to["screen"] = 0x10
e.call("rn_kb_notify", NV, MSG)
check("a keystroke (the keyboard still up): still waiting, nothing stored", pending() == 1 and values[SEQ_STORE] == name_words("Verse"))
e.uc.mem_write(J3, bytes(8))
close("Saved As", 1)
check("a stock flow (Save As...) with nothing waiting: untouched", values[SEQ_STORE] == name_words("Verse") and e.r8(DIRTY) == 0)

# ---- pads: the editing view's header and a tap on it ----
VIEW = 0x24064000                                            # + 0xd814 stays in the mapped RAM
BTN = VIEW + 0xAD0
e.uc.mem_write(VIEW, bytes(0x100))
e.uc.mem_write(VIEW + 0xD814, struct.pack("<H", 0x12))       # row 1, col 2
labels, tabs = [], []                                        # the header's own; the tab bar's (2.9, page2.c: Main and LFO)
e.stub(0x080A3DEC, lambda: (labels if e.arg(0) == BTN else tabs).append(e.cstr(e.arg(1))))
e.uc.mem_write(0x24071100, b"Snare_01\0")
values[PAD_STORE] = name_words("Big Snare")
refs.clear()
e.call("pn_header", BTN, 0x24071100)
check("the pad editing header shows the pad's name (its store found by the view's pad id)",
      labels == ["Big Snare"] and refs[-1] == ("pad", 0x12), (labels, refs))
check("...and nothing else is written but the two tabs that have a second page (Main, LFO)", tabs == ["Main", "LFO"], tabs)
check("...and carries the id a tap is recognised by (0x7e3)", e.r16(BTN + 0x14) == 0x7E3)
values[PAD_STORE] = {}
labels.clear()
e.call("pn_header", BTN, 0x24071100)
check("no name: stock's text (the sample's)", labels == ["Snare_01"], labels)
notified = []
e.stub(0x080B9404, lambda: notified.append(e.r16(e.arg(1) + 12)), value=7)
values[PAD_STORE] = name_words("Big Snare")
e.uc.mem_write(SCREEN, b"\x1a")
log.clear()
e.uc.mem_write(MSG, struct.pack("<7H", 2, 0, 0, 0, 0, 0, 0x7E3) + bytes(16))
e.call("pn_notify", VIEW, MSG)
check("a tap on the header opens the keyboard on the pad's name, from the pad view",
      log == [("kb_text", NV, "Big Snare"), ("up", VIEW, 0xD0, 0x080CFBA4)] and not notified, (log, notified))
check("...waiting for pad 0x12, from screen 0x1a", struct.unpack("<IHBB", e.uc.mem_read(J3, 8)) == (0x4E4E5233, 0x12, 0x1A, 1))
e.uc.mem_write(MSG, struct.pack("<7H", 2, 0, 0, 0, 0, 0, 0x55) + bytes(16))
r = e.call("pn_notify", VIEW, MSG)
check("any other message reaches stock's notify", notified == [0x55] and e.uc.reg_read(UC_ARM_REG_R0) == 7, notified)
close("Snare Two", 1, back=0x1A, origin_prev=0x1A)
check("OK back on the pad view: the pad's name stored", values[PAD_STORE] == name_words("Snare Two"), values[PAD_STORE])

# ---- the Pads screen's cell names ----
INFO, REF = 0x24071200, 0x24071300
e.stub(0x0809AD74, lambda: e.uc.mem_write(e.arg(2), b"Kick.wav\0"))


def info(ident, name):
    values[PAD_STORE] = name_words(name) if name else {}
    e.uc.mem_write(REF, struct.pack("<IH", 0x080EAF38, ident))
    e.uc.mem_write(INFO, bytes(0x40))
    e.call("pad_info", APP, REF, INFO)
    return e.cstr(INFO)


check("a named pad's cell shows its name", info(0x23, "Bassline") == "Bassline")
check("an unnamed pad shows stock's (the sample's)", info(0x23, None) == "Kick.wav")
check("the global cell (0x40) and the hidden column (col 4) are left alone", info(0x40, "X") == "Kick.wav" and info(0x14, "X") == "Kick.wav")
e.stub(0x0809AD74, lambda: e.uc.mem_write(e.arg(2), b"Snare_Tight_Long.wav\0"))
check("a 12-character name over a longer sample name: the name alone (its end marked), nothing of the file's after it",
      info(0x23, "ABCDEFGHIJKL") == "ABCDEFGHIJKL" and info(0x23, None) == "Snare_Tight_Long.wav", info(0x23, "ABCDEFGHIJKL"))
e.uc.mem_map(0x38800000, 0x1000) if False else None
e.stub(0x0809AD74, lambda: e.uc.mem_write(e.arg(2), b"   \0"))     # an empty pad: stock's blank


def info_wt(name, wt, mode=0, osc=0):
    values[PAD_STORE] = dict(name_words(name)) if name else {}
    values[PAD_STORE].update({0x8B: mode, 0x18B: wt, 0x13D: osc})
    e.uc.mem_write(REF, struct.pack("<IH", 0x080EAF38, 0x23))
    e.uc.mem_write(INFO, bytes(0x40))
    e.call("pad_info", APP, REF, INFO)
    return e.cstr(INFO)


check("an EMPTY Wavetable pad with no name shows its table's name (Warm)", info_wt(None, 2) == "Warm", info_wt(None, 2))
check("...its own name wins", info_wt("Lead", 2) == "Lead")
check("an empty pad that is not Wavetable stays blank", info_wt(None, 0) == "   ")
check("an EMPTY Oscillator pad with no name shows its shape's name (Square), its own name winning",
      info_wt(None, 0, osc=2) == "Square" and info_wt("Lead", 0, osc=2) == "Lead", info_wt(None, 0, osc=2))
check("...and a store with both selectors is the Oscillator's (Triangle, not the table)", info_wt(None, 2, osc=3) == "Triangle",
      info_wt(None, 2, osc=3))

# ---- the Waveform screen's header (its label copies: wave_name, strncpy's arguments; the view's pad at GUI + 0xf4d0) ----
SRC, DST = 0x24071400, 0x24071500


def wave(name, text, n, ident=0x23, wt=0, osc=0):
    values[PAD_STORE] = dict(name_words(name)) if name else {}
    values[PAD_STORE].update({0x8B: 0, 0x18B: wt, 0x13D: osc})
    refs.clear()
    e.w32(GUI + 0xF4D0 + 0x298, 0x080EAF38)
    e.uc.mem_write(GUI + 0xF4D0 + 0x29C, struct.pack("<H", ident))
    e.uc.mem_write(SRC, text.encode() + b"\0")
    e.uc.mem_write(DST, b"\xee" * 16)
    e.call("wave_name", DST, SRC, n)
    return bytes(e.uc.mem_read(DST, 16)), list(refs)


def cut(text, n):
    return text.encode()[:n].ljust(n, b"\0") + b"\xee" * (16 - n)


check("the Waveform header's copies: a named pad's name, cut where stock cuts (12, or 9 on a Slicer) and padded as "
      "strncpy pads; the view's own pad's store (GUI + 0xf4d0 + 0x29c)",
      wave("Bassline", "Kick 808.wav", 12) == (cut("Bassline", 12), [("pad", 0x23)])
      and wave("ABCDEFGHIJKL", "Kick 808.wav", 9)[0] == cut("ABCDEFGHI", 9)
      and wave("Bassline", "Kick 808.wav", 12, ident=0x31)[1] == [("pad", 0x31)], wave("Bassline", "Kick 808.wav", 12))
check("...no name: stock's text, as stock's strncpy copies it", wave(None, "Kick 808.wav", 12)[0] == cut("Kick 808.wav", 12)
      and wave(None, "Kick 808.wav", 9)[0] == cut("Kick 808.", 9))
check("...an empty Wavetable / Oscillator pad: its table's / shape's name; an empty Sample pad stock's blank",
      wave(None, "   ", 12, wt=2)[0] == cut("Warm", 12) and wave(None, "   ", 12, osc=2)[0] == cut("Square", 12)
      and wave(None, "   ", 12)[0] == cut("   ", 12), wave(None, "   ", 12, wt=2))

# ---- the status bar ----
BUF, FMT, FMT2 = 0x24071400, 0x080CF2CC, 0x080CF2C0
values[SEQ_STORE] = name_words("Verse")
e.uc.mem_write(SEQ, struct.pack("<H", 0x121))
e.call("seq_title", BUF, 0x18, FMT, 10)
check("'Seq 10' becomes the sequence's name", e.cstr(BUF) == "Verse", e.cstr(BUF))
e.uc.mem_write(e.uc.reg_read(__import__("unicorn").arm_const.UC_ARM_REG_SP) - 0x100, bytes(4))
e.call("seq_title", BUF, 0x18, FMT, 3)
check("a title for another sequence number keeps stock's text", e.cstr(BUF) == "Seq 3", e.cstr(BUF))
values[SEQ_STORE] = {}
e.call("seq_title", BUF, 0x18, FMT, 10)
check("no name: stock's 'Seq 10'", e.cstr(BUF) == "Seq 10", e.cstr(BUF))
values[SEQ_STORE] = name_words("Verse")
STACK = 0x2407F000
e.w32(STACK, ord("B"))                                        # the 5th argument, on the stack as stock passes it
e.uc.reg_write(UC_ARM_REG_R0, 0)
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR
for reg, v in ((UC_ARM_REG_R0, BUF), (UC_ARM_REG_R1, 0x18), (UC_ARM_REG_R2, FMT2), (UC_ARM_REG_R3, 10),
               (UC_ARM_REG_SP, STACK), (UC_ARM_REG_LR, 0x0807FFF1)):
    e.uc.reg_write(reg, v)
mirror()
e.uc.emu_start(e.sym["seq_title_roll"] | 1, 0x0807FFF0, count=2_000_000)
check("on the roll: 'name: B' (the layer letter kept)", e.cstr(BUF) == "Verse: B", e.cstr(BUF))

# ---- the Sequence Grid's name strip ----
VG = 0x24040000
e.w32(VG, 0x080F0E90)
OV = VG + 0x1B08 + 1 * 0x610 + 2 * 0x184                      # row 1, col 2
e.w32(OV + 0x2C, VG)
e.uc.mem_write(OV + 4, struct.pack("<4i", 129, 56, 63, 54))
drawn = []
e.stub(0x080C18F2, lambda: drawn.append(("stock", e.arg(0))))
e.stub(0x0808EA22, lambda: drawn.append(("fill", tuple(struct.unpack("<4i", e.uc.mem_read(e.arg(0), 16))), e.arg(1))))
e.stub(0x0808F23C, lambda: drawn.append(("text", e.cstr(e.arg(0)), tuple(struct.unpack("<4i", e.uc.mem_read(e.arg(1), 16))), e.arg(2))))
DC = 0x24071500


def grid(full, name, colour=0):
    v = dict(name_words(name)) if name else {}
    if colour:
        v[0x181] = colour
    values[SEQ_STORE] = v
    e.uc.mem_write(DC, bytes([full, 1 - full, 0, 0]) + struct.pack("<I", 0x24070000))
    drawn.clear()
    refs.clear()
    e.call("seqov_draw", OV, DC)
    return list(drawn)


def geometry():
    """the dot grid's row pitch, dot height and first row (overlay +0x170 / +0x16c / +0x160: stock's setRect sets them)"""
    return e.r32(OV + 0x170), e.r32(OV + 0x16C), e.r32(OV + 0x160)


seen = []
e.stub(0x080C18F2, lambda: (drawn.append(("stock", e.arg(0))), seen.append(geometry())))
stock_geo = ((54 - 3) // 9, (54 - 3) // 9 - 1, 56 + 6)        # FUN_080c1860 on the rect {129, 56, 63, 54}: 5, 4, 62
for o, v in zip((0x170, 0x16C, 0x160), stock_geo):
    e.w32(OV + o, v)
d = grid(1, "Verse")
check("full pass, named: stock's dots, then a dark strip 3 px clear of the cell's edge (9 rows: the playing outline and "
      "the pink double frame stay whole round it) with the name in white",
      d == [("stock", OV), ("fill", (132, 98, 57, 9), 2), ("text", "Verse", (133, 99, 55, 9), 15)] and ("seq", 0x112, 0) in refs, (d, refs))
check("...and stock drew the dots squeezed below the strip: row pitch 3, 2-pixel dots, the first row at rect y + 4, so "
      "all 9 rows end at y + 30, under the strip's bottom row (y + 43)", seen[-1] == (3, 2, 56 + 4) and 56 + 4 + 8 * 3 + 2 <= 56 + 43,
      seen[-1])
d = grid(1, "Verse", colour=13)
check("...in the sequence's colour (Blue: CLUT 46) with the label that reads on it", d[1] == ("fill", (132, 98, 57, 9), 46), d)
check("overlay pass: stock only, with the geometry the last full pass set", grid(0, "Verse") == [("stock", OV)] and seen[-1] == (3, 2, 60))
check("no name: stock only, with stock's own geometry back (the name taken off: pixel for pixel stock)",
      grid(1, None) == [("stock", OV)] and seen[-1] == stock_geo, seen[-1])
check("...and a partial pass after it keeps stock's", grid(0, None) == [("stock", OV)] and seen[-1] == stock_geo)

# ---- no SDRAM block: no rename ----
e.w32(MASTER + 0x56800 + 0x3E104, 0)
log.clear()
roll_msg(2, 0x7E2)
check("with no SDRAM block the entry closes the menu and does nothing more", log == [("menu_hide", 1), ("edit_button", 0)], log)
e.w32(MASTER + 0x56800 + 0x3E104, J3)

# ---- the image ----
SITES = {0x080B89FE: "pn_header", 0x080B3F3E: "pad_info", 0x0809C0DA: "seq_title", 0x0809C0CA: "seq_title_roll"}
bad = [(hex(a), n) for a, n in SITES.items() if decode_bl(img, a) != e.sym[n] & ~1]
words = {0x080F1814: "rn_kb_notify", 0x080F12B4: "pn_notify", 0x080F169C: "seqov_draw"}
bad += [(hex(a), n) for a, n in words.items() if struct.unpack_from("<I", img, a - BASE)[0] != e.sym[n] | 1]
check("every hook in place: header, cell names, the two titles, the keyboard / pad view notifies, the grid overlay", not bad, bad)
STOCK = open("firmware/BLACKBOX-3.1.9.bin", "rb").read()
# every other place stock shows a pad's sample name through the same cell info: the FX grid's and the Mixer's cells,
# the headers of GUI + 0x36910 / 0x2a040 / 0x1b640 / 0x164a0 / 0x41150 (test_names.py draws them all); stock's other
# callers (0x0809d112, 0x080aca14, 0x080b4934 sequences, 0x080b89bc pn_header's view, 0x080bf46a, 0x080c732c) read only
# its flags or show no pad, and the Waveform screen's (0x080a5526) compares its text with the last to see a new sample:
# they keep stock's call. That header's two labels take the name at their copies (WAVE_SITES, strncpy 12 / 9)
NAME_SITES = (0x080ABB8A, 0x080B5B88, 0x080AB992, 0x080A72D8, 0x080B6762, 0x080A8102, 0x080ACC8A)
OTHERS = (0x0809D112, 0x080A5526, 0x080ACA14, 0x080B4934, 0x080B89BC, 0x080BF46A, 0x080C732C)
WAVE_SITES = (0x080A557C, 0x080A559A, 0x080A566C, 0x080A568A)
check("the pad's name everywhere stock shows its sample's: the seven other call sites of the cell info that show it "
      "(stock's bl FUN_0809ad74 each) go to the same pad_info stub; the seven that show no pad name or compare the text "
      "(the Waveform screen's) and the rest of the image's calls stay stock's",
      all(decode_bl(STOCK, a) == 0x0809AD74 and decode_bl(img, a) == e.sym["pad_info"] & ~1 for a in NAME_SITES)
      and all(decode_bl(STOCK, a) == decode_bl(img, a) == 0x0809AD74 for a in OTHERS)
      and sum(decode_bl(STOCK, a) == 0x0809AD74 for a in range(0x08040000, 0x080F0000, 2)) == 15,
      [(hex(a), hex(decode_bl(img, a) or 0)) for a in NAME_SITES + OTHERS])
check("...the Waveform screen's header: its four label copies (stock's bl strncpy FUN_080c8b86, 12 / 9 characters, from "
      "the text it compared) call the stub wave_name; its other strncpy calls stay stock's",
      all(decode_bl(STOCK, a) == 0x080C8B86 and decode_bl(img, a) == e.sym["wave_name"] & ~1 for a in WAVE_SITES)
      and [a for a in range(0x080A54A0, 0x080A5A80, 2) if decode_bl(STOCK, a) == 0x080C8B86 and a not in WAVE_SITES
           and decode_bl(img, a) != 0x080C8B86] == [],
      [(hex(a), hex(decode_bl(img, a) or 0)) for a in WAVE_SITES])
B2LO, B2HI, CAVE_LO, CAVE_HI = 0x08100000, 0x081E0000, 0x080F1E78, 0x08100000
HOOKS = ("rn_kb_notify", "pn_header", "pn_notify", "pad_info", "seq_title", "seq_title_roll", "seqov_draw", "rn_edit",
         "wave_name")
PAIR_ORDER = HOOKS[:8] + ("rec_notify", "rec_msg", "pad_empty", "wave_name")   # rename_thunk.S's rn_pairs
check("the hooks are bank 1 stubs (rename_thunk.S); every body and name_get / name_set are bank 2's (rename.c)",
      all(CAVE_LO <= e.sym.get(h, 0) < CAVE_HI and B2LO <= e.sym.get(h + "_b2", 0) < B2HI for h in HOOKS)
      and all(B2LO <= e.sym[n] < B2HI for n in ("name_get", "name_set")) and "wt_label" not in e.sym)
vt = lambda a: struct.unpack_from("<I", STOCK, a - BASE)[0]
STOCK_OF = {"rn_kb_notify": vt(0x080F1814), "pn_header": decode_bl(STOCK, 0x080B89FE) | 1, "pn_notify": vt(0x080F12B4),
            "pad_info": decode_bl(STOCK, 0x080B3F3E) | 1, "seq_title": decode_bl(STOCK, 0x0809C0DA) | 1,
            "seq_title_roll": decode_bl(STOCK, 0x0809C0CA) | 1, "seqov_draw": vt(0x080F169C), "rn_edit": vt(0x080F1688),
            "wave_name": decode_bl(STOCK, 0x080A557C) | 1}
pairs = {h: struct.unpack("<II", e.uc.mem_read(e.sym["rn_pairs"] + 8 * PAIR_ORDER.index(h), 8)) for h in HOOKS} \
    if "rn_pairs" in e.sym else {h: (0, 0) for h in HOOKS}
check("...each stub's pair: the stock call the stock image makes at that site (the roll view's notify for rn_edit) and "
      "its body in bank 2", all(pairs[h] == (STOCK_OF[h], e.sym.get(h + "_b2", 0) | 1) for h in HOOKS),
      {h: (hex(pairs[h][0]), hex(STOCK_OF[h])) for h in HOOKS})

# ---- bank 2 erased: every hook is the stock call it replaced (JOEBOX 2's) ----
from unicorn.arm_const import UC_ARM_REG_PC
B2_SAVED = bytes(e.uc.mem_read(B2LO, B2HI - B2LO))
e.uc.mem_write(B2LO, b"\xff" * (B2HI - B2LO))
e.meter_up()
e.call("b2_live")
check("bank 2 erased: b2_live() says no", e.uc.reg_read(UC_ARM_REG_R0) == 0)
menu.clear()
e.uc.mem_write(MENU, bytes(0x1400))
e.uc.mem_write(0x24071000, b"Clear Sel\0")
e.call("pf_menu_add", MENU, 0x24071000, 0x22, 0xF)
check("...the EDIT menu is JOEBOX 2's: stock's Clear Sel, Fold Notes, Fold Scale, 5 a column, no Rename",
      menu == [("Clear Sel", 0x22), ("Fold Notes", 0x7E0), ("Fold Scale", 0x7E1)] and e.r32(MENU + 0x1308) == 5, menu)
SP0, MASKED = 0x2407E000, (0x2407D000, 0x2407E000)        # the caller's sp; below it, the stub's own frame (scratch)
RAM = ((0x24000000, 0x80000), (0x38800000, 0x1000), (0xC0000000, 0x400000))


def ram():
    out = []
    for a, n in RAM:
        b = bytearray(e.uc.mem_read(a, n))
        if a <= MASKED[0] < a + n:
            b[MASKED[0] - a:MASKED[1] - a] = bytes(MASKED[1] - MASKED[0])
        out.append(bytes(b))
    return out


entered = []


def at_stock(addr):
    regs = tuple(e.uc.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP,
                                            UC_ARM_REG_LR))
    entered.append((addr, regs, bytes(e.uc.mem_read(e.uc.reg_read(UC_ARM_REG_SP), 16)), ram()))
    e.ret(0x5A5A)


for addr in {v & ~1 for v in STOCK_OF.values()}:
    e.stubs[addr] = lambda addr=addr: at_stock(addr)
IN = (0x24071600, 0x24071700, 0x24071800, 0x24071900)
ON_STACK = struct.pack("<4I", 0x5EC0DA7A, 0xA5A50001, 0xA5A50002, 0xA5A50003)   # seq_title_roll's 5th argument first
values[PAD_STORE], values[SEQ_STORE] = name_words("Big Snare"), name_words("Verse")
e.uc.mem_write(J3, struct.pack("<IHBB", 0x4E4E5233, 0x121, 0x12, 1))           # a rename waiting, as if left there


def hooks_to_stock():
    """each hook entry run as its caller runs it: the ones that did not go straight to their stock function"""
    out = []
    for h in (h for h in HOOKS if h in e.sym or out.append((h, "no such entry"))):
        for reg, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), IN):
            e.uc.reg_write(reg, v)
        e.uc.mem_write(SP0, ON_STACK)
        e.uc.reg_write(UC_ARM_REG_SP, SP0)
        e.uc.reg_write(UC_ARM_REG_LR, 0x0807FFF1)
        before, kept = ram(), (dict(values[PAD_STORE]), dict(values[SEQ_STORE]))
        entered.clear(), log.clear(), refs.clear(), drawn.clear(), labels.clear(), tabs.clear()
        e.uc.emu_start(e.sym[h] | 1, 0x0807FFF0, count=2_000_000)
        got = entered[0] if len(entered) == 1 else None
        if not (got and got[0] == STOCK_OF[h] & ~1 and got[1] == IN + (SP0, 0x0807FFF1) and got[2] == ON_STACK
                and got[3] == before and e.uc.reg_read(UC_ARM_REG_PC) == 0x0807FFF0
                and e.uc.reg_read(UC_ARM_REG_R0) == 0x5A5A and ram() == before and not (log or refs or drawn or labels or tabs)
                and (values[PAD_STORE], values[SEQ_STORE]) == kept):
            out.append((h, got and hex(got[0]), got and [hex(x) for x in got[1]], got and got[3] == before, log, refs))
    return out


bad = hooks_to_stock()
check("...each of the 9 hook entries goes straight to the stock function the stock image calls there, entered with r0-r3, "
      "sp, lr and the stack words exactly as the caller left them and every byte of RAM above the caller's stack as it "
      "was; its result comes back to the caller untouched; nothing of ours runs (no store, no setting, no label, no id, "
      "no SDRAM state, even with a rename left waiting)", not bad, bad)
e.uc.mem_write(MSG, struct.pack("<7H", 2, 0, 0, 0, 0, 0, 0x7E2) + bytes(16))
entered.clear(), log.clear()
e.call("pf_view_msg", ROLL, MSG)
e.uc.mem_write(MSG, struct.pack("<7H", 1, 0, 0, 0, 0, 0, 0x7E2) + bytes(16))
e.call("pf_view_msg", ROLL, MSG)
check("...Rename's id on the roll (a click, a press) is stock's view notify's with the view and the message, as JOEBOX 2's "
      "pf_view_msg gives it every id not its own: no menu closed, no keyboard, the waiting state untouched",
      [(a, r[:2]) for a, r, _, _ in entered] == [(0x080C0A40, (ROLL, MSG))] * 2 and not log
      and struct.unpack("<IHBB", e.uc.mem_read(J3, 8)) == (0x4E4E5233, 0x121, 0x12, 1), (entered and entered[0][:2], log))
# ... and bank 2 there but failing its scan: this build's payload, header and sum right (b2_present() 1), but the pairing
# scan finds a flash word the ECC flags (FLASH_SR2 SNECCERR / DBECCERR: b2_live() 0). The hooks follow b2_live(): every
# entry is stock's call, as with no bank 2 (bank 2's code never runs from a bank that failed its scan)
e.uc.mem_write(B2LO, B2_SAVED)
e.w32(0x52002110, 3 << 25)
e.meter_up()
e.call("b2_present")
present = e.uc.reg_read(UC_ARM_REG_R0)
e.call("b2_live")
live = e.uc.reg_read(UC_ARM_REG_R0)
bad = hooks_to_stock()
check(f"bank 2 there (b2_present() = {present}) but failing its scan (b2_live() = {live}): each of the 9 hook entries "
      f"goes straight to its stock function all the same, nothing of ours runs", present == 1 and live == 0 and not bad,
      bad)
e.w32(0x52002110, 0)
for addr in {v & ~1 for v in STOCK_OF.values()}:
    e.stubs.pop(addr)
e.uc.mem_write(B2LO, B2_SAVED)
e.meter_up()
e.uc.mem_write(SEQ, struct.pack("<H", 0x121))
e.call("seq_title", BUF, 0x18, FMT, 10)
check("bank 2 back: the names again ('Seq 10' is 'Verse')", e.cstr(BUF) == "Verse", e.cstr(BUF))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
