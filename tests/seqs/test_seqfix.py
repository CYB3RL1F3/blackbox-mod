"""Sequencer edit fix under Unicorn.

Real firmware runs for: the pattern list's sorted insert / update / remove (FUN_08063b38, FUN_08063938, FUN_080638ac,
FUN_08063c08), and the stock edit method (0x0805c0d8) for comparison.
Stubbed: the clock conversion (returns a chosen "now"), the player itself (recorded).
Clock slots (2.5): a sequence's "now" sits in the slot of its cell (the engine's id: row << 2 | col), 16 of them; a
slot that holds another object is never read for this one and is taken over when this one plays; a table in the old
layout ("SQC1", or whatever backup SRAM held) is set up afresh. The engine's 17th note-seq object (id 0x20303), or any
id that is not a cell's, has the 17th slot of its own.
Recording (2.6): while stock's REC records into the sequence (+0x51), an add / update keeps stock's index (a recorded note
reaches seq_set at its release, stamped at its press: the fix would replay it), checked against stock's own method over
random cases; REC off, the fix as before. test_recfix.py runs the real recording path end to end.
NOT checked: the engine's real time units and loop start on hardware, and that the UI edit path reaches these methods.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from unicorn import UC_HOOK_CODE

from emu import Emu

e = Emu("out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin", "out/cave.elf")
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
SEQ, HANDLES, POOLOBJ, POOL, EVT, CLOCK = 0x24040000, 0x24044000, 0x24045000, 0x24046000, 0x24048000, 0x24049000
PAT0 = SEQ + 0x320
LIST = PAT0 + 0xC
clock_now = {"v": 0}
played = []


def clock():
    e.uc.mem_write(e.arg(0), struct.pack("<q", clock_now["v"]))
    e.ret(e.arg(0))


e.stubs[0x08069C94] = clock
e.stub(0x0805D1D8, lambda: played.append((e.arg(0), e.arg(1))))


def build(starts, index, base=0, active=True, stretch=0):
    e.uc.mem_write(SEQ, bytes(0x1000))
    e.uc.mem_write(POOL, bytes(0x18 * 64))
    for i, st in enumerate(starts):
        e.uc.mem_write(POOL + 0x18 * i, struct.pack("<BBHIII", 1, 0, 0, st, 480, 100 + i) + bytes(8))
        e.uc.mem_write(HANDLES + 2 * i, struct.pack("<H", i))
    e.uc.mem_write(LIST, struct.pack("<IIIII", HANDLES, len(starts), index, 0, POOLOBJ))
    e.uc.mem_write(POOLOBJ, struct.pack("<IIHH", POOL, len(starts), len(starts), 64))
    e.uc.mem_write(PAT0 + 0x38, struct.pack("<q", base))
    e.w32(SEQ + 0xC20, PAT0 if active else SEQ + 0x320 + 0x48)
    e.uc.mem_write(SEQ + 0x5E, bytes([stretch]))


def starts():
    n = e.r32(LIST + 4)
    out = []
    for k in range(n):
        h = e.r16(HANDLES + 2 * k) & 0x3FFF
        out.append(e.r32(POOL + 0x18 * h + 4))
    return out


def index():
    return e.r32(LIST + 8)


def play_at(now):
    clock_now["v"] = now
    e.uc.mem_write(0x2405FF70 + 13, b"\x80")      # a new audio block (duck_block): the clock moves only between blocks
    e.uc.mem_write(CLOCK, struct.pack("<q", 0))
    e.call("seq_play", SEQ, CLOCK, 0, 0)


def add(start, nid=500, fn="seq_set"):
    e.uc.mem_write(EVT, struct.pack("<BBHIII", 1, 0, 0, start, 480, nid) + bytes(8))
    if fn == "stock":
        e.call(0x0805C0D8, SEQ, EVT, 0, 0)
    else:
        e.call("seq_set", SEQ, EVT, 0, 0)


fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


e.uc.mem_write(0x38800700, b"\xa5" * 0x210)     # backup SRAM holds whatever it held

# notes on beats 1-4 (960 ticks apart); playhead at 1000: beat 1 and 2 played, next = beat 3 (index 2)
build([0, 960, 1920, 2880], index=2)
play_at(1000)
check("the player is still called, with the same sequence and clock", played and played[-1] == (SEQ, CLOCK), played)
add(1500, fn="stock")
check(f"STOCK, for the record: a note added at 1500 (ahead of the playhead) is skipped: index {index()} -> points past it", starts() == [0, 960, 1500, 1920, 2880] and index() == 3, (starts(), index()))

build([0, 960, 1920, 2880], index=2)
play_at(1000)
add(1500)
check("fixed: the note at 1500 is next to play (index 2)", starts() == [0, 960, 1500, 1920, 2880] and index() == 2, (starts(), index()))

build([0, 960, 1920, 2880], index=2)
play_at(1000)
add(500)
check("a note added behind the playhead (500) waits for the next pass", index() == 3 and starts()[1] == 500, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
play_at(1000)
add(980)
check("a note placed just behind the playhead (980, playhead 1000: inside the 240-tick grace) still plays", index() == 2, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
play_at(1300)
add(1000)
check("a note 300 ticks behind the playhead (past the grace) waits for the next pass", index() == 3, (starts(), index()))

build([0, 960, 1920, 2880], index=4)
play_at(3000)
add(3500, fn="stock")
stock_idx = index()
build([0, 960, 1920, 2880], index=4)
play_at(3000)
add(3500)
check(f"a note added after the last one (3500, playhead 3000): stock skips it (index {stock_idx}), fixed plays it (index {index()})", stock_idx == 5 and index() == 4)

build([0, 960, 1920, 2880], index=2)
play_at(1000)
e.uc.mem_write(EVT, struct.pack("<BBHIII", 1, 0, 0, 1500, 480, 100) + bytes(8))   # note id 100 (was at 0) moved to 1500
e.call("seq_set", SEQ, EVT, 0, 0)
check("moving the first note (0 -> 1500): it plays this pass, beat 2 is not replayed", starts() == [960, 1500, 1920, 2880] and index() == 1, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
play_at(1000)
e.uc.mem_write(EVT, struct.pack("<BBHIII", 1, 0, 0, 2000, 480, 103) + bytes(8))   # beat 4 moved to 2000
e.call("seq_set", SEQ, EVT, 0, 0)
check("moving a note that has not played yet keeps it ahead (index stays on beat 3)", starts() == [0, 960, 1920, 2000] and index() == 2, (starts(), index()))

build([0, 960, 1920, 2880], index=2)
play_at(1000)
e.call("seq_del", SEQ, 101, 0)
check("deleting a played note (beat 2): next is still beat 3", starts() == [0, 1920, 2880] and index() == 1, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
play_at(1000)
e.call("seq_del", SEQ, 102, 0)
check("deleting the next note (beat 3): next becomes beat 4", starts() == [0, 960, 2880] and index() == 2, (starts(), index()))

build([0, 960, 1920, 2880], index=2, base=3840)
play_at(3840 + 1000)
add(1500)
check("second pass of the loop (loop start 3840, playhead 4840): same result, relative to the loop start", index() == 2, (starts(), index()))

build([], index=0)
play_at(1000)
add(1500, fn="stock")
check(f"STOCK, empty pattern: the first note added (1500, playhead 1000) is skipped (index {index()})", index() == 1)
build([], index=0)
play_at(1000)
add(1500)
check("fixed, empty pattern: the first note added plays (index 0)", index() == 0 and starts() == [1500])

build([0, 960, 1920, 2880], index=2, active=False)
play_at(1000)
add(1500)
check("editing a pattern that is not playing: stock behaviour (index untouched by the fix)", index() == 3)
build([0, 960, 1920, 2880], index=2, stretch=1)
play_at(1000)
add(1500)
check("time-stretched sequence: stock behaviour", index() == 3)
build([0, 960, 1920, 2880], index=2)
e.uc.mem_write(0x38800700, b"\0" * 4)            # nothing recorded for this sequence yet
add(1500)
check("no playhead recorded yet: stock behaviour", index() == 3)
# --- clock slots by cell (2.5)
SLOT = lambda k: 0x38800708 + 16 * k
build([0, 960, 1920, 2880], index=2)
e.w32(SEQ + 0x18, 0x10000 | 2 << 8 | 3)           # sequence 12: row 2, column 3 -> slot 11
e.uc.mem_write(0x38800700, b"SQC1" + b"\xa5" * 0x20C)   # the old 32-slot table, as backup SRAM kept it
play_at(1000)
check("seq_play: the old table is set up afresh (\"SQC2\", the other slots empty), the sequence's now in the slot of its cell (11)",
      e.r32(0x38800700) == 0x53514332 and e.r32(SLOT(11)) == SEQ and struct.unpack("<q", bytes(e.uc.mem_read(SLOT(11) + 8, 8)))[0] == 1000
      and all(e.r32(SLOT(k)) == 0 for k in range(16) if k != 11), [hex(e.r32(SLOT(k)) & 0xFFFFFFFF) for k in range(16)])
add(1500)
check("...and the edit fix finds it there", index() == 2, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
e.w32(SEQ + 0x18, 0x10000 | 2 << 8 | 3)
play_at(1000)
e.w32(SLOT(11), 0x24050000)                        # the slot taken by another object (an earlier project's sequence)
add(1500)
check("a slot holding another object is not this sequence's: stock behaviour", index() == 3, (starts(), index()))
build([0, 960, 1920, 2880], index=2)
e.w32(SEQ + 0x18, 0x10000 | 2 << 8 | 3)
e.w32(SLOT(11), 0x24050000)
play_at(1000)
add(1500)
check("...taken over when this sequence plays, the fix works again", e.r32(SLOT(11)) == SEQ and index() == 2, (starts(), index()))
for rc, k in (((0, 0), 0), ((0, 3), 3), ((3, 0), 12), ((3, 3), 15), ((1, 2), 6)):
    e.w32(SEQ + 0x18, 0x10000 | rc[0] << 8 | rc[1])
    play_at(10 + k)
check("every cell has its own slot (row x 4 + column)", all(e.r32(SLOT(k)) == SEQ for k in (0, 3, 12, 15, 6)))
OTHER = 0x24050000
e.uc.mem_write(OTHER, bytes(0x1000))
e.w32(OTHER + 0x18, 0x20303)                      # the engine's 17th note-seq object (its cell bits read as 15)
e.w32(SEQ + 0x18, 0x10303)                        # sequence 16
build([0, 960, 1920, 2880], index=2)
e.w32(SEQ + 0x18, 0x10303)
play_at(1000)
e.uc.mem_write(0x2405FF70 + 13, b"\x80")
e.call("seq_play", OTHER, CLOCK, 0, 0)
add(1500)
check("id 0x20303 (or any id that is not a cell's) plays into the 17th slot: sequence 16's slot and its edit fix untouched",
      e.r32(SLOT(16)) == OTHER and e.r32(SLOT(15)) == SEQ and index() == 2, (hex(e.r32(SLOT(16)) & 0xFFFFFFFF), index()))
e.w32(SEQ + 0x18, 0)
e.uc.mem_write(0x38800700, b"\0" * 4)

# --- recording (2.6): stock's REC records into the sequence (+0x51, the engine's record target, param 0x6e). A recorded
# note reaches seq_set at its release, stamped at its press (or quantised to the nearest grid point, ahead or behind):
# the fix would play it a second time after the live hit. While +0x51 is set an add / update keeps stock's index.
import random  # noqa: E402
REC = 0x51


def run(starts_, index_, now, ev, fn, rec, base=0):
    """(starts, index) after one add / update of ev = (start, id) through fn ("stock" = 0x0805c0d8, or seq_set)"""
    build(starts_, index_, base=base)
    play_at(base + now)
    e.uc.mem_write(SEQ + REC, bytes([rec]))
    add(ev[0], nid=ev[1], fn=fn)
    return starts(), index()


def model(starts_, now, ev):
    """seqfix's rule with REC off: index = notes before the playhead, the edited note kept if within GRACE behind it"""
    lst = sorted((st, 100 + i) for i, st in enumerate(starts_) if 100 + i != ev[1]) + [(ev[0], ev[1])]
    lst.sort(key=lambda x: x[0])                    # stable: the edited note after equal starts, as the sorted insert
    k = sum(1 for st, _ in lst if st < now)
    if k and lst[k - 1][1] == ev[1] and lst[k - 1][0] >= now - 240:
        k -= 1
    return k


