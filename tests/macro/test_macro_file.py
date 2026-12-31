"""MAC1 .. MAC4 (2.12) in the files (macro.c mac_load, mac_set). The whole firmware, noise at power-on, an exFAT card in memory
(undorig.py: a pad of every kind).
- A project without macros is saved byte for byte as by CYBER2.11: an empty one, one with a pad of every kind, slots and takes; so is one
  whose macros were turned and are at 0 again.
- The four values and their slots (CC, MOD SEQ) are the project's: saved as macro1 .. macro4 in the EQ's cell, a value at 0 left out; loaded
  they are heard at once; saved again: the same bytes. Another project, an empty one: none of them left. Values out of range are held in it.
  A record that has some already when the file's four come: the file's value, once; none if the file has none.
- A .clip, a .clipgrp, COPY and PASTE carry a pad's slots on macros, .fx1 .. .fx4 an FX's (names mod5 .. mod8), never the values: the
  open project keeps its own; UNDO of each load too.
The files of CYBER2.11: this script on its tree (python test_macro_file.py pin)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import subprocess

PIN, FX_PART = sys.argv[1:] == ["pin"], sys.argv[1:] == ["fx"]
sys.argv = sys.argv[:1]


def fx_part():
    """one FX as a file: fxfilerig.py's own unit"""
    import fxfilerig as F
    from macrig import CODES, EQ, IDS_M, row
    at = (0x38, 0x37, 0x166, 0x16A)                         # a setting of each: Delay, Reverb, FX 3, FX 4
    for k in range(4):
        F.slot(k, at[k], 0, CODES[k], 100 * (k + 1))
        F.slot(k, at[k], 1, CODES[3 - k], -700)
    for k, v in enumerate((300, 0, 1000, 5)):
        F.s.call(F.S["mac_set"] | 1, k, v)
    F.slot("eq", IDS_M[0], 0, 0x8000 | 21, 1000)
    eq, was = (F.knobs("eq"), F.slots("eq")), F.all_now()
    card = F.new_card({})
    r = [F.fsave(k, f"n{k}") for k in range(4)]
    files = {p[-3:]: d.decode("utf-8-sig") for p, d in card.tree().items() if p.startswith("\\FX\\")}
    F.check(".fx1 .. .fx4: an FX's slots on macros under the names mod5 .. mod8, no macro's value or slot", [x["status"] for x in r] == [F.OK] * 4 and
            all(f'src="mod{5 + k}"' in files[f"fx{k + 1}"] and f'src="mod{8 - k}"' in files[f"fx{k + 1}"] and "macro" not in files[f"fx{k + 1}"] for k in range(4)), files)
    for k in range(4):
        F.slot(k, at[k], 0, 0x1C, 1)
        F.slot(k, at[k], 1, 0x1D, 2)
    F.s.call(F.S["mac_set"] | 1, 0, 450)
    eq[0][IDS_M[0]] = 450
    other = F.all_now()
    r = [F.fload(k, f"\\FX\\n{k}.fx{k + 1}") for k in range(4)]
    F.check("...loaded: the slots back, the macros as they stand", [x["status"] for x in r] == [F.OK] * 4 and [F.slots(k) for k in range(4)] == [w[1] for w in was[:4]] and
            (F.knobs("eq"), F.slots("eq")) == eq, ([x["status"] for x in r], F.knobs("eq"), F.slots("eq")))
    u = [F.undo(k) for k in range(4)]
    F.check("...UNDO: the slots before it, the macros as they stand", u == [1] * 4 and F.all_now() == other, u)
    assert row(EQ) == F.cell("eq")


if FX_PART:
    fx_part()
    sys.exit(0)

import undorig as R  # noqa: E402
from undorig import *  # noqa: E402,F401,F403
import clipgrprig as G  # noqa: E402
import cliprig as K  # noqa: E402
from macrig import CODES, EQ, IDS_M, fxcell, row  # noqa: E402
from unicorn import UC_HOOK_CODE  # noqa: E402
from unicorn.arm_const import UC_ARM_REG_R1 as R1  # noqa: E402

