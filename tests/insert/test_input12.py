"""Input on In 1+2 (2.12, insedit.c in_two; every kind of pad: test_input12_kinds.py): In 1 on the left and In 2 on the right with no
note and under a mono WAV, where a pad's mix had one channel and In 2 was lost. Whole firmware, noise at power-on, the Pad FX running, a
tone at each input.
- In 1, In 2 and Off are CYB2.11's: with no note, under a mono and a stereo WAV's, with inserts, Saturation, the pad's own filter and
  delay, an edit from Off and back (2.6's fade): what every pad's insert step gives and what goes out, bit for bit, and in no block an
  instruction more (that build in this same scene: python test_input12.py pin);
- without BBEXTRA.BIN In 1+2 is 2.11's too: In 1 on both sides;
- In 1+2: the insert gets the two sides, and the pad's sends, its meter and its output get them; muted: nothing;
- no step on either side as an edit goes from any source to any other, twice in a row too, on a pad with each insert, Saturation, its own
  filter and delay; both inputs plugged, or one alone; with no note, under a mono one. As Input goes from In 1+2 to In 1 or Off the pad
  keeps two channels for a while, alike, then has one again;
- what In 1+2 costs."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import itertools

from insgranrig import *
from unicorn.arm_const import UC_ARM_REG_R4

# CYB2.11: ONE's pads, what each insert step gave and the output, their sums; its instructions in each block (all pads but the one
# switched by hand), and each pad's in all of them
SOUND = ["f44e70f1cf68", "9f7d704d0fe3", "7a65ec224403", "f9b0f7d71e4b", "3a83c9811d46", "040abf3196e1", "3c15edd12ad1", "2318e2ec7fb3", "3c77ca1dc0e3",
         "8a48a06ada2c", "0cb569587019", "33f023593b44", "b67fc3de981c", "79391703bf33", "0d01c0f16863", "404fabcdd21f"]
COST = [[57828, 43388, 43371, 43371, 43472, 43411, 66995, 62004, 62006, 62029, 62115, 62077, 62080, 62080, 62051, 62083, 62114, 62049, 62017, 62016,
         61991, 62014, 62015, 61992, 62047, 62028, 62064, 62083, 62072, 62061, 62020, 61983, 62046, 62046, 62075, 62080],
        [56988, 56952, 50718, 66072, 238104, 271794, 133262, 174583, 297842, 50718, 218190, 65641, 270527, 189783]]
BARE = ["59dcd585a096", "7afaec779ea1", "44f435244cee"]
SENDS = {0x0805AA42: "FX 1", 0x0805AA2A: "FX 2", 0x0805AA12: "the meter and the output"}
MUTED = lambda p: fwrig.APP + 0x8A88 + (p >> 2) * 0x78 + (p & 3) * 0x18 + 0xD   # noqa: E731
sha = lambda *v: hashlib.sha256(b"".join(x.tobytes() for x in v if x is not None)).hexdigest()[:12]   # noqa: E731


def tone(f, ch):
    a = (np.sin(2 * np.pi * f * np.arange(48000 * 2) / 48000)[:, None] * np.ones(ch) * 6000).astype("<i2").tobytes()
    b = b"WAVE" + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, ch, 48000, 96000 * ch, 2 * ch, 16) + struct.pack("<4sI", b"data", len(a)) + a
    return b"RIFF" + struct.pack("<I", len(b)) + b


ONE = [(1, {}, None), (2, {}, None), (1, {}, 2), (2, {}, 0), (1, {"insfx": 1}, None), (2, {"insfx": 2}, 2), (1, {"pfilter": 1, "pfcutoff": 500}, None),
       (2, {"pdtype": 1, "pdsend": 500}, 2), (0, {"insfx": 1}, 0), (0, {}, None), (1, {"overdrive": 600}, 2), (1, {"insfx": 3, "insthresh": 300}, None),
       (0, {"pfilter": 1, "pfcutoff": 500}, 2), (2, {"insfx": 4, "instrattack": 700}, 0), (0, {"insfx": 2}, 2)]


def as_before(u):
    """pads on Off, In 1 and In 2 -> what each gives and the whole output, summed; what each pad's insert step takes in every block"""
    u.pads({p: (SAMPLE, {"insinput": i, **at}, w) for p, (i, at, w) in enumerate(ONE)})
    u.line = .1
    u.catch()
    out, cost, HAND = [], [], {14: 1, 20: 0, 24: 2, 30: 0}
    for k in range(36):
        if k == 6:
            for p in range(len(ONE)):
                u.note(p, n=60 + p)
        if k in HAND:
            u.msg(SET, 9, INP, HAND[k], steps=0)
        u.order.clear()
        u.count_on("insert_process")
        u.steps(1)
        u.count_off()
        cost.append([sum(n for q, n in zip(u.order, u.fn["insert_process"]) if q == p) for p in range(len(ONE))])
        out.append(np.frombuffer(bytes(u.s.out()), np.uint8))
    return [sha(*(x for g in u.got[p] for x in g[1])) if p in u.got else None for p in range(len(ONE))] + [sha(*out)], [
        [sum(v[:9] + v[10:]) for v in cost], [sum(v[p] for v in cost) for p in range(len(ONE)) if p != 9]]


