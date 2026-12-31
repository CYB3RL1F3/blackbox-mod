"""What the Sequence Grid can hold, its files take (seqfile.c sound, sf_settings): every position of every setting of a sequence, as
stock's own table of settings gives them, saved as a .seqgrp and loaded back. The whole firmware (sgrig.py); what is right is what
stock's own project load makes of the same sequences, in the cells and in the engine.
- a grid with one sequence on Quant 1/64, the last of its 13 positions, and a MOD sequence of 24 steps, as the unit wrote one: loaded
  (up to 2.9 "Not a valid .seq": the loader knew 12);
- all positions, sixteen sequences a grid; each file saved again is the same, byte for byte, but for which sequences play; the ends as a .seq too;
- a pad's Output, the one setting a .clip and a .clipgrp are refused for: all of stock's positions are taken."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import pickle
import re

from sgrig import *  # noqa: F403

u = Grid()
if not u.live or "sg_read" not in u.S:
    check("seqgrp.c is in this build", False)
    end()
TABLE = u.r32(0x2401F4FC)                                  # stock's settings, 0x1c bytes each: id, kind, name, list, its length, lowest, highest
row = lambda i: struct.unpack("<IIIIiiI", u.uc.mem_read(TABLE + 0x1C * i, 0x1C))  # noqa: E731
many = lambda i: row(i)[3]  # noqa: E731
top = lambda i: row(i)[5]  # noqa: E731
check("stock's table: Quant 13, Step Len 15, MIDI Out 17, channel 16 positions; Count 1 to 256, Play Pad to 15, Layer to 4",
      (many(0x46), many(0x85), many(0x6B), many(0x7A), row(0x86)[4:6], top(0xB9), top(0xC0)) == (13, 15, 17, 16, (1, 256), 15, 4),
      (many(0x46), many(0x85), many(0x6B), many(0x7A), row(0x86)[4:6], top(0xB9), top(0xC0)))
TUNE = [note(k, chan=0x100 + k % 4, ln=1 + k % 2) for k in range(0, 14, 3)]
KEYS_ = [note(k, pitch=40 + k) for k in range(0, 14, 3)]
one = lambda p, ev=TUNE: [lay(p, ev), lay({"dispmode": p.get("dispmode", 0)}, [note(2, pitch=61)])]  # noqa: E731
ALL = ([one({"quantsizeseq": v}) for v in range(many(0x46))] + [one({"quantsizeseq": v, "dispmode": 1 + v % 2, "midiseqcellchan": v}, KEYS_) for v in range(many(0x46))]
       + [[lay({"notesteplen": v}, TUNE), lay({"notesteplen": many(0x85) - 1 - v})] for v in range(many(0x85))]
       + [[lay({"notestepcount": v}, TUNE), lay({"notestepcount": 257 - v})] for v in (1, 2, 3, 24, 255, 256)]
       + [one({"dispmode": v}, KEYS_) for v in range(4)] + [one({"dispmode": 1, "seqpadmapdest": v}, KEYS_) for v in range(top(0xB9) + 1)]
       + [one({"activeseqlayer": v}) for v in range(top(0xC0) + 1)] + [one({"midioutchan": v}) for v in range(many(0x6B))]
       + [one({"dispmode": 2, "midiseqcellchan": v}, KEYS_) for v in range(many(0x7A))] + [one({"dutycyc": v, "seqstepmode": v & 1}) for v in (0, 1, 999)]
       + [one({"euclid": v, "color": v % 16, "name1": 0x7FFFFFFF}) for v in (0, 1, 0x7FFFFFFF)])
MINE = {(0, 0): [lay({"seqplayenable": 1}, [note(4, chan=256), note(12, chan=256)])],
        (1, 1): [lay({"notestepcount": 24, "quantsizeseq": 12, "dispmode": 3, "seqplayenable": 1}, [note(k, pitch=v) for k, v in ((3, 91), (4, 107), (8, 77), (22, 85), (28, 5), (29, 1))])]}
GRIDS = [None] + [{RCS[i]: x for i, x in enumerate(ALL[k:k + 16])} for k in range(0, len(ALL), 16)]


def side(rc):
    """the engine's side of a sequence that does not run (test_seqgrp.py)"""
    e, g = u.engine(rc)
    return e[:4], {**g, 0x5F: 0, "next": 0, "pat": (g["next"] - u.seq[rc] - 0x320) / 0x48 if g["next"] else g["pat"]}


