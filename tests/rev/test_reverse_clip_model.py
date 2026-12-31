"""Reverse on a Clip pad in every reader (2.11: stretch_dsp.c slip_read, str_clip_m): stock's with a pitch, a tempo, the machines,
Smooth, Keyframe and Cyclic: whole firmware, noise at power-on, FZ + DN, the transport on.
- started On: read by read, what the same clip gives forwards with its file reversed on the card;
- turned while it plays, back, and turned again a block later: no step that is not the reader's own, and no more slot of the models taken
  than the pads need."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

LEN = {"m": 24000, "f": 30000, "s": 19200, "l": 96000}       # a beat at 120; one that has to play faster; slower; a bar
READERS = [
    [("1/16", "m", {}), ("pitch +7", "m", {"pitch": 7000}), ("faster, Sync Slice", "f", {"beatcount": 1, "synctype": 0}), ("Loop Off, slower", "s", {"beatcount": 1, "loopmode": 0}),
     ("Sync 1 bar, -12", "l", {"synctype": 1, "pitch": -12000}), ("HighQ +3.5", "m", {"interpqual": 1, "pitch": 3500}), ("SP-12, slower", "s", {"beatcount": 1, "interpqual": 3}),
     ("S950 +7", "m", {"interpqual": 4, "pitch": 7000})],
    [("Smooth 1:1", "m", {"stretch": 1}), ("Smooth faster", "f", {"stretch": 1, "beatcount": 1}), ("Smooth slower +5", "s", {"stretch": 1, "beatcount": 1, "pitch": 5000}),
     ("Keyframe faster", "f", {"stretch": 2, "beatcount": 1}), ("Keyframe 1 bar -7", "l", {"stretch": 2, "synctype": 1, "pitch": -7000}), ("Cyclic faster +5", "f", {"stretch": 3, "beatcount": 1, "pitch": 5000}),
     ("Cyclic slower", "s", {"stretch": 3, "beatcount": 1}), ("Smooth faster, SP1200", "f", {"stretch": 1, "beatcount": 1, "interpqual": 2})]]
files = {}
for k, n in LEN.items():
    x = 0.5 * np.sin(2 * np.pi * 220.3 * np.arange(n) / 48000 + 0.7)
    files.update({k + ".wav": wav(x), k + "r.wav": wav(x[::-1])})


def pads(part):
    """1 .. 8: the clip, Reverse On; 9 .. 16: the clip with its file reversed, a slot on Reverse"""
    p = {}
    for i, (_, f, kw) in enumerate(READERS[part]):
        c = {**CLIP, "gaindb": -18000, **kw}
        p[i] = (f + ".wav", {**c, "cliprev": 1}, [])
        p[8 + i] = (f + "r.wav", c, [("reverse", "modwheel", 0, 1000)])
    return p


u = Clips(files, pads(0))
u.play()
ALL = {0: lambda: [u.note(60, 100, p=p) for p in range(16)]}


def on():
    u.run(110, ALL)
    out = []
    for i in range(8):
        a, b = ({(g[0], g[2]): g for g in u.got if g[1] == p} for p in (i, 8 + i))
        n = LEN[READERS[part][i][1]]
        bad = sum(k not in b or a[k][3:7] != b[k][3:7] or (not np.array_equal(a[k][7], b[k][7]) and a[k][3] + a[k][4] * a[k][6] < n - 16) for k in a)
        out.append((bad, len(a), len(set(b) - set(a))))
    return out


def turned(at, blocks=130):
    ev = {b: (lambda w: lambda: [u.wheel(8 + i, w) for i in range(8)])(w) for b, w in at}
    u.run(blocks, {**ALL, **ev})
    out = []
    for i in range(8):
        n, big = LEN[READERS[part][i][1]], 0.0
        for s in streams(u.got, 8 + i):                      # (a slice's silent end past the file is stock's own)
            x = s["x"][:max(2, int(np.searchsorted(s["v"], n - 2)))]
            big = max(big, step(x))
        out.append(round(big, 4))
    return out


for part in (0, 1):
    if part:
        u.s.settle(3)
        u.load(u.project(pads(1)))
    u.run(84)
    names = [k[0] for k in READERS[part]]
    g = forked(on)
    check(("stock's reader" if not part else "Smooth, Keyframe, Cyclic") + ": started On is the file reversed on the card, played forwards, read by read",
          len(g) == 8 and all(bad <= 2 and n > 70 and not miss for bad, n, miss in g), dict(zip(names, g)))
    own = forked(turned, [], 170)
    g = [forked(turned, t) for t in ([(50, 1), (90, 0)], [(50, 1), (51, 0), (52, 1), (71, 0), (72, 1), (100, 0)])[part:]]
    print("   ", dict(zip(names, zip(own, *g))))
    check("...turned and back (and at once): no step larger than the reader's own",
          all(len(x) == 8 and all(isinstance(a, float) and a <= max(b * 1.3, 0.019) for a, b in zip(x, own)) for x in g), dict(zip(names, zip(own, *g))))
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
