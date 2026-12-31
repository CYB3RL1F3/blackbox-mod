"""SCRIPT on the screen while a file is read and when it goes wrong (2.13; scr_ui.c, saveload_ui.c): the whole
firmware, noise at power-on, real touches, stock's FatFs on a card that can be slow (scruirig.py; the rest of these
screens: test_script_ui.py).
- "Loading script" comes over the browser once the file has taken 400 ms, not before, and stays until the end; Load,
  "^", File and the entries do nothing meanwhile. READY: the MOD page, the name on the row, no box left.
- "<-", BACK and another page's key while it loads: that screen, the slot as it was, the reading stopped, nothing told
  later. A file that another slot waits for goes on being read.
- A file in error: the MOD page with the script on its slot, the box over it, "Error caught from script", the file's
  name and a dot, "Please check.", and in the small font why. Once: 5 s, or until a touch. The sign, right of the
  name, stays, on every row that has this script, on this page or another, and goes when the file is well: chosen
  again it is read again, and in error again it is told again.
- The box over any page: a script that goes wrong elsewhere is told on the page that is up. It waits for a question
  (Delete), for the keyboard and for the message that is there; two scripts in error: two boxes, one after the other.
- Names of 1 to 60 characters in the box: whole.
- The numbers all taken: "16 scripts at most", in the browser, nothing chosen.
- A project loaded while the box is up, while the browser is, while a file is read: that screen stays, as over a .clip's
  browser; nothing chosen in the new project, nothing told, nothing wild.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import scruirig as R
from macrig import par
from scrloadrig import CLEAN, LIGHT, LOAD, NONE, READY, SAVE, UNKNOWN, WAIT, check, end, text_of
from scruirig import HEAD_BACK, HEAD_FILE, HEAD_LOAD, HEAD_UP, NO_FILE, SCR_BROWSER, SCR_MOD, SCR_PADS, SCRIPT
from test_script_ui import NAMES

FILES = {f"\\Scripts\\{name}.ts": UNKNOWN for name in NAMES}
FILES |= {f"\\Scripts\\s{i}.ts": LIGHT for i in range(17)}
FILES |= {"\\Scripts\\slow.ts": text_of(200_000), "\\Scripts\\slowbad.ts": text_of(200_000, UNKNOWN),
          "\\Scripts\\one.ts": UNKNOWN + "//one",
          "\\Scripts\\two.ts": UNKNOWN, "\\Scripts\\red.ts": "//r\n" + text_of(100),
          "\\Scripts\\blue.ts": "//b\n" + text_of(100),
          "\\Presets\\Set\\preset.xml": "a"}                     # (a Save writes over it)
WHY = "line 3: unknown name spede"
FILTER, MAC1 = (0x00, 0xC8), (0x320, 0xC5)
SLOW = 8                                                       # audio blocks a read takes: 21 ms
BACK, MIX = 7, (0xF9, 5)


def bad():
    boot = u.s.b
    return [*boot.crashes, *boot.wild, *u.card.bad][:3]


def told(name):
    """the box's lines for this file"""
    return ["Error caught from script", name + ".ts.", "Please check.", f"{name}.ts {WHY}"]


def to_browser(slot=0, page=FILTER):
    """SCRIPT on this slot, its files"""
    u.open_mod(*page)
    if u.rows()[u.source_row(slot)][2] != "SCRIPT":
        u.pick_source(slot, "SCRIPT")
    u.press_row(u.source_row(slot) + 1)
    assert u.scr() == SCR_BROWSER, u.scr()


def choose(name, slot=0, page=FILTER):
    to_browser(slot, page)
    u.take_file(name + ".ts")
    u.until(lambda: u.scr() != SCR_BROWSER)
    u.steps(2)                                                 # (a touch in the frame a box comes in is not for it)


def code():
    return u.slot_on_page(0)[1]


# ---- while a file is read
def reads():
    """slow.ts, on a slow card -> when the box came, what it said, what the buttons did, what was there after it"""
    to_browser()
    u.card.wait = SLOW
    listed = u.folder(), u.entries()
    u.take_file("slow.ts")
    began, early = u.s.blocks, set()
    while u.s.blocks - began < 140:
        early.add(u.message() is None)
        u.steps(1)
    u.until(lambda: u.message())
    came = (u.s.blocks - began) * 8 / 3
    said = u.message()
    for which in (HEAD_LOAD, HEAD_UP, HEAD_FILE):
        u.head(which, 3)
    u.tap(100, 60, 3)
    same = (u.scr(), u.folder(), u.entries()) == (SCR_BROWSER, *listed)
    still = same and u.file_menu() is None and u.message() == said
    u.until(lambda: u.scr() != SCR_BROWSER)
    u.steps(5)
    number = code() - SCRIPT
    after = u.scr(), u.rows()[1][2], u.message(), u.call("scr_state", number)
    return early == {True}, came, said, still, after, bad()


