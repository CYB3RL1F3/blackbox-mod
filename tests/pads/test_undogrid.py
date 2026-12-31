"""UNDO on the Sequence Grid when there is nothing of this project's to undo (seqclip_b2.c sc_child_b2, seqfile.c MARK_NONE). Stock's
UNDO (FUN_080988d4) copies its one saved sequence onto the cell it is named after and never asks whether it holds anything: after a
boot that is an empty sequence under sequence 1's name, after another project the old one's, after Step Mode another sequence's.
Whole firmware (sgrig.py), REC off (with REC on stock takes a copy at each selection, which hides it), a project with 16 sequences of
their own; the buttons found by their ids and pressed through stock's own touch handlers. The engine is asked too, each time.

  first    UNDO as the first act after a project is opened: nothing (2.10 and stock 3.1.9: sequence 1 emptied)
  clr      CLR, UNDO, UNDO: back, then nothing; as stock's
  project  CLR, another project, UNDO: nothing; a .seq, another project, UNDO: nothing; a .seqgrp, another project, UNDO: nothing
  new      CLR, New, UNDO: nothing
  step     Step Mode switched on sequence 6, UNDO: nothing (2.10 and 3.1.9: sequence 6 over sequence 1)
  own      Step Mode switched on the very sequence UNDO's copy is named after, UNDO: nothing (2.10 and 3.1.9: Step Mode back On, the notes at a
           quarter of their places and lengths): sequence 1 as the first act, 6 after CLR and UNDO, 6 after a .seq; the 16 in the engine too
  kept     what must stay: CLR on 6, a switch to what its Step Mode is already, UNDO: 6 is back; PSTE on 6, empty, then another empty sequence just
           like it goes to the engine again, UNDO: 6 is empty; REC on, 6 chosen, its Step Mode switched, UNDO: nothing, a note recorded, UNDO:
           that note alone goes; a .seqgrp that waits for the bar, a switch, the bar, UNDO: the old grid comes back
  mode     6 to KEYS and back to PADS brings its notes back; Step Mode switched on 3 in between: 6 stays empty (2.10: it had 3's notes)
  group    a .seqgrp, UNDO, UNDO: the 16 from before, then nothing; CLR on 6, a .seqgrp, UNDO, UNDO: the grid, then 6 from before the CLR
  seq      a .seq on 6, UNDO, UNDO: back, then nothing
  nob2     bank 2 erased: stock's own, whatever it does
Here: first, clr, project; test_undogrid2.py: the others.
Not here: PASTE's own copy (test_seqclip.py), what a .seq or .seqgrp puts back while it plays (test_seqfile_life.py, test_seqgrp_life.py).
Written to catch: the mark left out at the boot (first), at a project load (project), for Step Mode's scratch copy (step, own), or
told by comparing notes (kept); a mark that stays when stock takes a new copy (clr, group: UNDO would do nothing).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

if not sys.argv[1:]:
    sys.argv[1:] = ["first", "clr", "project", "project2", "project3"]
import sgrig   # noqa: E402
from sgrig import *   # noqa: F401,F403

A = {(r, c): [lay(dict(notestepcount=16, color=1 + r * 4 + c), [note(k, chan=0x100 + (r * 4 + c + k) % 16) for k in range(0, 16, 1 + c)])]   # noqa: F405
     for r in range(4) for c in range(4)}
B = {(r, c): [lay(dict(notestepcount=16), [note(k, chan=0x100 + (r * 4 + c)) for k in range(1, 16, 2 + r)])] for r in range(4) for c in range(4)}   # noqa: F405
SIX, UNDO_ID, CLR_ID = (1, 1), 0x11E, 0x26
A[(2, 2)] = A[SIX]
G_POS, AT = 0x1AEC, (0x34, 0xD4, 0x174, 0x214)            # the knob's position; the panel's four buttons


class U(Grid):   # noqa: F405
    def open(self, x):
        self.load(project(self.base, x, 240))             # noqa: F405
        self.uc.mem_write(APP + 0x8CC1, b"\0")            # noqa: F405  (REC off)

    def turn(self, view, n):
        self.uc.mem_write(SCR + 0x6A0, struct.pack("<HHIHHiii", 0x32, 0, 0x080CFBA4, 0, 0, 3, n, 0))   # noqa: F405
        self.gui(self.r32(self.r32(view) + 0x34) & ~1, view, SCR + 0x6A0)   # noqa: F405
        self.step(2, 1)

    def choose(self, rc):
        self.guiobj = self.r32(0x24002E6C)
        if self.r8(APP + 0x8CA4) != 0x2C:                 # noqa: F405
            self.show(0x2C)
        self.uc.mem_write(SCR + 0x6C0, struct.pack("<HHIHHIII", 0xFC, 0, 0x080CFBA4, 0x100 | rc[0] << 4 | rc[1], 0, 0, 0, 0))   # noqa: F405
        self.gui(0x080A1718, APP, SCR + 0x6C0)            # noqa: F405
        self.step(4, 1)
        assert self.e.r16(self.guiobj + seqrig.GRID_VIEW + 0x1A90) & 0xFF == rc[0] << 4 | rc[1]   # noqa: F405

    def button(self, rc, what):
        """sequence rc chosen (None: as it is), the button of that id pressed and let go, on whichever position of the knob it is"""
        if rc:
            self.choose(rc)
        view = self.guiobj + seqrig.GRID_VIEW             # noqa: F405
        for way in (-20, 20):
            for _ in range(60):
                at = [o for o in AT if self.r32(view + 0x3D5C + o + 0x14) == what]
                if at:
                    break
                self.turn(view, way)
            if at:
                break
        assert len(at) == 1, (hex(what), at)
        self.uc.mem_write(SCR + 0x6E0, bytes(0x40))       # noqa: F405
        for fn in (0x080A3834, 0x080A3898):
            self.gui(fn, view + 0x3D5C + at[0], SCR + 0x6E0, 0)   # noqa: F405
        self.step(40)

    def undo(self, rc=(0, 0)):
        self.button(rc, UNDO_ID)

    def clr(self, rc):
        self.button(rc, CLR_ID)

    def ref(self, rc):
        self.uc.mem_write(SCR + 0x700, struct.pack("<IHH", 0x080EAF38, 0x100 | rc[0] << 4 | rc[1], 0))   # noqa: F405
        return SCR + 0x700                                # noqa: F405

    def set(self, rc, pid, v):
        """a setting by hand: the app's own "set", FUN_0809fa50(app, cell, setting, value)"""
        self.gui(0x0809FA50, APP, self.ref(rc), pid, v, 0)   # noqa: F405
        self.step(8)

    def sent(self, rc):
        """its four patterns to the engine again, as an edit does it"""
        for l in range(4):
            self.gui(0x080985A0, APP, self.ref(rc), l)    # noqa: F405
        self.step(4)


