"""Tools > MIDI "PGM Out:" / "PGM Ch:" (2.12, pgm.c): the two rows, the project they are saved in. Power-on, New and a
unit without BBEXTRA.BIN: test_pgm_on.py; what leaves the unit, and when: test_pgm_send.py.

Real: the whole firmware (fwrig.py; pgmrig.py), the Tools screen turned as its list tells the view, stock's project loader and
savexml.
  the rows    after Live Mode, last on that page and on no other; Off and channel 1 while the project has none; a turn sets the
              open project's EQ record and marks the project changed, and is not in settings.tml (Tools' other settings are)
  the file    a project that never used them has nothing of them in its file; used, two attributes in the EQ record and no
              other byte moves; loaded again: the same rows; a file changed by hand stops at the ends
  others      an older project, and one with a channel only: Off, nothing sent"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

from pgmrig import CHANGED, MIDI_ROWS, P_PGM, P_PGMCH, PGM_XML, SETTINGS, Unit, check, end, forked, said, with_pgm

STOCK_IDS = {int(x, 16) for x in open("research/stock_param_ids.txt").read().split() if x.startswith("0x")}
NAMES = ["Off"] + [str(n) for n in range(1, 129)]


def bench():
    """a unit with bank 2: what each step showed"""
    r, u = {}, Unit().listen()
    reg = [u.reg(p) for p in (P_PGM, P_PGMCH)]
    if None not in reg:
        u32 = lambda b, o: int.from_bytes(b[o:o + 4], "little")                                                   # noqa: E731
        tab = u32(reg[0], 8)
        r["list"] = (u.e.cstr(u32(reg[0], 4)), [u.e.cstr(u.r32(tab + 4 * i)) for i in range(u32(reg[0], 12))], u.e.cstr(u32(reg[0], 24)))
        r["num"] = (u.e.cstr(u32(reg[1], 4)), reg[1][2], u32(reg[1], 16), u32(reg[1], 20), u.e.cstr(u32(reg[1], 24)))
        r["live"] = u.reg(0x1F0)[2]
        r["reg"] = reg
    r["eq"] = [i for i, _ in u.eq()]
    r["page"] = [u.tools(t) for t in (0, 1, 2, 3)]
    r["unused"] = u.saved()
    if [i for i, _ in r["page"][2]] != MIDI_ROWS + [P_PGM, P_PGMCH]:
        return r
    u.tools()
    u.uc.mem_write(CHANGED, b"\0")
    u.s.card.written.clear()
    r["turn"] = [u.turn(P_PGM, 90), u.turn(P_PGMCH, 3), u.eq()[22:], u.r8(CHANGED), u.s.card.written.get(b"settings.tml"),
                 [i for i, _ in u.entries(SETTINGS) if i in (P_PGM, P_PGMCH)]]
    r["ends"] = [u.turn(P_PGM, 128), u.turn(P_PGMCH, 16), u.eq()[22:], u.turn(P_PGM, 0), u.turn(P_PGMCH, 1), u.eq()[22:]]
    u.turn(P_PGM, 90), u.turn(P_PGMCH, 3)
    u.wait(260)
    r["sent"] = u.programs()
    r["used"] = u.saved()
    u.quiet()
    # ---- projects
    u.gets(r["used"])
    r["again"] = u.two(), u.eq()[22:], u.programs()
    r["resaved"] = u.saved()
    out = r["loads"] = []
    for pgm, ch in ((5, None), (200, 40), (-3, -2), (None, 7), ("x", "y"), (None, None)):
        u.quiet()
        u.gets(with_pgm(r["unused"], pgm, ch))
        out.append((pgm, ch, u.two(), u.programs(), u.eq()[22:]))
    r["older"] = u.saved()
    return r


def main():
    r = forked(bench)
    if isinstance(r, tuple):
        check("the unit ran", False, r)
        end()
    check("the ids are free in stock, below the registry's 500", not {P_PGM, P_PGMCH} & STOCK_IDS and max(P_PGM, P_PGMCH) < 500)
    check("PGM Out is registered: a list, Off and 1 .. 128, saved as pgmout", r.get("list") == ("PGM Out:", NAMES, "pgmout") and r["reg"][0][2] == r["live"],
          r.get("list"))
    check("PGM Ch is registered: a number 1 .. 16, saved as pgmch", r.get("num") == ("PGM Ch:", 1, 1, 16, "pgmch"), r.get("num"))
    check("stock gives the EQ record 22 settings, neither of these (pgm.h PGM_STOCK)", len(r["eq"]) == 22 and not {P_PGM, P_PGMCH} & set(r["eq"]), len(r["eq"]))
    pages = [[i for i, _ in p] for p in r["page"]]
    check("Tools > MIDI: its seven rows, then PGM Out and PGM Ch", pages[2] == MIDI_ROWS + [P_PGM, P_PGMCH], [hex(i) for i in pages[2]])
    check("on no other Tools page", not any({P_PGM, P_PGMCH} & set(p) for k, p in enumerate(pages) if k != 2))
    check("a project that never used them reads Off, channel 1", [v for i, v in r["page"][2] if i in (P_PGM, P_PGMCH)] == [0, 1], r["page"][2])
    check(f"... and nothing of them is in its file ({len(r['unused']):,} bytes)", b"pgm" not in r["unused"])
    if "turn" not in r:
        end()
    pgm, ch, eq, changed, toml, glob = r["turn"]
    check("a turn: the rows read 90 and 3, the open project's EQ record holds them, the project is marked changed",
          (pgm, ch, eq, changed) == (90, 3, [(P_PGM, 90), (P_PGMCH, 3)], 1), r["turn"][:4])
    check("... and Tools' own settings do not: settings.tml is not written", toml is None and not glob, (toml, glob))
    check("both ends: 128 and 16, Off and 1", r["ends"] == [128, 16, [(P_PGM, 128), (P_PGMCH, 16)], 0, 1, [(P_PGM, 0), (P_PGMCH, 1)]], r["ends"])
    check("the value they rest on was sent, once", r["sent"] == [(3, 90)], r["sent"])
    used = r["used"].decode("utf-8")
    cell = re.search(r'<cell [^>]*type="eq"[^>]*>.*?</cell>', used, re.S)
    check("saved: pgmout and pgmch in the EQ record, no other byte of the file moved",
          said(r["used"]) == {"pgmout": "90", "pgmch": "3"} and cell and len(re.findall(PGM_XML, cell.group(0))) == 2
          and re.sub(PGM_XML, "", used).encode() == r["unused"], said(r["used"]))
    check("loaded again: the same rows, nothing sent (the synth has it)", r["again"] == ([90, 3], [(P_PGM, 90), (P_PGMCH, 3)], []), r["again"])
    check("... and saved again, the two are there and the rest is what the same project without them gives",
          said(r["resaved"]) == said(r["used"]) and re.sub(PGM_XML, "", r["resaved"].decode("utf-8")).encode() == r["older"])
    want = [([5, 1], [(1, 5)]), ([128, 16], [(16, 128)]), ([0, 1], []), ([0, 7], []), ([0, 1], []), ([0, 1], [])]
    for (pgm, ch, rows, sent, eq), (rw, sw) in zip(r["loads"], want):
        check(f"a file with pgmout {pgm}, pgmch {ch}: rows {rw}, sent {sw}", (rows, sent) == (rw, sw), (rows, sent))
        if rw == [0, 1]:
            check("... nothing kept in the record", eq == [], eq)
    end()


if __name__ == "__main__":
    sys.exit(main())
