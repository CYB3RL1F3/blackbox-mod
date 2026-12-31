"""CYBER2.8, what runs beside a .clip / .seq request (saveload.c, wavetable_b2.c file_cmd_b2, wt_voice.c), on
test_saveload.py's rig (slrig.py): the whole firmware, an exFAT card behind the firmware's own FatFs, stand-ins for the
contents. A task is stopped at an instruction and another one run there, as the RTOS shares the one core. Leaks, cost, the
writer, long takes, no bank 2: test_slcost.py.

  heap     a Wavetable table wanted while a file is read, the GUI's whole frame let in at every instruction of the
           allocator the read passes: no block overlaps another, the heap comes back whole. The same without the hold
           (the mutation): it does not
  order    a project load, Pack or Clean pressed at every step of a save, a load and a load that waits; stock's command
           runs once, with nothing of ours under way; nothing starts while one is queued, runs, or its answer waits; the
           disk task stopped at each instruction of the hand-over with the GUI's step there; the same in the two passes before it
           (2.11: the read's, then the one that writes the pad for UNDO), also with no command pressed: begun once, UNDO's
           file whole on the card before that
Arguments: the sections to run (all).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct
import time

import fwrig
from slrig import *  # noqa: F403

ONLY = sys.argv[1:]
want = lambda n: not ONLY or n in ONLY  # noqa: E731
HALLOC, HFREE, STEP = 0x08044404, 0x08044470, 0x08092F5C
PRESET = "\\Presets\\Boot\\preset.xml"
PADS, P_WT = APP + 0x1840, 0x18B
LOADP, PACK, CLEAN = 0x22, 0x23, 0x24


card = new_card({PRESET: BOOTED})
fresh()
BEGIN = snapshot()

# ------------------------------------------------------------------------------------------------ heap
def frames_until(done, limit=200):
    for n in range(limit):
        if done():
            return n
        disk()
        frame()
        s.audio_block()
    raise AssertionError("it did not come")


def one():
    """a Wavetable's table drawn whole, and nothing else on the heap"""
    return [b[1] for b in blocks()] == [162832]


if want("heap"):
    card = new_card({PRESET: BOOTED.replace(b'<params gaindb="0"', b'<params wtwave="1" wtdecay="24" gaindb="0"', 1)})
    request_project()
    disk()
    frame()
    frames_until(one)
    check("a Wavetable pad: its table is the heap's one block", True)
    setc(cells=3)
    assert save() == WAIT and finish()["status"] == OK
    frames_until(one)
    stops = Stops([(HALLOC, 0x5C), (HFREE, 0x36)])
    start = snapshot()
    hold = s.call(S["j3_block_b2"], on="gui")[1] + J3_WT + 0x60

    def sound():
        """the list holds, and the GUI's drawing scratch (struct wt_heap's work) is a block of it"""
        b, work = blocks(), w32(hold + 8)
        return b is not None and (not work or work - 16 in [h for h, _ in b])

    def read_with(there):
        """a load, `there` at every instruction of the allocator the disk task runs -> (stops, the lists were whole)"""
        s.setting(PADS, P_WT, 9)                    # another table wanted from now on
        assert load() == WAIT
        n, whole = 0, True

        def at(a):
            nonlocal whole
            there(a)
            if not HALLOC + 0x22 <= a < HALLOC + 0x5C and not HFREE + 0x10 <= a:    # (between two of its stores the list is
                whole &= sound()                                                     # the task's own to end)
        for _ in range(3):
            n += stops.step("disk", at)
        whole &= sound()
        return n, whole

    low = [w32(fwrig.TOP)]

    def nothing_taken(_a):
        t = w32(fwrig.TOP), w32(0x24002E7C)
        frame()
        low.append((w32(fwrig.TOP), w32(0x24002E7C)) == t)
    n, whole = read_with(nothing_taken)
    r = result()
    for _ in range(3):
        if r is None:
            disk()
            frame()
            r = result()
    check(f"stopped at {n} instructions of the allocator, a whole GUI frame at each: it takes nothing, the heap's list is whole",
          n > 100 and whole and all(low[1:]), (n, whole, low.count(False)))
    check("... the file read as it is", r and r["status"] == OK and getc("read_cells") == 3, r)
    frames_until(lambda: len(blocks()) == 2)
    frames_until(one)
    check("... then the new table is drawn, its scratch goes back: one block, the heap's top at it", w32(fwrig.TOP) == blocks()[0][0])

    restore(start)
    taken = 0

    def no_hold(a):                                 # the mutation: a load not said to the GUI, whose frame comes between
        global taken                                # the allocator's read of the top and its write
        if taken or a != HALLOC + 0x1E:
            return
        was = bytes(uc.mem_read(hold, 1))
        uc.mem_write(hold, b"\0")
        frame()
        uc.mem_write(hold, was)
        taken = low_top - w32(fwrig.TOP)
    low_top = w32(fwrig.TOP)
    n, whole = read_with(no_hold)
    check("... without the hold the GUI takes a block there and the parser's lies over it (this check sees it)", not whole and taken > 0,
          (n, whole, taken))
    restore(start)
    stops.off()