got = run([0, 960, 1920, 2880], 2, 1000, (980, 500), "seq_set", 1)
want = run([0, 960, 1920, 2880], 2, 1000, (980, 500), "stock", 1)
check(f"REC: a note recorded at 980 reaches the sequence at its release (playhead 1000, inside the grace): counted as "
      f"played, as stock (index {want[1]}), not played a second time", got == want and got[1] == 3, (got, want))
got = run([0, 960, 1920, 2880], 2, 1000, (1500, 500), "seq_set", 1)
want = run([0, 960, 1920, 2880], 2, 1000, (1500, 500), "stock", 1)
check(f"REC: a note quantised ahead of the playhead (1500, playhead 1000) is counted as played, as stock (index {want[1]})",
      got == want and got[1] == 3, (got, want))
got = run([], 0, 1000, (990, 500), "seq_set", 1)
check("REC, empty pattern: the first recorded note (990, playhead 1000) is counted as played, as stock", got == ([990], 1), got)
got = run([0, 960, 1920, 2880], 2, 1000, (980, 500), "seq_set", 0)
check("REC off: the same add still gets the fix (980 inside the grace plays, index 2)", got[1] == 2, got)
build([0, 960, 1920, 2880], index=2)
play_at(1000)
e.uc.mem_write(SEQ + REC, b"\1")
e.call("seq_del", SEQ, 102, 0)
check("REC: a delete is unchanged (the next note deleted: next becomes beat 4)", starts() == [0, 960, 2880] and index() == 2,
      (starts(), index()))
