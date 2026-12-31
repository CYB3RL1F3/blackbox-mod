"""Input on In 1 or In 2 on a Clip / Slicer pad (2.12, insedit.c in_one, in_last). Such a pad is two parts of the engine, its own and a
Sample pad's, and with an input on both render while it sounds. Up to 2.11 the line went in both, 6 dB louder while the clip played, and
the insert ran twice a block on one state: a buzz at the block rate, a sweep at twice its Rate. Now: once, as with In 1+2. Whole firmware,
noise at power-on, the transport on, another tone at each input, a pad of each effect; the clips are silent, so what a pad gives is the
line, and a pad whose clip starts and ends is held to the same pad left alone:
- clips and slices that start and end, at once or at the next grid line, within the 64 blocks the pad keeps two channels and after them,
  choked by another pad; Input taken from any source to any other by hand while they play, in every block too; the insert switched by
  hand; Mute: the line goes in one part of the pad and the insert runs once, in every block; the left side is the idle pad's, and so is
  the right one where the insert's two sides are alike; where they are not (Spread), no corner in it;
- a Clip pad made a Sample pad while its clip sounds, struck or not: the same, no corner as the clip ends (but, struck, with Saturation
  or a filter of the pad's own: the note was not in these until then, or not with the line, and gets there at once, as in 2.11);
- a clip that sounds, nothing plugged: its pad gives what it gives with Input Off, bit for bit;
- FX 1 to FX 4, the meters and the output get the line at one level;
- it costs less than in 2.11 while a clip sounds, and nothing more where Input is Off or nothing sounds;
- every kind of pad with Input Off, and every other kind on In 1 and In 2: 2.11's bytes, not an instruction more."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import struct

from cliprig import *
from cliprig import _md
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R4, UC_ARM_REG_SP

fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:900]}]"), flush=True)
    if not ok:
        fails.append(label)


LINE = [.1, .07]
run_ = s.b.run


def run(start, until, sp, count, stage, args=()):
    if stage == "audio in":                                  # the converters' block, before the audio task reads it
        n = s.blocks * 128 + np.arange(128)
        x = np.stack([np.sin(2 * np.pi * 440 * n / 48000), np.sin(2 * np.pi * 660 * n / 48000)], 1) * LINE * 2 ** 31
        uc.mem_write(fwrig.AUD_IN, x.astype("<i4").tobytes())
    return run_(start, until, sp, count, stage, args)


s.b.run = run
INP, INS, MODE = 0x1C7, 0x1B6, 0x8B
ON = [("no effect", {}), ("Saturation", dict(overdrive=600)), ("Phaser", dict(insfx=1, insfeedback=500, insspread=0)), ("Vibe", dict(insfx=1, insphaser=2, insspread=1000)),
      ("Steps", dict(insfx=1, insphaser=4, insspread=600)), ("Flanger", dict(insfx=2, insfeedback=500, insspread=0)),
      ("Flanger wide", dict(insfx=2, insfeedback=500, insspread=700)), ("Tape", dict(insfx=2, insflanger=2, insspread=1000)),
      ("Gate", dict(insfx=3, insthresh=300, insfloor=0)), ("Transient", dict(insfx=4, instrattack=700, instrsustain=-400)),
      ("Saturation, Flanger wide", dict(overdrive=600, insfx=2, insspread=700)), ("Saturation, Gate", dict(overdrive=600, insfx=3, insthresh=300)),
      ("filter", dict(pfilter=1, pfcutoff=500)), ("delay, Flanger", dict(pdtype=1, pdsend=500, insfx=2, insspread=0)),
      ("filter, Saturation", dict(pfilter=1, pfcutoff=500, overdrive=600)), ("filter, Flanger wide", dict(pfilter=1, pfcutoff=500, insfx=2, insspread=700))]
PADS16 = [(r, c) for r in range(4) for c in range(4)]
WIDE = {3, 4, 6, 7, 10, 15}
s.card.files.update({"none.wav": sine(48000, 150, 0), "tone.wav": sine(48000, 150, 6000),
                     "soft.wav": sine(24000, 150, 6000 * np.minimum(1, np.minimum(np.arange(24000), np.arange(24000)[::-1]) / 2400) ** 2)})


def scene(wav="none.wav", src=1, every=None, pads=None):
    """the project: a Clip pad (every fourth: a Slicer) with each of ON"""
    x = project(BOOTED, cc=False).decode()
    cell = lambda rc: re.search(rf'<cell row="{rc[0]}" column="{rc[1]}" layer="0".*?</cell>', x, re.S).group(0)   # noqa: E731
    clip, slicer = cell((0, 2)), cell((0, 3))
    for p, rc in enumerate(PADS16):
        sl = p in SLICERS
        c = (slicer if sl else clip).replace('row="0" column="%d"' % (3 if sl else 2), 'row="%d" column="%d"' % rc)
        kw = dict(cellmode=2 if sl else 1, gaindb=0, dualfilcutoff=0, res=0, deftemplate=0, envattack=0, envdecay=0, envsus=1000, envrel=100, fx1send=0, fx2send=0, quantsize=7, polymode=0,
                  insinput=src, samtrigtype=1, loopmode=1, beatcount=0, synctype=5, playthru=0)
        if sl:
            kw.update(samtrigtype=0, loopmode=0, slicersync=0, synctype=0)
        kw.update(ON[p][1])
        kw.update((every or {}))
        kw.update((pads or {}).get(p, {}))
        x = cellsub(x, rc, lambda _: setp(c, **kw).replace("s.wav", wav))
    load(x.encode())
    step(40)
    play()
    step(3)


def pad_of(p):
    i = e.r32(p + 0x18)
    return (i >> 8 & 3) * 4 + (i & 3)


def buf(o):
    """stock's mix buffer: the left, the right or None"""
    cap, ln, l, r = struct.unpack("<4I", uc.mem_read(o, 16))
    silent, two = uc.mem_read(o + 16, 2)
    a = [np.frombuffer(bytes(uc.mem_read(v, 4 * (ln or cap))), np.float32) * (not silent) for v in ([l, r] if two else [l])]
    return a if two else [a[0], None]


