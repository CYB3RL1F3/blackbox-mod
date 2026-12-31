"""CYBER2.8, .seq files (seqfile.c) not in use: with flash bank 2 erased, or with it and no .seq loaded, sequences play
and the grid's UNDO works as in stock; ratchet_play.c's question at a loop's start costs nothing elsewhere. Whole firmware
(seqrig.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from seqrig import *  # noqa: F403

T, O = (0, 0), (1, 1)
PLAIN = [lay({"notestepcount": 8, "quantsizeseq": 4}, [note(i, chan=0x100 + i, ln=1 + i % 3) for i in range(8)]),
         lay({"notestepcount": 4}, [note(i, chan=0x108 + i) for i in range(4)])]
KEYB = [lay(K(1), [note(i, pitch=40 + i, ln=2) for i in range(16)])]


def go(live):
    u = Unit(b2live=live)
    if live and not u.live:
        return None
    entered = []
    for n in ("sf_wrap", "sf_undo", "sf_tick") if live else ():
        a = u.S[n] & ~1
        u.uc.hook_add(UC_HOOK_CODE, lambda uc, a, sz, d: entered.append(d), n, begin=a, end=a)
    n = [0]
    if not live:
        u.uc.hook_add(UC_HOOK_CODE, lambda *_: n.__setitem__(0, n[0] + 1), begin=0x08100000, end=0x081FFFFF)
    u.load(project(u.base, {T: PLAIN, O: KEYB}, 240))
    u.play([T, O])
    u.step(170)
    u.param(T, 0xC0, 1)
    u.step(200)
    was = u.cell(T)
    u.grid_button(T, "CLR")
    u.step(60)
    gone = u.cell(T)
    u.grid_button(T, "UNDO")
    u.step(160)
    return u.log, was, gone, u.cell(T), u.engine(T), entered, n[0]


on, off = forked(go, True), forked(go, False)
plain = lambda q: [(l[0], l[1] - q[0][1]) + l[2:] for l in q if l[1] < q[-1][1] - 1024]  # noqa: E731    from its first event
check("seqfile.c is in this build", on is not None)
if on:
    check(f"bank 2 erased: nothing of it is run; notes and their ends as with it ({len(off[0])} events)", off[6] == 0 and len(off[0]) > 90 and
          plain(on[0]) == plain(off[0]), (off[6], diff(plain(on[0]), plain(off[0]))))
    check("... the grid's CLR and UNDO buttons: the same, stock's", on[1:5] == off[1:5] and not any(x[1] for x in off[2]) and off[3][0][1] == off[1][0][1] != [],
          (diff(on[1:5], off[1:5]), [len(x[1]) for x in off[2]], [len(x[1]) for x in off[3]]))
    c = {n: on[5].count(n) for n in ("sf_wrap", "sf_undo", "sf_tick")}
    check("with it and no .seq on its way: a question once per loop start, no work in the GUI's frames", c["sf_tick"] == 0 and c["sf_undo"] == 1
          and c["sf_wrap"] <= 2 * len([l for l in on[0] if l[0] == "turn"]), c)
end()
