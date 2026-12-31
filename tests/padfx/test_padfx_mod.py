"""What moves a pad filter's and a pad delay's settings (padfx.c): the engine, whole firmware, noise at power-on, FZ + DN.
- each source on each of the nine: what the sound reads (val[]) is the knob + Amount x the source, held to the range, a list to
  the nearest of its names, Time (0..1 over its list) as it is, every block; the source is the engine's own: LFO 1, 2 and 3, ENV, VEL, KEY, the four duck shapes of
  pad 1 and one of another pad, MOD SEQ, Mod Wheel, Pitch bend; a list under an LFO goes through all its names;
- MOD SEQ is heard in the block its value moves in, as on Main's knobs;
- taken off: the knob's own number again, nothing left running (LFO 2 / 3, MOD SEQ states), another user's LFO goes on;
- what it costs.
test_padfx_note.py: a note's own VEL, KEY, LFO 1, ENV. test_padfx_cc.py: the MIDI CCs. test_padfx_rec.py: LIVE REC."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from padfxrig import *

ENGINE = 0x24037038
AT = {"pfcutoff": 500, "pfres": 500, "pfmode": 1, "pfilter": 1, "pddiv": 6, "pdfeedback": 500, "pdsend": 500, "pdtype": OFF, "pdtime": 107, "polymode": 2}
BASE = [0.5, 0.5, 1, 1, 6, 0.5, 0.5, 0, 0.2]
SRC = ["lfo1", "lfo2", "lfo3", "env1", "velocity", "key", "mod4", "mod3", "mod2", "mod1", "seq1g0", "mod4p3"]
AMT = [1000, -700, 1000, 1000, 1000, 1000, 1000, 1000, 1000, -1000, 1000, 1000]
PAR = 4 * N_SET + 8 * N_SET + 4 * 8              # struct pf_pad: val, base, lat, par
u = Unit()
S, e = u.s, u.e
seq = [0]
e.stubs[u.sym["stepmod_value"] & ~1] = lambda: e.ret(seq[0])
all_ = lambda src, a, sl=0: [(n, src, sl, a) for n in XML]
ONE = {p: 1 for p, a in enumerate(AMT) if a < 0}                # (the delay's Mode Normal where the source pulls down)
u.load(u.project({p: (0, {**AT, "pdtype": ONE.get(p, OFF), "lfo2rate": 13, "lfo3wave": 4, "lfo3trig": 0, "lfo3rate": 12, "lforate": 700, "lfoamount": 1000}, all_(s, a), 0)
                  for p, (s, a) in enumerate(zip(SRC, AMT))}))


def blocks(n=1, f=None):
    for _ in range(n):
        assert S.audio_block(), S.b.crashes
        if f:
            f()


def par(p, k):
    """the four entries of the setting's sum: (source's address, Amount)"""
    a = u.pad(p) + PAR + 0x34 * k
    return [(u.r32(a + 8 * i), u.rf(a + 8 * i + 4)) for i in range(4)]


def law(p, k, now):
    x = (ONE.get(p, 0) if k == HOW else BASE[k]) + sum(a * now(s) for s, a in par(p, k)[1:] if s)
    x = min(max(x, 0.0), float(TOP[k]) if k in LIST else 1.0)
    return float(int(x + 0.5)) if k in LIST else x


seen = {p: [[] for _ in range(N_SET)] for p in range(len(SRC))}
bad, was = [], {}


def look():
    """every setting of every pad: the knob + its slots, the sources read where the engine keeps them, as they are in this block
    (LFO 2 / 3, which lfo.c works out after the settings: as they were in the last)"""
    for p in seen:
        for k in range(N_SET):
            v = u.rf(u.pad(p) + 4 * k)
            seen[p][k].append(v)
            if abs(v - law(p, k, lambda s: was.get(s, u.rf(s + 4)) if p in (1, 2) else u.rf(s + 4))) > 2e-6:
                bad.append((SRC[p], XML[k], v, law(p, k, lambda s: u.rf(s + 4))))
    for p in (1, 2):
        s = par(p, 0)[1][0]
        was[s] = u.rf(s + 4)


# ---- each source, each setting
blocks(4)
look()
bad.clear()
for p in (0, 2, 3):
    S.pad_msg(0x42, p >> 2, p & 3, 60, 100)
for n in range(150):
    seq[0] = n * 3 & 127
    blocks(1, look)
check("twelve sources on nine settings, 150 blocks: the knob + Amount x the source, held to the range, a list to the nearest name",
      not bad, (len(bad), bad[:3]))
check("...one source each, the duck shapes in the engine's own places", all(sum(s != 0 for s, _ in par(p, k)) == 2 for p in seen for k in range(N_SET)) and
      [par(p, 0)[1][0] - ENGINE for p in (6, 7, 8, 9)] == [0xD600, 0xD664, 0xD6C8, 0xD72C],
      [hex(par(p, 0)[1][0] - ENGINE) for p in (6, 7, 8, 9)])
hi = lambda p, k: (min(seen[p][k]), max(seen[p][k]))
moved = [s for p, s in enumerate(SRC) if s not in ("velocity", "key") and not all(hi(p, k)[1] > hi(p, k)[0] for k in range(N_SET))]
check("LFO 1, 2, 3, ENV, EXP1, EXP2, PUMP, LINR on pad 1, EXP1 on pad 3, MOD SEQ: each moves all nine", not moved, {s: [hi(SRC.index(s), k) for k in range(N_SET)] for s in moved})
check("a MOD SEQ at 127, Amount 100 %: the top of each", [round(hi(10, k)[1], 3) for k in range(N_SET)] == [1, 1, 3, 2, 16, 1, 1, 4, 1], [hi(10, k) for k in range(N_SET)])
check("an LFO on the two Modes and Filter: every name", all(set(seen[2][k]) | set(seen[1][k]) == set(range(TOP[k] + 1)) for k in (MODE, FILT, HOW)),
      [sorted(set(seen[2][k])) for k in LIST])
seq[0] = 0
blocks(4)
a = u.val(10, CUT)
seq[0] = 127
blocks(1)
check("MOD SEQ: a step's value in the block it changes in", (a, u.val(10, CUT)) == (0.5, 1.0), (a, u.val(10, CUT)))
S.pad_msg(0x43, 0, 3, 60, 0)
blocks(500)
check("ENV: back to the knob's own once the note is over", max(seen[3][RES]) > 0.95 and [u.val(3, k) for k in range(N_SET)] == BASE, u.vals(3))

# ---- MIDI's own
WH = all_("modwheel", 500) + [(n, "pitchbend", 1, 400) for n in XML[:3]]
u.load(u.project({p: (p, {**AT, "midimode": 1}, WH, 0) for p in range(4)}))


def midi(*b):
    h = u.r32(MIDI + 0x204)
    for k, x in enumerate(b):
        u.uc.mem_write(MIDI + ((h + k) & 0x1FF), bytes([x]))
    u.w32(MIDI + 0x204, h + len(b))
    u.steps(2)
    return {p: u.vals(p) for p in range(4)}


got = midi(0xB0, 1, 127)
check("Mod Wheel at its top on the pad's MIDI In, Amount 50 %: Sample, Clip, Slicer, Granular", all(v == [0.996, 0.996, 2, 2, 14, 0.996, 0.996, 2, 0.696] for v in got.values()), got)
midi(0xB0, 1, 0)
got = midi(0xE0, 127, 127)
check("Pitch bend at its top, Amount 40 %", all(v == [0.9, 0.9, 2, 1, 6, 0.5, 0.5, 0, 0.2] for v in got.values()), got)

# ---- taken off
lst = [(n, "lfo2", 0, 300) for n in XML[1:]] + [(n, s, 1, 300) for n, s in zip(XML[1:5], ("lfo3", "seq1g0", "seq2g3", "seq3g0"))]
u.load(u.project({**{p: (0, AT, lst, 0) for p in range(10)}, 10: (0, {**AT, "fx1send": 500}, [("fx1send", "lfo2", 0, 300), ("pdsend", "lfo2", 0, 300)], 1)}))
m, sq = S.call(u.sym["master_block_b2"] | 1)[1], u.j3() + u.header("J3_SEQSRC")
active, states = lambda: u.r32(m + 0x56800 + 8), lambda: bin(u.r32(sq)).count("1")
S.pad_msg(0x42, 2, 2, 60, 100)
u.steps(20)
check("ten pads with LFO 2, LFO 3 and three MOD SEQ slots: thirty states, one a slot, every slot read", states() == 30 and active() & 0xFFFFF == 0xFFFFF and
      all(sum(s != 0 for k in range(N_SET) for s, _ in par(p, k)[1:]) == 12 for p in range(10)), (hex(active()), states(), [[s != 0 for s, _ in par(9, k)] for k in range(4)]))
for p in range(11):
    n = u.r16(u.cell(p) + 0x14)
    u.w16(u.cell(p) + 0x14, 0 if p < 10 else 1)         # (pad 11: the one on its FX 1 send stays)
u.steps(20)
check("...taken off: the knobs' own numbers, no LFO worked out for them, no MOD SEQ state left; one a send uses too goes on",
      all([u.val(p, k) for k in range(N_SET)] == BASE for p in range(11)) and active() & 0xFFFFFF == 0x100000 and states() == 0, (hex(active()), states(), u.vals(0), u.slots(10)))
u.count_on("pdfx_tick")
blocks(2)
u.count_off()
check("...and the tick is over at once", max(u.fn["pdfx_tick"]) <= 16, u.fn)

# ---- the cost
u.load(u.project({p: (p & 3, AT, all_("lfo2", 300) + [(n, "velocity", 1, 300) for n in XML[:3]], p & 1) for p in range(16)}))
u.count_on("pdfx_tick", "pf_frame")
u.steps(8)
u.count_off()
tick, frame = max(u.fn["pdfx_tick"]), max(u.fn["pf_frame"])
print("   sixteen pads of twelve slots, instructions: pdfx_tick", tick, " pf_frame", frame)
check("sixteen pads, twelve slots each: 9,500 instructions a block at most (0.9 % of one), 6,000 a frame", tick <= 9500 and frame <= 6000, (tick, frame))
check("no crash, no wild read", not S.b.crashes and not S.b.wild, (S.b.crashes, S.b.wild[:3]))
done()
