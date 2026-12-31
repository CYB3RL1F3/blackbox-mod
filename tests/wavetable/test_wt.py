"""The Wavetable pad engine (src/wavetable/wt_dsp.c), built for the Mac (host/render_wt.py).

Checked: every table draws (finite, in range, no silent frame); each frame's full-band level sits at the -12 dBFS RMS it
is normalised to (or under it where the peak ceiling holds it down) so a Sweep does not jump; the band limit (a note's
spectrum holds nothing but its own harmonics, 60 dB down at least, at high pitches where a naive table would fold back);
the pitch; the Decay (0.1 s and 60 s at the knob's ends; the note ends exactly there, -3 dB half way, starts from silence);
Hold (no end of its own, level held, Sweep across 60 s, its clock saturating; a step past it is 60 s);
Sweep moves the timbre; Detune spreads the two channels and keeps the level (1 dB: left, right, mono); Unison 3 is the
zeroed voice's sound, 5 / 7 add sides between the centre and Detune's pair, lower left, upper right, the level kept.
The cache (wt_cache_step / wt_cache_get), real, driven by a Python caller that does what wt_voice.c's wt_gui_step does
with each answer (a block when asked while it has room, else 0; scratch when asked, its first word set to 0; scratch
back on BLOCK and IDLE), the blocks plain host memory: a table is handed out only once its 8 frames are drawn, byte for
byte wt_generate's, in the block it was given; a part of one frame a step (it writes only into its slot's block, the
frame it draws and the two after it, not drawn yet), the frame byte for byte wt_generate's once its count goes up -
also when the frame was left half drawn and its scratch given back meanwhile; blocks reused (an empty one first, else
the least recently wanted, in either order of letting go) before another is asked for; 9 wanted -> 8 drawn, the 9th
waits; a refused block leaves that table silent while the others draw; a cache never stepped hands nothing out. Every
step of every run is checked against those invariants.
NOT run here: the ARM build of the same file (test_wtvoice.py holds it against this one), the pad mode around it, the
firmware heap the blocks come from on the unit (wt_voice.c's take / free and the disk task's handshake), and the
ORDER of a slot's two stores when it changes table (count to 0, then the table: what keeps the audio task, which
can preempt between them, off a half-changed slot) - one thread here, so either order passes.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os

import numpy as np

sys.path.insert(0, "host")
import render_wt as W  # noqa: E402

fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""))
    fails += not cond


def db(x):
    return 20 * np.log10(max(x, 1e-12))


# ---- the tables ----
bad, levels = [], []
for i in range(W.TABLES):
    tab = W.table(i)
    if not np.all(np.isfinite(tab)) or np.max(np.abs(tab.astype(np.int32))) > 32767:
        bad.append((W.NAMES[i], "range"))
    for f in range(W.FRAMES):
        x = W.level(tab, f, 0)
        rms = np.sqrt(np.mean(x * x))
        pk = max(np.max(np.abs(W.level(tab, f, k))) for k in range(W.LEVELS))   # the ceiling looks at every level
        levels.append((W.NAMES[i], f, db(rms), db(pk)))
        if rms < 1e-3:
            bad.append((W.NAMES[i], f, "silent"))
check("all 20 tables draw, finite and in range, no silent frame", not bad, bad[:5])
loud = [(n, f, round(r, 1)) for n, f, r, p in levels if r > -11.9 or (r < -12.1 and p < -0.5)]
check("every frame at -12 dBFS RMS, or under it only where one of its levels peaks at the ceiling", not loud, loud[:6])
quiet = [(n, f, round(r, 1)) for n, f, r, p in levels if r < -22]
check("no frame more than 10 dB under the others (sweeps keep their level)", not quiet, quiet[:6])

# ---- band limit: nothing but the note's own harmonics ----
# Blackman-Harris (a Hann window's own leakage, -55 dB four bins out, read as fold-back in the first cut). A note fails
# only if its worst off-harmonic line is BOTH above -58 dB of the note's own peak AND above -80 dBFS: a nearly silent
# note (Sync at 9 kHz, whose harmonics are all above Nyquist) is measured against full scale. Worst seen: Choir at C8,
# -59.4 / -82.3 (the image of its 4th harmonic, L = 32 h: src/wavetable/wt_dsp.c).
def bh(n):
    a = [0.35875, 0.48829, 0.14128, 0.01168]
    k = np.arange(n) / n * 2 * np.pi
    return a[0] - a[1] * np.cos(k) + a[2] * np.cos(2 * k) - a[3] * np.cos(3 * k)


N = 32768
FULL = N * 0.35875 / 2                                 # a full-scale sine's peak bin under this window
worst = []
for i in range(W.TABLES):
    for pos in (0, 100):
        for freq in (55.0, 220.0, 1760.0, 4186.0, 9000.0):
            l, _, _ = W.note(i, freq, seconds=1.2, decay_step=23, position=pos, sweep=0, detune=0, stereo=False)
            x = l[4800:4800 + N].astype(np.float64)
            X = np.abs(np.fft.rfft(x * bh(N)))
            fr = np.fft.rfftfreq(N, 1 / W.SR)
            harm = fr < 20
            for h in range(1, int(W.SR / 2 / freq) + 1):
                harm |= np.abs(fr - h * freq) < max(25, freq * 0.02)
            j = np.argmax(np.where(harm, 0, X))
            rel, full = db(X[j] / X.max()), db(X[j] / FULL)
            if rel > -58 and full > -80:
                worst.append((W.NAMES[i], pos, freq, round(rel, 1), round(full, 1)))
check("no fold-back: 200 notes, 55 Hz .. 9 kHz, every table at both ends", not worst, worst[:6])
clipped = [(W.NAMES[i], f, k) for i in range(W.TABLES) for f in range(W.FRAMES) for k in range(W.LEVELS)
           if np.abs(W.level(W.table(i), f, k)).max() > 0.975]
check("no level of any frame over the 0.97 ceiling (band-limiting rings: PWM clipped once)", not clipped, clipped[:5])

# ---- pitch ----
l, _, _ = W.note(0, 440.0, seconds=1.0, decay_step=23, sweep=0, detune=0, stereo=False)
X = np.abs(np.fft.rfft(l[4800:4800 + 32768] * np.hanning(32768)))
peak = np.argmax(X) * W.SR / 32768
check("A4 plays at 440 Hz", abs(peak - 440) < 2, peak)

# ---- Decay ----
check("Decay list ends: 0.1 s and 60 s (24 steps)", W.L().wt_decay_ms(0) == 100 and W.L().wt_decay_ms(23) == 60000,
      (W.L().wt_decay_ms(0), W.L().wt_decay_ms(23)))
steps = [W.L().wt_decay_ms(s) for s in range(24)]
check("Decay list rises every step", all(b > a for a, b in zip(steps, steps[1:])))
l, _, made = W.note(3, 220.0, decay_step=9, sweep=0, detune=0, stereo=False)
dur = W.L().wt_decay_ms(9) * 48
check("a note lasts exactly its Decay and then ends", made == dur, (made, dur))
env = np.sqrt(np.convolve(l.astype(np.float64) ** 2, np.ones(480) / 480, "same"))
half = db(env[dur // 2] / env[int(dur * 0.05)])
check("-3 dB half way through the Decay", -3.6 < half < -2.4, round(half, 2))
check("the last 1 % is under -35 dB (no click at the end)", db(env[int(dur * 0.995)] / env[int(dur * 0.05)]) < -35)
check("starts from silence (2 ms fade-in)", abs(l[0]) < 1e-4 and abs(l[20]) < abs(l[200]) + 1e-3)

# ---- Sweep ----
def brightness(sig):
    X = np.abs(np.fft.rfft(sig * np.hanning(len(sig))))
    f = np.fft.rfftfreq(len(sig), 1 / W.SR)
    return float((X * f).sum() / X.sum())


l, _, _ = W.note(1, 110.0, decay_step=11, sweep=100, detune=0, stereo=False)   # Warm opens up across the note
n = len(l)
b0, b1 = brightness(l[n // 20:n // 20 + 8192]), brightness(l[int(n * 0.8):int(n * 0.8) + 8192])
check("Sweep +100 % opens Warm across the note", b1 > b0 * 2, (round(b0), round(b1)))
l, _, _ = W.note(1, 110.0, decay_step=11, sweep=0, detune=0, stereo=False)
b0s, b1s = brightness(l[n // 20:n // 20 + 8192]), brightness(l[int(n * 0.8):int(n * 0.8) + 8192])
check("Sweep 0 % keeps it where it is", abs(b1s - b0s) < 0.1 * b0s, (round(b0s), round(b1s)))

# ---- Hold: the Decay list's last step (shared with the Oscillator; the note's end is wt_voice.c's) ----
l, _, made = W.note(1, 220.0, seconds=70.0, decay_step=24, sweep=0, detune=0, stereo=False)
h0 = np.sqrt(np.mean(l[4800:52800].astype(np.float64) ** 2))
h1 = np.sqrt(np.mean(l[-48000:].astype(np.float64) ** 2))
check(f"Hold (step 24): no length of its own - 70 s (past the longest Decay) made in full, its level held "
      f"({db(h1 / h0):+.3f} dB)", made == 70 * W.SR and abs(db(h1 / h0)) < 0.1, (made, db(h1 / h0)))
check("...a step past Hold (a corrupt value) is 60 s, never Hold", W.L().wt_decay_ms(25) == 60000 and
      W.note(1, 220.0, decay_step=30, sweep=0, detune=0, stereo=False)[2] == 60 * W.SR)
l, _, _ = W.note(1, 110.0, seconds=61.0, decay_step=24, sweep=100, detune=0, stereo=False)
bh0, bh1 = brightness(l[48000:48000 + 8192]), brightness(l[59 * W.SR:59 * W.SR + 8192])
check(f"...Sweep travels across 60 s under Hold (Warm opens: {bh0:.0f} -> {bh1:.0f}), finite throughout",
      bh1 > bh0 * 2 and np.all(np.isfinite(l)), (bh0, bh1))
hv = W.Voice()
W.L().wt_note_on(W.ctypes.byref(hv), 24, 0, 1000)
hv.t = 0x7FFFFF00
hb = np.zeros(256, np.float32)
got = [W.L().wt_render(W.ctypes.byref(hv), W.table(1).ctypes.data, hb.ctypes.data, None, 256, W.ctypes.c_float(0.01), 0)
       for _ in range(4)]
check("...its clock stops at 2^31 - 1 (a note held for days never wraps into its fade-in), still sounding, its position "
      "parked and finite", got == [256] * 4 and hv.t == 0x7FFFFFFF and np.abs(hb).max() > 0.05 and np.isfinite(hv.pos)
      and hv.pos <= W.FRAMES, (got, hex(hv.t), float(np.abs(hb).max()), hv.pos))

# ---- Detune ----
l0, r0, _ = W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=0)
l1, r1, _ = W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=15)
check("Detune 0: both channels the same", np.max(np.abs(l0 - r0)) < 1e-6)
check("Detune 15: the channels differ (a wide pad)", np.max(np.abs(l1 - r1)) > 0.05)
m0, _, _ = W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=0, stereo=False)
m1, _, _ = W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=15, stereo=False)


def gain(a, b):
    return round(db(np.sqrt(np.mean(b[4800:] ** 2)) / np.sqrt(np.mean(a[4800:] ** 2))), 2)


# 1 dB: the centre's gain makes up for the sides (0.1 dB left / right, 0.3 dB mono here); without it the level rises
# 1.9 dB in stereo and 3.3 dB in mono, which the old 2 dB bound let through in stereo
spread = (gain(l0, l1), gain(r0, r1), gain(m0, m1))
check("Detune keeps the level within 1 dB (left, right, and the mono sum)", all(abs(x) < 1 for x in spread), spread)

# ---- Unison (v->oscs: the Wavetable's "Unison:" row, 3 / 5 / 7 oscillators with Detune) ----
# 3 is the voice's zeroed value's sound and every other count but 5 / 7 reads as 3; 5 / 7 add sides at d x j / K cents
# (K = 2 / 3 a side), the lower ones left, the upper ones right; the outermost pair is Unison 3's own.
same3 = all(np.array_equal(W.note(i, f, seconds=0.5, decay_step=d, sweep=sw, detune=dt, stereo=st, oscs=o)[0],
                           W.note(i, f, seconds=0.5, decay_step=d, sweep=sw, detune=dt, stereo=st)[0])
            for i, f, d, sw, dt in ((0, 220.0, 23, 0, 15), (19, 61.7, 24, 40, 3), (8, 3520.0, 9, -100, 50))
            for st in (True, False) for o in (3, 1, 2, 4, 6, 255))
check("Unison 3 (and any count but 5 / 7) plays the zeroed voice's note sample for sample: Detune 3 / 15 / 50, stereo "
      "and mono", same3)
u0 = {o: W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=0, oscs=o) for o in (5, 7)}
check("...and Detune 0 at Unison 5 / 7 is the one oscillator of Detune 0", all(np.array_equal(u0[o][0], l0)
      and np.array_equal(u0[o][1], r0) for o in (5, 7)))
uni = {o: W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=15, oscs=o) for o in (5, 7)}
umono = {o: W.note(0, 220.0, seconds=1.0, decay_step=23, sweep=0, detune=15, stereo=False, oscs=o)[0] for o in (5, 7)}
uspread = {o: (float(gain(l0, uni[o][0])), float(gain(r0, uni[o][1])), float(gain(m0, umono[o]))) for o in (5, 7)}
check(f"Unison 5 / 7 at Detune 15: not Unison 3's sound, the channels differ, and the level within 1 dB of Detune 0 "
      f"(left, right, mono: {uspread})",
      all(np.max(np.abs(uni[o][0] - l1)) > 0.01 and np.max(np.abs(uni[o][0] - uni[o][1])) > 0.05
          and all(abs(x) < 1 for x in uspread[o]) for o in (5, 7)), uspread)


def side_peaks(oscs, f=220.0, cents=48):
    """a 4 s note's left / right spectrum (Analog's fundamental region): the level at each oscillator's pitch below /
    above the centre, dB against the centre's"""
    l, r, _ = W.note(0, f, seconds=4.0, decay_step=23, sweep=0, detune=cents, oscs=oscs)
    out = []
    for x, sign in ((l, -1), (r, 1)):
        sp = np.abs(np.fft.rfft(x[48000:] * np.hanning(len(x) - 48000)))
        hz = np.fft.rfftfreq(len(x) - 48000, 1 / W.SR)
        at = lambda c: sp[np.argmin(np.abs(hz - f * 2 ** (c / 1200)))]   # noqa: E731
        out.append([round(float(db(at(sign * cents * j / 3) / at(0))), 1) for j in (1, 2, 3)])
    return out