QUEUE, COPY_, PASTE_ = 0x24000DE0, 0x29, 0x2A
HERE = "mac_set" in e.sym
sha = lambda b: (hashlib.sha256(b).hexdigest()[:16], len(b))
BLANK = BOOTED if isinstance(BOOTED, str) else BOOTED.decode()
PROJECTS = {"an empty one": BLANK, "a pad of every kind, slots and takes": R.X, "another": R.Y}


def plain():
    out = {}
    for n, x in PROJECTS.items():
        R.into(x) if n != "an empty one" else (load(x.encode()), s.settle(30), step(3))
        out[n] = sha(G.psave())
    return out


if PIN:
    print("WAS =", K.forked(plain))
    sys.exit()
WAS = {'an empty one': ('35422f0b36932899', 147872), 'a pad of every kind, slots and takes': ('da87d625f5f20c68', 152602),
       'another': ('63c015073c4b57c8', 154199)}
if not HERE:
    check("this build has MAC1 .. MAC4 (macro.c)", False)
    K.finish_file("test_macro_file")
got = K.forked(plain)
check("no macro: a project is saved byte for byte as by CYBER2.11: " + ", ".join(PROJECTS), got == WAS, got)

mods = lambda a: sorted((d, t, c, v) for v, c, d, t in (struct.unpack("<iHHh", uc.mem_read(w32(a + 0x10) + 12 * i, 10)) for i in range(r16(a + 0x14))))
macs = lambda: [K.store_dump(row(EQ))[1].get(i, 0) for i in IDS_M]
stored = lambda: sorted(set(K.store_dump(row(EQ))[1]) & set(IDS_M))
heard = lambda: [round(struct.unpack("<f", uc.mem_read(w32(0x2400A9C0 + 0x9A74) + 0xD71C - 0x64 * k, 4))[0], 4) for k in range(4)]
line = lambda d, c, t, a, x="": f'<modsource dest="{d}" src="{c}" slot="{t}" amount="{a}"{x}/>\n'
on = lambda x, rc, *sl: K.cellsub(x, rc, lambda c: c.replace("<slices", "".join(line(*q) for q in sl) + "<slices", 1))
P1, P2, P3 = (0, 0), (0, 2), (1, 2)
S1, S2, S3 = [("panpos", "mod5", 0, 400)], [("gaindb", "mod6", 2, -250), ("panpos", "mod7", 0, 900)], [("pitch", "mod8", 0, 90)]
SLOTS = on(on(on(R.X, P1, *S1), P2, *S2), P3, *S3)            # a Sample, a Clip, a Granular pad's slots on macros


def with_macros(x, vals, slots=()):
    x = fxcell(x, EQ, {f"macro{k + 1}": v for k, v in enumerate(vals) if v is not None})
    i = x.index("</cell>", x.index(f'<cell row="{EQ}" layer="3"'))
    return x[:i] + "".join(line(*q) for q in slots) + x[i:]


CC21 = ' mchan="4" ccnum="21"'
MINE = [("macro1", "midicc", 0, -1000, CC21), ("macro3", "seq2g3", 1, 500), ("macro4", "midicc", 2, 1000, ' mchan="0" ccnum="7"')]
FULL = with_macros(SLOTS, (250, None, 1000, 7), MINE)
EQS = [(IDS_M[0], 0, 0x8000 | 4 << 7 | 21, -1000), (IDS_M[2], 1, None, 500), (IDS_M[3], 2, 0x8000 | 7, 1000)]
pad_mods = lambda rc: [m for m in mods(K.pad_cell(rc)) if m[2] in CODES]


