"""CYBER2.8, .clip and .seq files: saveload.c (one request at a time, from the buttons to the card and back), src/
fragxml.c with src/xml/savexml.inc (the writer) and wavetable_b2.c / wt_voice.c's part of it.

The whole firmware runs from the reset handler (fwrig.py); the card is an exFAT volume behind the firmware's own FatFs
(cardrig.py, slrig.py), so "the name is taken", "no such folder" and "the card is full" are FatFs's answers. What a .clip and a .seq
hold is not looked at here (test_clipfile.py, test_seqfile.py): small stand-ins, compiled below, take the place of
clipfile.c's and seqfile.c's six functions; they write <cell>s with fragxml.c, read them back with stock's reader and
record every call. saveload_ui.c's slu_frame is left out (it would take the results).

  names    folder made (each level), "Bass" / "bass 2" taken -> "Bass 3", 31 characters, characters a card refuses, a folder
           of that name; the list of the last browsed folder has no part in it
  bytes    the file is what stock's own printer writes for the same calls, a long attribute included; every transfer to the
           card starts at a word in uncached memory
  card     full at every size of the free space, a write that fails at each place, no card, the card put back: told apart,
           no file left, no cluster lost, the other files whole
  undo     2.11: a .clip that was read is not begun yet: a pass later, the pad it replaces is written for UNDO; the GUI's next frame
           begins it. No such pass, no such file: a .seq, a file that is refused. What the parser and the writing take of the heap, each its own
  load     empty, not XML, cut, nested too deep (also where a value, a comment, a "<? ?>" or a "</a/>" hides it from a
           count of the marks), too big for the memory, more nodes than its size lets fear, gone
What runs beside a request (the heap, project loads, leaks, cost): test_slorder.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import struct
import time

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC

import fwrig
from slrig import *  # noqa: F403

# ------------------------------------------------------------------------------------------------ nothing used: nothing taken
fresh()
low0 = w32(fwrig.LOW)
hits = collections.Counter()
hook = uc.hook_add(UC_HOOK_CODE, lambda u, a, z, d: hits.update(["frame"]), begin=S["sl_frame"], end=S["sl_frame"])
for _ in range(3):
    assert s.step(), s.b.crashes
check("never used: no memory taken, sl_frame not called", state() == 0 and w32(fwrig.LOW) == low0 and not hits["frame"]
      and result() is None and gui("sl_busy") == 0)
uc.hook_del(hook)
J3 = s.call(S["j3_block_b2"], on="gui")[1]
HOLD = J3 + J3_WT + 0x60
uc.mem_write(HOLD, b"\1")
r = save()
uc.mem_write(HOLD, b"\0")
check("first use while a file command holds the heap: busy, nothing taken", r == BUSY and state() == 0
      and w32(fwrig.LOW) == low0, r)
top = w32(fwrig.TOP)
e.w32(fwrig.TOP, w32(fwrig.LOW) + 0x10000 + SL_BYTES - 1)
r = save()
e.w32(fwrig.TOP, top)
check("first use without room: said, nothing taken", r == ROOM and state() == 0 and w32(fwrig.LOW) == low0, r)

# ------------------------------------------------------------------------------------------------ a save, a load
card = new_card()
r = save()
taken = w32(fwrig.LOW) - low0
check("the first save takes the state once (SL_BYTES)", r == WAIT and state() and SL_BYTES <= taken <= SL_BYTES + 0x40, (r, hex(taken)))
check("... and is under way", gui("sl_busy") == 1 and result() is None and getc("snap_ret", 0) == 0 and getc("snaps", 0) == 1
      and getc("id", 0) == 0x12)
q = ring()
slot = DISK + 0x20 + (q[0] & 15) * 16
check("one command 0x1a in the disk task's queue", q[1] - q[0] == 1 and e.r8(slot + 4) == CMD and e.r8(slot + 5) == 0)
check("a second request meanwhile: busy, nothing copied", save(SEQ) == BUSY and load(SEQ) == BUSY and getc("snaps", 1) == 0)
r = finish()
check("the save ended well, the folder made", r == dict(kind=CLIP, op=SAVE, status=OK, id=0x12, more=0, name="Bass.clip")
      and set(card.tree()) == {"\\Clips", "\\Clips\\Bass.clip"} and card.check(), (r, card.tree().keys()))
check("said once", result() is None and gui("sl_busy") == 0 and ring()[0] == ring()[1])


def reference(kind=CLIP):
    """the same calls on stock's printer with an open file, as savexml.c prints a project"""
    fil = SCR + 0x800
    uc.mem_write(fil, bytes(0x58))
    assert s.call(fwrig.F_OPEN, fil, text(SCR, "\\ref.xml"), 10, on="disk")[1] == 0
    assert s.call(X["x_ref"], fil, kind, on="disk")[0], s.b.crashes
    assert s.call(fwrig.F_CLOSE, fil, on="disk")[1] == 0
    t = card.tree()["\\ref.xml"]
    assert s.call(0x0808748E, text(SCR, "\\ref.xml"), on="disk")[1] == 0
    return t