u = U()
if not u.live:
    check("the .seq files are there", False)              # noqa: F405
    end()                                                 # noqa: F405
u.open(A)                                                 # (each scene goes on from here, in a process of its own)
said = lambda was: {rc: (len(was[rc][0][1]), len(x[0][1])) for rc, x in u.whole().items() if x != was[rc]}   # noqa: E731


def nothing(name, was, ok=True):
    """every cell as `was`, and the engine plays that (ok: what was to happen before did)"""
    d, a = said(was), u.agree()
    check(name, ok and not d and not a, (ok, d, a[:3]))   # noqa: F405


@scene("first")   # noqa: F405
def first():
    was = u.whole()
    for rc in ((1, 2), (0, 0), (3, 3)):
        u.undo(rc)
    nothing("first: a project opened, UNDO three times, on three sequences: nothing", was)


@scene("clr")   # noqa: F405
def clr():
    was = u.whole()
    u.clr(SIX)
    d = said(was)
    u.undo()
    nothing("clr: CLR on sequence 6, UNDO: it is back, all its notes", was) if d == {SIX: (8, 0)} else check("clr: CLR empties it", False, d)   # noqa: F405
    u.undo()
    nothing("clr: ... UNDO again: nothing", was)


def other(how):
    first = u.whole()
    if how == "CLR":
        u.clr(SIX)
    else:
        r = u.seq_load(SIX, doc(B[(3, 3)])) if how == "a .seq" else u.grp_load(grid_doc(B))   # noqa: F405
        assert r == WAIT and u.finish()["status"] == OK   # noqa: F405
    assert said(first)
    u.open(B)
    was = u.whole()
    u.undo()
    nothing(f"project: {how}, another project opened, UNDO: nothing", was)


