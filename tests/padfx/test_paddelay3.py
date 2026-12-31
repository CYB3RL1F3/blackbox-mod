"""A pad's own delay next to stock's FX delay, in the whole firmware (pdrig.py's Unit, real boot and project load).

Two pads play the same sample. One sends to FX 1, a Delay (process 0x080548c8); the other has its own delay, Send at the same
place. What the FX hands back is compared, sample by sample, with what the pad's own delay adds to its dry sound:
 - plain, Feedback 80 %, the time 1/8, then 1/4, then 1/8 again while it repeats: same level, same frame, the glides included;
 - Ping-Pong, Feedback 60 %: the right as a whole; the left repeat by repeat. Stock's left goes back in through a line it reads
   after writing it, so each of its repeats comes one block (128 frames, 2.7 ms) early on the one before: 3 x the time less
   128 frames, 5 x less 256 .. The pad's own stay on 3 x, 5 x: the only difference, checked as such.
The FX OUT page's Level (+ 4 dB by default) comes after the FX: the pad's own delay is at its 0 dB."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import multiprocessing

from pdrig import *

BEATS = {5: T["1/8"], 8: T["1/4"]}                                                            # stock's list of times: 1/8, 1/4 -> the pad's own


class Pair(Unit):
    ping = 0
    fb = 800

    def project(self, x, sends, own, sets):
        x = Unit.project(self, x, sends, own, sets)
        h = re.search(r'<cell row="0" column="3" .*?</cell>', x, re.S).group(0)
        for col, send in ((2, 0), (3, 1000)):                                   # pads 3 and 4: the same sample; pad 4 sends to FX 1
            c = re.search(rf'<cell row="0" column="{col}" .*?</cell>', x, re.S).group(0)
            n = h.replace('column="3"', f'column="{col}"')
            n = re.sub(r'fx1send="\d+"', f'fx1send="{send}"', re.sub(r'fx2send="\d+"', 'fx2send="0"', n))
            x = x.replace(c, n)
        m = re.search(r'(<cell row="\d" layer="3" type="delay">\n *<params )([^\n]*)/>\n', x)
        p = m.group(2)
        for k, v in dict(delaymustime=5, feedback=self.fb, dealybeatsync=1, filtenable=0, delaypingpong=self.ping).items():
            p, n = re.subn(rf'\b{k}="[^"]*"', f'{k}="{v}"', p)
            assert n == 1, k
        x = re.sub(r'fx34s([34])="\d+"', r'fx34s\1="0"', x)
        return x.replace(m.group(0), m.group(1) + p + "/>\n")


def case(ping):
    Pair.ping, Pair.fb = ping, 600 if ping else 800
    R = Pair(sends=(0, 0, 0, 0))
    fx, pad, bus = {}, [], []
    R.hook((0x0805AA12, 0x08068C0E), lambda u, a, sz, _: pad.append(R.obj(R.reg(UC_ARM_REG_R1))))           # the pad's buffer, on its way to the output bus
    R.hook(0x080548C8, lambda u, a, sz, _: fx.update(o=R.reg(UC_ARM_REG_R0), bufs=R.reg(UC_ARM_REG_R1), lr=R.reg(UC_ARM_REG_LR) & ~1))
    R.block()
    R.block()
    ch = struct.unpack("<H", bytes(R.uc.mem_read(fx["o"] + 0x1E, 2)))[0]
    at = R.s.call(0x0805F37C, fx["bufs"], ch, on="audio")[1]                    # the FX slot's own bus
    R.hook(fx["lr"], lambda u, a, sz, _: bus.append(R.obj(at)))
    n = 0
    while True:                                                                 # stock's read point glides to its time after a load
        o = fx["o"]
        if (R._w(o + 0x6C) - R._w(o + 0x70)) % R._w(o + 0x7C) == R._w(o + 0x78):
            break
        R.block()
        n += 1
        assert n < 3000

    def shot(q, blocks=580 if ping else 560):
        out = np.zeros((2, 2, blocks * N))
        for b in range(blocks):
            if b in (0, 6):
                (R.off if b else R.on)(q)
            if not ping and b in (60, 330):                                     # what the FX does with a new time (param 0x33)
                i = 8 if b == 60 else 5
                R.e.w32(o + 0x160, struct.unpack("<I", struct.pack("<f", float(i)))[0])
                R.s.call(0x080547E4, o, R._w(fx["bufs"]), on="audio")
                if q == 2:
                    R.set(2, sync=BEATS[i])
            pad.clear()
            bus.clear()
            R.block()
            if pad:
                out[0, :, b * N:b * N + N] = pad[0]
            if bus:
                out[1, :, b * N:b * N + N] = bus[-1]
        return out
    st = shot(3)
    for _ in range(4):
        R.block()
    R.set(2, send=1.0, sync=T["1/8"], fb=Pair.fb / 1000, ping=ping)
    R.block()
    own = shot(2)
    a, b = st[1], own[0] - st[0]                                                # the FX's return; what the pad's own delay adds
    res = []

    def cmp(name, x, y):
        g = 20 * math.log10(float((x * y).sum() / (y * y).sum()))
        res.append((name, bool(abs(g) < 1e-3 and under(x - y, x) < -80 and np.abs(x).max() > .05), f"{g:+.4f} dB, the difference {under(x - y, x):.1f} dB under"))
    res.append(("the two pads' direct sound is the same", bool(np.array_equal(own[0][:, :6000], st[0][:, :6000])), ""))
    if not ping:
        for c in (0, 1):
            cmp(f"the pad's delay = the FX delay, 1/8, 1/4 and 1/8 again, {'LR'[c]}", a[c], b[c])
    else:
        cmp("Ping-Pong, R", a[1], b[1])
        for k in range(3):
            i = (2 * k + 1) * 12000
            w = slice(i - 600, min(i + 23000, a.shape[1] - 256))                # (of the last one, what the capture has)
            cmp(f"Ping-Pong, L, repeat {k + 1}" + (f" (stock's {128 * k} frames early)" if k else ""), a[0][w], np.roll(b[0], -128 * k)[w])
    res.append(("no crash", not R.s.b.crashes, ""))
    return res


if __name__ == "__main__":
    with multiprocessing.get_context("spawn").Pool(2) as pool:
        for r in pool.imap(case, (0, 1)):
            for x in r:
                check(*x)
    finish()
