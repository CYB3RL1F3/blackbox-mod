"""CYBER2.10, .seqgrp files (seqgrp.c): what the file holds, how it is read, what is refused, what the biggest costs,
and two grids that do not fit the engine's notes together. The whole firmware runs (sgrig.py). The exchange of a grid that
plays: test_seqgrp_play.py; what may happen meanwhile, UNDO: test_seqgrp_life.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from sgrig import *  # noqa: F403

u = Grid()
if not u.live or "sg_read" not in u.S:
    check("seqgrp.c is in this build", False)
    end()
CC = [(dict(SEQS["keys"][0][0], euclid=0), *SEQS["keys"][0][1:3], [cc("notesteplen", 21, chan=3, slot=0, amount=500), cc("dutycyc", 22, slot=1)]),
      lay(K(1, notesteplen=9), [], None, [cc("notestepcount", 99, amount=-1000)])]
GRID = {RCS[i]: SEQS[n] for i, n in enumerate(SEQS)}
GRID.update({(2, 2): CC, (2, 3): [lay({"notestepcount": 64, "euclid": 2, "color": 15, "name1": 0x41}, SEQS["euclid"][0][1])], (3, 3): SEQS["pads"]})
HIS = {(0, 0): OLD, (0, 1): OTHER, (3, 2): SEQS["keys"]}


def side(rc):
    """the engine's side of a sequence that does not run: the pattern that will play may still wait as the next one"""
    e, g = u.engine(rc)
    return e[:4], {**g, 0x5F: 0, "next": 0, "pat": (g["next"] - u.seq[rc] - 0x320) / 0x48 if g["next"] else g["pat"]}


def saved():
    """a project that has the grid -> its file, the cells, the engine, the project's own save"""
    u.load(project(u.base, GRID, 240))
    st, txt = u.grp_save()
    proj = u.s.save_project()[2].decode("utf-8")
    u.step(4)
    one = u.seq_save((0, 1))[1]
    return st, txt, u.whole(), {rc: side(rc) for rc in RCS}, proj, one


first = forked(lambda: (u.grp_load(grid_doc(GRID)), u.finish()["status"], u.sg(), u.whole()))
st, FILE, CELLS, ENG, PROJ, ONE = forked(saved)
check("the first thing after a power-on, RAM all noise: loaded, as a project has it", first == (WAIT, OK, 1, CELLS), first[:3])
t = (FILE or b"").decode("utf-8")
got = re.findall(r"        <cell .*?</cell>\n", t, re.S)
CELL = r'        <cell row="{}" column="{}" layer="1" seqsublayer="{}".*?</cell>\n'
bad = [] if len(got) == 64 and t == HEAD + "".join(got) + "    </session>\n</document>\n" else ["frame"]
params = lambda x: re.search(r"<params ([^\n]*)/>", x).group(1).split()  # noqa: E731
extra, order = set(), [re.search(CELL.format(r, c, l), PROJ, re.S) for c in range(4) for r in range(4) for l in range(4)]
for g, w in zip(got, order):
    a, b = params(g), params(w.group(0))
    extra |= {x for x in a if x not in b}
    if [x for x in a if x in b] != b or g.replace(" ".join(a), "") != w.group(0).replace(" ".join(b), ""):
        bad.append((a, b))
check(f"the file is the 64 <cell>s the project has, in its order, with every value written ({len(FILE or b'')} B)", st == OK and not bad, bad[:2])
check("... the values a project leaves out are CYBERBOX's defaults", {x.split("=")[0] for x in extra} == {"color", "name1", "name2", "name3", "euclid"}
      and all(x.endswith('="0"') for x in extra), extra)
check("... each sequence as its .seq has it", ONE and all(g in got for g in re.findall(r"        <cell .*?</cell>\n", ONE.decode(), re.S)))
XML = project(u.base, HIS, 240)
u.load(XML)
CELLS0, POOLS0 = u.whole(), u.pools()
sys.stdout.flush()


def untouched():
    return u.whole() == CELLS0 and u.pools() == POOLS0 and u.sg() == 0 and not u.agree()