# ------------------------------------------------------------------------------------------------ order
STATE = 0


def press(kind):
    """the command as stock's own screens push it: Load project, Pack, Clean"""
    r, w = ring()
    at = DISK + 0x20 + (w & 15) * 16
    uc.mem_write(at, struct.pack("<IBB", 0, kind, 0))
    e.w32(DISK + 0x124, w + 1)


def core(off):
    return uc.mem_read(STATE + 0xA0 + off, 1)[0]


ran = []


def stock_step():
    """stock's file command step: one command taken, noted with what was under way; a project load leaves its answer"""
    r, w = ring()
    if r != w:
        kind = uc.mem_read(DISK + 0x24 + (r & 15) * 16, 1)[0]
        ran.append((kind, core(0), getc("active", 0), getc("active", 1), getc("begins", 0)))
        e.w32(DISK + 0x120, r + 1)
        if kind == LOADP:
            a = w32(DISK + 0x2AC)
            uc.mem_write(DISK + 0x128 + (a & 15) * 0x18, b"\3")
            e.w32(DISK + 0x2AC, a + 1)
    e.ret()


def answer():
    return w32(DISK + 0x2A8) != w32(DISK + 0x2AC)


def gstep():
    gui("sl_frame", STATE)


P_IDLE, P_DISK, P_READ, P_BEGIN, P_DROP, P_DONE = range(6)
VARIANTS = {"a save (two names taken)": (SAVE, OK, 0), "a load": (LOAD, OK, 0), "a load that waits": (LOAD, WAIT, 0),
            "a load that waits and lets go slowly": (LOAD, WAIT, 3)}


def under(kind, op, begin, slow, steps):
    """a request, `kind` pressed after `steps` half passes (disk, GUI, disk ..), all to its end -> a list of faults. A load is begun by the
    4th: read, GUI, UNDO's file, GUI"""
    bad, got = [], []
    restore(START)
    ran.clear()
    setc(cells=3, begin_ret=[begin] * 2, frame_ret=[WAIT] * 2)
    r = save() if op == SAVE else load()
    if r != WAIT:
        return ["not started"]
    for i in range(steps):
        gstep() if i & 1 else disk()
    press(kind)
    began = getc("begins", 0)
    if began != (op == LOAD and steps >= 4) or bool(undo_files()) != (op == LOAD and steps >= 3):
        bad.append(f"begun {began} times, UNDO's {list(undo_files())}")
    setc(cancel_ret=[slow, slow])
    held = 0
    for i in range(30):
        w = getc("active", 0)
        disk()
        if w and slow and not ran:
            held += 1
            if uc.mem_read(HOLD, 1)[0]:
                bad.append("the GUI kept off the heap while it is held")
        x = result()
        if x:
            got.append(x)
        if not ran or answer():
            for f in (save, load):
                if f() != BUSY:
                    bad.append(f"{f.__name__} started, stock's {'answer waits' if ran else 'command waits'}")
        gstep()
        x = result()
        if x:
            got.append(x)
        if ran and i > 1:
            break
    if [k for k, *_ in ran] != [kind]:
        return bad + [f"stock's step ran {ran}"]
    _, phase, a0, a1, _ = ran[0]
    if a0 or a1 or phase in (P_READ, P_BEGIN, P_DISK):
        bad.append(f"stock's command beside ours: phase {phase}, waiting {a0} {a1}")
    if getc("begins", 0) != began:
        bad.append("begun after the press")
    if slow and began and held < slow:
        bad.append(f"held {held} passes")
    if began and begin == WAIT and not getc("cancels", 0):
        bad.append("not told to let go")
    want_ = OK if op == SAVE or (began and begin == OK) else BUSY
    if [x["status"] for x in got] != [want_]:
        bad.append(f"ended {got}, not {want_}")
    if op == SAVE and got and got[0]["name"] != "Bass 3.clip":
        bad.append(got[0]["name"])
    e.w32(DISK + 0x2A8, w32(DISK + 0x2AC))               # the GUI has copied the project
    disk()
    if save(stem="after") != WAIT or finish(frames=False)["status"] != OK:
        bad.append("no save after it")
    if blocks() != []:
        bad.append("left on the heap")
    return bad


