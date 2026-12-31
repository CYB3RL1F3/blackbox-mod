"""The delay's Mode Off beside what can bring it on (padfx.h pf_sends, padfx_dsp.c by_note), the whole firmware running:
 1. VEL on the Mode, from Off: a note's own velocity gives its Mode from the note's first block on, sample for sample as a pad with that
    Mode; nothing with Send at 0, nor VEL on Send with the Mode Off; VEL on both, from Off and 0.
 2. Off pads beside one whose delay is in use: their Send up is their Send at 0, sample for sample, and costs no more.
Not checked: cycles, caches, how it sounds on the unit."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import pickle
import select

from padfxrig import *

KIND = [(0, 0), (1, 1), (2, 2), (3, 3), (0, None)]


def pad(k, at, slots=()):
    m, wav = KIND[k % 5]
    return m, {"samtrigtype": 1, "polymode": 2, **({"oscshape": 1} if wav is None else {}), **at}, list(slots), wav


u = Unit()
s = u.s
u.e.stubs.pop(u.sym["pfx_tick"] & ~1, None)
u.uc.ctl_flush_tb()
VEL = lambda what, sl=0: (what, "velocity", sl, 1000)


def children(f, jobs, wide=4):
    """f(*job) for each job, in a process of its own (the same past for each), `wide` at once -> their results in order"""
    out, live, left = {}, {}, list(enumerate(jobs))
    while left or live:
        while left and len(live) < wide:
            i, job = left.pop(0)
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                try:
                    o = f(*job)
                except BaseException as e:  # noqa: BLE001
                    o = f"{type(e).__name__} {e}"
                with os.fdopen(w, "wb") as h:
                    h.write(pickle.dumps(o))
                os._exit(0)
            os.close(w)
            live[r] = (i, pid)
        for r in select.select(list(live), [], [])[0]:
            i, pid = live.pop(r)
            with os.fdopen(r, "rb") as h:
                out[i] = pickle.loads(h.read())
            os.waitpid(pid, 0)
            assert not isinstance(out[i], str), out[i]
    return [out[i] for i in range(len(jobs))]


# ---- 1: a note's velocity on the Mode
def notes(slots, at, vel):
    """five kinds of pads, a note in block 3, its end in 50, another in 70: (the sound, the Modes, the Sends while the first one sounds)"""
    u.load(u.project({k: pad(k, {**at, "pdfeedback": 600, "pdtime": 20, "pddiv": 0}, slots) for k in range(5)}))
    while s.blocks % 500:
        assert s.audio_block(), s.b.crashes
    y, how, send = [], None, None
    for b in range(110):
        if b in (3, 70):
            for k in range(5):
                s.pad_msg(0x42, k >> 2, k & 3, 60, vel)
        if b == 50:
            for k in range(5):
                s.pad_msg(0x43, k >> 2, k & 3, 60, 0)
        u.steps(1)
        y.append(s.out())
        if b == 45:
            how, send = [int(u.val(k, HOW)) for k in range(5)], [round(u.val(k, SEND) * 1000) for k in range(5)]
    assert not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3])
    return y, how, send


differ = lambda a, b: [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
OFF0, UP = {"pdtype": 0, "pdsend": 0}, {"pdtype": 0, "pdsend": 800}
LOUD = 900                                                      # (as hard as a note goes: VEL + 28 % a slot)
SLOTS = [[VEL("pdtype", i) for i in range(n)] for n in (1, 2, 3)]
quiet, one, two, three, m0, s0, both = children(notes, [([], OFF0, LOUD), *((k, UP, LOUD) for k in SLOTS), (SLOTS[0], OFF0, LOUD), ([VEL("pdsend")], OFF0, LOUD),
                                                       ([VEL("pdsend"), VEL("pdtype", 1), VEL("pdtype", 2)], OFF0, LOUD)])
got = (one, two, three, both)
want = children(notes, [([], {"pdtype": how[0], "pdsend": 800 if g is not both else send[0]}, LOUD) for g in got for _, how, send in (g,)])
for n, g, w, mode in zip((1, 2, 3), got, want, (NORMAL, SYNCED, PINGPONG)):
    d = differ(g[0], w[0])
    check(f"VEL in {n} of the Mode's slots, from Off: every pad on {HOWS[mode]}, its sound that Mode's from the note's first block", g[1] == [mode] * 5 and not d and g[0] != quiet[0],
          (g[1], d[:5], len(d)))
check("VEL on the Mode, Send at 0: nothing", m0[0] == quiet[0])
check("VEL on Send, the Mode Off: nothing", s0[0] == quiet[0])
d = differ(both[0], want[3][0])
check(f"VEL on both, from Off and 0: {HOWS[both[1][0]]} and {both[2][0] / 10:.1f} %, from the first block", both[1] == [SYNCED] * 5 and len(set(both[2])) == 1 and both[2][0] > 100 and not d and
      both[0] != quiet[0], (both[1:], d[:5]))

# ---- 2: Off pads beside a pad in use
AT = {"pdtype": 0, "pdsend": 800, "pdfeedback": 600, "pdtime": 20, "pddiv": 0}
u.load(u.project({0: pad(0, {**AT, "pdtype": 2}), **{k: pad(k, AT) for k in range(1, 5)}}))
u.steps(20)


def play(send):
    for k in range(1, 5):
        u.turn(k, SEND, send, steps=0)
    u.steps(60)
    n = [0]
    count = u.uc.hook_add(UC_HOOK_BLOCK, lambda uc, a, size, _: s.running is None and n.__setitem__(0, n[0] + size))
    u.uc.ctl_flush_tb()
    y = []
    for b in range(80):
        if b % 20 == 0:
            for k in range(5):
                s.pad_msg(0x42, k >> 2, k & 3, 60, 100)
        u.steps(1)
        y.append(s.out())
    u.uc.hook_del(count)
    return n[0] / 80, y, [u.val(k, SEND) for k in range(5)]


a, b, off = children(play, [(700,), (0,), (700,)])
check("one pad on Sync, four Off: their Send up is their Send at 0, sample for sample", a[1] == b[1] and a[2][1:] == [.7] * 4 and b[2][1:] == [0] * 4 and any(map(any, a[1])), (a[2], b[2]))
check(f"...and costs no more ({a[0] - b[0]:+.0f} bytes of code run a block, of {b[0]:.0f})", abs(a[0] - b[0]) < 40 and off[0] == a[0], (a[0], b[0], off[0]))
check("no crash", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
