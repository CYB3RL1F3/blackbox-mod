"""CYBER2.10, .seqgrp files (seqgrp.c): a grid of 16 sequences that play, exchanged for another at the next bar. Loops
of 1 to 128 steps, several tempos, Groove and Swing; the audio before the bar, the notes from it on, the instructions of
that one block, and nothing at all when no grid waits. The whole firmware runs (sgrig.py). Every note's start and end is
recorded with its sample.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib

from sgrig import *  # noqa: F403

u = Grid()
if not u.live or "sg_wrap" not in u.S:
    check("seqgrp.c is in this build", False)
    end()
F = dict(quantsizeseq=11)                                 # a loop that comes round when its last step ends
WAS = {}
for i, rc_ in enumerate(RCS):
    k, n = i % 3, (16, 4, 7, 64, 128, 1, 3, 16)[i % 8]    # PADS, KEYS, MIDI in turn
    WAS[rc_] = [lay(dict(F if i % 2 else {}, notestepcount=n, notesteplen=(10, 10, 9, 12, 10, 3, 7, 6)[i % 8], dispmode=k,
                         **({"midioutchan": 1 + i} if k == 2 else {"seqpadmapdest": i} if k else {})),
                    [note(s, chan=0 if k else 0x100 + (i + s) % 16, pitch=40 + i + s % 5 if k else 0, ln=1 + s % 7, v2=(0, 4)[s % 4 == 1]) for s in range(n)])]
NEW = {rc: SEQS[n] for rc, n in zip(RCS, NAMES)}
NEW.update({
    (2, 2): [lay({"notestepcount": 128}, [note(s, chan=0x100 + s % 4, ln=1 + s % 5, v2=(0, 4)[s % 2]) for s in range(128)])],
    (2, 3): [lay(dict(F, notestepcount=5, notesteplen=9), [note(s, chan=0x101 + s) for s in range(5)])],
    (3, 0): [lay(dict(F, notestepcount=12, notesteplen=13), [note(s, chan=0x105, off=s * 30) for s in range(12)])],
    (3, 1): [lay(K(1, seqpadmapdest=2, notestepcount=48, notesteplen=7), [note(s, pitch=50 + s % 12, ln=1 + s % 3) for s in range(48)])],
    (3, 2): [lay(dict(F, notestepcount=1, notesteplen=6), [note(0, chan=0x10C)])]})
FILE = grid_doc(NEW)
TICKS = {n: t for n, t in enumerate((30720, 15360, 7680, 3840, 1920, 1280, 960, 640, 480, 320, 240, 160, 120, 80, 60))}
DROPS, AUDIO = [], []


def dropped(uc, a, sz, d):
    """a message to one of the engine's lists that is full (64 a block): lost"""
    if u.r32(uc.reg_read(UC_ARM_REG_R0) + 0x600) >= 0x40:
        DROPS.append((u.now(), u.r8(uc.reg_read(UC_ARM_REG_R1))))


def turns(rc):
    return [l[1] for l in u.log if l[0] == "turn" and l[2] == rc]


def go(n):
    for _ in range(n):
        u.step()
        AUDIO.append(hashlib.sha1(u.s.out()).digest()[:6])


def ref(span):
    """the grid is there from the start"""
    u.grp_load(FILE)
    u.finish()
    u.play(RCS)
    go(span)
    return u.log, {rc: u.engine(rc) for rc in RCS}, u.whole()


def near(a, b, off):
    """the same notes; a start may stand `off` samples away, an end that and a block (stock looks for ends once a block)"""
    key = lambda x: (x[0], x[2:], x[1])  # noqa: E731
    a, b = sorted(a, key=key), sorted(b, key=key)
    return len(a) == len(b) and all((x[0], x[2:]) == (y[0], y[2:]) and abs(x[1] - y[1]) <= (off if x[0] == "on" else off + 128) for x, y in zip(a, b))


def exact(n, load, bar):
    """n blocks -> the audio instructions of each, by its first sample; + the messages dropped"""
    u.uc.hook_add(UC_HOOK_CODE, dropped, begin=0x0804F504, end=0x0804F504)
    per, res, waits = {}, None, None
    with Count(u) as c:
        r0 = u.grp_load(FILE) if load else None
        c.take()
        for _ in range(n):
            at = u.now()
            go(1)
            per[at] = c.take()
            if load and waits is None and u.sg() == 2:
                waits = len(u.waits())
            res = res or load and u.result()
    return dict(log=u.log, audio=AUDIO, per=per, r0=r0, res=res, waits=waits, eng={rc: u.engine(rc) for rc in RCS}, cells=u.whole(), sg=u.sg(),
                agree=u.agree(), drops=DROPS)


