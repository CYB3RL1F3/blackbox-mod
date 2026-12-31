"""diff_gran.py: src/grain/gran_b2.c's grain renderer against stock's FUN_08057db8 on random grains, on the built image.

  .venv/bin/python -B tools/diff_gran.py [cases] [seed]        from the root of a built tree (default 20,000 cases)

Each case runs the granular voice's own call (bl @0x08058086, up to 0x0805808a) three times in one emulator: with stock's
call bytes written back, as patched with bank 2, and as patched without it. All six channel buffers and what lies between
them, the grain, the engine object (with the depth count), the call's stack arguments, r4-r11, sp and s16-s31, and the calls
of stock's reader (source, buffers, length, position) and of the grain's restart must come out the same. The reader, the
restart and the two buffer getters are stubs, the same for all three; the resampler, the pan curve and the window table are
the image's.
A case: 1 to 2,000 frames (mostly 128), a buffer that cuts the read short, rates -24..+24 semitones, 1.0, 0, negative,
65,536 and up, infinite, NaN and denormal, phases out of range, windows from 1 frame to past the 261,888 the fast mix takes,
delays, grains ending inside the block with up to 3 restarts, mono, shared and
overlapping buffers, raw bit patterns (NaN, infinite, denormal samples), both FPSCR modes (the unit's: FZ + DN). edges(): the given ones, at the
limits of what gran_b2.c takes on.
test_gran.py and test_granclip.py use this file; Rig.swap() puts another build of the function in (mutations).
"""
import os
import random
import struct
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT + "/tests/rigs")
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs  # noqa: E402
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE, UcError  # noqa: E402
from unicorn import arm_const as A  # noqa: E402

from emu import STACK, Emu  # noqa: E402

CALL, BACK, STOCK_FN = 0x08058086, 0x0805808A, 0x08057DB8
STOCK_CALL = bytes.fromhex("fff797fe")                    # bl 0x08057db8 @0x08058086
FRAMES, CHANNELS, READER, RESTART, RESAMPLER = 0x0804D8E8, 0x0804D9C0, 0x08063608, 0x08057AB0, 0x080603EC
PAN_R = 0x08061778
MAGIC = 0x2405FFD0                                        # cpu.c M->magic: anything else and b2_live() says no
R = [getattr(A, f"UC_ARM_REG_R{k}") for k in range(12)]
S = [getattr(A, f"UC_ARM_REG_S{k}") for k in range(32)]
SP, LR, PC, FPSCR = A.UC_ARM_REG_SP, A.UC_ARM_REG_LR, A.UC_ARM_REG_PC, A.UC_ARM_REG_FPSCR
MEM = 0x71000000                                          # not memory on the unit: the rig's own
OBJ, VOICE, GRAIN, TMP, RS, OUT = (MEM + k for k in (0, 0x800, 0x900, 0xA00, 0xA10, 0xA20))
BUF, STRIDE = MEM + 0x1000, 0x4400                        # six channels, 4,352 words each at most
SIZE = 0x1000 + 6 * STRIDE + 0x1000
UNIT = 0x03000000                                         # FZ + DN, the unit's FPSCR
MD = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS)
LIMIT = 261888                                            # the longest window the fast mix takes

bits = lambda x: struct.unpack("<I", struct.pack("<f", x))[0]  # noqa: E731


