"""A project load, Clean or Pack asked for in the middle of a .clip load over a playing pad (clipfile.c cf_cancel,
cf_frame, project_waits): the real clipfile.c and stock's own three commands on stock's one load block. Whole firmware
(cliprig.py); what saveload.c does with the commands at each of its own steps, with stand-ins: test_slorder.py.

  load     asked for as the clip is queued, in its fade (2), its close (3), its read (4) and while its note waits for the
           bar: the project's pad is there, unmuted, sounding, nothing waits for a bar; the clip said BUSY (OK at the bar)
  clean,   queued with it: the clip is refused and the old pad plays on; in the three steps (Pack: in one, the code is the
  pack     same): the clip is finished first, waits for its bar and sounds, the command runs to its end; a clip loaded after
           it takes the lanes back that stock's read of the project left (one a take)
Every case: the load block is given back, no phase is left, the pad is not muted, no crash.
Arguments: the cases to run (all). Mutation caught: cf_cancel lets the command go at once (clean, pack).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from cliprig import *   # noqa: F401,F403
import cliprig as K

if not HAVE:
    check("the firmware can load a .clip", False, "no sl_load / cf_tick")
    K.finish_file("test_clipfile_race")
SEL = set(sys.argv[1:]) or {"load", "clean", "pack"}
T = (2, 1)
CF = 0x700                                               # saveload.h SL_CLIP: phase, full, id, play, muted ...
FADE, CLOSE, READ = 2, 3, 4
PUSH = {"clean": 0x080911C0, "pack": 0x0809113C}         # stock's: (disk object, project name)
LONG = 48000 * 8
s.card.files.update({"a.wav": K.sine(LONG, 150), "b.wav": K.sine(LONG, 400)})
X = project(BOOTED, [((0, 0), 0xC8)], 0x20, cc=False).decode()
load(X.encode())
s.settle(20)
RAW = re.sub(rb"<modsource [^>]*/>\s*", b"", K.save((0, 0), "g")[1])
RAW = K.setp(RAW, outputbus=2, fx1send=0, fx2send=0, res=0, dualfilcutoff=0, envattack=0, envsus=1000, envrel=0, samtrigtype=0,
             loopmode=1, samlen=LONG, loopend=LONG)
A = RAW.replace(b"s.wav", b"a.wav")
B = K.with_take(RAW.replace(b"s.wav", b"b.wav"), 0x11)
lanes = lambda: sum(1 for v in K.lane_states() if v)     # noqa: E731
state = lambda: w32(J3 + 8) + CF                         # noqa: E731


def hz(rows):
    z = K.bus_f(rows, 6).reshape(-1)
    up = np.where((z[:-1] <= 0) & (z[1:] > 0))[0]
    return None if len(up) < 3 or np.abs(z).max() < 1e-3 else round(48000 * (len(up) - 1) / (up[-1] - up[0]))


assert K.load_clip(T, A)["status"] == OK                 # the old one plays: every case goes on from here
K.play()
note(T)
for i in range(500):
    if K.pad_status(T)["play"]:
        break
    step(gui=i % 3 == 0)
step(10)


def go(what, at):
    assert K.load_start(T, B) == WAIT
    res, seen = None, at == "queued"
    for i in range(120):
        if seen or (res and K.waiting(T) if at == "bar" else e.r8(state()) == at):
            seen = True
            break
        step()
        res = res or K.result()
    if what == "load":
        assert s.request_load(X.encode())[0]
    else:
        tcall(PUSH[what], DISK, K._str(0xB00, "Boot"))
    for i in range(200):
        step()
        res = res or K.result()
        if res and w32(DISK + 0x120) == w32(DISK + 0x124) and i > 12:
            break
    step(20)
    out = dict(seen=seen, res=res and STAT[res["status"]], name=K.cell_dump(K.pad_cell(T))["name"].split(b"\\")[-1].decode(),
               muted=K.pad_status(T)["muted"], left=(e.r8(state()), e.r8(state() + 1), K.waiting(T)),
               done=w32(DISK + 0x120) == w32(DISK + 0x124))
    ROWS.clear()
    note(T)
    step(20, gui=False)
    out.update(hz=hz(ROWS), peak=round(float(np.abs(K.bus_f(ROWS, *range(8))).max()), 3))
    if what != "load":
        st = K.load_clip(T, A)["status"]
        step(3)
        out["after"] = STAT[st], lanes()
    return dict(out, crash=s.b.crashes)


for what in ("load", "clean", "pack"):
    if what not in SEL:
        continue
    ats = {"load": ["queued", FADE, CLOSE, READ, "bar"], "clean": ["queued", FADE, CLOSE, READ], "pack": ["queued", CLOSE]}[what]
    got, bad = {}, {}
    for at in ats:
        r = got[at] = K.forked(go, what, at)
        ok = r["seen"] and r["done"] and not r["muted"] and r["left"][:2] == (0, 0) and not r["crash"] and r["peak"] > 0.05
        if what == "load":
            ok = ok and r["name"] == "s.wav" and not r["left"][2] and r["res"] == ("OK" if at == "bar" else "BUSY")
        else:
            ok = ok and (r["name"], r["res"], r["hz"] // 10 if r["hz"] else 0, r["left"][2]) == \
                (("a.wav", "BUSY", 15, 0) if at == "queued" else ("b.wav", "OK", 40, 1)) and r["after"] == ("OK", 1)
        if not ok:
            bad[at] = r
    check(f"{what}: asked for at {len(ats)} moments of a .clip load: " + ("the project's pad, unmuted, sounding" if what == "load" else
          "the old pad or the whole new one, sounding; the lanes come back"), not bad, bad or got)
K.finish_file("test_clipfile_race")
