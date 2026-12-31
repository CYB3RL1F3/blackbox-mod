"""A MOD page of more rows than the screen has: when it stays scrolled, and when it opens at its start (seqpage.c
scroll_keep).

- Three slots of three rows are 9 rows, 90 pixels more than the list has. Whatever is turned on the page leaves it
  where it is, a Source, a Seq, an Amount: on a pad's page, an effect's, a macro's, on one the FX page's "..." opened
  (up to 2.12 a turn put a pad's and an effect's back to its start).
- Left for another screen, a page opens at its start again, as in 2.12: another pad's, the same pad's, another
  setting's, another effect's, another macro's; and so does a page that takes the place of another without a BACK.
- A macro's list and its LFO's page are no other screen: the page behind them comes back scrolled as it was, the next
  macro's at its start. SCRIPT's browser puts the page back as it was; BACK from it leaves for the pads, so the page
  opens at its start after it.

    python3 build.py test_mod_scroll.py
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from macrig import par
from page2rig import APP, SCRATCH, Unit, struct
from scrloadrig import LIGHT, check, end
from scruirig import CELL_TAG, HEAD_BACK, MOD_CELL_REF, SCR_BROWSER, SCR_MOD, SCR_MOD_FX, SCR_PADS, ScriptScreen

BACK, INFO = 7, 0xC
CELL_OF, SLOT_PUT = 0x0809A474, 0x08094A98                     # stock's: the cell of a page, a slot of it written
MOD_TARGET, REFRESH, MSG_TAG = 0x9E50, 0x66, 0x080CFBA4
FX_GRID = 0x6BD40                                              # the FX page, in the GUI
LEARN, LIST = 0x9E54, 0x3AC                                    # a macro's header: Learn, which goes back from the list
                                                               # or the LFO's page; List, the next macro there
SEQ, MACRO_LFO, NO_SCRIPT = 0x4042, 4, 0x1110                  # sources: sequence 2 with a Glide of 0.10 s, ..
FILTER, SEND, MAC1, MAC2 = (0x00, 0xC8, SCR_MOD), (0x00, 0xD9, SCR_MOD), (0x320, 0xC5, SCR_MOD), (0x320, 0xC6, SCR_MOD)
OTHER_PAD, OTHER_SETTING = (0x01, 0xC8, SCR_MOD), (0x00, 0xD0, SCR_MOD)
DELAY, REVERB = (0x300, 0x2C, SCR_MOD_FX), (0x310, 0x37, SCR_MOD_FX)
LOWEST = 90                                                    # 9 rows of 30 pixels in a list of 180
KEPT, START = (LOWEST, LOWEST), (0, 0)
BUTTON_LIT = 0x96


def bad():
    boot = u.s.b
    return [*boot.crashes, *boot.wild, *u.card.bad][:3]


def put(*sources):
    """these sources on the page's three slots, and its rows made again"""
    target = u.r16(u.view + MOD_TARGET)
    cell = u.s.call(CELL_OF, APP, u.view + MOD_CELL_REF)[1]
    for slot, code in enumerate(sources):
        u.uc.mem_write(SCRATCH + 0xB00, struct.pack("<iHHhH", 300 + 100 * slot, code, target, slot, 0))
        assert u.s.call(SLOT_PUT, cell, SCRATCH + 0xB00)[0], u.s.b.crashes
    again()


def again():
    """the page's rows made again, as after any change"""
    cell = u.r16(u.view + MOD_CELL_REF + 4)
    u.uc.mem_write(SCRATCH + 0x7C0, struct.pack("<HHIHHiii", REFRESH, 0, MSG_TAG, cell, 0, 0, 0, 0))
    assert u.s.call(u.r32(u.r32(u.view) + 0x34), u.view, SCRATCH + 0x7C0)[0], u.s.b.crashes
    u.steps(3)


def drag():
    """the rows pushed up by a finger, as far as they go"""
    for y in range(40, 180, 10):
        u.finger(1, (100, y), 1)
    u.finger(1, None, 12)
    return u.scrolled()