class Rig:
    def __init__(self, image, elf="out/cave.elf"):
        self.e = e = Emu(image, elf)
        self.uc = uc = e.uc
        self.sym = e.sym
        uc.mem_map(MEM, 0x40000)
        uc.mem_map(0x38800000, 0x1000)                    # backup SRAM and RCC: b2_live()'s first pairing check
        uc.mem_map(0x58024000, 0x1000)
        if "b2_live" in self.sym:                         # its checksum: once a boot, before any grain
            e.call("b2_live")
            assert uc.reg_read(R[0]) == 1
        self.patched = bytes(uc.mem_read(CALL, 4))
        for a, f in ((FRAMES, self._frames), (CHANNELS, self._channels), (READER, self._reader), (RESTART, self._restart)):
            e.stub(a, f)
        self.stage, self.count, self.trace, self.info = None, {}, [], {}
        self.paths = {k: 0 for k in ("rs2", "rs_stock", "mix4", "mix_stock")}      # gran_b2.c's, runs of each
        for k in self.paths:
            if k in self.sym:
                a = self.sym[k] & ~1
                uc.hook_add(UC_HOOK_CODE, lambda u, _a, _s, name: self.paths.__setitem__(name, self.paths[name] + 1), k, begin=a, end=a)

    # ---- the stubs
    def _frames(self):
        self.e.ret(self.c["frames"][self.uc.reg_read(R[0])] & 0xFFFFFFFF)

    def _channels(self):
        b, l, r = (self.uc.reg_read(k) for k in R[:3])
        pl, pr = self.c["chan"][b]
        self.e.w32(l, pl)
        self.e.w32(r, pr)
        self.stage = {TMP: "read", RS: "resample", OUT: "mix"}[b]
        self.e.ret()

    def _reader(self):
        uc, sp = self.uc, self.uc.reg_read(SP)
        self.log.append(("read",) + tuple(uc.reg_read(k) for k in R[:4]) + (self.e.r32(sp),))
        self.deep = max(self.deep, STACK - sp)
        self.e.ret()

    def _restart(self):
        uc, e, sp = self.uc, self.e, self.uc.reg_read(SP)
        g = e.r32(sp + 4) & 0xFFFFFFFF
        self.log.append(("restart",) + tuple(uc.reg_read(k) for k in R[:4]) + (e.r32(sp), g))
        self.deep = max(self.deep, STACK - sp)
        nxt = self.next.pop(0) if self.next else dict(on=0, left=1, wlen=1, delay=0, rate=bits(1.0))
        uc.mem_write(g, bytes([nxt["on"]]))
        uc.mem_write(g + 0x20, struct.pack("<IIiiii", 0, nxt["rate"], nxt["delay"], nxt["left"], 0, nxt["wlen"]))
        self.stage = "restart"
        e.ret()

    # ---- instructions by stage: entry, read (from the buffer to read into), resample, mix, restart
    def meter(self, on):
        """on: count[stage] = instructions, trace = [(stage, address, bytes)] of the blocks in the order they ran"""
        if on and not hasattr(self, "hook"):
            self.hook = self.uc.hook_add(UC_HOOK_BLOCK, self._block)
        elif not on and hasattr(self, "hook"):
            self.uc.hook_del(self.hook)
            del self.hook
        self.uc.ctl_flush_tb()

    def _block(self, uc, a, sz, _):
        if a in (FRAMES, CHANNELS, READER, RESTART):      # a stub: its first instruction is seen and never run
            return
        k = self.info.get((a, sz))
        if k is None:
            k = self.info[(a, sz)] = len(list(MD.disasm_lite(bytes(uc.mem_read(a, sz)), a)))
        self.count[self.stage] = self.count.get(self.stage, 0) + k
        self.trace.append((self.stage, a, sz))

    # ---- one run
    def swap(self, at):
        """at: the address of another build of gran_grain_b2 (load()), which the hook reaches from now on; None: its own"""
        pair = ((self.sym["gran_grain"] & ~1) + 8 + 3) & ~3           # adr.w, b.w, .balign 4: {stock, bank 2}
        assert self.e.r32(pair) == STOCK_FN | 1, hex(self.e.r32(pair))
        self.uc.mem_write(pair + 4, struct.pack("<I", (at or self.sym["gran_grain_b2"]) | 1))
        self.uc.ctl_flush_tb()

    def load(self, text, at=0x081B8000, name="gran_grain_b2"):
        """src/grain/gran_b2.c's text (changed), built with build.sh's flags and put at `at`, past this build's payload -> its
        function's address"""
        tc = "arm-none-eabi-"
        flags = ("-mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -Os -ffreestanding -nostdlib -fno-builtin -Wall "
                 "-Wextra -Werror").split()
        with tempfile.TemporaryDirectory() as d:
            open(f"{d}/g.c", "w").write(text)
            subprocess.run([tc + "gcc", *flags, "-I", os.path.join(ROOT, "src"), "-c", "-o", f"{d}/g.o", f"{d}/g.c"], check=True)
            subprocess.run([tc + "ld", f"-Ttext={at:#x}", "-e", "0", "-o", f"{d}/g.elf", f"{d}/g.o"], check=True)
            subprocess.run([tc + "objcopy", "-O", "binary", f"{d}/g.elf", f"{d}/g.bin"], check=True)
            nm = subprocess.run([tc + "nm", f"{d}/g.elf"], check=True, capture_output=True, text=True).stdout
            body = open(f"{d}/g.bin", "rb").read()
        assert bytes(self.uc.mem_read(at, len(body))) == b"\0" * len(body) or getattr(self, "loaded", None) == at, "no room"
        self.loaded = at
        self.uc.mem_write(at, body)
        self.uc.ctl_flush_tb()
        return next(int(l.split()[0], 16) for l in nm.splitlines() if l.split()[-1] == name)

    def run(self, c, mode):
        """mode 'stock', 'new' (bank 2) or 'off' (without). -> (got to the end, everything the call leaves)"""
        uc, e = self.uc, self.e
        want = STOCK_CALL if mode == "stock" else self.patched
        if bytes(uc.mem_read(CALL, 4)) != want:
            uc.mem_write(CALL, want)
            uc.ctl_remove_cache(CALL, CALL + 4)
        self.c, self.log, self.next, self.deep = c, [], [dict(x) for x in c["next"]], 0
        self.stage, self.count, self.trace = "entry", {}, []
        uc.mem_write(MEM, c["image"])
        uc.mem_write(OBJ, bytes(0x800))
        for b, k in c["frames"].items():                  # a buffer's length, where stock's getter reads it: + 4, or + 0 if that is 0
            e.w32(b, k & 0xFFFFFFFF)
            e.w32(b + 4, k & 0xFFFFFFFF)
        e.w32(OBJ + 0x5BC, c["depth"])
        e.w32(VOICE + 0xC, 0x24071234)
        uc.mem_write(GRAIN, c["grain"])
        uc.mem_write(STACK, struct.pack("<III", TMP, RS, OUT))
        for k, r in enumerate(R):
            uc.reg_write(r, 0x5A5A0000 + k)
        for r, v in zip(R, (OBJ, 0x111, VOICE, GRAIN)):
            uc.reg_write(r, v)
        for k, r in enumerate(S):
            uc.reg_write(r, 0x40000000 + k)
        uc.reg_write(FPSCR, c["fpscr"])
        uc.reg_write(SP, STACK)
        magic = e.r32(MAGIC)
        if mode == "off":
            e.w32(MAGIC, 0)
        try:
            uc.emu_start(CALL | 1, BACK, count=1_000_000)
            ok = uc.reg_read(PC) == BACK
        except UcError as ex:
            ok = f"{ex}"
        e.w32(MAGIC, magic)
        return ok, (bytes(uc.mem_read(MEM, SIZE)), bytes(uc.mem_read(STACK, 12)), self.log,
                    [uc.reg_read(r) for r in R[4:]] + [uc.reg_read(SP)] + [uc.reg_read(r) for r in S[16:]])


