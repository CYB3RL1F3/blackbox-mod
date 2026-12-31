"""Live input switched on / off on a playing pad (2.6): a one-block fade instead of a step.

A pad's Input row adds the audio input into its mix (insert.c add_input). Up to the 2.6 base the line came in and went
out as a step: the first block carried it at full level from its first sample, and an Off edit stopped it dead between
two samples (a click whenever the input carries signal). Now the first block that carries it fades it in (0 -> 1 over
the block), and an Off edit (insedit.c marks the pad's entry IN_FADING) fades what played on the block before out over
the pad's next block. Every other block adds the line exactly as before.

Whole firmware (fwrig.Sim), a constant level on the audio input (0.1 FS), no voice sounding: one snapshot, then the same blocks rendered
with no edit (control) and with Input -> Stereo on block 2, -> Off on block 12, through the app's set (message 0x6e, as
the knob / list sends it). d = edit - control, per channel.
Also: the same edits with insert_tick visiting the pad in the block right after the edit (it runs before the engine:
1 edit in 16 on the unit); both fade blocks against the exact ramps; Input switched on with NO edit (the store written
without the app's post, as a project load does: the tick's switch) goes in whole from its first block, as on the base
(only an edit's switch is faded); the steady cost of a pad with the line on (bank 2's ins_input per block).
The mark's guards: a stale mark (40 blocks old) and a mark already used (the edit's switch, then the tick's off / on
within 16 blocks) leave a tick's switch whole; an edit 257 blocks after the line last went in still fades.
Base (f26/tree4): the line starts with a step of its whole level (first samples == the level) and stops with one; the
no-edit switch is whole there too (that check pins the base's behaviour: it fails on the tree before the in_on mark).
NOT run: the unit's ears; the lag from the edit to the block that carries it (row 23's, not this part); without bank 2
(the fade is bank 2's only: insert.c gates it on b2_live, insedit.c only runs with bank 2).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import copy
import os
import re
import struct

import numpy as np

import fwrig  # noqa: E402

NB = 30
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


files = {"s0.wav": fwrig.wav16(48000 * 6, seed=1)}
s = fwrig.Sim(fwrig.IMAGE, True, files)
assert s.ok
e, uc = s.e, s.uc
APP = 0x24020088
LEVEL = int(0.1 * 2**31)
_run = s.b.run


def run(start, until, sp, count, stage, args=()):
    if stage == "audio in":                                   # the input, before the block reads it
        uc.mem_write(fwrig.AUD_IN, struct.pack("<i", LEVEL) * 256)
    return _run(start, until, sp, count, stage, args)


s.b.run = run
x = s.save_project()[2].decode()
m = re.search(r'<cell row="0" column="2" layer="0" filename="" type="samtempl">\n( *)<params ([^\n]*)/>\n', x)
prm = re.sub(r'\bcellmode="[^"]*"', 'cellmode="0"', m.group(2))
x = x.replace(m.group(0), f'<cell row="0" column="2" layer="0" filename="\\\\Kit\\\\s0.wav" type="sample">\n'
              f'{m.group(1)}<params {prm}/>\n')
s.settle(5)
assert s.request_load(x.encode())[0]
XML = x
for _ in range(60):
    assert s.step(gui=True), s.b.crashes
GUI = e.r32(0x24002E6C) & 0xFFFFFFFF
PADS = GUI + 0x490
SCR = fwrig.SCRATCH + 0xA00


def pset(cell, pid, val):
    uc.mem_write(SCR, struct.pack("<HHIIIiI", 0x6E, 0, 0x080CFBA4, cell, pid, val, 0))
    ok, _ = s.call(0x080AED14, PADS, SCR, on="gui")
    assert ok, s.b.crashes


s.call(0x0809EAEC, APP, 2, 0, 0, on="gui")
for _ in range(20):
    assert s.step(gui=True), s.b.crashes


def snap():
    return dict(ctx=uc.context_save(), mem=[(b, bytes(uc.mem_read(b, en - b + 1))) for (b, en, p) in uc.mem_regions()],
                tasks={k: dict(v) for k, v in s.tasks.items()},
                card=copy.deepcopy((s.card.fil, s.card.opens, s.card.written)),
                misc=(s.blocks, s.steps, s.b.ticks, getattr(s.b, "basepri", 0)))


def restore(sn):
    for b, d in sn["mem"]:
        uc.mem_write(b, d)
    uc.context_restore(sn["ctx"])
    s.tasks = {k: dict(v) for k, v in sn["tasks"].items()}
    s.card.fil, s.card.opens, s.card.written = copy.deepcopy(sn["card"])
    s.blocks, s.steps, s.b.ticks, bp = sn["misc"]
    if hasattr(s.b, "basepri"):
        s.b.basepri = bp
    uc.ctl_flush_tb()


S0 = snap()


SB = (e.r32(0x38800F70) & 0xFFFFFFFF) + 0x56800 + 0xB000          # insert.c's bank (scan at + 4)
Q = 2                                                                # cell 0x02: row 0, column 2


def render(ed, force=()):
    """force: blocks where insert_tick's scan is set on the pad right after the edit (the tick, before the engine,
    then visits it in that very block: 1 edit in 16 on the unit)"""
    restore(S0)
    outs = []
    for b in range(NB):
        if b in ed:
            ed[b]()
        if b in force:
            uc.mem_write(SB + 4, struct.pack("<I", Q))
        assert s.step(gui=True), s.b.crashes
        o = np.frombuffer(s.out(), dtype="<i4").astype(np.int64)   # two buffers of 128 frames x 4 slots
        outs.append(np.hstack([o[:512].reshape(128, 4), o[512:].reshape(128, 4)]))
    return np.vstack(outs)


EDITS = {2: lambda: pset(0x02, 0x1C7, 3), 12: lambda: pset(0x02, 0x1C7, 0)}
ctrl = render({})
d = render(EDITS) - ctrl
heard = [ch for ch in range(8) if int(np.abs(d[:, ch]).max()) > 1_000_000]
check(f"the line is heard (output slots {heard})", len(heard) >= 2, heard)
dt = render(EDITS, force=(2, 12)) - render({}, force=(2, 12))
for ch, x, name in [(c, d[:, c], f"slot {c}") for c in heard] + [(c, dt[:, c], f"slot {c}, tick on the pad")
                                                                  for c in heard]:
    A = int(np.abs(x).max())
    nz = np.nonzero(x)[0]
    i0 = int(nz[0])
    head = int(np.abs(x[i0:i0 + 8]).max())
    print(f"  {name}: onset at frame {i0} (block {i0 // 128}), first frames {x[i0:i0 + 4].tolist()}, level {A}")
    check(f"{name}: it comes in faded (first 8 frames {head} <= 10 % of its level {A})", head <= A // 10, (head, A))
    steps = np.abs(np.diff(x))
    k = int(steps.argmax())
    print(f"  {name}: largest step {int(steps[k])} at frame {k} (block {k // 128})")
    check(f"{name}: no step anywhere, in or out (largest {int(steps[k])} <= 5 % of {A})", steps[k] <= A // 20,
          (int(steps[k]), k))
    mid = x[i0 + 128:i0 + 128 * 8]                            # the blocks between the two fades
    check(f"{name}: between the fades the line is added whole, every frame ({int(mid.min())}..{int(mid.max())} == {A})",
          len(mid) == 896 and int(mid.min()) == int(mid.max()) == A, (int(mid.min()), int(mid.max())))
    tail = int(np.abs(x[-256:]).max())
    check(f"{name}: and it is gone again by the end ({tail} <= 2 % of {A})", tail <= A // 50, tail)
    # the two fade blocks, frame by frame: in = A (i + 1) / 128, out = A (1 - (i + 1) / 128)
    ramp = A * np.arange(1, 129) / 128.0
    bi = i0 // 128
    bo = next((k for k in range(bi + 1, NB) if x[k * 128] != A), None)
    ei = float(np.abs(x[bi * 128:bi * 128 + 128] - ramp).max()) if i0 % 128 == 0 else float(A)
    eo = float(np.abs(x[bo * 128:bo * 128 + 128] - (A - ramp)).max()) if bo else float(A)
    tol = A * 6e-5                                           # the output's own rounding (measured 14 of 1,052,976);
    #                                                          a ramp one frame off is A / 128 (8,226) away
    check(f"{name}: the fade-in block (block {bi}) is the exact ramp A (i + 1) / 128 (largest difference {ei:.0f} <= "
          f"{tol:.0f})", ei <= tol, (bi, i0, ei))
    check(f"{name}: the fade-out block (block {bo}) is the exact ramp A (1 - (i + 1) / 128) (largest difference {eo:.0f}"
          f" <= {tol:.0f})", eo <= tol, (bo, eo))

# Input on with no edit (as a project load sets it: the pad's store written without the app's post, insert_tick
# switching the entry on one pad a block): the line goes in whole from its first block, as on the base (only an edit's
# switch is faded: a load's audio stays the base's to the bit)
STORE2 = APP + 0x1840 + Q * 0x30


def load_run(value, blocks=24, pre=None):
    restore(S0)
    if pre:
        pre()
    if value is not None:
        s.setting(STORE2, 0x1C7, value)                       # stock's store set (FUN_08093ecc), no post
    outs = []
    for _ in range(blocks):
        assert s.step(gui=True), s.b.crashes
        o = np.frombuffer(s.out(), dtype="<i4").astype(np.int64)
        outs.append(np.hstack([o[:512].reshape(128, 4), o[512:].reshape(128, 4)]))
    return np.vstack(outs)


dl = load_run(3) - load_run(None)
for ch in heard:
    y = dl[:, ch]
    nz = np.nonzero(y)[0]
    if not len(nz):
        check(f"load, slot {ch}: the line is heard", False, "silent")
        continue
    A = int(y[-1])
    j = int(nz[0])
    print(f"  load, slot {ch}: onset at frame {j} (block {j // 128}), first frames {y[j:j + 4].tolist()}, level {A}")
    check(f"load, slot {ch}: Input on with no edit (the tick's switch) goes in whole from its first frame, as on the base "
          f"(first block {int(y[j:j + 128].min())}..{int(y[j:j + 128].max())} == {A}, frame {j} a block start)",
          j % 128 == 0 and int(y[j:j + 128].min()) == int(y[j:j + 128].max()) == A != 0, (j, y[j:j + 4].tolist(), A))
# the input-on mark is an edit's only while it is fresh (insedit.c ins_input: used once, and stale after IN_ON_BLOCKS):
# (1) a mark left 40 blocks old (an edit's switch that never reached a block), then Input on with no edit (a load)
BLOCKS = 0x2400A58C                                                # stock's audio block count (insert.h)
IN_ON = SB + 8 + 16 * 76 + 16 * 8444 + 16 + 4 * Q                  # insedit.c's in_on[Q]
restore(S0)
pset(0x02, 0x1C7, 3)
mark_ok = e.r32(IN_ON) & 0xFFFF0000 == 0x494E0000                  # (the address: the edit's mark is there)


def stale():
    uc.mem_write(IN_ON, struct.pack("<I", 0x494E0000 | ((e.r32(BLOCKS) - 40) & 0xFFFF)))


ds = load_run(3, pre=stale) - load_run(None)
# (2) Input on by an edit (its fade-in uses the mark), then off and on again by the tick within 16 blocks (the store
# written with no post, insert_tick on the pad: as a load or a solo by the record): that switch is the tick's, whole
on3 = {2: lambda: pset(0x02, 0x1C7, 3), 5: lambda: s.setting(STORE2, 0x1C7, 0), 8: lambda: s.setting(STORE2, 0x1C7, 3)}
dr = render(on3, force=(5, 8)) - render({}, force=(5, 8))


# (3) Input on by an edit exactly 257 blocks after the line last went in (it went in on block 11, faded out on 12;
# the count moved on by 248 before block 20's edit, in both runs): an edit's switch, faded in like any other
def late_on():
    e.w32(BLOCKS, (e.r32(BLOCKS) + 248) & 0xFFFFFFFF)
    pset(0x02, 0x1C7, 3)


def late_ctl():
    e.w32(BLOCKS, (e.r32(BLOCKS) + 248) & 0xFFFFFFFF)


dw = render({2: EDITS[2], 12: EDITS[12], 20: late_on}) - render({20: late_ctl})
for ch in heard:
    A = int(np.abs(d[:, ch]).max())
    y = ds[:, ch]
    nz = np.nonzero(y)[0]
    j = int(nz[0]) if len(nz) else -1
    check(f"stale mark, slot {ch}: a 40-block-old input-on mark, then Input on with no edit: whole from its first frame "
          f"(first block {int(y[j:j + 128].min()) if j >= 0 else 0}..{int(y[j:j + 128].max()) if j >= 0 else 0})",
          mark_ok and j >= 0 and j % 128 == 0 and int(y[j:j + 128].min()) == int(y[j:j + 128].max()) == A,
          (mark_ok, j, A))
    y = dr[:, ch]
    blk = y[8 * 128:9 * 128]
    check(f"used once, slot {ch}: on by an edit (block 2), off and on by the tick (blocks 5, 8): block 8 whole from its "
          f"first frame ({int(blk.min())}..{int(blk.max())} == {A}), blocks 5-7 silent",
          int(blk.min()) == int(blk.max()) == A and not np.any(y[5 * 128:8 * 128]), (int(blk.min()), int(blk.max()), A))
    y = dw[:, ch]
    ramp = A * np.arange(1, 129) / 128.0
    ew = float(np.abs(y[20 * 128:21 * 128] - ramp).max())
    check(f"257 blocks, slot {ch}: Input on by an edit 257 blocks after the line last went in fades in like any edit "
          f"(block 20 off the ramp by {ew:.0f} <= {A * 6e-5:.0f}; an 8-bit block record read it as the block before: "
          "whole)", ew <= A * 6e-5 and not np.any(y[13 * 128:20 * 128]), ew)
# steady cost with the line on (no edit): bank 2's ins_input per block, its pad_block included (the block adds it whole)
if "ins_input" in e.sym:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_LR
    restore(S0)
    pset(0x02, 0x1C7, 1)                                       # (In 1+2 is added there since 2.12: test_input12.py has what it takes)
    for _ in range(4):
        assert s.step(gui=True), s.b.crashes
    IA, cnt = e.sym["ins_input"] & ~1, dict(n=0, on=0, ret=0, calls=0)

    def _count(u, a, size, d):
        if a == IA and not cnt["on"]:
            cnt.update(on=1, ret=u.reg_read(UC_ARM_REG_LR) & ~1, calls=cnt["calls"] + 1)
        if cnt["on"]:
            cnt["n"] += 1
            if a == cnt["ret"]:
                cnt["on"] = 0
    h = uc.hook_add(UC_HOOK_CODE, _count)
    assert s.step(gui=True), s.b.crashes
    uc.hook_del(h)
    check(f"cost: a steady block with In 1 on spends {cnt['n']} instructions in bank 2's ins_input ({cnt['calls']} "
          "call; added whole by insert.c add_input as before) <= 300", cnt["calls"] == 1 and cnt["n"] <= 300,
          (cnt["n"], cnt["calls"]))
print(f"\n{fails} FAIL")
sys.exit(1 if fails else 0)
