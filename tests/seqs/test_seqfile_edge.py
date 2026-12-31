"""CYBER2.8, .seq files (seqfile.c): the exchange beside a pattern change, a Groove, a CC on the steps, Song mode, a MIDI
clock, and a random mixture of everything a player can do meanwhile. The whole firmware runs (seqrig.py).

A reference sequence with the file's own content plays beside the target, from the start: from the exchange on both give
the same notes at the same samples. (Its loop start is the target's: both on a bar's line.)
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random

from seqrig import *  # noqa: F403

u = Unit()
if not u.live:
    check("seqfile.c is in this build", False)
    end()
T, O, REF = (0, 0), (1, 1), (2, 0)
MIDI_MGR = 0x24002E88
only = sys.argv[1:]
BAD_PAT = []


def scene(name):
    def deco(f):
        if not only or name in only:
            sys.stdout.flush()
            FAILS.extend(forked(run, f))
            print(f"   {name}: {time.time() - T0:.0f} s", flush=True)
        return f
    return deco


def run(f):
    FAILS.clear()
    try:
        f()
    except AssertionError as x:
        import traceback
        check(f"{x!r} {traceback.format_exc()}", False)
    sys.stdout.flush()
    return FAILS


def guard():
    """the pattern that plays is never nothing, at every player call"""
    def f(uc, a, sz, d):
        p = u.r32(uc.reg_read(UC_ARM_REG_R0) + 0xC20)
        if p < 0x24000000:
            BAD_PAT.append((u.now(), hex(p)))
    u.uc.hook_add(UC_HOOK_CODE, f, begin=0x0805D1D8, end=0x0805D1D8)
    u.uc.ctl_flush_tb()


def midi(*b):
    """bytes into the MIDI input's buffer"""
    h = u.r32(MIDI_MGR + 0x204)
    for k, x in enumerate(b):
        u.uc.mem_write(MIDI_MGR + ((h + k) & 0x1FF), bytes([x]))
    u.e.w32(MIDI_MGR + 0x204, h + len(b))


def landed():
    t = [l[1] for l in u.log if l[0] == "rel" and l[2] == T]
    return t[-1] if t else 0


def turns_of(rc):
    return [l[1] for l in u.log if l[0] == "turn" and l[2] == rc]


def beside(what, after, t0=None, name=None, least=20):
    """T's notes from its exchange on = the reference's"""
    t0 = t0 or landed()
    u.step(after)
    t1 = u.now() - 512
    a, b = rel(u.log, T, t0, t1), rel(u.log, REF, t0, t1)
    ons = lambda q: [x for x in q if x[0] == "on"]  # noqa: E731
    check(f"{what} ({len(b)} notes)", t0 and len(b) >= least and alike(a, b) and not BAD_PAT, (t0, len(a), len(b), diff(ons(a), ons(b)), BAD_PAT[:3]))


FILE = doc(SEQS["pads"][:1])
ONE = [lay({"notestepcount": 1}, [note(0, chan=0x100)]), lay({"notestepcount": 1}, [note(0, chan=0x101)])]


@scene("change")
def _():
    for bpm, first in ((240, "change"), (240, "load"), (120, "change")):
        def go():
            u.load(project(u.base, {T: ONE, O: OTHER, REF: SEQS["pads"][:1]}, bpm))
            guard()
            u.play([T, O, REF])
            u.step(60)
            if first == "change":
                u.param(T, 0xC0, 1)
                u.step(3)
            u.seq_load(T, FILE)
            u.step(20)
            if first == "load":
                u.param(T, 0xC0, 1)
            r = u.finish()
            old = [l for l in u.log if l[0] == "on" and l[2] == T and l[5] == 0x101 and l[1] < landed()]
            check(f"{bpm} BPM, one step, a pattern change and the file due on the same sample ({first} first): the file lands there, "
                  "the pattern is never 0", r["status"] == OK and not BAD_PAT and landed() - turns_of(REF)[0] == 240 * 48000 // bpm and not old,
                  (r, BAD_PAT[:4], landed(), turns_of(REF)))
            beside("... and plays as if it had always been there", 200)
            u.param(T, 0xC0, 0)
            u.step(4)
            check("... the cell and the engine agree on the pattern", u.gui(0x08093E9C, u.store(T), 0xC0) == 0 and u.engine(T)[1]["pat"] == 0)
        FAILS.extend(forked(run, go))


