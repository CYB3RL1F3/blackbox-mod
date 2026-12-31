"""MAC1 .. MAC4 (2.12): the page that lists what a macro moves (maclist.c), behind "List" on its MOD page: the whole firmware, noise
at power-on, real touches, encoders and keys, the lines read off the glass.
- A macro's MOD page has List top right; every other MOD page (a pad's, a send's, an FX's) keeps its header, before and after.
- The list: a line for each slot on this macro, the pads in grid order, then the Delay, the Reverb, FX 3, FX 4: the name the grid shows
  (a given name, the file's without its ending, else Pad and its number), the setting as its own MOD page's title writes it, for every
  setting there is (no table to keep up), the Amount with its sign. None: that, and where to choose one.
- The encoders and a tap choose the line lit, the window follows, both ends held; nothing is written: every store, the project's
  "changed" mark, the sound's code untouched.
- The top right button: MAC1, 2, 3, 4, 1. List, lit, and BACK come back to that macro's MOD page, on the row it was on; BACK there goes to
  Mute or Solo as without the list. Any other key leaves as from the MOD page; a Learn that waited is off.
- A slot changed, gone, come, a project loaded meanwhile: on the glass within 24 frames, and a frame that has nothing new draws nothing.
- Costs: opening at most what opening the MOD page takes, a line further at most a row further there, at rest at most its rest; closed:
  never called, nor ever by the audio task."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from unicorn import UC_HOOK_CODE

from macrig import *

LEARN, PLAY, TITLE, LIST = 0x9E54, 0x3AC, 0x510, 0x5B0
STOCK = {TITLE: (0, 182, 191, 38), LEARN: (192, 182, 80, 38), PLAY: (273, 182, 47, 38)}
MINE = {TITLE: (0, 182, 174, 38), LEARN: (175, 182, 80, 38), PLAY: (256, 182, 64, 38)}
INK, BLACK, PINK = 3, 14, 4
COLS = ((6, 24), (164, 16), (314 - 42, 7))                  # x, characters: the pad, the setting, the Amount
u = Screen()
if "ml_frame" not in u.e.sym:
    check("this build has the list of what a macro moves (maclist.c)", False)
    done()
mv = u.gui + P2.MV
font = bytes(u.uc.mem_read(0x080ECDC4, 0x60 * 8))
GLYPH = {tuple(font[8 * i + r] >> 2 for r in range(8)): chr(32 + i) for i in range(0x5F)}
CELL = lambda c: APP + (0x2FC0 + (c >> 4 & 15) * 0x18 if c & 0x300 else 0x1840 + (c >> 4) * 0xF0 + (c & 3) * 0x30)    # noqa: E731
ORDER = [r << 4 | c for r in range(4) for c in range(4)] + [0x300, 0x310, 0x330, 0x340]
FXN = {0x300: "Delay", 0x310: "Reverb", 0x330: "FX 3", 0x340: "FX 4"}


def put(c, slots):
    """cell c's slots [(amount, source, setting, slot)], as a load or a CC leaves them"""
    a = u.r32(CELL(c) + 0x10)
    u.uc.mem_write(a, b"".join(struct.pack("<iHHhH", *s, 0) for s in slots))
    u.uc.mem_write(CELL(c) + 0x14, struct.pack("<H", len(slots)))


def clear():
    for c in ORDER:
        put(c, [])


def name(c, t):
    """the pad's name, as the keyboard gives it"""
    u.uc.mem_write(SCRATCH + 0x700, t.encode() + b"\0")
    assert u.s.call(u.e.sym["name_set"] | 1, CELL(c), SCRATCH + 0x700)[0]


def title(c, i):
    """what setting i's own MOD page says on cell c: stock's refresh of it"""
    r = SCRATCH + 0x740
    u.uc.mem_write(r, struct.pack("<IHH", 0x080EAF38, c, 0))
    assert u.s.call(0x080B76A4, mv, r)[0]
    u.uc.mem_write(mv + 0x9E50, struct.pack("<H", i))
    u.uc.mem_write(r, struct.pack("<HHIHHiii", 0x66, 0, 0x080CFBA4, c, 0, 0, 0, 0))
    assert u.s.call(u.e.sym["sqp_msg"] | 1, mv, r)[0]
    t = u.title()
    assert t.startswith("MOD:"), t
    return t[5:]                                            # (four settings have no name of their own)


