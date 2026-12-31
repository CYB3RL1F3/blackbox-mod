"""The pad view's second pages (page2.c): a press on MAIN while Main is open shows Main+, one on LFO while LFO is open
LFO+; another press goes back. Whole firmware, real taps on the tabs, on a pad of each of the nine kinds:
- the tabs' labels, the lit one, the eight knobs, the page number (stock's), the pictures against a whole redraw;
- looking at a page writes nothing to the pad's settings;
- the second page through every way out of the page and back.
test_page2_knobs.py: the eight knobs. test_page2_mod.py: INFO, the "..." boxes, Learn. test_page2_text.py, test_page2_over.py: the words under the knobs.
test_page2_off.py: without bank 2, and the costs."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

MAIN, POS, LFO, GRAN, CONF = range(5)
u = Unit()
first = {}                                      # Main's and LFO's own eight names, by kind, as each page opens


def tabs(gran, up):
    return [["Main", "Main+"][up == 1], "Pos", ["LFO", "LFO+"][up == 3]] + ["Gran"] * gran + ["Conf"]


def shows(label, kind, page, up):
    """the page `page` of a pad of that kind is on screen, its second one up (1 Main+, 3 LFO+) or not"""
    gran = kind == "granular"
    lit = {0: ["Main", "Main+"][up == 1], 1: "Pos", 2: ["LFO", "LFO+"][up == 3], 3: "Gran" if gran else "LFO+"}.get(page, "Conf")
    want = MAIN3 if up == 1 else LFO2 if up == 3 or (page == 3 and not gran) else first.get((kind, page))
    b, all_, on = u.bar()
    if page == 3 and not gran:
        up = 3
    names = [n for i, n in enumerate(u.names()) if u.live(i)]
    if want is None:
        want = first[kind, page] = names
        if page in (0, 2) and names[0] != ("LEVEL", "", "WAVEFORM")[page]:
            want = "Main's or LFO's own"
    ok = u.scr() == 0x18 + page and u.page() == page and (b, all_, on) == (int(gran), tabs(gran, up), [lit]) and (page == 1 or names == want)
    check(label, ok, (hex(u.scr()), u.page(), b, all_, on, names))
    return ok


# ---- the presses
for kind in KINDS:
    u.pick(kind)
    u.screen(0x18)
    before = u.entries()
    ok = [shows(f"{kind}: Main opens as ever", kind, MAIN, 0)]
    drawn = []
    for tab, up, what in ((MAIN, 1, "MAIN again: Main+"), (MAIN, 0, "MAIN once more: Main"), (LFO, 0, "LFO"), (LFO, 3, "LFO again: LFO+"),
                          (LFO, 0, "LFO once more: LFO"), (LFO, 3, "and LFO+"), (MAIN, 0, "MAIN from LFO+: Main"), (MAIN, 1, "and Main+"),
                          (LFO, 0, "LFO from Main+: LFO"), (MAIN, 0, "Main")):
        u.press(tab)
        shows(f"{kind}: {what}", kind, tab, up)
        if up == 1:
            check(f"{kind}: Main+ shows the pad's settings, or the defaults of those it does not hold", (u.ids(), u.vals(), u.texts()) ==
                  (IDS3, DEF3, [says(i, v, 1) for i, v in enumerate(DEF3)]), (u.ids(), u.vals(), u.texts()))
        p = u.pic()
        drawn.append(p == u.redrawn())
    check(f"{kind}: each of the ten pages is what a whole redraw makes of it", all(drawn), drawn)
    check(f"{kind}: looking at the pages wrote nothing to the pad's settings", u.entries() == before,
          [(hex(a), v) for a, v in u.entries() if (a, v) not in before])
    if kind == "granular":
        u.press(GRAN)
        shows("granular: Gran keeps its page and its tab", kind, GRAN, 0)
        check("...its own six knobs", names_ok := u.names()[0].startswith("GRAIN"), u.names())

# ---- the ways out and back
u.show("sample", MAIN, 1)
u.key(7)
check("BACK leaves the pad's pages", u.scr() == 6, hex(u.scr()))
u.key(0xC)
shows("...INFO on the pad opens the page left: Main+", "sample", MAIN, 1)
back = []
for b in range(8):                              # the buttons: SONGS .. PADS, each time by way of the pads' screen
    u.key(0xF9, b)
    away = u.scr()
    u.pick("sample")
    u.screen(0x18)
    back.append((hex(away), u.names() == MAIN3, u.bar()[2]))
check("each of the screens' buttons, then the pad's Main again: Main+ still, as stock keeps its page",
      all(a != "0x18" and n and t == ["Main+"] for a, n, t in back), back)
for kind in ("granular", "osc", "sample"):
    u.pick(kind)
    u.screen(0x18)
    shows(f"another pad picked: {kind}'s Main+", kind, MAIN, 1)
u.on(u.pv + 0xAD0)
check("the pad's name tapped: the keyboard", u.scr() == 0x10, hex(u.scr()))
u.key(7)
shows("...BACK: Main+", "sample", MAIN, 1)
p = u.pic()
check("...as a whole redraw makes it", p == u.redrawn())
for name, w in (("mode", 0x808), ("pad", 0x968)):
    u.on(u.pv + w, 6)
    hid = u.r8(u.pv + BIG + 0x30)
    u.on(u.pv + w, 6)
    shows(f"the header's {name} list opened over the page and closed", "sample", MAIN, 1)
    check("...(it did cover it)", hid == 1)
for tab in (POS, CONF):
    u.press(tab)
    u.press(MAIN)
    shows(f"another tab ({'Pos' if tab == POS else 'Conf'}), then MAIN: Main, not Main+", "sample", MAIN, 0)
    u.press(MAIN)
u.show("sample", LFO, 1)
u.screen(0x18)
shows("LFO+ left up, Main opened without its tab: Main", "sample", MAIN, 0)
u.press(MAIN)
shows("...the first press on MAIN is a second press: Main+", "sample", MAIN, 1)
u.screen(0x1A)
shows("...LFO opened without its tab: LFO", "sample", LFO, 0)
for n in (1, 2, 3):                             # presses as fast as the panel reports them
    u.show("sample", LFO, 0)
    for _ in range(2):
        x, y, w, h = u.rect(u.tab(0, MAIN))
        u.tap(x + w // 2, y + h // 2, n, 1)
    u.steps(8)
    shows(f"MAIN pressed twice from LFO, {n} frame(s) between the two: Main+", "sample", MAIN, 1)

# ---- the page number of another kind of pad; another project
u.show("granular", GRAN)
u.pick("sample")
u.screen(0x18 + GRAN)
shows("Gran was open, a Sample pad is picked: LFO 2 and 3's knobs, under the LFO tab", "sample", GRAN, 0)
p = u.pic()
check("...as a whole redraw makes it", p == u.redrawn())
u.press(LFO)
shows("...LFO: its first page", "sample", LFO, 0)
u.press(LFO)
shows("...and again: LFO+", "sample", LFO, 3)
u.show("multi", MAIN, 1)
u.load(u.xml)
u.pick("multi")
u.screen(0x18)
shows("a project loaded meanwhile: Main+ of the new one's pad", "multi", MAIN, 1)
check("...with its settings: the defaults", u.vals() == DEF3, u.vals())
u.press(MAIN)
shows("...and MAIN goes back to Main", "multi", MAIN, 0)
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
