"""A Clip's Reverse with a card that answers late (2.11: stretch_dsp.c slip_read's and slip_pad's questions to the streamer), and
what it costs: whole firmware, noise at power-on, FZ + DN, the transport on, clips of 30 s read from the card as they play.
- each read takes 12 blocks, or 1 to 4: started On, turned for good, turned so that it passes the clip's start, turned every 1/32 and
  every 7 blocks: never silent; with nothing asked for ahead, it is;
- no pad with a slot or a row On: a read asks nobody; with one: a ceiling."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random

from revrig import *

N = 48000 * 30
x = np.random.default_rng(9).uniform(-0.5, 0.5, N)
x = np.where(np.abs(x) < 0.05, 0.1, x)                       # (no frame of it is 0)
W = [("reverse", "modwheel", 0, 1000)]
C = {**CLIP, "gaindb": -18000}
P = {0: ("c0.wav", C, W), 1: ("c1.wav", {**C, "synctype": 1}, W), 2: ("c2.wav", {**C, "pitch": 7000}, W), 3: ("c3.wav", {**C, "synctype": 6}, W)}
u = Clips({f"c{p}.wav": wav(x) for p in P}, P)
u.play()
ALL = lambda w: lambda: [u.wheel(p, w) for p in P]


def silent(turns, first, lat, ask=True, n=240):
    """ms of silence the four clips read, in their first 160 ms and later"""
    r = random.Random(4)
    if first:
        ALL(1)()
    if not ask:
        at = sorted({v & ~1 for v in u.sym.values()})        # each function whole: from its start to the next symbol
        a = [(k, min(v for v in at if v > k)) for k in (u.sym[n_] & ~1 for n_ in ("slip_read", "slip_pad"))]
        from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC

        def hint(uc, *_):
            lr = uc.reg_read(UC_ARM_REG_LR)
            if any(k <= lr < end for k, end in a):
                uc.reg_write(UC_ARM_REG_PC, lr | 1)
        u.uc.hook_add(UC_HOOK_CODE, hint, begin=0x0806375C, end=0x0806375C)
        u.uc.ctl_flush_tb()
    u.run(140)
    u.latency(lambda: r.randint(*lat))
    u.run(n, {0: lambda: [u.note(60, 100, p=p) for p in P], **{b: ALL(w) for b, w in turns}})
    late = {p: min(g[0] for g in u.got if g[1] == p) + 60 for p in P}
    z = [sum(int((g[7] == 0).sum()) for g in u.got if (g[7] == 0).sum() > 8 and (g[0] < late[g[1]]) == k) / 48 for k in (True, False)]
    return [round(k, 1) for k in z] + [len({g[1] for g in u.got})]


CASES = {"started On": ([], 1), "turned at 100": ([(100, 1)], 0), "turned at 70: round the clip's start": ([(70, 1)], 0),
         "every 1/32": ([(b, b // 24 & 1) for b in range(72, 240, 24)], 0), "every 7 blocks": ([(b, b // 7 & 1) for b in range(63, 240, 7)], 0)}
g = {(k, lat): forked(silent, *a, lat) for k, a in CASES.items() for lat in ((12, 12), (1, 4)) if lat[0] == 12 or k == "every 7 blocks"}
check("a late card: a clip turned is never silent, wherever it goes", all(len(v) == 3 and v == [0, 0, 4] for v in g.values()), g)
dry = {k: forked(silent, *CASES[k], (12, 12), False) for k in ("started On", "turned at 100")}
print("    nothing asked for ahead:", dry)
check("...with nothing asked for ahead, it is", sum(v[0] + v[1] for v in dry.values()) > 20, dry)


def cost(row, w=0):
    u.count("str_read_b2")
    u.go(0, 60, {30: lambda: u.wheel(0, w)})
    f = sorted(u.fn["str_read_b2"])
    return f[0], f[len(f) // 2], f[-1]


P2 = {p: (f"c{p}.wav", C, []) for p in P}
armed = forked(cost, 0, 1)
u.s.settle(3)
u.load(u.project(P2))
u.run(60)
rest = forked(cost, 0)
print("    instructions a read (least, middle, most): nothing on Reverse", rest, "a slot, turned", armed)
check("a read of a clip with nothing on Reverse: 43 instructions, as in 2.10, and stock's reader", rest[2] <= 43, rest)
check("...with a slot: a ceiling", armed[2] <= 9000 and armed[1] > 100, armed)
check("no crash, no wild read", not u.s.b.crashes and not u.s.b.wild, (u.s.b.crashes, u.s.b.wild[:3]))
done()