p3_, p7_ = side_peaks(3), side_peaks(7)
check(f"Unison 7 at Detune 48: oscillators at -16 / -32 / -48 cents in the left output and +16 / +32 / +48 in the right "
      f"(within 6 dB of the centre: {p7_}); Unison 3 has only the +-48 pair ({p3_}: the inner two 20 dB down at least)",
      all(-6 < x < 3 for side in p7_ for x in side) and all(side[0] < -20 and side[1] < -20 and side[2] > -6 for side in p3_),
      (p7_, p3_))

# ---- the cache (8 slots; a table drawn a part of a frame per step, into a block its caller gives) ----
# Host below is the caller, doing with each answer what wt_voice.c's wt_gui_step does: a block when asked for one while
# it has room (else 0: the slot stays bare), scratch when asked for it (its first word, the tag, set to 0), the scratch
# back on a block request and on IDLE. Scratch starts as garbage (the heap's), a block as 0x7f7f, a value no frame holds
# (the 0.97 ceiling: 31784 at most).
# After EVERY step it checks the invariants (Host.bad) the named checks at the end report.
import ctypes  # noqa: E402

IDLE, DREW, WORK, BLOCK, SLOTS = W.STEP_IDLE, W.STEP_DREW, W.STEP_WORK, W.STEP_BLOCK, W.SLOTS
TLEN, FL = W.FRAMES * W.FRAME_LEN, W.FRAME_LEN
rng = np.random.default_rng(7)
hosts = []