def shown():
    """how far the page is scrolled, and how far under its place its first row is"""
    first = u.rect(u.row_at(0))[1]
    return u.scrolled(), first - TOP_ROW


def long_page(*where):
    """the page of a cell's setting with 9 rows, scrolled as far as it goes"""
    u.open_mod(*where)
    put(SEQ, SEQ, SEQ)
    assert (len(u.rows()), drag()) == (9, LOWEST), (u.title(), u.rows(), u.scrolled())


def turned():
    """each row in sight turned, by the encoder -> where the page is after each"""
    out = []
    for row in range(8, 4, -1):
        u.choose(row)
        before = shown()
        for way in (440, -440):
            u.enc(1, way, 3)
            out.append(shown() == before)
    return all(out) and u.scrolled() > 0


# ---- the pages
def pages_turned():
    """on every kind of page"""
    out = {}
    for name, where in (("a pad's", FILTER), ("a send's", SEND), ("the Delay's", DELAY), ("MAC1's", MAC1)):
        long_page(*where)
        out[name] = turned()
        u.key(BACK)
        u.screen(SCR_PADS)
    return out, bad()


def stock_opens(cell, screen):
    """a cell's MOD page as stock opens it: on the setting of the knob that is selected"""
    u.uc.mem_write(APP + (0x24 if screen == SCR_MOD_FX else 0x10), struct.pack("<IH", CELL_TAG, cell))
    assert u.s.call(0x0809EAEC, APP, screen, 0, 0)[0], u.s.b.crashes
    u.steps(4)


def opened_again():
    """scrolled, left by BACK, and a page opened -> where it is. Every page has 9 rows, and so has the one that stock
    shows first, of the knob that is selected"""
    out = {}
    for cell, setting, screen in (FILTER, OTHER_PAD, OTHER_SETTING, DELAY, REVERB, MAC1, MAC2):
        stock_opens(cell, screen)
        put(SEQ, SEQ, SEQ)
        u.open_mod(cell, setting, screen)
        put(SEQ, SEQ, SEQ)
        u.screen(SCR_PADS)
    for name, first, then in (("another pad's", FILTER, OTHER_PAD), ("the same", FILTER, FILTER),
                              ("another setting's", FILTER, OTHER_SETTING), ("an effect's", FILTER, DELAY),
                              ("another effect's", DELAY, REVERB), ("the same effect's", DELAY, DELAY),
                              ("a macro's", FILTER, MAC1), ("another macro's", MAC1, MAC2), ("a pad's", MAC1, FILTER)):
        u.screen(SCR_PADS)
        long_page(*first)
        u.key(BACK)
        left = u.scr()
        u.open_mod(*then)
        out[name] = shown(), left not in (SCR_MOD, SCR_MOD_FX), len(u.rows())
    u.screen(SCR_PADS)
    long_page(*FILTER)
    u.open_mod(*OTHER_PAD)
    out["in the place of another"] = shown(), True, len(u.rows())
    return out, bad()


def by_the_keys():
    """INFO on a pad, scrolled, BACK, INFO on another pad and on the first again, as a hand does it"""
    out = []
    for kind in ("sample", "multi", "sample", "sample"):
        Unit.pick(u, kind)
        u.uc.mem_write(APP + 0x8CC6, b"\1")
        u.screen(0x18)
        u.key(INFO)
        if len(u.rows()) < 9:
            put(SEQ, SEQ, SEQ)
        out += [u.title(), shown(), drag()]
        u.key(BACK)
        u.key(INFO)
        out.append(shown())
        drag()
        u.key(BACK)
    return out, bad()


def by_the_fx_page():
    """the FX page's "..." (fxsend.c opens the page itself)"""
    long_page(*FILTER)
    u.key(BACK)
    u.screen(SCR_PADS)
    assert u.s.call(u.e.sym["fxs_mod_open"] | 1, u.gui + FX_GRID, *SEND[:2], 0)[0], u.s.b.crashes
    assert u.s.call(0x0809EAEC, APP, SCR_MOD, 0, 0)[0], u.s.b.crashes
    u.steps(12)
    out = [u.title(), shown()]
    put(SEQ, SEQ, SEQ)
    drag()
    return out + [turned()], bad()


