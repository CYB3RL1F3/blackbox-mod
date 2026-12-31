"""The words under Main+'s knobs (page2.c), what test_page2_text.py leaves: DELAY MEM FULL comes and goes, and the knob Filter
moves from end to end by a CC, under the header's lists, the keyboard, the MOD page and a message of five seconds: right when the
page is back, nothing of them drawn over what covers it; the four colour themes. Whole firmware."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

MAIN, MOD, KEYS = 0, 0x13, 0x10
THEME, TOOLS_STORE = 0x144, APP + 0x8C90
u = Captions(mods=[("pfilter", 'midicc" mchan="0" ccnum="21', 0, 1000)])
WAY = {1: "comes", 0: "goes"}


def to(v):
    """the CC on Filter to its end and the delay memory full, or both at 0"""
    u.midi(0xB0, 21, 127 if v else 0)
    u.want = 0xFFFF if v else 0
    u.steps(6)


def differ(a, b, low=0):
    return [k for k in range(low * W, W * H) if a[k] != b[k]]


u.show("sample", MAIN, 1)
to(0)
low = u.pic()
u.step("Filter to Delay by a CC: FILTER, as before", lambda: u.midi(0xB0, 21, 127), False, once=False)
moved = differ(low, u.pic())
x, y, w, h = u.rect(u.knob(3))
check("...the knob moved, and nothing else", moved and all(x <= k % W < x + w and y <= H - 1 - k // W < y + h for k in moved), len(moved))
to(0)

for name, wid in (("mode", 0x808), ("pad", 0x968)):
    for v in (1, 0):
        def under():
            u.on(u.pv + wid, 6)
            a = u.pic()
            assert u.r8(u.pv + BIG + 0x30)
            u.drew.clear()
            to(v)
            under.over = differ(a, u.pic(), 70), list(u.drew)       # (the header's activity mark may blink)
            u.on(u.pv + wid, 6)
        u.step(f"the warning {WAY[v]} under the header's {name} list: right once it is closed", under, bool(v), once=False)
        check("...and nothing was drawn over the list", under.over == ([], []), under.over[1])


def away(go, screen, v):
    def f():
        go()
        assert u.scr() == screen, hex(u.scr())
        u.drew.clear()
        to(v)
        away.over = list(u.drew)
        u.key(7)
    return f


for name, go, scr in (("the keyboard", lambda: u.on(u.pv + 0xAD0), KEYS), ("the MOD page", lambda: u.key(0xC), MOD)):
    for v in (1, 0):
        u.step(f"the warning {WAY[v]} under {name}: right when BACK brings the page", away(go, scr, v), bool(v), once=False)
        check("...nothing of the words was drawn there", not away.over and u.names() == MAIN3, away.over)

# ---- a message (saveload_ui.c: "busy", 5 s): over the page, in the layer above
u.e.stubs[u.e.sym["sl_busy"] & ~1] = lambda: u.e.ret(1)
u.uc.ctl_flush_tb()
x, y, w, h = u.rect(u.knob(3))
for v in (1, 0):
    before = u.pic()
    assert u.s.call(u.e.sym["slu_save"], u.pv, 0, u.cell())[0], u.s.b.crashes
    u.steps(4)
    up = u.pic()
    box = differ(up, before)
    to(v)
    mid = u.pic()
    moved = [k for k in differ(mid, up) if not (x <= k % W < x + w and y <= H - 1 - k // W < y + h or k in u.px[1])]
    check(f"a message is up over the page, the warning {WAY[v]}: all but it and the knob stays, the message with it", len(box) > 2000 and
          not moved and mid == u.redrawn(), (len(box), len(moved)))
    u.tap(300, 120, 6)
    gone = u.pic()
    check("...a touch takes it away: the page, whole", len([k for k in box if gone[k] != before[k]]) < len(box) // 4 and u.says(gone) is bool(v) and
          gone == u.redrawn(), (len(box), u.says(gone)))

# ---- the four themes
at = [u.r32(TOOLS_STORE + 4) + 8 * i for i in range(u.r16(TOOLS_STORE + 0xA))]
theme = [a for a in at if u.r16(a) == THEME][0] + 4
lum = lambda c: (3 * (c >> 16 & 255) + 6 * (c >> 8 & 255) + (c & 255)) // 10
seen = {}
for t in range(4):
    u.w32(theme, t)
    u.steps(6)
    to(0)
    plain = u.pic()
    u.want = 0xFFFF
    u.steps(6)
    on = u.pic()
    whole = on == u.redrawn()
    u.want = 0
    u.steps(6)
    off = u.pic()
    ink, ground = [u.r32(0x24000000 + 4 * k) for k in (u.WHITE, plain[(H - 1 - 45) * W + 164])]
    seen[t] = (u.says(plain) is False, u.says(on) is True, whole, set(differ(on, plain)) == u.px[1], off == plain == u.redrawn(), abs(lum(ink) - lum(ground)))
check("the four colour themes: they do differ", len({s[5] for s in seen.values()}) > 1, seen)
check("...in each: FILTER alone, DELAY MEM FULL, then the picture of before to the pixel; as easy to read as the rest (90 of 255 of "
      "brightness at least from the ground)", all(all(s[:5]) and s[5] >= 90 for s in seen.values()), seen)
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
