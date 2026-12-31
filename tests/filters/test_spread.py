"""CYBER2.6: the filter's centre crossing spread over two blocks (filter_dsp.c xb_wait; a sound change the owner
approved). Under Unicorn, on the image this tree links (FZ + DN set, as the unit), the engine's block clock (duck.c's
duck_state.last) advanced every block as duck_block does.

Of the side swaps (low-pass <-> high-pass) asked for in one block, the 1st, 3rd, ... swap there and the 2nd, 4th, ...
in the next block, holding what ran for that block. Checked:
 1. one voice never waits: 1,500 blocks of a random knob walk with crossings, through 0, both sides, drive on / off, give
    the base image's outputs and filter objects bit for bit (digest taken on the base image, CYBER2.6 batch 1);
 2. 2 to 6 voices (Poly) on one knob with crossings: every voice's every block is its solo run's (= the base's), bit for
    bit, up to its first wait; voices that never wait are bit for bit the base's throughout;
 3. N voices crossing in one block: ceil(N/2) swap there, the rest swap in the next block and are on the new side after
    it (no flag left); a waiting block is what ran with its coefficients held (the stmlib model), with no click;
 4. the knob back on its side within the two blocks: no voice is left on the wrong side or stuck waiting; a retrigger
    (the object re-initialised) or a silent block during the wait; off <-> on never waits (2, 3, 5 voices
    reaching Filter 0 in one block go off there, each bit for bit its solo run); a knob that crosses on every block
    (period 2, 3, random flips; 2, 3, 4, 6 voices): no voice is on the wrong side two blocks without swapping in between
    (a voice whose wait the knob cancelled keeps its turn: its next swap does not wait); the exact on-word (side,
    ON_WAIT, ON_PRIO) of every voice after every block against a model of the rule, on the back-and-cross-twice case and
    random knob walks with 64-frame and mono-duplicated blocks (filt_block's general path), silent blocks, retriggers;
 5. without bank 2: stock's filter for every voice, the crossing counter untouched;
 6. the CPU guard's view (filt_runs) says "runs" for a waiting voice, and gives the exact charge when the knob reaches 0
    or comes back right after a 2-voice crossing;
 7. cost: the worst of the two blocks of a 3- and a 4-voice crossing against the base's crossing block (all swaps in it).
NOT run: how it sounds (the owner approved the change after an A/B analysis), cycles."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib, math, os, random, struct
import numpy as np
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import *
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from emu import Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


e = Emu(IMG, "out/cave.elf")


def fz():
    e.uc.reg_write(UC_ARM_REG_FPSCR, e.uc.reg_read(UC_ARM_REG_FPSCR) | 0x03000000)   # FZ + DN, as the unit


PARAMS, PAD, BUF, LBUF, RBUF = 0x24061000, 0x24062000, 0x24063000, 0x24064000, 0x24066000
VOICES = [0x24068000 + 0x100 * i for i in range(6)]     # filter objects (+4..+0x48 state, +0x84 the parameter block)
CLOCK = 0x2405FF74                                       # duck.c duck_state.last
XB = 0xC0000000 + 0x56800 + 0x7000 + 0x3750              # filter_dsp.c XB_OFFSET in master.c's SDRAM block
values = {}
e.stub(0x0806FB30, lambda: e.uc.reg_write(UC_ARM_REG_S0, struct.unpack("<I", struct.pack("<f", values.get(e.arg(0), 0.0)))[0]))
for v in VOICES:
    e.w32(v + 0x84, PARAMS)
e.uc.mem_map(0x38800000, 0x1000)
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_map(0xC0000000, 0x100000)
e.w32(0x38800F70, 0xC0000000)
e.w32(0x38800F74, 0xC0000000 ^ 0x5052534D)
APP_PADS, ARR = 0x24020088 + 0x1840, 0x24073000
store = APP_PADS + 1 * 0xF0 + 2 * 0x30
e.uc.mem_write(ARR, struct.pack("<HHI", 0x8B, 0, 0) + struct.pack("<HHI", 0xF1, 0, 0) + struct.pack("<HHI", 0xDB, 0, 0))
e.w32(store + 4, ARR)
e.uc.mem_write(store + 10, struct.pack("<H", 3))
e.w32(PAD + 0x18, 1 << 8 | 2)
fz()
_md, _nc, _cnt = Cs(CS_ARCH_ARM, CS_MODE_THUMB + CS_MODE_MCLASS), {}, [0]


def _onb(u, a, sz, _):
    k = _nc.get((a, sz))
    if k is None:
        k = _nc[(a, sz)] = sum(1 for _ in _md.disasm_lite(bytes(u.mem_read(a, sz)), a)) or 1
    _cnt[0] += k


e.uc.hook_add(UC_HOOK_BLOCK, _onb)
e.uc.ctl_flush_tb()
clk = [0x1000]


def tick():
    clk[0] += 128
    e.w32(CLOCK, clk[0])


def sig(voice, b, n=128):
    f = (110.0, 147.0, 196.0, 233.0, 277.0, 349.0)[voice % 6]
    t = np.arange(b * n, b * n + n) / 48000.0
    return (0.4 * np.sin(2 * np.pi * f * t)).astype("<f4"), (0.35 * np.sin(2 * np.pi * f * 1.5 * t + 0.3)).astype("<f4")


def fcall(obj, L, R, silent=0, dup=False):
    """dup: one buffer in both channels (ch[0] == ch[1], a mono source duplicated: filt_block's general path)"""
    n = len(L)
    e.uc.mem_write(LBUF, L.tobytes())
    if not dup:
        e.uc.mem_write(RBUF, R.tobytes())
    e.uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, LBUF, LBUF if dup else RBUF, silent, 1))
    _cnt[0] = 0
    e.call("filter_process", obj, BUF, PAD, 0, count=40_000_000)
    fz()
    out = bytes(e.uc.mem_read(LBUF, 4 * n)) + (b"" if dup else bytes(e.uc.mem_read(RBUF, 4 * n)))
    return out, bytes(e.uc.mem_read(obj, 0x80)), _cnt[0]