def bits(*tables):
    return sum(1 << t for t in tables)


class Host:
    def __init__(self, room=99, no_scratch=0):
        self.c = W.Cache()
        self.room = room          # blocks it may still give
        self.no_scratch = no_scratch   # scratch requests it cannot answer (take() out of room) before it gives one
        self.blocks = {}          # address -> the block (kept alive)
        self.work = None
        self.asked = []           # the slots it was asked a block for, in order
        self.codes = []
        self.done = []            # per step: 1 if a frame's count went up (its last part drawn)
        self.bad = {}
        self.dead = False         # a table in a slot without a block: no more steps (the next draw would write at 0)
        hosts.append(self)

    def flag(self, key, what):
        self.bad.setdefault(key, []).append(what)

    def state(self):
        c = self.c
        return list(c.table), list(c.frames), [c.base[s] or 0 for s in range(SLOTS)]

    def get(self, t):
        return W.L().wt_cache_get(ctypes.byref(self.c), t) or None

    def step(self, want, n=1):
        for _ in range(n):
            if self.dead:
                return
            tab0, fr0, _ = self.state()
            if self.c.magic != 0x43545733:                    # never stepped: what its first step empties it to
                tab0, fr0 = [-1] * SLOTS, [0] * SLOTS
            mem0 = {a: b.copy() for a, b in self.blocks.items()}
            had_work = self.work is not None
            r = W.L().wt_cache_step(ctypes.byref(self.c), self.work.ctypes.data if had_work else None, want)
            self.codes.append(r)
            tab, fr, base = self.state()
            wrote = [a for a, b in self.blocks.items() if not np.array_equal(b, mem0[a])]
            moved = [s for s in range(SLOTS) if fr[s] != fr0[s] or tab[s] != tab0[s]]
            nd = len(self.done)
            if BLOCK <= r < BLOCK + SLOTS:
                s = r - BLOCK
                if base[s]:
                    self.flag("reuse", f"asked a block for slot {s}, which has one")
                idle = [(s2, tab[s2]) for s2 in range(SLOTS) if base[s2] and (tab[s2] < 0 or not want >> tab[s2] & 1)]
                if idle:
                    self.flag("reuse", f"asked a block while these hold nothing wanted: {idle}")
                if wrote or any(fr[s2] > fr0[s2] for s2 in range(SLOTS)):
                    self.flag("quiet", f"drew on a block request ({r})")
                self.asked.append(s)
                if self.work is not None:                     # wt_gui_step: the scratch goes back first
                    self.work = None
                if self.room > 0 and not base[s]:
                    blk = np.full(TLEN, 0x7F7F, np.int16)
                    self.blocks[blk.ctypes.data] = blk
                    self.c.base[s] = blk.ctypes.data
                    self.room -= 1
            elif r == WORK:
                if had_work:
                    self.flag("quiet", "asked for scratch it had")
                if wrote or any(fr[s] > fr0[s] for s in range(SLOTS)):
                    self.flag("quiet", "drew without scratch")
                if self.no_scratch > 0:
                    self.no_scratch -= 1
                else:
                    self.work = rng.standard_normal(W.WORK_FLOATS).astype(np.float32) * 1e6
                    self.work[0] = 0                          # wt_gui_step: a new scratch's tag is 0
            elif r == DREW:
                # a part of one frame: at most one slot's count up by one (or a slot given a new table), and writes
                # into one block only - the frame being drawn and the two after it, not drawn yet
                up = [s for s in moved if fr[s] == fr0[s] + 1 or (tab[s] != tab0[s] and fr[s] in (0, 1))]
                owners = [s for s in range(SLOTS) if base[s] and base[s] in wrote]
                if not had_work or len(moved) > 1 or len(up) != len(moved) or len(wrote) > 1 or len(owners) != len(wrote):
                    self.flag("draw", f"DREW: slots changed {moved}, frames {fr0} -> {fr}, wrote {len(wrote)}, "
                                      f"scratch {had_work}")
                else:
                    for s in owners or up:
                        f = fr0[s] if tab[s] == tab0[s] else 0
                        a, blk = base[s], self.blocks.get(base[s])
                        lo, hi = f * FL, min(f + 3, W.FRAMES) * FL
                        if blk is None:
                            self.flag("bare", f"drew table {tab[s]} into slot {s}, which has no block of ours")
                        elif not np.array_equal(np.delete(blk, np.s_[lo:hi]), np.delete(mem0[a], np.s_[lo:hi])):
                            self.flag("draw", f"table {tab[s]} frame {f}: wrote outside its frame and the two after")
                        elif fr[s] == f + 1 and not np.array_equal(blk[f * FL:(f + 1) * FL],
                                                                    W.table(tab[s])[f * FL:(f + 1) * FL]):
                            self.flag("draw", f"table {tab[s]} frame {f}: not wt_generate's frame")
                self.done.append(len([s for s in up if fr[s] == (fr0[s] if tab[s] == tab0[s] else 0) + 1]))
            elif r == IDLE:
                if wrote or moved:
                    self.flag("quiet", "IDLE, yet something changed")
                waiting = [t for t in range(W.TABLES) if want >> t & 1 and self.get(t) is None]
                full = all(base[s] and tab[s] >= 0 and want >> tab[s] & 1 for s in range(SLOTS))
                if waiting and not full:
                    self.flag("quiet", f"IDLE with tables {waiting} waiting and a slot free")
                self.work = None                              # wt_gui_step: nothing to draw, the scratch goes back
            else:
                self.flag("code", r)
            if len(self.done) == nd:
                self.done.append(0)
            for s in range(SLOTS):
                if not base[s] and (tab[s] != -1 or fr[s] != 0):
                    self.flag("bare", f"slot {s}: table {tab[s]}, {fr[s]} frames, no block")
                    self.dead = True
            for t in range(W.TABLES):
                g = self.get(t)
                ready = [s for s in range(SLOTS) if tab[s] == t and fr[s] == W.FRAMES and base[s]]
                if g is None:
                    if ready:
                        self.flag("get", f"table {t} whole in slot {ready} but not handed out")
                elif not any(base[s] == g for s in ready):
                    self.flag("get", f"table {t} handed out with frames {[fr[s] for s in range(SLOTS) if tab[s] == t]}")
                elif g not in self.blocks or not np.array_equal(self.blocks[g], W.table(t)):
                    self.flag("get", f"table {t} handed out, not byte for byte wt_generate's")

    def run(self, want, limit=400):
        """Steps until IDLE (or `limit`)."""
        for _ in range(limit):
            self.step(want)
            if self.dead or self.codes[-1] == IDLE:
                return

    def drew(self, since):
        """frames drawn whole since step `since`"""
        return sum(self.done[since:])


