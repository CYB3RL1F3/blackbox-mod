"""What turns a Clip's Reverse, and a Slicer's Direction (2.11: revmod.c rv_side, ccabs.c): whole firmware, noise at power-on,
FZ + DN, the transport on.
- VEL, KEY, ENV, LFO 1, EXP1 on its own pad: a Clip is right from the note's first frame; LFO 3 Random: both ways, at the start and
  while it plays; Amount below 0 on a row that is On: Off;
- a CC moves the Clip's row: 0 Off, 1 and more On; what plays turns with it."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 24000
FL = UP(N)
H = {**CLIP, "gaindb": -18000}
R = lambda src, a=1000: [("reverse", src, 0, a)]
P = {"VEL": R("velocity"), "KEY": R("key"), "ENV": R("env1"), "LFO 1 from its top": R("lfo1"), "LFO 1 from its bottom": R("lfo1"), "EXP1 on its own pad": R("mod4p6"),
     "VEL -100 %, On": R("velocity", -1000), "LFO 3": R("lfo3"), "CC": R(("cc", 4, 20))}
MORE = {"LFO 1 from its top": {"lfowave": 0, "lforate": 700, "lfoamount": 1000}, "LFO 1 from its bottom": {"lfowave": 1, "lforate": 700, "lfoamount": 1000}, "VEL -100 %, On": {"cliprev": 1},
        "LFO 3": {"lfo3rate": 12}, "CC": {"midimode": 5}}
AT = {k: i for i, k in enumerate(P)}
u = Clips({"n.wav": UPWAV(N)}, {AT[k]: ("n.wav", {**H, **MORE.get(k, {})}, m) for k, m in P.items()})
u.play()
u.run(24)


def first(k, note):
    """by the note's first sample (at another pitch stock's reader begins a frame further)"""
    i = frames(u.go(AT[k], 40, note=note)[0]["x"][:1])[0]
    return "F" if i in (0, 1) else "R" if i in (N - 1, N - 2) else "?"


one = lambda k, vel=100: forked(lambda: starts(u.go(AT[k], 40, vel=vel), FL))
g = {"VEL 100": one("VEL"), "VEL 102": one("VEL", 102), "VEL 90": one("VEL", 90), "KEY 60": forked(first, "KEY", 60), "KEY 72": forked(first, "KEY", 72),
     "VEL 127, -100 %, On": one("VEL -100 %, On", 127), "VEL 100, -100 %, On": one("VEL -100 %, On"),
     **{k: one(k) for k in ("ENV", "LFO 1 from its top", "LFO 1 from its bottom", "EXP1 on its own pad")}}
FWD = ("VEL 100", "VEL 90", "KEY 60", "VEL 127, -100 %, On", "LFO 1 from its bottom")
check("VEL, KEY, ENV, LFO 1, EXP1 on its own pad: a clip goes its way from the note's first frame", g == {k: "F" if k in FWD else "R" for k in g}, g)


def lfo():
    o = []
    for k in range(5):
        w = [w for _, w in ways(u.go(AT["LFO 3"], 200))]
        o.append((w[0], sum(a != b for a, b in zip(w, w[1:]))))
        u.run(130, {0: lambda: u.note(60, 0, p=AT["LFO 3"], on=0)})
    return o


g = forked(lfo)
check("LFO 3 Random, 1/16: both ways, also at the start, turning while it plays", {w[0] for w in g} == {0, 1} and sum(w[1] for w in g) >= 4, g)


def cc():
    o, p = [], AT["CC"]
    for v in (1, 0, 64):
        u.midi(0xB4, 20, v)
        u.steps(3)
        o.append((starts(u.go(p, 60), FL), u.s.call(0x08093E9C, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, CREV)[1]))
        u.run(200, {0: lambda: u.note(60, 0, p=p, on=0)})
    return o


def turns():
    u.gui = True
    st = u.go(AT["CC"], 300, {100: lambda: u.midi(0xB4, 20, 9), 200: lambda: u.midi(0xB4, 20, 0)})
    return min(like(st, [(0, 0), (100 + a, 1), (200 + b, 0)], FL)[0] for a in range(3) for b in range(3))


g = forked(cc), forked(turns)
check("a CC: 1 is On, 0 Off, 64 On; the Clip's row says it; while it plays the clip turns, two blocks later at most", g == ([("R", 1), ("F", 0), ("R", 1)], 0), g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
