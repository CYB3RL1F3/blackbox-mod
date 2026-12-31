"""A Multisample's .clip on a real card (clipfile.c cf_read, cf_snap): what a pass of the disk task costs, which also
feeds the streams of every pad that plays. test_clipfile.py's card is a stand-in that finds a name for nothing; here the
firmware's own FatFs looks for it on an exFAT volume (slrig.py, cardrig.py), through the folder from its start.

  pass    128 zones in one folder: no pass looks through the folder more than once (128 WAVs in one pass were 2,380
          transfers, 0.8 s without a stream served); the settings, names and places of all the zones are the file's
  gone    two of the 128 are not on the card: the first named, the other counted, the pad as it was; the same right after it
          with none gone: the count starts again
  between the memory goes, the card is taken out, between two passes: said, the pad as it was, the next load whole
  576     every zone the project has: saved and loaded without a byte of permanent memory (the names have theirs from boot),
          the parser within what the file was let in with
Mutations run on this file, each caught: two WAVs a pass (pass), the room not looked at before the second parse (between),
the count of the missing ones kept (gone).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from unicorn import UC_HOOK_BLOCK, UC_HOOK_MEM_WRITE

import slrig
from slrig import *  # noqa: F403

for n in slrig.NAMES:                             # the real clipfile.c and seqfile.c
    e.stubs.pop(S[n], None)
e.stub(0x0804C714)                                # the GUI's stop-all: here only the rig's changed card sends it
uc.ctl_flush_tb()
STAT = "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES".split()
PRESET, PAD = "\\Presets\\Boot\\preset.xml", 0x02
DIR = "Multisamples\\Grand Piano"
cstr = lambda a: bytes(uc.mem_read(a, 256)).split(b"\0")[0].decode("latin1")  # noqa: E731


def clip(names):
    pad = ('<cell row="0" column="0" layer="0" filename="" type="sample">\n<params gaindb="-3000" cellmode="0" multisammode="1"/>\n'
           '<slices/>\n</cell>\n')
    zs = "".join(f'<cell row="{i}" filename="{n}" type="asset">\n<params rootnote="{i % 128}" keyrangebottom="{i % 100}" '
                 f'keyrangetop="{i % 128}" velroot="60" velrangebottom="0" velrangetop="127" asspadrow="0" asspadcol="0" '
                 f'samstart="0" samlen="400"/>\n</cell>\n' for i, n in enumerate(names))
    return ('\ufeff<?xml version="1.0" encoding="UTF-8"?>\n<document>\n<session version="2">\n' + pad + zs
            + "</session>\n</document>\n").encode()


def there(files, clusters=4096, spc=64):
    """a card with this and the project on it, the project loaded (the GUI finds the new card about 115 frames later)"""
    c = new_card({PRESET: BOOTED, **files}, clusters, spc)
    for _ in range(140):
        disk()
        frame()
        s.audio_block()
        result()
    return c


def setting(a, p):
    ok, r = s.call(0x08093E9C, a, p, on="gui")
    return r


def zones():
    """the pad's zones: name -> (root, lowest key)"""
    out = {}
    for i in range(0x240):
        a = APP + 0x3078 + i * 0x28
        nm = cstr(w32(a + 0x10))
        if nm and setting(a, 0xE8) << 4 | setting(a, 0xE9) == PAD:
            out[nm] = (setting(a, IDS["rootnote"]), setting(a, IDS["keyrangebottom"]))
    return out


def pad():
    a = APP + 0x1840 + (PAD >> 4) * 0xF0 + (PAD & 15) * 0x30
    k = e.r16(a + 0xA)
    return e.r8(a + 8), bytes(uc.mem_read(w32(a + 4), 8 * k)), cstr(w32(a + 0x18)), zones()


IDS = {}
for p in range(0x1F4):
    a = s.call(0x0808E33C, p, on="gui")[1]
    if a:
        IDS.setdefault(cstr(a), p)
COST = {"n": 0}