def lines():
    """the fifteen lines on the glass: (pad, setting, Amount), lit or not; None: a black one"""
    p, out = u.pic(), []
    for r in range(15):
        y = 60 + 12 * r
        lit = p[y * W + 1] == PINK
        ink = BLACK if lit else INK
        assert set(p[y * W:(y + 12) * W]) <= ({PINK, BLACK} if lit else {0, INK}), (r, set(p[y * W:(y + 12) * W]))
        t = ["".join(GLYPH.get(tuple(sum((p[(y + 2 + k) * W + x + 6 * n + b] == ink) << 5 - b for b in range(6)) for k in range(8)), "?")
                     for n in range(m)).rstrip() for x, m in COLS]
        t[2] = t[2].strip()
        out.append((*t, lit) if any(t) or lit else None)
    return out


def per(v): return ("+" if v > 0 else "-" if v < 0 else "") + f"{abs(v) / 10:.1f}%"
def head(): return {o: u.rect(mv + o) for o in STOCK}, [u.cstr(mv + o + 0x65) for o in (LEARN, PLAY)], u.r8(mv + LEARN + 0x96)
def open_list(k, solo=0, n=8):
    u.to(solo)
    u.dots(k)
    u.on(mv + PLAY, n)
def row(): return u.r32(mv + LIST + 0x986C)
def stores():
    """each cell's settings and slots (their unused halfwords are noise), and "changed\""""
    out = [u.r8(APP + 0x8CC4)]
    for c in ORDER + [0x320]:
        e, s = u.r32(CELL(c) + 4), u.r32(CELL(c) + 0x10)
        out += [(u.r16(e + 8 * i), u.r32(e + 8 * i + 4)) for i in range(u.r16(CELL(c) + 10))]
        out += [bytes(u.uc.mem_read(s + 12 * i, 10)) for i in range(u.r16(CELL(c) + 0x14))]
    return out
def look():
    """the glass; its two whites are one (ink 3, and 15, which a button keeps once it has been lit, as stock's own Learn)"""
    return u.pic().replace(b"\x0f", b"\3")


# ---- the header, there and nowhere else
def header():
    o, other = {}, lambda c, i: (title(c, i), head())[1]
    u.screen(2)
    u.pick("sample")
    u.uc.mem_write(APP + 0x8CC6, b"\1")
    u.screen(0x18)
    u.key(0xC)                                               # INFO: the MOD page of the knob chosen
    o["a pad's"], o["pic"] = (u.scr(), head()), look()
    u.key(7)
    u.to()
    u.dots(1)
    o["a macro's"] = u.scr(), u.title(), head()
    u.on(mv + PLAY, 8)
    o["the list"] = u.scr(), u.title(), head()
    u.key(0xF9, 1)                                           # the PADS key, the list still up
    o["left"] = u.scr()
    u.to()
    u.dots(1)
    u.key(0xF9, 1)
    o["left"] = o["left"] == u.scr()                         # as from the MOD page
    u.pick("sample")
    u.screen(0x18)
    u.key(0xC)
    o["a pad's again"] = (u.scr(), head()), look() == o.pop("pic")
    o["others"] = [other(c, i) for c, i in ((0x11, 0xDA), (0x300, 0x2C), (0x310, 0x37), (0x330, 0x166), (0x100, 0x04))]
    return o


o = par(header, [()])[0]
plain = (STOCK, ["Learn", ""], 0)
check("a macro's MOD page: List, top right", o["a macro's"] == (0x13, "MOD: MAC2", (MINE, ["Learn", "List"], 0)), o["a macro's"])
check("its list: MAC2 moves, List lit, the next macro", o["the list"] == (0x13, "MAC2 moves", (MINE, ["List", "MAC3"], 1)), o["the list"])
check("a pad's MOD page: stock's header, the same picture before a list and after one left by another key; a send's, the FX's, a sequence's",
      o["a pad's"] == (0x13, plain) and o["left"] and o["a pad's again"] == ((0x13, plain), True) and all(h == plain for h in o["others"]), o)