e.uc.mem_write(SEQ + REC, b"\0")
# A delete while REC records into the sequence keeps stock's index too. A note recorded quantised ahead of the playhead
# was counted as played (stock's insert, above); a delete anywhere re-counted the index from "now" (seq_del's fix),
# which put that note back ahead of the playhead: it played a second time later in the same pass.
got_want = []
for fn in ("seq_del", 0x0805C0F0):                   # ours, then stock's own delete, on the same state
    build([0, 960, 1500, 1920, 2880], index=3)       # 1500 (id 102): the recorded note, counted as played
    play_at(1000)
    e.uc.mem_write(SEQ + REC, b"\1")
    e.call(fn, SEQ, 104, 0)                          # the note on beat 4 deleted while recording
    got_want.append((starts(), index()))
    e.uc.mem_write(SEQ + REC, b"\0")
check(f"REC: a delete keeps stock's index (the note recorded ahead at 1500 stays played: index {got_want[1][1]})",
      got_want[0] == got_want[1] and got_want[0] == ([0, 960, 1500, 1920], 3), got_want)
build([0, 960, 1500, 1920, 2880], index=3)
play_at(1000)
e.call("seq_del", SEQ, 104, 0)
check("REC off: a delete still gets the fix (index from the playhead: 2)", index() == 2, (starts(), index()))
rng = random.Random(26)
bad_rec, bad_off, diff_off = [], [], 0
for case in range(300):
    n = rng.randint(0, 8)
    sts = sorted(rng.randrange(0, 3840, rng.choice((1, 60, 240))) for _ in range(n))
    now = rng.randint(0, 3840) if not sts or rng.random() < 0.5 else max(0, rng.choice(sts) + rng.choice((-1, 0, 1)))
    nid = rng.choice([500] + [100 + i for i in range(n)])          # a new note, or an update (a recorded note's length)
    st = max(0, now + rng.choice((-241, -240, -239, -120, -1, 0, 1, 119, 120, rng.randint(-3840, 3840))))
    base_ = rng.choice((0, 3840, 7680))
    idx0 = sum(1 for s_ in sts if s_ < now)
    g = run(sts, idx0, now, (st, nid), "seq_set", 1, base_)
    w = run(sts, idx0, now, (st, nid), "stock", 1, base_)
    if g != w:
        bad_rec.append((sts, now, st, nid, g, w))
    g0 = run(sts, idx0, now, (st, nid), "seq_set", 0, base_)
    if g0[1] != model(sts, now, (st, nid)):
        bad_off.append((sts, now, st, nid, g0, model(sts, now, (st, nid))))
    diff_off += g0 != w
check(f"REC, 300 random patterns / playheads / adds and updates (grace edges, quantised ahead, loop passes): the list and "
      f"index == stock's method on the same state", not bad_rec, bad_rec[:3])
check(f"REC off, the same 300: the fix as before (index == its rule; {diff_off} cases differ from stock)",
      not bad_off and diff_off > 0, bad_off[:3])
# cost: one byte load and a branch per add / update; nothing per audio block (seq_play is untouched)
SS0, SS1 = e.sym["seq_set"] & ~1, (e.sym["seq_set"] & ~1) + 0x30
cnt = {"n": 0}
hk = e.uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: cnt.__setitem__("n", cnt["n"] + 1), begin=SS0, end=SS1)
run([0, 960, 1920, 2880], 2, 1000, (1500, 500), "seq_set", 0)
own = cnt["n"]
e.uc.hook_del(hk)
check(f"COST seq_set's own instructions per add (REC off): {own} (ceiling 17: 2.5's 15 + the REC test's 2)", own <= 17, own)

add_ok = True
build([0, 960], index=0)
play_at(0)
e.call("seq_set", SEQ, EVT, 0, 40)
check("pattern number out of range: ignored, as stock", starts() == [0, 960])

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
