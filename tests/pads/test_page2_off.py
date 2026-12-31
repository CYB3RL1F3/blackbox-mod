"""The pad view without bank 2, and what its second pages cost with it (src/pads/page2.c); whole firmware.
- Bank 2 not live: 2.8's nine screens of each of the nine kinds, pixel for pixel (DIGEST: 2.8's own, RELEASE image, this rig): the
  LFO+ tab is there, a press on the open tab changes nothing, a Granular pad's fourth tab is Gran. A Granular pad's Conf page has the
  Insert and Input rows since 2.12 (patches/filter.py): its eight other screens are 2.8's, that one has a digest of its own
  (test_insgran_off.py: what the rows do there).
- Bank 2 live: a press on MAIN or LFO against 2.8's dearest tab press; a knob of Main+ turned against Main's dearest in 2.8; the page
  standing still against 2.8's Main. The turns of the delay's Mode that put TIME in SYNC's place (2.10) name and draw a second knob:
  1.5 % more."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from page2rig import *

MAIN, POS, LFO, FOURTH, CONF = range(5)
PRESSES = [None, MAIN, POS, LFO, LFO, FOURTH, FOURTH, CONF, MAIN]
DIGEST = {"sample": "b067f38f9e569a40", "multi": "fb64b43762548854", "clip": "8e212e8a1b7bfb1f", "slicer": "3e85a4ef7681f5ce",
          "chopshop": "dad1d23a7267131c", "granular": "0c0d1bcf24cf793b", "granular Conf": "2bc36032814b29e6", "osc": "afab90337b461719", "wavetable": "b6c664618362584c", "empty": "a9fab98d08e31307"}
DEAREST = 436_555               # 2.8, LFO+'s tab on a Sample pad, instructions in that frame (RELEASE)
TURN = 347_480                  # 2.8, Main's Filter turned a step (stock draws the whole view)
QUIET = 17_838                  # 2.8, Main standing still

u = Unit(b2live=False)
for kind in KINDS:
    u.pick(kind)
    u.screen(0x18)
    h, seen, conf = hashlib.sha256(), [], hashlib.sha256()
    fourth = "Gran" if kind == "granular" else "LFO+"
    for tab in PRESSES:
        if tab is not None:
            u.press(tab)
        b, tabs, lit = u.bar()
        seen.append((tabs, lit) == (["Main", "Pos", "LFO", fourth, "Conf"], [["Main", "Pos", "LFO", fourth, "Conf"][tab or 0]]))
        if tab == FOURTH and kind != "granular":
            seen.append(u.names() == LFO2)
        (conf if kind == "granular" and tab == CONF else h).update(repr((u.scr(), b, tabs, lit, u.names(), u.texts())).encode() + u.pic())
    check(f"without bank 2, {kind}: five tabs, {fourth} among them, the page of the tab pressed", all(seen), seen)
    check(f"without bank 2, {kind}: the {'eight screens but Conf' if kind == 'granular' else 'nine screens'} are 2.8's, pixel for pixel", h.hexdigest()[:16] == DIGEST.get(kind), h.hexdigest()[:16])
    if kind == "granular":
        check("without bank 2, granular: its Conf page, as pinned in 2.12", conf.hexdigest()[:16] == DIGEST["granular Conf"], conf.hexdigest()[:16])
u.show("granular", FOURTH)
u.pick("sample")
u.screen(0x18 + FOURTH)
check("without bank 2, Gran open and a Sample pad picked: LFO 2 and 3's knobs under LFO+", u.names() == LFO2 and u.bar()[2] == ["LFO+"], (u.names(), u.bar()))
check("without bank 2: no crash", not u.s.b.crashes, u.s.b.crashes)

u = Unit()


def press(tab):
    x, y, w, h = u.rect(u.tab(u.bar()[0], tab))
    u.fingers = [(x + w // 2, y + h // 2)]
    u.steps(1)
    u.fingers = []
    f = u.frames(8)
    return u.bar()[2][0], f[0], sorted(f[3:])[2]              # (the middle one: stock's own redraws now and then left out)


u.pick("sample")
u.screen(0x18, 40)                              # (what the project's load left to do is done)
for kind in ("sample", "granular", "multi", "slicer"):
    u.pick(kind)
    u.screen(0x18, 8)
    got = [press(t) for t in (MAIN, MAIN, LFO, LFO, MAIN, MAIN, LFO, LFO, LFO, MAIN)]
    print("    ", kind, got)
    check(f"{kind}: MAIN and LFO pressed again and again: each page in turn", [g[0] for g in got] ==
          ["Main+", "Main", "LFO", "LFO+", "Main", "Main+", "LFO", "LFO+", "LFO", "Main"], [g[0] for g in got])
    check(f"{kind}: no press costs more than 2.8's dearest tab press ({DEAREST:,} instructions) and 4 %", max(g[1] for g in got) <= DEAREST * 1.04,
          max(got, key=lambda g: g[1]))
    check(f"{kind}: a page standing still costs 2.8's Main ({QUIET:,}) and 150 instructions at most", max(g[2] for g in got) <= QUIET + 150,
          max(got, key=lambda g: g[2]))
u.show("sample", MAIN, 1)
cost, second = [], []                           # second: the turns of the delay's Mode that change the fifth knob too
u.on(u.knob(7))
u.turn(3, 600)
first = max(u.frames(3)), "the delay's Mode, from Off"
while u.vals()[7] != 2:                         # SYNC on the fifth
    u.turn(3, 200 if u.vals()[7] < 2 else -200)
    u.frames(3)
for i in range(8):
    u.on(u.knob(i))
    for d in (-600, 600, -600):
        was = u.names()[AT_TIME]
        u.turn(i % 4, d)
        c = max(u.frames(3)), MAIN2[i]
        (cost if u.names()[AT_TIME] == was else second).append(c)
print("     a turn:", cost, " with TIME / SYNC:", second)
check(f"Main+: a knob turned a step costs 2.8's dearest turn on Main ({TURN:,}) and 4 % at most, the page's very first a tab press's",
      max(cost)[0] <= TURN * 1.04 and first[0] <= DEAREST, (first, max(cost)))
check("...one of the delay's Mode that puts TIME or SYNC on the fifth knob: 5.5 % at most, under any tab press", len(second) >= 2 and max(second)[0] <= TURN * 1.055 < DEAREST, second)
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