class Cases:
    """the random grains; the same ones for the same seed"""

    def __init__(self, seed):
        import numpy as np
        self.r = random.Random(seed)
        g = np.random.default_rng(seed)
        words = SIZE // 4
        self.pool = [g.normal(0, 0.5, words).astype("<f4").tobytes() for _ in range(12)]
        raw = [g.integers(0, 1 << 32, words, dtype=np.uint64).astype("<u4") for _ in range(4)]
        for k in range(2):                                # one word in eight of the last two is a denormal
            raw[k + 2][::8] &= 0x807FFFFF
        self.raw = [x.tobytes() for x in raw]

    def rate(self):
        r, k = self.r, self.r.random()
        if k < .2:
            return bits(1.0)
        if k < .85:
            return bits(2 ** (r.uniform(-24, 24) / 12))
        return r.choice([bits(0.0), bits(-1.3), bits(-0.0), 0x7FC00000, 0xFFC12345, 0x7F800001, 0x7F800000, 0xFF800000, 1, 0x807FFFFF,
                         0x00800000, bits(9.5), bits(0.999999), bits(1.0000001), bits(65535.99), bits(65536.0), bits(1e9),
                         bits(3e9), bits(3e38), bits(0.25), bits(4.0)])

    def __call__(self):
        r = self.r
        n = r.choice([0, 1, 2, 3, 4, 5, 7, 16, 63, 64, 127] + [128] * 12) if r.random() < .97 else r.choice([1022, 1023, 1024, 1025, 2000])
        room = r.choice([n, 2 * n, 1024, 1024, 1024, 1024, r.randrange(2 * n + 1), 8, 5, 4, 3, 0, -1])
        k = r.random()
        if k < .12:
            wlen = r.choice([LIMIT - 1, LIMIT, LIMIT + 1, LIMIT + 2, 262143, 262144, 262145, 300000, 400001, 524287, 1000003,
                             r.randrange(LIMIT + 1, 1 << 20), r.randrange(LIMIT - 5000, LIMIT + 1)])
            wpos = r.randrange(min(wlen, 0x20000))
        else:
            wlen = r.choice([1, 2, 3, 100, 4096, 8191, 8192, 8193, 24000, 65535, 131071, 131072, 200000]) if k < .5 else r.randrange(1, 60000)
            wpos = r.randrange(wlen)
            if k > .95:
                wpos = r.choice([0x1FFFF, 0x20000, 0x20001, 0x3FFFF, 0x40000, 0x60000])
                wlen = r.choice([wpos + 1, wpos + n, 300000, 60000])
        left = wlen - wpos
        k = r.random()
        if k < .15:
            left = min(left, r.choice([0, 1, n - 1, n, n + 1, r.randrange(n + 2)]))
        elif k < .18:
            left = -5
        delay = r.choice([0, 0, 0, 0, -3, 1, n - 1, n, n + 5, r.randrange(200)])
        g = bytearray(r.randbytes(0x40))
        g[0] = r.random() < .97
        struct.pack_into("<q", g, 8, r.choice([0, 0x7FFFFFF0, 0xFFFFFFF0, -7, r.randrange(1 << 33)]))
        phase = r.choice([bits(r.random())] * 9 + [bits(-0.2), bits(-1.5), bits(1.5), 0x7FC00001, 0x7F800000, 0, 0x80000000, 5, bits(0.99999994),
                                                   bits(65535.5), bits(65536.0)])
        struct.pack_into("<IIiiii", g, 0x20, phase, self.rate(), delay, left, wpos, wlen)
        struct.pack_into("<f", g, 0x38, r.uniform(-1.1, 1.1))
        p = [BUF + STRIDE * k for k in range(6)]          # read left, right; resampled left, right; out left, right
        lay = r.choice(["apart"] * 7 + ["mono", "one out", "one rs", "overlap", "overlap", "touch"])
        if lay == "mono":
            p[1] = p[0]
        elif lay == "one out":
            p[5] = p[4]
        elif lay == "one rs":
            p[3] = p[2]
        elif lay == "overlap":                            # any two, a few words to a block apart
            a, b = r.sample(range(6), 2)
            p[a] = p[b] + 4 * (r.randrange(-140, 140) if b else r.randrange(140))
        elif lay == "touch":                              # one starting where another's last read or write may end
            a, b = r.sample(range(6), 2)
            p[a] = p[b] + 4 * (r.choice([n, room, room + 4]) + r.choice([-1, 0, 1]))
        raw = r.random() < .15
        return dict(image=r.choice(self.raw if raw else self.pool), grain=bytes(g), depth=r.choice([0, 0, 0, 0, 1, 2]),
                    frames={TMP: room, RS: n, OUT: n}, chan={TMP: p[0:2], RS: p[2:4], OUT: p[4:6]},
                    fpscr=r.choice([UNIT, UNIT, 0]),
                    next=[dict(on=int(r.random() < .8), left=r.randrange(1, 300), wlen=r.randrange(300, 5000),
                               delay=r.choice([0, 0, 3, 200]), rate=bits(r.choice([1.0, 1.3, .7]))) for _ in range(3)],
                    what=dict(n=n, room=room, wlen=wlen, wpos=wpos, left=left, delay=delay, layout=lay, raw=raw,
                              rate=hex(struct.unpack_from("<I", g, 0x24)[0]), phase=hex(phase)))


