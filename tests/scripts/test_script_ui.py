"""SCRIPT on the MOD page and its files' browser (2.13; scr_ui.h, seqpage.c, saveload_ui.c). The whole firmware,
noise at power-on, real touches and encoder turns, stock's own FatFs on a card of its own (scruirig.py). The rest,
what happens while a script is read and when it goes wrong: test_script_err_ui.py.
- "SCRIPT" in the Source lists: right after LIVE REC on a pad's settings, its four sends and a macro; after MOD SEQ on
  Delay, Reverb, FX 3 and FX 4; MAC1 .. MAC4 stay the last. A sequence's page has it not.
- Picked, on each slot of each page: the code of "no file yet", a row "Script: none" under it, the Amount as it was;
  another source takes the row away, and the row that comes in its place is drawn as ever.
- A press on the row opens the browser, and a turn of the encoder that changes a row's value, either way, as far as it
  takes another list to its next name; the same encoder then goes through the files. Nothing else does: not less of a
  turn, a finger that slid off it, a press or a turn on another row, the encoder that goes from row to row.
- The browser: \\Scripts first, its folders, its .ts and .js, in any case, and no other file, "x.qs" and "x.d.ts"
  neither; no preview, Play blank; "^" and a folder's Load as for a .clip. A file chosen from each kind of page:
  back on that page, its title, its row, scrolled as it was, the name on the row, the slot's code that script's,
  what the glass shows being a full redraw's picture, and BACK going where it went before.
- "<-" goes back with nothing chosen, BACK leaves for the Pads page as from every file browser. The next time the
  browser is where it was left, on the entry it was left on; the .clip browser keeps its own.
- Rename keeps .ts, Delete asks as for a .clip.
- Names of 1 to 60 characters: at most 11 are shown, and none under the warning sign's place.
- Two slots with one file: one script, one number, both rows with its name.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import scruirig as R
from macrig import par
from scrloadrig import LIGHT, SHAPES, check, end
from scruirig import AMOUNT, NO_FILE, SCR_BROWSER, SCR_MOD, SCR_MOD_FX, SCR_PADS, SCRIPT

NAMES = ["a", "ab", "shapes", "strange-lf", "strange-lfo", "strange-lfos", "a name with",
         "a name with blanks", "x" * 31, "A.b" + "y" * 57]
FILES = {f"\\Scripts\\{name}.ts": LIGHT for name in NAMES}
FILES |= {"\\Scripts\\older.JS": LIGHT, "\\Scripts\\more\\deep.ts": SHAPES + LIGHT,
          "\\Scripts\\more\\below\\far.js": LIGHT,
          "\\Scripts\\notes.txt": "a", "\\Scripts\\song.als": "a", "\\Scripts\\x.qs": "a", "\\Scripts\\first.xs": "a",
          "\\Scripts\\z.t": "a", "\\Scripts\\no.tss": "a", "\\Scripts\\cyberbox.d.ts": "a", "\\Scripts\\T.D.TS": "a",
          "\\root.js": LIGHT, "\\Clips\\one.clip": "a", "\\Clips\\two.clip": "a"}
LISTED = ["\\more"] + sorted([name + ".ts" for name in NAMES] + ["older.JS"], key=str.lower)

PAD = ["none", "VEL", "CC", "LFO", "LFO2", "LFO3", "MOD SEQ", "LIVE REC", "SCRIPT", "PTCH", "KEY", "MODW",
       "MVOL", "MPAN", "ENV", "EXP1", "EXP2", "PUMP", "LINR", "MAC1", "MAC2", "MAC3", "MAC4"]
EFFECT = ["none", "CC", "MOD SEQ", "SCRIPT", "PTCH", "MODW", "MVOL", "MPAN", "MAC1", "MAC2", "MAC3", "MAC4"]
MACRO = ["none", "CC", "LFO", "MOD SEQ", "LIVE REC", "SCRIPT", "EXP1", "EXP2", "PUMP", "LINR"]
SEQUENCE = [name for name in PAD[:19] if name not in ("LIVE REC", "SCRIPT")]
# a page: its cell, its setting, its screen, its list
PAGES = {"Filter": (0x00, 0xC8, SCR_MOD, PAD), "Main+'s Cutoff": (0x12, 0xEB, SCR_MOD, PAD),
         "FX 1 send": (0x00, 0xD9, SCR_MOD, PAD), "FX 2 send": (0x00, 0xDA, SCR_MOD, PAD),
         "FX 3 send": (0x00, 0x14E, SCR_MOD, PAD), "FX 4 send": (0x33, 0x14F, SCR_MOD, PAD),
         "Delay": (0x300, 0x2C, SCR_MOD_FX, EFFECT), "Reverb": (0x310, 0x37, SCR_MOD_FX, EFFECT),
         "FX 3": (0x330, 0x166, SCR_MOD_FX, EFFECT), "FX 4": (0x340, 0x16A, SCR_MOD_FX, EFFECT),
         "MAC1": (0x320, 0xC5, SCR_MOD, MACRO), "MAC4": (0x320, 0xDE, SCR_MOD, MACRO),
         "a sequence": (0x100, 0x86, SCR_MOD, SEQUENCE)}
SCRIPT_ROWS = [0x102, 0x103, 0x105]                            # seqpage.c take_id
BELOW_THE_TITLE = (0, 0, R.P2.W, 218)                          # (the title bar's CPU and RAM move by themselves)
BACK, CLIP_FILTER = 7, b"*.clip\0"


def bad():
    boot = u.s.b
    return [*boot.crashes, *boot.wild, *u.card.bad][:3]


def open_page(page):
    u.open_mod(*PAGES[page][:3])


def to_browser(slot=0):
    u.press_row(u.source_row(slot) + 1)
    assert u.scr() == SCR_BROWSER, u.scr()


def code_of(slot):
    """the source the page's setting has on this slot"""
    return u.slot_on_page(slot)[1]