want = reference()
check("the file is stock's printer's own text", card.tree()["\\Clips\\Bass.clip"] == want and want.startswith(
    b'\xef\xbb\xbf<?xml version="1.0" encoding="UTF-8"?>\n<document>\n    <session version="2">\n        <cell row="-5"')
    and want.endswith(b"</document>\n"), len(want))
for cells, lv in ((0, 0), (1, 0), (3, 4000), (400, 0), (700, 4000)):
    setc(cells=cells, longval=lv)
    card.ops.clear()
    assert save(SEQ, 0x103, "\\Sequences\\Live\\Set 1", "S") == WAIT
    r = finish()
    t = card.tree()
    got = t.get(f"\\Sequences\\Live\\Set 1\\{r['name']}")
    want = reference(SEQ)
    check(f"{cells} cells, an attribute of {lv}: {len(want):,} bytes, stock's printer's", r["status"] == OK and got == want
          and card.check(), (r, len(got or b"")))
check("every transfer to and from the card: a word's address, in uncached memory (or FatFs's own window)", not card.bad, card.bad[:4])
fresh()
setc(read_ret=[OK, OK], begin_ret=[OK, OK])
r0 = load()
disk()
check("a load: read on the disk task, nothing begun there", r0 == WAIT and getc("reads", 0) == 1 and getc("begins", 0) == 0
      and getc("read_cells") == 20 and result() is None and gui("sl_busy") == 1 and not undo_files())
frame()
early = getc("begins", 0), result(), gui("sl_busy"), undo_files(), getc("snaps", 0)
card.bad.clear()
disk()
old = undo_files()
check("... a GUI frame there does not begin it; the next pass writes the pad it replaces, for UNDO, and begins nothing either", early == (0, None, 1, {}, 0)
      and list(old) == [UNDO1] and holds(old[UNDO1], 1 << 6) and getc("reads", 0) == 1 and getc("begins", 0) == 0 and result() is None
      and gui("sl_busy") == 1 and not card.bad and card.check(), (early, old))
frame()
r = result()
check("... the GUI's next frame begins it, and it ended", r == dict(kind=CLIP, op=LOAD, status=OK, id=0x12, more=0,
      name="Bass.clip") and getc("begins", 0) == 1 and getc("on", 0) == 0x12
      and uc.mem_read(CTL + 128, 17) == b"\\Clips\\Bass.clip\0" and gui("sl_undo_is") == 0, r)
setc(read_ret=[WAV, OK])
load()
n = len(card.ops)
r = finish()
check("a WAV missing: its path and how many others, nothing begun", r["status"] == WAV and r["name"] == "Presets\\Boot\\gone.wav"
      and r["more"] == 3 and getc("begins", 0) == 1 and all(o[0] == "r" for o in card.ops[n:]), r)
setc(read_ret=[OK, OK], begin_ret=[ZONES, OK])
load()
r = finish()
check("refused by the pad (zones): said", r["status"] == ZONES and r["name"] == "Bass.clip" and gui("sl_undo_is") == 0, r)
setc(snap_ret=[ROOM, OK])
check("the pad could not be copied: said at once, nothing queued", save() == ROOM and gui("sl_busy") == 0 and ring()[0] == ring()[1])

# ------------------------------------------------------------------------------------------------ a load that waits
fresh()
setc(begin_ret=[WAIT, WAIT], frame_ret=[WAIT, WAIT])
load()
disk()
frame()
early = getc("begins", 0), gui("sl_busy"), gui("sl_waiting", CLIP, 0x12), gui("sl_undo_is")
disk()
early += getc("begins", 0), gui("sl_busy"), gui("sl_waiting", CLIP, 0x12), gui("sl_undo_is")
frame()
check("a load that waits for its bar: not busy, waiting; from then on there is something to undo, not before", gui("sl_busy") == 0
      and gui("sl_waiting", CLIP, 0x12) == 1 and gui("sl_waiting", CLIP, 0x13) == 0 and result() is None and early == (0, 1, 0, 0) * 2
      and gui("sl_undo_is") == 1, early)
