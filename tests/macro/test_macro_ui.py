"""MAC1 .. MAC4 on the Mute and Solo screens (2.12, macro.c): the whole firmware, noise at power-on, real touches, encoders and
keys, what the glass shows. (Their place in the Source lists, the last four, in order: test_srclist.py.)
- The four bars in the four side strips, MAC1 left above, MAC2 left below, MAC3 right above, MAC4 right below; every other pixel of
  Mute and Solo, and the whole plain Mixer, strips too, is CYBER2.11's, playing or not, with muted and solo'd pads, needles, knobs.
- Dark, the four knobs turn the picked pad's Level and Pan as in 2.11; a tap on a bar: bright, they turn the four macros, each count
  as stock turns a percent (a pad's Res under the same turns), and no pad's setting; a tap again: Level and Pan. The choice stays
  through other screens, Mute and Solo.
- A drag sets its bar's macro in both states, 0 % to 100 %, there 5 pixels before an end, and is no tap; no finger on a strip reaches a
  pad, a cell or the knobs' choice: over a pad, past the screen's edge, a second finger on it, two bars at once, one that was down as
  the MIX key changed the screen. A pad's tap at a strip's edge mutes it as before; a strip of the plain Mixer does nothing.
- "..." opens the MOD page of that macro: its title, its nine sources, none, CC, LFO, MOD SEQ, LIVE REC, EXP1, EXP2, PUMP, LINR (2.13); BACK is Mute from Mute, Solo from Solo; a finger that
  slides off the dots opens nothing.
- A move draws its strip and nothing else: no layer drawn again, one piece of 30 x 109; the picture is the one a full redraw gives. What
  it costs: its number is here.
- The effects' pages: a knob a macro moves has the grey needle, where the effect plays it, as an LFO's on a pad: the Delay's, the
  Reverb's, FX 3's and FX 4's eight; with a CC on it too the white needle stays the CC's. No slot: nothing of it runs.
The pictures of CYBER2.11: this script on its tree (python test_macro_ui.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from macrig import *

PIN = sys.argv[1:] == ["pin"]
LEVEL, PAN, RES = 0x04, 0x62, 0x11
u = Screen(mods=[("panpos", "lfo2", 0, 400)])
if not u.here and not PIN:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    done()
cell = lambda r, c: u.mix + CELLS(r, c)
S4 = [(1, 111, 30, 109), (1, 1, 30, 109), (288, 111, 30, 109), (288, 1, 30, 109)]


def sha(blank):
    """the glass, the four strips blank"""
    p = bytearray(u.pic())
    for x, y, w, h in S4 if blank else ():
        for r in range(h):
            o = (H - 1 - (y + r)) * W + x
            p[o:o + w] = bytes(w)
    return hashlib.sha256(p).hexdigest()[:12]


def rest():
    """no slot on a pad (its LFO moves a needle, whose layer is drawn again)"""
    for p in range(16):
        u.uc.mem_write(APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30 + 0x14, b"\0\0")
    u.steps(4)


def play():
    for p in range(8):
        u.s.pad_msg(0x42, p >> 2, p & 3, 60, 100)


def tour():
    """the Mixer, Mute, Solo, the Mixer, in one life: fingers on pads, knobs, notes; the glass at each stop"""
    out = []
    u.screen(2)
    for at in ("the Mixer", "Mute", "Solo", "the Mixer again"):
        u.mixer()
        blank = at in ("Mute", "Solo")
        out.append((at, sha(blank)))
        play()
        u.steps(9)
        out.append((at + ", playing", sha(blank)))
        u.on(cell(1, 2))
        u.on(cell(0, 3))
        out.append((at + ", two pads tapped", sha(blank)))
        for k, d in enumerate((-2600, 1900, 900, 1300)):
            u.enc(k, d)
        u.steps(4)
        out.append((at + ", the four knobs turned", sha(blank)))
        if at != "Solo":
            u.on(cell(1, 2))
            u.on(cell(0, 3))
        u.steps(60)
        out.append((at + ", later", sha(blank)))
    return out, [[u.padval(p, i) for i in (LEVEL, PAN)] for p in range(9)]


if PIN:
    print("WAS =", repr(par(tour, [()])[0]))
    sys.exit()
WAS = ([("the Mixer", "0bebb2f78007"), ("the Mixer, playing", "9eec3e711f2f"), ("the Mixer, two pads tapped", "a4aa8f5c9ee1"),
        ("the Mixer, the four knobs turned", "b9ca3af11cef"), ("the Mixer, later", "2226ff0464d6"), ("Mute", "9b7c1a2c0aea"),
        ("Mute, playing", "99ebfce181fc"), ("Mute, two pads tapped", "06cb00d6f27d"), ("Mute, the four knobs turned", "ed48af35d886"),
        ("Mute, later", "f382cd8a06a7"), ("Solo", "e855fb28a12c"), ("Solo, playing", "4062737babeb"), ("Solo, two pads tapped", "d0ca849f9c09"),
        ("Solo, the four knobs turned", "eb17d1b04deb"), ("Solo, later", "d0afa3b229df"), ("the Mixer again", "d818af7714a5"),
        ("the Mixer again, playing", "412a641886ee"), ("the Mixer again, two pads tapped", "b5e90befbf99"),
        ("the Mixer again, the four knobs turned", "179084c8020e"), ("the Mixer again, later", "0c88f8bff448")],
       [[-6000, 0], [-6000, 0], [-6000, 0], [-14400, 310], [-6000, 0], [-6000, 0], [-6000, 0], [-6000, 0], [0, 0]])
got = par(tour, [()])[0]
bad = [a for (a, x), (_, y) in zip(got[0], WAS[0]) if x != y]
check("Mixer, Mute, Solo: every pixel but the four strips' on Mute and Solo is CYBER2.11's, notes, muted and solo'd pads, knobs turned, at "
      f"{len(WAS[0])} stops", not bad and len(got[0]) == len(WAS[0]), bad)
check("...the pads' Level and Pan after the knobs: 2.11's", got[1] == WAS[1], (got[1], WAS[1]))


# ---- the bars
def bars():
    o = {}
    rest()
    o["at"] = u.to(), [u.bar_at(k) for k in range(4)]
    INK = {"grey": 1, "ink": 3, "cyan": 5, "black": 14, "dark": 26, "line": 22}
    pads = lambda: [u.padval(p, i) for p in range(16) for i in (LEVEL, PAN)]
    pal = lambda k: [n for n, c in INK.items() if c in set(u.crop(S4[k]))]
    fill = lambda k: sum(1 for r in range(1, 85) if u.crop((S4[k][0] + 2, S4[k][1] + 23 + r, 1, 1))[0] in (5, 26))    # the bar's rows filled
    o["first"] = [(pal(k), fill(k)) for k in range(4)], u.row2()
    # a drag on each, dark: every value to its row
    was, drawn = pads(), list(u.shown)
    u.parts.clear()
    o["drag"], o["rows"] = [], []
    for k, at in enumerate((30, 60, 90, 107)):
        u.finger(1, u.spot(k, 40), 2)
        u.finger(1, u.spot(k, at), 2)
        u.finger(1, None, 3)
        o["drag"].append(u.row2()[k])
        o["rows"].append(fill(k))
    o["ends"] = []
    for k in range(4):
        u.finger(1, u.spot(k, 60))
        for up in (28, 23, 5, -200, 103, 109, 300):
            u.finger(1, u.spot(k, up), 2)
            o["ends"].append(u.row2()[k])
        u.finger(1, u.spot(k, 40 + 15 * k), 2)
        u.finger(1, None, 2)
    o["quiet"] = u.bright(), pads() == was, u.scr(), [b - a for a, b in zip(drawn, u.shown)], sorted(set(u.parts) - set(S4)), len(u.parts)
    p = u.pic()
    u.steps(2)
    o["same"] = p == u.pic(), p == u.redrawn()
    # a tap: bright; the knobs
    vals = u.row2()
    u.tap(*u.spot(2, 60))
    o["tap"] = u.bright(), [pal(k) for k in range(4)], u.row2() == vals, vals
    for k, d in enumerate((120, 260, -190, 700)):
        u.enc(k, d)
    u.steps(3)
    o["knobs"] = [b - a for a, b in zip(vals, u.row2())], pads() == was
    u.tap(*u.spot(0, 95))
    now = u.row2()
    u.enc(0, 200)
    o["dark again"] = u.bright(), u.row2() == now, pads() != was
    # the choice stays
    u.tap(*u.spot(3, 60))
    seen = [(u.mixer(), u.bright())]
    seen += [(u.mixer(), u.enc(0, 100), u.row2() == now, u.bright())[0::3]]
    u.screen(2)
    seen += [(u.mixer(2), u.bright())]
    o["stays"] = seen
    return o


o = par(bars, [()])[0]
check("Mute: a strip each, MAC1 left above, MAC2 left below, MAC3 right above, MAC4 right below; empty and dark, no macro in the project",
      o["at"] == ((0x2F, 1, 0), S4) and o["first"] == ([(["grey", "ink", "dark"], 0)] * 4, [0] * 4), (o["at"], o["first"]))
want = [max(0, min(1000, ((a - 28) * 100 + 37) // 75 * 10)) for a in (30, 60, 90, 107)]
check("a drag sets its macro at the finger's height, and its bar's rows", o["drag"] == want and o["rows"] == [(v * 84 + 500) // 1000 for v in want], (o["drag"], want, o["rows"]))
check("...0 % and 100 % from 5 pixels before the ends on, past them, off the strip and off the screen too", o["ends"] == [0, 0, 0, 0, 1000, 1000, 1000] * 4, o["ends"])
check("...no tap, no pad's setting touched, no other screen; no layer drawn again, only the strips' own pieces", o["quiet"][:4] == (0, True, 0x2F, [0, 0]) and
      not o["quiet"][4], o["quiet"])
check("...what is on the glass is what a full redraw draws", o["same"] == (True, True), o["same"])
check("a tap: the four bright, no value moved", o["tap"][0] == 1 and all("cyan" in p and "dark" not in p for p in o["tap"][1]) and o["tap"][2], o["tap"])
check("...the four knobs turn the four macros, no pad's setting", all(o["knobs"][0][k] * (1, 1, -1, 1)[k] > 0 for k in range(4)) and o["knobs"][1], o["knobs"])
check("...a tap again: dark, Level and Pan are the knobs' again", o["dark again"] == (0, True, True), o["dark again"])
check("the choice stays: Solo, the Mixer, the Pads page, Mute", o["stays"] == [((0x2F, 1, 1), 1), ((0x2E, 0, 0), 1), ((0x2F, 1, 0), 1)], o["stays"])


# ---- the knobs: stock's percent
def law():
    TURNS = [10, 10, 30, 40, 40, 80, -20, -40, -400, -1200] + [-9000] * 4 + [5, 200, 390, 10, 4000] + [9000] * 6 + [-30, -10, 60] + \
        [-9000] * 5 + [390, 390, -100, -60, 500, -40, 30, 900, -900, 420, -7, 440, -1500]

    def percent():
        """a pad's Res by the same turns (the sample's Main page)"""
        u.show("sample", 0, 0)
        i = u.ids().index(RES)
        u.on(u.knob(i))
        u.steps(100)
        out = []
        for d in TURNS:
            u.enc(i % 4, d, 3)
            out.append(u.padval(0, RES))
        return out

    def macro():
        u.to()
        u.tap(*u.spot(0, 60))
        u.s.call(u.e.sym["mac_set"] | 1, 1, u.padval(0, RES))
        u.steps(100)
        out = []
        for d in TURNS:
            u.enc(1, d, 3)
            out.append(u.row2()[1])
        return out
    return par(percent, [()])[0], macro()


a, b = par(law, [()])[0]
check("bright, a macro's knob turns as a percent of stock's (Res of a pad, the same turns): slow, fast, past both ends", a == b and len(set(a)) > 8 and 0 in a and 1000 in a, (a, b))


# ---- fingers where they should do nothing else
def fingers():
    o = {}
    rest()
    u.to()
    state = lambda: (u.pic(), u.scr(), u.bright(), [u.padval(p, i) for p in range(16) for i in (LEVEL, PAN)])
    muted = lambda: [bytes(u.uc.mem_read(cell(r, c) + 4, 0x1A0 - 4)) for r in range(4) for c in range(4)]
    m0 = muted()
    u.finger(1, u.spot(0, 60), 2)                            # from a bar over the pads and back out
    for x in (60, 120, 200, 310):
        u.finger(1, (x, 170), 2)
    u.finger(1, None, 4)
    o["over the pads"] = muted() == m0, u.scr(), u.bright()
    u.finger(1, u.spot(0, 60), 2)                            # a second finger on the same bar; two bars at once
    u.finger(2, u.spot(0, 90), 2)
    u.finger(2, u.spot(0, 30), 2)
    v0 = u.row2()[0]
    u.finger(3, u.spot(3, 50), 2)
    u.finger(3, u.spot(3, 80), 2)
    u.finger(1, u.spot(0, 80), 2)
    o["two"] = v0, u.row2()[0], u.row2()[3]
    for n in (2, 1, 3):
        u.finger(n, None, 2)
    o["two, up"] = u.bright(), u.scr(), muted() == m0
    x, y, w, h = u.rect(cell(0, 0))                          # a pad at the strip's edge
    u.tap(x, y + h // 2)
    m1 = muted()
    u.tap(x, y + h // 2)
    o["the edge"] = m1 != m0, u.bright(), u.scr()
    u.finger(1, u.spot(1, 60), 2)                            # down on Mute, up on the Mixer; then down again on Mute
    u.mixer(2)
    u.finger(1, None, 4)
    a = state()
    for k in range(4):
        u.tap(*u.spot(k, 60))
        u.tap(*u.spot(k, 8))
        u.finger(1, u.spot(k, 30), 2)
        u.finger(1, u.spot(k, 100), 2)
        u.finger(1, None, 2)
    b = state()
    o["the Mixer"] = a[1:] == b[1:], a[0] == b[0], u.row2()
    u.mixer()
    u.tap(*u.spot(1, 60))
    o["down as MIX came"] = u.bright(), u.scr()
    u.finger(1, u.spot(1, 10), 2)                            # off the dots
    u.finger(1, u.spot(1, 60), 2)
    u.finger(1, None, 5)
    o["off the dots"] = u.scr(), u.bright()
    return o


o = par(fingers, [()])[0]
check("a finger that leaves a bar for the pads: no pad muted, none picked, the knobs' choice as it was", o["over the pads"] == (True, 0x2F, 0), o["over the pads"])
check("a second finger on a bar moves nothing; two bars at once each their own; no pad", o["two"] == (0, 690, 690) and o["two, up"] == (0, 0x2F, True), (o["two"], o["two, up"]))
check("a pad's tap at a strip's edge mutes it", o["the edge"] == (True, 0, 0x2F), o["the edge"])
check("the plain Mixer: a tap, a drag on its strips does nothing, moves no macro", o["the Mixer"][:2] == (True, True), o["the Mixer"])
check("a finger that was down as the MIX key came leaves its bar free", o["down as MIX came"] == (1, 0x2F), o["down as MIX came"])
check("a finger that slides off the dots opens nothing, taps nothing", o["off the dots"] == (0x2F, 1), o["off the dots"])


# ---- "..."
def dots(solo):
    u.to(solo)
    m, out = u.gui + P2.MV, []
    names = lambda: [u.cstr(u.r32(u.r32(u.r32(0x2401F4FC) + 0x54 * 28 + 8) + 4 * i)) for i in range(u.r32(u.r32(0x2401F4FC) + 0x54 * 28 + 12))]
    for k in range(4):
        u.dots(k)
        out.append((u.scr(), u.title(), u.r16(m + 0x9E50), u.r16(m + 0x9E4C), names()))
        u.key(7)
        out.append((u.scr(), u.r8(u.mix + MUTE), u.r8(SOLO)))
    return out


for name, g in zip(("Mute", "Solo"), par(dots, [(0,), (1,)])):
    check(f'"..." on {name}: the MOD page of each macro, its title, Source none, CC, LFO, MOD SEQ, LIVE REC, EXP1, EXP2, PUMP, LINR; BACK: {name}',
          g == [v for k in range(4) for v in ((0x13, f"MOD: MAC{k + 1}", IDS_M[k], 0x320, ["none", "CC", "LFO", "MOD SEQ", "LIVE REC", "SCRIPT", "EXP1", "EXP2", "PUMP", "LINR"]), (0x2F, 1, int(name == "Solo")))], g)


# ---- the grey needle on the effects' pages
FXPAGE = {"fx3bits": (FX3, 0x166, 1, 16, 4), "fx3crush": (FX3, 0x167, 0, 1000, 200), "fx3drive": (FX3, 0x168, 0, 1000, 700), "fx3gain": (FX3, 0x169, -24000, 12000, -3000),
          "fx4rate": (FX4, 0x16A, 0, None, 3), "fx4depth": (FX4, 0x16B, 0, 1000, 200), "fx4feedback": (FX4, 0x16C, -950, 950, -100), "fx4delay": (FX4, 0x16D, 0, None, 1),
          "feedback": (DELAY, 0x38, 0, 1000, 200), "decay": (REVERB, 0x37, 0, 1000, 200)}
GREY = 22


def needles(names):
    """for each knob (its page's row, id, range, setting): with nothing on it, with two slots of a macro and a CC of one; what is on the
    glass where its dial is"""
    out, runs, x = {}, [0], u.xml
    at = next((a & ~1 for n, a in u.e.sym.items() if n.startswith("fx34_grey")), None)
    if at:
        u.uc.hook_add(P2.UC_HOOK_CODE, lambda *a: runs.__setitem__(0, runs[0] + 1), begin=at, end=at)
        u.uc.ctl_flush_tb()
    for d, (r, _, _, _, v) in FXPAGE.items():
        x = fxcell(x, r, {d: v})
    u.load(x)

    def page(d, v, slots):
        """the page of knob d, set to v, with these slots [(source, slot, amount)]"""
        r, i = FXPAGE[d][:2]
        u.screen(2)
        if r in (DELAY, REVERB):                             # (stock's sums take both at a load; FX 3 and FX 4 read them in every block)
            u.load(fxcell(x, r, {d: v}, [(d, {0x14: "mod6"}.get(s, 'midicc" mchan="0" ccnum="20'), n, a) for s, n, a in slots]))
        else:
            e = u.r32(row(r) + 4)
            e = next(e + 8 * n for n in range(u.r16(row(r) + 10)) if u.r16(e + 8 * n) == i)
            u.uc.mem_write(e + 4, struct.pack("<i", v))
            u.uc.mem_write(u.r32(row(r) + 0x10), b"".join(struct.pack("<iHHhH", a, s, i, n, 0) for s, n, a in slots))
            u.uc.mem_write(row(r) + 0x14, struct.pack("<H", len(slots)))
        macro(0, 20)
        u.uc.mem_write(APP + 0x28, struct.pack("<H", 0x300 + 0x10 * r))
        u.screen(0x23, 10)
        view = u.r32(u.gui + 0x2B4)
        return next(k for k in (view + 0x490 + 0x3D0 * n for n in range(8)) if u.r16(k + 0x94) == i and not u.r8(k + 0x30))

    def macro(v, n=40):
        assert u.s.call(u.e.sym["mac_set"] | 1, 1, v)[0]
        u.steps(n)
    for d in names:
        r, i, lo, hi, v = FXPAGE[d]
        ran = runs[0]
        k = page(d, v, [])
        hi = u.r32(u.r32(0x2401F4FC) + 28 * i + 12) - 1 if hi is None else hi      # (a list: its names)
        a, b, w, h = u.rect(k)
        cx, cy = a + w // 2, b + h // 2 + (0 if u.r8(k + 0x3C9) else 4)
        dial = [(H - 1 - b) * W + a for a in range(cx - 17, cx + 18) for b in range(cy - 17, cy + 18) if (a - cx) ** 2 + (b - cy) ** 2 < 16 ** 2]
        needle = lambda p: {q for q in dial if p[q] == 15}   # (and the arc, whose ink it is)
        glass = lambda: bytes(20 * W) + u.pic()[20 * W:]     # (the title bar's CPU and RAM move)
        macro(1000)
        plain, ran = glass(), runs[0] - ran
        at = lambda *m: max(lo, min(hi, int(v + sum(m) * (hi - lo) + (0.5 if v + sum(m) * (hi - lo) >= 0 else -0.5))))
        plays = [at(0.9 * 0.7 - 0.25 * 0.7), at(0.9 - 0.25), at(0.9 - 0.25, 0.1 * 100 / 127)]
        to = []
        for g in plays + [at(0.1 * 100 / 127)]:              # stock's needle there
            page(d, g, [])
            to.append(needle(glass()))
        page(d, v, [(0x14, 0, 900), (0x14, 1, -250)])
        lit = glass()                                        # (the Delay's and the Reverb's "..." boxes light up, nothing else)
        rest = {(p, q) for p, q in zip(plain, lit) if p != q} == ({(1, 10)} if r in (DELAY, REVERB) else set())
        plain = lit
        got = []
        for m in (700, 1000):
            macro(m)
            got.append(glass())
        still = list(u.shown)
        u.steps(30)
        still = u.shown[1] - still[1]
        macro(0)
        back = glass() == plain
        page(d, v, [(0x14, 0, 900), (0x14, 1, -250), (0x8000 | 20, 2, 100)])
        u.midi(0xB0, 20, 100)
        u.steps(4)
        white = needle(glass())
        macro(1000)
        both = glass()
        base = needle(plain)
        grey = lambda p: {q for q in range(W * H) if p[q] == GREY and plain[q] != GREY}
        right = lambda p, n, w: grey(p) - w == n - w and grey(p) & w <= n and len(grey(p) - w) > 2 and w - needle(p) <= n     # under the white one, over the arc
        out[d] = (rest, ran, back, still, [right(p, n, base) and all(a == b or a == GREY for a, b in zip(p, plain)) for p, n in zip(got, to)], white == to[3], right(both, to[2], to[3]), plays)
    return out, runs[0], u.s.b.crashes + u.s.b.wild


got = par(needles, [(("fx3bits", "fx3crush"),), (("fx3drive", "fx3gain"),), (("fx4rate", "fx4depth"),), (("fx4feedback", "fx4delay"),), (("feedback", "decay"),)])
o = {d: g for a in got for d, g in a[0].items()}
for name, ds in (("the Delay and the Reverb", ("feedback", "decay")), ("FX 3", list(FXPAGE)[:4]), ("FX 4", list(FXPAGE)[4:8])):
    bad = {d: o[d] for d in ds if o[d][4] != [True, True] or not o[d][0] or not o[d][2] or o[d][3]}
    check(f"{name}: a knob a macro moves has a grey needle where the effect plays it (two slots, 70 %, 100 %), nothing else moves; at 0 % none; at rest nothing is drawn", not bad, bad)
    bad = {d: o[d] for d in ds if not (o[d][5] and o[d][6])}
    check("...with a CC on it too: the white needle the CC's, the grey one all of it", not bad, bad)
check("no slot there: nothing of it runs, whatever the macros do", all(g[1] == 0 for g in o.values()) and all(a[1] > 0 for a in got[:4]) and not any(a[2] for a in got), [(a[1], a[2]) for a in got])


# ---- what a move costs
def cost():
    rest()
    u.to()
    u.steps(30)
    still = u.frames(24)
    n = [0]

    def moving(ks):
        out = []
        for i in range(12):
            for k in ks:
                n[0] += 1
                u.s.call(u.e.sym["mac_set"] | 1, k, 100 + 37 * n[0] % 900)
            out += u.frames(1)
        return out
    u.parts.clear()
    one, parts, four = moving([0]), len(u.parts), moving(range(4))
    u.uc.mem_write(u.gui + 0x2B8, b"\1")
    return still, one, parts, four, u.frames(1)


still, one, parts, four, whole = par(cost, [()])[0]
print(f"   Mute, a frame: nothing moves {max(still)}; one macro moves {max(one)}, the four {max(four)}; the whole view drawn {whole[0]}")
check("a macro that moves costs its strip: 5,000 instructions a frame at most, the four 16,000 (the whole view: 80,000)",
      max(one) - max(still) <= 5000 and max(four) - max(still) <= 16000 and parts == 12, (still, one, parts, four, whole))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