def left_by(way, waited):
    """slow.ts, left while it is read -> the screen, the slot, the state of the script, what is told in the 2 s after.
    waited: another slot waits for it"""
    to_browser()
    u.card.wait = SLOW
    if waited:
        assert u.call("scr_use", "\\Scripts\\slow.ts") == 0
    u.take_file("slow.ts" if waited else "slowbad.ts")
    u.until(lambda: u.message())
    if way == "<-":
        u.head(HEAD_BACK)
    else:
        u.key(*(MIX if way == "MIX" else (BACK,)))
    screen, state = u.scr(), u.call("scr_state", 0)
    messages = set()
    for _ in range(700):
        u.steps(1)
        messages.add(str(u.message()))
    u.open_mod(*FILTER)
    return screen, code(), state in (NONE, WAIT, 2), u.call("scr_state", 0), messages, u.rows()[1][2], bad()


def check_loading():
    jobs = [("reads",), ("left_by", "<-", 0), ("left_by", "BACK", 0), ("left_by", "MIX", 0), ("left_by", "<-", 1)]
    (early, came, said, still, after, wrong), *left = par(run, jobs)
    check(f"\"Loading script\" after 400 ms ({came:.0f}), its buttons do nothing until the end",
          early and 400 <= came < 420 and said == ["Loading script"] and still, (early, came, said, still))
    check("then the MOD page with it, no box left", after == (SCR_MOD, "slow", None, READY) and not wrong,
          (after, wrong))
    for way, screen, answer in zip(("<-", "BACK", "MIX"), (SCR_MOD, SCR_PADS, 1), left):
        check(f"{way} while it loads: nothing chosen, nothing told later",
              answer == (answer[0], NO_FILE, True, NONE, {"None"}, "none", []) and
              (answer[0] == screen or way == "MIX" and answer[0] != SCR_BROWSER), answer)
    check("a file that another slot waits for is read to its end",
          left[3][1:6] == (NO_FILE, True, READY, {"None"}, "none"), left[3])


# ---- an error
def goes_wrong():
    choose("one")
    u.steps(5)
    came = u.scr(), u.rows()[1][2], u.message(), 0 <= code() - SCRIPT < 16
    began = u.clock()
    u.until(lambda: not u.message())
    lasted = u.clock() - began
    u.steps(3)
    glass = u.crop((0, 0, 320, 218))
    sign = u.sign_there(1), u.crop((0, 0, 320, 218), u.redrawn()) == glass
    u.steps(400)
    again = u.message()
    choose("one", 1)                                           # another slot: read again, told again
    u.steps(5)
    second = u.message(), u.sign_there(1), u.sign_there(u.source_row(1) + 1)
    u.tap(160, 100, 4)
    touched = u.message(), u.scr()
    u.steps(400)
    out = came, lasted, sign, again, second, touched, u.message()
    u.rewrite("\\Scripts\\one.ts", LIGHT)
    choose("one", 1)
    u.steps(5)
    well = u.message(), u.sign_there(1), u.sign_there(u.source_row(1) + 1), [row[2] for row in u.rows()][1:5:3]
    return *out, well, bad()


def on_other_pages():
    """one.ts on a pad and on a macro, in error; two.ts goes wrong while another page is up, a question, the keyboard"""
    choose("one")
    u.tap(160, 100, 4)
    choose("one", 0, MAC1)
    u.tap(160, 100, 4)
    out = [u.title(), u.message(), u.sign_there(1) > 100]
    u.open_mod(*FILTER)
    out.append(u.sign_there(1) > 100)
    u.screen(SCR_PADS)
    u.call("scr_use", "\\Scripts\\two.ts")
    u.until(lambda: u.message())
    out += [u.scr(), u.message() == told("two")]
    u.tap(160, 100, 4)
    to_browser()                                               # Delete's question
    u.pick("s3.ts")
    u.head(HEAD_FILE)
    question = u.delete()
    u.call("scr_use", "\\Scripts\\two.ts")
    u.steps(200)
    out.append(u.message())
    u.answer(question, 3, yes=0x126)
    u.steps(8)
    out += [u.message() == told("two"), "\\Scripts\\s3.ts" in u.card.tree()]
    u.tap(160, 100, 4)
    u.head(HEAD_FILE)                                          # Rename's keyboard
    u.tap(270, 144)
    keyboard = u.scr()
    u.call("scr_use", "\\Scripts\\two.ts")
    u.steps(200)
    out += [keyboard == u.scr() == 0x10, u.message()]
    u.tap(30, 201, 12)
    out += [u.scr() == SCR_BROWSER, u.message() == told("two")]
    return out, bad()


