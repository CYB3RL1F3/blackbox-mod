"""The words under Main+'s knobs (src/pads/page2.c p2_draw, p2_frame); whole firmware, the pixels against stock's font:
- FILTER under the left block, always, whatever the knob Filter says; nothing under the right one until struct pf's `full` has the
  pad on the screen: then DELAY MEM FULL; empty again as soon as the bit goes, every pixel as before;
- the warning coming or going draws the view once, nothing else does; the picture is what a whole redraw makes;
- on the nine kinds, on Main+ only, for the pad on the screen only; no struct pf: no warning;
- the delay's Mode's value: PingPong stands clear of the knob's "..." boxes, the others where stock has them.
test_page2_over.py: a CC, what covers the page, the colour themes."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

MAIN, LFO = 0, 2
u = Captions()
PF = u.j3 + u.J3_PF

# ---- the place: both fit inside their block, the frame and the outline of a selected knob left alone
u.show("sample", MAIN, 1)
check("Main+: FILTER, and nothing else under the knobs", u.says() is False, len(u.under()))
for (r, text), lo in ((u.FILTER, 0), (u.WARNING, 160)):
    check(f"{text}: {len(text)} letters inside the block, on a line of their own", 6 * len(text) <= r[2] and lo + 2 < r[0] and r[0] + r[2] < lo + 158, r)
u.step("...nothing changes: nothing is drawn again", lambda: None, False, n=20)

# ---- no struct pf yet; the encoder
held = u.r32(PF)
u.want = 0xFFFF
u.e.stubs[u.e.sym["pf_frame"] & ~1] = lambda: u.e.ret(0)    # (it would take the block)
u.uc.ctl_flush_tb()
for word, what in ((2, "no struct pf"), (1, "one that is on its way")):
    u.w32(PF, word)
    u.step(f"{what}: no warning, nothing drawn again", lambda: None, False)
    check("...(there is none)", u.r32(PF) == word, hex(u.r32(PF)))
del u.e.stubs[u.e.sym["pf_frame"] & ~1]
u.uc.ctl_flush_tb()
u.want = 0
u.w32(PF, held)
u.steps(6)
u.on(u.knob(3))
for v, what in ((2, "Delay"), (1, "On"), (0, "Off")):
    u.step(f"Filter to {what}: FILTER, drawn once, with the knob", lambda: u.filter(v, False), False, once=1)
    check("...(it is there)", u.vals()[3] == v, u.vals())

# ---- the engine's word
check("a pad with a setting of the page's has struct pf", u.r32(PF) > 2, hex(u.r32(PF)))
u.steps(200)                                    # two of the readout's spans: the title bar's memory figure has counted that block
                                                # (R12% -> R14%), so the pictures below can be compared whole
say = lambda v: lambda: setattr(u, "want", v)
for v in (2, 1, 0):
    u.filter(v)
    u.steps(4)
    before = u.pic()
    u.step(f"Filter {LISTS[3][v]}, no room for this pad's delay: DELAY MEM FULL, drawn once", say(u.bit("sample")), True)
    p = u.pic()
    check("...its letters, and not a pixel more", {k for k in range(W * H) if p[k] != before[k]} == u.px[1])
    u.step("...it stays: nothing is drawn again", lambda: None, True, n=20)
    u.step("...room again: that place empty, drawn once", say(0), False)
    check("...the picture of before, to the pixel", u.pic() == before)
u.step("no room for the fifteen others': no warning, nothing drawn", say(0xFFFF & ~u.bit("sample")), False)
u.want = 0xFFFF
for i in (1, 5, 7, 3, 0):                       # (Mode's, Send's and PingPong's cells hold the words)
    u.on(u.knob(i))
    u.step(f"{MAIN2[i]} selected and turned under them: whole", lambda: (u.enc(i % 4, 600), u.enc(i % 4, -600)), True, once=False)
    u.want = 0
    u.steps(6)
    p = u.pic()
    clean = u.says(p) is False
    u.want = 0xFFFF
    u.steps(6)
    q = u.pic()
    check("...it goes and comes: the outline and the frame around it whole, its letters too (PingPong's outline takes one pixel of the last "
          "but one)", clean and {k for k in range(W * H) if p[k] != q[k]} == u.px[1] - ({u.line} if i == 7 else set()))

# ---- the engine changes its mind between the frame's look and the draw (the audio task comes in anywhere)
flip = {}
at = [u.e.sym[n] & ~1 for n in ("p2_frame", "p2_draw")]
for a in at:
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, _: uc.mem_write((u.r32(PF) & ~1) + u.FULL, struct.pack("<H", flip[a])) if a in flip else None, begin=a, end=a)
u.uc.ctl_flush_tb()
for a, b, then in ((0xFFFF, 0, 0), (0, 0xFFFF, 0xFFFF), (0, 0xFFFF, 0), (0xFFFF, 0, 0xFFFF)):
    u.want = None
    flip.update({at[0]: a, at[1]: b})
    u.on(u.knob(0))
    u.enc(0, -300)                              # (stock draws the view for a knob)
    flip.clear()
    u.want = then
    u.steps(4)
    p = u.pic()
    check(f"`full` {a:#x} at the frame's look, {b:#x} at the draw, then {then:#x}: right after it", u.says(p) is bool(then) and p == u.redrawn(), u.says(p))

# ---- the nine kinds; the other pages; from a pad that is full to one that is not, and back
for kind in KINDS:
    u.want = 0xFFFF
    u.show(kind, MAIN, 0)
    u.drew.clear()
    u.redrawn()
    others = [(list(u.drew), u.under())]
    u.press(MAIN)
    u.filter(1)
    got = []
    for b, t in ((u.bit(kind), True), (0xFFFF & ~u.bit(kind), False), (0xFFFF, True)):
        u.want = b
        u.steps(6)
        p = u.pic()
        got.append((u.says(p) is t, p == u.redrawn()))
    u.press(LFO)                                # (the finger on the tab draws the view, still Main+: stock's)
    for _ in range(2):                          # LFO, LFO+
        u.drew.clear()
        u.redrawn()
        others.append((list(u.drew), u.under()))
        u.press(LFO)
    check(f"{kind}: FILTER always, DELAY MEM FULL for this pad alone, and on Main+ alone", all(a and b for a, b in got) and others == [([], set())] * 3, (got, others))
full = "granular"
u.want = u.bit(full)
seen = []
u.show("sample", MAIN, 1)
for kind in (full, "slicer", full, "sample", full, "empty", full):
    u.pick(kind)
    u.screen(0x18)
    p = u.pic()
    seen.append((u.says(p) is (kind == full), p == u.redrawn(), u.names() == MAIN3))
check("a Granular pad's delay is full, others' not: the warning goes and comes with the pad", all(all(s) for s in seen), seen)
# ---- the values under the delay's Mode: each centred as stock centres it, but PingPong, 5 px further left, clear of the lowest "..." box
font = bytes(u.uc.mem_read(u.r32(0x240000D0), 0x60 * 8))
x0, y0, wide = u.rect(u.knob(7))[:3]
INK, LINE, BOX = 3, range(y0 + 19, y0 + 27), x0 + 60       # the values' colour, their line's height, the boxes' left side


def letters(text, x):
    return {(x + 6 * n + c, LINE[7 - row]) for n, ch in enumerate(text) for row in range(8) for c in range(6)
            if font[(ord(ch) - 0x20) * 8 + row] & 0x80 >> c}


u.want = 0
u.show("sample", MAIN, 1)
u.on(u.knob(7))
bad = []
for i in (1, 2, 3, 4, 3, 2, 1, 0, 3, 0, 4, 3):
    while u.vals()[7] != i:
        u.enc(3, 300 if u.vals()[7] < i else -300)
    u.steps(4)
    text, p = LISTS[7][i], u.pic()
    ink = {(x, y) for x in range(x0, x0 + wide) for y in LINE if p[(H - 1 - y) * W + x] == INK}
    if u.texts()[7] != text or ink != letters(text, x0 + wide // 2 - 3 * len(text) - 5 * (i == 3)) or p != u.redrawn() or \
            i == 3 and max(x for x, _ in ink) >= BOX - 2:
        bad.append((i, u.texts()[7], len(ink), p == u.redrawn()))
check("the delay's Mode, turned: Off, Normal, Sync and PP Sync where stock has them, PingPong two pixels clear of the boxes, as a whole redraw", not bad, bad)
u.press(MAIN)
was = u.pic()
u.press(MAIN)
u.press(MAIN)
check("...Main's own knob there after it: as a whole redraw, its value in the middle again",
      u.pic() == u.redrawn() == was and u.rect(u.knob(7) + 0xA0)[2] == wide, (u.names(), u.rect(u.knob(7) + 0xA0)))
# ---- ...and a value heard, not set: the wheel takes Sync to PingPong, in cyan
u = Captions(mods=[("pdtype", "modwheel", 0, 334)])
u.load(re.sub(r"(<params (?=[^>]*cellmode))", r'\1midimode="1" ', re.sub(r'midimode="[^"]*"', "", u.xml)))
u.show("sample", MAIN, 1)
seen = []
for wheel, ink_, text, x in ((0, INK, "Sync", -12), (127, 5, "PingPong", -29), (0, INK, "Sync", -12)):
    u.midi(0xB0, 1, wheel, n=6)
    p = u.pic()
    seen.append(({(a, b) for a in range(x0, x0 + wide) for b in LINE if p[(H - 1 - b) * W + a] == ink_} == letters(text, x0 + wide // 2 + x), p == u.redrawn(), u.vals()[7]))
check("...heard, not set (Mod Wheel): PingPong in cyan at the same place, Sync back after it", seen == [(True, True, 2)] * 3, seen)
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
