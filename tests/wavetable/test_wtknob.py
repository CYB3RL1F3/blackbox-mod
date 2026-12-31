"""The Waveform screen's four knobs on a Wavetable / Oscillator pad (bottom: Wave / Pos, Shape / FM; top: Sweep / Decay,
Width / Sub) (src/wavetable/wtknob.c, bank 2; src/wavetable/wtknob_thunk.S on the
view's vtable + 0x34; clipsel.c sel_zoom) under Unicorn, on the built image, with test_wtwave.py's rig (its Rig class,
run from its own source: the Waveform view built and opened by stock's code, the real wt_poll chain drawing the tables).

Real firmware runs for: the view's message handler (0xd4 open, 0x66 refresh -> stock's setup FUN_080a54a0 and its bind
FUN_080a7ee0; 0x32 encoder -> stock's knob turn FUN_080b0d54 and the posts up: the knob's 0x3c / 0x3d to the view's
child handler FUN_080a66dc, which posts the 0x6e); the app's set handler for that 0x6e (chopmode.c chop_set ->
FUN_0809fa50: the store, the engine's message, the 0x66 back), the Pos page's row list (chopmode_b2.c chop_rows_page);
the zoom message 0xe5 (FUN_080a53a2 -> sel_zoom -> FUN_080a52c4); both draw passes. Emulated as in test_wtwave.py.
BASELINE ("clean"): the same image with the view's vtable word put back (0x080a6d29, stock's handler) and sel_zoom's
call to wtk_bind stubbed - the image without this. Every pad without a shape is held to it: the pixels of both passes,
the four corner knobs (id, type, range, value, entry, line, box, step, the turn's accumulator) and every 0x6e posted,
after the open, a refresh, two turns of each knob (each set by the app and refreshed) and a zoom. Also: a list knob
cut at entry 1 steps up to entry 2 on the next detent; a 0x66 for another pad leaves the knobs alone; a ref that is not
a pad.
NOT run: the glass, the encoder's timing (stock's acceleration ring reads the time; the turns here are single counts).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct
import subprocess

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0

_src = open("tests/wavetable/test_wtwave.py").read()
_g = {"__name__": "wtwave_rig", "__file__": os.path.abspath("tests/wavetable/test_wtwave.py")}
exec(compile(_src[:_src.index("# ---- the image: the vtable copy ----")], "tests/wavetable/test_wtwave.py", "exec"), _g)
Rig, wt, OSC_ROWS, sym, img = _g["Rig"], _g["wt"], _g["OSC_ROWS"], _g["sym"], _g["img"]
VIEW, MSG, SCRATCH, APP, TAG_REF, TAG_MSG, PAD, REF = (_g[k] for k in ("VIEW", "MSG", "SCRATCH", "APP", "TAG_REF", "TAG_MSG", "PAD",
                                                             "REF"))
W, H, BASE, HEAP_TOP = _g["W"], _g["H"], _g["BASE"], _g["HEAP_TOP"]
plot, widget, ref_band, table_data = _g["plot"], _g["widget"], _g["ref_band"], _g["table_data"]
P_MODE, P_WT, P_WT_POS, P_OSC, P_FM, P_MULTISAM = 0x8B, 0x18B, 0x192, 0x13D, 0x141, 0xEA
P_SWEEP, P_DECAY, P_WIDTH, P_SUB = 0x193, 0x163, 0x13E, 0x13F    # the top knobs' rows (Wavetable; Oscillator)
TL, BL, TR, BR = (VIEW + 0x670 + i * 0x2E0 for i in (0, 1, 2, 3))
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def make(values, kind=0x4C, sample=False, clean=False, live=True):
    """a rig; clean: the image without this (see the top); live False: bank 2 not live from the start"""
    orig = _g["Emu"]

    class E(orig):
        def __init__(s, *a, **k):
            super().__init__(*a, **k)
            if clean:
                s.uc.mem_write(0x080F0038, struct.pack("<I", 0x080A6D29))
                s.stub(s.sym["wtk_bind"])
            if not live:
                s.stub(s.sym["b2_live"], value=0)
    _g["Emu"] = E
    try:
        return Rig(values, kind, sample)
    finally:
        _g["Emu"] = orig


def knob(r, k):
    e = r.e
    return dict(param=e.r32(k + 0x14), type=e.r8(k + 0x31), lo=e.r32(k + 0x14C), hi=e.r32(k + 0x150),
                value=e.r32(k + 0x34), entry=e.r32(k + 0x38), step=e.r32(k + 0x28C),
                acc=bytes(e.uc.mem_read(k + 0x270, 0x18)), box=struct.unpack("<4i", e.uc.mem_read(k + 0xF4 + 4, 16)),
                line=bytes(e.uc.mem_read(k + 0xF4 + 0x31, 0x20)).split(b"\0")[0].decode())


def line(r, k):
    return knob(r, k)["line"]


def setting(r, pid):
    r.e.call(0x08093E9C, r.cell, pid)
    return r.e.uc.reg_read(UC_ARM_REG_R0)


def ssetting(r, pid):
    v = setting(r, pid) & 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def enc(r, idx, counts):
    """the encoder message 0x32 {knob idx, counts} into the view (its vtable + 0x34, through 0x080aed32), the posts up
    run for real; the 0x6e the view posts: (pad, id, value)"""
    e = r.e
    fn = e.stubs.pop(0x080AED14)
    posts = []

    def hook(uc, a, s, _):
        if e.arg(0) & 0xFFFFFFFF == VIEW:
            posts.append(bytes(uc.mem_read(e.arg(1) & 0xFFFFFFFF, 24)))
    h = e.uc.hook_add(UC_HOOK_CODE, hook, begin=0x080AED14, end=0x080AED14)
    row, col = PAD
    e.uc.mem_write(MSG, struct.pack("<HHIHHhHhH", 0x32, 0, TAG_MSG, row << 4 | col, 0, idx, 0, counts, 0) + bytes(12))
    e.call(0x080AED32, VIEW, MSG, count=50_000_000)
    e.uc.hook_del(h)
    e.stubs[0x080AED14] = fn
    return [(struct.unpack_from("<H", p, 8)[0], struct.unpack_from("<I", p, 12)[0], struct.unpack_from("<i", p, 16)[0])
            for p in posts if struct.unpack_from("<H", p)[0] == 0x6E]


def app_set(r, pid, value):
    """the app task's 0x6e: its set handler (chop_set -> FUN_0809fa50), then the 0x66 it sends back"""
    row, col = PAD
    r.e.uc.mem_write(SCRATCH + 0x100, struct.pack("<IHH", TAG_REF, row << 4 | col, 0))
    r.e.call("chop_set", APP, SCRATCH + 0x100, pid, value, 0, count=50_000_000)
    r.msg(0x66)