def on_word(obj):
    return e.r32(obj + 0x40) & 0xFFFFFFFF                # fstate.on (obj + 4: magic, g r drive, s1, s2, phase, held, on)


def fresh(obj):
    e.uc.mem_write(obj + 4, b"\xa5" * 0x80)              # stale words: filt_block starts it from off


def run(nv, knobs, res, events=None, shapes=None):
    """nv voices of one pad, one knob; returns per voice a list of (out, obj bytes, instructions, on before, on after).
    shapes: per block (frames, dup), default (128, False) = run_x's path; 64 frames or dup = the general path."""
    events, shapes = events or {}, shapes or {}
    for v in VOICES[:nv]:
        fresh(v)
    rec = [[] for _ in range(nv)]
    values[PARAMS + 0x44] = res
    for b, k in enumerate(knobs):
        tick()
        values[PARAMS + 8] = k
        for i in range(nv):
            ev = events.get((b, i))
            if ev == "retrigger":
                fresh(VOICES[i])
            before = on_word(VOICES[i])
            n, dup = shapes.get(b, (128, False))
            L, R = sig(i, b, n)
            out, ob, c = fcall(VOICES[i], L, R, silent=int(ev == "silent"), dup=dup)
            rec[i].append((out, ob, c, before, on_word(VOICES[i])))
    return rec


def solo(i, knobs, res):
    """voice i alone (the base's behaviour: a voice alone never waits), on its own object address"""
    fresh(VOICES[i])
    values[PARAMS + 0x44] = res
    out = []
    for b, k in enumerate(knobs):
        tick()
        values[PARAMS + 8] = k
        L, R = sig(i, b)
        out.append(fcall(VOICES[i], L, R))
    return out


