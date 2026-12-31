"""A pad's own filter and delay in the whole firmware (pdrig.py's Unit: real boot, project load, engine, GUI task), a pad of every
kind: Wavetable, OSC, Granular, Sample, Slicer, ChopShop, stretched Clip, Clip. Settings from the project's file or the pads' stores.

Checked (test_paddelay5.py has the rest):
 - every kind, playing, Filter On and the delay, Ping-Pong on half of them: FX 1, 2, 3, 4 and the output bus get the stage's sound,
   that buffer times one number, while the notes are held and while the repeats ring with no voice left; every block of the ring-out
   is rendered once, then the chunks go back and the marks go; the audio task's stack;
 - the pads' sound with nothing on is CYBER2.8's: the output of 200 blocks of all eight, sends included, against its sum (pinned);
 - the live input played through a pad (the insert's Input): all of it goes through the pad's filter, on every kind, note held or
   not."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from pdrig import *

SUM_28 = "d5bc4883d1a82f90"                                                                  # CYBER2.8's (its own image and payload in this rig)


def kinds():
    own = {q: dict(filt=ON, mode=LP, cut=.7, send=1.0, sync=1, fb=.35, ping=q & 1) for q in range(8)}
    R, out = Unit(own=own), []
    got = collections.defaultdict(list)                                         # (pad, send) -> (block, the source is the stage's buffer, gain, what is left)
    pend, cur, ran = {}, {}, collections.Counter()
    low = [1 << 32]

    def enter(u, a, sz, _):
        q = (R.reg(UC_ARM_REG_R0) - R.INS - 8) // O["ins_set"]
        cur.update(q=q, l=R.reg(UC_ARM_REG_R1), out=None)
        ran[(q, R.s.blocks)] += 1
    R.hook(R.e.sym["pfx_run"], enter)

    def site(tag):
        def f(u, a, sz, _):
            src, dst = R.reg(UC_ARM_REG_R1), R.reg(UC_ARM_REG_R0)
            q, b = pad_of(R, R.reg(UC_ARM_REG_R4)), R.obj(src)
            if q != cur.get("q") or R._w(src + 8) != cur["l"]:
                got[(q, tag)].append((R.s.blocks, False, 0, 0))
                return
            cur["out"] = b if cur["out"] is None else cur["out"]
            pend[tag] = (q, dst, R.obj(dst), b, np.array_equal(b, cur["out"]))
            if tag == "bus":
                pend["34"] = [R.f32(FX34_BUS + 4 * FX34_STEP * k) for k in range(4)]
        return f

    def gain(d, b):
        e = float((b * b).sum())
        k = float((d * b).sum()) / e if e else 0.0
        return k, float(np.abs(d - k * b).max())

    def done(tag):
        def f(u, a, sz, _):
            if tag not in pend:
                return
            q, dst, before, b, same = pend.pop(tag)
            got[(q, tag)].append((R.s.blocks, same, *gain(R.obj(dst) - before, b)))
            if tag == "bus":
                old = pend.pop("34")
                for fx in (0, 1):
                    new = [R.f32(FX34_BUS + 4 * FX34_STEP * (2 * fx + c)) for c in (0, 1)]
                    best = min((gain(np.stack([new[c] - (old[2 * fx + c] if k else 0) for c in (0, 1)]), b) for k in (0, 1)), key=lambda x: x[1])
                    got[(q, f"FX {fx + 3}")].append((R.s.blocks, same, *best))   # (the block's first pad starts the bus)
        return f
    for tag, at in SENDS.items():
        R.hook(at, site(tag))
        R.hook([a + 4 for a in at], done(tag))
    R.uc.hook_add(UC_HOOK_BLOCK, lambda u, a, sz, _: low.__setitem__(0, min(low[0], R.reg(UC_ARM_REG_SP))) if R.s.b.stage == "audio" else None)
    R.uc.ctl_flush_tb()
    R.play()
    for q in range(8):
        R.on(q)
    for _ in range(40):
        R.block()
    first = R.s.blocks
    for q in range(8):
        R.off(q)
    R.hush()
    for b in range(900):
        R.block()
        if not any(R.line(q)[0] or R.st(q, "live") for q in range(8)):
            break
    end = {q: max(b for (p, b) in ran if p == q) for q in range(8)}
    last = R.s.blocks
    for q in range(8):
        R.set(q, send=0.0, filt=OFF)
    for _ in range(3):
        R.block(gui=True)
    want = [10 ** (2 * (s / 1000 - 1)) for s in (600, 500, 700, 650)]
    for q in range(8):
        bad = []
        for tag, w in (("FX 1", want[0]), ("FX 2", want[1]), ("FX 3", want[2]), ("FX 4", want[3]), ("bus", 1.0)):
            v = got[(q, tag)]
            ring = [x for x in v if x[0] > first]
            if len(ring) < 60 or not all(x[1] for x in v) or max(x[3] for x in v) > 2e-6 or max(abs(x[2] / w - 1) for x in v if x[2]) > .002:
                bad.append((tag, len(ring), all(x[1] for x in v), max(x[3] for x in v), {round(x[2], 4) for x in v}, w))
        blocks = [b for (p, b), n in ran.items() if p == q]
        gaps = [b for b in range(first, end[q]) if ran[(q, b)] != 1]
        out.append((f"{KINDS[q]}{', Ping-Pong' if q & 1 else ''}: the four sends and the bus get the stage's sound, notes and ring-out", not bad, bad[:2] or f"{len(blocks)} blocks, {end[q] - first} of them with no voice"))
        out.append((f"   {KINDS[q]}: every block of the ring-out, once, then none", not gaps and 200 < end[q] - first and end[q] < last, gaps[:5]))
    out.append(("then the chunks are back; the settings back to Off, no mark is left", b < 899 and R.pd("nfree") == CHUNKS and not R.have and all(R.marks(q) == b"\0\0\0\0" for q in range(8)), R.pd("nfree")))
    out.append(("the audio task's stack (10,240 B)", R.s.audio_sp - low[0] < 5600, f"{R.s.audio_sp - low[0]:,} B at most"))
    out.append(("no crash", not R.s.b.crashes, ""))
    return out


def off_scene(R):
    h = hashlib.sha256()
    R.play()
    for b in range(200):
        for q in range(8):
            if b == 3 * q + 1:
                R.on(q)
            if b == 120 + 3 * q:
                R.off(q)
        R.block()
        h.update(R.s.out())
    return h.hexdigest()[:16]


def off():
    R = Unit()
    d = off_scene(R)
    return [("nothing on: the output of eight pads and their sends is CYBER2.8's, bit for bit", d == SUM_28, d), ("   no state, no memory taken", R.PF == 0, hex(R.PF)), ("no crash", not R.s.b.crashes, "")]


def live():
    R, out = Unit(sends=(1000, 0, 0, 0)), []
    line = CLK + 0x128E0 + 0x1583C                                              # the engine's input bus
    got = []

    def inject(u, a, sz, _):
        _, _, l, r = struct.unpack("<4I", bytes(R.uc.mem_read(line, 16)))
        x = (.25 * np.sin(2 * np.pi * 440 * (np.arange(N) + R.s.blocks * N) / FS)).astype(np.float32).tobytes()
        R.uc.mem_write(l, x)
        R.uc.mem_write(r, x)
        R.uc.mem_write(line + 16, b"\0\1")
    R.hook(R.e.sym["insert_process"], inject)
    for tag in ("bus", "FX 1"):
        R.hook(SENDS[tag], lambda u, a, sz, _, tag=tag: got.append((pad_of(R, R.reg(UC_ARM_REG_R4)), tag, float(np.sqrt((R.obj(R.reg(UC_ARM_REG_R1)) ** 2).mean())))))
    PADS = (3, 4, 6, 7)

    def level(n=12):
        lv = collections.Counter()
        for _ in range(n):
            got.clear()
            R.block(gui=True)
            for q, tag, v in got:
                lv[(q, tag)] = max(lv[(q, tag)], v)
        return [lv[(q, t)] for q in PADS for t in ("bus", "FX 1")]
    for q in PADS:
        R.s.setting(R.store(q), 0x1C7, 3)
    for _ in range(20):
        R.block(gui=True)
    R.play()
    first = a = level()
    out.append(("the live input plays through the pads", min(a) > .15, np.round(a, 3).tolist()))
    for q in PADS:
        R.set(q, filt=ON, mode=HP, cut=1.0)
    R.block()
    R.block()
    a = level()
    out.append(("Filter On, High at 20 kHz: none of it is left", max(a) < .002, np.round(a, 4).tolist()))
    for q in PADS:
        R.on(q)
    for _ in range(400):                                                        # until the short sample is over and the others are in their stride
        R.block()
    for q in PADS:                                                              # what a note adds is filtered too: only what goes round it would be loud
        R.set(q, mode=HP, cut=1.0)
    a = level()
    out.append(("   nor with the notes held (a Clip or Slicer pad has two parts that render it)", max(a) < .02, np.round(a, 4).tolist()))
    for q in PADS:
        R.set(q, mode=LP, cut=1.0, res=.3)
        R.off(q)
    for _ in range(60):
        R.block()
    a = level()
    out.append(("Low, open: it is there, as loud as before", all(abs(x / y - 1) < .03 for x, y in zip(a, first)), np.round(a, 3).tolist()))
    out.append(("no crash", not R.s.b.crashes, ""))
    return out


if __name__ == "__main__":
    cases(dict(kinds=kinds, off=off, live=live))