def two_at_once():
    """a project's two scripts, both in error when Clean has them read again: the second box after the first; the box of
    each name, whole"""
    for slot, name in enumerate(("red", "blue")):
        choose(name, slot)
        u.rewrite(f"\\Scripts\\{name}.ts", UNKNOWN)
    u.screen(SCR_PADS)
    for kind in (SAVE, CLEAN):
        u.file_command(kind, "Set")
        u.until(u.commands_done)
    seen = []
    for _ in range(2):
        u.until(lambda: u.message())
        seen.append(u.message())
        u.steps(100)
        seen.append(u.message())
        u.tap(160, 100, 1)
    u.steps(300)
    seen.append(u.message())
    boxes = []
    for name in NAMES:
        u.call("scr_use", f"\\Scripts\\{name}.ts")
        u.until(lambda: u.message())
        lines = u.message()
        u.steps(2)                                             # (a touch in the frame it comes in is not for it)
        boxes.append((lines[0], "".join(lines[1:-2]).replace(" ", ""), lines[-2], lines[-1]))
        u.tap(160, 100, 4)
    return seen, boxes, bad()


def check_errors():
    first, pages, two = par(run, [("goes_wrong",), ("on_other_pages",), ("two_at_once",)])
    came, lasted, sign, again, second, touched, later, well, wrong = first
    check("a file in error: the MOD page with it, the box", came == (SCR_MOD, "one", told("one"), True), came)
    check(f"5 s ({lasted} ms), once; the sign stays, a full redraw's picture",
          4900 <= lasted <= 5050 and sign[0] > 100 and sign[1] and again is None, (lasted, sign, again))
    check("chosen again, on another slot: told again, both rows have the sign; a touch takes the box away, and it "
          "is not told again", second[0] == told("one") and min(second[1:]) >= 100 and touched == (None, SCR_MOD)
          and later is None, (second, touched, later))
    check("well again: no sign on either row, no box", well == (None, 0, 0, ["one", "one"]) and not wrong,
          (well, wrong))
    want = ["MOD: MAC1", None, True, True, SCR_PADS, True, None, True, True, True, None, True, True]
    check("the sign on a macro's row and the pad's; an error on the page that is up; it waits for Delete's question "
          "and for the keyboard", pages == (want, []), pages)
    seen, boxes, wrong = two
    check("two of a project in error: two boxes, one after the other",
          seen == [told("red")] * 2 + [told("blue")] * 2 + [None], seen)
    lines = [("Error caught from script", (name + ".ts.").replace(" ", ""), "Please check.") for name in NAMES]
    check("names of 1 to 60 characters: whole in the box", [box[:3] for box in boxes] == lines and not wrong, boxes)


# ---- no number left, another project
def sixteen():
    for i in range(16):
        assert u.call("scr_use", f"\\Scripts\\s{i}.ts") == i
        u.call("scr_keep", (2 << i) - 1)
        u.call("scr_cancel", i)
    to_browser()
    u.e.stubs[u.e.sym["scr_slots"] & ~1] = lambda: u.e.ret(0)  # (no slot of this project names them)
    u.uc.ctl_flush_tb()
    u.call("scr_keep", 0xFFFF)
    u.take_file("s16.ts", 4)
    return u.scr(), u.message(), code(), bad()


def another_project(when):
    """a project is loaded over the box, over the browser, while a file is read -> what is up some seconds later"""
    u.file_command(SAVE, "Set")
    u.until(u.commands_done)
    u.steps(5)
    if when == "the box":
        choose("one")
        u.until(lambda: u.message())
    else:
        to_browser()
    if when == "a file":
        u.card.wait = SLOW
        u.take_file("slowbad.ts")
        u.until(lambda: u.message())
        u.card.wait = 1
    u.file_command(LOAD, "Set")
    u.until(u.commands_done)
    messages = set()
    for _ in range(700):
        u.steps(1)
        messages.add(str(u.message()))
    screen = u.scr()
    if screen == SCR_BROWSER:
        u.head(HEAD_BACK)
    rows = [row[2] for row in u.rows()]
    return screen, rows, messages - {"None", str(told("one")), "['Loading script']"}, u.scr(), bad()


def check_projects():
    whens = ("the box", "the browser", "a file")
    full, *loads = par(run, [("sixteen",)] + [("another_project", when) for when in whens])
    check("the numbers all taken: \"16 scripts at most\", in the browser", full == (SCR_BROWSER, ["16 scripts at most"],
                                                                                NO_FILE, []), full)
    for when, screen, answer in zip(whens, (SCR_MOD, SCR_BROWSER, SCR_BROWSER), loads):
        check(f"a project loaded over {when}: that screen stays, nothing chosen or told; the MOD page is the new one's",
              answer == (screen, ["none", "0.0%"] * 3, set(), SCR_MOD, []), answer)


def run(name, *args):
    return globals()[name](*args)


if __name__ == "__main__":
    u = R.ScriptScreen(FILES)
    if "scru_frame" not in u.e.sym:
        check("this build has SCRIPT's screens", False)
        end()
    parts = sys.argv[1:] or ["loading", "errors", "projects"]
    for part in parts:
        globals()["check_" + part]()
    end()
