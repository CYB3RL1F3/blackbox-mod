"""Files that are no .clipgrp, no room, a card that fails, WAVs that are gone (clipgrp.c cg_read). Whole firmware
(clipgrprig.py). The grid that is there has 11 pads, 2 zones, 3 LIVE REC takes, sends.

  bad      cut at 24 places drawn and at every place where a cut file could pass for a whole one, foreign files, 15 or 17 pads, one
           twice, a value out of its range ...: refused (SL_E_BAD), and nothing of the project, the takes' lanes, the memory moved
  zones    577 of them: SL_E_ZONES; a zone number that is no number, one there twice: loaded, each in a place of its own; a zone
           of a pad that is no Multisample: left out
  room     the memory there is made smaller, step by step: SL_E_ROOM with nothing touched, or loaded; never a hang (stock's allocator
           stops the unit when there is none)
  card     no such file, a read that fails, a look for a WAV that fails: SL_E_CARD with nothing touched
  gone     two WAVs that are not on the card: SL_SOME, the first named, one other; the grid loaded: those pads keep their settings and
           their WAV's name, make no sound; the others play; saved again: the same <cell>s
Written to catch: the room of the parser not looked at (room: the unit stops), the pads not counted (bad), a missing WAV taken
for a refusal (gone).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import random
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp_bad")
s.card.files["n.wav"] = K.sine(60000, 500)
X = project(BOOTED, [((0, 0), 0xC8), ((1, 0), 0x11), ((0, 3), 0xC8)], 0x20, cc=False).decode()
load(X.encode())
s.settle(30)
for i, rc in enumerate(ALLP):
    G.set_sends(rc, 60 * i, 999 - 60 * i)
step(40)                                                  # (the Wavetable's own work after a load is over)
st, PAGE = G.gsave("page")
assert st == OK
T = PAGE.decode("utf-8-sig")
C = G.cells(PAGE)
enc = lambda t: b"\xef\xbb\xbf" + t.encode()   # noqa: E731
state = lambda: (G.grid(), K.lane_states(), w32(fwrig.TOP))   # noqa: E731
KEEP0 = state()
END = T.index("</session>")
SEQC = re.search(r'<cell row="0" column="0" layer="1" .*?</cell>', X, re.S).group(0)
swap = lambda i, c: G.wrap(C[:i] + [c] + C[i + 1:])   # noqa: E731
rnd = random.Random(210)
BADS = {f"cut at {n}": PAGE[:n] for n in sorted(rnd.sample(range(1, len(PAGE) - 1), 24))}
BADS.update({
    "empty": b"", "only the mark": PAGE[:3], "cut after 16 pads": enc(T[:T.index(C[15]) + len(C[15])]), "cut before </session>": enc(T[:END]),
    "cut before </document>": enc(T[:T.index("</document>")]), "cut in it": enc(T[:T.index("</document>") + 8]), "no XML": bytes(range(256)) * 80, "text": b"hello " * 900,
    "zeros": bytes(20000), "a preset.xml": X.encode(), "a .clip": K.save((0, 0))[1], "15 pads": G.wrap(C[:15] + C[16:]), "17 pads": G.wrap(C[:16] + [C[0]] + C[16:]),
    "a pad twice": swap(5, C[4]), "layer 1": swap(3, C[3].replace('layer="0"', 'layer="1"')), "a sequence too": G.wrap(C + [SEQC]),
    "a sequence": swap(15, SEQC), "row 4": swap(12, C[12].replace('row="3"', 'row="4"')), "no column": swap(12, C[12].replace(' column="0"', "", 1)),
    "no type": swap(2, C[2].replace(' type="sample"', "")), "text in it": enc(T.replace("</cell>", "</cell>x", 1)), "a comment": enc(T.replace("<cell", "<!-- <cell> --><cell", 1)),
    "after the end": PAGE + b"<cell/>", "no session": enc(re.sub(r"</?session[^>]*>", "", T)), "a cell not closed": enc(T.replace("</cell>", "", 1)),
    "broken inside": swap(7, C[7].replace('gaindb="', 'gaindb=')), "a zone without a name": enc(T.replace(r"\\Kit\\m2.wav", "")),
    "a zone of row 4": enc(T.replace('asssrcrow="0"', 'asssrcrow="4"', 1)), "a take that is none": enc(re.sub(r'src="lv.{40}', 'src="lv' + "!" * 40, T, count=1)),
    **{f"Output {v}": swap(6, K.setp(C[6], outputbus=v)) for v in (-1, 9, 0x7FFFFFFF)}})
got, moved = {}, []
for n, d in BADS.items():
    got[n] = G.STAT[G.gload(d)["status"]]
    if n.startswith("cut") or len(moved) < 3:
        step(1)
    now = state()
    if now != KEEP0 or G.cg()["full"]:
        moved.append((n, G.cg(), [k for k in range(3) if now[k] != KEEP0[k]], now[1:], KEEP0[1:]))
        break
odd = {n: v for n, v in got.items() if v != ("OK" if n == "a take that is none" else "BAD")}
check(f"bad: {len(got)} files, {sum(n.startswith('cut') for n in got)} of them cut: refused (a take whose text is broken: let in, as a project's)", not odd, odd)
check("bad: the grid, its zones, sends, takes and the memory as they were, every time", not moved, moved)

# ------------------------------------------------------------------------------------------------ card, room
F = fwrig
r1 = G.gload(None, "nothere.clipgrp")["status"]
fr, fs, n = e.stubs[F.F_READ], e.stubs[F.F_STAT], [0]


def read_fails(k):
    def f():
        n[0] += 1
        return e.ret(1) if n[0] >= k else fr()      # (once: the card is mounted again and the file read from its start)
    return f


rs = []
for k in (1, 2, 8):
    n[0] = 0
    e.stubs[F.F_READ] = read_fails(k)
    rs.append(G.gload(PAGE)["status"])
e.stubs[F.F_READ] = fr
e.stubs[F.F_STAT] = lambda: e.ret(1)
r3 = G.gload(PAGE)["status"]
e.stubs[F.F_STAT] = fs
step(2)
check("card: no such file, the reads from the 1st, 2nd, 8th on, the look for a WAV failing: the card said, nothing touched", [r1, *rs, r3] == [CARD] * 5 and state() == KEEP0, (r1, rs, r3))


def small(room):
    low = w32(fwrig.LOW)
    uc.mem_write(fwrig.LOW, struct.pack("<I", w32(fwrig.TOP) - room))
    r = G.gload(PAGE)["status"]
    uc.mem_write(fwrig.LOW, struct.pack("<I", low))
    step(3)
    return G.STAT[r], state() == KEEP0 if r != OK else G.grid() == KEEP0[0], list(s.b.crashes)


sizes, res = [4096 * k for k in range(1, 40, 3)], []
for z in sizes:
    try:
        res.append(K.forked(small, z))
    except AssertionError as x:
        res.append(("DIED", str(x)[-300:]))
kinds = [r[0] for r in res]
k = kinds.index("OK") if "OK" in kinds else 0
check(f"room: {sizes[0] // 1024} to {sizes[-1] // 1024} KB: refused below {sizes[k] // 1024} KB, loaded from there on; the grid whole each time", k and kinds == ["ROOM"] * k + ["OK"] * (len(kinds) - k)
      and all(r[1:] == (True, []) for r in res), list(zip(sizes, res)))


# ------------------------------------------------------------------------------------------------ zones, gone WAVs
def zone_cases():
    z = C[16]
    many = [re.sub(r'row="\d+"', f'row="{i}"', z, count=1) for i in range(577)]
    a = G.STAT[G.gload(G.wrap(C[:16] + many))["status"]], state() == KEEP0
    odd = [re.sub(r'row="\d+"', f'row="{v}"', c, count=1) for v, c in zip(("x", "7", "7", "9999"), C[16:] * 2)]
    b = G.STAT[G.gload(G.wrap(C[:16] + odd))["status"]], [(i, bytes(n)[-6:]) for i, n, _ in K.zones()], [K.zones((0, 1)) == K.zones()]
    c = G.STAT[G.gload(G.wrap(C[:16] + [q.replace('asssrccol="1"', 'asssrccol="0"') for q in C[16:]]))["status"]], K.zones()
    return a, b, c, list(s.b.crashes)


a, b, c, crash = K.forked(zone_cases)
check("zones: 577: refused, nothing touched", a == ("ZONES", True), a)
check("zones: odd and double numbers: 4 zones, each in a place of its own", b[0] == "OK" and len(b[1]) == 4 and {i for i, _ in b[1]} >= {7} and b[2] == [True], b)
check("zones: of a pad that is no Multisample: left out", c == ("OK", []) and not crash, (c, crash))


def gone():
    d = swap(7, C[7].replace("s.wav", "gone.wav")).replace(b"m2.wav", b"g2.wav")
    n = [c for c in G.cells(d)]
    n[0] = K.setp(n[0], samtrigtype=0).replace("s.wav", "n.wav")
    d = G.wrap(n)
    r = G.gload(d)
    step(4)
    back = G.cells(G.gsave("again")[1]) == n
    ROWS.clear()
    K.play()
    step(4, gui=False)
    note((1, 3))
    step(20, gui=False)
    quiet = float(np.abs(K.bus_f(ROWS, *range(8))).max())
    note((0, 0))
    step(20, gui=False)
    loud = float(np.abs(K.bus_f(ROWS, *range(8))).max())
    return G.STAT[r["status"]], r["name"].decode(), r["more"], back, quiet, loud, list(s.b.crashes)


g = K.forked(gone)
check("gone: two WAVs that are not there: said, the first named, one other; the page loaded, saved again the same", g[0] == "SOME" and g[1].endswith("gone.wav") and g[2] == 1 and g[3], g)
check("gone: that pad makes no sound, another one plays", g[4] < 1e-6 and g[5] > 0.02 and not g[6], g)
check("no crash", not s.b.crashes, s.b.crashes)
K.finish_file("test_clipgrp_bad")
