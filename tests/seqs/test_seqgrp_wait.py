"""CYBER2.10, .seqgrp files (seqgrp.c): what a hand does to the transport while the new grid waits for its bar. The tempo
turned, STOP and PLAY again within a few blocks, and Song mode. The whole firmware runs (sgrig.py), 240 BPM.
    test_seqgrp_wait.py [tempo] [again0] [again1] [song]      (each scene alone; none: all)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from sgrig import *  # noqa: F403

u = Grid()
if not u.live or "sg_wrap" not in u.S:
    check("seqgrp.c is in this build", False)
    end()
HEARD = [rc for rc in RUN if rc != M]
BAR = 3840                                                # ticks
bpm = lambda v: u.param((4, 0), 0x84, v)                  # noqa: E731  (as the app sends the tempo)
tick = lambda: u.r64(u.eng + 0x30)                        # noqa: E731


def rel(log, rc, a, b):
    return [(l[0], l[1] - a, *l[3:]) for l in log if l[0] in ("on", "off") and l[2] == rc and a <= l[1] < b]


def near(a, b):
    """the same notes, a start a sample away at most (the ticks' rounding), an end that and a block"""
    key = lambda x: (x[0], x[2:], x[1])  # noqa: E731
    a, b = sorted(a, key=key), sorted(b, key=key)
    return len(a) == len(b) and all((x[0], x[2:]) == (y[0], y[2:]) and abs(x[1] - y[1]) <= (1 if x[0] == "on" else 129) for x, y in zip(a, b))


if not only or set(only) - {"song"}:
    u.load(project(u.base, WAS, 240))

    def want():
        assert u.grp_load(FILE) == WAIT and u.finish()["status"] == OK
        return u.whole()
    CELLS1 = forked(want)


@scene("tempo")
def _():
    def one(before, to, back, load=True):
        if load:
            at = u.begin()
        else:                                             # the same turn of the tempo, no grid: the old one's own steps
            u.play(RUN)
            at = u.turns(R)[0] + 48000
        u.step(max(0, (at - u.now()) // 128 - before))
        waits = u.sg() == 2 and bool(u.waits())
        u.log.clear()
        first = -(-tick() // BAR)                         # the next bar, whatever the tempo becomes
        bpm(to)
        hit, n, r = None, 0, None
        while not ((r or not load) and hit) and n < 2500:
            if back and n == 2:
                bpm(back)
            a, s = tick(), u.now()
            u.step()
            n += 1
            r = r or u.result()
            if hit is None and tick() >= first * BAR:
                hit = s, a
        u.step(8)
        t = {rc: [x - at for x in u.turns(rc) if hit and hit[0] - 128 <= x < hit[0] + 256] for rc in HEARD}
        if not load:
            return t
        ok, got = u.quiet(CELLS1, 1)
        u.step(60)
        return waits, r and r["status"] == OK, all(t.values()) and len({v[-1] for v in t.values()}) == 1, ok, not u.agree(), (n, hit, t, got)
    for before, to, back in ((60, 100, 0), (60, 300, 0), (8, 90, 0), (3, 300, 0), (1, 90, 0), (1, 300, 120), (20, 187, 251)):
        d, old = forked(one, before, to, back), forked(one, before, to, back, False)
        t = d[5][2]                                       # (turned slower in the bar's last block, stock's own last step comes early: heard as ever)
        check("... none of the old grid's loops comes round there but as it does with no grid", all(set(v[:-1]) <= set(old[rc]) for rc, v in t.items())
              and (before == 1 or all(len(v) == 1 for v in t.values())), (t, old))
        check(f"{before} blocks before the bar the tempo goes from 240 to {to}{f' and two blocks later to {back}' if back else ''}: the new grid, all on one "
              "sample, at that very bar", d[:5] == (True,) * 5, d)


def again(before):
    """STOP `before` blocks ahead of the bar (0: as soon as the file waits), PLAY k blocks later"""
    def start(load):
        if load:
            assert u.grp_load(FILE) == WAIT and u.finish()["status"] == OK
        u.param(M, 0x64, 1)
        u.play(RUN)
        u.step(600)
        return u.log
    refs = [forked(start, x) for x in (False, True)]

    def one(k):
        at = u.begin()
        if before:
            u.step((at - u.now()) // 128 - before)
        waits = u.sg() == 2 and bool(u.waits())
        u.play([], False)
        u.step(k)
        u.log.clear()
        u.play(RUN)
        r = u.finish()
        u.step(580)
        t0, out = u.turns(R)[0], []
        for bar in range(2):                              # the bar it came at: the old grid's notes before, the new one's from it on
            bad = []
            for rc in HEARD:
                for ref, a, b in ((refs[0], 0, bar * 48000), (refs[1], bar * 48000, 72000)):
                    s = next(l[1] for l in ref if l[0] == "turn" and l[2] == R)
                    if rc == (1, 0) and ref is refs[1]:   # its loop is no part of a bar: from its first step, as from PLAY
                        s -= a
                    x, y = ([e for e in rel(q, rc, z, z + b) if e[1] >= a and not (e[0] == "off" and min(abs(e[1] - v) for v in (a, b)) < 260)]
                            for q, z in ((u.log, t0), (ref, s)))
                    if not near(x, y):
                        bad.append((rc, a // 48000, len(x), len(y), diff(x, y)))
            out.append(bad)
        ok, got = u.quiet(CELLS1, 1)
        n = len([l for l in u.log if l[0] == "on"])
        return waits and r["status"] == OK and ok, [i for i, x in enumerate(out) if not x], n, (r, got, [x[:2] for x in out])
    for k in (0, 1, 2) if before else (0, 2, 12):
        d = forked(one, k)
        check(f"STOP {f'{before} blocks before the bar' if before else 'as soon as the grid waits'}, PLAY {k} blocks later: the new grid, whole, from "
              f"{'PLAY on' if d[1][:1] == [0] else 'the next bar on'}, note for note ({d[2]})", d[0] and d[1] and d[2] > 60, (d[:3], str(d[3])[:900]))


@scene("again0")
def _():
    again(0)


@scene("again1")
def _():
    again(2)


@scene("song")
def _():
    idx = lambda rc: rc[0] * 4 + rc[1]  # noqa: E731
    T, O, X = (0, 0), (1, 1), (2, 2)
    old = {T: [OLD[0], OLD[1]], O: OTHER, X: SEQS["mod"]}
    new = {T: SEQS["pads"], O: SEQS["keys"], X: [*SEQS["pads"][:2], *SEQS["pads"][3:], *SEQS["pads"][2:3]]}
    items = "".join(f'<seqevent step="{st}" chan="{idx(rc)}" type="sceneitem" silayer="{p}" cond="{on}"/>' for st, rc, p, on in (
        (0, T, 0, 1), (0, O, 0, 1), (0, X, 0, 1), (20, T, 1, 1), (20, O, 1, 1), (20, X, 2, 1), (36, T, 0, 0), (36, O, 0, 0), (44, T, 0, 1), (44, O, 0, 1)))

    def go(seqs, load):
        base = project(u.base, seqs, 240).decode()
        song = re.search(r'<cell type="song">\s*<params ([^/]*)/>', base)
        u.load(base.replace(song.group(0), f'<cell row="0" column="0" layer="2" seqsublayer="0" type="section"><params/><sequence>{items}</sequence></cell>\n'
                            '<cell type="song"><params ' + re.sub(r'songmode="\d"', 'songmode="1"', song.group(1)) + "/>").encode())
        u.play([])
        b0 = u.s.blocks
        u.step(200)
        r, n = None, 0
        if load:
            assert u.grp_load(grid_doc(new)) == WAIT
            while not r:
                u.step()
                n += 1
                r = u.result()
        while u.s.blocks < b0 + 1500:
            u.step()
        log, d = list(u.log), (r and r["status"], n, u.whole(), u.agree(), u.section())
        if load:
            u.gui("sg_undo")
            u.until(lambda: u.sg() == 0, 900)
            u.step(60)
        return log, *d, u.section()
    d, ref = forked(go, old, True), forked(go, new, False)
    check(f"Song mode: a grid loaded while the song plays: in place at once ({d[2]} blocks), whole", d[1] == OK and d[3] == ref[3] and not d[4], (d[1:3], d[4][:2]))
    check("... the song's section is as long as the longest pattern it calls now, as in a project with that grid; UNDO: as before",
          d[5] == ref[5] == (6, 8) and d[6] == (6, 4), (d[5:], ref[5]))
    zero = [min(l[1] for l in q[0]) for q in (d, ref)]
    from_ = 20 * 3000                                     # the song's next change: every pattern starts anew
    # (where the section itself comes round, stock ends the notes of that block without the call recorded here; its length has
    # changed after a bar of the old one, so that is at other bars than in the project that had the grid from PLAY on)
    ends = lambda e: e[0] == "off" and (e[1] < from_ + 260 or 0 < e[1] % 48000 <= 128)  # noqa: E731
    for rc in (T, O, X):
        a, b = ([e for e in rel(q[0], rc, z, z + 1480 * 128) if e[1] >= from_ and not ends(e)] for q, z in zip((d, ref), zero))
        check(f"... {rc}: from the song's next change on, its patterns, stop and start are what a project with that grid plays ({len(b)} events)",
              near(a, b) and len(b) > 8, (len(a), len(b), diff(a, b)))


end()