@scene("inside")
def _():
    long = [lay({"notestepcount": 4, "notesteplen": 1}, [note(i, chan=0x100 + i) for i in range(4)]),
            lay({"notestepcount": 4, "notesteplen": 1}, [note(0, chan=0x105)])]
    u.load(project(u.base, {T: long, O: OTHER, REF: SEQS["pads"][:1]}, 240))
    guard()
    u.play([T, O, REF])
    u.step(60)
    u.param(T, 0xC0, 1)
    u.seq_load(T, FILE)
    r = u.finish()
    at = landed()
    check("a pattern change inside a long first step, on a block's first sample: stock starts the other pattern, the file lands with it",
          r["status"] == OK and not BAD_PAT and at in turns_of(T) and (at - turns_of(REF)[0]) == 48000, (r, BAD_PAT[:4], at, turns_of(T), turns_of(REF)))
    beside("... and plays as if it had always been there", 200)


@scene("groove")
def _():
    base = project(u.base, {T: OLD, REF: SEQS["pads"][:1]}, 240).decode()
    m = re.search(r'<cell type="song">\s*<params ([^/]*)/>', base).group(1)
    for g, swing in ((1, 66), (2, 75), (3, 58), (0, 70)):
        p = re.sub(r'swing="\d+"', f'swing="{swing}"', re.sub(r' ?groove="\d"', "", m)) + (f' groove="{g}"' if g else "")

        def go():
            u.load(base.replace(m, p).encode())
            u.play([T, REF])
            u.step(300)
            u.seq_load(T, FILE)
            u.finish()
            t = sorted(l[1] - landed() for l in u.log if l[0] == "on" and l[2] == REF and l[1] >= landed())[:1]
            beside(f"Groove {g}, Swing {swing}: every step where the Groove puts it", 180, least=15)
            d = [b - a for a, b in zip(sorted({x[1] for x in rel(u.log, REF, 0) if x[0] == "on"}), sorted({x[1] for x in rel(u.log, REF, 0) if x[0] == "on"})[1:])]
            check("... (it does move them)", len(set(d)) > 3, (t, d[:8]))
        FAILS.extend(forked(run, go))


@scene("clock")
def _():
    """the unit follows a MIDI clock: 24 a beat, 200 BPM, then 170, uneven, against the project's 240"""
    u.load(project(u.base, {T: OLD, O: OTHER, REF: SEQS["pads"][:1]}, 240))
    guard()
    u.e.stubs.pop(TRANSPORT_STOP, None)
    u.uc.ctl_flush_tb()
    rnd, due, t = random.Random(5), [0.0], [0]
    for rc in (T, REF):
        u.gui(0x08093ECC, u.store(rc), 0xBE, 1)
        u.param(rc, 0xBE, 1)

    def step(n, bpm):
        for _ in range(n):
            while t[0] >= due[0]:
                midi(0xF8)
                due[0] += 60 * 48000 / bpm / 24 + rnd.uniform(-60, 60)
            u.step()
            t[0] += 128
    step(60, 200)
    midi(0xFA)
    step(320, 200)
    while u.r32(u.seq[REF] + 0x20) not in (12, 13):
        step(1, 200)
    u.seq_load(T, FILE)
    k = 0
    while not (r := u.result()) and k < 300:
        step(1, 170)
        k += 1
    at = landed()
    step(330, 170)
    a, b = rel(u.log, T, at, u.now() - 512), rel(u.log, REF, at, u.now() - 512)
    tn = turns_of(REF)
    check(f"slave of a MIDI clock whose tempo moves: lands on the loop's start, note for note beside the reference ({len(b)})", r and r["status"] == OK
          and at in tn and len(b) > 30 and alike(a, b) and not BAD_PAT and 57000 < tn[1] - tn[0] < 63000, (r, at, tn, diff(a, b), BAD_PAT[:3]))


