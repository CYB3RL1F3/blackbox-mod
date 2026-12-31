"""Which pads are Wavetable / Oscillator pads, read cheaply and exactly (wt_voice.c osc_wt, the places kept at
wt_voice.h WTA_IDX) under Unicorn.

Every GUI frame (wt_gui_step: the tables the 16 pads want), every class-A voice start (wt_find -> wt_source) and, with
src/chop/chopmode_b2.c's sel() on wt_pad_sel, every Pads cell asks each pad for P_OSC and P_WT, which sit near the end of a
pad's settings store (~110 entries). wt_voice.c keeps where they sit per kind of store and checks the ids there against
the store as it is at every read, so the values are always the store's own.
Real firmware runs for: the app booted as far as its data block (the cell-type table, the registry with every row of
the mod, the data block's and the app's constructors: real pad stores of both kinds, 0x4c empty and 3 Sample), the
app's message 0x6e for the Mode popup and the rows (FUN_080a1718 -> chop_set -> stock's set-param and its type change
FUN_0809d308), stock's set FUN_08093ecc, stock's defaults FUN_08094a1c, stock's search FUN_08093e9c (the reference: the
lines before read every setting with a copy of it), wt_source, wt_gui_step, wt_pad_sel; stock's voice start
FUN_08058548 (-> wt_find, bank 1) and class-A render FUN_08056fd0 (-> wt_voice_read) on a pad of stock's own.
Stubbed: the engine's message posts (recorded) and the app -> engine ring push FUN_08051738 (no engine here to drain
it: the starting values a pad gets the first time it becomes Oscillator / Wavetable go that way), wt_cache_step (the want it is handed is recorded; no table drawn).
Checked, each against stock's own search of the store as it is at that moment (a pad plays an Oscillator iff P_OSC is
not 0, a table iff P_WT is 1..20 and P_OSC 0, either only on a plain Sample pad - P_MODE 0, P_MULTISAM 0):
 - after EVERY kind of change, the very first read: a value set in place (stock's set, the app's message), the Mode
   popup (Oscillator, Wavetable, Sample: the type 0x4c <-> 3 change and stock's copies), the mode set under a pad, a
   whole store memcpy'd over another (other kind, same kind, a store with a row's value set: a paste / a load / an
   undo), a layout change with the same count and type (the entries shuffled), the entries pointer moved to another
   array and back, the same array reused with another layout, the count cut short (the old ids still in the array
   past it), no entries at all, the kept places overwritten with garbage; and a seeded random walk of 400 of them
 - two tasks at once: the GUI's step stopped at EVERY instruction of its read of the places and the audio task's voice
   start (wt_source) run there on a pad of the same kind with another layout, then the GUI resumed: both answers exact
 - the voice: stock's voice start and first block after each change: the fake source iff the rule says so, and the
   note's engine (Oscillator / Wavetable), its table or its Shape, the rule's
 - the cost: a warm read is a few dozen instructions: wt_source on a plain Sample pad, the whole of wt_gui_step for 16
   pads with no Wavetable or Oscillator pad, wt_pad_sel, and a voice start's own extra over stock's (JOEBOX 2 has
   none) under 400 instructions
NOT run: the hardware's timing (Unicorn counts instructions), a store holding an id twice (stock never makes one:
test_stores.py; the screens' reads, which may be shown anything, still walk the store: test_wtshape.py).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import random
import struct

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

from emu import ARGS, BASE, RET, STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
img = open(IMG, "rb").read()
for a, n in ((0x0, 0x10000), (0xC0000000, 0x4000000), (0x38800000, 0x1000), (0x58024000, 0x1000),
             (0x2001D000, 0x3000)):   # DTCM's top: an EQ record's reset clears eqx.h's block (eqx_thunk.S)
    uc.mem_map(a, n)                                     # (page 0 as test_wtvoice.py maps it: the voice constructor
                                                         # reads through a null pointer there)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    fails += 0 if ok else 1


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >> 31 else v


def call(fn, *args, stack=(), sp=STACK, count=500_000_000):
    fn = e.sym[fn] if isinstance(fn, str) else fn
    for i, v in enumerate(args):
        uc.reg_write(ARGS[i], v & 0xFFFFFFFF)
    for k, v in enumerate(stack):
        e.w32(sp + 4 * k, v)
    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    uc.emu_start(fn | 1, RET, count=count)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn:#x} did not return: pc {uc.reg_read(UC_ARM_REG_PC):#x}"
    return uc.reg_read(UC_ARM_REG_R0)


# ---- stock's pad and its voice pool, as test_wtvoice.py builds them (on bare RAM, before the app's data); kept as
# built, put back before each note ----
PAD, POOL, ENG, CTX, ZPOOL = 0xC3000000, 0xC3100000, 0xC3200000, 0xC3300000, 0xC3400000
e.w32(0x24000088, 0xC4000000)                           # the SDRAM allocators: what the constructors take comes
e.w32(0x2400008C, 0xC3C00000)                           # from above everything used here
call(0x08055450, PAD)
call(0x0805BE88, POOL)
PAD_IMAGE, POOL_IMAGE = bytes(uc.mem_read(PAD, 0x1000)), bytes(uc.mem_read(POOL, 0xB000))
uc.mem_write(0x24000000, img[0x080F1D80 - BASE:0x080F1E78 - BASE])   # stock's initialised data

# ---- the app, booted as far as its data block (test_seqlayer.py's rig) ----
APP = 0x24020088
DATA = APP + 0x1840                                  # the app's data block: pad (row, col) at + row x 0xf0 + col x 0x30
HEAP_TOP, PERM_LOW, HEAP_HEAD = 0x24000088, 0x2400008C, 0x24002E7C
MSG, TYPEB = 0x2405E040, 0x2405E0F0
APP_MSG, FW_SET, FW_GET, DEFAULTS = 0x080A1718, 0x08093ECC, 0x08093E9C, 0x08094A1C
posts = []


def oom():
    raise RuntimeError("out of permanent SDRAM")


e.stubs[0x0804C59C] = lambda: e.ret(0)                  # the engine's copy of a setting
e.stubs[0x0804C7E8] = lambda: e.ret(0)
e.stubs[0x08051738] = lambda: e.ret(0)                  # the ring push (Poly Mode's way to the engine): taken
e.stubs[0x080B5758] = lambda: (posts.append(e.r16(e.arg(1))), e.ret(0))
e.stubs[0x0808A37C] = oom
e.w32(HEAP_TOP, 0xC4000000)
e.w32(PERM_LOW, 0xC0000000)
e.w32(HEAP_HEAD, 0)
call(0x08094C64)
call(0x0808E4E8)
uc.mem_write(0x24030000, bytes(0x100))
call(0x0808C158, 0x24030000)
uc.mem_write(APP, bytes(0xF000))
call(0x08090298, DATA)
call(0x0809A028, APP)
perm_used = (e.r32(PERM_LOW) & 0xFFFFFFFF) - 0xC0000000

# ---- CYBERBOX's block (master.c / j3.c, as j3_block_b2 finds it), the Wavetable / Oscillator area in it ----
MASTER, J3 = 0xC2000000, 0xC2800000
AREA = J3 + 0x40
e.w32(0x580244E0, 1 << 28)                              # RCC_AHB4ENR: backup SRAM on (od.c bkp_enable at boot)
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
_h = open("src/wavetable/wt_voice.h").read()
WTA = {k: int(v, 16) for k, v in __import__("re").findall(r"#define (WTA_\w+)\s+(0x[0-9a-fA-F]+)u", _h)}
IDX = AREA + WTA.get("WTA_IDX", 0x9C)                     # (a build without it: an unused word there)
P_MODE, P_MULTISAM, P_WT, P_OSC = 0x8B, 0xEA, 0x18B, 0x13D
POS_OSC, POS_WT = 7, 8
STREAM = e.sym["wt_stream"]
check(f"the app booted (data block and the app's cells: {perm_used:,} B of permanent SDRAM, under the J3 block here)",
      0 < perm_used < MASTER - 0xC0000000, perm_used)


def store(i):
    return DATA + (i >> 2) * 0xF0 + (i & 3) * 0x30


def ents(st):
    en, n = e.r32(st + 4) & 0xFFFFFFFF, e.r16(st + 0xA)
    raw = bytes(uc.mem_read(en, 8 * n)) if en and n else b""
    return [struct.unpack_from("<Hxxi", raw, 8 * k) for k in range(n)]


def put(st, entries, typ=None, at=None):
    """write entries into the store's own array (or at `at`), count with them (a raw store write: stock's memcpys)"""
    en = at or e.r32(st + 4) & 0xFFFFFFFF
    uc.mem_write(en, b"".join(struct.pack("<HHi", i, 0, v) for i, v in entries))
    e.w32(st + 4, en)
    uc.mem_write(st + 0xA, struct.pack("<H", len(entries)))
    if typ is not None:
        uc.mem_write(st + 8, bytes([typ]))


def memcpy_store(dst, src):
    """stock's pad copy / paste / block copy: src.count x 8 bytes into dst's entries, type and count with them"""
    n = e.r16(src + 0xA)
    uc.mem_write(e.r32(dst + 4) & 0xFFFFFFFF, bytes(uc.mem_read(e.r32(src + 4) & 0xFFFFFFFF, 8 * n)))
    uc.mem_write(dst + 8, bytes(uc.mem_read(src + 8, 1)))
    uc.mem_write(dst + 0xA, struct.pack("<H", n))


def defaults(st, typ):
    uc.mem_write(TYPEB, bytes([typ]))
    call(DEFAULTS, st, TYPEB)


def fw_set(st, pid, v):
    call(FW_SET, st, pid, v)


def msg(i, pid, v):
    """the app's message 0x6e for pad i (a knob turn or a popup choice), through chop_set and stock's set-param. Only
    among Sample, Oscillator and Wavetable (stock's own mode changes reach into the engine, which is not here): a pad
    left in another mode by a raw write is put back to Sample first, by a raw write"""
    if sget(store(i), P_MODE):
        fw_set(store(i), P_MODE, 0)
    uc.mem_write(MSG, struct.pack("<H6xIIii", 0x6E, (i >> 2) << 4 | (i & 3), pid, v, 0))
    call(APP_MSG, APP, MSG)


# ---- the reference: stock's own search (the lines before read every setting with a copy of it) ----
def sget(st, pid):
    return s32(call(FW_GET, st, pid)) if st else 0


def rule(st):
    """-> (plays: 'osc' / table 0..19 / None, sel(P_OSC), sel(P_WT)) by stock's search"""
    mode, ms, osc, wt = sget(st, P_MODE), sget(st, P_MULTISAM), sget(st, P_OSC), sget(st, P_WT)
    plain = mode == 0 and ms == 0
    plays = None if not plain else "osc" if osc else wt - 1 if 1 <= wt <= 20 else None
    return plays, (osc if mode == 0 else 0), (wt if mode == 0 else 0)


# ---- what is under test ----
wants = []


def cache_step():
    wants.append(e.arg(2))
    e.ret(0)                                             # WT_STEP_IDLE: nothing drawn here


e.stubs[e.sym["wt_cache_step"]] = cache_step
uc.mem_write(AREA, bytes(0x900))
HAS_SEL = "wt_pad_sel" in e.sym


def source(i, sp=STACK):
    return call("wt_source", AREA, (i >> 2) << 8 | (i & 3), STREAM, sp=sp) & 0xFFFFFFFF


def gui_want():
    wants.clear()
    call("wt_gui_step", AREA)
    return wants[-1] if wants else None


def sel(st, pid):
    return s32(call("wt_pad_sel", st, pid)) if HAS_SEL else None


bad = []


def verify(label, pads=range(16)):
    """the FIRST reads after a change: wt_source for each pad, wt_gui_step's want, wt_pad_sel - each against the rule"""
    global n_checked
    want_ref = 0
    refs = {i: rule(store(i)) for i in range(16)}
    for i in pads:
        plays, so, sw = refs[i]
        got = source(i)
        if (got != 0) != (plays is not None) or (got and got != AREA + WTA["WTA_SRC"]):
            bad.append((label, "wt_source", i, hex(got), plays))
    for i in range(16):
        if isinstance(refs[i][0], int):
            want_ref |= 1 << refs[i][0]
    w = gui_want()
    if w != want_ref:
        bad.append((label, "want", hex(w or 0), hex(want_ref)))
    for i in pads:
        _, so, sw = refs[i]
        g = (sel(store(i), P_OSC), sel(store(i), P_WT))
        if g != (so, sw):
            bad.append((label, "wt_pad_sel", i, g, (so, sw)))
    n_checked += 1


n_checked = 0
check("wt_pad_sel is there (chopmode_b2.c's sel() can take it)", HAS_SEL)
SAMPLE = [0, 1, 2, 3, 5, 9]                              # pads made Sample pads (type 3); the rest stay empty (0x4c)
for i in SAMPLE:
    defaults(store(i), 3)
counts = {i: e.r16(store(i) + 0xA) for i in range(16)}   # an empty pad: 88, no LFO 1 (as JOEBOX 2: lfo.c, chopmode.c lfo1_add)
lay = {t: [pid for pid, _ in ents(store(0 if t == 3 else 4))] for t in (3, 0x4C)}
check(f"real stores: a Sample pad holds {counts[0]} settings (P_MODE at {lay[3].index(P_MODE)}, P_MULTISAM at "
      f"{lay[3].index(P_MULTISAM)}, P_WT at {lay[3].index(P_WT)}, P_OSC at {lay[3].index(P_OSC)}), an empty pad "
      f"{counts[4]} (P_MODE at {lay[0x4C].index(P_MODE)}, P_WT at {lay[0x4C].index(P_WT)}, P_OSC at "
      f"{lay[0x4C].index(P_OSC)}, no P_MULTISAM)",
      counts[0] == 110 and counts[4] == 88 and P_OSC in lay[0x4C] and P_WT in lay[0x4C] and P_MULTISAM not in lay[0x4C],
      counts)

# ---- each kind of change, then the first reads ----
verify("fresh: nothing kept yet (the places zeroed at boot)")
uc.mem_write(IDX, bytes([0, 0, 0, 0]))
verify("again: the places kept")
msg(4, P_MODE, POS_WT)
verify("Mode popup: Wavetable on an empty pad (table 1)")
msg(4, P_WT, 7)
verify("the Wave row: table 7")
msg(0, P_MODE, POS_OSC)
verify("Mode popup: Oscillator on a Sample pad (Saw)")
msg(0, P_OSC, 4)
verify("the Shape row: Sine")
msg(4, P_MODE, POS_OSC)
verify("Mode popup: Wavetable -> Oscillator")
msg(4, P_MODE, POS_WT)
verify("Mode popup: Oscillator -> Wavetable (its table kept)")
fw_set(store(0), P_MODE, 2)
verify("the mode set under an Oscillator pad (P_MODE 2, P_OSC still 4: no Oscillator)")
msg(0, P_MODE, 0)
verify("Mode popup: Sample (P_OSC cleared)")
fw_set(store(1), P_WT, 3)
verify("stock's set in place: P_WT 3 on a Sample pad")
fw_set(store(1), P_OSC, 2)
verify("...P_OSC 2 on it too (the Oscillator wins)")
fw_set(store(1), P_MODE, 1)
verify("...P_MODE 1 under both (neither plays)")
fw_set(store(1), P_MODE, 0)
fw_set(store(1), P_MULTISAM, 1)
verify("...P_MODE 0, P_MULTISAM 1 (neither plays)")
fw_set(store(1), P_MULTISAM, 0)
fw_set(store(1), P_OSC, 0)
fw_set(store(1), P_WT, 21)
verify("...P_OSC 0, P_WT 21 (past the tables: no table)")
fw_set(store(1), P_WT, -3)
verify("...P_WT -3")
fw_set(store(1), P_WT, 20)
verify("...P_WT 20")
memcpy_store(store(6), store(1))
verify("a Sample pad's store memcpy'd over an empty pad (a paste: type 3 and count with it)")
memcpy_store(store(2), store(7))
verify("an empty pad's store memcpy'd over a Sample pad (94 entries over 110)")
snap = (bytes(uc.mem_read(e.r32(store(4) + 4) & 0xFFFFFFFF, 8 * 110)), bytes(uc.mem_read(store(4), 0x10)))
msg(4, P_MODE, 0)
verify("Mode popup: Wavetable -> Sample on pad 4")
uc.mem_write(e.r32(store(4) + 4) & 0xFFFFFFFF, snap[0])
uc.mem_write(store(4) + 8, snap[1][8:0xC])
verify("...an undo: the store's bytes as they were put back (Wavetable again)")
for t, i in ((3, 3), (0x4C, 10)):
    en = ents(store(i))
    random.Random(t).shuffle(en)
    put(store(i), en)
    verify(f"the same store, its entries shuffled (type {t:#x}, the same count): another layout")
put(store(3), [(P_WT, 5), (P_MODE, 0)] + [x for x in ents(store(3)) if x[0] not in (P_WT, P_MODE)])
verify("...P_WT moved to the front, set to 5")
OTHER = 0xC3900000
put(store(11), [(P_OSC, 3), (P_MULTISAM, 0)] + [x for x in ents(store(11)) if x[0] not in (P_OSC, P_MULTISAM)],
    at=OTHER)
verify("the entries pointer moved to another array (another layout, an Oscillator)")
en0 = e.r32(store(12) + 4) & 0xFFFFFFFF
put(store(11), ents(store(12)), typ=e.r8(store(12) + 8), at=en0 + 0x100000)
verify("...and to a copy of another pad's array")
put(store(12), list(reversed(ents(store(12)))))
verify("the same array reused with another layout (reversed)")
n12 = e.r16(store(12) + 0xA)
fw_set(store(12), P_WT, 9)
fw_set(store(12), P_OSC, 0)
verify("...a Wavetable pad")
k_wt = [pid for pid, _ in ents(store(12))].index(P_WT)
uc.mem_write(store(12) + 0xA, struct.pack("<H", k_wt))
verify("the count cut short just before P_WT (its old entry still in the array past the count): no Wave")
uc.mem_write(store(12) + 0xA, struct.pack("<H", n12))
verify("...the count back")
en13 = e.r32(store(13) + 4)
e.w32(store(13) + 4, 0)
uc.mem_write(store(13) + 0xA, struct.pack("<H", 0))
verify("a store with no entries at all")
e.w32(store(13) + 4, en13)
uc.mem_write(store(13) + 0xA, struct.pack("<H", 93))
for junk in (b"\xff\xff\xff\xff", b"\x01\x02\x03\x04", bytes([counts[4] - 1, counts[4] - 1, 108, 108])):
    uc.mem_write(IDX, junk)
    verify(f"the kept places overwritten ({junk.hex()})")
check(f"every first read after every change ({n_checked} changes x 16 pads: wt_source, wt_gui_step's want, "
      f"wt_pad_sel for P_OSC and P_WT) is stock's search's answer", not bad, bad[:4])

# ---- a seeded random walk of changes ----
bad.clear()
rnd = random.Random(1222)
layouts = {3: ents(store(0)), 0x4C: ents(store(15))}
for step in range(400):
    i = rnd.randrange(16)
    st, what = store(i), rnd.randrange(10)
    if what == 0:
        msg(i, P_MODE, rnd.choice([0, POS_OSC, POS_WT, POS_WT]))
    elif what == 1:
        fw_set(st, rnd.choice([P_WT, P_OSC, P_MODE, P_MULTISAM]), rnd.choice([0, 0, 1, 2, 5, 20, 21, -1]))
    elif what == 2:
        memcpy_store(st, store(rnd.randrange(16)))
    elif what == 3:
        defaults(st, rnd.choice([3, 0x4C]))
    elif what == 4:
        en = ents(st)
        rnd.shuffle(en)
        put(st, en)
    elif what == 5:
        typ = rnd.choice([3, 0x4C])
        en = [(pid, rnd.choice([0, 0, 0, 1, 3, 20])) for pid, _ in layouts[typ]]
        put(st, en, typ=typ)
    elif what == 6:
        n = e.r16(st + 0xA)
        uc.mem_write(st + 0xA, struct.pack("<H", rnd.randrange(n + 1)))
    elif what == 7:
        uc.mem_write(IDX, bytes(rnd.randrange(256) for _ in range(4)))
    elif what == 8:
        msg(i, rnd.choice([P_WT, P_OSC]), rnd.randrange(0, 22))
    else:
        typ = e.r8(st + 8)
        put(st, layouts[3 if typ == 3 else 0x4C], typ=3 if typ == 3 else 0x4C)
    verify(f"walk {step} ({what})", pads=[i, rnd.randrange(16)])
check("...and after each of 400 random changes (popup, set, copy, defaults, shuffle, rewrite, count, garbage places)",
      not bad, bad[:4])

# ---- two tasks at once: the GUI's step stopped anywhere in its reads, the audio task's voice start run there ----
bad.clear()
for i in range(16):                                      # fresh stores of both kinds, two layouts of each
    defaults(store(i), 3 if i < 8 else 0x4C)
for i in (1, 3, 9, 11):
    en = ents(store(i))
    random.Random(i).shuffle(en)
    put(store(i), en)
for i, v in ((2, 4), (10, 11)):
    fw_set(store(i), P_WT, v)
fw_set(store(5), P_OSC, 3)
if "osc_wt" in e.sym:
    OSC_WT, OSC_END = e.sym["osc_wt"], min(a for a in e.sym.values() if a > e.sym["osc_wt"])
    pcs = []                                             # every instruction of its reads, walks (nothing kept, two
    uc.mem_write(IDX, bytes(4))                          # layouts a kind) and kept places both
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: pcs.append(a), begin=OSC_WT, end=OSC_END - 1)
    gui_want()
    uc.hook_del(h)
    stops, AUDIO_SP = 0, STACK - 0x4000
    for k in range(len(pcs)):
        audio_pad = (3, 9)[k & 1]                        # the audio task's pad: the other layout of a kind
        uc.mem_write(IDX, bytes(4))                      # as collected: the k-th instruction is the same one
        hit = {"n": 0, "stopped": False}

        def stop(u, a, s, d, k=k):
            if hit["n"] == k:
                hit["stopped"] = True
                u.emu_stop()
            hit["n"] += 1
        h = uc.hook_add(UC_HOOK_CODE, stop, begin=OSC_WT, end=OSC_END - 1)
        wants.clear()
        uc.reg_write(ARGS[0], AREA)
        uc.reg_write(UC_ARM_REG_SP, STACK)
        uc.reg_write(UC_ARM_REG_LR, RET | 1)
        uc.emu_start(e.sym["wt_gui_step"] | 1, RET, count=50_000_000)
        uc.hook_del(h)
        if not hit["stopped"] or uc.reg_read(UC_ARM_REG_PC) == RET:
            continue
        stops += 1
        ctx = uc.context_save()                          # the GUI task as the stop left it
        a_got = source(audio_pad, sp=AUDIO_SP)           # the audio task, in between (its own stack)
        a_ref = rule(store(audio_pad))[0]
        uc.context_restore(ctx)
        uc.emu_start(uc.reg_read(UC_ARM_REG_PC) | 1, RET, count=50_000_000)
        ref_w = 0
        for i in range(16):
            r = rule(store(i))[0]
            ref_w |= (1 << r) if isinstance(r, int) else 0
        if (a_got != 0) != (a_ref is not None) or (wants[-1] if wants else None) != ref_w:
            bad.append((hex(pcs[k]), audio_pad, hex(a_got), a_ref, wants[-1:], hex(ref_w)))
    check(f"the GUI's step stopped at each of the {len(pcs)} instructions of its 16 reads, the audio task's voice "
          f"start run there on the other layout of a kind (its walk rewriting the places), the GUI resumed ({stops} "
          "interleavings): both answers stock's search's", not bad and stops == len(pcs), bad[:4])
