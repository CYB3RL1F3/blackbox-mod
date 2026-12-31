"""The gate of the Clips' and Slicers' own reader (2.11: stretch_dsp.c slip_pad, aud.slip): a bit a pad with a slot on Reverse, or a
Clip's row On; each costs every Clip's and Slicer's read of the pad. Whole firmware, noise at power-on, the transport on: the bit goes
when the pad is made a Sample, is cleared, loses its slot, or another project loads, while it plays too; and it comes with a slot."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

W = ("reverse", "modwheel", 0, 1000)
SL = {**CLIP, "cellmode": 2, "synctype": 1, "slicersync": 0, "quantsize": 0, "playthru": 1, "slices": [k * 3000 for k in range(8)]}
u = Clips({"u.wav": UPWAV(24000)}, {p: ("u.wav", SL if p & 1 else CLIP, [W] if p < 6 else []) for p in range(8)})
u.play()
rows = lambda n: [u.s.call(0x08093E9C, APP + 0x1840 + (p >> 2) * 0xF0 + (p & 3) * 0x30, n)[1] for p in range(8)]


def msg(mid, p, a=0, b=0, steps=20):
    """a message of the app's (its queue): 0x6E a setting by hand, 0x25 CLEAR"""
    n = u.r32(0x240013E4)
    u.uc.mem_write(0x24000DE0 + (n & 63) * 24, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, (p >> 2) << 4 | p & 3, 0, a, b, 0))
    u.w32(0x240013E4, n + 1)
    u.steps(steps)
    return u.slip()


u.run(24)
for p in range(8):
    u.wheel(p, 1.0)
    u.note(38 if p & 1 else 60, 100, p=p)
u.run(30)                                                    # (some are backwards)
check("a bit for each Clip and Slicer with a slot, no other", u.slip() == 0b00111111, bin(u.slip()))


def by_hand():
    a = [msg(0x6E, 0, 0x8B, 0), msg(0x6E, 1, 0x8B, 0)]       # a Clip and a Slicer made Samples
    b = msg(0x6E, 0, 0x8B, 2)
    u.uc.mem_write(APP + 0x1840 + 2 * 0x30 + 0x14, b"\0\0")  # the third loses its slot
    u.steps(200)
    c = u.slip()
    assert u.s.call(0x0809EAEC, APP, 2, 0, 0)[0]             # (the Pads page: CLEAR is its)
    u.steps(3)
    return a, b, c, msg(0x25, 3), rows(0x8B)[:3]


g = forked(by_hand)
check("a Clip or a Slicer made a Sample: its bit is gone; a Slicer after that: there again; a slot taken off, a pad cleared: gone",
      g == ([0b111110, 0b111100], 0b111101, 0b111001, 0b110001, [2, 0, 1]), g)


def another(more, clear):
    """the project over, another: Samples, some with a slot (some made of Clips that play), or empty pads; then plain Clips and Slicers"""
    o = []
    for q in ({} if clear else {p: ("u.wav", {}, [W] if p == 3 and more else []) for p in range(8)}, {p: ("u.wav", SL if p & 1 else CLIP, []) for p in range(8)},
              {p: ("u.wav", SL if p & 1 else CLIP, [W] if p == 5 else []) for p in range(8)}):
        u.load(u.project(q))
        u.steps(20)
        o.append((u.slip(), u.r16(u.rv("pads"))))
    return o


g = [forked(another, *a) for a in ((0, 0), (1, 0), (0, 1))]
check("another project: Samples, or empty pads: none; plain Clips and Slicers after them: none; one with a slot: its own",
      g == [[(0, 0), (0, 0), (32, 32)], [(0, 8), (0, 0), (32, 32)], [(0, 0), (0, 0), (32, 32)]], g)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