def round_trip():
    o = {}
    R.into(SLOTS)
    o["none"] = sha(G.psave())
    R.into(FULL)
    o["there"], o["heard"], o["slots"], o["pads"] = macs(), heard(), mods(row(EQ)), [pad_mods(p) for p in (P1, P2, P3)]
    o["stored"] = stored()
    a = G.psave()
    t = a.decode("utf-8-sig")
    o["cell"] = re.search(r'<cell row="2" layer="3".*?</cell>', t, re.S).group(0)
    o["elsewhere"] = "macro" in t.replace(o["cell"], "")
    R.into(R.Y)
    o["Y"] = macs(), heard(), mods(row(EQ)), stored(), sha(G.psave())
    R.into(t)
    o["again"] = macs(), heard(), G.psave() == a
    load(BLANK.encode())
    s.settle(30)
    step(3)
    o["blank"] = macs(), heard(), mods(row(EQ)), stored(), sha(G.psave())
    R.into(FULL)
    for k, v in enumerate((0, 0, 0, 0)):                    # turned to 0, their slots taken off
        s.call(e.sym["mac_set"] | 1, k, v)
    uc.mem_write(row(EQ) + 0x14, b"\0\0")
    step(40)
    o["at 0"] = macs(), heard(), sha(G.psave())
    R.into(with_macros(R.X, (5000, -5, "abc", 1000)))
    o["range"] = macs(), heard()
    s.call(e.sym["mac_set"] | 1, 1, 77)
    s.call(e.sym["mac_set"] | 1, 0, 0)
    step(2)
    o["order"] = macs(), stored(), len(K.store_dump(row(EQ))[1])
    return o


o = K.forked(round_trip)
check("loaded: the values, heard at once (a MOD SEQ's added), their slots, the pads'", o["there"] == [250, 0, 1000, 7] and o["heard"][0] == 0.25 and o["heard"][1] == 0 and o["heard"][3] == 0.007 and
      [m[:2] + m[3:] for m in o["slots"]] == [q[:2] + q[3:] for q in EQS] and [m[2] for m in o["slots"]][::2] == [EQS[0][2], EQS[2][2]] and
      o["pads"] == [[(0x62, 0, CODES[0], 400)], [(0x04, 2, CODES[1], -250), (0x62, 0, CODES[2], 900)], [(0x5C, 0, CODES[3], 90)]], o)
c = o["cell"]
check("saved: in the EQ's cell, a macro at 0 left out, a CC with its channel and number, a MOD SEQ by its name; no macro anywhere else in the file",
      o["stored"] == sorted((IDS_M[0], IDS_M[2], IDS_M[3])) and ' macro1="250"' in c and "macro2" not in c and ' macro3="1000"' in c and ' macro4="7"' in c and not o["elsewhere"] and c.count("<modsource") == 3 and
      re.search(r'dest="macro1" src="midicc"[^>]*mchan="4"[^>]*ccnum="21"', c) and re.search(r'dest="macro3" src="seq2g3"', c), c)
check("saved again after a load of that file: the same bytes", o["again"] == (o["there"], o["heard"], True), o["again"])
check("another project, an empty one: no value, no slot of the last one's left; saved as by 2.11", o["Y"] == ([0] * 4, [0.0] * 4, [], [], WAS["another"]) and
      o["blank"] == ([0] * 4, [0.0] * 4, [], [], WAS["an empty one"]), (o["Y"], o["blank"]))
check("turned back to 0: saved byte for byte as a project that never had any", o["at 0"] == ([0] * 4, [0.0] * 4, o["none"]), (o["at 0"], o["none"]))
check("5000, -5, a word in the file: 100 %, 0, 0", o["range"] == ([1000, 0, 0, 1000], [1.0, 0.0, 0.0, 1.0]) and
      o["order"] == ([0, 77, 0, 1000], sorted((IDS_M[1], IDS_M[3])), 24), (o["range"], o["order"]))


def twice(x):
    """project x loaded, macro 1 and 2 (40 %, 9 %) in the loader's record just before it is given the file's four"""
    seen = []

    def put(uc_, a, sz, _):
        st = uc.reg_read(R1)
        n = r16(st + 10)
        for i, v in ((IDS_M[0], 400), (IDS_M[1], 90)):
            uc.mem_write(w32(st + 4) + 8 * n, struct.pack("<HHi", i, 0, v))
            n += 1
        uc.mem_write(st + 10, struct.pack("<H", n))
        seen.append(n)
    uc.hook_add(UC_HOOK_CODE, put, begin=e.sym["mac_load"] & ~1, end=e.sym["mac_load"] & ~1)
    uc.ctl_flush_tb()
    R.into(x)
    st = row(EQ)
    return seen, sorted(i for i in (r16(w32(st + 4) + 8 * k) for k in range(r16(st + 10))) if i in IDS_M), macs(), heard()