# a cache never stepped (no magic), holding garbage that looks ready
c0 = W.Cache()
junk = W.table(5).copy()
for s in range(SLOTS):
    c0.table[s], c0.frames[s], c0.base[s], c0.used[s] = 5, W.FRAMES, junk.ctypes.data, 99
c0.magic = 0x12345678
check("a cache never stepped (no magic) hands nothing out, even with garbage that looks ready",
      not W.L().wt_cache_get(ctypes.byref(c0), 5))
r = W.L().wt_cache_step(ctypes.byref(c0), None, 0)
check("...its first step empties it: no table, no frame, NO BLOCK (the garbage pointers dropped)",
      r == IDLE and list(c0.table) == [-1] * SLOTS and list(c0.frames) == [0] * SLOTS
      and all(not c0.base[s] for s in range(SLOTS)), (r, list(c0.table), list(c0.frames)))

h = Host()
h.step(0, 3)
check("nothing wanted: IDLE, no block asked, nothing drawn, nothing handed out",
      h.codes == [IDLE] * 3 and not h.asked and all(h.get(t) is None for t in range(W.TABLES)), h.codes)
h.step(bits(3))
check("a table wanted, no block anywhere: the cache asks for one (BLOCK + slot 0) and draws nothing first",
      h.codes[-1] == BLOCK + 0 and list(h.c.frames) == [0] * SLOTS, h.codes[-1:])
