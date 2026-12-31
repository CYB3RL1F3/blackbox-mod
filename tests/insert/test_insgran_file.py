"""A Granular pad's Insert and Input settings (2.12's rows) in everything that carries a pad: the project saved and loaded, its .clip on an
empty pad and over a Sample one, UNDO of that, the page's .clipgrp and its UNDO, COPY and PASTE, a Mode changed and changed back, CLR.
Whole firmware (undorig.py: a pad of every kind, noise in RAM, FZ + DN, real files). After each, the pad's 22 settings, and what the
engine has of them (insert.c's entry: the effect, its model, the input, its knobs).
Here: the project and the .clip ("file"); test_insgran_file2.py: the page and the hands ("hand")."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re

import undorig as R
from undorig import *   # noqa: F401,F403
import cliprig as K
import clipgrprig as G
from insgranrig import CLR, COPY, IDS, INP, INS, PASTE, SET, SET_N, XML

row = struct.unpack("<3H", uc.mem_read(0x080EF630, 6))    # noqa: F405
check("a Granular pad's Conf page has the rows this is about", row == (0xDB, INS, INP), row)   # noqa: F405
GR, SM, EMPTY, MODE = (1, 2), (0, 0), (3, 3), 0x8B
picked = sys.argv[1:] or ["file"]                         # noqa: F405
AT = dict(insfx=1, insphaser=3, insflanger=2, insrate=710, insdepth=620, insmanual=430, insfeedback=540, insspread=150, insmix=860, insthresh=410, insattack=120,
          inshold=230, insrelease=340, insfloor=450, insinput=2, instrmodel=2, instrattack=-300, instrsustain=250, instrspeed=370, instrlength=480, instroutput=-3000, instrmix=690)
OTHER = {k: v for k, v in zip(XML, (2, 1, 3, 110, 120, 130, 140, 150, 160, 170, 180, 190, 200, 210, 1, 1, 100, -100, 310, 320, 6000, 330))}
FIRST = [0, 0, 0, 330, 750, 500, 350, 250, 500, 800, 0, 0, 200, 0, 0, 0, 400, 0, 500, 500, 0, 1000]     # insert.c insert_defaults
assert list(AT) == list(OTHER) == XML and PADS[GR] == "Granular" and PADS[SM] == "Sample" and EMPTY not in PADS   # noqa: F405
BANK = (e.r32(0x38800F70) & 0xFFFFFFFF) + 0x56800 + 0xB000               # noqa: F405
QUEUE = 0x24000DE0


def held(rc):
    d = K.cell_dump(K.pad_cell(rc))["ent"]
    return [d.get(i) for i in IDS]


def heard(rc):
    """the engine's entry: type, model, input, the effect's knobs"""
    a = BANK + 8 + (rc[0] * 4 + rc[1]) * SET_N
    t, m, i = uc.mem_read(a, 3)                           # noqa: F405
    f = [round(x * 1000) for x in struct.unpack("<6f", uc.mem_read(a + 4, 24))]   # noqa: F405
    return [t, m, i] + (f if t in (1, 2) else [])


def want(v):
    v = list(v.values())
    return [v[0], v[v[0]] if v[0] in (1, 2) else 0, v[14]] + (v[3:9] if v[0] in (1, 2) else [])


def right(rc, v):
    step(20)                                              # noqa: F405  (insert_tick: a pad a block)
    return held(rc) == list(v.values()) and heard(rc) == want(v)


def mode(rc):
    return K.cell_dump(K.pad_cell(rc))["ent"].get(MODE)


def msg(mid, rc, a=0, b=0):
    n = e.r32(QUEUE + 0x604)                              # noqa: F405
    uc.mem_write(QUEUE + (n & 63) * 24, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, rc[0] << 4 | rc[1], 0, a, b & 0xFFFFFFFF, 0))   # noqa: F405
    e.w32(QUEUE + 0x604, n + 1)                           # noqa: F405
    step(3)                                               # noqa: F405


tell = lambda rc: (held(rc), heard(rc))   # noqa: E731
say = lambda x: STAT[x] if isinstance(x, int) else x      # noqa: E731, F405
P = K.cellsub(K.cellsub(R.X, GR, lambda c: K.setp(c, **AT)), SM, lambda c: K.setp(c, **OTHER))


def sc_file():
    R.into(P)
    check("a project with a Granular pad's 22 insert and Input settings, opened: the pad has them, the engine too", right(GR, AT) and right(SM, OTHER), (tell(GR), tell(SM)))   # noqa: F405
    x = G.psave().decode("utf-8-sig")
    c = re.search(r'<cell row="1" column="2" layer="0".*?</cell>', x, re.S).group(0)
    d = re.search(r'<cell row="2" column="0" layer="0".*?</cell>', x, re.S).group(0)
    gone = [k for k, v in AT.items() if f' {k}="{v}"' not in c], [k for k, v in zip(AT, FIRST) if f' {k}="{v}"' not in d]
    check("... saved: in the file under their names; a pad that never had one has the defaults there, as before", gone == ([], []), gone)   # noqa: F405
    R.into(R.X)
    none = held(GR) == FIRST and heard(GR) == [0, 0, 0]
    R.into(x)
    check("... another project, then that file again: gone, then the same", none and right(GR, AT) and right(SM, OTHER), (none, tell(GR)))   # noqa: F405

    # ---- .clip
    st, clip = K.save(GR, "gr")
    check("its .clip has them", st == 0 and all(f' {k}="{v}"'.encode() in clip for k, v in AT.items()), st)   # noqa: F405
    g0 = G.grid()
    for rc, name in ((EMPTY, "an empty pad"), (SM, "a Sample pad with others")):
        r = K.load_clip(rc, clip)["status"]
        ok = r == 0 and right(rc, AT) and mode(rc) == 3
        t = tell(rc)
        said = R.undo()
        check(f"... loaded on {name}: a Granular pad with them; UNDO: as before", ok and said == "OK" and not R.differ(g0, G.grid()) and (rc != SM or right(SM, OTHER)),   # noqa: F405
              (say(r), t, said, R.differ(g0, G.grid())))


def sc_hand():
    # ---- the page
    R.into(P)
    st, page = G.gsave("pg")
    R.into(R.Y)
    g0 = G.grid()
    said = R.page(page)
    ok = right(GR, AT) and right(SM, OTHER)
    back = R.undo()
    check("the page's .clipgrp over another project: that pad has them; UNDO: that project's", st == 0 and said == "OK" and ok and back == "OK" and not R.differ(g0, G.grid())   # noqa: F405
          and held(GR) == FIRST and heard(GR) == [0, 0, 0], (say(st), said, back, tell(GR)))

    # ---- the pads' own hands
    R.into(P)
    s.call(0x0809EAEC, APP, 2, 0, 0)                          # noqa: F405  (the Pads screen)
    step(5)                                                   # noqa: F405
    msg(COPY, GR)
    msg(PASTE, EMPTY)
    a = right(EMPTY, AT) and mode(EMPTY) == 3, tell(EMPTY)
    msg(PASTE, SM)
    check("COPY, PASTE on an empty pad and on a Sample pad: Granular pads with them", a[0] and right(SM, AT) and mode(SM) == 3 and right(GR, AT), (a, tell(SM)))   # noqa: F405
    bad = []
    for pos, m in ((0, 0), (1, 1), (4, 3), (2, 2), (3, 2), (4, 3)):      # the Mode list's places: Sample, Clip, Granular, Slicer, ChopShop, Granular
        msg(SET, GR, MODE, pos)
        if mode(GR) != m or not right(GR, AT):
            bad.append((pos, mode(GR), tell(GR)))
    check("its Mode changed to each of the others and back: they stay, and the engine keeps them", not bad, bad[:2])   # noqa: F405
    msg(CLR, GR)
    step(20)                                                  # noqa: F405
    check("CLR: they go", held(GR) in (FIRST, [None] * 22) and heard(GR) == [0, 0, 0], tell(GR))   # noqa: F405


for k, fn in dict(file=sc_file, hand=sc_hand).items():
    if k in picked:
        fn()
check("no crash", not s.b.crashes, s.b.crashes)           # noqa: F405
K.finish_file("test_insgran_file.py")