def choose(name):
    u.take_file(name)
    u.until(lambda: u.scr() != SCR_BROWSER)
    u.steps(5)


# ---- the lists
def list_of(page):
    """the page's three lists; SCRIPT on each slot, then away"""
    want, out = PAGES[page][3], []
    open_page(page)
    rows = [n for n, row in enumerate(u.rows()) if row[0] in R.SOURCES]
    lists = [u.names_of(n) for n in rows]
    if "SCRIPT" not in want:
        return lists == [want] * 3, out, bad()
    for slot in range(3):
        u.pick_source(slot, "SCRIPT")
        at = u.source_row(slot)
        source, script, amount = u.rows()[at:at + 3]
        out.append((source[2], code_of(slot), script[1:], script[0], amount[0], len(u.names_of(at + 1))))
        u.pick_source(slot, want[want.index("SCRIPT") + 1])
        out.append(len(u.rows()))
    return lists == [want] * 3, out, bad()


def check_lists():
    answers = dict(zip(PAGES, par(list_of, [(page,) for page in PAGES])))
    wrong = [page for page, answer in answers.items() if not answer[0]]
    check("the Source lists: SCRIPT right after LIVE REC, after MOD SEQ on the four effects, not on a sequence's page; "
          "MAC1 .. MAC4 the last", not wrong, wrong)
    rows = {page: answer[1] for page, answer in answers.items() if "SCRIPT" in PAGES[page][3]}
    wrong = {}
    for page, seen in rows.items():
        said = [("SCRIPT", NO_FILE, (0, "none"), row, AMOUNT, 1) for row in SCRIPT_ROWS]
        if seen[::2] != said or max(seen[1::2]) > 9:
            wrong[page] = seen
    check("picked on each slot of each page: no file yet, a row \"none\" under it, a list of one name",
          not wrong, wrong)
    check("nothing wrong on the way", not any(answer[2] for answer in answers.values()),
          [answer[2] for answer in answers.values()])


