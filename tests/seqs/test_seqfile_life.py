"""CYBER2.8, .seq files (seqfile.c): the target stopped, muted, stopped while it waits, edited; UNDO; a second load, a
save, a project load, Pack and a New project while one waits. The whole firmware runs (seqrig.py), 240 BPM.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from seqrig import *  # noqa: F403

u = Unit()
if not u.live:
    check("seqfile.c is in this build", False)
    end()
T, O, REF, IDLE = (0, 0), (1, 1), (2, 0), (3, 3)
LOOP = 12000                                              # OLD: 4 steps, 1/4 bar at 240 BPM
KEYS = SEQS["keys"][:1] + [lay(K(1)), lay(K(1)), lay(K(1))]
KEYS = [(dict(KEYS[0][0], color=7, name1=0x5859), *KEYS[0][1:3], [cc("dutycyc", 40, amount=300)])] + KEYS[1:]
OLDCC = [(dict(OLD[0][0], color=3, name1=0x4142), *OLD[0][1:3], [cc("notesteplen", 41, chan=2, amount=-500)])] + OLD[1:]
XML = project(u.base, {T: OLDCC, O: OTHER, REF: KEYS}, 240)
u.load(XML)
CELL0, CELL_REF, HIS = u.cell(T), u.cell(REF), u.cell(IDLE)
FILE = doc(KEYS)
only = sys.argv[1:]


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


def ends(log, rc):
    return [l[1] for l in log if l[0] == "rel" and l[2] == rc]


def turns(rc):
    return [l[1] for l in u.log if l[0] == "turn" and l[2] == rc]


def same_side(rc, cell):
    """the cell holds `cell`, the engine what the cell says, nothing is left in the spare patterns"""
    app, (pats, g) = u.cell(rc, True), u.engine(rc, True)
    ids = [n[12:16] for l in app for n in l[1]]
    return u.cell(rc) == cell and all(p[4] == a[1] and p[0] == a[0][0x85] and p[1] == a[0][0x86] for p, a in zip(pats, app)) and \
        not any(p[4] for p in pats[4:]) and g[0xCA9] == (app[0][0][0xB7] == 1) and g[0x59] == (app[0][0][0xB7] != 2) and len(set(ids)) == len(ids)


@scene("stopped")
def _():
    u.play([O])
    u.step(20)
    r = u.seq_load(T, FILE)
    r = u.finish()
    check("a cell that does not run: the load ends, it stays stopped, the cell and the engine hold the file",
          r["status"] == OK and same_side(T, CELL_REF) and not turns(T) and u.r8(u.seq[T] + 0x30) == 0 and u.state() == 0,
          (r, diff(u.cell(T), CELL_REF), u.state()))
    u.step(30)
    u.param(T, 0xBE, 1)
    u.step(380)
    t = turns(T)
    a = rel(u.log, T, t[0])
    check("... switched on, it starts on the bar as stock starts it, with the file's notes", (t[0] - turns(O)[0]) % 48000 == 0
          and [x[0] for x in a[:3]] == ["on", "on", "on"][:1] + [x[0] for x in a[1:3]] and a[0][2] == 48, a[:3])


@scene("transport")
def _():
    r0 = u.seq_load(T, FILE)
    r = u.finish()
    check("the transport stopped: at once", r0 == WAIT and r["status"] == OK and same_side(T, CELL_REF) and u.state() == 0, (r, diff(u.cell(T), CELL_REF)))
    u.play([T, REF])
    u.step(400)
    a, b = rel(u.log, T, turns(T)[0]), rel(u.log, REF, turns(REF)[0])
    check(f"... PLAY then plays it as a project that had it ({len(b)})", alike(a, b) and len(b) > 30, diff(a, b))


@scene("stopping")
def _():
    u.play([T, O])
    u.step(10)
    u.seq_load(T, FILE)
    u.step(20)
    w = u.waiting(T)
    u.param(T, 0xBE, 0)
    r = u.finish(200)
    check("stopped while it waits: in place at once, stopped, no note of the new one", w == 1 and r["status"] == OK and same_side(T, CELL_REF)
          and u.r8(u.seq[T] + 0x30) == 0 and not [l for l in u.log if l[0] == "on" and l[2] == T and l[5] < 0x100] and u.waiting(T) == 0,
          (w, r, diff(u.cell(T), CELL_REF)))
    u.seq_load(T, doc(SEQS["mod"]))
    u.finish()
    u.play([], False)
    r0, r = u.seq_load(T, FILE), u.finish()
    check("... and again, and with everything stopped", r0 == WAIT and r["status"] == OK and same_side(T, CELL_REF), diff(u.cell(T), CELL_REF))


@scene("stopall")
def _():
    u.play([T, O])
    u.step(10)
    u.seq_load(T, FILE)
    u.step(20)
    w = u.waiting(T)
    u.play([], False)
    r = u.finish(200)
    check("everything stopped while it waits: in place", w == 1 and r["status"] == OK and same_side(T, CELL_REF) and u.state() == 0,
          (w, r, diff(u.cell(T), CELL_REF)))


@scene("muted")
def _():
    def go(mute):
        u.play([T, O])
        u.step(5)
        if mute:
            u.param(T, 0x64, 1)
        u.step(5)
        u.seq_load(T, FILE)
        r = u.finish()
        at = u.now()
        u.step(97)
        if mute:
            u.param(T, 0x64, 0)
        t = u.now()
        u.step(300)
        return r, at, t, u.log, u.engine(T), u.cell(T)
    r0, at0, t0, l0, e0, c0 = forked(go, False)
    r1, at1, t1, l1, e1, c1 = forked(go, True)
    a, b = [l for l in l1 if l[2] == T and l[0] == "on" and l[1] >= t1 + 256], [l for l in l0 if l[2] == T and l[0] == "on" and l[1] >= t1 + 256]
    check(f"a muted one is exchanged as its loop comes round, silent; unmuted, it is where it would be ({len(b)})",
          r1["status"] == OK and abs(at1 - at0) < 128 * 12 and not [l for l in l1 if l[2] == T and l[0] == "on" and LOOP // 2 < l[1] - l1[0][1] and l[1] < t1 - 256]
          and a == b and len(a) > 8 and e1[0] == e0[0] and c1 == c0, (at0, at1, diff(a, b), diff(e0, e1)))


@scene("undo")
def _():
    u.play([T, O])
    u.step(10)
    n0 = u.r32(0x24047300)
    u.seq_load(T, FILE)
    u.finish()
    u.step(40)
    check("UNDO holds the old one", [x[:2] for x in u.dump(UNDO)] == [x[:2] for x in CELL0] and u.cell(T) == CELL_REF)
    t = u.now()
    u.grid_button(T, "UNDO")
    check("the grid's UNDO button after a .seq load: ours, the cell shows that it waits", u.state() and u.waiting(T) == 1 and u.cell(T) == CELL_REF)
    while u.state() and u.now() < t + 128 * 700:
        u.step()
    e = [x for x in ends(u.log, T) if x >= t]
    tn = turns(T)
    check("... at the new one's own loop start", len(e) == 1 and e[0] in tn, (e, tn))
    u.step(200)
    check("... notes, settings, name, colour and CC records are back, in the cell and in the engine", same_side(T, CELL0), diff(u.cell(T), CELL0))
    check("... and the engine's notes are as many as before", u.r32(0x24047300) == n0, (u.r32(0x24047300), n0))
    a = rel(u.log, T, e[0], e[0] + 190 * 128)
    k = [x for x in a if x[0] == "on"][:8]
    check("... played from its first step", [x[1:4] for x in k][:1] == [(0, 0, 100)] and k[0][4] == 0x100, k)
    r = u.gui("sf_undo")
    u.step(30)
    check("UNDO once more: nothing changes, nothing breaks", r == 1 and u.cell(T) == CELL0)
    while u.state():
        u.step()
    check("... done", same_side(T, CELL0) and u.r32(0x24047300) == n0)


@scene("undo-early")
def _():
    u.play([T, O])
    u.step(10)
    u.seq_load(T, FILE)
    while not u.waiting(T):
        u.step()
    r = u.gui("sf_undo")
    res = u.finish(60)
    check("UNDO while the file waits: it is taken back", r == 1 and res["status"] == OK and u.waiting(T) == 0 and same_side(T, CELL0), (r, res))
    u.step(150)
    check("... the old one plays on, never cut", not ends(u.log, T) and same_side(T, CELL0) and u.state() == 0)
    check("... UNDO then is stock's", u.gui("sf_undo") == 0)
    u.seq_load(T, FILE)
    while u.state() != 4 and not ends(u.log, T):
        assert u.s.audio_block()
        assert u.s.disk_step()
        if u.s.blocks % 4 == 0 and not ends(u.log, T):
            assert u.s.gui_frame()
    r = u.gui("sf_undo")
    k = 0
    while (u.state() or k < 20) and k < 900:
        u.step()
        k += 1
    check("UNDO in the very moment it lands: the old one comes back at the next loop start", r == 1 and len(ends(u.log, T)) == 2 and same_side(T, CELL0),
          (r, ends(u.log, T), diff(u.cell(T), CELL0)))


@scene("undo-stock")
def _():
    u.seq_load(T, FILE)
    u.finish()
    ref = u.text(0x700, "")
    u.uc.mem_write(ref, struct.pack("<IHH", 0x080EAF38, 0x133, 0))
    u.gui(0x08098254, APP, ref)
    check("another copy into UNDO (a paste, a clear): UNDO is stock's again", u.gui("sf_undo") == 0 and u.state() == 0)
    u.gui(0x080988D4, APP)
    u.step(10)
    check("... stock's UNDO leaves the loaded sequence", same_side(T, CELL_REF))
    u.seq_load(T, doc(SEQS["mod"]))
    u.finish()
    r = u.gui("sf_undo")
    while u.state():
        u.step()
    check("UNDO with nothing running: at once", r == 1 and same_side(T, CELL_REF), diff(u.cell(T), CELL_REF))


@scene("edits")
def _():
    lst = u.store(T) + 0x18
    n = [0]

    def edit():
        """a note added as the roll does it: the cell, its number, the engine"""
        n[0] += 1
        at = 0x640
        u.uc.mem_write(SCR + at, struct.pack("<BBHIIIHHI", 1, 0, 0x100 | (n[0] % 16), 960 * (n[0] % 4) + n[0], 960, 0, 0, 77, 0))
        u.gui(0x08063B38, lst, SCR + at)
        u.gui(0x08063C58, lst, APP + 0xE808, 0)
        for ev in u.notes(lst, True):
            if struct.unpack_from("<H", ev, 18)[0] == 77 and struct.unpack_from("<I", ev, 4)[0] % 960 == n[0]:
                u.uc.mem_write(SCR + at, ev)
                u.gui(0x0804C798, ENGINE, 0x10000, SCR + at, 0, 0)
    u.play([T, O])
    u.step(10)
    u.seq_load(T, FILE)
    first = None
    for i in range(130):
        assert u.s.audio_block()
        assert u.s.disk_step()
        landed = bool(ends(u.log, T))
        if i % 4 == 0 or landed and first is None:
            edit()                                        # an edit in every GUI frame, several in the hand-over frame
        if i % 4 == 0:
            assert u.s.gui_frame()
            if first is None and u.cell(T)[0][0][0xB7]:   # the cell is the new one from this frame on
                assert landed
                first = n[0]
    u.step(30)
    app = u.cell(T)
    un = u.dump(UNDO)
    mine = [struct.unpack_from("<I", x, 4)[0] % 960 for x in app[0][1] if struct.unpack_from("<H", x, 14)[0] == 77]
    his = sorted(struct.unpack_from("<I", x, 4)[0] % 960 for x in un[0][1] if struct.unpack_from("<H", x, 14)[0] == 77)
    check(f"an edit in every frame, the hand-over's too: up to {first} the old one's (UNDO has them), from then on the new one's, none lost",
          his == list(range(1, first + 1)) and sorted(mine) == list(range(first + 1, n[0] + 1)), (first, n[0], his, mine))
    pats, _ = u.engine(T, True)
    check("... and the engine plays what the cell shows", sorted(pats[0][4]) == sorted(u.cell(T, True)[0][1]) and not any(p[4] for p in pats[4:]),
          diff(pats[0][4], u.cell(T, True)[0][1]))


@scene("two")
def _():
    u.play([T, O])
    u.step(4)
    u.seq_load(T, FILE)
    while not u.waiting(T):
        u.step()
    a, b = u.seq_load(T, doc(SEQS["mod"])), u.seq_load(O, doc(SEQS["mod"]))
    check("a second load while one waits: refused, this cell or another", (a, b) == (BUSY, BUSY) and u.waiting(T) == 1)
    st, txt = u.seq_save(O)
    check("a save while one waits: made, of the cell as it is", st == OK and txt and txt.count(b"<cell ") == 4)
    u.log.clear()
    for _ in range(200):
        u.step()
        r = u.result()
        if r:
            break
    check("... and what waited lands whole", r and r["status"] == OK and same_side(T, CELL_REF), (r, diff(u.cell(T), CELL_REF)))
    u.seq_load(IDLE, txt, "again.seq")
    r = u.finish()
    check("... the saved one reads back as it was", r["status"] == OK and u.cell(IDLE) == u.cell(O), diff(u.cell(IDLE), u.cell(O)))
    r = u.seq_load(T, doc(SEQS["midi"]))
    r = u.finish()
    check("... and another load follows", r["status"] == OK and u.cell(T)[0][0][0xB7] == 2)


@scene("roll")
def _():
    u.screens()

    def fresh(rc):
        u.show(2)
        u.show(0x12, rc)
        return u.frame()
    want, old = fresh(REF), fresh(T)
    u.play([T, O])
    u.step(8)
    u.seq_load(T, FILE)
    u.finish()
    u.step(8)
    u.play([], False)
    u.step(16)
    got = u.frame()
    again = fresh(T)
    d = [i for i in range(320 * 240) if got[i] != again[i]]
    check("shown in the piano roll while the file lands: the roll shows the new one, as if just opened on it", got == again and got != old
          and len(d) == 0, (len(d), [(i % 320, i // 320) for i in d[:5]]))
    rows = sum(want[i] != got[i] for i in range(320 * 182))
    check("... the notes a sequence with the file's content shows", rows < 1500, rows)
    roll = u.guiobj + 0x45E40 + 0x38
    x, y, w, h = struct.unpack("<iiii", u.uc.mem_read(roll + 4, 16))
    n = len(u.cell(T)[0][1])
    u.uc.mem_write(SCR + 0x6A0, struct.pack("<ii", x + w * 3 // 5, y + h // 7))
    for slot in (4, 6):
        u.gui(u.r32(u.r32(roll) + 4 * slot), roll, SCR + 0x6A0, 0)
        u.step(4, 1)
    a, b = u.cell(T, True)[0][1], u.engine(T, True)[0][0][4]
    check("... and a tap in it edits the new one, in the cell and in the engine", len(a) != n and sorted(a) == sorted(b), (n, len(a), len(b)))


@scene("project")
def _():
    n0 = u.r32(0x24047300)
    u.play([T, O])
    u.step(4)
    u.seq_load(T, FILE)
    while not u.waiting(T):
        u.step()
    u.s.request_load(XML)
    k = 0
    while u.waiting(T) and k < 60:
        u.step()
        k += 1
    r = u.finish(60)
    check("a project load while a file waits: taken back at once, said", r["status"] == BUSY and k < 20, (r, k))
    u.e.stubs.pop(TRANSPORT_STOP, None)
    u.uc.ctl_flush_tb()
    u.step(120, 1)
    check("... the project is loaded as if nothing had waited", same_side(T, CELL0) and u.cell(REF) == CELL_REF and u.state() == 0
          and u.r32(0x24047300) == n0, (diff(u.cell(T), CELL0), u.state(), u.r32(0x24047300), n0))
    check("... UNDO is stock's", u.gui("sf_undo") == 0)
    r0 = u.s.request_load(XML)[0]
    check("a load right after a project's was asked for: refused", r0 and u.seq_load(T, FILE) == BUSY)
    u.step(120, 1)
    check("... and allowed when it is done", u.seq_load(T, FILE) == WAIT and u.finish()["status"] == OK and same_side(T, CELL_REF))


@scene("new")
def _():
    def new(state):
        """New: the app's cells emptied, then all 16 sent to the engine in one go (FUN_0809cb4c), a file on its way"""
        u.play([T, O])
        u.step(4)
        u.seq_load(T, FILE)
        while u.state() < state:
            u.step()
        for rc in u.seq:
            for l in range(4):
                u.gui(0x08063CC0, u.store(rc, l) + 0x18)
        u.gui(0x0809CB4C, APP)
        r = u.finish(200)
        u.step(60)
        return r, u.state(), [len(l[1]) for l in u.cell(T)], [len(p[4]) for p in u.engine(T)[0]], u.engine(T)[1][0xCA9], u.r32(0x24047300)
    n0 = u.r32(0x24047300) - sum(len(p[4]) for rc in u.seq for p in u.engine(rc)[0])
    for state in (1, 3):
        d = forked(new, state)
        check(f"a New project while a file waits ({state}): the cell is the new project's, empty, and so is the engine",
              d == (dict(d[0], status=BUSY), 0, [0] * 4, [0] * 8, 0, n0), (d, n0))


end()
