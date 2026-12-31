"""Project loads in a row (src/xml/bigproj.c), RAM noise at power-on, three units:
  twenty    big ones read in pieces, small ones read whole and small ones forced into pieces, in turn, no restart. After each the
            same memory is free, nothing is left open (stock's shared FIL is closed), the loader answered, the GUI's word is 0
            and the project is the one asked for (its notes)
  refused   loads that fail at the card, at the project's first read, while it is looked through, between two pieces, at the last:
            the loader answers 0, the memory is all back, the FIL is closed, and the load after them is whole
  lanes     a project with 12 LIVE REC takes that breaks at its last read: the project stock opens after it, in the same command,
            has every take it holds (the engine has 16 lanes: the broken one's go back first)"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import fwrig
from bigrig import Big, cexpr, check, end, lay, project, registry, rich, together
from test_bigproj_notes import events, seqs

FIL = 0x24020084                                           # the FIL stock's project reader and writer share


def notes(u):
    return sum(u.r32(u.store((q // 4, q % 4), l) + 0x1C) for q in range(16) for l in range(4))


def small(u):
    return project(u.base, {(q // 4, q % 4): [lay({}, events(5, q))] for q in range(16)}, 90)


def at(u):
    return u.s.call(u.S["j3_block"])[1] + cexpr("J3_BIGP")


def twenty(u):
    word, free, bad, seen = at(u), u.free(), [], []
    big, few = project(u.base, seqs(2048), 120), small(u)
    for i in range(20):
        kind = "big" if i in (0, 9, 19) else ("small", "forced")[i & 1]
        u.force = 90_000 + 7_000 * i if kind == "forced" else 0
        got = u.open(big if kind == "big" else few, 14)
        seen.append((kind, got[1]))
        now = (got[0], u.free(), u.r32(word), u.r32(FIL) in u.s.card.fil, notes(u), (got[1] > 3) == (kind != "small"))
        if now != ([1], free, 0, False, 2048 if kind == "big" else 80, True):
            bad.append((i, kind, now))
    return free, [n for _, n in seen], bad


def refusing(u):
    """the project's own reads: [their count], [the one that is refused]"""
    f_read, n, stop = u.e.stubs[fwrig.F_READ], [0], [0]

    def read():
        mine = u.e.arg(0) == u.r32(FIL)                    # (not the pads' WAVs, which the loaded project then asks for)
        n[0] += mine
        if mine and n[0] == stop[0]:
            u.e.ret(1)
        else:
            f_read()
    u.e.stubs[fwrig.F_READ] = read
    u.uc.ctl_flush_tb()
    return n, stop


def lanes(u):
    x = rich(u.base, registry(u), seed=5, notes=6, takes=3)
    n, stop = refusing(u)
    u.force = 130_000
    out = []
    for k in (0, -1):                                      # whole, then broken at its last read
        n[0], stop[0] = 0, n[0] if k else 0
        got = u.open(x, 60)
        out.append((got[0][0], got[0][-1], len(re.findall(rb'src="lv[^"]{100}', u.s.save_project()[2]))))
    return out


def refused(u):
    word, free, few = at(u), u.free(), small(u)
    n, stop = refusing(u)
    u.force = 130_000
    whole = u.open(few, 14)
    reads, bad = n[0], []
    at_ = sorted({1, 2, 5, reads // 3, reads // 2, 3 * reads // 4, reads - 1, reads})
    for k in at_:
        n[0], stop[0] = 0, k
        got = u.open(few, 14)
        u.step(20, 1)
        # (the list of projects has the same file under every name here: the loads after the refused one are whole)
        if got[0][0] != 0 or u.r32(FIL) in u.s.card.fil or u.r32(word) or u.said() != ("Project not loaded", "Card error"):
            bad.append((k, got, u.r32(word), u.said()))
        if k == 1:
            free = u.free()                                # (the messages' block is taken at the first one, for good)
        if u.free() != free:
            bad.append((k, u.free(), free))
    quiet = None
    if "sl_tell" in u.S:                                   # no room for the messages' block (72,192 bytes): nothing is said, as in stock
        tell = u.S["sl_tell"] & ~1
        u.e.stubs[tell] = lambda: u.e.ret(0)
        u.uc.ctl_flush_tb()
        n[0], stop[0] = 0, reads
        got = u.open(few, 14)
        quiet = got[0][0], got[0][-1], u.r32(word), u.free() == free
        u.e.stubs.pop(tell)
        u.uc.ctl_flush_tb()
    stop[0], u.force = 0, 0
    got = u.open(few, 14)
    return whole, reads, at_, bad, quiet, (got, u.free() == free, notes(u))


def main():
    u = Big()
    (free, seen, bad), (whole, reads, ks, worse, quiet, last), took = together([(twenty, (u,)), (refused, (u,)), (lanes, (u,))], 2)
    check(f"twenty loads (documents read each: {seen}): {free:,} bytes free after each, the project asked for each time", not bad, bad)
    check(f"a read refused, one of {ks} of the {reads} a load has: it answers 0, all memory back, the file closed, a message says why", whole[1] > 3 and reads > 12 and len(ks) > 6 and not worse, worse[:4])
    check("... and with no room for a message: the same, nothing left to say", quiet == (0, 1, 0, True), quiet)
    check("a load after them is whole", last == (([1], 0), True, 80), last)
    check(f"12 takes: a project that breaks half way leaves its lanes to the one opened after it {took}", took == [(1, 1, 12), (0, 1, 12)], took)
    end()


if __name__ == "__main__":
    sys.exit(main())
