"""MAC1 .. MAC4 (2.12) without BBEXTRA.BIN: everything is as in CYBER2.11 without it. The whole firmware, noise at power-on, real touches.
- Mixer, Mute, Solo: the same pixels at each stop, notes, pads tapped, the four knobs, fingers on the side strips included; Level and Pan
  end where they did.
- No Source list has the four: a pad's 17 names, the Delay's 7.
- A project with macros opens: its slots on them are silent (the pads sound as without a slot, and as in 2.11), are kept and saved under
  their names mod5 .. mod8; the values are left out. Then with BBEXTRA.BIN: the slots play.
The pictures and sounds of CYBER2.11: this script on its tree (python test_macro_off.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from macrig import *

PIN = sys.argv[1:] == ["pin"]
u = Screen(b2live=False)
if not u.here and not PIN:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    done()
S4 = [(1, 111, 30, 109), (1, 1, 30, 109), (288, 111, 30, 109), (288, 1, 30, 109)]
sha = lambda b: hashlib.sha256(b).hexdigest()[:12]
KNOBS = lambda: [[u.padval(p, i) for i in (0x04, 0x62)] for p in range(9)]


def slotted(x, on):
    """the rig's project; slots on the four on six kinds of pad, their values"""
    if not on:
        return x
    for (r, c), d, k in (((0, 0), "pitch", 0), ((0, 1), "gaindb", 1), ((0, 2), "panpos", 2), ((0, 3), "gaindb", 3), ((1, 1), "pitch", 0), ((1, 2), "fx1send", 1)):
        m = re.search(rf'<cell row="{r}" column="{c}" layer="0".*?(?=<slices)', x, re.S).group(0)
        x = x.replace(m, m + f'<modsource dest="{d}" src="mod{5 + k}" slot="1" amount="700"/>\n')
    return fxcell(x, EQ, {"macro1": 1000, "macro2": 500, "macro4": 30}, [("macro1", "modwheel", 0, 1000)])


def tour():
    out = []
    u.load(slotted(u.xml, 1))
    u.screen(2)
    for at in ("the Mixer", "Mute", "Solo", "the Mixer again"):
        u.mixer()
        out.append((at, sha(u.pic())))
        for p in range(8):
            u.s.pad_msg(0x42, p >> 2, p & 3, 60, 100)
        u.steps(9)
        u.on(u.mix + CELLS(1, 2))
        out.append((at + ", playing, a pad tapped", sha(u.pic())))
        for x, y, w, h in S4:
            u.tap(x + w // 2, y + 60)
            u.tap(x + w // 2, y + 8)
            u.finger(1, (x + w // 2, y + 30), 2)
            u.finger(1, (x + w // 2, y + 90), 2)
            u.finger(1, None, 2)
        for k, d in enumerate((-2600, 1900, 900, 1300)):
            u.enc(k, d)
        u.steps(20)
        out.append((at + ", its strips touched, the knobs turned", sha(u.pic())))
    return out, KNOBS(), u.scr()


def sound(on):
    u.load(slotted(u.xml, on))
    for p in range(8):
        u.s.pad_msg(0x42, p >> 2, p & 3, 60 if p != 3 else 36, 100)
    h = hashlib.sha256()
    for _ in range(80):
        assert u.s.audio_block()
        h.update(u.s.out())
    return h.hexdigest()[:16]


def lists():
    reg = lambda i: u.r32(0x2401F4FC) + i * 28
    names = lambda i: [u.cstr(u.r32(u.r32(reg(i) + 8) + 4 * k)) for k in range(u.r32(reg(i) + 12))]
    u.load(slotted(u.xml, 1))
    u.show("sample", 0, 0)
    u.on(u.knob(0))
    u.key(0xC)
    a = u.scr(), names(0x53), names(0x54)
    ran, one, x = u.s.save_project()
    assert ran and one
    x = x.decode()
    return a, sorted(re.findall(r'dest="(\w+)" src="(mod[5-8])" slot="1" amount="700"', x)), "macro" in x, x


if PIN:
    print("WAS =", repr((par(tour, [()])[0], par(sound, [(0,)])[0])))
    sys.exit()
WAS = (([("the Mixer", "ac13b8852a58"), ("the Mixer, playing, a pad tapped", "49b1281382b1"), ("the Mixer, its strips touched, the knobs turned", "26647d13c8f4"),
         ("Mute", "e2a30ebe2333"), ("Mute, playing, a pad tapped", "3371f4a20244"), ("Mute, its strips touched, the knobs turned", "959bfcf6368a"),
         ("Solo", "4ef1d9c6221a"), ("Solo, playing, a pad tapped", "127d9a8a8903"), ("Solo, its strips touched, the knobs turned", "afa8a6ee989d"),
         ("the Mixer again", "1ec9cb22c0d8"), ("the Mixer again, playing, a pad tapped", "82895479cf9f"),
         ("the Mixer again, its strips touched, the knobs turned", "5141c0ab2980")],
        [[-6000, 0], [-6000, 0], [-6000, 0], [-6000, 0], [-6000, 0], [-6000, 0], [-14400, 310], [-6000, 0], [0, 0]], 0x2E), "0ccd889fdeb56962")
got = par(tour, [()])[0]
check(f"Mixer, Mute, Solo without BBEXTRA.BIN: every pixel is 2.11's at {len(WAS[0][0])} stops, the strips too, fingers on them", got[0] == WAS[0][0],
      [a for a, b in zip(got[0], WAS[0][0]) if a != b])
check("...the pads' Level and Pan after the knobs: 2.11's, the Mixer up", got[1:] == WAS[0][1:], (got[1:], WAS[0][1:]))
a, b = par(sound, [(0,), (1,)])
check("a project with macros at 100 %: its pads sound as without their slots, and as in 2.11, to the bit", a == b == WAS[1], (a, b, WAS[1]))
(scr, pad, fx), kept, macro, x = par(lists, [()])[0]
check("the Source lists: a pad's 17, the Delay's 7, none of the four", scr == 0x13 and len(pad) == 17 and len(fx) == 7 and not any(n.startswith("MAC") for n in pad + fx), (scr, pad, fx))
check("saved there: the pads' slots under their names, no macro's value", len(kept) == 6 and {s for _, s in kept} == {"mod5", "mod6", "mod7", "mod8"} and not macro, (kept, macro))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
u = Screen()


def back():
    u.load(x)
    v0 = u.row2()
    u.s.call(u.e.sym["mac_set"] | 1, 0, 1000)
    u.steps(40)
    return v0, u.heard(0)


v, h = par(back, [()])[0]
check("that file opened with BBEXTRA.BIN: the macros at 0, turned they are heard", v == [0] * 4 and h == 1.0, (v, h))
done()