@scene("cc")
def _():
    """CC slots (ccabs.c: on Step Len and Step Count they move the knob; on the others they add, as stock's do)"""
    f = [(dict(SEQS["keys"][0][0], quantsizeseq=4), *SEQS["keys"][0][1:3],
          [cc("notesteplen", 21, amount=300), cc("notestepcount", 22, amount=-20), cc("dutycyc", 24, amount=-600)])]
    old = [(OLD[0][0], *OLD[0][1:3], [cc("notesteplen", 23, amount=400)])]
    u.load(project(u.base, {T: old, REF: f}, 240))
    midi(0xB0, 21, 100, 0xB0, 22, 121, 0xB0, 23, 95, 0xB0, 24, 80)
    u.step(16)
    u.play([T, REF])
    u.step(300)
    u.seq_load(T, doc(f))
    r = u.finish()
    at, first = landed(), turns_of(REF)[0]
    u.step(200)
    n = 150 * 128
    mine, his = rel(u.log, T, at, at + n), rel(u.log, REF, first, first + n)
    ons = [x[1] for x in his if x[0] == "on"]
    p = u.engine(REF)[0][0][:3]
    check(f"CC slots on Step Len, Step Count and Duty: heard from the very first step, not from the next screen frame ({len(his)} notes; "
          f"Step Len, Step Count {p[:2]})", r["status"] == OK and len(his) > 20 and alike(mine, his, 127) and p[0] == 11 and p[1] != 16 and ons[1] == 2000,
          (diff(mine, his), at, p, ons[:4]))
    u.step(8)
    mods = lambda rc: [bytes(u.uc.mem_read(u.seq[rc] + o + 4, 0x30)).hex() for o in (0x278, 0x2AC, 0x2E0)]  # noqa: E731    (after the word that names their list)
    check("... the knobs stand where the controllers are, their slots bound once, reading nothing", u.cell(T)[0][0] == u.cell(REF)[0][0]
          and u.engine(T)[0][0] == u.engine(REF)[0][0] and mods(T) == mods(REF), (diff(u.cell(T), u.cell(REF)), mods(T), mods(REF)))
    old_, new = u.engine(T)[0][0][:2], u.cell(T)
    midi(0xB0, 21, 70)
    u.step(12)
    check("... and follow them on", u.engine(T)[0][0][:2] == u.engine(REF)[0][0][:2] != old_ and u.cell(T) != new)


@scene("song")
def _():
    idx = lambda rc: rc[0] * 4 + rc[1]  # noqa: E731
    base = project(u.base, {T: [OLD[0], OLD[1]], O: OTHER, REF: SEQS["pads"]}, 240).decode()
    items = "".join(f'<seqevent step="{st}" chan="{idx(rc)}" type="sceneitem" silayer="{p}" cond="{on}"/>' for st, rc, p, on in (
        (0, T, 0, 1), (0, O, 0, 1), (0, REF, 0, 1), (20, T, 1, 1), (20, REF, 1, 1), (36, T, 0, 0), (36, REF, 0, 0), (44, T, 3, 1), (44, REF, 3, 1)))
    song = re.search(r'<cell type="song">\s*<params ([^/]*)/>', base)
    base = base.replace(song.group(0), f'<cell row="0" column="0" layer="2" seqsublayer="0" type="section"><params/><sequence>{items}</sequence></cell>\n'
                        '<cell type="song"><params ' + re.sub(r'songmode="\d"', 'songmode="1"', song.group(1)) + "/>")

    def go(load):
        u.load(base.encode())
        guard()
        u.play([])
        u.step(300)
        if load:
            u.seq_load(T, doc(SEQS["pads"]))
            u.finish()
        while u.s.blocks < 636 + 1560:
            u.step()
        return u.log, BAD_PAT, u.state(), u.cell(T)
    plain, d = forked(go, False), forked(go, True)
    u.log[:] = d[0]
    t0 = landed()
    a, b = ([x for x in rel(u.log, rc, t0, u.log[-1][1] - 512)] for rc in (T, REF))
    check(f"Song mode: a file loaded into a sequence the song plays: from its loop start it follows the song's patterns, stop and start ({len(b)} notes)",
          t0 and len(b) > 40 and alike(a, b) and not d[1] and d[2] == 0 and len({x[4] for x in b if x[0] == 'on'}) >= 8, (t0, len(a), len(b), diff(a, b), d[1][:3], d[2]))
    x, y = ([l for l in q[0] if l[2] == O] for q in (d, plain))
    n = min(len(x), len(y)) - 4
    check(f"... the other sequence identical event for event ({n})", n > 100 and x[:n] == y[:n], diff(x[:n], y[:n]))


@scene("section")
def _():
    # a section lasts as long as the longest pattern it calls: worked out again after a load, as after a hand's Step Count
    items = "".join(f'<seqevent step="{st}" chan="0" type="sceneitem" silayer="{p}" cond="1"/>' for st, p in ((0, 0), (20, 3)))
    base = lambda x: re.sub(r'(<cell type="song">)', '<cell row="0" column="0" layer="2" seqsublayer="0" type="section"><params/><sequence>'  # noqa: E731
                            + items + r"</sequence></cell>\n\1", project(u.base, {T: x, O: OTHER}, 240).decode(), count=1).encode()
    u.load(base(SEQS["pads"]))
    want = u.section()
    u.load(base(OLD))
    old = u.section()
    r = u.seq_load(T, doc(SEQS["pads"])), u.finish()["status"]
    u.step(60)
    got = u.section()
    u.gui("sf_undo")
    u.step(60)
    check("a file whose pattern is longer: the song's section that calls it is as long as in a project that had it; UNDO: as before",
          r == (WAIT, OK) and want == got == (6, 8) and old == u.section() == (6, 4), (r, want, old, got, u.section()))


