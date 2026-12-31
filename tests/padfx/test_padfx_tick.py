"""Main+'s filter and delay, the pass before each audio block (2.11, padfx_dsp.c pfx_tick): a pad that is on, silent for two blocks and that
nobody wrote to (struct pf's `dirty`) is not looked at. The same image with every pad looked at in every block (`dirty` all ones before each
of them) is what it was before: each block the same.
- The stage alone: sixteen pads, every setting, sounds that come and go, inserts and their Input switched, dropped repeats: what
  each pad gives, its marks for the insert, which pads run, DELAY FULL.
- The whole firmware, noise at power-on: the knobs, the insert's page, slots put on, notes, COPY / PASTE / CUT / CLEAR, a pad's Mode, another
  project, and settings that change on a silent pad a breath before its note: the engine's output, which pads run, their marks, block by block.
- Both see a change that is not told: one in four in the first, none told in the second (there in the marks: with these hands it is not heard).
- What it is for: the pass over sixteen silent pads with their Filter On, in instructions.
NOT run: the screen's task cutting the audio's between two instructions of it (`dirty` is written with atomic ors, before and after the values).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import multiprocessing as mp
import os
import pickle
import random
import struct

import numpy as np

import fwrig
from page2rig import cvalue

DIRTY = cvalue("offsetof(struct pf, dirty)", "padfx.h")
if not DIRTY:
    print("FAIL a silent pad is left alone until it is told (struct pf has no `dirty`)")
    sys.exit(1)
import pdrig  # noqa: E402
O = pdrig.O
from padfxrig import CLR, COPY, CUT_, FILT, HOW, PASTE, P_MODE, SEND, SET, TOP  # noqa: E402
from test_padfx_gate import KIND, LFO2, LFO3, SEQ1, VEL, Way  # noqa: E402

BLOCKS, INS, INPUT, STOP_ALL = 800, 0x1B6, 0x1C7, 0x0804C714
fails = 0


def check(label, ok, detail=""):
    global fails
    fails += not ok
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:600]}]"), flush=True)


# ---- the stage alone (pdrig.Mod: its tick tells which pads' settings changed, as padfx.c read_pad does)
def play(a):
    """-> a sum for each block"""
    seed, every, miss = a
    r, lost, m = np.random.default_rng(seed), np.random.default_rng(seed + 99), pdrig.Mod()
    at = m.PF + DIRTY
    snd, on, out = [r.uniform(-.7, .7, pdrig.N).astype(np.float32) for _ in range(8)], [0] * 16, []
    for b in range(BLOCKS):
        for q in range(16):
            if r.random() < .012:
                k, v = r.integers(0, 8), dict(m.v[q])
                v.update([dict(filt=int(r.integers(0, 3))), dict(cut=int(r.integers(0, 1001)) / 1000), dict(send=float(r.choice([0, 0, .6, .9]))),
                          dict(off=int(r.integers(0, 2))), dict(free=int(r.integers(0, 2)), ping=int(r.integers(0, 2))), pdrig.DEFAULT][max(0, k - 2)])
                if v != m.v[q]:
                    m.v[q] = v
                    if miss and lost.random() < .25:
                        m.told[q] = dict(v)
            on[q] = (0 if on[q] else int(r.integers(1, 60))) if r.random() < .03 else max(0, on[q] - 1)
            if r.random() < .004:
                m.insert(q, ins=int(r.choice([0, 0, 1, 2, 3])), input=int(r.choice([0, 0, 0, 1])))
                m.e.call("pfx_look", m.BLOCK, q)                      # (insedit.c ins_refresh, whose settings are read again)
        if r.random() < .02:
            m.drop(int(r.integers(1, 1 << 16)))
        if every:
            m.uc.mem_write(at, b"\xff\xff")
        m.tick()
        h = hashlib.sha256(struct.pack("<II", m.have, m.full))
        for q in range(16):
            rings = m.live(q)
            own = bool(m.call("insert_on", m.PAD))
            h.update(m.marks(q) + bytes([rings, own]))
            if own and (on[q] or rings):
                x = snd[(q + b) % 8] if on[q] else np.zeros(pdrig.N, np.float32)
                h.update(m.run(q, x, x if q & 1 else None).tobytes())
        out.append(h.digest()[:8])
    return out


def cost(_):
    """pfx_tick's instructions with sixteen silent pads On: looked at all, and not"""
    m, got = pdrig.Mod(), []
    for q in range(16):
        m.set(q, filt=pdrig.ON, cut=.5)
    for _ in range(40):
        m.tick()
    m.count()
    for d in (b"\xff\xff", b"\0\0"):
        m.clock += 1
        m.e.w32(0x2400A58C, m.clock)
        m.uc.mem_write(m.PF + DIRTY, d)
        m.n = 0
        m.call("pfx_tick", m.ENG, m.PF)
        got.append(m.n)
    return got, m.have