def behind_a_macro():
    """its list, its LFO's page, and back; the next macro's; its list left by a key"""
    out = {}
    u.open_mod(*MAC2)
    put(SEQ, SEQ, SEQ)
    u.key(BACK)
    u.screen(SCR_PADS)
    long_page(*MAC1)
    for name, way_back in (("Learn", lambda: u.on(u.view + LEARN)), ("BACK", lambda: u.key(BACK))):
        u.on(u.view + LIST)
        up = u.scr() == SCR_MOD and u.r8(u.view + LEARN + BUTTON_LIT) == 1
        way_back()
        u.steps(4)
        out["list, " + name] = up, u.title(), shown()
    put(SEQ, SEQ, MACRO_LFO)
    lowest = drag()
    x, y, w, h = u.rect(u.row_at(6))
    u.tap(x + w - 14, y + 14, 6)
    out["LFO"] = u.title()
    u.key(BACK)
    out["LFO, BACK"] = u.title(), lowest, shown()
    u.tap(x + w - 14, y + 14, 6)
    u.on(u.view + LIST)
    out["next"] = u.title()
    u.on(u.view + LEARN)
    u.steps(4)
    out["the next macro's"] = u.title(), len(u.rows()), shown()
    return out, bad()


def around_the_browser():
    """chosen, "<-", and BACK, which leaves for the pads"""
    out = []
    u.open_mod(*FILTER)
    put(SEQ, SEQ, NO_SCRIPT)
    lowest = drag()
    for leave in ("one.ts", None):
        u.press_row(7)
        out.append(u.scr() == SCR_BROWSER)
        if leave:
            u.take_file(leave)
        else:
            u.head(HEAD_BACK)
        u.until(lambda: u.scr() != SCR_BROWSER)
        u.steps(4)
        out.append(shown() == (lowest, lowest))
        again()
        out.append(shown() == (lowest, lowest))
    u.press_row(7)
    u.key(BACK)
    out.append(u.scr())
    u.open_mod(*FILTER)
    out.append(shown())
    return out, lowest, bad()


u = ScriptScreen({"\\Scripts\\one.ts": LIGHT})
u.open_mod(*FILTER)
TOP_ROW = u.rect(u.row_at(0))[1]
u.screen(SCR_PADS)
JOBS = [pages_turned, opened_again, by_the_keys, by_the_fx_page, behind_a_macro, around_the_browser]
pages, opened, keys, effects, macros, browser = par(lambda job: JOBS[job](), [(job,) for job in range(len(JOBS))])
check("each row turned on a scrolled page: it stays there", pages == (dict.fromkeys(pages[0], True), []), pages)
check("left by BACK, and any page opened, or another in its place: at its start",
      opened == (dict.fromkeys(opened[0], (START, True, 9)), []) and len(opened[0]) == 10, opened)
check("INFO on two pads, by turns: each time at its start",
      keys == (["MOD: Level", START, LOWEST, START] * 4, []), keys)
check("the FX page's \"...\": at its start, and it stays where it is turned",
      effects == (["MOD: FX1 Send", START, True], []), effects)
behind, wrong = macros
check("a macro's list, left by Learn's place and by BACK: its page as it was", not wrong and
      behind["list, Learn"] == behind["list, BACK"] == (True, "MOD: MAC1", KEPT), macros)
check("its LFO's page: the same; the next macro's page at its start", behind["LFO"] == "MAC1 LFO" and
      behind["LFO, BACK"] == ("MOD: MAC1", 60, (60, 60)) and behind["next"] == "MAC2 LFO" and
      behind["the next macro's"] == ("MOD: MAC2", 9, START), macros)
check("SCRIPT's browser, a file chosen and \"<-\": the page as it was; BACK from it, and the page again: at its start",
      browser == ([True] * 6 + [SCR_PADS, START], LOWEST, []), browser)
end()