def go(each=None, limit=900, count=False):
    """the request to its end -> its result, [(transfers, instructions)] of the disk passes (a block's bytes / 2: at most
    its instructions; 0 without count)"""
    P = []
    hook = count and uc.hook_add(UC_HOOK_BLOCK, lambda u, a, z, d: COST.update(n=COST["n"] + z // 2))
    uc.ctl_flush_tb()
    for i in range(limit):
        COST["n"], o = 0, len(ON_IT[0].ops)
        disk()
        P.append((len(ON_IT[0].ops) - o, COST["n"]))
        if each:
            each(i)
        frame()
        s.audio_block()
        r = result()
        if r:
            if hook:
                uc.hook_del(hook)
                uc.ctl_flush_tb()
            return r, P
    raise AssertionError("the request did not end")


# ------------------------------------------------------------------------------------------------ pass
N = 128
names = [f"{DIR}\\Grand Piano {i:03d} v{i % 4}.wav" for i in range(N)]
CLIPS = {"\\Clips\\m.clip": clip(names), "\\Clips\\gone.clip": clip([n.replace(" 005 ", " 995 ").replace(" 127 ", " 997 ") for n in names]),
         "\\Clips\\one.clip": clip(names[:1]), "\\Clips\\two.clip": clip(names[:2])}
card = there({**{"\\" + n: fwrig.wav16(400) for n in names}, **CLIPS})
empty = pad()
assert load(CLIP, PAD, "\\Clips\\one.clip") == WAIT
wrote, at = [], [len(card.ops)]                   # passes that wrote to the card
r1, P1 = go(count=True, each=lambda i: (wrote.append(any(o[0] == "w" for o in card.ops[at[0]:])), at.__setitem__(0, len(card.ops))))
one = pad()
old = undo_files()
check("a Multisample with one zone: loaded, read in one pass; the next writes the pad it replaces for UNDO, the one after has nothing to do", r1["status"] == OK
      and list(one[3]) == names[:1] and list(old) == [UNDO1] and holds(old[UNDO1], 1 << PAD) and wrote[:3] == [False, True, False] and P1[2][0] == 0,
      (r1, one[3], P1, list(old), wrote[:4]))
print(f"   1 zone: {len(P1)} passes, at most {max(P1)[0]} transfers, {max(p[1] for p in P1):,} instructions")
assert load(CLIP, PAD, "\\Clips\\m.clip") == WAIT
r, P = go(count=True)
full = pad()
FOLDER = N * 4 * 32 // 512                        # the folder's sectors: four 32-byte entries a file
most, instr = max(P)[0], max(p[1] for p in P)
print(f"   {N} zones: {len(P)} passes, at most {most} transfers, {instr:,} instructions")
check(f"{N} zones in one folder: loaded, no pass over {FOLDER + 8} transfers (the folder read once: {FOLDER}) or 9 M instructions", r["status"] == OK
      and most <= FOLDER + 8 and instr < 9_000_000, (r, most, instr))
check("... every zone, its name and its settings", full[3] == {n: (i % 128, i % 100) for i, n in enumerate(names)}, len(full[3]))

# ------------------------------------------------------------------------------------------------ gone
mem0 = heap()
for k in range(2):
    load(CLIP, PAD, "\\Clips\\gone.clip")
    r, P = go()
    check(f"two of them gone{', again' * k}: the first named, one other, the pad as it was", r["status"] == WAV and r["name"] == names[5].replace(" 005 ", " 995 ")
          and r["more"] == 1 and pad() == full and heap() == mem0, (r, heap(), mem0))
load(CLIP, PAD, "\\Clips\\m.clip")
r, P = go()
check("... none gone, right after it: loaded", r["status"] == OK and r["more"] == 0 and pad() == full, r)

# ------------------------------------------------------------------------------------------------ between two passes
top = w32(fwrig.TOP)
assert top == mem0[0]
load(CLIP, PAD, "\\Clips\\two.clip")
r = None
disk()                                            # the file is read; the memory goes before the zones were looked for
e.w32(fwrig.TOP, w32(fwrig.LOW) + 0x8000)
for _ in range(6):
    disk()
    frame()
    r = r or result()
e.w32(fwrig.TOP, top)
check("the memory gone before the second parse: said, the pad as it was", r and r["status"] == ROOM and pad() == full, r)
load(CLIP, PAD, "\\Clips\\m.clip")
r, P = go(each=lambda i: setattr(ON_IT[0], "out", i >= 9))
ON_IT[0].out = False
check("the card taken out while the WAVs are looked for: said, the pad as it was", r["status"] == CARD and r["more"] == 0 and pad() == full, r)
for _ in range(140):                              # the GUI finds the card again and loads the project
    disk()
    frame()
    s.audio_block()
load(CLIP, PAD, "\\Clips\\m.clip")
r, P = go()
check("... the card back: loaded whole", r["status"] == OK and pad() == full, r)

# ------------------------------------------------------------------------------------------------ 576
names = [f"{DIR} {i % 6}\\Grand Piano {i:03d} v{i % 4}.wav" for i in range(0x240)]
card = there({**{"\\" + n: fwrig.wav16(16) for n in names}, "\\Clips\\all.clip": clip(names)}, 2048, 64)
mem0, low = heap(), {"min": 1 << 32}
hook = uc.hook_add(UC_HOOK_MEM_WRITE, lambda u, a, ad, z, v, d: low.update(min=min(low["min"], v & 0xFFFFFFFF)),
                   begin=fwrig.TOP, end=fwrig.TOP + 3)
assert load(CLIP, PAD, "\\Clips\\all.clip") == WAIT
r, P = go()
uc.hook_del(hook)
need = w32(state() + 0xA0 + 16)                 # struct core's need (saveload.c; 2.10 put a word before it, 2.11 another)
used = mem0[0] - low["min"]
z = zones()
print(f"   576 zones: {len(P)} passes, at most {max(P)[0]} transfers; the parser {used:,} B, let in with {need:,}")
check("576 zones: loaded, no permanent memory, the heap back, the parser within its room", r["status"] == OK and len(z) == 576
      and heap() == mem0 and used < need < 2 * used, (r, len(z), heap(), mem0, used, need))
assert save(CLIP, PAD, "\\Clips", "All") == WAIT
r, P = go()
check("... saved: no permanent memory, every zone in the file", r["status"] == OK and heap() == mem0
      and card.tree()["\\Clips\\" + r["name"]].count(b'type="asset"') == 576, (r, heap(), mem0))
check("no crash", not s.b.crashes, s.b.crashes)
print(f"-- {time.time() - T0:.0f} s")
print("%d FAIL" % len(FAILS) if FAILS else "all pass")
sys.exit(bool(FAILS))
