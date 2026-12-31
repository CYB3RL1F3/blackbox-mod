"""Input on In 1+2, on every kind of pad (2.12, insedit.c in_two): In 1 on the left and In 2 on the right, always. Up to 2.11 a pad's
mix had one channel until a stereo or a panned voice sounded on it: with no note, or under a mono WAV, In 1 was on both sides and In 2
nowhere. Whole firmware, noise at power-on, the transport on, cliprig.py's project (a pad of every kind), another tone at each input.
- Sample, Multisample, Clip, Slicer, Wavetable, Oscillator and Granular pads, with no note, as notes start, under them and as they end:
  the left of what a pad's insert step gives is what the voices gave and In 1, the right what they gave and In 2, bit for bit, in every
  block; under a mono WAV too, and the WAV as loud on both sides as it was in the middle;
- a Clip / Slicer pad is two parts that both render while it sounds: the line is in one of them, so as loud while it plays as before
  (In 1 or In 2 alone: test_input12_clip.py);
- a Clip pad with a Flanger and Saturation as its clip (silence) starts and ends, so as the line goes from one part to the other: it
  sounds as a pad that does nothing meanwhile."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

from cliprig import *
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4

fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:600]}]"), flush=True)
    if not ok:
        fails.append(label)


def one_channel(w):
    """a WAV's left side, alone"""
    pcm = np.frombuffer(w[44:], "<i2").reshape(-1, 2)[:, 0].tobytes()
    b = b"WAVE" + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, 48000, 96000, 2, 16) + struct.pack("<4sI", b"data", len(pcm)) + pcm
    return b"RIFF" + struct.pack("<I", len(b)) + b


run_ = s.b.run


def run(start, until, sp, count, stage, args=()):
    if stage == "audio in":                                  # the converters' block, before the audio task reads it
        n = s.blocks * 128 + np.arange(128)
        x = np.stack([np.sin(2 * np.pi * 440 * n / 48000), np.sin(2 * np.pi * 660 * n / 48000)], 1) * .1 * 2 ** 31
        uc.mem_write(fwrig.AUD_IN, x.astype("<i4").tobytes())
    return run_(start, until, sp, count, stage, args)


s.b.run = run
s.card.files.update({"mono.wav": one_channel(sine(FRS, 150)), "none.wav": one_channel(sine(FRS, 150, 0))})
KINDS = {**{rc: k for rc, k in PADS.items() if rc <= (1, 2)}, (1, 3): "Sample, mono", (2, 0): "Clip, mono", (2, 1): "Slicer, mono", (2, 2): "Granular, mono",
         (3, 0): "Clip, wet", (3, 1): "Sample, wet"}
