"""A LIVE REC take on Texture's Scatter, on the pad's Pos page (2.12: ccvis.c row_heard): whole firmware, the REC button, the hand's turns, the
pixels of the LCD. While the take plays, the row says each value of it at its time, in cyan, pixel for pixel the number the hand would write; the
setting stays, and where the two are the same the row is as it was."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revui import *

SCAT, ENGINE, REC_BTN, SETPAR = 0x12C, 0x24037038, 0x080524CD, 0x0809FA50
FREE = 'stretch="4" synctype="6" beatcount="2" samtrigtype="1" '


class Tex(Pos):
    def load(self, x):
        x = re.sub(r'\b(stretch|synctype|beatcount|samtrigtype)="[^"]*" ?', "", x).replace('globtempo="120"', 'globtempo="250"')
        super().load(re.sub(r'(<params (?=[^>]*cellmode="1"))', r'\1' + FREE, x))


u = Tex(mods=[("clipscat", "lv", 1, 1000)])
s, uc = u.s, u.uc
s.e.stub(0x08069A94)                                         # stock's transport stop: held off while the take plays
r, c = KINDS["clip"][:2]


def rec():
    for down in (1, 0):
        assert s.call(REC_BTN, ENGINE, down, on="audio")[0], s.b.crashes


def hand(v):
    uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, r << 4 | c, 0))
    assert s.call(SETPAR, APP, SCRATCH + 0x800, SCAT, v)[0], s.b.crashes


def ink():
    """the number's pixels, by colour"""
    q, o = u.square(u.pic(), i), {}
    for k, v in enumerate(q):
        if 150 <= k % W < 280:
            o.setdefault(v, []).append(k)
    return o


u.show("clip", POS)
i = u.rows()[SCAT]
u.pick_row(i)
s.call(s.e.sym["pf_ensure"] | 1, APP + 0x1840 + r * 0xF0 + c * 0x30, SCAT)
want = {}
for v in (730, 200, 310):                                    # what each number is, written by hand
    hand(v)
    u.steps(6)
    want[v] = min((k for x, k in ink().items() if x != CYAN), key=len)
hand(200)
u.steps(500)                                                 # (the rig's faked card change stops every note once, late after a load)
uc.mem_write(ENGINE + 0x38, b"\x01")                         # playing
u.steps(4)
if u.r8(ENGINE + 0x143):
    rec()
    u.steps(1)
s.pad_msg(0x42, r, c, 60, 100)
u.steps(60)
rec()
for b in range(130):
    if b in (20, 80):
        hand(730 if b == 20 else 310)
    u.steps(1)
rec()
u.steps(3)
o = []
for b in range(270):
    u.steps(1)
    now = ink().get(CYAN, [])
    if not o or o[-1][1] != now:
        o.append((b, now))
said = [next((v for v, k in want.items() if k == now), 310 if not now else None) for _, now in o]
gap = [b - a for (a, _), (b, _) in zip(o[1:], o[2:])]
at = next((k for k in range(3) if [200, 730, 310][k] == said[0]), 0)
check("a take on Scatter plays: the row says 20 %, 73 %, 31 % each at its time, in cyan, as the hand writes them (31 %, the setting itself, in the row's own colour)",
      len(said) >= 6 and said == ([200, 730, 310] * 4)[at:at + len(said)] and all(abs(sum(gap[k:k + 3]) - 132) <= 4 for k in range(len(gap) - 2)), (said, gap))
check("...the setting stays 31 %; every pixel as drawn afresh", dict(u.entries()).get(SCAT) == 310 and u.pic() == u.redrawn())
check("no crash", not s.b.crashes, s.b.crashes)
done()