def play_acts(acts, n):
    """n blocks, with what acts has for each -> what each pad sends out (both its parts), two sides; how often its insert ran in each block
    (whole blocks: one frame, as a clip starts, is insert_dsp.c ins_sweep_to's); how many of the pad's parts rendered in it"""
    mix, runs, parts = [{} for _ in PADS16], [{} for _ in PADS16], [{} for _ in PADS16]
    bank = w32(0x38800F70) + 0x56800 + 0xB000

    def fx(u, a, sz, _):
        q = (u.reg_read(UC_ARM_REG_R0) - bank - 8 - 16 * 76) // 8444
        if 0 <= q < 16 and w32(u.reg_read(UC_ARM_REG_SP)) == 128:
            runs[q][s.blocks] = runs[q].get(s.blocks, 0) + 1

    def mixed(u, a, sz, _):
        l, r = buf(u.reg_read(UC_ARM_REG_R1))
        p = pad_of(u.reg_read(UC_ARM_REG_R4))
        v = mix[p].setdefault(s.blocks, [np.zeros(128), np.zeros(128)])
        v[0] = v[0] + l
        v[1] = v[1] + (l if r is None else r)
        parts[p][s.blocks] = parts[p].get(s.blocks, 0) + 1
    f = sym("run_fx") & ~1
    hooks = [uc.hook_add(UC_HOOK_CODE, fx, begin=f, end=f)] + [uc.hook_add(UC_HOOK_CODE, mixed, begin=v, end=v) for v in (0x0805AA12, 0x08068C0E)]
    uc.ctl_flush_tb()
    b0 = s.blocks
    for i in range(n):
        for f in acts.get(i, []):
            f()
        step(1, gui=False)
    for h in hooks:
        uc.hook_del(h)
    z = [np.zeros(128)] * 2
    return [np.stack([np.concatenate([mix[p].get(b0 + i, z)[c] for i in range(n)]) for c in (0, 1)]) for p in range(16)], \
        [[runs[p].get(b0 + i, 0) for i in range(n)] for p in range(16)], [[parts[p].get(b0 + i, 0) for i in range(n)] for p in range(16)]


ALL = range(16)
hit = lambda on, ps=ALL: lambda: [note(PADS16[p], on=on, n=36 if p in SLICERS else 60) for p in ps]   # noqa: E731
turn = lambda pid, v, ps=ALL: lambda: [knob_set(PADS16[p], pid, v) for p in ps]   # noqa: E731


def mute(on, ps=ALL):
    def go():
        for p in ps:                                         # app message 0x44, as solo.c builds it
            uc.mem_write(SCR + 0x840, struct.pack("<HHIHHIII", 0x44, 0, 0x080CFBA4, PADS16[p][0] << 4 | PADS16[p][1], 0, int(not on), 0, 0))
            tcall(0x080A1718, APP, SCR + 0x840)
    return go


