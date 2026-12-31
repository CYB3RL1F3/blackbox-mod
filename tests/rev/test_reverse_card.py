"""A pad's modulated Reverse with a card that answers late (2.11: revmod.c hints, keep): whole firmware, noise at power-on, FZ + DN.
Each read takes 4 blocks, or 1 to 12: a turn into a part of the file that never played is not silent: at the note's second block, far
into the file, round the ends of a loop, Loop None, LFO 3 Random; with nothing asked for ahead, it is."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from revrig import *

N = 48000 * 20
FAR = 58 * 8192 + 100                                        # (a place just behind the start of one of the streamer's blocks)
W = lambda **k: [("reverse", "modwheel", 0, 1000)]
FILES = {"l.wav": wav(sine(N))}

R = {"midimode": 1, "polymode": 3}
CASES = {0: {**R, "loopmodes": 1, "samstart": FAR, "samlen": N - FAR, "loopstart": 0, "loopend": N},
         1: {**R, "loopmodes": 1, "samstart": FAR, "samlen": N - FAR, "loopstart": FAR, "loopend": FAR + 48000},
         2: {**R, "loopmodes": 0, "samstart": FAR, "samlen": 48000, "loopstart": 0, "loopend": N}}
pads = {k: ("l.wav", v, W()) for k, v in CASES.items()}
pads[3] = ("l.wav", {**CASES[0], "lfo3rate": 12}, [("reverse", "lfo3", 0, 1000)])                    # Random, 1/16
u = U(FILES, pads)


def silent(p, note, turns, n, lat, ask=True):
    """ms of silence after pad p's first sound, its slots' sides changed at the blocks `turns`"""
    import random
    r = random.Random(3)
    a = u.A(p)                                               # its places 40 blocks of the streamer further: nothing there was ever
    for o, far in ((0xF8, 1), (0xFC, p == 1), (0x100, p == 1)):          # asked for (since the load the pad's own were)
        u.w32(a + o, u.r32(a + o) + 40 * 8192 * far)
    u.w32(a + 0x104, min(u.r32(a + 0x104), N - u.r32(a + 0xF8)))
    if not ask:                                              # nothing asked for ahead: neither at rest nor while it sounds
        for f in ("hints", "keep"):
            at = u.sym[f] & ~1
            u.uc.mem_write(at, b"\x70\x47")                  # bx lr
        u.uc.ctl_flush_tb()
    u.latency(lambda: r.randint(*lat))
    for _ in range(140 if ask else 0):                       # at rest
        u.block()
    u.capture()
    u.note(note, 100, p=p)
    on, sil, ways = 0, [], 0
    was = None
    for b in range(n):
        if b in turns:
            on ^= 1
            u.uc.mem_write(u.A(p) + 0x128, struct.pack("<f", on))
        k = len(u.cap)
        u.block()
        o = u.cap[k:][-1][1] if u.cap[k:] else np.zeros(128)
        v = u.voices(p)
        if v:
            w = u.way(v[0])
            ways += was is not None and w != was
            was = w
        if v or b < 2:
            sil.append(int((np.abs(o) < 1e-4).sum()) if b else 0)
    return round(sum(z for z in sil if z > 20) / 48, 1), ways


g, dry = {}, {}
for lat in ((4, 4), (1, 12)):
    for what, a in {"turned at its second block": (0, 60, {1}, 80), "note 84, turned at 4": (0, 84, {4}, 80), "a 1 s loop far in, turned at 4: round to its end": (1, 60, {4}, 500),
                    "Loop None, 1 s, turned at 100 and 140": (2, 60, {100, 140}, 300), "LFO 3 Random 1/16, 1.2 s": (3, 60, (), 450)}.items():
        if lat != (4, 4) and "second" not in what and "LFO" not in what:
            continue
        g[what, lat] = forked(silent, *a, lat)
        if lat == (4, 4):
            dry[what] = forked(silent, *a, lat, False)
print("   ", g, "\n    nothing asked for:", dry)
check("a late card: a turn is never silent, wherever it goes", all(isinstance(x[0], float) and x[0] == 0 and x[1] >= 1 for x in g.values()), g)
check("...the same with nothing asked for ahead is", sum(x[0] for x in dry.values()) > 60, dry)
done()
