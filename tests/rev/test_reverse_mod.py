"""A pad's Reverse (POS) as a modulation target (2.11: revmod.c), on Sample and Granular pads: whole firmware, noise at
power-on, FZ + DN.
- the rule: the slots' sum in steps of a CC (1 / 127), 1 and more = On, -1 and less = Off, else the row;
- every source at the note's start: VEL, KEY, ENV, LFO 1 / 2 / 3, EXP1 on its own pad, on pads played before and after it in the
  same block, PUMP, MOD SEQ, Mod Wheel, Pitch bend: the side it starts on is the one its first looks say, none starts over;
- live: a note turns where it is, next frame its last one's neighbour, each voice by its own VEL; a looped note outside its loop waits
  until it is in it; Loop None ends at the end it goes to; Bidirect keeps its own turns; Granular;
- a MIDI CC moves the row: 0 Off, 1 and more On; a negative Amount turns the controller round (127 Off), as Main+'s Filter; the
  row by hand turns the sounding notes, with
  or without slots; the last slot taken off: the row again;
- no slot anywhere: no state, the gate closed; what it costs;
- a slot on Reverse takes none of the eight places a pad has for its notes' slots."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 48000 * 4
LOOP = {"loopmodes": 1, "samstart": 0, "samlen": N, "loopstart": 0, "loopend": N, "polymode": 3}
ONCE = {**LOOP, "loopmodes": 0}
FROM = {**LOOP, "samstart": 48000, "samlen": N - 48000}                      # (room to go back)
R = lambda src, a=1000, sl=0: ("reverse", src, sl, a)
P = {0: ("a.wav", FROM, [R("velocity")]),
     1: ("a.wav", {**LOOP, "reverse": 1}, [R("velocity")]),
     2: ("a.wav", LOOP, [R("key")]),
     3: ("a.wav", {**LOOP, "envrel": 300}, [R("env1")]),
     4: ("a.wav", ONCE, [R("lfo3")]),                                         # LFO 3 as it is: Random, 1/4, Retrig
     5: ("a.wav", ONCE, [R("mod4")]),                                         # EXP1 on pad 1
     6: ("a.wav", ONCE, [R("mod4p7")]),                                       # EXP1 on itself
     7: ("a.wav", ONCE, [R("mod2p9")]),                                       # PUMP on pad 9
     8: ("a.wav", {**FROM, "midimode": 5}, [R("modwheel", 1000), R("pitchbend", -1000, 1)]),
     9: ("a.wav", {**FROM, "midimode": 5}, [R(("cc", 4, 20))]),
     10: ("a.wav", {**LOOP, "loopstart": 6000, "loopend": 9000, "midimode": 5}, [R(("cc", 4, 21), -1000)]),
     11: ("a.wav", {**ONCE, "cellmode": 3, "lfo2rate": 14}, [R("lfo2")]),                     # Granular
     12: ("a.wav", {**LOOP, "loopmodes": 2, "loopend": 9000, "midimode": 6}, [R("modwheel")]),
     13: ("a.wav", {**LOOP, "loopstart": 6000, "loopend": 9000, "midimode": 6}, [R("modwheel")]),
     14: ("a.wav", {**ONCE, "lfowave": 4, "lforate": 700, "lfoamount": 1000}, [R("lfo1")]),
     15: ("a.wav", FROM, [("samstart", "velocity", 0, 1)])}
u = U({"a.wav": wav(sine(N))}, P)
s0 = u.gate()
check("sixteen pads, slots on Reverse on fifteen: bound, the gate open, the CC's two are the row's", u.gate() == 4 and
      u.r16(u.rv("pads")) == 0x79FF and u.r16(u.rv("held")) == 0x7FFF, (u.gate(), hex(u.r16(u.rv("pads"))), hex(u.r16(u.rv("held")))))
AGE, SIDE, NUM = u.rv("age"), u.rv("side"), u.rv("num")
over = [0]
u.uc.hook_add(UC_HOOK_CODE, lambda *_: over.__setitem__(0, over[0] + 1), begin=u.sym["start_over"] & ~1, end=u.sym["start_over"] & ~1)
u.uc.ctl_flush_tb()


def play(p, notes, n, at={}, k=128):
    """n blocks of pad p; notes {block: [(note, velocity)]}, at {block: a call before it} -> each block, {note's number: (way, place)}"""
    o = []
    for b in range(n):
        for x in notes.get(b, ()):
            u.note(*x, p=p)
        if b in at:
            at[b]()
        u.block()
        o.append({u.r32(v + 8): (u.way(v), u.pos(v)) for v in u.voices(p)})
    return o


def first(p, note=60, vel=127, n=6, at={}):
    """a note of pad p: its way block by block, how many started over"""
    o = play(p, {0: [(note, vel)]}, n, at)
    return "".join(str(next(iter(x.values()))[0]) if x else "." for x in o), over[0]


# ---- the start
got = {(p, a, b): forked(first, p, a, b) for p, a, b in ((0, 60, 127), (0, 60, 100), (0, 60, 40), (1, 60, 127), (1, 60, 100), (1, 60, 40), (2, 61, 90), (2, 60, 90), (2, 59, 90),
                                                         (15, 60, 127))}
want = {(0, 60, 127): 1, (0, 60, 100): 0, (0, 60, 40): 0, (1, 60, 127): 1, (1, 60, 100): 1, (1, 60, 40): 0, (2, 61, 90): 1, (2, 60, 90): 0, (2, 59, 90): 0, (15, 60, 127): 0}
check("VEL: On over 100, a row that is On goes Off under 100, the row at 100; KEY: On over note 60", got == {k: (str(v) * 6, 0) for k, v in want.items()}, got)
g = forked(first, 3, 60, 100, 12)
check("ENV: On from the start", g == ("1" * 12, 0), g)


def draws(p, n=14, gap=10):
    """n notes of a pad whose LFO starts again with each: the way each starts, and all it did until the next"""
    o = []
    for i in range(n):
        x = play(p, {0: [(60, 100)]}, gap)
        num = max(k for y in x for k in y)
        o.append("".join(str(y[num][0]) for y in x if num in y))
    return o, over[0]


g, n = forked(draws, 4)
check("LFO 3 Random, Retrig: fourteen notes, each on the side its own draw says from its first frame, both sides drawn, none started over",
      all(len(set(x)) == 1 and len(x) >= 9 for x in g) and {x[0] for x in g} == {"0", "1"} and not n, (g, n))
g = forked(first, 14, 60, 100, 8)
check("LFO 1 (a sine: 0 at the note's first block): On from there, where it goes", g == ("1" * 8, 0), g)


def both(pads, p, n=8):
    for q in pads:
        u.note(60, 100, p=q)
    return first(p, 60, 100, n)


g = {k: forked(both, *v) for k, v in {"own": ((), 6), "pad 1 before": ((0,), 5), "without its pad": ((), 5), "pad 9 after": ((8,), 7)}.items()}
check("EXP1 on its own pad, on pad 1 and PUMP on pad 9 hit in the same block: On from the first block; not hit: Off",
      g == {"own": ("1" * 8, 0), "pad 1 before": ("1" * 8, 0), "without its pad": ("0" * 8, 0), "pad 9 after": ("1" * 8, 0)}, g)

# ---- live
wheel = lambda ch, v: lambda: (u.midi(0xB0 | ch, 1, v), u.steps(1))[0]
bend = lambda ch, v: lambda: (u.midi(0xE0 | ch, v & 127, v >> 7), u.steps(1))[0]


def turns(p, ch, n=40, notes=None, at=None):
    return play(p, notes or {0: [(60, 100)]}, n, at or {8: wheel(ch, 1), 16: wheel(ch, 0), 24: wheel(ch, 127), 32: wheel(ch, 0)})


o = forked(turns, 8, 4)
way = "".join(str(x[max(x)][0]) if x else "." for x in o)
pos = [x[max(x)][1] for x in o if x]
step = [b - a for a, b in zip(pos, pos[1:])]
flat = sorted({(way[i + 1], step[i]) for i in range(len(step)) if way[i] == way[i + 1]})
check("Mod Wheel 0, 1, 0, 127, 0 under a looped note: it turns each time, from the place it is at",
      re.fullmatch("0{6,}1{6,}0{6,}1{6,}0{4,}", way) and all(abs(d) <= 129 for d in step) and flat and all((w == "1") == (d < 0) for w, d in flat), (way, flat))
o = forked(turns, 8, 4, 26, None, {8: bend(4, 0), 16: bend(4, 8192)})
way = "".join(str(x[max(x)][0]) if x else "." for x in o)
check("Pitch bend down, its Amount -100 %: On; back in the middle: Off", re.fullmatch("0{6,}1{6,}0{6,}", way), way)


def chord():
    return play(0, {0: [(60, 127), (64, 40), (67, 110)]}, 8)


o = forked(chord)
check("a chord by VEL: each voice its own way", [w for w, _ in (o[-1][k] for k in sorted(o[-1]))] == [1, 0, 1], o[-1])


def waits(p, m):
    o = play(p, {0: [(60, 100)]}, 70, {4: lambda: (u.midi(*m), u.steps(1))})
    return [x[max(x)] for x in o], u.r16(u.rv("pads")) >> p & 1


for what, p, m, bound in (("the Mod Wheel", 13, (0xB5, 1, 127), 1), ("a CC (the row's: no slot bound)", 10, (0xB4, 21, 5), 0)):
    o, b = forked(waits, p, m)
    i = next((k for k, x in enumerate(o) if x[0]), 0)
    check(f"a note before its loop, asked to turn by {what}: goes on to the loop, turns once in it, then stays in it",
          45 <= i <= 50 and o[i - 1][1] >= 6000 - 129 and all(6000 - 200 <= y <= 9000 for _, y in o[i:]) and b == bound,
          (i, o[max(0, i - 2):i + 3], o[-3:], b))


def ends():
    u.w32(u.A(4) + 0x104, 12000)                              # (a second: Length)
    o = play(4, {0: [(60, 100)]}, 400)
    return [x[min(x)] if x else None for x in o]


runs = [forked(ends) for _ in range(1)]
o = runs[0]
last = next((k for k, x in enumerate(o) if x is None), 0)
check("Loop None under LFO 3: the note ends at the end it goes to, Start or the End",
      last and (o[last - 1][1] <= 300 if o[last - 1][0] else o[last - 1][1] >= 12000 - 300), (last, o[last - 2:last]))


def bounce():
    o = play(12, {0: [(60, 100)]}, 200, {20: wheel(5, 127), 30: wheel(5, 0)})
    return [x[max(x)] for x in o]


o = forked(bounce)
way = "".join(str(w) for w, _ in o)
check("Bidirect: On turns the leg that plays, Off turns it again, its own turns stay, inside its loop",
      re.match("0{18,22}1{8,12}0", way) and way[60:].count("01") >= 1 and way[60:].count("10") >= 1 and all(-200 <= y <= 9200 for _, y in o), way)


def grains():
    n, w = 0, []
    for _ in range(8):
        x = play(11, {0: [(60, 100)]}, 24)
        k = max(i for y in x for i in y)
        w.append("".join(str(y[k][0]) for y in x if k in y))
    return w, over[0], u.r8(u.A(11) + 0x589)


w, n, gr = forked(grains)
check("a Granular pad under LFO 2: it turns too", gr == 1 and any("01" in x or "10" in x for x in w), (w, gr))

# ---- the CC and the hand
row = lambda p: u.s.call(0x08093E9C, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, REV)[1]


def cc(p, num, vals, n=3):
    o = []
    u.note(60, 100, p=p)
    u.steps(n)
    for v in vals:
        u.midi(0xB4, num, v)
        u.steps(4)
        o.append((row(p), u.byte(p), u.way(u.voices(p)[0])))
    return o


g = forked(cc, 9, 20, (1, 0, 127, 64, 0)), forked(cc, 10, 21, (1, 127, 0, 127, 64), 60)
check("a CC: 0 Off, 1 and more On, the row, the next note and the sounding one; Amount -100 %: 127 Off, below it On",
      g == ([(1, 1, 1), (0, 0, 0), (1, 1, 1), (1, 1, 1), (0, 0, 0)], [(1, 1, 1), (0, 0, 0), (1, 1, 1), (0, 0, 0), (1, 1, 1)]), g)


def hand(p, lm=None):
    if lm is not None:
        u.w32(u.A(p) + 0x108, lm)
    o = play(p, {0: [(60, 100)]}, 24, {8: lambda: u.set(p, REV, 1), 16: lambda: u.set(p, REV, 0)})
    w = "".join(str(x[max(x)][0]) if x else "." for x in o)
    d = [b[max(b)][1] - a[max(a)][1] for a, b in zip(o, o[1:]) if a and b]
    return w, max(map(abs, d))


g = [forked(hand, 15, lm) for lm in (0, 1, 2)] + [forked(hand, 0)]
check("the row by hand, Loop None, Forward and Bidirect, no slot on it: the sounding note turns where it is, and back",
      all(re.fullmatch("0{8}1{8}0{8}", w) and d <= 129 for w, d in g[:3]), g)
check("...a pad with slots (VEL at 100: the row decides): in the next block", re.fullmatch("0{8,9}1{7,9}0{6,8}", g[3][0]) and g[3][1] <= 129, g[3])

# ---- taken off
def off():
    u.note(60, 127, p=0)
    u.steps(4)
    a = u.way(u.voices(0)[0]), u.byte(0)
    for p in range(16):
        u.uc.mem_write(APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30 + 0x14, struct.pack("<H", 0))
    u.steps(40)
    m = u.s.call(u.sym["master_block_b2"] | 1)[1]
    return a, (u.way(u.voices(0)[0]), u.byte(0)), u.gate(), u.r16(u.rv("pads")), u.r32(m + 0x56800 + 8), u.r32(u.j3() + cvalue("J3_SEQSRC", "j3.h"))


g = forked(off)
check("every slot taken off: the note and the pad as the row says, the gate shut, no LFO, no MOD SEQ state left running", g == ((1, 1), (0, 0), 0, 0, 0, 0), g)


def multi(p):
    """turned by its slot, then Multisample On: the notes after it -> (the first one's way, Multisample is on, each new one's way)"""
    was, ways = first(p, vel=127)[0], []
    u.set(p, 0xEA, 1)
    u.steps(4)
    for v in (127, 40, 127):
        o = play(p, {0: [(60, v)]}, 6)
        n = max(k for x in o for k in x)                                       # (the notes before it still ring)
        ways.append("".join(str(x[n][0]) for x in o if n in x))
    return was, u.r8(u.A(p) + 0x574), ways


g = [forked(multi, p) for p in (0, 1)]
check("Multisample On after a note its slot turned: the row's way at any velocity, Off and On",
      g == [("1" * 6, 1, ["0" * 6] * 3), ("1" * 6, 1, ["1" * 6] * 3)], g)
places = lambda p: u.r32(u.A(p) + 0x54C)
check("a slot on Reverse is out of the pad's eight places for its notes' slots; another's is there", places(4) == 0 and places(15) == 1, [places(p) for p in range(16)])

# ---- what it costs
def cost(p, notes):
    for k in range(notes):
        u.note(48 + 5 * k, 127, p=p)
    u.block()
    u.count("rv_block")
    for _ in range(64):
        u.block(disk=False)
    f = u.fn["rv_block"]
    return sum(f) // len(f), max(f)


g = {k: forked(cost, 0, k) for k in (0, 1, 4)}
print("   rv_block with fifteen pads bound, a block, mean and most:", g)
check("fifteen pads with slots: 2,300 instructions a block at most with none sounding, 170 a voice more", g[0][0] <= 2300 and g[1][0] - g[0][0] <= 200 and g[4][0] - g[0][0] <= 800, g)

# ---- none
v = U({"a.wav": wav(sine(N))}, {0: ("a.wav", LOOP, [("samstart", "velocity", 0, 1), ("panpos", "lfo2", 0, 300)])})
v.note()
v.steps(8)
check("no slot on Reverse: no state, the gate shut", v.pf() == 0 and v.gate() == 0, (hex(v.pf()), v.gate()))
v = U({"a.wav": wav(sine(N))}, {0: ("a.wav", {**ONCE, "reverse": 1}, [R("velocity", -1000)]), 1: ("a.wav", ONCE, [])}, b2=False)
v.note(60, 127)
v.note(60, 127, p=1)
v.steps(4)
g = [v.way(v.voices(p)[0]) for p in (0, 1)]
v.set(1, REV, 1)
v.steps(4)
g += [v.way(v.voices(1)[0]), v.byte(1)]
check("without BBEXTRA.BIN: the row alone; a tap is the next note's, the sounding one plays on", g == [1, 0, 0, 1], g)
done()