def turn(r, idx, counts):
    p = enc(r, idx, counts)
    for _, pid, val in p:
        app_set(r, pid, val)
    r.frame()
    return p


def zoom(r):
    """the waveform's zoom message 0xe5 up to the view (its child handler FUN_080a66dc)"""
    r.e.uc.mem_write(MSG + 0x100, struct.pack("<HHI", 0xE5, 0, TAG_MSG) + bytes(24))
    r.e.call(0x080A66DC, VIEW, MSG + 0x100, count=50_000_000)
    r.frame()


def rows(r):
    """the Pos page's rows as the pad page builds them (chopmode_b2.c chop_rows_page; FUN_080a5038's entries: u16 id at
    + 4, i32 value at + 0xc, 12 bytes each after the count): {id: value}"""
    lst = SCRATCH + 0x2000
    r.e.uc.mem_write(lst, bytes(0x400))
    r.e.call("chop_rows_page", lst, r.cell, count=5_000_000)
    n = r.e.r32(lst)
    return {r.e.r16(lst + 4 + 12 * i): struct.unpack("<i", r.e.uc.mem_read(lst + 12 + 12 * i, 4))[0] for i in range(n)}


def state(r, which=(TL, BL, TR, BR)):
    full, part = r.passes()
    return full + part, [knob(r, k) for k in which]