def corner(y):
    j = np.abs(np.diff(y, 2))
    return float(j.max()), float(np.sort(j)[int(len(j) * .97)]), int(j.argmax()) // 128


def both(acts, notes, n):
    """the scene as it is now: with the notes, and without them"""
    out = []
    for k in (0, 1):
        a = {i: list(v) for i, v in acts.items()}
        if not k:
            for i, v in notes.items():
                a[i] = a.get(i, []) + v
        out.append(forked(play_acts, a, n))
    return out


def held_to_idle(name, acts, notes, n, right_too=True, level=True, once=True, idle=True, alone=False, tol=2e-3):
    (y, runs, parts), (z, runs0, _) = both(acts, notes, n)
    much = [max(v) for v in parts]
    twice = [(ON[p][0], [i for i, (a, b) in enumerate(zip(runs[p], runs0[p])) if a > max(b, 1)][:4]) for p in ALL if any(a > max(b, 1) for a, b in zip(runs[p], runs0[p]))]
    left = [(ON[p][0], round(float(np.abs(y[p][0] - z[p][0]).max()), 4), int(np.abs(y[p][0] - z[p][0]).argmax()) // 128) for p in ALL if np.abs(y[p][0] - z[p][0]).max() > tol]
    right = [(ON[p][0], round(float(np.abs(y[p][1] - z[p][1]).max()), 4), int(np.abs(y[p][1] - z[p][1]).argmax()) // 128) for p in ALL if right_too and p not in WIDE and np.abs(y[p][1] - z[p][1]).max() > tol]
    sharp = []
    for p in ALL:
        for c in (0, 1):
            top, usual, k = corner(y[p][c])
            top0, _, _ = corner(z[p][c])
            if top > max(usual + np.abs(z[p][c]).max() / 40, top0 * 1.05 * (idle or p in SLICERS)):
                sharp.append((ON[p][0], "LR"[c], round(top, 4), round(top0, 4), round(usual, 4), k))
    check(f"{name}: both parts of every pad render while its clip sounds" + (", and its insert runs once a block" if once else ""), min(much) == 2 and not (once and twice), (much, twice))
    if level:
        check("... the line is what the idle pad's is, on the left" + (" and, but for Spread, on the right" if right_too else ""), not left + right, (left, right))
    check("... no corner in it", not sharp, sharp)


SLICERS = {1, 5, 9, 13}
WAYS, OFFS = [3, 1, 2, 3, 2, 1, 3, 2, 1, 2, 3, 1], [1, 3, 1, 2, 3, 0, 3, 0, 1, 2, 1, 3, 0, 2, 0, 3, 2, 1]
SHORT = {5: [hit(1)], 45: [hit(0)], 70: [hit(1)], 90: [hit(0)], 190: [hit(1)], 200: [hit(0)], 206: [hit(1)], 230: [hit(0)]}
LONG = {5: [hit(1)], 60: [hit(1, SLICERS)], 100: [hit(0)]}


def quantised():
    scene(every=dict(quantsize=3))                           # (at the next beat's quarter, the transport on)
    held_to_idle("clips that start at the next grid line", {}, SHORT, 330)


def choked():
    scene(every=None, pads={p: dict(chokegrp=1 + p % 4) for p in ALL})
    held_to_idle("clips choked by one another, four groups of four", {}, {5 + 31 * k: [hit(1, range(4 * (k % 4), 4 * (k % 4) + 4))] for k in range(6)}, 200, alone=True)


def plain():
    """a clip that sounds, nothing plugged: In 1, then Input Off, every insert starting with the note"""
    out = []
    LINE[:] = 0, 0
    for src in (1, 0):
        def go():
            scene("tone.wav", src)
            bank = w32(0x38800F70) + 0x56800 + 0xB000
            for p in ALL:
                uc.mem_write(bank + 8 + 16 * 76 + p * 8444 + 4, bytes(8440))
                uc.mem_write(bank + 8 + 16 * 76 + p * 8444, bytes(3))
            return play_acts({0: [hit(1)]}, 100)
        out.append(forked(go))
    return out


def nothing_plugged():
    (a, _, _), (b, _, _) = plain()
    ps = [p for p in CLIPS if p and "pf" not in str(ON[p][1]) and "pd" not in str(ON[p][1])]
    bad = [ON[p][0] for p in ps if a[p][0].tobytes() != b[p][0].tobytes() or np.abs(a[p][0]).max() < .05]
    far = [(ON[p][0], float(np.abs(a[p][1] - b[p][1])[60 * 128:].max())) for p in ps if np.abs(a[p][1] - b[p][1])[60 * 128:].max() > 1e-3]
    check("a clip that sounds, nothing plugged: with In 1 what it is with Input Off, the left bit for bit, the right once an effect has settled", not bad and not far, (bad, far))


def made_sample():
    """the Type turned to Sample while the clip sounds (stock cuts the clip there, a pad at a time, all by block 80); struck at 90 or not"""
    clips, got = [p for p in ALL if p not in SLICERS], []
    for notes in ({}, {90: [hit(1, clips)]}):
        def go():
            scene("soft.wav", 1)
            return play_acts({5: [hit(1, clips)], 40: [turn(MODE, 0, clips)], **notes}, 310)
        got.append(forked(go))
    new = {p: float(np.abs(got[1][0][p][0] - got[0][0][p][0])[290 * 128:].max()) for p in clips}
    for name, (y, runs, parts), ps in (("", got[0], clips), (", and struck", got[1], [p for p in clips if p not in LATE])):
        ends = [max(i for i in range(310) if parts[p][i] == 2) for p in clips]
        bad = []
        for p in ps:
            for c in (0, 1):
                top, usual, k = corner(y[p][c][85 * 128:])
                if top > usual + np.abs(y[p][c]).max() / 40:
                    bad.append((ON[p][0], "LR"[c], round(top, 4), round(usual, 4), k + 85))
        check(f"a Clip pad made a Sample pad while its clip sounds{name}: its insert once a block", all(max(parts[p]) == 2 and max(runs[p]) <= 1 for p in clips), [(max(parts[p]), max(runs[p])) for p in clips])
        check(f"... no corner as its Clip part ends (after {min(ends)} to {max(ends)} blocks)", not bad and 200 < min(ends) and max(ends) < 300 and min(new.values()) > .02, (bad, ends, new))


def sends():
    """all that goes out: the four sends up, the effects' returns, the meters; with the clips and without"""
    LINE[:] = .02, .014
    scene("none.wav", 1, dict(fx1send=500, fx2send=400), {p: dict(insinput=0) for p in WIDE})
    for p in ALL:
        for k in (0, 1):
            s.call(sym("fx34_send_set"), p, k, 0 if p in WIDE else 500)
    meter, got = w32(0x38800F70) + 0x56800 + 0x7000 + 0x3760, []

    def look():
        uc.mem_write(meter + 4, struct.pack("<I", 8))        # (the Mixer shows)
        peaks.append(np.frombuffer(bytes(uc.mem_read(meter + 8, 64)), np.float32).copy())
    for notes in (SHORT, {}):
        def go():
            peaks.clear()
            ROWS.clear()
            play_acts({i: [look] + notes.get(i, []) for i in range(260)}, 260)
            return np.stack([np.frombuffer(r[4096:], "<i4") << 8 for r in ROWS]).astype(float) / 2 ** 31, np.stack(peaks)
        got.append(forked(go))
    (a, m), (b, k) = got
    dry = [p for p in ALL if p not in WIDE]
    check(f"FX 1 to FX 4 up, clips that start and end: what goes out is what does with no clip (within {np.abs(a - b).max():.6f} of {np.abs(b).max():.3f}), and so are the meters",
          len(a) == len(b) == 260 and np.abs(b).max() > .02 and np.abs(a - b).max() < np.abs(b).max() / 500 and k[20:, dry].min() > .005 and np.abs(m - k)[20:, dry].max() < k[:, dry].max() / 200,
          (np.abs(a - b).max(1).argmax(), np.abs(m - k)[20:].max(0).round(4).tolist(), k[20:].max(0).round(4).tolist()))


def kinds():
    """cliprig.py's pads, one of each kind, on Input Off, In 1 and In 2: a note on each -> by source and pad, what it sends out, summed,
    and what its insert step takes"""
    out = []
    for src in (0, 1, 2):
        def go():
            x = project(BOOTED, cc=False).decode()
            for rc, k in PADS.items():
                more = dict(insinput=src, **(dict(insfx=2, insspread=0) if rc[1] & 1 else {}))
                if k == "Clip":
                    more.update(quantsize=7)
                x = cellsub(x, rc, lambda c: setp(c, **more))
            load(x.encode())
            step(64)
            play()
            step(5)
            mix, h = {}, [uc.hook_add(UC_HOOK_CODE, mixed, begin=v, end=v) for v in (0x0805AA12, 0x08068C0E)]
            LOG.clear()
            LOG.append(mix)
            took = takes(4)
            for rc, k in PADS.items():
                note(rc, n=36 if k == "Slicer" else 60)
            took = np.concatenate([took, takes(30)])
            for rc, k in PADS.items():
                note(rc, on=False, n=36 if k == "Slicer" else 60)
            took = np.concatenate([took, takes(16)]).sum(0)
            for v in h:
                uc.hook_del(v)
            return {k: (hashlib.sha256(b"".join(mix.get(rc[0] * 4 + rc[1], []))).hexdigest()[:12], int(took[rc[0] * 4 + rc[1]])) for rc, k in PADS.items()}
        out.append(forked(go))
    return out


def mixed(u, a, sz, _):
    l, r = buf(u.reg_read(UC_ARM_REG_R1))
    LOG[0].setdefault(pad_of(u.reg_read(UC_ARM_REG_R4)), []).extend([l.tobytes(), b"" if r is None else r.tobytes()])


def as_before():
    d = kinds()
    for src, (a, b) in enumerate(zip(d, KINDS)):
        ps = [k for k in b if not src or k not in ("Clip", "Slicer")]
        check(f"Input {['Off', 'on In 1', 'on In 2'][src]}: {', '.join(ps)} pads: CYB2.11's bytes, not an instruction more", all(a[k][0] == b[k][0] and a[k][1] <= b[k][1] for k in ps), (a, b))


def takes(n):
    """what the insert steps of each pad's parts take in each of n blocks, in instructions"""
    out, at, f = [], [None], sym("insert_process") & ~1

    def blk(u, a, sz, _):
        if at[0] and a == at[0][1] and u.reg_read(UC_ARM_REG_SP) == at[0][2]:
            at[0] = None
        if a == f and not at[0]:
            at[0] = pad_of(u.reg_read(UC_ARM_REG_R0)), u.reg_read(UC_ARM_REG_LR) & ~1, u.reg_read(UC_ARM_REG_SP)
        if at[0]:
            if (a, sz) not in SIZES:
                SIZES[a, sz] = sum(1 for _ in _md.disasm_lite(bytes(u.mem_read(a, sz)), a))
            out[-1][at[0][0]] += SIZES[a, sz]
    h = uc.hook_add(UC_HOOK_BLOCK, blk)
    uc.ctl_flush_tb()
    for _ in range(n):
        out.append([0] * 16)
        step(1, gui=False)
    uc.hook_del(h)
    return np.array(out)


def costs():
    """on In 1, then with Input Off -> by pad: 10 blocks before its clip; 20 as it sounds; the dearest block, from its start to 100 blocks
    after its end"""
    out = []
    for src in (1, 0):
        def go():
            scene("none.wav", src)
            step(40, gui=False)
            a = takes(10)
            hit(1)()
            b = takes(45)
            hit(0)()
            c = takes(110)
            return [a.sum(0).tolist(), b[25:].sum(0).tolist(), np.concatenate([b, c]).max(0).tolist()]
        out += forked(go)
    return out


def cheaper():
    d = costs()
    own = [p for p in ALL if "pfilter" in ON[p][1] or "pdtype" in ON[p][1]]
    check(f"In 1, nothing sounds: no more instructions than CYB2.11 ({sum(d[0]):,} in 10 blocks, {sum(COST[0]):,}), no pad", all(a <= b for a, b in zip(d[0], COST[0])), (d[0], COST[0]))
    ps = [p for p in CLIPS if p not in own]
    check(f"... clips that sound: fewer, each pad ({sum(d[1][p] for p in ps):,} in 20 blocks, {sum(COST[1][p] for p in ps):,}); with a filter or a delay of its own, where it went in once: 260 a block at most",
          all(d[1][p] < COST[1][p] for p in ps) and all(d[1][p] <= COST[1][p] + 20 * 260 for p in own if p in CLIPS), (d[1], COST[1]))
    check("... the dearest block, from the clips' start to after their end: 2,800 above that build's at most, 10,100 with a filter or a delay of its own",
          all(a <= b + (10100 if p in own else 2800) for p, (a, b) in enumerate(zip(d[2], COST[2]))), (d[2], COST[2]))
    check("Input Off: no more, silent or not, in no block", all(a <= b for v, w in zip(d[3:], COST[3:]) for a, b in zip(v, w)) and sum(d[4]) > 0, (d[3:], COST[3:]))


SIZES, LOG = {}, []
# CYB2.11's, in this same scene: python test_input12_clip.py pin
KINDS = [{"Sample": ("e3b0c44298fc", 0), "Multi": ("500989adbea6", 557164), "Clip": ("d4425d6c1e70", 1426), "Slicer": ("b423bb2997be", 372), "Wavetable": ("6722635de0c8", 1426), "Oscillator": ("e0ef98dc1716", 557164), "Granular": ("d5c7968706e7", 1426)},
         {"Sample": ("b1b2400160bb", 93134), "Multi": ("dd6b602a62b9", 667512), "Clip": ("fa0eac721ef5", 160440), "Slicer": ("2eab1bc90fe1", 101962), "Wavetable": ("1da696d5a738", 93134), "Oscillator": ("909b7d5bf6f4", 667512), "Granular": ("0fac6cacba8e", 93134)},
         {"Sample": ("d4c678ef1cfa", 93084), "Multi": ("5a6ba784f7e0", 667462), "Clip": ("812fef6a27e4", 160344), "Slicer": ("d4264370f0a4", 101900), "Wavetable": ("4633313c01ef", 93084), "Oscillator": ("22b56cefaa3b", 667462), "Granular": ("ca36d122306e", 93084)}]
COST = [[15830, 15830, 65870, 73710, 76740, 76950, 77250, 75660, 60598, 67534, 77250, 60598, 37016, 107011, 37016, 98086],
        [69680, 31660, 364080, 409040, 428120, 153900, 432220, 422580, 271891, 135095, 432220, 271891, 121636, 256553, 121636, 360600],
        [3484, 3484, 18204, 20452, 21406, 21551, 21611, 21129, 13631, 14571, 21611, 13631, 6103, 19269, 6103, 18051],
        [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [0, 0, 196420, 225966, 238720, 0, 241800, 235340, 113480, 0, 241800, 113480, 74480, 0, 74480, 313480],
        [0, 31, 9821, 11299, 11936, 14464, 12090, 11767, 7060, 8342, 12090, 7060, 3743, 15451, 3743, 15693]]
peaks = []
CLIPS = [p for p in ALL if p not in SLICERS]
LATE = [p for p in CLIPS if "overdrive" in ON[p][1] or "pfilter" in ON[p][1]]   # (a limit, 2.11's too: see above)
TESTS = {
    "1": lambda: held_to_idle("clips and slices that start and end", {}, SHORT, 330),
    "2": lambda: held_to_idle("Input from a source to another by hand while they sound", {12 + 6 * i: [turn(INP, v)] for i, v in enumerate(WAYS)}, LONG, 130, right_too=False),
    "3": lambda: held_to_idle("Input off and on too", {12 + 6 * i: [turn(INP, v)] for i, v in enumerate(OFFS)}, LONG, 160, level=False),
    "4": lambda: held_to_idle("... in every block", {10 + i: [turn(INP, v)] for i, v in enumerate(OFFS)}, LONG, 60, level=False),
    "5": lambda: held_to_idle("the insert by hand", {24 + 7 * i: [turn(INS, v)] for i, v in enumerate([1, 2, 3, 4, 0, 2, 0, 1, 4, 3, 2])}, LONG, 130, right_too=False, once=False),
    "6": lambda: held_to_idle("Mute", {24: [mute(1, CLIPS)], 40: [mute(0, CLIPS)], 64: [mute(1, CLIPS)], 90: [mute(0, CLIPS)]}, LONG, 160, level=False, idle=False),
    "7": quantised, "8": choked, "9": nothing_plugged, "a": made_sample, "b": sends, "c": cheaper, "d": as_before,
}


def apart(fn):
    """each from the boot, in a process of its own"""
    def go():
        fails.clear()
        fn()
        return fails[:]
    fails.extend(forked(go))


def main(which):
    here = [k for k in which if k in "123456"]

    def edits():
        scene()
        for k in here:
            TESTS[k]()
    if here:
        apart(edits)
    for k in which:
        if k not in here:
            apart(TESTS[k])
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        print("COST =", costs())
        print("KINDS =", kinds())
        sys.exit()
    main("".join(sys.argv[1:]) or "123456789abcd")