a, b = K.forked(lambda: twice(FULL)), K.forked(lambda: twice(R.Y))
check("a record that has two of them already: the file's values, each once; none if it has none", a[0] == b[0] == [24] and a[1:3] == (sorted((IDS_M[0], IDS_M[2], IDS_M[3])), [250, 0, 1000, 7]) and
      a[3][:2] == [0.25, 0.0] and b[1:] == ([], [0] * 4, [0.0] * 4), (a, b))


# ---- what carries pads
def msg(mid, rc):
    n = e.r32(QUEUE + 0x604)
    uc.mem_write(QUEUE + (n & 63) * 24, struct.pack("<HHIHHIII", mid, 0, 0x080CFBA4, rc[0] << 4 | rc[1], 0, 0, 0, 0))
    e.w32(QUEUE + 0x604, n + 1)
    step(3)


def carried():
    o = {}
    R.into(FULL)
    (st, clip), (sg, page) = K.save(P2, "c"), G.gsave("page")
    o["saved"] = st, sg, b"macro" in clip, b"macro" in page, [f'src="mod{n}"'.encode() in clip for n in (6, 7)], [page.count(f'src="mod{n}"'.encode()) for n in (5, 6, 7, 8)]
    s.call(0x0809EAEC, APP, 2, 0, 0)                        # (the Pads screen)
    step(5)
    msg(COPY_, P2)
    msg(PASTE_, (3, 3))
    o["pasted"] = pad_mods((3, 3)) == pad_mods(P2) != [], macs()
    mine = with_macros(R.Y, (None, 600, 40, None), MINE[:1])
    want = [0, 600, 40, 0]
    R.into(mine)
    eq = mods(row(EQ))
    for name, rc, how in (("clip", (3, 3), lambda: K.load_clip((3, 3), clip)["status"]), ("group", P2, lambda: R.STAT.index(R.page(page)))):
        g0 = G.grid()
        st = how()
        step(10)
        a = st, pad_mods(rc), macs() == want, mods(row(EQ)) == eq, heard()[1:3]
        o[name] = a, R.undo(), R.differ(g0, G.grid()), macs() == want, mods(row(EQ)) == eq
    return o


o = K.forked(carried)
CLIPS_, KEPT = [(0x04, 2, CODES[1], -250), (0x62, 0, CODES[2], 900)], (True, True, [0.6, 0.04])
check("a .clip and a .clipgrp hold the pads' slots on macros (mod5 .. mod8), no macro's value", o["saved"] == (0, 0, False, False, [True, True], [1, 1, 1, 1]), o["saved"])
check("COPY, PASTE: the same slots on the other pad", o["pasted"] == (True, [250, 0, 1000, 7]), o["pasted"])
for name in ("clip", "group"):
    check(f"a .{'clip' if name == 'clip' else 'clipgrp'} loaded in another project: the slots there, on that project's own macros; UNDO: as before",
          o[name] == ((0, CLIPS_, *KEPT), "OK", [], True, True), o[name])

r = subprocess.run([sys.executable, "-B", "tests/macro/test_macro_file.py", "fx"], capture_output=True, text=True)
lines = [x for x in r.stdout.splitlines() if x[:5] in ("PASS ", "FAIL ")]
print("\n".join(x for x in lines if ".fx1" in x or x.startswith(("PASS ...", "FAIL"))))
check("one FX's file (the three above)", not r.returncode and sum(x.startswith("PASS ...") or ".fx1" in x for x in lines) == 3 and not [x for x in lines if x[:4] == "FAIL"],
      r.stdout[-600:] + r.stderr[-600:])
K.finish_file("test_macro_file")
