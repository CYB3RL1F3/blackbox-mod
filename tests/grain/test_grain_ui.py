"""A Granular pad's Gran page and Gran+ (2.12, page2.c, grain.c): whole firmware, noise at power-on, real touches, encoders and keys.
- Gran: its six knobs where they were, FREEZE and SCAN on the two that were empty. A press on Gran again: Gran+ (PITCHRND SCALE LEVELRND
  SPACERND GLIDE; the last three places are not there), and again: Gran. The tab says which.
- A "..." box under every knob; INFO opens the MOD page with the setting's own name, BACK is that knob again. Looking writes nothing.
- Each new knob turns as stock's Grain Size does, count for count, from its end too; SCALE is a list of eight. The engine has it at the next frame.
- A CC slot turns the knob over its whole range (SCALE: the list's), the grey needles move with an LFO; both pages drawn whole again
  are the same picture; a frame with a needle that moves is no dearer than Main's.
- Every other pad's bar is as it was. Without BBEXTRA.BIN: the six knobs, one Gran."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

G = 3
cc = lambda n: f'midicc" mchan="0" ccnum="{n}'              # noqa: E731
SIX, NEW = ["GRAIN SI", "DENSITY", "SCATTER", "SPEED", "WINDOW", "PAN RND"], ["FREEZE", "SCAN"]
PLUS = ["PITCHRND", "SCALE", "LEVELRND", "SPACERND", "GLIDE"]
IDS8, IDS5 = [0x17C, 0x180, 0x17E, 0x5D, 0x5B, 0x17F, 0xA9, 0xAA], [0xAF, 0x5A, 0x9E, 0xB2, 0x116]
MODS = [("grainsizeperc", "lfo2", 0, 500), ("grainfreeze", cc(20), 0, 1000), ("grainscan", "lfo2", 1, 500), ("grainpitchrnd", "lfo2", 0, 500),
        ("grainpitchmode", cc(21), 1, 1000), ("grainscanglide", "lfo1", 2, 400)]
u = Unit(mods=MODS)
if "gr_read" not in u.e.sym:
    check("this build has the grain settings (grain.c)", False)
    done()
u.pick("granular")
u.screen(0x18)
before = u.entries()
u.press(G)
check("Gran: the six knobs where they were, FREEZE and SCAN on the two others", (u.names(), u.ids()) == (SIX + NEW, IDS8) and all(u.live(i) for i in range(8)) and
      u.bar()[1:] == (["Main", "Pos", "LFO", "Gran", "Conf"], ["Gran"]), (u.names(), u.ids(), u.bar()))
check("Gran drawn whole again: the same picture", u.pic() == u.redrawn())
lit = u.boxes()
check('its "..." boxes: lit where a slot is', lit == [(0, 0), (6, 0), (7, 1)], lit)


def info(n):
    out = []
    for i in range(n):
        u.on(u.knob(i))
        u.key(0xC)
        out.append((u.scr() == 0x13, u.title()))
        u.key(7)
        out[-1] += (u.scr(), u.sel(), u.up())
    return out


said = ["Grain Size", "Density", "Scatter", "Speed", "Window", "Grain Pan", "Freeze", "Scan"]
got = info(8)
check("INFO on each: the MOD page with its name, BACK to that knob", got == [(True, "MOD: " + n, 0x1B, i, 0) for i, n in enumerate(said)], got)
u.press(G)
check("a press on Gran again: Gran+", (u.names()[:5], u.ids()[:5], u.up()) == (PLUS, IDS5, 4) and [u.live(i) for i in range(8)] == [True] * 5 + [False] * 3 and
      u.bar()[1:] == (["Main", "Pos", "LFO", "Gran+", "Conf"], ["Gran+"]), (u.names(), u.ids(), u.up(), u.bar()))
check("Gran+ drawn whole again: the same picture", u.pic() == u.redrawn())
lit = u.boxes()
check('its "..." boxes', [x for x in lit if x[0] < 5] == [(0, 0), (1, 1), (4, 2)], lit)
said = ["Pitch Rnd", "Pitch Mode", "Level Rnd", "Spacing", "Scan Glide"]
got = info(5)
check("INFO on each: its name, BACK to that knob of Gran+", got == [(True, "MOD: " + n, 0x1B, i, 4) for i, n in enumerate(said)], got)
check("looking wrote nothing in the pad", u.entries() == before, (before, u.entries()))


# ---- turns
def turns(k):
    """knob k from its lower end: what it says after each turn; what the pad has"""
    u.on(u.knob(k))
    e = k % 4
    for _ in range(3):
        u.enc(e, -20000)
    out = [u.vals()[k]]
    for d in (200, 200, 100, 400, 2000, 20000, 20000, 20000, -400, -400, -20000, -20000, -20000, 20400):
        u.enc(e, d)
        out.append(u.vals()[k])
    return out, dict(u.entries()).get(u.ids()[k])


u.press(G)
size = turns(0)
check("(Grain Size itself: from 0 to 100 % and back)", size[0][0] == 0 and 1000 in size[0] and size[1] == size[0][-1] == 500, size)
got = [turns(k) for k in (6, 7)]
u.press(G)
got += [turns(k) for k in (0, 2, 3, 4)]
check("FREEZE, SCAN, PITCHRND, LEVELRND, SPACERND, GLIDE turn as Grain Size does, count for count, and are in the pad", all(g == size for g in got), (size, got))
g = turns(1)
check("SCALE: a list, one place each 400, its ends 0 and 7", min(g[0]) == 0 and max(g[0]) == 7 and g[1] == g[0][-1], g)


def places(k, d, n):
    """a list's knob from its first place: what it says after each of n turns by d"""
    for _ in range(4):
        u.enc(k % 4, -20000, 6)
    out = [(u.vals()[k], u.texts()[k])]
    for _ in range(n):
        u.enc(k % 4, d)
        out.append((u.vals()[k], u.texts()[k]))
    return out


