"""MUTE on a pad carrying the live input (2.6): the line follows the mute in the next block.

A muted pad carries no input (insert.c insert_tick: APP_MUTED). The mute itself is app message 0x44 (the Pads
screen's MUTE, the Mixer's Mute view, a Solo: solo.c): its handler (FUN_080a1718, case 0x44 @0x080a1d34) posts the
engine's mute (param 100: bl FUN_0804c59c @0x080a1d5e), which silences the voices from the next block, then stores
the pad's record byte (strb @0x080a1d86). The input byte of the pad's insert entry was only brought up to date by
insert_tick, one pad a block: the line went on (or stayed off) for 1..16 more blocks, up to 42.7 ms. Now that call goes
to insert_thunk.S ins_post too (patches/master.py), and with bank 2 live insedit.c mute stores the record byte first
(the byte stock stores next) and works out the input byte as the tick does.

Part 1, Unicorn on this tree's image: the real handler with a real 0x44 message, stock's post stubbed and recorded.
Part 2, the whole firmware (fwrig.Sim): pad 1's live input on, then MUTE / unmute through the app's handler, the
engine's entry read before each audio block.
Base numbers (CYBER2.6 base f26/tree4, and the tree before this change): the input byte follows 1..16 blocks late.
NOT run: the unit's ears (the rig reads the entry the insert reads), the Live input on / off step (not this part).
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import struct

import numpy as np
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_SP

from emu import STACK, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
HANDLER, POST, MUTE_SITE = 0x080A1718, 0x0804C59C, 0x080A1D5E
APP, BUS = 0x24020088, 0x2400A9C0
P_IN, P_INS = 0x1C7, 0x1B6
fails = 0


def check(label, cond, detail=""):
    global fails
    print(("PASS " if cond else "FAIL ") + label + (f"  [{detail}]" if not cond else ""), flush=True)
    fails += not cond


def muted_at(q):
    return APP + 0x8A88 + (q >> 2) * 0x78 + (q & 3) * 0x18 + 0xD


# ---------------------------------------------------------------- part 1: the rig
e = Emu(IMG, "out/cave.elf")
uc = e.uc
uc.mem_map(0x38800000, 0x1000)
uc.mem_map(0x58024000, 0x1000)
uc.mem_map(0xC0000000, 0x98000)
BLOCK = 0xC0000000
BANK = BLOCK + 0x56800 + 0xB000
SET, SET_SIZE, BANK_SIZE = 8, 76, 0x22000
e.w32(0x38800F70, BLOCK)
e.w32(0x38800F74, BLOCK ^ 0x5052534D)
e.w32(0x580244E0, 1 << 28)                                       # RCC_AHB4ENR: the backup SRAM's clock on
HAVE = "ins_post" in e.sym and "ins_post_b2" in e.sym
site = bytes(uc.mem_read(MUTE_SITE, 4))
hooked = False
if HAVE:
    sys.path.insert(0, "patches")
    from thumb import bl                                         # noqa: E402
    hooked = site == bl(MUTE_SITE, e.sym["ins_post"])
check("the 0x44 handler's post (bl @0x080a1d5e) goes to ins_post", hooked, site.hex())

ARR, MSG = 0x24072000, 0x24074000
posts = []


def b2(on):
    uc.mem_write(0x2405FFD0, struct.pack("<I", 0x43505534))
    uc.mem_write(0x2405FFD0 + 35, b"\x01" if on else b"\x02")     # b2chk: B2_PAIRED / B2_UNPAIRED


def _post():
    sp = uc.reg_read(UC_ARM_REG_SP)
    posts.append(tuple(e.arg(i) & 0xFFFFFFFF for i in range(4)) + (e.r32(sp) & 0xFFFFFFFF, e.r32(sp + 4) & 0xFFFFFFFF))


e.stub(POST, _post, value=0)
b2(True)


def store(q, live, ins=0):
    rows = sorted({0x4: 500, 0xDB: 0, P_INS: ins, P_IN: live}.items())
    at = ARR + q * 0x100
    uc.mem_write(at, b"".join(struct.pack("<HHI", i, 0, v & 0xFFFFFFFF) for i, v in rows))
    s = APP + 0x1840 + (q // 4) * 0xF0 + (q % 4) * 0x30
    e.w32(s + 4, at)
    uc.mem_write(s + 10, struct.pack("<H", len(rows)))


def scan():
    for _ in range(16):
        e.call("insert_tick")


def bank():
    b = bytearray(uc.mem_read(BANK, BANK_SIZE))
    b[4:8] = bytes(4)                                            # (the tick's scan position: it moves every block)
    return bytes(b)


def mute_msg(pad, unmuted):
    """app message 0x44 as solo.c builds it: {id, tag, pad (col | row << 4), unmuted}, through the real handler"""
    uc.mem_write(MSG, struct.pack("<HHIHHIII", 0x44, 0, 0x080CFBA4, pad, 0, unmuted & 0xFFFFFFFF, 0, 0))
    e.call(HANDLER, APP, MSG, count=8_000_000)


uc.mem_write(BANK, bytes(BANK_SIZE))
for q in range(16):
    store(q, 0)
scan()
rng = np.random.default_rng(44)
same = rec = fwd = rest = marks = ons = 0
IN_ON = 8 + 16 * SET_SIZE + 16 * 8444 + 16                      # insedit.c's in_on[16]: an edit's input-on mark
TRIALS = 64
for trial in range(TRIALS):
    q = int(rng.integers(0, 16))
    live = [0, 1, 2, 3, 3, 2, 1, 4, 7, -1][int(rng.integers(0, 10))]
    store(q, live, ins=int(rng.integers(0, 6)))
    old = trial % 2                                              # half from muted, half from unmuted
    uc.mem_write(muted_at(q), bytes([old]))
    scan()                                                       # the entry as the tick left it: steady
    unmuted = [0, 1, 1, 5, 0x100][int(rng.integers(0, 5))] if old else 0
    want_muted = 0 if unmuted else 1
    before = bytearray(bank())
    posts.clear()
    mute_msg((q >> 2) << 4 | (q & 3), unmuted)
    mine = bank()
    fwd += posts == [(BUS, (q >> 2) << 8 | (q & 3), 0x64, want_muted, 0, 0)]
    rec += e.r8(muted_at(q)) == want_muted
    at = BANK + SET + q * SET_SIZE + 2 - BANK
    on_at = IN_ON + 4 * q                                        # an unmute that switches the line on marks it (its
    switched_on = (before[at] & 3) == 0 and mine[at] != 0        # first block fades it in), exactly; else untouched
    ons += switched_on
    marks += mine[on_at:on_at + 4] == (struct.pack("<I", 0x494E0000 | (e.r32(0x2400A58C) & 0xFFFF)) if switched_on
                                       else bytes(before[on_at:on_at + 4]))
    before[at] = mine[at]
    before[on_at:on_at + 4] = mine[on_at:on_at + 4]
    rest += bytes(before) == mine                                # nothing but the pad's input byte (and its mark)
    scan()
    same += mine == bank()                                       # the tick, on the new record, writes the same bytes
print(f"     part 1: {TRIALS} random mutes / unmutes (pads, Input values incl. out-of-range ones, effect types)")
check(f"MUTE / unmute: right after the handler, the bank is byte for byte what insert_tick works out from the new "
      f"record ({same} / {TRIALS}; the base: only where the input byte does not change)", HAVE and same == TRIALS, same)
check(f"...nothing in the bank but the pad's input byte touched ({rest} / {TRIALS}), the record byte stock's value "
      f"({rec} / {TRIALS}), stock's post once with the very same arguments ({fwd} / {TRIALS})",
      rest == TRIALS and rec == TRIALS and fwd == TRIALS, (rest, rec, fwd))
check(f"...and the pad's input-on mark (insedit.c in_on) set to the block exactly when the unmute switched the line on "
      f"({ons} of the {TRIALS}), untouched otherwise ({marks} / {TRIALS})", HAVE and marks == TRIALS and ons > 0,
      (marks, ons))

# the edge the fix is for: Stereo input, mute then unmute, each one in the very next block
store(6, 3)
uc.mem_write(muted_at(6), b"\x00")
scan()
in_at = BANK + SET + 6 * SET_SIZE + 2
seq = []
for unmuted in (0, 1, 0, 1):
    mute_msg(1 << 4 | 2, unmuted)
    seq.append(e.r8(in_at))
check(f"pad 7 on Stereo input: MUTE, unmute, MUTE, unmute -> its input byte at once {seq} (want [0, 3, 0, 3])",
      seq == [0, 3, 0, 3], seq)

# not a pad's: a sequence's layer bits, a row / column past 3; and param 100 posted from anywhere else
for q in range(16):                                              # every pad live and unmuted: an aliased write shows
    store(q, 3)
    uc.mem_write(muted_at(q), bytes([0]))
scan()
recs = [e.r8(muted_at(q)) for q in range(16)]
recs[2] = recs[15] = 1                                           # stock's own strb ignores the layer bits: 0x0102 -> pad 3, 0x0F33 -> pad 16
before = bank()
posts.clear()
for pad in (0x0102, 0x0F33, 0x0045, 0x0034):
    mute_msg(pad, 0)
if HAVE:
    e.w32(STACK, 0)
    e.w32(STACK + 4, 0)
    for cell in (0x0000, 0x0102, 0x0303):
        e.call("ins_post", BUS, cell, 0x64, 1, count=8_000_000)    # (lr: not the 0x44 site)
check(f"a non-pad 0x44 (layer bits, row / column past 3) and param 100 from any other call site: stock's post only, "
      f"the bank untouched ({len(posts)} posts)", HAVE and bank() == before and len(posts) == 7
      and [e.r8(muted_at(q)) for q in range(16)] == recs, len(posts))

# without bank 2: stock's post alone, as before
b2(False)
store(9, 3)
uc.mem_write(muted_at(9), b"\x00")
b2(True)
scan()
b2(False)
before = bank()
posts.clear()
mute_msg(2 << 4 | 1, 0)
check("without bank 2 (b2_live 0): stock's post alone with its arguments, the record stored by stock, the bank "
      "untouched (the tick's 1..16 blocks, as before)",
      bank() == before and posts == [(BUS, 0x201, 0x64, 1, 0, 0)] and e.r8(muted_at(9)) == 1, (posts, e.r8(muted_at(9))))
b2(True)

# cost: the GUI task's handler, with and without bank 2 (the post stubbed); 0 on the audio task (no audio code changed)
cnt = {"n": 0}


def counted(fn):
    cnt["n"] = 0
    h = uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: cnt.__setitem__("n", cnt["n"] + 1))
    try:
        fn()
    finally:
        uc.hook_del(h)
    return cnt["n"]


store(9, 3)
uc.mem_write(muted_at(9), b"\x00")
scan()
b2(False)
c_stock = counted(lambda: mute_msg(2 << 4 | 1, 0))
b2(True)
uc.mem_write(muted_at(9), b"\x00")
scan()
c_mine = counted(lambda: mute_msg(2 << 4 | 1, 0))
print(f"     part 1: the 0x44 handler, instructions: without bank 2 {c_stock:,} (rn_hook + b2_live), with {c_mine:,}")
check(f"cost: a MUTE adds at most 600 instructions to the GUI task ({c_mine - c_stock:+,}: one setting looked up)",
      HAVE and c_mine - c_stock <= 600, (c_stock, c_mine))

# ---------------------------------------------------------------- part 2: the whole firmware
import fwrig                                                     # noqa: E402

s = fwrig.Sim(fwrig.IMAGE, True, {})
assert s.ok, s.b.crashes
s.settle(5)
se, su = s.e, s.uc
m = se.r32(0x38800F70) & 0xFFFFFFFF
SB = m + 0x56800 + 0xB000
REF_AT, MSG2 = fwrig.SCRATCH + 0x100, fwrig.SCRATCH + 0x200
su.mem_write(REF_AT, struct.pack("<IHH", 0, 0x0000, 0))          # the ref of pad 1 (row 0, column 0, layer 0)
ok = s.call(se.sym["chop_set"], fwrig.APP, REF_AT, P_IN, 3, 0, on="gui")[0]
for _ in range(17):
    s.audio_block()
ok = ok and se.r8(SB + SET + 2) == 3
low = {"sp": 0xFFFFFFFF}


def lowest(u, a, sz, d):
    sp = u.reg_read(UC_ARM_REG_SP)
    if sp < low["sp"]:
        low["sp"] = sp


def app_msg(words):
    su.mem_write(MSG2, words)
    return s.call(HANDLER, fwrig.APP, MSG2, on="gui")[0]


def mute1(unmuted):
    return app_msg(struct.pack("<HHIHHIII", 0x44, 0, 0x080CFBA4, 0x00, 0, unmuted, 0, 0))


late = []
for phase in range(16):
    for _ in range(phase * 5 % 16):                               # the tick's scan at every pad in turn
        s.audio_block()
    for unmuted, want in ((0, 0), (1, 3)):
        ok = ok and mute1(unmuted)
        blocks = 0
        while se.r8(SB + SET + 2) != want and blocks < 40:
            s.audio_block()
            blocks += 1
        late.append(blocks)
print(f"     part 2: audio blocks between MUTE / unmute and pad 1's input byte following, 32 edits: {late}")
check(f"whole firmware: MUTE and unmute of pad 1 (Stereo input) reach the engine's entry before the next audio "
      f"block, every time (blocks late: {late}; base 1 .. 16)", ok and all(b == 0 for b in late), late)

# stack: the 0x44 path is no deeper than the app's set path (0x6e -> chop_set -> FUN_0809fa50 -> ins_post), which
# already runs from the same handler on the same task
hk = su.hook_add(UC_HOOK_CODE, lowest)
low["sp"] = 0xFFFFFFFF
mute1(0)
d44 = low["sp"]
low["sp"] = 0xFFFFFFFF
app_msg(struct.pack("<HHIHHiii", 0x6E, 0, 0x080CFBA4, 0x00, 0, 0x1B9, 444, 0))   # pad 1's insert Rate
d6e = low["sp"]
su.hook_del(hk)
mute1(1)
print(f"     part 2: lowest sp from the handler: MUTE {d44:#x}, the app's set {d6e:#x}")
check(f"stack: a MUTE reaches no deeper than the app's set already does ({d44 - d6e} B less deep)", d44 >= d6e,
      (d44, d6e))

print(f"\n{fails} failure(s)")
sys.exit(1 if fails else 0)
