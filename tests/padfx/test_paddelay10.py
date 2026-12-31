"""The delay's Mode turned by its knob while repeats ring (2.11: page2.c turning, padfx_dsp.c turned). The knob goes through the Modes one by one, Off
Normal Sync PingPong PP Sync: 2.10's repeats took the Time of each it passed. They keep the one they had when the turn began, their side too,
and take the Mode the knob rests on a quarter of a second after its last count.
- The whole firmware, Main+ on the screen, its real encoder: Sync to Off, the output's bytes are those of nobody turning; in two halves with
  a pause between, the same; Sync to Normal, the new time comes 250 ms after the last count. The knob's own value and the setting go at once.
- The stage alone, the byte page2.c writes written as it would: the times between the repeats, quick turns and slow ones, up and down the
  list; Off feeds the delay no more at once; the page left in the middle of a turn holds nothing longer than that quarter of a second.
- Not the knob (a slot, a CC, a paste, a load), or a pad nothing rings on: every Mode at once, as before.
NOT run: how long a quarter of a second feels under the hand.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import multiprocessing as mp
import os
import pickle
import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1

import page2rig
from page2rig import cvalue
import pdrig
from pdrig import FS, N, O, T, Mod, check, finish, place

OFF, NORMAL, SYNC, PING, PPSYNC = range(5)
MODES = [dict(off=1), dict(off=0, free=1, ping=0), dict(off=0, free=0, ping=0), dict(off=0, free=1, ping=1), dict(off=0, free=0, ping=1)]
HOW, TURN = cvalue("offsetof(struct pfx_state, how)", "padfx_dsp.h"), cvalue("offsetof(struct pfx_state, turn)", "padfx_dsp.h")      # (2.10: no turn, 0)
REST, LONG, SHORT = 250, 500, 335                          # ms: the knob's rest; Sync's 1/4 at 120; Normal's Time
ms = lambda t: round(t * FS / 1000 / N)                    # in blocks


# ---- the stage alone
def ring(start, moves, notes=(0,), knob=True, left=None, secs=3.4):
    """a pad with Mode `start`, a click at each of `notes`; the knob comes to Mode m at t for (t, m) in moves, its counts from 100 ms before the
    first to 50 ms after the last. knob False: the settings alone. left: the page is left then -> (the sound, the time the line is read
    at, block by block)"""
    m = Mod()
    m.set(0, sync=T["1/4"], time=place(SHORT), fb=.7, send=.9, **MODES[start])
    at, clicks, out, gap = {ms(t): k for t, k in moves}, {ms(t) for t in notes}, [], []
    a, z = (moves[0][0] - 100, moves[-1][0] + 50) if moves else (1e9, 0)
    for _ in range(4):                                      # (on, and silent: the Send comes up over its first block)
        m.block(0, np.zeros(N, np.float32), np.zeros(N, np.float32))
    for b in range(ms(secs * 1000)):
        now = b * N * 1000 / FS
        if b in at:
            m.set(0, **MODES[at[b]])
        if TURN and knob and now >= a and b % 6 == 0 and (left is None or now < left):          # a frame of the screen (page2.c turning)
            ago = now - min(now, z)
            if ago < REST:
                m.uc.mem_write(m.PF + O["st"] + TURN, bytes([int(REST - ago) * 3 // 8 + 1]))
        x = np.zeros(N, np.float32)
        if b in clicks:
            x[:4] = [.5, .9, .5, .2]
        out.append(m.block(0, x, x.copy()))
        gap.append(m.st(0, "gap", 4) * 1000 // FS)
    return np.concatenate(out, 1), gap


def apart(y):
    """ms between the sounds of y"""
    a, at, i, w = np.abs(y).max(0), [], 0, int(.06 * FS)
    while (k := np.flatnonzero(a[i:] > .002)).size:
        k = i + k[0]
        k += int(np.argmax(a[k:k + w]))
        at.append(round(k * 1000 / FS))
        i = k + w
    return [b - a for a, b in zip(at, at[1:])]


same = lambda a, b: a[0].tobytes() == b[0].tobytes()
near = lambda got, want, by=2: len(got) >= len(want) and all(abs(g - w) <= by for g, w in zip(got, want))
moved = lambda r, b0=0: next((round(b * N * 1000 / FS) for b in range(b0 + 1, len(r[1])) if r[1][b] != r[1][b - 1]), None)       # when its time changes


def to_off():
    y = ring(SYNC, [])
    return [(f"Sync, nobody turns: a repeat every {LONG} ms", near(apart(y[0]), [LONG] * 5), apart(y[0]))] + [
        (f"Sync to Off through Normal, {n}: the bytes of nobody turning", same(r := ring(SYNC, mv), y), apart(r[0]))
        for n, mv in (("a step in 120 ms", [(1100, NORMAL), (1220, OFF)]), ("400 ms a step", [(1100, NORMAL), (1500, OFF)]))] + [
        ("Off to Sync again through Normal while it rings: the same", same(r := ring(SYNC, [(900, OFF), (1500, NORMAL), (1620, SYNC)]), y), apart(r[0]))]


def pp_to_off():
    y = ring(PPSYNC, [])
    r = ring(PPSYNC, [(1100, PING), (1160, SYNC), (1220, NORMAL), (1280, OFF)])
    return [("PP Sync to Off through the three others: the bytes of nobody turning, side by side", same(r, y) and abs(y[0][0] - y[0][1]).max() > .3, apart(r[0]))]


def off_at_once():
    y, r = ring(SYNC, []), ring(SYNC, [(1100, NORMAL), (1160, OFF)], notes=(0, 1240))
    d, b = np.abs(r[0] - y[0]).max(0), ms(1240) * N
    return [("Off, 80 ms later a new sound: heard, and not one repeat of it", d[b:b + 4].max() > .4 and max(d[:b].max(), d[b + 4:].max()) < 1e-6, (d[:b].max(), d[b + 4:].max()))]


def rests():
    r = ring(SYNC, [(1100, NORMAL)])
    t = moved(r, ms(900))
    s = ring(SYNC, [(1100, PING), (1200, PPSYNC)])
    f = ring(NORMAL, [(1100, SYNC)])
    return [(f"Sync to Normal, and stays: {REST} ms after the last count its Time", REST - 6 <= t - 1150 <= REST + 20 and near(apart(r[0])[:2], [LONG] * 2)
             and near(apart(r[0])[-2:], [SHORT] * 2), (t, apart(r[0]))),
            ("Normal to Sync, and stays: the same", REST - 6 <= moved(f, ms(900)) - 1150 <= REST + 20 and near(apart(f[0])[-2:], [LONG] * 2), (moved(f, ms(900)), apart(f[0]))),
            ("Sync to PP Sync through PingPong: every repeat on its time", near(apart(s[0]), [LONG] * 5), apart(s[0]))]


def page_left():
    r = ring(SYNC, [(1100, NORMAL)], left=1130)
    t = moved(r, ms(900))
    return [("the page left in the middle of a turn: the hold ends by itself", REST - 20 <= t - 1130 <= REST + 6 and near(apart(r[0])[-2:], [SHORT] * 2), (t, apart(r[0])))]


def not_the_knob():
    r = ring(SYNC, [(1100, NORMAL), (1220, OFF)], knob=False)
    t = moved(r, ms(900))
    return [("not the knob (a slot, a CC, a paste): each Mode at once, the repeats go to Normal's Time", abs(t - 1100) <= 6 and near(apart(r[0])[:2], [LONG] * 2)
             and near(apart(r[0])[-2:], [SHORT] * 2), (t, apart(r[0])))]


def nothing_rings():
    a, b = (ring(OFF, [(100, NORMAL), (220, SYNC)], notes=(160,), knob=k) for k in (True, False))
    return [("nothing rings: Off to Sync, a note on the way, is what it is without the knob", same(a, b) and near(apart(a[0])[-3:], [LONG] * 3), apart(a[0]))]


def two_turns():
    """a note on the way of a first turn, PP Sync to Off; 1.1 s later, while its repeats ring, a second one, Off to Sync through Normal"""
    m, moves, last, gap = Mod(), {ms(100): PING, ms(200): SYNC, ms(300): NORMAL, ms(400): OFF, ms(1500): NORMAL, ms(1620): SYNC}, -1e9, []
    m.set(0, sync=T["1/4"], time=place(SHORT), fb=.8, send=.9, **MODES[PPSYNC])
    for b in range(ms(2100)):
        now = b * N * 1000 / FS
        if b in moves:
            m.set(0, **MODES[moves[b]])
            last = now
        if TURN and (b % 6 == 0 or b in moves) and now - last < REST:
            m.uc.mem_write(m.PF + O["st"] + TURN, bytes([int(REST - (now - last)) * 3 // 8 + 1]))
        x = np.zeros(N, np.float32)
        if b == ms(150):
            x[:4] = [.5, .9, .5, .2]
        m.block(0, x, x.copy())
        gap.append(m.st(0, "gap", 4) * 1000 // FS)
    t = [round(b * N * 1000 / FS) for b in range(ms(1450), len(gap)) if gap[b] != gap[b - 1]]
    return [(f"a second turn while the first one's repeats ring: held as well, {REST} ms after its last count", bool(t) and REST - 6 <= t[0] - 1620 <= REST + 20, t[:4])]


# ---- the whole firmware: Main+ on the screen, the encoder
def turn(u, plan, total=1750):
    """the hand: (from, Mode it goes to), 2.5 counts a ms -> (the output's sum, when the knob's Mode, the repeats' and their time changed)"""
    s, now = u.s, lambda: u.s.blocks * N * 1000 // FS
    u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, n, _: uc.reg_write(UC_ARM_REG_R1, now()), begin=0x0808B044, end=0x0808B044)      # HAL_GetTick's answer there
    u.uc.ctl_flush_tb()
    st = lambda: (u.r32(u.j3 + O["j3pf"]) & ~1) + O["st"]
    t0, k, plan, h, log = now(), 0, list(plan), hashlib.sha256(), []
    s.pad_msg(0x42, 0, 0, 60, 100)
    while (t := now() - t0) < total:
        if plan and t >= plan[0][0] and k % 6 == 0:
            if (v := u.vals()[7]) == plan[0][1]:
                plan.pop(0)
            else:
                u.turn(3, 40 if v < plan[0][1] else -40)
        if k == ms(200):
            s.pad_msg(0x43, 0, 0, 60, 0)
        assert s.step(gui=k % 6 == 0), s.b.crashes
        h.update(s.out())
        k += 1
        x = u.vals()[7], u.r8(st() + HOW) & 7, u.r32(st() + O["gap"])                  # (the time: in 1/128 of a frame)
        if not log or x != log[-1][1:]:
            log.append((t, *x))
    return h.hexdigest()[:12], log, plan