# ---- the row
def drawn_as_ever():
    """a row that was a Script row and is another one again: its picture"""
    open_page("Filter")
    u.pick_source(0, "LFO")
    u.pick_source(1, "LINR")
    u.choose(0)
    before = u.redrawn()
    u.pick_source(0, "SCRIPT")
    with_row = u.redrawn()
    u.pick_source(0, "LFO")
    u.steps(3)
    return with_row != before, u.pic() == before, u.redrawn() == before, bad()


def what_opens():
    """-> the screens after: too small a turn on the row, the rows' own encoder over it, a finger that slid off, a press
    on the row above and below, a press"""
    open_page("Filter")
    u.pick_source(0, "SCRIPT")
    row, out = u.source_row(0) + 1, []
    u.choose(row)
    before = u.rows(), code_of(0)
    for turn in (150, -150, -150, 150):
        u.enc(1, turn, 3)
    out.append((u.scr(), (u.rows(), code_of(0)) == before))
    for turn in (440, -440, -440, 440):
        u.enc(0, turn, 3)
    u.choose(row)
    out.append((u.scr(), (u.rows(), code_of(0)) == before))
    x, y, _, height = u.rect(u.row_at(row))
    for places in ([(x + 60, y + 14), (x + 60, y + 14 + height), (x + 60, y + 14 + 2 * height)],
                   [(x + 60, y + 14), (x + 60, y + 14 - 3 * height)]):
        for place in places:
            u.fingers = [place]
            u.steps(1)
        u.fingers = []
        u.steps(6)
        out.append((u.scr(), (u.rows(), code_of(0)) == before))
    for n in (row - 1, row + 1):
        u.press_row(n)
        out.append((u.scr(), u.chosen() == n))
    u.press_row(row)
    out.append((u.scr(), u.folder() == "\\Scripts"))
    return out, bad()


def turn_opens(turn, encoder):
    """a turn on the row -> (the screen, the folder), what the same encoder comes to in its files, the row and the slot
    after "<-", the screen after another turn, then with that file loaded: the slot's script, the screen"""
    open_page("Filter")
    u.pick_source(0, "SCRIPT")
    u.choose(u.source_row(0) + 1)
    before = u.rows(), code_of(0)
    u.enc(encoder, turn, 30)
    out = [(u.scr(), u.folder())]
    first = u.entry()
    for _ in range(3):
        u.enc(encoder, 300, 3)
    out.append(u.entries().index(u.entry()) - u.entries().index(first) >= 3)
    u.head(R.HEAD_BACK)
    out.append((u.scr(), (u.rows(), code_of(0)) == before))
    u.enc(encoder, turn, 30)
    out.append(u.scr())
    u.take_file("shapes.ts", 0)
    u.until(lambda: u.scr() == SCR_MOD)
    u.steps(4)
    out.append((u.path_of(code_of(0) & 15), u.rows()[u.source_row(0) + 1][2]))
    return out, bad()


def turn_elsewhere():
    """the same turn on every other row of the page -> the screens"""
    out = []
    for row in (0, 2, 3, 5):
        open_page("Filter")
        u.pick_source(0, "SCRIPT")
        u.choose(row)
        u.enc(1, 440, 6)
        out.append(u.scr())
    return out, bad()


def check_turns():
    want = [(SCR_BROWSER, "\\Scripts"), True, (SCR_MOD, True), SCR_BROWSER, ("\\Scripts\\shapes.ts", "shapes")]
    *turns, (elsewhere, faults) = par(run, [("turn_opens", 440, 1), ("turn_opens", -440, 1), ("turn_opens", 210, 3),
                                            ("turn_elsewhere",)])
    check("a turn on the row, either way, opens the browser; the same encoder goes through its files; Load, \"<-\" and "
          "another turn as after a press", all(got == want and not wrong for got, wrong in turns), turns)
    check("the same turn on another row does not", elsewhere == [SCR_MOD] * 4 and not faults, (elsewhere, faults))


