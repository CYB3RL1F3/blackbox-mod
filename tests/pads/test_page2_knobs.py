"""Main+'s eight knobs (page2.c, padfx.c) and LFO+'s, on a pad of each of the nine kinds; whole firmware, real touches,
the encoders' events:
- a touch selects a knob; encoder i turns the selected block's knob i, the delay's Mode (bottom right) included, from end to end;
- a pad that has none of them: the delay's Mode is Off;
- the delay's Mode on Off, Normal or PingPong: the fifth knob is TIME, in that frame, its ms from 5 to 4000; SYNC again after it, each at
  its own value;
- the text says the value, the store holds it, and what is drawn is what a whole redraw makes;
- a turn writes the knob turned and nothing else."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import *

MAIN, LFO = 0, 2
P_TEMPLATE = 0xDF                               # stock's mark of a pad without a WAV on the default settings: any knob's first turn
                                                # clears it, Main's as these
u = Unit()

for kind in KINDS:
    u.show(kind, MAIN, 1)
    check(f"{kind}: a pad that holds none of them: the delay's Mode is Off, the fifth knob TIME", (u.names(), u.vals()[7], u.texts()[7], u.vals()[AT_TIME]) ==
          (MAIN3, 0, "Off", TIME_DEF) and not [e for e in u.entries() if e[0] in IDS2 + [TIME_ID]], (u.names(), u.vals(), u.texts()))
    before, bad, pics = u.entries(), [], []
    u.on(u.knob(7))
    while u.vals()[7] < 2:                      # SYNC on the fifth
        u.enc(3, 50, 1)
    sync = DEF2[AT_TIME]
    for i in range(8):
        u.on(u.knob(i))
        if u.sel() != i or u.block() != i // 4:
            bad.append((MAIN2[i], "touched, selected", u.sel(), u.block()))
        for d in ([-600, 600] if DEF2[i] or i == 7 else [600]) + ([600] * 14 if i in LISTS else []):
            old = u.vals()
            u.enc(i % 4, d)
            new = u.vals()
            free = is_free(new[7])
            if i == 7:                              # the fifth knob goes with it: TIME or SYNC, each its own value
                if (u.ids(), u.names(), new[4]) != ((IDS3, MAIN3, TIME_DEF) if free else (IDS2, MAIN2, sync)):
                    bad.append(("TIME / SYNC", new, u.names()))
                old[4] = new[4]
            if [k for k in range(8) if new[k] != old[k]] not in ([i], []) or not 0 <= new[i] <= TOP2[i] or u.texts() != [says(k, v, free) for k, v in enumerate(new)]:
                bad.append((MAIN2[i], d, old, new, u.texts()[i]))
            if (new[i] > old[i]) != (d > 0 and old[i] < TOP2[i]) or (new[i] < old[i]) != (d < 0):
                bad.append((MAIN2[i], "went the wrong way", d, old[i], new[i]))
        if i in LISTS and u.vals()[i] != TOP2[i]:
            bad.append((MAIN2[i], "does not reach its last value", u.vals()[i]))
        u.enc(i % 4, -600)                      # (away from the end, and from the default)
        held = dict(u.entries()).get(IDS2[i])
        if held != u.vals()[i]:
            bad.append((MAIN2[i], "shown, held", u.vals()[i], held))
        sync = held if i == AT_TIME else sync
        if i in (3, 7):
            p = u.pic()
            pics.append(p == u.redrawn())
    check(f"{kind}: each of the eight knobs is selected by a touch and turned by its encoder, from end to end; its text says its value; "
          "the others stay", not bad, bad[:4])
    after = u.entries()
    check(f"{kind}: ...and the pad holds the eight settings turned, once each, the others as they were",
          [e for e in after if e[0] not in IDS2] == [(a, 0 if a == P_TEMPLATE else v) for a, v in before] and sorted(a for a, _ in after if a in IDS2) == sorted(IDS2), len(after) - len(before))
    # ---- TIME, in SYNC's place while the delay's Mode is Normal or PingPong (or Off)
    for _ in range(9):
        if is_free(u.vals()[7]):
            break
        u.enc(3, -100)
    u.on(u.knob(AT_TIME))
    how, bad, seen = u.vals()[7], [], set()
    for d in [90, -90] + [-600] * 16 + [900] * 24 + [-600] * 3:
        old = u.vals()
        u.enc(0, d)
        new = u.vals()
        seen.add(new[AT_TIME])
        if [k for k in range(8) if new[k] != old[k]] not in ([AT_TIME], []) or not 0 <= new[AT_TIME] <= TIME_TOP or u.texts() != [says(k, v, 1) for k, v in enumerate(new)]:
            bad.append((d, old, new, u.texts()))
        if (new[AT_TIME] > old[AT_TIME]) != (d > 0 and old[AT_TIME] < TIME_TOP) or (new[AT_TIME] < old[AT_TIME]) != (d < 0 and old[AT_TIME] > 0):
            bad.append(("went the wrong way", d, old, new))
    p, now = u.pic(), u.vals()
    pics.append(p == u.redrawn())
    held = dict(u.entries())
    check(f"{kind}: the delay's Mode on {LISTS[7][how]}: the fifth knob is TIME, turned by its encoder from 5 ms to 4000 ms, the others stay; SYNC's own value too",
          u.names() == MAIN3 and u.sel() == AT_TIME and {0, TIME_TOP} <= seen and not bad and (held.get(TIME_ID), held.get(IDS2[AT_TIME])) == (now[AT_TIME], sync), (u.names(), sorted(seen)[::9], bad[:2]))
    u.on(u.knob(7))
    u.enc(3, 50 if how < 2 else -50, 1)
    while is_free(u.vals()[7]):
        u.enc(3, 50 if how < 2 else -50, 1)
    check(f"{kind}: ...on Sync: SYNC again in the frame of the turn, at its own value", (u.names(), u.vals()[AT_TIME], u.texts()[AT_TIME]) == (MAIN2, sync, says(AT_TIME, sync)),
          (u.names(), u.texts()))
    pics.append(u.pic() == u.redrawn())
    check(f"{kind}: ...what the turns drew is what a whole redraw makes", all(pics), pics)
    now = u.vals()
    u.press(MAIN)
    u.press(MAIN)
    check(f"{kind}: back on Main+: the values turned", u.vals() == now and u.texts() == [says(i, v) for i, v in enumerate(now)], (now, u.vals()))

u.show("slicer", LFO, 1)
u.on(u.knob(1))
old = u.vals()
u.enc(1, 600)
new = u.vals()
u.on(u.knob(7))
u.enc(3, 600)
check("LFO+ by the second press: its encoders turn LFO 2's and LFO 3's knobs", [k for k in range(8) if new[k] != old[k]] == [1] and
      u.vals()[:7] == new[:7] and u.vals()[7] > 0, (old, new, u.vals()))
check("no crash", not u.s.b.crashes, u.s.b.crashes)
done()