g = places(1, 100, 40)
check("... its eight names, one after the other", list(dict(g).items()) == list(enumerate(["Free", "Semi", "Octave", "Fifths", "Major", "Minor", "Penta", "Shimmer"])), g)
g = [v for v, _ in places(1, 400, 4)]
u.press(0)
u.press(0)
u.on(u.knob(7))
w = [v for v, _ in places(7, 400, 4)]
check("... and it turns as the Mode of Main+'s delay does", g == w and max(g) >= 3, (g, w))
u.press(G)
if u.up() != 4:
    u.press(G)

# ---- in the engine at the next frame
pf = u.s.call(u.e.sym["pf_ensure"] | 1, u.store(), 0x9E) and u.r32(u.j3 + cvalue("J3_PF", "padfx.h")) & ~1
pad = u.cell()
at = pf + cvalue("offsetof(struct pf, gr.p)", "padfx.h") + ((pad >> 4) * 4 + (pad & 3)) * cvalue("sizeof(struct gr_pad)", "padfx.h")
base = lambda k: struct.unpack("<f", u.uc.mem_read(at + 8 * k + 4, 4))[0]                                          # noqa: E731
u.enc(2, -20000)
u.enc(2, 20400, 1)
check("a turned knob is the engine's at the frame it shows", u.vals()[2] and abs(base(8) - u.vals()[2] / 1000) < 1e-6, (u.vals(), base(8)))

# ---- CCs
o = []
for v in (0, 64, 127):
    u.midi(0xB0, 21, v)
    o.append((u.vals()[1], u.texts()[1]))
check("CC 0, 64, 127 on SCALE: its first, the middle, the last", o == [(0, "Free"), (4, "Major"), (7, "Shimmer")], o)
u.press(G)
o = []
for v in (0, 64, 127):
    u.midi(0xB0, 20, v)
    o.append(u.vals()[6])
check("CC 0, 64, 127 on FREEZE: 0, 50, 100 %", o == [0, 500, 1000], o)


