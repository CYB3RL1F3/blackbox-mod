"""UNDO on the Pads page (saveload.c sl_undo, keep_old; clipgrp.c): what the last .clipgrp or .clip load replaced comes back.
The whole firmware (undorig.py), a project with a pad of every kind, 14 LIVE REC takes, zones and sends; nothing plays.

  page     a .clipgrp of another project's 16 pads over it, UNDO: every pad's kind, settings, MOD slots, WAV, slices, sends, the
           zones and the takes as they were, and the project saves to the same bytes; UNDO again: nothing; once more: the
           memory stays where it was
  single   a .clip over a pad of each kind and over an empty one, UNDO: that pad as it was, the same bytes, and only that pad changed
           on the way; a .clip after a .clipgrp: UNDO takes back the .clip alone (one level); edits made since go with it
  ends     a broken file after a good load: refused, the UNDO there still and right; a WAV gone from the card: SL_SOME, its name, the
           rest back; another project, New: nothing to undo
  full     a card that takes no more: a .clipgrp over pads that are not all empty stops (SL_E_NOUNDO, why), the grid, the takes' memory and
           the UNDO before it as they were; sl_load_over: it goes in, no UNDO; over 16 empty pads: it goes in at once; a .clip: it goes
           in, sl_res.undo = 2
  under    UNDO while a load or another UNDO runs: SL_E_BUSY, and what runs ends as it would; a project load that lands on an UNDO: the
           project's own pads, nothing of UNDO's, nothing left waiting
  other    the other pads' mutes under the UNDO of one pad's .clip; a .clipgrp refused at its start (a pad records), the UNDO before it
Here: page; test_undopads2.py: single; test_undopads3.py: ends; test_undopads4.py: full; test_undopads5.py: under; test_undopads6.py: other.
Not here: the button and the words (test_undoui.py), the sound (test_undopads_snd.py), stock's own FatFs (test_undopads_card.py),
the time the card itself takes.
Written to catch: the mask left out (single: 16 pads go back), the file of a load that failed kept as the UNDO (ends), a second UNDO
that brings the load back (page), another project's pads coming back (ends), a page put in without the question, or its texts kept (full).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import undorig as R
from undorig import *   # noqa: F401,F403
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R1, UC_ARM_REG_R2
import cliprig as K
import clipgrprig as G

R.need("test_undopads.py")
picked = sys.argv[1:] or ["page"]                         # noqa: F405  (scenes)
PAGE, CLIPS = K.forked(lambda: (R.page_of(R.X), {rc: K.save(rc, "c")[1] for rc in (PADS if "single" in picked else [(0, 0)])}))   # noqa: F405
lanes = lambda: sum(1 for v in K.lane_states() if v)   # noqa: E731


def sc_page():
    R.into(R.Y)
    g0, p0, l0 = G.grid(), G.psave(), lanes()
    said, g1 = R.page(PAGE), G.grid()
    l1, mid = lanes(), R.differ(g0, g1)
    offered = R.there()
    u, g2, p2 = R.undo(), G.grid(), G.psave()
    out = [("page: a .clipgrp over 11 pads of every kind and their takes: they are another project's", said == "OK" and len(R.pads(mid)) >= 11
            and "zones" in mid and l1 != l0 and offered == 1, (said, mid, l0, l1, offered)),
           (f"page: UNDO: the 16 pads, their zones, sends and {l0} takes as they were", u == "OK" and not R.differ(g0, g2) and lanes() == l0 == 14,
            (u, R.differ(g0, g2), lanes())),
           (f"page: ... and the project saves to the same {len(p0):,} bytes", p2 == p0, len(p2))]
    again, there = R.press(), R.there()
    step(5)                                               # noqa: F405
    out.append(("page: UNDO again: nothing, nothing to undo", again == "OK" and there == 0 and not R.differ(g0, G.grid()), (again, there)))
    m0 = K.mem()
    a = R.page(PAGE), R.undo(), K.mem()
    out.append(("page: once more: the same, the memory where it was", a == ("OK", "OK", m0) and not R.differ(g0, G.grid()), (a, m0)))
    out.append(("page: the file of 16 such pads is under 40 KB", R.WROTE and all(k < 40_000 for _, k in R.WROTE), R.WROTE))
    return out + [("page: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


def sc_single():
    R.into(R.Y)
    out, src = [], list(CLIPS)
    first = {}                                            # a pad of each kind, two empty ones
    for rc in ALLP:                                       # noqa: F405
        first.setdefault(PADS.get(rc, "empty"), rc)       # noqa: F405
    g0, p0, bad = G.grid(), G.psave(), []
    for i, (kind, rc) in enumerate({**first, "the last pad": (3, 3)}.items()):
        a = next(c for c in src[i:] + src if PADS[c] != kind)   # noqa: F405
        st = K.load_clip(rc, CLIPS[a])["status"]
        step(5)                                           # noqa: F405
        d = R.differ(g0, G.grid())
        said = R.undo()
        back = R.differ(g0, G.grid())
        if (st, said) != (OK, "OK") or R.pads(d) != [rc] or back or R.there():   # noqa: F405
            bad.append((kind, rc, PADS[a], G.STAT[st], d, said, back))   # noqa: F405
    out.append((f"single: a .clip over a pad of each kind ({', '.join(first)}), UNDO: that pad alone went, and is back", not bad and len(first) >= 8, bad))
    out.append(("single: ... after all of them the project saves to the same bytes", G.psave() == p0))
    st = R.page(PAGE)
    g1, rc = G.grid(), (1, 0)
    K.load_clip(rc, CLIPS[(0, 0)])
    step(5)                                               # noqa: F405
    G.set_sends(rc, 777, 111)                             # (an edit since: it goes with what it was made on)
    G.set_sends((0, 0), 222, 333)                         # (... and on a pad UNDO does not touch: it stays)
    said, d = R.undo(), None
    d = R.differ(g1, G.grid())
    out.append(("single: a .clip after a .clipgrp: UNDO takes back the .clip alone, with the edits made on it; another pad's stay", (st, said) == ("OK", "OK")
                and d == [((0, 0), "sends")] and G.sends((0, 0)) == (222, 333) and R.there() == 0, (st, said, d, R.there())))
    out.append(("single: UNDO's file has two names in turn: the one in use is not the one written", {n for n, _ in R.WROTE} == {".undo1.clipgrp", ".undo2.clipgrp"}, R.WROTE))
    return out + [("single: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


def new_project():
    """New, as the PROJECTS screen does it: its list's first place (FUN_0809e218 empties the cells, has the disk task write an empty
    project, FUN_08090fbc, and open it), in the GUI task's own frame, which waits for the audio task to take what it is sent; the
    empty file is put on the card here"""
    def take():
        if e.r16(e.arg(1)) == 0x7E00:                     # noqa: F405
            uc.reg_write(UC_ARM_REG_R1, 0), uc.reg_write(UC_ARM_REG_R2, 1)   # noqa: F405
            uc.reg_write(UC_ARM_REG_PC, 0x0809E219)       # noqa: F405
    s.card.files["preset.xml"] = BOOTED if isinstance(BOOTED, bytes) else BOOTED.encode()   # noqa: F405
    uc.mem_write(fwrig.DISK_OBJ + 0x32C, struct.pack("<I", 1))   # noqa: F405  (places in the list)
    n = e.r32(0x240013E4)                                 # noqa: F405  (the app's messages, 0x24000de0: one of them is this one)
    uc.mem_write(0x24000DE0 + (n & 63) * 24, struct.pack("<I20x", 0x7E00))   # noqa: F405
    e.w32(0x240013E4, n + 1)                              # noqa: F405
    e.stubs[0x080A1718] = take                            # noqa: F405
    uc.ctl_flush_tb()                                     # noqa: F405
    step()                                                # noqa: F405
    del e.stubs[0x080A1718]                               # noqa: F405
    uc.ctl_flush_tb()                                     # noqa: F405
    s.settle(30)                                          # noqa: F405


def sc_ends():
    R.into(R.Y)
    g0, out = G.grid(), []
    R.page(PAGE)
    r, had = G.STAT[G.gload(PAGE[:len(PAGE) // 2], "cut.clipgrp")["status"]], R.there()
    step(5)                                               # noqa: F405
    u = R.undo()
    out.append(("ends: a cut .clipgrp after a good one: refused, the UNDO still there and right", (r, had, u) == ("BAD", 1, "OK")
                and not R.differ(g0, G.grid()), (r, had, u, R.differ(g0, G.grid()))))
    R.page(PAGE)
    gone = s.card.files.pop("s.wav")                      # noqa: F405
    assert R.press() == "WAIT"
    r = K.finish(1500)
    step(5)                                               # noqa: F405
    d = R.differ(g0, G.grid())
    out.append(("ends: a WAV gone from the card since: the pads back, said (SL_SOME, its name)", G.STAT[r["status"]] == "SOME" and b"s.wav" in r["name"]
                and not d, (r, d)))
    s.card.files["s.wav"] = gone                          # noqa: F405
    out.append(("ends: another project opened: nothing to undo", R.page(PAGE) == "OK" and R.there() == 1 and (R.into(R.X) or True) and R.there() == 0
                and R.press() == "OK", R.there()))
    R.page(PAGE)
    was = R.there()
    new_project()
    step(3)                                               # noqa: F405
    out.append(("ends: New: nothing to undo", (was, R.there(), R.press()) == (1, 0, "OK"), (was, R.there())))
    return out + [("ends: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


def sc_full():
    other = K.forked(R.page_of, R.Y)
    R.into(R.X, 60)                                       # (PAGE is this grid's)
    g0, out = G.grid(), []
    R.page(other)
    g1, l1, m1, had = G.grid(), lanes(), K.mem(), R.there()
    with R.Full():
        r = G.gload(PAGE)
        step(5)                                           # noqa: F405
    out.append(("full: a .clipgrp with no room for the old pads: it stops and says why, the grid, its takes and the memory as they were",
                (R.STAT[r["status"]], r["more"]) == ("NOUNDO", FULL) and not R.differ(g1, G.grid()) and lanes() == l1 and K.mem() == m1   # noqa: F405
                and not tcall(sym("sl_busy")) and not any(K.waiting(rc) for rc in ALLP), (r, R.differ(g1, G.grid()), lanes(), l1, K.mem(), m1)))   # noqa: F405
    u = R.undo()
    out.append(("full: ... the UNDO before it still there, and right", (had, u) == (1, "OK") and not R.differ(g0, G.grid()), (had, u, R.differ(g0, G.grid()))))
    R.page(other)
    with R.Full():
        r = G.gload(PAGE)["status"], R.over(PAGE)["status"]
        step(5)                                           # noqa: F405
    out.append(("full: ... after the question: it goes in, nothing to undo", [R.STAT[x] for x in r] == ["NOUNDO", "OK"] and R.there() == 0
                and not R.differ(g0, G.grid()), (r, R.there(), R.differ(g0, G.grid()))))
    with R.Full():
        st = K.load_clip((3, 3), CLIPS[(0, 0)])["status"]
        raw = uc.mem_read(K.RES, 8)[3]                    # noqa: F405  (struct sl_res: undo)
        step(5)                                           # noqa: F405
    out.append(("full: a .clip: it goes in, said (undo = 2), nothing to undo", (st, raw, R.there()) == (OK, 2, 0)   # noqa: F405
                and R.pads(R.differ(g0, G.grid())) == [(3, 3)], (st, raw, R.there())))
    load(BOOTED.encode() if isinstance(BOOTED, str) else BOOTED)   # noqa: F405
    s.settle(30)                                          # noqa: F405
    with R.Full():
        st = R.page(PAGE)
    out.append(("full: over 16 empty pads: no question, it goes in", st == "OK" and not R.differ(g0, G.grid()), (st, R.differ(g0, G.grid()))))
    return out + [("full: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


def sc_under():
    R.into(R.Y)
    g0, out, said, r = G.grid(), [], [], None
    assert K.load_start((3, 3), CLIPS[(0, 0)]) == WAIT    # noqa: F405
    while not r and len(said) < 400:                      # UNDO at each step of that load
        said.append(R.press())
        step()                                            # noqa: F405
        r = K.result()
    step(5)                                               # noqa: F405
    d = R.pads(R.differ(g0, G.grid()))
    out.append((f"under: UNDO pressed {len(said)} times while a .clip loads: busy each time; the .clip goes in", set(said) == {"BUSY"} and r["status"] == OK
                and d == [(3, 3)], (set(said), r, d)))
    u = R.undo()
    out.append(("under: ... and then it is the .clip that UNDO takes back", u == "OK" and not R.differ(g0, G.grid()), (u, R.differ(g0, G.grid()))))
    R.page(PAGE)
    said.clear()
    u = R.undo(lambda i: said.append((R.press(), G.STAT[K.load_start((3, 3), CLIPS[(0, 0)])])))
    n = len(said)
    out.append((f"under: UNDO and a load asked {n} times while an UNDO runs: busy; the grid from before", u == "OK" and n > 3
                and set(said) == {("BUSY", "BUSY")} and not R.differ(g0, G.grid()), (u, set(said), R.differ(g0, G.grid()))))
    R.page(PAGE)

    def project_on(at=None):
        """X loaded, `at` steps into an UNDO"""
        if at is not None:
            assert R.press() == "WAIT"
            step(at)                                      # noqa: F405
        load(R.X.encode())                                # noqa: F405
        s.settle(30)                                      # noqa: F405
        r = K.result()
        step(20)                                          # noqa: F405
        return G.grid(), (R.there(), [rc for rc in ALLP if K.waiting(rc)], tcall(sym("sl_busy")), s.b.crashes), r and G.STAT[r["status"]]   # noqa: F405
    ref, bad = K.forked(project_on), []
    for at in (1, n - 3, n - 1):                          # (while its file is read, and in the exchange)
        g, w, r = K.forked(project_on, at)
        d = [x for x in R.differ(ref[0], g) if x[1] != "sends"]
        if d or w != (0, [], 0, []):
            bad.append((at, d[:4], w, r))
    out.append((f"under: a project loaded over an UNDO, at 3 moments of its {n} steps: the project's pads, nothing to undo, nothing waiting, no crash", not bad, bad))
    return out + [("under: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


def mute(rc):
    """the pad's mute, as a touch in Mute mode sends it"""
    at = SCR + 0x6C0                                      # noqa: F405
    uc.mem_write(at, struct.pack("<HHIHHIII", 0x44, 0, K.KEY_TAG, rc[0] << 4 | rc[1], 0, int(K.pad_status(rc)["muted"]), 0, 0))   # noqa: F405
    tcall(0x080A1718, APP, at)                            # noqa: F405
    step(3)                                               # noqa: F405


