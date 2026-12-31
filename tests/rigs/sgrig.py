"""The .seqgrp tests' shared rig (test_seqgrp*.py): seqrig.py's unit, and the whole Sequence Grid saved and loaded as the
Sequence Grid's LOAD / SAVE do it (sl_save / sl_load, kind SL_K_SEQS)."""
import seqrig
from seqrig import *  # noqa: F403

only = sys.argv[1:]                                       # the scenes to run
GROUP = 3
RCS = [(r, c) for r in range(4) for c in range(4)]
NAMES = "pads keys midi mout mod euclid layer2 one short".split()


class Grid(Unit):  # noqa: F405
    def grp_load(self, data, name="x.seqgrp"):
        """the file on the card and LOAD pressed -> what sl_load said"""
        if data is not None:
            self.s.card.files[name.lower()] = data
        return self.gui("sl_load", GROUP, 0x100, self.text(0x900, "0:\\Sequences\\" + name))

    def grp_save(self, stem="g"):
        r = self.gui("sl_save", GROUP, 0x100, self.text(0x900, "0:\\Sequences"), self.text(0xA00, stem), 1)   # SL_KEEP
        if r != WAIT:  # noqa: F405
            return r, None
        r = self.finish()
        return r["status"], self.s.card.written.pop(("0:\\Sequences\\" + r["name"]).encode(), None)

    def until(self, what, limit=6000, gui=4):
        """steps until what() -> how many"""
        for i in range(limit):
            if what():
                return i
            self.step(1, gui)
        raise AssertionError("it never came")

    def begun(self):
        """the file has been read: the exchange waits (or the load ended)"""
        for i in range(8000):
            if self.sg(0) == 2:
                return i
            r = self.result()
            if r:
                raise AssertionError(r)
            self.step()
        raise AssertionError("not begun")

    def sl(self):
        return self.r32(self.s.call(self.S["j3_block_b2"], on="gui")[1] + J3_SL)  # noqa: F405

    def sg(self, off=0):
        """a byte of struct sg (0: 0 idle, 1 UNDO's grid is kept, 2 under way)"""
        st = self.sl()
        return self.r8(st + 0x1400 + off) if st else 0

    def waits(self):
        return [rc for rc in RCS if self.gui("sg_waiting", 0x100 | rc[0] << 4 | rc[1])]

    def pools(self):
        """notes in the engine's pool, in the cells'"""
        return self.r32(0x24047300), self.r32(APP + 0x1840 + 0x7240)  # noqa: F405

    def whole(self, ids=False):
        return {rc: self.cell(rc, ids) for rc in RCS}

    def agree(self):
        """what the engine holds of every sequence is what its cell holds -> what differs"""
        bad = []
        for rc in RCS:
            c, (e, g) = self.cell(rc, True), self.engine(rc, True)
            for l in range(4):
                p = c[l][0]
                want = p.get(0x85, 10), p.get(0x86, 16), struct.unpack("<I", struct.pack("<f", p.get(0x49, 1000) / 1000))[0], l, c[l][1]
                if e[l] != want:
                    bad.append((rc, l, diff(e[l], want)))  # noqa: F405
            if any(x[4] or x[3] for x in e[4:]) and self.sg() == 0:
                bad.append((rc, "states 4..7", [len(x[4]) for x in e[4:]]))
        return bad


    # ---- a grid that waits (test_seqgrp_life.py, test_seqgrp_mix.py)
    def turns(self, rc):
        return [l[1] for l in self.log if l[0] == "turn" and l[2] == rc]

    def ons(self, rc, a=0, b=1 << 60):
        return [l for l in self.log if l[0] == "on" and l[2] == rc and a <= l[1] < b]

    def quiet(self, cells, kept=0):
        """nothing under way (kept: UNDO's grid is there), every cell is `cells`' and the engine holds what the cells say"""
        a, now = self.agree(), self.whole()
        return self.sg() == kept and now == cells and not a, (self.sg(), [(rc, diff(x, cells[rc])) for rc, x in now.items() if x != cells[rc]][:3], a[:3])  # noqa: F405

    def begin(self, before=40):
        """the old grid (WAS) plays, one muted, the new one's file waits -> the bar's first sample"""
        self.play(RUN)
        t0 = self.turns(R)[0]
        self.param(M, 0x64, 1)
        self.step(before)
        r = self.grp_load(FILE)
        self.begun()
        return t0 + ((self.now() - t0 + BEATS4 - 1) // BEATS4) * BEATS4 if r == WAIT else 0  # noqa: F405


# the old grid: running R and others, the muted M, not running S
R, M, S, BEATS4 = (0, 0), (0, 1), (3, 3), 48000           # (a bar at 240 BPM)
LONG = [lay(K(0, notestepcount=64), [note(k, chan=0x100 + k % 4, ln=1 + k % 5, v2=(0, 4)[k % 2]) for k in range(64)])]  # noqa: F405
KEYS = [(dict(SEQS["keys"][0][0], color=7, name1=0x5859), *SEQS["keys"][0][1:3], [cc("dutycyc", 40, amount=300)])] + SEQS["keys"][1:]  # noqa: F405
OLDC = [(dict(OLD[0][0], color=3, name1=0x4142), *OLD[0][1:3], [cc("notesteplen", 41, chan=2, amount=-500)])] + OLD[1:]  # noqa: F405
WAS = {R: OLDC, M: OTHER, (1, 0): LONG, (1, 1): SEQS["midi"], (2, 2): SEQS["mod"], S: SEQS["pads"]}  # noqa: F405
NEW = {R: KEYS, M: SEQS["pads"], (1, 0): SEQS["short"], (1, 1): SEQS["mod"], (2, 2): SEQS["layer2"], (2, 3): SEQS["one"], S: SEQS["keys"]}  # noqa: F405
RUN = [rc for rc in WAS if rc != S]


def scene(name):
    """a scene of its own, in a child from the state here"""
    def deco(f):
        if not only or name in only:
            sys.stdout.flush()  # noqa: F405
            FAILS.extend(forked(run, f))  # noqa: F405
            print(f"   {name}: {time.time() - T0:.0f} s", flush=True)  # noqa: F405
        return f
    return deco


def run(f):
    FAILS.clear()  # noqa: F405
    try:
        f()
    except AssertionError as x:
        import traceback
        check(f"{x!r} {traceback.format_exc()}", False)  # noqa: F405
    sys.stdout.flush()  # noqa: F405
    return FAILS  # noqa: F405


def grid_doc(seqs):
    """a .seqgrp written here: {(row, col): layers}, the others empty"""
    s = HEAD  # noqa: F405
    for c in range(4):
        for r in range(4):
            x = seqs.get((r, c), [lay()])  # noqa: F405
            for l in range(4):
                layer = x[l] if l < len(x) else lay(dict(dispmode=x[0][0]["dispmode"]))  # noqa: F405
                s += "        " + cell_text(r, c, l, layer) + "\n"  # noqa: F405
    return (s + "    </session>\n</document>\n").encode()


FILE = grid_doc(NEW)
