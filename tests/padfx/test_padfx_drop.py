"""What stops a pad delay's old repeats, and what does not (padfx.c look -> struct pf's `drop`, which the sound part takes): whole
firmware, noise at power-on, the app's own messages, real files.
- the pad cleared, cut, pasted over, given a .clip, another WAV, a new recording: that pad's go, that frame, no other's; on Sample,
  Clip, Slicer, Granular, Oscillator and Wavetable pads, and on one whose store is full;
- another project picked on the Projects screen (the app's own door), New: all sixteen pads' go, whatever is on them;
- a setting turned, a slot set or taken off, a pad's Mode, a copy, a save, a note, another screen: they ring on;
- WAV on an Oscillator pad, New Rec: the pad's nine settings and their slots stay with it."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from padfxrig import *

FULL = {"pfcutoff": 250, "pfilter": 2, "pdsend": 700, "pdtype": 2}
SL = [("pfcutoff", "lfo2", 0, 500)]
NAME = ["Sample", "Clip", "Slicer", "Granular", "Oscillator", "Wavetable", "a pad with nothing but these", "Sample, full"]
KIND = [(0, FULL, SL, 0), (1, FULL, SL, 1), (2, FULL, SL, 2), (3, FULL, SL, 3), (0, {**FULL, "oscshape": 1}, SL, None),
        (0, {**FULL, "wtwave": 2}, SL, None), (0, FULL, [], None),
        (2, {**FULL, **{f"slicedir{k}": 0x5555 for k in range(8)}, "pfres": 1, "pfmode": 1, "pddiv": 1, "pdfeedback": 1, "pdtype": 2, "pdtime": 1}, SL, 1)]
KINDS = {p: KIND[p & 7] for p in range(16)}
KINDS[8] = (0, {}, [], 1)                       # (a pad with none of them; the second Sample is 0)
SAMPLE, WAVE, OSC = 0, 5, 4
bit = lambda *p: sum(1 << i for i in p)
u = Unit()


def go(f, *a, n=8, **k):
    """the pads dropped by f, in its own frame and in the n after it"""
    u.drop()
    f(*a, **k)
    first = u.drop()
    late = 0
    for _ in range(n):
        u.steps(1)
        late |= u.drop()
    return first, late


def is_(label, got, first, late=0):
    check(label, got == (first, late), [hex(g) for g in got])


A = u.project(KINDS)
u.load(A)
u.screen(2)
is_("nothing done: nothing dropped", go(u.steps, 20), 0)

# ---- they ring on
u.show(0)
for k, v in enumerate([600, 200, 3, 1, 16, 800, 300, 3, 400]):
    if go(u.turn, 0, k, v, n=2) != (0, 0):
        check(f"setting {k} turned", False)
check("a setting turned: they ring on", u.ours(0) == dict(enumerate([600, 200, 3, 1, 16, 800, 300, 3, 400])), u.ours(0))
is_("...Level, Pitch, Res turned", (sum(go(u.msg, SET, 0, 4, -100)), sum(go(u.msg, SET, 0, 0x5C, 500)) + sum(go(u.msg, SET, 0, 0x11, 300))), 0)
u.screen(2)
is_("a WAV pad's Mode: Clip, Slicer, ChopShop, Granular, Oscillator, Wavetable, Sample", (0, sum(sum(go(u.msg, SET, 0, P_MODE, m, n=4)) for m in (1, 2, 3, 4, 7, 8, 0))), 0)
check("...its settings and slot still there", u.ours(0).get(FB) == 800 and [a[2] for a in u.slots(0)].count(0xEB) == 1, (u.ours(0), u.slots(0)))
st = u.cell(8)
is_("a slot set on a pad without one, and taken off", (sum(go(u.s.call, 0x08094A98, st, u.data(struct.pack("<iHHhH", 300, 5, 0xEB, 0, 0)))),
                                                       sum(go(lambda: u.w16(st + 0x14, u.r16(st + 0x14) - 1)))), 0)
is_("copy", go(u.msg, COPY, 0), 0)
is_("a note, and its end", (sum(go(u.s.pad_msg, 0x42, 0, 0, 60, 100)), sum(go(u.s.pad_msg, 0x43, 0, 0, 60, 0))), 0)
is_("the project saved, a pad saved", (sum(go(u.save)), sum(go(u.clip_save, 1))), 0)
is_("other screens", (sum(go(u.screen, 7)), sum(go(u.screen, 2))), 0)

# ---- they go: every kind of pad
keep = u.clip_save(8)
for mid, what, pads in ((CLR, "cleared", range(1, 8)), (CUT_, "cut", range(9, 16)), (PASTE, "pasted over", range(1, 8))):
    if mid == PASTE:                            # (what was cut last is on the clipboard: another pad now)
        u.load(A)
        u.screen(2)
        u.msg(COPY, 0)
    got = {NAME[p & 7]: go(u.msg, mid, p, n=2) for p in pads}
    want = {NAME[p & 7]: (bit(p), 0) for p in pads}
    check(f"{what}, each kind of pad (Oscillator, Wavetable, one whose store is full too): that pad's go, in that frame", got == want, got)
    if mid == CLR:
        is_("...a Sample pad", go(u.msg, CLR, 0), bit(0))
is_("...pasted on an empty pad: as well", go(u.msg, PASTE, 8), bit(8))
u.load(A)
for p in (SAMPLE, WAVE, OSC, 7):
    a, b = go(u.clip_load, p, keep)
    check(f"{NAME[p]}: a .clip loaded: that pad's go", (a | b) == bit(p), (hex(a), hex(b)))
u.screen(2)
a, b = go(u.pick, 9, "\\Kit\\g2.wav")
check("another WAV: that pad's go, its settings stay", (a | b) == bit(9) and u.ours(9) == {0: 250, 3: 2, 6: 700, 7: 2}, (hex(a), hex(b), u.ours(9)))
a, b = go(u.pick, 12, "\\Kit\\g1.wav")
check("a WAV on an Oscillator pad: that pad's go, its settings and its slot stay", (a | b) == bit(12) and u.r8(u.cell(12) + 8) == 3 and
      u.ours(12) == {0: 250, 3: 2, 6: 700, 7: 2} and [x[2] for x in u.slots(12)].count(0xEB) == 1, (hex(a), hex(b), u.ours(12), u.slots(12)))
u.screen(2)
a, b = go(u.msg, SET, 11, P_MODE, 5)
check("New Rec on a pad with a WAV: that pad's go, its settings and its slot stay", (a | b) == bit(11) and u.r32(u.cell(11) + 0x20) == 0 and
      u.ours(11) == {0: 250, 3: 2, 6: 700, 7: 2} and [x[2] for x in u.slots(11)].count(0xEB) == 1, (hex(a), hex(b), u.ours(11), u.slots(11)))

# ---- a project
P0 = u.project({8: (0, {}, [], 1)})
for name, x in (("the same project again", A), ("one with none of them", P0)):
    got = go(u.load, x, steps=0)
    check(f"{name} loaded: all sixteen pads' go, before its first sample is there", got[0] == 0xFFFF, [hex(g) for g in got])
    u.steps(40)
B = u.project({3: (0, {"pfcutoff": 700}, [], 1), 8: (0, {}, [], 1)})
for save in (0, 1):
    u.load(A)
    first = u.pick_project(B, steps=0, save=save)
    before = u.ours(3)                          # (the file is read, and its cells put in place, after that)
    u.steps(40)
    check(f"another project picked on the Projects screen{', the old one saved first' if save else ''}: all sixteen pads' go in that frame, before any pad of the new one is "
          "there", first == 0xFFFF and before == {} and u.ours(3) == {0: 700} and u.ours(5) == {}, (hex(first), before, u.ours(3), u.ours(5)))
u.load(A)
got = go(u.new, 1)
check("New: all sixteen pads' go", got[0] == 0xFFFF, [hex(g) for g in got])
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