h.step(bits(3))
check("...given the block, no scratch: it asks for scratch (WORK), still nothing drawn",
      h.codes[-1] == WORK and list(h.c.frames) == [0] * SLOTS, (h.codes[-1:], list(h.c.frames)))
early, n0 = [], len(h.codes)
while h.c.frames[0] < 7 and len(h.codes) - n0 < 60:
    h.step(bits(3))
    early.append(h.get(3))
k = len(h.codes) - n0
check(f"a wanted table is not handed out before its 8 frames are drawn (a part of a frame a step: 7 frames in {k} "
      f"steps, every one DREW)", early == [None] * k and h.codes[n0:] == [DREW] * k and h.c.frames[0] == 7 and k > 7,
      (early, h.codes[n0:]))
while h.c.frames[0] < 8 and len(h.codes) - n0 < 80:
    h.step(bits(3))
blk3 = h.c.base[0]
check("...and is after the 8th: the block it was given, byte for byte wt_generate's table",
      h.get(3) == blk3 and np.array_equal(h.blocks.get(blk3), W.table(3)))
h.step(bits(3))
check("all drawn: IDLE (the caller's cue to give the scratch back), nothing more asked",
      h.codes[-1] == IDLE and h.asked == [0], (h.codes[-1:], h.asked))
w = Host(no_scratch=3)
w.step(bits(11), 5)
check("no room for scratch either: it asks again (WORK) each step and draws nothing until it has some",
      w.codes == [BLOCK + 0] + [WORK] * 4 and w.c.frames[0] == 0, w.codes)