# ---- the lines
def content():
    clear()
    name(0x00, "KICK.ONE")
    name(0x23, "{welve chars")
    slots = {0x00: [(600, 0x13, 0xC8, 0), (-5, 0x13, 0xC8, 1), (1000, 0x14, 0x5C, 0)], 0x03: [(250, 0x13, 0x6C, 2)], 0x02: [(250, 0x13, 0x6C, 2)],
             0x11: [(-1000, 0x13, 0x17C, 0), (1, 0x13, 0xAA, 0)], 0x20: [(0, 0x13, 0xD9, 0)], 0x23: [(1000, 0x13, 0xEB, 0), (300, 0x15, 0xEC, 0)],
             0x33: [(99, 0x13, 0x14F, 1), (99, 0x4000, 0x14E, 1)], 0x300: [(400, 0x13, 0x2C, 0)], 0x310: [(-400, 0x13, 0x37, 1)],
             0x330: [(70, 0x13, 0x166, 0)], 0x340: [(-70, 0x13, 0x16A, 0), (5, 0x8014, 0x16A, 1)]}
    for c, s in slots.items():
        put(c, s)
    names = {0x00: "KICK", 0x23: "{welve chars", 0x20: "Pad 9", 0x33: "Pad 16", 0x02: "s", 0x03: "s", 0x11: "s", **FXN}
    want = [(names[c], title(c, d), per(a)) for c in ORDER for a, s, d, _ in slots.get(c, []) if s == 0x13]
    was = stores()
    open_list(0)
    got, a = lines(), u.pic()
    u.on(mv + PLAY, 8)
    two = u.title(), lines()[:2]
    u.on(mv + PLAY, 8)
    three = u.title(), lines()[:2]
    u.on(mv + PLAY, 8)
    none = u.title(), u.pic()
    u.on(mv + PLAY, 8)
    return want, got, two, three, none[0], len(set(none[1][60 * W:])), u.title(), u.pic() == a, u.redrawn() == a, stores() == was, title(0x00, 0x5C), title(0x23, 0xEC)


want, got, two, three, four, inks, one, same, whole, ro, pitch, res2 = par(content, [()])[0]
check("a line for each slot on MAC1: the pads in grid order, the Delay, the Reverb, FX 3, FX 4; name, setting, Amount", [g and g[:3] for g in got] == want + [None] * (15 - len(want)) and
      len(want) == 13, (got, want))
check("...a Slicer's Direction, a Clip's Reverse, Main+'s Cutoff 2, the grains' own names", [w[1] for w in want[2:7]] == ["Reverse", "Direction", "Grain Size", "Scan", "FX1 Send"], want)
check("...the first one lit", [g[3] for g in got if g] == [True] + [False] * 12, got)
check("the next macro's button: MAC2's, MAC3's, MAC4's (nothing: a text), MAC1's again", two == ("MAC2 moves", [("KICK", pitch, "+100.0%", True), None]) and
      three == ("MAC3 moves", [("{welve chars", res2, "+30.0%", True), None]) and four == "MAC4 moves" and inks == 2 and one == "MAC1 moves" and same, (two, three, four, inks, one, same))
check("...as a full redraw draws it; no store written, the project not changed", whole and ro, (whole, ro))


P_DIR = 0x13C                                                # a Slicer's Direction: its MOD page, and its slots, are Reverse's (seqpage.c)


