"""The sound of a pad's modulated Reverse (2.11: revmod.c, patches/filter.py's six instructions of FUN_08056f0c): whole firmware,
noise at power-on, FZ + DN.
- nothing on Reverse: the end check of a Loop None note, patched and with stock's six instructions put back, gives the same bytes and
  the same number of instructions (Sample and Granular, forwards, Reverse, short, released, Start past the end);
- a turn makes no step the sound does not make by itself: a sine and noise, four notes, Normal, HighQ and the machines."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

M = 48000 * 2
W = lambda **k: [("reverse", "modwheel", 0, 1000)]
LOOP = {"loopmodes": 1, "samstart": 0, "samlen": M, "loopstart": 0, "loopend": M, "midimode": 1}
rng = np.random.default_rng(5)
noise = np.clip(np.convolve(rng.standard_normal(M), [.25, .5, .25], "same") * 0.2, -.9, .9)
FILES = {"s.wav": wav(sine(M)), "n.wav": wav(noise)}

# ---- nothing on Reverse
ONCE = {"loopmodes": 0, "samstart": 3000, "samlen": 20000, "loopstart": 0, "loopend": M}
u = U(FILES, {0: ("s.wav", ONCE, []), 1: ("s.wav", {**ONCE, "reverse": 1}, []), 2: ("n.wav", {**ONCE, "envrel": 400, "samlen": 900}, []),
              3: ("n.wav", {**ONCE, "reverse": 1, "envrel": 400, "samlen": 900}, []), 4: ("s.wav", {**ONCE, "cellmode": 3}, []),
              5: ("s.wav", {**ONCE, "cellmode": 3, "reverse": 1, "samlen": 6000}, []), 6: ("s.wav", {**ONCE, "samstart": M - 700}, []),
              7: ("s.wav", {**ONCE, "reverse": 1, "samstart": 0, "samlen": 300}, [])})
CHECK = {0x08056F48: "96f80c11", 0x08056F4E: "e9b9", 0x08056F62: "96f80c31", 0x08056F6A: "1bbb", 0x08056F80: "96f80c11", 0x08056F8A: "e1d0"}
new = {a: bytes(u.uc.mem_read(a, len(b) // 2)).hex() for a, b in CHECK.items()}


def plays(stock):
    if stock:
        for a, b in CHECK.items():
            u.uc.mem_write(a, bytes.fromhex(b))
        u.uc.ctl_flush_tb()
    u.count()
    import hashlib
    h, n = hashlib.sha256(), []
    for k, note in enumerate((67, 41)):
        for p in range(8):
            u.note(note, 100, p=p)
        for b in range(130):
            if b == 50:
                for p in range(8):
                    u.note(note, 0, p=p, on=0)
            h.update(u.block())
            n.append(sum(len(u.voices(p)) for p in range(8)))
    return h.hexdigest(), u.n, max(n), n[-1]


a, b = forked(plays, 0), forked(plays, 1)
check("the end of a Loop None note, eight pads with nothing on Reverse: stock's bytes, stock's count of instructions; the six are ours",
      a == b and a[2] >= 8 and all(new[x] != CHECK[x] for x in CHECK), (a, b, new))
print("   ", a)

# ---- the turns
QUALITY = range(10)                                          # interpqual: Normal, HighQ, the machines
pads = {q: ("s.wav", {**LOOP, "interpqual": q}, W()) for q in QUALITY}
pads.update({10 + q: ("n.wav", {**LOOP, "interpqual": q}, W()) for q in (0, 1, 2)})
u = U(FILES, pads)
AT = set(range(12, 86, 7))


def steps(p, note):
    """-> turns, the largest step where it turns, the largest elsewhere"""
    u.capture()
    u.note(note, 100, p=p)
    out, way, on = [], [], 0
    for b in range(90):
        if b in AT:
            on ^= 1
            u.uc.mem_write(u.A(p) + 0x128, struct.pack("<f", on))      # (the Mod Wheel, as stock's MIDI input writes it for the pad)
        n = len(u.cap)
        u.block()
        out += [x for _, x in u.cap[n:]]
        v = u.voices(p)
        way.append(u.way(v[0]) if v else 0)
    o = np.concatenate(out)
    lead, d, m = 128 * len(way) - len(o), np.abs(np.diff(o)), np.zeros(len(o) - 1, bool)
    turns = [b for b in range(1, 90) if way[b] != way[b - 1]]
    for b in turns:
        e = b * 128 - lead
        m[max(e - 3, 0):e + 3] = True
    m[:300] = False
    return len(turns), float(d[m].max()), float(d[300:][~m[300:]].max())


g = {(p, n): forked(steps, p, n) for p in pads for n in ((48, 60, 61, 72) if p < 2 else (61,))}
for p in pads:
    print("   ", "sine " if p < 10 else "noise", p % 10, [tuple(round(x, 3) for x in g[k]) for k in g if k[0] == p])
check("eleven turns under the Mod Wheel: none makes a step larger than the sound's own, in Normal, HighQ and eight machines",
      all(isinstance(x[0], int) and x[0] == 11 and x[1] <= x[2] * 1.02 + 0.002 for x in g.values()), {k: x for k, x in g.items() if x[0] != 11 or x[1] > x[2] * 1.02 + 0.002})
done()
