"""The rig of Clip Speed's and Texture's tests (test_clipspeed*.py, test_texture.py): revrig.py's Clips, and what they are heard as: where
each slice starts, its place in the file, the level and the clicks at the DAC."""
from revrig import *

SPEED, STRETCH, ENG = 0x4F, 0x14C, 0x2400A9C0 + 0x9A74
X = [1 / 4, 1 / 3, 1 / 2, 2 / 3, 3 / 4, 1, 3 / 2, 2, 3, 4]
NAME = ["x1/4", "x1/3", "x1/2", "x2/3", "x3/4", "x1", "x3/2", "x2", "x3", "x4"]
F0, L = 220.0, 24000                                        # half a second: a beat at 120
TONE = wav(sine(L, F0, 0.4))


def hz(x):
    f = np.abs(np.fft.rfft(np.asarray(x, float) * np.hanning(len(x)), 1 << 18))
    return float(np.argmax(f) * 48000 / (1 << 18))


def spawns(got, p):
    """pad p's segments as they come: (frame of the output, first frame of the file, its reads' sound)"""
    o, live = [], {}
    for b, q, s, pos, n, frac, rate, l, r in got:
        if q != p:
            continue
        c = live.get(s)
        if not c or c[3] != b or pos < c[4] - 4:
            c = live[s] = [b * 128 + 128 - n, pos, [], b, pos]
            o.append(c)
        c[2].append(l)
        c[3], c[4] = b + 1, pos
    return [(c[0], c[1], np.concatenate(c[2])) for c in o]


def passes(sp, lo=0):
    """where each pass of the clip starts, frames from the note"""
    return [int(t - sp[0][0]) for t, pos, _ in sp if pos == lo]


def off(sp, want, n=L, lo=0):
    """the farthest a slice starts from its place, frames: `want` frames a pass, n frames of the file; slices seen"""
    o, turn, was = [], 0, -1
    for t, pos, _ in sp:
        turn += pos <= was
        was = pos
        o.append(abs(t - sp[0][0] - (turn + (pos - lo) / n) * want))
    return float(max(o)), len(o)


def smooth(o, t0, f, loops):
    """the pad at the DAC: the level's lowest 5 ms against its usual one, dB; the sharpest bend against the tone's own. Left out: the
    clip's own loops (stock fades the last slice out before it and starts the first at once), and for the bends the 2,500 frames before
    one, where a model reads up to the file's end and back from it: so at x1 too"""
    w = np.concatenate([np.frombuffer(k[:0x800], "<i4") for k in o]).astype("i8")
    w = ((w + (1 << 23)) % (1 << 24) - (1 << 23)).reshape(-1, 4)[t0:, 1] / 2 ** 23
    keep, bends = np.ones(len(w), bool), np.ones(len(w), bool)
    for k in loops[1:]:
        keep[k - 720:k + 480] = bends[k - 2500:k + 480] = False
    m = len(w) // 240
    seen = keep[:m * 240].reshape(m, 240).all(1)
    seen[:4] = seen[-4:] = False
    e = 20 * np.log10(np.sqrt((w[:m * 240].reshape(m, 240) ** 2).mean(1)) + 1e-9)[seen]
    ref = np.median(e)
    own = 2 ** .5 * 10 ** (ref / 20) * (2 * np.pi * f / 48000) ** 2
    return round(float(e.min() - ref), 1), round(float(np.abs(np.diff(w, 2))[bends[1:-1]][256:].max() / own), 1)


def eng(u): return u.r32(ENG)


def again(u):
    """PLAY"""
    u.uc.mem_write(eng(u) + 0x128D4, b"\0")
    assert u.s.call(0x08051EB8, eng(u), on="audio")[0]
    u.e.stub(0x08069A94)


def tempo(u, v):
    u.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", v))[0])
    assert u.s.call(0x08069BEC, eng(u), on="audio")[0]


class Grains:
    """what Texture's newest grain of a pad was born with, on any rig that has r16, r32, i32, sym and s"""
    def __init__(self, u, part):
        c = lambda e: cvalue(e, "stretch.h")                                                       # noqa: E731
        self.u, self.part = u, part
        m = u.s.call(u.sym["master_block_b2"] | 1)[1] & 0xFFFFFFFF
        self.b = u.r32(m + c("STR_PTR_OFFSET"))
        self.seq, self.slots = (c(k) for k in ("offsetof(struct str_bank, seq)", "STR_SLOTS"))
        self.own, self.n, self.seg, self.at = (c(k) for k in ("offsetof(struct str_bank, own)", "sizeof(struct str_own)", "offsetof(struct str_own, seg)", "offsetof(struct str_own, seq)"))
        self.st, self.m = c("offsetof(struct str_bank, st)"), c("sizeof(struct str_seg)")
        self.t, self.ms, self.scat = (c(k) for k in ("offsetof(struct str_seg, t)", "offsetof(struct str_seg, kf) + offsetof(struct tx_state, ms)", "offsetof(struct str_seg, kf) + offsetof(struct tx_state, scat)"))

    def __call__(self, p):
        """(its Grain Size, ms, its Scatter, frames since its slice began); None: the pad has read nothing yet"""
        r, P, o = self.u.r32, self.part(p), []
        for i in range(self.slots):
            a, g = self.b + self.own + i * self.n, self.b + self.st + i * self.m
            if P <= r(a + self.seg) < P + 0xC00:
                o.append((r(self.b + self.seq) - r(a + self.at) & 0xFFFFFFFF, self.u.r16(g + self.ms), self.u.r16(g + self.scat), r(g + self.t)))
        return min(o)[1:] if o else None
