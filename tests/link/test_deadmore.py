"""The smaller pieces of dead stock code reused for ours (dead.list): the proof each one is dead, the way test_deadcode.py proves
DEAD1 / DEAD2 (its decoder is used: every Thumb encoding that can reach an address, at every halfword of the image, and every
word as a pointer).
 1. STOCK: each range is a whole function, from its push to where the next one starts (dead7: the PLAY list's table, 100 pointers),
    nothing can fall into it, and the only things outside that reach it are the calls named in USERS;
 2. every one of those calls is code of ours now, or sits in DEAD1 / DEAD2 (stock's preset writer, itself dead);
 3. THE PATCHED IMAGE: nothing of stock's reaches a range but on a symbol of ours (a hook), no pointer word does, nor bank 2;
 4. each range holds this build's out/<name>.bin, inside its length, and stock's bytes after it;
 5. every stock function bank 1 calls by name (stock.h) starts at a function's first instruction or a known second entry, its
    symbol has the Thumb bit, and the ELF's calls go there."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import re
import struct
import subprocess

BASE, STOCK_END, CODE_END = 0x08040000, 0x080F1E78, 0x080CAB00
SETS = "solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave"
STOCK, IMG = open("firmware/BLACKBOX-3.1.9.bin", "rb").read(), open(f"out/{SETS}/BLACKBOX.bin", "rb").read()
B2 = open("out/bank2.bin", "rb").read()
src = open("tests/link/test_deadcode.py").read()
ns = {"struct": struct}
exec(src[src.index("def sext"):src.index("# ---- stock: dead ----")], ns)     # sext, targets, words
targets, words = ns["targets"], ns["words"]
OLD = ((0x08095328, 0x08095910), (0x08096754, 0x08096AD4))                      # DEAD1, DEAD2
USERS = {"dead3": {0x080BB286}, "dead4": {0x080A52EE, 0x080A58E6, 0x080A5B64, 0x080A6C86}, "dead5": {0x08096AC0},
         "dead6": {0x08095662, 0x08095696, 0x080956AC, 0x08095826}, "dead7": {0x0808E03C}}
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


R = {f[0]: (int(f[1], 16), int(f[1], 16) + int(f[2], 16)) for f in map(str.split, open("src/link/dead.list")) if f and f[0].startswith("dead")}
check("src/link/dead.list names the five ranges of this test and no other", set(R) == set(USERS), sorted(R))
inside = lambda a, r: r[0] <= a < r[1]  # noqa: E731
old = lambda a: any(inside(a, r) for r in OLD)  # noqa: E731
h = lambda im, a: struct.unpack_from("<H", im, a - BASE)[0]  # noqa: E731
code = STOCK[:CODE_END - BASE]
LEN = lambda x: 4 if x >> 11 in (0b11101, 0b11110, 0b11111) else 2  # noqa: E731


def half(a):
    """a is the second half of a 32-bit instruction from every one of 16 earlier decode starts"""
    for back in range(34, 66, 2):
        p = a - back
        while p < a:
            p += LEN(h(STOCK, p))
        if p == a:
            return False
    return True


def pool(a):
    """a is a constant right after a function's bx lr, which a load just before it reads (0x080a4f0c: 0x10624dd3, read by the ldr there)"""
    return h(STOCK, a - 2) == 0x4770 and any(t == a and 0 < a - s < 1024 and h(STOCK, s) >> 11 == 0b01001 and not half(s) for s, t in T_ST)


