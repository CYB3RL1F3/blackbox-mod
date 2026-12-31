"""The Wavetable tables drawn a part at a time (wt_dsp.c draw / wt_cache_step, wt_voice.c wt_gui_step) under
Unicorn, on the patched image.

Real firmware runs for: the GUI task's wt_poll -> wt_gui_step -> wt_cache_step -> the drawing, and its take(); stock's
heap FUN_08044404 / FUN_08044470 (top 0x24000088, bottom 0x2400008C, list head 0x24002E7C); vPortEnterCritical /
vPortExitCritical as built, their `msr basepri` and `cpsie i` against stand-in registers (the A-profile core here has
none, as emu.py does for PRIMASK); wt_generate, the ARM build's drawing of a whole table in one call.
Checked: every one of the 20 tables drawn through the chain on one Wavetable pad is byte for byte the table CYBERBOX
drew before its drawing was sliced (the sha256 of each, pinned from that build: research 12-21) and the one wt_generate
draws whole here; no GUI frame spends more than 1,000,000 instructions in wt_poll (every instruction counted, whole
poll) where the build before spent 4.8 M to 5.9 M on each of a table's 8 drawing frames, and a table is whole within 50
GUI frames (block, scratch and its parts); a new scratch's first word (the tag) is 0; a frame left half drawn - its
scratch given back while no pad wanted the table, and the very same memory, still holding a stale tag for that frame,
taken again; or another table drawn in the scratch meanwhile - is started again from its design, and the table is
still byte for byte.
NOT run: the RTOS scheduler (the time a GUI frame takes on the unit is not measured: instructions are), the screens.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "rigs"))
import paths  # noqa: E402,F401

import hashlib
import struct

from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from unicorn import UC_HOOK_BLOCK
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP

from emu import BASE, RET, Emu

IMG = "out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin"
e = Emu(IMG, "out/cave.elf")
uc = e.uc
img = open(IMG, "rb").read()
for a, n in ((0x0, 0x10000), (0x20000000, 0x20000), (0x38800000, 0x1000), (0x58024000, 0x1000), (0x30000000, 0x48000),
             (0xC0000000, 0x4000000)):
    uc.mem_map(a, n)
fails = 0


def check(name, ok, detail=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  {detail}"))
    fails += 0 if ok else 1


# ---- the RTOS critical section, as built; its BASEPRI writes against a stand-in (test_wtheap.py) ----
def _skip(a, n, op=None):
    def run():
        if op:
            op()
        uc.reg_write(UC_ARM_REG_PC, (a + n) | 1)
    return run


for a in (0x08087FDE, 0x0808800E, 0x08088030, 0x08088048):
    assert img[a - BASE:a - BASE + 4] == bytes.fromhex("83f31188"), hex(a)       # msr basepri, r3
    e.stubs[a] = _skip(a, 4)
for a in (0x08087FEA, 0x0808801A, 0x0808803C):
    assert img[a - BASE:a - BASE + 2] == bytes.fromhex("62b6"), hex(a)           # cpsie i
    e.stubs[a] = _skip(a, 2, lambda: setattr(e, "primask", 0))

HEAP_TOP, PERM_LOW, HEAP_HEAD, AUDIO_BLOCKS = 0x24000088, 0x2400008C, 0x24002E7C, 0x2400A58C
TOP0, TABLE = 0xC4000000, 162816
MASTER, J3 = 0xC1000000, 0xC2000000
AREA = J3 + 0x40
CACHE, HEAP = AREA, AREA + 0x60                           # wt_voice.h WTA_CACHE, WTA_HEAP
e.w32(0x38800F70, MASTER)
e.w32(0x38800F74, MASTER ^ 0x5052534D)
e.w32(MASTER + 0x56800 + 0x3E104, J3)
e.meter_up()
APP_PADS, ENTRIES = 0x24020088 + 0x1840, 0x24064000
GUI_SP = 0x2407EF00

# the 20 tables as CYBERBOX drew them, a whole frame a GUI frame, before the drawing was sliced (the base build of this
# change, through this very chain): sha256 of the 162,816 bytes, first 32 hex digits
BASE_SHA = ["a51c895dea5130b8e5234fb9a4d3fc9e", "7944788c0e79c04bde7355ce2392d043", "9d565728ed0802872552445bda9cde3f",
            "5f593a0973c4830e47837a6105f47520", "67ac86c6a99b93eb083ec6add38a5ab2", "af2b318fec014c312a258b3854c3eb1a",
            "f93f7e1b57a99203b9aada341d6f0097", "94bc786689320073293f2acb6147c76d", "7e5625497e840a34cb3b7cf2e1c41235",
            "223f608e2127afd664dd71827ed6c155", "2c3a7536eed095c2adec950e1c6612a2", "53ffdc990f2106e77351bdff8bbb2e94",
            "840d123473b12a4b2149f83ce259a142", "774bbab768ba9dc632d7981e4d58f0d3", "2997a12ab3912e742bd0eeae8bad91c7",
            "f33db4ab178a2bcf02fd2d98eecdb704", "095b779a1ae4ec0920effc70285b2733", "8da32ed35072d43dcd23a3c3e0791eb0",
            "b68be0ae8d94178b3c2fd2c668ab57a0", "3a33e186f947685bb8b70409f3a1e705"]


def sha(data):
    return hashlib.sha256(data).hexdigest()[:32]


def pads(spec):
    """spec: {pad index: wave (1..20, 0 = none)}; every pad a plain Sample pad"""
    for p in range(16):
        vals = {0x8B: 0, 0xEA: 0, 0x18B: spec.get(p, 0), 0x192: 1000, 0x193: 0, 0x163: 23, 0x165: 0}
        ent = ENTRIES + p * 0x100
        uc.mem_write(ent, b"".join(struct.pack("<HHi", i, 0, v) for i, v in vals.items()))
        uc.mem_write(APP_PADS + (p // 4) * 0xF0 + (p % 4) * 0x30, struct.pack("<IIBBHH", 0, ent, 3, 0, len(vals), 110))


def reset():
    uc.mem_write(AREA, bytes(0xA0))                       # cache (magic 0) and handshake, as j3_alloc leaves them
    e.w32(HEAP_TOP, TOP0)
    e.w32(PERM_LOW, 0xC3000000)
    e.w32(HEAP_HEAD, 0)
    e.w32(AUDIO_BLOCKS, 1000)


md = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
ninstr, count = {}, [0]


def _blk(u, addr, size, _d):
    n = ninstr.get((addr, size))
    if n is None:
        n = ninstr[(addr, size)] = sum(1 for _ in md.disasm_lite(bytes(u.mem_read(addr, size)), addr)) or 1
    count[0] += n


hook = uc.hook_add(UC_HOOK_BLOCK, _blk)


def call(fn, *args, n=400_000_000):
    for r, v in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2), args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_SP, GUI_SP)
    uc.reg_write(UC_ARM_REG_LR, RET | 1)
    count[0] = 0
    uc.emu_start((e.sym[fn] if isinstance(fn, str) else fn) | 1, RET, count=n)
    assert uc.reg_read(UC_ARM_REG_PC) == RET, f"{fn} did not return"
    return uc.reg_read(UC_ARM_REG_R0) & 0xFFFFFFFF


def poll():
    call("wt_poll")
    return count[0]


def cache():
    """wt.h struct wt_cache: table[8] at +8, frames[8] at +16, base[8] at +56"""
    return (list(struct.unpack("<8b", uc.mem_read(CACHE + 8, 8))), list(uc.mem_read(CACHE + 16, 8)),
            list(struct.unpack("<8I", uc.mem_read(CACHE + 56, 32))))


def work():
    return e.r32(HEAP + 8) & 0xFFFFFFFF                   # struct wt_heap: work at +8


def whole(t):
    return call("wt_cache_get", CACHE, t)


# =============================================================== every table through the chain, every GUI frame counted
assert call("b2_live") == 1                               # (once a boot, at the unit's start: BBEXTRA.BIN's checksum, no frame's work)
worst, frames_of, ok_sha = (0, -1), {}, []
for t in range(20):
    reset()
    pads({0: t + 1})
    n, polls = 0, []
    while not whole(t) and n < 200:
        polls.append(poll())
        n += 1
    frames_of[t] = n
    if polls and max(polls) > worst[0]:
        worst = (max(polls), t)
    data = bytes(uc.mem_read(whole(t), TABLE)) if whole(t) else b""
    ok_sha.append(sha(data) == BASE_SHA[t])
check("all 20 tables drawn a part a GUI frame through the real chain are byte for byte the tables drawn a whole frame a "
      "GUI frame before (sha256 pinned from that build)", all(ok_sha), [t for t in range(20) if not ok_sha[t]])
check(f"no GUI frame spends more than 1,000,000 instructions in wt_poll while it draws (the most: {worst[0]:,}, table "
      f"{worst[1]}; the build before: 4.8 M to 5.9 M a drawing frame, 8 a table)", 0 < worst[0] <= 1_000_000, worst)
check(f"each table whole within 50 GUI frames (block, scratch, its parts: {min(frames_of.values())} to "
      f"{max(frames_of.values())}; 10 before, each up to 5.9 M instructions)",
      all(t in frames_of and frames_of[t] <= 50 for t in range(20)), frames_of)

# ---- the ARM build's own whole drawing (wt_generate, one call), for three: a spectral design, FM and Digital ----
uc.hook_del(hook)
DST, WORK = 0xC0400000, 0xC0300000
same = []
for t in (2, 8, 18):
    call("wt_generate", t, DST, WORK, n=2_000_000_000)
    same.append(sha(bytes(uc.mem_read(DST, TABLE))) == BASE_SHA[t])
check("...and wt_generate (a whole table in one call, as the Mac build's demos draw them) draws the same, for Strings, "
      "FM and Digital", all(same), same)
hook = uc.hook_add(UC_HOOK_BLOCK, _blk)

# =============================================================== a new scratch, a half-drawn frame
def into(slot, frame):
    """polls until the slot has `frame` frames whole, then one more: that frame half drawn"""
    n = 0
    while cache()[1][slot] < frame and n < 60:
        poll()
        n += 1
    poll()


reset()
pads({0: 4})                                              # Choir (table 3)
poll()                                                    # its block
uc.mem_write(TOP0 - TABLE - 16 - 0x5010, b"\xa5" * 0x5010)  # where the scratch goes: garbage first
poll()                                                    # the scratch
w0 = work()
check("a new scratch's first word (the tag) is 0, whatever the memory held", w0 and e.r32(w0) == 0, hex(e.r32(w0)) if w0 else w0)
into(0, 2)
t, fr, base = cache()
tag = e.r32(w0) & 0xFFFFFFFF
mid = fr[0] == 2 and tag >> 24 == 0x57 and (tag >> 8) & 0xFFFF == (3 << 8 | 0 << 4 | 2) and tag & 0xFF > 0
pads({})                                                  # the pad off: nothing to draw, the scratch goes back
poll()
gone = work() == 0
e.w32(w0, tag + 1)                                        # that memory still holds the scratch: a stale tag a piece on
pads({0: 4})
poll()
again = work() == w0 and e.r32(w0) == 0                   # the same memory taken again, its tag 0
n = 0
while not whole(3) and n < 60:
    poll()
    n += 1
check("a frame left half drawn when its pad lets go (the scratch back, the same memory taken again with a stale tag in "
      "it) is drawn again from its design: the table byte for byte", mid and gone and again and whole(3)
      and sha(bytes(uc.mem_read(whole(3), TABLE))) == BASE_SHA[3], (mid, hex(tag), gone, again, n))

# two tables in the one scratch: B half drawn in slot 1, then C drawn in it (into slot 0, A's), then B again
reset()
pads({0: 1, 1: 2})                                        # A = Analog (slot 0), B = Warm (slot 1)
n = 0
while not whole(0) and n < 60:
    poll()
    n += 1
into(1, 1)                                                # B: its block, the scratch, its second frame half drawn
t, fr, base = cache()
b_mid = t[1] == 1 and 0 < fr[1] < 8 and (e.r32(work()) >> 24) == 0x57
pads({0: 12})                                             # A and B let go, C (Formant) wanted: it takes A's slot
for _ in range(8):
    poll()
t2, fr2, _ = cache()
c_mid = t2[0] == 11 and 0 < fr2[0] < 8 and t2[1] == 1 and fr2[1] == fr[1]
pads({0: 12, 1: 2})                                       # B wanted again (C too, after it)
n = 0
while not (whole(1) and whole(11)) and n < 120:
    poll()
    n += 1
check("a table half drawn (Warm, slot 1), another drawn in the same scratch meanwhile (Formant, into slot 0), then both "
      "finished: each takes up only its own frames again, both byte for byte",
      b_mid and c_mid and whole(1) and whole(11) and sha(bytes(uc.mem_read(whole(1), TABLE))) == BASE_SHA[1]
      and sha(bytes(uc.mem_read(whole(11), TABLE))) == BASE_SHA[11], (b_mid, c_mid, t2, fr2, n))

print(f"{fails} failed")
sys.exit(1 if fails else 0)
