"""A Wavetable / Oscillator pad whose settings store has LOST one of its rows (chopmode_b2.c chop_heal; wtknob.c
bind; chopmode_b2.c chop_rows_page and chop_mode_b2), under Unicorn on the built image with test_wtknob.py's rig (the
Waveform view built and opened by stock's code; the app's set handler for every 0x6e).

Stock's set (FUN_08093ecc) only writes an entry that is there, so on the base a pad without Sweep (0x193), Detune
(0x165) or Decay (0x163) shows 0 on its knob and row and ignores every turn (the unit: the full-screen Waveform page's
top-left Sweep stuck at 0, the top-right dead). Here such a row is added back with chop_defaults' value when a knob or a
row reads it, and when the Mode list makes the pad Wavetable / Oscillator.
Checked: the healed values are chop_defaults' own (a fresh cell's); the knobs on the Waveform page and the Pos page's
rows show them and move both ways through the app's set handler; a full store (144): no add, no crash, the knob as on
the base (0), the store untouched; an intact pad: the store byte for byte, both passes, the four knobs and every post as
with stock's get in chop_heal's place; chop_heal's cost against stock's get on the same store; without bank 2: the
stripped store stays as it was and everything is as on the clean image.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0

_src = open("tests/wavetable/test_wtknob.py").read()
_g = {"__name__": "wtknob_rig", "__file__": __file__}
exec(compile(_src[:_src.index("# ---- 1. the image ----")], "tests/wavetable/test_wtknob.py", "exec"), _g)
make, knob, line, setting, ssetting, enc, app_set, turn, rows, run, wt, OSC_ROWS = (
    _g[k] for k in ("make", "knob", "line", "setting", "ssetting", "enc", "app_set", "turn", "rows", "run", "wt", "OSC_ROWS"))
TL, BL, TR, BR, APP, SCRATCH, PAD, sym = (_g[k] for k in ("TL", "BL", "TR", "BR", "APP", "SCRATCH", "PAD", "sym"))
P_MODE, P_WT, P_WT_POS, P_OSC = 0x8B, 0x18B, 0x192, 0x13D
P_SWEEP, P_DECAY, P_DETUNE, P_UNISON = 0x193, 0x163, 0x165, 0x164
P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO = 0x13E, 0x13F, 0x140, 0x141, 0x142
SHAPE = (P_WT, P_WT_POS, P_SWEEP, P_DECAY, P_DETUNE, P_OSC, P_WIDTH, P_SUB, P_SYNC, P_FM, P_RATIO, P_UNISON)
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def entries(r, st=None):
    st = r.cell if st is None else st
    n, ent = r.e.r16(st + 0xA), r.e.r32(st + 4) & 0xFFFFFFFF
    return [struct.unpack("<HHi", bytes(r.e.uc.mem_read(ent + 8 * i, 8))) for i in range(n)]


def has(r, pid):
    return any(k == pid for k, _, _ in entries(r))


def store_bytes(r):
    st = r.cell
    n, cap, ent = r.e.r16(st + 0xA), r.e.r16(st + 0xC), r.e.r32(st + 4) & 0xFFFFFFFF
    return n, cap, bytes(r.e.uc.mem_read(ent, 8 * cap))


def strip(r, drop, fill=False):
    """the pad's store without the ids in drop (the rest in order); fill: then filler ids up to its cap"""
    st = r.cell
    cap, ent = r.e.r16(st + 0xC), r.e.r32(st + 4) & 0xFFFFFFFF
    items = [struct.pack("<HHi", *x) for x in entries(r) if x[0] not in drop]
    k = 0x1E0
    while fill and len(items) < cap:
        items.append(struct.pack("<HHi", k, 0, 0))
        k += 1
    r.e.uc.mem_write(ent, b"".join(items))
    r.e.uc.mem_write(st + 0xA, struct.pack("<H", len(items)))


def opened(vals, drop, fill=False, **kw):
    r = make(vals, **kw)
    r.settle(3)
    strip(r, drop, fill)
    r.msg(0xD4)
    r.settle(3)
    return r


def stock_get(r):
    """chop_heal replaced by stock's get (FUN_08093e9c) on the copy, else the store: the code before the heal"""
    e = r.e

    def f():
        st, pid, cp = e.arg(0) & 0xFFFFFFFF, e.arg(1), e.arg(2) & 0xFFFFFFFF
        v = next((x for k, _, x in entries(r, cp or st) if k == pid), 0)   # stock's get: the first match, else 0
        e.uc.reg_write(UC_ARM_REG_R0, v & 0xFFFFFFFF)
    e.stub(sym["chop_heal"], f)


