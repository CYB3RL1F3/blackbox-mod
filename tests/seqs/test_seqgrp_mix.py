"""CYBER2.10, .seqgrp files (seqgrp.c): a grid that waits for the bar beside a .seq, a .clip, pattern changes, the clipboard, a
project load, a New project; and a random mixture of it all. The whole firmware runs (sgrig.py), 240 BPM.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random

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


@scene("others")
def _():
    # a pattern change on the bar itself, a clipboard, a .seq before and after
    r = u.seq_load(S, doc(SEQS["mod"]))
    b = u.grp_load(FILE)
    u.finish()
    check("a .seq on its way: refused until it has landed", r == WAIT and b == BUSY and u.grp_load(None) == WAIT and u.finish()["status"] == OK)
    ok, got = quiet(CELLS1, 1)
    check("... then loaded", ok, got)
    r = u.seq_load(S, doc(SEQS["mod"])), u.finish()["status"]
    check("a .seq after it: UNDO is that one's; the grid's old one has gone", r == (WAIT, OK) and u.sg() == 0 and u.gui("sg_undo") == 0 and u.gui("sf_undo") == 1)
    u.until(lambda: u.state() == 0, 60)
    ok, got = quiet(CELLS1)
    check("... and gives back the grid that was loaded", ok, got)
    u.seq_load(S, doc(SEQS["mod"]))
    u.finish()
    u.grp_load(FILE)
    u.finish()
    u.gui("sg_undo")
    u.until(lambda: u.sg() == 0, 40)
    got = u.cell(S), u.sg()
    r = u.gui("sg_undo"), u.gui("sf_undo")
    u.until(lambda: u.state() == 0, 60)
    ok = quiet(CELLS1)
    check("a grid over a .seq: UNDO, then UNDO again, take back one, then the other", got[1] == 0 and got[0] != CELLS1[S] and r == (0, 1) and ok[0], (got[1], r, ok[1]))


@scene("mode")
def _():
    # KEYS -> PADS clears a sequence, back to KEYS gives its notes back (seqmode.c): not those of the grid before
    X, count = (3, 3), lambda: [len(x[1]) for x in u.cell((3, 3))]

    def mode(v):
        u.uc.mem_write(SCR + 0x700, struct.pack("<IHH", 0x080EAF38, 0x100 | X[0] << 4 | X[1], 0))
        u.gui(0x0809FA50, APP, SCR + 0x700, 0xB7, v, 0)
        u.step(8)

    def one(new, plays):
        u.load(project(u.base, {R: SEQS["one"], X: SEQS["keys"]}, 240))
        if plays:
            u.play([R, X])
            u.step(40)
        a = count()
        mode(0)
        b = count()
        if new:
            r = u.grp_load(grid_doc({R: SEQS["pads"]})), u.finish()["status"]
            u.step(20)
        else:
            r = WAIT, OK
        mode(1)
        return r == (WAIT, OK), sum(a) > 0, sum(b), count() == a, sum(count()), len(u.agree())

    for plays in (False, True):
        r = forked(one, False, plays)
        check(f"a mode switched there and back, no load between, {'playing' if plays else 'stopped'}: its notes are back", r[:4] == (True, True, 0, True) and not r[5], r)
        r = forked(one, True, plays)
        check("... a grid loaded between: none of the old grid's notes", r[:3] == (True, True, 0) and r[4:] == (0, 0), r)


@scene("clear")
def _():
    # the grid's CLR (an UNDO step of the old grid) while the new one waits
    at = begin()
    u.grid_button(R, "CLR")
    gone = u.cell(R)
    r = done()
    ok, got = quiet(CELLS1, 1)
    check("CLR on a sequence while the grid waits: the new grid comes whole", not any(x[1] for x in gone) and r["status"] == OK and ok and at in turns(R), (r, got))
    r = u.gui("sg_undo")
    u.until(lambda: u.sg() == 0, 900)
    old = u.whole()
    check("... UNDO: the old grid as it was then, that one cleared", r == 1 and old == {**CELLS0, R: gone} and not u.agree(), (r, u.agree()[:2]))
    r = u.gui("sg_undo"), u.sg()
    check("... UNDO again: nothing more (what it held was the grid's before)", r == (1, 0) and u.whole() == old, r)


@scene("change")
def _():
    at = begin()
    u.param(R, 0xC0, 1)                                   # its loop is 1/4 bar: the change comes before the bar, or on it
    u.step((at - u.now()) // 128 - 20)
    u.param(R, 0xC0, 0)
    u.param((1, 1), 0xC0, 2)
    r = done()
    ok, got = quiet(CELLS1, 1)
    check("pattern changes due on the bar's own sample: the new grid, its own patterns", r["status"] == OK and ok and at in turns(R)
          and [u.engine(rc)[1]["pat"] for rc in (R, (1, 1), (2, 2))] == [0, 0, 2], (r, got, [u.engine(rc)[1]["pat"] for rc in (R, (1, 1), (2, 2))]))
    u.step(100)
    check("... every pattern as the cells say later on", quiet(CELLS1, 1)[0], quiet(CELLS1, 1)[1])


@scene("clip")
def _():
    # the bar's word is shared with the .clip that waits (saveload.h SL_BEATS4)
    at = begin()
    bars = u.sl() + 0x718
    u.uc.mem_write(bars, struct.pack("<I", u.r32(bars) | 1 << 5))
    u.step(4)
    check("a pad's note waits for the same bar: both stay", u.r32(bars) == 0x80000020, hex(u.r32(bars)))
    done()
    u.step(2)
    check("... both have gone at the bar", u.r32(bars) == 0 and at in turns(R), hex(u.r32(bars)))


@scene("clock")
def _():
    """the unit follows a MIDI clock whose tempo moves and jitters: a bar whose sample jumps over a block's start is not missed"""
    mgr, rnd, due, t = 0x24002E88, random.Random(1), [0.0], [0]
    u.e.stubs.pop(TRANSPORT_STOP, None)
    u.uc.ctl_flush_tb()
    for rc in RUN:
        u.gui(0x08093ECC, u.store(rc), 0xBE, 1)
        u.param(rc, 0xBE, 1)

    def midi(b):
        h = u.r32(mgr + 0x204)
        u.uc.mem_write(mgr + (h & 0x1FF), bytes([b]))
        u.e.w32(mgr + 0x204, h + 1)

    def step(n, bpm):
        for _ in range(n):
            while t[0] >= due[0]:
                midi(0xF8)
                due[0] += 60 * 48000 / bpm / 24 + rnd.uniform(-60, 60)
            u.step()
            t[0] += 128
    step(60, 200)
    midi(0xFA)
    step(320 + rnd.randrange(300), 200)
    out = []
    for f in (FILE, grid_doc(WAS), FILE):
        u.log.clear()
        assert u.grp_load(f) == WAIT
        n, r, bpm = 0, None, rnd.choice((170, 230, 200))
        while not r and n < 1500:
            step(1, bpm)
            n += 1
            r = u.result()
        step(8, bpm)
        at = max(turns(R))
        out.append((r["status"], n * 128 / (240 * 48000 / bpm) < 1.2, all(at in turns(rc) for rc in RUN)))
    check("slave of a MIDI clock whose tempo moves: three grids, each at the next bar, all on one sample", out == [(OK, True, True)] * 3 and not u.agree(),
          (out, u.agree()[:2]))


