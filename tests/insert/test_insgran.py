"""A Granular pad's Insert and Input rows on its Conf page (2.12: patches/filter.py's tables), on the screen. Whole firmware, noise at
power-on, a Granular pad and a Sample pad with the same WAV and the same settings.
- the two rows are there, where a Sample pad has them (under Saturation, before Launch Mode), in both copies of stock's page tables;
  Color still last; nothing else of the page moved; its Gran page and every other pad kind's Conf page as before;
- the list goes through all its rows, the last one reached; a turn goes through each row's own words, as on a Sample pad, and the
  engine has the edit in the same frame (src/insert/insedit.c), whichever pad insert_tick is at;
- INFO on Insert: the insert's page, for each of the five the very picture a Sample pad has; its knobs turn, the engine has it at once;
  INFO and BACK: the Conf page again, the row selected; INFO on Input: nothing, as on a Sample pad;
- a frame of the page, its opening, a turn of the row: no dearer than a Sample pad's (which has two rows more).
Not here: the sound (test_insgran_snd.py), files, COPY, UNDO, the pad's Mode (test_insgran_file.py), no BBEXTRA (test_insgran_off.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from insgranrig import IDS, INP, INS, SET_N, SOURCES, TYPES
from revui import *

CONF, FXSCR = 4, 0x23
GRAN_PAGE = [0xDB, INS, INP, 0x93, 0x95, 0x62, 0xC4, 0x6A, 0xD0, 0xF5, 0x181]
SAMPLE_PAGE = [0xDB, 0xF1, INS, INP, 0x93, 0x95, 0x62, 0xA0, 0xC4, 0x6A, 0xD0, 0xF5, 0x181]
img, stock = open(fwrig.IMAGE, "rb").read(), open(fwrig.STOCK, "rb").read()


def table(a, d=img):
    """a page's list: its ids up to the 0 (36 places)"""
    v = struct.unpack_from("<36H", d, a - 0x08040000)
    return list(v[:v.index(0)]) if 0 in v else list(v)


got = [table(0x080EF510 + 4 * 0x48), table(0x080EEF70 + 4 * 0x48)]
check("Granular's Conf page in both copies of the tables: Saturation, Insert, Input, then stock's rows as they were, then Color", got == [GRAN_PAGE] * 2,
      [[hex(x) for x in v] for v in got])
check("... stock's own rows are all there, in stock's order", all([x for x in v if x not in (INS, INP, 0x181)] == table(a, stock) for v, a in
                                                                    zip(got, (0x080EF630, 0x080EF090))))
check("... and in the order a Sample pad has them (it has Fidelity and Poly Mode more)", GRAN_PAGE == [x for x in table(0x080EFD38) if x not in (0xF1, 0xA0)]
      and table(0x080EFD38) == SAMPLE_PAGE)
check("Granular's four other pages in the tables: stock's own come first, as they were", all(table(a + k * 0x48)[:len(v)] == v for a in (0x080EF510, 0x080EEF70)
                                                                                            for k in range(4) for v in [table(a + k * 0x48, stock)]))
if got[0] != GRAN_PAGE:
    print("  (no such rows in this build: the rest is not run)")
    fails.append("the rest")
    done()

u = Pos()
Q = {"granular": 5, "sample": 0}
BANK = u.r32(0x38800F70) + 0x56800 + 0xB000
entry = lambda kind: list(u.uc.mem_read(BANK + 8 + Q[kind] * SET_N, 3))                       # type, model, input: what the engine has
f32 = lambda a: struct.unpack("<f", u.uc.mem_read(a, 4))[0]
val = lambda i: dict(u.entries())[i]


def turned(kind, row, frames=60):
    """the row turned from its first word to its last and back, 40 a frame -> the words, whether the engine had each at once"""
    words, late = [u.says(row)], 0
    for d in (60, -60):
        for _ in range(frames):
            a = u.says(row)
            i = u.r16(u.pv + LIST + 0x40C + row * ROW)
            u.turn(3, d)
            for _ in range(3):                              # (the app takes the turn, sets it, and draws it a frame later)
                before = val(i)
                u.steps(1)
                if val(i) != before:                        # (0x80: an Off takes the pad's next block to fade out, insert.h IN_FADING)
                    now = entry(kind)[0 if i == INS else 2]
                    late += now != val(i) and not (i == INP and val(i) == 0 and now & 0x80)
            if u.says(row) != a:
                words.append(u.says(row))
    return words, late


