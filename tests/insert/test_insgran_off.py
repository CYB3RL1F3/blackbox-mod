"""A Granular pad's Insert and Input rows (2.12) without BBEXTRA.BIN: bank 2 erased, whole firmware, noise at power-on.
- the rows are there, Insert's list says ---, INFO opens its page, all as on a Sample pad, picture for picture; the page's other rows
  and the Granular pad's other pages say what they said;
- an Insert set in the project, or turned on here: the pad's sound goes through untouched; the live input still plays through the pad,
  whole, as on a Sample pad; nothing crashes; the settings are saved as they are (they play once the file is back)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from insgranrig import INP, INS, SAMPLE, GRAN, SOURCES, Snd, loud, same
from revui import *


def ui():
    u = Pos(b2live=False)
    out, pic = [], {}
    for kind in ("sample", "granular"):
        u.show(kind, 4)
        n = u.rows()
        if INS not in n:
            return [("without bank 2 the Conf page of a Granular pad has the rows", False, [hex(x) for x in n])]
        i, seen = n[INS], []
        u.pick_row(i)
        for _ in range(60):
            if not seen or seen[-1] != u.says(i):
                seen.append(u.says(i))
            u.enc(3, 60, 3)
        at = dict(u.entries())[INS]
        u.key(0xC)
        a = u.scr(), u.names()[0], u.redrawn()
        u.key(7)
        b = u.scr()
        u.pick_row(n[INP])
        words = [u.says(n[INP])]
        for _ in range(60):
            u.enc(3, 60, 3)
            if u.says(n[INP]) != words[-1]:
                words.append(u.says(n[INP]))
        pic[kind] = seen, at, a, b, words, [u.says(k) for v, k in n.items() if v not in (0xF1, 0xA0)]
    out.append(("Insert's list: Off, then --- ", pic["granular"][0] == ["Insert: Off", "Insert: ---"], pic["granular"][0]))
    out.append(("Input's: its four", pic["granular"][4] == ["Input: " + x for x in SOURCES], pic["granular"][4]))
    out.append(("INFO: the insert's page, BACK: the Conf page", (pic["granular"][2][0], pic["granular"][3]) == (0x23, 0x1C), (hex(pic["granular"][2][0]), hex(pic["granular"][3]))))
    out.append(("... all of it as on a Sample pad, its page the same picture", pic["granular"] == pic["sample"], [a == b for a, b in zip(*pic.values())]))
    out.append(("no crash", not u.s.b.crashes, u.s.b.crashes))
    return out


def sound():
    u, out = Snd(b2live=False), []
    at = {"insfx": 1, "insmix": 1000, "fx1send": 300}
    u.pads({0: (GRAN, at, 0), 1: (GRAN, {**at, "insinput": 3}, 0), 2: (GRAN, {"insinput": 1}, 0), 3: (SAMPLE, {**at, "insinput": 3}, 0), 4: (GRAN, {**at, "insfx": 4}, 1)})
    u.line = .1
    u.catch()
    u.run(20)
    u.got.clear()
    for p in (0, 1, 3, 4):
        u.note(p)
    u.run(12)
    g = u.got
    out.append(("an Insert in the project's file: a Granular pad's grains pass untouched", all(len(g[p]) == 12 and loud([x[0] for x in g[p]]) > .05 and same([x[0] for x in g[p]],
                [x[1] for x in g[p]]) for p in (0, 4)), {p: len(v) for p, v in g.items()}))
    out.append(("the live input: with a note, the grains and the line; with none, the line", all(len(g[p]) == 12 and same([x[1] for x in g[p]], [[x[0][0] + x[2][0],
                None if x[0][1] is None else x[0][1] + x[2][1]] for x in g[p]]) and loud([x[2] for x in g[p]]) > .05 for p in (1, 2, 3)), {p: len(v) for p, v in g.items()}))
    x = u.save()
    c = re.search(r'<cell row="0" column="1" layer="0".*?</cell>', x, re.S).group(0)
    out.append(("saved as they are", ' insfx="1"' in c and ' insinput="3"' in c and ' insmix="1000"' in c, c[:200]))
    out.append(("no crash", not u.s.b.crashes, u.s.b.crashes))
    return out


for name, fn in (("screens", ui), ("sound", sound)):
    for label, ok, detail in fn():
        check(f"without bank 2, {name}: {label}", ok, detail)
done()