def firmware():
    page2rig.KINDS["sample"] = (0, 0, 0, (("pdsend", 900), ("pdtype", SYNC), ("pdfeedback", 700), ("pddiv", T["1/4"]), ("pdtime", place(SHORT))), 1)
    u = page2rig.Unit()
    u.show("sample", 0, 1)
    u.on(u.knob(7))
    assert u.vals()[7] == SYNC, u.vals()
    jobs, got = [[], [(900, OFF)], [(900, NORMAL), (1060, OFF)], [(900, NORMAL)]], []
    while jobs:                                             # two at a time, each from the same moment
        run = []
        for j in jobs[:2]:
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                try:
                    o = turn(u, j)
                except BaseException as ex:  # noqa: BLE001
                    o = f"{type(ex).__name__} {ex}"
                with os.fdopen(w, "wb") as f:
                    f.write(pickle.dumps(o))
                os._exit(0)
            os.close(w)
            run.append((pid, r))
        jobs = jobs[2:]
        for pid, r in run:
            with os.fdopen(r, "rb") as f:
                got.append(pickle.loads(f.read()))
            os.waitpid(pid, 0)
    still, off, halves, normal = got
    at = lambda g, i, v: next((x[0] for x in g[1] if x[0] > 800 and x[i] == v), None)
    knob, to = at(normal, 1, NORMAL), next((x[0] for x, y in zip(normal[1][1:], normal[1]) if x[0] > 800 and x[3] != y[3]), 0)
    return [("the firmware, the encoder from Sync to Off: it stops on Off, past Normal", at(off, 1, OFF) and at(off, 1, NORMAL) and not off[2], off[1:]),
            ("...the output is that of nobody turning, byte for byte", off[0] == still[0], (off[0], still[0], [x for x in off[1] if x[0] > 800][:3])),
            ("...a pause on Normal on the way: the same", at(halves, 1, OFF) and halves[0] == still[0], (halves[0], still[0], [x for x in halves[1] if x[0] > 800][:3])),
            (f"...to Normal, where it stays: the repeats' new time {to - knob if knob and to else '-'} ms after the knob says Normal",
             knob and REST - 20 <= to - knob <= REST + 40 and normal[1][-1][3] == SHORT * FS // 1000 * 128, [x for x in normal[1] if x[0] > 800][:6])]


def one(name):
    try:
        return globals()[name]()
    except Exception as ex:  # noqa: BLE001
        import traceback
        return [(f"{name}: {type(ex).__name__} {ex}", False, traceback.format_exc()[-700:])]


if __name__ == "__main__":
    with mp.get_context("spawn").Pool(2) as few, mp.get_context("spawn").Pool(1) as big:
        fw = big.map_async(one, ["firmware"])
        for r in few.imap(one, ["to_off", "pp_to_off", "off_at_once", "rests", "page_left", "not_the_knob", "nothing_rings", "two_turns"]):
            for x in r:
                check(x[0], bool(x[1]), "" if x[1] else x[2])
        for x in fw.get()[0]:
            check(x[0], bool(x[1]), "" if x[1] else x[2])
    finish()