def case(pool, n=128, room=1024, rate=1.0, phase=0.375, wlen=20000, wpos=100, left=None, delay=0, at=None, fpscr=UNIT, what=""):
    """one given grain; at: word offsets of the six channels (read, resampled, out: left, right), default apart"""
    p = [BUF + (STRIDE * k if at is None or at[k] is None else 4 * at[k]) for k in range(6)]
    left = wlen - wpos if left is None else left
    rate, phase = (x if isinstance(x, int) else bits(x) for x in (rate, phase))
    g = bytearray(0x40)
    g[0] = 1
    struct.pack_into("<qIIiiiif", g, 8, 5000, 0, 0, 0, 0, 0, 0, 0)
    struct.pack_into("<IIiiiif", g, 0x20, phase, rate, delay, left, wpos, wlen, -0.4)
    return dict(image=pool, grain=bytes(g), depth=0, frames={TMP: room, RS: n, OUT: n}, chan={TMP: p[0:2], RS: p[2:4], OUT: p[4:6]},
                fpscr=fpscr, next=[], what=dict(n=n, room=room, wlen=wlen, wpos=wpos, left=left, delay=delay, layout=what, raw=False,
                                                rate=hex(rate), phase=hex(phase)))


W = STRIDE // 4                                           # a channel's room, words


