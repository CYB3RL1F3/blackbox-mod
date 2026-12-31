"""Settings-store capacity (patches/duck.py 0x080949E4 / 0x080949E8 / 0x08093F26, patches/comp.py 0x08094820) under Unicorn.

A settings store is {vtable, entries @+4, u8 type @+8, u16 count @+0xa, u16 cap @+0xc}, 8-byte entries {u16 id, i32
value}. Its capacity is fixed by the site that first allocates it (FUN_08093e6a: later calls only clear it), and
store_add 0x08093EF6 SILENTLY DROPS an add when count >= cap: a setting past the capacity is simply not there, no error.
Stock copies stores with raw memcpys of the source's count and no capacity check (pad copy / paste, mode switches, the
block copy FUN_08090704, slot for slot), and a pad cell holds type 3 or 0x4c in turn, so every store a pad's settings can
reach has the pads' capacity, 144 (110 + 8 for a Slicer's slice Directions, 2.6, + 9 for a pad's filter and delay, 2.10, + a Granular pad's
7 and the Clip's speed and texture, 2.12: 137 at most); the others (layers, sections, FX, seqmod, UNDO / scratch / clipboard) have 96, JOEBOX
2's: FUN_080949e4 has two entries, 0x080949e4 (144, stock's, so any caller not moved keeps 144) and 0x080949e8 (96).
test_storecopy.py proves, in a full boot and every copy path, that no raw copy goes from a 110-entry store into a smaller
one.

Real firmware runs for all of it, from the PATCHED image: the defaults FUN_08094a1c (cell create FUN_080949e4, then
FUN_08093f20 with every mod defaults hook it calls), FUN_08093f20 alone (the song cell's create site), the global
store's FUN_0809481C, the data block's constructors FUN_08090298 / FUN_0808FD30, store_add, the store allocator
FUN_08093e6a and the permanent SDRAM allocator FUN_0804436c. store_add is not stubbed: a code hook at its entry
watches every call, and fails the check on any call made with count >= cap (a dropped setting) or adding an id the
store already holds. Stubbed: nothing but the out-of-memory hang (FUN_0808a37c, raises).
Checked: every create site of the image and of bank 2 (a call, a tail call, or a pointer to the allocator, the way the
mod's C calls stock) and the capacity it encodes; the cell create's two entries (110 / 96) and every branch into it: the
96 entry's callers are exactly the 13 non-pad creates, the 110 entry's exactly the pads', the views' and FUN_08094a1c's;
its rewritten body on dirty SDRAM (the 0x90-byte table zeroed, r4..r11 kept, nothing more taken on a re-default);
FUN_08093f20's own site stays 110 (the fail-safe); every cell type (the 20 with defaults and type 0) through the 110
entry, the 96 entry and FUN_08093f20, and every type code 0..255 (only a Sample pad, type 3, needs more than 96); the
counts of a Sample pad (110: CYBERBOX's colour, name, Wavetable (with Unison) and Oscillator settings), an empty pad
(88: JOEBOX 2's 72 and the same 16, no LFO 1 as in stock), an empty Oscillator / Wavetable pad (94: + LFO 1, the
loader's walk adds it, chopmode.c lfo1_entry) and a pattern layer (15), each within its store with nothing dropped
(the largest, a Sample pad, fills its 110 exactly since the Wavetable's Unison: the next pad setting needs the 110 entry
and 0x08093F26 raised together); a store re-defaulted as another type does not grow; the global store; a whole data
block built (715 stores: pads and song at 110; pattern layers, sections, FX, seqmod at 96; 576 asset stores), each
created through the entry its caller's kind needs.
NOT run here: the engine's and the GUI's full boot (the census of 435 cell stores, 69 at 110 and 366 at 96, and every
raw copy: test_storecopy.py), a project load (it only overwrites existing ids), hardware.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import collections
import re
import struct

from unicorn import arm_const
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0

from emu import BASE, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
img = open(IMG, "rb").read()
e.uc.mem_map(0xC0000000, 0x4000000)                 # SDRAM: the permanent allocator's arena
e.uc.mem_map(0x2001D000, 0x3000)                    # DTCM's top: an EQ record's reset clears eqx.h's block
e.uc.mem_map(0x38800000, 0x1000)                    # backup SRAM + RCC: what the mod's hooks may look at
e.uc.mem_map(0x58024000, 0x1000)
e.uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's initialised data
HEAP_TOP, PERM_LOW = 0x24000088, 0x2400008C
e.w32(HEAP_TOP, 0xC4000000)
e.w32(PERM_LOW, 0xC0000000)

STORE_ADD, STORE_ALLOC, DEFAULTS, TYPE_DEFAULTS, GLOBAL_DEFAULTS = 0x08093EF6, 0x08093E6A, 0x08094A1C, 0x08093F20, 0x0809481C
TYPES = [3, 0x4C, 0x47, 0x48, 0x26, 0x4B, 0x36, 0x1F, 0x4D, 0x4E, 0x1, 0x16, 0x49, 0x37, 0x35, 0x39, 0x43, 0x51, 0xD, 0xE, 0]
EXPECT = {3: 110, 0x4C: 88, 0x47: 16}               # Sample (every pad mode), empty pad, each of the 4 pattern layers
ENTRY_PAD, ENTRY_96, CELL_SITE = 0x080949E4, 0x080949E8, 0x08094A0E   # FUN_080949e4's two entries; its allocator call
# who creates a store through which entry (bl sites): the stores a pad's settings can reach ...
PAD_CALLERS = {0x0808FD8A: "a data block's 20 pads", 0x08094A22: "FUN_08094a1c (the defaults, on a store it meets empty)",
               0x0809A074: "the pad getter's dummy app+0x8cf8", 0x080A6674: "view", 0x080AE2E8: "view",
               0x080B908A: "view"}
# ... and the ones they never reach: a block's layers, sections, FX, seqmod; the disk object's layer; the app's UNDO /
# scratch / clipboard layers and sections and 0x8dd8; the layer getter's dummy 0x8cc8 (was FUN_08094a1c with type 0)
NONPAD_CALLERS = (0x0808FDC2, 0x0808FE28, 0x0808FE76, 0x0808FECC, 0x0809059A, 0x0809A054, 0x0809A0B2, 0x0809A1A8,
                  0x0809A1F0, 0x0809A21E, 0x0809A24A, 0x0809A288, 0x0809A2BA)

fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def decode_branch(image, base, addr):
    """the target of a `bl` (T1), `b.w` (T4) or `b<c>.w` (T3) at addr, else None: a call or a tail call"""
    h1, h2 = struct.unpack_from("<HH", image, addr - base)
    if h1 >> 11 != 0b11110 or not h2 & 0x8000:
        return None
    s_, j1, j2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
    if h2 & 0x1000:
        imm = (s_ << 24) | ((1 - (j1 ^ s_)) << 23) | ((1 - (j2 ^ s_)) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        return addr + 4 + (imm - (1 << 25) if s_ else imm)
    if h2 & 0x4000 or (h1 >> 6) & 0xF >= 0xE:
        return None
    imm = (s_ << 20) | (j2 << 19) | (j1 << 18) | ((h1 & 0x3F) << 12) | ((h2 & 0x7FF) << 1)
    return addr + 4 + (imm - (1 << 21) if s_ else imm)


def imm8(addr, reg):
    """`movs rN, #imm8` (16-bit) or `mov.w rN, #imm8` (T2, plain byte) at addr -> imm, else None."""
    h = struct.unpack_from("<H", img, addr - BASE)[0]
    if h >> 11 == 0b00100 and (h >> 8) & 7 == reg:
        return h & 0xFF
    h1, h2 = struct.unpack_from("<HH", img, addr - BASE)
    if h1 & 0xFBEF == 0xF04F and (h2 >> 8) & 0xF == reg and not h2 & 0x7000 and not h1 & 0x400:
        return h2 & 0xFF
    return None


# ---- the create sites: every call of the store allocator in bank 1, and the capacity each one encodes ----
# site (the bl) -> (where its capacity is set, the register, what it creates); the cell create's comes from its entry
SITES = {CELL_SITE: (ENTRY_PAD, 1, "cell create FUN_080949e4, entry 0x080949e4 (pads, views, pad clipboard; any store "
                                   "FUN_08094a1c meets empty)"),
         0x08093F28: (0x08093F26, 1, "FUN_08093f20's own first allocation (the song cells; the fail-safe)"),
         0x08094822: (0x08094820, 1, "the global store FUN_0809481C"),
         0x0808FE9A: (0x0808FE92, 10, "the data block's asset stores (FUN_0808FD30)"),
         0x0809A184: (0x0809A17E, 7, "the app's asset stores (FUN_0809a028)")}
# Stock calls it with a bl. The mod's C calls stock through a pointer constant (FN(0x08093e6a): `ldr rN, =0x08093e6b;
# blx rN`), which no branch decodes to, so a pointer to it anywhere in bank 1 or bank 2 counts as a call too.
b2 = open("out/bank2.bin", "rb").read()
calls = [a for image, base in ((img, BASE), (b2, 0x08100000)) for a in range(base, base + len(image) - 4, 2)
         if decode_branch(image, base, a) == STORE_ALLOC or
         not a & 3 and struct.unpack_from("<I", image, a - base)[0] in (STORE_ALLOC, STORE_ALLOC | 1)]
# bank 2's one: seqclip_b2.c build(), its clipboard's 4 layer stores at 96 (emulated: test_seqclip.py)
SC_LO, SC_HI = next((int(m.group(1), 16), int(m.group(1), 16) + int(m.group(2), 16)) for m in
                    re.finditer(r"^ \.text\s+(0x[0-9a-f]+)\s+(0x[0-9a-f]+) out/obj/seqclip_b2\.o$",
                                open("out/cave.map").read(), re.M))
b2calls = [a for a in calls if a >= 0x08100000]
check("every call of the store allocator FUN_08093e6a (bl, b.w, b<c>.w; or a pointer to it, bank 1 or bank 2) is one "
      "of the 5 known create sites of bank 1, or the one in seqclip_b2.c (bank 2)",
      sorted(a for a in calls if a < 0x08100000) == sorted(SITES) and len(b2calls) == 1
      and SC_LO <= b2calls[0] < SC_HI, ([hex(a) for a in sorted(set(calls) ^ set(SITES))], hex(SC_LO), hex(SC_HI)))
CAP = {site: imm8(at, reg) for site, (at, reg, _) in SITES.items()}
for site, (at, reg, what) in SITES.items():
    print(f"     create site {site:#010x}: capacity {CAP[site]} (set at {at:#010x}) - {what}")
CELL_CAP, CAP96 = CAP[CELL_SITE], imm8(ENTRY_96, 1)
check("the cell create FUN_080949e4 has two entries: 0x080949e4 movs r1,#144 then b to the shared body, 0x080949e8 "
      "movs r1,#96; FUN_08093f20's own site 0x08093F26 stays at the pads' 144 (the fail-safe: today it first-creates only "
      "the 3 song cells)",
      CELL_CAP == CAP[0x08093F28] == 144 and CAP96 == 96 and img[ENTRY_PAD + 2 - BASE:ENTRY_PAD + 4 - BASE] == b"\x00\xe0",
      (CELL_CAP, CAP96, CAP[0x08093F28]))
# every branch into FUN_080949e4 (bl / b.w / b<c>.w anywhere in bank 1 or 2, b.n / b<c>.n from outside it, a pointer)
into, ptrs, shorts = collections.defaultdict(list), [], []
for image, base in ((img, BASE), (b2, 0x08100000)):
    for a in range(base, base + len(image) - 4, 2):
        t = decode_branch(image, base, a)
        if t is not None and ENTRY_PAD <= t < DEFAULTS:
            into[t].append(a)
        w = struct.unpack_from("<I", image, a - base)[0]
        if not a & 3 and ENTRY_PAD <= w & ~1 < DEFAULTS:
            ptrs.append(hex(a))
for a in range(0x08094900, 0x08094B00, 2):
    h = struct.unpack_from("<H", img, a - BASE)[0]
    off = ((h & 0x7FF) ^ 0x400) - 0x400 if h >> 11 == 0b11100 else ((h & 0xFF) ^ 0x80) - 0x80 if h >> 12 == 0b1101 and (h >> 8) & 0xF < 0xE else None
    if off is not None and ENTRY_PAD < a + 4 + 2 * off < DEFAULTS and not ENTRY_PAD <= a < DEFAULTS:
        shorts.append(hex(a))
check(f"FUN_080949e4 is entered only at its two entries: the 96 entry by exactly the {len(NONPAD_CALLERS)} creates of "
      f"stores no pad's settings reach, the 110 entry by exactly the {len(PAD_CALLERS)} that create pad-reachable ones",
      set(into) <= {ENTRY_PAD, ENTRY_96} and sorted(into[ENTRY_96]) == sorted(NONPAD_CALLERS)
      and sorted(into[ENTRY_PAD]) == sorted(PAD_CALLERS) and not ptrs and not shorts,
      ({hex(t): [hex(a) for a in v] for t, v in into.items()}, ptrs, shorts))
check("both asset create sites encode the same capacity (asset stores are copied between the two)",
      CAP[0x0808FE9A] == CAP[0x0809A184] and CAP[0x0808FE9A] is not None, (CAP[0x0808FE9A], CAP[0x0809A184]))

# ---- store_add and the allocator, watched (they run for real) ----
adds = []      # (store, id, count, cap, duplicate)
allocs = []    # (store, cap, site, first)


def on_add():
    st, pid = e.arg(0), e.arg(1) & 0xFFFF
    cnt, cap, ent = e.r16(st + 0xA), e.r16(st + 0xC), e.r32(st + 4) & 0xFFFFFFFF
    held = bytes(e.uc.mem_read(ent, 8 * min(cnt, cap))) if ent else b""
    adds.append((st, pid, cnt, cap, any(struct.unpack_from("<H", held, 8 * k)[0] == pid for k in range(len(held) // 8))))


def on_alloc():
    st = e.arg(0)
    allocs.append((st, e.arg(1), (e.uc.reg_read(UC_ARM_REG_LR) & ~1) - 4, e.r32(st + 4) == 0))
    if e.r32(st + 4) == 0 and allocs[-1][2] == CELL_SITE:
        born[st] = last_entry[0]


born, last_entry = {}, [None]                       # store -> (the capacity of the FUN_080949e4 entry that created it,
                                                    # its caller); the last entry taken


def on_entry(cap):
    def seen():
        last_entry[0] = (cap, (e.uc.reg_read(UC_ARM_REG_LR) & ~1) - 4)
    return seen


e.stubs[STORE_ADD] = on_add                         # observers only: they leave pc alone, the real code runs
e.stubs[STORE_ALLOC] = on_alloc
e.stubs[ENTRY_PAD] = on_entry(144)                  # 0x080949e8 is past 0x080949e4's b: each fires alone
e.stubs[ENTRY_96] = on_entry(96)


def out_of_memory():
    raise RuntimeError("out of permanent SDRAM: FUN_0804436c's hang (b .)")


e.stubs[0x0808A37C] = out_of_memory


def store(st):
    ent, cnt = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA)
    raw = bytes(e.uc.mem_read(ent, 8 * cnt)) if ent and cnt else b""
    return dict(type=e.r8(st + 8), count=cnt, cap=e.r16(st + 0xC),
                ids=[struct.unpack_from("<H", raw, 8 * k)[0] for k in range(cnt)])


cells = iter(range(0xC3000000, 0xC3800000, 0x40))   # a fresh, zeroed cell for every run: its first allocation
TYPEB = 0x24067F00


def run(fn, t=None):
    """fn on a fresh cell (of type t) -> (the store, the adds it made, its first allocations)."""
    cell = next(cells)
    e.uc.mem_write(cell, bytes(0x40))
    adds.clear()
    allocs.clear()
    if t is None:
        e.call(fn, cell, count=20_000_000)
    else:
        e.uc.mem_write(TYPEB, bytes([t]))
        e.call(fn, cell, TYPEB, count=20_000_000)
    mine = [a for a in adds if a[0] == cell]
    return store(cell), mine, [(cap, site) for st, cap, site, first in allocs if st == cell and first], len(mine) == len(adds)


def verdict(s, mine, only):
    """'' when every add of this store was kept, none repeated an id and the store holds exactly what was added."""
    bad = []
    dropped = [hex(pid) for _, pid, cnt, cap, _ in mine if cnt >= cap]
    dup = [hex(pid) for _, pid, _, _, d in mine if d]
    if dropped:
        bad.append(f"DROPPED (count >= cap at the add): {dropped}")
    if dup:
        bad.append(f"duplicate ids: {dup}")
    if s["ids"] != [pid for _, pid, *_ in mine] or s["count"] != len(mine):
        bad.append(f"store holds {s['count']} entries, store_add was asked {len(mine)} times")
    if not only:
        bad.append("store_add also ran on another store")
    return "; ".join(bad)


# the firmware's own cell-type table (FUN_08094c64 fills it): code -> class name, for the report
e.call(0x08094C64)
table = e.r32(((0x08094C64 + 4) & ~3) + 0x314) & 0xFFFFFFFF
NAMES = {}
for i in range(128):
    code, p1 = e.r8(table + 0xC * i), e.r32(table + 0xC * i + 4) & 0xFFFFFFFF
    if i and not code and not p1:
        break
    NAMES[code] = bytes(e.uc.mem_read(p1, 16)).split(b"\0")[0].decode("latin1") if p1 else ""

# ---- every cell type through the cell create site (FUN_08094a1c) and through FUN_08093f20's own ----
via = {}
for t in TYPES:
    s, mine, first, only = run(DEFAULTS, t)
    via[t] = s
    bad = verdict(s, mine, only)
    if first != [(CELL_CAP, CELL_SITE)]:
        bad += f"; first allocation {[(c, hex(a)) for c, a in first]}, not one at {CELL_SITE:#x} with cap {CELL_CAP}"
    if s["cap"] != CELL_CAP or s["type"] != t:
        bad += f"; cap {s['cap']} type {s['type']:#x}"
    check(f"type {t:#04x} {NAMES.get(t, '') or '-':12s}: {s['count']:3d} settings in a {s['cap']}-entry store "
          f"({s['cap'] - s['count']} spare), every add kept, no id twice", not bad, bad)

other = []
for t in TYPES:
    s, mine, first, only = run(TYPE_DEFAULTS, t)
    bad = verdict(s, mine, only)
    if first != [(CAP[0x08093F28], 0x08093F28)] or s["cap"] != CAP[0x08093F28]:
        bad += f"; first allocation {[(c, hex(a)) for c, a in first]}, cap {s['cap']}"
    if s["ids"] != via[t]["ids"]:
        bad += "; other ids than through the cell create site"
    if bad:
        other.append(f"{t:#x}: {bad}")
check("FUN_08093f20's own create site (0x08093F26): the same stores for all 21 types, every add kept", not other, other)

# ---- the 96 entry (0x080949e8, as the 13 non-pad creates call it), then any type's defaults (FUN_08093f20) ----
bad96, over96 = [], {}
for t in range(256):
    cell = next(cells)
    e.uc.mem_write(cell, bytes(0x40))
    adds.clear()
    allocs.clear()
    e.call(ENTRY_96, cell, count=20_000_000)
    e.uc.mem_write(TYPEB, bytes([t]))
    e.call(TYPE_DEFAULTS, cell, TYPEB, count=20_000_000)
    s96 = store(cell)
    first = [(cap, site) for st, cap, site, f in allocs if st == cell and f]
    dropped = [a for a in adds if a[0] == cell and a[2] >= a[3]]
    if first != [(96, CELL_SITE)] or s96["cap"] != 96 or s96["type"] != t:
        bad96.append(f"{t:#x}: first {[(c, hex(a)) for c, a in first]} cap {s96['cap']} type {s96['type']:#x}")
    if dropped:
        over96[t] = (s96["count"], len(dropped))
check("the 96 entry: a store created there is 96 for good (FUN_08093f20's own 144 does not grow it), and holds every "
      "type's settings but a Sample pad's (type 3: 96 kept, 14 dropped): why every store a pad's settings can reach is "
      "created through the 144 entry (the largest other type, 0x4c, is 88: 94 with LFO 1)",
      not bad96 and over96 == {3: (96, 14)}, (bad96[:4], {hex(t): v for t, v in over96.items()}))

# ---- FUN_080949e4's rewritten body on dirty SDRAM, as the unit has it ----
# The permanent allocator FUN_0804436c does not clear what it hands out; stock's loop zeroed the cell's 0x90-byte table,
# the rewrite does it with stock's memset 0x080C8D5E (r0 dst, r1 byte, r2 length). Both entries on a fresh cell, the
# arena ahead filled with 0xA5 and the callee-saved registers set: the table all zero and its count (+0x14) 0, the
# store at its entry's capacity, r4..r11 and sp as they were; the same cell again (a re-default) takes no more SDRAM.
CALLEE = [getattr(arm_const, f"UC_ARM_REG_R{n}") for n in range(4, 12)]
bad = []
for entry, cap in ((ENTRY_PAD, 144), (ENTRY_96, 96)):
    cell = next(cells)
    e.uc.mem_write(cell, bytes(0x40))
    low = e.r32(PERM_LOW) & 0xFFFFFFFF
    e.uc.mem_write(low, b"\xA5" * 0x1000)
    for n, r in enumerate(CALLEE):
        e.uc.reg_write(r, 0x5EED0000 + n)
    e.call(entry, cell, 0xA5A5A5A5, 0xA5A5A5A5, 0xA5A5A5A5)
    regs = [e.uc.reg_read(r) for r in CALLEE] + [e.uc.reg_read(arm_const.UC_ARM_REG_SP)]
    tab, taken = e.r32(cell + 0x10) & 0xFFFFFFFF, (e.r32(PERM_LOW) & 0xFFFFFFFF) - low
    raw = bytes(e.uc.mem_read(tab, 0x90)) if tab else b""
    e.call(entry, cell)
    again = ((e.r32(PERM_LOW) & 0xFFFFFFFF) - low, e.r32(cell + 0x10) & 0xFFFFFFFF)
    if raw != bytes(0x90) or e.r16(cell + 0x14) or e.r16(cell + 0xC) != cap or e.r16(cell + 0xA) \
            or regs != [0x5EED0000 + n for n in range(8)] + [STACK] or taken != 0x90 + (cap * 8 + 15 & ~15) or again != (taken, tab):       # (the allocator takes sixteens)
        bad.append((hex(entry), hex(tab), raw.hex()[:48], e.r16(cell + 0x14), e.r16(cell + 0xC), [hex(r) for r in regs],
                    taken, again))
check("FUN_080949e4's two entries on dirty SDRAM: the cell's 0x90-byte table zeroed (stock's memset), its count 0, the "
      "store at the entry's capacity (144 / 96), r4..r11 and sp kept; called again on the same cell (a re-default) it "
      "takes no more SDRAM and keeps the table", not bad, bad)

for t, n in EXPECT.items():
    check(f"type {t:#04x} {NAMES.get(t, '')}: {n} settings", via[t]["count"] == n, via[t]["count"])
check("pad stores (3, 0x4c) and pattern layers (0x47) fit: count <= capacity, every add kept (a Sample pad's 110 "
      "defaults in its 144: the 34 left hold a Slicer's slice Directions, src/chop/slicedir.h, and a pad's"
      " filter and delay, src/padfx/padfx.h, added only when set)",
      all(via[t]["count"] <= via[t]["cap"] for t in EXPECT) and via[3]["count"] == 110 and via[3]["cap"] == 144,
      {hex(t): (via[t]["count"], via[t]["cap"]) for t in EXPECT})
# an empty pad a project makes Wavetable: the loader's walk (FUN_080947ec, hooked at 0x08095a40) reaches its end and
# lfo1_entry adds LFO 1 there, through store_add (watched)
cell = next(cells)
e.uc.mem_write(cell, bytes(0x40))
e.uc.mem_write(TYPEB, bytes([0x4C]))
e.call(DEFAULTS, cell, TYPEB, count=20_000_000)
e.call(0x08093ECC, cell, 0x18B, 3)                  # wtwave 3, as the walk sets it from the file
adds.clear()
OUTW = 0x24067E00
for i in range(200):
    e.call("lfo1_entry", cell, i, OUTW, OUTW + 4, count=2_000_000)
    if not e.uc.reg_read(UC_ARM_REG_R0):
        break
s = store(cell)
check(f"an empty Wavetable pad given LFO 1 by the loader's walk: {s['count']} settings in {s['cap']} "
      f"({s['cap'] - s['count']} spare), the six adds kept, no id twice",
      s["count"] == EXPECT[0x4C] + 6 < s["cap"] and [a[1] for a in adds] == [8, 9, 0xB, 0xD, 0xC, 0xA]
      and not [a for a in adds if a[2] >= a[3] or a[4]], (s["count"], s["cap"], adds))

# ---- every type code a cell can hold (FUN_08093f20 switches on a byte) ----
bad, holders = [], {}
for t in range(256):
    s, mine, first, only = run(DEFAULTS, t)
    v = verdict(s, mine, only)
    if v:
        bad.append(f"{t:#x}: {v}")
    if s["count"]:
        holders[t] = s["count"]
check("every type code 0..255: no add dropped, no id twice", not bad, bad[:6])
check("the 21 types above are every type that has settings", set(holders) <= set(TYPES),
      {hex(t): n for t, n in holders.items() if t not in TYPES})

# ---- a store re-defaulted as another type starts over (the count never grows, nothing is dropped) ----
cell = next(cells)
e.uc.mem_write(cell, bytes(0x40))
chain, bad = (3, 3, 0x4C, 3, 0x47, 3, 0x4C, 3), []
for t in chain:
    adds.clear()
    e.uc.mem_write(TYPEB, bytes([t]))
    e.call(DEFAULTS, cell, TYPEB, count=20_000_000)
    s = store(cell)
    v = verdict(s, adds, True)
    if v or s["count"] != via[t]["count"] or s["cap"] != CELL_CAP:
        bad.append(f"{t:#x}: count {s['count']} cap {s['cap']} {v}")
check("one store re-defaulted 3, 3, 0x4c, 3, 0x47, 3, 0x4c, 3: each time that type's count, every add kept",
      not bad, bad)

# ---- the global store ----
s, mine, first, only = run(GLOBAL_DEFAULTS)
bad = verdict(s, mine, only)
if first != [(CAP[0x08094822], 0x08094822)] or s["cap"] != CAP[0x08094822]:
    bad += f"; first allocation {[(c, hex(a)) for c, a in first]}, cap {s['cap']}"
check(f"the global store (FUN_0809481C): {s['count']} settings in {s['cap']} ({s['cap'] - s['count']} spare), "
      "every add kept, no id twice", not bad and s["count"] < s["cap"], bad or (s["count"], s["cap"]))

# ---- a whole data block, built by the firmware's own constructors ----
DATA = 0x24021000
e.uc.mem_write(DATA, bytes(0x7400))
adds.clear()
allocs.clear()
e.call(0x08090298, DATA, count=500_000_000)
e.call(0x0808FD30, DATA, count=500_000_000)
first = [(st, cap, site) for st, cap, site, f in allocs if f]
wrong = [(hex(st), cap, hex(site)) for st, cap, site in first
         if (born.get(st, (None,))[0] if site == CELL_SITE else CAP.get(site)) != cap]
dropped = [(hex(st), hex(pid), cnt, cap) for st, pid, cnt, cap, _ in adds if cnt >= cap]
dup = [(hex(st), hex(pid)) for st, pid, _, _, d in adds if d]
census = collections.Counter((e.r8(st + 8), e.r16(st + 0xA), e.r16(st + 0xC)) for st, _, _ in first)
print("     data block: " + ", ".join(f"{n} x type {t:#x} {c}/{cap}" for (t, c, cap), n in sorted(census.items())))
check(f"a data block built (FUN_08090298 + FUN_0808FD30): {len(first)} stores, each created at a known site with its "
      "capacity", len(first) == 715 and not wrong, (len(first), wrong[:5]))
check(f"... and its {len(adds)} adds: none dropped, no id twice", not dropped and not dup and adds, (dropped[:5], dup[:5]))
check("... every pad, pattern layer and asset store at its type's count",
      all(t in via and c == via[t]["count"] for (t, c, cap) in census) and
      census[(0x47, EXPECT[0x47], CAP96)] == 80 and census[(0x4C, EXPECT[0x4C], CELL_CAP)] == 20 and
      census[(1, via[1]["count"], CAP[0x0808FE9A])] == 576, dict(census))
at110 = sorted(st - DATA for st, cap, _ in first if cap == CELL_CAP)
PADS, SONG = [0x30 * k for k in range(20)], 0x17F8
# the reverb store holds 12: Hi Cut (fxout.c fxout_defaults) is its twelfth setting; the delay's 32: Hi Cut its last
check("... its 144-entry stores are exactly its 20 pads (DATA+0..0x3c0, through the 144 entry) and its song "
      "(DATA+0x17f8, FUN_08093f20's site); pattern layers, sections, FX and seqmod 96 (the 96 entry); assets 10",
      at110 == PADS + [SONG] and all(born.get(DATA + o, (0, 0))[1] == 0x0808FD8A for o in PADS) and
      census == {(0x4C, 88, 144): 20, (0x1F, 7, 144): 1, (0x47, 16, 96): 80, (0x4E, 1, 96): 32, (0x26, 32, 96): 1,
                 (0x4B, 12, 96): 1, (0x36, 22, 96): 1, (0x4D, 4, 96): 1, (0, 0, 96): 2, (1, 9, 10): 576},
      ([hex(o) for o in at110], dict(census)))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
