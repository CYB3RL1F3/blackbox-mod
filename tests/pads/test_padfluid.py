"""Pad sound fluidity (2.6): insert switches without clicks, the Transient's resume, edits heard in the next block.

P4  An insert switch (type, model, on / off, the Transient's Model) made by an EDIT while the pad sounds fades over
    one block (insert_dsp.c ins_render: what ran -> what runs, S-curve), the Gate starting open, the Transient primed
    from the input, a Flanger's empty line filled under a ramp. Any other switch (the tick's: a project load, the
    first note after one, an edit while the pad was quiet) is 2.5's clean start to the bit.
P5  The Transient's resume from Attack 0 / Sustain 0 by an edit while the pad sounds is primed (transient.c
    TS_RESUME); made while the pad is quiet, the followers carry on as before.
P6  The app's set (FUN_0809fa50) posting an insert / Transient / Input / LFO 2-3 / Stretch value: the pad's engine
    entry is brought up to date at once (insedit.c, through insert_thunk.S ins_post at 0x0809fbe2) instead of up to
    16 blocks later (insert_tick / lfo_tick / stretch_tick, one pad a block).

Part 1, Unicorn on this tree's image (test_insert.py's rig): the real insert path (insert_run_a -> insert_process ->
ins_render, ts_block) and the real edit hook (ins_post -> rn_hook -> ins_post_b2), stock's post FUN_0804c59c stubbed
and recorded, stock's audio block count (0x2400a58c) stepped once a block. Signal: a 220 Hz sine at 0.5 (its own
largest step 0.0144), stereo. Part 2, the whole firmware (fwrig.Sim): the app's own set (chopmode.c chop_set ->
FUN_0809fa50) on pad 1, then the engine's entries read before the next audio block.
Part 3, the whole firmware: Phaser -> Off by the app's set on a sounding Sample pad with default level / pan, no
sends, Input Off (only the Off edit's mark gives the pad its own mix buffer for the fade-out block, insert.c insert_on):
the switch block against the S-curve from the no-edit run to the tick's clean cut.
Base numbers (CYBER2.6 base, this script): switch steps 2.9-34x the signal's own; Off->Gate at Attack 100 % silent
for 10+ blocks; the Transient's first ms +7 dB (x2.27); an edit applied after 1..16 blocks.
NOT run: the unit's ears (sizes are sample steps and RMS ratios), a pad's own voices (the rig hands the insert a
buffer as the pad process does), MUTE (stock's message 0x44, its own post: test_mutelive.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os
import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4,
                               UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP)

from emu import RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


# ---------------------------------------------------------------- part 1: the rig
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x98000)                          # master.c's block, up to the filter's switch scratch (+0x93900)
uc.mem_map(0xC0100000, 0x58000)                          # stretch.c's area (its address at the block's + 0x94900)
STRB = 0xC0100000
BLOCK, BANK = 0xC0000000, 0xC0000000 + 0x56800 + 0xB000
e.w32(BLOCK + 0x56800 + 0x3E100, STRB)
LFO = BLOCK + 0x56800
APP = 0x24020088
APP_PADS = APP + 0x1840
BLOCKS = 0x2400A58C                                      # stock's audio block count
ARR, PAD, BUF, L, R = 0x24072000, 0x24068000, 0x24069000, 0x2406A000, 0x2406B000
SET, ST = 8, 8 + 16 * 76                                 # ins_bank: magic, scan, set[16] (76 B), st[16] (8444 B)
IDS = {"ins": 0x1B6, "ph": 0x1B7, "fl": 0x1B8, "rate": 0x1B9, "depth": 0x1BA, "manual": 0x1BB, "fb": 0x1BC,
       "spread": 0x1BD, "mix": 0x1BE, "thresh": 0x1C2, "attack": 0x1C3, "hold": 0x1C4, "release": 0x1C5, "floor": 0x1C6,
       "live": 0x1C7, "trmodel": 0x170, "tratt": 0x171, "trsus": 0x172, "trspeed": 0x173, "trlen": 0x174, "trout": 0x175,
       "trmix": 0x176, "lfo2wave": 0x1A9, "lfo2rate": 0x1AA, "lfo2trig": 0x1AB, "lfo2off": 0x1AC, "lfo3wave": 0x1AD,
       "lfo3rate": 0x1AE, "lfo3trig": 0x1AF, "lfo3off": 0x1B0, "stretch": 0x14C}
DEF = dict(ins=0, ph=0, fl=0, rate=330, depth=750, manual=500, fb=350, spread=250, mix=500, thresh=800, attack=0, hold=0,
           release=200, floor=0, live=0, trmodel=0, tratt=400, trsus=0, trspeed=500, trlen=500, trout=0, trmix=1000,
           lfo2wave=4, lfo2rate=5, lfo2trig=0, lfo2off=0, lfo3wave=8, lfo3rate=8, lfo3trig=1, lfo3off=0, stretch=0)
HAVE = "ins_post" in e.sym and "ins_post_b2" in e.sym
e.w32(0x38800F70, BLOCK)
e.w32(0x38800F74, BLOCK ^ 0x5052534D)
posts = []


def b2(on):
    uc.mem_write(0x2405FFD0, struct.pack("<I", 0x43505534))
    uc.mem_write(0x2405FFD0 + 35, b"\x01" if on else b"\x02")     # b2chk: B2_PAIRED / B2_UNPAIRED


def _post():
    sp = uc.reg_read(UC_ARM_REG_SP)
    posts.append(tuple(e.arg(i) & 0xFFFFFFFF for i in range(4)) + (e.r32(sp) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFFFF))


e.stub(0x0804C59C, _post, value=0)                       # stock's post to the engine's queue: recorded
b2(True)
pads = {q: dict(DEF) for q in range(16)}


def store(q, **kw):
    pads[q].update(kw)
    vals = {0x4: 500, 0xDB: 0}
    vals.update({IDS[k]: v for k, v in pads[q].items()})
    rows = sorted(vals.items())
    at = ARR + q * 0x200
    uc.mem_write(at, b"".join(struct.pack("<HHI", i, 0, v & 0xFFFFFFFF) for i, v in rows))
    s = APP_PADS + (q // 4) * 0xF0 + (q % 4) * 0x30
    e.w32(s + 4, at)
    uc.mem_write(s + 10, struct.pack("<H", len(rows)))


def scan():
    for _ in range(16):
        e.call("insert_tick")


def fresh():
    uc.mem_write(BANK, bytes(0x22000))
    for q in range(16):
        pads[q] = dict(DEF)
        store(q)
    scan()


def post(q, key, layer=0, a=0, b=0):
    """the app's set posting pad q's `key` (its value already in the store): bl ins_post as at 0x0809fbe2"""
    e.w32(STACK, a)
    e.w32(STACK + 4, b)
    cell = layer << 16 | (q // 4) << 8 | (q % 4)
    e.call("ins_post" if HAVE else 0x0804C59C, 0x2400A9C0, cell, IDS[key], pads[q][key], count=8_000_000)
    return cell


def edit(q, **kw):
    """a GUI edit: the store set, then its post (the first key's id); on the base image the tick (store + scan)"""
    store(q, **kw)
    if HAVE:
        post(q, next(iter(kw)))
    else:
        scan()


def run(q, l, r=None):
    uc.mem_write(PAD, bytes(0xC00))
    e.w32(PAD + 0x18, (q % 4) | (q // 4) << 8)
    n = len(l)
    uc.mem_write(L, np.asarray(l, np.float32).tobytes())
    if r is not None:
        uc.mem_write(R, np.asarray(r, np.float32).tobytes())
    uc.mem_write(BUF, struct.pack("<IIIIBB", n, n, L, R if r is not None else 0, 0, 1 if r is not None else 0))
    sp = STACK - 0x100
    e.w32(sp + 0x18, BUF)
    e.w32(sp + 0x1C, 1)
    uc.reg_write(UC_ARM_REG_R4, PAD)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(e.sym["insert_run_a"] | 1, RET, count=50_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == RET
    a = np.frombuffer(bytes(uc.mem_read(L, 4 * n)), np.float32).copy()
    return a


N = 128


def tick_block(q, x, k):
    """one audio block: the count steps, the pad renders block k of x (stereo)"""
    e.w32(BLOCKS, (e.r32(BLOCKS) + 1) & 0xFFFFFFFF)
    return run(q, x[k * N:(k + 1) * N], x[k * N:(k + 1) * N])


t = np.arange(N * 80)
x = (0.5 * np.sin(2 * np.pi * 220 * t / 48000)).astype(np.float32)
NAT = float(np.abs(np.diff(x)).max())
SW = 20


def play(q, sig, blocks, at=None, change=None, how="edit", quiet=0, tick_after=False):
    """blocks of sig through pad q; before block `at`: `change` by an edit (how="edit") or by the tick ("tick");
    quiet: that many audio blocks pass with the pad silent (not rendered) right after the edit; tick_after: the
    audio's insert_tick (duck_block, before the engine) visits pad q in the block right after the edit (1 edit in 16)"""
    out = []
    for k in range(blocks):
        if k == at:
            if how == "edit":
                edit(q, **change)
            else:
                store(q, **change)
                scan()
            for _ in range(quiet):
                e.w32(BLOCKS, (e.r32(BLOCKS) + 1) & 0xFFFFFFFF)
            if tick_after:
                e.w32(BANK + 4, q)                                   # insert_tick's scan on this pad
                e.call("insert_tick")
        out.append(tick_block(q, sig, k))
    return np.concatenate(out)


def rms_ms(y, sig, start, blocks=10):
    """1 ms RMS of out / in over `blocks` blocks from `start` (frames)"""
    r = []
    for k in range(0, blocks * N, 48):
        a, b = y[start + k:start + k + 48], sig[start + k:start + k + 48]
        r.append(float(np.sqrt(np.mean(a.astype(np.float64) ** 2)) / max(1e-12, np.sqrt(np.mean(b.astype(np.float64) ** 2)))))
    return min(r), max(r)


# ---------------------------------------------------------------- P4: switches by an edit while the pad sounds
CASES = [("Off->Phaser", dict(ins=0), dict(ins=1)), ("Off->Flanger", dict(ins=0), dict(ins=2)),
         ("Off->Flanger Tape", dict(ins=0), dict(ins=2, fl=2)), ("Off->Gate", dict(ins=0), dict(ins=3)),
         ("Off->Gate, Attack 100 %", dict(ins=0, attack=1000), dict(ins=3)), ("Off->Transnt", dict(ins=0), dict(ins=4)),
         ("Phaser model", dict(ins=1, ph=0), dict(ph=3)), ("Phaser->Flanger", dict(ins=1), dict(ins=2)),
         ("Flanger model", dict(ins=2, fl=0), dict(fl=3)), ("Gate->Phaser", dict(ins=3), dict(ins=1)),
         ("Transnt model", dict(ins=4, trmodel=0), dict(trmodel=1)), ("Phaser->Off", dict(ins=1), dict(ins=0)),
         ("Flanger->Off", dict(ins=2), dict(ins=0)), ("Gate->Off", dict(ins=3), dict(ins=0)),
         ("Transnt->Off", dict(ins=4), dict(ins=0))]
print(f"     the signal's own largest step: {NAT:.4f}")
worst, gate_low, ts_high, ctls = [], {}, {}, {}
for name, a, b in CASES:
    fresh()
    store(2, **a)
    scan()
    y = play(2, x, 40, SW, b)
    st = float(np.abs(np.diff(y[(SW - 1) * N:(SW + 12) * N])).max())
    fresh()
    store(2, **a)
    scan()
    c = play(2, x, 40)
    ctl = max(NAT, float(np.abs(np.diff(c[(SW - 1) * N:(SW + 12) * N])).max()))
    lo, hi = rms_ms(y, x, SW * N)
    worst.append((name, st / ctl))
    ctls[name] = ctl
    if "Gate" in name and name.startswith("Off"):
        gate_low[name] = lo
    if "Transnt" in name and "->Off" not in name:
        ts_high[name] = hi
    print(f"     {name:24s} worst step {st:.4f} = {st / ctl:4.1f} x its own (no switch: {ctl:.4f}); 1 ms RMS out/in "
          f"{lo:.2f} .. {hi:.2f}")
check("P4: every insert switch an edit makes while the pad sounds steps at most 1.5 x the signal's own largest step "
      f"(base: 2.9-34 x): {[(n, round(v, 2)) for n, v in worst]}", all(v <= 1.5 for _, v in worst), worst)
# the same edits when insert_tick's turn falls on the edited pad in the very next block (it runs before the engine):
# the tick must keep an edit's fade marks (an Off pad's model 0x80 and its state) until the fade block has run
worst_t = []
for name, a, b in CASES:
    fresh()
    store(2, **a)
    scan()
    y = play(2, x, 40, SW, b, tick_after=True)
    st = float(np.abs(np.diff(y[(SW - 1) * N:(SW + 12) * N])).max())
    worst_t.append((name, st / ctls[name]))
check("P4: ...and the same when insert_tick visits the pad in the block right after the edit (each step <= 1.5 x the "
      f"same no-switch run's): {[(n, round(v, 2)) for n, v in worst_t]}", all(v <= 1.5 for _, v in worst_t), worst_t)
check(f"P4: switched on by an edit, the Gate starts open: the lowest 1 ms RMS out/in after it {gate_low} (base 0.90 at "
      "the default Attack, 0.00 at Attack 100 %)", all(v >= 0.95 for v in gate_low.values()), gate_low)
check(f"P4: switched on (or its Model changed) by an edit, the Transient reads no hit in a steady tone: the highest "
      f"1 ms RMS out/in {ts_high} (base 2.27 / 2.13)", all(v <= 1.1 for v in ts_high.values()), ts_high)

# the switch block: exactly the S-curve from what ran to what runs, what runs exactly the tick's clean start
fresh()
store(2, ins=1, ph=0)
scan()
for k in range(SW):
    tick_block(2, x, k)
snap = bytes(uc.mem_read(BANK, 0x22000)), dict(pads[2])
old_last = tick_block(2, x, SW)


def restore():
    uc.mem_write(BANK, snap[0])
    pads[2] = dict(snap[1])
    store(2)


restore()
store(2, ph=3)
scan()
cold = [tick_block(2, x, SW), tick_block(2, x, SW + 1)]
restore()
edit(2, ph=3)
live = [tick_block(2, x, SW), tick_block(2, x, SW + 1)]
tw = (np.arange(1, N + 1, dtype=np.float32) / np.float32(N)).astype(np.float32)
w = tw * tw * (np.float32(3) - np.float32(2) * tw)
want = old_last + w * (cold[0] - old_last)
check("P4: the switch block is the S-curve (t t)(3 - 2t) from the old model's last block to the new model's clean start "
      f"(max difference {np.abs(live[0] - want).max():.1e})", HAVE and np.abs(live[0] - want).max() < 1e-6)
check("...and the next block is the clean start's next, to the bit: what runs starts as 2.5's switch started it",
      HAVE and live[1].tobytes() == cold[1].tobytes())

# an edit while the pad is quiet: its next note starts from silence, so the clean start, to the bit
for name, a, b in (("Off->Transnt", dict(ins=0), dict(ins=4)), ("Off->Gate, Attack 100 %", dict(ins=0, attack=1000),
                                                                 dict(ins=3)), ("Phaser->Off", dict(ins=1), dict(ins=0))):
    fresh()
    store(2, **a)
    scan()
    for k in range(SW):
        tick_block(2, x, k)
    snap = bytes(uc.mem_read(BANK, 0x22000)), dict(pads[2])
    q1 = play(2, x[SW * N:], 6, 0, b, "edit", quiet=3)
    restore()
    q2 = play(2, x[SW * N:], 6, 0, b, "tick", quiet=3)
    check(f"P4: {name} by an edit while the pad is quiet (it renders 3 blocks later): its next blocks are the tick's "
          "clean start, to the bit (a note's onset keeps its hit / its Gate attack)", q1.tobytes() == q2.tobytes())


# X -> Off on a pad with no other reason for a mix buffer of its own (stock's stage byte 0, Input Off, no FX3 / FX4
# send): only the Off edit's mark (model 0x80, insert.c insert_on) gives it one for the fade-out block. Asked through
# the real hook (insert_buf_a, @0x080599ec's bl), as the pad process asks it every block
def buf_a(q):
    uc.mem_write(PAD, bytes(0xC00))                              # stage byte (+0x560) 0
    e.w32(PAD + 0x18, (q % 4) | (q // 4) << 8)
    uc.reg_write(UC_ARM_REG_R4, PAD)
    uc.reg_write(UC_ARM_REG_R3, 0x55)
    uc.reg_write(UC_ARM_REG_SP, STACK - 0x100)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(e.sym["insert_buf_a"] | 1, RET, count=1_000_000)
    assert uc.reg_read(UC_ARM_REG_PC) == RET
    return uc.reg_read(UC_ARM_REG_R3)


for tick_after in (False, True):
    fresh()
    store(2, ins=1)
    scan()
    for k in range(SW):
        tick_block(2, x, k)
    others = bytes(uc.mem_read(BANK + SET + 2 * 76 + 2, 2))       # input, fx34
    own = [buf_a(2)]                                             # Phaser on: its own buffer
    edit(2, ins=0)
    if tick_after:
        e.w32(BANK + 4, 2)
        e.call("insert_tick")
    own.append(buf_a(2))                                         # the fade-out block: still its own
    tick_block(2, x, SW)                                         # (the fade runs)
    own.append(buf_a(2))                                         # done: stock's 0 again
    scan()
    own.append(buf_a(2))
    check(f"P4: Phaser->Off by an edit on a sounding pad with Input Off and no FX3 / FX4 send"
          f"{', insert_tick visiting it right after' if tick_after else ''}: the pad keeps its own mix buffer for the "
          f"fade-out block only (insert_buf_a: on, after the edit, after the fade block, after a scan = {own}, want "
          "[1, 1, 0, 0]; base [1, 0, 0, 0]: the effect cut, no fade)", others == b"\0\0" and own == [1, 1, 0, 0],
          (others, own))

# ---------------------------------------------------------------- P5: the Transient's resume
sig = np.concatenate([0.02 * np.sin(2 * np.pi * 220 * t[:N * 20] / 48000),
                      0.5 * np.sin(2 * np.pi * 220 * t[N * 20:N * 40] / 48000)]).astype(np.float32)
fresh()
store(2, ins=4, tratt=800, trsus=0)
scan()
for k in range(12):
    tick_block(2, sig, k)
store(2, tratt=0, trsus=0)                                       # frozen while the level rises 0.02 -> 0.5
scan()
for k in range(12, 30):
    tick_block(2, sig, k)
snap = bytes(uc.mem_read(BANK, 0x22000)), dict(pads[2])
y = play(2, sig[30 * N:], 8, 0, dict(tratt=800), "edit")
ratio = [float(np.sqrt(np.mean(y[k * N:(k + 1) * N] ** 2)) / np.sqrt(np.mean(sig[(30 + k) * N:(31 + k) * N] ** 2)))
         for k in range(8)]
print("     P5: Attack 0 -> 80 % by an edit, block out/in: " + ", ".join(f"{v:.2f}" for v in ratio))
check("P5: Attack taken off 0 / 0 by an edit while the pad sounds, after the level changed: no fake hit (every block's "
      f"out/in <= 1.1; base 2.20, 1.76, 1.36 ...): {[round(v, 2) for v in ratio]}", max(ratio) <= 1.1, ratio)
restore()
q1 = play(2, sig[30 * N:], 8, 0, dict(tratt=800), "edit", quiet=3)
restore()
q2 = play(2, sig[30 * N:], 8, 0, dict(tratt=800), "tick", quiet=3)
check("P5: ...made while the pad is quiet: the followers carry on as before, to the bit", q1.tobytes() == q2.tobytes())

# ---------------------------------------------------------------- P6 (unit): the edit hook itself
rng = np.random.default_rng(26)


def bank_bytes():
    return bytes(uc.mem_read(BANK, 0x22000)), bytes(uc.mem_read(LFO, 0x1000)), bytes(uc.mem_read(STRB, 0x40))


e.call("lfo_tick", 0)                                            # the LFOs' and Stretch's areas set up, as the audio does
e.call("stretch_tick")
same, fwd, kept = 0, 0, 0
keys = [k for k in IDS if not k.startswith("lfo") and k != "stretch"]
for trial in range(40):
    fresh()
    q = int(rng.integers(0, 16))
    kw = {k: int(rng.integers(-50, 1100)) for k in keys}
    kw["ins"] = int(rng.integers(0, 6))
    kw["ph"], kw["fl"], kw["trmodel"] = int(rng.integers(0, 6)), int(rng.integers(0, 5)), int(rng.integers(-1, 4))
    kw["tratt"], kw["trsus"] = int(rng.integers(-1200, 1200)), int(rng.integers(-1200, 1200))
    kw["trout"], kw["live"] = int(rng.integers(-13000, 13000)), int(rng.integers(0, 5))
    uc.mem_write(BANK + SET + q * 76 + 3, bytes([trial & 1]))       # fx34.c's byte: kept
    store(q, **kw)
    key = keys[trial % len(keys)]
    posts.clear()
    post(q, key, a=0x1234, b=0x56)
    fwd += posts == [(0x2400A9C0, (q // 4) << 8 | (q % 4), IDS[key], pads[q][key] & 0xFFFFFFFF, 0x1234, 0x56)]
    mine = bytes(uc.mem_read(BANK + SET + q * 76, 76))
    kept += mine[3] == (trial & 1)
    scan()
    same += mine == bytes(uc.mem_read(BANK + SET + q * 76, 76))
check(f"P6: the app's post of a pad's insert / Transient / Input setting: the pad's entry at once is byte for byte what "
      f"insert_tick works out from the store ({same} / 40 random stores and ids)", HAVE and same == 40, same)
check(f"...stock's post called once with the very same arguments (r0-r3 and both stack words: {fwd} / 40), fx34.c's "
      f"byte kept ({kept} / 40)", fwd == 40 and kept == 40, (fwd, kept))

# LFO 2 / 3 and Stretch: the entries at once = the ticks'
fresh()
lfo_ok = []
for q in (0, 5, 15):
    store(q, lfo2wave=11, lfo2rate=14, lfo2trig=2, lfo2off=1234, lfo3wave=99, lfo3rate=3, lfo3trig=7, lfo3off=500)
    if HAVE:
        post(q, "lfo3rate")
    at = LFO + 24 + q * 56
    mine = bytes(uc.mem_read(at, 56))
    uc.mem_write(at, bytes(56))
    e.w32(LFO + 8, 3 << (2 * q))                                     # lfo_tick reads settings only for a pad in use
    e.w32(LFO + 16, q)                                               # its scan on this pad
    e.call("lfo_tick", 0)
    tick = bytes(uc.mem_read(at, 56))
    lfo_ok.append(all(mine[28 * k + 20:28 * k + 23] == tick[28 * k + 20:28 * k + 23] and
                      mine[28 * k + 24:28 * k + 28] == tick[28 * k + 24:28 * k + 28] for k in range(2))
                  and mine[20:23] == bytes([11, 14, 2]) and mine[48:51] == bytes([4, 3, 0]))
check(f"P6: LFO 2 / 3's Wave, Rate, Trig and Offset at once, as lfo_tick reads them, out-of-range ones its way too "
      f"(pads 1, 6, 16): {lfo_ok}", HAVE and all(lfo_ok), lfo_ok)
str_ok = []
for q, v in ((3, 2), (9, 7), (12, 3)):
    store(q, stretch=v)
    if HAVE:
        post(q, "stretch")
    mine = e.r8(STRB + 12 + q)
    uc.mem_write(STRB + 12 + q, b"\xee")
    e.w32(STRB + 8, q)                                               # stretch_tick's scan on this pad
    e.call("stretch_tick")
    str_ok.append((mine, e.r8(STRB + 12 + q)))
check(f"P6: Stretch at once, as stretch_tick reads it (Keyframe; a value past the list = Stock; Cyclic): {str_ok}",
      HAVE and str_ok == [(2, 2), (0, 0), (3, 3)], str_ok)

# not a pad's, or not one of these ids: nothing but stock's post
fresh()
store(4, ins=2, rate=900)
before = bank_bytes()
posts.clear()
post(4, "ins", layer=1)
e.w32(STACK, 0)
e.w32(STACK + 4, 0)
for cell, pid in ((0x400, 0x1B6), (0x10400, 0x1B9), (0x0100, 0x04), (0x0100, 0x1BF)):
    if HAVE:
        e.call("ins_post", 0x2400A9C0, cell, pid, 7, count=8_000_000)
check("P6: a pattern layer's cell, the global cells, stock's own ids and the free ids around ours: only stock's post, "
      f"no entry touched ({len(posts)} posts)", HAVE and bank_bytes() == before and len(posts) == 5, len(posts))
# which settings leave stock's way (insedit.c post_ours), id by id; every other one reaches stock's post with every register and
# the stack as the caller left them, in 16 instructions (a turned knob's every step comes this way)
OWN = {0x4F, 0x64, 0x6C, 0x6F, 0xB1, 0xB3, 0x12C, 0x14C, 0x186, *range(0x170, 0x177), *range(0x1A9, 0x1B1), *range(0x1B6, 0x1BF),
       *range(0x1C2, 0x1C8)}
way, bad = {}, []
if "post_own" in e.sym:
    REGS = (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5, UC_ARM_REG_R6, UC_ARM_REG_R7, UC_ARM_REG_SP, UC_ARM_REG_LR)
    regs = lambda: tuple(uc.reg_read(r) for r in REGS)  # noqa: E731
    seen = []
    hk = uc.hook_add(UC_HOOK_CODE, lambda u, at, sz, d: seen.append(regs()), begin=e.sym["ins_post_b2"] & ~1, end=(e.sym["ins_post_b2"] & ~1) + 0x34)
    e.stub(e.sym["post_own"] & ~1, lambda: way.__setitem__(e.arg(2) & 0xFFFF, True), value=0)
    for pid in (*range(0x210), 0x26C, 0x1164, 0x4000, 0xFFFF):
        seen.clear()
        e.w32(STACK, 0x11)
        e.w32(STACK + 4, 0x22)
        posts.clear()
        e.call("ins_post_b2", 0x2400A9C0, 0x0102, pid, 77, count=8_000_000)
        if pid not in way and (posts != [(0x2400A9C0, 0x0102, pid, 77, 0x11, 0x22)] or seen[-1] != seen[0] or len(seen) > 16):
            bad.append((hex(pid), posts, len(seen)))
    uc.hook_del(hk)
    e.stubs.pop(e.sym["post_own"] & ~1)
    uc.ctl_flush_tb()
check(f"P6: {len(OWN)} settings have something of ours, no other: those go to stock's post as they came, at most 16 instructions on",
      set(way) == OWN and not bad, (sorted(map(hex, set(way) ^ OWN)), bad[:3]))
b2(False)
store(4, ins=1)
posts.clear()
if HAVE:
    post(4, "ins")
check("P6: without bank 2 (b2_live 0): stock's post alone, with its arguments, and no entry touched (as before)",
      HAVE and bank_bytes() == before and len(posts) == 1 and posts[0][1:4] == (0x100, 0x1B6, 1))
b2(True)

# ---------------------------------------------------------------- cost
cnt = {"n": 0}


def counted(fn):
    cnt["n"] = 0
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cnt.__setitem__("n", cnt["n"] + 1))
    try:
        fn()
    finally:
        uc.hook_del(h)
    return cnt["n"]


# the base image (CYBER2.6 base), measured by this script: the pad's 4th block, whole insert path (thunk, bank 1, bank 2)
BASE_COST = {"Pebble": 9891, "Deep": 18109, "Electra": 12133, "Tape": 11811, "Gate": 5750, "Differ": 5891}
costs = {}
for name, kw in (("Pebble", dict(ins=1, ph=0)), ("Deep", dict(ins=1, ph=3)), ("Electra", dict(ins=2, fl=0)),
                 ("Tape", dict(ins=2, fl=2)), ("Gate", dict(ins=3)), ("Differ", dict(ins=4))):
    fresh()
    store(2, **kw, rate=700, depth=900, manual=500, fb=800, spread=400, mix=500)
    scan()
    for k in range(3):
        tick_block(2, x, k)
    costs[name] = counted(lambda: tick_block(2, x, 3))
print("     steady block, instructions: " + ", ".join(f"{k} {v:,}" for k, v in costs.items()))
fresh()
store(2, ins=1)
pc = counted(lambda: post(2, "rate")) if HAVE else 0
pn = counted(lambda: e.call("ins_post", 0x2400A9C0, 0x400, 0x1B6, 1, count=8_000_000)) if HAVE else 0
check(f"cost: an edit's work on the GUI task {pc:,} instructions (an insert knob: 20 settings looked up), any other post "
      f"{pn:,} (both with the stubbed post); 0 on the audio task", HAVE and pc < 40000 and pn < 300, (pc, pn))
check(f"cost: a steady block of every type costs no more than the base image's insert path (base: {BASE_COST})",
      all(costs[k] <= BASE_COST[k] for k in costs), costs)

# ---------------------------------------------------------------- part 2: the whole firmware, the app's own set
import fwrig                                                   # noqa: E402

s = fwrig.Sim(fwrig.IMAGE, True, {})
assert s.ok, s.b.crashes
s.settle(5)
se, su = s.e, s.uc
m = se.r32(0x38800F70) & 0xFFFFFFFF
SB = m + 0x56800 + 0xB000
REF_AT = fwrig.SCRATCH + 0x100
su.mem_write(REF_AT, struct.pack("<IHH", 0, 0x0000, 0))           # the ref of pad 1 (row 0, column 0, layer 0)


def app_set(pid, value):
    """the app task's 0x6e for pad 1: its set handler (chopmode.c chop_set -> FUN_0809fa50)"""
    return s.call(se.sym["chop_set"], fwrig.APP, REF_AT, pid, value, 0, on="gui")[0]


def entry():
    return (se.r8(SB + SET), struct.unpack("<f", bytes(su.mem_read(SB + SET + 4, 4)))[0],
            struct.unpack("<f", bytes(su.mem_read(SB + SET + 48 + 4, 4)))[0])


late = []
for phase in range(16):
    for _ in range(phase % 3):
        s.audio_block()
    v = 100 + 50 * phase
    ok = app_set(0x1B6, 1 + phase % 2) and app_set(0x1B9, v)
    blocks = 0
    while (entry()[0], round(entry()[1], 4)) != (1 + phase % 2, round(v / 1000, 4)) and blocks < 40:
        s.audio_block()
        blocks += 1
    late.append(blocks if ok else -1)
print(f"     part 2: audio blocks between the app's set and the engine's entry holding it, 16 edits: {late}")
check(f"P6, whole firmware: the app's own set of pad 1's Insert type and Rate is in the engine's entry before the next "
      f"audio block, every time (blocks late: {late}; base 1 .. 16)", all(b == 0 for b in late), late)
ok = app_set(0x1B6, 4) and app_set(0x171, -600)
s.audio_block()
ok = ok and app_set(0x171, 700)
ta = struct.unpack("<f", bytes(su.mem_read(SB + SET + 48 + 4, 4)))[0]
check(f"P6, whole firmware: the Transient's Attack at once ({ta:.3f}, 0.700 set)", ok and abs(ta - 0.7) < 1e-6, ta)
LS = m + 0x56800
ok = app_set(0x1AE, 13)
l3 = se.r8(LS + 24 + 28 + 21)                                   # lfo_state.l[0][1].rate
STR = se.r32(m + 0x56800 + 0x3E100) & 0xFFFFFFFF
ok = ok and app_set(0x14C, 3)
sm = se.r8(STR + 12) if 0xC0000000 <= STR < 0xC4000000 else None
check(f"P6, whole firmware: LFO 3's Rate ({l3}, 13 set) and the Stretch model ({sm}, Cyclic 3 set) at once",
      ok and l3 == 13 and sm == 3, (l3, sm))

# the GUI's cost of an edit (the whole app set, stock's work included): the post's extra work on top of stock's
c2 = {"n": 0}
hk = su.hook_add(UC_HOOK_CODE, lambda u, a, sz, d: c2.__setitem__("n", c2["n"] + 1))
cost_set = []
for pid, v in ((0x1B9, 333), (0x1B9, 777), (0x04, 400)):
    c2["n"] = 0
    app_set(pid, v)
    cost_set.append(c2["n"])
su.hook_del(hk)
BASE_SET = (2574, 2574, 654)                                # the base image, this script: Rate twice, Level
print(f"     part 2: the app's set, instructions: Insert Rate {cost_set[0]:,} / {cost_set[1]:,}, stock's Level "
      f"{cost_set[2]:,} (base {BASE_SET})")
check(f"cost: an insert edit adds at most 40,000 instructions to the app's set on the GUI task (the pad's settings "
      f"looked up once; {cost_set[0] - BASE_SET[0]:+,}), stock's own settings at most 300 ({cost_set[2] - BASE_SET[2]:+,})",
      cost_set[0] - BASE_SET[0] <= 40000 and cost_set[2] - BASE_SET[2] <= 300, (cost_set, BASE_SET))


# ---------------------------------------------------------------- part 3: Phaser -> Off on a sounding default pad
# The whole firmware: a Sample pad (a 220 Hz sine at 0.5) with Phaser, default level / pan, no sends, Input Off, so
# stock's stage byte is 0 and only the Off edit's mark (insert.c insert_on) gives the pad its own mix buffer for the
# fade-out block. From one snapshot, block 0 rendered three ways: no edit (W: the Phaser on), the app's set of Insert
# -> Off (E), and the tick's Off (D: the store set with no post, insert_tick on the pad in that block: 2.5's clean cut).
# E's block 0 must be the S-curve from W to D, E's next block D's (within the output's rounding).
import copy                                                    # noqa: E402
import io                                                      # noqa: E402
import re                                                      # noqa: E402
import wave                                                    # noqa: E402

tt = np.arange(48000 * 6) / 48000.0
sv = (0.5 * np.sin(2 * np.pi * 220.0 * tt) * 32767).astype("<i2")
bio = io.BytesIO()
wv = wave.open(bio, "wb")
wv.setnchannels(2)
wv.setsampwidth(2)
wv.setframerate(48000)
wv.writeframes(np.repeat(sv, 2).tobytes())
wv.close()
s3 = fwrig.Sim(fwrig.IMAGE, True, {"sine.wav": bio.getvalue()})
assert s3.ok, s3.b.crashes
e3, u3 = s3.e, s3.uc
xml = s3.save_project()[2].decode()
mm = re.search(r'<cell row="0" column="0" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', xml)
prm = mm.group(2)
for k, val in dict(insfx=1, insphaser=3).items():
    prm, c = re.subn(rf'\b{k}="[^"]*"', f'{k}="{val}"', prm)
    assert c == 1, k
xml = xml.replace(mm.group(0), f'<cell row="0" column="0" layer="0" filename="\\\\Kit\\\\sine.wav" type="sample">\n'
                  f'{mm.group(1)}<params {prm}/>\n')
s3.settle(5)
assert s3.request_load(xml.encode())[0]
for k in range(30):
    assert s3.step(gui=k % 3 == 0), s3.b.crashes
s3.pad_msg(0x42, 0, 0, 60, 100)
for _ in range(20):
    assert s3.step(gui=True), s3.b.crashes
SB3 = (e3.r32(0x38800F70) & 0xFFFFFFFF) + 0x56800 + 0xB000
REF3 = fwrig.SCRATCH + 0x100
u3.mem_write(REF3, struct.pack("<IHH", 0, 0x0000, 0))
st3 = bytes(u3.mem_read(SB3 + SET, 4))                          # pad 1's type, model, input, fx34
S3 = dict(ctx=u3.context_save(), mem=[(b, bytes(u3.mem_read(b, en - b + 1))) for (b, en, p) in u3.mem_regions()],
          tasks={k: dict(v) for k, v in s3.tasks.items()}, card=copy.deepcopy((s3.card.fil, s3.card.opens,
                                                                               s3.card.written)),
          misc=(s3.blocks, s3.steps, s3.b.ticks, getattr(s3.b, "basepri", 0)))


def render3(how, blocks=3):
    for b, d in S3["mem"]:
        u3.mem_write(b, d)
    u3.context_restore(S3["ctx"])
    s3.tasks = {k: dict(v) for k, v in S3["tasks"].items()}
    s3.card.fil, s3.card.opens, s3.card.written = copy.deepcopy(S3["card"])
    s3.blocks, s3.steps, s3.b.ticks, bp = S3["misc"]
    if hasattr(s3.b, "basepri"):
        s3.b.basepri = bp
    u3.ctl_flush_tb()
    if how == "edit":
        assert s3.call(e3.sym["chop_set"], fwrig.APP, REF3, 0x1B6, 0, 0, on="gui")[0]
    elif how == "tick":
        s3.setting(fwrig.APP + 0x1840, 0x1B6, 0)                 # pad 1's store, no post
        u3.mem_write(SB3 + 4, struct.pack("<I", 0))              # insert_tick visits pad 1 in this block
    outs = []
    for _ in range(blocks):
        assert s3.step(gui=True), s3.b.crashes
        o = np.frombuffer(s3.out(), dtype="<i4").astype(np.int64) & 0xFFFFFF     # 24-bit samples, sign extended
        o = np.where(o >= 1 << 23, o - (1 << 24), o).astype(np.float64)
        outs.append(np.hstack([o[:512].reshape(128, 4), o[512:].reshape(128, 4)]))
    return outs


W3, E3, D3 = render3(None), render3("edit"), render3("tick")
hw = [c for c in range(8) if np.abs(D3[0][:, c] - W3[0][:, c]).max() > 100_000]
tw3 = np.arange(1, 129) / 128.0
w3 = (tw3 * tw3 * (3 - 2 * tw3))[:, None]
want3 = W3[0] + w3 * (D3[0] - W3[0])
span = max(1.0, float(np.abs(D3[0] - W3[0])[:, hw].max())) if hw else 1.0
err0 = float(np.abs(E3[0] - want3)[:, hw].max()) if hw else span
err1 = float(np.abs(E3[1] - D3[1])[:, hw].max()) if hw else span
head = float(np.abs(E3[0][:8] - W3[0][:8])[:, hw].max()) if hw else span
print(f"     part 3: pad 1 (type, model, input, fx34) {st3.hex()}; wet - dry up to {span:,.0f} on slots {hw}; the switch "
      f"block off the S-curve by {err0:,.0f}, its first 8 frames off the wet by {head:,.0f}, the next block off the "
      f"clean cut by {err1:,.0f}")
check(f"part 3, whole firmware: Phaser->Off by the app's set on a sounding pad with default level / pan, no sends, "
      f"Input Off: the switch block is the S-curve from the Phaser to the dry (off by {err0:,.0f} <= 2 % of the "
      f"wet - dry {span:,.0f}; a cut (stage byte and mark ignored) or the base's late Off is 100 % off), the next block "
      f"the tick's clean cut (off by {err1:,.0f} <= 2 %)",
      st3[0] == 1 and st3[2:] == b"\0\0" and len(hw) >= 1 and err0 <= 0.02 * span and err1 <= 0.02 * span
      and head <= 0.05 * span, (st3.hex(), hw, err0, err1, head, span))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