# ---- 1. one voice: the base's bits
rng, dig = random.Random(2610), hashlib.sha256()
fresh(VOICES[0])
knob = -0.3
for b in range(1500):
    tick()
    r = rng.random()
    knob = -knob if r < 0.3 else 0.0 if r < 0.36 else rng.uniform(-1, 1) if r < 0.6 else knob
    values[PARAMS + 8] = knob
    values[PARAMS + 0x44] = rng.choice([0.0, 0.3, 0.6, 1.0]) if rng.random() < 0.1 else values.get(PARAMS + 0x44, 0.6)
    amp = rng.choice([0.01, 0.4, 1.0, 4.0])
    L = np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4")
    R = np.array([rng.uniform(-amp, amp) for _ in range(128)], "<f4")
    out, ob, _ = fcall(VOICES[0], L, R)
    dig.update(out + ob)
D_SOLO = dig.hexdigest()[:16]
check(f"one voice never waits: 1,500 blocks of a random knob walk (crossings, through 0, drive on / off) give the base "
      f"image's outputs and filter object (digest {D_SOLO})", D_SOLO == "9f24aa20426e6625", D_SOLO)

# ---- 2. Poly: up to each voice's first wait, its solo run
LFO = [-0.3, -0.3, 0.3, 0.3, 0.3, -0.3, -0.3, 0.3, -0.3, 0.3, 0.3, 0.3, 0.0, 0.3, -0.3, -0.3]   # crossings, back, through 0
ident, waited_any, waits = True, 0, {}
for nv in (2, 3, 4, 5, 6):
    for res in (0.3, 0.6):
        rec = run(nv, LFO, res)
        for i in range(nv):
            ref = solo(i, LFO, res)
            first = next((b for b, x in enumerate(rec[i]) if x[4] & 0x100), None)
            upto = len(LFO) if first is None else first
            ident &= all(rec[i][b][:2] == ref[b][:2] for b in range(upto))
            waited_any += first is not None
            waits[(nv, res, i)] = max((b for b in range(1, len(LFO)) if rec[i][b][4] & rec[i][b - 1][4] & 0x100),
                                      default=None)
check("Poly (2-6 voices, clean and driven, 16 blocks of crossings): every voice's blocks equal its solo run (the base's) "
      "bit for bit up to its first wait, and throughout for the voices that never wait", ident)
check(f"... and the crossings do spread: {waited_any} voice runs waited, and no voice has the wait bit (0x100) in two "
      f"consecutive blocks", waited_any > 0 and all(w is None for w in waits.values()),
      {k: w for k, w in waits.items() if w is not None})

# ---- 3. N voices crossing in one block
KN = [-0.3] * 3 + [0.3] * 4                              # LP for 3 blocks, then HP: the crossing at block 3
dist, held_err, clicks, after_ok = {}, 0.0, [], True


def soft(x, t):
    u = x / t
    return t if u > 1.5 else -t if u < -1.5 else t * u * (1 - 0.148148 * u * u)


def model(x, g, r, drive, st, hp):
    """what ran, coefficients held: drive, Butterworth stage, resonant stage (test_filter.py's model)"""
    lim = 4 - 3 * drive if drive > 0.001 else None
    out = []
    s1, s2, s3, s4 = st
    for v in x:
        if drive > 0.001:
            v = soft(v * (1 + 3 * drive), 1.0)
        h = 1 / (1 + 1.84776 * g + g * g)
        hp1 = (v - 1.84776 * s1 - g * s1 - s2) * h
        bp = g * hp1 + s1
        s1 = g * hp1 + bp
        lp = g * bp + s2
        s2 = g * bp + lp
        y = hp1 if hp else lp
        h = 1 / (1 + r * g + g * g)
        hp2 = (y - r * s3 - g * s3 - s4) * h
        bp = g * hp2 + s3
        s3 = soft(g * hp2 + bp, lim) if lim else g * hp2 + bp
        lp = g * bp + s4
        s4 = g * bp + lp
        out.append(hp2 if hp else lp)
    return out


