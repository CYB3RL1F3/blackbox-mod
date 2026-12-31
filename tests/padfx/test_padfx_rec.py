"""LIVE REC on a pad filter's and a pad delay's settings (padfx.c, liverec_eng.c), on a Sample, a Clip and a Granular pad: whole
firmware, noise at power-on, the hand's turns by stock's set path, stock's REC button.
- turns recorded on Cutoff, on Filter (a list: Off, On, Filter Delay), on Send from 0, on the delay's Mode and on its Time play back
  turn for turn, loop after loop;
- the take does what one on Main's Res does under the same turns, block for block: recorded, played, under a hand's turn while it
  plays, after a save and a load;
- the takes go into preset.xml by the settings' names and come back;
- the take taken off: the knob's own number again."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from padfxrig import *

ENGINE, SETPAR, REC_BTN = 0x24037038, 0x0809FA50, 0x080524CD
RES_ID, LANE = 0x011, 128
u = Unit()
S, e = u.s, u.e
e.stub(0x08069A94)                              # stock's transport stop: held off while the takes play
AT = {"pfcutoff": 100, "res": 100, "samtrigtype": 1, "pdtime": 107}
SL = [("pfcutoff", "lv", 1, 1000), ("pfilter", "lv", 1, 1000), ("pdsend", "lv", 0, 1000), ("res", "lv", 0, 1000)]
DL = [("pdtype", "lv", 0, 1000), ("pdtime", "lv", 2, 1000)]     # the Sample and the Clip pad's: LIVE REC has sixteen lanes
PADS = {0: (0, AT, SL + DL, 0), 1: (1, AT, SL + DL, 1), 2: (3, AT, SL, 2)}
KEYS = (CUT, FILT, SEND, HOW, TIME)
has = lambda p, k: p < 2 or k not in (HOW, TIME)
u.load(u.project(PADS).replace('globtempo="120"', 'globtempo="250"'))
state = S.call(u.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF


def turn(p, k, v):
    pid = IDS[k] if k is not None else RES_ID
    if k is not None:
        S.call(u.sym["pf_ensure"] | 1, u.cell(p), pid)
    u.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, (p >> 2) << 4 | p & 3, 0))
    assert S.call(SETPAR, APP, SCRATCH + 0x800, pid, v)[0], S.b.crashes
    S.call(u.sym["pf_now"] | 1, p)              # (as a CC's; a hand has one pad's page up, which is looked at every frame)


def rec():
    for down in (1, 0):
        assert S.call(REC_BTN, ENGINE, down, on="audio")[0], S.b.crashes


def lanes():
    """{(pad, setting's id): (what the take adds to the knob now, it has a take, its blocks)}"""
    pool, o = u.r32(state), {}
    for a in range(pool + 32, pool + 32 + 16 * LANE, LANE) if pool else ():
        if u.r8(a + 9):
            o[u.r16(a + 12) & 0xF, u.r16(a + 14)] = (u.rf(a + 4), u.r8(a + 16), u.r32(a + 20))
    return o


def run(n, turns={}):
    """n blocks: [(the five settings of each pad as the sound reads them)], and the pads where Cutoff's take was not Res's (Res's a
    block later at most: a turn of it goes by the engine's messages)"""
    out, seen = [], {(p, i): [] for p in PADS for i in (IDS[CUT], RES_ID)}
    for b in range(n):
        for k, v in turns.get(b, ()):
            for p in PADS:
                if not has(p, k):
                    continue
                turn(p, k, v)
                if k == CUT:
                    turn(p, None, v)
        u.steps(1)
        out.append(tuple(tuple(u.val(p, k) for k in KEYS) for p in PADS))        # (Time: 0..1 over its list)
        l = lanes()
        for q in seen:
            seen[q].append(l.get(q))
    at = {q: [(i, x) for i, x in enumerate(v) if not i or v[i - 1] != x] for q, v in seen.items()}
    pair = [(p, at[p, IDS[CUT]], at[p, RES_ID]) for p in PADS]
    return out, [(p, a[:5], b[:5]) for p, a, b in pair if [x for _, x in a] != [x for _, x in b] or any(j - i not in (0, 1) for (i, _), (j, _) in zip(a, b))]


pads_of = lambda *v: (tuple(v),) * 2 + (tuple(v[:3]) + (SYNCED, 0.2),)     # (a file with a slot on the delay and no Mode: Sync)
u.uc.mem_write(ENGINE + 0x38, b"\x01")          # playing
u.steps(4)
if u.r8(ENGINE + 0x143):
    rec()
    u.steps(1)
l = lanes()
check("a LIVE REC slot on Cutoff, Filter, Send, the delay's Mode and Time of a Sample and a Clip pad, on the first three of a Granular one: a lane each, no take, the knobs heard",
      sorted(l) == sorted((p, i) for p in PADS for i in (*(IDS[k] for k in KEYS if has(p, k)), RES_ID)) and not any(t for _, t, _ in l.values()) and
      run(1)[0][0] == pads_of(0.1, 0, 0, SYNCED, 0.2), (l, run(1)[0][0]))
MOVES = {6: [(CUT, 300)], 20: [(FILT, 1)], 22: [(FILT, 2)], 34: [(SEND, 800)], 50: [(FILT, 1)], 51: [(FILT, 0)], 62: [(SEND, 0)], 76: [(CUT, 50)],
         90: [(SEND, 450)], 104: [(FILT, 2)], 112: [(CUT, 600)],
         12: [(HOW, PINGPONG)], 28: [(TIME, 535)], 44: [(HOW, PPSYNC)], 58: [(TIME, 0)], 70: [(HOW, OFF)], 79: [(HOW, NORMAL)], 84: [(TIME, 214)],
         98: [(HOW, SYNCED)]}
rec()
took, odd = run(130, MOVES)
rec()
hand, now = [], [0.1, 0, 0, SYNCED, 0.2]
for b in range(130):
    for k, v in MOVES.get(b, ()):
        now[KEYS.index(k)] = v if k in LIST else round(v / TOP[k], 3)
    hand.append(pads_of(*now))
heard_at = lambda q: [(i, x) for i, x in enumerate(q) if not i or q[i - 1] != x]
lag = [i - j for (i, _), (j, _) in zip(heard_at(took)[1:], heard_at(hand)[1:])]
check("while it records: the hand's turns, each on all three pads, a block after it at most", [x for _, x in heard_at(took)] == [x for _, x in heard_at(hand)] and set(lag) <= {0, 1}, (lag, heard_at(took)))
u.steps(1)
l = lanes()
check("a take on each, the time between the two presses", all(t == 1 and n == 130 for _, t, n in l.values()), l)
play, o2 = run(390)
at = next((a for a in range(131) if all(play[a + i] == took[i] for i in range(1, 129))), None)
check("played back turn for turn, three times round, Send up from 0, Filter through its three names, the delay's Mode through its five, Time from end to end", at is not None and
      all(play[i] == play[i + 130] for i in range(260)), (at, heard_at(play)[:12]))
check("Cutoff's take is what Main's Res's is under the same turns, all the way", not odd and not o2 and lanes()[0, RES_ID][1:] == (1, 130), (odd, o2))

x = u.save()                                    # (the takes as recorded, the knobs where the last turns left them)
over, o3 = run(200, {3: [(CUT, 900)]})
check("a hand's turn while it plays: heard at once, then as Main's Res does", over[4][0][0] == 0.9 and not o3 and any(v[0][0] != 0.9 for v in over[5:]), (heard_at(over)[:6], o3))

names = re.findall(r'<modsource dest="(\w+)" src="(lv[\w-]+)" slot="(\d)" amount="1000"/>', x)
check("saved: each take under its setting's name", sorted((d, s) for d, _, s in names) == sorted((d, str(s)) for a in PADS.values() for d, _, s, _ in a[2]) and all(len(s) > 20 for _, s, _ in names), names[:4])
u.uc.mem_write(ENGINE + 0x38, b"\0")
u.load(x)
u.uc.mem_write(ENGINE + 0x38, b"\x01")
u.steps(4)
again, o4 = run(390)
l = lanes()
at = next((a for a in range(131) if all(again[a + i] == play[i] for i in range(130))), None)
check("loaded again: the same takes, played the same", at is not None and all(t == 1 and n == 130 for _, t, n in l.values()) and not o4, (at, l, heard_at(again)[:12], o4))

for p in PADS:
    u.w16(u.cell(p) + 0x14, 0)                  # the slots taken off
u.steps(20)
check("taken off: the knobs' own numbers", run(1)[0][0] == pads_of(0.6, 2, 0.45, SYNCED, 0.4) and [u.ours(p)[CUT] for p in PADS] == [600] * 3, (run(1)[0][0], u.ours(0)))
check("no crash, no wild read", not S.b.crashes and not S.b.wild, (S.b.crashes, S.b.wild[:3]))
done()