def sc_other():
    R.into(R.Y)
    K.load_clip((0, 1), CLIPS[(0, 0)])
    step(5)                                               # noqa: F405
    muted = lambda: [rc for rc in ALLP if K.pad_status(rc)["muted"]]   # noqa: E731, F405
    mute((1, 1)), mute((2, 2))
    a, u, b = muted(), R.undo(), muted()
    out = [("other: UNDO of one pad's .clip: two other pads stay muted", (u, a, b) == ("OK", [(1, 1), (2, 2)], [(1, 1), (2, 2)]), (u, a, b))]
    R.into(R.Y)
    g0 = G.grid()
    R.page(PAGE)
    g1, rec = G.grid(), APP + 0x8A88 + 1 * 0x78 + 2 * 0x18 + 9   # noqa: F405  (pad (1,2): it records)
    uc.mem_write(rec, b"\1")                             # noqa: F405
    r = G.STAT[G.gload(PAGE)["status"]]
    uc.mem_write(rec, b"\0")                             # noqa: F405
    step(5)                                               # noqa: F405
    d, u = R.differ(g1, G.grid()), R.undo()
    out.append(("other: a .clipgrp refused while a pad records: nothing changes, and UNDO is still the load's before it", r == "BUSY" and not d
                and u == "OK" and not R.differ(g0, G.grid()), (r, d, u, R.differ(g0, G.grid())[:4])))
    return out + [("other: no crash", not s.b.crashes, s.b.crashes)]   # noqa: F405


for name, f in list(globals().items()):
    if name.startswith("sc_") and name[3:] in picked:
        t = time.time()                                   # noqa: F405
        for c in K.forked(f):
            check(*c)                                     # noqa: F405
        log(f"   {name[3:]}: {time.time() - t:.0f} s")    # noqa: F405
K.finish_file("test_undopads.py")