check("... a second clip is refused, a save and a sequence are not", load(CLIP, 0x13) == BUSY and save(CLIP, 0x13, stem="Other") == WAIT)
r = finish()
check("... that save ends on its own", r["op"] == SAVE and r["status"] == OK and r["name"] == "Other.clip" and gui("sl_waiting", 0, 0x12) == 1, r)
disk()                                            # (the save's pass has the heap until the next one: seqfile.c's sf_open asks)
e_, n = load(SEQ, 0x101, "\\Sequences\\Live\\Set 1\\S.seq"), len(card.ops)
disk()
frame()
check("... a sequence waits beside it: one pass, nothing written", e_ == WAIT and gui("sl_waiting", SEQ, 0x101) == 1 and result() is None
      and list(undo_files()) == [UNDO1] and all(o[0] == "r" for o in card.ops[n:]))
setc(frame_ret=[OK, WAIT])
frame()
r = result()
check("... each one ends for itself", r == dict(kind=CLIP, op=LOAD, status=OK, id=0x12, more=0, name="Bass.clip") and result() is None, r)
setc(frame_ret=[OK, OK])
frame()
r = result()
check("... the sequence too", r and r["kind"] == SEQ and r["id"] == 0x101 and r["name"] == "S.seq" and not result(), r)

# ------------------------------------------------------------------------------------------------ names
fresh()
old = {"\\Clips\\Bass.clip": b"mine, the first", "\\Clips\\bass 2.clip": b"mine, the second" * 300, "\\Loops\\Other.wav": b"RIFF"}
card = new_card({**old, "\\Clips\\Pads.clip": None, "\\Loops\\Bass 3.clip": b"elsewhere"})
# the list of the browser shows another folder (what stock's own name check would look at)
setc(cells=3)
hits.clear()
hook = uc.hook_add(UC_HOOK_CODE, lambda u, a, z, d: hits.update(["cmd"]), begin=S["sl_cmd"], end=S["sl_cmd"])
save()
r = finish(frames=False)
uc.hook_del(hook)
steps = hits["cmd"]
t = card.tree()
check("Bass and bass 2 are on the card: Bass 3, one name tried a pass", r["name"] == "Bass 3.clip" and r["status"] == OK
      and steps == 3 and all(t[k] == v for k, v in old.items()) and len(t["\\Clips\\Bass 3.clip"]) > 200, (r, steps))


def named(stem, folder="\\Clips", kind=CLIP):
    assert save(kind, 0, folder, stem) == WAIT
    r = finish()
    assert r["status"] == OK, r
    return r["name"]


check("a folder of that name: the next number", named("Pads") == "Pads 2.clip")
S31 = "A234567890123456789012345678901"
check("31 characters, and cut for the number", [named(S31 + "xyz") for _ in range(3)] == [
    S31 + ".clip", S31[:29] + " 2.clip", S31[:29] + " 3.clip"])
check("a blank before the number is not doubled", [named("B2345678901234567890123456789 1") for _ in range(2)][1]
      == "B2345678901234567890123456789 2.clip")
check("characters a card refuses, blanks at the ends, dots", [named(x) for x in
      ('a/b\\c:d*e?f"g<h>i|j\x01', "  Low  ", "Bass 120.5", "", "   ")] == [
          "a_b_c_d_e_f_g_h_i_j_.clip", "Low.clip", "Bass 120.5.clip", "untitled.clip", "untitled 2.clip"])
check("the root folder, a folder with its last mark, a .seq beside a .clip", [named("R", ""), named("R", "\\"),
      named("R", "\\Clips\\"), named("R", "\\Clips", SEQ)] == ["R.clip", "R 2.clip", "R.clip", "R.seq"]
      and "\\R 2.clip" in card.tree() and "\\Clips\\R.seq" in card.tree())
check("a path stock's strings cannot hold: refused before anything", save(folder="\\" + "x" * 230) == CARD and not gui("sl_busy"))
save(folder="\\Loops\\Other.wav\\Sub")
r = finish()
check("the folder is a file: the card's error, nothing written over", r["status"] == CARD
      and card.tree()["\\Loops\\Other.wav"] == b"RIFF" and card.check(), r)
