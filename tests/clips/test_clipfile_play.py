"""A .clip loaded over a pad while everything plays (clipfile.c cf_begin / cf_frame), measured on the sound. Whole
firmware (cliprig.py), 250 BPM (a bar is 360 audio blocks), T = the pad replaced, alone on OUT 3.

  others  a playing Slicer replaced by a clip of each of the 7 kinds while a Sample, a Clip, a Slicer, a Wavetable and a
          Granular pad play: their output (every bus but OUT 3's) is bit-identical, in every block, to a run in which
          nothing is loaded (a zero's sign apart: the two silent buses' zeros take it from the pads they do not play)
  fade    a pad of each kind stopped: no step in its output above those it makes playing (a clean 150 Hz sine), also with
          an LFO on Level, a 100 % Release, and with what rings on behind the mute: Saturation (its DC blocker), a filter
          at full Resonance; silent within 8 blocks of the exchange's start (those two: 49), which comes two blocks after LOAD at
          most (the file read, the UNDO's written); nothing more of it afterwards
  card    the card task held for 40 blocks in the middle of it and the pad hit every 6 blocks meanwhile: silence, never the
          old WAV; then the new one only
  mute    a muted pad stays muted (the engine's and the pad's flag), an unmuted one sounds
  rec     a clip loaded while a LIVE REC take of the pad (and of another one) is being recorded: the pad's lanes are let go of,
          the other's take is finished
  take    a clip with a take over a pad with one on the same knob: the clip's own
The restart: test_clipfile_start.py.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from cliprig import *   # noqa: F401,F403
import cliprig as K

if not HAVE:
    check("the firmware can load a .clip", False, "no sl_load / cf_tick")
    K.finish_file("test_clipfile_play")
SEL = set(sys.argv[1:])
want = lambda n: not SEL or n in SEL   # noqa: E731

T = (2, 1)
LONG = 48000 * 8
s.card.files["long.wav"] = fwrig.wav16(LONG, seed=21)
s.card.files["long2.wav"] = K.sine(LONG, 150)
s.card.files["other.wav"] = K.sine(LONG, 400)
s.card.files["bar.wav"] = K.sine(46080, 150)            # one bar at 250 BPM
X = project(BOOTED, [((0, 0), 0xC8), ((1, 0), 0x11)], 0x20, cc=False).decode()
for rc in ((0, 0), (0, 2), (1, 2), (0, 3)):
    X = K.cellsub(X, rc, lambda c: c.replace("s.wav", "long.wav"))
X = K.cellsub(X, (0, 0), lambda c: K.setp(c, loopmode=1, samtrigtype=0))
load(X.encode())
s.settle(30)
SRC = {}
for rc, k in PADS.items():
    SRC.setdefault(k, rc)
clean = lambda d: re.sub(rb'<modsource [^>]*/>\s*', b"", d)   # noqa: E731
RAW = {k: clean(K.save(rc, k)[1]) for k, rc in SRC.items()}
ONT = dict(outputbus=2, fx1send=0, fx2send=0, res=0, dualfilcutoff=0, envattack=0, envsus=1000, envrel=0)


def clip(kind, wav=b"long2.wav", **kw):
    d = dict(ONT)
    if kind != "Clip":
        d["samtrigtype"] = 0
    if kind in ("Sample", "Granular", "Multi"):
        d["loopmode"] = 1
    if kind in ("Sample", "Granular"):
        d.update(samlen=LONG, loopend=LONG)
    if kind == "Slicer":
        d["loopmodes"] = 1
    d.update(kw)
    return K.setp(RAW[kind], **d).replace(b"long.wav", wav).replace(b"s.wav", wav)


KINDS = ["Sample", "Multi", "Clip", "Slicer", "Wavetable", "Oscillator", "Granular"]
CL = {k: clip(k, b"bar.wav" if k == "Clip" else b"long2.wav") for k in KINDS}


def sounding(rc=T, limit=420):
    for i in range(limit):
        if K.pad_status(rc)["play"]:
            return
        step(gui=i % 3 == 0)
    raise AssertionError("the pad does not start")


# ------------------------------------------------------------------------------------------------ others
OTH = [(0, 0), (0, 2), (0, 3), (1, 0), (1, 2)]
KEEPB = [0, 1, 2, 3, 4, 5]                              # buses: OUT 3 is 6 and 7


def others(c, n=100, at=24):
    r = K.load_clip(T, clip("Slicer"))
    assert r["status"] == OK
    K.play()
    ROWS.clear()
    for rc in OTH:
        note(rc)
    note(T)
    res = None
    while len(ROWS) < n:
        if c is not None and len(ROWS) >= at and res is None:
            res = K.load_start(T, c)
        if res == WAIT:
            q = K.result()
            if q:
                res = q["status"]
        step(gui=len(ROWS) % 3 == 0 or res == WAIT)
    F = np.stack([np.frombuffer(o[:4096], dtype="<u4").reshape(8, 128) for o in ROWS[:n]])
    t = np.abs(K.bus_f(ROWS[:n], 6)).max(axis=1)
    return np.where(F[:, KEEPB] == 0x80000000, 0, F[:, KEEPB]).astype("<u4").tobytes(), res, [round(float(v), 4) for v in t], s.b.crashes, float(np.abs(K.bus_f(ROWS[:n], 0, 1, 2, 3, 4, 5)).max())


if want("others"):
    base, _, t0, _, pk = K.forked(others, None)
    check(f"others: the five pads sound (peak {pk:.2f}), T too", pk > 0.1 and min(t0[10:]) > 1e-4, (pk, t0[:12]))
    for k in KINDS:
        b, r, t, cr, _ = K.forked(others, CL[k])
        d = [i for i in range(100) if b[i * 3072:i * 3072 + 3072] != base[i * 3072:i * 3072 + 3072]]
        check(f"others: Slicer replaced by a {k}: the five others bit-identical in all 100 blocks", r == OK and not d and not cr,
              (r, d[:5], cr))


# ------------------------------------------------------------------------------------------------ fade
def fade(first, second, tail=30):
    assert K.load_clip(T, first)["status"] == OK
    K.play()
    step(4)
    note(T)
    sounding()
    step(30, gui=False)
    ROWS.clear()
    step(3)
    k, at = len(ROWS), []
    h = uc.hook_add(UC_HOOK_CODE, lambda *_: at.append(len(ROWS)), begin=sym("cf_begin") & ~1, end=sym("cf_begin") & ~1)
    r = K.load_clip(T, second)
    uc.hook_del(h)
    step(tail)
    z = K.bus_f(ROWS, 6).reshape(-1)
    pk = np.abs(z.reshape(-1, 128)).max(axis=1)
    d = np.abs(np.diff(z))
    q = next((b for b in range(k, len(pk)) if pk[b:].max() < 1e-6), None)
    assert at and at[0] - k <= 2 and len(at) == 1, (k, at)  # the read, then the UNDO's file: a block each; the old pad plays on
    return STAT[r["status"]], float(d[:k * 128].max()), float(d[k * 128 - 1:].max()), q and q - at[0], [round(float(v), 3) for v in pk[k:k + 14]]


if want("fade"):
    SIL = clip("Sample", b"other.wav", samtrigtype=1)       # Gate: it does not start by itself
    lfo = lambda d: d.replace(b"<slices", b'<modsource dest="gaindb" src="lfo1" slot="1" amount="1000"/>\n<slices', 1)   # noqa: E731
    F = {k: CL[k] for k in KINDS}
    F.update({"Sample, Saturation": clip("Sample", overdrive=700), "Sample, LFO on Level": lfo(CL["Sample"]),
              "Clip, LFO on Level": lfo(CL["Clip"]), "Slicer, Saturation": clip("Slicer", overdrive=700),
              "Sample, filter": clip("Sample", res=1000, dualfilcutoff=-650), "Clip, filter": clip("Clip", res=1000, dualfilcutoff=-650),
              "Oscillator, Release 100 %": clip("Oscillator", envrel=1000), "Sample, Release 100 %": clip("Sample", envrel=1000)})
    out = {k: K.forked(fade, d, SIL) for k, d in F.items()}
    RING = lambda k: "Satur" in k or "filter" in k   # noqa: E731
    bad = {k: v for k, v in out.items() if v[0] != "OK" or v[2] > v[1] * 1.05 or v[3] is None or v[3] > (49 if RING(k) else 8)}
    check(f"fade: {len(F)} kinds of pad: no step above the playing one's, silent in "
          f"{max(v[3] or 99 for k, v in out.items() if not RING(k))} blocks at most ({max(v[3] or 99 for v in out.values())} where it rings)",
          not bad and min(v[1] for v in out.values()) > 1e-3, bad or out)


# ------------------------------------------------------------------------------------------------ card
def hz(z):
    up = np.where((z[:-1] <= 0) & (z[1:] > 0))[0]
    return None if len(up) < 3 or np.abs(z).max() < 1e-3 else round(48000 * (len(up) - 1) / (up[-1] - up[0]))


def slow(first, second, hold=40):
    assert K.load_clip(T, first)["status"] == OK
    K.play()
    step(4)
    note(T)
    sounding()
    step(10, gui=False)
    ROWS.clear()
    step(12, gui=False)
    n0 = len(ROWS)
    assert K.load_start(T, second) == WAIT
    sl = w32(J3 + 8)
    for _ in range(60):                                   # to the frame that empties the pad (struct cf's phase 3)
        step()
        if e.r8(sl + 0x700) == 3:
            break
    k = len(ROWS)
    ds = s.disk_step
    s.disk_step = lambda *a, **q: True if len(ROWS) < k + hold else ds(*a, **q)
    r = None
    for i in range(hold + 30):
        if i % 6 == 0:
            note(T)
        step()
        r = r or K.result()
    step(12)
    z = K.bus_f(ROWS, 6)
    return STAT[r["status"]], hz(z[:n0].reshape(-1)), float(np.abs(z[k + 2:k + hold]).max()), hz(z[k + hold + 12:].reshape(-1)), \
        [hz(z[i:i + 4].reshape(-1)) for i in range(k + hold, len(z) - 4, 2)]


if want("card"):
    r = K.forked(slow, clip("Sample"), clip("Sample", b"other.wav"))
    check("card: held for 40 blocks, the pad hit 7 times: silence, never the old WAV (150 Hz); then the new one (400 Hz)",
          r[0] == "OK" and r[1] in range(140, 161) and r[2] == 0.0 and r[3] in range(385, 416)
          and not [v for v in r[4] if v is not None and v < 300], r)


# ------------------------------------------------------------------------------------------------ mute
def mute(on, second):
    K.load_clip(T, clip("Sample"))
    if on:
        uc.mem_write(SCR + 0xA00, struct.pack("<HHIHHIII", 0x44, 0, K.KEY_TAG, K.pid(T), 0, 0, 0, 0))
        tcall(0x080A1718, K.APP, SCR + 0xA00)
        step(6)
    r = K.load_clip(T, second)
    f = K.pad_status(T)["muted"]
    ROWS.clear()
    note(T)
    step(12)
    return STAT[r["status"]], f, float(np.abs(K.bus_f(ROWS, 6)).max())


if want("mute"):
    a, b = K.forked(mute, 0, clip("Sample", b"other.wav")), K.forked(mute, 1, clip("Sample", b"other.wav"))
    c = K.forked(mute, 1, CL["Slicer"])
    check("mute: a muted pad's new clip is muted (Sample, Slicer), an unmuted one's sounds",
          a[:2] == ("OK", 0) and a[2] > 0.1 and b == ("OK", 1, 0.0) and c == ("OK", 1, 0.0), (a, b, c))


# ------------------------------------------------------------------------------------------------ rec
def recording(two):
    """both pads have a take on Filter (src="lv...."); REC, the two knobs turned, `two` loaded over T in the middle of it. The
    project has two takes of its own"""
    K.load_clip(T, K.with_take(clip("Sample"), 0xC8, "lv."))
    OTHER = (0, 1)
    K.load_clip(OTHER, K.with_take(clip("Sample"), 0xC8, "lv."))
    step(3)
    K.play()
    note(T), note(OTHER)
    step(6)
    soft = K.lane_states()
    s.call(REC_BTN & ~1, K.ENG and CLK, 1, on="audio")
    step(3)
    for i in range(20):
        knob_set(T, 0xC8, 100 + 20 * i)
        knob_set(OTHER, 0xC8, -100 - 20 * i)
        step(2)
    armed = K.lane_states()
    r = K.load_clip(T, two)
    mid = K.lane_states()
    for i in range(10):
        knob_set(OTHER, 0xC8, 300 + 20 * i)
        step(2)
    s.call(REC_BTN & ~1, CLK, 1, on="audio")
    step(20)
    d = K.save(OTHER, "o")[1]
    t = K.save(T, "t")[1]
    lv = lambda q: [len(v) for v in re.findall(rb'src="(lv[^"]*)"', q)]   # noqa: E731
    return STAT[r["status"]], soft, armed, mid, K.lane_states(), lv(d), lv(t), s.b.crashes


if want("rec"):
    r = K.forked(recording, clip("Sample", b"other.wav"))
    r2 = K.forked(recording, K.with_take(clip("Sample", b"other.wav"), 0xC8))
    check("rec: a clip over a pad whose take is being recorded: the pad's lane goes, the other pad's take is finished",
          r[0] == "OK" and not r[7] and sum(1 for v in r[2] if v) == 4 and sum(1 for v in r[4] if v) == 3 and r[5] and r[5][0] > 60
          and r[6] == [], r)
    check("rec: the same with a take of its own on that very knob in the clip: its take is on the pad",
          r2[0] == "OK" and not r2[7] and sum(1 for v in r2[4] if v) == 4 and r2[5] and r2[5][0] > 60 and r2[6] and r2[6][0] > 60, r2)


# ------------------------------------------------------------------------------------------------ takeover
def over(first, second):
    """a take on the same knob in both clips: the new one's is kept, as the file has it"""
    K.load_clip(T, first)
    K.play()
    note(T)
    step(20)
    a = K.save(T, "a")[1]
    K.load_clip(T, second)
    step(4)
    return a == first, K.save(T, "b")[1] == second, K.lane_states()


if want("take"):
    A = K.with_take(RAW["Sample"], 0xC8)
    B = K.with_take(RAW["Slicer"], 0xC8, take_name([0x20, 16] + varint(0) + varint(96) + varint(8)
                                                   + events([(12 * i, -0.05 * i) for i in range(8)])))
    r = K.forked(over, A, B)
    check("take: a clip with a take over a pad with one on the same knob: the clip's own take, one lane", r[:2] == (True, True)
          and sum(1 for v in r[2] if v) == 3, r)
K.finish_file("test_clipfile_play")