for i, how in enumerate(("CLR", "a .seq", "a .seqgrp")):
    scene("project" if not i else f"project{i + 1}")(lambda how=how: other(how))   # noqa: F405


@scene("new")   # noqa: F405
def new():
    """as the PROJECTS screen does it: its list's first place (FUN_0809e218 empties the cells, has the disk task write an empty project,
    FUN_08090fbc, and open it); the empty file is put on the card here"""
    u.clr(SIX)
    u.s.card.files["preset.xml"] = project(u.base, {}, 240)   # noqa: F405
    u.uc.mem_write(DISK + 0x32C, struct.pack("<I", 1))    # noqa: F405  (places in the list)
    u.e.stubs.pop(TRANSPORT_STOP, None)                   # noqa: F405
    u.uc.ctl_flush_tb()
    u.gui(0x0809E218, APP, 0, 1)                          # noqa: F405
    u.step(80, 1)
    was = u.whole()
    check("new: CLR, New: 16 empty sequences", not any(l[1] for x in was.values() for l in x), said(was))   # noqa: F405
    u.undo()
    nothing("new: ... UNDO: nothing", was)


@scene("step")   # noqa: F405
def step_mode():
    u.show(0x2C)
    u.set(SIX, 0x88, 0)
    was = u.whole()
    u.undo()
    nothing("step: Step Mode switched on sequence 6, UNDO: nothing, sequence 1 is its own", was)


@scene("own")   # noqa: F405
def own():
    def case(what, rc, first=None):
        if first:
            first()
        u.set(rc, 0x88, 0)
        was = u.whole()
        assert was[rc][0][0][0x88] == 0 and len({n[4:8] for n in was[rc][0][1]}) > 3
        u.undo(rc)
        nothing(f"own: {what}, its Step Mode switched, UNDO: nothing", was)
        return FAILS                                      # noqa: F405

    def there_and_back():
        u.clr(SIX), u.undo(SIX)

    def loaded():
        assert u.seq_load(SIX, doc(B[(0, 3)])) == WAIT and u.finish()["status"] == OK   # noqa: F405
    FAILS[:] = forked(case, "sequence 1, the first act", (0, 0))   # noqa: F405
    FAILS[:] = forked(case, "6 after CLR and UNDO", SIX, there_and_back)   # noqa: F405
    case("6 after a .seq on it", SIX, loaded)


@scene("kept")   # noqa: F405
def kept():
    was = u.whole()

    def already():
        u.clr(SIX)
        u.set(SIX, 0x88, 1)
        u.undo()
        nothing("kept: CLR on 6, a switch to what its Step Mode is already, UNDO: 6 is back", was)
        return FAILS                                      # noqa: F405

    def alike():
        u.clr((2, 2)), u.clr(SIX)
        empty = u.whole()
        u.button((0, 0), 0x1F6), u.button(SIX, 0x1F7)     # COPY, PSTE
        full = list(said(empty))
        u.sent((2, 2))
        u.undo()
        nothing("kept: PSTE on 6, empty, another empty one just like it sent again, UNDO: 6 is empty", empty, full == [SIX])
        return FAILS                                      # noqa: F405

    def rec():
        u.show(0x2C)                                      # (a change of page puts REC off)
        u.uc.mem_write(APP + 0x8CC1, b"\1")               # noqa: F405
        u.choose(SIX)
        u.set(SIX, 0x88, 0)
        now = u.whole()
        u.undo(None)
        nothing("kept: REC on, 6 chosen, its Step Mode switched, UNDO: nothing", now)
        n = bytearray(u.cell(SIX, True)[0][1][0])
        n[4:8], n[12:16] = struct.pack("<I", 77), struct.pack("<I", 0x7777)   # noqa: F405
        u.uc.mem_write(SCR + 0x740, bytes(n))             # noqa: F405
        u.gui(0x08063938, u.store(SIX) + 0x18, SCR + 0x740)   # noqa: F405
        u.sent(SIX)
        more = len(u.cell(SIX)[0][1]) - len(now[SIX][0][1])
        u.undo(None)
        nothing("kept: ... a note recorded, UNDO: that note alone goes", now, more == u.r8(APP + 0x8CC1) == 1)   # noqa: F405
        return FAILS                                      # noqa: F405
    FAILS[:] = forked(already)                            # noqa: F405
    FAILS[:] = forked(alike)                              # noqa: F405
    FAILS[:] = forked(rec)                             # noqa: F405
    u.play([(0, 0), SIX])
    u.step(40)
    assert u.grp_load(grid_doc(B)) == WAIT                # noqa: F405
    u.begun()
    assert u.waits() == [(0, 0), SIX]
    u.set(SIX, 0x88, 0)                                   # (the other 14 are the new ones already)
    old = dict(was)
    old[SIX] = u.cell(SIX)
    assert old[SIX] != was[SIX]
    u.until(lambda: u.sg() != 2)
    new = said(old)
    u.undo()
    u.until(lambda: u.sg() != 2)
    nothing("kept: a .seqgrp waits for the bar, Step Mode switched meanwhile, the bar, UNDO: the old grid", old, len(new) == 16)


