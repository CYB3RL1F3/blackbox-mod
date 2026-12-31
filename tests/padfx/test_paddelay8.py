"""The pad delay's Mode Off (padfx.h DM_OFF): the first of the five and where a pad starts. Whole firmware, noise at power-on, FZ + DN.
- a pad that never had a delay: Off; Send turned up stays silent, and the file says Off: loaded again, still Off (as is a pad with
  nothing but a slot on the delay); a .clip and COPY / PASTE carry it; a pad with settings of the filter alone: Off, nothing added;
- the files of 2.10's test build, whose "pdmode" counted from Normal (0..3) and was left out on Sync: the same Modes, with their
  slots, saved under the new name; with both names, the new one's;
- the sound: Off is Send at 0, sample for sample, on eight pads of four kinds: before the notes; put on under ringing repeats, which
  ring out at their own time and to their own sides; back on under them; and Off with the Filter On is the Filter alone;
- it costs nothing: with Off and Send up no pad is in use, the audio task's gate is shut, the screen's task asleep, and a block is
  instruction for instruction the one of the same pads with no delay; a slot on the Mode counts as a use, and opens it."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import pickle

from page2rig import cvalue
from padfxrig import *

u = Unit()
s = u.s
USED = cvalue("offsetof(struct pf, used)", "padfx.h")
KIND = [(0, 0), (1, 1), (2, 2), (3, 3), (0, None)]


def pad(k, at, slots=()):
    m, wav = KIND[k % 5]
    return m, {"samtrigtype": 1, "polymode": 2, **({"oscshape": 1} if wav is None else {}), **at}, list(slots), wav


said = lambda x, name: re.findall(rf' {name}="(\d+)"', x)

# ---- a pad that never had one, and its file
u.load(u.project({0: pad(0, {}), 1: pad(1, {}, [("pdsend", "lfo2", 0, 900)]), 2: pad(2, {"pfcutoff": 300, "pfilter": 1}, [("pfcutoff", "lfo2", 0, 500)]), 3: pad(3, {})}))
# (pad 1: a slot and no Mode, as 2.9 wrote it: on. The hand puts it Off below)
check("a pad that never had a delay holds nothing; one with settings of the filter alone neither", u.ours(0) == {} and u.ours(2) == {CUT: 300, FILT: 1}, (u.ours(0), u.ours(2)))
check("...its Mode is Off", DEF[HOW] == OFF and u.pf() <= 2 or u.val(0, HOW) == 0 == u.val(2, HOW), u.vals(0) if u.pf() > 2 else "")
u.turn(0, SEND, 800, steps=2)
u.turn(1, HOW, OFF, steps=2)
u.turn(3, FB, 700, steps=2)
want = [{SEND: 800, HOW: OFF}, {HOW: OFF}, {CUT: 300, FILT: 1}, {FB: 700, HOW: OFF}]
check("Send turned up, Feedback turned: the Mode is with them in the pad, Off", [u.ours(p) for p in range(4)] == want, [u.ours(p) for p in range(4)])
x = u.save()
check("the file says Off for the three, and nothing of the delay for the filter's pad", said(x, "pdtype") == ["0", "0", "0"] and said(x, "pdsend") == ["800"], (said(x, "pdtype"), said(x, "pdsend")))
u.load(x)
check("...loaded: still Off, the slot too", [u.ours(p) for p in range(4)] == want and len(u.slots(1)) == 1 and all(u.val(p, HOW) == 0 for p in range(4)), [u.ours(p) for p in range(4)])
c = u.clip_save(0)
check("a .clip of it, on the filter's pad: Off, its Send with it", u.clip_load(2, c) == 0 and u.ours(2) == want[0], (u.ours(2), c[-500:]))
u.screen(2)
u.msg(COPY, 0, steps=3)
u.msg(PASTE, 3, steps=3)
check("COPY, PASTE: the same", u.ours(3) == want[0], u.ours(3))

# ---- the test build's files
T1 = {4 * r + c: pad(c, {"pdsend": 500, **({} if v is None else {"pdmode": v}), **m}) for r, m in ((0, {}), (1, {"pfilter": 2})) for c, v in enumerate((0, None, 2, 3))}
T1[8] = pad(0, {"pdmode": 3})
T1[9] = pad(1, {"pdmode": 0, "pdtype": 0, "pdsend": 300})
T1[10] = pad(2, {"pdmode": 9, "pdsend": 300})
T1[11] = pad(3, {}, [("pdmode", "lfo2", 0, 700), ("pdtime", "lfo3", 1, 300)])
T1[12] = pad(0, {"pdmode": 2}, [("pdmode", "velocity", 2, -400)])
u.load(u.project(T1))
got = [u.ours(p).get(HOW) for p in range(13)]
check("the test build's files: Normal, Sync (left out), PingPong, PP Sync are the same Modes", got[:9] == [NORMAL, SYNCED, PINGPONG, PPSYNC] * 2 + [PPSYNC], got)
check("...with both names the new one's; out of its range: the last", got[9:11] == [None if u.ours(9).get(HOW) is None else OFF, PPSYNC], got)
sl = [u.slots(p) for p in (11, 12)]
check("...the slots on its Mode are on the Mode", [(a[0], a[2], a[3]) for a in sl[0]] == [(700, IDS[HOW], 0), (300, IDS[TIME], 1)] and [(a[0], a[2], a[3]) for a in sl[1]] == [(-400, IDS[HOW], 2)] and
      got[11:] == [SYNCED, PINGPONG], (sl, got[11:]))
x = u.save()
check("...saved: under the new name only", "pdmode" not in x and sorted(said(x, "pdtype")) == sorted(str(v or 0) for v in got), (said(x, "pdtype"), x.count("pdmode")))
u.load(x)
check("...loaded again: the same", [u.ours(p).get(HOW) for p in range(13)] == got and [u.slots(p) for p in (11, 12)] == sl, [u.ours(p) for p in range(13)])
old = c.replace(b' pdtype="0"', b' pdmode="2"')
check("...and a .clip of its", old != c and u.clip_load(5, old) == 0 and u.ours(5) == {SEND: 800, HOW: PINGPONG}, u.ours(5))

# ---- the sound, and what it costs
u.e.stubs.pop(u.sym["pfx_tick"] & ~1)           # (the sound part itself from here on)
u.uc.ctl_flush_tb()


def apart(jobs, wide=4):
    """each job in a process of its own, all from the state here (two in a row are not alike: stock's own voices start elsewhere)"""
    got, left = [], list(jobs)
    while left:
        now, left, run = left[:wide], left[wide:], []
        for job in now:
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                with os.fdopen(w, "wb") as o:
                    o.write(pickle.dumps(job()))
                os._exit(0)
            os.close(w)
            run.append((pid, r))
        for pid, r in run:
            with os.fdopen(r, "rb") as f:
                got.append(pickle.loads(f.read()))
            os.waitpid(pid, 0)
    return got


def play(at, hands={}, n=300):
    """eight pads, their settings at(k): notes at 4 and 170, off at 40; hands {block: what is turned}. -> the blocks' sound"""
    u.load(u.project({k: pad(k, at(k)) for k in range(8)}))
    u.steps(30)
    y = []
    for b in range(n):
        for k in range(8):
            if b in (4, 170):
                s.pad_msg(0x42, k >> 2, k & 3, 60, 100)
            if b == 40:
                s.pad_msg(0x43, k >> 2, k & 3, 60, 0)
            for i, v in hands.get(b, lambda k: ())(k):
                u.turn(k, i, v, steps=0)
        assert s.step(), s.b.crashes
        y.append(s.out())
    assert not s.b.wild, s.b.wild[:3]
    return y


DEL = lambda k: {"pdtype": 1 + k % 4, "pdtime": 60 + 9 * k, "pddiv": 1 + k % 5, "pdfeedback": 500 + 40 * k}
filt = lambda k: {"pfilter": k // 3, "pfcutoff": 500}
at = lambda k: {**DEL(k), **filt(k), "pdsend": 800}
OFF_, ZERO = lambda k: ((HOW, OFF),), lambda k: ((SEND, 0),)
ring, off, zero, plain, a, b, a2, b2 = apart([
    lambda: play(at), lambda: play(lambda k: {**at(k), "pdtype": 0}), lambda: play(lambda k: {**at(k), "pdsend": 0}), lambda: play(filt),
    lambda: play(at, {60: OFF_}), lambda: play(at, {60: ZERO}),
    lambda: play(at, {60: OFF_, 90: lambda k: ((HOW, 1 + k % 4),)}), lambda: play(at, {60: ZERO, 90: lambda k: ((SEND, 800),)})])
part = lambda x, y: next((i for i, (v, w) in enumerate(zip(x, y)) if v != w), None)
check("Off from the start: Send at 0, sample for sample (and the delays are heard when on)", off == zero != ring, (part(off, zero), part(zero, ring)))
check("...and with no delay in the file", off == plain, part(off, plain))
check("Off under ringing repeats: Send at 0, sample for sample: they ring out at their own time, the next note has none",
      a == b and part(a, ring) >= 60 and part(a, plain) < 60 and a[62:] != plain[62:], (part(a, b), part(a, ring), part(a, plain)))
check("...and on again under them", a2 == b2 and part(a2, a) >= 90, (part(a2, b2), part(a2, a)))


def cost(at, slots=(), n=60):
    """(the audio task's instructions of n blocks with three chords, after a rest of 60 frames; of 32 before them; pads in use, the gate,
    asleep; the highest Mode in 700 blocks more). 32: a rest goes round in 16 blocks (stock's scans of the pads, 330 instructions more in
    7 of them), so that a load that ends a block sooner than another makes no difference"""
    u.count_on()
    u.load(u.project({k: pad(k, at, slots) for k in range(8)}))
    u.steps(166)
    was = u.tot
    u.steps(32)
    idle, was = u.tot - was, u.tot
    for b in range(n):
        if b % 20 == 0:
            for k in range(8):
                s.pad_msg(0x42, k >> 2, k & 3, 60, 100)
        u.steps(1)
    f, tot, top = u.pf(), u.tot - was, 0
    state = u.r16(f + USED) if f > 2 else 0, u.r8(u.j3() + u.header("J3_FXS") + 15), f <= 2 or u.r32(u.j3() + J3_PF) & 1
    for _ in range(700 if slots else 0):                   # (an LFO at its own rate: a turn and more)
        u.steps(1)
        top = max(top, u.val(0, HOW))
    return tot, idle, state, top


# (held: three settings of the filter, which is Off: a note reads its pad's settings, some instructions for each, whatever they are)
none, held, quiet, on = apart([lambda: cost({}), lambda: cost({"pfcutoff": 300, "pfres": 700, "pfmode": 2}),
                               lambda: cost({"pdsend": 800, "pdtype": 0, "pdfeedback": 700}), lambda: cost({"pdsend": 800, "pdtype": 0}, [("pdtype", "lfo2", 0, 1000)])])
check("Off with Send up: no pad in use, the gate shut, the screen's task asleep", quiet[2] == (0, 0, 1), quiet)
check("...a block at rest is, instruction for instruction, the one with no delay", quiet[1] == none[1], (none[1], quiet[1]))
check("...with notes the one of a pad that holds as many settings", quiet[0] == held[0] and quiet[0] - none[0] <= 60 * 20, (none[0], held[0], quiet[0]))
check("a slot on the Mode is a use", on[2][:2] == (0xFF, 1), on)
check("...and takes it through the Modes from Off", on[3] == 4, on)
print(f"(audio task, a block: no delay {none[0] / 60:.0f} instructions, Off with Send up {quiet[0] / 60:.0f}, an LFO on the Mode {on[0] / 60:.0f})")
check("no crash, no wild read", not s.b.crashes and not s.b.wild, (s.b.crashes, s.b.wild[:3]))
done()