# ---- the whole firmware
def project(u, seed):
    r = random.Random(seed)
    pads = {}
    for p in range(16):
        mode, at, wav = KIND[p % 6]
        at = {"samtrigtype": 1, "polymode": 2, **at, "pfcutoff": r.randrange(200, 1001), "pfilter": (1, 1, 2, 0)[p % 4], "pdtype": 1 + p % 4,
              "pdsend": 700 if p % 4 == 2 else 0, "pddiv": p % 3, "pdfeedback": 500, "insfx": (0, 0, 0, 1, 2)[p % 5]}
        pads[p] = (mode, at, [], wav)
    return u.project(pads)


def hands(u, seed):
    r = random.Random(seed)
    for n in range(70):
        p, w = r.randrange(16), r.random()
        if w < .2:                                         # a pad on and silent: something changes, its note in the same breath or after
            u.s.call(STOP_ALL, fwrig.ENGINE)            # (every voice ends)
            u.turn(p, FILT, 1, steps=5)
            now = r.choice((0, 0, 1, 4))
            if r.random() < .5:                             # (its insert's settings written again: the mark the stage runs by goes with them)
                u.msg(SET, p, INS, r.randrange(4), steps=now)
            else:
                u.turn(p, *r.choice(((FILT, 0), (FILT, 2), (SEND, 800), (HOW, 0))), steps=now)
            u.note(p)
        elif w < .40:
            u.note(p, r.random() < .7, r.randrange(48, 72))
        elif w < .66:
            k = r.choice((FILT, FILT, FILT, SEND, SEND, HOW, *range(9)))
            u.turn(p, k, r.randrange(TOP[k] + 1), steps=0)
        elif w < .78:
            u.msg(SET, p, *((INS, r.randrange(4)) if r.random() < .8 else (INPUT, r.randrange(2))), steps=0)
        elif w < .85:
            u.slot(p, *r.choice(((0, LFO2, 700), (FILT, LFO3, 1000), (SEND, VEL, 900), (1, SEQ1 | 1, 500), (FILT, VEL, 0), (0, LFO2, 0))))
        elif w < .92:
            u.msg(r.choice((COPY, PASTE, PASTE, CUT_, CLR)), p, steps=0)
        elif w < .94:
            u.msg(SET, p, P_MODE, r.randrange(4), steps=0)
        else:
            for q in range(16):
                u.note(q, 0)
            u.steps(r.choice((10, 20, 40)))
        u.steps(r.choice((0, 0, 1, 1, 2, 3)))
        if n == 48:
            u.load(u.OTHER, 30)
    u.steps(10)


