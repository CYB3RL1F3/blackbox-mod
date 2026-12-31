"""A project load, Clean or Pack asked for in the middle of a .clipgrp load over pads that play (clipgrp.c cg_cancel, cg_frame,
cg_late): the real clipgrp.c and saveload.c, and stock's own three commands on stock's one load block. Whole firmware
(clipgrprig.py). The project has 16 LIVE REC takes, the page loaded over it 16 others.

  load     asked for as the page is queued, while it is read (3rd and 12th pass), in the fade, the close, as the takes go into their
           lanes, as the pads go in, as their WAVs' starts are read, and after it: the project's 16 pads and 16 takes, unmuted, the memory
           as after the same project load with no page; the page said BUSY
  clean,   at the same moments (Pack: three of them, the code is the same): the page refused and the old grid whole, or the new one whole and said
  pack     OK; the command runs to its end; a page loaded after it has its 16 takes
  clip     the same project load in the middle of a .clip's (clipfile.c): its 16 takes come, however many the .clip had been given lanes for
  one      a second page, a .clip while one is under way: BUSY, the first goes on
Every case: the load block is given back, no phase is left, no pad muted, no crash.
Arguments: the cases to run (load, clip, one; test_clipgrp_race2.py: clean, pack). Written to catch: the lanes the takes got not
given back (load, clip: 2.9 loses 2 of the project's takes there), cg_cancel lets the command go at once (clean).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from clipgrprig import *   # noqa: F401,F403
import clipgrprig as G
import cliprig as K

G.need("test_clipgrp_race")
SEL = set(sys.argv[1:]) or {"load", "clip", "one"}
PUSH = {"clean": 0x080911C0, "pack": 0x0809113C}          # stock's: (disk object, project name)
s.card.files.update({"b.wav": K.sine(G.LONG, 400), "a.wav": K.sine(G.LONG, 150)})
L16 = [(rc, t) for rc in PADS if PADS[rc] not in ("Clip", "Slicer") for t in (0xC8, 0x11)] + [((0, 3), 0xC8), ((2, 1), 0xC8)]
X = project(BOOTED, L16[:16], 0x20, cc=False).decode()
X = re.sub(r'samtrigtype="\d"', 'samtrigtype="0"', X)
load(X.encode())
s.settle(20)
st, P0 = G.gsave("p")
assert st == OK and sum(1 for v in K.lane_states() if v) == 16
OLDC = G.cells(P0)
NEWC = [K.setp(c, gaindb=-9000).replace("s.wav", "b.wav") for c in OLDC[:16]] + OLDC[16:]
NEW = G.wrap(NEWC)
SND = [(0, 0), (1, 0), (1, 3)]


def reach(at):
    """the page's load up to that moment -> it came"""
    assert G.gstart(NEW) == WAIT
    if at == "queued":
        return True, None
    res, k = None, 0
    for i in range(400):
        if (at == "after" and res) or (isinstance(at, str) and at[:4] == "read" and k == int(at[4:])) or G.cg()["phase"] == at:
            return True, res
        step()
        k += 1
        res = res or K.result()
    return False, res


def go(what, at):
    seen, res = (True, None) if at == "none" else reach(at)
    w0 = w32(DISK + 0x124)
    if what == "load":
        assert s.request_load(X.encode())[0]
    else:
        tcall(PUSH[what], DISK, K._str(0xB00, "Boot"))
    asked = w32(DISK + 0x124) != w0
    for i in range(400):
        step()
        res = res or K.result()
        if (res or at == "none") and w32(DISK + 0x120) == w32(DISK + 0x124) and not G.cg()["phase"] and i > 12:
            break
    step(150, gui=False)
    step(12)
    page = G.cells(G.gsave("now")[1])
    out = dict(seen=seen, asked=asked, res=res and G.STAT[res["status"]], cg=G.cg(), muted=[rc for rc in ALLP if K.pad_status(rc)["muted"]],
               is_=("old" if page == OLDC else "new" if page == NEWC else "neither"), lanes=sum(1 for v in K.lane_states() if v), top=w32(fwrig.TOP),
               done=w32(DISK + 0x120) == w32(DISK + 0x124))
    ROWS.clear()
    note((1, 3))
    step(12, gui=False)
    out["peak"] = round(float(np.abs(K.bus_f(ROWS, *range(8))).max()), 4)
    if what != "load":
        out["after"] = G.STAT[G.gload(P0)["status"]]
        step(4)
        out["after"] = out["after"], G.cells(G.gsave("after")[1]) == OLDC, sum(1 for v in K.lane_states() if v)
    return dict(out, crash=list(s.b.crashes))