def every(part):
    """each registered setting's name, 12 a pad"""
    reg = u.r32(0x2401F4FC)
    ids = [i for i in range(1, 500) if u.r16(reg + 28 * i) and u.r32(reg + 28 * i + 4) and i != P_DIR][part::3]
    clear()
    say = {i: title(ORDER[k // 12], i) for k, i in enumerate(ids)}
    for n in range(0, len(ids), 12):
        put(ORDER[n // 12], [(1, 0x13, i, 0) for i in ids[n:n + 12]])
    open_list(0)
    got = [g[1] for g in lines() if g]
    while len(got) < len(ids):                              # a line further, the last one in sight
        was = u.pic()
        for _ in range(12):
            u.enc(0, 120, 1)
            if u.pic() != was:
                break
        r = u.r32(mv + LIST + 0x9884)
        if r >= len(got):
            got.append(lines()[14][1])
    return [(hex(i), say[i], g) for i, g in zip(ids, got) if say[i][:16] != g], len(ids), len(got)


g = par(every, [(k,) for k in range(3)])
check(f"every setting of the registry ({sum(x[1] for x in g)}), as its MOD page writes it", not any(x[0] for x in g) and all(x[1] == x[2] for x in g) and sum(x[1] for x in g) > 300, g)


# ---- the line lit
def moves():
    o = {}
    clear()
    for n, c in enumerate(ORDER):
        put(c, [(10 * n + k + 1, 0x16, (0xC8, 0x5C, 4, 0x62)[k & 3] if n < 16 else (0x2C, 0x37, 0x166, 0x16A)[n - 16], k) for k in range(12)])
    was = stores()
    all_ = [per(10 * n + k + 1) for n in range(20) for k in range(12)]
    open_list(3)
    at = lambda: ([g[2] for g in lines()], [g[3] for g in lines()].index(True))
    o["first"] = at() == (all_[:15], 0)
    u.enc(0, -4000)
    o["the start"] = at() == (all_[:15], 0)
    def right():
        """a window of the slots in order, stock's scroller in it"""
        (a, i), s = at(), u.r32(mv + LIST + 0x9884)
        return (s, i) if a == all_[s - i:s - i + 15] else (s, i, a)
    seen = [right()]
    for k in (0, 1, 2, 3) * 8:
        u.enc(k, 440)
        seen.append(right())
    o["down"] = (all(len(s) == 2 and s[1] == min(s[0], 14) for s in seen) and all(0 <= b[0] - a[0] <= 2 for a, b in zip(seen, seen[1:])) and
                 all(seen[k + 1][0] + seen[k + 5][0] > 2 * seen[k][0] for k in range(4)) and 30 <= seen[-1][0] <= 36) or seen
    s = seen[-1][0]
    u.enc(0, -900)
    n = right()
    o["up"] = (len(n) == 2 and s - 3 <= n[0] < s and n[0] - n[1] == s - 14) or (s, n)     # the window stays: the line is in it
    u.tap(100, 179 - 12 * 3 - 6)
    o["a tap"] = right() == (s - 11, 3) or right()
    pic = u.pic()
    u.tap(100, 179 - 12 * 3 - 6)
    o["the same"] = u.pic() == pic
    for _ in range(12):
        u.enc(1, 9000)
    o["the end"] = at() == (all_[-15:], 14)
    o["stores"] = stores() == was
    put(0x340, [])
    put(0x330, [])
    u.steps(44)
    o["shorter"] = at() == (all_[-39:-24], 14) or at()
    o["bad"] = u.s.b.crashes + u.s.b.wild
    return o


o = par(moves, [()])[0]
check("240 lines: each encoder goes a line a detent, one of stock's rows a detent, the window follows; both ends hold; a tap lights its line", all(o[k] is True for k in
      ("first", "the start", "down", "up", "a tap", "the same", "the end")), o)
check("...nothing written; the list grown shorter: its end, no crash", o["stores"] and o["shorter"] is True and not o["bad"], o)


# ---- there and back
def ways(solo):
    o = {}
    clear()
    put(0x00, [(600, 0x13, 0xC8, 0)])
    u.to(solo)
    before = u.pic()
    u.dots(0)
    was = u.r8(APP + 0x8CA5), bytes(u.uc.mem_read(APP + 4, 16))
    u.enc(0, 800, 8)
    r, mod = row(), look()
    u.on(mv + PLAY, 8)
    a = lines()[0]
    u.on(mv + LEARN, 8)
    o["List"] = u.title(), row() == r, look() == mod, u.redrawn() and look() == mod, head() == (MINE, ["Learn", "List"], 0), u.r8(APP + 0x8CA5) == was[0], r
    u.on(mv + PLAY, 8)
    o["again"] = lines()[0] == a
    u.key(7, 0, 1)
    first = u.title(), u.scr()
    u.steps(5)
    o["BACK"] = first, u.title(), row() == r, look() == mod, u.redrawn() and look() == mod, (u.r8(APP + 0x8CA5), bytes(u.uc.mem_read(APP + 4, 16))) == was[:2]
    u.enc(1, 440)                                           # the page works: its Source turned
    o["alive"] = u.fxslots(EQ)
    u.enc(1, -440)
    u.on(mv + PLAY, 8)
    for _ in range(3):
        u.on(mv + PLAY, 8)
    u.key(7)
    o["MAC4"] = u.title(), u.r8(APP + 0x8CA5) == was[0]
    u.enc(0, -4000)
    u.enc(1, 440)
    o["its slot"] = [s[2] for s in u.fxslots(EQ)]
    u.enc(1, -440)
    u.key(7)
    o["home"] = (u.scr(), u.r8(u.mix + MUTE), u.r8(SOLO)), u.pic() == before
    return o


for solo, o in enumerate(par(ways, [(0,), (1,)])):
    w = ("Mute", "Solo")[solo]
    check(f"{w}: List lit comes back to the MOD page, its row, its picture", o["List"][:-1] == ("MOD: MAC1",) + (True,) * 5 and o["List"][-1] == 2 and o["again"], o)
    check("...BACK too, in one frame, the app as before the list; the page's rows still turn", o["BACK"] == (("MOD: MAC1", 0x13), "MOD: MAC1") + (True,) * 4 and
          len(o["alive"]) == 1 and o["alive"][0][2] == 0xC5, o)
    check("...from MAC4's list MAC4's page; BACK there: " + w, o["MAC4"] == ("MOD: MAC4", True) and o["its slot"] == [0xDE] and o["home"] == ((0x2F, 1, solo), True), o)


def learn():
    u.to()
    u.dots(2)
    u.on(mv + LEARN)
    lit = u.r8(mv + LEARN + 0x96)
    u.on(mv + PLAY, 8)
    u.midi(0xB0, 33, 90)
    a = u.fxslots(EQ), u.title(), u.r8(mv + LEARN + 0x96)
    u.key(7)
    u.midi(0xB0, 33, 40)
    off = u.fxslots(EQ), u.r8(mv + LEARN + 0x96)
    u.on(mv + LEARN)
    u.midi(0xB0, 33, 40)
    return lit, a, off, [s[1:3] for s in u.fxslots(EQ)]


g = par(learn, [()])[0]
check("a Learn that waits is off once the list is up; Learn works after it", g == (1, ([], "MAC3 moves", 1), ([], 0), [(0x8000 | 33, 0xC7)]), g)


# ---- live
def live():
    o = {}
    clear()
    put(0x31, [(100, 0x13, 0xC8, 0)])
    pitch, was = [[title(0x31, i), "-35.5%"] for i in (0x5C, 0xC8)]
    open_list(0)
    def when(f, most=60):
        for n in range(most):
            u.steps(1)
            if f(lines()):
                return n + 1
        return 999
    u.steps(30)
    n0 = list(u.shown)
    u.steps(40)
    o["quiet"] = [b - a for a, b in zip(n0, u.shown)][1]
    put(0x31, [(-355, 0x13, 0xC8, 0)])
    o["Amount"] = when(lambda x: x[0][2] == "-35.5%")
    u.uc.mem_write(u.r32(CELL(0x31) + 0x10) + 6, struct.pack("<H", 0x5C))
    o["setting"] = when(lambda x: list(x[0][1:3]) == pitch) if pitch != was and list(lines()[0][1:3]) == was else (pitch, was, lines()[0])
    u.uc.mem_write(u.r32(CELL(0x31) + 0x10) + 6, struct.pack("<H", 0xC8))
    put(0x340, [(20, 0x13, 0x16A, 0)])
    o["come"] = when(lambda x: x[1] and x[1][0] == "FX 4")
    put(0x31, [(-355, 0x14, 0xC8, 0)])
    o["gone"] = when(lambda x: x[0][0] == "FX 4" and not x[1])
    name(0x02, "Renamed")
    put(0x02, [(20, 0x13, 0xC8, 0)])
    o["named"] = when(lambda x: x[0][0] == "Renamed")
    at = re.search(r'<cell row="0" column="0" layer="0".*?(?=<slices)', u.xml, re.S).group(0)
    assert u.s.request_load(u.xml.replace(at, at + '<modsource dest="pitch" src="mod5" slot="0" amount="777"/>\n').encode())[0]
    for k in range(80):
        assert u.s.step(gui=k % 3 == 0), u.s.b.crashes
    u.steps(24)
    o["a load"] = [g and g[:3] for g in lines()[:2]], u.title(), u.scr()
    o["bad"] = u.s.b.crashes + u.s.b.wild
    return o


o = par(live, [()])[0]
check("a slot's Amount changed, its setting alone changed, one come, gone, a pad named anew: there within 24 frames; nothing new: nothing drawn", all(o[k] <= 24 for k in ("Amount", "setting", "come", "gone", "named")) and o["quiet"] == 0, o)
check("...a project loaded while it is up: its own", o["a load"] == ([("s", "Pitch", "+77.7%"), None], "MAC1 moves", 0x13) and not o["bad"], o)


# ---- what it costs
WORST = "Twelve chars"                                       # the keyboard's most


def cost(full):
    clear()
    for n, c in enumerate(ORDER[:16] if full else ()):
        put(c, [(-1000 + n, 0x13, d, k & 3) for k, d in enumerate((0x183, 0x17C, 0xEB, 0x14F) * 3)])
        name(c, WORST)
    o, hits = {}, [0]
    def rel(at):
        u.fingers = [(at[0] + at[2] // 2, at[1] + min(at[3] // 2, 10))]
        u.steps(3)
        u.fingers = []
        return u.frames(14)
    def turns(n):
        r = []
        for _ in range(n):
            u.turn(0, 440)
            r += u.frames(2)
        return r
    u.to()
    o["MOD opened"] = rel(u.bar_at(0))
    u.steps(10)
    o["MOD rest"] = u.frames(40)
    o["MOD row"] = turns(4)
    o["opened"] = rel(u.rect(mv + PLAY))
    u.steps(30)
    o["rest"] = u.frames(40)
    o["line"] = turns(18)
    o["next"] = rel(u.rect(mv + PLAY))
    for f in FN:
        u.uc.hook_add(UC_HOOK_CODE, lambda *a: hits.__setitem__(0, hits[0] + 1), begin=u.e.sym[f] & ~1, end=u.e.sym[f] & ~1)
    u.uc.ctl_flush_tb()
    for _ in range(8):
        assert u.s.audio_block()
    o["audio"] = hits[0]
    u.steps(4)
    o["up"] = hits[0]
    for k in range(2):
        u.key(0xF9, 1)
        u.pick("sample")
        hits[0] *= not k                                     # (the first page after a macro's puts stock's header back)
        for n in (2, 0x18, 0x2C, 0x30):
            u.screen(n, 8)
        u.to(1)
        u.screen(0x18)
        u.uc.mem_write(APP + 0x8CC6, b"\1")
        u.key(0xC)
        u.enc(0, 440)
        u.midi(0xB0, 33, 90)
    o["closed"] = u.scr(), hits[0]
    return o


FN = ("ml_frame", "ml_msg", "ml_click", "ml_head", "ml_off", "list_draw", "list_down")
for full, o in zip((0, 1), par(cost, [(0,), (1,)])):
    print(f"   {'192 lines' if full else 'empty'}: opened {o['opened'][:7]}, the next macro's {max(o['next'])} (the MOD page {max(o['MOD opened'])}); at rest {sum(o['rest']) / 40:.0f}, "
          f"at most {max(o['rest'])} ({sum(o['MOD rest']) / 40:.0f}, {max(o['MOD rest'])}); a line further {max(o['line'])} (a row {max(o['MOD row'])})")
    check(("192 lines" if full else "none") + ": no frame of its opening dearer than the MOD page's, after the first at most half of it; a line further at most a row further there",
          max(o["opened"] + o["next"]) <= max(o["MOD opened"]) and max(o["opened"][1:]) <= max(o["MOD opened"]) / 2 and max(o["line"]) <= max(o["MOD row"]), o)
    check("...at rest no more than the MOD page's rest", sum(o["rest"]) <= sum(o["MOD rest"]) and max(o["rest"]) <= max(o["MOD rest"]), o)
    check("...closed: never called, on any other page; nor by the audio task, up or not", o["closed"] == (0x13, 0) and o["audio"] == 0 and o["up"] > 0, o)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild))
done()
