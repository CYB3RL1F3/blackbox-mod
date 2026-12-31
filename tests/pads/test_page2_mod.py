"""Main+'s eight knobs are modulated as Main's (page2.c), on a pad of each of the nine kinds; whole firmware, real touches,
the buttons' messages, MIDI bytes:
- the "..." boxes light for the slots the pad has on them, Main's for Main's;
- INFO opens the MOD page on the knob selected, with a title of its own (Main has a Filter and a Res too); BACK: Main+;
- Learn there takes the CC heard, which then moves the knob on Main+.
LFO+'s knobs have no MOD page, as before."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

TITLES = ["Cutoff 2", "Mode 2", "Res 2", "Filter 2", "Delay Sync", "Delay Send", "Delay Fdbk", "Delay Mode"]
TIME = "Delay Time"                             # Sync's place, the delay's Mode Off, Normal or PingPong
MAIN, LFO, MOD, LEARN = 0, 2, 0x13, 0x9E54
FILTER = 1                                      # Main's knob
cc = lambda n, ch=0: f'midicc" mchan="{ch}" ccnum="{n}'
u = Unit(mods=[("pfcutoff", "lfo1", 0, 500), ("pfcutoff", cc(20), 2, 500), ("pfilter", cc(21), 1, 1000), ("pdtype", "modwheel", 0, 1000),
               ("pddiv", cc(22), 2, 300), ("pdtime", "lfo1", 1, 300), ("dualfilcutoff", "lfo1", 1, 200)])
LIT = [(0, 0), (0, 2), (3, 1), (4, 2), (7, 0)]
LIT3 = [(4, 1) if b == (4, 2) else b for b in LIT]              # Time's own


def mode(v):
    """the delay's Mode by its encoder, whatever is selected"""
    u.on(u.knob(7))
    for _ in range(12):
        if u.vals()[7] == v:
            return
        u.enc(3, 200 if u.vals()[7] < v else -200)

for kind in KINDS:
    if kind == "empty":
        continue                                # (nothing is modulated on it: the project gives it no slot)
    u.show(kind, MAIN, 0)
    main, held, ids = u.boxes(), u.slots(), u.ids()             # (an Osc / Wavetable pad has slots of its own on Level)
    u.press(MAIN)
    check(f"{kind}: the \"...\" boxes of Main+'s knobs are lit where the pad has a slot on them, Main's on Main",
          u.boxes() == LIT and main == [(i, k) for i in range(8) for k in range(3) if (ids[i], k) in held] and (FILTER, 1) in main, (u.boxes(), main))
    p = u.pic()
    check(f"{kind}: ...drawn so by the press", p == u.redrawn())
    mode(3)
    p = u.pic()
    check(f"{kind}: ...its delay's Mode PingPong: TIME's boxes where SYNC's were", u.names() == MAIN3 and u.boxes() == LIT3 and p == u.redrawn(), (u.names(), u.boxes()))
    mode(2)
    check(f"{kind}: ...back on Sync: SYNC's", u.names() == MAIN2 and u.boxes() == LIT, (u.names(), u.boxes()))

for kind in KINDS:
    u.show(kind, MAIN, 1)
    mode(2)
    bad = []
    for i in range(8):
        u.on(u.knob(i))
        u.key(0xC)
        m = u.gui + MV
        got = (u.scr(), u.r16(m + 0x9E50), u.r16(m + 0x9E4C), u.title())
        if got != (MOD, IDS2[i], u.cell(), "MOD: " + TITLES[i]):
            bad.append((MAIN2[i], [hex(x) if isinstance(x, int) else x for x in got]))
        u.key(7)
        if (u.scr(), u.names(), u.bar()[2], u.sel()) != (0x18, MAIN2, ["Main+"], i):
            bad.append((MAIN2[i], "BACK", hex(u.scr()), u.names(), u.bar(), u.sel()))
    mode(1)
    u.on(u.knob(AT_TIME))
    u.key(0xC)
    m = u.gui + MV
    got = (u.scr(), u.r16(m + 0x9E50), u.r16(m + 0x9E4C), u.title())
    u.key(7)
    if got != (MOD, TIME_ID, u.cell(), "MOD: " + TIME) or (u.scr(), u.names(), u.sel()) != (0x18, MAIN3, AT_TIME):
        bad.append(("TIME", got, hex(u.scr()), u.names(), u.sel()))
    mode(4)
    u.on(u.knob(AT_TIME))
    u.key(0xC)
    if (u.r16(m + 0x9E50), u.title()) != (IDS2[AT_TIME], "MOD: " + TITLES[AT_TIME]):
        bad.append(("SYNC again", hex(u.r16(m + 0x9E50)), u.title()))
    u.key(7)
    check(f"{kind}: INFO on each of the eight knobs, and on TIME: the MOD page for that pad and that setting, with its title; BACK: Main+, the knob still "
          "selected", not bad, bad[:3])
    u.press(MAIN)
    u.on(u.knob(FILTER))
    u.key(0xC)
    main = u.title()
    check(f"{kind}: ...Main's own Filter: a title that is none of these", u.scr() == MOD and main.startswith("MOD: ") and main[5:] not in TITLES + [TIME], main)
    u.key(7)

