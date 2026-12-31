"""Clip Speed and Texture's Grain Size and Scatter on the screens (2.12: clipspd_ui.c, chopmode_b2.c, insedit.c): whole firmware, real
touches and encoders, the pixels of the LCD.
- the Pos page: Speed right under Stretch on a Clip, Grain Size and Scatter under it while Stretch is Texture (Clip and Slicer); on no
  other pad; every other row in its place; every pixel as drawn afresh;
- the knob; x1 again: out of the pad's list, as if never touched;
- without BBEXTRA.BIN: 2.11's rows."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revui import *

SPEED, SIZE, SCAT, STRETCH = 0x4F, 0x6F, 0x12C, 0x14C
OURS = (SPEED, SIZE, SCAT)
u = Pos()
before = {}
for kind in KINDS:
    u.show(kind, POS)
    before[kind] = list(u.rows())
check("the Pos page: Speed on a Clip only, right under Stretch; no other pad has a row of the three",
      all([k for k in r if k in OURS] == ([SPEED] if kind == "clip" else []) for kind, r in before.items()) and
      before["clip"][before["clip"].index(STRETCH) + 1] == SPEED, {k: list(map(hex, r)) for k, r in before.items()})
has = lambda k: dict(u.entries()).get(k)
says = lambda k: u.says(u.rows()[k])


def to(row, d, stop):
    """the row picked, its knob turned by d until stop() -> what the pad's list and the row say, every pixel as drawn afresh"""
    u.pick_row(u.rows()[row])
    for _ in range(60):
        if stop():
            break
        u.enc(1, d)
    return has(row), says(row).split()[-1], u.pic() == u.redrawn()


u.show("clip", POS)
rest = dict(u.entries())
a = has(SPEED), says(SPEED)
b = to(SPEED, 200, lambda: says(SPEED).endswith("x2"))
c = to(SPEED, -200, lambda: says(SPEED).endswith("x1/4"))
d = to(SPEED, 200, lambda: says(SPEED).endswith("x1"))
u.steps(90)
check("Speed: x1 at rest and in no list; the knob turns it, x2, x1/4; the row says it, every pixel as drawn afresh; x1 again: as if never touched",
      a[0] is None and a[1].split()[-1] == "x1" and b == (7, "x2", True) and c == (0, "x1/4", True) and d[1:] == ("x1", True) and dict(u.entries()) == rest, (a, b, c, d, has(SPEED)))
for kind in ("clip", "slicer"):
    u.show(kind, POS)
    a = to(STRETCH, 200, lambda: has(STRETCH) == 4)
    want = before[kind][:]
    at = want.index(STRETCH) + 1 + (kind == "clip")
    want[at:at] = [SIZE, SCAT]
    r = list(u.rows())
    t = [says(k) for k in (SIZE, SCAT) if k in r]
    check(f"{kind}, Stretch turned to Texture: Grain Size 60 and Scatter 20 % under it, the other rows as they were, every pixel as drawn afresh",
          a == (4, "Texture", True) and r == want and len(t) == 2 and "60" in t[0] and "20" in t[1], (a, list(map(hex, r)), t))
    if SIZE not in r:
        continue
    a, b = to(SIZE, 200, lambda: (has(SIZE) or 0) >= 85), to(SCAT, -200, lambda: has(SCAT) == 0)
    check(f"{kind}: their knobs", a[0] >= 85 and str(a[0]) in says(SIZE) and a[2] and b[0] == 0 and b[2] and "0" in says(SCAT), (a, b, says(SIZE), says(SCAT)))
    c = to(STRETCH, -200, lambda: has(STRETCH) == 1)
    check(f"{kind}, Stretch off Texture: the two rows gone, what they said kept", list(u.rows()) == before[kind] and has(SIZE) == a[0] and has(SCAT) == 0 and c[2],
          (list(map(hex, u.rows())), has(SIZE), has(SCAT), c))
check("no crash on the screens", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))

# ---- without BBEXTRA.BIN
w = Pos(b2live=False)
w.show("clip", POS)
check("without BBEXTRA.BIN: 2.11's rows", len(w.rows()) > 3 and not set(w.rows()) & (set(OURS) | {CREV}), list(map(hex, w.rows())))
done()