for nv in (1, 2, 3, 4, 5, 6):
    for res in (0.3, 0.6):
        rec = run(nv, KN, res)
        k = 3
        now = [i for i in range(nv) if rec[i][k][4] == 2]
        wait = [i for i in range(nv) if rec[i][k][4] == (1 | 0x100)]
        dist[(nv, res)] = (len(now), len(wait))
        after_ok &= all(rec[i][k + 1][4] == 2 and rec[i][-1][4] == 2 for i in range(nv))
        for i in wait:                                   # the waiting block: what ran, coefficients held
            ob = rec[i][k - 1][1]                        # the object after block k-1 = the state block k started from
            g, r, drive = struct.unpack_from("<3f", ob, 8)
            s1, s2 = struct.unpack_from("<4f", ob, 0x14), struct.unpack_from("<4f", ob, 0x24)
            L, R = sig(i, k)
            out = np.frombuffer(rec[i][k][0], "<f4")
            for c, x in ((0, L), (1, R)):
                m = model([float(v) for v in x], g, r, drive, (s1[c], s2[c], s1[2 + c], s2[2 + c]), 0)
                held_err = max(held_err, max(abs(a - b) for a, b in zip(m, out[c * 128:(c + 1) * 128])))
            y = np.concatenate([np.frombuffer(rec[i][b][0], "<f4")[:128] for b in range(k - 1, k + 3)]).astype(float)
            ref = np.concatenate([np.frombuffer(x[0], "<f4")[:128] for x in solo(i, KN, res)[k - 1:k + 3]]).astype(float)
            clicks.append((float(np.max(np.abs(np.diff(y, 2)))), float(np.max(np.abs(np.diff(ref, 2))))))
            values[PARAMS + 0x44] = res
