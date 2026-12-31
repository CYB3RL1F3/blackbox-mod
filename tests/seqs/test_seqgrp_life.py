"""CYBER2.10, .seqgrp files (seqgrp.c): a grid that waits for the bar: sequences stopped, muted, stopped meanwhile, edited;
UNDO before, at and after the bar. The whole firmware runs (sgrig.py), 240 BPM.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from sgrig import *  # noqa: F403

u = Grid()
if not u.live or "sg_wrap" not in u.S:
    check("seqgrp.c is in this build", False)
    end()
XML = project(u.base, WAS, 240)
u.load(XML)
CELLS0 = u.whole()
POOLS0 = u.pools()
BARE = tuple(n - sum(len(x[1]) for c in CELLS0.values() for x in c) for n in POOLS0)      # (the notes of nobody's sequence)


def want():
    assert u.grp_load(FILE) == WAIT and u.finish()["status"] == OK
    return u.whole(), u.pools()


CELLS1, POOLS1 = forked(want)
turns, ons, quiet, begin, done = u.turns, u.ons, u.quiet, u.begin, u.finish


@scene("states")
def _():
    at = begin()
    w = u.waits()
    here = {rc: u.cell(rc) for rc in RCS}
    check("stopped and muted ones change at once, the cells with them; the ones that sound wait", sorted(w) == sorted(rc for rc in RUN if rc != M)
          and all(here[rc] == (CELLS0 if rc in w else CELLS1)[rc] for rc in RCS), (w, [rc for rc in RCS if here[rc] != (CELLS0 if rc in w else CELLS1)[rc]]))
    check("... a .seq, a .seqgrp more: refused; the grid's save too", (u.seq_load(S, doc(KEYS)), u.grp_load(FILE)) == (BUSY, BUSY) and u.grp_save()[0] == BUSY)
    st, txt = u.seq_save(R)
    check("... one sequence is saved as it is", st == OK and b'name1="16706"' in txt)
    u.param(M, 0x64, 0)                                   # heard again, before the bar: the new one, somewhere in its loop
    r = done()
    check("the rest at the bar", r["status"] == OK and at <= u.now() < at + 128 * 60, (r, at, u.now()))
    ok, got = quiet(CELLS1, 1)
    check("the cells are the file's, the engine's side the cells'", ok, got)
    u.step(380)
    check("each keeps its playing state", [rc for rc in RCS if u.r8(u.seq[rc] + 0x30)] == sorted(RUN) and not ons(S) and not ons((2, 3)))
    n = {rc: turns(rc) for rc in RUN}
    check("all start again on the bar's sample, the one that had changed before too", all(at in t for t in n.values()), {k: [x - at for x in v] for k, v in n.items()})
    first = {rc: [l[1] - at for l in ons(rc, at)][:1] for rc in (R, M)}
    check("... with their first step's note", first == {R: [0], M: [0]}, first)


@scene("undo")
def _():
    u.play(RUN)
    t0 = turns(R)[0]
    u.step(40)

    def old():
        u.step(760)
        return u.log
    olog = forked(old)
    u.grp_load(FILE)
    done()
    u.step(60)
    n = u.pools()
    check("after it, the old grid is kept in the engine for UNDO, nowhere else", n == (POOLS1[0], POOLS1[1]) and u.r32(UNDO + 0x20) == 0x5E910003, (n, POOLS1))
    u.grid_button(R, "UNDO")
    check("the grid's UNDO button: the old grid waits", u.sg() == 2 and sorted(u.waits()) == sorted(RUN), (u.sg(), u.waits()))
    at = t0 + 2 * BEATS4
    u.until(lambda: u.sg() != 2)
    ok, got = quiet(CELLS0)
    check("... at the next bar everything is back: notes, settings, names, CC records; the pools too", ok and u.pools() == POOLS0 and at in turns(R)
          and u.now() < at + 60 * 128, (got, u.pools(), POOLS0, at, u.now(), turns(R)))
    u.step(300)
    bad = []
    for rc in (R, M, (1, 0), (1, 1)):
        a, b = rel(u.log, rc, at, at + 280 * 128), rel(olog, rc, t0, t0 + 280 * 128)
        if not alike(a, b, 128) or len(b) < 8:
            bad.append((rc, len(a), len(b), diff(a, b)))
    check("... and plays from its beginning, note for note", not bad, bad)
    check("UNDO again: stock's", u.gui("sg_undo") == 0 and u.r32(UNDO + 0x20) != 0x5E910003)


@scene("back")
def _():
    u.play(RUN)
    u.param(M, 0x64, 1)
    u.step(40)

    def old():
        u.step(500)
        return u.log
    olog = forked(old)
    u.grp_load(FILE)
    u.begun()
    u.step(9)
    u.grid_button(R, "UNDO")
    r = done(60)
    check("UNDO while it waits: taken back at once, not an error", r["status"] == OK and not u.waits(), r)
    u.until(lambda: u.sg() == 0, 40)
    ok, got = quiet(CELLS0)
    check("... all cells are the old ones", ok and u.pools() == POOLS0, got)
    u.step(400)
    t = min(u.log[-1][1], olog[-1][1]) - 512
    a, b = ([l for l in q if l[2] != M and l[0] != "turn" and l[1] < t] for q in (u.log, olog))
    check(f"... those that sounded never noticed, event for event ({len(b)})", a == b and len(b) > 60, diff(a, b))
    u.param(M, 0x64, 0)
    u.step(200)
    check("... UNDO then is stock's; the muted one plays its old notes", u.gui("sg_undo") == 0 and {l[5] for l in ons(M)} <= {0x104 + i for i in range(4)} and len(ons(M)) > 4)
    # in the block of the exchange, before a frame has seen it
    u.log.clear()
    u.grp_load(FILE)
    u.begun()
    while not [l for l in u.log if l[0] == "rel"]:
        assert u.s.audio_block()
        assert u.s.disk_step()
        if u.s.blocks % 4 == 0 and not [l for l in u.log if l[0] == "rel"]:
            assert u.s.gui_frame()
    check("(one block before)", u.sg() == 2 and not u.waits())
    t = u.now()
    r = u.gui("sg_undo")
    res = done()
    u.until(lambda: u.sg() == 0, 900)
    ok, got = quiet(CELLS0)
    check("UNDO in the moment it lands: the load is done, and the old grid comes back at the bar after", r == 1 and res["status"] == OK and ok
          and u.now() - t > BEATS4 - 200, (r, res, got, u.now() - t))


@scene("stop")
def _():
    begin()
    u.step(10)
    u.param(R, 0xBE, 0)                                   # one of them is stopped: it does on its next quarter
    u.until(lambda: not u.r8(u.seq[R] + 0x30), 100)
    u.step(8)
    check("one stopped while it waits: changed, the others still wait", R not in u.waits() and (1, 0) in u.waits() and u.cell(R) == CELLS1[R]
          and u.cell((1, 0)) == CELLS0[(1, 0)])
    u.param((1, 0), 0x64, 1)
    u.step(8)
    check("... one muted: the same", (1, 0) not in u.waits() and u.cell((1, 0)) == CELLS1[(1, 0)] and (1, 1) in u.waits())
    u.play([], False)
    r = done(40)
    ok, got = quiet(CELLS1, 1)
    check("everything stopped: all in place at once", r["status"] == OK and ok, (r, got))
    u.param((1, 0), 0x64, 0)
    u.param(M, 0x64, 0)
    u.log.clear()
    u.play(RUN)
    u.step(200)
    check("... and PLAY starts the new grid", len(ons(R)) > 5 and {l[5] for l in ons(M)} & {0x108 + i for i in range(8)}, (len(ons(R)), {l[5] for l in ons(M)}))
    u.play([], False)
    r = u.gui("sg_undo")
    u.until(lambda: u.sg() == 0, 40)
    ok, got = quiet(CELLS0)
    check("UNDO with everything stopped: at once", r == 1 and ok, got)
    u.log.clear()
    u.play(RUN)
    u.step(20)
    u.grp_load(FILE)
    u.begun()
    u.param((1, 1), 0xBE, 0)                              # this one's Quant is a bar: it stops where the grid changes
    r = done()
    ok, got = quiet(CELLS1, 1)
    u.step(200)
    check("one that is to stop on the very bar: stopped, changed like the others, silent", r["status"] == OK and ok and not u.r8(u.seq[(1, 1)] + 0x30)
          and u.now() > turns(R)[-1] and not ons((1, 1), u.now() - 190 * 128), (r, got, u.r8(u.seq[(1, 1)] + 0x30)))


@scene("edits")
def _():
    n = [0]

    def edit(rc):
        """a note added as the roll does it: the cell, its number, the engine"""
        n[0] += 1
        lst = u.store(rc) + 0x18
        u.uc.mem_write(SCR + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0x100 | n[0] % 16, 960 * (n[0] % 4) + n[0], 960, 0, 0, 77, 0))
        u.gui(0x08063B38, lst, SCR + 0x640)
        u.gui(0x08063C58, lst, APP + 0xE808, 0)
        for ev in u.notes(lst, True):
            if struct.unpack_from("<H", ev, 18)[0] == 77 and struct.unpack_from("<I", ev, 4)[0] % 960 == n[0]:
                u.uc.mem_write(SCR + 0x640, ev)
                u.gui(0x0804C798, ENGINE, 0x10000 | rc[0] << 8 | rc[1], SCR + 0x640, 0, 0)
        return n[0]
    mine = lambda x: sorted(struct.unpack_from("<I", y, 4)[0] % 960 for y in x[0][1] if struct.unpack_from("<H", y, 14)[0] == 77)  # noqa: E731
    at = begin(200)
    first = None
    for i in range(400):
        assert u.s.audio_block()
        assert u.s.disk_step()
        landed = u.now() > at
        if i % 4 == 0 or landed and first is None:
            edit(R)                                       # an edit in every GUI frame, the one of the exchange too
        if i % 4 == 0:
            assert u.s.gui_frame()
            if first is None and u.cell(R)[0][0].get(0xB7, 0):
                assert landed
                first = n[0]
                check("(two edits between the exchange and the frame that shows it)", 1 <= n[0] - (i // 4) <= 4, (n[0], i))
        if first and i % 4 == 3 and u.sg() == 1:
            break
    app = u.cell(R)
    check(f"an edit in every frame: up to {first} the old grid's, from then on the new one's, none lost", mine(app) == list(range(first + 1, n[0] + 1)),
          (first, n[0], mine(app)))
    check("... the engine plays what the cells show", not u.agree(), u.agree()[:3])
    r = u.gui("sg_undo")
    u.until(lambda: u.sg() == 0, 900)
    check("... UNDO has the old grid's, all of them", r == 1 and mine(u.cell(R)) == list(range(1, first + 1)) and not u.agree(),
          (r, first, mine(u.cell(R)), u.agree()[:2]))
    u.grp_load(FILE)
    u.finish()
    u.play([], False)
    k = edit(S)
    u.gui(0x08098254, APP, u.text(0x700, "") and (u.uc.mem_write(SCR + 0x700, struct.pack("<IHH", 0x080EAF38, 0x133, 0)), SCR + 0x700)[1])
    u.step(12)
    check("another step for UNDO (a paste, a clear): the old grid goes, UNDO is stock's", u.sg() == 0 and u.gui("sg_undo") == 0 and mine(u.cell(S)) == [k]
          and not u.agree(), (u.sg(), u.agree()[:2]))


@scene("screen")
def _():
    u.screens()

    def fresh():
        u.show(2)
        u.show(0x2C)
        u.step(8, 1)
        return u.frame()
    old = fresh()
    u.grp_load(FILE)
    u.finish()
    u.step(24)
    got = u.frame()
    want = fresh()
    d = [i for i in range(320 * 240) if got[i] != want[i]]
    check("the Sequence Grid shown while a file lands: its names, colours and dots, as if just opened on the new one", not d and got != old,
          (len(d), [(i % 320, i // 320) for i in d[:5]]))


end()