check("the volume is whole after all of it", card.check() and not card.bad)

# ------------------------------------------------------------------------------------------------ the card full, failing, gone
seen, kept = collections.Counter(), {"\\Clips\\Old.clip": b"o" * 700, "\\k.wav": b"k" * 1500}
for cells, spc in ((3, 1), (24, 1), (24, 4)):
    for free in range(0, 60):
        setc(cells=cells)
        img = {**kept}
        card = new_card(img, 200, spc)
        used = card.img.free()
        if free > used:
            break
        if used - free:
            card = new_card({**img, "\\fill.bin": b"f" * ((used - free) * spc * 512)}, 200, spc)
        assert card.img.free() == free
        folder = "\\Clips" if free % 2 else "\\New"
        assert save(folder=folder) == WAIT
        r = finish(frames=False)
        t = card.tree()
        there = f"{folder}\\Bass.clip" in t
        good = card.check() and all(t[k] == v for k, v in kept.items()) and there == (r["status"] == OK)
        seen[r["status"]] += 1
        if not good or r["status"] not in (OK, FULL):
            check(f"{free} clusters of {spc} free, {cells} cells", False, (r, there))
            break
        if r["status"] == OK and free > 45:
            break
check("the card full at every size of what is left: said, no file left, no cluster lost, the others whole",
      set(seen) == {OK, FULL} and seen[FULL] > 10, seen)
setc(cells=24)
card = new_card(kept, 200, 1)
card.ops.clear()
save(folder="\\New\\Sub")
finish()
writes = sum(o[0] == "w" for o in card.ops)
seen = collections.Counter()
for n in range(1, writes + 1):
    card = new_card(kept, 200, 1)
    save(folder="\\New\\Sub")
    card.fail_after = n
    r = finish(frames=False)
    seen[r["status"]] += 1
    card.fail_after = None
    if [bytes(b"".join(bytes(card.img.cluster(x)) for x in card.img._find(k)))[:len(v)] for k, v in kept.items()] != list(kept.values()):
        check(f"write {n} fails: the other files whole", False)
check(f"each of the {writes} writes fails in turn: always said, the other files whole", set(seen) == {CARD}, seen)
card = new_card(kept)
card.out = True
save()
r = finish()
check("no card: said (not \"full\"), the queue empty", r["status"] == CARD and ring()[0] == ring()[1], r)
load(path="\\Clips\\Old.clip")
r = finish()
check("no card, a load: said, nothing read", r["status"] == CARD and getc("reads", 0) == 0, r)
card.out = False
save(stem="Back")
r = finish()
check("the card put back: mounted again and saved, at once", r["status"] == OK and card.check()
      and "\\Clips\\Back.clip" in card.tree(), r)

# ------------------------------------------------------------------------------------------------ files that must not reach the parser
fresh()
setc(cells=20)
deep = b"<document><session>" + b"<a>" * 40 + b"</a>" * 40 + b"</session></document>"
good = want = None
within = lambda t: b"<document><session>" + t + b"</session></document>"  # noqa: E731
nest = lambda n: b"<a>" * n + b"</a>" * n  # noqa: E731
# 400 levels that a count of the marks takes for a few: the parser goes down all of them (26 KB of the task's 8 KB stack)
HIDE = {"in a value": b'<a b="/>">' * 400 + b"</a>" * 400, "in a value ''": b"<a b='\"/>'>" * 400 + b"</a>" * 400,
        "in a comment": b"<!-- </ </ </ </ -->" * 200 + nest(400), "in a CDATA": b"<![CDATA[</a></a></a></a>]]>" * 100 + nest(400),
        "in a <? ?>": b"<? </ </ </ </ ?>" * 200 + nest(400), "after a <?>": b"<?></a></a></a></a>?>" * 100 + nest(400),
        "by a quote in a <? ?>": b'<? " ?>' + nest(400) + b'<b c=""/>', "by a </a/>": b"<a></a/>" * 400 + b"</a>" * 400,
        "closed before": b"</a>" * 400 + nest(400), "in the name's place": b"<>" + b"<</a>" * 400 + nest(400)}
