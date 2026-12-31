"""The slots on Texture's Grain Size and Scatter on the screens and in the files (2.12: clipspd_ui.c, page2.c, ccvis.c, ccabs.c, txmod.c): whole
firmware, real touches, encoders, the buttons' messages, MIDI bytes, the pixels of the LCD.
- the Pos page of a Clip and a Slicer on Texture: a "..." box on the two rows, its dots where the pad has a slot; INFO opens the MOD page, its
  title, a pad's 23 sources; BACK; the Mod Wheel: the number in cyan, the setting stays; Learn: the CC moves the row, over its whole range;
- preset.xml, .clip, UNDO, COPY / PASTE, CLEAR, CUT; Stretch off Texture and another Mode: the slots stay with the pad and rest."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import padfxrig as Q
from revui import *

SPEED, SIZE, SCAT, STRETCH, MODE = 0x4F, 0x6F, 0x12C, 0x14C, 0x8B


class Tex(Pos):
    def load(self, x):
        super().load(re.sub(r'(<params (?=[^>]*cellmode="[12]"))', r'\1stretch="4" ', re.sub(r'\bstretch="[^"]*" ?', "", x)))


u = Tex(mods=[("clipsize", "modwheel", 0, 1000), ("clipscat", "midicc\" mchan=\"3\" ccnum=\"40", 2, 1000)])
has = lambda k, d: dict(u.entries()).get(k, d)
ALL = ["none", "VEL", "CC", "LFO", "LFO2", "LFO3", "MOD SEQ", "LIVE REC", "SCRIPT", "PTCH", "KEY", "MODW", "MVOL", "MPAN", "ENV", "EXP1", "EXP2", "PUMP", "LINR",
       "MAC1", "MAC2", "MAC3", "MAC4"]


def sources():
    """the MOD page's Source list, as the registry has it (id 0x53)"""
    r = u.r32(0x2401F4FC) + 28 * 0x53
    return [u.cstr(u.r32(u.r32(r + 8) + 4 * k)) for k in range(u.r32(r + 12))]


for kind in ("clip", "slicer"):
    u.show(kind, POS)
    lit = {k: tuple(map(bool, w)) for k, w in u.lit().items() if k in (SPEED, SIZE, SCAT)}
    check(f"{kind}: a \"...\" box on Grain Size and Scatter, a dot on the slot each has (the first is the right one); every pixel as drawn afresh", lit == {SIZE: (False, False, True), SCAT: (True, False, False)} and u.pic() == u.redrawn(), (lit, u.rows()))
    for row, title in ((SIZE, "MOD: Grain Size"), (SCAT, "MOD: Scatter")):
        u.show(kind, POS)
        i = u.rows()[row]
        u.pick_row(i)
        u.key(0xC)
        a = u.scr(), u.target(), u.title(), sources()
        u.on(u.gui + MV + LEARN)                             # Learn: the CC heard is the first slot
        u.midi(0xB2, 70, 64)
        got = u.slots().get((row, 0))
        u.key(7)
        b = u.scr()
        o = []
        for x in (0, 127, 64):
            u.midi(0xB2, 70, x, n=6)
            o.append((has(row, -1), u.says(i).split()[-1], u.square(u.pic(), i).count(CYAN) > 10, u.pic() == u.redrawn()))
        want = [(10, "10"), (200, "200"), (105, "105")] if row == SIZE else [(0, "0.0%"), (1000, "100.0%"), (500, "50.0%")]
        check(f"{kind}: INFO on {title[5:]} opens its MOD page, every source in its list; BACK; Learn: the CC moves the row over its whole range, as by hand", a == (MOD, row, title, ALL) and b == 0x19 and
              got and got[0] == 0x8000 | 2 << 7 | 70 and o == [(*w, False, True) for w in want], (a, b, got, o))
    # ---- the wheel (its slot on Grain Size went to the CC: on Scatter's second)
    st = u.store()
    m = u.r32(st + 0x10)
    k = next(k for k in range(u.r16(st + 0x14)) if u.r16(m + 12 * k + 6) == SCAT and u.r16(m + 12 * k + 8) == 0)
    u.uc.mem_write(m + 12 * k, struct.pack("<iHHh", 600, 0x1A, SCAT, 0))
    u.show(kind, POS)
    i = u.rows()[SCAT]
    u.pick_row(i)
    held, before = u.entries(), u.pic()
    u.midi(0xB0, 1, 127, n=6)
    q = u.square(u.pic(), i)
    a = q.count(CYAN) - u.square(before, i).count(CYAN) > 10, u.pic() == u.redrawn(), u.entries() == held
    u.midi(0xB0, 1, 0, n=6)
    a += u.pic() == before,
    for _ in range(120):                                      # the same number by hand: the wheel's is it, in cyan
        if has(SCAT, 0) == 1000:
            break
        u.enc(1, 400)
    on = u.square(u.pic(), i)
    ink = [k for k in range(len(q)) if q[k] == CYAN and k % W < 280]
    a += u.says(i).split()[-1], bool(ink) and [k for k in range(len(on)) if on[k] == on[ink[0]] and 150 <= k % W < 280] == ink
    check(f"{kind}: Mod Wheel at 60 %: Scatter's 50 % says 100 % in cyan, held to its range; the setting stays; at 0 as before", a == (True, True, True, True, "100.0%", True), (a, u.says(i)))