T_ST, T_IM, W_ST, W_IM, W_B2 = targets(STOCK, BASE), targets(IMG, BASE), words(STOCK, BASE), words(IMG, BASE), words(B2, 0x08100000)
nm = [l.split() for l in subprocess.run(["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines()]
ours = {int(p[0], 16) & ~1 for p in nm if len(p) == 3 and not p[2].startswith("stk_")}
for name, r in R.items():
    lo, hi = r
    data = name == "dead7"
    if data:
        tab = struct.unpack_from("<100I", STOCK, lo - BASE)
        text = lambda p: STOCK[p - BASE:STOCK.index(b"\0", p - BASE)].decode()  # noqa: E731
        check(f"{name}: stock's PLAY list, 100 name pointers (ALWAYS, 1% .. 99%), and the next table (Peak) after it",
              hi - lo == 400 and [text(p) for p in tab] == ["ALWAYS"] + [f"{i}%" for i in range(1, 100)]
              and text(struct.unpack_from("<I", STOCK, hi - BASE)[0]) == "Peak")
    else:
        starts = h(STOCK, lo) in (0xB570, 0xB530) or h(STOCK, lo) == 0xE92D
        nxt = h(STOCK, hi) in (0xB510, 0xE92D) or h(STOCK, hi) == 0xEEB7                   # the next function's first instruction
        falls = [a for a, t in T_ST if t == lo and a not in USERS[name] and not (a in range(lo, hi)) and not half(a)]
        check(f"{name}: a whole function of stock's, {lo:#x} (a push) to {hi:#x} (the next one)", starts and nxt and not falls,
              (hex(h(STOCK, lo)), hex(h(STOCK, hi)), falls))
    br = {a for a, t in T_ST if inside(t, r) and not inside(a, r) and a < CODE_END and not data and not half(a) and not pool(a)}
    pw = {a for a, w in W_ST if inside(w & ~1, r) and not inside(a, r) and a % 4 == 0}
    check(f"{name}: in stock only {len(USERS[name])} known user(s) reach it", br | pw == USERS[name], [hex(a) for a in br | pw])
    if data:
        lit = {a for a, t in T_IM if t == 0x0808E03C and a < CODE_END and not half(a)}      # who loads the pointer: r3 for one call
        want = [a for a in lit if h(STOCK, a) >> 8 == 0x4B]                                   # ldr r3, [pc, #n]
        t = {a: t for a, t in T_IM if a == 0x0808DD98}
        sym = {p[2]: int(p[0], 16) & ~1 for p in nm if len(p) == 3}
        check(f"{name}: its pointer is loaded once, into r3 for the call at 0x0808dd98, which is cond_register's (it ignores r3)",
              lit == set(want) and len(lit) == 1 and 0 < 0x0808DD98 - min(lit) < 40 and t.get(0x0808DD98) == sym["cond_register"],
              ([hex(a) for a in lit], t))
    else:
        now = {a: t for a, t in T_IM if a in USERS[name]}
        check(f"{name}: each of those calls goes to code of ours now, or was in DEAD1 / DEAD2",
              all(old(a) or now.get(a) in ours and not inside(now[a], r) for a in USERS[name]), {hex(a): hex(t) for a, t in now.items()})
    bad = [(hex(a), hex(t)) for a, t in T_IM if inside(t, r) and not inside(a, r) and a < STOCK_END and not old(a) and t not in ours
           and a < CODE_END and not half(a) and not pool(a)]
    ptr = [(hex(a), hex(w)) for a, w in W_IM if inside(w & ~1, r) and not inside(a, r) and a % 4 == 0 and (w & ~1) not in ours
           and a not in USERS[name]]
    b2 = [(hex(a), hex(w)) for a, w in W_B2 if inside(w & ~1, r)]
    check(f"{name}: in the patched image nothing else reaches it: no branch or load, no pointer word, nothing in bank 2",
          not bad and not ptr and not b2, (bad[:4], ptr[:4], b2[:4]))
    blob = open(f"out/{name}.bin", "rb").read()
    check(f"{name}: holds out/{name}.bin ({len(blob)} of {hi - lo} bytes), stock's bytes after it",
          0 < len(blob) <= hi - lo and IMG[lo - BASE:hi - BASE] == blob + STOCK[lo - BASE + len(blob):hi - BASE])

# ---- 5. src/core/stock.h
elf = subprocess.run(["arm-none-eabi-readelf", "-sW", "out/cave.elf"], capture_output=True, text=True, check=True).stdout
stk = {m[2]: (int(m[1], 16), m[0]) for m in re.finditer(r"\d+: ([0-9a-f]{8})\s+0 FUNC .*ABS (stk_0x[0-9a-f]{8})$", elf, re.M)}
bad = {k: hex(v[0]) for k, v in stk.items() if v[0] != int(k[4:], 16) | 1}
called = {t for a, t in T_ST if a < CODE_END} | {w & ~1 for a, w in W_ST if w & 1}
lone = [k for k in stk if int(k[4:], 16) not in called]
check(f"the {len(stk)} stock functions bank 1 calls by name: each symbol is its address + the Thumb bit, and an address stock's own code or "
      "tables reach too", len(stk) > 150 and not bad and not lone, (bad, lone))
print(f"{fails} failed")
sys.exit(1 if fails else 0)
