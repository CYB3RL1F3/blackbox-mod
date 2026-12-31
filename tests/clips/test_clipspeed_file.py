"""Clip Speed and Texture's Grain Size and Scatter in the files and through every hand a pad goes through (2.12: padfx.c, eqx.c, insedit.c):
whole firmware, the app's own messages.
- preset.xml and .clip, loaded again, another kind of pad and back, UNDO, COPY / PASTE (Texture alone too), CLEAR, CUT: the gate shuts;
- a knob is on the audio side before the next frame; x1 again: out of the pad's list, as if never touched."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import padfxrig as Q
from revui import *

MODE, SPEED, SIZE, SCAT, STRETCH = 0x8B, 0x4F, 0x6F, 0x12C, 0x14C
v = Q.Unit()
v.load(v.project({0: (1, {"clipspeed": 2, "stretch": 4, "clipsize": 90, "clipscat": 0}, [], 0), 1: (1, {"clipspeed": 5, "clipscat": 200}, [], 1), 2: (1, {}, [], 2),
                  3: (1, {"stretch": 4}, [], 3), 4: (2, {"stretch": 4, "clipsize": 20}, [], 0)}))


def bank():
    m = v.s.call(v.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF
    return v.r32(m + cvalue("STR_PTR_OFFSET", "stretch.h")) + cvalue("offsetof(struct str_bank, sp)", "stretch.h")


B, Z, ZP = bank(), cvalue("sizeof(struct spd_pad)", "stretch.h"), cvalue("offsetof(struct spd_bank, p)", "stretch.h")
W, MS, SC = (cvalue(k, "stretch.h") for k in ("offsetof(struct spd_pad, want)", "offsetof(struct spd_pad, ms)", "offsetof(struct spd_bank, scat)"))
wants = lambda: v.r16(B + cvalue("offsetof(struct spd_bank, wants)", "stretch.h"))
gate = lambda: v.r8(v.j3() + cvalue("J3_FXS", "j3.h") + 15)


def audio(p):
    """what the audio side has of pad p: Speed, Stretch, Grain Size, Scatter"""
    a = B + ZP + Z * p
    return v.r8(a + W), v.r8(a + W + 1), v.r8(a + MS), v.r16(B + SC + 2 * p)


own = lambda p: tuple(v.store(p).get(k) for k in (SPEED, SIZE, SCAT, STRETCH))
turn = lambda p, k, x, n=6: v.msg(Q.SET, p, k, x, steps=n)
v.steps(4)
SAID = [(2, 90, 0, 4), (None, None, None, 0), (None, None, None, 0), (None, None, None, 4), (None, 20, None, 4)]
now = lambda: [own(p) for p in range(5)]
check("a project's: in the pads, on the audio side, the gate open; what is at rest is in no list", now() == SAID and wants() == 0b11001 and gate() & 32 and
      audio(0) == (2, 4, 90, 0) and audio(3) == (5, 4, 60, 200) and audio(4) == (5, 4, 20, 200), (now(), bin(wants()), gate(), audio(0), audio(3), audio(4)))
x = v.save()
got = re.findall(r'(?:clipspeed|clipsize|clipscat)="\d+"', x)
v.load(x)
v.steps(4)
check("saved in preset.xml, loaded again: the same", now() == SAID and wants() == 0b11001 and sorted(got) == ['clipscat="0"', 'clipsize="20"', 'clipsize="90"', 'clipspeed="2"'], (got, now()))
n = v.count(2)
v.uc.mem_write(fwrig.SCRATCH + 0x3E0, struct.pack("<IHH", 0x080EAF38, 2, 0))
assert v.s.call(0x0809FA50, APP, fwrig.SCRATCH + 0x3E0, SPEED, 7, 0)[0]      # the app's own set, no frame, no block yet
a = audio(2)[0], wants()
v.steps(4)
b = own(2)
turn(2, SPEED, 5)
v.steps(90)
check("a knob: on the audio side before the next frame; back at x1: the pad's list as it was", a == (7, 0b11101) and b[0] == 7 and own(2) == SAID[2] and v.count(2) == n and
      wants() == 0b11001, (a, b, own(2), n, v.count(2)))
o = []
for m in (2, 0, 1):
    turn(0, MODE, m, 20)
    o.append((own(0), wants() & 1, audio(0)[0]))
check("the Clip made a Slicer (Texture stays, no Speed), a Sample (nothing), a Clip again: as it was", o == [(SAID[0], 1, 5), (SAID[0], 0, 5), (SAID[0], 1, 2)], o)
clip = v.clip_save(0)
r = v.clip_load(2, clip)
v.steps(6)
a = own(2), wants()
v.s.card.files.update({k.rsplit(b"\\", 1)[-1].decode().lower(): d for k, d in v.s.card.written.items() if b".undo" in k})
q = v.s.call(v.sym["sl_undo"] | 1)[1], v.ended()
v.steps(60)
check("a .clip: the four on another pad, playing; UNDO: that pad as it was", r == 0 and a == (SAID[0], 0b11101) and own(2) == SAID[2] and wants() == 0b11001, (r, a, q, own(2), wants()))
v.screen(2)
v.msg(Q.COPY, 0, steps=2)
v.msg(Q.PASTE, 5, steps=8)
a = own(5), wants()
v.msg(Q.CLR, 5, steps=20)
b = own(5), wants()
v.msg(Q.COPY, 3, steps=2)
v.msg(Q.PASTE, 6, steps=8)
c = own(6), wants()
check("COPY and PASTE, of a pad with nothing but Texture too; CLEAR", a == (SAID[0], 0b111001) and b[0][:3] == (None,) * 3 and b[1] == 0b11001 and c == (SAID[3], 0b1011001), (a, b, c))
for p in (0, 3, 4, 6):
    v.msg(Q.CUT_, p, steps=20)
v.steps(60)
check("CUT of them all: the gate shut; no crash, no wild read", wants() == 0 and gate() == 0 and not v.s.b.crashes and not v.s.b.wild, (wants(), gate(), v.s.b.crashes, v.s.b.wild[:3]))
done()