for tempo, groove, swing in ((240, 0, 50), (203, 2, 75), (187, 0, 66)):
    if only and str(tempo) not in only:
        continue
    x = project(u.base, WAS, tempo).decode()
    m = re.search(r'<cell type="song">\s*<params ([^/]*)/>', x).group(1)
    x = x.replace(m, re.sub(r'swing="\d+"', f'swing="{swing}"', re.sub(r' ?groove="\d"', "", m)) + (f' groove="{groove}"' if groove else ""))
    u.load(x.encode())
    sys.stdout.flush()
    what, bar = f"{tempo} BPM, Groove {groove}, Swing {swing}", 4 * 60 * 48000 / tempo
    span = int(bar * (1.4 if tempo > 200 else 0.7))
    blog, beng, bcells = forked(ref, int(bar + span) // 128 + 12)
    u.play(RCS)
    t0 = min(l[1] for l in u.log if l[0] == "turn")
    AUDIO.clear()
    go(max(4, int(bar) // 128 - 110))
    n = (int(bar + span) - (u.now() - t0)) // 128 + 12
    plain, d = forked(exact, n, False, bar), forked(exact, n, True, bar)
    log = d["log"]
    first = {rc: min((l[1] for l in log if l[0] == "turn" and l[2] == rc and l[1] >= t0 + bar - 2), default=0) for rc in RCS}
    at = first[(0, 0)]
    check(f"{what}: all 16 wait for the bar and change on its one sample", d["r0"] == WAIT and d["res"] and d["res"]["status"] == OK and d["waits"] == 16
          and set(first.values()) == {at} and abs(at - t0 - bar) <= 1, (d["r0"], d["res"], d["waits"], {k: v - t0 - bar for k, v in first.items()}))
    a, b = (sorted(l for l in q["log"] if l[0] in ("on", "off") and l[1] < at - (128 if l[0] == "off" else 0)) for q in (d, plain))
    k = [i for i, s in enumerate(d["per"]) if s + 128 <= at][-1] + 1 + len(AUDIO)
    check(f"... until then every note and every byte of the audio are the old grid's ({len(b)} events, {k} blocks)", a == b and len(b) > 200
          and d["audio"][:k] == plain["audio"][:k], (diff(a, b), diff(d["audio"][:k], plain["audio"][:k])))
    s0, bad, count = min(l[1] for l in blog if l[0] == "turn"), [], 0
    for rc in RCS:
        p = beng[rc][0][int(beng[rc][1]["pat"])]
        loop, q = TICKS[p[0]] * p[1], beng[rc][1]["quant"]
        same_bar = 3840 % (max(1, -(-loop // q)) * q) == 0          # a loop of a bar or less: the same bar there (PLAY = A:B counts them)
        # else its first bar: the rounding differs; under Swing any project's moved steps start up to a block late, there and here
        r, off = (s0 + round(bar), 0) if same_bar else (s0, 256 if swing != 50 else 1)
        r = min((l[1] for l in blog if l[0] == "turn" and l[2] == rc and abs(l[1] - r) <= 1), default=0)
        a, b = rel(log, rc, at, at + span), rel(blog, rc, r, r + span)
        count += len(b)
        if not r or not near(a, b, off) or (len(b) < 1 and rc in NEW and rc not in ((1, 0),)):
            bad.append((rc, r - s0, len(a), len(b), diff(a, b)))
    check(f"... from it on each plays from its first step, note for note what a project that had it plays ({count} events)", not bad and count > 300, bad[:3])
    zero = lambda e: (e[0][:4], {**e[1], "next": 0})  # noqa: E731
    e = [(rc, diff(zero(d["eng"][rc]), zero(beng[rc]))) for rc in RCS if zero(d["eng"][rc]) != zero(beng[rc])]
    check("... the engine and the cells hold what they do for that project", not e and d["cells"] == bcells and not d["agree"] and d["sg"] == 1,
          (e[:2], [rc for rc in RCS if d["cells"][rc] != bcells[rc]], d["agree"][:2], d["sg"]))
    k = next(s for s in d["per"] if s <= at < s + 128)
    au = lambda q, s: q["per"][s].get("audio", 0)  # noqa: E731
    more = au(d, k) - au(plain, k)
    lost, midi = [len([t for at_, t in q["drops"] if at_ == k]) for q in (d, plain)], [t for at_, t in d["drops"] if at_ == k and t in (0x50, 0x51)]
    check(f"... that block: {au(d, k)} instructions of the audio task, {more} more than with the old grid playing on (16 sequences, "
          f"{more // 16} each); messages to the screen the engine had no place for: {lost[0]}, with the old one playing on {lost[1]}; none for MIDI OUT",
          more < 26000 and lost[0] <= lost[1] and not midi, (more, lost, midi))
    w = [au(d, s) - au(plain, s) for s in d["per"] if s + 128 < k]
    check(f"... every block before it, while it waits: at most {max(w[-20:])} more", max(w[-20:]) < 600, w[-20:])
    if tempo != 240:
        continue

    # -------------------------------------------------------------------- the grid's own file over it: nothing can be heard
    def same(load):
        AUDIO.clear()
        FILES_.update(u.s.card.files)
        if load:
            u.s.card.files["own.seqgrp"] = OWN
            r = u.gui("sl_load", GROUP, 0x100, u.text(0x900, "0:\\Sequences\\own.seqgrp"))
            assert r == WAIT
        go(int(bar * 2.2) // 128)
        return AUDIO, u.whole(), u.sg(), sorted(l for l in u.log if l[0] == "on")
    FILES_ = {}
    own = {rc: [lay({"notestepcount": 16, "dispmode": i % 2, **({"seqpadmapdest": i} if i % 2 else {})}, [note(
        s, chan=0 if i % 2 else 0x100 + (i + s) % 16, pitch=50 + s if i % 2 else 0, ln=1, off=-0) for s in range(i % 3, 15, 2 + i % 3)])]
        for i, rc in enumerate(RCS)}
    OWN = grid_doc(own)

    def twice():
        u.play([], False)
        u.s.card.files["own.seqgrp"] = OWN
        u.grp_load(None, "own.seqgrp")
        u.finish()
        u.log.clear()
        u.play(RCS)
        u.step(30)
        return forked(same, False), forked(same, True)
    a, b = forked(twice)
    check(f"{what}: a grid's own file loaded while it plays: every byte of the audio as if nothing had been loaded ({len(a[0])} blocks, {len(a[3])} notes)",
          a[0] == b[0] and a[1] == b[1] and a[3] == b[3] and b[2] == 1 and len(a[3]) > 100, (diff(a[0], b[0]), len(a[3]), len(b[3]), b[2]))

    # -------------------------------------------------------------------- and when none waits
    def idle():
        n, ins = [0], [0]
        lo, ret = u.S["seqsrc_tick"] & ~1, [None]

        def f(uc, a, sz, _):
            if a == lo:
                from unicorn.arm_const import UC_ARM_REG_LR
                ret[0] = uc.reg_read(UC_ARM_REG_LR) & ~1
            elif a == ret[0]:
                ret[0] = None
            if ret[0]:
                ins[0] += len(list(_md.disasm_lite(bytes(uc.mem_read(a, sz)), a)))
            if a in (u.S["sg_bar"] & ~1, u.S["sg_wrap"] & ~1, u.S["sg_tick"] & ~1):
                n[0] += 1
        u.uc.hook_add(UC_HOOK_BLOCK, f)
        u.uc.ctl_flush_tb()
        out = []

        def blocks():
            for _ in range(6):
                ins[0] = 0
                assert u.s.audio_block()
                out.append(ins[0])
        blocks()                                          # (a .seq was saved once: the feature's state is there)
        u.grp_load(FILE)
        u.finish()
        n[0] = 0
        blocks()
        return out, n[0]

    from seqrig import _md
    u.play([], False)
    assert u.seq_save((0, 0))[0] == OK
    u.step(4)
    out, n = forked(idle)
    check(f"no grid on its way: the audio task runs not one instruction for it ({out[0]} in the block's tick, before a load and after)",
          len(set(out)) == 1 and n == 0 and out[0] > 10, (out, n))
end()
