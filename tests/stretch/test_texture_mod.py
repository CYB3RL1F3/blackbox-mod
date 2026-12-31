"""The slots on Texture's Grain Size and Scatter (2.12: txmod.c): whole firmware, noise at power-on, the transport on.
- VEL KEY ENV LFO LFO2 LFO3 MODW PTCH, EXP1 of another pad, MAC1 .. MAC4: each moves what a grain is born with, by its law, and not the knob;
  MVOL, MPAN and a CC turn the knob itself; a Slicer's too, each note's own VEL from its first grain on;
- a grain keeps what it was born with: LFOs over the whole range of both give no hole and no click; a macro turned while it plays: heard;
- a pad without a slot: none of it runs. The slots taken off while it plays: the knobs again, the gate falls."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from spdrig import *

SIZE, SCAT, STRETCH = 0x6F, 0x12C, 0x14C
TX = {**CLIP, "stretch": 4, "clipspeed": 2, "beatcount": 2, "midimode": 5, "envattack": 0, "envsus": 1000, "lfowave": 6, "lforate": 900, "lfoamount": 1000, "lfo2wave": 6, "lfo2rate": 12, "lfo2trig": 1,
      "lfo3wave": 2, "lfo3rate": 12}
AT = {"clipsize": 20, "clipscat": 100}
SRC = ["velocity", "key", "env1", "lfo1", "lfo2", "lfo3", "modwheel", "pitchbend", "midivol", "midipan", ("cc", 4, 20), "mod5", "mod6", "mod7", "mod1p6"]
MACS = (250, 500, 750, 1000)
S1 = lambda s: [("clipsize", s, 0, 800), ("clipscat", s, 1, 1000)]
SLICER = {"cellmode": 2, "loopmode": 0, "slicersync": 1, "quantsize": 0, "clipspeed": 5, "slices": [0, 12000, 24000, 36000]}
u = Clips({"a.wav": wav(sine(2 * L, F0, 0.4))}, {})


def start(pads, macs=(0, 0, 0, 0)):
    x = u.project(pads)
    assert x.count('eqbypass="0"/>') == 1
    u.load(x.replace('eqbypass="0"/>', 'eqbypass="0" ' + " ".join(f'macro{k + 1}="{m}"' for k, m in enumerate(macs)) + "/>"))
    u.play()


def life(pads, macs, fn, *a):
    start(pads, macs)
    return fn(*a)


store = lambda p, i: u.s.call(0x08093E9C, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, i)[1]
tx = lambda k: u.r16(u.pf() + cvalue(f"offsetof(struct pf, tx.{k})", "padfx.h"))


# ---- 1. the sources
def sources():
    born = Grains(u, u.part)
    for d in ((0xB4, 1, 100), (0xE4, 0, 96), (0xB4, 7, 80), (0xB4, 10, 90), (0xB4, 20, 64)):
        u.midi(*d)
        u.steps(4)
    for p in range(len(SRC)):
        u.note(72, 120, p=p)
    seen, notes = [set() for _ in SRC], []
    for b in range(150):
        u.steps(1)
        for p in range(len(SRC)):
            g = born(p)
            if g:
                seen[p].add(g[:2])
    for v in (110, 127, 90):                                 # a Slicer's notes: its VEL, in the note's own first blocks
        u.note(37, v, p=15)
        o = set()
        for b in range(40):
            u.steps(1)
            g = born(15)
            if g and g[2] < 40 * 128:
                o.add(g[:2])
            if b == 1:
                o.clear()
        notes.append(sorted(o))
    return [(sorted(seen[p]), store(p, SIZE), store(p, SCAT)) for p in range(len(SRC))], notes, u.gate(), tx("used"), u.s.b.crashes


got, notes, gate, used, bad = forked(life, {**{p: ("a.wav", {**TX, **AT}, S1(s)) for p, s in enumerate(SRC)}, 15: ("a.wav", {**TX, **SLICER, **AT}, S1("velocity"))}, MACS, sources)
law = lambda x: (int(min(max(10 / 190 + 0.8 * x, 0), 1) * 190 + 10.5), int(min(max(0.1 + x, 0), 1) * 1000 + 0.5))
near = lambda a, b: abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1
now = dict(zip(map(str, SRC), got))
ONE = {"velocity": 0.2, "key": 0.2, "env1": 1.0, "modwheel": 100 * 128 / 16383, "pitchbend": 0.5, "mod5": 0.25, "mod6": 0.5, "mod7": 0.75}
bad1 = {s: now[s] for s, x in ONE.items() if not (len(now[s][0]) == 1 and near(now[s][0][0], law(x)) and now[s][1:] == (20, 100))}
check("VEL, KEY, ENV, MODW, PTCH, MAC1 .. MAC3: both, each by its law; the knobs stay", not bad1, bad1)
check("LFO and LFO2, squares: 100 % and 0, nothing between; LFO3, a triangle: all the way", now["lfo1"][0] == now["lfo2"][0] == [(10, 0), law(1)] and len(now["lfo3"][0]) > 4 and now["lfo3"][0][-1][0] - now["lfo3"][0][0][0] > 100 and
      all(now[s][1:] == (20, 100) for s in ("lfo1", "lfo2", "lfo3")), [now[s] for s in ("lfo1", "lfo2", "lfo3")])
check("another pad's envelope (EXP1 of pad 6): heard", len(now["mod1p6"][0]) > 2 and max(now["mod1p6"][0])[0] > 140, now["mod1p6"])
KNOB = {"midivol": (129, 627), "midipan": (144, 706), str(("cc", 4, 20)): (105, 500)}
check("MVOL, MPAN, a CC: they turn the knobs themselves, over the whole range of each", all(now[s] == ([v], *v) for s, v in KNOB.items()), {s: now[s] for s in KNOB})
check("a Slicer: each note by its own VEL", len(notes) == 3 and all(len(o) == 1 and near(o[0], law((v - 100) / 100)) for o, v in zip(notes, (110, 127, 90))), (notes, [law((v - 100) / 100) for v in (110, 127, 90)]))
check("the gate: Texture's bits, no macro's; no pad of a CC in it; no crash", gate == 96 and used == 0xF8FF and not bad, (gate, hex(used), bad))


# ---- 2. it plays
LFOS = [("clipsize", "lfo3", 0, 1000), ("clipscat", "lfo2", 0, 1000)]
PLAY = {0: ("a.wav", {**TX, "clipsize": 60}, LFOS), 1: ("a.wav", {**TX, "clipsize": 60}, []), 2: ("a.wav", {**TX, "clipsize": 10, "clipscat": 0}, [("clipsize", "mod5", 0, 1000), ("clipscat", "mod5", 1, 1000)])}


def sound(p):
    o = u.run(330, {0: lambda: u.note(60, p=p)})
    x = max((c[2] for c in spawns(u.got, p)), key=len)[:36000]
    e = 20 * np.log10(np.sqrt((x[:len(x) // 480 * 480].reshape(-1, 480) ** 2).mean(1)) + 1e-9)
    b = {g[0] for g in u.got if g[1] == p}
    return len(o), len(x), float(e.min()), float(e.max()), float(np.abs(np.diff(x, 2)).max() / (0.4 * (2 * np.pi * F0 / 48000) ** 2)), len(set(range(min(b), max(b) + 1)) - b), u.s.b.crashes


def macro():
    born, m, o = Grains(u, u.part), u.sym["mac_set"] | 1, []
    u.steps(330)                                             # (the rig's faked card change stops every note once, late after a load)
    u.note(60, p=2)
    u.steps(60)
    a = born(2)[:2], u.gate()
    assert u.s.call(m, 0, 1000)[0]
    for _ in range(120):
        u.steps(1)
        o.append(born(2)[:2])
    b = u.gate()
    at = APP + 0x1840 + 2 * 0x30                             # the slots taken off
    u.uc.mem_write(at + 0x14, b"\0\0")
    u.steps(60)
    c = born(2)[:2], tx("used"), tx("req"), u.r32(u.pf() + cvalue("offsetof(struct pf, tx.p)", "padfx.h") + 2 * cvalue("sizeof(struct txm_pad)", "padfx.h") + cvalue("offsetof(struct txm_pad, mods)", "padfx.h")) & 0xFFFF
    return a, sorted(set(o), key=o.index), b, c


def none():
    """instructions of the slots' own code in a pad's life without one"""
    u.uc.mem_write(APP + 0x1840 + 0x14, b"\0\0")             # (pad 1's and 3's slots off)
    u.uc.mem_write(APP + 0x1840 + 0x60 + 0x14, b"\0\0")
    u.steps(80)
    g = u.gate()
    u.count("txm_now", "txm_block", "str_read_b2")
    u.run(200, {0: lambda: u.note(60, p=1)})
    return g, len(u.fn["txm_now"]), len(u.fn["txm_block"]), len(u.fn["str_read_b2"]) > 100


def played(): return forked(sound, 0), forked(sound, 1), forked(macro), forked(none)


a, b, m, z = forked(life, PLAY, (0, 0, 0, 0), played)
check("LFO3 on Grain Size and LFO2 on Scatter, 100 %: the level of the plain one, no hole, no click", len(a) == len(b) == 7 and a[1] == b[1] and a[2] > b[2] - 3 and a[3] < b[3] + 2 and a[4] < max(26, 1.3 * b[4]) and
      a[5] == 0 and not a[6], (a, b))
check("MAC1 turned under a note: the next grains have it, one way, to the top; at rest again the gate is Texture's alone", m[0] == ((10, 0), 96) and m[1] == sorted(m[1]) and len(m[1]) > 3 and m[1][-1] == (200, 1000) and m[2] == 96, m)
check("the slots taken off while it plays: the knobs again, nothing left of them", m[3] == ((10, 0), 1, 0, 0), m[3])
check("no slot on any pad: the gate's bit is down, none of it runs", z == (32, 0, 0, True), z)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
