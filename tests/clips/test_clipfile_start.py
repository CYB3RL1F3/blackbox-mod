"""When a .clip loaded over a sounding pad starts (clipfile.c restart / cf_tick), measured on the sound. Whole firmware
(cliprig.py), T = the pad replaced, alone on OUT 3; the old pad is a 150 Hz sine, the new one 400 Hz.

  bar     transport playing, 231 and 133 BPM: a Slicer at the next bar's own sample; the other kinds in the audio block that
          holds it (stock's pads of that class start with their block: <= 127 samples early); never before the bar, once
  quant   Clip mode: where a finger's tap on the same pad at the same moment starts it (stock's Launch Quant: bar, 1/4)
  gate    a Gate pad, old or new, does not start; nor does a pad that was not sounding
  stand   transport stopped: a loop starts at once; a Clip is armed (silent) and starts with PLAY; in the place of an
          armed Clip a one-shot stays silent
  stop    STOP while the bar is waited for: nothing starts, and nothing at the bar after the next PLAY
  finger  a tap while the bar is waited for starts it; no second note at the bar
  again   a second .clip over the pad while the first still waits for its bar: the second starts there, one note
  two     two pads replaced one after the other wait for the same bar and both start there
  seq     (test_clipfile_seq.py runs this one) a pad under a real running sequence (PADS notes; KEYS notes with it as the Play
          Pad): no note of ours, the sequence hits it at the same blocks as without the load, and its next note plays the new
          clip; a sequence that does not play that pad (a KEYS one in the pad's own place too), or a stopped one, does not count
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from cliprig import *   # noqa: F401,F403
import cliprig as K

if not HAVE:
    check("the firmware can load a .clip", False, "no sl_load / cf_tick")
    K.finish_file("test_clipfile_start")
SEL = set(sys.argv[1:])
want = lambda n: n in SEL if SEL else n != "seq"   # noqa: E731

T, T2 = (2, 1), (2, 2)
LONG = 48000 * 8
s.card.files.update({"a.wav": K.sine(LONG, 150), "b.wav": K.sine(LONG, 400), "bar.wav": K.sine(46080, 400)})
X = project(BOOTED, [], 0x20, cc=False).decode()
load(X.encode())
s.settle(30)
KIND = {"Sample": (0, 0), "Multi": (0, 1), "Clip": (0, 2), "Slicer": (0, 3), "Wavetable": (1, 0), "Oscillator": (1, 1), "Granular": (1, 2)}
clean = lambda d: re.sub(rb'<modsource [^>]*/>\s*', b"", d)   # noqa: E731
RAW = {k: clean(K.save(rc, k)[1]) for k, rc in KIND.items()}
ONT = dict(outputbus=2, fx1send=0, fx2send=0, res=0, dualfilcutoff=0, envattack=0, envsus=1000, envrel=0, gaindb=0, overdrive=0)


def clip(kind, wav=b"b.wav", **kw):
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
    return K.setp(RAW[kind], **d).replace(b"s.wav", wav)


OLD = clip("Sample", b"a.wav")
# our own notes: what cf_tick posts, and what the GUI task's restart sends
MINE = []
lo, hi = sym("cf_tick"), sym("cf_tick") + 0x400


def _post(u, a, sz, _):
    lr = u.reg_read(UC_ARM_REG_LR) & ~1
    if lo <= lr < hi:
        MINE.append(struct.unpack("<4I", u.mem_read(u.reg_read(UC_ARM_REG_R1), 16))[1:3])


uc.hook_add(UC_HOOK_CODE, _post, begin=0x080518DC, end=0x080518DC)
uc.ctl_flush_tb()


def tempo(b):
    load(X.replace('globtempo="250"', f'globtempo="{b}"').encode())
    s.settle(20)


def sounding(rc=T, limit=900):
    for i in range(limit):
        if K.pad_status(rc)["play"]:
            return i
        step(gui=i % 4 == 0)
    raise AssertionError("the pad does not start")


def base_sample():
    return struct.unpack("<Q", bytes(uc.mem_read(CLK + 0x10, 8)))[0]


def onset(limit, skip=0, bus=6):
    """steps until OUT 3 sounds -> its sample from PLAY on"""
    n = len(ROWS)
    for i in range(limit):
        step(gui=i % 4 == 0)
        if len(ROWS) > n + skip and np.abs(np.frombuffer(ROWS[-1][512 * bus:512 * bus + 512], dtype="<f4")).max() > 1e-6:
            break
    else:
        return None
    b = len(ROWS) - 1
    q = int(np.where(np.abs(K.bus_f(ROWS[b:], bus)[0]) > 1e-6)[0][0])
    return struct.unpack("<Q", bytes(uc.mem_read(CLK, 8)))[0] - 128 + q - base_sample()


def hz(rows, bus=6):
    z = K.bus_f(rows, bus).reshape(-1)
    up = np.where((z[:-1] <= 0) & (z[1:] > 0))[0]
    return None if len(up) < 4 or np.abs(z).max() < 1e-3 else round(48000 * (len(up) - 1) / (up[-1] - up[0]))


def bar(new, bpm, old=OLD, at=10):
    """-> status, waiting, onset in samples from PLAY, a bar in samples, notes of ours, the new one's pitch"""
    tempo(bpm)
    assert K.load_clip(T, old)["status"] == OK
    K.play()
    step(4)
    note(T)
    sounding()
    step(at, gui=False)
    r = K.load_clip(T, new)
    w = K.waiting(T)
    a = onset(700)
    ROWS.clear()
    step(12, gui=False)
    return STAT[r["status"]], w, a, 48000 * 240 / bpm, len(MINE), hz(ROWS), K.waiting(T)


