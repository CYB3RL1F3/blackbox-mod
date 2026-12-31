"""The Pads page's .clipgrp on a real card (clipgrp.c cg_write, cg_read): the firmware's own FatFs on an exFAT volume (slrig.py,
cardrig.py) in the place of the other tests' stand-in, which finds a name and any byte of a file for nothing. 14 Samples from a folder
of 150 files, a LIVE REC take of 4,000 points, a Multisample of 128 zones from another.

  save     the page's file in its folder, whole: read back it is the grid
  pass     what a pass of the disk task costs, which also feeds the streams of the pads that play on: the file is read a buffer a
           pass, then a <cell> or a few, then one WAV is looked for: never more transfers than its folder read once
  out      the card taken out at 9 moments of it: SL_E_CARD, the grid, the zones and the memory as they were; back in: loaded whole
Written to catch: all the WAVs looked for in one pass (pass), the texts of the takes kept after a refusal (out).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

from unicorn import UC_HOOK_BLOCK

import slrig
from slrig import *  # noqa: F403

if "cg_late" not in S:
    check("the firmware can save and load the Pads page", False, "no cg_late")
    print("1 FAIL")
    sys.exit(1)
for n in slrig.NAMES:                             # the real files, not stand-ins
    e.stubs.pop(S[n], None)
e.stub(0x0804C714)                                # the GUI's stop-all: here only the rig's changed card sends it
uc.ctl_flush_tb()
STAT = "OK WAIT BUSY ROOM CARD FULL BAD WAV ZONES EXISTS SOME".split()
cstr = lambda a: bytes(uc.mem_read(a, 256)).split(b"\0")[0].decode("latin1")  # noqa: E731
COST = {"n": 0}


def there(files, clusters=4096, spc=64):
    """a card with this and the project on it, the project loaded (the GUI finds the new card about 115 frames later)"""
    c = new_card({"\\Presets\\Boot\\preset.xml": BOOTED, **files}, clusters, spc)
    settle()
    return c


def settle():
    for _ in range(140):
        disk()
        frame()
        s.audio_block()
        result()


def grid():
    out = []
    for q in range(16):
        a = APP + 0x1840 + (q >> 2) * 0xF0 + (q & 3) * 0x30
        ms, mn = w32(a + 0x10), e.r16(a + 0x14)
        mods = [struct.unpack("<iHHhH", bytes(uc.mem_read(ms + 12 * i, 12)))[:4] for i in range(mn)] if ms else []
        out.append((e.r8(a + 8), sorted(bytes(uc.mem_read(w32(a + 4) + 8 * i, 8)) for i in range(e.r16(a + 0xA))), cstr(w32(a + 0x18)),
                    [(m[0], m[1] & 0xE000 == 0x2000, m[2], m[3]) for m in mods]))
    z = [(i, cstr(w32(a + 0x10)), sorted(bytes(uc.mem_read(w32(a + 4) + 8 * i, 8)) for i in range(e.r16(a + 0xA))))
         for i in range(0x240) for a in [APP + 0x3078 + i * 0x28] if cstr(w32(a + 0x10))]
    return out, z


def go(each=None, limit=1500, count=False):
    """the request to its end -> its result, [(transfers, instructions)] of the disk passes (a block's bytes / 2: at most its
    instructions; 0 without count)"""
    out = []
    hook = count and uc.hook_add(UC_HOOK_BLOCK, lambda u, a, z, d: COST.update(n=COST["n"] + z // 2))
    uc.ctl_flush_tb()
    for i in range(limit):
        COST["n"], o = 0, len(ON_IT[0].ops)
        disk()
        out.append((len(ON_IT[0].ops) - o, COST["n"]))
        if each:
            each(i)
        frame()
        s.audio_block()
        r = result()
        if r:
            if hook:
                uc.hook_del(hook)
                uc.ctl_flush_tb()
            return r, out
    raise AssertionError("the request did not end")


B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def take(n):
    """a take of n points, the format 0x20 (liverec_xml.c)"""
    def v(x):
        o = []
        while x > 0x7F:
            o.append(x & 0x7F | 0x80)
            x >>= 7
        return o + [x]
    raw, was = [0x20, 16] + v(0) + v(3 * n) + v(n), 0
    for i in range(n):
        h = struct.unpack("<I", struct.pack("<f", 0.001 * (i % 700)))[0]
        d = (h - was + (1 << 31)) % (1 << 32) - (1 << 31)
        raw += v(3 if i else 0) + v((d << 1 ^ d >> 31) & 0xFFFFFFFF)
        was = h
    raw += [sum(raw) & 0xFF, sum(raw) >> 8 & 0xFF]
    bits = "".join(f"{b:08b}" for b in raw)
    t = "".join(B64[int(bits[i:i + 6].ljust(6, "0"), 2)] for i in range(0, len(bits), 6))
    return "lv" + "&apos;".join(t[i:i + 448] for i in range(0, len(t), 448))


NZ = 128
KIT = [f"Kits\\Every sound there is\\Sound {i:03d} of this kit.wav" for i in range(150)]
ZON = [f"Multisamples\\Grand Piano\\Grand Piano {i:03d} v{i % 4}.wav" for i in range(NZ)]
card = there({**{"\\" + n: fwrig.wav16(400) for n in KIT + ZON}, "\\Clips\\none.txt": b"x"})
empty = grid()
assert save(CLIPS, 0, "\\Clips", "Bare") == WAIT
r, _ = go()
BARE = card.tree()["\\Clips\\" + r["name"]].decode("utf-8-sig")
cells = re.findall(r"<cell .*?</cell>", BARE, re.S)
check(f"save: {r['name']}: {len(BARE):,} B, the 16 pads", r["status"] == OK and r["name"].lower() == "bare.clipgrp" and len(cells) == 16, r)
T4000 = take(4000)
for q in range(15):
    cells[q] = cells[q].replace('filename=""', f'filename="{KIT[10 * q + 5]}"').replace('type="samtempl"', 'type="sample"')
cells[2] = cells[2].replace(KIT[25], "").replace('cellmode="0"', 'cellmode="0" multisammode="1"')
cells[4] = cells[4].replace("<slices", f'<modsource dest="dualfilcutoff" src="{T4000}" slot="1" amount="1000"/>\n<slices', 1)
zs = [f'<cell row="{i}" filename="{n}" type="asset">\n<params rootnote="{i % 128}" keyrangebottom="{i % 100}" keyrangetop="{i % 128}" velroot="60" '
      f'velrangebottom="0" velrangetop="127" asssrcrow="0" asssrccol="2" samstart="0" samlen="400"/>\n</cell>' for i, n in enumerate(ZON)]
PAGE = ('\ufeff<?xml version="1.0" encoding="UTF-8"?>\n<document>\n<session version="2">\n' + "\n".join(cells + zs) + "\n</session>\n</document>\n").encode()
card = there({**{"\\" + n: fwrig.wav16(400) for n in KIT + ZON}, "\\Clips\\page.clipgrp": PAGE, "\\Clips\\bare.clipgrp": ("\ufeff" + BARE).encode()})

# ------------------------------------------------------------------------------------------------ pass
assert load(CLIPS, 0, "\\Clips\\page.clipgrp") == WAIT
r, P = go(count=True)
full = grid()
FOLDER = 150 * 5 * 32 // 512                      # the bigger folder's sectors: five 32-byte entries a file
most, instr = max(P)[0], max(p[1] for p in P)
print(f"   {len(PAGE):,} B, 14 WAVs, {NZ} zones, a take of 4,000 points: {len(P)} passes, at most {most} transfers, {instr:,} instructions")
check(f"pass: loaded; no pass over {FOLDER + 80} transfers (a folder read once: {FOLDER}, or a <cell>) or 12 M instructions", r["status"] == OK and most <= FOLDER + 80
      and instr < 12_000_000, (r, sorted(P)[-4:], instr))
check("pass: 15 pads, 128 zones, the take", len(full[1]) == NZ and [f[2] for f in full[0]] == [KIT[10 * q + 5] if q != 2 else "" for q in range(15)] + [""]
      and [any(m[1] for m in f[3]) for f in full[0]] == [q == 4 for q in range(16)], [f[2:] for f in full[0]])
assert save(CLIPS, 0, "\\Clips", "Again") == WAIT
r, _ = go()
back = card.tree()["\\Clips\\" + r["name"]].decode("utf-8-sig")
nm = lambda t: [x.lstrip("\\") for x in re.findall(r'filename="([^"]*)"', t.replace("\\\\", "\\"))]   # noqa: E731
check("save: the page back in a file: every WAV, zone and the take's 4,000 points", r["status"] == OK and nm(back) == nm(PAGE.decode("utf-8-sig")) and T4000.replace("&apos;", "") in back.replace("&apos;", "").replace("'", ""),
      (r, nm(back)[:4], len(back)))

# ------------------------------------------------------------------------------------------------ out
load(CLIPS, 0, "\\Clips\\bare.clipgrp")
r, _ = go()
settle()
bare, mem0, bad = grid(), heap(), []
check("the page of 16 empty pads: loaded", r["status"] == OK and bare == empty, r)
for at in (0, 1, 2, 3, 6, 9, 14, 40, 110):
    assert load(CLIPS, 0, "\\Clips\\page.clipgrp") == WAIT
    r, P = go(each=lambda i: setattr(ON_IT[0], "out", i >= at))
    ON_IT[0].out = False
    now = grid() == bare
    settle()                                      # the GUI finds the card again and loads the project
    if r["status"] != CARD or r["more"] or not now or heap() != mem0:
        bad.append((at, STAT[r["status"]], r["more"], now, heap(), mem0))
check("out: the card taken out at 9 moments: said, the grid and the memory as they were", not bad, bad)
load(CLIPS, 0, "\\Clips\\page.clipgrp")
r, P = go()
check("out: the card back: loaded whole", r["status"] == OK and grid() == full, r)
check("no crash", not s.b.crashes, s.b.crashes)
print(f"-- {time.time() - T0:.0f} s")
print("%d FAIL" % len(FAILS) if FAILS else "all pass")
sys.exit(bool(FAILS))
