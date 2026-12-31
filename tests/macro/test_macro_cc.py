"""MAC1 .. MAC4 (2.12) moved by a CC or a MOD SEQ, from their own "..." (macro.c, ccabs.c, seqsrc.c): the whole firmware, noise at
power-on, real touches and MIDI bytes.
- Learn on each macro's page takes the CC, its channel and number, that macro alone; from then on the CC is the knob: 0 .. 127 give 0 ..
  1000 as the same CC gives them to a pad's Res, a negative Amount turned round; the other macros, the pads' settings stay.
- What is heard of a CC: a quarter of what is left a block at most, 127 to 0 included, 0 and 1 exactly at the ends; its strip on Mute
  follows, alone, as a full redraw draws it. On other screens the same.
- A MOD SEQ is added to the knob: knob + Amount x step, never under 0 or over 1, and the knob stays where it is; the strip has a grey
  line where the value is; its gate is open while the slot is there, and shut once it is gone, the knob's value heard again. Three
  slots together. A macro nobody has moved, in a project that has no macro's value, follows its MOD SEQ all the same."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from unicorn.arm_const import UC_ARM_REG_R0

from macrig import *

CC = 0x8000
u = Screen()
if not u.here:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    done()
u.e.stubs[u.e.sym["stepmod_value"] & ~1] = lambda: u.e.ret(step[0] if u.uc.reg_read(UC_ARM_REG_R0) == 1 else 0xFFFFFFFF)
u.uc.ctl_flush_tb()
step = [0xFFFFFFFF]                                         # sequence 1's step: 1 << 8 | 0 .. 127; none
SLOT = '<modsource dest="macro{k}" src="{src}" slot="{s}" amount="{a}"{x}/>'
gate = lambda: u.r8(u.j3 + P2.cvalue("J3_FXS", "j3.h") + PF_GATE)


def project(slots, vals=(), res=()):
    """the rig's nine pads, the macros' values and slots; the first pad's Res on CC 20 too"""
    x = fxcell(u.xml, EQ, {f"macro{k + 1}": v for k, v in enumerate(vals) if v})
    m = re.search(rf'<cell row="{EQ}" layer="3".*?</cell>', x, re.S).group(0)
    x = x.replace(m, m.replace("</cell>", "".join(SLOT.format(k=k + 1, src=s, s=i, a=a, x=e) for k, s, i, a, e in slots) + "</cell>"))
    at = re.search(r'<cell row="0" column="0" layer="0".*?(?=<slices)', x, re.S).group(0)
    return x.replace(at, at + "".join(f'<modsource dest="res" src="midicc" slot="0" amount="{a}" mchan="0" ccnum="20"/>\n' for a in res))


def learn(k, ch, cc):
    """Learn on macro k's page, the CC moved -> the macros' slots, then as it is played"""
    u.load(u.xml)
    u.to()
    u.dots(k)
    u.on(u.gui + P2.MV + 0x9E54)
    u.midi(0xB0 | ch, cc, 1)
    u.midi(0xB0 | ch, cc, 9)
    s = u.fxslots(EQ)
    u.key(7)
    pads = [u.padval(p, i) for p in range(16) for i in (0x04, 0x62, 0x11)]
    u.midi(0xB0 | ch, cc, 127)
    a = u.row2()
    u.midi(0xB0 | ch, cc, 0)
    b = u.row2()
    u.midi(0xB0 | ch, cc + 1, 50)
    u.midi(0xB0 | (ch ^ 1), cc, 50)
    return s, u.scr(), a, b, u.row2(), pads == [u.padval(p, i) for p in range(16) for i in (0x04, 0x62, 0x11)]


WHERE = [(0, 20), (2, 7), (9, 74), (15, 1)]
for (k, (ch, cc)), g in zip(enumerate(WHERE), par(learn, [(k, ch, cc) for k, (ch, cc) in enumerate(WHERE)])):
    one = [1000 if j == k else 0 for j in range(4)]
    check(f"Learn on MAC{k + 1}, CC {cc} of channel {ch + 1}: its slot at 100 %, that CC and channel alone, this macro alone",
          g == ([(1000, CC | ch << 7 | cc, IDS_M[k], 0)], 0x2F, one, [0] * 4, [0] * 4, True), g)


def every(neg):
    a = -1000 if neg else 1000
    u.load(project([(0, "midicc", 0, a, ' mchan="0" ccnum="20"')], res=(a,)))
    out = []
    for v in [*range(128), 0, 127, 64, 3]:
        u.midi(0xB0, 20, v, n=2)
        out.append((u.row2()[0], u.padval(0, 0x11)))
    return out, u.fxslots(EQ)


(up, s0), (down, s1) = par(every, [(0,), (1,)])
check("CC 0 .. 127: 0 .. 1000, as the same CC gives a pad's Res", all(a == b for a, b in up) and up[0][0] == 0 and up[127][0] == 1000 and
      [a for a, _ in up[:128]] == sorted({a for a, _ in up[:128]}) and [a for a, _ in up[128:]] == [0, 1000, 500, up[3][0]], (up, s0))
check("...a negative Amount: turned round", all(a == b for a, b in down) and [a for a, _ in down[:128]] == [a for a, _ in up[127::-1]], (down, s1))


