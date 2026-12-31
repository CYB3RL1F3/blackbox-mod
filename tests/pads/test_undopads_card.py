"""UNDO on the Pads page on a real card: the firmware's own FatFs on an exFAT volume (cardrig.py), where the other UNDO tests have a
stand-in that takes any file at once. test_clipgrp_card.py's own card, page and helpers (its head): 14 Samples from a folder of 150
files, a Multisample of 128 zones, a LIVE REC take of 4,000 points; a page of 16 empty pads is loaded over them.

  full     no room on the card for the old pads: over 16 empty ones the page goes in at once; over that page the load stops (SL_E_NOUNDO),
           nothing touched, no piece of a file left
  keep     room again: the pads about to go are written in one file whose name starts with a dot (stock's lists skip those), in one pass
           of the disk task that 2.10's load has not, at the cost of a SAVE of that page; the other passes stay under a load's limits
  back     UNDO: the 16 pads, the 128 zones, the 4,000 points as they were; no pass over a load's transfers; UNDO again: nothing
  out      the card taken out in the middle of UNDO: said, the grid and the memory as they were, still something to undo; back in, UNDO: back
Not here: how long the card itself takes (the emulated one answers at once); the sound (test_undopads_snd.py).
Written to catch: the file found and written a <cell> a time over many passes (keep), the takes' texts kept after a refusal (out), a
piece of the file left on a full card (full).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

src = open("tests/clips/test_clipgrp_card.py").read()
HEAD = src[:src.index("# ------------------------------------------------------------------------------------------------ pass\n")]
exec(compile(HEAD, "tests/clips/test_clipgrp_card.py", "exec"), globals())   # noqa: S102  (there, grid, go, settle, take, PAGE, BARE, card ..)
NOUNDO, OURS = len(STAT), (".undo1.clipgrp", ".undo2.clipgrp")   # noqa: F405
if "sl_undo" not in S:                                    # noqa: F405
    check("the Pads page can take a load back", False, "no sl_undo")   # noqa: F405
    print("1 FAIL")
    sys.exit(1)                                           # noqa: F405
e.stub(S["grp_light"])                                    # noqa: F405  (the button's own grey: no Pads page on this rig's screen)
uc.ctl_flush_tb()                                         # noqa: F405
LIMIT, INSTR = 150 * 5 * 32 // 512 + 80, 12_000_000       # test_clipgrp_card.py's: a folder read once, or a <cell>


def on(name, **kw):
    assert load(CLIPS, 0, "\\Clips\\" + name) == WAIT     # noqa: F405
    return go(**kw)                                       # noqa: F405


def ours():
    return {k.split("\\")[-1]: v for k, v in card.tree().items() if k.split("\\")[-1].startswith(".")}   # noqa: F405


# ---- full
img, had = card.img, bytes(card.img.d)                    # noqa: F405
img.add("\\full.bin", bytes(img.free() * img.spc * 512))
card.mount()                                              # noqa: F405
r, _ = on("page.clipgrp")
full = grid()                                             # noqa: F405
assert len(full[1]) == NZ and any(m[1] for m in full[0][4][3])   # noqa: F405
check("full: no room on the card, a page over 16 empty pads: no question, it goes in", (r["status"], gui("sl_undo_is"), ours()) == (OK, 0, {}), r)   # noqa: F405
r, _ = on("bare.clipgrp")
check("full: ... over that page: the load stops, why it did, nothing touched, no piece of a file left", (r["status"], r["more"]) == (NOUNDO, FULL)   # noqa: F405
      and grid() == full and not ours(), (r, ours().keys()))   # noqa: F405
img.d[:] = had
card.mount()                                              # noqa: F405

# ---- keep
_ = save(CLIPS, 0, "\\Clips", "Again")                    # noqa: F405
r, W = go(count=True)                                     # noqa: F405
SAVED, saved = max(p[1] for p in W), card.tree()["\\Clips\\Again.clipgrp"]   # noqa: F405
r, P = on("bare.clipgrp", count=True)
files, left = ours(), sorted((p[1], p[0]) for p in P)
new = list(files)
print(f"   the page as a SAVE writes it: {len(saved):,} B, {SAVED:,} instructions; UNDO's file: {[len(files[n]) for n in new]} B, the pass {left[-1]}")
check(f"keep: a page of empty pads over it: the old pads in one file ({new}), what a SAVE of them writes but its name", r["status"] == OK   # noqa: F405
      and len(new) == 1 and new[0] in OURS and abs(len(files[new[0]]) - len(saved)) < 80 and files[new[0]].count(b"<cell ") == 16 + NZ,   # noqa: F405
      (r, new, {n: len(v) for n, v in files.items()}))
check("keep: ... in one pass, at a SAVE's cost; the others under a load's limits", left[-1][0] <= SAVED * 1.05 and left[-2][0] < INSTR and left[-2][1] <= LIMIT,   # noqa: F405
      (left[-3:], SAVED))
bare = grid()                                             # noqa: F405

# ---- back
assert gui("sl_undo_is") == 1 and gui("sl_undo") == WAIT  # noqa: F405
r, P = go()                                               # noqa: F405
now, most = grid(), max(P)[0]                             # noqa: F405
check("back: UNDO: the 16 pads, 128 zones, the take's points as they were", r["status"] == OK and now == full,   # noqa: F405
      (r, [q for q in range(16) if now[0][q] != full[0][q]], len(now[1])))
check(f"back: ... {len(P)} passes, none over {LIMIT} transfers", now == full and most <= LIMIT, most)   # noqa: F405
check("back: UNDO again: nothing, the grid kept", (gui("sl_undo_is"), gui("sl_undo"), grid() == full) == (0, OK, True))   # noqa: F405

# ---- out
r, _ = on("bare.clipgrp")
mem, bad = heap(), []                                     # noqa: F405
for at in (60,):                                          # (its file half read, the takes' texts held)
    assert gui("sl_undo") == WAIT                         # noqa: F405
    r, _ = go(each=lambda i: setattr(ON_IT[0], "out", i >= at))   # noqa: F405
    ON_IT[0].out = False                                  # noqa: F405
    got = STAT[r["status"]], grid() == bare, heap() == mem, gui("sl_undo_is")   # noqa: F405
    if got != ("CARD", True, True, 1):
        bad.append((at, got))
check("out: the card taken out in the middle of UNDO: said, the grid and the memory as they were, still something to undo", not bad, bad)   # noqa: F405
assert gui("sl_undo") == WAIT                             # noqa: F405
r, _ = go()                                               # noqa: F405
check("out: ... back in, UNDO: the pads back; UNDO's files on the card: two at most, its folders sound", r["status"] == OK and grid() == full and len(ours()) <= 2   # noqa: F405
      and card.check(), (r, ours().keys()))   # noqa: F405
check("no crash", not s.b.crashes, s.b.crashes)           # noqa: F405
print(f"-- {time.time() - T0:.0f} s")                     # noqa: F405
print("%d FAIL" % len(FAILS) if FAILS else "all pass")    # noqa: F405
sys.exit(bool(FAILS))                                     # noqa: F405