if want("order"):
    restore(BEGIN)                                       # (no Wavetable pad)
    card = new_card()
    fresh()
    setc(cells=3)
    assert save() == WAIT and finish()["status"] == OK
    clip = card.tree()["\\Clips\\Bass.clip"]
    card = new_card({"\\Clips\\Bass.clip": clip, "\\Clips\\bass 2.clip": clip})
    STATE = state()
    HOLD = s.call(S["j3_block_b2"], on="gui")[1] + J3_WT + 0x60
    real_step = e.stubs.get(STEP)
    e.stubs[STEP] = stock_step
    START = snapshot()
    for what, (op, begin, slow) in VARIANTS.items():
        bad = []
        for kind in (LOADP, PACK, CLEAN):
            for steps in range(10):
                bad += [(hex(kind), steps, x) for x in under(kind, op, begin, slow, steps)]
        check(f"{what}: Load project, Pack, Clean pressed after each of its first 10 half passes", not bad, bad[:4])

    # the hand-over instruction by instruction: a file read, not begun; the command pressed; the GUI's step in between
    restore(START)
    setc(cells=3)
    assert load() == WAIT
    AFTER = [snapshot()]                                    # a load after 0, 1, 2 passes of the disk task: asked, read, UNDO's file written
    got = []
    for _ in range(2):
        disk()
        got.append((core(0), getc("reads", 0), getc("begins", 0), list(undo_files())))
        AFTER.append(snapshot())
    check("a load: a pass reads it, the next writes UNDO's file; only then may the GUI's step begin it", got == [(P_DISK, 1, 0, []), (P_READ, 1, 0, [UNDO1])], got)
    stops = Stops([SPAN[n] for n in ("file_cmd_b2", "sl_fileop", "sl_cmd", "wt_fileop_idle")], [STEP])
    for what, begin, there in (("its step", OK, gstep), ("its step", WAIT, gstep), ("a new load", OK, None), ("a new save", OK, None)):
        for kind in (LOADP, PACK):
            n, i, bad = 1, 0, []
            while i < n:
                restore(AFTER[2] if there else START)
                ran.clear()
                setc(cells=3, begin_ret=[begin] * 2, frame_ret=[WAIT] * 2)
                press(kind)
                seen, k = [], 0

                def at(_a):
                    global k
                    if k == i:
                        if there:
                            there()
                        else:
                            seen.append((load if what == "a new load" else save)())
                    k += 1
                m = stops.step("disk", at)
                n = max(n, m)
                if [x[0] for x in ran] != [kind] or ran[0][1] in (P_READ, P_BEGIN) or ran[0][2] or (i < m and k <= i):
                    bad.append((i, ran[:]))
                if getc("begins", 0) or (seen and seen != [BUSY]):
                    bad.append((i, "begun" if there else seen))
                i += 1
            check(f"the disk task stopped at each of {n} instructions of the hand-over to {kind:#x}, {what} there"
                  f"{' (it would wait)' if begin == WAIT else ''}: the one or the other", n > 40 and not bad, bad[:3])

    # the two passes before it, the command already queued behind the load, or none
    def all_three():
        gstep()
        return load(), save()

    for which, before in (("the read's pass", 0), ("UNDO's pass", 1)):
        for kind, what, there in ((LOADP, "its step, a new load, a new save", all_three), (PACK, "its step", gstep), (None, "its step", gstep)):
            n, i, bad = 1, 0, []
            while i < n:
                restore(AFTER[before])
                ran.clear()
                setc(cells=3, begin_ret=[WAIT] * 2, frame_ret=[WAIT] * 2)
                if kind:
                    press(kind)
                seen, k, got = [], 0, []

                def at(_a):
                    global k
                    if k == i:
                        seen.append(there())
                        if getc("begins", 0):
                            seen.append((core(0), undo_files()))         # (whole: the pass has closed it)
                    k += 1
                m = stops.step("disk", at)
                n = max(n, m)
                if ran or (i < m and k <= i) or bool(undo_files()) != bool(before) or (there != gstep and i < m and seen != [(BUSY, BUSY)]):
                    bad.append((i, "after the pass", ran[:], seen, list(undo_files())))
                early = getc("begins", 0)
                if early and (kind or not before or not holds(seen[1][1].get(UNDO1), 1 << 6)):
                    bad.append((i, "begun", seen))
                for _ in range(3):                                       # ... and on to its end
                    gstep()
                    disk()
                    got += [x["status"] for x in [result()] if x]
                if kind and ([x[0] for x in ran] != [kind] or ran[0][1] in (P_READ, P_BEGIN, P_DISK) or ran[0][2] or getc("begins", 0)
                             or got != [BUSY]):
                    bad.append((i, "its end", ran[:], getc("begins", 0), got))
                if not kind and (getc("begins", 0) != 1 or got or not getc("active", 0) or core(0) != P_IDLE
                                 or not holds(undo_files().get(UNDO1), 1 << 6)):
                    bad.append((i, "its end", getc("begins", 0), got, core(0)))
                i += 1
            check(f"the disk task stopped at each of {n} instructions of {which}, {what} there, " + (
                f"{kind:#x} queued behind it: never begun, the command alone" if kind else "no command: begun once, UNDO's file whole before it"),
                n > 100 and not bad, bad[:3])
    stops.off()

    # the other way round: the GUI stopped in its own code, one or two passes of the disk task there
    ours = [SPAN[n] for n in ("big_next", "sl_state", "sl_load", "sl_frame", "sl_cmd")]      # (saveload.c's code is one piece)
    lo = min(a for a, _ in ours)
    stops = Stops([(lo, max(a + n for a, n in ours) - lo)])
    for what, fn, before, passes in (("its step", "sl_frame", 2, 1), ("its step", "sl_frame", 2, 2),
                                     ("its step before UNDO's pass", "sl_frame", 1, 1), ("its step before UNDO's pass", "sl_frame", 1, 2),
                                     ("a new load", "sl_load", 0, 1), ("a new load", "sl_load", 0, 2)):
        n, i, bad = 1, 0, []
        while i < n:
            restore(AFTER[before] if fn == "sl_frame" else START)
            ran.clear()
            setc(cells=3, begin_ret=[OK] * 2, frame_ret=[WAIT] * 2)
            args = (STATE,) if fn == "sl_frame" else (CLIP, 0x12, SCR)
            press(LOADP)
            text(SCR, "\\Clips\\Bass.clip")
            as_task(fn, *args)
            k = 0

            def at(_a):
                global k
                if k == i:
                    for _ in range(passes):
                        disk()
                k += 1
            m = stops.step("g", at)
            n, r = max(n, m), g_result()
            if before == 1 and passes == 1 and i < m:       # (that pass was UNDO's: the command is the next one's)
                if ran or getc("begins", 0):
                    bad.append((i, "after UNDO's pass", getc("begins", 0), ran[:]))
                disk()
            if i < m and (getc("begins", 0) or (fn == "sl_load" and r != BUSY) or [x[0] for x in ran] != [LOADP] or ran[0][1] == P_READ):
                bad.append((i, r, getc("begins", 0), ran[:]))
            i += 1
        # (with both passes over at once its step finds nothing to begin and is short)
        check(f"the GUI stopped at each of {n} instructions of {what}, {passes} pass{'es' * (passes > 1)} of the disk task there, a "
              "project load pressed: never both", n > (10 if (before, passes) == (1, 2) else 20) and not bad, bad[:3])
    stops.off()
    restore(START)
    e.stubs[STEP] = real_step
    if not real_step:
        del e.stubs[STEP]

    # stock's own step, answer and screens
    fresh()
    card = new_card({PRESET: BOOTED.replace(b'<params gaindb="0"', b'<params wtwave="1" wtdecay="24" gaindb="0"', 1),
                     "\\Clips\\Bass.clip": clip})
    request_project()                                    # (a Wavetable pad: its table goes back first, wt_fileop)
    disk()
    frame()
    frames_until(one)
    setc(begin_ret=[WAIT] * 2, frame_ret=[WAIT] * 2)
    assert load() == WAIT
    disk()
    frame()
    assert gui("sl_waiting", CLIP, 0x12) == 0 and not undo_files()
    disk()                                               # UNDO's file
    frame()
    assert gui("sl_waiting", CLIP, 0x12) == 1 and holds(undo_files()[UNDO1], 1 << 6)
    request_project()
    n = getc("cancels", 0)
    frames_until(lambda: ring()[0] == ring()[1] and not answer())
    r, left = result(), blocks()
    frame()
    frames_until(one)
    check("a real project load while a clip waits for its bar: the clip lets go, the project is there, both ended",
          r and r["status"] == BUSY and gui("sl_busy") == 0 and getc("cancels", 0) > n and save(stem="x") == WAIT and
          finish()["status"] == OK, (r, left))

print(f"-- {time.time() - T0:.0f} s\n" + (f"{len(FAILS)} FAIL" if FAILS else "all pass"))
sys.exit(1 if FAILS else 0)