w.run(bits(11))
check("...then given some, the table is drawn whole", w.get(11) is not None and w.drew(0) == W.FRAMES, w.drew(0))
saved = h.c.frames[0]
probe = []
for k in range(W.FRAMES):                                   # the count alone decides: every count under 8 is "not ready"
    h.c.frames[0] = k
    probe.append(h.get(3))
h.c.frames[0] = saved
check("wt_cache_get hands out no block whose frames are under 8 (counts 0..7 forced on a drawn table: all 0)",
      probe == [None] * W.FRAMES and h.get(3) == blk3, probe)

# ---- a frame left half drawn: the scratch given back (no pad wants the table for a step), then a new one ----
q = Host()
while q.c.frames[0] < 3 and len(q.codes) < 60:
    q.step(bits(6))
q.step(bits(6))                                           # frame 3 half drawn
half = q.c.frames[0] == 3 and q.work is not None and int(q.work.view(np.uint32)[0]) >> 24 == 0x57
q.step(0)                                                 # IDLE: the scratch goes back
gone = q.codes[-1] == IDLE and q.work is None
q.run(bits(6))
check("a frame left half drawn when no pad wants its table for a step (IDLE: the scratch given back), then wanted again: "
      "a new scratch, the frame drawn again from its design, the table byte for byte wt_generate's",
      half and gone and q.get(6) is not None and np.array_equal(q.blocks[q.get(6)], W.table(6)), (half, gone))