if want("bar"):
    out = {(k, b): K.forked(bar, clip(k), b) for b, ks in ((231, [k for k in KIND if k != "Clip"]), (133, ["Slicer"])) for k in ks}
    bad = {}
    for (k, b), r in out.items():
        early = r[2] is None or -(r[2] - round(r[3]))
        ok = r[0] == "OK" and r[1] == 1 and r[4] == 1 and r[6] == 0 and r[2] is not None
        # the Slicer's first sample may itself be a zero of the sine
        if not (ok and (-3 <= early <= 0 if k == "Slicer" else -200 <= early <= 127)):
            bad[k, b] = r
    check(f"bar: {len(out)} replacements at 231 / 133 BPM: each starts at bar 1, one note of ours", not bad,
          bad or {k: r[2] - round(r[3]) for k, r in out.items()})


def tapped(new, finger):
    """the new Clip pad at the same place in the bar: loaded over a sounding pad, or there already and tapped by a finger"""
    tempo(231)
    K.load_clip(T, OLD)
    K.play()
    step(4)
    if finger:
        K.load_clip(T, new)
        step(60, gui=False)
        note(T, v=127)
        return onset(700)
    note(T)
    sounding()
    step(30, gui=False)
    r = K.load_clip(T, new)
    return onset(700), STAT[r["status"]], len(MINE)


if want("quant"):
    out = {}
    for q in (3, 5):
        c = clip("Clip", b"bar.wav", quantsize=q)
        out[q] = (K.forked(tapped, c, 0), K.forked(tapped, c, 1))
    beat = 48000 * 60 / 231
    check("quant: Clip mode starts on stock's Launch Quant", all(v[0][1:] == ("OK", 0) and v[0][0] and v[1] for v in out.values())
          and all(min(v[0][0] % (beat / 4), beat / 4 - v[0][0] % (beat / 4)) < 200 for v in out.values()), out)