check("no crash on the screens", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))

# ---- the files
v = Q.Unit()
SL = [("clipsize", "velocity", 0, 700), ("clipsize", "lfo3", 1, -500), ("clipscat", "midicc\" mchan=\"3\" ccnum=\"40", 2, 1000)]
MANY = [("gaindb", "lfo1", 0, 100), ("gaindb", "velocity", 1, 100), ("gaindb", "lfo2", 2, 100), ("pan", "lfo1", 0, 100), ("pan", "lfo2", 1, 100), ("pan", "lfo3", 2, 100), ("pitch", "lfo1", 0, 100), ("pitch", "lfo2", 1, 100),
        ("clipsize", "lfo2", 0, 100), ("clipsize", "lfo3", 1, 100), ("clipscat", "mod5", 0, 100), ("clipscat", "mod6", 2, 100)]
v.load(v.project({0: (1, {"stretch": 4, "clipsize": 90}, SL, 0), 1: (1, {}, [], 1), 2: (2, {"stretch": 4}, SL[:1], 0), 3: (1, {"stretch": 1}, SL, 2), 4: (1, {"stretch": 4}, MANY, 3)}))
tx = lambda f: v.r16(v.pf() + cvalue(f"offsetof(struct pf, tx.{f})", "padfx.h"))
gate = lambda: v.r8(v.j3() + cvalue("J3_FXS", "j3.h") + 15) & 64
mine = lambda p: sorted((d, src, k, a) for a, src, d, k in v.slots(p) if d in (SIZE, SCAT))
SAID = sorted([(SIZE, 0x0D, 0, 700), (SIZE, 6, 1, -500), (SCAT, 0x8000 | 3 << 7 | 40, 2, 1000)])
state = lambda: ([mine(p) for p in range(4)], len(v.slots(4)), len(mine(4)), tx("used"), gate())
WANT = ([SAID, [], SAID[1:2], SAID], 12, 4, 0b10101, 64)
v.steps(4)
check("a project: the slots in the pads, twelve of a pad among them; those of the pads on Texture play", state() == WANT, state())
x = v.save()
v.load(x)
v.steps(4)
n = len(re.findall(r'<modsource dest="clips(?:ize|cat)"', x))
check("saved in preset.xml, loaded again: the same", n == 11 and state() == WANT, (n, state()))


def set_(p, param, value, n=8): v.msg(Q.SET, p, param, value, steps=n)


o = []
for param, a, b in ((STRETCH, 1, 4), (MODE, 0, 1), (MODE, 2, 1)):
    set_(0, param, a, 20)
    o.append((tx("used") & 1, mine(0) == SAID))
    set_(0, param, b, 20)
    o.append((tx("used") & 1, mine(0) == SAID))
set_(3, STRETCH, 4)
o.append(tx("used") >> 3 & 1)
set_(3, STRETCH, 1)
check("Stretch off Texture, the pad a Sample: they rest and stay; back, or a Slicer: they play", o == [(0, True), (1, True), (0, True), (1, True), (1, True), (1, True), 1] and tx("used") == 0b10101, (o, bin(tx("used"))))
clip = v.clip_save(0)
r = v.clip_load(1, clip)
v.steps(6)
a = mine(1), tx("used"), v.store(1)[SIZE]
v.s.card.files.update({k.rsplit(b"\\", 1)[-1].decode().lower(): d for k, d in v.s.card.written.items() if b".undo" in k})      # (what the card has now)
q = v.s.call(v.sym["sl_undo"] | 1)[1], v.ended()
v.steps(60)
check("a .clip: its slots on another pad, playing; UNDO: that pad as it was", r == 0 and b'dest="clipsize"' in clip and a == (SAID, 0b10111, 90) and mine(1) == [] and tx("used") == 0b10101, (r, a, q, v.slots(1), bin(tx("used"))))
v.screen(2)                                                   # (the Pads page: where these are)
v.msg(Q.COPY, 0, steps=2)
v.msg(Q.PASTE, 5, steps=8)
a = mine(5), tx("used")
v.msg(Q.CLR, 5, steps=20)
check("COPY and PASTE: the slots on the other pad, playing; CLEAR: none left", a == (SAID, 0b110101) and mine(5) == [] and tx("used") == 0b10101, (a, v.slots(5), bin(tx("used"))))
for p in (0, 2, 4):
    v.msg(Q.CUT_, p, steps=20)
v.steps(40)
check("CUT of them all: none plays, the gate's bit is down", (tx("used"), tx("req"), gate()) == (0, 0, 0), (tx("used"), tx("req"), gate()))
check("no crash, no wild read", not v.s.b.crashes and not v.s.b.wild, (v.s.b.crashes, v.s.b.wild[:3]))
fails += Q.fails
done()
