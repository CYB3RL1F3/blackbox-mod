"""The sound of a Granular pad's Insert and Input (2.12's rows; the engine's part is insert.c's, a Sample pad's own). Whole firmware,
noise at power-on, the Pad FX running, 16 Granular pads (stereo and mono WAVs) with notes.
- every insert and every model: what leaves the pad is the pad's own grains through that insert alone, bit for bit (ins_render run
  apart on what the same pads give with Insert Off), in stereo, and in mono for a mono WAV, as on a Sample pad;
- the pad's two sends and its output get that very sound;
- the live input: with no note at all and under one, each source, a pad with a WAV or none: the line added to the grains, bit for bit,
  then the insert, then the pad's own filter; an edit fades it in over one block and out over one; a muted pad has none;
- Insert Off and Input Off: the sound and the instructions of every block are CYB2.11's (that build in this same scene: python
  test_insgran_snd.py pin);
- the cost of each insert and of the line, a pad's block: a Sample pad's;
- slots and controllers: the insert's own knobs take none on a Sample pad, and none here (a file with an LFO and a CC slot on them:
  the slots are kept, the knobs stay); a CC on Pan, the page's one row with slots, turns it on both.
A pad's mix is mono until a stereo WAV sounds on it; In 1+2 gives it its two sides all the same (test_input12.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from insgranrig import *
from unicorn.arm_const import UC_ARM_REG_R4

# CYB2.11: 8 blocks with no note, 24 with 16 pads' notes: the output's sum, the audio task's instructions
SOUND = "7514a5aaf51aff7e"
WAS = [55912, 55912, 55912, 56179, 56191, 55912, 56252, 55912, 730010, 649770, 649267, 648901, 649046, 648697, 649388, 649030, 649267, 648882, 649099, 648810,
       648994, 649088, 649465, 649108, 648654, 649067, 648735, 649393, 649065, 649069, 649236, 649134]
SENDS = {0x0805AA42: "FX 1", 0x0805AA2A: "FX 2", 0x0805AA12: "bus"}                # the pad's buffer on its way there (r1)
MIX = {"fx1send": 500, "fx2send": 400}
ALL = WET + [WET[k] for k in (0, 7, 10)]                                             # the last three on a mono WAV
MUTED = lambda p: fwrig.APP + 0x8A88 + (p >> 2) * 0x78 + (p & 3) * 0x18 + 0xD   # noqa: E731
sha = lambda blocks: hashlib.sha256(b"".join(x.tobytes() for b in blocks for x in b if x is not None)).hexdigest()[:16]   # noqa: E731
u = Snd(mono=(2,))


def idle_and_played(mode=GRAN):
    """nothing on: the sum of what goes out, the instructions of each block"""
    u.pads({p: (mode, MIX, p & 3) for p in range(16)})
    h, n = hashlib.sha256(), []
    for k in range(32):
        if k == 8:
            for p in range(16):
                u.note(p, n=54 + p)
        u.count_on()
        u.run(1)
        u.count_off()
        n.append(u.tot)
        h.update(u.s.out())
    return h.hexdigest()[:16], n


if sys.argv[1:] == ["pin"]:
    print(forked(idle_and_played))
    sys.exit()


def played(mode, off, blocks=20):
    """16 pads with an insert each -> by pad: the sum of the mix that goes in, whether what comes out is right, how loud; the cost"""
    u.pads({p: (mode, {**MIX, **at, **({"insfx": 0} if off else {})}, 0 if p < 13 else 2) for p, (n, at) in enumerate(ALL)})
    u.catch()
    far = {}

    def send(uc, a, sz, _):
        i = u.r32(uc.reg_read(UC_ARM_REG_R4) + 0x18)
        p, o = (i >> 8 & 3) * 4 + (i & 3), u.buf(uc.reg_read(UC_ARM_REG_R1))
        far.setdefault((p, SENDS[a]), []).append(max(float(np.abs(x - y).max()) for x, y in zip(o, u.got[p][-1][1]) if x is not None))
    for a in SENDS:
        u.uc.hook_add(UC_HOOK_CODE, send, begin=a, end=a)
    for p in range(16):
        u.note(p)
    out, cost = {}, u.each(blocks)
    for p in range(15, -1, -1):                                                     # (alone() uses the last pad's place)
        a, b = [x[0] for x in u.got[p]], [x[1] for x in u.got[p]]
        out[p] = dict(dry=sha(a), right=same(u.alone(p, a), b), n=len(a), two=a[-1][1] is not None, level=loud(a), off=loud([[x - y for x, y in zip(i, j) if x is not None]
                      for i, j in zip(a, b)]), sent=[len(far.get((p, t), [])) == blocks and max(far[p, t]) == 0 for t in SENDS.values()],
                      cost=cost[p])
    return out


row = struct.unpack("<3H", u.uc.mem_read(0x080EF630, 6))
check("a Granular pad's Conf page has the rows this is about", row == (0xDB, INS, INP), [hex(x) for x in row])

# ---- the inserts
wet, dry, smp = forked(played, GRAN, False), forked(played, GRAN, True), forked(played, SAMPLE, False)
wet, dry, smp = ({int(k): v for k, v in d.items()} for d in (wet, dry, smp))
bad = [ALL[p][0] for p in range(16) if not (wet[p]["right"] and wet[p]["n"] == 20 and wet[p]["dry"] == dry[p]["dry"])]
check(f"{len(WET)} effects and models on Granular pads: the pad's own grains (the ones it plays with Insert Off) through the insert alone, bit for bit", not bad, bad)
check("... heard, each of them", all(v["off"] > .03 * v["level"] > 0 for v in wet.values()), {ALL[p][0]: (round(v["off"], 4), round(v["level"], 4)) for p, v in wet.items()})
check("... Insert Off: the mix leaves as it came", all(v["off"] == 0 and v["level"] > .05 and v["right"] for v in dry.values()), dry)
check("... stereo; mono for a mono WAV; as a Sample pad's", all(v["two"] == (p < 13) == smp[p]["two"] for p, v in wet.items()), {p: v["two"] for p, v in wet.items()})
check("... the pad's sends to FX 1 and FX 2 and its output get exactly that", all(all(v["sent"]) for v in wet.values()), {ALL[p][0]: v["sent"] for p, v in wet.items()})
print("     instructions a block, Granular (Sample): " + ", ".join(f"{ALL[p][0]} {wet[p]['cost']:,} ({smp[p]['cost']:,})" for p in range(13)))
check("... each at a Sample pad's cost", all(wet[p]["cost"] <= smp[p]["cost"] * 1.03 for p in range(16)) and max(v["cost"] for v in wet.values()) < 20_000,
      {ALL[p][0]: (wet[p]["cost"], smp[p]["cost"]) for p in range(16)})


# ---- the live input
def live():
    out = []
    P = {0: (GRAN, {INP: 1}, 0), 1: (GRAN, {INP: 2}, 0), 2: (GRAN, {INP: 3}, 0), 3: (GRAN, {INP: 3}, None), 4: (GRAN, {INP: 3, INS: 1}, 0),
         5: (GRAN, {INP: 1}, 0), 6: (GRAN, {INP: 2}, 0), 7: (GRAN, {INP: 3}, 0), 8: (GRAN, {INP: 2}, 2), 9: (GRAN, {INP: 3, INS: 2}, 0),
         10: (GRAN, {INP: 3, "pfilter": 1, "pfmode": 2, "pfcutoff": 1000}, 0), 11: (GRAN, {INP: 3}, 0), 12: (GRAN, {}, 0), 13: (SAMPLE, {INP: 3}, 0), 14: (SAMPLE, {INP: 3}, 0)}
    name = {INP: "insinput", INS: "insfx"}
    u.pads({p: (m, {name.get(k, k): v for k, v in at.items()}, w) for p, (m, at, w) in P.items()})
    u.uc.mem_write(MUTED(11), b"\1")
    u.line = .1
    u.catch()
    u.run(20)
    u.got.clear()
    NOTES = (5, 6, 7, 8, 9, 14)
    for p in NOTES:
        u.note(p)
    per = u.each(12)

    def plus(p, g):
        s, (l, r), (il, ir) = P[p][1][INP], g[0], g[2]
        r = l if r is None and s == 3 else r
        return [l + (ir if s == 2 else il), None if r is None else r + (il if s == 1 else ir)]
    bad, two = {}, {}
    for p in P:
        if p in (10, 11, 12):
            continue
        g = u.got.get(p, [])
        want = [plus(p, x) for x in g]
        if INS in P[p][1]:
            want = u.alone(p, want)                       # (with what the insert did in the 20 blocks before: only one that starts here)
        two[p] = bool(g) and g[-1][0][1] is not None
        ok = len(g) == 12 and all(loud([[x[2][0]]]) > .05 and loud([[x[2][1]]]) > .05 for x in g) and (loud([x[0] for x in g]) > .05) == (p in NOTES)
        if not ok or not (same(want, [x[1] for x in g]) or INS in P[p][1]):
            bad[p] = len(g), ok
    out.append(("Input on a Granular pad, 1, 2 or 1+2, a WAV or none, no note at all: the pad gives the line, bit for bit; under a note: the grains and the line", not bad, bad))
    out.append(("... the grains stereo under a stereo WAV's note, else mono, as a Sample pad's", two == {p: p in (5, 6, 7, 9, 14) for p in two}, two))
    g = u.got.get(10, [])
    out.append(("... through the pad's own filter: High at its top leaves nothing of it", len(g) == 12 and loud([x[2] for x in g]) > .05 and loud([x[1] for x in g]) < .002,
                (len(g), loud([x[1] for x in g]))))
    out.append(("... a muted pad has none", not any(loud([x[1]]) for x in u.got.get(11, [])), len(u.got.get(11, []))))
    out.append((f"... the line costs {per[2]:,} instructions a block with no note, {per[7]:,} under one (a Sample pad's {per[13]:,}, {per[14]:,})",
                per[2] <= per[13] * 1.02 and per[7] <= per[14] * 1.02 and per[7] < 2600, per))
    # an edit, by the row's own message
    u.got.clear()
    u.msg(SET, 12, INP, 3, steps=5)
    g = u.got.get(12, [])
    ramp = np.arange(1, 129, dtype=np.float32) * np.float32(1 / 128)
    out.append(("... switched on by hand: fades in over one block, then whole", len(g) >= 2 and same([g[0][1]], [[0 + x * ramp for x in g[0][2]]])
                and same([x[1] for x in g[1:]], [x[2] for x in g[1:]]), len(g)))
    u.got.clear()
    u.msg(SET, 12, INP, 0, steps=5)
    g = u.got.get(12, [])
    k = [i for i, x in enumerate(g) if not same([x[1]], [x[2]])]
    out.append(("... and off: out over one block, then no more", 0 < len(k) < len(g) + 1 and k == list(range(k[0], len(g))) and k[0] < 4
                and same([g[k[0]][1]], [[0 + x * (np.float32(1) - ramp) for x in g[k[0]][2]]]) and loud([x[1] for x in g[k[0] + 1:]]) == 0, (k, len(g))))
    return out


def line_and_insert():
    """the insert starts on the pad's first block with the line: the line through it, bit for bit"""
    u.pads({p: (GRAN, {"insinput": 0, **at, **({"insthresh": 400} if n == "Gate" else {})}, 0) for p, (n, at) in enumerate(WET)})
    u.line = .1
    u.run(3)
    for p in range(13):
        u.s.setting(u.cell(p), INP, 3)                      # (the tick finds them, one pad a block: the line goes in whole)
    u.catch()
    u.run(26)
    bad = []
    for p in range(12, -1, -1):
        g = u.got.get(p, [])
        w = u.alone(p, [x[2] for x in g])
        if len(g) < 9 or not same(w, [x[1] for x in g]) or loud([x[1] for x in g]) < 1e-4 or same([x[1] for x in g], [x[2] for x in g]):
            bad.append((WET[p][0], len(g)))
    return [(f"Input with each of the {len(WET)} effects on a Granular pad, no note: the line through the insert, bit for bit", not bad, bad)]