check("N voices crossing in one block (N 1-6, clean and driven): ceil(N/2) swap there, floor(N/2) wait one block",
      all(dist[(n, r)] == ((n + 1) // 2, n // 2) for n in range(1, 7) for r in (0.3, 0.6)), dist)
check("... every voice is on the new side after the next block, nothing left waiting", after_ok)
check(f"... a waiting block is what ran with its coefficients held (stmlib model, {len(clicks)} waiting voices, max error "
      f"{held_err:.1e})", len(clicks) >= 10 and held_err < 1e-4, (len(clicks), held_err))
worst = max(c / max(s, 1e-9) for c, s in clicks) if clicks else 0
check(f"... no click: the waiting voices' largest second difference over the crossing stays within 1.5x their solo "
      f"run's (worst ratio {worst:.2f})", clicks and all(c <= max(0.002, 1.5 * s) for c, s in clicks), clicks[:6])

# ---- 4. the knob back within the two blocks; retrigger; silent; off -> on
BACK = [-0.3] * 3 + [0.3] + [-0.3] * 4                   # crosses at 3, back at 4
ok_back = True
for nv in (2, 3, 4, 6):
    rec = run(nv, BACK, 0.6)
    # exactly the voices that waited at block 3 keep their turn (ON_PRIO 0x200): low-pass, nothing else set
    ok_back &= all(rec[i][-1][4] == (1 | 0x200 if rec[i][3][4] & 0x100 else 1) for i in range(nv))
    ok_back &= all(rec[i][4][4] & 0xFF in (1, 2) for i in range(nv))
    ok_back &= sum(1 for i in range(nv) if rec[i][3][4] & 0x100) == nv // 2
check("the knob back on its side within the two blocks (2, 3, 4, 6 voices): every voice ends on low-pass, none left "
      "waiting or on the wrong side; exactly the voices whose wait was cancelled carry ON_PRIO (0x200)", ok_back)
rec = run(4, KN, 0.6, events={(4, 1): "retrigger", (4, 3): "silent"})
ok_rt = rec[1][3][4] == 1 | 0x100 and rec[1][4][3] == 0xA5A5A5A5 and rec[1][4][4] == 2 and rec[1][-1][4] == 2
ok_sil = rec[3][3][4] == 1 | 0x100 and rec[3][4][4] == 1 | 0x100 and rec[3][5][4] == 2 and rec[3][-1][4] == 2
check("a retrigger during the wait (the object re-initialised): the voice starts fresh on the new side, no flag left",
      ok_rt, [(x[3], x[4]) for x in rec[1]])
check("a silent block during the wait: untouched, the voice swaps in the next block it plays", ok_sil,
      [(x[3], x[4]) for x in rec[3]])
rec = run(5, [0.0] * 3 + [0.3] * 3, 0.6)
check("off -> on never waits: 5 voices turning on in one block all run high-pass there",
      all(rec[i][3][4] == 2 for i in range(5)), [rec[i][3][4] for i in range(5)])
ok_off, info_off = True, []
for nv in (2, 3, 5):
    for res in (0.3, 0.6):
        for side in (-0.3, 0.3):
            KO = [side] * 3 + [0.0] * 3
            rec = run(nv, KO, res)
            for i in range(nv):
                ref = solo(i, KO, res)
                same = all(rec[i][b][:2] == ref[b][:2] for b in range(len(KO)))
                off = rec[i][3][4] == 0
                ok_off &= same and off
                if not (same and off):
                    info_off.append((nv, res, side, i, hex(rec[i][3][4])))
check("on -> off never waits: 2, 3, 5 voices reaching Filter 0 in one block (low-pass and high-pass, clean and driven) "
      "all go off there and each voice's every block is its solo run's bit for bit", ok_off, info_off[:6])
# a knob that crosses on every block: the voice that is always the 2nd to ask must not stay on the wrong side. Run =
# blocks on the wrong side (fstate.on's side != the knob's) since the voice last changed side; at most 1.
rng_alt, worst_run, info_alt = random.Random(2627), {}, []
PATS = {"period 2": [0.3 if b % 2 else -0.3 for b in range(40)],
        "period 3": [0.3 if b % 3 == 2 else -0.3 for b in range(40)],
        "period 3b": [-0.3 if b % 3 == 2 else 0.3 for b in range(40)]}
kr = -0.3
PATS["random 50 %"] = [rng_alt.choice([0.3, -0.3]) for _ in range(60)]
PATS["random flips 20 %"] = [kr := (-kr if rng_alt.random() < 0.2 else kr) for _ in range(60)]
PATS["random with 0"] = [rng_alt.choice([0.3, -0.3, 0.3, -0.3, 0.0]) for _ in range(60)]
for name, KA in PATS.items():
    for nv in (2, 3, 4, 6):
        rec = run(nv, KA, 0.6)
        for i in range(nv):
            cur = longest = prev = 0                     # a fresh voice starts off
            for b, k in enumerate(KA):
                side = rec[i][b][4] & 0xFF
                want = 0 if k == 0.0 else 2 if k > 0 else 1
                if side != prev:                         # it changed side: a new count
                    cur = 0
                cur += side != want
                longest = max(longest, cur)
                prev = side
            worst_run[(name, nv)] = max(worst_run.get((name, nv), 0), longest)
check("a knob crossing on every block (period 2, 3, random flips, with 0; 2, 3, 4, 6 voices): no voice is on the wrong "
      "side two blocks without swapping in between (max wrong-side run 1)", all(w <= 1 for w in worst_run.values()),
      {k: w for k, w in worst_run.items() if w > 1})

# the exact on-word of every voice after every block against a model of the rule (side | ON_WAIT 0x100 | ON_PRIO 0x200):
# per block a count of the side swaps asked (voices in call order); a voice that swaps sides, was on (not off), is to
# be on, and carries neither flag asks: the 2nd, 4th, ... asker waits (side kept, | ON_WAIT), the others swap. A
# voice with ON_WAIT or ON_PRIO swaps at once WITHOUT taking a turn in the count. Every swap leaves the bare new side
# (no flag). Same side: ON_WAIT becomes ON_PRIO (the knob came back), ON_PRIO stays. A silent block leaves it; a
# retrigger starts it from off. 128-frame stereo blocks take run_x's swap, 64-frame and mono-duplicated blocks the
# general path: both are covered.


def on_model(nv, knobs, events):
    on, out = [0] * nv, [[] for _ in range(nv)]
    for b, k in enumerate(knobs):
        mode, asked = 0 if k == 0.0 else 2 if k > 0 else 1, 0
        for i in range(nv):
            ev = events.get((b, i))
            if ev == "retrigger":
                on[i] = 0
            if ev != "silent":
                w = on[i]
                side = w & 0xFF
                if mode == side:
                    w = side | 0x200 if w & 0x100 else w
                elif side and mode and not w & 0x300:
                    w = side | 0x100 if asked & 1 else mode
                    asked += 1
                else:
                    w = mode
                on[i] = w
            out[i].append(on[i])
    return out


rng_m, model_bad, info_m, cover = random.Random(2628), 0, [], {"prio swaps with later askers": 0,
                                                                "prio swaps on the general path": 0,
                                                                "prio cleared at once": 0, "waits": 0}
SHAPE = [(128, False), (64, False), (128, True)]
MPATS = [("back, cross twice", [-0.3] * 3 + [0.3] + [-0.3] * 2 + [0.3] * 2 + [-0.3] * 2 + [0.3] * 3, {}),
         ("back, cross twice (general path)", [-0.3] * 3 + [0.3] + [-0.3] * 2 + [0.3] * 2 + [-0.3] * 2 + [0.3] * 3,
          {b: SHAPE[1 + b % 2] for b in range(14)}),
         ("back, cross in the next block", [-0.3] * 3 + [0.3, -0.3, 0.3, 0.3, -0.3, -0.3], {})]
for t in range(18):
    kn, kv, sh = [], -0.3, {}
    for b in range(40):
        r = rng_m.random()
        kv = (-1 if kv > 0 else 1) * rng_m.uniform(0.05, 1.0) if r < 0.45 else 0.0 if r < 0.52 else \
            (kv if kv else -0.3) * rng_m.uniform(0.5, 1.0)
        kn.append(kv)
        if t % 3 and rng_m.random() < 0.35:
            sh[b] = SHAPE[1 + rng_m.randrange(2)]
    MPATS.append((f"random {t}", kn, sh))
for name, KM, sh in MPATS:
    for nv in (2, 3, 4, 5, 6) if not name.startswith("random") else (2 + int(name[7:]) % 5,):
        ev = {}
        if name.startswith("random"):
            ev = {(b, i): rng_m.choice(["silent", "retrigger"]) for b in range(len(KM)) for i in range(nv)
                  if rng_m.random() < 0.02}
        rec = run(nv, KM, 0.6, events=ev, shapes=sh)
        ref = on_model(nv, KM, ev)
        for b in range(len(KM)):
            got = [rec[i][b][4] for i in range(nv)]
            want = [ref[i][b] for i in range(nv)]
            if got != want:
                model_bad += 1
                if len(info_m) < 4:
                    info_m.append((name, nv, b, [hex(x) for x in got], [hex(x) for x in want]))
            prev = [ref[i][b - 1] if b else 0 for i in range(nv)]
            for i in range(nv):
                if prev[i] & 0x200 and (ref[i][b] & 0xFF) != (prev[i] & 0xFF) and (ref[i][b] & 0xFF) and \
                        (prev[i] & 0xFF) and (b, i) not in ev:
                    cover["prio cleared at once"] += ref[i][b] == (ref[i][b] & 0xFF)
                    cover["prio swaps on the general path"] += sh.get(b, (128, False)) != (128, False)
                    cover["prio swaps with later askers"] += any(
                        (ref[j][b] & 0xFF) != (prev[j] & 0xFF) and not prev[j] & 0x300 and (prev[j] & 0xFF) and
                        (ref[j][b] & 0xFF) for j in range(i + 1, nv))
            cover["waits"] += sum(1 for i in range(nv) if ref[i][b] & 0x100)
check(f"exact on-words (side | ON_WAIT | ON_PRIO) of every voice after every block = the rule's model: {len(MPATS)} "
      f"patterns (back and cross twice; 18 random knob walks through 0, 2-6 voices, 64-frame and mono-duplicated "
      f"blocks, silent blocks, retriggers); coverage {cover}",
      model_bad == 0 and all(v >= 3 for v in cover.values()), (model_bad, info_m))

# ---- 6. the CPU guard's view
guard_ok = True
fresh(VOICES[0]); fresh(VOICES[1])
values[PARAMS + 0x44] = 0.6
for b, k in enumerate(KN + [0.0, 0.0]):
    tick()
    values[PARAMS + 8] = k
    for i in (0, 1):
        e.call("filt_runs", VOICES[i])
        fr = e.uc.reg_read(UC_ARM_REG_R0)
        w = on_word(VOICES[i])
        runs = k != 0.0 or (w & 0xFF) != 0
        guard_ok &= (fr != 0) == runs and (not (w & 0x100) or fr == 2)
        fcall(VOICES[i], *sig(i, b))
# the knob at 0 or back on the old side in the block right after a 2-voice crossing (voice 1 waited there), then again:
# the charge must be exactly what filt_block does (2 a switch, 1 the same side, 0 off and was)
guard_ex, info_g = True, []
for KG in (KN[:4] + [0.0, 0.0, 0.3], KN[:4] + [-0.3, -0.3, 0.3, 0.3], KN[:4] + [-0.3, 0.0, -0.3, 0.3, 0.3],
           KN[:4] + [-0.3, 0.3, -0.3, 0.3, -0.3, 0.0]):
    fresh(VOICES[0]); fresh(VOICES[1])
    for b, k in enumerate(KG):
        tick()
        values[PARAMS + 8] = k
        for i in (0, 1):
            e.call("filt_runs", VOICES[i])
            fr = e.uc.reg_read(UC_ARM_REG_R0)
            w = on_word(VOICES[i]) & 0xFF
            mode = 0 if k == 0.0 else 2 if k > 0 else 1
            exp = 2 if mode != w else int(mode != 0)
            guard_ex &= fr == exp
            if fr != exp:
                info_g.append((KG, b, i, hex(on_word(VOICES[i])), fr, exp))
            fcall(VOICES[i], *sig(i, b))
check("filt_runs (the CPU guard's charge): non-zero exactly when the filter runs, 2 for a voice whose swap waited", guard_ok)
check("filt_runs after a 2-voice crossing, the knob at 0 or back on the old side in the next block: the exact charge "
      "(2 a switch, 1 the same side, 0 off)", guard_ex, info_g[:4])

# ---- 7. cost of the crossing block
costs = {}
for nv in (3, 4):
    rec = run(nv, KN, 0.6)
    new = max(sum(rec[i][b][2] for i in range(nv)) for b in (3, 4))
    base = max(sum(solo(i, KN, 0.6)[b][2] for i in range(nv)) for b in (3, 4))
    costs[nv] = (new, base)
print("     crossing cost, worst of the two blocks, instructions (new / base = all swaps in one block):",
      ", ".join(f"{n} voices {a:,} / {b:,} ({a / b:.2f})" for n, (a, b) in costs.items()))
check(f"cost: a 3-voice crossing's worst block <= 0.85 x the base's ({costs[3][0] / costs[3][1]:.2f}), a 4-voice "
      f"crossing's <= 0.78 x ({costs[4][0] / costs[4][1]:.2f})",
      costs[3][0] <= 0.85 * costs[3][1] and costs[4][0] <= 0.78 * costs[4][1], costs)

# ---- 5. without bank 2
called = []
e.stub(e.sym["b2_live"] & ~1, value=0)
e.stub(0x080762D8, lambda: called.append(e.arg(0)))     # stock's filter
xb0 = bytes(e.uc.mem_read(XB, 12))
rec = run(4, KN, 0.6)
check("bank 2 not live: 4 voices crossing hand every block to stock's filter, the crossing counter untouched",
      len(called) == 4 * len(KN) and bytes(e.uc.mem_read(XB, 12)) == xb0, (len(called), xb0.hex()))

print(f"\n{fails} failure(s)" if fails else "\nALL PASS")
sys.exit(1 if fails else 0)