def child(u, seed, way):
    """in a process of its own: before each block `dirty` as it is, or all ones, or none"""
    block = u.s.audio_block

    def audio(count=400_000_000):
        f = u.pf()
        if way and f > 2:
            u.w16(f + DIRTY, 0xFFFF if way == "all" else 0)
        return block(count)
    u.s.audio_block = audio
    ins, bank = u.r32(0x38800F70) + 0x56800 + 0xB000, []
    look = u.s.audio_block

    def after(count=400_000_000):
        ok, f = look(count), u.pf()
        if f > 2:                                           # which pads run, DELAY FULL; each pad's marks for the insert (pdrig.State.marks)
            bank.append(bytes(u.uc.mem_read(f + O["have"], 4)) + bytes(u.uc.mem_read(f + O["full"], 2)) + b"".join(
                bytes(u.uc.mem_read(ins + 8 + q * O["ins_set"], 3)) + bytes(u.uc.mem_read(ins + 8 + 16 * O["ins_set"] + q * O["ins_state"] + 3, 1))
                for q in range(16)))
        return ok
    u.s.audio_block = after
    u.heard.clear()
    hands(u, seed)
    return list(u.heard), bank, u.s.b.crashes, u.s.b.wild[:3]


def boot():
    u = Way("as it is")
    u.OTHER = project(u, 2)
    u.load(project(u, 1))
    u.screen(2)
    return u


def firmware(u):
    """each seed and way in a process of its own from the same moment, three at a time -> {(seed, way): ...}"""
    out = {}
    jobs = [(s, w) for s in (1, 2) for w in ("", "all")] + [(1, "none")]
    while jobs:
        now, jobs, run = jobs[:3], jobs[3:], []
        for j in now:
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                try:
                    got = child(u, *j)
                except BaseException as ex:  # noqa: BLE001
                    got = [], [], f"{type(ex).__name__} {ex}", u.s.b.crashes
                with os.fdopen(w, "wb") as o:
                    o.write(pickle.dumps(got))
                os._exit(0)
            os.close(w)
            run.append((j, pid, r))
        for j, pid, r in run:
            with os.fdopen(r, "rb") as f:
                out[j] = pickle.loads(f.read())
            os.waitpid(pid, 0)
    return out


differ = lambda a, b: [i for i, (x, y) in enumerate(zip(a, b)) if x != y] + ["length"] * (len(a) != len(b))
if __name__ == "__main__":
    pool = mp.get_context("spawn").Pool(3)
    c = pool.map_async(cost, [0])
    got = pool.map_async(play, [(s, e, 0) for s in (0, 1) for e in (1, 0)] + [(0, 0, 1)], chunksize=1)
    unit = boot()
    (whole, still), have = c.get()[0]
    got = got.get()
    pool.close()
    pool.join()
    fw = firmware(unit)
    for s in (0, 1):
        d = differ(got[2 * s], got[2 * s + 1])
        check(f"the stage alone, random {s + 1}: {BLOCKS} blocks of sixteen pads as with every pad looked at", not d, (len(d), d[:5]))
    check("...one change in four not told: seen", differ(got[0], got[4]))
    print("pfx_tick, sixteen silent pads with their Filter On:", still, "instructions, every pad looked at:", whole)
    check("their pass costs next to nothing", have == 0xFFFF and still <= 260 and whole > 3 * still, (hex(have), still, whole))
    for s in (1, 2):
        a, b = fw[s, ""], fw[s, "all"]
        d, e = differ(a[0], b[0]), differ(a[1], b[1])
        check(f"the whole firmware, random hands {s}: {len(a[0])} blocks as with every pad looked at, sound and marks", a[0] and a[1] and not d and not e and
              not any(a[2:] + b[2:]), (len(d), d[:5], len(e), e[:5], a[2:], b[2:]))
    a, c = fw[1, ""], fw[1, "none"]
    print("nothing told:", len(differ(a[1], c[1])), "blocks have other marks,", len(differ(a[0], c[0])), "sound otherwise")
    check("...nothing told: seen", c[0] and differ(a[1], c[1]), c[2:])
    print(f"{fails} failure(s)")
    sys.exit(1 if fails else 0)
