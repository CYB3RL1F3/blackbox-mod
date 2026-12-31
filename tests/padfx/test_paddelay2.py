"""A pad's own filter and delay: the delays' memory (pdmem.c) and what lets go of it (padfx_dsp.c), in pdrig.py's
module rig, the memory full of noise.

Checked:
 - taking it: the second Repeater gets the first one's lines, and the first its own back when it is the idle one; both in use, or
   both on the same lines already: no pool, nothing written, the pad's sound goes on, f->full says so;
 - 16 pads, 1,300 blocks of random switches, times, gaps and silences: chunks held + free = all of them after every fifth block, none
   held by a pad with nothing on, all back at the end;
 - full: 14 pads that never stop at 8 bars; the two tails (Send 0) give way without a step, the longest silent first; the new sound left
   out fades; the page's bit (f->full) comes with it and goes a second after the last loss, also on a pad that has gone silent;
   pads whose tail has rung out don't hold up the one that gives way;
 - f->drop (another task's: a project load, a pad cleared or replaced): the repeats fade over one block, the chunks come back, the
   filter of the loop doesn't ring on; at once on a pad that isn't rendered; Send up: the next sound starts a new line;
 - the rest after 60 s without a new sound: 15 repeats at any time; a new sound while it fades comes up without a step;
 - a pad not rendered for a block starts clean: nothing of the old line."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from pdrig import *

rng = np.random.default_rng(4)
HALF, B8 = T["1/2"], T["8 bar"]
Z = np.zeros(N, np.float32)
noise = lambda a=.3: (a * rng.standard_normal(N)).astype(np.float32)
sine = lambda b, a=.4, hz=110: (a * np.sin(2 * np.pi * hz * np.arange(b * N, b * N + N) / FS)).astype(np.float32)
steps = lambda y: np.abs(np.diff(y))

# ---- 1. taking it ------------------------------------------------------------------------------------------------------
LINES = (0x3C, 0x40, 0x4C, 0x50)
for busy in (0, 1, 2, 3):
    m = Mod()
    rep = lambda k: [m._w(m.RACK + 0xD8 * k + o) for o in LINES]
    was = rep(0), rep(1)
    m.uc.mem_write(m.RACK + 0x638, bytes([busy & 1, busy >> 1]))
    idle = 0 if busy == 2 else 1
    other = bytes(m.uc.mem_read(was[idle ^ 1][0], 3840000))
    m.set(3, send=1.0, sync=1)
    y = [m.block(3, noise(), noise()) for _ in range(40)]
    if busy == 3:
        check("both Repeaters in use: no pool, their lines as they were, the pad's sound goes on, DELAY FULL says it",
              not m.pool and (rep(0), rep(1)) == was and m.full == 1 << 3 and m.line(3)[0] == 0)
        m.uc.mem_write(m.RACK + 0x638, b"\1\0")
        m.block(3, noise(), noise())
        check("   the block after one of them is over: the pool", m.pool == was[1][0] and m.line(3)[0] == 1)
        m.block(3, noise(), noise())
        check("   and DELAY FULL is gone", m.full == 0)
    else:
        check(f"Repeater {'1' if busy == 1 else '2' if busy == 2 else 'none'} in use: the pool is the idle one's 3,840,000 B, which gets the other's lines, untouched",
              m.pool == was[idle][0] and rep(0) == rep(1) == was[idle ^ 1] and bytes(m.uc.mem_read(was[idle ^ 1][0], 3840000)) == other)
m = Mod()
for o in LINES:
    m.e.w32(m.RACK + 0xD8 + o, m._w(m.RACK + o))
m.set(3, send=1.0)
b4 = bytes(m.uc.mem_read(0xC0800000, 3840000))
for _ in range(5):
    m.block(3, noise(), noise())
check("both already on the same lines (the pool's address lost): no pool, not a byte of them written", not m.pool and bytes(m.uc.mem_read(0xC0800000, 3840000)) == b4)

# ---- 2. sixteen pads, everything random --------------------------------------------------------------------------------
m, sounds, bad, most, big = Mod(), [True] * 16, [], 0, 0.0
for b in range(1300):
    for q in range(16):
        r = rng.random(8)
        kw = {}
        if r[0] < .02: kw["send"] = float(rng.random() < .6) * float(rng.random())
        if r[1] < .02: kw["filt"] = int(rng.integers(3))
        if r[2] < .01: kw["sync"] = int(rng.integers(17))
        if r[3] < .02: kw["mode"] = int(rng.integers(4))
        if r[4] < .03: kw["ping"] = int(rng.integers(2))
        if r[7] < .03: kw.update(free=int(rng.integers(2)), time=float(rng.choice([0, 535, 535 * rng.random()])))
        if r[5] < .05: kw.update(cut=float(rng.random()), res=float(rng.random()), fb=float(rng.random()))
        if r[6] < .02: sounds[q] = rng.random() < .6
        if kw: m.set(q, **kw)
    if rng.random() < .01:
        m.bpm = float(rng.choice([60, 90, 120, 174]))
    if rng.random() < .01:
        m.drop(int(rng.integers(65536)))
    m.tick()
    for q in range(16):
        if sounds[q] or m.live(q):
            a, c = (noise(), noise()) if sounds[q] else (Z, Z)
            y = m.run(q, a, c if q % 3 else None)
            big = max(big, float(np.abs(y).max()))
            if not np.isfinite(y).all():
                bad.append((b, q, "not finite"))
    if b % 5 == 0 and m.pool:
        held = [m.line(q)[0] for q in range(16)]
        most = max(most, sum(held))
        if m.pd("nfree") + sum(held) != CHUNKS:
            bad.append((b, m.pd("nfree"), held))
        bad += [(b, q, "held by a pad with nothing on") for q in range(16) if held[q] and not m.v[q]["send"] and not sounds[q] and not m.st(q, "live")]
check("16 pads, 1,300 blocks of random switches: every chunk is a pad's or free", not bad and big < 60, bad[:3] or f"up to {most} of {CHUNKS} held")
for q in range(16):
    m.set(q, filt=OFF, send=0.0)
m.drop(0xAAAA)
for b in range(24000):
    m.tick()
    k = [q for q in range(16) if m.live(q)]
    for q in k:
        m.run(q, Z, Z)
    if not k:
        break
m.tick()
m.tick()
check("then nothing on: they ring out, all chunks back, no mark left", m.pd("nfree") == CHUNKS and not m.have and not m.full and all(m.marks(q) == b"\0\0\0\0" for q in range(16)), f"{b} blocks")

# ---- 3. full -----------------------------------------------------------------------------------------------------------
m = Mod()
for q in range(14):
    m.set(q, send=1.0, sync=B8, fb=.5)
for q in (14, 15):
    m.set(q, send=1.0, sync=HALF, fb=1.0)
out, first, told, order = {14: [], 15: [], 0: []}, None, [], []
ENDS = {14: 60, 15: 75}                                                         # (125 blocks of time: their chunks all stay)
soft = lambda b, e: 1 - np.clip((np.arange(b * N, b * N + N) - (e - 2) * N) / (2 * N), 0, 1).astype(np.float32)
for b in range(640):
    for q in ENDS:
        if b == ENDS[q]:
            m.set(q, send=0.0)
    m.tick()
    for q in range(16):
        ends = ENDS.get(q, 1 << 30)
        if b >= ends and not m.live(q):
            if q not in order:
                order.append(q)
            continue
        y = m.run(q, sine(b) * soft(b, ends) if b < ends else Z)
        if q in out:
            out[q].append(y[0])
    if first is None and m.full:
        first = b
    told.append(m.full)
own = .4 * 2 * np.pi * 110 / FS
for q, ends in ENDS.items():
    y = np.concatenate(out[q]).astype(float)
    check(f"full: pad {q + 1}'s tail gives way, faded", 375 < len(out[q]) - ends < 600 and np.abs(out[q][-1][-1]) < .02 and steps(y[(ends + 1) * N:]).max() < 6 * own,
          f"after {len(out[q])} blocks, its last block ends at {np.abs(out[q][-1][-1]):.4f}, largest step {steps(y[(ends + 1) * N:]).max() / own:.1f} x the sine's")
check("   the one without a new sound for longest went first", order == [14, 15], order)
check("   then the new sound is left out, which the page is told: 14 pads", first is not None and first >= len(out[15]) and told[-1] == 0x3FFF, f"from block {first}, {told[-1]:#06x}")
check("   the direct sound goes on without a step", steps(np.concatenate(out[0]).astype(float)).max() < 1.01 * own)
n = 0
while m.full and n < 1000:                                                      # all silent now, not one of them rendered
    m.tick()
    for q in range(14):
        if m.live(q):
            m.run(q, Z)
    n += 1
check("   DELAY FULL goes a second after the last loss, though nothing plays", 374 <= n <= 376, f"{n} blocks")

m = Mod()                                                                       # tails that have rung out, in front of the queue
for q in range(16):
    m.set(q, send=1.0, sync=0, fb=0.0)
m.tick()
for q in range(6):
    m.run(q, noise())
for q in range(6):
    m.set(q, send=0.0)
for b in range(40):
    m.tick()
    for q in range(6):
        if m.live(q):
            m.run(q, Z)
rung = [m.line(q)[0] for q in range(6)]
bits = m.pd("tails")
m.uc.mem_write(m.pool + O["tails"], struct.pack("<H", 0x3F | 1 << 6))
for q in range(6):
    m.e.w32(m.pool + O["line"] + q * O["line_bytes"] + O["idle"], 9000)
m.set(6, sync=HALF, fb=1.0).set(7, sync=B8, fb=.5)
for b in range(60):
    m.tick()
    m.run(6, noise(.2))
m.set(6, send=0.0)
m.e.w32(m.pool + O["line"] + 6 * O["line_bytes"] + O["idle"], 400)
free = m.pd("nfree")
m.uc.mem_write(m.pool + O["nfree"], struct.pack("<H", 36))                      # (as if the others held the rest)
lost = 0
for b in range(80):
    m.tick()
    m.run(7, noise(.2))
    if m.live(6):
        m.run(6, Z)
    lost += m.full >> 7 & 1
check("six pads whose tails have ended (chunks back) are passed over at once: the seventh gives way, no new sound is lost", rung == [0] * 6 and not lost and m.line(6)[0] == 0,
      f"{lost} blocks lost, pad 7 holds {m.line(6)[0]}")

# ---- 4. drop -----------------------------------------------------------------------------------------------------------
for filt, ping, one in ((OFF, 0, 0), (DELAY, 1, 0), (DELAY, 0, 1), (OFF, 1, 1)):
    m = Mod()
    m.set(5, send=1.0, sync=1, fb=1.0, filt=filt, ping=ping, mode=BP if filt else LP, res=.6, cut=.25)
    for b in range(150):
        y = m.block(5, sine(b), None if one else sine(b, hz=165))
    m.set(5, send=0.0)
    for b in range(3):
        y = m.block(5, Z, None if one else Z)
    loud, held = float(np.abs(y).max()), m.line(5)[0]
    m.drop(1 << 5)
    f = m.block(5, Z, None if one else Z)
    a = m.block(5, Z, None if one else Z)
    check(f"drop while it rings (Filter {('Off', 'On', 'Delay')[filt]}, Ping-Pong {ping}, {'one channel' if one else 'stereo'}): faded over one block, then nothing",
          loud > .1 and held and np.abs(f[:, :8]).max() > .02 and np.abs(f[:, -1]).max() < .02 * loud and steps(f.astype(float)).max() < .1 and not a.any() and m.pd("nfree") == CHUNKS,
          f"from {loud:.2f}: starts {np.abs(f[:, :8]).max():.3f}, ends {np.abs(f[:, -1]).max():.4f}")
    m.tick()
    check("   its marks are off a block later, the request taken", not m.have and m._h(m.PF + O["drop"]) == 0)
m = Mod()
m.set(5, send=1.0, sync=1, fb=.9)
for b in range(40):
    m.block(5, sine(b), sine(b))
m.drop(1 << 5)
m.tick()
m.tick()
check("drop on a pad that is no longer rendered: at once", m.line(5)[0] == 0 and m.pd("nfree") == CHUNKS)
m.set(5, send=0.0)
m.tick()
m.tick()
off = m.marks(5)
m.uc.mem_write(m.INS + 8 + 5 * O["ins_set"] + 2, b"\xc0")                    # an edit's whole store, from a moment before the ring-out ended
awake = m.live(5)
m.block(5, Z, Z)
check("   its ring-out mark put back by an edit in that instant: gone again, the pad sleeps", awake and not m.live(5) and off == m.marks(5) == b"\0\0\0\0", (off, awake, m.marks(5)))
m.set(5, send=1.0, sync=2)
y = np.concatenate([m.block(5, *[x, x])[0] for x in [noise()] + [Z] * 60]).astype(float)
check("   the next sound, Send still up, starts a new line at the new time", np.abs(y[N:6000]).max() == 0 and np.abs(y[6000:6000 + N]).max() > .1)

# ---- 5. the rest after 60 s --------------------------------------------------------------------------------------------
idle_at = lambda q: m.pool + O["line"] + q * O["line_bytes"] + O["idle"]
for sync, ping, bpm, rest in ((2, 0, 120.0, 22500), (T["1 bar"], 1, 120.0, 22500), (B8, 0, 120.0, 90000), (B8, 1, 120.0, 180000)):
    m = Mod()
    m.set(5, send=1.0, sync=sync, fb=.9, ping=ping)
    m.block(5, noise(), noise())
    m.e.w32(idle_at(5), rest - 3)
    lv = []
    for b in range(2):
        m.block(5, Z, Z)
    held = m.line(5)[0]
    for b in range(530):
        m.tick()
        if not m.live(5):
            break
        m.run(5, Z, Z)
    check(f"{TIMES[sync]}{' Ping-Pong' if ping else ''} rests after {rest * N / FS:.0f} s ({rest * N // (frames(sync, bpm) * (1 + ping))} times round), over 1.4 s", held > 0 and 505 <= b <= 516 and m.pd("nfree") == CHUNKS, f"{b} blocks")
m = Mod()
m.set(5, send=1.0, sync=2, fb=1.0)
for b in range(47):
    m.block(5, sine(b), sine(b))
for b in range(100):
    m.block(5, Z, Z)
m.e.w32(idle_at(5), 22500 + 250)
m.uc.mem_write(m.PF + O["st"] + 5 * O["st_bytes"] + O["go"], struct.pack("<f", 1 - 250 / 512))
y = []
for b in range(40):
    x = np.full(N, 1e-9, np.float32) if b >= 20 else Z
    y.append(m.block(5, x, x)[0])
y = np.concatenate(y).astype(float)
s, d = 20 * N, steps(y)
check("a new sound while the rest fades the repeats: they come up over a block, no step", np.abs(y[s - 900:s]).max() < .22 and np.abs(y[s + N:s + 900]).max() > .39 and
      d[s - 1:s + N].max() < 1.5 * own, f"{np.abs(y[s - 900:s]).max():.2f} -> {np.abs(y[s + N:s + 900]).max():.2f}, largest step {d[s - 1:s + N].max() / own:.1f} x the sine's")

# ---- 6. a gap ----------------------------------------------------------------------------------------------------------
m = Mod()
m.set(5, send=1.0, sync=1, fb=1.0, filt=DELAY)
for b in range(60):
    m.block(5, noise(), noise())
m.tick()                                                                        # one block without it: the pad was emptied
x = noise()
y = m.block(5, x, x)
z = [m.block(5, Z, Z) for _ in range(20)]
check("a pad not rendered for a block starts clean", np.array_equal(y[0], x) and not np.concatenate(z, 1).any() and m.line(5)[0] == 1)
finish()