def run(r, which=(TL, BL, TR, BR), counts=(4000, -32000)):
    """open, refresh, turns of every knob (each set by the app), a zoom: the states and the posts"""
    out = []
    r.settle(3)
    out.append(state(r, which))
    r.msg(0x66)
    r.frame()
    out.append(state(r, which))
    for idx in (0, 1, 2, 3):
        for c in counts:
            out.append((turn(r, idx, c), state(r, which)))
    zoom(r)
    out.append(state(r, which))
    return out


# ---- 1. the image ----
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
th = sym["wtk_view_msg"] & ~1
size = next(int(ln.split()[1], 16) for ln in subprocess.run(["arm-none-eabi-nm", "-S", "out/cave.elf"], capture_output=True,
                                                             text=True, check=True).stdout.splitlines()
            if ln.endswith(" wtk_view_msg"))
ins = [(i.mnemonic, i.op_str) for i in md.disasm(img[th - BASE:th - BASE + size], th)]
check("the Waveform view's vtable + 0x34 (word 0x080f0038, stock 0x080a6d29) is wtk_view_msg, in the cave",
      struct.unpack_from("<I", img, 0x080F0038 - BASE)[0] == sym["wtk_view_msg"] | 1 and 0x080F1E78 <= th < 0x08100000)
check(f"wtk_view_msg ({size} bytes of bank 1): b2_live, then wtk_msg (bank 2) or stock's handler 0x080a6d28 - the only "
      f"two ways out", size <= 24 and ("bl", f"#{sym['b2_live'] & ~1:#x}") in ins and ("b.w", f"#{sym['wtk_msg'] & ~1:#x}") in ins
      and ("b.w", "#0x80a6d28") in ins and sym["wtk_msg"] >= 0x08100000, ins)

# ---- 2. a Wavetable pad (Strings 25 %): the two knobs are the Pos page's Wave and Position rows ----
r = make(wt(3, 250))
r.settle()
cl = make(wt(3, 250), clean=True)
cl.settle(3)
kb, kr = knob(r, BL), knob(r, BR)
check(f"opened: bottom-left is the Wave row (id 0x18b, stock's list knob type 5, entry 3) 'Wave: Strings', its line's box "
      f"183 px wide ({kb['box']})", (kb["param"], kb["type"], kb["entry"], kb["line"], kb["box"][2]) == (P_WT, 5, 3, "Wave: Strings", 183), kb)
check(f"... bottom-right the Position row (id 0x192, type 8, stock's range for it -10..1010 with value + 10) 'Pos: 25.0%'",
      (kr["param"], kr["type"], kr["lo"], kr["hi"], kr["value"], kr["line"]) == (P_WT_POS, 8, -10, 1010, 260, "Pos: 25.0%"), kr)
check("... the clean image: stock's loop knobs 'LpStr: 0' / 'LpEnd: 0' (0x91 / 0x92), the line 151 px",
      (line(cl, BL), line(cl, BR), knob(cl, BL)["param"], knob(cl, BR)["param"], knob(cl, BL)["box"][2])
      == ("LpStr: 0", "LpEnd: 0", 0x91, 0x92, 151))