def quiet(old, new, tap=True, n=460):
    tempo(250)
    K.load_clip(T, old)
    K.play()
    step(4)
    if tap:
        note(T)
        sounding()
        step(20, gui=False)
    r = K.load_clip(T, new)
    w = K.waiting(T)
    return STAT[r["status"]], w, onset(n), len(MINE)


if want("gate"):
    G = lambda k, w: clip(k, w, samtrigtype=1)   # noqa: E731
    out = dict(new=K.forked(quiet, OLD, G("Sample", b"b.wav")), old=K.forked(quiet, G("Sample", b"a.wav"), clip("Sample")),
               slicer=K.forked(quiet, OLD, G("Slicer", b"b.wav")), silent=K.forked(quiet, OLD, clip("Sample"), False))
    check("gate: a Gate pad (new or old), a pad that did not sound: no start", all(v == ("OK", 0, None, 0) for v in out.values()), out)


def transport():
    """PLAY alone (K.play presses STOP first, which would take an armed Clip away)"""
    uc.mem_write(CLK + 0x128D4, b"\0")
    e.stub(TRANSPORT_STOP)
    uc.ctl_flush_tb()
    s.call(0x08051EB8, CLK, on="audio")


def stand(old, new):
    tempo(250)
    K.play(False)
    step(4)
    K.load_clip(T, old)
    note(T)
    step(12)
    ROWS.clear()
    step(12, gui=False)
    was = hz(ROWS)
    r = K.load_clip(T, new)
    n = len(ROWS)
    step(40)
    now = hz(ROWS[-12:])
    transport()
    ROWS.clear()
    step(24, gui=False)
    return STAT[r["status"]], was and was < 200, now and now > 300, hz(ROWS), len(MINE), K.pad_status(T)["play"], len(ROWS), n


if want("stand"):
    C, A = clip("Clip", b"bar.wav"), clip("Clip", b"bar.wav").replace(b"bar.wav", b"a.wav")
    out = dict(loop=K.forked(stand, OLD, clip("Sample")), clip=K.forked(stand, OLD, C), armed=K.forked(stand, A, C),
               one=K.forked(stand, A, clip("Sample", loopmode=0)))
    check("stand: stopped: a loop starts at once", out["loop"][:3] == ("OK", True, True), out["loop"])
    check("stand: stopped: a Clip is armed, it starts with PLAY (over a loop, over an armed Clip)",
          out["clip"][:3] == ("OK", True, None) and out["armed"][:3] == ("OK", None, None)
          and (out["clip"][3] or 0) > 300 and (out["armed"][3] or 0) > 300, out)
    check("stand: stopped: a one-shot in the place of an armed Clip stays silent, after PLAY too",
          out["one"][:4] == ("OK", None, None, None), out["one"])


def stopped():
    tempo(250)
    K.load_clip(T, OLD)
    K.play()
    step(4)
    note(T)
    sounding()
    step(20)
    r = K.load_clip(T, clip("Sample"))
    w = K.waiting(T)
    e.stubs.pop(TRANSPORT_STOP, None)
    uc.ctl_flush_tb()
    s.call(0x08052010, CLK, on="audio")
    a = onset(60)
    w2 = K.waiting(T)
    K.play()
    return STAT[r["status"]], w, a, w2, onset(400), len(MINE)


if want("stop"):
    r = K.forked(stopped)
    check("stop: STOP while the bar is waited for: nothing then, nothing at the next PLAY's bars", r == ("OK", 1, None, 0, None, 0), r)


def finger():
    tempo(250)
    K.load_clip(T, OLD)
    K.play()
    step(4)
    note(T)
    sounding()
    step(20)
    r = K.load_clip(T, clip("Sample"))
    w = K.waiting(T)
    ROWS.clear()
    note(T)
    a = onset(40)
    while K.waiting(T):
        step()
        assert len(ROWS) < 500
    step(20)
    z = K.bus_f(ROWS, 6).reshape(-1)
    on = int(np.where(np.abs(z) > 1e-6)[0][0]) + 200
    return STAT[r["status"]], w, a is not None, len(MINE), round(float(np.abs(np.diff(z[on:])).max()), 4)