def slots():
    at = [("insrate", "lfo2", 0, 800), ("insmix", 'midicc" mchan="3" ccnum="40', 1, 1000), ("insthresh", "lfo1", 0, 500), ("panpos", 'midicc" mchan="3" ccnum="41', 0, 1000)]
    u.load(u.project({p: (m, {"insfx": 1, "midimode": 1}, at, 0) for p, m in enumerate((GRAN, SAMPLE))}))
    look = lambda p: (u.slots(p), u.ins(p), bytes(u.uc.mem_read(u.bank + 8 + p * SET_N, 2)).hex(), bytes(u.uc.mem_read(u.bank + 12 + p * SET_N, 24)).hex())   # noqa: E731
    was = [look(p) for p in (0, 1)]
    for p in (0, 1):
        u.note(p)
    for v in (100, 20, 127):
        u.cc(3, 40, v, steps=3)
        u.cc(3, 41, v, steps=3)
    now = [look(p) for p in (0, 1)]
    pan = [u.store(p).get(0x62) for p in (0, 1)]
    return [("the insert's own knobs: no slot plays on them, a Granular pad as a Sample pad (an LFO 1, an LFO 2, a CC slot in the file: kept, the knobs stay)",
             now[0] == was[0] == was[1] == now[1] and len(was[0][0]) == 4, (was, now)),
            ("a CC on the Conf page's Pan turns it on both", pan == [1000, 1000], pan)]


for fn in (live, line_and_insert, slots):
    for x in forked(fn):
        check(*x)

# ---- nothing on
h, n = forked(idle_and_played)
check("Insert Off, Input Off: 16 Granular pads' sound is CYB2.11's, bit for bit, idle and with notes", h == SOUND, h)
check("... at its instructions or fewer, block by block", len(n) == len(WAS) and all(a <= b for a, b in zip(n, WAS)), [(k, a, b) for k, (a, b) in enumerate(zip(n, WAS)) if a > b][:5])
done()
