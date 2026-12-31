"""ChopShop as a pad mode (src/chop/chopmode.c), under Unicorn.

Real firmware runs for: our wrappers, stock's settings get / set on a test store (FUN_08093e9c / FUN_08093ecc).
Stubbed: stock's set handler FUN_0809fa50 (recorded), the cell lookup, the popup value setter, the page builder and its
row add (recorded), chop_request (recorded).
The Mode popups with the list's 9 entries (CYBERBOX: + Oscillator, Wavetable): both views built by their own
constructors (the pad view FUN_080b8c0c, the Waveform screen FUN_080a5b90), each popup filled through its patched call
(chop_modes_fill -> stock's FUN_080bd398) with the registry's names, every button's rect read where the layout sets it:
all 9 on the screen, two columns of 5 + 4 - and the stock fill alone (4 a column) shown putting a column off its edge.
CYBERBOX's own settings (Color, the name, Wavetable, Oscillator) reach stock's set handler only on a pad or a pattern
layer: never on the global cell 0x40 / 0x140, row 4, sections or FX (test_routing.py follows them into the engine).
Oscillator / Wavetable on an EMPTY pad (cell type 0x4c, which has no LFO 1 in stock and JOEBOX 2) add LFO 1's six at
stock's Sample-pad values, once, each through stock's set, and leaving the mode drops them again; the loader's walk of a store (lfo1_entry, the hook at
0x08095a40) adds them at the end of an empty pad the file made one, and nowhere else. With bank 2 erased (b2_live() 0)
neither can be picked: no store write, nothing to stock's set handler, so nothing cleared or sent; the same with bank 2
there but failing its scan (b2_present() 1, b2_live() 0), where every other mode pick and chop_invariant are bank 1's.
The mode switch with bank 2 (chopmode_b2.c, test_wtmodes.py runs it through stock's real handler): a selector not in use
keeps its value (P_WT -table, the Shape in Width's bits 7..9) and comes back when its mode is picked again (GAP3-5);
leaving either for Sample makes stock's set find the stored mode Clip, so stock runs its mode change into Sample (GAP3-1);
a Multisample pad made either goes through the same mode change (GAP3-2); a kept table (0 or below) is not Wavetable
and any Shape but 0 is an Oscillator, the engine's rule (the popups, a WAV header, the loader's LFO 1, chop_invariant). Without bank 2 a picked mode clears an active selector as
before, and a kept one stays.
NOT checked: the popups' look on a unit, the knob's travel through two columns (stock's own, per-column count read live).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn.arm_const import UC_ARM_REG_R0

from emu import STACK, Emu

IMAGE = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


e = Emu(IMAGE, "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
img = open(IMAGE, "rb").read()
B = 0x08040000
STORE, ARR, REF = 0x24060000, 0x24060100, 0x24061000


def store(entries):
    e.uc.mem_write(ARR, b"".join(struct.pack("<HHi", i, 0, v) for i, v in entries))
    e.w32(STORE + 4, ARR)
    e.uc.mem_write(STORE + 10, struct.pack("<H", len(entries)))


def get(i):
    n = e.r16(STORE + 10)
    for k in range(n):
        pid, _, v = struct.unpack("<HHi", e.uc.mem_read(ARR + 8 * k, 8))
        if pid == i:
            return v


SETS, POPUP, ROWS, REQS = [], [], [], []
e.stub(0x0809FA50, lambda: (SETS.append((e.arg(2), e.arg(3))), e.ret(7)))
e.stub(0x08098D0C, value=STORE)
e.stub(0x080BD74E, lambda: POPUP.append(e.arg(1)))
e.stub(0x08098D40, value=1)
e.stub(0x080A5038, lambda: ROWS.append((e.arg(1), e.arg(2))))
e.stub(e.sym["chop_request"] & ~1, lambda: REQS.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3))))
e.uc.mem_write(REF, struct.pack("<IHH", 0x080EAF38, 2 << 4 | 1, 0))      # pad row 2 col 1 = 9

# --- the list
tbl = struct.unpack_from("<I", img, 0x0808D0E4 - B)[0]
names = []
for k in range(9):
    p = struct.unpack_from("<I", img, tbl - B + 4 * k)[0]
    o = p - B
    names.append(img[o:img.index(b"\0", o)].decode())
MODES = ["Sample", "Clip", "Slicer", "ChopShop", "Granular", "New Rec", "New Multi", "Oscillator", "Wavetable"]
check(f"the Mode list: {names}", names == MODES, names)
check("... its count 9 (movs r1,#9 @0x0808CF0E: + ChopShop, + Oscillator and Wavetable at the end, CYBERBOX)",
      img[0x0808CF0E - B:0x0808CF10 - B] == bytes.fromhex("0921"))


def pick(pos, mode_before, chop_before=0):
    store([(0x8B, mode_before), (0x14D, chop_before), (0x93, 0), (0xF4, 0)])
    SETS.clear()
    e.w32(STACK, 0x55)                            # the 5th argument, passed through
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    return list(SETS), get(0x14D)


s, f = pick(3, 1)
check("ChopShop picked on a Clip pad: stock stores Slicer (2), the flag is on, then Launch Mode Gate (0x93 = 1), Sync on, Stretch Cyclic (0x14c = 3)",
      s == [(0x8B, 2), (0x93, 1), (0xF4, 1), (0x14C, 3)] and f == 1, (s, f))
s, f = pick(3, 2, 1)
check("ChopShop picked on a ChopShop pad: stock sees Slicer again, the defaults are not forced again", s == [(0x8B, 2)] and f == 1, (s, f))
s, f = pick(2, 2, 1)
check("Slicer picked on a ChopShop pad: Slicer, flag off", s == [(0x8B, 2)] and f == 0, (s, f))
s, f = pick(4, 2, 1)
check("position 4 (Granular) -> stored 3, flag off", s == [(0x8B, 3)] and f == 0, (s, f))
s, f = pick(6, 0)
check("position 6 (New Multi) -> stored 5", s == [(0x8B, 5)], s)
s, f = pick(1, 0)
check("position 1 (Clip) -> stored 1", s == [(0x8B, 1)], s)

# --- the popup highlight (value -> position)
VIEW = 0x24062000
for mode, chop, want in ((2, 1, 3), (2, 0, 2), (3, 0, 4), (5, 0, 6), (0, 0, 0)):
    store([(0x8B, mode), (0x14D, chop)])
    POPUP.clear()
    e.w32(0x24063000 + 4, ARR)                    # Waveform: popup - 0x23fc + 0x2370 is the view's store copy
    e.uc.mem_write(0x24063000 + 10, struct.pack("<H", 2))
    e.call("chop_show_wave", 0x24063000 - 0x2370 + 0x23FC, mode, 0, 0)
    check(f"Waveform popup: stored {mode}{' + flag' if chop else ''} highlights position {want}", POPUP == [want], POPUP)

# --- the Chop row (0x14d: 1 Off, 2..6 Beats units, 7 Find, 8 Random) and Roll: stock stores, then the chop runs


def chop_row(v, before=1, ident=0x14D):
    store([(0x8B, 2), (0x14D, before)])
    SETS.clear(); REQS.clear()
    e.uc.mem_write(STORE + 0, b"")                # the stub stores nothing: mirror stock's store write for the test
    e.stubs[0x0809FA50] = lambda: (SETS.append((e.arg(2), e.arg(3))),
                                   e.call_nested if False else None,
                                   e.ret(7))
    e.call("chop_set", 0x24020088, REF, ident, v)
    return list(SETS), list(REQS)


NAMES = ["--", "Off", "1/4", "1/2", "Beat", "2 Beats", "Bar", "Find", "Random"]
for v, want in ((4, (9, 1, 2, 0)), (2, (9, 1, 0, 0)), (7, (9, 2, 0, 64)), (8, (9, 3, 0, 64))):
    s_, r_ = chop_row(v, before=v)                # the store already holds v when chop_set reads it back
    check(f"Chop row = {NAMES[v]}: stock stores {v}, chop_request{want}", s_ == [(0x14D, v)] and r_ == [want], (s_, r_))
s_, r_ = chop_row(1, before=1)
check("Chop row = Off: stored, nothing runs", s_ == [(0x14D, 1)] and r_ == [], (s_, r_))
s_, r_ = chop_row(0, before=1)
check("Chop row turned to 0: clamped to Off (1): the row never leaves ChopShop", s_ == [(0x14D, 1)], s_)
s_, r_ = chop_row(5, before=7, ident=0x161)
check("Roll turned on a Find pad: Find again (a re-roll)", r_ == [(9, 2, 0, 64)], r_)
s_, r_ = chop_row(5, before=1, ident=0x161)
check("Roll with Chop Off: nothing", r_ == [], r_)

# --- pages
LIST = 0x24064000


def row_add_mem():                                # stock's FUN_080a5038 on the list memory: count, 12-byte entries
    lst, ident, val = e.arg(0), e.arg(1), e.arg(2)
    ROWS.append((ident, val))
    n = e.r32(lst)
    if n + 1 < 0x30:
        e.uc.mem_write(lst + 4 + 12 * n, struct.pack("<HHHHI", ident, 0, 0, 0, val))
        e.w32(lst, n + 1)


def list_ids():
    n = e.r32(LIST)
    return [struct.unpack("<H", e.uc.mem_read(LIST + 4 + 12 * i, 2))[0] for i in range(n)]


e.stub(0x080A5038, row_add_mem)
STOCK_ROWS = [0x91, 0x92, 0x93]                   # whatever stock put on the page first
for mode, chop, page, want, order in ((2, 7, 1, [(0x14D, 7), (0x161, 50), (0x162, 1)], [0x14D, 0x161, 0x162] + STOCK_ROWS),
                                      (2, 0, 1, [], STOCK_ROWS), (2, 7, 0, [], STOCK_ROWS), (1, 7, 1, [], STOCK_ROWS)):
    store([(0x8B, mode), (0x14D, chop)])
    ROWS.clear()
    e.w32(LIST, len(STOCK_ROWS))
    for i, ident in enumerate(STOCK_ROWS):
        e.uc.mem_write(LIST + 4 + 12 * i, struct.pack("<HHHHI", ident, 0, 0, 0, 0x100 + i))
    e.call("chop_pages", 0x24020088, REF, LIST, page)
    got = list_ids()
    check(f"pages: mode {mode} flag {chop} page {page}: rows added {ROWS}, page order {[hex(x) for x in got]}",
          ROWS == want and got == order, (ROWS, got))
store([(0x8B, 2), (0x14D, 7), (0x15E, 2)]); e.w32(LIST, 3)
for i, ident in enumerate(STOCK_ROWS):
    e.uc.mem_write(LIST + 4 + 12 * i, struct.pack("<HHHHI", ident, 0, 0, 0, 0x100 + i))
e.call("chop_pages", 0x24020088, REF, LIST, 1)
vals = [e.r32(LIST + 4 + 12 * i + 8) for i in range(6)]
check(f"pages: the moved rows keep their values (Tempo x2 = position 2), stock's keep theirs ({vals})",
      vals == [7, 50, 2, 0x100, 0x101, 0x102], vals)

# --- a fresh WAV header
e.unstub = getattr(e, "unstub", None)
for mode, chop, wav, want_mode, want_flag in ((2, 1, 1, 2, 1), (2, 1, 0, 2, 1), (0, 1, 2, 2, 0), (2, 0, 1, 1, 0)):
    store([(0x8B, mode), (0x14D, chop)])
    e.call("chop_header_mode", STORE, 0x8B, wav)
    check(f"WAV header says {wav} on mode {mode} flag {chop}: mode {want_mode}, flag {want_flag}",
          get(0x8B) == want_mode and get(0x14D) == want_flag, (get(0x8B), get(0x14D)))

# --- the invariant
store([(0x8B, 1), (0x14D, 1)])
e.call("chop_invariant", STORE)
check("invariant: the flag goes when the mode is not Slicer", get(0x14D) == 0)
store([(0x8B, 2), (0x14D, 1)])
e.call("chop_invariant", STORE)
check("... and stays on a Slicer", get(0x14D) == 1)

# --- the Tempo row: the code into P_SEL_BEATS, then a chop (no detection here: chop_retempo says 0 -> a request)
for pos, code, chop, want_req in ((2, 2, 5, True), (0, 1, 5, True), (1, 0, 1, False)):
    store([(0x8B, 2), (0x14D, chop), (0x15E, 0 if code else 2)])
    SETS.clear(); REQS.clear()
    e.call("chop_set", 0x24020088, REF, 0x162, pos)
    check(f"Tempo position {pos}: stored code {code}, {'a chop requested' if want_req else 'Chop Off: nothing chopped'}",
          get(0x15E) == code and (len(REQS) == 1) == want_req, (get(0x15E), REQS))
store([(0x8B, 2), (0x14D, 5), (0x15E, 2)])
e.call("chop_set", 0x24020088, REF, 0x8B, 1)
check("leaving ChopShop (Clip picked): the Tempo code is cleared (it would read as the Clip selection's Beats)",
      get(0x15E) == 0, get(0x15E))

# --- the pad view's tick (vtable slot 0 at 0x080f1284 -> chop_view_tick): the Roll row's text, then stock's tick
img_now = open(IMAGE, "rb").read()
check("the pad view's tick slot points at chop_view_tick",
      struct.unpack_from("<I", img_now, 0x080F1284 - B)[0] == (e.sym["chop_view_tick"] | 1))
VIEWT, ROWT = 0x24050000, 0x24058000
TEXTS, TICKS, FINDS = [], [], []
e.stub(0x080C3B98, lambda: TEXTS.append((e.arg(0), e.cstr(e.arg(1)))))
e.stub(0x080B9590, lambda: TICKS.append((e.arg(0), e.arg(1))))


def find_row():
    FINDS.append((e.arg(0), e.arg(1)))
    e.w32(e.arg(2), ROWT)
    e.ret(1)


e.stubs[0x080B9D8A] = find_row
for page, want_text in ((1, True), (0, False)):
    TEXTS.clear(); TICKS.clear(); FINDS.clear()
    e.uc.mem_write(VIEWT + 0xF6CC, struct.pack("<i", page))
    e.uc.mem_write(VIEWT + 0xD810, struct.pack("<IHH", 0x080EAF38, 2 << 4 | 1, 0))
    e.call("chop_view_tick", VIEWT, 0x1234)
    ok = TICKS == [(VIEWT, 0x1234)] and (TEXTS == [(ROWT + 0x38 + 0x9C, "[:.:]")] if want_text else TEXTS == [])
    check(f"view tick on page {page}: {'Roll text set at row + 0x38 + 0x9c, ' if want_text else 'no text, '}stock's tick chained",
          ok and (FINDS == [(VIEWT + 0xD50, 0x161)] if want_text else True), (TEXTS, TICKS, FINDS))


# --- the Mode popups with 9 entries: both views, built by their constructors, filled through the patched call
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED, UcError  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R1  # noqa: E402


def bl_to(img_, at):
    h1, h2 = struct.unpack_from("<HH", img_, at - B)
    s_ = (h1 >> 10) & 1
    off = (s_ << 24) | ((1 - (((h2 >> 13) & 1) ^ s_)) << 23) | ((1 - (((h2 >> 11) & 1) ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
    return at + 4 + off - ((1 << 25) if s_ else 0)


fill = e.sym["chop_modes_fill"] & ~1
check("both Mode popups' fills (the pad view @0x080b8a9a, the Waveform screen @0x080a5a52) go through chop_modes_fill",
      bl_to(img, 0x080B8A9A) == fill and bl_to(img, 0x080A5A52) == fill, (hex(bl_to(img, 0x080B8A9A)), hex(bl_to(img, 0x080A5A52))))
v = Emu(IMAGE, "out/cave.elf")
for base, size in ((0x38800000, 0x1000), (0x58024000, 0x1000), (0xC0000000, 0x4000000), (0x30000000, 0x48000),
                   (0x20000000, 0x20000)):
    v.uc.mem_map(base, size)
v.uc.mem_write(0x24000000, img[0x080F1D80 - B:0x080F1E78 - B])   # stock's initialised data
v.meter_up()
low, top = [0xC0800000], [0xC4000000]


def perm():
    n = (v.arg(0) + 15) & ~15
    a = low[0]
    low[0] += n
    v.ret(a)


def heap():
    n = (v.arg(0) + 31) & ~15
    top[0] -= n
    v.ret(top[0] + 16)


v.stubs[0x0804436C] = perm
v.stubs[0x08044404] = heap
v.stub(0x08043DE4, value=0)


def unmapped(u, acc, addr, size, val, d):
    try:
        u.mem_map(addr & ~0xFFF, 0x1000)
    except UcError:
        return False
    return True


v.uc.hook_add(UC_HOOK_MEM_UNMAPPED, unmapped)
v.call(0x08094C64, count=400_000_000)                  # the app's data and the parameter registry, as the boot builds them
v.call(0x0808E4E8, count=400_000_000)
rects = []
v.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: rects.append(struct.unpack("<4i", bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1), 16)))),
              begin=0x080BD4C2, end=0x080BD4C2)
GUI = 0xC1000000
NAMES9 = v.sym["chop_mode_names"]
for vname, ctor, voff, poff in (("the pad view", 0x080B8C0C, 0x73140, 0xE3BC), ("the Waveform screen", 0x080A5B90, 0xF4D0, 0x23FC)):
    view = GUI + voff
    v.call(ctor, view, count=400_000_000)
    menu = view + poff
    per = v.r32(menu + 0x1308)
    rects.clear()
    v.call(0x080BD398, menu, NAMES9, 9, count=50_000_000)            # stock's fill alone, as the views configure it
    off_stock = [r for r in rects if r[0] < 0 or r[0] + r[2] > 320]
    v.w32(menu + 0x1308, per)
    rects.clear()
    v.call("chop_modes_fill", menu, NAMES9, 9, count=50_000_000)
    got = list(rects)
    xs = sorted({x for x, *_ in got})
    inside = all(0 <= x and x + w <= 320 and 0 <= y and y + h <= 182 for x, y, w, h in got)
    check(f"{vname}'s Mode popup, 9 entries: all on the screen, 5 a column ({len(got)} buttons, columns at x {xs}, "
          f"{got[0][2]} x {got[0][3]}); stock's 4 a column ({per}) put {len(off_stock)} off its edge",
          len(got) == 9 and inside and len(xs) == 2 and v.r32(menu + 0x1308) == 5 and per == 4 and len(off_stock) == 4,
          (got, per, off_stock))
    check(f"...{vname}: the buttons in list order, a column at a time as stock lays them (up from the popup's foot): "
          f"Sample .. Granular in the first, New Rec .. Wavetable in the second",
          all(r[0] == xs[0] for r in got[:5]) and all(r[0] == xs[1] for r in got[5:]) and v.r32(menu + 0x12F4) == 9
          and all(a[1] > b[1] for col in (got[:5], got[5:]) for a, b in zip(col, col[1:])), got)

# --- CYBERBOX's own settings go to a pad or a pattern layer only (GAP5): stock's set would post the id to the cell's
# engine object whatever the cell, and the global cell's (0x40 / 0x140 -> 0x400 / 0x10400, the transport) takes 0x181 as
# the song position, 0x185 / 0x187 too. Stock's set handler (stubbed here: SETS) is the only way to that post.
e.stubs[0x0809FA50] = lambda: (SETS.append((e.arg(2), e.arg(3))), e.ret(7))
J3_IDS = (0x181, 0x185, 0x187, 0x18A, 0x18B, 0x192, 0x193, 0x163, 0x165, 0x13D, 0x13E, 0x13F, 0x140, 0x141, 0x142, 0x164)
store([(0x8B, 0), (0x14D, 0)])
blocked, passed = [], []
for cid in (0x40, 0x140, 0x41, 0x44, 0x143, 0x200, 0x205, 0x300, 0x302, 0x1F40, 0x1040):    # global, row 4, sections, FX
    e.uc.mem_write(REF + 4, struct.pack("<H", cid))
    for pid in J3_IDS:
        SETS.clear()
        e.call("chop_set", 0x24020088, REF, pid, 5)
        if SETS:
            blocked.append((hex(cid), hex(pid)))
for cid in (0x00, 0x21, 0x33, 0x34, 0x100, 0x121, 0x134):                                     # pads, pattern layers
    e.uc.mem_write(REF + 4, struct.pack("<H", cid))
    for pid in J3_IDS:
        SETS.clear()
        e.call("chop_set", 0x24020088, REF, pid, 5)
        if SETS != [(pid, 5)]:
            passed.append((hex(cid), hex(pid), SETS[:2]))
others = []
for cid in (0x40, 0x140, 0x200):
    e.uc.mem_write(REF + 4, struct.pack("<H", cid))
    for pid in (0x1F0, 0x49, 0x4, 0x17B, 0x184):
        SETS.clear()
        e.call("chop_set", 0x24020088, REF, pid, 1)
        if SETS != [(pid, 1)]:
            others.append((hex(cid), hex(pid)))
e.uc.mem_write(REF + 4, struct.pack("<H", 2 << 4 | 1))
check(f"CYBERBOX's {len(J3_IDS)} settings (Color, the name, Wavetable, Oscillator) on the global cell 0x40 / 0x140, row 4 "
      f"and sections / FX: stock's set handler is never reached, so nothing is posted (0x140 + Color 0x181 would move "
      f"the song position)", not blocked, blocked[:6])
check("... on pads and pattern layers they reach it as before; and every other setting (Live Mode 0x1f0 on the global "
      "cell included) reaches it from any cell", not passed and not others, (passed[:4], others[:4]))

# --- Oscillator / Wavetable WITH bank 2: an EMPTY pad (cell type 0x4c, which stock and JOEBOX 2 give no LFO 1) gets LFO
# 1 once, at stock's Sample-pad values, each through stock's set (the engine has it); a pad with a sample has stock's
TYPE_AT, CAP_AT = STORE + 8, STORE + 12
LFO1 = [(8, 0), (9, 100), (0xB, 1000), (0xD, 0), (0xC, 0), (0xA, 0)]


def typed(kind, entries):
    store(entries)
    e.uc.mem_write(TYPE_AT, bytes([kind]))
    e.uc.mem_write(CAP_AT, struct.pack("<H", 110))


def entries_now():
    n = e.r16(STORE + 10)
    return [struct.unpack("<HHi", bytes(e.uc.mem_read(ARR + 8 * k, 8)))[::2] for k in range(n)]


EMPTY = [(0x8B, 0), (0x14D, 0), (0x18B, 0), (0x13D, 0), (0x13E, 50), (0xDF, 1), (0x93, 0),
         (0x192, 0), (0x193, 1000), (0x163, 9), (0x165, 0), (0x164, 0), (0x13F, 0), (0x140, 0), (0x141, 0), (0x142, 1)]
# (the second line: the rest of chop_defaults' rows, which every pad cell carries from its birth; a store that has lost
#  one gets it back when the pad is made Oscillator / Wavetable: test_wtheal.py)
res = {}
again_sets = []
for kind, pos in ((0x4C, 8), (0x4C, 7), (3, 8)):
    typed(kind, EMPTY)
    SETS.clear()
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    first = (list(SETS), entries_now())
    SETS.clear()
    e.call("chop_set", 0x24020088, REF, 0x8B, 15 - pos)      # the other one: switching between the two
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    again_sets += SETS
    res[(kind, pos)] = first, entries_now()
(s8, ent8), again8 = res[(0x4C, 8)]
(s7, ent7), again7 = res[(0x4C, 7)]
(s3, ent3), again3 = res[(3, 8)]
clear = [(0x8B, 0), (0x8E, 0), (0x6C, 0), (0xFA, 0), (0x8F, 0), (0x90, 0), (0xEA, 0)]
START_OSC = [(0xA0, 2)]                                   # the starting values: Poly Mode Poly 4,
START_WT = START_OSC + [(0x165, 12), (0x3C, 800)]         # ... and for Wavetable Detune 12, Attack 800 ms
check("an empty pad made Wavetable (and Oscillator): LFO 1's six entries added at its end, stock's Sample-pad values "
      "(Waveform 0, Rate 100, Depth 1000, Trig 0, Beat Sync 0, Sync Rate 0), each sent through stock's set after the mode "
      "and the clears, then the starting values; Default Template off",
      s8 == clear + LFO1 + START_WT and s7 == clear + LFO1 + START_OSC and ent8[-6:] == LFO1 == ent7[-6:]
      and len(ent8) == len(EMPTY) + 6 and dict(ent8)[0xDF] == 0, (s8, s7, ent8))
check("the FIRST time a pad becomes Wavetable (never either before: no kept table or Shape) it gets, through stock's "
      "set after everything else, Poly Mode Poly 4 (it was Mono), Detune 12 and Attack 800 ms (both 0); Oscillator gets "
      "Poly 4 alone; a pad with a sample the same (s3 below)", s8[-3:] == START_WT and s7[-1:] == START_OSC, (s8, s7))
check("... never again: switching to the other mode and back (a kept table / Shape) sends none of them",
      again_sets and not [x for x in again_sets if x[0] in (0xA0, 0x165, 0x3C)], again_sets)
check("... added once: switching to the other mode and back adds none again",
      [x for x in again8 if 8 <= x[0] <= 0xD] == LFO1 and len(again8) == len(ent8)
      and [x for x in again7 if 8 <= x[0] <= 0xD] == LFO1, again8)
check("... a pad of type 3 (a sample: LFO 1 is stock's) gets nothing added (the starting values only)",
      s3 == clear + START_WT and len(ent3) == len(EMPTY), (s3, ent3))
start_cases = {}
for name, extra, picks in (("a user's Poly 6, Detune 7, Attack 5 ms", [(0xA0, 3), (0x165, 7), (0x3C, 5)], (8,)),
                           ("Wavetable left for Sample, Mono picked, Wavetable again (its table kept)",
                            [(0xA0, 0), (0x165, 0), (0x3C, 0)], (8, 0, 8)),
                           ("Oscillator left for Clip, Wavetable picked (the Shape kept)", [], (7, 1, 8)),
                           ("a project's pad with a kept table (-5), made Oscillator", [(0x18B, -5)], (7,)),
                           ("a project's pad with a kept Shape (Width's bits 7..9), made Wavetable", [(0x13E, 50 | 2 << 7)], (8,))):
    typed(0x4C, [x for x in EMPTY if x[0] not in dict(extra)] + extra)
    SETS.clear()
    for k, pos in enumerate(picks):
        if k == len(picks) - 1:
            SETS.clear()
        e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    start_cases[name] = [x for x in SETS if x[0] in (0xA0, 0x165, 0x3C)]
check("... each only over its default, and only the first time: " + "; ".join(start_cases) + ": none sent",
      not any(start_cases.values()), start_cases)
left = {}
for kind, pos in ((0x4C, 8), (0x4C, 7), (3, 8)):
    typed(kind, EMPTY)
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    SETS.clear()
    e.call("chop_set", 0x24020088, REF, 0x8B, 1)            # Clip: leaves the mode
    left[(kind, pos)] = (list(SETS), entries_now())
want_left = [(i, {0xDF: 0, 0x8B: 0}.get(i, v)) for i, v in EMPTY]
kept_wt = [(i, {0x18B: -1}.get(i, v)) for i, v in want_left]            # Wavetable's table (Analog, 1) kept as -1
kept_osc = [(i, {0x13E: 50 | 1 << 7}.get(i, v)) for i, v in want_left]   # the Oscillator's Shape (Saw) in Width's bits 7..
check("... and an empty pad that leaves Oscillator / Wavetable (Clip picked) drops LFO 1 again before stock's set: its "
      "store is the one it had (Default Template off, as any mode change leaves it) but for the mode's own selector, "
      "kept for a way back (Wavetable's table as -table, the Oscillator's Shape in Width's bits 7..9); a pad with a "
      "sample keeps stock's",
      left[(0x4C, 8)] == ([(0x8B, 1)], kept_wt) and left[(0x4C, 7)] == ([(0x8B, 1)], kept_osc)
      and [x for x in left[(3, 8)][1] if 8 <= x[0] <= 0xD] == [] and left[(3, 8)][0] == [(0x8B, 1)], left)

# --- GAP3-5: a mode left and picked again finds its table / Shape as it was (as every other row of it); the first time
# Analog / Saw. Oscillator <-> Wavetable keeps both. Stock's set handler stubbed (SETS): the stored mode stays 0 for
# Sample positions, so the store is what chop_set and bank 2 leave.
SET_MODE = []                                     # the stored mode stock's set handler finds, at each call


def set_stub():
    SETS.append((e.arg(2), e.arg(3)))
    SET_MODE.append(get(0x8B))
    if e.arg(2) == 0x8B and 0 <= e.arg(3) <= 3:   # stock's store write of the mode (the rest of the store as it is)
        n = e.r16(STORE + 10)
        for k in range(n):
            if e.r16(ARR + 8 * k) == 0x8B:
                e.w32(ARR + 8 * k + 4, e.arg(3))
    e.ret(7)


e.stubs[0x0809FA50] = set_stub
keep_bad = []
for start, setup, via, want in (
        (8, [(0x18B, 7)], 0, {0x18B: 7, 0x13D: 0, 0x13E: 30}), (8, [(0x18B, 7)], 1, {0x18B: 7, 0x13D: 0, 0x13E: 30}),
        (8, [(0x18B, 7)], 3, {0x18B: 7, 0x13D: 0, 0x13E: 30}), (8, [(0x18B, 7)], 4, {0x18B: 7, 0x13D: 0, 0x13E: 30}),
        (8, [(0x18B, 7)], 7, {0x18B: 7, 0x13D: 0, 0x13E: 30 | 1 << 7}),
        (7, [(0x13D, 3)], 0, {0x13D: 3, 0x13E: 30, 0x18B: 0}), (7, [(0x13D, 3)], 1, {0x13D: 3, 0x13E: 30, 0x18B: 0}),
        (7, [(0x13D, 3)], 2, {0x13D: 3, 0x13E: 30, 0x18B: 0}), (7, [(0x13D, 5)], 8, {0x13D: 5, 0x13E: 30, 0x18B: -1})):
    typed(3, [(0x8B, 0), (0x14D, 0), (0x18B, 0), (0x13D, 0), (0x13E, 30), (0x15E, 0), (0xEA, 0)])
    e.call("chop_set", 0x24020088, REF, 0x8B, start)
    for pid, v in setup:
        e.call("chop_set", 0x24020088, REF, pid, v)
        n = e.r16(STORE + 10)
        for k in range(n):                        # (the stub does not store: the row's value as stock would)
            if e.r16(ARR + 8 * k) == pid:
                e.w32(ARR + 8 * k + 4, v)
    e.call("chop_set", 0x24020088, REF, 0x8B, via)
    mid = {k: get(k) for k in (0x18B, 0x13D, 0x13E)}
    e.call("chop_set", 0x24020088, REF, 0x8B, start)
    got = {k: get(k) for k in (0x18B, 0x13D, 0x13E)}
    if got != want or mid.get(0x13D if start == 7 else 0x18B, 0) > 0 and via not in (7, 8):
        keep_bad.append((start, via, mid, got, want))
check("GAP3-5: Wavetable (table 7) left for Sample / Clip / ChopShop / Granular / Oscillator and picked again: table 7; "
      "the Oscillator (Shape 3, Width 30) left for Sample / Clip / Slicer / Wavetable and picked again: Shape 3, Width "
      "30 - in between neither selector is in use (P_WT -table, P_OSC 0 with the Shape in Width's bits 7..9)",
      not keep_bad, keep_bad)
typed(3, [(0x8B, 0), (0x14D, 0), (0x18B, -12), (0x13D, 0), (0x13E, 70 | 4 << 7), (0x15E, 0), (0xEA, 0)])
e.call("chop_set", 0x24020088, REF, 0x8B, 8)
wt_back = (get(0x18B), get(0x13D), get(0x13E))
e.call("chop_set", 0x24020088, REF, 0x8B, 7)
osc_back = (get(0x18B), get(0x13D), get(0x13E))
check(f"... a project's kept values (wtwave -12, oscwidth 70 + Shape 4 << 7) come back: Wavetable {wt_back}, "
      f"Oscillator {osc_back}", wt_back == (12, 0, 70 | 4 << 7) and osc_back == (-12, 4, 70), (wt_back, osc_back))

# --- GAP3-1: leaving Oscillator / Wavetable for SAMPLE: stock's set handler finds the stored mode Clip, so it runs its
# own mode change into Sample (reset by mode: Start 0, Length = the file's frames, loop off ...: test_wtmodes.py runs
# it); for any other position, and on a pad that is neither, the store is as before
gap1 = {}
for label, before, pos in (("Wavetable -> Sample", [(0x18B, 4), (0x13D, 0)], 0), ("Oscillator -> Sample", [(0x18B, 0), (0x13D, 2)], 0),
                           ("Wavetable -> Clip", [(0x18B, 4), (0x13D, 0)], 1), ("Sample -> Sample", [(0x18B, 0), (0x13D, 0)], 0),
                           ("kept table -> Sample", [(0x18B, -4), (0x13D, 0)], 0), ("Wavetable -> Granular", [(0x18B, 4), (0x13D, 0)], 4)):
    typed(3, [(0x8B, 0), (0x14D, 0)] + before + [(0x13E, 50), (0x15E, 0), (0xEA, 0)])
    SETS.clear(); SET_MODE.clear()
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    gap1[label] = (list(SETS), list(SET_MODE))
check("GAP3-1: Wavetable or Oscillator -> Sample: stock's set gets (0x8b, 0) with the stored mode Clip (1), so it runs its "
      "mode change into Sample", gap1["Wavetable -> Sample"] == gap1["Oscillator -> Sample"] == ([(0x8B, 0)], [1]), gap1)
check("... -> Clip / Granular: stock's own change as before (stored mode 0 -> 1 / 3); Sample on a Sample pad (selector "
      "kept or none): stock finds mode 0, no change, as in stock",
      gap1["Wavetable -> Clip"] == ([(0x8B, 1)], [0]) and gap1["Wavetable -> Granular"] == ([(0x8B, 3)], [0])
      and gap1["Sample -> Sample"] == gap1["kept table -> Sample"] == ([(0x8B, 0)], [0]), gap1)

# --- GAP3-2: a Multisample pad (0xea on, stored mode 0) made Oscillator / Wavetable: stock's set finds the stored mode
# Clip, so its mode change's Multisample branch dissolves the zones; a plain Sample pad: stock finds 0 (no change)
gap2 = {}
for label, ms, pos in (("Multisample -> Wavetable", 1, 8), ("Multisample -> Oscillator", 1, 7), ("Sample -> Wavetable", 0, 8)):
    typed(3, [(0x8B, 0), (0x14D, 0), (0x18B, 0), (0x13D, 0), (0x13E, 50), (0x15E, 0), (0xEA, ms)])
    SETS.clear(); SET_MODE.clear()
    e.call("chop_set", 0x24020088, REF, 0x8B, pos)
    gap2[label] = (SETS[:1], SET_MODE[:1])
check("GAP3-2: a Multisample pad made Wavetable / Oscillator: stock's set gets (0x8b, 0) with the stored mode Clip (its "
      "mode change dissolves the zones: test_wtmodes.py); a plain Sample pad: stored mode 0, as before",
      gap2["Multisample -> Wavetable"] == gap2["Multisample -> Oscillator"] == ([(0x8B, 0)], [1])
      and gap2["Sample -> Wavetable"] == ([(0x8B, 0)], [0]), gap2)

# --- the selectors' rule everywhere in bank 1, the engine's (wt_voice.c): a kept table (-n) is a Sample pad, and any
# Shape but 0 an Oscillator (a negative one only from a damaged file: it plays a Saw, and it is an Oscillator here too)
typed(3, [(0x8B, 0), (0x14D, 0), (0x18B, -5), (0x13D, 0), (0x13E, 50 | 3 << 7)])
POPUP.clear()
e.w32(0x24063000 + 4, ARR)
e.uc.mem_write(0x24063000 + 10, struct.pack("<H", 5))
e.call("chop_show_wave", 0x24063000 - 0x2370 + 0x23FC, 0, 0, 0)
e.call("chop_header_mode", STORE, 0x8B, 1)
hdr = get(0x8B)
typed(0x4C, [(0x8B, 0), (0x18B, -5), (0x13D, 0), (0x13E, 50 | 3 << 7), (0xDF, 0)])
got_walk, i = [], 0
while i < 50:
    e.call("lfo1_entry", STORE, i, 0x24065000, 0x24065004)
    if not e.uc.reg_read(UC_ARM_REG_R0):
        break
    i += 1
check("a Sample pad with a kept table (-5) and Shape (Width + 3 << 7): the Mode popup highlights Sample, a WAV header's "
      "mode is the file's (Clip), the loader's walk gives an empty one no LFO 1",
      POPUP == [0] and hdr == 1 and i == 5, (POPUP, hdr, i))
typed(0x4C, [(0x8B, 0), (0x18B, 0), (0x13D, -1), (0x13E, 50), (0xDF, 0)])
POPUP.clear()
e.call("chop_show_wave", 0x24063000 - 0x2370 + 0x23FC, 0, 0, 0)
n_walk, i = 0, 0
while i < 50:
    e.call("lfo1_entry", STORE, i, 0x24065000, 0x24065004)
    if not e.uc.reg_read(UC_ARM_REG_R0):
        break
    i += 1
check("... and a Shape of -1 (a damaged file: the engine plays it as an Oscillator, wt_voice.c osc_of) is an "
      "Oscillator here too: the popup says Oscillator, an empty one gets LFO 1", POPUP == [7] and i == 5 + 6, (POPUP, i))
inv = {}
for label, entries in (("Clip, Wavetable 6", [(0x8B, 1), (0x18B, 6), (0x13D, 0), (0x13E, 40)]),
                       ("Clip, Oscillator 2", [(0x8B, 1), (0x18B, -3), (0x13D, 2), (0x13E, 40)]),
                       ("Multisample, Wavetable 6", [(0x8B, 0), (0xEA, 1), (0x18B, 6), (0x13D, 0), (0x13E, 40)]),
                       ("Sample, Wavetable 6", [(0x8B, 0), (0xEA, 0), (0x18B, 6), (0x13D, 0), (0x13E, 40)])):
    typed(3, entries)
    e.call("chop_invariant", STORE)
    inv[label] = (get(0x18B), get(0x13D), get(0x13E))
check("chop_invariant (after every stock mode reset): a pad no longer a plain Sample pad has neither mode, its selectors "
      "put away (table -6; Shape 2 into Width), a plain Sample pad keeps its Wavetable",
      inv == {"Clip, Wavetable 6": (-6, 0, 40), "Clip, Oscillator 2": (-3, 0, 40 | 2 << 7),
              "Multisample, Wavetable 6": (-6, 0, 40), "Sample, Wavetable 6": (6, 0, 40)}, inv)
e.stubs[0x0809FA50] = lambda: (SETS.append((e.arg(2), e.arg(3))), e.ret(7))

# --- the loader's walk of a store (FUN_080947ec, hooked at 0x08095a40): at the end of an empty pad's store that the file
# made an Oscillator / Wavetable pad, LFO 1's entries are added and the walk goes on through them; no other store grows
OUT = 0x24065000


def walk(kind, entries):
    typed(kind, entries)
    got, i = [], 0
    while i < 200:
        e.call("lfo1_entry", STORE, i, OUT, OUT + 4)
        if not e.uc.reg_read(UC_ARM_REG_R0):
            break
        got.append((e.r16(OUT), e.r32(OUT + 4)))
        i += 1
    return got


WT_EMPTY = [(0x8B, 0), (0x18B, 3), (0x13D, 0), (0xDF, 0)]
w1 = walk(0x4C, WT_EMPTY)
w2 = walk(0x4C, [(0x8B, 0), (0x18B, 0), (0x13D, 2)])
w3 = walk(0x4C, [(0x8B, 0), (0x18B, 0), (0x13D, 0), (0xDF, 1)])
w4 = walk(3, [(0x8B, 0), (0x18B, 3)])
w5 = walk(0x4C, [(0x8B, 1), (0x18B, 3)])
w6 = walk(0x4C, WT_EMPTY + LFO1)
check("loader walk: an empty Wavetable pad's store is walked to its end, then through LFO 1's six (the walk applies the "
      "file's lfo* to them), once",
      w1 == WT_EMPTY + LFO1 and w2[-6:] == LFO1 and len(w2) == 9 and w6 == WT_EMPTY + LFO1, (w1, w2, w6))
check("... an empty pad that is neither, a pad with a sample, an empty pad whose mode is not Sample: walked as stock walks "
      "it, nothing added", w3 == [(0x8B, 0), (0x18B, 0), (0x13D, 0), (0xDF, 1)] and w4 == [(0x8B, 0), (0x18B, 3)]
      and w5 == [(0x8B, 1), (0x18B, 3)], (w3, w4, w5))

# --- WITHOUT bank 2 (erased: b2_live() 0): Oscillator and Wavetable cannot be picked. The pad stays as it is: nothing
# stored, cleared or sent (they cleared a Sample pad's loop, reverse, fade, start, length and multisample before)
kept_b2 = bytes(e.uc.mem_read(0x08100000, 0xE0000))
e.uc.mem_write(0x08100000, b"\xff" * 0xE0000)
e.meter_up()
e.call("b2_live")
live = e.uc.reg_read(UC_ARM_REG_R0)
LOOPED = [(0x8B, 0), (0x14D, 0), (0x18B, 0), (0x13D, 0), (0x8E, 1), (0x6C, 1), (0xFA, 300), (0x8F, 1000), (0x90, 5000),
          (0xEA, 0), (0xDF, 0)]


def refusals():
    """Oscillator / Wavetable picked on each kind of pad: the ones that changed anything (store, set handler, chop)"""
    out = []
    for kind, before in ((3, LOOPED), (0x4C, EMPTY), (3, [(0x8B, 0), (0x18B, 9), (0x13D, 0)]),
                         (3, [(0x8B, 0), (0x18B, 0), (0x13D, 3)]), (3, [(0x8B, 2), (0x14D, 4)])):
        for pos in (7, 8):
            typed(kind, before)
            raw = bytes(e.uc.mem_read(STORE, 16)) + bytes(e.uc.mem_read(ARR, 8 * len(before)))
            SETS.clear(); REQS.clear()
            e.call("chop_set", 0x24020088, REF, 0x8B, pos)
            if SETS or REQS or bytes(e.uc.mem_read(STORE, 16)) + bytes(e.uc.mem_read(ARR, 8 * len(before))) != raw:
                out.append((hex(kind), pos, SETS[:3], entries_now()[:6]))
    return out


refused = refusals()
typed(3, LOOPED)
SETS.clear()
e.call("chop_set", 0x24020088, REF, 0x8B, 1)
check(f"bank 2 erased (b2_live() = {live}): picking Oscillator or Wavetable on a looped / trimmed Sample pad, an empty "
      f"pad, a Wavetable, an Oscillator or a ChopShop pad changes nothing: no store write, nothing to stock's set handler "
      f"(so nothing sent), no chop", live == 0 and not refused, refused[:4])
check("... every other position still goes through (Clip on that pad: stock sets mode 1)", SETS == [(0x8B, 1)], SETS)


def nob2_paths():
    """a mode picked on an Oscillator / Wavetable pad, and chop_invariant, as bank 1 does them alone"""
    out = {}
    for label, entries, pos in (("Wavetable 6 -> Sample", [(0x8B, 0), (0x18B, 6), (0x13D, 0), (0x13E, 40)], 0),
                                ("Oscillator 2 -> Sample", [(0x8B, 0), (0x18B, -3), (0x13D, 2), (0x13E, 40)], 0),
                                ("kept -4 -> Clip", [(0x8B, 0), (0x18B, -4), (0x13D, 0), (0x13E, 40 | 1 << 7)], 1)):
        typed(3, entries)
        SETS.clear()
        e.call("chop_set", 0x24020088, REF, 0x8B, pos)
        out[label] = (list(SETS), get(0x8B), get(0x18B), get(0x13D), get(0x13E))
    typed(3, [(0x8B, 1), (0x18B, 6), (0x13D, 0), (0x13E, 40)])
    e.call("chop_invariant", STORE)
    out["invariant, Clip, Wavetable 6"] = (get(0x18B), get(0x13D))
    typed(3, [(0x8B, 1), (0x18B, -6), (0x13D, 0), (0x13E, 40 | 2 << 7)])
    e.call("chop_invariant", STORE)
    out["invariant, Clip, kept -6"] = (get(0x18B), get(0x13D), get(0x13E))
    return out


NOB2_PATHS = {"Wavetable 6 -> Sample": ([(0x8B, 0)], 0, 0, 0, 40), "Oscillator 2 -> Sample": ([(0x8B, 0)], 0, -3, 0, 40),
              "kept -4 -> Clip": ([(0x8B, 1)], 0, -4, 0, 40 | 1 << 7), "invariant, Clip, Wavetable 6": (0, 0),
              "invariant, Clip, kept -6": (-6, 0, 40 | 2 << 7)}
nob2 = nob2_paths()
check("... without bank 2, a mode picked on an Oscillator / Wavetable pad clears its selector as before (stock finds the "
      "stored mode as it is: no reset forced, JOEBOX 2's behaviour for a Sample pad) and a kept table or Shape stays; "
      "chop_invariant the same", nob2 == NOB2_PATHS, nob2)

# --- bank 2 THERE but failing its scan: the payload is this build's, header and sum right (b2_present() 1, so the Mode
# list names Oscillator and Wavetable), but the pairing scan finds a flash word the ECC flags (FLASH_SR2 SNECCERR /
# DBECCERR, cpu.c b2_paired: b2_live() 0). Picking either is refused all the same: the refusal follows b2_live(), as
# bank 2's own code (chopmode_b2.c chop_mode_b2) must never run from a bank that failed its scan
FLASH_SR2 = 0x52002110
e.uc.mem_write(0x08100000, kept_b2)
e.w32(FLASH_SR2, (1 << 25) | (1 << 26))
e.meter_up()
e.call("b2_present")
present = e.uc.reg_read(UC_ARM_REG_R0)
e.call("b2_live")
live = e.uc.reg_read(UC_ARM_REG_R0)
refused = refusals()
check(f"bank 2 present (b2_present() = {present}) but failing its scan (b2_live() = {live}): picking Oscillator or "
      f"Wavetable is refused as without bank 2 (no store write, nothing to stock's set handler, no chop)",
      present == 1 and live == 0 and not refused, refused[:4])
nob2 = nob2_paths()
check("... and another mode picked on an Oscillator / Wavetable pad, and chop_invariant, are bank 1's alone, as without "
      "bank 2 (chopmode_b2.c's chop_mode_b2 / chop_sel_b2 never run)", nob2 == NOB2_PATHS, nob2)
e.w32(FLASH_SR2, 0)
e.uc.mem_write(0x08100000, kept_b2)
e.meter_up()

print(f"\n{fails} failure(s)" if fails else "\nall passed")
sys.exit(1 if fails else 0)