# ---- heard and seen
def moves(on_mute):
    u.load(project([(0, "midicc", 0, 1000, ' mchan="0" ccnum="20"'), (3, "midicc", 0, 1000, ' mchan="0" ccnum="21"')]))
    for p in range(16):
        u.uc.mem_write(APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30 + 0x14, b"\0\0")          # (no needle that moves)
    if on_mute:
        u.to()
    u.steps(6)
    u.parts.clear()
    shown, out = list(u.shown), []
    for v in (127, 126, 0):
        u.midi(0xB0, 20, v, n=0)
        a = []
        for _ in range(40):                                 # (a block a frame)
            u.steps(1)
            a.append(u.heard(0))
        out.append(a)
    u.midi(0xB0, 21, 80)
    u.steps(30)
    p = u.pic()
    return out, u.heard(3), [b - a for a, b in zip(shown, u.shown)], sorted(set(u.parts)), on_mute and p == u.redrawn(), gate()


for on, (out, four, layers, parts, same, g) in zip((1, 0), par(moves, [(1,), (0,)])):
    jumps = [max(abs(b - a) for a, b in zip([was] + a, a)) for was, a in zip((0.0, 1.0, out[1][-1]), out)]
    check(f"heard of a CC, {'Mute' if on else 'another screen'} up: 0 to 1 and 1 to 0 a quarter a block at most, one step of it 0.2 %; there exactly",
          jumps[0] <= 0.2501 and jumps[1] <= 0.0021 and jumps[2] <= 0.2501 and out[0][-1] == 1.0 and out[2][-1] == 0.0 and abs(out[1][-1] - 0.992) < 1e-6 and
          abs(four - 0.627) < 0.001 and g == 0, (jumps, [a[-1] for a in out], four, g))
    if on:
        check("...its strip follows, no other pixel drawn, no layer; as a full redraw draws it",
              layers == [0, 0] and same and parts == [(1, 111, 30, 109), (288, 1, 30, 109)], (layers, parts, same))


# ---- MOD SEQ
def seq():
    o = []
    line = lambda k=0: [r for r in range(1, 85) if u.crop((3, 111 + 23 + r, 1, 1))[0] == 22]
    u.load(project([(0, "seq1g0", 0, 500, "")], vals=(200,)))
    for p in range(16):
        u.uc.mem_write(APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30 + 0x14, b"\0\0")
    u.to()

    def at(v, n=8):
        step[0] = v
        u.steps(n)
        o.append((round(u.heard(0), 4), u.row2()[0], line(), gate() != 0))
    for v in (1 << 8, 1 << 8 | 127, 1 << 8 | 64):
        at(v)
    u.s.call(u.e.sym["mac_set"] | 1, 0, 900)                 # the knob under it: 0.9 + 0.5: 1
    at(1 << 8 | 127, 40)
    u.uc.mem_write(row(EQ) + 0x14, b"\0\0")                  # the slot taken off
    u.steps(40)
    o.append((round(u.heard(0), 4), u.row2()[0], line(), gate() != 0))
    p = u.pic()
    return o, p == u.redrawn()


o, same = par(seq, [()])[0]
check("a MOD SEQ at 50 % on a knob at 20 %: 20 % at step value 0, 70 % at 127, 45 % at 64; the knob stays at 20 %",
      [x[:2] for x in o[:3]] == [(0.2, 200), (0.7, 200), (round(0.2 + 0.5 * 64 / 127, 4), 200)], o)
check("...the grey line of its strip is where the value is", all(x[2] and abs(x[2][0] - x[0] * 84) <= 1.01 and len(x[2]) == 2 for x in o[:3]), [x[2] for x in o])
check("...a knob at 90 % under it: never over 100 %", o[3][:2] == (1.0, 900), o[3])
check("...its slot taken off: the knob's value, no line, nothing of it runs", o[4] == (0.9, 900, [], False) and all(x[3] for x in o[:4]) and same, (o[4], same))


def alone():
    u.load(project([(2, "seq1g0", 0, 500, "")]))
    n, step[0] = len({u.r16(u.r32(row(EQ) + 4) + 8 * i) for i in range(u.r16(row(EQ) + 10))} & set(IDS_M)), 0xFFFFFFFF
    u.steps(8)
    a = u.heard(2)
    step[0] = 1 << 8 | 127
    u.steps(40)
    return n, a, [round(u.heard(k), 4) for k in range(4)], u.row2(), gate() != 0


g = par(alone, [()])[0]
check("a MOD SEQ on a macro at 0, none of the four ever moved, no value of theirs in the project: it plays", g == (0, 0.0, [0.0, 0.0, 0.5, 0.0], [0] * 4, True), g)


def three():
    u.load(project([(1, "midicc", 0, 1000, ' mchan="0" ccnum="30"'), (1, "seq1g0", 1, -400, ""), (1, "seq1g0", 2, 100, "")], vals=(0, 100, 0, 0)))
    step[0] = 1 << 8 | 127
    u.midi(0xB0, 30, 127)
    u.steps(40)
    a = round(u.heard(1), 4), u.row2()
    u.midi(0xB0, 30, 8)
    u.steps(40)
    return a, (round(u.heard(1), 4), u.row2()), [s[1:] for s in u.fxslots(EQ)]


a, b, s = par(three, [()])[0]
check("a CC and two MOD SEQs on one macro: the CC its knob, the two added; under 0: 0", a == (0.7, [0, 1000, 0, 0]) and b[0] == 0.0 and 0 < b[1][1] < 100 and len(s) == 3, (a, b, s))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