@scene("mode")   # noqa: F405
def mode():
    was = u.whole()

    def there_and_back(between):
        u.set(SIX, 0xB7, 1)
        assert not u.cell(SIX)[0][1]
        between()
        u.set(SIX, 0xB7, 0)
        return u.cell(SIX)[0][1]
    check("mode: 6 to KEYS and back: its notes", forked(there_and_back, lambda: None) == was[SIX][0][1])   # noqa: F405
    n = there_and_back(lambda: u.set((0, 2), 0x88, 0))
    check("mode: ... Step Mode switched on 3 in between: 6 is empty, not 3's notes", n == [] and len(was[(0, 2)][0][1]) > 3, len(n))   # noqa: F405


@scene("group")   # noqa: F405
def group():
    was = u.whole()
    assert u.grp_load(grid_doc(B)) == WAIT and u.finish()["status"] == OK   # noqa: F405
    n = len(said(was))
    u.undo()
    nothing(f"group: a .seqgrp over {n} sequences, UNDO: the grid from before", was)
    u.undo()
    nothing("group: ... UNDO again: nothing", was)
    u.clr(SIX)
    cleared = u.whole()
    assert u.grp_load(grid_doc(B), "y.seqgrp") == WAIT and u.finish()["status"] == OK   # noqa: F405
    u.undo()
    nothing("group: CLR on 6, a .seqgrp, UNDO: the grid with 6 empty", cleared)
    u.undo()
    nothing("group: ... UNDO again: 6 from before the CLR", was)


@scene("seq")   # noqa: F405
def seq():
    was = u.whole()
    assert u.seq_load(SIX, doc(B[(3, 3)])) == WAIT and u.finish()["status"] == OK   # noqa: F405
    d = said(was)
    u.undo()
    nothing("seq: a .seq on sequence 6, UNDO: it is back", was) if list(d) == [SIX] else check("seq: the .seq is in", False, d)   # noqa: F405
    u.undo()
    nothing("seq: ... UNDO again: nothing", was)
    check("no crash", not u.s.b.crashes, u.s.b.crashes)   # noqa: F405


if not sgrig.only or "nob2" in sgrig.only:
    u = U(b2live=False)
    u.open(A)
    was = u.whole()

    def stock():
        u.gui(0x080988D4, APP)                            # noqa: F405  (stock's UNDO itself)
        return u.whole()

    def pressed():
        u.undo((1, 2))
        return u.whole()
    a, b = forked(stock), forked(pressed)                 # noqa: F405
    check("nob2: bank 2 erased: UNDO is stock's, sequence 1 emptied as in 3.1.9", a == b and [rc for rc in RCS if b[rc] != was[rc]] == [(0, 0)]   # noqa: F405
          and not b[(0, 0)][0][1], [rc for rc in RCS if a[rc] != b[rc]])   # noqa: F405
end()                                                     # noqa: F405
