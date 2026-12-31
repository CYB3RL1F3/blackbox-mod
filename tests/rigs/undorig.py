"""The Pads page's UNDO, the tests' shared rig (test_undopads*.py): clipgrprig.py's (the whole firmware, a pad of every kind, noise in
RAM, FZ + DN), its in-memory card made to give a file it wrote back (UNDO's own: \\Clips\\.undo1.clipgrp and .undo2.clipgrp), and UNDO
pressed (sl_undo, the disk task's passes, the exchange)."""
from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

HAVE = "sl_undo" in e.sym                                 # noqa: F821  (2.10 has none)
OLDS = {f"\\Clips\\.undo{n}.clipgrp".encode(): f".undo{n}.clipgrp" for n in (1, 2)}
STAT = G.STAT + ["NOUNDO"]                                # saveload.h
WROTE = []                                                # (which, its bytes)
_close = s.card.f_close                                   # noqa: F821


def _kept():
    _close()
    for path, name in OLDS.items():
        d = s.card.written.pop(path, None)                # noqa: F821
        if d is not None:
            s.card.files[name] = d                        # noqa: F821
            WROTE.append((name, len(d)))


s.card.f_close = e.stubs[fwrig.F_CLOSE] = _kept           # noqa: F821
uc.ctl_flush_tb()                                         # noqa: F821


def need(name):
    if not HAVE:
        check("the Pads page can take a load back", False, "no sl_undo")   # noqa: F821
        K.finish_file(name)


def press():
    """UNDO -> what it said at once"""
    return STAT[tcall(sym("sl_undo"))]                    # noqa: F821


def undo(each=None, more=5):
    """UNDO to its end -> how it ended"""
    r = press()
    if r == "WAIT":
        r = K.finish(1500, each)
        assert (r["kind"], r["op"]) == (G.CLIPS, 1), r
        r = STAT[r["status"]]
    step(more)                                            # noqa: F405
    return r


def there():
    return tcall(sym("sl_undo_is"))                       # noqa: F821


def page(d, name="page.clipgrp", more=5):
    r = G.gload(d, name)
    step(more)                                            # noqa: F405
    return STAT[r["status"]]


def over(d, name="page.clipgrp"):
    """the load of a page after the question -> sl_result's struct"""
    s.card.files[name] = d                                # noqa: F821
    assert tcall(sym("sl_load_over"), K._str(0x900, "0:\\Clips\\" + name)) == WAIT   # noqa: F821
    return K.finish(1500)


class Full:
    """with Full(): the card takes no more"""
    def __enter__(self):
        def full():
            e.w32(e.arg(3), 0)                            # noqa: F821
            e.ret(0)                                      # noqa: F821
        self.was = e.stubs[fwrig.F_WRITE]                 # noqa: F821
        e.stubs[fwrig.F_WRITE] = full                     # noqa: F821
        uc.ctl_flush_tb()                                 # noqa: F821

    def __exit__(self, *_):
        e.stubs[fwrig.F_WRITE] = self.was                 # noqa: F821
        uc.ctl_flush_tb()                                 # noqa: F821


def differ(a, b):
    """what two grid()s do not agree on"""
    return [(rc, k) for rc in ALLP for k in a[0][rc][0] if a[0][rc][0][k] != b[0][rc][0][k]] + \
        [(rc, "sends") for rc in ALLP if a[0][rc][1] != b[0][rc][1]] + (["zones"] if a[1] != b[1] else [])   # noqa: F405


def pads(d):
    return sorted({x[0] for x in d if x != "zones"})


# two projects with a pad of every kind: Y also 14 takes; other settings, zones, sends
_ON = [(rc, t) for rc in PADS if PADS[rc] not in ("Clip", "Slicer") for t in (0xC8, 0x11)][:14]   # noqa: F405
X = project(BOOTED, [((0, 0), 0xC8), ((0, 0), 0x11), ((1, 0), 0x11), ((0, 3), 0xC8)], 0x20, cc=False).decode()   # noqa: F405
Y = project(BOOTED, _ON, 0x20, cc=False).decode()         # noqa: F405
for _rc in PADS:                                          # noqa: F405
    Y = K.cellsub(Y, _rc, lambda c: K.setp(c, gaindb=-7000, panpos=300, res=100, slicedir1=3))
Y = re.sub(r'(asssrccol="\d+" )rootnote="\d+"', r'\1rootnote="71"', Y)   # noqa: F821
assert Y.count('rootnote="71"') > X.count('rootnote="71"')


def into(x, k=7):
    load(x.encode())                                      # noqa: F405
    s.settle(30)                                          # noqa: F405
    for i, rc in enumerate(ALLP):                         # noqa: F405
        G.set_sends(rc, k * i, 500 - i)
    step(3)                                               # noqa: F405


def page_of(x, k=60):
    """that project's own page, saved"""
    into(x, k)
    st, d = G.gsave("page")
    assert st == OK and d, st                             # noqa: F405
    return d