def check_row():
    (changed, same, redrawn, wrong), (screens, faults) = par(run, [("drawn_as_ever",), ("what_opens",)])
    check("the row away again: the glass is what it was before, to the pixel",
          changed and same and redrawn and not wrong, (changed, same, redrawn, wrong))
    want = [(SCR_MOD, True)] * 6 + [(SCR_BROWSER, True)]
    check("a press on the row opens the browser; a small turn, the rows' encoder, a finger that slid off, the rows "
          "beside it do not",
          screens == want and not faults, (screens, faults))


# ---- the browser
def lists_files():
    """what it lists; its Play button, a folder and "^"; the .clip browser after it"""
    open_page("Filter")
    u.pick_source(0, "SCRIPT")
    to_browser()
    out = {"first": (u.folder(), u.entries()), "play": u.button_is(R.HEAD_PLAY)}
    u.take_file("\\more", 8)
    out["below"] = u.folder(), u.entries()
    u.head(R.HEAD_UP)
    out["up"] = u.folder(), u.entry()
    u.head(R.HEAD_UP)
    out["root"] = u.folder(), [x for x in u.entries() if x[0] != "\\"]
    u.take_file("\\Scripts", 8)
    u.take_file("\\more", 8)
    u.head(R.HEAD_BACK)
    out["back"] = u.scr(), code_of(0), u.rows()[1][2], u.chosen() == 1
    to_browser()
    out["again"] = u.folder(), u.entry()
    u.key(BACK)
    out["BACK"] = u.scr()
    assert u.s.call(u.e.sym["slu_clip_browser"] | 1, u.r32(u.gui + 0x2B4), 0)[0]
    u.steps(8)
    out["clips"] = u.folder(), u.entries(), bytes(u.uc.mem_read(R.APP + 0x8CD6, 0))
    return out, bad()


def check_files():
    out, wrong = par(run, [("lists_files",)])[0]
    check("the browser opens in \\Scripts: its folder, its .ts and .js, no other file; Play is blank",
          out["first"] == ("\\Scripts", LISTED) and out["play"] == "", (out["first"], out["play"]))
    check("a folder's Load, \"^\"", out["below"] == ("\\Scripts\\more", ["\\below", "deep.ts"])
          and out["up"] == ("\\Scripts", "\\more") and out["root"][1] == ["root.js"],
          (out["below"], out["up"], out["root"]))
    check("\"<-\": the MOD page, its row, nothing chosen; the next time the browser is where it was left; BACK: the "
          "Pads page", out["back"] == (SCR_MOD, NO_FILE, "none", True) and out["again"][0] == "\\Scripts\\more"
          and out["BACK"] == SCR_PADS, (out["back"], out["again"], out["BACK"]))
    check("the .clip browser has its own folder and files", out["clips"][:2] == ("\\Clips", ["one.clip", "two.clip"])
          and not wrong, (out["clips"], wrong))


# ---- a file chosen
def chosen_from(page, slot):
    """a script on this slot, from the browser and back"""
    cell, setting, screen = PAGES[page][:3]
    u.open_mod(cell, setting, screen)
    u.key(BACK)
    before = u.scr()
    u.open_mod(cell, setting, screen)
    for other in range(slot):                                  # (rows enough above it for a page to scroll)
        u.pick_source(other, "MOD SEQ")
    u.pick_source(slot, "SCRIPT")
    title, row = u.title(), u.source_row(slot) + 1
    u.choose(row)
    scrolled = u.scrolled()
    to_browser(slot)
    choose("strange-lfo.ts")
    number = code_of(slot) - SCRIPT
    out = [u.scr() == screen, u.title() == title, u.chosen() == row, u.scrolled() == scrolled,
           u.rows()[row][2] == "strange-lfo", 0 <= number < 16]
    out.append(0 <= number < 16 and u.path_of(number) == "\\Scripts\\strange-lfo.ts")
    glass = u.crop(BELOW_THE_TITLE)
    out += [u.crop(BELOW_THE_TITLE, u.redrawn()) == glass, u.message() is None]
    u.key(BACK)
    return out + [u.scr() == before], bad()