if want("finger"):
    r = K.forked(finger)
    check("finger: a tap first: it starts then, no second note at the bar (the sine goes through without a step)",
          r[:4] == ("OK", 1, True, 0) and r[4] < 0.03, r)


def again(kind=None):
    tempo(250)
    K.load_clip(T, OLD)
    K.play()
    step(4)
    note(T)
    sounding()
    step(20)
    a = K.load_clip(T, clip(kind or "Slicer"))
    w = K.waiting(T)
    b = K.load_clip(T, clip(kind or "Sample"))
    w2, still = K.waiting(T), K.pad_status(T)["play"]
    at = onset(400)
    step()                                          # a frame of the screens: it brings the pad's light up to date
    return STAT[a["status"]], w, STAT[b["status"]], w2, still, at == round(48000 * 240 / 250), len(MINE), K.pad_status(T)["play"] != 0


if want("again"):
    r = K.forked(again)
    check("again: a second .clip while the first still waits for its bar: that one starts at the bar, one note of ours",
          r == ("OK", 1, "OK", 1, 0, True, 1, True), r)
    r = K.forked(again, "Clip")
    check("again: ... two Clips, each at its Launch Quant: the second starts there, stock's own note", r == ("OK", 0, "OK", 0, 0, True, 0, True), r)


def two():
    tempo(231)
    for rc in (T, T2):
        K.load_clip(rc, K.setp(OLD, outputbus=2 if rc == T else 1))
    K.play()
    step(4)
    note(T), note(T2)
    sounding(T), sounding(T2)
    step(20)
    a = K.load_clip(T, clip("Slicer"))
    b = K.load_clip(T2, clip("Slicer", outputbus=1))
    w = K.waiting(T), K.waiting(T2)
    ROWS.clear()
    while K.waiting(T) or K.waiting(T2):
        step(gui=len(ROWS) % 4 == 0)
        assert len(ROWS) < 900
    step(3)
    f = lambda bus: int(np.where(np.abs(K.bus_f(ROWS, bus).reshape(-1)) > 1e-6)[0][0])   # noqa: E731
    return a["status"], b["status"], w, f(6), f(4), MINE


if want("two"):
    r = K.forked(two)
    check("two: two pads replaced one after the other start at the same sample", r[:2] == (OK, OK) and r[2] == (1, 1) and r[3] == r[4]
          and len(r[5]) == 2 and r[5][0][0] == r[5][1][0], r)


# ------------------------------------------------------------------------------------------------ seq
def seqxml(rc, notes, **p):
    d = dict(notesteplen=10, notestepcount=16, dutycyc=1000, quantsizeseq=1, dispmode=0, seqpadmapdest=0, seqplayenable=0, activeseqlayer=0,
             midioutchan=0, seqstepmode=1, midiseqcellchan=0)
    d.update(p)
    chan = lambda c: f'chan="{c}" ' if c else ""   # noqa: E731
    ev = "".join(f'<seqevent step="{st}" {chan(ch)}type="note" strtks="{st * 960}" pitch="{pi}" lencount="1" lentks="960" velocity="100"/>\n'
                 for st, ch, pi in notes)
    return (f'<cell row="{rc[0]}" column="{rc[1]}" layer="1" seqsublayer="0" type="noteseq">\n<params ' +
            " ".join(f'{k}="{v}"' for k, v in d.items()) + f'/>\n<sequence>\n{ev}</sequence>\n</cell>')


HITS = []
uc.hook_add(UC_HOOK_CODE, lambda u, a, sz, _: HITS.append((len(ROWS), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2))),
            begin=0x0805CEF4, end=0x0805CEF4)
uc.ctl_flush_tb()


