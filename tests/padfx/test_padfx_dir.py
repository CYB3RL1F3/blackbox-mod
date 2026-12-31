"""A slice's Direction on a pad that holds one of Main+'s settings (2.9). The pad's store then has the settings of
padfx.h after the Direction words: the readers of the words (stretch_dsp.c dir_word, wtwave.c sd_words / sd_has) go on
through them. Whole firmware, noise at power-on, FZ + DN.
  SOUND: a Slicer pad with its 16 slices Reversed / Glitch, a hit: with a Main+ setting in the store, added by hand or by the
    file, or used and put back to Off, the output is the pad's own without one, sample for sample (and not the Forward pad's).
  SCREEN: its Waveform with a Reversed, a Glitch and a Random slice: the same pixels with and without a Main+ setting.
Fails when a reader stops at the first entry that is not a Direction word: the slices play and draw Forward."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import os

fails = []


def check(label, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + label + ("" if ok else f"  [{str(detail)[:600]}]"), flush=True)
    if not ok:
        fails.append(label)


def parts(jobs):
    """each job in its own process, at the same time -> their answers"""
    import pickle
    run = []
    for f, *a in jobs:
        r, w = os.pipe()
        pid = os.fork()
        if not pid:
            os.close(r)
            try:
                v = pickle.dumps(f(*a))
            except BaseException as ex:  # noqa: BLE001
                v = pickle.dumps(f"{type(ex).__name__}: {ex}")
            with os.fdopen(w, "wb") as o:
                o.write(v)
            os._exit(0)
        os.close(w)
        run.append((pid, r))
    out = []
    for pid, r in run:
        with os.fdopen(r, "rb") as i:
            out.append(pickle.loads(i.read()))
        os.waitpid(pid, 0)
    return out


REV, GLITCH = "1431655765", "-1431655766"               # 16 slices, 2 bits each: 01.., 10..
AT = '<cell row="1" column="0" layer="0"'               # pad 5: the Slicer


def play(u, extra, edits):
    """the project with the pad's own settings (extra, in its file), edits by hand, then the hit"""
    import re

    import numpy as np
    m = re.search(AT + r"[^\n]*>\n *<params ", u.x)
    u.load(u.x[:m.end()] + extra + u.x[m.end():])
    for kw in edits:
        u.set(4, **kw)
    u.play()
    u.on(4)
    y = []
    for _ in range(60):
        u.block()
        y.append(u.s.out()[:0x800])
    w = np.frombuffer(b"".join(y), np.int32).astype(np.int64)
    return b"".join(y), float(np.abs((w + (1 << 23)) % (1 << 24) - (1 << 23)).max()) / 2 ** 23


def sound(cases):
    """each case from the same boot"""
    from pdrig import Unit
    u = Unit(secs=3)
    return dict(zip([c[0] for c in cases], parts([(play, u, *c[1:]) for c in cases])))


def screen(dirs, edits):
    src = open("tests/chop/test_slicedir_vis.py").read()
    g = {"__name__": "slicedir_vis", "__file__": __file__}
    exec(compile(src[:src.index("\ndef main(")], "slicedir_vis_head", "exec"), g)
    from padfxrig import IDS
    r = g["Rig"](g["words"](g["D"]) if dirs else 0)
    for k, v in edits:
        r.s.call(r.e.sym["pf_ensure"], r.store, IDS[k])
        r.s.setting(r.store, IDS[k], v)
    r.screen(6)
    out = []
    for zoom, centre in g["VIEWS"][:3]:
        g["set_view"](r, zoom, centre)
        g["frames"](r, 24)
        out.append(r.pixels())
    return out


if __name__ == "__main__":
    W1, W2 = f'slicedir0="{REV}" ', f'slicedir0="{GLITCH}" '
    a, c, d, e = parts([
        (sound, [("Forward", "", []), ("Reversed", W1, []), ("Glitch", W2, []),
                 ("Reversed, moved", W1, [dict(cut=.4)]), ("Glitch, moved", W2, [dict(send=.3), dict(send=0)]),
                 ("Reversed, used", W1, [dict(filt=1), dict(filt=0)]), ("Reversed, the file", 'pfcutoff="400" pfres="300" pfmode="2" pddiv="2" pdfeedback="300" pdtype="2" pdtime="100" ' + W1, [])]),
        (screen, 1, []), (screen, 1, [(0, 400), (4, 2)]), (screen, 0, [])])
    check("the runs", not (bad := [v for v in (a, c, d, e, *(a.values() if isinstance(a, dict) else ())) if isinstance(v, str)]), bad)
    if not fails:
        check(f"SOUND: Forward, Reversed and Glitch slices sound, each its own way (peaks {[round(a[k][1], 3) for k in ("Forward", "Reversed", "Glitch")]})",
              len({a[k][0] for k in ("Forward", "Reversed", "Glitch")}) == 3 and min(v[1] for v in a.values()) > .01)
        for name in [n for n in a if "," in n]:
            k, v = name.split(",")[0], a[name]
            how = {"Reversed, moved": "Cutoff moved by hand", "Glitch, moved": "Send up, then back to 0", "Reversed, used": "Filter On, then Off",
                   "Reversed, the file": "Cutoff, Res, Mode, Sync, Feedback, the delay's Mode and Time in the project's file"}[name]
            check(f"SOUND: {k} slices, {how}: the same samples as without it", v[0] == a[k][0],
                  "Forward's" if v[0] == a["Forward"][0] else "others")
        check("SCREEN: a Reversed, a Glitch and a Random slice drawn, over three views", all(x != y for x, y in zip(c, e)))
        check("SCREEN: the same pixels once the pad holds a Cutoff and a Sync", c == d, [x == y for x, y in zip(c, d)])
    print(f"\n{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)