kt, ku = knob(r, TL), knob(r, TR)
check(f"... top-left the Sweep row (0x193, stock's bipolar type 9, -1010..1010) 'Sweep: 0.0%', its line's box 183 px "
      f"like the bottom-left's; top-right the Decay row (0x163, stock's list knob type 5, entry 9) 'Decay: 4s' (the clean "
      f"image: Start / Length, which such a pad cannot hear: {line(cl, TL)!r} {line(cl, TR)!r})",
      (kt["param"], kt["type"], kt["lo"], kt["hi"], kt["line"], kt["box"][2]) == (P_SWEEP, 9, -1010, 1010, "Sweep: 0.0%", 183)
      and (ku["param"], ku["type"], ku["entry"], ku["line"], ku["box"][2]) == (P_DECAY, 5, 9, "Decay: 4s", 151)
      and (knob(cl, TL)["param"], knob(cl, TR)["param"]) == (0x8F, 0x90), (kt, ku))
pix0 = r.passes()
strings = table_data(r, 2)

p = enc(r, 3, 4000)
check(f"bottom-right turned (4000 counts): one 0x6e {{pad, 0x192, 350}} up to the app, the message the Pos page's "
      f"Position row posts (test_wtshape.py: 4000 counts a step of 100 there too) {p}", p == [(0x12, P_WT_POS, 350)])
app_set(r, P_WT_POS, 350)
r.frame()
full, part = r.passes()
check("the app's set handler stores 350; the Pos page's rows read Wave 3, Position 350 (a save writes the store)",
      setting(r, P_WT_POS) == 350 and {P_WT: 3, P_WT_POS: 350}.items() <= rows(r).items(), rows(r))
check("the refresh back: 'Pos: 35.0%'; the next frame's plot is the picture at 35 % (pixel for pixel the plain-way "
      "reference from the table the chain drew); no Position text under it (it is the knob's line)",
      line(r, BR) == "Pos: 35.0%" and plot(part) == ref_band(r, strings, 350) and widget(part)[-20 * W:].count(7) == 0)
for _ in range(4):
    p = turn(r, 3, 4000)
check(f"four more turns of 4000: 750, the value five such turns of the Position row give (test_wtshape.py) {p}",
      p == [(0x12, P_WT_POS, 750)] and setting(r, P_WT_POS) == 750 and line(r, BR) == "Pos: 75.0%")
p = turn(r, 0, -4000) + turn(r, 2, 4000)
check(f"the top knobs turned (Sweep -4000, Decay +4000 counts): 0x6e {{0x193, -90}} and {{0x163, 19}}, the rows' ids and "
      f"units (from 0 the bipolar knob spends its first 10 in the centre detent, as on the Pos page; ten detents of the "
      f"list) {p}; stored, the Pos page's Sweep / Decay rows read them, the lines 'Sweep: -9.0%' / 'Decay: 35s'; Wave "
      "and Position unmoved",
      p == [(0x12, P_SWEEP, -90), (0x12, P_DECAY, 19)]
      and (ssetting(r, P_SWEEP), setting(r, P_DECAY)) == (-90, 19) and {P_SWEEP: -90, P_DECAY: 19}.items() <= rows(r).items()
      and (line(r, TL), line(r, TR)) == ("Sweep: -9.0%", "Decay: 35s") and setting(r, P_WT_POS) == 750
      and (line(r, BL), line(r, BR)) == ("Wave: Strings", "Pos: 75.0%"))
for _ in range(9):
    turn(r, 0, -32000)
check(f"Sweep at its end: -1000, 'Sweep: -100.0%' whole in the widened line ({ssetting(r, P_SWEEP)}, {line(r, TL)!r})",
      ssetting(r, P_SWEEP) == -1000 and line(r, TL) == "Sweep: -100.0%")
p1, p2 = turn(r, 2, 32000), enc(r, 2, 400)
p3 = turn(r, 2, -400)
p4 = turn(r, 2, -32000) + enc(r, 2, -400)
p5 = turn(r, 2, 400)
check(f"Decay's ends, as the Wave list's: up to Hold (24) and past it nothing posted, the next detent down 60s (23) at "
      f"once; down to 0.1s (0) and past it nothing, the next detent up 0.2s (1) at once {p1} {p2} {p3} {p4} {p5}",
      p1 == [(0x12, P_DECAY, 24)] and p2 == [] and p3 == [(0x12, P_DECAY, 23)] and p4 == [(0x12, P_DECAY, 0)]
      and p5 == [(0x12, P_DECAY, 1)] and line(r, TR) == "Decay: 0.2s")