pages, cost, seen = {}, {}, {}
for kind, want in (("sample", SAMPLE_PAGE), ("granular", GRAN_PAGE)):
    u.show(kind, CONF)
    n = u.rows()
    check(f"{kind}: its Conf page on the screen has these rows", list(n) == want and u.scr() == 0x1C, [hex(x) for x in n])
    words = [u.says(n[INS]), u.says(n[INP])]
    seen[kind] = words, u.lit()
    u.pick_row(len(n) - 1)
    last = u.says(len(n) - 1)
    check(f"{kind}: ... the last of them, Color, is reached: the list goes through all {len(n)}", last.startswith("Color:") and u.r32(u.pv + LIST + 0x986C) == len(n) - 1, last)
    for i, names in ((INS, TYPES), (INP, SOURCES)):
        u.pick_row(n[i])
        w, late = turned(kind, n[i])
        head = {INS: "Insert: ", INP: "Input: "}[i]
        way = [head + x for x in names + names[-2::-1]]
        check(f"{kind}: a turn takes {head[:-2]} through {', '.join(names)} and back; the engine has each in the frame it is set", w == way and not late, (w, late))
    u.key(0xC)
    check(f"{kind}: INFO on Input: nothing", u.scr() == 0x1C, hex(u.scr()))
    # ---- the insert's page
    pages[kind], bad = [], []
    for t in range(len(TYPES)):
        u.show(kind, CONF)
        u.pick_row(n[INS])
        for _ in range(60):
            if val(INS) >= t:
                break
            u.enc(3, 60, 3)
        u.key(0xC)
        pages[kind].append((u.scr(), u.redrawn()))
        w0 = val(IDS[3]), f32(BANK + 8 + Q[kind] * SET_N + 4)
        if t == 1:                                          # Rate, the third knob
            for _ in range(8):
                u.enc(2, 100, 2)
            w1 = val(IDS[3]), f32(BANK + 8 + Q[kind] * SET_N + 4)
            check(f"{kind}: the insert's page: a knob turned (Rate) is in the pad's settings and the engine has that very value",
                  w1[0] != w0[0] and abs(w0[1] - w0[0] / 1000) < 1e-6 and abs(w1[1] - w1[0] / 1000) < 1e-6, (w0, w1))
            for _ in range(8):
                u.enc(2, -100, 2)
            pages[kind][-1] = (u.scr(), u.redrawn(), val(IDS[3]))
        u.key(0xC if t % 2 else 7)
        if u.scr() != 0x1C or u.r32(u.pv + LIST + 0x986C) != n[INS]:
            bad.append((TYPES[t], hex(u.scr()), u.r32(u.pv + LIST + 0x986C)))
    check(f"{kind}: INFO (or BACK) from it: the Conf page, Insert still selected", not bad, bad)
    u.pick_row(n[INS])
    for _ in range(60):
        if val(INS) == 0:
            break
        u.enc(3, -60, 3)
    # ---- what it costs to draw
    u.steps(20)
    idle = max(u.frames(16))
    u.turn(3, 60)
    turn = sum(u.frames(5))
    u.show(kind, 1)
    u.turn(0, 0)
    assert u.s.call(0x0809EAEC, fwrig.APP, 0x1C, 0, 0)[0]
    cost[kind] = idle, turn, sum(u.frames(5))
check("the rows' words and the boxes of the page on both: Off, Off, a box on Pan alone", seen["sample"] == seen["granular"] == (["Insert: Off", "Input: Off"], {0x62: (0, 0, 0)}), seen)
check("the insert's page, five times: a Granular pad's is the picture a Sample pad has, every pixel", [p[0] for p in pages["granular"]] == [FXSCR] * 5
      and pages["granular"] == pages["sample"] and len({p[1] for p in pages["granular"]}) == 5, [(a[0], a == b) for a, b in zip(pages["granular"], pages["sample"])])
check(f"the Conf page's instructions, Granular (Sample): a frame {cost['granular'][0]:,} ({cost['sample'][0]:,}), a turn of Insert {cost['granular'][1]:,} "
      f"({cost['sample'][1]:,}), its opening {cost['granular'][2]:,} ({cost['sample'][2]:,})", all(a <= b * 1.03 for a, b in zip(cost["granular"], cost["sample"])), cost)
u.show("granular", 3)
check("its Gran page: the six knobs of before", u.page() == 3 and [i for k, i in enumerate(u.ids()) if u.live(k)][:6] == [0x17C, 0x180, 0x17E, 0x5D, 0x5B, 0x17F],
      [hex(i) for k, i in enumerate(u.ids()) if u.live(k)])
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