def state():
    return u.whole(), {rc: side(rc) for rc in RCS}


def same(f):
    """a file without which sequences play: a load leaves that to the grid it goes to (test_seqgrp_play.py)"""
    return re.sub(rb'seqplayenable="[01]"', b"", f)


def soon(ask, said=lambda r: r):
    """asked for again while it answers BUSY: what the grid's file took goes back a moment after its end"""
    for _ in range(40):
        r = ask()
        if STAT[said(r)] != "BUSY":
            break
        u.step(20)
    return r


def trip(grid, seqs=()):
    """the grid from a project -> its file; then from the file, over another project -> what differs"""
    def there():
        u.load(project(u.base, grid, 240))
        want, g, files = state(), u.grp_save(), {}
        for rc in seqs:
            r, files[rc] = soon(lambda: u.seq_save(rc), lambda r: r[0])  # noqa: B023
            assert r == OK and files[rc], (rc, STAT[r])
        return want, g, files

    def back(want, f, files):
        u.load(project(u.base, {(2, 1): OLD, (3, 3): OTHER}, 240))
        r = u.grp_load(f)
        r = u.finish()["status"] if r == WAIT else r
        if r != OK:
            return STAT[r]
        got, bad = state(), []
        for rc in RCS:
            bad += [(rc, k, diff(got[k][rc], want[k][rc])) for k in (0, 1) if got[k][rc] != want[k][rc]]
        if same(u.grp_save()[1]) != same(f):
            bad.append("saved again: another file")
        for rc, x in files.items():
            r = soon(lambda: u.seq_load((3, 3), x))  # noqa: B023
            r = u.finish()["status"] if r == WAIT else r
            c, w = u.cell((3, 3)), want[0][rc]
            if r != OK or c != w or side((3, 3)) != want[1][rc]:
                bad.append((rc, ".seq", STAT[r]))
        return bad + u.agree()
    want, (st, f), files = forked(there)
    return forked(back, want, f, files) if st == OK else STAT[st]


LAST = (("quantsizeseq", 12), ("activeseqlayer", 4), ("midioutchan", 16), ("notestepcount", 256), ("notesteplen", 14))
jobs = [(MINE, [(1, 1)])] + [(g, [rc for rc in g if any(g[rc][0][0][n] == v for n, v in LAST)]) for g in GRIDS[1:]]
got = []
for k in range(0, len(jobs), 4):                           # (each trip in processes of its own, four at a time)
    now = []
    for j in jobs[k:k + 4]:
        rd, wr = os.pipe()
        pid = os.fork()
        if not pid:
            with os.fdopen(wr, "wb") as o:
                try:
                    o.write(pickle.dumps(trip(*j)))
                except BaseException as x:  # noqa: BLE001
                    o.write(pickle.dumps(["DIED", repr(x)[:500]]))
            os._exit(0)
        os.close(wr)
        now.append((pid, rd))
    for pid, rd in now:
        with os.fdopen(rd, "rb") as f:
            got.append(pickle.loads(f.read()))
        os.waitpid(pid, 0)
check("a grid with a sequence on Quant 1/64 and MOD, playing ones: the file it makes loads, all as it was, in the engine too", got[0] == [], got[0])
check(f"every position of a sequence's settings, {len(ALL)} sequences: saved and loaded, the project's own load, in the cells and in the engine",
      not any(got[1:]), str({k: v for k, v in enumerate(got[1:]) if v})[:900])
n = many(0x95)
check("a pad's Output has the 9 positions a .clip and a .clipgrp take", n == 9, n)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
end()