@scene("back")
def _():
    mem = u.r32(fwrig.TOP), u.r32(fwrig.LOW)
    r0, n = u.grp_load(FILE), u.begun()
    took = u.r32(fwrig.LOW) - mem[1]
    r = u.finish()
    check(f"loaded into another project, nothing playing: read in {n} passes of the disk task ({n * 128 / 48000:.2f} s + the card and the CPU)",
          r0 == WAIT and r == dict(kind=3, op=1, status=OK, id=0x100, name="x.seqgrp"), r)
    check("the 16 cells are the saved project's: notes, settings, names, colours, ratchets, EUCLID, MOD, CC", u.whole() == CELLS,
          [(rc, diff(u.cell(rc), CELLS[rc])) for rc in RCS if u.cell(rc) != CELLS[rc]][:3])
    d = [(rc, diff(side(rc), ENG[rc])) for rc in RCS if side(rc) != ENG[rc]]
    check("... and so is the engine", not d and not u.agree(), (d[:3], u.agree()[:2]))
    st, txt = u.grp_save()
    check("saved again: the same file, byte for byte", st == OK and txt == FILE)
    proj = u.s.save_project()[2].decode("utf-8")
    seqs = lambda x: re.findall(r'<cell row="\d" column="\d" layer="1".*?</cell>', x, re.S)  # noqa: E731
    check("the project saved now has them exactly as the first project had", seqs(proj) == seqs(PROJ), None)
    top = u.r32(fwrig.TOP)
    check(f"memory: {took} B, permanent, at the first load; the heap is as it was", top == mem[0] and 60000 < took < 110000, (hex(top), hex(mem[0]), took))
    low = u.r32(fwrig.LOW)
    u.grp_load(FILE)
    r = u.finish()
    u.gui("sg_undo")
    u.until(lambda: u.sg() == 0, 40)
    check("... and nothing more the next time; UNDO gives back the one before", r["status"] == OK and u.r32(fwrig.LOW) == low and u.whole() == CELLS and u.sg() == 0)


