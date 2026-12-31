"""CYBER2.8, .seq files (src/seqs/seqfile.c): the exchange of a sequence that plays, at real tempos.

The whole firmware runs (seqrig.py). Every note-on and note-off the sequencer gives is recorded with its sample. The
reference is a project that had the file's sequences from the start, played by the same image; the old one's loop is 4
steps long, the file lands on its 4th wrap (a bar's line, so that the PLAY = A:B notes and Quant count alike).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from seqrig import *  # noqa: F403

u = Unit()
if not u.live:
    check("seqfile.c is in this build", False)
    end()
T, O = (0, 0), (1, 1)
HOME = {n: (2 + i // 4, i % 4) for i, n in enumerate(k for k in SEQS if k not in ("empty", "one"))}
HOME["one"] = (1, 2)
AUDIO = []


def go(n):
    for _ in range(n):
        u.step()
        AUDIO.append(hashlib.sha1(u.s.out()).digest()[:6])


def base(blocks):
    u.play([T, O] + list(HOME.values()))
    go(blocks)
    return u.log, {n: u.engine(rc) for n, rc in HOME.items()}, {n: u.cell(rc) for n, rc in HOME.items()}


def alone(blocks):
    go(blocks)
    return u.log, AUDIO, u.cell(T)


def swap(name, after):
    seen = []

    def one(i=0):
        AUDIO.append(hashlib.sha1(u.s.out()).digest()[:6])
        w = u.waiting(T)
        if not seen or seen[-1] != w:
            seen.append(w)
    one()
    AUDIO.pop()
    r0 = u.seq_load(T, doc(SEQS[name]))
    r = u.finish(each=one)
    e1 = u.engine(T)
    go(after)
    return dict(log=u.log, audio=AUDIO, r0=r0, res=r, seen=seen, eng=u.engine(T), eng1=e1, cell=u.cell(T), undo=u.dump(UNDO), state=u.state())


for tempo, names in ((240, sys.argv[1:] or list(SEQS)), (120, sys.argv[1:] or ["pads", "midi"])):
    x = project(u.base, {T: OLD, O: OTHER, **{HOME[n]: SEQS[n] for n in HOME}}, tempo)
    u.load(x)
    loop = 60 * 48000 // tempo
    bar = 4 * loop // 128
    sys.stdout.flush()
    blog, beng, bcell = forked(base, 2 * bar + 10)
    u.play([T, O])
    AUDIO.clear()
    go(3 * loop // 128 + 20)
    n0, au0, cell0 = forked(alone, loop // 128 + 10)
    start = min(l[1] for l in blog if l[0] == "turn" and l[2] == T)
    t0 = start + 4 * loop
    print(f"-- {tempo} BPM, {time.time() - T0:.0f} s", flush=True)
    for name in names:
        d = forked(swap, name, bar)
        rels = [l[1] for l in d["log"] if l[0] == "rel" and l[2] == T]
        check(f"{tempo} {name}: accepted, waits, lands once, on the first sample of the old one's loop", d["r0"] == WAIT
              and d["res"]["status"] == OK and rels == [t0] and ("turn", t0, T) in d["log"] and d["seen"] == [0, 1, 0],
              (d["r0"], d["res"], rels, t0, d["seen"]))
        a, b = ([l for l in q if l[2] == T and l[1] < t0 - (128 if l[0] == "off" else 0)] for q in (d["log"], n0))
        n = (t0 - start) // 128 - 1
        check(f"{tempo} {name}: before it, the old one's notes and every byte of the audio are untouched ({len(b)})",
              a == b and len(a) > 20 and d["audio"][:n] == au0[:n], (diff(a, b), diff(d["audio"][:n], au0[:n])))
        a = [l for l in d["log"] if l[2] == O]
        a = [l for l in a if l[1] < a[-1][1] - 256]
        b = [l for l in blog if l[2] == O][:len(a)]
        check(f"{tempo} {name}: the other sequence is identical event for event ({len(a)})", len(a) > 100 and a == b, diff(a, b))
        if name in HOME:
            span = (bar - 4) * 128
            r0 = start if name in ("euclid", "short") else t0  # (64 steps, 6: their loop began at the start)
            a, b = rel(d["log"], T, t0, t0 + span), rel(blog, HOME[name], r0, r0 + span)
            check(f"{tempo} {name}: from there, note for note what a project that had it plays ({len(b)})", alike(a, b) and (len(b) > 1 or name == "mod"),
                  diff(a, b))
            check(f"{tempo} {name}: the engine holds what it holds for that project, right after the exchange and later",
                  d["eng"][0][:4] == beng[name][0][:4] and not any(p[4] for p in d["eng"][0][4:]) and d["eng1"][1] == beng[name][1] == d["eng"][1],
                  (diff(d["eng1"][1], beng[name][1]), diff(d["eng"][1], beng[name][1]), diff(d["eng"][0][:4], beng[name][0][:4])))
            check(f"{tempo} {name}: the cell is the file's, UNDO the old one's, nothing left under way", d["cell"] == bcell[name]
                  and [y[:2] for y in d["undo"]] == [y[:2] for y in cell0] and d["state"] == 0,
                  (diff(d["cell"], bcell[name]), diff([y[:2] for y in d["undo"]], [y[:2] for y in cell0]), d["state"]))
        else:
            check(f"{tempo} {name}: silent from there", not rel(d["log"], T, t0) and not any(y[1] for y in d["cell"]) and d["state"] == 0)
    print(f"-- {time.time() - T0:.0f} s", flush=True)
end()