K.play()
step(4)
for rc in SND:
    note(rc)
step(8)
MOMENTS = ["queued", "read3", "read12", G.FADE, G.CLOSE, G.TAKES, G.PUT, G.READ, "after"]
base = K.forked(go, "load", "none") if "load" in SEL else None
for what in ("load", "clean", "pack"):
    if what not in SEL:
        continue
    ats = MOMENTS if what != "pack" else ["read3", G.CLOSE, G.PUT]
    got, bad = {}, {}
    for at in ats:
        r = got[at] = K.forked(go, what, at)
        ok = r["seen"] and r["asked"] and r["done"] and not r["muted"] and not r["cg"]["phase"] and not r["cg"]["full"] and not r["cg"]["give"] and not r["crash"] \
            and r["peak"] > 0.01 and r["lanes"] == 16
        if what == "load":
            ok = ok and r["is_"] == "old" and r["res"] == ("OK" if at == "after" else "BUSY") and r["top"] == base["top"]
        else:
            ok = ok and (r["is_"], r["res"]) in ((("new", "OK"),) if not isinstance(at, str) or at == "after" else (("old", "BUSY"), ("new", "OK"))) \
                and r["after"] == ("OK", True, 16)
        if not ok:
            bad[at] = r
    check(f"{what}: asked for at {len(ats)} moments of a .clipgrp load: " + ("the project's 16 pads and 16 takes, unmuted, the memory as without the page"
          if what == "load" else "the old grid whole or the new one, as it was said; a page after it has its 16 takes"), not bad,
          bad or {k: (v["is_"], v["res"]) for k, v in got.items()})
    print("   ", {k: (v["is_"], v["res"]) for k, v in got.items()})


def in_clip(at):
    """the project load as a .clip with 2 takes is on its way over a pad that has none -> the takes there are after it"""
    assert K.load_start((2, 2), CLIP) == WAIT
    res = None
    for i in range(200):
        if (at == "read" and i == 1) or e.r8(w32(J3 + 8) + 0x700) == at:
            break
        step()
        res = res or K.result()
    seen = not res
    assert s.request_load(X.encode())[0]
    step(260)
    K.result()
    return seen, sum(1 for v in K.lane_states() if v), G.cells(G.gsave("now")[1]) == OLDC, list(s.b.crashes)


if "clip" in SEL:
    CLIP = K.save((1, 3), "c")[1].replace(b"s.wav", b"b.wav")
    assert CLIP.count(b'src="lv') == 2
    assert G.gload(G.wrap([re.sub(r'<modsource [^>]*src="lv[^>]*/>', "", c) for c in OLDC]))["status"] == OK   # (its takes need lanes)
    step(6)
    q = {at: K.forked(in_clip, at) for at in ("read", 2, 3, 4)}     # P_FADE, P_CLOSE, P_READ
    check("clip: a project load at 4 moments of a .clip's: the project's 16 takes", all(v == (True, 16, True, []) for v in q.values()), q)


def second(at):
    seen, _ = reach(at)
    a = G.STAT[G.gstart(NEW, "y.clipgrp")]
    b = G.STAT[K.load_start((0, 0), CLIP)]
    r = K.finish(900)
    step(4)
    return seen, a, b, G.STAT[r["status"]], r["kind"], G.cells(G.gsave("now")[1]) == NEWC, G.cg()["phase"], list(s.b.crashes)


if "one" in SEL:
    CLIP = K.save((1, 3), "c")[1]
    q = {at: K.forked(second, at) for at in ("read3", G.FADE, G.PUT)}
    check("one: a second page and a .clip meanwhile: refused, the first one whole", all(v[0] and v[1:3] == ("BUSY", "BUSY") and v[3:] == ("OK", G.CLIPS, True, 0, []) for v in q.values()), q)
K.finish_file("test_clipgrp_race2" if "clean" in SEL else "test_clipgrp_race")