for pid, v in ((P_SWEEP, 0), (P_DECAY, 9)):   # back as they were, for the checks below
    app_set(r, pid, v)
r.frame()
turn(r, 3, -16000)
check("... turned back 16000 counts: 350", setting(r, P_WT_POS) == 350)

heap0 = r.e.r32(HEAP_TOP)
p = enc(r, 1, 400)
check(f"bottom-left turned one detent (400): 0x6e {{pad, 0x18b, 4}} - the Wave row's message {p}", p == [(0x12, P_WT, 4)])
app_set(r, P_WT, 4)
r.frame()
mid = r.passes()[1]
check("stored: Wave 4 (Choir), the rows read it; the line 'Wave: Choir'; the next frame the screen's wait state (the name "
      "only: no waterfall, no cycle, while the GUI draws the table)", setting(r, P_WT) == 4 and rows(r)[P_WT] == 4
      and line(r, BL) == "Wave: Choir" and plot(mid).count(17) == 0 and plot(mid).count(7) == 0
      and widget(mid)[:20 * W].count(15) > 50)
fl = r.settle()
choir = r.passes()
ref = make(wt(4, 350))
ref.settle()
check(f"... then the GUI draws it a part a frame (never more than its per-frame step: {fl.count((0, 1))} redraws asked) "
      "and the screen is the one of a pad opened on Choir at 35 %, both passes pixel for pixel", choir == ref.passes())
r2 = make(wt(3, 350))
r2.settle()
app_set(r2, P_WT, 4)
r2.settle()
check("the table's memory: the cache and the heap exactly as after the same change sent the Pos page's way (the same 0x6e "
      "to the app), no new heap block", r.cache() == r2.cache() and r.e.r32(HEAP_TOP) == r2.e.r32(HEAP_TOP) == heap0,
      (r.cache(), r2.cache()))

# the list's ends: never "--", no wrap
for _ in range(3):
    turn(r, 1, -400)
check("Wave turned down to Analog (1)", setting(r, P_WT) == 1 and line(r, BL) == "Wave: Analog")
p1, p2 = enc(r, 1, -400), enc(r, 1, -32000)
check(f"... further down: nothing posted, still 'Wave: Analog' - never the rows' '--' ({p1} {p2})",
      p1 == [] and p2 == [] and line(r, BL) == "Wave: Analog" and knob(r, BL)["entry"] == 1)
p = turn(r, 1, 400)
check(f"... and the next detent up: Wave 2 at once (the cut lands in the middle of entry 1, as stock's bind puts it: not a "
      f"detent lost in stock's hysteresis and then a jump to 3) {p}", p == [(0x12, P_WT, 2)] and setting(r, P_WT) == 2)
for _ in range(2):
    turn(r, 1, 32000)
p = enc(r, 1, 400)
check(f"turned up to Dream (20) and further: stays Dream, no wrap ({p})", setting(r, P_WT) == 20 and p == []
      and line(r, BL) == "Wave: Dream")
p = turn(r, 1, -400)
check(f"... and the next detent down: Digital (19) at once (the top end lands in the middle of the last entry too) {p}",
      p == [(0x12, P_WT, 19)] and line(r, BL) == "Wave: Digital")
turn(r, 1, 400)
turn(r, 1, -1200)
check("... and three detents back: Reed (17)", setting(r, P_WT) == 17 and line(r, BL) == "Wave: Reed")

# zoom: stock re-ranges the bottom knobs as loop knobs; ours are bound again at once
zoom(r)
zoom(cl)
check("a zoom (0xe5): the knobs stay Wave / Pos ('Pos: 35.0%'); on the clean image stock's re-range shows its loop knobs",
      (knob(r, BL)["param"], line(r, BR), knob(r, BR)["lo"], knob(r, BR)["hi"]) == (P_WT, "Pos: 35.0%", -10, 1010)
      and line(cl, BR).startswith("LpEnd"))

