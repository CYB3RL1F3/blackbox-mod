"""MOD SEQ and LIVE REC on a Clip's Reverse and a Slicer's Direction (2.11: revmod.c, seqsrc.c, liverec_eng.c): whole firmware,
noise at power-on, real sequences, stock's REC button, the clips' own files read back by their numbers.
- MOD SEQ: a clip held over the steps goes each step's way, with no step missed; a slice played on each step has its way from its
  first frame;
- LIVE REC: the hand's turns of the Clip's row, and of the slice's Direction, recorded while it plays, play back turn for turn, loop
  after loop; the take taken off: the row, the slice's own Direction."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import revrig as V
import seqrig as S
from fwrig import APP, SCRATCH
from revrig import CLIP, CREV, REV, check, cvalue, done, frames, streams, ways

SETPAR, REC_BTN = 0x0809FA50, 0x080524CD


def view(u):
    """revrig's eyes on another rig's unit"""
    v = V.Clips.__new__(V.Clips)
    v.s, v.e, v.uc, v.sym = u.s, u.s.e, u.s.uc, u.s.e.sym
    v.tap()
    return v


def on_pads(x, pads):
    """{pad: (settings, slots' lines, slices)} into a project"""
    import re
    for p, (at, mods, cuts) in pads.items():
        m = re.search(rf'(<cell row="{p >> 2}" column="{p & 3}" layer="0" filename="[^"]*" type="sample">\n *<params )([^\n]*)(/>\n)( *<slices/>)', x)
        prm = m.group(2)
        for k, w in {**V.FLAT, **at}.items():
            prm, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{w}"', prm)
            prm += "" if n else f' {k}="{w}"'
        mods = "".join(f'<modsource dest="{d}" src="{s}" slot="{k}" amount="{a}"/>\n' for d, s, k, a in mods)
        x = x.replace(m.group(0), m.group(1) + prm + m.group(3) + mods + ("<slices>" + "".join(f'<slice pos="{c}"/>' for c in cuts) + "</slices>" if cuts else m.group(4)))
    return x


# ---- MOD SEQ (1/16 at 120: a step is 46.9 blocks, 6000 frames). A sequence for pads: the clip on step 1, held; a slice on every step
VALUES = [127, 0, 1, 90, 0, 0, 64, 0, 127, 127, 0, 5, 0, 0, 1, 0]
SLICER = {"cellmode": 2, "samtrigtype": 0, "loopmode": 0, "playthru": 0, "slicersync": 0, "quantsize": 7, "synctype": 0, "polymode": 0, "interpqual": 0}
S.FILES.update({"h2.wav": V.UPWAV(48000), "h3.wav": V.UPWAV(48000), "h4.wav": V.UPWAV(48000)})
u = S.Unit()
SEQS = {(0, 0): [S.lay(events=[S.note(0, chan=0x102, ln=16)] + [S.note(k, chan=0x103) for k in range(16)])],
        (0, 1): [S.lay(dict(dispmode=3), events=[S.note(k, pitch=v) for k, v in enumerate(VALUES) if v])]}
SLOT = [("reverse", "seq2g0", 0, 1000)]
u.load(on_pads(S.project(u.base, SEQS, 120).decode("utf-8"), {2: ({**CLIP, "beatcount": 2, "samtrigtype": 1}, SLOT, ()), 3: (SLICER, SLOT, range(0, 48000, 6000))}).encode())
v = view(u)
u.play([(0, 0), (0, 1)])
for v.bk in range(1, 780):                                    # (the transport's first block is in it: 0)
    u.step(1)
t0 = min(s["t0"] for s in streams(v.got, 2))
g = {}
for t, w in ways(streams(v.got, 2)):
    k, at = divmod(t - t0, 6000)
    if at >= 256 + 128:                                      # (a block, and the fade)
        g.setdefault(k, set()).add(w)
g = [g.get(k) for k in range(16)]
want = [int(x > 0) for x in VALUES]
check("MOD SEQ: a clip held over sixteen steps goes each one's way", g == [{w} for w in want], (g, want))
one = [(s["t0"], frames(s["x"][:1])[0]) for s in streams(v.got, 3)][:16]
check("...a slice on every step: from its first frame, or from its last", len(one) == 16 and [f % 6000 for _, f in one] == [5999 * w for w in want], one)

# ---- LIVE REC
import padfxrig as Q  # noqa: E402
ENGINE, LANE = 0x24037038, 128
q = Q.Unit()
s, e = q.s, q.e
s.card.files.update({"g0.wav": V.UPWAV(48000), "g1.wav": V.UPWAV(144000)})
e.stub(0x08069A94)                                           # stock's transport stop: held off while the takes play
FREE = {**V.FLAT, **CLIP, "synctype": 6, "beatcount": 2, "samtrigtype": 1}                               # (Sync None: no grid to wait for)
load = lambda at, wav: q.load(q.project({0: (0, at, [("reverse", "lv", 0, 1000)], wav)}).replace('globtempo="120"', 'globtempo="250"'))
load(FREE, 0)
v = view(q)
state = s.call(q.sym["lr_state"] & ~1)[1] & 0xFFFFFFFF


def lanes():
    pool = q.r32(state)
    return [(q.r16(a + 14), q.r8(a + 16), q.r32(a + 20)) for a in range(pool + 32, pool + 32 + 16 * LANE, LANE) if q.r8(a + 9)] if pool else []


def rec():
    for down in (1, 0):
        assert s.call(REC_BTN, ENGINE, down, on="audio")[0], s.b.crashes


def hand(x):
    if MODE == 1:
        q.uc.mem_write(SCRATCH + 0x800, struct.pack("<IHH", 0x080EAF38, 0, 0))
        assert s.call(SETPAR, APP, SCRATCH + 0x800, CREV, x)[0], s.b.crashes
    else:                                                    # rename.c pn_notify_b2: Direction, Reversed or Forward
        assert s.call(q.sym["chop_dir_set"] | 1, APP + 0x1840, x)[0], s.b.crashes


def run(n, taps={}):
    """each block's way, by its last read"""
    v.got.clear()
    for v.bk in range(n):
        if v.bk in taps:
            hand(taps[v.bk])
        q.steps(1)
    o = [None] * n
    for t, w in ways(streams(v.got, 0)):
        o[t // 128] = w
    return o


def start():
    q.steps(360)                                             # (the rig's faked card change stops every note once, late after a load)
    q.uc.mem_write(ENGINE + 0x38, b"\x01")                   # playing
    q.steps(4)
    if q.r8(ENGINE + 0x143):
        rec()
        q.steps(1)
    s.pad_msg(0x42, 0, 0, 60, 100)
    q.steps(60)


def flips(o):
    o = [(i, x) for i, x in enumerate(o) if x is not None]
    return [i for (_, a), (i, b) in zip(o, o[1:]) if a != b]


near = lambda a, b, n=4: len(a) == len(b) and all(abs(x - y) <= n for x, y in zip(a, b))
TAPS = {6: 1, 20: 0, 50: 1, 58: 0, 90: 1, 110: 0}
for MODE, name in ((1, "a Clip's row"), (2, "a Slicer's Direction")):
    if MODE == 2:
        q.uc.mem_write(ENGINE + 0x38, b"\0")
        load({**V.FLAT, **SLICER, "samtrigtype": 1}, 1)
        v = view(q)
    start()
    before = run(3)
    check(f"LIVE REC, {name}: a lane under Reverse, no take, forwards", [x[:2] for x in lanes()] == [(REV, 0)] and set(before) <= {0, None} and 0 in before, (lanes(), before))
    rec()
    took = run(130, TAPS)
    rec()
    check("...while it records it turns with the hand", near(flips(took), list(TAPS)), flips(took))
    q.steps(1)
    l = lanes()
    play = run(390)
    f = flips(play)
    gaps = [(b - a) % 130 for a, b in zip(list(TAPS) * 2, (list(TAPS) * 2)[1:])]                       # (the take is 130 blocks round)
    at = next((k for k in range(6) if near([b - a for a, b in zip(f[k:], f[k + 1:k + 7])], gaps[:6])), None)
    check("...played back turn for turn, three times round", l == [(REV, 1, 130)] and len(f) >= 17 and at is not None and all(abs(b - a - 130) <= 2 for a, b in zip(f, f[6:])), (l, f))
    q.w16(q.cell(0) + 0x14, 0)                               # the slot taken off
    q.steps(30)
    check("...taken off: forwards", set(run(140)) <= {0, None} and not lanes(), lanes())
check("no crash, no wild read", not any(k.b.crashes or k.b.wild for k in (u.s, s)), (u.s.b.crashes, s.b.crashes))
done()