def bare(u):
    """without bank 2: In 1+2 with no note, a mono note, a stereo one"""
    u.pads({p: (SAMPLE, {"insinput": 3}, w) for p, w in enumerate((None, 2, 0))})
    u.line = .1
    u.catch()
    u.run(6)
    for p in range(3):
        u.note(p)
    u.run(10)
    g = u.got[0][-1]
    return [sha(*(x for g in u.got[p] for x in g[1])) for p in range(3)], g[1][1] is None and bool(np.array_equal(g[1][0], g[2][0]))


u = Snd(mono=(2,))
if sys.argv[1:] == ["pin"]:
    d, c = forked(as_before, u)
    print("SOUND =", d, "\nCOST =", c)
    print("BARE =", forked(bare, Snd(b2live=False, mono=(2,)))[0])
    sys.exit()
d, c = forked(as_before, u)
check("In 1, In 2 and Off: 15 pads and the output, 36 blocks, an edit from Off to In 1, off, In 2, off by hand: CYB2.11's bytes", d == SOUND, (d, SOUND))
check(f"... in no block an instruction more, no pad ({sum(c[0]):,} in all, {sum(COST[0]):,})",
      all(a <= b for v, w in zip(c, COST) for a, b in zip(v, w)) and len(c[0]) == len(COST[0]), (c, COST))
d, ok = forked(bare, Snd(b2live=False, mono=(2,)))
check("without BBEXTRA.BIN In 1+2 is as in CYB2.11: In 1 on both sides until something stereo sounds", ok and d == BARE, (d, BARE))


# ---- In 1+2
def two():
    P = [({}, None), ({}, 2), ({}, 0), ({"insfx": 1}, None), ({"insfx": 2}, 2), ({"overdrive": 600}, None), ({"pfilter": 1, "pfcutoff": 900}, None), ({}, 2)]
    u.pads({p: (SAMPLE, {"insinput": 0, "fx1send": 500, "fx2send": 400, **at}, w) for p, (at, w) in enumerate(P)})
    u.line = .1
    u.run(3)
    for p in range(len(P)):
        u.s.setting(u.cell(p), INP, 3)                       # (the tick finds them, one pad a block: the line goes in whole)
    u.uc.mem_write(MUTED(7), b"\1")
    u.catch()
    sent = {}

    def send(uc, a, sz, _):
        i = u.r32(uc.reg_read(UC_ARM_REG_R4) + 0x18)
        p, o = (i >> 8 & 3) * 4 + (i & 3), u.buf(uc.reg_read(UC_ARM_REG_R1))
        sent.setdefault(SENDS[a], {}).setdefault(p, []).append(o[1] is not None and same([o], [u.got[p][-1][1]]))
    for a in SENDS:
        u.uc.hook_add(UC_HOOK_CODE, send, begin=a, end=a)
    u.uc.ctl_flush_tb()
    u.run(26)
    for p in range(7):
        u.note(p)
    u.run(12)
    bad = []
    for p in range(6, -1, -1):
        g = u.got.get(p, [])
        want = [[x[0][0] + x[2][0], (x[0][0] if x[0][1] is None else x[0][1]) + x[2][1]] for x in g]
        if "insfx" in P[p][0]:
            want = u.alone(p, want)                          # (the insert starts on the pad's first block with the line)
        if len(g) < 18 or not (p == 6 or same(want, [x[1] for x in g])) or not (loud([x[1][:1] for x in g]) > .01 < loud([x[1][1:] for x in g])):
            bad.append((p, len(g)))
    ok = {n: [p for p, v in d.items() if p < 7 and p != 5 and not all(v)] for n, d in sent.items()}
    return bad, ok, sorted(len(d) for d in sent.values()), loud([x[1] for x in u.got.get(7, [])])


bad, sent, n, quiet = forked(two)
check("In 1+2 with no note, under a mono WAV and a stereo one, through a Phaser and a Flanger: the insert gets In 1 on the left and In 2 on the right, bit for bit", not bad, bad)
check("... FX 1, FX 2, the meter and the output get the pad's two sides", n == [7, 7, 7] and not any(sent.values()), (n, sent))
check("... a muted pad has none", quiet == 0, quiet)

# ---- no steps
u.s.card.files["g2.wav"] = tone(150, 1)
ON = [("no effect", {}), ("Saturation", dict(overdrive=600)), ("Phaser", dict(insfx=1, insfeedback=500)), ("Vibe", dict(insfx=1, insphaser=2, insspread=1000)),
      ("Flanger", dict(insfx=2, insfeedback=500, insspread=700)), ("Tape", dict(insfx=2, insflanger=2, insspread=1000)),
      ("Gate", dict(insfx=3, insthresh=300, insfloor=0)), ("Transient", dict(insfx=4, instrattack=700, instrsustain=-400)),
      ("Saturation, Flanger", dict(overdrive=600, insfx=2, insspread=700)), ("filter", dict(pfilter=1, pfcutoff=500)),
      ("delay, Flanger", dict(pdtype=1, pdsend=500, insfx=2)), ("filter, Saturation", dict(pfilter=1, pfcutoff=500, overdrive=600))]