@scene("project")
def _():
    begin()
    u.step(6)
    u.s.request_load(XML)
    k = u.until(lambda: u.sg() == 0, 60)
    r = u.finish(60)
    check("a project load while it waits: taken back at once, said", r["status"] == BUSY and k < 40, (r, k))
    u.e.stubs.pop(TRANSPORT_STOP, None)
    u.uc.ctl_flush_tb()
    u.step(150, 1)
    ok, got = quiet(CELLS0)
    check("... the project is loaded as if nothing had waited; UNDO has nothing of it", ok and u.pools() == POOLS0 and u.gui("sg_undo") == 0, got)


def new(waits):
    begin()
    u.step(6)
    if not waits:
        done()
        assert u.sg() == 1
    for rc in u.seq:
        for l in range(4):
            u.gui(0x08063CC0, u.store(rc, l) + 0x18)
    u.gui(0x0809CB4C, APP)
    r = u.finish(200) if waits else dict(status=BUSY)
    u.step(60)
    a, e, p = u.whole(), u.agree(), u.pools()
    notes = [rc for rc in RCS if any(x[4] for x in u.engine(rc)[0])]
    check(f"a New project while {'it waits' if waits else 'UNDO keeps the old grid'}: empty, in the cells and in the engine", r["status"] == BUSY and not any(x[1] for c in a.values() for x in c)
          and not notes and not e and u.sg() == 0 and p == BARE, (r, notes, e, u.sg(), p))