# ---- Learn: each knob on one kind or another, all nine kinds seen
for n, (i, kind) in enumerate(zip(range(9), KINDS)):
    i, num, ch = i % 8, 60 + n, 1 + n
    u.show(kind, MAIN, 1)
    u.on(u.knob(i))
    u.key(0xC)
    old = u.slots()
    u.on(u.gui + MV + LEARN)
    u.midi(0xB0 | ch, num, 64)
    new = u.slots()
    src = 0x8000 | ch << 7 | num
    check(f"{kind}: Learn on {TITLES[i]}: the CC heard (CC {num}, channel {ch + 1}) is its first slot, the others stay",
          new.pop((IDS2[i], 0), (0, 0))[0] == src and new == {k: v for k, v in old.items() if k != (IDS2[i], 0)}, (old, new))
    u.key(7)
    names = MAIN3 if i == 7 else MAIN2          # (the 64 heard is there at once: the delay's Mode is PingPong)
    check(f"{kind}: ...BACK: Main+, its box lit", u.names() == names and (i, 0) in u.boxes(), (u.names(), u.boxes()))
    u.midi(0xB0 | ch, num, 0)
    low = u.pic()
    u.midi(0xB0 | ch, num, 127)
    high = u.pic()
    x, y, w, h = u.rect(u.knob(i))
    part = {k for k in range(W * H) if low[k] != high[k]}
    own = {k for k in part if x <= k % W < x + w and y <= H - 1 - k // W < y + h}
    if i == 7:                                  # (0 is Off, 127 PP Sync: the fifth knob is TIME, then SYNC)
        x, y, w, h = u.rect(u.knob(AT_TIME))
        fifth = {k for k in part if x <= k % W < x + w and y <= H - 1 - k // W < y + h}
        check(f"{kind}: ...the CC moves that knob on the screen, and TIME / SYNC with it", own and fifth and part == own | fifth, (len(part), len(own), len(fifth)))
        u.midi(0xB0 | ch, num, 0)
        check(f"{kind}: ...at 0 the fifth is TIME", (u.names(), u.ids()) == (MAIN3, IDS3), u.names())
        u.midi(0xB0 | ch, num, 127)
    else:
        check(f"{kind}: ...the CC moves that knob on the screen, and nothing else", part and part == own, (len(part), (x, y, w, h)))
    if kind == "empty":
        continue                                # (the first knob again; TIME below)
    if i == 0:                                  # TIME's own: Learn, the CC, its knob
        mode(3)
        u.on(u.knob(AT_TIME))
        u.key(0xC)
        u.on(u.gui + MV + LEARN)
        u.midi(0xB0 | ch, 90, 64)
        learned = u.slots().get((TIME_ID, 0), (0, 0))[0]
        u.key(7)
        u.midi(0xB0 | ch, 90, 0)
        ends = [(u.vals()[AT_TIME], u.texts()[AT_TIME])]
        u.midi(0xB0 | ch, 90, 127)
        ends.append((u.vals()[AT_TIME], u.texts()[AT_TIME]))
        check(f"{kind}: Learn on {TIME}: the CC heard is its first slot, and moves it from 5 ms to 4000 ms on Main+", learned == 0x8000 | ch << 7 | 90 and
              (AT_TIME, 0) in u.boxes() and ends == [(0, "5 ms"), (TIME_TOP, "4000 ms")], (hex(learned), u.boxes(), ends))
        mode(2)

u.show("sample", LFO, 1)
u.on(u.knob(0))
u.key(0xC)
check("LFO+: INFO on its knobs opens no MOD page, as in 2.8", u.scr() != MOD, hex(u.scr()))
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