@scene("refused")
def _():
    cells = [x for x in got]
    wrap = lambda c: (HEAD + "".join(c) + "    </session>\n</document>\n").encode()  # noqa: E731
    sub = lambda a, b, k=0: wrap([c.replace(a, b, 1) if i == k else c for i, c in enumerate(cells)])  # noqa: E731
    ev = "".join(f"                <seqevent {note(i % 256, pitch=i % 100, chan=0)}/>\n" for i in range(512))
    assert 'notestepcount="32"' in cells[63] and 'notesteplen="10"' in cells[62] and "</sequence>" in cells[4]
    bad = {
        "a .seq": ONE, "63 patterns": wrap(cells[:63]), "65": wrap(cells + cells[:1]), "one twice": wrap(cells[:63] + cells[:1]),
        "row 4": sub('row="3"', 'row="4"', 13), "column 4": sub('column="3"', 'column="4"', 63), "another layer": sub('layer="1"', 'layer="0"', 40),
        "another kind": sub('"noteseq"', '"section"', 63), "cut in the middle": FILE[:len(FILE) // 2], "cut at the end": FILE[:-60], "empty": b"",
        "512 notes": sub(re.search(r"<sequence>.*?</sequence>", cells[4], re.S).group(0), f"<sequence>\n{ev}</sequence>", 4),
        "Step Count 0 in the last": sub('notestepcount="32"', 'notestepcount="0"', 63), "Step Len 99": sub('notesteplen="10"', 'notesteplen="99"', 62),
        "text": b"not at all" * 3000, "no end": FILE[:-14], "a cell left open": wrap(cells[:63] + [cells[63].replace("</cell>", "")]),
    }
    out = {}
    for n, f in bad.items():
        r = u.grp_load(f, "b.seqgrp")
        r = u.finish()["status"] if r == WAIT else r
        out[n] = STAT[r] if untouched() else STAT[r] + " and touched"
    check(f"{len(bad)} files that are none, or damaged: refused, the grid untouched", set(out.values()) <= {"BAD"}, {k: v for k, v in out.items() if v != "BAD"})
    big = grid_doc({rc: [lay({"notestepcount": 256}, [note(i % 256, pitch=i % 90) for i in range(260)]) for _ in range(4)] for rc in RCS})
    r = u.grp_load(big)
    r = u.finish()["status"]
    check("16,640 notes, more than the engine has: said, untouched", r == ROOM and untouched(), STAT[r])
    r = u.grp_load(None, "none.seqgrp")
    r = u.finish()["status"]
    check("no such file: said, untouched", r == CARD and untouched(), STAT[r])
    top = u.r32(fwrig.TOP)
    u.e.w32(fwrig.TOP, u.r32(fwrig.LOW) + 0x8000)
    r = u.grp_load(FILE)
    r = u.finish()["status"] if r == WAIT else r
    u.e.w32(fwrig.TOP, top)
    check("no memory for a pattern's text: said, untouched", r == ROOM and untouched(), STAT[r])
    r = u.grp_load(FILE), u.finish()["status"]
    check("... and a good one then loads", r == (WAIT, OK) and u.whole() == CELLS, r)


@scene("full")
def _():
    # 16 x 4 x 140 = 8,960 notes: two of them do not fit the engine's 16,384
    def big(k):
        return {rc: [lay({"notestepcount": 256, "notesteplen": 12}, [note(i, pitch=36 + (i + k + l) % 60) for i in range(140)]) for l in range(4)] for rc in RCS}
    f1, f2 = grid_doc(big(0)), grid_doc(big(7))
    worst = {}
    with Count(u) as c:
        r1 = u.grp_load(f1, "a.seqgrp")
        n = 0
        while u.sg() != 2:
            u.step()
            n += 1
            for k, v in c.take().items():
                worst[k] = max(worst.get(k, 0), v)
        while not (r := u.result()):
            u.step()
            for k, v in c.take().items():
                worst[k] = max(worst.get(k, 0), v)
    check(f"8,960 notes ({len(f1) >> 10} KB) over a small grid: {n} passes; the most in one GUI frame {worst['gui'] / 1e6:.1f} M instructions, in one disk "
          f"pass {worst['disk'] / 1e6:.1f} M", r1 == WAIT and r["status"] == OK and not u.agree() and u.sg() == 1 and worst["gui"] < 16e6, (r, worst, u.agree()[:2]))
    first = u.whole()
    ref = forked(lambda: (u.grp_load(None, "a.seqgrp"), u.finish(), u.pools())[2])
    check("the same again: both do not fit, it goes without UNDO", ref[0] == ref[1] and ref[0] < 10000, ref)
    u.play(RCS[:6])
    u.param(RCS[1], 0x64, 1)
    t0 = min(l[1] for l in u.log if l[0] == "turn")
    u.step(30)
    u.grp_load(f2, "b.seqgrp")
    u.begun()
    b1 = t0 + ((u.now() - t0 + 47999) // 48000) * 48000
    shown = u.whole()
    r = u.finish(1200)
    a = u.agree()
    check("two of them while one plays: the cells have the new one at once, the engine a bar after the next", r["status"] == OK and shown == u.whole() != first
          and not a and u.sg() == 0 and u.gui("sg_undo") == 1 and u.pools()[0] == u.pools()[1], (r, a[:2], u.sg(), u.pools()))
    ons = [l for l in u.log if l[0] == "on" and l[2] == RCS[0]]
    u.step(100)
    ons = [l for l in u.log if l[0] == "on" and l[2] == RCS[0]]
    gap = [l for l in ons if b1 <= l[1] < b1 + 48000]
    new = [l for l in ons if l[1] >= b1 + 48000]
    want = struct.unpack_from("<BBH", u.cell(RCS[0])[0][1][0], 0)
    check("... the old one plays to the bar, a bar's rest, then the new one from its first step", not gap and new and new[0][1] == b1 + 48000
          and len([l for l in ons if l[1] < b1]) > 8, (b1, [l[1] - b1 for l in ons][-12:], want))
    st, txt = u.grp_save()
    check("... a grid of 8,960 notes is saved as it was loaded", st == OK and re.findall(r"<seqevent[^>]*>", txt.decode()) == re.findall(
        r"<seqevent[^>]*>", f2.decode()) or txt.count(b"<seqevent") == 8960, (st, len(txt or b"")))


end()