def seq(cells, starts, new, n=900, at=420):
    """a project whose sequences `cells` play, T with the old clip among their notes; `new` loaded over T at block `at`"""
    x = X
    for rc, c in cells.items():
        x, k = re.subn(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="1" seqsublayer="0" type="noteseq">.*?</cell>', lambda _: c, x, flags=re.S)
        assert k == 1
    load(x.encode())
    s.settle(20)
    assert K.load_clip(T, OLD)["status"] == OK
    step(360, gui=False)                                  # (the rig's own faked stop-all comes some 320 blocks after a load)
    K.play()
    for rc in starts:
        tcall(0x0804C59C, ENG, 0x10000 | rc[0] << 8 | rc[1], 0xBE, 1, 0, 0)
    note(T)
    sounding()
    ROWS.clear(), HITS.clear()
    r, w, k = None, None, None
    while len(ROWS) < n:
        if len(ROWS) >= at and r is None and new is not None:
            r = K.load_clip(T, new)
            w, k = K.waiting(T), len(ROWS)
        step(gui=len(ROWS) % 4 == 0)
    pk = np.abs(K.bus_f(ROWS, 6)).max(axis=1)
    return dict(status=r and STAT[r["status"]], waits=w, ready=k, hits=list(HITS), mine=len(MINE), pk=pk, was=hz(ROWS[at - 6:at]),
                first=k and next((i for i in range(k, len(pk)) if pk[i] > 1e-5), None), end=hz(ROWS[-12:]))


if want("seq"):
    PADS_T = 256 + T[0] * 4 + T[1]
    beats = [(0, PADS_T, 0), (4, PADS_T, 0), (8, PADS_T, 0), (12, PADS_T, 0)]
    keys = [(st, 0, 60) for st, _, _ in beats]
    A = seqxml((0, 0), beats)
    out = {}
    for nm, cells, starts in (("PADS", {(0, 0): A}, [(0, 0)]), ("KEYS", {(0, 1): seqxml((0, 1), keys, dispmode=1, seqpadmapdest=PADS_T - 256)}, [(0, 1)]),
                              ("other pad", {(0, 0): seqxml((0, 0), [(st, 256, 0) for st, _, _ in beats])}, [(0, 0)]),
                              ("KEYS in its place", {T: seqxml(T, keys, dispmode=1, seqpadmapdest=0)}, [T]),
                              ("standing", {(0, 0): A}, [])):
        out[nm] = K.forked(seq, cells, starts, clip("Sample"), 900 if nm in ("PADS", "KEYS") else 780)   # (a bar: 360 blocks)
        if nm in ("PADS", "KEYS"):
            out[nm, 0] = K.forked(seq, cells, starts, None)
    brief = {k: {q: v for q, v in d.items() if q not in ("pk", "hits")} for k, d in out.items()}
    for nm in ("PADS", "KEYS"):
        r, r0 = out[nm], out[nm, 0]
        nxt = next((h[0] for h in r["hits"] if h[0] >= r["ready"] - 1), None)
        check(f"seq: a pad a {nm} sequence plays: no note of ours, the sequence's own at the same blocks ({len(r0['hits'])}), the next plays the new clip",
              r["status"] == "OK" and r["waits"] == 0 and r["mine"] == 0 and r["hits"] == r0["hits"] and len(r0["hits"]) >= 6
              and nxt is not None and r["first"] is not None and 0 <= r["first"] - nxt <= 3 and (r["was"] or 0) < 200 and (r["end"] or 0) > 300,
              (brief, r["hits"][:12], r0["hits"][:12], nxt))
    for nm in ("other pad", "KEYS in its place", "standing"):
        r = out[nm]
        check(f"seq: {nm}: the pad's start at the next bar is ours", r["status"] == "OK" and r["waits"] == 1 and r["mine"] == 1
              and (r["end"] or 0) > 300, brief)
K.finish_file("test_clipfile_seq" if SEL == {"seq"} else "test_clipfile_start")
