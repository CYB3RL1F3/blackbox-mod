"""Switched on with a big project as the last one (bigproj.c): stock's own FatFs reads it off a card in memory (cardrig.py,
which refuses a transfer the card's DMA could not do). It hung there, at every start, until the card was edited elsewhere.
  big       the only project has 4,096 notes: the unit comes up on it, every note there, and goes on
  a cell    the only project has one pattern too big for the memory there is: the unit comes up on a new project, says why, the
            file is untouched"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import fwrig
from bigrig import Big, Booted, check, end, lay, project, together
from test_bigproj_notes import CELLS, events, seqs

PRESET = "\\Presets\\Big\\preset.xml"


def up(xml, blocks=170):
    u = Booted({PRESET: xml, "\\Kit\\h0.wav": fwrig.wav16(6000)})
    try:
        u.step(blocks, 1)
    except AssertionError:
        return dict(died=u.s.b.crashes)
    seen = u.said()
    u.step(20, 1)
    notes = [[len(u.notes(u.store(rc, l) + 0x18)) for l in range(4)] for rc in CELLS]
    return dict(died=None, answers=u.answers, pieces=len(u.pieces), project=u.project(), notes=notes, said=seen, kept=u.card.tree().get(PRESET) == xml,
                tree=sorted(p for p in u.card.tree() if p.endswith("preset.xml")), bad=u.card.bad, whole=u.card.check(), free=u.free())


def main():

    base = Big().base
    big = project(base, seqs(4096), 120)
    cell = project(base, {(0, 0): [lay({}, events(2600, 1))]}, 120)
    a, b = together([(up, (big,)), (up, (cell,))])
    check(f"on with a project of 4,096 notes ({len(big):,} bytes): it comes up", a["died"] is None, a["died"])
    if a["died"] is None:
        check("... on that project, every note there, nothing said", a["project"] == "Big" and a["notes"] == [[64] * 4] * 16 and a["answers"] == [1] and a["said"] is None, a)
        check(f"... read in {a['pieces']} pieces, each transfer one the card can do, the card as it was", a["pieces"] > 3 and not a["bad"] and a["whole"] and a["kept"], a)
    check(f"on with a project whose one pattern does not fit ({len(cell):,} bytes): it comes up", b["died"] is None, b["died"])
    if b["died"] is None:
        check("... it says why", b["said"] == ("Project not loaded", "Not enough free memory"), b["said"])
        check("... on another project; that file is as it was", b["project"] not in ("Big", "") and b["kept"] and b["whole"] and not b["bad"], b)
    end()


if __name__ == "__main__":
    sys.exit(main())