files = {**{f"\\Clips\\Hide{i}.clip": within(t) for i, t in enumerate(HIDE.values())}, "\\Clips\\Marks.clip": within(b"<b/>>" * 4000),
         "\\Clips\\Values.clip": within(b'<b c="< = <!-- </a> <a> />" d=\'"<a>\'/>' * 40), "\\Clips\\Empty.clip": b"", "\\Clips\\Text.clip": b"hello " * 400, "\\Clips\\Deep.clip": deep, "\\Clips\\Zero.clip": bytes(3000),
         "\\Clips\\Nodes.clip": b"<document><session>" + b"<b/>" * 60000 + b"</session></document>"}
card = new_card(files, 900)
save(stem="Good")
finish()
good = card.tree()["\\Clips\\Good.clip"]
card.img.add("\\Clips\\Cut.clip", good[:len(good) // 2])
s.call(fwrig.F_OPEN, SCR + 0x800, text(SCR, "\\x"), 1, on="disk")
mem0 = heap()
got = {}
for n in ("Empty", "Text", "Deep", "Zero", "Nodes", "Cut", "Gone", "Good", "Values", *(f"Hide{i}" for i in range(len(HIDE)))):
    before = getc("reads", 0)
    load(path=f"\\Clips\\{n}.clip")
    r = finish()
    got[n] = (r["status"], getc("reads", 0) - before, r["name"])
wantgot = dict(Empty=(BAD, 0), Text=(BAD, 0), Deep=(BAD, 0), Zero=(BAD, 0), Nodes=(ROOM, 0), Cut=(BAD, 1), Gone=(CARD, 0), Good=(OK, 1))
check("empty, text, zeros, nested 42 deep, 60,000 elements, gone: refused before the parser; cut: refused by it", all(
    got[n] == (*v, f"{n}.clip") for n, v in wantgot.items()), got)
check(f"400 levels hidden ({', '.join(HIDE)}): refused before the parser", all(got[f"Hide{i}"][:2] == (BAD, 0) for i in range(len(HIDE))),
      {n: got[f"Hide{i}"] for i, n in enumerate(HIDE) if got[f"Hide{i}"][:2] != (BAD, 0)})
check("marks inside values are no tags: read", got["Values"][:2] == (OK, 1), got["Values"])
check("... nothing left in memory", heap() == mem0, (heap(), mem0))
low = {"min": 1 << 32}
hook = uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, a, ad, z, v, d: low.update(min=min(low["min"], v & 0xFFFFFFFF)),
                   begin=fwrig.TOP, end=fwrig.TOP + 3)
for cells in (1, 20, 200, 900, 0):               # 0: a file with a '>' written after each of 4,000 elements
    setc(cells=cells)
    if cells:
        save(stem=f"C{cells}")
        finish()
    path = f"\\Clips\\C{cells}.clip" if cells else "\\Clips\\Marks.clip"
    took = []
    load(path=path)
    for _ in range(2):                           # the read's pass, then UNDO's
        low["min"] = w32(fwrig.TOP)
        disk()
        took.append(mem0[0] - low["min"])
        r = result()
    assert r is None and gui("sl_busy") == 1 and undo_files()
    r = finish()
    used, kept_ = took
    # the least room it is let in with
    lo, hi = 0, mem0[0] - mem0[1]
    while hi - lo > 64:
        mid = (lo + hi) // 2
        e.w32(fwrig.TOP, mem0[1] + mid)
        load(path=path)
        reads = getc("reads", 0)
        uc.mem_write(CTL + F["read_ret.0"], struct.pack("<i", BAD))
        e.stubs[S["cf_read"]] = lambda: (setc(**{"reads.0": getc("reads", 0) + 1}), e.ret(BAD))
        r2 = finish(frames=False)
        e.w32(fwrig.TOP, mem0[0])
        lo, hi = (lo, mid) if getc("reads", 0) > reads else (mid, hi)
    e.stubs[S["cf_read"]] = lambda a=X["x_cf_read"]: uc.reg_write(UC_ARM_REG_PC, a | 1)
    uc.mem_write(CTL + F["read_ret.0"], struct.pack("<i", OK))
    size = len(card.tree()[path])
    check(f"{size:,} bytes: the parser takes {used:,} of the heap, let in with {hi:,} free or more; UNDO's file {kept_:,}", r["status"] == OK
          and used < hi - 0x3000 and hi < 2 * used + 0x10000 and heap() == mem0 and 0 < kept_ < 0x1000, (r, used, hi, kept_))
uc.hook_del(hook)
print(f"-- {time.time() - T0:.0f} s")
print("%d FAIL" % len(FAILS) if FAILS else "all pass")
sys.exit(bool(FAILS))