def edges(seed=1):
    """the grains at the limits of gran_b2.c's proofs, each of its conditions met by one that fails without it (test_gran.py's
    mutations): windows, numbers, overlaps"""
    pool = Cases(seed).pool[0]
    out = []
    # window lengths at the fast mix's limit and past it. Up to 262,136 the arithmetic would still hold for n < 1,024
    # (searched: every place of every length); past it these are the first places and frames where the entry comes out one off
    for wlen, wpos, n in [(1, 0, 1), (2, 0, 2), (3, 1, 2), (100, 3, 90), (LIMIT - 1, 130942, 128), (LIMIT, 32, 128), (LIMIT, 131071, 128),
                          (LIMIT + 1, 32, 128), (LIMIT + 1, 131071, 1), (LIMIT + 2, 65407, 128), (262136, 37375, 128),
                          (262137, 37375, 128), (262138, 87294, 128), (262140, 65407, 200), (262144, 131071, 128), (262145, 32, 128),
                          (262146, 32, 128), (262200, 4705, 128), (262400, 1057, 128), (300000, 36, 128), (524287, 100000, 128),
                          (LIMIT - 1, 7050, 1023), (LIMIT - 1, 7050, 1200), (261885, 116017, 1400)]:   # 1,024 frames and more: its other limit
        for rate in (1.0, 1.2):
            out.append(case(pool, n=n, room=2048, rate=rate, wlen=wlen, wpos=wpos, what="window"))
    for wpos in (0x1FFFF, 0x20000, 0x3FFFF, 0x40000, 0x60000):                 # places from which 8192 * place is not an int
        out.append(case(pool, wlen=60000, wpos=wpos, left=1000, what="place"))
    for rate in (0.0, -0.0, -1.3, 1e-30, 1, 0x807FFFFF, 0x7FC00000, 0xFFC12345, 0x7F800001, 0x7F800000, 0xFF800000, 1.0, 1.0000001,
                 0.99999994, 24.0, 65535.99, 65536.0, 1e9, 2147483520.0, 2147483648.0, 3e9, 3e38):
        for phase in (0.375, 0.0, 0.99999994, 1.5, -0.2, -1.5, -100.0, 65535.5, 65536.0, 3e9, 0x7FC00001, 0x7F800000, 1):
            for fp in (UNIT, 0):
                out.append(case(pool, rate=rate, phase=phase, fpscr=fp, what="numbers"))
    # the resampler's outputs on the samples it reads: each pair, from 2 samples in to past the last sample read
    for rate in (0.3, 0.5, 0.7071, 1.5, 4.0):
        need = int(128 * rate) + 8
        for src in (0, 1):
            for dst in (2, 3):
                for d in (-32, 2, need // 3, need * 5 // 8, need - 2, need + 3, need + 4):
                    at = [None] * 6
                    at[dst] = max(0, src * W + d)
                    out.append(case(pool, rate=rate, at=at, what=f"resampled {dst - 2} on read {src} {d:+}"))
        for d in (-100, -1, 0, 1, 100):                                         # the two outputs on each other
            out.append(case(pool, rate=rate, at=[None, None, None, 2 * W + d, None, None], what=f"resampled on resampled {d:+}"))
        for room in (0, 1, 2, 3, 4):                                             # a read cut to less than the kernel's four samples
            for d in (0, 1, 2, 3):
                at = [None] * 6
                at[2 + d % 2] = room + d + (d % 2) * W
                out.append(case(pool, room=room, rate=rate, at=at, what=f"cut to {room}, resampled on read {room + d:+}"))
    # the mix's outputs on its inputs and on each other
    for d in (-3, -1, 0, 1, 2, 3, 127, 128):
        for rate, src in ((1.0, 0), (1.2, 2)):
            for ch in (0, 1):
                for dst in (4, 5):
                    at = [None] * 6
                    at[dst] = max(0, (src + ch) * W + d)
                    out.append(case(pool, rate=rate, at=at, what=f"out {dst - 4} on in {ch} {d:+}"))
        out.append(case(pool, at=[None, None, None, None, None, 4 * W + d], what=f"out on out {d:+}"))
    return out


def compare(rig, cases, modes=("new", "off"), stop=0):
    """cases: dicts -> (those that differ, how many ran by kind, the deepest stack at stock's reader / restart: [stock,
    bank 2])"""
    bad, cov, deep = [], {}, [0, 0]
    for i, c in enumerate(cases):
        ok, want = rig.run(c, "stock")
        deep[0] = max(deep[0], rig.deep)
        w = c["what"]
        if ok is not True:                                # stock itself runs off its buffers: nothing to hold against
            cov["stock faults"] = cov.get("stock faults", 0) + 1
            continue
        for k in ("raw" if w["raw"] else None, "FZ+DN" if c["fpscr"] else "FPSCR 0",
                  "channels overlap" if w["layout"] not in ("apart", "window", "place", "numbers", "touch") else None,
                  "window past the limit" if w["wlen"] > LIMIT else "window at the limit" if w["wlen"] > LIMIT - 3 else None,
                  "rate NaN / infinite" if int(w["rate"], 16) & 0x7F800000 == 0x7F800000 else None):
            if k:
                cov[k] = cov.get(k, 0) + 1
        for m in modes:
            got = rig.run(c, m)
            if m == "new":
                deep[1] = max(deep[1], rig.deep)
            if got != (True, want):
                bad.append((i, m, got[0], [k for k in range(4) if got[1][k] != want[k]], w))
                if stop and len(bad) >= stop:
                    return bad, cov, deep
    return bad, cov, deep


def rand(count, seed):
    c = Cases(seed)
    return (c() for _ in range(count))


if __name__ == "__main__":
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
    SEED = int(sys.argv[2]) if len(sys.argv) > 2 else 28
    import fwrig
    RIG, FAIL = Rig(fwrig.IMAGE), 0
    for NAME, C in (("edge", edges()), (f"random (seed {SEED})", rand(N, SEED))):
        B, COV, DEEP = compare(RIG, C)
        FAIL += len(B)
        for b in B[:10]:
            print("DIFFERS", *b)
        print(f"{NAME}: {len(B)} differ from stock's; {COV}; paths {RIG.paths}; stack at stock's calls: stock {DEEP[0]}, bank 2 {DEEP[1]}")
    print(f"{N} random cases and the edges: {FAIL} differ")
    sys.exit(1 if FAIL else 0)
