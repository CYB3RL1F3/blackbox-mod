"""CYBER2.11, .fx1 .. .fx4 files that are not what they say, and a card that fails (fxfile.c, saveload.c; the rig: fxfilerig.py).
  refused  another FX's file, no cell, another layer or type, not XML, nothing, cut at every 9th byte, each setting one step below and
           above its range, a Type this version does not know, 150 files with random bytes changed: said ("not valid"), and then
           not one setting, slot, UNDO or engine message changed; or taken, and every setting is in its range
  taken    a setting this version does not know, one that is missing (it goes to its default), a pad's send (left alone), blanks after
  names    taken: asked, " 2", " 3" after it, replaced; 31 characters; the list's own ending on each
  card     full at every size of the free space, every write failing in turn, out and back: told apart, no file left, no cluster lost
  busy     a second request while one runs; a project load asked for meanwhile
Not here: a good file (test_fxfile.py), the messages on the screen (test_fxfile_ui.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import random
import time

from fxfilerig import *  # noqa: F403

rnd = random.Random(2110)
card = bench(files={"\\FX\\None.fx1": b""})
fresh()
for k_, i_, v_ in ((0, 0x38, 333), (1, 0x37, 444), (2, 0x166, 6), (3, 0x16A, 77)):
    turn(k_, i_, v_)
slot(0, 0x38, 0, 0x8000 | 3 << 7 | 21, 500)
assert doc(0, xml(0, 'feedback="100"')) == OK              # (an UNDO is there: a refused file must leave it)
NOW = all_now()
CAN = [can(k) for k in range(4)]


def refused(k, data):
    """-> what is wrong, or None"""
    with Posts() as p:
        st = doc(k, data)
    if st != BAD or p.k or p.m or all_now() != NOW or [can(j) for j in range(4)] != CAN:
        return k + 1, st, p.k[:3], len(p.m), all_now() == NOW, data[-90:]


bad = [refused(k, xml(k, row=r)) for k in range(4) for r in (0, 1, 2, 3, 4, 5, -1, "x") if r != ROWS[k]]
bad += [refused(k, xml(k, layer=0)) for k in range(4)] + [refused(0, xml(1)), refused(1, xml(0)), refused(0, xml(0, typ="reverb")), refused(1, xml(1, typ="null"))]
check("another FX's file, another layer, another type: refused, nothing touched", not any(bad), [b for b in bad if b][:3])
good = xml(0, 'feedback="500" cutoff="300"')
bad = [refused(0, d) for d in (b"", b"hello", b"<document/>", b"<document><session/></document>", good.replace(b' row="0"', b""), good.replace(b' type="delay"', b""), good.replace(b"</cell>", b""), bytes(range(256)))]
bad += [refused(0, good[:n]) for n in range(1, good.index(b"</cell>"), 9)]
r = fload(0, "\\FX\\None.fx1")
check("text, no cell, a cell without its row or type, cut anywhere, a file of 0 bytes: refused", not any(bad) and r["status"] == BAD
      and all_now() == NOW, ([b for b in bad if b][:3], r))
bad = []
for k in range(4):
    for i in own(k)[0]:
        name, lo, hi = par(i)
        for v in (lo - 1, hi + 1):
            f = refused(k, xml(k, f'{name}="{v}"'))
            bad += [(name, v, f)] if f else []
check("each setting of each FX one below its lowest and one above its highest (a Type from a later version is one): refused", not bad, bad[:3])

# ---- taken
st = doc(1, xml(1, 'decay="700" fromlater="5" fx34s0="5"'))
now = all_now()
check("a setting this version does not know: ignored, the rest loaded", st == OK and now[1][0][0x37] == 700 and undo(1) == 1 and all_now() == NOW, (st, now[1]))
CAN = [can(k) for k in range(4)]
base = {i: v for i, v in knobs(0).items()}
st = doc(0, xml(0, 'cutoff="321"'))
now = own(0)
s.call(0x08063CC0, SCR + 0x700, on="gui")
dflt = [doc(0, xml(0)), own(0)][1]
check("settings that are missing go to their defaults, slots that are missing go", st == OK and now == ({**dflt[0], 0x0E: 321}, [])
      and dflt[1] == [], (st, now, dflt))
undo(0)
before = [knobs(2), knobs(3)]
name = par(sorted(SENDS)[0])[0]
st = [doc(k, xml(k, f'{name}="777" {par(sorted(SENDS)[5])[0]}="1"')) for k in (2, 3)]
check("a pad's send written into the file by hand: left alone", st == [OK, OK] and [{i: v for i, v in knobs(k).items() if i in SENDS}
      for k in (2, 3)] == [{i: v for i, v in b.items() if i in SENDS} for b in before], st)

# ---- random bytes
turn(0, 0x197, 3)
fsave(0, "whole")
whole = card.tree()["\\FX\\whole.fx1"]
RANGES = {i: par(i)[1:] for i in own(0)[0]}
seen, bad = collections.Counter(), []
for n in range(150):
    d = bytearray(whole)
    for _ in range(rnd.choice((1, 1, 2, 5))):
        at = rnd.randrange(len(d))
        d[at] = rnd.choice((rnd.randrange(256), ord(rnd.choice("0123456789\"<>/= -"))))
    was = own(0)
    st = doc(0, bytes(d))
    seen[st] += 1
    now, all_ok = own(0), True
    if st == BAD:
        all_ok = now == was
    elif st == OK:
        all_ok = all(lo <= now[0][i] <= hi for i, (lo, hi) in RANGES.items()) and set(now[0]) == set(RANGES)
    if st not in (OK, BAD) or not all_ok or s.b.crashes or s.b.wild:
        bad.append((n, st, bytes(d)[:120]))
check("150 files with 1 to 5 bytes changed: refused and nothing touched, or loaded with every setting in its range", not bad and seen[OK] > 10
      and seen[BAD] > 10, (seen, bad[:2]))

# ------------------------------------------------------------------------------------------------ names
card = new_card()
r = [fsave(2, "Crush") for _ in range(3)] + [fsave(2, "Crush", how=ASK), fsave(3, "Crush", how=ASK), fsave(2, "a" * 40), fsave(1, 'a:b?"c')]
check("a name that is taken: \" 2\", \" 3\"; asked: nothing written, its name; the same name for another FX is another file; 31 characters; "
      "characters a card refuses", [(x["status"], x["name"]) for x in r] == [(OK, "Crush.fx3"), (OK, "Crush 2.fx3"), (OK, "Crush 3.fx3"),
      (EXISTS, "Crush.fx3"), (OK, "Crush.fx4"), (OK, "a" * 31 + ".fx3"), (OK, "a_b__c.fx2")] and card.check(), r)
turn(2, 0x166, 11)
r = fsave(2, "Crush", how=REPLACE)
t = card.tree()
check("REPLACE: that file only", r["status"] == OK and b'fx3bits="11"' in t["\\FX\\Crush.fx3"] and b'fx3bits="11"' not in t["\\FX\\Crush 2.fx3"]
      and card.check(), r)

# ------------------------------------------------------------------------------------------------ the card
seen, kept, bad = collections.Counter(), {"\\FX\\Old.fx1": b"o" * 700, "\\k.wav": b"k" * 1500}, []
for free in range(0, 14):
    card = new_card(kept, 200, 1)
    left = card.img.free()
    card = new_card({**kept, "\\fill.bin": b"f" * ((left - free) * 512)}, 200, 1)
    folder = "\\FX" if free % 2 else "\\New"
    r = fsave(0, "Full", folder)
    seen[r["status"]] += 1
    t = card.tree()
    if card.img.free() > free or not card.check() or any(t[p] != d for p, d in kept.items()) or (f"{folder}\\Full.fx1" in t) != (r["status"] == OK):
        bad.append((free, r))
check("the card full at every size of what is left: said, no file left, no cluster lost, the others whole", not bad and set(seen) == {OK, FULL}
      and min(seen.values()) > 2, (seen, bad))
card = new_card(kept, 200, 1)
fsave(0, "W")
writes, seen = sum(o[0] == "w" for o in card.ops), collections.Counter()
for n in range(1, writes + 1):
    card = new_card(kept, 200, 1)
    card.fail_after = n
    seen[fsave(0, "W")["status"]] += 1
check(f"each of the {writes} writes fails in turn: always said", set(seen) <= {CARD, OK} and seen[CARD] >= writes - 1, (writes, seen))
card = bench()
NOW = all_now()
card.out = True
r = [fsave(0, "Out")["status"], doc(0, good)]
check("no card: a save and a load say so, nothing changed", r == [CARD, CARD] and all_now() == NOW, r)
card.out = False
r = [fsave(0, "Back")["status"], doc(0, good)]
check("the card back: both at once", r == [OK, OK] and own(0)[0][0x38] == 500 and card.check(), r)

# ------------------------------------------------------------------------------------------------ busy
PRESET = "\\Presets\\Boot\\preset.xml"
card = new_card({PRESET: BOOTED, "\\FX\\a.fx1": xml(0, 'feedback="901"'), "\\FX\\b.fx2": xml(1, 'decay="902"')})
r = [load(FX, FXK, "\\FX\\a.fx1"), load(FX, FXK | 1, "\\FX\\b.fx2"), save(FX, FXK | 2, "\\FX", "c", KEEP), finish()["status"]]
check("a second request while one runs: busy; the first ends well", r == [WAIT, BUSY, BUSY, OK] and own(0)[0][0x38] == 901 and own(1)[0][0x37] != 902, r)
request_project()
r = load(FX, FXK | 1, "\\FX\\b.fx2")
for _ in range(80):
    disk(), frame(), s.audio_block()
check("a project load asked for just before: busy, the project's own FX", r == BUSY and own(1)[0][0x37] != 902, (r, own(1)[0][0x37]))
bad = []
for wait in (0, 1, 2, 3, 5):
    assert load(FX, FXK | 1, "\\FX\\b.fx2") == WAIT
    for _ in range(wait):
        frame() if _ & 1 else disk()
    request_project()
    res = None
    for _ in range(80):
        disk(), frame(), s.audio_block()
        res = res or result()
    if not res or res["status"] not in (OK, BUSY) or own(1)[0][0x37] == 902 or can(1) or gui("sl_busy"):
        bad.append((wait, res, own(1)[0][0x37], can(1)))
check("... after each of a load's first half passes: it ends, and the FX are the project's, with no UNDO", not bad, bad)
check("no crash, no wild access", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
print(f"\n{'%d FAIL' % len(FAILS) if FAILS else 'all pass'}  [{time.time() - T0:.0f} s]")
sys.exit(bool(FAILS))
