"""A MIDI CC on a pad filter's and a pad delay's settings moves the knob itself (ccabs.c), as on Main's: whole firmware, noise at
power-on, the controller's bytes, on Sample, Clip, Slicer, Granular, Oscillator and Wavetable pads.
- Cutoff, Res, Feedback, Send: as Main's Res under the same CC, whatever the Amount's size; a negative Amount turned round;
- Time: the same law over its list: 0 is 5 ms, 64 its middle, 127 4 s;
- the filter's Mode, Sync: their names on even stretches of the 0..127; the delay's Mode: 0 Off, the other four on even stretches of the rest,
  so a button (0 / 127) is Off / PP Sync;
- Filter: 0 Off, then On, then Filter Delay once CC x Amount is half way up, so a button (0 / 127) is Off / Filter Delay at 100 %
  and Off / On at 50 % or less;
- in the frame it arrives: the setting saved and the one the sound reads, the same number, nothing added on top; a pad that had
  none of the settings gets the one that moved;
- MIDI Vol and MIDI Pan slots (CC 7 / CC 10 on the pad's MIDI In): the same; Mod Wheel stays a modulation;
- a hand's turn holds until the CC moves; after a save and a load the knob is the controller's."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from page2rig import cvalue
from padfxrig import *

RES_ID = 0x011
cc = lambda n, ch=0: f'midicc" mchan="{ch}" ccnum="{n}'
u = Unit()
OSC, WAVE = {"oscshape": 1}, {"wtwave": 1}
KIND = [(0, {}, 0), (1, {}, 0), (2, {}, 0), (3, {}, 0), (0, OSC, None), (0, WAVE, None)]
AMT = [1000, 750, 500, 100, -1000, -500]        # Filter's, a pad of each kind (pads 0..5)
FCC = 20                                        # ... its CC, + the pad
pads = {p: (m, dict(at), [("pfilter", cc(FCC + p), 0, a)], w) for p, ((m, at, w), a) in enumerate(zip(KIND, AMT))}
UP, DOWN = 6, 7                                 # all but Filter on one CC (40); the second pad's Amounts -30 %
rest = [k for k in range(N_SET) if k != FILT]
pads[UP] = (0, {}, [(XML[k], cc(40), 0, 1000) for k in rest] + [("res", cc(40), 0, 1000)], 1)
pads[DOWN] = (2, {}, [(XML[k], cc(40), 0, -300) for k in rest] + [("res", cc(40), 0, -300)], 1)
u.load(u.project(pads))
check("a CC never sent: the knobs stay; no setting in a pad's file but the delay's Mode where one is on the delay (a file that does not say it: Sync)",
      all(u.ours(p) == ({HOW: SYNCED} if p in (UP, DOWN) else {}) for p in pads), [u.ours(p) for p in pads])

# ---- every value of the CC
got, bad = {p: [] for p in pads}, []
for v in [1, *range(128), 0, 127, 0, 127]:
    for p in range(6):
        u.cc(0, FCC + p, v, steps=0)
    u.cc(0, 40, v)
    for p in pads:
        o = u.ours(p)
        now = [o.get(k) for k in range(N_SET)]
        got[p].append(now + [u.store(p).get(RES_ID)])
        for k in ([FILT] if p < 6 else rest):
            if now[k] is None or u.val(p, k) != heard([now[k] if j == k else 0 for j in range(N_SET)])[k]:
                bad.append((p, XML[k], v, now[k], u.val(p, k)))
check("the setting in the pad's file and the number the sound reads: the same, in the frame of the CC, at each of the 128 values", not bad, bad[:4])
table = {p: r[1:129] for p, r in got.items()}
want = lambda v, top=1000: top // 2 + ((top - top // 2) * (v - 64) + 31) // 63 if v >= 64 else (top // 2 * v + 32) // 64
check("Cutoff, Res, Feedback, Send: 0 the bottom, 64 the centre, 127 the top, even between, a negative Amount turned round, both as Main's Res",
      all([r[k] for k in (CUT, RES, FB, SEND)] == [r[N_SET]] * 4 and r[N_SET] == want(v if p == UP else 127 - v) for p in (UP, DOWN) for v, r in enumerate(table[p])),
      [(v, r) for v, r in enumerate(table[UP]) if v in (0, 1, 63, 64, 65, 127)])
check("Time: the same law over its 536 places: 5 ms at 0, 660 ms at 64, 4000 ms at 127, never back; a negative Amount turned round",
      all(r[TIME] == want(v if p == UP else 127 - v, TOP[TIME]) for p in (UP, DOWN) for v, r in enumerate(table[p])) and
      [MS[table[UP][v][TIME]] for v in (0, 64, 127)] == [5, 660, 4000], [(v, table[UP][v][TIME], MS[table[UP][v][TIME]]) for v in (0, 1, 63, 64, 65, 127)])
at = lambda rows, k: [(v, r[k]) for v, r in enumerate(rows) if not v or rows[v - 1][k] != r[k]]
even = {MODE: [(0, 0), (32, 1), (64, 2), (96, 3)], HOW: [(0, OFF), (1, NORMAL), (32, SYNCED), (64, PINGPONG), (96, PPSYNC)],
        SYNC: list(zip((0, 8, 16, 23, 31, 38, 46, 53, 61, 68, 76, 83, 91, 98, 106, 113, 121), range(17)))}
check("the two Modes: their four from 0, 32, 64, 96, the delay's Off at 0 alone; Sync: its seventeen, 7 or 8 apart",
      all(at(table[UP], k) == w for k, w in even.items()), {XML[k]: at(table[UP], k) for k in even})
check("...a negative Amount: the same, turned round", all([r[k] for r in table[DOWN]] == [r[k] for r in table[UP]][::-1] for k in even), {XML[k]: at(table[DOWN], k) for k in even})
OFF, ON, DLY = 0, 1, 2
fil = [[(0, OFF), (1, ON), (64, DLY)], [(0, OFF), (1, ON), (86, DLY)], [(0, OFF), (1, ON)], [(0, OFF), (1, ON)],
       [(0, DLY), (64, ON), (127, OFF)], [(0, ON), (127, OFF)]]
for p, name in enumerate(("Sample", "Clip", "Slicer", "Granular", "Oscillator", "Wavetable")):
    check(f"Filter at Amount {AMT[p] // 10} % ({name}): " + ", ".join(f"{('Off', 'On', 'Filter Delay')[x]} from {v}" for v, x in fil[p]),
          at(table[p], FILT) == fil[p], at(table[p], FILT))
check("...a button, 0 / 127 / 0 / 127: Off / Filter Delay at 100 % and 75 %, Off / On at 50 % and 10 %, the other way round below 0",
      [[r[FILT] for r in got[p][129:]] for p in range(6)] == [[0, 2, 0, 2]] * 2 + [[0, 1, 0, 1]] * 2 + [[2, 0, 2, 0], [1, 0, 1, 0]],
      [[r[FILT] for r in got[p][129:]] for p in range(6)])

# ---- a hand, then the CC; the project again
u.show(0)
u.turn(0, FILT, 1, steps=3)
hand = (u.ours(0)[FILT], u.val(0, FILT))
u.cc(0, FCC, 126)
check("a hand's turn holds until the CC moves", hand == (1, 1) and (u.ours(0)[FILT], u.val(0, FILT)) == (2, 2), (hand, u.ours(0)))
x = u.save()
u.load(x)
check("saved and loaded again: the knobs are where the controllers stand", (u.ours(0)[FILT], u.ours(2)[FILT], u.ours(UP), u.ours(DOWN)[SEND]) ==
      (2, 1, {k: v for k, v in enumerate(got[UP][-1][:N_SET]) if v is not None}, 0), (u.ours(0), u.ours(2), u.ours(UP), u.ours(DOWN)))
u.cc(0, 40, 30, steps=3)
check("...and still follow them", u.ours(UP)[SEND] == want(30) and u.val(UP, SEND) == round(want(30) / 1000, 3), (u.ours(UP), u.vals(UP)))

# ---- the pad's own channel volume and pan, and Mod Wheel
SHOWN = cvalue("offsetof(struct pf, shown)", "padfx.h")
u.load(u.project({p: (m, {**at, "midimode": 3 + p, "deftemplate": 0}, [("pdsend", "midivol", 0, 1000), ("pfcutoff", "midipan", 0, 1000), ("pfilter", "midivol", 1, 1000),
                                                                  ("pdfeedback", "modwheel", 0, 500)], w) for p, (m, at, w) in enumerate(KIND)}))
bad = []
for p in range(6):
    for v in (1, 33, 64, 127, 0):
        u.cc(2 + p, 7, v, steps=0)
        u.cc(2 + p, 10, v, steps=0)
        u.cc(2 + p, 1, v, steps=2)
        if not v:                                           # (Filter Off, Send 0: worked out while its Main+ is on the screen)
            u.show(p)
            if u.r8(u.pf() + SHOWN) != p:                   # a tap on the tab of the page that is up
                u.s.call(u.sym["p2_click"] | 1, u.r32(0x24002E6C) + 0x732D8, 0x12F)
            u.steps(3)
            shown = u.r8(u.pf() + SHOWN) == p
        o, h = u.ours(p), u.vals(p)
        if not v and not shown:
            bad.append((p, "Main+ is not up"))
        w = {SEND: want(v), CUT: want(v), FILT: 0 if not v else 2 if v >= 64 else 1, HOW: SYNCED}
        if o != w or [h[SEND], h[CUT], h[FILT]] != [w[SEND] / 1000, w[CUT] / 1000, w[FILT]] or abs(h[FB] - (0.4 + 0.5 * v / 128)) > 0.005:
            bad.append((p, v, o, h))
check("MIDI Vol on Send and Filter, MIDI Pan on Cutoff: the knobs, by the same laws, on the pad's own channel; Mod Wheel on Feedback: heard, its knob left alone",
      not bad, bad[:3])
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