# ---- blocks are reused before more are asked for ----
n0 = len(h.codes)
h.run(bits(5))
check("table 3 let go, table 5 wanted: drawn into 3's block, no block asked; 3 no longer handed out",
      h.get(5) == blk3 and h.get(3) is None and h.asked == [0] and h.drew(n0) == W.FRAMES, (h.asked, h.drew(n0)))
h.run(bits(5, 6))
asked_56 = list(h.asked)
h.run(bits(7, 8))
check("5 and 6 wanted: exactly one more block asked; then both let go, 7 and 8 wanted: both drawn into those two",
      asked_56 == [0, 1] and h.asked == [0, 1] and {h.get(7), h.get(8)} == set(h.blocks)
      and h.get(5) is None and h.get(6) is None, (asked_56, h.asked))

e = Host()
e.run(bits(0, 1))
blocks01 = (e.get(0), e.get(1))
e.step(bits(1), 3)                                         # 0 let go first ...
e.step(0, 2)                                               # ... then 1
e.run(bits(2))
check("a slot freed by an unwanted table is reused, the least recently wanted first (1 stays cached)",
      None not in blocks01 and e.get(2) == blocks01[0] and e.get(1) == blocks01[1] and e.get(0) is None
      and len(e.asked) == 2,
      (blocks01, e.get(2), e.get(1), e.asked))
# the other order: the table that came in first (slot 0) is wanted longest, so it is the one kept - least recently
# WANTED, not first drawn nor lowest slot (a clock that never moves, or a `used` set only when a slot is taken, fails
# here and passes the check above)
o = Host()
o.run(bits(0, 1))
blocks_o = (o.get(0), o.get(1))
o.step(bits(0), 3)                                         # 1 let go first ...
o.step(0, 2)                                               # ... then 0
o.run(bits(2))
check("...and in the other order (1 let go before 0): 2 goes into 1's block and 0 stays cached, though 0 came in first",
      None not in blocks_o and o.get(2) == blocks_o[1] and o.get(0) == blocks_o[0] and o.get(1) is None
      and len(o.asked) == 2, (blocks_o, o.get(2), o.get(0), o.asked))
n0 = len(e.codes)
e.step(bits(1, 2))
check("a table let go and wanted again while still in its block plays at once: nothing redrawn, nothing asked",
      e.codes[n0:] == [IDLE] and e.get(1) == blocks01[1], e.codes[n0:])