@scene("random")
def _():
    """what a player can do while files come and go: patterns, start, stop, mute, notes edited, UNDO, a save, a New load"""
    files = {n: doc(SEQS[n]) for n in ("pads", "keys", "midi", "mod", "layer2", "one", "short", "empty")}
    x = project(u.base, {T: OLD, O: OTHER}, 240)
    for seed in (0, 1, 4):                                # (2 and 3 ask while one waits most of the time: 3 and 5 loads)
        def go():
            u.load(x)
            guard()
            rnd = random.Random(seed)
            u.play([T, O])
            count, mute, plays, log = 0, 0, 1, []
            for i in range(700):
                if rnd.random() < 0.1:
                    k = rnd.choice(("load", "load", "load", "undo", "pattern", "pattern", "play", "mute", "edit", "edit", "save", "len"))
                    log.append((i, k))
                    if k == "load":
                        if u.seq_load(T, files[rnd.choice(list(files))]) == WAIT:
                            count += 1
                    elif k == "undo":
                        u.gui("sf_undo")
                    elif k == "pattern":
                        p = rnd.randrange(4)
                        u.gui(0x0804C59C, ENGINE, 0x10000, 0xC0, p, 0, 0)
                    elif k == "play":
                        plays ^= 1
                        u.param(T, 0xBE, plays)
                    elif k == "mute":
                        mute ^= 1
                        u.param(T, 0x64, mute)
                    elif k == "save":
                        u.gui("sl_save", 1, 0x100, u.text(0x900, "0:\\Sequences"), u.text(0xA00, "s"), 1)
                    elif k == "len":                      # the app's own knob: Step Count of the shown pattern
                        u.uc.mem_write(SCR + 0x700, struct.pack("<IHH", 0x080EAF38, 0x100, 0))
                        u.gui(0x0809FA50, APP, SCR + 0x700, 0x86, rnd.randrange(1, 20), rnd.randrange(4))
                    else:
                        l = rnd.randrange(4)
                        lst = u.store(T, l) + 0x18
                        u.uc.mem_write(SCR + 0x640, struct.pack("<BBHIIIHHI", 1, 0, 0x100 | rnd.randrange(16), rnd.randrange(4000), 900, 0, 0, 80, 0))
                        u.gui(0x08063B38, lst, SCR + 0x640)
                        u.gui(0x08063C58, lst, APP + 0xE808, 0)
                        ev = max(u.notes(lst, True), key=lambda e: struct.unpack_from("<I", e, 12)[0])
                        u.uc.mem_write(SCR + 0x640, ev)
                        u.gui(0x0804C798, ENGINE, 0x10000, SCR + 0x640, 0, l)
                u.step()
                u.result()
            if mute:
                u.param(T, 0x64, 0)
            u.param(T, 0xBE, 0)
            for _ in range(60):
                u.step()
                u.result()
            app, (pats, g) = u.cell(T, True), u.engine(T, True)
            l0 = app[0][0]
            bad = [l for l in range(4) if sorted(pats[l][4]) != sorted(app[l][1]) or pats[l][0] != app[l][0][0x85] or pats[l][1] != app[l][0][0x86]]
            spare = any(p[4] for p in pats[4:])
            midi_ = l0[0xB7] == 2
            sett = (g[0x59], g[0xCA9], g[0x5E], g[0x50], g[0x44]) == (int(not midi_), int(l0[0xB7] == 1), int(l0[0x88] != 0), int(midi_), int(midi_ or l0[0x6B] != 0))
            check(f"mixture {seed}: {count} loads among {len(log)} acts: the engine holds what the cell shows, nothing left under way",
                  not BAD_PAT and not bad and not spare and sett and u.state() == 0 and count > 5 and g["pat"] == l0[0xC0],
                  (BAD_PAT[:3], bad, spare, sett, u.state(), count, g, {hex(k): v for k, v in l0.items()}, [len(p[4]) for p in pats], [len(a[1]) for a in app]))
        FAILS.extend(forked(run, go))


end()