# a 0x66 for ANOTHER pad (stock's handler leaves the screen alone): the two knobs untouched, so a slow turn keeps the
# counts it has gathered so far (a rebind there would put them back to the stored value)
enc(r, 3, 10)
snap = [bytes(r.e.uc.mem_read(k, 0x2E0)) for k in (BL, BR)]
r.e.uc.mem_write(MSG, struct.pack("<HHIHHHHhH", 0x66, 0, TAG_MSG, (PAD[0] ^ 1) << 4 | PAD[1], 0, 0, 0, 0, 0) + bytes(12))
r.e.call(0x080AED32, VIEW, MSG, count=50_000_000)
check("a 0x66 for another pad, after 10 counts of Pos: both bottom knobs byte for byte as they were",
      [bytes(r.e.uc.mem_read(k, 0x2E0)) for k in (BL, BR)] == snap)
r.msg(0x66)


# cost: a refresh and a turn, against the clean image
def instr(rig, fn):
    n = [0]
    h = rig.e.uc.hook_add(UC_HOOK_CODE, lambda *a: n.__setitem__(0, n[0] + 1))
    rig.e.uc.ctl_flush_tb()
    fn()
    rig.e.uc.hook_del(h)
    rig.e.uc.ctl_flush_tb()
    return n[0]


c66, cc66 = instr(r, lambda: r.msg(0x66)), instr(cl, lambda: cl.msg(0x66))
ct = instr(r, lambda: enc(r, 3, 400))
LOOP = {P_MODE: 0, 0xDF: 0, 0x8E: 1, 0x8F: 100, 0x90: 40000, 0x91: 1000, 0x92: 30000}
sa, sc = make(LOOP, 3, True), make(LOOP, 3, True, clean=True)
over = [instr(sa, f(sa)) - instr(sc, f(sc)) for f in (lambda x: lambda: x.msg(0x66), lambda x: lambda: enc(x, 1, 400))]
print(f"     a 0x66 on a Wavetable pad: {c66} instructions ({cc66} on the clean image: its loop knobs); a turn of Pos "
      f"(the posts up included): {ct}; on a Sample pad the handler costs {over} more (a refresh, a turn of LpStr)")
check("the cost: a Wavetable pad's refresh under 2.5x the clean image's (four binds), a turn under 5,000 instructions; on every other pad "
      "a refresh under 2,000 more (the pad's kind: three walks of the view's store copy, ~4 us), a turn under 100 more",
      c66 < 2.5 * cc66 and ct < 5000 and 0 <= over[0] < 2000 and 0 <= over[1] < 100, over)

# ---- 3. an Oscillator pad (Triangle, FM 0): Shape / FM; its top knobs stock's ----
o = make({**OSC_ROWS, P_OSC: 3})
o.settle(3)
co = make({**OSC_ROWS, P_OSC: 3}, clean=True)
co.settle(3)
ks, kf = knob(o, BL), knob(o, BR)
check("opened: bottom-left the Shape row (0x13d, list) 'Shape: Triangle', the line's box 183 px; bottom-right the FM row "
      "(0x141, type 8, -10..1010) 'FM: 0.0%'", (ks["param"], ks["type"], ks["line"], ks["box"][2]) == (P_OSC, 5, "Shape: Triangle", 183)
      and (kf["param"], kf["type"], kf["lo"], kf["hi"], kf["line"]) == (P_FM, 8, -10, 1010, "FM: 0.0%"), (ks, kf))