def check_chosen():
    jobs = [("chosen_from", page, slot) for page, slot in
            (("Filter", 0), ("Filter", 2), ("FX 2 send", 1), ("Delay", 0), ("FX 4", 2), ("MAC4", 2),
             ("Main+'s Cutoff", 0))]
    answers = par(run, jobs)
    wrong = {job[1:]: answer for job, answer in zip(jobs, answers) if not all(answer[0]) or answer[1]}
    check("a file chosen from each kind of page: back on it, title, row and scrolled as it was, the name, the slot's "
          "script, a full redraw's picture, BACK as before", not wrong, wrong)


def two_slots():
    open_page("Filter")
    for slot in (0, 1):
        u.pick_source(slot, "SCRIPT")
        to_browser(slot)
        choose("strange-lfo.ts")
    both = code_of(0), code_of(1), [row[2] for row in u.rows()][1:5:3]
    to_browser(1)
    out = u.entry()
    choose("ab.ts")
    return both, out, (code_of(0), code_of(1)), [row[2] for row in u.rows()][1:5:3], bad()


def names_shown():
    """each name on the row, and the pixels under the sign's place"""
    open_page("Filter")
    u.pick_source(0, "SCRIPT")
    out = []
    for name in NAMES:
        to_browser()
        choose(name + ".ts")
        out.append((u.rows()[1][2], len(set(u.crop(u.sign_place(1)))) == 1))
    return out, bad()


def files_menu():
    """Rename and Delete of a script"""
    open_page("Filter")
    u.pick_source(0, "SCRIPT")
    to_browser()
    u.pick("shapes.ts")
    u.head(R.HEAD_FILE)
    menu = u.file_menu()
    u.rename_to("Wobble 1.5")
    after = u.folder(), [x for x in u.entries() if x.lower()[0] in "sw"], u.scr()
    on_card = sorted(x for x in u.card.tree() if "obble" in x or "shapes" in x)
    return menu, after, on_card, bad()


def check_choices():
    two, names, files = par(run, [("two_slots",), ("names_shown",), ("files_menu",)])
    (first, second, said), entry, codes, said_then, wrong = two
    check("two slots with one file: one script; another file on the second leaves the first",
          first == second and SCRIPT <= first < NO_FILE and said == ["strange-lfo"] * 2 and entry == "strange-lfo.ts"
          and codes[0] == first != codes[1] and said_then == ["strange-lfo", "ab"] and not wrong, two)
    shown, wrong = names
    check("names of 1 to 60 characters: 11 at most, nothing where the warning sign goes",
          shown == [(name[:11], True) for name in NAMES] and not wrong, names)
    menu, after, on_card, wrong = files
    check("File has Rename and Delete; Rename keeps .ts", menu == ["Rename", "Delete"]
          and after == ("\\Scripts", ["strange-lf.ts", "strange-lfo.ts", "strange-lfos.ts", "Wobble 1.5.ts"],
                         SCR_BROWSER) and on_card == ["\\Scripts\\Wobble 1.5.ts"] and not wrong, files)


def run(name, *args):
    return globals()[name](*args)


if __name__ == "__main__":
    u = R.ScriptScreen(FILES)
    if "scru_name" not in u.e.sym:
        check("this build has SCRIPT's screens", False)
        end()
    parts = sys.argv[1:] or ["lists", "row", "turns", "files", "chosen", "choices"]
    for part in parts:
        globals()["check_" + part]()
    end()