MODE = {"Sample": 0, "Clip": 1, "Slicer": 2, "Granular": 3}
x = project(BOOTED, cc=False).decode()
cell = lambda rc: re.search(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="0".*?</cell>', x, re.S).group(0)   # noqa: E731
for c in (0, 1):
    wet = cell((0, 2)).replace('row="0" column="2"', f'row="3" column="{c}"').replace("s.wav", "none.wav")
    x = cellsub(x, (3, c), lambda _: wet)
for rc, k in KINDS.items():
    kind = k.split(",")[0]
    more = dict(insinput=3, gaindb=0, dualfilcutoff=0, res=0, deftemplate=0)
    if kind in MODE:
        more.update(cellmode=MODE[kind])
    if kind == "Slicer":
        more.update(samtrigtype=0, loopmode=0, playthru=0, slicersync=0, quantsize=0, synctype=0, polymode=0)
    if kind == "Clip":
        more.update(quantsize=7, loopmode=1, synctype=5, beatcount=0)
    if "wet" in k:
        more.update(insfx=2, insfeedback=500, insdepth=0, overdrive=600)
    x = cellsub(x, rc, lambda c: setp(c, **more).replace("s.wav", "mono.wav" if "mono" in k else "s.wav"))
load(x.encode())                                             # noqa: F821
step(64)                                                     # (a Wavetable pad's tables: the GUI task's)
play()
step(5)

got, bus, at = {}, {}, {}


def buf(o):
    """stock's mix buffer: the left, the right or None"""
    cap, ln, l, r = struct.unpack("<4I", uc.mem_read(o, 16))
    silent, two = uc.mem_read(o + 16, 2)
    a = [np.frombuffer(bytes(uc.mem_read(v, 4 * (ln or cap))), np.float32) * (not silent) for v in ([l, r] if two else [l])]
    return a if two else [a[0], None]


def pad_of(p):
    i = e.r32(p + 0x18)
    return i >> 8 & 3, i & 3


def asked(u, a, sz, _):
    o = u.reg_read(UC_ARM_REG_R1)
    at.update(p=pad_of(u.reg_read(UC_ARM_REG_R0)), o=o, was=buf(o), line=buf((e.r32(0x2400A9C0 + 0x9A74) & 0xFFFFFFFF) + 0x128E0 + 0x1583C), lr=u.reg_read(UC_ARM_REG_LR) & ~1)


def given(u, a, sz, _):
    if at and a == at["lr"]:
        got.setdefault(at["p"], {}).setdefault(s.blocks, []).append((at["was"], buf(at["o"]), at["line"]))
        at.clear()


def mixed(u, a, sz, _):
    l, r = buf(u.reg_read(UC_ARM_REG_R1))
    bus.setdefault(pad_of(u.reg_read(UC_ARM_REG_R4)), {}).setdefault(s.blocks, []).append((l.copy(), (l if r is None else r).copy()))


f = sym("insert_process") & ~1                               # noqa: F821
uc.hook_add(UC_HOOK_CODE, asked, begin=f, end=f)
for n in ("insert_run_a", "insert_run_b"):
    uc.hook_add(UC_HOOK_CODE, given, begin=sym(n) & ~1, end=(sym(n) & ~1) + 40)     # noqa: F821
for v in (0x0805AA12, 0x08068C0E):                           # each part's mix, as its output gets it (meter.c)
    uc.hook_add(UC_HOOK_CODE, mixed, begin=v, end=v)
uc.ctl_flush_tb()


PLAYED = {rc: k for rc, k in KINDS.items() if rc != (3, 1)}
ON, ALL = 60, 130                                            # blocks a note is held, and in all


def played():
    """5 blocks of nothing, a note on every pad, its end: (pad, what is wrong), the voices' loudness with no note and under one, parts"""
    b0 = s.blocks
    step(5, gui=False)
    for rc, k in PLAYED.items():
        note(rc, n=36 if "Slicer" in k else 60)
    step(ON, gui=False)
    for rc, k in PLAYED.items():
        note(rc, on=False, n=36 if "Slicer" in k else 60)
    step(ALL - 5 - ON, gui=False)
    out = {}
    for rc, k in KINDS.items():
        g = [got.get(rc, {}).get(b0 + i, []) for i in range(ALL)]
        if "wet" in k:
            y = [np.concatenate([sum(v[c] for v in bus[rc][b0 + i]) for i in range(ALL)]) for c in (0, 1)]
            out[str(rc)] = [sorted({len(v) for v in g}), y]
            continue
        bad, heard, flat = [], [], 0
        for i, parts in enumerate(g):
            lines = 0
            for (l, r), (l2, r2), (i1, i2) in parts:
                r = l if r is None else r
                flat += parts[0][0][1] is None
                if i2 is not None and r2 is not None and np.array_equal(l2, l + i1) and np.array_equal(r2, r + i2) and i1.any() and i2.any():
                    lines += 1
                elif not (np.array_equal(l2, l) and np.array_equal(r if r2 is None else r2, r)):
                    bad.append((i, "another sound"))
            if lines != 1:
                bad.append((i, f"the line is in {lines} parts of {len(parts)}"))
            heard.append(max([float(np.abs(v).max()) for p in parts for v in p[0] if v is not None] or [0]))
        out[str(rc)] = [bad[:4], max(heard[:5]), max(heard[6:5 + ON]), max(len(v) for v in g), min(len(v) for v in g), flat]
    return out


d = forked(played)
d = {rc: d[str(rc)] for rc in KINDS}
print("    ", {KINDS[rc]: v[1:] for rc, v in d.items() if rc < (3, 0)})
for rc, k in KINDS.items():
    if "wet" in k:
        continue
    bad, idle, loud, most, least, flat = d[rc]
    check(f"{k} pad: In 1 on the left, In 2 on the right, bit for bit, before its note, under it and after", not bad, bad)
    check("... it was silent, and the note was heard" + (", in one channel" if "mono" in k else "") + (", from the pad's other part" if most == 2 else ""),
          idle < .001 and loud > .02 and least == 1 and most == (2 if "Clip" in k or "Slicer" in k else 1) and (flat > ON or "mono" not in k), d[rc])
(parts, a), (one, b) = d[(3, 0)], d[(3, 1)]
off, high = [float(np.abs(v - w).max()) for v, w in zip(a, b)], [float(np.abs(v).max()) for v in b]
check(f"a Clip pad with a Flanger and Saturation, as a silent clip starts and ends: what a pad that does nothing gives (within {max(off):.6f} of {min(high):.2f})",
      parts == [1, 2] and one == [1] and max(off) < 1e-3 and min(high) > .2 and np.abs(b[0] - b[1]).max() > .2, (parts, one, off, high))
print(f"\n{len(fails)} failure(s)")
sys.exit(1 if fails else 0)