# ---- chop_defaults' values: a fresh cell's ----
fresh = make(wt(3, 250))
DEF = {}
fresh.make_cell(3, 3, 3, {})
for k, _, v in entries(fresh, APP + 0x1840 + 3 * 0xF0 + 3 * 0x30):
    if k in SHAPE and k not in DEF:
        DEF[k] = v
check(f"a fresh pad cell holds all twelve rows (chop_defaults) {DEF}", sorted(DEF) == sorted(SHAPE))

# ---- 1. a Wavetable pad without Sweep, Detune and Decay: the Waveform page ----
r = opened(wt(3, 250), (P_SWEEP, P_DETUNE, P_DECAY))
kt, ku = knob(r, TL), knob(r, TR)
check(f"opened: top-left Sweep shows chop_defaults' {DEF[P_SWEEP]} ('Sweep: 100.0%'), top-right Decay entry "
      f"{DEF[P_DECAY]} ('Decay: 4s'); both back in the store ({line(r, TL)!r} {line(r, TR)!r})",
      (kt["param"], kt["line"], ku["param"], ku["entry"], ku["line"]) == (P_SWEEP, "Sweep: 100.0%", P_DECAY, DEF[P_DECAY], "Decay: 4s")
      and (ssetting(r, P_SWEEP), setting(r, P_DECAY)) == (DEF[P_SWEEP], DEF[P_DECAY]), (kt, ku))
p1 = turn(r, 0, -4000)
v1 = ssetting(r, P_SWEEP)
p2 = turn(r, 0, 2000)
v2 = ssetting(r, P_SWEEP)
check(f"Sweep turned down then up: posted {p1} {p2}, stored {v1} then {v2}, the line follows ({line(r, TL)!r})",
      p1 and p2 and v1 < DEF[P_SWEEP] and v1 < v2 and line(r, TL) == f"Sweep: {v2 / 10:.1f}%")
p1 = turn(r, 2, 4000)
d1 = setting(r, P_DECAY)
p2 = turn(r, 2, -1200)
d2 = setting(r, P_DECAY)
check(f"Decay turned up then down: posted {p1} {p2}, stored {d1} then {d2}", p1 and p2 and d1 > DEF[P_DECAY] and d2 < d1)
check("Detune (not on this page) is still absent from the store", not has(r, P_DETUNE))

# ---- 2. the Pos page: its rows heal the rest; a set there takes ----
rw = rows(r)
check(f"the Pos page's rows: Detune {DEF[P_DETUNE]} (chop_defaults'), Sweep / Decay as turned; Detune back in the store "
      f"{rw}", rw.get(P_DETUNE) == DEF[P_DETUNE] and rw.get(P_SWEEP) == v2 and rw.get(P_DECAY) == d2 and has(r, P_DETUNE))
app_set(r, P_DETUNE, 20)
a = setting(r, P_DETUNE)
app_set(r, P_DETUNE, 7)
b = setting(r, P_DETUNE)
check(f"the Detune row's sets (the Pos page's knob posts the same 0x6e): 20 then 7 stored ({a}, {b}), the rows read 7",
      (a, b) == (20, 7) and rows(r)[P_DETUNE] == 7)

p = make(wt(3, 250))
p.settle(3)
strip(p, (P_SWEEP, P_DETUNE, P_DECAY, P_UNISON))
rw = rows(p)
check(f"a stripped pad's Pos page opened first: its six rows read chop_defaults' values {rw}",
      all(rw.get(k) == DEF[k] for k in (P_SWEEP, P_DETUNE, P_DECAY, P_UNISON)) and rw.get(P_WT) == 3)
for pid, a, b in ((P_SWEEP, -300, 400), (P_DECAY, 15, 3), (P_UNISON, 2, 1)):
    app_set(p, pid, a)
    x = ssetting(p, pid)
    app_set(p, pid, b)
    y = ssetting(p, pid)
    check(f"... row {pid:#x} set both ways: {x}, {y}", (x, y) == (a, b))

# ---- 3. an Oscillator pad without Width, Sub, FM Ratio ----
o = opened({**OSC_ROWS, P_OSC: 3}, (P_WIDTH, P_SUB, P_RATIO))
check(f"Oscillator: top-left 'Width: 50', top-right 'Sub: 0.0%' (chop_defaults'), back in the store "
      f"({line(o, TL)!r} {line(o, TR)!r})", (line(o, TL), line(o, TR)) == ("Width: 50", "Sub: 0.0%")
      and (setting(o, P_WIDTH), setting(o, P_SUB)) == (DEF[P_WIDTH], DEF[P_SUB]) and has(o, P_WIDTH) and has(o, P_SUB))