@scene("new")
def _():
    for waits in (True, False):
        FAILS.extend(forked(run, lambda: new(waits)))


@scene("random")
def _():
    files = [FILE, grid_doc({R: SEQS["one"], (1, 1): SEQS["keys"], (3, 1): LONG}), grid_doc(WAS)]
    for seed in (1, 2):
        def go():
            rnd = random.Random(seed)
            u.play(RUN)
            count, log, on, mute = 0, [], set(RUN), set()
            for i in range(700):
                if rnd.random() < 0.1:
                    k = rnd.choice(("load", "load", "load", "undo", "undo", "pattern", "play", "mute", "edit", "edit", "seq", "len", "stop"))
                    rc = rnd.choice(RUN + [S])
                    log.append((i, k))
                    if k == "load":
                        count += u.grp_load(rnd.choice(files)) == WAIT
                    elif k == "undo":
                        u.gui("sg_undo") or u.gui("sf_undo")
                    elif k == "seq":
                        u.seq_load(rc, doc(SEQS[rnd.choice(("pads", "keys", "mod", "layer2"))]))
                    elif k == "pattern":
                        u.param(rc, 0xC0, rnd.randrange(4))
                    elif k == "play":
                        on ^= {rc}
                        u.param(rc, 0xBE, int(rc in on))
                    elif k == "mute":
                        mute ^= {rc}
                        u.param(rc, 0x64, int(rc in mute))
                    elif k == "stop":
                        u.play([], False)
                        u.step(rnd.randrange(8))
                        u.play(sorted(on))
                    elif k == "len":
                        u.uc.mem_write(SCR + 0x700, struct.pack("<IHH", 0x080EAF38, 0x100 | rc[0] << 4 | rc[1], 0))
                        u.gui(0x0809FA50, APP, SCR + 0x700, 0x86, rnd.randrange(1, 20), rnd.randrange(4))
                    else:
                        l = rnd.randrange(4)
                        lst = u.store(rc, l) + 0x18
                        u.uc.mem_write(SCR + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0x100 | rnd.randrange(16), rnd.randrange(4000), 900, 0, 0, 80, 0))
                        u.gui(0x08063B38, lst, SCR + 0x640)
                        u.gui(0x08063C58, lst, APP + 0xE808, 0)
                        u.uc.mem_write(SCR + 0x640, max(u.notes(lst, True), key=lambda e: struct.unpack_from("<I", e, 12)[0]))
                        u.gui(0x0804C798, ENGINE, 0x10000 | rc[0] << 8 | rc[1], SCR + 0x640, 0, l)
                u.step()
                u.result()
            u.play([], False)
            for _ in range(80):
                u.step()
                u.result()
            a = u.agree()
            pat = [rc for rc in RCS if u.engine(rc)[1]["pat"] != u.cell(rc)[0][0].get(0xC0, 0) and not u.engine(rc)[1]["next"]]
            check(f"mixture {seed}: {count} grids loaded among {len(log)} acts: the engine holds what the cells show, nothing is left under way",
                  not a and u.sg() < 2 and u.state() == 0 and count >= 3 and not pat, (a[:3], u.sg(), u.state(), count, pat, log[-12:]))
        FAILS.extend(forked(run, go))


end()