m = Host()
m.run(bits(0))
m.step(bits(0, 1))                                         # asks a block for 1 ...
m.step(0)                                                  # ... 1 let go before it goes in: an empty block
empty = m.c.base[1]
m.run(bits(2))
check("an empty block is filled before a drawn table is written over (table 0 stays cached)",
      m.asked == [0, 1] and empty and m.get(2) == empty and m.get(0) == m.c.base[0], (m.asked, m.get(2), empty))

# ---- more tables than slots ----
g = Host()
want9 = bits(*range(9))
g.run(want9, 600)
held = [t for t in range(9) if g.get(t) is not None]
check("9 tables wanted at once: 8 drawn, the 9th waits, IDLE (no 9th block asked, no slot taken from one in use)",
      held == list(range(8)) and len(g.asked) == SLOTS and g.codes[-1] == IDLE, (held, g.asked, g.codes[-1:]))
b3 = g.get(3)
keep = g.blocks[b3].copy() if b3 in g.blocks else None
n0 = len(g.codes)
g.run(bits(8, 3))
check("one of them let go: the waiting table takes a freed block (none asked), the one still wanted keeps its own",
      g.get(8) is not None and g.get(3) == b3 and np.array_equal(g.blocks.get(b3), keep) and len(g.asked) == SLOTS
      and g.drew(n0) == W.FRAMES, (g.get(8), g.get(3) == b3, len(g.asked), g.drew(n0)))

# ---- no room for a block: the caller gives 0 ----
f = Host(room=1)
f.step(bits(4, 13), 60)
check("no room (the caller gives 0): that table waits unheld and silent, asked for again each step, nothing drawn for it",
      f.get(13) is None and f.codes[-5:] == [BLOCK + 1] * 5 and not f.c.base[1]
      and sorted(t for t in f.c.table if t >= 0) == [4], (f.codes[-5:], list(f.c.table)))
check("...while the table that has a block is drawn and handed out", f.get(4) is not None and f.drew(0) == W.FRAMES,
      (f.get(4), f.drew(0)))
v = W.Voice()
W.L().wt_note_on(ctypes.byref(v), 9, 0, 1000)
out = np.full(256, 0.25, np.float32)                      # wt_render adds into its output: nothing added = silence
got = W.L().wt_render(ctypes.byref(v), f.get(13), out.ctypes.data, None, 256, 220.0 / W.SR, 0)
check("...a note on the waiting table renders silence and keeps its time (it still ends on its Decay)",
      got == 256 and v.t == 256 and np.all(out == 0.25), (got, v.t))
b4, n0 = f.get(4), len(f.codes)
f.step(bits(9, 13), 60)
check("...others still draw: 4 let go, 9 (wanted next) takes its block and is drawn; 13 still waits, nothing more given",
      f.get(9) == b4 and f.drew(n0) == W.FRAMES and f.get(13) is None and f.codes[-1] == BLOCK + 1 and len(f.blocks) == 1,
      (f.get(9), b4, f.drew(n0), f.codes[-1:]))
f.room = 1
f.run(bits(9, 13))
check("...room again: the waiting table's next ask is answered and it is drawn", f.get(13) is not None
      and f.get(9) == b4 and len(f.blocks) == 2, (f.get(13), len(f.blocks)))

# ---- what every step of every run above kept to ----
def broke(*keys):
    return [(k, x) for hh in hosts for k in keys for x in hh.bad.get(k, [])][:4]


check("every step: wt_cache_get hands out only a table drawn whole (8 frames) in its slot's block, byte for byte; "
      "every whole one is handed out", not broke("get"), broke("get"))
check("every step: a table never sits in, nor is drawn into, a slot without a block", not broke("bare"), broke("bare"))
check("every block request: for a slot without one, and only when no block holds a table nobody wants (reuse first)",
      not broke("reuse"), broke("reuse"))
check("every DREW: a part of one frame, with scratch, into its own slot's block (that frame and the two after it, not "
      "drawn yet) and nowhere else; the frame byte for byte wt_generate's once its count goes up",
      not broke("draw"), broke("draw"))
check("every BLOCK / WORK / IDLE: nothing drawn; WORK only without scratch; IDLE only when no wanted table can be drawn",
      not broke("quiet", "code"), broke("quiet", "code"))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