turn(o, 0, 4000)
w1 = setting(o, P_WIDTH)
turn(o, 0, -8000)
w2 = setting(o, P_WIDTH)
check(f"Width turned up then down: {w1}, {w2}", w1 > 50 > w2)
check(f"the Pos page: FM Ratio {DEF[P_RATIO]} (chop_defaults'), back in the store", rows(o).get(P_RATIO) == DEF[P_RATIO]
      and has(o, P_RATIO))

# ---- 4. the Mode list: an empty pad without its Wave selector and Sweep made Wavetable ----
m = make({P_MODE: 0}, 0x4C, False)
m.settle(3)
strip(m, (P_WT, P_SWEEP))
app_set(m, P_MODE, 8)
check(f"an empty pad without Wave / Sweep made Wavetable (the Mode list, chop_mode_b2): Wave 1, Sweep "
      f"{DEF[P_SWEEP]} ({setting(m, P_WT)}, {ssetting(m, P_SWEEP)})",
      (setting(m, P_WT), ssetting(m, P_SWEEP)) == (1, DEF[P_SWEEP]))

# ---- 5. a full store (144) without Sweep: no add, the knob as before ----
f = opened(wt(3, 250), (P_SWEEP,), fill=True)
fb = make(wt(3, 250))
stock_get(fb)
fb.settle(3)
strip(fb, (P_SWEEP,), fill=True)
fb.msg(0xD4)
fb.settle(3)
before = store_bytes(f)
turn(f, 0, -4000)
turn(fb, 0, -4000)
check(f"full store without Sweep: count {before[0]} = cap {before[1]}, no add; the knob as with stock's get "
      f"({line(f, TL)!r}); a turn changes nothing; the store byte for byte",
      before[0] == before[1] == 144 and knob(f, TL) == knob(fb, TL) and line(f, TL) == "Sweep: 0.0%"
      and store_bytes(f) == before and not has(f, P_SWEEP))

# ---- 6. intact pads: as with stock's get in chop_heal's place ----
for name, vals, kind, smp in (("Wavetable", wt(3, 250), 0x4C, False), ("Oscillator", {**OSC_ROWS, P_OSC: 3}, 0x4C, False),
                              ("Wavetable on a sample", wt(5, 700), 3, True)):
    a, b = make(vals, kind, smp), make(vals, kind, smp)
    stock_get(b)
    sa = store_bytes(a)
    ra, rb = run(a), run(b)
    check(f"{name} pad, intact: both passes, the four knobs and every post as with stock's get ({len(ra)} steps); the "
          f"Pos page's rows too", ra == rb and rows(a) == rows(b), [i for i, (u, v) in enumerate(zip(ra, rb)) if u != v])
    c, d = make(vals, kind, smp), make(vals, kind, smp)
    stock_get(d)
    c.settle(3)
    d.settle(3)
    check(f"... after the open and a refresh: the store byte for byte as before (count {sa[0]})",
          store_bytes(c) == store_bytes(d) == sa)


# ---- 7. cost: chop_heal against stock's get, on an intact store ----
def instr(e, fn):
    n = [0]
    h = e.uc.hook_add(UC_HOOK_CODE, lambda *x: n.__setitem__(0, n[0] + 1))
    e.uc.ctl_flush_tb()
    fn()
    e.uc.hook_del(h)
    e.uc.ctl_flush_tb()
    return n[0]


c = make(wt(3, 250))
c.settle(3)
worst = 0
for pid in SHAPE:
    h = instr(c.e, lambda: c.e.call("chop_heal", c.cell, pid, 0))
    g = instr(c.e, lambda: c.e.call(0x08093E9C, c.cell, pid))
    worst = max(worst, h - g)
check(f"cost: chop_heal on an intact store at most 16 instructions over stock's get, every row (worst {worst})",
      worst <= 16, worst)

# ---- 8. without bank 2: the stripped store stays, everything as on the clean image ----
for name, vals in (("Wavetable", wt(3, 250)), ("Oscillator", OSC_ROWS)):
    a = make(vals, live=False)
    b = make(vals, clean=True, live=False)
    for x in (a, b):
        x.settle(3)
        strip(x, (P_SWEEP, P_DETUNE, P_DECAY, P_WIDTH, P_SUB))
    sa = store_bytes(a)
    ra, rb = run(a), run(b)
    check(f"bank 2 not live, a stripped {name} pad: everything as the clean image, the store byte for byte as the clean "
          f"image's, not healed (count {sa[0]})", ra == rb and store_bytes(a) == store_bytes(b)
          and store_bytes(a)[0] == sa[0] and not has(a, P_SWEEP))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