else:
    check("the read of the kept places (osc_wt) is there", False)

# ---- the voice: stock's voice start and its first block, after each change ----
SCR, TMP, VOUT, MIX = 0xC3500000, 0xC3510000, 0xC3520000, 0xC3530000
SLOTS = AREA + WTA["WTA_SLOTS"]
FR = 128


def buf(addr, frames, stereo):
    e.w32(addr, frames)
    e.w32(addr + 4, frames)
    e.w32(addr + 8, addr + 0x100)
    e.w32(addr + 0xC, addr + 0x100 + 4 * frames)
    uc.mem_write(addr + 0x10, bytes([1, stereo]))
    uc.mem_write(addr + 0x100, b"\0" * 8 * frames)


def note(i):
    """pad i's note through stock's voice start and its first block -> ('osc', shape) / ('wt', table) / None"""
    uc.mem_write(PAD, PAD_IMAGE)
    uc.mem_write(POOL, POOL_IMAGE)
    e.w32(PAD + 0x18, (i >> 2) << 8 | (i & 3))
    e.w32(PAD + 0x20, ZPOOL)
    e.w32(PAD + 0x24, POOL)
    uc.mem_write(PAD + 0x29, b"\x01")
    e.w32(ZPOOL, 0)
    e.w32(ZPOOL + 4, 0)
    uc.mem_write(SLOTS, bytes(32 * 0x40))
    call(0x08058548, PAD, CTX, 0, 60, stack=(100, ENG, 1))
    if not e.r32(PAD + 0x6C):
        return None
    v = e.r32(PAD + 0x2C) & 0xFFFFFFFF
    for a, f, s in ((SCR, 1024, 0), (TMP, FR, 0), (VOUT, FR, 0), (MIX, FR, 1)):
        buf(a, f, s)
    call(0x08056FD0, PAD, v, SCR, TMP, stack=(VOUT, MIX))
    slot = SLOTS + ((v - POOL) // 0x540) * 0x40
    magic = e.r32(slot) & 0xFFFFFFFF
    if magic == 0x4F435333:
        return "osc", e.r8(slot + 0x10 + 0x28)          # struct osc_voice: shape after ph[3], mod[3], t, dur, rng[2]
    if magic == 0x56545733:
        return "wt", e.r8(slot + 14)                     # struct wt_slot: table
    return ("?", hex(magic))


vbad, n_notes = [], 0
rnd = random.Random(7)
for step in range(60):
    i = rnd.choice([0, 4])
    what = step % 6
    if what == 0:
        msg(i, P_MODE, rnd.choice([0, POS_OSC, POS_WT]))
    elif what == 1:
        msg(i, rnd.choice([P_WT, P_OSC]), rnd.randrange(1, 21))
    elif what == 2:
        memcpy_store(store(i), store(rnd.randrange(16)))
    elif what == 3:
        en = ents(store(i))
        rnd.shuffle(en)
        put(store(i), en)
    elif what == 4:
        fw_set(store(i), rnd.choice([P_WT, P_OSC, P_MODE, P_MULTISAM]), rnd.choice([0, 0, 1, 3, 20]))
    else:
        uc.mem_write(IDX, bytes(rnd.randrange(256) for _ in range(4)))
    st = store(i)
    plays = rule(st)[0]
    shape = min(max(sget(st, P_OSC), 0), 255)            # osc_note_on: clipped to a byte, past the 5 shapes a Saw
    want = None if plays is None else ("osc", shape if 1 <= shape <= 5 else 1) if plays == "osc" else ("wt", plays)
    got = note(i)
    n_notes += 1
    if got != want:
        vbad.append((step, i, got, want))
check(f"{n_notes} notes, each the first after a change (popup, a row, a paste, a shuffle, a set, garbage places): the "
      "fake source and the note's engine, table or Shape exactly as stock's search of the store says", not vbad,
      vbad[:4])

# ---- the kept places gone stale on the very store they were kept for: its own next read is the first ----
# (Above, each change is followed by reads of other stores of the same kind too, which rewrite the places; here the
# store's own read is the first after the change, so a read that trusted a place it should not have shows.)
def swap(st, a, b):
    en = ents(st)
    ia, ib = [p for p, _ in en].index(a), [p for p, _ in en].index(b)
    en[ia], en[ib] = en[ib], en[ia]
    put(st, en)


def cut_at(st, pid, extra=0):
    uc.mem_write(st + 0xA, struct.pack("<H", [p for p, _ in ents(st)].index(pid) + extra))


def osc_first(st, typ):
    defaults(st, typ)
    en = ents(st)
    put(st, [x for x in en if x[0] == P_OSC] + [x for x in en if x[0] != P_OSC])


CASES = [  # (name, setup(st, typ), change(st))
    ("the count cut between P_OSC and P_WT (P_OSC first): P_WT's old entry past the count",
     lambda st, typ: (osc_first(st, typ), fw_set(st, P_WT, 5)), lambda st: cut_at(st, P_WT)),
    ("the count cut between P_WT and P_OSC: P_OSC's old entry (3) past the count",
     lambda st, typ: (defaults(st, typ), fw_set(st, P_WT, 5), fw_set(st, P_OSC, 3)), lambda st: cut_at(st, P_OSC)),
    ("P_WT's entry swapped with P_MODE's (P_OSC where it was)",
     lambda st, typ: (defaults(st, typ), fw_set(st, P_WT, 5)), lambda st: swap(st, P_WT, P_MODE)),
    ("P_OSC's entry swapped with P_MODE's (P_WT where it was)",
     lambda st, typ: (defaults(st, typ), fw_set(st, P_OSC, 3)), lambda st: swap(st, P_OSC, P_MODE)),
    ("P_OSC's and P_WT's entries swapped",
     lambda st, typ: (defaults(st, typ), fw_set(st, P_WT, 5)), lambda st: swap(st, P_OSC, P_WT)),
    ("a store of the other kind memcpy'd over it (an Oscillator)",
     lambda st, typ: (defaults(st, typ), fw_set(st, P_WT, 5), defaults(store(15), 0x4C if typ == 3 else 3),
                      fw_set(store(15), P_OSC, 2)), lambda st: memcpy_store(st, store(15))),
]


def plays_ref(i):
    plays = rule(store(i))[0]
    shape = min(max(sget(store(i), P_OSC), 0), 255)
    return None if plays is None else ("osc", shape if 1 <= shape <= 5 else 1) if plays == "osc" else ("wt", plays)


READERS = [
    ("wt_source", lambda: source(0) != 0, lambda: rule(store(0))[0] is not None),
    ("wt_pad_sel P_OSC", lambda: sel(store(0), P_OSC), lambda: rule(store(0))[1]),
    ("wt_pad_sel P_WT", lambda: sel(store(0), P_WT), lambda: rule(store(0))[2]),
    ("the note", lambda: note(0), lambda: plays_ref(0)),
    ("wt_gui_step's want", gui_want,
     lambda: sum(1 << r for r in {rule(store(k))[0] for k in range(16)} if isinstance(r, int))),   # a set: two pads on one table want it once
]
sbad, s_n = [], 0
for typ in (3, 0x4C):
    for name, setup, change in CASES:
        for rname, read, ref in READERS:
            setup(store(0), typ)
            source(0)                                    # its places kept (the walk), then a hit on them
            source(0)
            change(store(0))
            got = read()                                 # the first read after the change
            want = ref()
            s_n += 1
            if got != want:
                sbad.append((hex(typ), name, rname, got, want))
check(f"the places kept for a store, then that store changed and read first ({s_n}: {len(CASES)} changes x 2 kinds x "
      "wt_source, wt_pad_sel for P_OSC and P_WT, the note, the GUI's want): stock's search's answer every time",
      not sbad, sbad[:4])

# ---- the cost of a warm read ----
for i in range(16):
    defaults(store(i), 3 if i < 8 else 0x4C)
uc.mem_write(IDX, bytes(4))
cnt = {"n": 0, "on": False}


def count(u, a, s, d):
    if cnt["on"]:
        cnt["n"] += 1


uc.hook_add(UC_HOOK_CODE, count)


def cost(fn):
    fn()
    cnt.update(n=0, on=True)
    fn()
    cnt["on"] = False
    return cnt["n"]


c_src = cost(lambda: source(0))
c_src_e = cost(lambda: source(8))
c_gui = cost(gui_want)
c_sel = cost(lambda: sel(store(0), P_OSC)) if HAS_SEL else None
info = f"wt_source {c_src} (empty pad {c_src_e}), wt_gui_step for 16 pads {c_gui}, wt_pad_sel {c_sel}"
print("     instructions, warm: " + info)
check(f"a warm read is a few dozen instructions: wt_source on a plain Sample pad / an empty pad under 100 ({c_src} / "
      f"{c_src_e}); wt_pad_sel under 150 ({c_sel})",
      c_src < 100 and c_src_e < 100 and c_sel is not None and c_sel < 150, info)
check(f"wt_gui_step with 16 pads and no Wavetable or Oscillator pad: under 1,500 instructions a frame ({c_gui})",
      c_gui < 1500, c_gui)
reg = {"stock": 0, "ours": 0}


def split(u, a, s, d):
    if cnt["on"]:
        reg["ours" if a >= 0x080F1E78 else "stock"] += 1


uc.hook_add(UC_HOOK_CODE, split)
uc.mem_write(PAD, PAD_IMAGE)
uc.mem_write(POOL, POOL_IMAGE)
e.w32(PAD + 0x18, 0)
e.w32(PAD + 0x20, ZPOOL)
e.w32(PAD + 0x24, POOL)
uc.mem_write(PAD + 0x29, b"\x01")
starts = []
for k in range(2):
    reg.update(stock=0, ours=0)
    cnt["on"] = True
    call(0x08058548, PAD, CTX, 0, 60, stack=(100, ENG, 1))
    cnt["on"] = False
    starts.append(dict(reg))
check(f"a voice start on a plain Sample pad (stock's lookup finds no sample here): the mod's own part (wt_find, "
      f"b2_live, j3_block, wt_source) {starts[1]['ours']} instructions beside stock's {starts[1]['stock']} - under "
      f"400 (the start before it: {starts[0]['ours']})", starts[1]["ours"] < 400, starts)

print(f"{fails} failed")
sys.exit(1 if fails else 0)