def edits(seq, line, wav=None, gap=6):
    """Input taken through seq, `gap` blocks each, on a pad with each of ON -> by pad and side: the sharpest corner of what it sends out
    (its second difference), the usual one, its height, or the line's; whether it had two channels in each block"""
    u.pads({p: (SAMPLE, {"insinput": seq[0], **at}, wav) for p, (n, at) in enumerate(ON)})
    u.line = line
    bus, zero = {}, np.zeros(128, np.float32)
    if wav is not None:
        for p in range(len(ON)):
            u.note(p)
    u.run(20)

    def send(uc, a, sz, _):
        i = u.r32(uc.reg_read(UC_ARM_REG_R4) + 0x18)
        l, r = u.buf(uc.reg_read(UC_ARM_REG_R1))
        bus.setdefault((i >> 8 & 3) * 4 + (i & 3), {})[u.s.blocks] = l.copy(), (l if r is None else r).copy(), r is not None
    u.uc.hook_add(UC_HOOK_CODE, send, begin=0x0805AA12, end=0x0805AA12)
    u.uc.ctl_flush_tb()
    b0 = u.s.blocks
    for v in seq[1:]:
        for p in range(len(ON)):
            u.msg(SET, p, INP, v, steps=0)
        u.steps(gap)
    out = {}
    for p in range(len(ON)):
        g = [bus.get(p, {}).get(k, (zero, zero, None)) for k in range(b0, u.s.blocks)]
        r = []
        for c in (0, 1):
            x = np.concatenate([v[c] for v in g]).astype(np.float64)
            j = np.abs(np.diff(x, 2))
            r.append((float(j.max()), float(np.sort(j)[int(len(j) * .97)]), max(float(np.abs(x).max()), 2 * max(line)), int(j.argmax()) // 128))
        out[p] = r, [v[2] for v in g]
    return out


ALLWAYS = [1, 3, 1, 3, 2, 3, 0, 3, 0, 1, 2, 1, 3, 0, 2, 3, 3, 0]             # but In 1 or In 2 to Off: 2.6's (test_liveinfade.py)
RUNS = {"to In 1+2, from it and between In 1 and In 2, 6 blocks each": (ALLWAYS, (.1, .1)), "In 1 alone plugged": (ALLWAYS, (.1, 0)), "In 2 alone": (ALLWAYS, (0, .1)),
        "under a mono note": (ALLWAYS, (.1, .06), 2), "a switch in every block": ([1, 3, 0, 3, 1, 3, 2, 0, 3, 1, 0, 2, 3, 1, 1, 1], (.1, .1), None, 1)}
for name, a in RUNS.items():
    d = {int(p): v for p, v in forked(edits, *a).items()}
    bad = {ON[p][0]: r for p, (r, _) in d.items() if any(top > usual + high / 40 for top, usual, high, _ in r)}
    check(f"by hand, {name}: no step on either side, {len(ON)} pads with and without effects", not bad and all(max(v[2] for v in r) > .02 for r, _ in d.values()), bad)
d = {int(p): v[1] for p, v in forked(edits, [1, 3, 1, 3, 0], (.1, .1), None, 80).items()}
n = [len(list(g)) for _, g in itertools.groupby(d[0])]
check("... two channels while on In 1+2 and 64 blocks after, one from then on; none once Off is over",
      d[0][:2] == [False, True] and n == [1, 80 + 1 + 64, 15, 80 + 1 + 64, 14] and d[0][146:161] == [False] * 15 and d[0][-14:] == [None] * 14, n)


# ---- what it costs
def cost(at, wav):
    u.pads({p: (SAMPLE, {"insinput": p, **at}, wav) for p in (1, 2, 3)})
    u.line = .1
    u.run(8)
    if wav is not None:
        for p in (1, 2, 3):
            u.note(p)
    u.run(6)
    u.catch()
    return u.each(16)


def block(i, at, wav):
    """the audio task, one pad"""
    u.pads({0: (SAMPLE, {"insinput": i, **at}, wav)})
    u.line = .1
    u.run(8)
    if wav is not None:
        u.note(0)
    u.run(6)
    u.count_on()
    u.run(16)
    u.count_off()
    return u.tot // 16


for name, at, wav, top in (("no note", {}, None, 1.9), ("a mono note", {}, 2, 1.9), ("a stereo note", {}, 0, 1.05), ("a Flanger, no note", {"insfx": 2}, None, 2.1)):
    d = {int(p): v for p, v in forked(cost, at, wav).items()}
    a, b = (forked(block, i, at, wav) for i in (1, 3))
    check(f"{name}: In 1+2 takes {d[3]:,} instructions a block in the pad's insert step, In 1 {d[1]:,}; the whole audio task {b:,}, {a:,}", d[3] <= top * d[1] and b < a + 7000, d)
done()