kt, ku = knob(o, TL), knob(o, TR)
check("... top-left the Width row (0x13e, type 1, 5..95) 'Width: 50', its line 183 px; top-right the Sub row (0x13f, "
      "type 8, -10..1010) 'Sub: 0.0%' (the clean image: Start / Length)",
      (kt["param"], kt["type"], kt["lo"], kt["hi"], kt["line"], kt["box"][2]) == (P_WIDTH, 1, 5, 95, "Width: 50", 183)
      and (ku["param"], ku["type"], ku["lo"], ku["hi"], ku["line"]) == (P_SUB, 8, -10, 1010, "Sub: 0.0%")
      and (knob(co, TL)["param"], knob(co, TR)["param"]) == (0x8F, 0x90), (kt, ku))
p = turn(o, 1, 400) + turn(o, 3, 4000)
oref = make({**OSC_ROWS, P_OSC: 4, P_FM: 90})
oref.settle(3)
check(f"Shape one detent up and FM 4000 counts: 0x6e {{0x13d, 4}} and {{0x141, 90}} (the rows' ids and units; from 0 a "
      f"type-8 knob spends its first 10 in the end detent, Position's below too) {p}; stored, the rows read them; the screen "
      "that of a pad opened on Sine at FM 9 %, both passes pixel for pixel",
      p == [(0x12, P_OSC, 4), (0x12, P_FM, 90)] and (setting(o, P_OSC), setting(o, P_FM)) == (4, 90)
      and {P_OSC: 4, P_FM: 90}.items() <= rows(o).items()
      and (line(o, BL), line(o, BR)) == ("Shape: Sine", "FM: 9.0%") and o.passes() == oref.passes())
pz = make(wt(3, 0))
pz.settle(2)
check("(Position from 0 %, 4000 counts: 90 as well)", enc(pz, 3, 4000) == [(0x12, P_WT_POS, 90)])
turn(o, 1, 400)
p = enc(o, 1, 400)
p5 = enc(o, 1, -400)
check(f"... from Noise pushed further, the next detent down: Sine (4) at once {p5}", p5 == [(0x12, P_OSC, 4)])
turn(o, 1, -32000)
q = enc(o, 1, -400)
check(f"Shape stops at Noise (5) and at Saw (1): nothing posted past either ({p} {q}), never '--'",
      p == [] and q == [] and setting(o, P_OSC) == 1 and line(o, BL) == "Shape: Saw")
p = turn(o, 1, 400)
check(f"... one detent up from there: Square (2) at once {p}", p == [(0x12, P_OSC, 2)] and line(o, BL) == "Shape: Square")
p = turn(o, 0, 4000) + turn(o, 2, 4000)
check(f"the top knobs turned (4000 counts each): 0x6e {{0x13e, 60}} and {{0x13f, 90}}, the rows' ids and units {p}; stored, "
      "the Pos page's Width / Sub rows read them, the lines 'Width: 60' / 'Sub: 9.0%'; the bottom knobs unmoved",
      p == [(0x12, P_WIDTH, 60), (0x12, P_SUB, 90)] and (setting(o, P_WIDTH), setting(o, P_SUB)) == (60, 90)
      and {P_WIDTH: 60, P_SUB: 90}.items() <= rows(o).items() and (line(o, TL), line(o, TR)) == ("Width: 60", "Sub: 9.0%")
      and (line(o, BL), line(o, BR)) == ("Shape: Square", "FM: 9.0%"))

# ---- 4. leaving the mode, and every other pad: exactly the clean image ----
for name, how in (("Wavetable -> Sample (the Mode list's change to the store, chopmode_b2.c chop_sel_b2)", "sample"),
                  ("Oscillator -> Sample", "osc"), ("Wavetable -> Multisample (its setup binds no bottom knob)", "multi"),
                  ("Wavetable pad, then the screen opened on it as a Multisample (0xd4)", "open")):
    a = make(OSC_ROWS if how == "osc" else wt(3, 250), 3, True)
    b = make(OSC_ROWS if how == "osc" else wt(3, 250), 3, True, clean=True)
    for x in (a, b):
        x.settle(3)
        if how in ("multi", "open"):
            x.set(P_MULTISAM, 1)
        else:
            x.e.call("chop_sel_b2", x.cell, 0, count=5_000_000)
        x.msg(0xD4 if how == "open" else 0x66)
    ra, rb = run(a), run(b)
    check(f"{name}: stock's loop knobs back ({line(a, BL)!r}, {line(a, BR)!r}), then everything as the clean image "
          f"({len(ra)} steps)", ra == rb and knob(a, BL)["param"] == 0x91,
          [i for i, (u, v) in enumerate(zip(ra, rb)) if u != v])

