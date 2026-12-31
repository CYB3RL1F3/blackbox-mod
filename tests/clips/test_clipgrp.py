"""The Pads page saved as a .clipgrp and loaded into another project (clipgrp.c). Whole firmware (clipgrprig.py): a project X
with a pad of every kind, 4 LIVE REC takes, a recording of its own, FX 3 / FX 4 sends; another one, Y, with other pads, zones
on another pad, 16 takes and other sends.

  file     16 <cell>s with their row and column and the zones', nothing else. A pad's is its .clip's own but for the row and column, a
           zone's too but for its place and pad; the 4 empty pads with all their settings; a pad being recorded has no WAV
  round    loaded over Y: every pad's settings, MOD slots, slices, name, zones and sends are X's; saved as a .clipgrp again: the same
           bytes; the whole project saved: the same bytes as X saved. 16 takes over 16 others: the new 16, two slots without one before them or not
  sound    10 pads played together after it: every bus as in X loaded straight after the boot (the Slicer whose MOD slots run free
           is left out: it isn't the same twice in X either)
  busy     a pad being recorded: refused, the grid kept
Written to catch: the zones' slots renumbered (round: the project saved), the sends left out (round), the takes read before
the old pads' lanes are back (round: 16 over 16).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp")
REC = (3, 1)
s.card.files["rc1.wav"] = fwrig.wav16(24000, seed=9)
X = project(BOOTED, [((0, 0), 0xC8), ((0, 0), 0x11), ((1, 0), 0x11), ((0, 3), 0xC8)], 0x20, cc=False).decode()
X = K.cellsub(X, REC, lambda c: c.replace('filename="" type="samtempl"', r'filename=".\rc1.wav" type="sample"'))
L16 = [(rc, t) for rc in PADS if PADS[rc] not in ("Clip", "Slicer") for t in (0xC8, 0x11)] + [((0, 3), 0xC8), ((2, 1), 0xC8)]
Y = project(BOOTED, L16[:16], 0x20, cc=False).decode()
for rc in PADS:                                           # each pad of Y another way round; its zones, and 2 takes too many, on (3, 2)
    Y = K.cellsub(Y, rc, lambda c: K.setp(c, gaindb=-7000, panpos=300, res=100, slicedir1=3))
c1, cE = (re.search(rf'<cell row="{r}" column="{c}" layer="0".*?</cell>', Y, re.S).group(0) for r, c in ((0, 1), (3, 2)))
Y = Y.replace(cE, G.at_rc(c1, (3, 2)) + "\n").replace('asssrccol="1" asssrcrow="0"', 'asssrccol="2" asssrcrow="3"').replace('asssrcrow="0" asssrccol="1"', 'asssrcrow="3" asssrccol="2"')
SND = [rc for rc in sorted(PADS) if rc != EPAD]


def sounds():
    step(10)
    ROWS.clear()
    K.play()
    step(4, gui=False)
    for rc in SND:
        note(rc)
    step(60, gui=False)
    return list(ROWS)


def from_x():
    load(X.encode())
    s.settle(30)
    for i, rc in enumerate(ALLP):
        G.set_sends(rc, 60 * i, 1000 - 60 * i if i else 0)
    step(3)
    out = dict(rows=K.forked(sounds))
    st, d = G.gsave("page")
    out.update(st=st, page=d, grid=G.grid(), whole=G.psave(), clips={rc: K.save(rc, "c")[1] for rc in sorted(PADS) + [REC]},
               slots={rc: [m[3] for m in K.cell_dump(K.pad_cell(rc))["mods"]] for rc in ALLP}, muted=G.gsave("again")[1])
    a = K.APP + 0x8A88 + REC[0] * 0x78 + REC[1] * 0x18
    uc.mem_write(a + 9, b"\1")
    out["rec"] = G.gsave("rec")[1]
    b, r = G.grid(), G.gload(d)
    out["busy"] = G.STAT[r["status"]], G.grid() == b, G.cg()
    uc.mem_write(a + 9, b"\0")
    return out


x = K.forked(from_x)
PAGE = x["page"]
cs = G.cells(PAGE)
bad = []
for i, rc in enumerate(ALLP):
    if not cs[i].startswith(f'<cell row="{rc[0]}" column="{rc[1]}" layer="0"'):
        bad.append((rc, cs[i][:60]))
    if rc in x["clips"] and G.at_rc(cs[i], (0, 0)) != G.cells(x["clips"][rc])[0]:
        bad.append((rc, "not its .clip's"))
place = lambda c: re.sub(r'(row|column|asssrcrow|asssrccol)="\d+"', "", c)   # noqa: E731
Z = [q for d in x["clips"].values() for q in G.cells(d)[1:]]
if sorted(map(place, cs[16:])) != sorted(map(place, Z)) or len(Z) != 2 or any('asssrcrow="0"' not in c or 'asssrccol="1"' not in c for c in cs[16:]):
    bad.append(("zones", len(cs) - 16, len(Z)))
empty = [cs[rc[0] * 4 + rc[1]] for rc in ALLP if rc not in PADS and rc != REC]
if len(empty) != 4 or any('type="samtempl"' not in c or 'filename=""' not in c or len(re.search(r"<params ([^>]*)/>", c).group(1).split()) < 40 for c in empty):
    bad.append(("empty pads", len(empty)))
rest = re.sub(r"<cell .*?</cell>", "", PAGE.decode("utf-8-sig"), flags=re.S)
check(f"file: {len(PAGE):,} B: the 16 pads, each as its .clip holds it, and 2 zones", x["st"] == OK and not bad, bad)
check("file: nothing else in it", re.sub(r"\s", "", rest) == re.sub(r"\s", "", '<?xml version="1.0" encoding="UTF-8"?><document><session version="2"></session></document>'), rest)
r = G.cells(x["rec"])
i = REC[0] * 4 + REC[1]
check("file: a pad being recorded has no WAV, the others are the same", 'filename=""' in r[i] and [c for j, c in enumerate(r) if j != i] == [c for j, c in enumerate(cs) if j != i], r[i][:120])
check("busy: a pad being recorded: the load refused, the grid kept", x["busy"][0] == "BUSY" and x["busy"][1] and not x["busy"][2]["phase"] and not x["busy"][2]["full"], x["busy"])


# ------------------------------------------------------------------------------------------------ into Y
def into_y(what):
    load(Y.encode())
    s.settle(30)
    assert [z[2][0xE8] for z in K.zones()] == [3, 3], K.zones()
    for i, rc in enumerate(ALLP):
        G.set_sends(rc, 7 * i, 500 - i)
    step(3)
    lanes = sum(1 for v in K.lane_states() if v)
    if what == 16:
        d = G.gsave("sixteen")[1]
        new = []
        for c in G.cells(d):                              # the same 16 takes, each on another pad's slot of the same target
            new.append(c)
        order = [rc for rc in ALLP if PADS.get(rc) in ("Sample", "Granular")]
        for a, b in zip(order, order[1:] + order[:1]):
            new[b[0] * 4 + b[1]] = G.at_rc(G.cells(d)[a[0] * 4 + a[1]], b)
        d2 = G.wrap(new)
        r = G.gload(d2)
        step(4)
        return lanes, G.STAT[r["status"]], G.cells(G.gsave("back")[1]) == new and new[8].count('src="lv"') == 2, d2 != d, sum(1 for v in K.lane_states() if v), len(re.findall(rb'src="lv[^"]{20}', d2)), len(re.findall(rb'src="lv"', d2))
    r = G.gload(PAGE)
    step(4)
    out = dict(st=G.STAT[r["status"]], grid=G.grid(), page=G.gsave("page")[1], whole=G.psave(), lanes=(lanes, sum(1 for v in K.lane_states() if v)))
    return dict(out, rows=sounds(), crash=s.b.crashes)


y = K.forked(into_y, 0)
gx, gy = x["grid"], y["grid"]
bad = [(rc, k) for rc in ALLP for k in gx[0][rc][0] if gx[0][rc][0][k] != gy[0][rc][0][k]] + [(rc, "sends", gx[0][rc][1], gy[0][rc][1]) for rc in ALLP if gx[0][rc][1] != gy[0][rc][1]]
check(f"round: over another project's grid ({y['lanes'][0]} takes there, {y['lanes'][1]} after): every pad, zone and send is the first project's",
      y["st"] == "OK" and not bad and gx[1] == gy[1] and y["lanes"] == (16, 4) and not y["crash"], (y["st"], bad, y["lanes"], y["crash"]))
check("round: saved as a page again: the same bytes", y["page"] == PAGE)
a, b = x["whole"], y["whole"]
check(f"round: the whole project saved: the same {len(a):,} bytes as the project that had these pads", a == b and len(a) > 50000,
      next(((u[:200], v[:200]) for u, v in zip(a.splitlines(), b.splitlines()) if u != v), None))
A, B = K.bus_f(x["rows"], *range(8)), K.bus_f(y["rows"], *range(8))
n = min(len(A), len(B))
d = np.abs(A[:n] - B[:n]).max(axis=1)
check(f"sound: {len(SND)} pads played together in both: the buses equal ({d.max():.1e}) for {n} blocks", d.max() < 1e-9 and np.abs(A).max() > 0.05,
      ([i for i in range(n) if d[i] >= 1e-9][:4], [round(float(v), 5) for v in d[:12]]))
q = K.forked(into_y, 16)
check("round: 16 takes and 2 slots with none left for them over the same on other pads: loaded, saved again the same", q == (16, "OK", True, True, 16, 16, 2), q)
check("no crash", not s.b.crashes, s.b.crashes)
K.finish_file("test_clipgrp")