# ---- the needles
def moving(blocks=3, n=36):
    seen, cost = [set() for _ in range(8)], []
    u.steps(12)                                              # (the frames of the note's start draw more, on any page)
    for _ in range(n):
        for _ in range(blocks):
            assert u.s.audio_block()
        cost += u.frames(1)
        p = u.pic()
        for i in range(8):
            x, y, w, h = u.rect(u.knob(i))
            seen[i].add(b"".join(p[(H - 1 - b) * W + max(x, 0):(H - 1 - b) * W + x + w] for b in range(max(y, 0), min(y + h, H))))
    return [len(s) for s in seen], max(cost)


r, c = KINDS["granular"][:2]
assert u.s.pad_msg(0x42, r, c, 60, 100)[0]
a, dear = moving()
check("a note, LFO 2 on Size and Scan: their grey needles move, no other knob", min(a[0], a[7]) > 5 and a[1:7] == [1] * 6, a)
u.press(G)
b, dear2 = moving()
check("... on Pitch Rnd, LFO 1 on Glide: theirs on Gran+", b[0] > 5 and b[4] > 5 and b[1:4] == [1] * 3, b)
def scale():
    """SCALE at its first place with all of MAC1 on it: the grey needle; stock's own needle at each of the last two places"""
    n = Unit(mods=[("grainpitchmode", "mod5", 0, 1000)])
    n.pick("granular")
    n.screen(0x18)
    n.press(G)
    n.press(G)
    k = n.knob(1)
    n.on(k)
    x, y, w, h = n.rect(k)
    cx, cy = x + w // 2, y + h // 2 + (0 if n.r8(k + 0x3C9) else 4)
    dial = [(H - 1 - b) * W + a for a in range(cx - 17, cx + 18) for b in range(cy - 17, cy + 18) if (a - cx) ** 2 + (b - cy) ** 2 < 16 ** 2]

    def ink(colour):
        n.frames(2)
        q = n.pic()
        return {a for a in dial if q[a] == colour}
    white = {}
    for _ in range(4):
        n.enc(1, -20000, 6)
    for _ in range(40):
        white[n.vals()[1]] = ink(15)
        n.enc(1, 100)
    for _ in range(4):
        n.enc(1, -20000, 6)
    assert n.s.call(n.e.sym["mac_set"] | 1, 0, 1000)[0]
    n.frames(40)
    return n.vals()[1], ink(22), white[7], white[6]


at, grey, last, one = scale()
check("SCALE at Free, all of MAC1 on it: its grey needle where the knob's is at Shimmer", at == 0 and len(grey) > 5 and grey <= last and not grey <= one, (at, len(grey), len(grey - last), len(grey - one)))
w = Unit(mods=[("res", "lfo2", 0, 500), ("panpos", "lfo2", 0, 500)])
w.pick("granular")
w.screen(0x18)
assert w.s.pad_msg(0x42, r, c, 60, 100)[0]
u, was = w, u
_, main = moving()
u = was
check(f"a frame: {dear:,} instructions at most on Gran, {dear2:,} on Gran+; Main with two needles: {main:,}", max(dear, dear2) <= main * 1.12, (dear, dear2, main))
for kind in ("sample", "clip", "slicer"):
    u.show(kind, 0)
    u.show(kind, 2)
    check(f"a {kind} pad: no Gran", "Gran" not in "".join(u.bar()[1]) and "Main" in u.bar()[1][0], u.bar())
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild and not w.s.b.crashes, (u.s.b.crashes, u.s.b.wild[:3]))

# ---- none
u = Unit(b2live=False, mods=MODS)
u.pick("granular")
u.screen(0x18)
u.press(G)
a = u.names()[:6], [u.live(i) for i in range(8)], u.bar()[2]
u.press(G)
check("without BBEXTRA.BIN: the six knobs, a press again changes nothing", a == (SIX, [True] * 6 + [False] * 2, ["Gran"]) and a == (u.names()[:6], [u.live(i) for i in range(8)], u.bar()[2]), a)
done()