CASES = (("Sample (loop points set)", {P_MODE: 0, 0xDF: 0, 0x8E: 1, 0x8F: 100, 0x90: 40000, 0x91: 1000, 0x92: 30000}, 3, True),
         ("Clip", {P_MODE: 1, 0xDF: 0}, 3, True), ("Slicer", {P_MODE: 2, 0xDF: 0}, 3, True),
         ("ChopShop", {P_MODE: 2, 0x14D: 1, 0xDF: 0}, 3, True),
         ("Granular (loop points set)", {P_MODE: 3, 0xDF: 0, 0x8E: 1, 0x91: 1000, 0x92: 30000}, 3, True),
         ("Multisample", {P_MODE: 0, P_MULTISAM: 1, 0xDF: 0}, 3, True),
         ("Multisample + Wave", {P_MODE: 0, P_MULTISAM: 1, P_WT: 3, P_WT_POS: 250, 0xDF: 0}, 3, True),
         ("Clip + Shape (P_OSC on another mode)", {P_MODE: 1, P_OSC: 2, 0xDF: 0}, 3, True),
         ("empty", {P_MODE: 0}, 0x4C, False))
for name, vals, kind, smp in CASES:
    ra, rb = run(make(vals, kind, smp)), run(make(vals, kind, smp, clean=True))
    posts = sum(len(s[0]) for s in ra if isinstance(s[0], list))
    check(f"{name}: both passes, the four knobs and every post ({posts}) as on the clean image, through the open, a "
          f"refresh, eight turns, the app's sets and a zoom", ra == rb, [i for i, (u, v) in enumerate(zip(ra, rb)) if u != v])

# a ref that is not a pad (row 4: past the pads), the store it would alias set up as a Wavetable pad's, opened from a
# Wavetable pad: stock's knobs, as on the clean image
def alias(clean):
    x = make(wt(3, 250), 3, True, clean=clean)
    x.settle(2)
    x.make_cell(4, 2, 3, wt(3, 250))
    x.e.uc.mem_write(REF, struct.pack("<IHH", TAG_REF, 4 << 4 | 2, 0))
    x.e.call(0x080A51B8, VIEW, REF, count=5_000_000)
    x.e.uc.mem_write(MSG, struct.pack("<HHIHHHHhH", 0xD4, 0, TAG_MSG, 4 << 4 | 2, 0, 0, 0, 0, 0) + bytes(12))
    x.e.call(0x080AED32, VIEW, MSG, count=50_000_000)
    x.frame()
    return [knob(x, k) for k in (TL, BL, TR, BR)], x.passes()


al, alc = alias(False), alias(True)
check(f"the screen opened on a ref of row 4 (not a pad) whose aliased store reads as a Wavetable pad: stock's knobs "
      f"({al[0][1]['line']!r}), the four knobs and both passes as the clean image", al == alc)

# ---- 5. without bank 2: stock ----
for name, vals in (("Wavetable", wt(3, 250)), ("Oscillator", OSC_ROWS)):
    a, b = make(vals, live=False), make(vals, clean=True, live=False)
    ra, rb = run(a), run(b)
    check(f"bank 2 not live, a {name} pad: stock's loop knobs ({line(a, BL)!r}), everything as the clean image",
          ra == rb and knob(a, BL)["param"] == 0x91)

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
